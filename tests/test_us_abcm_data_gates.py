"""US ABCM FMP 训练前门禁的确定性合约测试。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from factor.panyue.us_abcm_research.cloud_deploy import validate_required_matrices as dq_module
from factor.panyue.us_abcm_research.cloud_deploy.validate_required_matrices import (
    ALL_REQUIRED_MATRICES,
    CALENDAR_MATRIX,
    MATRICES,
    validate_required_matrices,
)
from factor.panyue.us_abcm_research.cloud_deploy.validate_us_fmp_refilter_audit import (
    EXPECTED_REASON_COUNTS,
    KNOWN_EXCLUDED,
    RefilterContract,
    validate_refilter_audit,
)
from quant_core.matrix import store

SYMBOLS = ("WLL", "AAPL", "MSFT", *(f"S{i:03d}" for i in range(61)))


@pytest.fixture(autouse=True)
def _synthetic_official_session_count(monkeypatch):
    monkeypatch.setattr(dq_module, "EXPECTED_REQUIRED_SESSIONS", len(_dates()))


def _dates(
    *,
    omit_year: int | None = None,
    extra_dates: tuple[pd.Timestamp, ...] = (),
    base_2006_periods: int = 210,
) -> pd.DatetimeIndex:
    values = list(pd.bdate_range("2006-01-04", periods=base_2006_periods))
    values.extend(
        pd.bdate_range(f"{year}-01-01", periods=1)[0]
        for year in range(2007, 2026)
    )
    values.append(pd.Timestamp("2026-07-08"))
    values.extend(extra_dates)
    unique = sorted(set(values))
    if omit_year is not None:
        unique = [value for value in unique if value.year != omit_year]
    return pd.DatetimeIndex(unique)


def _frame(
    field_name: str,
    *,
    omit_year: int | None = None,
    extra_dates: tuple[pd.Timestamp, ...] = (),
    base_2006_periods: int = 210,
) -> pd.DataFrame:
    values = {
        "calendar": 1.0,
        "high": 12.0,
        "open": 10.0,
        "low": 9.0,
        "close": 11.0,
        "vwap": 10.5,
        "volume": 100.0,
        "market_cap": 1_000.0,
    }
    dates = _dates(
        omit_year=omit_year,
        extra_dates=extra_dates,
        base_2006_periods=base_2006_periods,
    )
    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    columns = ["us"] if field_name == "calendar" else SYMBOLS
    return pd.DataFrame(values[field_name], index=index, columns=columns, dtype=np.float32)


def _metadata(name: str) -> str:
    return (
        f"# {name}\n\n"
        "## 1. 来源信息\n- source: synthetic\n\n"
        "## 2. raw 使用描述\n- raw: synthetic\n\n"
        "## 3. 使用限制 + 数据局限\n- test only\n\n"
        "## 4. 数据替代方向\n- none\n"
    )


def _write_matrix_set(
    matrix_root: Path,
    *,
    missing: tuple[str, int] | None = None,
    extra_dates: tuple[pd.Timestamp, ...] = (),
    base_2006_periods: int = 210,
    transform=None,
    calendar_transform=None,
) -> None:
    matrix_root.mkdir(parents=True)
    by_name = {CALENDAR_MATRIX: "calendar", **{name: field_name for field_name, name in MATRICES.items()}}
    for name in ALL_REQUIRED_MATRICES:
        field_name = by_name[name]
        omitted = missing[1] if missing is not None and missing[0] == name else None
        frame = _frame(
            field_name,
            omit_year=omitted,
            extra_dates=extra_dates,
            base_2006_periods=base_2006_periods,
        )
        if field_name == "calendar" and calendar_transform is not None:
            frame = calendar_transform(frame)
        elif field_name != "calendar" and transform is not None:
            frame = transform(field_name, frame)
        store.write_full(store.matrix_dir(matrix_root, name), frame)
        store.md_path(matrix_root, name).write_text(_metadata(name), encoding="utf-8")


def _codes(report: dict) -> set[str]:
    return {finding["code"] for finding in report["findings"]}


def test_full_gate_requires_every_year_and_valid_axes(tmp_path: Path):
    matrix_root = tmp_path / "matrix"
    _write_matrix_set(matrix_root)

    report = validate_required_matrices(
        matrix_root=matrix_root,
        generated_at=datetime(2026, 7, 14, 10, 30),
    )

    assert report["status"] == "PASS"
    assert report["training_gate_passed"] is True
    assert report["summary"]["errors"] == 0
    assert report["requirements"]["required_years"] == list(range(2006, 2027))
    assert all(item["scanned_years"] == list(range(2006, 2027)) for item in report["matrices"])
    assert all(item["finite_count"] == item["cell_count"] for item in report["matrices"])
    assert report["pre2017_window_feasibility"]["status"] == "PASS"
    assert report["pre2017_window_feasibility"]["complete_window_samples_total"] >= 50


def test_missing_middle_year_fails_even_when_coverage_endpoints_pass(tmp_path: Path):
    matrix_root = tmp_path / "matrix"
    close_name = MATRICES["close"]
    _write_matrix_set(matrix_root, missing=(close_name, 2015))

    report = validate_required_matrices(matrix_root=matrix_root)

    assert report["status"] == "FAIL"
    assert report["training_gate_passed"] is False
    assert "required_year_missing" in _codes(report)
    finding = next(
        item
        for item in report["findings"]
        if item["code"] == "required_year_missing" and item["matrix"] == close_name
    )
    assert finding["details"]["missing_years"] == [2015]


def test_sampled_gate_checks_requested_year_but_never_passes_training(tmp_path: Path):
    matrix_root = tmp_path / "matrix"
    _write_matrix_set(matrix_root)

    report = validate_required_matrices(matrix_root=matrix_root, scan_years={2026})

    assert report["status"] == "SAMPLED_PASS"
    assert report["passed"] is True
    assert report["training_gate_passed"] is False
    assert all(item["scanned_years"] == [2026] for item in report["matrices"])
    assert report["pre2017_window_feasibility"]["status"] == "NOT_EVALUATED"


def test_wll_only_weekend_fails_with_exact_daily_counts(tmp_path: Path):
    matrix_root = tmp_path / "matrix"
    weekend = pd.Timestamp("2006-02-12")

    def keep_only_wll(_field_name: str, frame: pd.DataFrame) -> pd.DataFrame:
        selected = frame.index.get_level_values("biz_date") == weekend
        frame.loc[selected, list(SYMBOLS[1:])] = np.nan
        return frame

    _write_matrix_set(
        matrix_root,
        extra_dates=(weekend,),
        transform=keep_only_wll,
    )

    report = validate_required_matrices(matrix_root=matrix_root)

    assert report["status"] == "FAIL"
    assert {"weekend_date_present", "daily_cross_section_below_min"} <= _codes(report)
    finding = next(
        item for item in report["findings"] if item["code"] == "daily_cross_section_below_min"
    )
    example = next(
        item for item in finding["details"]["examples"] if item["date"] == "2006-02-12"
    )
    assert set(example["field_counts"].values()) == {1}
    assert example["joint_count"] == 1
    assert example["joint_symbol_sample"] == ["WLL"]
    sampled = validate_required_matrices(matrix_root=matrix_root, scan_years={2006})
    assert sampled["status"] == "FAIL"
    assert sampled["training_gate_passed"] is False


def test_per_field_finite_profile_is_machine_readable(tmp_path: Path):
    matrix_root = tmp_path / "matrix"
    target = pd.Timestamp("2006-03-06")

    def make_vwap_sparse(field_name: str, frame: pd.DataFrame) -> pd.DataFrame:
        if field_name == "vwap":
            selected = frame.index.get_level_values("biz_date") == target
            frame.loc[selected, list(SYMBOLS[-10:])] = np.nan
        return frame

    _write_matrix_set(matrix_root, transform=make_vwap_sparse)

    report = validate_required_matrices(matrix_root=matrix_root)

    assert report["status"] == "PASS"
    profile = next(item for item in report["daily_cross_section_by_year"] if item["year"] == 2006)
    assert profile["field_min_finite"]["close"] == len(SYMBOLS)
    assert profile["field_min_finite"]["vwap"] == len(SYMBOLS) - 10
    assert profile["joint_min_finite"] == len(SYMBOLS) - 10
    vwap_state = next(item for item in report["matrices"] if item["name"] == MATRICES["vwap"])
    assert vwap_state["cell_count"] - vwap_state["finite_count"] == 10


def test_dense_daily_panels_without_any_150_day_joint_window_fail(tmp_path: Path):
    matrix_root = tmp_path / "matrix"

    def rotate_one_missing(_field_name: str, frame: pd.DataFrame) -> pd.DataFrame:
        biz_dates = pd.DatetimeIndex(frame.index.get_level_values("biz_date"))
        positions = np.flatnonzero(biz_dates < pd.Timestamp("2017-01-01"))
        for offset, position in enumerate(positions):
            frame.iat[position, offset % len(SYMBOLS)] = np.nan
        return frame

    _write_matrix_set(matrix_root, transform=rotate_one_missing)

    report = validate_required_matrices(matrix_root=matrix_root)

    assert report["status"] == "FAIL"
    assert "daily_cross_section_below_min" not in _codes(report)
    assert "weekend_date_present" not in _codes(report)
    assert "pre2017_joint_window_insufficient" in _codes(report)
    feasibility = report["pre2017_window_feasibility"]
    assert feasibility["complete_window_samples_total"] == 0
    assert feasibility["peak_complete_symbols"] == 0


@pytest.mark.parametrize(
    ("valid_symbols", "expected_status"),
    ((50, "PASS"), (49, "FAIL")),
)
def test_scaler_exact_50_window_boundary_at_first_cross_year_endpoint(
    tmp_path: Path,
    monkeypatch,
    valid_symbols: int,
    expected_status: str,
):
    matrix_root = tmp_path / f"matrix-{valid_symbols}"
    monkeypatch.setattr(
        dq_module,
        "EXPECTED_REQUIRED_SESSIONS",
        len(_dates(base_2006_periods=141)),
    )

    def retain_exact_pre2017_width(_field_name: str, frame: pd.DataFrame) -> pd.DataFrame:
        pre2017 = frame.index.get_level_values("biz_date") < pd.Timestamp("2017-01-01")
        frame.loc[pre2017, list(SYMBOLS[valid_symbols:])] = np.nan
        if _field_name in {"high", "open", "low", "close", "vwap"}:
            # scaler 只在候选终点要求 abs(close)>1e-8；历史行极小正价格仍属 finite。
            frame.iloc[10, :valid_symbols] = 1e-10
        return frame

    _write_matrix_set(
        matrix_root,
        base_2006_periods=141,
        transform=retain_exact_pre2017_width,
    )

    report = validate_required_matrices(matrix_root=matrix_root)

    assert report["status"] == expected_status
    feasibility = report["pre2017_window_feasibility"]
    assert feasibility["anchor_rows"] == 151
    assert feasibility["candidate_endpoints"] == 1
    assert feasibility["complete_window_samples_total"] == valid_symbols
    assert feasibility["first_feasible_date"] == "2016-01-01"
    assert feasibility["last_feasible_date"] == "2016-01-01"
    assert ("pre2017_joint_window_insufficient" in _codes(report)) is (valid_symbols == 49)


def test_formal_gate_ignores_contract_external_2005_partition(tmp_path: Path):
    matrix_root = tmp_path / "matrix"
    outside_contract = pd.Timestamp("2005-01-02")

    def corrupt_2005(_field_name: str, frame: pd.DataFrame) -> pd.DataFrame:
        selected = frame.index.get_level_values("biz_date") == outside_contract
        frame.loc[selected, list(SYMBOLS[1:])] = np.nan
        frame.loc[selected, "WLL"] = -1.0
        return frame

    _write_matrix_set(
        matrix_root,
        extra_dates=(outside_contract,),
        transform=corrupt_2005,
    )

    report = validate_required_matrices(matrix_root=matrix_root)

    assert report["status"] == "PASS"
    assert report["summary"]["errors"] == 0
    assert all(2005 not in item["scanned_years"] for item in report["matrices"])


def _audit_payload(contract: RefilterContract) -> dict:
    excluded = sorted(KNOWN_EXCLUDED) + [f"ZZ{i:03d}" for i in range(contract.excluded_symbols - len(KNOWN_EXCLUDED))]
    paths = [f"us_acs_eod/{year}.parquet" for year in range(2005, 2027)]
    paths += [f"us_acs_mkt_cap/{year}.parquet" for year in range(2005, 2027)]
    paths += ["us_acs_info/snapshot.parquet"]
    assert len(paths) == contract.published_files
    return {
        "plan": {
            "schema_version": 1,
            "operation_id": contract.operation_id,
            "plan_sha256": contract.plan_sha256,
            "status": "planned",
            "blockers": [],
            "filter_contract_version": contract.filter_version,
            "backup_archive": {
                "name": "source.tar.gz",
                "sha256": contract.archive_sha256,
            },
            "files": [{"path": path} for path in paths],
            "universe": {
                "before_symbols": contract.before_symbols,
                "after_symbols": contract.after_symbols,
                "removed_symbols": contract.excluded_symbols,
                "allowed_symbols_sha256": contract.allowed_symbols_sha256,
                "filter_audit": {
                    "filter_version": contract.filter_version,
                    "excluded_rows": contract.excluded_symbols,
                    "kept_rows": contract.after_symbols,
                    "exclude_reasons": EXPECTED_REASON_COUNTS,
                    "excluded_records": [
                        {"symbol": symbol, "reason": "test"} for symbol in excluded
                    ],
                },
            },
        },
        "result": {
            "schema_version": 1,
            "operation_id": contract.operation_id,
            "plan_sha256": contract.plan_sha256,
            "archive_sha256": contract.archive_sha256,
            "status": "committed",
            "files": {path: {"published": True} for path in paths},
        },
    }


def test_refilter_audit_binds_manifest_archive_and_exact_universe(tmp_path: Path):
    archive = tmp_path / "source.tar.gz"
    archive.write_bytes(b"immutable-fmp-archive")
    archive_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    contract = RefilterContract(
        operation_id="fixture",
        plan_sha256="a" * 64,
        archive_sha256=archive_sha,
        allowed_symbols_sha256="b" * 64,
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(_audit_payload(contract)), encoding="utf-8")

    report = validate_refilter_audit(
        manifest_path=manifest,
        archive_path=archive,
        contract=contract,
    )

    assert report["passed"] is True
    assert report["summary"] == {
        "errors": 0,
        "published_files": 45,
        "excluded_symbols": 216,
    }

    archive.write_bytes(b"drifted")
    drifted = validate_refilter_audit(
        manifest_path=manifest,
        archive_path=archive,
        contract=contract,
    )
    assert drifted["passed"] is False
    assert "archive_hash_mismatch" in {item["code"] for item in drifted["findings"]}


def test_ecs_gate_status_is_run_bound_and_never_deletes_files():
    script = (
        Path(__file__).resolve().parents[1]
        / "factor/panyue/us_abcm_research/cloud_deploy/run_fmp_data_gates_aliyun.sh"
    ).read_text(encoding="utf-8")

    assert "write_run_state RUNNING" in script
    assert "write_run_state FAILED" in script
    assert "write_run_state COMPLETE" in script
    assert '[[ "$RESTARTS_BASE" == "0" ]]' in script
    assert "validate_us_fmp_refilter_audit.py" in script
    assert not any(token in script for token in ("rm ", "rmdir ", "unlink", "-delete"))

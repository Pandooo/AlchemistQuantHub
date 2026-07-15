"""US ABCM FMP 训练前门禁的确定性合约测试。"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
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
from factor.panyue.us_abcm_research.cloud_deploy.validate_us_acs_info_freeze import (
    USInfoFreezeValidationError,
    require_us_acs_info_freeze,
    validate_us_acs_info_freeze,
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
    values.extend(pd.bdate_range(f"{year}-01-01", periods=1)[0] for year in range(2007, 2026))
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
        item for item in report["findings"] if item["code"] == "required_year_missing" and item["matrix"] == close_name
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
    finding = next(item for item in report["findings"] if item["code"] == "daily_cross_section_below_min")
    example = next(item for item in finding["details"]["examples"] if item["date"] == "2006-02-12")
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


def test_official_calendar_axis_is_exact_and_counted(tmp_path: Path):
    matrix_root = tmp_path / "matrix"
    removed = pd.Timestamp("2006-03-06")

    def drop_one_session(frame: pd.DataFrame) -> pd.DataFrame:
        keep = frame.index.get_level_values("biz_date") != removed
        return frame.loc[keep]

    _write_matrix_set(matrix_root, calendar_transform=drop_one_session)

    report = validate_required_matrices(matrix_root=matrix_root)

    assert report["status"] == "FAIL"
    assert {
        "official_calendar_axis_mismatch",
        "official_session_count",
    } <= _codes(report)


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
                    "excluded_records": [{"symbol": symbol, "reason": "test"} for symbol in excluded],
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


def _write_info_freeze_fixture(tmp_path: Path) -> dict[str, object]:
    snapshot_path = tmp_path / "snapshot.parquet"
    snapshot_meta_path = tmp_path / "snapshot_meta.json"
    manifest_path = tmp_path / "manifest.json"
    snapshot = pd.DataFrame(
        [
            {
                "symbol": "AAA",
                "universe_source": "company-screener",
                "ipoDate": pd.Timestamp("2001-01-02"),
                "ipoDate_source": "fmp:company-screener",
                "delistedDate": pd.NaT,
                "delistedDate_source": None,
            },
            {
                "symbol": "BBB",
                "universe_source": "company-screener+delisted-companies",
                "ipoDate": pd.Timestamp("2002-02-03"),
                "ipoDate_source": "fmp:company-screener",
                "delistedDate": pd.Timestamp("2020-06-30"),
                "delistedDate_source": "fmp:delisted-companies",
            },
            {
                "symbol": "CCC",
                "universe_source": "delisted-companies",
                "ipoDate": pd.Timestamp("2003-03-04"),
                "ipoDate_source": "fmp:delisted-companies",
                "delistedDate": pd.Timestamp("2019-05-17"),
                "delistedDate_source": "fmp:delisted-companies",
            },
            {
                "symbol": "DDD",
                "universe_source": "company-screener",
                "ipoDate": pd.Timestamp("1999-09-09"),
                "ipoDate_source": None,
                "delistedDate": pd.NaT,
                "delistedDate_source": None,
            },
        ]
    )
    snapshot.to_parquet(snapshot_path, index=False)
    symbols = set(snapshot["symbol"])
    allowed_sha256 = hashlib.sha256(
        "\n".join(sorted(symbols)).encode("utf-8")
    ).hexdigest()
    contract = RefilterContract(
        after_symbols=len(symbols),
        allowed_symbols_sha256=allowed_sha256,
    )
    universe_freeze = {
        "applied": True,
        "existing_symbols": len(symbols),
        "existing_symbols_sha256": allowed_sha256,
        "selection_sources": {
            "current_filtered": {"count": 2, "symbols": ["AAA", "BBB"]},
            "current_unfiltered_preserved": {"count": 1, "symbols": ["CCC"]},
            "existing_snapshot_carry_forward": {
                "count": 1,
                "symbols": ["DDD"],
            },
        },
        "legacy_provenance_gaps": [
            {
                "symbol": "DDD",
                "date_field": "ipoDate",
                "source_field": "ipoDate_source",
                "reason": "pre_provenance_snapshot",
            }
        ],
    }
    snapshot_meta_path.write_text(
        json.dumps({"universeFreeze": universe_freeze}),
        encoding="utf-8",
    )
    manifest_path.write_text(
        json.dumps(
            {
                "plan": {
                    "universe": {
                        "after_symbols": len(symbols),
                        "allowed_symbols_sha256": allowed_sha256,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    return {
        "snapshot_path": snapshot_path,
        "snapshot_meta_path": snapshot_meta_path,
        "manifest_path": manifest_path,
        "contract": contract,
    }


def _freeze_codes(report: dict) -> set[str]:
    return {item["code"] for item in report["findings"]}


def _validate_info_freeze(fixture: dict[str, object]) -> dict:
    return validate_us_acs_info_freeze(
        snapshot_path=fixture["snapshot_path"],
        snapshot_meta_path=fixture["snapshot_meta_path"],
        manifest_path=fixture["manifest_path"],
        contract=fixture["contract"],
    )


def test_info_freeze_passes_exact_hash_sources_and_legacy_gap(tmp_path: Path):
    fixture = _write_info_freeze_fixture(tmp_path)

    report = _validate_info_freeze(fixture)

    assert report["status"] == "PASS"
    assert report["passed"] is True
    assert report["summary"] == {
        "errors": 0,
        "rows": 4,
        "symbols": 4,
        "actual_legacy_gaps": 1,
        "declared_legacy_gaps": 1,
    }
    assert report["actual"]["selection_source_counts"] == {
        "current_filtered": 2,
        "current_unfiltered_preserved": 1,
        "existing_snapshot_carry_forward": 1,
    }
    required = require_us_acs_info_freeze(
        snapshot_path=fixture["snapshot_path"],
        snapshot_meta_path=fixture["snapshot_meta_path"],
        manifest_path=fixture["manifest_path"],
        contract=fixture["contract"],
    )
    assert required["passed"] is True


@pytest.mark.parametrize(
    ("failure_mode", "expected_code"),
    (
        ("overlap", "selection_source_overlap"),
        ("omission", "selection_source_coverage"),
    ),
)
def test_info_freeze_rejects_selection_source_overlap_and_omission(
    tmp_path: Path,
    failure_mode: str,
    expected_code: str,
):
    fixture = _write_info_freeze_fixture(tmp_path)
    meta_path = fixture["snapshot_meta_path"]
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    preserved = meta["universeFreeze"]["selection_sources"][
        "current_unfiltered_preserved"
    ]
    if failure_mode == "overlap":
        preserved.update({"count": 2, "symbols": ["BBB", "CCC"]})
    else:
        preserved.update({"count": 0, "symbols": []})
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    report = _validate_info_freeze(fixture)

    assert report["passed"] is False
    assert expected_code in _freeze_codes(report)


def test_info_freeze_hash_detects_same_count_symbol_swap(tmp_path: Path):
    fixture = _write_info_freeze_fixture(tmp_path)
    snapshot_path = fixture["snapshot_path"]
    snapshot = pd.read_parquet(snapshot_path)
    snapshot.loc[snapshot["symbol"] == "DDD", "symbol"] = "EEE"
    snapshot.to_parquet(snapshot_path, index=False)

    report = _validate_info_freeze(fixture)

    assert report["summary"]["rows"] == 4
    assert report["summary"]["symbols"] == 4
    assert report["passed"] is False
    assert "allowed_symbols_sha256_mismatch" in _freeze_codes(report)


@pytest.mark.parametrize(
    ("failure_mode", "expected_code"),
    (
        ("missing", "legacy_provenance_gap_missing"),
        ("extra", "legacy_provenance_gap_extra"),
        ("outside_carry", "legacy_provenance_gap_outside_carry"),
    ),
)
def test_info_freeze_requires_exact_and_carry_only_legacy_gaps(
    tmp_path: Path,
    failure_mode: str,
    expected_code: str,
):
    fixture = _write_info_freeze_fixture(tmp_path)
    meta_path = fixture["snapshot_meta_path"]
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    gaps = meta["universeFreeze"]["legacy_provenance_gaps"]
    if failure_mode == "missing":
        gaps.clear()
    elif failure_mode == "extra":
        gaps.append(
            {
                "symbol": "DDD",
                "date_field": "delistedDate",
                "source_field": "delistedDate_source",
                "reason": "pre_provenance_snapshot",
            }
        )
    else:
        snapshot_path = fixture["snapshot_path"]
        snapshot = pd.read_parquet(snapshot_path)
        snapshot.loc[snapshot["symbol"] == "AAA", "ipoDate_source"] = None
        snapshot.to_parquet(snapshot_path, index=False)
        gaps.append(
            {
                "symbol": "AAA",
                "date_field": "ipoDate",
                "source_field": "ipoDate_source",
                "reason": "pre_provenance_snapshot",
            }
        )
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    report = _validate_info_freeze(fixture)

    assert report["passed"] is False
    assert expected_code in _freeze_codes(report)
    with pytest.raises(USInfoFreezeValidationError) as exc_info:
        require_us_acs_info_freeze(
            snapshot_path=fixture["snapshot_path"],
            snapshot_meta_path=fixture["snapshot_meta_path"],
            manifest_path=fixture["manifest_path"],
            contract=fixture["contract"],
        )
    assert exc_info.value.report["passed"] is False


def test_info_freeze_rejects_illegal_and_orphan_provenance_sources(tmp_path: Path):
    fixture = _write_info_freeze_fixture(tmp_path)
    snapshot_path = fixture["snapshot_path"]
    snapshot = pd.read_parquet(snapshot_path)
    snapshot.loc[snapshot["symbol"] == "BBB", "ipoDate_source"] = "fmp:profile"
    snapshot.loc[
        snapshot["symbol"] == "AAA", "delistedDate_source"
    ] = "fmp:company-screener"
    snapshot.to_parquet(snapshot_path, index=False)

    report = _validate_info_freeze(fixture)

    assert report["passed"] is False
    assert {
        "provenance_source_invalid",
        "provenance_source_without_date",
    } <= _freeze_codes(report)


def test_ecs_gate_status_is_run_bound_and_never_deletes_files():
    script = (
        Path(__file__).resolve().parents[1] / "factor/panyue/us_abcm_research/cloud_deploy/run_fmp_data_gates_aliyun.sh"
    ).read_text(encoding="utf-8")

    assert "write_run_state RUNNING" in script
    assert "write_run_state FAILED" in script
    assert "write_run_state COMPLETE" in script
    assert '[[ "$RESTARTS_BASE" =~ ^[0-9]+$ ]]' in script
    assert '[[ "$RESTARTS_AFTER" == "$RESTARTS_BASE" ]]' in script
    assert "validate_us_fmp_refilter_audit.py" in script
    assert "fmp_us_all_market_trading_calendar_1d_is_open" in script
    assert "raw_contract.log" in script
    assert "snapshot_meta.json" in script
    assert "selection_sources" in script
    assert "validate_us_acs_info_freeze.py" in script
    assert "${US_ABCM_SCHEME1_GATE_LOG_DIR:-logs/us_abcm_data_gates}" in script
    assert "${US_ABCM_SCHEME1_GATE_REPORT_ROOT:-logs/dq_reports}" in script
    assert "PYTHONOPTIMIZE" in script
    assert not any(token in script for token in ("rm ", "rmdir ", "unlink", "-delete"))

    raw_script = (
        Path(__file__).resolve().parents[1]
        / "factor/panyue/us_abcm_research/cloud_deploy/prepare_fmp_scheme1_aliyun.sh"
    ).read_text(encoding="utf-8")
    assert "update us_exchange_calendar" in raw_script
    assert "update us_acs_info" in raw_script
    assert "US_ABCM_SCHEME1_RAW_LOG_DIR" in raw_script
    assert "snapshot_meta.json" in raw_script
    assert "selection_sources" in raw_script
    assert "validate_us_acs_info_freeze.py" in raw_script
    assert "PYTHONOPTIMIZE" in raw_script
    assert "on_signal 143" in raw_script
    assert not any(token in raw_script for token in ("rm ", "rmdir ", "unlink", "-delete"))

    build_script = (
        Path(__file__).resolve().parents[1] / "factor/panyue/us_abcm_research/cloud_deploy/build_fmp_matrices_aliyun.sh"
    ).read_text(encoding="utf-8")
    assert "snapshot_meta.json" in build_script
    assert "selection_sources" in build_script
    assert "validate_us_acs_info_freeze.py" in build_script
    assert "${US_ABCM_SCHEME1_MATRIX_LOG_DIR:-logs/us_abcm_matrix_build}" in build_script
    assert "PYTHONOPTIMIZE" in build_script
    assert not any(token in build_script for token in ("rm ", "rmdir ", "unlink", "-delete"))

    launcher_script = (
        Path(__file__).resolve().parents[1]
        / "factor/panyue/us_abcm_research/cloud_deploy/run_r2_aliyun.sh"
    ).read_text(encoding="utf-8")
    assert "${US_ABCM_SCHEME1_GATE_LOG_DIR:-logs/us_abcm_data_gates}" in launcher_script
    assert 'RUN_STATE_DIR=${AQH_US_R2_RUN_STATE_DIR:-$ROUND}' in launcher_script
    assert 'LOG=${AQH_US_R2_LOG_DIR:-$RUN_STATE_DIR/logs}' in launcher_script
    assert (
        'RESUME_SOURCE_LOG=${AQH_US_R2_RESUME_SOURCE_LOG_DIR:-$LOG}'
        in launcher_script
    )
    assert 'exec 9>"$ROUND/run_r2.lock"' in launcher_script
    assert '"$RUN_STATE_DIR/run_r2.pid.tmp"' in launcher_script
    assert '"$RUN_STATE_DIR/run_r2.exitcode.tmp"' in launcher_script
    assert '"$ROUND/run_r2.pid' not in launcher_script
    assert '"$ROUND/run_r2.exitcode' not in launcher_script
    assert '"$RESUME_SOURCE_LOG/data_preflight.log"' in launcher_script
    assert 'tee "$LOG/data_preflight_resume.log"' in launcher_script
    assert "PYTHONOPTIMIZE" in launcher_script
    assert 'PACK="$ROUND/cache/pack_${VARIANT}.pt"' in launcher_script

    normalized = launcher_script.replace("\\\n", " ")
    for assignment in (
        '--seeds 990203,1729 --max-parallel 1 --gpu-ids 0',
        '--seeds 1447 --max-parallel 1 --gpu-ids 0',
        '--seeds 3407 --max-parallel 1 --gpu-ids 1',
        '--seeds 42 --max-parallel 1 --gpu-ids 1',
    ):
        assert assignment in normalized
    assert "checkpoint variant exact-set mismatch" in launcher_script
    assert "serving variant exact-set mismatch" in launcher_script
    assert "counts != (40, 80, 1)" in launcher_script


def test_gpu_launcher_pythonoptimize_gate_runs_before_remote_checks(tmp_path: Path):
    root = Path(__file__).resolve().parents[1]
    script = root / "factor/panyue/us_abcm_research/cloud_deploy/run_r2_aliyun.sh"
    rejected_state = tmp_path / "rejected-state"
    rejected_log = tmp_path / "rejected-log"
    rejected_env = os.environ.copy()
    rejected_env.pop("PY_BIN", None)
    rejected_env.pop("AQH_US_R2_RESUME_TRAIN_ONLY", None)
    rejected_env.update(
        {
            "PYTHONOPTIMIZE": "1",
            "AQH_US_R2_RUN_STATE_DIR": str(rejected_state),
            "AQH_US_R2_LOG_DIR": str(rejected_log),
        }
    )

    rejected = subprocess.run(
        ["bash", str(script)],
        cwd=root,
        env=rejected_env,
        text=True,
        capture_output=True,
        check=False,
    )

    assert rejected.returncode == 2
    assert "PYTHONOPTIMIZE 必须为空或 0" in rejected.stderr
    assert not rejected_state.exists()
    assert not rejected_log.exists()

    allowed_env = rejected_env | {
        "PYTHONOPTIMIZE": "0",
        "AQH_US_R2_RUN_STATE_DIR": str(tmp_path / "allowed-state"),
        "AQH_US_R2_LOG_DIR": str(tmp_path / "allowed-log"),
    }
    allowed = subprocess.run(
        ["bash", str(script)],
        cwd=root,
        env=allowed_env,
        text=True,
        capture_output=True,
        check=False,
    )

    assert allowed.returncode == 2
    assert "必须显式设置 PY_BIN" in allowed.stderr
    assert "PYTHONOPTIMIZE 必须为空或 0" not in allowed.stderr

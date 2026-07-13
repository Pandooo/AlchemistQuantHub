"""ABCM faithful 8+48 matrix 训练前 DQ/align 合成契约测试。"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from factor.panyue.abcm_research.cloud_deploy.validate_required_matrices import (
    DAILY_MATRICES,
    INTRADAY_FIELDS,
    INTRADAY_MATRICES,
    REQUIRED_MATRICES,
    intraday_matrix_name,
    validate_required_matrices,
    write_reports,
)
from quant_core.matrix import store

SYMBOLS = ("000001.SZ", "600000.SH")
DATES = pd.DatetimeIndex(["2005-01-04", "2026-01-02"])


def _index(dates: pd.DatetimeIndex = DATES) -> pd.MultiIndex:
    return pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])


def _frame(value: float, *, dates: pd.DatetimeIndex = DATES, columns=SYMBOLS) -> pd.DataFrame:
    return pd.DataFrame(value, index=_index(dates), columns=list(columns), dtype=np.float32)


def _valid_frame(name: str) -> pd.DataFrame:
    if name in INTRADAY_MATRICES:
        field_name = name.rsplit("_", 2)[-2]
        value = {
            "high": 12.0,
            "open": 10.0,
            "low": 9.0,
            "close": 11.0,
            "amount": 100.0,
            "avgprice": 10.5,
        }[field_name]
        return _frame(value)
    return _frame(1.0)


def _metadata(name: str) -> str:
    return (
        f"# {name}\n\n"
        "## 1. 来源信息\n- source: synthetic\n\n"
        "## 2. raw 使用描述\n- raw: synthetic\n\n"
        "## 3. 使用限制 + 数据局限\n- test only\n\n"
        "## 4. 数据替代方向\n- none\n"
    )


def _write_one(matrix_root: Path, name: str, frame: pd.DataFrame | None = None) -> None:
    store.write_full(store.matrix_dir(matrix_root, name), frame if frame is not None else _valid_frame(name))
    store.md_path(matrix_root, name).write_text(_metadata(name), encoding="utf-8")


def _write_valid_set(matrix_root: Path) -> None:
    matrix_root.mkdir(parents=True)
    for name in REQUIRED_MATRICES:
        _write_one(matrix_root, name)


def _codes(report: dict) -> set[str]:
    return {finding["code"] for finding in report["findings"]}


def test_full_pass_writes_machine_json_and_chinese_markdown(tmp_path: Path):
    matrix_root = tmp_path / "matrix"
    _write_valid_set(matrix_root)

    report = validate_required_matrices(
        matrix_root=matrix_root,
        generated_at=datetime(2026, 7, 11, 12, 34, 56),
    )

    assert report["status"] == "PASS"
    assert report["training_gate_passed"] is True
    assert report["summary"] == {
        "errors": 0,
        "findings": 0,
        "matrices_present": 56,
        "matrices_nonempty": 56,
    }
    assert len(report["matrices"]) == 56

    json_path, md_path = write_reports(report, report_root=tmp_path / "reports")
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["training_gate_passed"] is True
    assert payload["requirements"]["intraday_count"] == 48
    markdown = md_path.read_text(encoding="utf-8")
    assert "训练门通过" in markdown
    assert "问题清单" in markdown

    sampled = validate_required_matrices(matrix_root=matrix_root, scan_years={2026})
    assert sampled["status"] == "SAMPLED_PASS"
    assert sampled["passed"] is True
    assert sampled["training_gate_passed"] is False


def test_generic_hard_errors_are_fail_closed(tmp_path: Path):
    matrix_root = tmp_path / "matrix"
    _write_valid_set(matrix_root)

    missing_name = DAILY_MATRICES[0]
    shutil.rmtree(store.matrix_dir(matrix_root, missing_name))

    empty_name = DAILY_MATRICES[1]
    empty_dir = store.matrix_dir(matrix_root, empty_name)
    shutil.rmtree(empty_dir)
    empty_dir.mkdir()
    _frame(1.0).iloc[0:0].to_parquet(empty_dir / "2005.parquet")

    inf_name = DAILY_MATRICES[2]
    inf_frame = _frame(1.0)
    inf_frame.iloc[0, 0] = np.inf
    _write_one(matrix_root, inf_name, inf_frame)

    duplicate_name = DAILY_MATRICES[3]
    duplicate_dates = pd.DatetimeIndex(["2005-01-04", "2005-01-04", "2026-01-02"])
    _write_one(matrix_root, duplicate_name, _frame(1.0, dates=duplicate_dates))

    bad_md_name = DAILY_MATRICES[4]
    store.md_path(matrix_root, bad_md_name).write_text("# broken\n## 1. only\n", encoding="utf-8")

    short_name = DAILY_MATRICES[5]
    short_dates = pd.DatetimeIndex(["2007-01-04", "2025-12-31"])
    _write_one(matrix_root, short_name, _frame(1.0, dates=short_dates))

    report = validate_required_matrices(matrix_root=matrix_root)
    codes = _codes(report)

    assert report["status"] == "FAIL"
    assert report["training_gate_passed"] is False
    assert {
        "missing",
        "shape_empty",
        "inf_present",
        "duplicate_index",
        "md_section_missing",
        "coverage_insufficient",
    } <= codes


def test_four_shared_legacy_daily_matrices_are_adapter_compatible(tmp_path: Path):
    matrix_root = tmp_path / "matrix"
    _write_valid_set(matrix_root)
    legacy_names = (
        "ricequant_cn_eq_stock_quote_1d_close",
        "ricequant_cn_eq_stock_quote_1d_adj_factor",
        "ricequant_cn_eq_stock_quote_1d_total_turnover",
        "ricequant_cn_eq_stock_quote_1d_volume",
    )
    for name in legacy_names:
        shutil.rmtree(store.matrix_dir(matrix_root, name))
        _valid_frame(name).to_parquet(matrix_root / f"{name}.parquet")

    report = validate_required_matrices(matrix_root=matrix_root)

    assert report["status"] == "PASS"
    assert report["training_gate_passed"] is True
    modes = {item["name"]: item["storage_mode"] for item in report["matrices"]}
    assert {modes[name] for name in legacy_names} == {"legacy"}


def test_intraday_semantic_and_axis_failures(tmp_path: Path):
    matrix_root = tmp_path / "matrix"
    _write_valid_set(matrix_root)

    _write_one(matrix_root, intraday_matrix_name("high", 0), _frame(9.0))
    _write_one(matrix_root, intraday_matrix_name("low", 1), _frame(12.0))
    _write_one(matrix_root, intraday_matrix_name("amount", 2), _frame(-1.0))
    # 严格 >0：有限的 0 也必须失败，不只是负值。
    _write_one(matrix_root, intraday_matrix_name("avgprice", 3), _frame(0.0))
    _write_one(matrix_root, intraday_matrix_name("avgprice", 4), _frame(np.nan))
    _write_one(
        matrix_root,
        intraday_matrix_name("high", 5),
        _frame(12.0, columns=(SYMBOLS[0],)),
    )
    inf_avg = _frame(10.5)
    inf_avg.iloc[-1, -1] = np.inf
    _write_one(matrix_root, intraday_matrix_name("avgprice", 6), inf_avg)

    report = validate_required_matrices(matrix_root=matrix_root)
    codes = _codes(report)

    assert report["status"] == "FAIL"
    assert "ohlc_order" in codes
    assert "amount_negative" in codes
    assert "avgprice_nonpositive" in codes
    assert "avgprice_missing_positive_amount" in codes
    assert "inf_present" in codes
    assert "slot_axis_mismatch" in codes
    assert "field_axis_mismatch" in codes


def test_required_contract_is_exactly_eight_plus_six_times_eight():
    assert len(DAILY_MATRICES) == 8
    assert len(INTRADAY_FIELDS) == 6
    assert len(INTRADAY_MATRICES) == 48
    assert len(REQUIRED_MATRICES) == 56
    assert len(set(REQUIRED_MATRICES)) == 56

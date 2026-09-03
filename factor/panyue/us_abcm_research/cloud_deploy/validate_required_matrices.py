"""US ABCM 0.3.35 清洗全收益 OHLCV + direct OHLC4 + 官方 calendar 的定向 DQ 门。

只通过 ``quant_core.matrix.store`` 识别并分年读取 matrix；raw 日历事实由 FMP
管线自身 verify 门负责。本脚本不修改 ``.data``，JSON/Markdown 报告只能原子写入
项目 ``logs/`` 下。
正式训练默认执行截至 2026-08-25 的全水位扫描；2019-only 诊断训练可显式使用
SPEC 0.3.17 冻结的 2019 截止日与 session 数。``--years`` 仅供抽样诊断，不能通过训练门。
"""

from __future__ import annotations

import argparse
import json
import os
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from quant_core.matrix import store
from factor.panyue.us_abcm_research.exploration import factor_r1 as FM

ROOT = Path(__file__).resolve().parents[4]
DEFAULT_MATRIX_ROOT = ROOT / ".data" / "matrix"
DEFAULT_REPORT_ROOT = ROOT / "logs" / "dq_reports" / "dq"

REQUIRED_START = pd.Timestamp("2006-01-04")
REQUIRED_THROUGH = pd.Timestamp("2026-08-25")
CALENDAR_RANGE_START = pd.Timestamp("2006-01-01")
REQUIRED_YEARS = tuple(range(REQUIRED_START.year, REQUIRED_THROUGH.year + 1))
EXPECTED_REQUIRED_SESSIONS = 5_192
DIAGNOSTIC_2019_THROUGH = pd.Timestamp("2019-12-31")
DIAGNOSTIC_2019_SESSIONS = 3_522
MIN_DAILY_CROSS_SECTION = 30
SCALER_REF_END = pd.Timestamp("2019-01-01")
DAILY_SCALER_LOOKBACK = 30
WEEKLY_SCALER_LOOKBACK = 150
SCALER_LOOKBACK = WEEKLY_SCALER_LOOKBACK
MIN_SCALER_COMPLETE_WINDOWS = 50

# SPEC 0.3.35: 物理输入矩阵一律经 factor_r1 常量引用, 不在本脚本二次硬编码 —— 旧版
# 抄了一份 *_cash_total_return_adj / volume_actual 名字, 数据合约迁到自建清洗链后
# 本门校验的矩阵与训练实际消费的矩阵脱钩 (旧链健康则门形同虚设; 旧链清理则整链在
# 数据门就挂)。引用 FM 常量后, 合约再变本门自动跟随。
MATRICES = {
    "open": FM.MX_OPEN,
    "high": FM.MX_HIGH,
    "low": FM.MX_LOW,
    "close": FM.MX_CLOSE,
    "volume": FM.MX_VOLUME,
}
CALENDAR_MATRIX = "fmp_us_all_market_trading_calendar_1d_is_open"
REQUIRED_MATRICES = tuple(MATRICES.values())
ALL_REQUIRED_MATRICES = (CALENDAR_MATRIX, *REQUIRED_MATRICES)
MATRIX_ROLES = {"calendar": CALENDAR_MATRIX, **MATRICES}
FEATURE_FIELDS = ("open", "high", "low", "close", "volume", "ohlc4")
PRICE_FIELDS = ("open", "high", "low", "close", "ohlc4")
PHYSICAL_INPUT_FIELDS = tuple(MATRICES)


RESEARCH_EXCLUDED_SYMBOLS = FM.RESEARCH_EXCLUDED_SYMBOLS
RESEARCH_UNIVERSE_POLICY_ID = FM.RESEARCH_UNIVERSE_POLICY_ID
@dataclass(frozen=True)
class Finding:
    severity: str
    code: str
    matrix: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MatrixSource:
    name: str
    matrix_dir: Path
    years: tuple[int, ...]
    coverage_start: pd.Timestamp | None
    watermark: pd.Timestamp | None


@dataclass
class MatrixState:
    name: str
    present: bool = False
    file_count: int = 0
    coverage_start: str | None = None
    watermark: str | None = None
    scanned_years: set[int] = field(default_factory=set)
    row_count: int = 0
    cell_count: int = 0
    finite_count: int = 0
    inf_count: int = 0
    duplicate_index_count: int = 0
    duplicate_column_count: int = 0
    non_numeric_column_count: int = 0
    read_errors: list[str] = field(default_factory=list)
    index_keys: set[str] = field(default_factory=set, repr=False)
    columns: set[str] = field(default_factory=set, repr=False)

    def public_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "present": self.present,
            "file_count": self.file_count,
            "coverage_start": self.coverage_start,
            "watermark": self.watermark,
            "scanned_years": sorted(self.scanned_years),
            "row_count": self.row_count,
            "column_count": len(self.columns),
            "cell_count": self.cell_count,
            "finite_count": self.finite_count,
            "inf_count": self.inf_count,
            "duplicate_index_count": self.duplicate_index_count,
            "duplicate_column_count": self.duplicate_column_count,
            "non_numeric_column_count": self.non_numeric_column_count,
            "read_errors": list(self.read_errors),
        }


def _date_text(value: pd.Timestamp | None) -> str | None:
    if value is None:
        return None
    return pd.Timestamp(value).normalize().strftime("%Y-%m-%d")


def _parse_years(value: str | None) -> set[int] | None:
    if value is None or not value.strip():
        return None
    years: set[int] = set()
    for token in value.split(","):
        token = token.strip()
        if not token:
            continue
        if "-" in token:
            lo_text, hi_text = token.split("-", 1)
            lo, hi = int(lo_text), int(hi_text)
            if hi < lo:
                raise ValueError(f"年份区间逆序: {token}")
            years.update(range(lo, hi + 1))
        else:
            years.add(int(token))
    if any(year < 1900 or year > 2200 for year in years):
        raise ValueError(f"年份超出合理范围: {sorted(years)}")
    return years


def _index_key(value: Any) -> str:
    if isinstance(value, tuple):
        return "\x1f".join(_index_key(item) for item in value)
    try:
        timestamp = pd.Timestamp(value)
    except (TypeError, ValueError):
        return str(value)
    return "NaT" if pd.isna(timestamp) else str(timestamp.value)


def _md_sections(matrix_root: Path, name: str) -> tuple[bool, list[int]]:
    path = store.md_path(matrix_root, name)
    if not path.is_file():
        return False, [1, 2, 3, 4]
    text = path.read_text(encoding="utf-8")
    missing = [
        section
        for section in range(1, 5)
        if re.search(rf"^##\s+{section}\.", text, flags=re.MULTILINE) is None
    ]
    return True, missing


def _prepare_source(
    matrix_root: Path,
    name: str,
    state: MatrixState,
    findings: list[Finding],
    *,
    required_through: pd.Timestamp,
) -> MatrixSource | None:
    md_exists, missing_sections = _md_sections(matrix_root, name)
    if not md_exists or missing_sections:
        findings.append(
            Finding(
                "error",
                "md_section_missing",
                name,
                "matrix metadata 缺失或四节契约不完整",
                {"md_exists": md_exists, "missing_sections": missing_sections},
            )
        )

    matrix_dir = store.matrix_dir(matrix_root, name)
    files = tuple(store.list_data_files(matrix_dir))
    if not files:
        legacy = matrix_root / f"{name}.parquet"
        details = {"matrix_dir": str(matrix_dir)}
        if legacy.is_file():
            details["legacy_file"] = str(legacy)
            details["reason"] = "训练门要求当前 canonical store 目录布局"
        findings.append(Finding("error", "missing_or_legacy", name, "matrix store 目录不存在", details))
        return None

    state.present = True
    state.file_count = len(files)
    try:
        coverage_start = store.coverage_start(matrix_dir)
        watermark = store.watermark(matrix_dir)
    except Exception as exc:  # noqa: BLE001 - footer 损坏必须转为结构 finding
        coverage_start = None
        watermark = None
        state.read_errors.append(f"footer: {type(exc).__name__}: {exc}")
        findings.append(
            Finding(
                "error",
                "footer_read_error",
                name,
                "无法从 matrix store/footer 读取覆盖范围",
                {"exception": state.read_errors[-1]},
            )
        )

    state.coverage_start = _date_text(coverage_start)
    state.watermark = _date_text(watermark)
    if coverage_start is None or watermark is None:
        findings.append(
            Finding(
                "error",
                "coverage_unknown",
                name,
                "matrix 覆盖起止无法确定",
                {"start": state.coverage_start, "end": state.watermark},
            )
        )
    elif coverage_start > REQUIRED_START or watermark < required_through:
        findings.append(
            Finding(
                "error",
                "coverage_insufficient",
                name,
                "matrix 覆盖不满足 US ABCM r3 训练窗口",
                {
                    "actual_start": state.coverage_start,
                    "actual_end": state.watermark,
                    "required_start_lte": _date_text(REQUIRED_START),
                    "required_end_gte": _date_text(required_through),
                },
            )
        )
    elif required_through < REQUIRED_THROUGH and watermark < REQUIRED_THROUGH:
        findings.append(
            Finding(
                "warning",
                "post_scope_watermark_stale",
                name,
                "matrix 已满足 2019 诊断范围，但尚未达到默认正式数据门的最新水位",
                {
                    "actual_end": state.watermark,
                    "diagnostic_required_end": _date_text(required_through),
                    "formal_required_end": _date_text(REQUIRED_THROUGH),
                },
            )
        )

    years = tuple(
        sorted(
            {
                int(path.stem[:4])
                for path in files
                if path.stem != store.NAT_DAY and path.stem[:4].isdigit()
            }
        )
    )
    return MatrixSource(name, matrix_dir, years, coverage_start, watermark)


def _read_year(source: MatrixSource, year: int) -> pd.DataFrame:
    return store.read_between(
        source.matrix_dir,
        pd.Timestamp(year=year, month=1, day=1),
        pd.Timestamp(year=year, month=12, day=31),
    )


def _update_state(state: MatrixState, frame: pd.DataFrame, year: int) -> None:
    state.scanned_years.add(year)
    state.row_count += len(frame)
    state.cell_count += int(frame.shape[0] * frame.shape[1])
    state.columns.update(str(column) for column in frame.columns)

    duplicate_rows = int(frame.index.duplicated(keep=False).sum())
    keys = {_index_key(value) for value in frame.index.tolist()}
    state.duplicate_index_count += duplicate_rows + len(state.index_keys.intersection(keys))
    state.index_keys.update(keys)
    state.duplicate_column_count += int(frame.columns.duplicated(keep=False).sum())

    numeric = frame.select_dtypes(include=[np.number])
    state.non_numeric_column_count += int(frame.shape[1] - numeric.shape[1])
    if not numeric.empty:
        values = numeric.to_numpy(copy=False)
        state.finite_count += int(np.isfinite(values).sum())
        state.inf_count += int(np.isinf(values).sum())


def _check_index_contract(
    name: str,
    frame: pd.DataFrame,
    year: int,
    findings: list[Finding],
) -> None:
    if not isinstance(frame.index, pd.MultiIndex) or frame.index.nlevels != 2:
        findings.append(
            Finding(
                "error",
                "index_contract",
                name,
                "日频 FMP matrix 必须使用 MultiIndex(ann_date, biz_date)",
                {"year": year, "index_type": type(frame.index).__name__, "names": list(frame.index.names)},
            )
        )
        return
    if list(frame.index.names) != ["ann_date", "biz_date"]:
        findings.append(
            Finding(
                "error",
                "index_names",
                name,
                "双 index 名称必须为 ann_date/biz_date",
                {"year": year, "actual": list(frame.index.names)},
            )
        )
    ann = pd.DatetimeIndex(pd.to_datetime(frame.index.get_level_values(0), errors="coerce"))
    biz = pd.DatetimeIndex(pd.to_datetime(frame.index.get_level_values(1), errors="coerce"))
    nat_count = int(ann.isna().sum() + biz.isna().sum())
    unequal_count = int((ann != biz).sum())
    if nat_count or unequal_count:
        findings.append(
            Finding(
                "error",
                "daily_index_semantics",
                name,
                "FMP 日频直达 matrix 必须满足 ann_date == biz_date 且均非 NaT",
                {"year": year, "nat_count": nat_count, "unequal_count": unequal_count},
            )
        )


def _common_arrays(left: pd.DataFrame, right: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    common_index = left.index.intersection(right.index)
    common_columns = left.columns.intersection(right.columns)
    if common_index.empty or common_columns.empty:
        return np.empty((0, 0)), np.empty((0, 0))
    return (
        left.loc[common_index, common_columns].to_numpy(dtype=np.float64, copy=False),
        right.loc[common_index, common_columns].to_numpy(dtype=np.float64, copy=False),
    )


def _relation_violations(
    left: pd.DataFrame,
    right: pd.DataFrame,
    relation: str,
) -> tuple[int, int]:
    lhs, rhs = _common_arrays(left, right)
    if lhs.size == 0:
        return 0, 0
    valid = np.isfinite(lhs) & np.isfinite(rhs)
    if relation == "ge":
        bad = valid & (lhs + 1e-7 < rhs)
    elif relation == "le":
        bad = valid & (lhs > rhs + 1e-7)
    else:
        raise ValueError(relation)
    return int(bad.sum()), int(valid.sum())


def _unary_violations(frame: pd.DataFrame, relation: str) -> tuple[int, int]:
    values = frame.to_numpy(dtype=np.float64, copy=False)
    valid = np.isfinite(values)
    if relation == "positive":
        bad = valid & (values <= 0)
    elif relation == "nonnegative":
        bad = valid & (values < 0)
    else:
        raise ValueError(relation)
    return int(bad.sum()), int(valid.sum())


def _contract_slice(
    frame: pd.DataFrame,
    *,
    required_through: pd.Timestamp,
) -> pd.DataFrame:
    """只保留正式 session 计数/轴门范围，允许 calendar 水位高于行情。"""
    if not isinstance(frame.index, pd.MultiIndex) or frame.index.nlevels != 2:
        return frame
    dates = pd.DatetimeIndex(
        pd.to_datetime(frame.index.get_level_values("biz_date"), errors="coerce")
    )
    keep = (dates >= CALENDAR_RANGE_START) & (dates <= required_through)
    return frame.loc[keep]



def _apply_research_universe_policy(
    field_name: str,
    frame: pd.DataFrame,
    year: int,
    observations: list[dict[str, Any]],
) -> pd.DataFrame:
    """Filter only the US ABCM working view; source matrix state stays untouched."""
    if field_name == "calendar" or frame.empty:
        return frame
    keep = np.asarray(
        [not FM.is_research_excluded_symbol(column) for column in frame.columns],
        dtype=bool,
    )
    if keep.all():
        return frame
    excluded = frame.loc[:, ~keep]
    numeric = excluded.select_dtypes(include=[np.number])
    finite_cells = 0
    fp32_overflow_cells = 0
    if not numeric.empty:
        values = numeric.to_numpy(dtype=np.float64, copy=False)
        finite = np.isfinite(values)
        with np.errstate(over="ignore", invalid="ignore"):
            finite32 = np.isfinite(values.astype(np.float32))
        finite_cells = int(finite.sum())
        fp32_overflow_cells = int((finite & ~finite32).sum())
    observed = FM.research_excluded_symbols_present(excluded.columns)
    observations.append(
        {
            "year": int(year),
            "field": field_name,
            "matrix": MATRICES[field_name],
            "symbols": list(observed),
            "filtered_columns": int(excluded.shape[1]),
            "filtered_rows": int(excluded.shape[0]),
            "filtered_cells": int(excluded.shape[0] * excluded.shape[1]),
            "finite_cells": finite_cells,
            "fp32_overflow_cells": fp32_overflow_cells,
        }
    )
    result = frame.loc[:, keep]
    FM.validate_research_symbol_axis(result.columns)
    return result
def _check_calendar_contract(
    calendar: pd.DataFrame | None,
    year: int,
    findings: list[Finding],
) -> None:
    if calendar is None or calendar.empty:
        return
    if list(calendar.columns.astype(str)) != ["us"]:
        findings.append(
            Finding(
                "error",
                "calendar_columns",
                CALENDAR_MATRIX,
                "官方 calendar matrix 必须且只能有 us 列",
                {"year": year, "columns": [str(value) for value in calendar.columns]},
            )
        )
    numeric = calendar.select_dtypes(include=[np.number])
    if numeric.shape != calendar.shape:
        findings.append(
            Finding(
                "error",
                "calendar_non_numeric",
                CALENDAR_MATRIX,
                "官方 calendar matrix 值必须为数值 1.0",
                {"year": year},
            )
        )
        return
    values = numeric.to_numpy(dtype=np.float64, copy=False)
    invalid = ~np.isfinite(values) | ~np.isclose(values, 1.0, rtol=0.0, atol=0.0)
    if invalid.any():
        findings.append(
            Finding(
                "error",
                "calendar_value",
                CALENDAR_MATRIX,
                "官方 calendar matrix 每个 session 必须精确标记为 1.0",
                {"year": year, "invalid_cells": int(invalid.sum())},
            )
        )

    if isinstance(calendar.index, pd.MultiIndex) and calendar.index.nlevels == 2:
        dates = pd.DatetimeIndex(
            pd.to_datetime(calendar.index.get_level_values("biz_date"), errors="coerce")
        )
        weekend = dates.dayofweek >= 5
        if weekend.any():
            findings.append(
                Finding(
                    "error",
                    "official_calendar_weekend",
                    CALENDAR_MATRIX,
                    "官方 calendar matrix 不得包含周末",
                    {
                        "year": year,
                        "count": int(weekend.sum()),
                        "samples": [_date_text(value) for value in dates[weekend][:12]],
                    },
                )
            )


def _check_axis_contract(
    frames: dict[str, pd.DataFrame],
    year: int,
    findings: list[Finding],
) -> None:
    calendar = frames.get("calendar")
    close = frames.get("close")
    if calendar is None or calendar.empty or close is None or close.empty:
        return
    for field_name in MATRICES:
        candidate = frames.get(field_name)
        if candidate is None or candidate.empty:
            continue
        if not calendar.index.equals(candidate.index):
            findings.append(
                Finding(
                    "error",
                    "official_calendar_axis_mismatch",
                    MATRICES[field_name],
                    f"{field_name} index 必须精确等于官方 calendar session 轴",
                    {
                        "year": year,
                        "calendar_rows": len(calendar.index),
                        "candidate_rows": len(candidate.index),
                        "missing_sessions": len(calendar.index.difference(candidate.index)),
                        "extra_dates": len(candidate.index.difference(calendar.index)),
                    },
                )
            )
    for field_name in MATRICES:
        if field_name == "close":
            continue
        candidate = frames.get(field_name)
        if candidate is None or candidate.empty:
            continue
        if not close.index.equals(candidate.index) or not close.columns.equals(candidate.columns):
            findings.append(
                Finding(
                    "error",
                    "active_matrix_axis_mismatch",
                    MATRICES[field_name],
                    f"{field_name} 与 close 的 index/columns 必须完全一致",
                    {
                        "year": year,
                        "close_shape": list(close.shape),
                        "candidate_shape": list(candidate.shape),
                        "index_equal": close.index.equals(candidate.index),
                        "columns_equal": close.columns.equals(candidate.columns),
                    },
                )
            )

def _aligned_training_arrays(
    frames: dict[str, pd.DataFrame],
) -> tuple[pd.DatetimeIndex, pd.Index, dict[str, np.ndarray]] | None:
    """Align five physical matrices to close and derive direct OHLC4 in memory."""
    close = frames.get("close")
    if close is None or close.empty:
        return None
    if not isinstance(close.index, pd.MultiIndex) or close.index.nlevels != 2:
        return None
    if close.index.has_duplicates or close.columns.has_duplicates:
        return None

    dates = pd.DatetimeIndex(
        pd.to_datetime(close.index.get_level_values(1), errors="coerce")
    )
    if dates.isna().any():
        return None

    arrays: dict[str, np.ndarray] = {}
    for field_name in PHYSICAL_INPUT_FIELDS:
        frame = frames.get(field_name)
        if frame is None or frame.empty:
            return None
        if frame.index.has_duplicates or frame.columns.has_duplicates:
            return None
        try:
            aligned = frame.reindex(index=close.index, columns=close.columns)
            arrays[field_name] = aligned.to_numpy(dtype=np.float64, copy=False)
        except (KeyError, TypeError, ValueError):
            return None
    arrays["ohlc4"] = (
        arrays["open"] + arrays["high"] + arrays["low"] + arrays["close"]
    ) / 4.0
    return dates, close.columns, arrays

def _training_joint_finite(
    arrays: dict[str, np.ndarray],
) -> tuple[np.ndarray, np.ndarray]:
    """返回六通道 finite 与仅在候选终点使用的 close 有效掩码。"""
    joint = np.ones_like(arrays["close"], dtype=bool)
    with np.errstate(over="ignore", invalid="ignore"):
        for field_name in FEATURE_FIELDS:
            joint &= np.isfinite(arrays[field_name].astype(np.float32))
        close32 = arrays["close"].astype(np.float32)
    endpoint_close = np.isfinite(close32) & (np.abs(close32) > 1e-8)
    return joint, endpoint_close


def _check_daily_finite_contract(
    frames: dict[str, pd.DataFrame],
    year: int,
    findings: list[Finding],
) -> tuple[
    dict[str, Any] | None,
    tuple[pd.DataFrame, pd.DataFrame] | None,
]:
    """检查 close 主轴上的逐日 finite 横截面，并返回 scaler 输入联合掩码。"""
    aligned = _aligned_training_arrays(frames)
    if aligned is None:
        return None, None
    dates, columns, arrays = aligned
    joint, endpoint_close = _training_joint_finite(arrays)
    counts = {
        field_name: np.isfinite(values).sum(axis=1).astype(np.int64)
        for field_name, values in arrays.items()
    }
    joint_counts = joint.sum(axis=1).astype(np.int64)
    below_min = joint_counts < MIN_DAILY_CROSS_SECTION
    for field_counts in counts.values():
        below_min |= field_counts < MIN_DAILY_CROSS_SECTION

    weekend = dates.dayofweek >= 5
    if weekend.any():
        positions = np.flatnonzero(weekend)
        findings.append(
            Finding(
                "error",
                "weekend_date_present",
                MATRICES["close"],
                "close 主轴含周末日期，违反官方 calendar session 轴",
                {
                    "year": year,
                    "count": int(len(positions)),
                    "calendar_basis": CALENDAR_MATRIX,
                    "samples": [
                        {
                            "date": _date_text(dates[position]),
                            "weekday": dates[position].day_name(),
                        }
                        for position in positions[:12]
                    ],
                },
            )
        )

    if below_min.any():
        positions = np.flatnonzero(below_min)
        examples: list[dict[str, Any]] = []
        for position in positions[:12]:
            finite_symbols = [
                str(symbol) for symbol in columns[np.flatnonzero(joint[position])[:10]]
            ]
            examples.append(
                {
                    "date": _date_text(dates[position]),
                    "field_counts": {
                        field_name: int(field_counts[position])
                        for field_name, field_counts in counts.items()
                    },
                    "joint_count": int(joint_counts[position]),
                    "joint_symbol_sample": finite_symbols,
                }
            )
        findings.append(
            Finding(
                "error",
                "daily_cross_section_below_min",
                "US ABCM 0.3.35 [open,high,low,close,volume,ohlc4] ex-ATRI",
                "at least one physical/derived field or the six-field joint cross-section is below minimum",
                {
                    "year": year,
                    "minimum_required": MIN_DAILY_CROSS_SECTION,
                    "affected_dates": int(len(positions)),
                    "examples": examples,
                },
            )
        )

    profile = {
        "year": year,
        "evaluated_dates": int(len(dates)),
        "calendar_basis": CALENDAR_MATRIX,
        "weekend_dates": int(weekend.sum()),
        "weekend_date_list": [_date_text(date) for date in dates[weekend]],
        "below_min_dates": int(below_min.sum()),
        "below_min_date_list": [_date_text(date) for date in dates[below_min]],
        "field_min_finite": {
            field_name: int(field_counts.min())
            for field_name, field_counts in counts.items()
        },
        "field_max_finite": {
            field_name: int(field_counts.max())
            for field_name, field_counts in counts.items()
        },
        "joint_min_finite": int(joint_counts.min()),
        "joint_max_finite": int(joint_counts.max()),
    }
    joint_frame = pd.DataFrame(joint, index=dates, columns=columns, dtype=bool)
    endpoint_frame = pd.DataFrame(endpoint_close, index=dates, columns=columns, dtype=bool)
    return profile, (joint_frame, endpoint_frame)


def _pre2019_window_feasibility(
    masks_by_year: dict[int, tuple[pd.DataFrame, pd.DataFrame]],
    findings: list[Finding],
) -> dict[str, Any]:
    """分别验证 daily 30 与 weekly 150 行完整 stock-date 窗口。"""
    required_years = tuple(year for year in REQUIRED_YEARS if year < SCALER_REF_END.year)
    missing_years = sorted(set(required_years).difference(masks_by_year))
    base = {
        "anchor_end_exclusive": _date_text(SCALER_REF_END),
        "minimum_required_samples": MIN_SCALER_COMPLETE_WINDOWS,
        "evaluated_years": sorted(masks_by_year),
        "missing_years": missing_years,
    }
    if missing_years:
        failed_path = {
            **base,
            "status": "FAIL",
            "anchor_rows": 0,
            "candidate_endpoints": 0,
            "complete_window_samples_total": 0,
            "peak_complete_symbols": 0,
            "first_feasible_date": None,
            "last_feasible_date": None,
        }
        findings.append(
            Finding(
                "error",
                "pre2019_anchor_rows_insufficient",
                "6-channel scaler input",
                "scaler anchor 所需年份未全部形成可评估的联合 finite mask",
                {"missing_years": missing_years, "required_years": list(required_years)},
            )
        )
        daily = {**failed_path, "lookback_rows": DAILY_SCALER_LOOKBACK}
        weekly = {**failed_path, "lookback_rows": WEEKLY_SCALER_LOOKBACK}
        return {**weekly, "by_path": {"daily": daily, "weekly": weekly}}

    combined_joint = pd.concat(
        [masks_by_year[year][0] for year in required_years],
        axis=0,
        join="outer",
        sort=False,
    ).fillna(False)
    combined_endpoint = pd.concat(
        [masks_by_year[year][1] for year in required_years],
        axis=0,
        join="outer",
        sort=False,
    ).fillna(False)
    combined_joint = combined_joint.loc[
        combined_joint.index < SCALER_REF_END
    ].sort_index().astype(bool)
    combined_endpoint = combined_endpoint.reindex(
        index=combined_joint.index,
        columns=combined_joint.columns,
        fill_value=False,
    ).astype(bool)
    values = combined_joint.to_numpy(dtype=bool, copy=False)
    endpoint_values = combined_endpoint.to_numpy(dtype=bool, copy=False)
    anchor_rows = len(combined_joint)

    def evaluate(path: str, lookback: int) -> dict[str, Any]:
        candidate_endpoints = max(anchor_rows - lookback, 0)
        if anchor_rows <= lookback:
            report = {
                **base,
                "path": path,
                "lookback_rows": lookback,
                "status": "FAIL",
                "anchor_rows": anchor_rows,
                "candidate_endpoints": candidate_endpoints,
                "complete_window_samples_total": 0,
                "peak_complete_symbols": 0,
                "first_feasible_date": None,
                "last_feasible_date": None,
            }
            findings.append(
                Finding(
                    "error",
                    f"pre2019_{path}_anchor_rows_insufficient",
                    "6-channel scaler input",
                    f"{path} scaler anchor 至少需要 {lookback + 1} 个日期行",
                    {"anchor_rows": anchor_rows, "minimum_rows": lookback + 1},
                )
            )
            return report

        streak = np.zeros(values.shape[1], dtype=np.int32)
        complete_total = 0
        peak_complete = 0
        first_feasible: str | None = None
        last_feasible: str | None = None
        for position, row in enumerate(values):
            streak[row] += 1
            streak[~row] = 0
            if position < lookback:
                continue
            complete = (streak >= lookback) & endpoint_values[position]
            complete_symbols = int(complete.sum())
            complete_total += complete_symbols
            peak_complete = max(peak_complete, complete_symbols)
            if complete_symbols:
                date_text = _date_text(combined_joint.index[position])
                first_feasible = first_feasible or date_text
                last_feasible = date_text

        status = "PASS" if complete_total >= MIN_SCALER_COMPLETE_WINDOWS else "FAIL"
        report = {
            **base,
            "path": path,
            "lookback_rows": lookback,
            "status": status,
            "anchor_rows": anchor_rows,
            "candidate_endpoints": candidate_endpoints,
            "complete_window_samples_total": complete_total,
            "peak_complete_symbols": peak_complete,
            "first_feasible_date": first_feasible,
            "last_feasible_date": last_feasible,
        }
        if status == "FAIL":
            code = (
                "pre2019_joint_window_insufficient"
                if path == "weekly"
                else "pre2019_daily_joint_window_insufficient"
            )
            findings.append(
                Finding(
                    "error",
                    code,
                    "6-channel scaler input",
                    f"<2019 六通道 {lookback} 日完整 stock-date 窗口不足 scaler 下限",
                    {
                        "path": path,
                        "complete_window_samples_total": complete_total,
                        "minimum_required_samples": MIN_SCALER_COMPLETE_WINDOWS,
                        "peak_complete_symbols": peak_complete,
                        "candidate_endpoints": candidate_endpoints,
                    },
                )
            )
        return report

    daily = evaluate("daily", DAILY_SCALER_LOOKBACK)
    weekly = evaluate("weekly", WEEKLY_SCALER_LOOKBACK)
    return {
        **weekly,
        "status": "PASS" if daily["status"] == weekly["status"] == "PASS" else "FAIL",
        "by_path": {"daily": daily, "weekly": weekly},
    }


def _check_value_contract(
    frames: dict[str, pd.DataFrame],
    year: int,
    findings: list[Finding],
) -> None:
    # Training and checkpoints are fp32. A float64-finite provider value that
    # becomes +/-inf on cast must fail before pack construction, even when the
    # remaining daily cross-section is still wider than MIN_CROSS_SECTION.
    for field_name in PHYSICAL_INPUT_FIELDS:
        frame = frames.get(field_name)
        if frame is None or frame.empty:
            continue
        numeric = frame.select_dtypes(include=[np.number])
        if numeric.empty:
            continue
        values = numeric.to_numpy(dtype=np.float64, copy=False)
        with np.errstate(over="ignore", invalid="ignore"):
            values32 = values.astype(np.float32)
        overflow = np.isfinite(values) & ~np.isfinite(values32)
        if overflow.any():
            row_pos, col_pos = np.nonzero(overflow)
            samples = []
            for row, col in zip(row_pos[:8], col_pos[:8], strict=False):
                index_value = numeric.index[row]
                biz_date = index_value[1] if isinstance(index_value, tuple) else index_value
                samples.append(
                    {
                        "date": _date_text(biz_date),
                        "symbol": str(numeric.columns[col]),
                        "value": float(values[row, col]),
                    }
                )
            findings.append(
                Finding(
                    "error",
                    "fp32_overflow",
                    MATRICES[field_name],
                    f"{field_name} contains finite values that overflow training fp32",
                    {
                        "year": year,
                        "count": int(overflow.sum()),
                        "affected_symbol_count": int(len(np.unique(col_pos))),
                        "samples": samples,
                    },
                )
            )

    for field_name in ("open", "high", "low", "close"):
        frame = frames.get(field_name)
        if frame is None or frame.empty:
            continue
        bad, checked = _unary_violations(frame, "positive")
        if bad:
            findings.append(
                Finding(
                    "error",
                    "price_nonpositive",
                    MATRICES[field_name],
                    f"{field_name} finite prices must be strictly positive",
                    {"year": year, "count": bad, "checked": checked},
                )
            )

    volume = frames.get("volume")
    if volume is not None and not volume.empty:
        bad, checked = _unary_violations(volume, "nonnegative")
        if bad:
            findings.append(
                Finding(
                    "error",
                    "volume_negative",
                    MATRICES["volume"],
                    "finite actual volume must be nonnegative",
                    {"year": year, "count": bad, "checked": checked},
                )
            )

    relations = (
        ("high", "open", "ge", "high>=open"),
        ("high", "close", "ge", "high>=close"),
        ("high", "low", "ge", "high>=low"),
        ("low", "open", "le", "low<=open"),
        ("low", "close", "le", "low<=close"),
    )
    for left, right, relation, label in relations:
        if left not in frames or right not in frames:
            continue
        bad, checked = _relation_violations(frames[left], frames[right], relation)
        if bad:
            findings.append(
                Finding(
                    "error",
                    "ohlc_order",
                    f"{MATRICES[left]} / {MATRICES[right]}",
                    f"OHLC ordering violates {label}",
                    {"year": year, "relation": label, "count": bad, "checked": checked},
                )
            )

def _check_direct_ohlc4_contract(
    frames: dict[str, pd.DataFrame],
    year: int,
    findings: list[Finding],
) -> None:
    """Assert direct OHLC4 depends only on same-day adjusted OHLC, not volume."""
    aligned = _aligned_training_arrays(frames)
    if aligned is None:
        return
    _, _, arrays = aligned
    expected = (
        arrays["open"] + arrays["high"] + arrays["low"] + arrays["close"]
    ) / 4.0
    actual = arrays["ohlc4"]
    finite_ohlc = (
        np.isfinite(arrays["open"])
        & np.isfinite(arrays["high"])
        & np.isfinite(arrays["low"])
        & np.isfinite(arrays["close"])
    )
    mismatch = finite_ohlc & (
        ~np.isfinite(actual)
        | ~np.isclose(actual, expected, rtol=0.0, atol=0.0, equal_nan=False)
    )
    zero_volume = finite_ohlc & np.isfinite(arrays["volume"]) & (arrays["volume"] == 0)
    zero_volume_bad = zero_volume & ~np.isfinite(actual)
    if mismatch.any() or zero_volume_bad.any():
        findings.append(
            Finding(
                "error",
                "direct_ohlc4_formula_mismatch",
                "derived:ohlc4",
                "ohlc4 must equal the same-day adjusted OHLC arithmetic mean",
                {
                    "year": year,
                    "formula_mismatches": int(mismatch.sum()),
                    "zero_volume_invalid_ohlc4": int(zero_volume_bad.sum()),
                },
            )
        )

def _finalize_state(state: MatrixState, findings: list[Finding]) -> None:
    if not state.present:
        return
    if state.read_errors:
        findings.append(
            Finding("error", "read_error", state.name, "matrix 分年读取失败", {"errors": state.read_errors})
        )
    if state.row_count == 0 or not state.columns:
        findings.append(
            Finding(
                "error",
                "shape_empty",
                state.name,
                "matrix 全量扫描结果为空",
                {"rows": state.row_count, "columns": len(state.columns)},
            )
        )
    elif state.finite_count == 0:
        findings.append(
            Finding(
                "error",
                "finite_values_empty",
                state.name,
                "matrix 全量扫描没有任何有限数值",
                {"cells": state.cell_count},
            )
        )
    for code, count, message in (
        ("inf_present", state.inf_count, "matrix 含正/负无穷值"),
        ("duplicate_index", state.duplicate_index_count, "matrix index 含重复键"),
        ("duplicate_columns", state.duplicate_column_count, "matrix columns 含重复股票"),
        ("non_numeric", state.non_numeric_column_count, "matrix 含非数值 value 列"),
    ):
        if count:
            findings.append(Finding("error", code, state.name, message, {"count": count}))


def _resolve_gate_contract(
    required_through: str | pd.Timestamp | None,
    expected_required_sessions: int | None,
) -> tuple[pd.Timestamp, int, str]:
    """Resolve either the formal gate or the single frozen 2019 diagnostic gate."""
    if required_through is None and expected_required_sessions is None:
        return REQUIRED_THROUGH, EXPECTED_REQUIRED_SESSIONS, "formal"
    if required_through is None or expected_required_sessions is None:
        raise ValueError(
            "--required-through 与 --expected-required-sessions 必须同时提供"
        )
    resolved_through = pd.Timestamp(required_through).normalize()
    resolved_sessions = int(expected_required_sessions)
    if pd.isna(resolved_through):
        raise ValueError("required_through 不能是 NaT")
    if (
        resolved_through != DIAGNOSTIC_2019_THROUGH
        or resolved_sessions != DIAGNOSTIC_2019_SESSIONS
    ):
        raise ValueError(
            "自定义数据门仅允许 SPEC 0.3.17 冻结的 "
            f"{_date_text(DIAGNOSTIC_2019_THROUGH)} / "
            f"{DIAGNOSTIC_2019_SESSIONS} sessions"
        )
    return resolved_through, resolved_sessions, "diagnostic_2019"


def validate_required_matrices(
    *,
    matrix_root: str | Path = DEFAULT_MATRIX_ROOT,
    scan_years: Iterable[int] | None = None,
    generated_at: datetime | None = None,
    required_through: str | pd.Timestamp | None = None,
    expected_required_sessions: int | None = None,
) -> dict[str, Any]:
    """Scan five physical OHLCV matrices plus one supporting calendar."""
    matrix_root = Path(matrix_root)
    gate_through, gate_sessions, gate_profile = _resolve_gate_contract(
        required_through,
        expected_required_sessions,
    )
    required_years = tuple(range(REQUIRED_START.year, gate_through.year + 1))
    requested_years = None if scan_years is None else {int(year) for year in scan_years}
    complete_scan = requested_years is None
    findings: list[Finding] = []
    cross_section_by_year: list[dict[str, Any]] = []
    pre2019_masks: dict[int, tuple[pd.DataFrame, pd.DataFrame]] = {}
    calendar_session_dates: list[pd.DatetimeIndex] = []
    exclusion_observations: list[dict[str, Any]] = []
    states = {name: MatrixState(name=name) for name in ALL_REQUIRED_MATRICES}
    sources = {
        name: _prepare_source(
            matrix_root,
            name,
            states[name],
            findings,
            required_through=gate_through,
        )
        for name in ALL_REQUIRED_MATRICES
    }

    year_contract = set(required_years if complete_scan else requested_years or ())
    for name, source in sources.items():
        if source is None:
            continue
        missing_years = sorted(year_contract.difference(source.years))
        if missing_years:
            findings.append(
                Finding(
                    "error",
                    "required_year_missing",
                    name,
                    "matrix 缺失训练门要求的整年分区",
                    {"missing_years": missing_years},
                )
            )

    # 只扫描本次契约年份。源可额外保留 2005 等历史分区，但不得污染训练门。
    years = sorted(year_contract)

    for year in years:
        frames: dict[str, pd.DataFrame] = {}
        for field_name, name in MATRIX_ROLES.items():
            source = sources[name]
            if source is None or year not in source.years:
                continue
            try:
                full_frame = _read_year(source, year)
            except Exception as exc:  # noqa: BLE001 - 读取错误必须收敛为 DQ finding
                states[name].read_errors.append(f"{year}: {type(exc).__name__}: {exc}")
                continue
            _update_state(states[name], full_frame, year)
            frame = _contract_slice(full_frame, required_through=gate_through)
            frame = _apply_research_universe_policy(field_name, frame, year, exclusion_observations)
            if frame.empty:
                findings.append(
                    Finding(
                        "error",
                        "required_year_empty" if year in year_contract else "year_empty",
                        name,
                        "matrix 年分区存在但读取结果为空",
                        {"year": year},
                    )
                )
            _check_index_contract(name, frame, year, findings)
            frames[field_name] = frame
        _check_calendar_contract(frames.get("calendar"), year, findings)
        calendar = frames.get("calendar")
        if (
            calendar is not None
            and not calendar.empty
            and isinstance(calendar.index, pd.MultiIndex)
            and calendar.index.nlevels == 2
        ):
            calendar_session_dates.append(
                pd.DatetimeIndex(calendar.index.get_level_values("biz_date"))
            )
        _check_axis_contract(frames, year, findings)
        _check_value_contract(frames, year, findings)
        _check_direct_ohlc4_contract(frames, year, findings)
        if year in year_contract:
            profile, scaler_masks = _check_daily_finite_contract(frames, year, findings)
            if profile is not None:
                cross_section_by_year.append(profile)
            if complete_scan and year < SCALER_REF_END.year and scaler_masks is not None:
                pre2019_masks[year] = scaler_masks
        del frames

    for state in states.values():
        _finalize_state(state, findings)

    if complete_scan:
        official_dates = (
            pd.DatetimeIndex(np.concatenate([values.to_numpy() for values in calendar_session_dates]))
            if calendar_session_dates
            else pd.DatetimeIndex([])
        )
        official_dates = official_dates.drop_duplicates().sort_values()
        # Extra history before the research coverage gate is allowed.  The
        # The fixed session contract applies only to this gate interval, not
        # to every earlier row retained by the source matrix.
        official_dates = official_dates[
            (official_dates >= REQUIRED_START)
            & (official_dates <= gate_through)
        ]
        if len(official_dates) != gate_sessions:
            findings.append(
                Finding(
                    "error",
                    "official_session_count",
                    CALENDAR_MATRIX,
                    "正式范围官方 session 数量不等于方案 1 固定门",
                    {
                        "range_start": _date_text(REQUIRED_START),
                        "range_end": _date_text(gate_through),
                        "expected": gate_sessions,
                        "actual": len(official_dates),
                        "actual_start": _date_text(official_dates.min()) if len(official_dates) else None,
                        "actual_end": _date_text(official_dates.max()) if len(official_dates) else None,
                    },
                )
            )
        pre2019_feasibility = _pre2019_window_feasibility(pre2019_masks, findings)
    else:
        pre2019_feasibility = {
            "status": "NOT_EVALUATED",
            "reason": "sampled scan cannot evaluate or pass the formal scaler gate",
            "anchor_end_exclusive": _date_text(SCALER_REF_END),
            "lookback_rows": SCALER_LOOKBACK,
            "minimum_required_samples": MIN_SCALER_COMPLETE_WINDOWS,
            "by_path": {
                "daily": {
                    "status": "NOT_EVALUATED",
                    "lookback_rows": DAILY_SCALER_LOOKBACK,
                },
                "weekly": {
                    "status": "NOT_EVALUATED",
                    "lookback_rows": WEEKLY_SCALER_LOOKBACK,
                },
            },
        }

    error_count = sum(finding.severity == "error" for finding in findings)
    passed = error_count == 0
    gate_passed = passed and complete_scan
    generated = generated_at or datetime.now().astimezone()
    status = "PASS" if gate_passed else ("SAMPLED_PASS" if passed else "FAIL")
    observed_symbols = sorted({
        symbol
        for observation in exclusion_observations
        for symbol in observation["symbols"]
    })
    research_universe_policy = {
        "id": RESEARCH_UNIVERSE_POLICY_ID,
        "configured_excluded_symbols": list(RESEARCH_EXCLUDED_SYMBOLS),
        "observed_excluded_symbols": observed_symbols,
        "scope": "us_abcm_research_pack_scaler_train_serving_formal",
        "raw_matrix_mutation": False,
        "filter_stage": "after source-state scan and contract slice; before research DQ",
        "observation_count": len(exclusion_observations),
        "filtered_cells": sum(item["filtered_cells"] for item in exclusion_observations),
        "finite_cells": sum(item["finite_cells"] for item in exclusion_observations),
        "fp32_overflow_cells": sum(item["fp32_overflow_cells"] for item in exclusion_observations),
        "observations": exclusion_observations,
    }
    return {
        "schema_version": 6,
        "check": "us_abcm_0314_ohlcv_direct_ohlc4_ex_atri_with_official_calendar",
        "generated_at": generated.isoformat(),
        "status": status,
        "passed": passed,
        "sample_checks_passed": passed,
        "feature_gate_passed": gate_passed,
        "training_gate_passed": gate_passed,
        "gate_profile": gate_profile,
        "complete_scan": complete_scan,
        "scan_years": None if requested_years is None else sorted(requested_years),
        "matrix_root": str(matrix_root.resolve()),
        "reader": "quant_core.matrix.store.read_between",
        "requirements": {
            "matrix_count": len(ALL_REQUIRED_MATRICES),
            "physical_input_matrix_count": len(REQUIRED_MATRICES),
            "model_feature_count": len(FEATURE_FIELDS),
            "derived_feature_count": 1,
            "training_input_matrix_count": len(REQUIRED_MATRICES),
            "support_calendar_matrix": CALENDAR_MATRIX,
            "coverage_start_lte": _date_text(REQUIRED_START),
            "watermark_gte": _date_text(gate_through),
            "required_years": list(required_years),
            "index": "MultiIndex(ann_date,biz_date), ann_date==biz_date",
            "calendar_basis": "FMP NASDAQ/NYSE/AMEX official session union",
            "calendar_range_start": _date_text(CALENDAR_RANGE_START),
            "expected_calendar_sessions": gate_sessions,
            "minimum_daily_cross_section": MIN_DAILY_CROSS_SECTION,
            "scaler_anchor_end_exclusive": _date_text(SCALER_REF_END),
            "daily_scaler_lookback_rows": DAILY_SCALER_LOOKBACK,
            "weekly_scaler_lookback_rows": WEEKLY_SCALER_LOOKBACK,
            "scaler_lookback_rows": SCALER_LOOKBACK,
            "minimum_scaler_complete_windows": MIN_SCALER_COMPLETE_WINDOWS,
            "research_universe_policy_id": RESEARCH_UNIVERSE_POLICY_ID,
            "research_excluded_symbols": list(RESEARCH_EXCLUDED_SYMBOLS),
            "research_exclusion_before_value_checks": True,
            "value_checks": [
                "finite values contain no +/-inf",
                "after research exclusion, every float64-finite physical input remains finite after fp32 cast",
                "each physical matrix contains finite values",
                "five physical inputs exactly align to adjusted close/calendar axes",
                "six-field joint mask has >=30 finite symbols per date",
                f"official calendar contains no weekend and exactly {gate_sessions} required sessions",
                "adjusted OHLC > 0 and high/low ordering is valid",
                "actual volume >= 0",
                "ohlc4 = (open+high+low+close)/4 exactly",
                "zero volume does not invalidate finite direct ohlc4",
                "daily/weekly pre-2019 complete-window gates pass",
            ]
        },
        "summary": {
            "errors": error_count,
            "findings": len(findings),
            "matrices_present": sum(state.present for state in states.values()),
            "matrices_nonempty": sum(state.row_count > 0 for state in states.values()),
            "research_filtered_cells": research_universe_policy["filtered_cells"],
        },
        "findings": [asdict(finding) for finding in findings],
        "matrices": [states[name].public_dict() for name in ALL_REQUIRED_MATRICES],
        "research_universe_policy": research_universe_policy,
        "daily_cross_section_by_year": cross_section_by_year,
        "pre2019_window_feasibility": pre2019_feasibility,
    }


def _md_escape(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(report: dict[str, Any]) -> str:
    verdict = "通过" if report["feature_gate_passed"] else "未通过"
    scan_label = "全水位" if report["complete_scan"] else f"抽样年 {report['scan_years']}"
    feasibility = report["pre2019_window_feasibility"]
    universe_policy = report["research_universe_policy"]
    low_cross_section_dates = sum(
        item["below_min_dates"] for item in report["daily_cross_section_by_year"]
    )
    weekend_dates = sum(
        item["weekend_dates"] for item in report["daily_cross_section_by_year"]
    )
    lines = [
        "# US ABCM 0.3.14 OHLCV + direct OHLC4 matrix DQ",
        "",
        f"- 结论: **{report['status']} / 当前特征完成门{verdict}**",
        f"- 生成时间: {report['generated_at']}",
        f"- matrix root: `{report['matrix_root']}`",
        f"- 扫描: {scan_label}",
        f"- 数据门 profile: `{report['gate_profile']}`",
        f"- 覆盖硬门: 起点 <= {report['requirements']['coverage_start_lte']}; "
        f"水位 >= {report['requirements']['watermark_gte']}",
        "",
        "## 摘要",
        "",
        "| 指标 | 值 |",
        "|---|---:|",
        f"| 要求 matrix | {report['requirements']['matrix_count']} |",
        f"| physical input matrix | {report['requirements']['training_input_matrix_count']} |",
        f"| model features | {report['requirements']['model_feature_count']} |",
        f"| 官方 session 固定门 | {report['requirements']['expected_calendar_sessions']} |",
        f"| 已存在 | {report['summary']['matrices_present']} |",
        f"| 非空 | {report['summary']['matrices_nonempty']} |",
        f"| 低于最小横截面的日期 | {low_cross_section_dates} |",
        f"| 周末日期 | {weekend_dates} |",
        f"| research 排除标的 | {', '.join(universe_policy['configured_excluded_symbols'])} |",
        f"| 本次观察到排除标的 | {', '.join(universe_policy['observed_excluded_symbols']) or '-'} |",
        f"| 从研究工作副本过滤的 cells | {universe_policy['filtered_cells']} |",
        f"| pre-2019 完整窗 | {feasibility.get('complete_window_samples_total', '-')} |",
        f"| daily 30日完整窗 | {feasibility.get('by_path', {}).get('daily', {}).get('complete_window_samples_total', '-')} |",
        f"| weekly 150日完整窗 | {feasibility.get('by_path', {}).get('weekly', {}).get('complete_window_samples_total', '-')} |",
        f"| scaler 窗口门 | {feasibility['status']} |",
        f"| error | {report['summary']['errors']} |",
        f"| findings | {report['summary']['findings']} |",
        "",
        "## 问题清单",
        "",
    ]
    if report["findings"]:
        lines.extend(["| 级别 | code | matrix/范围 | 说明 |", "|---|---|---|---|"])
        for finding in report["findings"]:
            lines.append(
                f"| {_md_escape(finding['severity'])} | {_md_escape(finding['code'])} | "
                f"{_md_escape(finding['matrix'])} | {_md_escape(finding['message'])} |"
            )
    else:
        lines.append("无。")

    lines.extend(
        [
            "",
            "## Research universe 过滤审计",
            "",
            f"- policy: `{universe_policy['id']}`",
            f"- 配置排除: `{universe_policy['configured_excluded_symbols']}`",
            f"- raw/matrix 修改: `{universe_policy['raw_matrix_mutation']}`",
            f"- 过滤阶段: {universe_policy['filter_stage']}",
            f"- 被过滤有限值: {universe_policy['finite_cells']}; "
            f"其中若转 fp32 会溢出: {universe_policy['fp32_overflow_cells']}",
            "",
        ]
    )
    if universe_policy["observations"]:
        lines.extend(["| 年 | 字段 | matrix | symbols | cells | fp32 overflow |", "|---:|---|---|---|---:|---:|"])
        for item in universe_policy["observations"]:
            lines.append(
                f"| {item['year']} | {_md_escape(item['field'])} | "
                f"{_md_escape(item['matrix'])} | {_md_escape(item['symbols'])} | "
                f"{item['filtered_cells']} | {item['fp32_overflow_cells']} |"
            )
    else:
        lines.append("本次扫描的 matrix 工作视图未观察到配置排除标的。")

    lines.extend(
        [
            "",
            "## Matrix 扫描摘要",
            "",
            "| matrix | files | 覆盖 | rows | cols | cells | finite | inf | dup-index | dup-cols | non-numeric |",
            "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for item in report["matrices"]:
        coverage = f"{item['coverage_start'] or '-'} → {item['watermark'] or '-'}"
        lines.append(
            f"| {_md_escape(item['name'])} | {item['file_count']} | {coverage} | "
            f"{item['row_count']} | {item['column_count']} | {item['cell_count']} | "
            f"{item['finite_count']} | {item['inf_count']} | "
            f"{item['duplicate_index_count']} | {item['duplicate_column_count']} | "
            f"{item['non_numeric_column_count']} |"
        )
    lines.extend(
        [
            "",
            "> 抽样模式只用于诊断，`SAMPLED_PASS` 不等于当前特征完成门通过；正式完成门必须无 `--years` 全量扫描。",
            "",
        ]
    )
    return "\n".join(lines)


def _ensure_logs_report_root(report_root: Path) -> Path:
    logs_root = (ROOT / "logs").resolve()
    resolved = report_root.resolve()
    if resolved != logs_root and logs_root not in resolved.parents:
        raise ValueError(f"DQ 报告只能写入项目 logs/: {resolved}")
    return resolved


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    tmp.write_bytes(payload)
    os.replace(tmp, path)


def write_reports(
    report: dict[str, Any],
    *,
    report_root: str | Path = DEFAULT_REPORT_ROOT,
) -> tuple[Path, Path]:
    report_root = _ensure_logs_report_root(Path(report_root))
    timestamp = pd.Timestamp(report["generated_at"]).strftime("%Y%m%d_%H%M%S")
    mode = "full" if report["complete_scan"] else "sample"
    stem = f"{mode}_us_abcm_r3_required_matrices_{timestamp}"
    json_path = report_root / f"{stem}.json"
    md_path = report_root / f"{stem}.md"
    json_payload = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    md_payload = render_markdown(report).encode("utf-8")
    _atomic_write(json_path, json_payload)
    _atomic_write(md_path, md_payload)
    return json_path, md_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="US ABCM 0.3.35 清洗全收益 OHLCV + direct OHLC4 + 官方 calendar matrix DQ")
    parser.add_argument("--matrix-root", type=Path, default=DEFAULT_MATRIX_ROOT)
    parser.add_argument("--report-root", type=Path, default=DEFAULT_REPORT_ROOT)
    parser.add_argument(
        "--years",
        help="诊断抽样年，如 2006,2016,2026 或 2005-2007；指定后不能通过训练门",
    )
    parser.add_argument(
        "--required-through",
        help="仅允许 SPEC 0.3.17 冻结的 2019-12-31 诊断截止日；须与 session 数同时提供",
    )
    parser.add_argument(
        "--expected-required-sessions",
        type=int,
        help="仅允许 SPEC 0.3.17 冻结的 3522；须与诊断截止日同时提供",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    years = _parse_years(args.years)
    report = validate_required_matrices(
        matrix_root=args.matrix_root,
        scan_years=years,
        required_through=args.required_through,
        expected_required_sessions=args.expected_required_sessions,
    )
    json_path, md_path = write_reports(report, report_root=args.report_root)
    print(
        json.dumps(
            {
                "status": report["status"],
                "training_gate_passed": report["training_gate_passed"],
                "errors": report["summary"]["errors"],
                "json": str(json_path),
                "markdown": str(md_path),
            },
            ensure_ascii=False,
        )
    )
    return 0 if report["training_gate_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

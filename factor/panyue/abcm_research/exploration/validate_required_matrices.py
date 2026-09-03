"""ABCM faithful r3 训练前 8+48 matrix 定向 DQ/align 门。

默认对 56 个实际消费 matrix 做全水位分年扫描，只通过
``quant_core.matrix.store`` / ``MatrixAdapter`` 识别和读取 matrix，不直读
raw，不同时加载 48 个全量宽表。报告仅写入 gitignored
``logs/dq_reports/dq/``。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import warnings
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter, store

ROOT = Path(__file__).resolve().parents[4]
DEFAULT_MATRIX_ROOT = ROOT / ".data" / "matrix"
DEFAULT_REPORT_ROOT = ROOT / "logs" / "dq_reports" / "dq"

REQUIRED_START = pd.Timestamp("2006-01-04")
REQUIRED_THROUGH = pd.Timestamp("2026-01-01")
INTRADAY_FIELDS = ("high", "open", "low", "close", "amount", "avgprice")

DAILY_MATRICES = (
    "ricequant_cn_eq_stock_quote_1d_high",
    "ricequant_cn_eq_stock_quote_1d_open",
    "ricequant_cn_eq_stock_quote_1d_low",
    "ricequant_cn_eq_stock_quote_1d_close",
    "ricequant_cn_eq_stock_quote_1d_adj_factor",
    "ricequant_cn_eq_stock_quote_1d_total_turnover",
    "ricequant_cn_eq_stock_quote_1d_volume",
    "ricequant_cn_eq_stock_shares_1d_circulation_a",
)


def intraday_matrix_name(field_name: str, slot: int) -> str:
    return f"ricequant_cn_cs_quote_30m_{field_name}_slot{slot}"


INTRADAY_MATRICES = tuple(intraday_matrix_name(field_name, slot) for field_name in INTRADAY_FIELDS for slot in range(8))
REQUIRED_MATRICES = DAILY_MATRICES + INTRADAY_MATRICES


@dataclass(frozen=True)
class Finding:
    severity: str
    code: str
    matrix: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class _MatrixSource:
    name: str
    matrix_dir: Path
    files: tuple[Path, ...]
    years: tuple[int, ...]
    coverage_start: pd.Timestamp | None
    watermark: pd.Timestamp | None
    storage_mode: str = "partitioned"
    legacy_path: Path | None = None


@dataclass
class _MatrixState:
    name: str
    group: str
    present: bool = False
    storage_mode: str = "missing"
    file_count: int = 0
    coverage_start: str | None = None
    watermark: str | None = None
    scanned_years: set[int] = field(default_factory=set)
    row_count: int = 0
    cell_count: int = 0
    inf_count: int = 0
    duplicate_index_count: int = 0
    read_errors: list[str] = field(default_factory=list)
    index_keys: set[str] = field(default_factory=set, repr=False)
    columns: set[str] = field(default_factory=set, repr=False)

    def public_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "group": self.group,
            "present": self.present,
            "storage_mode": self.storage_mode,
            "file_count": self.file_count,
            "coverage_start": self.coverage_start,
            "watermark": self.watermark,
            "scanned_years": sorted(self.scanned_years),
            "row_count": self.row_count,
            "column_count": len(self.columns),
            "cell_count": self.cell_count,
            "inf_count": self.inf_count,
            "duplicate_index_count": self.duplicate_index_count,
            "read_errors": list(self.read_errors),
        }


def _date_text(value: pd.Timestamp | None) -> str | None:
    return None if value is None else pd.Timestamp(value).normalize().strftime("%Y-%m-%d")


def _index_key(value: Any) -> str:
    if isinstance(value, tuple):
        return "\x1f".join(_index_key(item) for item in value)
    try:
        ts = pd.Timestamp(value)
    except (TypeError, ValueError):
        return str(value)
    return "NaT" if pd.isna(ts) else str(ts.value)


def _index_keys(index: pd.Index) -> set[str]:
    return {_index_key(value) for value in index.tolist()}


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


def _md_sections(matrix_root: Path, name: str) -> tuple[bool, list[int]]:
    path = store.md_path(matrix_root, name)
    if not path.is_file():
        return False, [1, 2, 3, 4]
    text = path.read_text(encoding="utf-8")
    missing = [section for section in range(1, 5) if re.search(rf"^##\s+{section}\.", text, flags=re.MULTILINE) is None]
    return True, missing


def _prepare_source(
    matrix_root: Path,
    name: str,
    state: _MatrixState,
    findings: list[Finding],
) -> _MatrixSource | None:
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
        if legacy.is_file():
            # 与 train_r2 data-preflight / MatrixAdapter 保持兼容：共享池内
            # 合法 legacy 单文件不强制迁移或重建。值检查阶段仅
            # 经 MatrixAdapter 整体读一次，再在内存中分年扫描。
            state.present = True
            state.storage_mode = "legacy"
            state.file_count = 1
            return _MatrixSource(
                name=name,
                matrix_dir=matrix_dir,
                files=(legacy,),
                years=(),
                coverage_start=None,
                watermark=None,
                storage_mode="legacy",
                legacy_path=legacy,
            )
        findings.append(Finding("error", "missing", name, "matrix 数据不存在"))
        return None

    state.present = True
    state.storage_mode = "partitioned"
    state.file_count = len(files)
    years = tuple(
        sorted({int(path.stem[:4]) for path in files if path.stem != store.NAT_DAY and path.stem[:4].isdigit()})
    )
    try:
        coverage_start = store.coverage_start(matrix_dir)
        watermark = store.watermark(matrix_dir)
    except Exception as exc:  # footer 损坏必须 fail-closed
        coverage_start = None
        watermark = None
        state.read_errors.append(f"{type(exc).__name__}: {exc}")
        findings.append(
            Finding(
                "error",
                "read_error",
                name,
                "无法从 matrix store/footer 读取覆盖范围",
                {"exception": state.read_errors[-1]},
            )
        )
    state.coverage_start = _date_text(coverage_start)
    state.watermark = _date_text(watermark)

    _check_coverage(state, coverage_start, watermark, findings)
    return _MatrixSource(name, matrix_dir, files, years, coverage_start, watermark)


def _check_coverage(
    state: _MatrixState,
    coverage_start: pd.Timestamp | None,
    watermark: pd.Timestamp | None,
    findings: list[Finding],
) -> None:
    state.coverage_start = _date_text(coverage_start)
    state.watermark = _date_text(watermark)
    if coverage_start is None or watermark is None:
        findings.append(
            Finding(
                "error",
                "coverage_insufficient",
                state.name,
                "matrix 覆盖起止无法确定",
                {"start": state.coverage_start, "end": state.watermark},
            )
        )
    elif coverage_start > REQUIRED_START or watermark < REQUIRED_THROUGH:
        findings.append(
            Finding(
                "error",
                "coverage_insufficient",
                state.name,
                "matrix 覆盖不满足 faithful 训练窗口",
                {
                    "actual_start": _date_text(coverage_start),
                    "actual_end": _date_text(watermark),
                    "required_start_lte": _date_text(REQUIRED_START),
                    "required_end_gte": _date_text(REQUIRED_THROUGH),
                },
            )
        )


def _frame_axis_dates(frame: pd.DataFrame) -> pd.DatetimeIndex:
    values = frame.index.get_level_values(0) if isinstance(frame.index, pd.MultiIndex) else frame.index
    return pd.DatetimeIndex(pd.to_datetime(values, errors="coerce"))


def _load_legacy_frame(
    adapter: MatrixAdapter,
    source: _MatrixSource,
    state: _MatrixState,
    findings: list[Finding],
) -> pd.DataFrame | None:
    """legacy 单文件只读一次，保留双 index 以检查重复键。"""
    # 对本定向门，legacy 是已确认的合法共享布局；只压制
    # MatrixAdapter 的布局迁移提示，其他 warning 照常显示。
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message=r"\[matrix_query\].*旧单文件布局",
            category=DeprecationWarning,
        )
        try:
            frame = adapter.get_matrix(source.name, keep_ann=True, warn_stale=False)
        except ValueError as exc:
            # 早期单 index 行情 matrix 不支持 keep_ann，退回普通消费视图。
            if "keep_ann=True 要求" not in str(exc):
                state.read_errors.append(f"legacy: {type(exc).__name__}: {exc}")
                return None
            try:
                frame = adapter.get_matrix(source.name, warn_stale=False)
            except Exception as fallback_exc:  # noqa: BLE001 - 报告数据损坏而非吞掉
                state.read_errors.append(f"legacy: {type(fallback_exc).__name__}: {fallback_exc}")
                return None
        except Exception as exc:  # noqa: BLE001 - DQ 必须把读取异常收敛为 finding
            state.read_errors.append(f"legacy: {type(exc).__name__}: {exc}")
            return None

    dates = _frame_axis_dates(frame)
    valid_dates = dates[~dates.isna()]
    coverage_start = None if valid_dates.empty else pd.Timestamp(valid_dates.min()).normalize()
    watermark = None if valid_dates.empty else pd.Timestamp(valid_dates.max()).normalize()
    source.coverage_start = coverage_start
    source.watermark = watermark
    source.years = tuple(sorted(set(int(year) for year in valid_dates.year)))
    _check_coverage(state, coverage_start, watermark, findings)
    return frame


def _slice_frame_year(frame: pd.DataFrame, year: int) -> pd.DataFrame:
    dates = _frame_axis_dates(frame)
    return frame.loc[dates.year == year]


def _selected_years(source: _MatrixSource, requested: set[int] | None) -> tuple[int, ...]:
    if requested is None:
        return source.years
    return tuple(year for year in source.years if year in requested)


def _read_year(source: _MatrixSource, year: int) -> pd.DataFrame:
    return store.read_between(
        source.matrix_dir,
        pd.Timestamp(year=year, month=1, day=1),
        pd.Timestamp(year=year, month=12, day=31),
    )


def _update_state(state: _MatrixState, frame: pd.DataFrame, year: int) -> None:
    state.scanned_years.add(year)
    state.row_count += len(frame)
    state.cell_count += int(frame.shape[0] * frame.shape[1])
    state.columns.update(str(column) for column in frame.columns)

    duplicate_rows = int(frame.index.duplicated(keep=False).sum())
    keys = _index_keys(frame.index)
    cross_chunk_duplicates = len(state.index_keys.intersection(keys))
    state.duplicate_index_count += duplicate_rows + cross_chunk_duplicates
    state.index_keys.update(keys)

    numeric = frame.select_dtypes(include=[np.number])
    if not numeric.empty:
        state.inf_count += int(np.isinf(numeric.to_numpy(copy=False)).sum())


def _finalize_state(state: _MatrixState, findings: list[Finding]) -> None:
    if not state.present:
        return
    if state.read_errors:
        findings.append(
            Finding(
                "error",
                "read_error",
                state.name,
                "matrix 分年读取失败",
                {"errors": state.read_errors},
            )
        )
    if state.row_count == 0 or not state.columns:
        findings.append(
            Finding(
                "error",
                "shape_empty",
                state.name,
                "matrix 扫描结果为空",
                {"rows": state.row_count, "columns": len(state.columns)},
            )
        )
    if state.inf_count:
        findings.append(
            Finding(
                "error",
                "inf_present",
                state.name,
                "matrix 含正/负无穷值",
                {"count": state.inf_count},
            )
        )
    if state.duplicate_index_count:
        findings.append(
            Finding(
                "error",
                "duplicate_index",
                state.name,
                "matrix index 含重复键",
                {"count": state.duplicate_index_count},
            )
        )


def _safe_read_year(
    source: _MatrixSource,
    state: _MatrixState,
    year: int,
) -> pd.DataFrame | None:
    try:
        frame = _read_year(source, year)
    except Exception as exc:
        state.read_errors.append(f"{year}: {type(exc).__name__}: {exc}")
        return None
    _update_state(state, frame, year)
    return frame


def _common_arrays(left: pd.DataFrame, right: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    common_index = left.index.intersection(right.index)
    common_columns = left.columns.intersection(right.columns)
    if common_index.empty or common_columns.empty:
        return np.empty((0, 0)), np.empty((0, 0))
    return (
        left.loc[common_index, common_columns].to_numpy(dtype=np.float64, copy=False),
        right.loc[common_index, common_columns].to_numpy(dtype=np.float64, copy=False),
    )


def _pair_violations(
    left: pd.DataFrame,
    right: pd.DataFrame,
    *,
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


def _unary_nonpositive(frame: pd.DataFrame) -> tuple[int, int]:
    values = frame.to_numpy(dtype=np.float64, copy=False)
    valid = np.isfinite(values)
    return int((valid & (values <= 0)).sum()), int(valid.sum())


def _unary_negative(frame: pd.DataFrame) -> tuple[int, int]:
    values = frame.to_numpy(dtype=np.float64, copy=False)
    valid = np.isfinite(values)
    return int((valid & (values < 0)).sum()), int(valid.sum())


def _check_slot_values(
    frames: dict[str, pd.DataFrame],
    *,
    year: int,
    slot: int,
    findings: list[Finding],
) -> None:
    required = set(INTRADAY_FIELDS)
    if set(frames) != required or any(frame.empty for frame in frames.values()):
        return

    relations = (
        ("high", "open", "ge", "high>=open"),
        ("high", "close", "ge", "high>=close"),
        ("low", "open", "le", "low<=open"),
        ("low", "close", "le", "low<=close"),
    )
    for left, right, relation, label in relations:
        bad, checked = _pair_violations(frames[left], frames[right], relation=relation)
        if bad:
            findings.append(
                Finding(
                    "error",
                    "ohlc_order",
                    f"slot{slot}",
                    f"30m OHLC 顺序违反 {label}",
                    {"year": year, "slot": slot, "relation": label, "count": bad, "checked": checked},
                )
            )

    amount_bad, amount_checked = _unary_negative(frames["amount"])
    if amount_bad:
        findings.append(
            Finding(
                "error",
                "amount_negative",
                intraday_matrix_name("amount", slot),
                "30m amount 存在负值",
                {"year": year, "slot": slot, "count": amount_bad, "checked": amount_checked},
            )
        )

    avg_bad, avg_checked = _unary_nonpositive(frames["avgprice"])
    if avg_bad:
        findings.append(
            Finding(
                "error",
                "avgprice_nonpositive",
                intraday_matrix_name("avgprice", slot),
                "30m avgprice 的有限值必须严格大于 0",
                {"year": year, "slot": slot, "count": avg_bad, "checked": avg_checked},
            )
        )

    amount, avgprice = _common_arrays(frames["amount"], frames["avgprice"])
    if amount.size:
        bad = np.isfinite(amount) & (amount > 0) & np.isnan(avgprice)
        if bad.any():
            findings.append(
                Finding(
                    "error",
                    "avgprice_missing_positive_amount",
                    intraday_matrix_name("avgprice", slot),
                    "slot amount>0 时 avgprice 不得为 NaN；NaN 仅允许零成交语义",
                    {"year": year, "slot": slot, "count": int(bad.sum())},
                )
            )


def _axis_diff(left: _MatrixState, right: _MatrixState) -> dict[str, Any] | None:
    index_only_left = left.index_keys - right.index_keys
    index_only_right = right.index_keys - left.index_keys
    columns_only_left = left.columns - right.columns
    columns_only_right = right.columns - left.columns
    if not (index_only_left or index_only_right or columns_only_left or columns_only_right):
        return None
    return {
        "left": left.name,
        "right": right.name,
        "left_index_count": len(left.index_keys),
        "right_index_count": len(right.index_keys),
        "left_column_count": len(left.columns),
        "right_column_count": len(right.columns),
        "index_only_left_count": len(index_only_left),
        "index_only_right_count": len(index_only_right),
        "columns_only_left_sample": sorted(columns_only_left)[:8],
        "columns_only_right_sample": sorted(columns_only_right)[:8],
    }


def _check_intraday_axes(states: dict[str, _MatrixState], findings: list[Finding]) -> None:
    # 每个字段必须 8 槽齐备，且 slot0..7 的日期轴/股票列一致。
    for field_name in INTRADAY_FIELDS:
        field_states = [states[intraday_matrix_name(field_name, slot)] for slot in range(8)]
        available = [state for state in field_states if state.present and state.row_count > 0]
        if len(available) != 8:
            findings.append(
                Finding(
                    "error",
                    "slot_set_incomplete",
                    field_name,
                    f"intraday 字段 {field_name} 未齐备 8 个 slot",
                    {"available": [state.name for state in available], "expected": 8},
                )
            )
            continue
        reference = field_states[0]
        for candidate in field_states[1:]:
            diff = _axis_diff(reference, candidate)
            if diff is not None:
                findings.append(
                    Finding(
                        "error",
                        "slot_axis_mismatch",
                        candidate.name,
                        f"{field_name} 的 slot 间 index/columns 不一致",
                        diff,
                    )
                )

    # 同一 slot 的 6 字段也必须可逐格对齐；close 作为基准。
    for slot in range(8):
        reference = states[intraday_matrix_name("close", slot)]
        if not reference.present or reference.row_count == 0:
            continue
        for field_name in ("high", "open", "low", "amount", "avgprice"):
            candidate = states[intraday_matrix_name(field_name, slot)]
            if not candidate.present or candidate.row_count == 0:
                continue
            diff = _axis_diff(reference, candidate)
            if diff is not None:
                findings.append(
                    Finding(
                        "error",
                        "field_axis_mismatch",
                        candidate.name,
                        f"slot{slot} 内 {field_name} 与 close 的 index/columns 不一致",
                        diff,
                    )
                )


def validate_required_matrices(
    *,
    matrix_root: str | Path = DEFAULT_MATRIX_ROOT,
    scan_years: Iterable[int] | None = None,
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    """DQ/align 56 个 faithful matrix；返回可直接 JSON 序列化的报告。"""
    matrix_root = Path(matrix_root)
    requested_years = None if scan_years is None else {int(year) for year in scan_years}
    complete_scan = requested_years is None
    # legacy 单文件走 MatrixAdapter 一次性读取；目录式大矩阵
    # 走 store.read_between 分年下推。两条路都与训练消费契约一致。
    adapter = MatrixAdapter(matrix_root)

    findings: list[Finding] = []
    states = {
        name: _MatrixState(name=name, group="daily" if name in DAILY_MATRICES else "intraday")
        for name in REQUIRED_MATRICES
    }
    sources = {name: _prepare_source(matrix_root, name, states[name], findings) for name in REQUIRED_MATRICES}

    # 8 个日频依赖逐 matrix/逐年扫描，峰值仅一个年块。
    for name in DAILY_MATRICES:
        source = sources[name]
        state = states[name]
        if source is None:
            continue
        if source.storage_mode == "legacy":
            legacy_frame = _load_legacy_frame(adapter, source, state, findings)
            if legacy_frame is not None:
                for year in _selected_years(source, requested_years):
                    _update_state(state, _slice_frame_year(legacy_frame, year), year)
                del legacy_frame
        else:
            for year in _selected_years(source, requested_years):
                _safe_read_year(source, state, year)
        _finalize_state(state, findings)

    # 48 个 intraday 按 slot→year 扫描，目录式时每次最多持有
    # 同 slot 6 个年块；legacy 时最多持有同 slot 6 个全量表，
    # 绝不同时加载 48 个全量 matrix。
    for slot in range(8):
        legacy_frames: dict[str, pd.DataFrame] = {}
        slot_years: set[int] = set()
        for field_name in INTRADAY_FIELDS:
            name = intraday_matrix_name(field_name, slot)
            source = sources[name]
            if source is None:
                continue
            if source.storage_mode == "legacy":
                frame = _load_legacy_frame(adapter, source, states[name], findings)
                if frame is not None:
                    legacy_frames[field_name] = frame
            slot_years.update(_selected_years(source, requested_years))

        for year in sorted(slot_years):
            frames: dict[str, pd.DataFrame] = {}
            for field_name in INTRADAY_FIELDS:
                name = intraday_matrix_name(field_name, slot)
                source = sources[name]
                if source is None or year not in _selected_years(source, requested_years):
                    continue
                if source.storage_mode == "legacy":
                    full = legacy_frames.get(field_name)
                    frame = None if full is None else _slice_frame_year(full, year)
                    if frame is not None:
                        _update_state(states[name], frame, year)
                else:
                    frame = _safe_read_year(source, states[name], year)
                if frame is not None:
                    frames[field_name] = frame
            _check_slot_values(frames, year=year, slot=slot, findings=findings)
            del frames
        del legacy_frames
    for name in INTRADAY_MATRICES:
        _finalize_state(states[name], findings)
    _check_intraday_axes(states, findings)

    finding_dicts = [asdict(finding) for finding in findings]
    error_count = sum(finding.severity == "error" for finding in findings)
    passed = error_count == 0
    gate_passed = passed and complete_scan
    generated = generated_at or datetime.now().astimezone()
    status = "PASS" if gate_passed else ("SAMPLED_PASS" if passed else "FAIL")
    return {
        "schema_version": 1,
        "check": "abcm_faithful_required_matrices",
        "generated_at": generated.isoformat(),
        "status": status,
        "passed": passed,
        "training_gate_passed": gate_passed,
        "complete_scan": complete_scan,
        "scan_years": None if requested_years is None else sorted(requested_years),
        "matrix_root": str(matrix_root.resolve()),
        "reader": "quant_core.matrix.store.read_between (MatrixAdapter-compatible root)",
        "requirements": {
            "matrix_count": 56,
            "daily_count": 8,
            "intraday_count": 48,
            "coverage_start_lte": _date_text(REQUIRED_START),
            "watermark_gte": _date_text(REQUIRED_THROUGH),
        },
        "summary": {
            "errors": error_count,
            "findings": len(findings),
            "matrices_present": sum(state.present for state in states.values()),
            "matrices_nonempty": sum(state.row_count > 0 for state in states.values()),
        },
        "findings": finding_dicts,
        "matrices": [states[name].public_dict() for name in REQUIRED_MATRICES],
    }


def _md_escape(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(report: dict[str, Any]) -> str:
    verdict = "通过" if report["training_gate_passed"] else "未通过"
    scan_label = "全水位" if report["complete_scan"] else f"抽样年 {report['scan_years']}"
    lines = [
        "# ABCM faithful r3 训练前 8+48 matrix DQ/align",
        "",
        f"- 结论: **{report['status']} / 训练门{verdict}**",
        f"- 生成时间: {report['generated_at']}",
        f"- matrix root: `{report['matrix_root']}`",
        f"- 扫描: {scan_label}",
        f"- 覆盖硬门: 起点 <= {report['requirements']['coverage_start_lte']}; "
        f"水位 >= {report['requirements']['watermark_gte']}",
        "",
        "## 摘要",
        "",
        "| 指标 | 值 |",
        "|---|---:|",
        f"| 要求 matrix | {report['requirements']['matrix_count']} |",
        f"| 已存在 | {report['summary']['matrices_present']} |",
        f"| 非空 | {report['summary']['matrices_nonempty']} |",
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
            "## Matrix 扫描摘要",
            "",
            "| matrix | 组 | mode | files | 覆盖 | rows | cols | inf | dup |",
            "|---|---|---|---:|---|---:|---:|---:|---:|",
        ]
    )
    for item in report["matrices"]:
        coverage = f"{item['coverage_start'] or '-'} → {item['watermark'] or '-'}"
        lines.append(
            f"| {_md_escape(item['name'])} | {item['group']} | {item['storage_mode']} | "
            f"{item['file_count']} | {coverage} | {item['row_count']} | {item['column_count']} | "
            f"{item['inf_count']} | {item['duplicate_index_count']} |"
        )
    lines.extend(
        [
            "",
            "> 抽样模式只用于诊断，`SAMPLED_PASS` 不等于训练门通过；正式训练必须无 `--years` 全量扫描。",
            "",
        ]
    )
    return "\n".join(lines)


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
    report_root = Path(report_root)
    timestamp = pd.Timestamp(report["generated_at"]).strftime("%Y%m%d_%H%M%S")
    mode = "full" if report["complete_scan"] else "sample"
    stem = f"{mode}_abcm_required_matrices_{timestamp}"
    json_path = report_root / f"{stem}.json"
    md_path = report_root / f"{stem}.md"
    json_payload = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    md_payload = render_markdown(report).encode("utf-8")
    _atomic_write(json_path, json_payload)
    _atomic_write(md_path, md_payload)
    return json_path, md_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ABCM faithful r3 8+48 matrix DQ/align")
    parser.add_argument("--matrix-root", type=Path, default=DEFAULT_MATRIX_ROOT)
    parser.add_argument("--report-root", type=Path, default=DEFAULT_REPORT_ROOT)
    parser.add_argument(
        "--years",
        help="诊断抽样年，如 2006,2016,2026 或 2005-2007；指定后不能通过训练门",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    years = _parse_years(args.years)
    report = validate_required_matrices(matrix_root=args.matrix_root, scan_years=years)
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

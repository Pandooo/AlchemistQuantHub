"""GoGoal 研报事件活动度 temp matrix (owner: legacy_whf_factors_daily, class-base 多产出)。

考证源 (逻辑真搬, 不 import 原脚本): 原
``data/pipeline/sources/gogoal/cn_eq_stock_report_activity/build_report_activity_temp_matrices.py``
(2026-07-03 temp matrix class 化: matrix 去类型区分后 temp 作为多产出 BaseMatrix 类构建;
WHF 旧版滚动唯一研报数/机构数口径逐字节复现 — 交易日历滑窗 unique count + RQ close 活跃 mask)。

产出 (10 = 2 kind × 5 window, temp matrix, owner 可重建, 落 .data/temp_matrix):
- temp_gogoal_cn_eq_stock_report_activity_1d_{organ_num,relative_report_num}_{10,20,25,60,75}d
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.data.adapter.symbol_normalize import normalize_symbol
from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput

_RAW_DIR = ".data/raw/gogoal/report_event"
_CLOSE_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"
_WINDOWS = (10, 20, 25, 60, 75)
_KINDS = ("relative_report_num", "organ_num")
_RAW_COLUMNS = ("report_id", "stock_code", "organ_id", "create_date")
_KIND_KEY_COLUMN = {"relative_report_num": "report_id", "organ_num": "organ_id"}
_OWNER_CODE = "legacy_whf_factors_daily"
_REBUILD_HINT_TMPL = ".venv/bin/python3 -m quant_core.matrix build {name}"


def _matrix_name(kind: str, window: int) -> str:
    return f"temp_gogoal_cn_eq_stock_report_activity_1d_{kind}_{window}d"


def _wind_symbol(value: object) -> str:
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return normalize_symbol(text.zfill(6), "stock")


def _load_raw(raw_dir) -> pd.DataFrame:
    from pathlib import Path

    paths = [p for p in sorted(Path(raw_dir).glob("*.parquet")) if p.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing GoGoal report_event parquet partitions: {raw_dir}")
    frames = [f for f in (pd.read_parquet(p, columns=list(_RAW_COLUMNS)) for p in paths) if not f.empty]
    if not frames:
        return pd.DataFrame(columns=_RAW_COLUMNS)

    raw = pd.concat(frames, ignore_index=True)
    raw["create_date"] = pd.to_datetime(raw["create_date"], errors="coerce").dt.normalize()
    raw["stock_code"] = raw["stock_code"].map(_wind_symbol)
    raw = raw.dropna(subset=["create_date", "stock_code", "report_id", "organ_id"])
    raw = raw[raw["stock_code"].astype(str).str.len().ge(9)]
    raw = raw.sort_values("create_date").reset_index(drop=True)
    return raw


def _prepare_events(
    raw: pd.DataFrame, *, key_col: str, columns: pd.Index
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    column_index = {str(symbol): i for i, symbol in enumerate(columns)}
    events = raw.loc[raw["stock_code"].isin(column_index), ["create_date", "stock_code", key_col]].copy()
    if events.empty:
        return (
            np.array([], dtype="datetime64[ns]"),
            np.array([], dtype=np.int32),
            np.array([], dtype=np.int64),
        )
    events["stock_idx"] = events["stock_code"].map(column_index).astype("int32")
    key_codes, uniques = pd.factorize(events[key_col].astype("string"), sort=False)
    key_base = int(len(uniques) + 1)
    stock_idx = events["stock_idx"].to_numpy(dtype=np.int32)
    pair_id = stock_idx.astype(np.int64) * key_base + key_codes.astype(np.int64)
    dates = events["create_date"].to_numpy(dtype="datetime64[ns]")
    order = np.argsort(dates, kind="mergesort")
    return dates[order], stock_idx[order], pair_id[order]


def _rolling_unique_counts(
    dates: np.ndarray,
    stock_idx: np.ndarray,
    pair_id: np.ndarray,
    *,
    trade_dates: pd.DatetimeIndex,
    active_mask: np.ndarray,
    window: int,
    relative: bool,
) -> pd.DataFrame:
    n_dates = len(trade_dates)
    n_symbols = active_mask.shape[1]
    out = np.zeros((n_dates, n_symbols), dtype=np.float32)
    stock_counts = np.zeros(n_symbols, dtype=np.float32)
    pair_counts: dict[int, int] = {}

    add_pos = 0
    remove_pos = 0
    event_count = len(dates)
    trade_values = trade_dates.to_numpy(dtype="datetime64[ns]")

    for i, trade_date in enumerate(trade_values):
        while add_pos < event_count and dates[add_pos] <= trade_date:
            key = int(pair_id[add_pos])
            stock = int(stock_idx[add_pos])
            previous = pair_counts.get(key, 0)
            if previous == 0:
                stock_counts[stock] += 1.0
            pair_counts[key] = previous + 1
            add_pos += 1

        start_date = trade_values[max(0, i - window + 1)]
        while remove_pos < event_count and dates[remove_pos] < start_date:
            key = int(pair_id[remove_pos])
            stock = int(stock_idx[remove_pos])
            current = pair_counts.get(key, 0)
            if current <= 1:
                pair_counts.pop(key, None)
                stock_counts[stock] -= 1.0
            else:
                pair_counts[key] = current - 1
            remove_pos += 1

        row = stock_counts.copy()
        row[~active_mask[i]] = 0.0
        if relative:
            denom = float(row.sum())
            if denom > 0.0:
                row = row / denom
            else:
                row[:] = 0.0
        out[i] = row

    return pd.DataFrame(out, index=trade_dates)


def _out(name: str, kind: str, window: int) -> MatrixOutput:
    # name 必须是完整字面量 matrix 名 (AST 分派 resolve_matrix_class 读第一个位置参数)
    if kind == "relative_report_num":
        transform = (
            f"WHF legacy relative report count over the latest {window} SHSZ sessions: "
            "filter report_event.create_date in [start,T], drop_duplicates(report_id,stock_code), "
            "count by stock, restrict to RQ-close active symbols, divide by active-universe total."
        )
        derivation = (
            f"count_unique(report_id, stock_code, create_date in last {window} sessions) / "
            "sum_active_stock_counts"
        )
    else:
        transform = (
            f"WHF legacy unique institution count over the latest {window} SHSZ sessions: "
            "filter report_event.create_date in [start,T], drop_duplicates(organ_id,stock_code), "
            "count by stock, restrict to RQ-close active symbols."
        )
        derivation = f"count_unique(organ_id, stock_code, create_date in last {window} sessions)"
    return MatrixOutput(
        matrix_name=name,
        md_overrides={
            "matrix_source": f"GoGoal report_event WHF legacy report activity - {kind}_{window}d",
            "transform_desc": transform,
            "derivation": derivation,
            "rebuild_hint": _REBUILD_HINT_TMPL.format(name=name),
            "extract_snippet": (
                "read all report_event yearly partitions; normalize stock_code to Wind; "
                f"sliding unique-count window={window}, kind={kind}; active universe from "
                f"{_CLOSE_MATRIX}.notna()"
            ),
            "known_limitations": [
                "RQ close 非空列近似旧 zipline ALLSHARE mask；原始 RptForecastSTK 每日快照不可直接消费。",
                "该矩阵是 owner 可重建 temp matrix，不进入基础 matrix catalog。",
                "create_date 落在自然日周末的报告会在下一交易日窗口内按 create_date<=T 进入。",
            ],
        },
    )


class ReportActivityMatrix(BaseMatrix):
    matrix_name = "temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_10d"
    source = "gogoal"
    author = "panyue"
    owner_code = _OWNER_CODE
    rebuild_hint = _REBUILD_HINT_TMPL.format(name="temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_10d")
    matrix_source = "GoGoal report_event WHF legacy report activity (10 产物: 2 kind × 5 window)"
    transform_desc = "WHF legacy 滚动唯一研报数/机构数 (交易日历滑窗 unique count); 各产出见 outputs derivation"
    derivation = "count_unique(organ_id, stock_code, create_date in last 10 sessions)"  # 主产出; 其余见 outputs
    scope = "A 股全市场 GoGoal 研报事件活动度"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "RQ close 非空列近似旧 zipline ALLSHARE mask；原始 RptForecastSTK 每日快照不可直接消费。",
        "该矩阵是 owner 可重建 temp matrix，不进入基础 matrix catalog。",
    )
    dependencies = (
        MatrixDependency(ref=_RAW_DIR, ref_type="raw",
                         fields=("report_id", "stock_code", "organ_id", "create_date")),
        MatrixDependency(ref=_CLOSE_MATRIX, ref_type="matrix"),
    )
    outputs = (
        _out("temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_10d", "organ_num", 10),
        _out("temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_20d", "organ_num", 20),
        _out("temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_25d", "organ_num", 25),
        _out("temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_60d", "organ_num", 60),
        _out("temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_75d", "organ_num", 75),
        _out("temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_10d", "relative_report_num", 10),
        _out("temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_20d", "relative_report_num", 20),
        _out("temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_25d", "relative_report_num", 25),
        _out("temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_60d", "relative_report_num", 60),
        _out("temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_75d", "relative_report_num", 75),
    )

    def build(self, ctx):
        close = ctx.load_matrix(_CLOSE_MATRIX, warn_stale=False)
        close.index = pd.DatetimeIndex(pd.to_datetime(close.index)).normalize()
        close = close.sort_index()
        close = close.loc[~close.index.duplicated(keep="last")]

        raw = _load_raw(ctx.project_root / _RAW_DIR)
        if raw.empty:
            raise ValueError(f"empty raw after load: {_RAW_DIR}")
        first_raw_date = raw["create_date"].min()
        close = close.loc[close.index >= first_raw_date]
        trade_dates = pd.DatetimeIndex(close.index)
        active_mask = close.notna().to_numpy(dtype=bool)
        columns = close.columns

        out: dict[str, pd.DataFrame] = {}
        for kind in _KINDS:
            dates, stock_idx, pair_id = _prepare_events(
                raw, key_col=_KIND_KEY_COLUMN[kind], columns=columns
            )
            for window in _WINDOWS:
                frame = _rolling_unique_counts(
                    dates, stock_idx, pair_id,
                    trade_dates=trade_dates, active_mask=active_mask,
                    window=window, relative=(kind == "relative_report_num"),
                )
                frame.columns = columns
                out[_matrix_name(kind, window)] = frame
        return out

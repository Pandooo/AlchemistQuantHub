"""Build GoGoal stock report activity temp matrices.

The old WHF zipline factors read daily GoGoal RptForecastSTK snapshots and
computed rolling unique report / institution counts.  The original snapshots
are not consumed directly in AQH; this owner pipeline rebuilds equivalent
research-owned temp matrices from landed GoGoal report_event raw partitions.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.data.adapter.symbol_normalize import normalize_symbol
from quant_core.data.matrix import MatrixAdapter, MatrixBuilder


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "gogoal" / "report_event"
MATRIX_ROOT = ROOT / ".data" / "matrix"
TEMP_ROOT = ROOT / ".data" / "temp_matrix"

OWNER_CODE = "legacy_whf_factors_daily"
RESEARCH_PROJECT = "factor/research/panyue/legacy_whf_factors_daily"
REBUILD_HINT = (
    ".venv/bin/python3 "
    "data/pipeline/sources/gogoal/cn_eq_stock_report_activity/"
    "build_report_activity_temp_matrices.py"
)
CLOSE_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"
DEFAULT_WINDOWS = (10, 20, 25, 60, 75)
DEFAULT_KINDS = ("relative_report_num", "organ_num")

RAW_COLUMNS = ("report_id", "stock_code", "organ_id", "create_date")
KIND_KEY_COLUMN = {
    "relative_report_num": "report_id",
    "organ_num": "organ_id",
}


def _raw_paths() -> list[Path]:
    paths = [p for p in sorted(RAW_DIR.glob("*.parquet")) if p.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing GoGoal report_event parquet partitions: {RAW_DIR}")
    return paths


def _matrix_name(kind: str, window: int) -> str:
    return f"temp_gogoal_cn_eq_stock_report_activity_1d_{kind}_{window}d"


def _matrix_exists(kind: str, window: int) -> bool:
    return (TEMP_ROOT / f"{_matrix_name(kind, window)}.parquet").exists()


def _validate_windows(values: Iterable[int]) -> list[int]:
    windows = sorted({int(v) for v in values})
    if not windows or any(v <= 0 for v in windows):
        raise ValueError(f"windows must be positive integers: {windows}")
    return windows


def _validate_kinds(values: Iterable[str]) -> list[str]:
    kinds = list(dict.fromkeys(str(v) for v in values))
    unknown = sorted(set(kinds) - set(DEFAULT_KINDS))
    if unknown:
        raise ValueError(f"unsupported kinds: {unknown}; supported={list(DEFAULT_KINDS)}")
    return kinds


def _wind_symbol(value: object) -> str:
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return normalize_symbol(text.zfill(6), "stock")


def _load_raw() -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in _raw_paths():
        frame = pd.read_parquet(path, columns=list(RAW_COLUMNS))
        if not frame.empty:
            frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=RAW_COLUMNS)

    raw = pd.concat(frames, ignore_index=True)
    raw["create_date"] = pd.to_datetime(raw["create_date"], errors="coerce").dt.normalize()
    raw["stock_code"] = raw["stock_code"].map(_wind_symbol)
    raw = raw.dropna(subset=["create_date", "stock_code", "report_id", "organ_id"])
    raw = raw[raw["stock_code"].astype(str).str.len().ge(9)]
    raw = raw.sort_values("create_date").reset_index(drop=True)
    return raw


def _load_close_panel() -> pd.DataFrame:
    close = MatrixAdapter(MATRIX_ROOT, code_style="wind", auto_update=False).get_matrix(
        CLOSE_MATRIX,
        warn_stale=False,
    )
    close.index = pd.DatetimeIndex(pd.to_datetime(close.index)).normalize()
    close = close.sort_index()
    close = close.loc[~close.index.duplicated(keep="last")]
    return close


def _prepare_events(
    raw: pd.DataFrame,
    *,
    key_col: str,
    columns: pd.Index,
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


def _md_meta(kind: str, window: int, today: str) -> dict[str, object]:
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
        limitation = "RQ close 非空列近似旧 zipline ALLSHARE mask；原始 RptForecastSTK 每日快照不可直接消费。"
    else:
        transform = (
            f"WHF legacy unique institution count over the latest {window} SHSZ sessions: "
            "filter report_event.create_date in [start,T], drop_duplicates(organ_id,stock_code), "
            "count by stock, restrict to RQ-close active symbols."
        )
        derivation = f"count_unique(organ_id, stock_code, create_date in last {window} sessions)"
        limitation = "RQ close 非空列近似旧 zipline ALLSHARE mask；原始 RptForecastSTK 每日快照不可直接消费。"
    return {
        "matrix_source": f"GoGoal report_event WHF legacy report activity - {kind}_{window}d",
        "transform_desc": transform,
        "derivation": derivation,
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "enable legacy_whf_factors_daily report activity factor replication",
        "raw_path": ".data/raw/gogoal/report_event/",
        "raw_fields": list(RAW_COLUMNS),
        "extract_snippet": (
            "read all report_event yearly partitions; normalize stock_code to Wind; "
            f"sliding unique-count window={window}, kind={kind}; active universe from "
            f"{CLOSE_MATRIX}.notna()"
        ),
        "scope": "A 股全市场 GoGoal 研报事件活动度",
        "adjusted": "不复权",
        "frequency": "1d",
        "known_limitations": [
            limitation,
            "该矩阵是 owner 可重建 temp matrix，不进入基础 matrix catalog。",
            "create_date 落在自然日周末的报告会在下一交易日窗口内按 create_date<=T 进入。",
        ],
        "owner_code": OWNER_CODE,
        "research_project": RESEARCH_PROJECT,
        "rebuild_hint": REBUILD_HINT,
        "upstream_matrices": [CLOSE_MATRIX],
    }


def build_summary(windows: list[int], kinds: list[str]) -> dict[str, object]:
    raw = _load_raw()
    close = _load_close_panel()
    dates = raw["create_date"].dropna()
    return {
        "raw_dir": str(RAW_DIR.relative_to(ROOT)),
        "raw_parts": len(_raw_paths()),
        "raw_rows": int(len(raw)),
        "raw_stocks": int(raw["stock_code"].nunique()),
        "raw_date_start": str(dates.min().date()) if not dates.empty else None,
        "raw_date_end": str(dates.max().date()) if not dates.empty else None,
        "calendar_start": str(close.index.min().date()) if len(close.index) else None,
        "calendar_end": str(close.index.max().date()) if len(close.index) else None,
        "symbols": int(len(close.columns)),
        "targets": {
            f"{kind}_{window}d": {
                "matrix": _matrix_name(kind, window),
                "exists": _matrix_exists(kind, window),
                "default_action": "skip_existing" if _matrix_exists(kind, window) else "build",
            }
            for kind in kinds
            for window in windows
        },
    }


def build_matrices(windows: list[int], kinds: list[str], *, force: bool = False) -> list[Path]:
    raw = _load_raw()
    if raw.empty:
        raise ValueError(f"empty raw after load: {RAW_DIR}")
    close = _load_close_panel()
    first_raw_date = raw["create_date"].min()
    close = close.loc[close.index >= first_raw_date]
    trade_dates = pd.DatetimeIndex(close.index)
    active_mask = close.notna().to_numpy(dtype=bool)
    columns = close.columns

    today = datetime.now(UTC).date().isoformat()
    builder = MatrixBuilder(MATRIX_ROOT, temp_matrix_root=TEMP_ROOT)
    paths: list[Path] = []
    prepared: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}

    for kind in kinds:
        key_col = KIND_KEY_COLUMN[kind]
        prepared[kind] = _prepare_events(raw, key_col=key_col, columns=columns)

    for kind in kinds:
        dates, stock_idx, pair_id = prepared[kind]
        for window in windows:
            matrix_name = _matrix_name(kind, window)
            if _matrix_exists(kind, window) and not force:
                print(f"skip existing: {matrix_name}")
                continue
            frame = _rolling_unique_counts(
                dates,
                stock_idx,
                pair_id,
                trade_dates=trade_dates,
                active_mask=active_mask,
                window=window,
                relative=(kind == "relative_report_num"),
            )
            frame.columns = columns
            path = builder.build_temp_frame(
                matrix_df=frame,
                matrix_name=matrix_name,
                md_meta=_md_meta(kind, window, today),
                owner_code=OWNER_CODE,
                rebuild_hint=REBUILD_HINT,
                upstream_matrices=[CLOSE_MATRIX],
                user="agent",
                version="v1",
            )
            paths.append(path)
            non_zero = int((frame.to_numpy(dtype="float32") != 0.0).sum())
            print(f"built: {matrix_name} shape={frame.shape} non_zero={non_zero}")
    return paths


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--windows", nargs="+", type=int, default=list(DEFAULT_WINDOWS))
    parser.add_argument("--kinds", nargs="+", default=list(DEFAULT_KINDS))
    args = parser.parse_args()

    windows = _validate_windows(args.windows)
    kinds = _validate_kinds(args.kinds)
    summary = build_summary(windows, kinds)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.dry_run:
        return
    for path in build_matrices(windows, kinds, force=args.force):
        print(f"wrote: {path}")


if __name__ == "__main__":
    main()

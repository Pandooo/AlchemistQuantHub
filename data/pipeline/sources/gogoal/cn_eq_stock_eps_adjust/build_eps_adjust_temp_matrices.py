"""Build GoGoal stock EPS adjustment temp matrices.

The old WHF PEPS_UP_RATIO_3M factor queried rpt_earnings_adjust directly.
This owner pipeline rebuilds the equivalent daily signal from landed GoGoal
raw partitions and writes a research-owned temp matrix.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.data.adapter.symbol_normalize import normalize_symbol
from quant_core.data.matrix import MatrixAdapter, MatrixBuilder


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "gogoal" / "earnings_adjust"
MATRIX_ROOT = ROOT / ".data" / "matrix"
TEMP_ROOT = ROOT / ".data" / "temp_matrix"

OWNER_CODE = "legacy_whf_factors_daily"
RESEARCH_PROJECT = "factor/research/panyue/legacy_whf_factors_daily"
REBUILD_HINT = (
    ".venv/bin/python3 "
    "data/pipeline/sources/gogoal/cn_eq_stock_eps_adjust/"
    "build_eps_adjust_temp_matrices.py"
)
CLOSE_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"
FIN_PERIOD_MATRIX = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
MATRIX_UP_RATIO = "temp_gogoal_cn_eq_stock_eps_adjust_1d_up_ratio_3m"
WINDOW_SESSIONS = 63

RAW_COLUMNS = (
    "report_id",
    "stock_code",
    "organ_id",
    "report_year",
    "current_create_date",
    "previous_create_date",
    "current_forecast_eps",
    "previous_forecast_eps",
)


def _raw_paths() -> list[Path]:
    paths = [p for p in sorted(RAW_DIR.glob("*.parquet")) if p.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing GoGoal earnings_adjust parquet partitions: {RAW_DIR}")
    return paths


def _wind_symbol(value: object) -> str:
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return normalize_symbol(text.zfill(6), "stock")


def _load_close_panel() -> pd.DataFrame:
    close = MatrixAdapter(MATRIX_ROOT, code_style="wind", auto_update=False).get_matrix(
        CLOSE_MATRIX,
        warn_stale=False,
    )
    close.index = pd.DatetimeIndex(pd.to_datetime(close.index)).normalize()
    close = close.sort_index()
    close = close.loc[~close.index.duplicated(keep="last")]
    return close


def _load_adjust_raw(columns: pd.Index) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in _raw_paths():
        frame = pd.read_parquet(path, columns=list(RAW_COLUMNS))
        if not frame.empty:
            frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=RAW_COLUMNS)

    raw = pd.concat(frames, ignore_index=True)
    raw["current_create_date"] = pd.to_datetime(
        raw["current_create_date"],
        errors="coerce",
    ).dt.normalize()
    raw["previous_create_date"] = pd.to_datetime(
        raw["previous_create_date"],
        errors="coerce",
    ).dt.normalize()
    raw["stock_code_wind"] = raw["stock_code"].map(_wind_symbol)
    column_index = {str(symbol): i for i, symbol in enumerate(columns)}
    raw["stock_idx"] = raw["stock_code_wind"].map(column_index)
    raw = raw.dropna(
        subset=[
            "current_create_date",
            "previous_create_date",
            "stock_idx",
            "report_id",
            "organ_id",
            "report_year",
            "current_forecast_eps",
            "previous_forecast_eps",
        ]
    ).copy()
    raw["stock_idx"] = raw["stock_idx"].astype("int32")
    raw["report_id"] = pd.to_numeric(raw["report_id"], errors="coerce").astype("int64")
    raw["organ_id"] = pd.to_numeric(raw["organ_id"], errors="coerce").astype("int64")
    raw["report_year_end"] = (
        pd.to_numeric(raw["report_year"], errors="coerce").astype("int32") * 10000 + 1231
    )
    raw["current_forecast_eps"] = pd.to_numeric(
        raw["current_forecast_eps"],
        errors="coerce",
    )
    raw["previous_forecast_eps"] = pd.to_numeric(
        raw["previous_forecast_eps"],
        errors="coerce",
    )
    raw = raw.dropna(subset=["current_forecast_eps", "previous_forecast_eps"])
    raw = raw.sort_values("current_create_date").reset_index(drop=True)
    return raw[
        [
            "current_create_date",
            "previous_create_date",
            "stock_idx",
            "report_id",
            "organ_id",
            "report_year_end",
            "current_forecast_eps",
            "previous_forecast_eps",
        ]
    ]


def _load_report_period_values(trade_dates: pd.DatetimeIndex, columns: pd.Index) -> np.ndarray:
    fin_path = MATRIX_ROOT / f"{FIN_PERIOD_MATRIX}.parquet"
    fin = pd.read_parquet(fin_path)
    if not isinstance(fin.index, pd.MultiIndex):
        raise ValueError(f"{FIN_PERIOD_MATRIX} must be MultiIndex(ann_date,biz_date)")
    fin = fin.sort_index(level=["ann_date", "biz_date"])
    ann_dates = pd.DatetimeIndex(
        pd.to_datetime(fin.index.get_level_values("ann_date")).normalize()
    )
    biz_dates = pd.DatetimeIndex(
        pd.to_datetime(fin.index.get_level_values("biz_date")).normalize()
    )
    biz_codes = (
        biz_dates.year.to_numpy(dtype="int32") * 10000
        + biz_dates.month.to_numpy(dtype="int32") * 100
        + biz_dates.day.to_numpy(dtype="int32")
    ).astype("float32")
    values = fin.notna().to_numpy()
    period_values = np.where(values, biz_codes[:, None], np.nan).astype("float32")
    events = pd.DataFrame(period_values, index=ann_dates, columns=fin.columns)
    events = events.groupby(level=0).last()
    full_index = pd.DatetimeIndex(sorted(events.index.union(trade_dates)))
    periods = events.reindex(full_index).ffill().reindex(trade_dates)
    periods = periods.reindex(columns=columns)
    return periods.to_numpy(dtype="float32")


def _compute_up_ratio_frame(
    adjust: pd.DataFrame,
    *,
    trade_dates: pd.DatetimeIndex,
    columns: pd.Index,
    report_period_values: np.ndarray,
) -> pd.DataFrame:
    out = np.full((len(trade_dates), len(columns)), np.nan, dtype="float32")
    adjust_dates = adjust["current_create_date"].to_numpy(dtype="datetime64[ns]")

    for i, trade_date in enumerate(trade_dates):
        start_date = trade_dates[max(0, i - WINDOW_SESSIONS + 1)]
        left = int(np.searchsorted(adjust_dates, np.datetime64(start_date), side="left"))
        right = int(np.searchsorted(adjust_dates, np.datetime64(trade_date), side="right"))
        if right <= left:
            continue
        window = adjust.iloc[left:right]
        stock_idx = window["stock_idx"].to_numpy(dtype="int32")
        latest_period = report_period_values[i, stock_idx]
        report_year_end = window["report_year_end"].to_numpy(dtype="float32")
        keep = np.isfinite(latest_period) & (report_year_end > latest_period)
        if not keep.any():
            continue
        data = window.loc[keep].copy()
        if data.empty:
            continue

        data = data.sort_values(["report_id", "report_year_end"]).drop_duplicates("report_id")
        year_counts = (
            data.groupby(["stock_idx", "report_year_end"], observed=True)
            .size()
            .reset_index(name="report_count")
            .sort_values(["stock_idx", "report_count"])
            .drop_duplicates("stock_idx", keep="last")
        )
        data = data.merge(
            year_counts[["stock_idx", "report_year_end"]],
            on=["stock_idx", "report_year_end"],
            how="inner",
        )
        data = data.sort_values(
            ["stock_idx", "organ_id", "current_create_date", "previous_create_date"]
        ).drop_duplicates(["stock_idx", "organ_id"], keep="last")
        delta = data["current_forecast_eps"] - data["previous_forecast_eps"]
        data = data.assign(
            up=(delta > 0).astype("float32"),
            down=(delta < 0).astype("float32"),
        )
        data = data.loc[(data["up"] + data["down"]) > 0]
        if data.empty:
            continue
        grouped = data.groupby("stock_idx", observed=True)[["up", "down"]].sum()
        numerator = grouped["up"] - grouped["down"]
        denominator = grouped["up"] + grouped["down"]
        values = numerator / denominator + numerator / 10000.0
        out[i, grouped.index.to_numpy(dtype="int32")] = values.to_numpy(dtype="float32")
        if (i + 1) % 500 == 0:
            print(f"processed {i + 1}/{len(trade_dates)} trade dates")

    return pd.DataFrame(out, index=trade_dates, columns=columns)


def _md_meta(today: str) -> dict[str, object]:
    return {
        "matrix_source": "GoGoal earnings_adjust WHF legacy PEPS_UP_RATIO_3M",
        "transform_desc": (
            "WHF legacy EPS adjustment up/down ratio over the latest 63 SHSZ sessions: "
            "filter earnings_adjust.current_create_date in [start,T], require forecast EPS "
            "before/after values, keep forecast years after latest visible RQ report period, "
            "select the most active forecast year per stock, keep each organ's latest EPS "
            "adjustment, compute (UP-DOWN)/(UP+DOWN)+(UP-DOWN)/10000."
        ),
        "derivation": "(up_count - down_count) / (up_count + down_count) + (up_count - down_count) / 10000",
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "enable legacy_whf_factors_daily PEPS_UP_RATIO_3M replication",
        "raw_path": ".data/raw/gogoal/earnings_adjust/",
        "raw_fields": list(RAW_COLUMNS),
        "extract_snippet": (
            "read all yearly earnings_adjust partitions; normalize stock_code to Wind; "
            f"use {FIN_PERIOD_MATRIX} to filter report_year after latest visible report period; "
            "apply WHF get_peps_up_ratio_3m report_id/year/organ de-dup rules"
        ),
        "scope": "A 股全市场 GoGoal EPS 盈利预测调整明细",
        "adjusted": "不复权",
        "frequency": "1d",
        "known_limitations": [
            "当前落地 raw 没有旧 SQL 的 ENTRYTIME 字段，无法复刻 ENTRYTIME <= next_session(T)+09:00 过滤。",
            "RQ close 非空列近似旧 zipline ALLSHARE mask 的股票列集合。",
            "该矩阵是 owner 可重建 temp matrix，不进入基础 matrix catalog。",
        ],
        "same_source_other": [
            {
                "path": "[[temp_matrix/temp_gogoal_cn_eq_stock_forecast_1d_np_adjust_rate|temp_gogoal_cn_eq_stock_forecast_1d_np_adjust_rate]]",
                "diff_desc": "同源盈利预测调整明细的净利润调整率 temp matrix，不能替代 EPS up/down ratio",
            },
            {
                "path": "[[temp_matrix/temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise|temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise]]",
                "diff_desc": "同源报告预测明细的净利润超预期 temp matrix，不能替代 EPS 调整方向统计",
            },
        ],
        "owner_code": OWNER_CODE,
        "research_project": RESEARCH_PROJECT,
        "rebuild_hint": REBUILD_HINT,
        "upstream_matrices": [CLOSE_MATRIX, FIN_PERIOD_MATRIX],
    }


def build_summary(start: str | None, end: str | None) -> dict[str, object]:
    close = _load_close_panel()
    if start:
        close = close.loc[close.index >= pd.Timestamp(start)]
    if end:
        close = close.loc[close.index <= pd.Timestamp(end)]
    raw_parts = _raw_paths()
    sample = pd.read_parquet(raw_parts[0], columns=["current_create_date"])
    return {
        "raw_dir": str(RAW_DIR.relative_to(ROOT)),
        "raw_parts": len(raw_parts),
        "first_raw_part": raw_parts[0].name,
        "sample_first_part_rows": int(len(sample)),
        "calendar_start": str(close.index.min().date()) if len(close.index) else None,
        "calendar_end": str(close.index.max().date()) if len(close.index) else None,
        "symbols": int(len(close.columns)),
        "target": MATRIX_UP_RATIO,
        "exists": (TEMP_ROOT / f"{MATRIX_UP_RATIO}.parquet").exists(),
    }


def build_matrix(*, start: str | None = None, end: str | None = None, force: bool = False) -> Path:
    target = TEMP_ROOT / f"{MATRIX_UP_RATIO}.parquet"
    if target.exists() and not force:
        print(f"skip existing: {MATRIX_UP_RATIO}")
        return target

    close = _load_close_panel()
    if start:
        close = close.loc[close.index >= pd.Timestamp(start)]
    if end:
        close = close.loc[close.index <= pd.Timestamp(end)]
    if close.empty:
        raise ValueError("empty close calendar after start/end filtering")
    trade_dates = pd.DatetimeIndex(close.index)
    columns = close.columns
    print(f"loading GoGoal earnings_adjust raw for {len(columns)} symbols")
    adjust = _load_adjust_raw(columns)
    if adjust.empty:
        raise ValueError(f"empty raw after load: {RAW_DIR}")
    print(f"loaded adjustment rows: {len(adjust)}")
    print("building latest visible report-period panel")
    periods = _load_report_period_values(trade_dates, columns)
    print("computing up-ratio panel")
    frame = _compute_up_ratio_frame(
        adjust,
        trade_dates=trade_dates,
        columns=columns,
        report_period_values=periods,
    )
    today = datetime.now(UTC).date().isoformat()
    builder = MatrixBuilder(MATRIX_ROOT, temp_matrix_root=TEMP_ROOT)
    path = builder.build_temp_frame(
        matrix_df=frame,
        matrix_name=MATRIX_UP_RATIO,
        md_meta=_md_meta(today),
        owner_code=OWNER_CODE,
        rebuild_hint=REBUILD_HINT,
        upstream_matrices=[CLOSE_MATRIX, FIN_PERIOD_MATRIX],
        user="agent",
        version="v1",
    )
    non_nan = int(np.isfinite(frame.to_numpy(dtype="float32")).sum())
    print(f"built: {MATRIX_UP_RATIO} shape={frame.shape} non_nan={non_nan}")
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--start")
    parser.add_argument("--end")
    args = parser.parse_args()

    summary = build_summary(args.start, args.end)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.dry_run:
        return
    path = build_matrix(start=args.start, end=args.end, force=args.force)
    print(f"wrote: {path}")


if __name__ == "__main__":
    main()

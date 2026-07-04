"""GoGoal EPS 盈利预测调整明细 temp matrix (owner: legacy_whf_factors_daily, class-base)。

考证源 (逻辑真搬, 不 import 原脚本): 原
``data/pipeline/sources/gogoal/cn_eq_stock_eps_adjust/build_eps_adjust_temp_matrices.py``
(2026-07-03 temp matrix class 化: matrix 去类型区分后 temp 作为 BaseMatrix 类构建;
WHF 旧版 PEPS_UP_RATIO_3M 口径逐字节复现 — 63 交易日窗口 + report_id/year/organ 去重
+ RQ PIT 最新财报期过滤)。

产出 (temp matrix, owner 可重建, 落 .data/temp_matrix):
- temp_gogoal_cn_eq_stock_eps_adjust_1d_up_ratio_3m
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.data.adapter.symbol_normalize import normalize_symbol
from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW_DIR = ".data/raw/gogoal/earnings_adjust"
_CLOSE_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"
_FIN_PERIOD_MATRIX = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
_WINDOW_SESSIONS = 63

_RAW_COLUMNS = (
    "report_id",
    "stock_code",
    "organ_id",
    "report_year",
    "current_create_date",
    "previous_create_date",
    "current_forecast_eps",
    "previous_forecast_eps",
)


def _wind_symbol(value: object) -> str:
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return normalize_symbol(text.zfill(6), "stock")


def _load_adjust_raw(raw_dir, columns: pd.Index) -> pd.DataFrame:
    from pathlib import Path

    paths = [p for p in sorted(Path(raw_dir).glob("*.parquet")) if p.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing GoGoal earnings_adjust parquet partitions: {raw_dir}")
    frames = [f for f in (pd.read_parquet(p, columns=list(_RAW_COLUMNS)) for p in paths) if not f.empty]
    if not frames:
        return pd.DataFrame(columns=_RAW_COLUMNS)

    raw = pd.concat(frames, ignore_index=True)
    raw["current_create_date"] = pd.to_datetime(raw["current_create_date"], errors="coerce").dt.normalize()
    raw["previous_create_date"] = pd.to_datetime(raw["previous_create_date"], errors="coerce").dt.normalize()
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
    raw["current_forecast_eps"] = pd.to_numeric(raw["current_forecast_eps"], errors="coerce")
    raw["previous_forecast_eps"] = pd.to_numeric(raw["previous_forecast_eps"], errors="coerce")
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


def _load_report_period_values(
    fin: pd.DataFrame, trade_dates: pd.DatetimeIndex, columns: pd.Index
) -> np.ndarray:
    if not isinstance(fin.index, pd.MultiIndex):
        raise ValueError(f"{_FIN_PERIOD_MATRIX} must be MultiIndex(ann_date,biz_date)")
    fin = fin.sort_index(level=["ann_date", "biz_date"])
    ann_dates = pd.DatetimeIndex(pd.to_datetime(fin.index.get_level_values("ann_date")).normalize())
    biz_dates = pd.DatetimeIndex(pd.to_datetime(fin.index.get_level_values("biz_date")).normalize())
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
        start_date = trade_dates[max(0, i - _WINDOW_SESSIONS + 1)]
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

    return pd.DataFrame(out, index=trade_dates, columns=columns)


class EpsAdjustUpRatio3mMatrix(BaseMatrix):
    matrix_name = "temp_gogoal_cn_eq_stock_eps_adjust_1d_up_ratio_3m"
    source = "gogoal"
    author = "panyue"
    owner_code = "legacy_whf_factors_daily"
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build temp_gogoal_cn_eq_stock_eps_adjust_1d_up_ratio_3m"
    matrix_source = "GoGoal earnings_adjust WHF legacy PEPS_UP_RATIO_3M"
    transform_desc = (
        "WHF legacy EPS adjustment up/down ratio over the latest 63 SHSZ sessions: "
        "filter earnings_adjust.current_create_date in [start,T], require forecast EPS "
        "before/after values, keep forecast years after latest visible RQ report period, "
        "select the most active forecast year per stock, keep each organ's latest EPS "
        "adjustment, compute (UP-DOWN)/(UP+DOWN)+(UP-DOWN)/10000."
    )
    derivation = "(up_count - down_count) / (up_count + down_count) + (up_count - down_count) / 10000"
    scope = "A 股全市场 GoGoal EPS 盈利预测调整明细"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "当前落地 raw 没有旧 SQL 的 ENTRYTIME 字段，无法复刻 ENTRYTIME <= next_session(T)+09:00 过滤。",
        "RQ close 非空列近似旧 zipline ALLSHARE mask 的股票列集合。",
        "该矩阵是 owner 可重建 temp matrix，不进入基础 matrix catalog。",
    )
    dependencies = (
        MatrixDependency(
            ref=_RAW_DIR,
            ref_type="raw",
            fields=("report_id", "stock_code", "organ_id", "report_year", "current_create_date",
                    "previous_create_date", "current_forecast_eps", "previous_forecast_eps"),
        ),
        MatrixDependency(ref=_CLOSE_MATRIX, ref_type="matrix"),
        MatrixDependency(ref=_FIN_PERIOD_MATRIX, ref_type="matrix"),
    )

    def build(self, ctx):
        close = ctx.load_matrix(_CLOSE_MATRIX, warn_stale=False)
        close.index = pd.DatetimeIndex(pd.to_datetime(close.index)).normalize()
        close = close.sort_index()
        close = close.loc[~close.index.duplicated(keep="last")]
        trade_dates = pd.DatetimeIndex(close.index)
        columns = close.columns

        adjust = _load_adjust_raw(ctx.project_root / _RAW_DIR, columns)
        if adjust.empty:
            raise ValueError(f"empty raw after load: {_RAW_DIR}")

        fin = pd.read_parquet(ctx.matrix_root / f"{_FIN_PERIOD_MATRIX}.parquet")
        periods = _load_report_period_values(fin, trade_dates, columns)
        return _compute_up_ratio_frame(
            adjust, trade_dates=trade_dates, columns=columns, report_period_values=periods
        )

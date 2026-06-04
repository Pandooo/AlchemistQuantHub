"""Build TEAM p14 analyst-prosperity matrices from GoGoal bottom data."""

from __future__ import annotations

import argparse
import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from quant_core.data.adapter import CacheWriter
from quant_core.data.matrix import MatrixAdapter, MatrixBuilder


ROOT = Path(__file__).resolve().parents[5]
RAW_GOGOAL = ROOT / ".data" / "raw" / "gogoal"
RAW_RQ = ROOT / ".data" / "raw" / "ricequant"
MATRIX_ROOT = ROOT / ".data" / "matrix"

INDUSTRY_STATE_MATRIX = "gild_cn_eq_stock_industry_zx1_firstindustrycode"
INDUSTRY_INDEX_MAP_MATRIX = "gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode"

MATRIX_PREFIX = "gogoal_cn_eq_industry_analyst_monthly"
OUT_FIELDS = (
    "diffusion_equal",
    "diffusion_weighted",
    "roe_fttm_weighted",
    "np_change_fttm_weighted",
    "excess_roe_change_weighted",
    "excess_np_change_weighted",
    "organ_n_count",
)


def _to_wind_code(code: object) -> str | None:
    if pd.isna(code):
        return None
    text = str(code).strip()
    if not text:
        return None
    text = text.split(".")[0].zfill(6)
    if len(text) != 6 or not text.isdigit():
        return None
    if text[0] in {"6", "9"}:
        return f"{text}.SH"
    if text.startswith(("43", "83", "87", "88", "92")):
        return f"{text}.BJ"
    return f"{text}.SZ"


def _digits(code: object) -> str | None:
    wind = _to_wind_code(code)
    if wind is None:
        return None
    return wind.split(".")[0]


def _parquet_files(raw_dir: Path) -> list[Path]:
    files = sorted(p for p in raw_dir.glob("*.parquet") if p.name != "all.parquet")
    if not files and (raw_dir / "all.parquet").exists():
        files = [raw_dir / "all.parquet"]
    if not files:
        raise FileNotFoundError(f"missing parquet files: {raw_dir}")
    return files


def _year_from_path(path: Path) -> int | None:
    try:
        return int(path.stem)
    except ValueError:
        return None


def _read_year_partitions(
    raw_dir: Path,
    *,
    columns: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
    pad_years: int = 0,
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    lo = None if start_year is None else start_year - pad_years
    hi = None if end_year is None else end_year + pad_years
    for path in _parquet_files(raw_dir):
        year = _year_from_path(path)
        if lo is not None and year is not None and year < lo:
            continue
        if hi is not None and year is not None and year > hi:
            continue
        frames.append(pd.read_parquet(path, columns=columns))
    if not frames:
        return pd.DataFrame(columns=columns)
    return pd.concat(frames, ignore_index=True)


def _parse_quarter(series: pd.Series) -> pd.DataFrame:
    parsed = series.astype(str).str.extract(r"(?P<quarter_year>\d{4})q(?P<quarter_num>[1-4])")
    return pd.DataFrame(
        {
            "quarter_year": pd.to_numeric(parsed["quarter_year"], errors="coerce").astype("Int64"),
            "quarter_num": pd.to_numeric(parsed["quarter_num"], errors="coerce").astype("Int64"),
        }
    )


def _load_reports(start_year: int | None = None, end_year: int | None = None) -> pd.DataFrame:
    cols = [
        "report_id",
        "stock_code",
        "report_type",
        "reliability",
        "organ_id",
        "organ_name",
        "create_date",
        "report_year",
        "report_quarter",
        "forecast_np",
    ]
    reports = _read_year_partitions(
        RAW_GOGOAL / "report",
        columns=cols,
        start_year=start_year,
        end_year=end_year,
    )
    if reports.empty:
        return reports
    reports["date"] = pd.to_datetime(reports["create_date"], errors="coerce").dt.normalize()
    reports["stock_code_wind"] = reports["stock_code"].map(_to_wind_code)
    reports["stock_code_digits"] = reports["stock_code"].map(_digits)
    reports["report_year"] = pd.to_numeric(reports["report_year"], errors="coerce").astype("Int64")
    reports["report_quarter"] = pd.to_numeric(
        reports["report_quarter"], errors="coerce"
    ).astype("Int64")
    reports["forecast_np_wan"] = pd.to_numeric(reports["forecast_np"], errors="coerce")
    reports["organ_id"] = pd.to_numeric(reports["organ_id"], errors="coerce").astype("Int64")
    reliability_ok = reports["report_type"].ne(21) | reports["reliability"].fillna(0).ge(5)
    reports = reports[
        reliability_ok
        & reports["report_quarter"].eq(4)
        & reports["date"].notna()
        & reports["stock_code_wind"].notna()
        & reports["report_year"].notna()
        & reports["organ_id"].notna()
        & reports["forecast_np_wan"].notna()
    ].copy()
    reports = reports[reports["forecast_np_wan"].abs().gt(0)]
    return reports.sort_values("date").reset_index(drop=True)


def _load_financial_actuals(
    start_year: int | None = None, end_year: int | None = None
) -> pd.DataFrame:
    is_df = _read_year_partitions(
        RAW_RQ / "cn_cs_fin" / "is" / "ALL",
        columns=["secu_code", "quarter", "info_date", "np_parent_company_ownersTTM"],
        start_year=start_year,
        end_year=end_year,
        pad_years=2,
    )
    bs_df = _read_year_partitions(
        RAW_RQ / "cn_cs_fin" / "bs" / "ALL",
        columns=["secu_code", "quarter", "info_date", "equity_parent_company"],
        start_year=start_year,
        end_year=end_year,
        pad_years=2,
    )
    if is_df.empty or bs_df.empty:
        raise ValueError("missing RiceQuant IS/BS actual data")
    actuals = is_df.merge(bs_df, on=["secu_code", "quarter", "info_date"], how="inner")
    actuals["info_date"] = pd.to_datetime(actuals["info_date"], errors="coerce").dt.normalize()
    actuals["stock_code_wind"] = actuals["secu_code"].map(_to_wind_code)
    q = _parse_quarter(actuals["quarter"])
    actuals = pd.concat([actuals, q], axis=1)
    actuals["netprofit_ttm_wan"] = (
        pd.to_numeric(actuals["np_parent_company_ownersTTM"], errors="coerce") / 10000.0
    )
    actuals["equity_wan"] = (
        pd.to_numeric(actuals["equity_parent_company"], errors="coerce") / 10000.0
    )
    actuals = actuals[
        actuals["info_date"].notna()
        & actuals["stock_code_wind"].notna()
        & actuals["quarter_year"].notna()
        & actuals["quarter_num"].notna()
        & actuals["netprofit_ttm_wan"].notna()
        & actuals["equity_wan"].notna()
        & actuals["equity_wan"].gt(0)
    ].copy()
    return actuals.sort_values(["info_date", "stock_code_wind"]).reset_index(drop=True)


def _load_main_authors() -> pd.DataFrame:
    raw = pd.read_parquet(RAW_GOGOAL / "report_author" / "all.parquet")
    raw = raw.sort_values(["report_id", "is_main", "rank"], ascending=[True, False, True])
    raw = raw.drop_duplicates("report_id", keep="first")
    raw["author_id"] = pd.to_numeric(raw["author_id"], errors="coerce").astype("Int64")
    return raw[["report_id", "author_id"]]


def _load_accuracy() -> tuple[pd.DataFrame, pd.DataFrame]:
    raw = pd.read_parquet(
        RAW_GOGOAL / "author_acc_eval" / "all.parquet",
        columns=["author_id", "stock_code", "stock_type", "report_year", "star_rating_1ym"],
    )
    raw = raw[pd.to_numeric(raw["stock_type"], errors="coerce").fillna(-1).eq(0)].copy()
    raw["author_id"] = pd.to_numeric(raw["author_id"], errors="coerce").astype("Int64")
    raw["eval_year"] = pd.to_numeric(raw["report_year"], errors="coerce").astype("Int64")
    raw["stock_code_digits"] = raw["stock_code"].map(_digits)
    raw["accuracy_score"] = pd.to_numeric(raw["star_rating_1ym"], errors="coerce") / 5.0
    raw = raw.dropna(subset=["author_id", "eval_year", "accuracy_score"])
    stock_acc = (
        raw.dropna(subset=["stock_code_digits"])
        .groupby(["author_id", "stock_code_digits", "eval_year"], observed=True)["accuracy_score"]
        .mean()
        .reset_index()
    )
    author_acc = (
        raw.groupby(["author_id", "eval_year"], observed=True)["accuracy_score"]
        .mean()
        .reset_index()
        .rename(columns={"accuracy_score": "author_accuracy_score"})
    )
    return stock_acc, author_acc


def _attach_accuracy(reports: pd.DataFrame) -> pd.DataFrame:
    reports = reports.merge(_load_main_authors(), on="report_id", how="left")
    reports["eval_year"] = (reports["date"].dt.year - 1).astype("Int64")
    stock_acc, author_acc = _load_accuracy()
    reports = reports.merge(
        stock_acc,
        on=["author_id", "stock_code_digits", "eval_year"],
        how="left",
    )
    reports = reports.merge(author_acc, on=["author_id", "eval_year"], how="left")
    reports["accuracy_score"] = reports["accuracy_score"].fillna(
        reports["author_accuracy_score"]
    )
    reports["accuracy_score"] = reports["accuracy_score"].fillna(0.6).clip(0.2, 1.0)
    return reports.drop(columns=["author_accuracy_score"], errors="ignore")


def _month_end_calendar(max_date: pd.Timestamp, start: str | None, end: str | None) -> pd.DatetimeIndex:
    cal = pd.read_parquet(RAW_RQ / "trading_calendar" / "calendar.parquet")
    days = pd.to_datetime(
        cal.loc[cal["market"].eq("cn"), "trading_date"], errors="coerce"
    ).dropna()
    days = pd.DatetimeIndex(days.sort_values().unique())
    days = days[(days >= "2006-01-01") & (days <= max_date)]
    if start:
        days = days[days >= pd.Timestamp(start)]
    if end:
        days = days[days <= pd.Timestamp(end)]
    return pd.DatetimeIndex(pd.Series(days).groupby(days.to_period("M")).max().to_list())


def _industry_code_to_index() -> dict[float, str]:
    df = MatrixAdapter(MATRIX_ROOT, code_style="wind", auto_update=False).get_matrix(
        INDUSTRY_INDEX_MAP_MATRIX,
        warn_stale=False,
    )
    row = df.iloc[0]
    return {float(v): str(k) for k, v in row.dropna().items()}


def _current_year_weights(date: pd.Timestamp, actual_snapshot: pd.DataFrame) -> pd.Series:
    quarter_year = actual_snapshot["quarter_year"].astype("Int64")
    quarter_num = actual_snapshot["quarter_num"].astype("Int64")
    completed = pd.Series(0, index=actual_snapshot.index, dtype="float64")
    same_year = quarter_year.eq(date.year)
    completed.loc[same_year] = quarter_num.loc[same_year].astype(float).clip(0, 4)
    after_year = quarter_year.gt(date.year)
    completed.loc[after_year] = 4.0
    return ((4.0 - completed) / 4.0).clip(0.0, 1.0)


def _weighted_pair_variable(
    y1: pd.Series, y2: pd.Series, w1: pd.Series
) -> pd.Series:
    w2 = 1.0 - w1
    denom = y1.notna().astype(float) * w1 + y2.notna().astype(float) * w2
    out = y1.fillna(0) * w1 + y2.fillna(0) * w2
    return out.where(denom.eq(0), out / denom).where(denom.gt(0))


def _latest_actual_snapshot(
    actuals: pd.DataFrame, actual_dates: np.ndarray, date: pd.Timestamp
) -> pd.DataFrame:
    end_idx = actual_dates.searchsorted(np.datetime64(date), side="right")
    if end_idx <= 0:
        return actuals.iloc[0:0]
    snap = actuals.iloc[:end_idx].drop_duplicates("stock_code_wind", keep="last").copy()
    return snap[
        [
            "stock_code_wind",
            "netprofit_ttm_wan",
            "equity_wan",
            "quarter_year",
            "quarter_num",
        ]
    ]


def _safe_ratio(num: pd.Series, den: pd.Series) -> pd.Series:
    out = num / den
    out = out.replace([np.inf, -np.inf], np.nan)
    return out


def _organ_industry_panel(
    reports: pd.DataFrame,
    actuals: pd.DataFrame,
    month_ends: pd.DatetimeIndex,
    *,
    report_lookback_months: int,
) -> tuple[pd.DataFrame, dict[str, object]]:
    adapter = MatrixAdapter(MATRIX_ROOT, code_style="wind", auto_update=False)
    industry_state = adapter.load_state_panel(INDUSTRY_STATE_MATRIX, calendar=month_ends)
    code_to_index = _industry_code_to_index()
    industry_index = industry_state.replace(code_to_index)
    report_dates = reports["date"].to_numpy()
    actual_dates = actuals["info_date"].to_numpy()

    rows: list[pd.DataFrame] = []
    window_days = pd.Timedelta(days=31 * report_lookback_months)
    for date in month_ends:
        start_date = date - window_days
        start_idx = report_dates.searchsorted(np.datetime64(start_date), side="left")
        end_idx = report_dates.searchsorted(np.datetime64(date), side="right")
        window = reports.iloc[start_idx:end_idx]
        if window.empty:
            continue
        year1, year2 = date.year, date.year + 1
        window = window[window["report_year"].isin([year1, year2])].copy()
        if window.empty:
            continue
        latest = (
            window.sort_values("date")
            .drop_duplicates(["organ_id", "stock_code_wind", "report_year"], keep="last")
            .copy()
        )
        stock_year = latest.pivot_table(
            index=["organ_id", "organ_name", "stock_code_wind"],
            columns="report_year",
            values="forecast_np_wan",
            aggfunc="last",
        ).reset_index()
        for year in (year1, year2):
            if year not in stock_year.columns:
                stock_year[year] = np.nan
        meta = (
            latest.groupby(["organ_id", "stock_code_wind"], observed=True)
            .agg(accuracy_score=("accuracy_score", "mean"))
            .reset_index()
        )
        stock_year = stock_year.merge(meta, on=["organ_id", "stock_code_wind"], how="left")
        actual_snapshot = _latest_actual_snapshot(actuals, actual_dates, date)
        if actual_snapshot.empty:
            continue
        stock_year = stock_year.merge(actual_snapshot, on="stock_code_wind", how="left")
        stock_year = stock_year.dropna(subset=["netprofit_ttm_wan", "equity_wan"])
        if stock_year.empty:
            continue
        w1 = _current_year_weights(date, stock_year)
        stock_year["fttm_forecast_np_wan"] = _weighted_pair_variable(
            stock_year[year1], stock_year[year2], w1
        )
        stock_year = stock_year.dropna(subset=["fttm_forecast_np_wan"])
        if stock_year.empty:
            continue
        ind_row = industry_index.loc[date]
        stock_year["industry_index_code"] = stock_year["stock_code_wind"].map(ind_row)
        stock_year = stock_year.dropna(subset=["industry_index_code"])
        if stock_year.empty:
            continue
        industry_stock_count = ind_row.value_counts(dropna=True)
        stock_year["industry_stock_total"] = stock_year["industry_index_code"].map(
            industry_stock_count
        )
        stock_year = stock_year.dropna(subset=["industry_stock_total"])

        industry_panel = (
            stock_year.groupby(["organ_id", "industry_index_code"], observed=True)
            .agg(
                fttm_forecast_np_wan=("fttm_forecast_np_wan", "sum"),
                netprofit_ttm_wan=("netprofit_ttm_wan", "sum"),
                equity_wan=("equity_wan", "sum"),
                stock_n=("stock_code_wind", "nunique"),
                industry_stock_total=("industry_stock_total", "max"),
                accuracy_score=("accuracy_score", "mean"),
            )
            .reset_index()
        )
        market_panel = (
            stock_year.groupby("organ_id", observed=True)
            .agg(
                market_fttm_forecast_np_wan=("fttm_forecast_np_wan", "sum"),
                market_netprofit_ttm_wan=("netprofit_ttm_wan", "sum"),
                market_equity_wan=("equity_wan", "sum"),
            )
            .reset_index()
        )
        industry_panel = industry_panel.merge(market_panel, on="organ_id", how="left")
        industry_panel["np_change_w"] = (
            _safe_ratio(
                industry_panel["fttm_forecast_np_wan"],
                industry_panel["netprofit_ttm_wan"],
            )
            - 1.0
        )
        industry_panel["roe_w"] = _safe_ratio(
            industry_panel["fttm_forecast_np_wan"], industry_panel["equity_wan"]
        )
        industry_panel["market_np_change_w"] = (
            _safe_ratio(
                industry_panel["market_fttm_forecast_np_wan"],
                industry_panel["market_netprofit_ttm_wan"],
            )
            - 1.0
        )
        industry_panel["market_roe_w"] = _safe_ratio(
            industry_panel["market_fttm_forecast_np_wan"],
            industry_panel["market_equity_wan"],
        )
        industry_panel["excess_np_change_w"] = _safe_ratio(
            1.0 + industry_panel["np_change_w"],
            1.0 + industry_panel["market_np_change_w"],
        )
        industry_panel["excess_roe_w"] = _safe_ratio(
            industry_panel["roe_w"], industry_panel["market_roe_w"]
        )
        industry_panel["coverage_ratio"] = (
            industry_panel["stock_n"] / industry_panel["industry_stock_total"]
        )
        industry_panel["date"] = date
        rows.append(
            industry_panel.replace([np.inf, -np.inf], np.nan).dropna(
                subset=[
                    "roe_w",
                    "np_change_w",
                    "excess_roe_w",
                    "excess_np_change_w",
                    "coverage_ratio",
                    "accuracy_score",
                ]
            )
        )

    if not rows:
        empty = pd.DataFrame(
            columns=[
                "date",
                "organ_id",
                "industry_index_code",
                "roe_w",
                "np_change_w",
                "excess_roe_w",
                "excess_np_change_w",
                "coverage_ratio",
                "accuracy_score",
            ]
        )
        return empty, {"organ_industry_rows": 0}
    panel = pd.concat(rows, ignore_index=True)
    panel = panel.sort_values(["organ_id", "industry_index_code", "date"]).reset_index(
        drop=True
    )
    summary = {
        "organ_industry_rows": int(len(panel)),
        "organ_count": int(panel["organ_id"].nunique()),
        "industry_count": int(panel["industry_index_code"].nunique()),
        "start": str(panel["date"].min().date()) if len(panel) else None,
        "end": str(panel["date"].max().date()) if len(panel) else None,
    }
    return panel, summary


def _select_top_coverage(group: pd.DataFrame) -> pd.DataFrame:
    date = None
    industry = None
    if isinstance(getattr(group, "name", None), tuple) and len(group.name) == 2:
        date, industry = group.name
    group = group.sort_values("coverage_ratio", ascending=False).copy()
    total = group["coverage_ratio"].sum()
    if not np.isfinite(total) or total <= 0:
        return group.iloc[0:0]
    csum = group["coverage_ratio"].cumsum()
    selected = group[csum.le(total * 0.8)].copy()
    if selected.empty or (len(selected) < len(group) and selected["coverage_ratio"].sum() < total * 0.8):
        selected = pd.concat([selected, group.iloc[[len(selected)]]], ignore_index=True)
    if "date" not in selected.columns:
        selected["date"] = date
    if "industry_index_code" not in selected.columns:
        selected["industry_index_code"] = industry
    return selected


def _apply_ma_and_signal(panel: pd.DataFrame, ma_window: int) -> pd.DataFrame:
    panel = panel.sort_values(["organ_id", "industry_index_code", "date"]).copy()
    group_cols = ["organ_id", "industry_index_code"]
    if ma_window <= 1:
        panel["excess_roe_w_ma"] = panel["excess_roe_w"]
        panel["excess_np_change_w_ma"] = panel["excess_np_change_w"]
    else:
        panel["excess_roe_w_ma"] = (
            panel.groupby(group_cols, observed=True)["excess_roe_w"]
            .transform(lambda s: s.rolling(ma_window, min_periods=1).mean())
        )
        panel["excess_np_change_w_ma"] = (
            panel.groupby(group_cols, observed=True)["excess_np_change_w"]
            .transform(lambda s: s.rolling(ma_window, min_periods=1).mean())
        )
    panel["excess_roe_delta"] = panel.groupby(group_cols, observed=True)[
        "excess_roe_w_ma"
    ].diff()
    panel["excess_np_change_delta"] = panel.groupby(group_cols, observed=True)[
        "excess_np_change_w_ma"
    ].diff()
    panel["up_flag"] = panel["excess_roe_delta"].gt(0)
    return panel


def _aggregate_matrices(
    panel: pd.DataFrame, month_ends: pd.DatetimeIndex, *, ma_window: int
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame, dict[str, object]]:
    industry_symbols = [f"CI005{i:03d}" for i in range(1, 31)]
    if panel.empty:
        frames = {
            field: pd.DataFrame(index=month_ends, columns=industry_symbols, dtype="float64")
            for field in OUT_FIELDS
        }
        return frames, panel, {"selected_rows": 0}

    panel = _apply_ma_and_signal(panel, ma_window=ma_window)
    selected = (
        panel.dropna(subset=["excess_roe_delta"])
        .groupby(["date", "industry_index_code"], group_keys=False, observed=True)
        .apply(_select_top_coverage, include_groups=False)
        .reset_index(drop=True)
    )
    selected["weight"] = (selected["coverage_ratio"] * selected["accuracy_score"]).clip(lower=0)

    def _weighted_mean(frame: pd.DataFrame, value_col: str) -> float:
        w = frame["weight"]
        denom = w.sum()
        if not np.isfinite(denom) or denom <= 0:
            return np.nan
        return float((frame[value_col] * w).sum() / denom)

    grouped = selected.groupby(["date", "industry_index_code"], observed=True)
    agg = grouped.agg(
        diffusion_equal=("up_flag", "mean"),
        organ_n_count=("organ_id", "nunique"),
    ).reset_index()
    weighted = grouped.apply(
        lambda g: pd.Series(
            {
                "diffusion_weighted": _weighted_mean(
                    g.assign(up_numeric=g["up_flag"].astype(float)), "up_numeric"
                ),
                "roe_fttm_weighted": _weighted_mean(g, "roe_w"),
                "np_change_fttm_weighted": _weighted_mean(g, "np_change_w"),
                "excess_roe_change_weighted": _weighted_mean(g, "excess_roe_delta"),
                "excess_np_change_weighted": _weighted_mean(
                    g, "excess_np_change_delta"
                ),
            }
        ),
        include_groups=False,
    ).reset_index()
    agg = agg.merge(weighted, on=["date", "industry_index_code"], how="left")

    frames: dict[str, pd.DataFrame] = {}
    for field in OUT_FIELDS:
        frame = agg.pivot(index="date", columns="industry_index_code", values=field)
        frames[field] = frame.reindex(index=month_ends, columns=industry_symbols)
    summary = {
        "ma_window": int(ma_window),
        "selected_rows": int(len(selected)),
        "selected_organ_month_industry": int(
            selected[["date", "industry_index_code", "organ_id"]].drop_duplicates().shape[0]
        ),
        "non_null": {field: int(frames[field].notna().sum().sum()) for field in OUT_FIELDS},
    }
    return frames, selected, summary


def _frame_to_long(frame: pd.DataFrame, field: str) -> pd.DataFrame:
    return (
        frame.stack(future_stack=True)
        .rename(field)
        .reset_index()
        .rename(columns={"level_0": "date", "level_1": "industry_index_code"})
    )


def _matrix_name(field: str, suffix: str) -> str:
    suffix = suffix.strip("_")
    if suffix:
        return f"{MATRIX_PREFIX}_{field}_{suffix}"
    return f"{MATRIX_PREFIX}_{field}"


def _write_one(frame: pd.DataFrame, *, field: str, today: str, suffix: str, ma_window: int) -> list[Path]:
    industry_symbols = [f"CI005{i:03d}" for i in range(1, 31)]
    return MatrixBuilder(MATRIX_ROOT).build_from_raw(
        raw_df=_frame_to_long(frame, field),
        matrix_name=_matrix_name(field, suffix),
        form="OTV",
        fields_spec={
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "industry_index_code",
            "field": field,
            "symbols": industry_symbols,
        },
        md_meta={
            "matrix_source": "gogoal.report + report_author + author_acc_eval + ricequant PIT IS/BS + gild CITIC industry",
            "transform_desc": (
                "TEAM p14-p15 analyst base: bottom-up organ-stock FY1/FY2 net-profit "
                "forecast blended by published-quarter progress to FTTM, divided by "
                "RiceQuant actual TTM net profit/equity, relative to institution market "
                "benchmark, MA-smoothed before monthly delta, then top-80% coverage "
                "institution diffusion."
            ),
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "TEAM industry rotation strict analyst p14 data repair",
            "raw_path": ".data/raw/gogoal/",
            "raw_fields": [
                "gogoal.report: report_id, stock_code, organ_id, create_date, report_year, report_quarter, forecast_np",
                "gogoal.report_author: report_id, author_id, is_main, rank",
                "gogoal.author_acc_eval: author_id, stock_code, report_year, star_rating_1ym",
                "ricequant.cn_cs_fin.is.ALL: np_parent_company_ownersTTM",
                "ricequant.cn_cs_fin.bs.ALL: equity_parent_company",
            ],
            "extract_snippet": (
                "build_analyst_base_matrices.py: latest six-month organ-stock-year "
                "report; FTTM net profit = FY1/FY2 blend by PIT published quarter; "
                "roe_w=sum(fttm)/sum(equity); excess_roe_w=roe_w/market_roe_w; "
                "signal=delta(MA(excess_roe_w))>0; weighted diffusion=sum(signal*w)/sum(w)."
            ),
            "scope": "中信一级行业 CI005001-CI005030",
            "time_range": "",
            "adjusted": "not applicable",
            "frequency": "monthly month-end PIT snapshot",
            "known_limitations": [
                "weight_i is mapped as coverage_ratio * star_rating_1ym/5; the report discloses the two dimensions but not their exact algebraic combination.",
                "institution market benchmark is computed from stocks covered by the same institution and belonging to the available A-share universe.",
                "FY1/FY2 weights use each stock's latest PIT financial quarter as the published-quarter proxy.",
                f"MA window used for this matrix build: {ma_window}; construct may write suffixed candidate matrices for parameter search.",
            ],
        },
        user="agent",
        version="v2",
    )


def _write_cache(
    panel: pd.DataFrame,
    selected: pd.DataFrame,
    *,
    summary: dict[str, object],
    suffix: str,
) -> list[Path]:
    indicator_suffix = suffix.strip("_") or "base"
    writer = CacheWriter("panyue", "strategy", "team_industry_rotation")
    paths = [
        writer.write_indicator(f"analyst_organ_industry_panel_p14_{indicator_suffix}", panel),
        writer.write_indicator(f"analyst_selected_organ_industry_panel_p14_{indicator_suffix}", selected),
    ]
    code_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    paths.append(
        writer.finalize(
            lineage={
                "data_sources": [
                    INDUSTRY_STATE_MATRIX,
                    INDUSTRY_INDEX_MAP_MATRIX,
                    "ricequant_cn_eq_industry_financial_monthly_roe_single_q",
                ]
            },
            version="v2",
            code_hash=code_hash,
            extra={"summary": summary},
        )
    )
    return paths


def build_frames(
    *,
    start: str | None = None,
    end: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    ma_window: int = 1,
    report_lookback_months: int = 6,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame, pd.DataFrame, dict[str, object]]:
    if ma_window < 1:
        raise ValueError("ma_window must be >= 1")
    if report_lookback_months < 1:
        raise ValueError("report_lookback_months must be >= 1")
    reports = _attach_accuracy(_load_reports(start_year=start_year, end_year=end_year))
    if reports.empty:
        raise ValueError("no usable GoGoal report rows")
    actuals = _load_financial_actuals(start_year=start_year, end_year=end_year)
    max_date = min(
        pd.to_datetime(reports["date"], errors="coerce").max(),
        pd.to_datetime(actuals["info_date"], errors="coerce").max(),
    )
    month_ends = _month_end_calendar(max_date, start=start, end=end)
    panel, panel_summary = _organ_industry_panel(
        reports,
        actuals,
        month_ends,
        report_lookback_months=report_lookback_months,
    )
    frames, selected, agg_summary = _aggregate_matrices(
        panel, month_ends, ma_window=ma_window
    )
    summary = {
        "report_rows": int(len(reports)),
        "actual_rows": int(len(actuals)),
        "month_end_count": int(len(month_ends)),
        "report_lookback_months": int(report_lookback_months),
        **panel_summary,
        **agg_summary,
    }
    return frames, panel, selected, summary


def write_matrices(
    frames: dict[str, pd.DataFrame],
    panel: pd.DataFrame,
    selected: pd.DataFrame,
    summary: dict[str, object],
    *,
    suffix: str = "",
    ma_window: int = 1,
    write_cache: bool = True,
) -> list[Path]:
    today = datetime.now(UTC).date().isoformat()
    paths: list[Path] = []
    for field in OUT_FIELDS:
        paths.extend(_write_one(frames[field], field=field, today=today, suffix=suffix, ma_window=ma_window))
    if write_cache:
        paths.extend(_write_cache(panel, selected, summary=summary, suffix=suffix))
    return paths


def _print_summary(summary: dict[str, object]) -> None:
    for key, value in summary.items():
        print(f"{key}: {value}")


def main(argv: Iterable[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--start", default=None)
    parser.add_argument("--end", default=None)
    parser.add_argument("--start-year", type=int, default=None)
    parser.add_argument("--end-year", type=int, default=None)
    parser.add_argument("--ma-window", type=int, default=1)
    parser.add_argument("--report-lookback-months", type=int, default=6)
    parser.add_argument("--matrix-suffix", default="")
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args(argv)
    frames, panel, selected, summary = build_frames(
        start=args.start,
        end=args.end,
        start_year=args.start_year,
        end_year=args.end_year,
        ma_window=args.ma_window,
        report_lookback_months=args.report_lookback_months,
    )
    _print_summary(summary)
    if not args.dry_run:
        paths = write_matrices(
            frames,
            panel,
            selected,
            summary,
            suffix=args.matrix_suffix,
            ma_window=args.ma_window,
            write_cache=not args.no_cache,
        )
        print("written:")
        for path in paths:
            print(path)


if __name__ == "__main__":
    main()

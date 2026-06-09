"""Build TEAM financial-prosperity base matrices from RiceQuant raw data."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from quant_core.data.matrix import MatrixAdapter, MatrixBuilder


ROOT = Path(__file__).resolve().parents[5]
RAW_RQ = ROOT / ".data" / "raw" / "ricequant"
MATRIX_ROOT = ROOT / ".data" / "matrix"

INDUSTRY_STATE_MATRIX = "gild_cn_eq_stock_industry_zx1_firstindustrycode"
INDUSTRY_INDEX_MAP_MATRIX = "gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode"

MATRIX_PREFIX = "ricequant_cn_eq_industry_financial_monthly"
METRIC_COLUMNS = (
    "roe_single_q",
    "net_profit_yoy_single_q",
    "revenue_yoy_single_q",
)


def _parquet_files(raw_dir: Path) -> list[Path]:
    files = sorted(raw_dir.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"missing parquet files: {raw_dir}")
    return files


def _load_partitions(raw_dir: Path, columns: list[str]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in _parquet_files(raw_dir):
        frame = pd.read_parquet(path, columns=columns)
        frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=columns)
    return pd.concat(frames, ignore_index=True)


def _quarter_to_end(series: pd.Series) -> pd.Series:
    text = series.astype(str).str.lower()
    year = text.str.extract(r"(\d{4})", expand=False).astype("Int64")
    qnum = text.str.extract(r"q([1-4])", expand=False).astype("Int64")
    month = qnum.map({1: 3, 2: 6, 3: 9, 4: 12}).astype("Int64")
    dates = pd.to_datetime(
        pd.DataFrame({"year": year, "month": month, "day": 1}),
        errors="coerce",
    )
    return dates + pd.offsets.MonthEnd(0)


def _previous_quarter_end(q_end: pd.Series) -> pd.Series:
    return pd.to_datetime(q_end) - pd.offsets.QuarterEnd()


def _load_formal_events() -> pd.DataFrame:
    income = _load_partitions(
        RAW_RQ / "cn_cs_fin" / "is" / "ALL",
        [
            "secu_code",
            "quarter",
            "info_date",
            "operating_revenue",
            "net_profit_parent_company",
        ],
    )
    balance = _load_partitions(
        RAW_RQ / "cn_cs_fin" / "bs" / "ALL",
        ["secu_code", "quarter", "info_date", "equity_parent_company"],
    )
    income["info_date"] = pd.to_datetime(income["info_date"], errors="coerce").dt.normalize()
    income["quarter_end"] = _quarter_to_end(income["quarter"])
    income["secu_code"] = income["secu_code"].astype(str)
    income = income.dropna(subset=["secu_code", "quarter_end", "info_date"])
    income = income.drop_duplicates(["secu_code", "quarter_end", "info_date"], keep="last")
    income["quarter_num"] = income["quarter_end"].dt.quarter
    income["prev_quarter_end"] = _previous_quarter_end(income["quarter_end"])

    # Use the latest available version for prior-quarter cumulative values.
    # The current row's info_date remains the PIT visibility date of the
    # derived single-quarter metric.
    prev_latest = income[
        ["secu_code", "quarter_end", "info_date", "operating_revenue", "net_profit_parent_company"]
    ].sort_values(["secu_code", "quarter_end", "info_date"]).drop_duplicates(
        ["secu_code", "quarter_end"], keep="last"
    )
    prev_latest = prev_latest.rename(
        columns={
            "quarter_end": "prev_quarter_end",
            "operating_revenue": "operating_revenue_prev_cum",
            "net_profit_parent_company": "net_profit_prev_cum",
        }
    )[["secu_code", "prev_quarter_end", "operating_revenue_prev_cum", "net_profit_prev_cum"]]
    merged = income.merge(prev_latest, on=["secu_code", "prev_quarter_end"], how="left")

    q1_mask = merged["quarter_num"].eq(1)
    merged["revenue_single_q"] = np.where(
        q1_mask,
        merged["operating_revenue"],
        merged["operating_revenue"] - merged["operating_revenue_prev_cum"],
    )
    merged["net_profit_single_q"] = np.where(
        q1_mask,
        merged["net_profit_parent_company"],
        merged["net_profit_parent_company"] - merged["net_profit_prev_cum"],
    )

    same_prev = merged[
        ["secu_code", "quarter_end", "info_date", "revenue_single_q", "net_profit_single_q"]
    ].sort_values(["secu_code", "quarter_end", "info_date"]).drop_duplicates(
        ["secu_code", "quarter_end"], keep="last"
    )
    same_prev["quarter_end"] = same_prev["quarter_end"] + pd.DateOffset(years=1)
    same_prev = same_prev.rename(
        columns={
            "revenue_single_q": "revenue_single_q_py",
            "net_profit_single_q": "net_profit_single_q_py",
        }
    )[["secu_code", "quarter_end", "revenue_single_q_py", "net_profit_single_q_py"]]
    merged = merged.merge(same_prev, on=["secu_code", "quarter_end"], how="left")

    balance["info_date"] = pd.to_datetime(balance["info_date"], errors="coerce").dt.normalize()
    balance["quarter_end"] = _quarter_to_end(balance["quarter"])
    balance["secu_code"] = balance["secu_code"].astype(str)
    balance = balance.dropna(subset=["secu_code", "quarter_end", "info_date"])
    balance = (
        balance.sort_values(["secu_code", "quarter_end", "info_date"])
        .drop_duplicates(["secu_code", "quarter_end"], keep="last")
        .rename(columns={"equity_parent_company": "equity_parent_company_bs"})
    )
    merged = merged.merge(
        balance[["secu_code", "quarter_end", "equity_parent_company_bs"]],
        on=["secu_code", "quarter_end"],
        how="left",
    )

    with np.errstate(divide="ignore", invalid="ignore"):
        merged["roe_single_q"] = merged["net_profit_single_q"] / merged["equity_parent_company_bs"]
        merged["net_profit_yoy_single_q"] = (
            merged["net_profit_single_q"] / merged["net_profit_single_q_py"] - 1.0
        )
        merged["revenue_yoy_single_q"] = (
            merged["revenue_single_q"] / merged["revenue_single_q_py"] - 1.0
        )
    events = merged[["secu_code", "info_date", *METRIC_COLUMNS]].rename(
        columns={"info_date": "date"}
    )
    events["source_priority"] = 1
    return events


def _load_performance_events() -> pd.DataFrame:
    raw = _load_partitions(
        RAW_RQ / "cn_cs_performance",
        [
            "secu_code",
            "info_date",
            "roe_weighted",
            "roe",
            "np_parent_minority_pany_yoy",
            "operating_revenue_yoy",
        ],
    )
    raw["date"] = pd.to_datetime(raw["info_date"], errors="coerce").dt.normalize()
    raw["secu_code"] = raw["secu_code"].astype(str)
    raw["roe_single_q"] = raw["roe_weighted"].where(raw["roe_weighted"].notna(), raw["roe"]) / 100.0
    raw["net_profit_yoy_single_q"] = raw["np_parent_minority_pany_yoy"] / 100.0
    raw["revenue_yoy_single_q"] = raw["operating_revenue_yoy"] / 100.0
    events = raw[["secu_code", "date", *METRIC_COLUMNS]].dropna(subset=["date", "secu_code"])
    events["source_priority"] = 3
    return events


def _load_forecast_events() -> pd.DataFrame:
    raw = _load_partitions(
        RAW_RQ / "cn_cs_forecast",
        [
            "secu_code",
            "info_date",
            "forecast_growth_rate_floor",
            "forecast_growth_rate_ceiling",
            "net_profit_yoy_const_forecast",
        ],
    )
    raw["date"] = pd.to_datetime(raw["info_date"], errors="coerce").dt.normalize()
    raw["secu_code"] = raw["secu_code"].astype(str)
    midpoint = raw[["forecast_growth_rate_floor", "forecast_growth_rate_ceiling"]].mean(axis=1)
    raw["net_profit_yoy_single_q"] = raw["net_profit_yoy_const_forecast"].where(
        raw["net_profit_yoy_const_forecast"].notna(),
        midpoint,
    ) / 100.0
    raw["roe_single_q"] = np.nan
    raw["revenue_yoy_single_q"] = np.nan
    events = raw[["secu_code", "date", *METRIC_COLUMNS]].dropna(subset=["date", "secu_code"])
    events["source_priority"] = 2
    return events


def _coalesce_events(events: pd.DataFrame) -> pd.DataFrame:
    events = events.sort_values(["secu_code", "date", "source_priority"])
    rows: list[pd.DataFrame] = []
    for metric in METRIC_COLUMNS:
        part = (
            events.dropna(subset=[metric])
            .sort_values(["secu_code", "date", "source_priority"])
            .drop_duplicates(["secu_code", "date"], keep="last")[["secu_code", "date", metric]]
        )
        rows.append(part.set_index(["secu_code", "date"]))
    combined = pd.concat(rows, axis=1).reset_index()
    return combined.sort_values(["date", "secu_code"])


def _month_end_calendar(max_date: pd.Timestamp) -> pd.DatetimeIndex:
    cal = pd.read_parquet(RAW_RQ / "trading_calendar" / "calendar.parquet")
    days = pd.to_datetime(
        cal.loc[cal["market"].eq("cn"), "trading_date"],
        errors="coerce",
    ).dropna()
    days = pd.DatetimeIndex(days.sort_values().unique())
    days = days[(days >= "2005-01-01") & (days <= max_date)]
    return pd.DatetimeIndex(pd.Series(days).groupby(days.to_period("M")).max().to_list())


def _industry_code_to_index() -> dict[float, str]:
    df = MatrixAdapter(MATRIX_ROOT, code_style="wind", auto_update=False).get_matrix(
        INDUSTRY_INDEX_MAP_MATRIX,
        warn_stale=False,
    )
    row = df.iloc[0]
    return {float(v): str(k) for k, v in row.dropna().items()}


def _mad_mean(values: pd.Series) -> float:
    x = pd.to_numeric(values, errors="coerce").dropna()
    if x.empty:
        return np.nan
    median = x.median()
    mad = (x - median).abs().median()
    if pd.notna(mad) and mad > 0:
        width = 3.0 * 1.4826 * mad
        x = x.clip(lower=median - width, upper=median + width)
    return float(x.mean())


def _build_monthly_frames(events: pd.DataFrame) -> tuple[dict[str, pd.DataFrame], pd.DataFrame, dict[str, object]]:
    max_event_date = pd.to_datetime(events["date"], errors="coerce").max()
    if pd.isna(max_event_date):
        raise ValueError("no valid financial event date")
    month_ends = _month_end_calendar(max_event_date)
    adapter = MatrixAdapter(MATRIX_ROOT, code_style="wind", auto_update=False)
    industry_state = adapter.load_state_panel(INDUSTRY_STATE_MATRIX, calendar=month_ends)
    code_to_index = _industry_code_to_index()
    industry_index = industry_state.replace(code_to_index)

    frames: dict[str, pd.DataFrame] = {}
    count_frames: list[pd.DataFrame] = []
    industry_symbols = [f"CI005{i:03d}" for i in range(1, 31)]

    for metric in METRIC_COLUMNS:
        pivot = events.pivot_table(index="date", columns="secu_code", values=metric, aggfunc="last")
        panel = pivot.reindex(month_ends.union(pivot.index)).sort_index().ffill().reindex(month_ends)
        aligned_industry = industry_index.reindex(index=panel.index, columns=panel.columns)

        long = (
            pd.concat(
                [
                    panel.stack(future_stack=True).rename("value"),
                    aligned_industry.stack(future_stack=True).rename("industry_index_code"),
                ],
                axis=1,
            )
            .dropna(subset=["value", "industry_index_code"])
            .reset_index()
            .rename(columns={"level_0": "date", "level_1": "secu_code"})
        )
        grouped = (
            long.groupby(["date", "industry_index_code"], observed=True)["value"]
            .apply(_mad_mean)
            .rename(metric)
            .reset_index()
        )
        frame = grouped.pivot(index="date", columns="industry_index_code", values=metric)
        frames[metric] = frame.reindex(index=month_ends, columns=industry_symbols)

        counts = (
            long.groupby(["date", "industry_index_code"], observed=True)["secu_code"]
            .nunique()
            .rename(metric)
            .reset_index()
            .pivot(index="date", columns="industry_index_code", values=metric)
            .reindex(index=month_ends, columns=industry_symbols)
        )
        count_frames.append(counts)

    n_count = pd.concat(count_frames).groupby(level=0).min()
    summary = {
        "event_rows": int(len(events)),
        "month_end_count": int(len(month_ends)),
        "industry_count": len(industry_symbols),
        "start": str(month_ends.min().date()) if len(month_ends) else None,
        "end": str(month_ends.max().date()) if len(month_ends) else None,
        "non_null": {
            metric: int(frames[metric].notna().sum().sum()) for metric in METRIC_COLUMNS
        },
        "n_count_non_null": int(n_count.notna().sum().sum()),
    }
    return frames, n_count, summary


def _frame_to_long(frame: pd.DataFrame, field: str) -> pd.DataFrame:
    return (
        frame.stack(future_stack=True)
        .rename(field)
        .reset_index()
        .rename(columns={"level_0": "date", "level_1": "industry_index_code"})
    )


def _write_matrix(frame: pd.DataFrame, *, matrix_name: str, field: str, today: str) -> list[Path]:
    industry_symbols = [f"CI005{i:03d}" for i in range(1, 31)]
    long_df = _frame_to_long(frame, field)
    return MatrixBuilder(MATRIX_ROOT).build_from_raw(
        raw_df=long_df,
        matrix_name=matrix_name,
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
            "matrix_source": (
                "ricequant.cn_cs_fin/is/ALL + cn_cs_fin/bs/ALL + "
                "cn_cs_performance + cn_cs_forecast + gild CITIC industry"
            ),
            "transform_desc": (
                "TEAM p10 base industry financial metric: latest visible stock-level "
                "single-quarter metrics, forecast/performance/formal PIT events, "
                "industry MAD clipping, equal-weight industry mean."
            ),
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "TEAM industry rotation strict financial data repair",
            "raw_path": ".data/raw/ricequant/",
            "raw_fields": [
                "cn_cs_fin/is/ALL: operating_revenue, net_profit_parent_company",
                "cn_cs_fin/bs/ALL: equity_parent_company",
                "cn_cs_performance: roe_weighted, np_parent_minority_pany_yoy, operating_revenue_yoy",
                "cn_cs_forecast: forecast_growth_rate_floor/ceiling, net_profit_yoy_const_forecast",
            ],
            "extract_snippet": (
                "build_financial_base_matrices.py: derive single-quarter values from "
                "cumulative PIT statements; overlay performance/forecast events; "
                "monthly as-of snapshot; map stocks to CITIC industry; MAD mean."
            ),
            "scope": "中信一级行业 CI005001-CI005030",
            "time_range": "",
            "adjusted": "not applicable",
            "frequency": "monthly month-end PIT snapshot",
            "known_limitations": [
                "This is a base metric matrix; final EMA smoothing, 4-week marginal change and cross-sectional ranking are intentionally not applied here.",
                "RiceQuant forecast only provides net-profit forecast fields; it does not update ROE or revenue-yoy components.",
                "RiceQuant ALL has multiple PIT versions but no Wind/Gild announcement-type tag.",
                "Formal single-quarter derivation uses the latest stored prior-quarter/year-ago version for subtraction; the current report info_date is still used as the visibility date.",
            ],
        },
        user="agent",
        version="v1",
    )


def build_frames() -> tuple[dict[str, pd.DataFrame], pd.DataFrame, dict[str, object]]:
    events = _coalesce_events(
        pd.concat(
            [_load_formal_events(), _load_performance_events(), _load_forecast_events()],
            ignore_index=True,
        )
    )
    return _build_monthly_frames(events)


def write_matrices(frames: dict[str, pd.DataFrame], n_count: pd.DataFrame) -> list[Path]:
    today = datetime.now(UTC).date().isoformat()
    paths: list[Path] = []
    for metric, frame in frames.items():
        paths.extend(
            _write_matrix(
                frame,
                matrix_name=f"{MATRIX_PREFIX}_{metric}",
                field=metric,
                today=today,
            )
        )
    paths.extend(
        _write_matrix(
            n_count,
            matrix_name=f"{MATRIX_PREFIX}_n_count",
            field="n_count",
            today=today,
        )
    )
    return paths


def _print_summary(summary: dict[str, object]) -> None:
    for key, value in summary.items():
        print(f"{key}: {value}")


def main(argv: Iterable[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    frames, n_count, summary = build_frames()
    _print_summary(summary)
    if args.dry_run:
        return
    for path in write_matrices(frames, n_count):
        print(f"wrote: {path}")


if __name__ == "__main__":
    main()

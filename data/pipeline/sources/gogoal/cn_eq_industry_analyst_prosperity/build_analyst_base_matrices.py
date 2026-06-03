"""Build TEAM analyst-prosperity base matrices from GoGoal report data."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from quant_core.data.adapter import MatrixAdapter, raw_to_matrix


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
        "forecast_roe",
    ]
    frames: list[pd.DataFrame] = []
    for path in _parquet_files(RAW_GOGOAL / "report"):
        try:
            year = int(path.stem)
        except ValueError:
            year = None
        if start_year is not None and year is not None and year < start_year:
            continue
        if end_year is not None and year is not None and year > end_year:
            continue
        frames.append(pd.read_parquet(path, columns=cols))
    if not frames:
        return pd.DataFrame(columns=cols)
    reports = pd.concat(frames, ignore_index=True)
    reports["date"] = pd.to_datetime(reports["create_date"], errors="coerce").dt.normalize()
    reports["stock_code_wind"] = reports["stock_code"].map(_to_wind_code)
    reports["stock_code_digits"] = reports["stock_code"].map(_digits)
    reports["report_year"] = pd.to_numeric(reports["report_year"], errors="coerce").astype("Int64")
    reports["report_quarter"] = pd.to_numeric(
        reports["report_quarter"], errors="coerce"
    ).astype("Int64")
    reports["forecast_np"] = pd.to_numeric(reports["forecast_np"], errors="coerce")
    reports["forecast_roe_pct"] = pd.to_numeric(reports["forecast_roe"], errors="coerce")
    reliability_ok = reports["report_type"].ne(21) | reports["reliability"].fillna(0).ge(5)
    roe_ok = reports["forecast_roe_pct"].between(-100, 100) & reports["forecast_roe_pct"].abs().gt(0.1)
    reports = reports[
        reliability_ok
        & reports["report_quarter"].eq(4)
        & reports["date"].notna()
        & reports["stock_code_wind"].notna()
        & reports["report_year"].notna()
        & reports["forecast_np"].notna()
        & roe_ok
    ].copy()
    reports["forecast_roe_ratio"] = reports["forecast_roe_pct"] / 100.0
    reports["implied_equity"] = reports["forecast_np"] / reports["forecast_roe_ratio"]
    reports = reports.replace([np.inf, -np.inf], np.nan)
    reports = reports.dropna(subset=["implied_equity"])
    reports = reports[reports["implied_equity"].gt(0)]
    reports["organ_id"] = pd.to_numeric(reports["organ_id"], errors="coerce").astype("Int64")
    reports = reports.dropna(subset=["organ_id"])
    return reports.sort_values("date").reset_index(drop=True)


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
    df = pd.read_parquet(MATRIX_ROOT / f"{INDUSTRY_INDEX_MAP_MATRIX}.parquet")
    row = df.iloc[0]
    return {float(v): str(k) for k, v in row.dropna().items()}


def _fy_weights(date: pd.Timestamp) -> tuple[int, int, float, float]:
    completed_quarters = (date.month - 1) // 3
    current_weight = max(0.0, (4 - completed_quarters) / 4.0)
    next_weight = 1.0 - current_weight
    return date.year, date.year + 1, current_weight, next_weight


def _weighted_pair(y1: pd.Series, y2: pd.Series, w1: float, w2: float) -> pd.Series:
    denom = y1.notna().astype(float) * w1 + y2.notna().astype(float) * w2
    out = y1.fillna(0) * w1 + y2.fillna(0) * w2
    return out.where(denom.eq(0), out / denom).where(denom.gt(0))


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


def _organ_industry_panel(
    reports: pd.DataFrame,
    month_ends: pd.DatetimeIndex,
) -> tuple[pd.DataFrame, dict[str, object]]:
    adapter = MatrixAdapter(MATRIX_ROOT, code_style="wind", auto_update=False)
    industry_state = adapter.load_state_panel(INDUSTRY_STATE_MATRIX, calendar=month_ends)
    code_to_index = _industry_code_to_index()
    industry_index = industry_state.replace(code_to_index)
    report_dates = reports["date"].to_numpy()

    rows: list[pd.DataFrame] = []
    window_days = pd.Timedelta(days=122)
    for date in month_ends:
        start_date = date - window_days
        start_idx = report_dates.searchsorted(np.datetime64(start_date), side="left")
        end_idx = report_dates.searchsorted(np.datetime64(date), side="right")
        window = reports.iloc[start_idx:end_idx]
        if window.empty:
            continue
        year1, year2, w1, w2 = _fy_weights(date)
        window = window[window["report_year"].isin([year1, year2])].copy()
        if window.empty:
            continue
        ind_row = industry_index.loc[date]
        window["industry_index_code"] = window["stock_code_wind"].map(ind_row)
        window = window.dropna(subset=["industry_index_code"])
        if window.empty:
            continue
        latest = (
            window.sort_values("date")
            .drop_duplicates(["organ_id", "stock_code_wind", "report_year"], keep="last")
            .copy()
        )
        industry_stock_count = ind_row.value_counts(dropna=True)
        latest["industry_stock_total"] = latest["industry_index_code"].map(industry_stock_count)

        stock_year = (
            latest.groupby(["organ_id", "stock_code_wind", "report_year"], observed=True)
            .agg(
                forecast_np=("forecast_np", "last"),
                implied_equity=("implied_equity", "last"),
                accuracy_score=("accuracy_score", "last"),
                industry_index_code=("industry_index_code", "last"),
                industry_stock_total=("industry_stock_total", "last"),
            )
            .reset_index()
        )
        industry_year = (
            stock_year.groupby(["organ_id", "industry_index_code", "report_year"], observed=True)
            .agg(
                forecast_np=("forecast_np", "sum"),
                implied_equity=("implied_equity", "sum"),
                stock_n=("stock_code_wind", "nunique"),
                industry_stock_total=("industry_stock_total", "max"),
                accuracy_score=("accuracy_score", "mean"),
            )
            .reset_index()
        )
        industry_year["annual_roe"] = industry_year["forecast_np"] / industry_year["implied_equity"]
        market_year = (
            stock_year.groupby(["organ_id", "report_year"], observed=True)
            .agg(
                forecast_np=("forecast_np", "sum"),
                implied_equity=("implied_equity", "sum"),
            )
            .reset_index()
        )
        market_year["market_annual_roe"] = market_year["forecast_np"] / market_year["implied_equity"]

        ind_pivot = industry_year.pivot_table(
            index=["organ_id", "industry_index_code"],
            columns="report_year",
            values="annual_roe",
            aggfunc="last",
        )
        mkt_pivot = market_year.pivot_table(
            index="organ_id",
            columns="report_year",
            values="market_annual_roe",
            aggfunc="last",
        )
        coverage = (
            industry_year.groupby(["organ_id", "industry_index_code"], observed=True)
            .agg(
                stock_n=("stock_n", "max"),
                industry_stock_total=("industry_stock_total", "max"),
                accuracy_score=("accuracy_score", "mean"),
            )
            .reset_index()
            .set_index(["organ_id", "industry_index_code"])
        )
        panel = coverage.copy()
        panel["roe_fttm"] = _weighted_pair(
            ind_pivot.get(year1), ind_pivot.get(year2), w1, w2
        )
        organ_market = _weighted_pair(mkt_pivot.get(year1), mkt_pivot.get(year2), w1, w2)
        panel = panel.reset_index()
        panel["market_roe_fttm"] = panel["organ_id"].map(organ_market)
        panel["relative_roe_fttm"] = panel["roe_fttm"] - panel["market_roe_fttm"]
        panel["coverage_ratio"] = panel["stock_n"] / panel["industry_stock_total"]
        panel["date"] = date
        rows.append(panel.dropna(subset=["roe_fttm", "relative_roe_fttm", "coverage_ratio"]))

    if not rows:
        empty = pd.DataFrame(
            columns=[
                "date",
                "organ_id",
                "industry_index_code",
                "roe_fttm",
                "relative_roe_fttm",
                "coverage_ratio",
                "accuracy_score",
            ]
        )
        return empty, {"organ_industry_rows": 0}
    panel = pd.concat(rows, ignore_index=True)
    panel = panel.sort_values(["organ_id", "industry_index_code", "date"])
    panel["relative_roe_delta"] = panel.groupby(
        ["organ_id", "industry_index_code"], observed=True
    )["relative_roe_fttm"].diff()
    panel["up_flag"] = panel["relative_roe_delta"].gt(0)
    summary = {
        "organ_industry_rows": int(len(panel)),
        "organ_count": int(panel["organ_id"].nunique()),
        "industry_count": int(panel["industry_index_code"].nunique()),
        "start": str(panel["date"].min().date()) if len(panel) else None,
        "end": str(panel["date"].max().date()) if len(panel) else None,
    }
    return panel, summary


def _aggregate_matrices(panel: pd.DataFrame, month_ends: pd.DatetimeIndex) -> tuple[dict[str, pd.DataFrame], dict[str, object]]:
    industry_symbols = [f"CI005{i:03d}" for i in range(1, 31)]
    if panel.empty:
        frames = {
            field: pd.DataFrame(index=month_ends, columns=industry_symbols, dtype="float64")
            for field in OUT_FIELDS
        }
        return frames, {"selected_rows": 0}

    selected = (
        panel.dropna(subset=["relative_roe_delta"])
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
                "roe_fttm_weighted": _weighted_mean(g, "roe_fttm"),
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
        "selected_rows": int(len(selected)),
        "selected_organ_month_industry": int(
            selected[["date", "industry_index_code", "organ_id"]].drop_duplicates().shape[0]
        ),
        "non_null": {field: int(frames[field].notna().sum().sum()) for field in OUT_FIELDS},
    }
    return frames, summary


def _frame_to_long(frame: pd.DataFrame, field: str) -> pd.DataFrame:
    return (
        frame.stack(future_stack=True)
        .rename(field)
        .reset_index()
        .rename(columns={"level_0": "date", "level_1": "industry_index_code"})
    )


def _write_one(frame: pd.DataFrame, *, field: str, today: str) -> list[Path]:
    industry_symbols = [f"CI005{i:03d}" for i in range(1, 31)]
    return raw_to_matrix(
        raw_df=_frame_to_long(frame, field),
        matrix_name=f"{MATRIX_PREFIX}_{field}",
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
            "matrix_source": "gogoal.report + report_author + author_acc_eval + gild CITIC industry",
            "transform_desc": (
                "TEAM p14-p15 analyst base: bottom-up organ-stock annual ROE forecasts, "
                "FY1/FY2 quarterly blend to ROE_FTTM proxy, relative-to-market monthly "
                "change, top-80% coverage institution diffusion."
            ),
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "TEAM industry rotation strict analyst data repair",
            "raw_path": ".data/raw/gogoal/",
            "raw_fields": [
                "report: report_id, stock_code, organ_id, create_date, report_year, report_quarter, forecast_np, forecast_roe",
                "report_author: report_id, author_id, is_main, rank",
                "author_acc_eval: author_id, stock_code, report_year, star_rating_1ym",
            ],
            "extract_snippet": (
                "build_analyst_base_matrices.py: latest 4-month organ-stock-year report; "
                "sum forecast_np / sum implied_equity by organ-industry-year; blend FY1/FY2; "
                "relative ROE delta; aggregate selected top-80% coverage organs."
            ),
            "scope": "中信一级行业 CI005001-CI005030",
            "time_range": "",
            "adjusted": "not applicable",
            "frequency": "monthly month-end PIT snapshot",
            "known_limitations": [
                "GoGoal forecast_roe is mainly annual forecast; ROE_FTTM is approximated by FY1/FY2 quarterly weights.",
                "The report does not disclose exact institution-importance and analyst-accuracy weighting formulas; weighted matrices use coverage_ratio * star_rating_1ym/5 as an auditable candidate.",
                "FY1/FY2 weights use calendar-quarter progress, not company-level published-quarter ratio.",
                "GoGoal sentiment_* derived tables are not used as primary inputs.",
            ],
        },
        matrix_root=MATRIX_ROOT,
        user="agent",
        version="v1",
    )


def build_frames(
    *,
    start: str | None = None,
    end: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> tuple[dict[str, pd.DataFrame], dict[str, object]]:
    reports = _attach_accuracy(_load_reports(start_year=start_year, end_year=end_year))
    if reports.empty:
        raise ValueError("no usable GoGoal report rows")
    max_date = pd.to_datetime(reports["date"], errors="coerce").max()
    month_ends = _month_end_calendar(max_date, start=start, end=end)
    panel, panel_summary = _organ_industry_panel(reports, month_ends)
    frames, agg_summary = _aggregate_matrices(panel, month_ends)
    summary = {
        "report_rows": int(len(reports)),
        "month_end_count": int(len(month_ends)),
        **panel_summary,
        **agg_summary,
    }
    return frames, summary


def write_matrices(frames: dict[str, pd.DataFrame]) -> list[Path]:
    today = datetime.now(UTC).date().isoformat()
    paths: list[Path] = []
    for field in OUT_FIELDS:
        paths.extend(_write_one(frames[field], field=field, today=today))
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
    args = parser.parse_args(argv)

    frames, summary = build_frames(
        start=args.start,
        end=args.end,
        start_year=args.start_year,
        end_year=args.end_year,
    )
    _print_summary(summary)
    if args.dry_run:
        return
    for path in write_matrices(frames):
        print(f"wrote: {path}")


if __name__ == "__main__":
    main()

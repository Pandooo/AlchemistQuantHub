from __future__ import annotations

import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件仍使用旧 matrix 入口或直接 matrix parquet 路径。"
    " 单独维护、调整或跑通前必须迁移到 quant_core.data.matrix.MatrixAdapter/MatrixBuilder "
    "或 /auto-data:matrix CLI。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 旧入口仅作历史 research 兼容；维护时必须迁移到 quant_core.data.matrix。

import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.data.adapter import MatrixAdapter


ROOT = next(p for p in Path(__file__).resolve().parents if (p / "AGENTS.md").exists())
ASOF = pd.Timestamp("2024-04-29")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-04-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-04-30.json"
OUT = Path(__file__).with_name("large_cap_research_findings.json")


def clean_float(value):
    if value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(value):
        return None
    return value


def max_drawdown(series: pd.Series) -> float | None:
    if series.empty:
        return None
    curve = (1.0 + series.fillna(0.0)).cumprod()
    dd = curve / curve.cummax() - 1.0
    return clean_float(dd.min())


def window_stats(ret: pd.Series, n: int) -> dict:
    r = ret.dropna().tail(n)
    if r.empty:
        return {"rows": 0}
    total = (1.0 + r).prod() - 1.0
    vol = r.std(ddof=0) * np.sqrt(252.0)
    return {
        "rows": int(r.shape[0]),
        "total_return": clean_float(total),
        "annualized_vol": clean_float(vol),
        "max_drawdown": max_drawdown(r),
        "mean_daily": clean_float(r.mean()),
    }


def factor_record(code: str, payload: dict) -> dict:
    analysis = payload.get("analysis") or {}
    ic = ((analysis.get("ic_series") or {}).get("windows") or {})
    dd = ((analysis.get("drawdown") or {}).get("windows") or {})
    style = payload.get("style_exposure") or {}
    windows = payload.get("windows") or {}
    return {
        "factor": code,
        "display_name": payload.get("display_name"),
        "category": payload.get("category"),
        "status": payload.get("status"),
        "last_observed_date": payload.get("last_observed_date"),
        "n_symbols": payload.get("n_symbols"),
        "latest_non_null": payload.get("latest_non_null"),
        "coverage_20": clean_float((windows.get("20") or {}).get("coverage")),
        "size_exposure": clean_float(style.get("size")),
        "beta_exposure": clean_float(style.get("beta")),
        "earnings_yield_exposure": clean_float(style.get("earnings_yield")),
        "growth_exposure": clean_float(style.get("growth")),
        "value_btop_exposure": clean_float(style.get("value_btop")),
        "ic20_mean": clean_float((ic.get("20") or {}).get("mean")),
        "ic60_mean": clean_float((ic.get("60") or {}).get("mean")),
        "ic120_mean": clean_float((ic.get("120") or {}).get("mean")),
        "ir20": clean_float((ic.get("20") or {}).get("ir")),
        "ir60": clean_float((ic.get("60") or {}).get("ir")),
        "ir120": clean_float((ic.get("120") or {}).get("ir")),
        "latest_ic": clean_float((analysis.get("ic_series") or {}).get("latest")),
        "top_dd20": clean_float((dd.get("20") or {}).get("group_top_relative_drawdown")),
        "top_dd60": clean_float((dd.get("60") or {}).get("group_top_relative_drawdown")),
        "top_dd120": clean_float((dd.get("120") or {}).get("group_top_relative_drawdown")),
        "long_short_dd60": clean_float((dd.get("60") or {}).get("long_short_drawdown")),
    }


def score_large_cap_factor(row: dict) -> float:
    size = row["size_exposure"] if row["size_exposure"] is not None else -9.0
    ic60 = row["ic60_mean"] if row["ic60_mean"] is not None else -9.0
    ic120 = row["ic120_mean"] if row["ic120_mean"] is not None else -9.0
    dd60 = row["top_dd60"] if row["top_dd60"] is not None else -1.0
    cov = row["coverage_20"] if row["coverage_20"] is not None else 0.0
    beta_penalty = abs(row["beta_exposure"] or 0.0) * 0.05
    return size * 1.2 + ic60 * 1.0 + ic120 * 0.6 + dd60 * 0.35 + cov * 0.05 - beta_penalty


def load_feature_summary() -> dict:
    pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    rows = [
        factor_record(code, payload)
        for code, payload in (pack.get("factor_summaries") or {}).items()
    ]
    ok_rows = [r for r in rows if r["status"] == "ok" and r["latest_non_null"]]
    ranked = sorted(
        ok_rows,
        key=lambda r: (
            r["size_exposure"] if r["size_exposure"] is not None else -9.0,
            r["ic60_mean"] if r["ic60_mean"] is not None else -9.0,
        ),
        reverse=True,
    )
    quality_ranked = sorted(ok_rows, key=score_large_cap_factor, reverse=True)
    high_size_positive_ic = [
        r for r in ok_rows
        if (r["size_exposure"] or -9) > 0.10
        and (r["ic60_mean"] or -9) > 0
        and (r["ic120_mean"] or -9) > 0
        and (r["coverage_20"] or 0) >= 0.95
    ]
    high_size_positive_ic = sorted(high_size_positive_ic, key=score_large_cap_factor, reverse=True)
    factor_count_by_category = {}
    for r in ok_rows:
        factor_count_by_category[r["category"]] = factor_count_by_category.get(r["category"], 0) + 1
    stale = [
        r for r in rows
        if r["last_observed_date"] and r["last_observed_date"] < "2024-04-29"
    ]
    return {
        "factor_pool": pack.get("factor_pool"),
        "resource_counts": {
            "all": len(manifest.get("resources") or []),
            "factor_cache": sum(1 for x in manifest.get("resources", []) if x.get("source_type") == "factor_cache"),
            "factor_standard": sum(1 for x in manifest.get("resources", []) if x.get("source_type") == "factor_standard"),
            "matrix": sum(1 for x in manifest.get("resources", []) if x.get("source_type") == "matrix"),
        },
        "factor_count_by_category": factor_count_by_category,
        "top_by_size_exposure": ranked[:20],
        "top_large_cap_quality_rank": quality_ranked[:20],
        "high_size_positive_ic": high_size_positive_ic[:30],
        "most_negative_size_exposure": sorted(
            ok_rows,
            key=lambda r: r["size_exposure"] if r["size_exposure"] is not None else 9.0,
        )[:15],
        "stale_factor_dates": stale[:30],
    }


def load_style_diagnostics() -> dict:
    adapter = MatrixAdapter(matrix_root=ROOT / ".data/matrix", auto_update=False)
    start = "2023-04-01"
    end = "2024-04-29"
    close = adapter.get_matrix("ricequant_cn_eq_stock_quote_1d_close", start=start, end=end, warn_stale=False)
    size = adapter.get_matrix("mkt_cn_eq_stock_barra_cne5_1d_size", start=start, end=end, warn_stale=False)
    universe = adapter.get_matrix(
        "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
        start=start,
        end=end,
        warn_stale=False,
    )
    turnover = adapter.get_matrix("ricequant_cn_eq_stock_turnover_1d_month", start=start, end=end, warn_stale=False)
    industry = adapter.get_matrix(
        "gild_cn_eq_stock_industry_zx1_firstindustrycode",
        start=start,
        end=end,
        warn_stale=False,
    )

    for df in (close, size, universe, turnover, industry):
        df.index = pd.to_datetime(df.index)
    dates = close.index.intersection(size.index).intersection(universe.index)
    dates = dates[dates <= ASOF]
    close = close.reindex(dates)
    size = size.reindex(dates)
    universe = universe.reindex(dates).fillna(0.0) > 0.5
    turnover = turnover.reindex(dates)
    industry = industry.reindex(dates).ffill()
    ret = close.pct_change(fill_method=None)
    exposure = size.shift(1)
    in_uni = universe.shift(1).eq(True)

    high_returns = []
    low_returns = []
    high_turnover = []
    low_turnover = []
    uni_turnover = []
    high_size_mean = []
    low_size_mean = []
    high_counts = []
    low_counts = []
    index = []
    latest_high_symbols = []
    latest_low_symbols = []

    for date in dates[1:]:
        valid = in_uni.loc[date] & exposure.loc[date].notna() & ret.loc[date].notna()
        n = int(valid.sum())
        if n < 50:
            continue
        ranks = exposure.loc[date, valid].rank(method="first", pct=True)
        high = ranks >= 0.80
        low = ranks <= 0.20
        high_symbols = list(ranks.index[high])
        low_symbols = list(ranks.index[low])
        high_returns.append(ret.loc[date, high_symbols].mean())
        low_returns.append(ret.loc[date, low_symbols].mean())
        high_turnover.append(turnover.loc[date, high_symbols].median())
        low_turnover.append(turnover.loc[date, low_symbols].median())
        uni_turnover.append(turnover.loc[date, valid.index[valid]].median())
        high_size_mean.append(exposure.loc[date, high_symbols].mean())
        low_size_mean.append(exposure.loc[date, low_symbols].mean())
        high_counts.append(len(high_symbols))
        low_counts.append(len(low_symbols))
        index.append(date)
        latest_high_symbols = high_symbols
        latest_low_symbols = low_symbols

    style = pd.DataFrame(
        {
            "high_size_return": high_returns,
            "low_size_return": low_returns,
            "spread_return": np.array(high_returns) - np.array(low_returns),
            "high_size_turnover_median": high_turnover,
            "low_size_turnover_median": low_turnover,
            "universe_turnover_median": uni_turnover,
            "high_size_exposure_mean": high_size_mean,
            "low_size_exposure_mean": low_size_mean,
            "high_count": high_counts,
            "low_count": low_counts,
        },
        index=pd.DatetimeIndex(index),
    )

    latest_date = style.index.max()
    ind_latest = industry.loc[latest_date]
    high_industry = ind_latest.reindex(latest_high_symbols).value_counts(dropna=True).head(10)
    low_industry = ind_latest.reindex(latest_low_symbols).value_counts(dropna=True).head(10)
    latest_size = size.loc[latest_date]
    latest_uni = universe.loc[latest_date]
    valid_latest = latest_uni & latest_size.notna()

    return {
        "latest_date": latest_date.strftime("%Y-%m-%d"),
        "style_windows": {
            "20": {
                "high_size": window_stats(style["high_size_return"], 20),
                "low_size": window_stats(style["low_size_return"], 20),
                "spread_high_minus_low": window_stats(style["spread_return"], 20),
            },
            "60": {
                "high_size": window_stats(style["high_size_return"], 60),
                "low_size": window_stats(style["low_size_return"], 60),
                "spread_high_minus_low": window_stats(style["spread_return"], 60),
            },
            "120": {
                "high_size": window_stats(style["high_size_return"], 120),
                "low_size": window_stats(style["low_size_return"], 120),
                "spread_high_minus_low": window_stats(style["spread_return"], 120),
            },
            "252": {
                "high_size": window_stats(style["high_size_return"], 252),
                "low_size": window_stats(style["low_size_return"], 252),
                "spread_high_minus_low": window_stats(style["spread_return"], 252),
            },
        },
        "latest_turnover": {
            "high_size_median": clean_float(style["high_size_turnover_median"].iloc[-1]),
            "low_size_median": clean_float(style["low_size_turnover_median"].iloc[-1]),
            "universe_median": clean_float(style["universe_turnover_median"].iloc[-1]),
            "high_vs_universe_ratio": clean_float(style["high_size_turnover_median"].iloc[-1] / style["universe_turnover_median"].iloc[-1]),
            "low_vs_universe_ratio": clean_float(style["low_size_turnover_median"].iloc[-1] / style["universe_turnover_median"].iloc[-1]),
        },
        "latest_size_cross_section": {
            "count": int(valid_latest.sum()),
            "mean": clean_float(latest_size[valid_latest].mean()),
            "median": clean_float(latest_size[valid_latest].median()),
            "std": clean_float(latest_size[valid_latest].std(ddof=0)),
            "top_quintile_mean": clean_float(latest_size.reindex(latest_high_symbols).mean()),
            "bottom_quintile_mean": clean_float(latest_size.reindex(latest_low_symbols).mean()),
            "top_bottom_spread": clean_float(
                latest_size.reindex(latest_high_symbols).mean()
                - latest_size.reindex(latest_low_symbols).mean()
            ),
        },
        "latest_industry_top_counts": {
            "high_size": {str(k): int(v) for k, v in high_industry.items()},
            "low_size": {str(k): int(v) for k, v in low_industry.items()},
        },
        "style_series_tail": style.tail(5).reset_index().assign(index=lambda x: x["index"].dt.strftime("%Y-%m-%d")).to_dict(orient="records"),
    }


def main() -> None:
    pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    result = {
        "asof_date": str(pack["asof_date"]),
        "rebalance_date": str(pack["rebalance_date"]),
        "feature_pack_hash": pack.get("feature_pack_hash"),
        "style_state": pack.get("style_state"),
        "market_state": pack.get("market_state"),
        "feature_summary": load_feature_summary(),
        "style_diagnostics": load_style_diagnostics(),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()

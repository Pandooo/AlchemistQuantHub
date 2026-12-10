#!/usr/bin/env python3
"""Large-cap researcher screening for the 2024-06-28 AI committee pack.

The script only reads the provided PIT feature pack/resource manifest and writes
diagnostic tables inside this agent workspace.
"""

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

import csv
import json
import math
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-06-28.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-06-28.json"
OUT_DIR = Path(__file__).resolve().parent
ASOF = pd.Timestamp("2024-06-27")
CANDIDATE_CODES = [
    "LONG_MOMENTUM",
    "STD_6M",
    "NP_Q",
    "EP_TTM",
    "MAX_TURN5DRANK_OVER20D",
    "MOMENTUM_6M",
    "MKT_CAP",
    "RECON_PB_ROE",
]


def as_float(value):
    if value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(value):
        return None
    return value


def get_window(block, key, window, metric):
    return as_float(
        block.get("analysis", {})
        .get(key, {})
        .get("windows", {})
        .get(str(window), {})
        .get(metric)
    )


def normalize_index_date(index) -> pd.Series:
    if isinstance(index, pd.MultiIndex):
        values = index.get_level_values(-1)
    else:
        values = index
    return pd.to_datetime(values)


def asof_row(df: pd.DataFrame, asof: pd.Timestamp = ASOF) -> pd.Series:
    dates = normalize_index_date(df.index)
    mask = dates <= asof
    if not mask.any():
        return pd.Series(dtype="float64")
    return df.loc[mask].iloc[-1]


def normalize_symbol(symbol) -> str:
    text = str(symbol)
    if text.endswith(".SZ"):
        return text[:-3] + ".XSHE"
    if text.endswith(".SH"):
        return text[:-3] + ".XSHG"
    if text.endswith(".BJ"):
        return text[:-3] + ".BJSE"
    return text


def normalize_series_symbols(series: pd.Series) -> pd.Series:
    series = series.copy()
    series.index = [normalize_symbol(x) for x in series.index]
    return series


def top_industry_bias(score: pd.Series, universe: pd.Series, industry: pd.Series) -> dict:
    score = normalize_series_symbols(score)
    universe = normalize_series_symbols(universe)
    industry = normalize_series_symbols(industry)
    members = universe[universe.fillna(0).astype(float) > 0].index
    score = score.reindex(members).dropna().astype(float)
    industry = industry.reindex(score.index)
    if len(score) == 0:
        return {"status": "empty"}
    top_n = max(1, int(round(len(score) * 0.2)))
    top_symbols = score.sort_values(ascending=False).head(top_n).index
    universe_dist = industry.reindex(score.index).astype("string").fillna("NA").value_counts(normalize=True)
    top_dist = industry.reindex(top_symbols).astype("string").fillna("NA").value_counts(normalize=True)
    overweights = (top_dist - universe_dist.reindex(top_dist.index).fillna(0.0)).sort_values(ascending=False)
    return {
        "status": "ok",
        "valid_symbols": int(len(score)),
        "top_n": int(top_n),
        "top_industry_share": top_dist.head(5).to_dict(),
        "top_industry_overweight": overweights.head(5).to_dict(),
        "top_hhi": float((top_dist * top_dist).sum()),
        "universe_hhi": float((universe_dist * universe_dist).sum()),
    }


def main() -> None:
    pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    matrix_resources = [
        {
            "name": r.get("name"),
            "role": r.get("role"),
            "metadata_md": r.get("metadata_md"),
            "max_observed_date": r.get("max_observed_date"),
        }
        for r in manifest["resources"]
        if r.get("source_type") == "matrix"
    ]

    rows = []
    for code, item in pack["factor_summaries"].items():
        ic20 = get_window(item, "ic_series", 20, "mean")
        ic60 = get_window(item, "ic_series", 60, "mean")
        ic120 = get_window(item, "ic_series", 120, "mean")
        ir20 = get_window(item, "ic_series", 20, "ir")
        ir60 = get_window(item, "ic_series", 60, "ir")
        dd20 = get_window(item, "drawdown", 20, "group_top_relative_drawdown")
        dd60 = get_window(item, "drawdown", 60, "group_top_relative_drawdown")
        exp = item.get("style_exposure", {})
        size = as_float(exp.get("size"))
        beta = as_float(exp.get("beta"))
        ey = as_float(exp.get("earnings_yield"))
        value_btop = as_float(exp.get("value_btop"))
        growth = as_float(exp.get("growth"))
        coverage20 = as_float(item.get("windows", {}).get("20", {}).get("coverage"))
        latest_non_null = as_float(item.get("latest_non_null"))

        good_ic_count = sum((v or 0.0) > 0.05 for v in (ic20, ic60, ic120))
        stable_ic = min(v for v in (ic20, ic60, ic120) if v is not None) if all(v is not None for v in (ic20, ic60, ic120)) else None
        risk_penalty = abs(min(dd20 or 0.0, dd60 or 0.0))
        screen_score = (
            1.3 * max(size or 0.0, 0.0)
            + 0.9 * max(stable_ic or 0.0, 0.0)
            + 0.35 * max(ey or 0.0, 0.0)
            - 0.25 * risk_penalty
            - (0.15 if latest_non_null is not None and latest_non_null < 790 else 0.0)
        )
        rows.append(
            {
                "factor": code,
                "display_name": item.get("display_name"),
                "category": item.get("category"),
                "size_exp": size,
                "beta_exp": beta,
                "earnings_yield_exp": ey,
                "value_btop_exp": value_btop,
                "growth_exp": growth,
                "ic20": ic20,
                "ic60": ic60,
                "ic120": ic120,
                "ir20": ir20,
                "ir60": ir60,
                "dd20_top_rel": dd20,
                "dd60_top_rel": dd60,
                "coverage20": coverage20,
                "latest_non_null": latest_non_null,
                "good_ic_windows": good_ic_count,
                "large_cap_screen_score": screen_score,
            }
        )

    rows_sorted = sorted(rows, key=lambda x: x["large_cap_screen_score"], reverse=True)
    positive_size = [r for r in rows if (r["size_exp"] or 0) > 0.20]
    positive_size_sorted = sorted(positive_size, key=lambda x: (x["size_exp"] or -99), reverse=True)
    robust_large_cap = [
        r
        for r in rows_sorted
        if (r["size_exp"] or 0) > 0.20
        and min(r["ic20"] or -9, r["ic60"] or -9, r["ic120"] or -9) > 0.03
        and (r["latest_non_null"] or 0) >= 790
    ]

    by_category = {}
    for r in positive_size:
        cat = r["category"] or "unknown"
        by_category.setdefault(cat, {"count": 0, "avg_size_exp": 0.0, "avg_ic60": 0.0})
        by_category[cat]["count"] += 1
        by_category[cat]["avg_size_exp"] += r["size_exp"] or 0.0
        by_category[cat]["avg_ic60"] += r["ic60"] or 0.0
    for item in by_category.values():
        item["avg_size_exp"] /= item["count"]
        item["avg_ic60"] /= item["count"]

    cache_paths = {
        r["name"]: ROOT / r["path"]
        for r in manifest["resources"]
        if r.get("source_type") == "factor_cache" and r.get("name") in CANDIDATE_CODES
    }
    universe = asof_row(
        pd.read_parquet(ROOT / ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet")
    )
    industry = asof_row(
        pd.read_parquet(ROOT / ".data/matrix/gild_cn_eq_stock_industry_zx1_firstindustrycode.parquet")
    )
    candidate_industry_bias = {}
    for code, path in cache_paths.items():
        score = asof_row(pd.read_parquet(path))
        candidate_industry_bias[code] = top_industry_bias(score, universe, industry)

    summary = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "universe": pack["universe"],
        "large_cap_style_state": pack["style_state"]["styles"]["large_cap"]["inputs"]["size"],
        "market_state": {
            "benchmark_returns": pack["market_state"]["returns"]["benchmark"],
            "turnover": pack["market_state"]["turnover"],
            "fed_model": pack["market_state"]["fed_model"],
            "index_indicators": pack["market_state"]["index_indicators"],
            "industry": pack["market_state"]["industry"],
        },
        "matrix_resources": matrix_resources,
        "factor_pool_counts": pack["factor_pool"],
        "positive_size_factor_count": len(positive_size),
        "positive_size_category_summary": by_category,
        "top_by_size_exposure": positive_size_sorted[:25],
        "large_cap_screen_top30": rows_sorted[:30],
        "robust_large_cap_candidates": robust_large_cap[:30],
        "candidate_industry_bias": candidate_industry_bias,
        "negative_or_weak_size_with_high_ic_examples": [
            r
            for r in sorted(rows, key=lambda x: x["ic60"] or -99, reverse=True)
            if (r["size_exp"] or 0) < 0.05
        ][:20],
    }

    (OUT_DIR / "large_cap_analysis_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    csv_path = OUT_DIR / "factor_large_cap_screen.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows_sorted[0].keys()))
        writer.writeheader()
        writer.writerows(rows_sorted)

    print(json.dumps({
        "summary_path": str(OUT_DIR / "large_cap_analysis_summary.json"),
        "csv_path": str(csv_path),
        "positive_size_factor_count": len(positive_size),
        "top_candidates": [r["factor"] for r in robust_large_cap[:10]],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()

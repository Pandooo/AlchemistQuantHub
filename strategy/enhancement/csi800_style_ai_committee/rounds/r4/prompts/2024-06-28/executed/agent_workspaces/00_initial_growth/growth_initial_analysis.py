import json
from pathlib import Path


ROOT = Path.cwd()
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-06-28.json"
OUT = Path(__file__).resolve().parent / "growth_initial_analysis.json"


def window_metric(summary, window, key, default=None):
    return (
        summary.get("analysis", {})
        .get("ic_series", {})
        .get("windows", {})
        .get(str(window), {})
        .get(key, default)
    )


def drawdown(summary, window, key, default=None):
    return (
        summary.get("analysis", {})
        .get("drawdown", {})
        .get("windows", {})
        .get(str(window), {})
        .get(key, default)
    )


def score_row(code, summary):
    exposure = summary.get("style_exposure") or {}
    ic20 = window_metric(summary, 20, "mean")
    ic60 = window_metric(summary, 60, "mean")
    ic120 = window_metric(summary, 120, "mean")
    ir20 = window_metric(summary, 20, "ir")
    ir60 = window_metric(summary, 60, "ir")
    ir120 = window_metric(summary, 120, "ir")
    latest_ic = summary.get("analysis", {}).get("ic_series", {}).get("latest")
    d20 = drawdown(summary, 20, "group_top_relative_drawdown")
    d60 = drawdown(summary, 60, "group_top_relative_drawdown")
    d120 = drawdown(summary, 120, "group_top_relative_drawdown")

    vals = [v for v in [ic20, ic60, ic120] if isinstance(v, (int, float))]
    positive_windows = sum(1 for v in vals if v > 0)
    recent_penalty = min(ic20 or 0, 0) * 1.5
    growth_exposure = exposure.get("growth") or 0
    value_exposure = exposure.get("value_btop") or 0
    size_exposure = exposure.get("size") or 0
    beta_exposure = exposure.get("beta") or 0
    drawdown_penalty = min(d20 or 0, 0) * 0.5 + min(d60 or 0, 0) * 0.25

    composite = (
        2.0 * (ic20 or 0)
        + 1.2 * (ic60 or 0)
        + 0.8 * (ic120 or 0)
        + 0.35 * growth_exposure
        - 0.15 * abs(value_exposure)
        - 0.08 * max(size_exposure, 0)
        - 0.08 * abs(beta_exposure)
        + drawdown_penalty
        + recent_penalty
        + 0.03 * positive_windows
    )

    return {
        "factor": code,
        "category": summary.get("category"),
        "display_name": summary.get("display_name"),
        "last_observed_date": summary.get("last_observed_date"),
        "latest_non_null": summary.get("latest_non_null"),
        "growth_exposure": growth_exposure,
        "value_btop_exposure": value_exposure,
        "earnings_yield_exposure": exposure.get("earnings_yield"),
        "size_exposure": size_exposure,
        "beta_exposure": beta_exposure,
        "ic20_mean": ic20,
        "ic60_mean": ic60,
        "ic120_mean": ic120,
        "ir20": ir20,
        "ir60": ir60,
        "ir120": ir120,
        "latest_ic": latest_ic,
        "dd20_top_rel": d20,
        "dd60_top_rel": d60,
        "dd120_top_rel": d120,
        "positive_ic_windows": positive_windows,
        "composite": composite,
    }


with FEATURE_PACK.open("r", encoding="utf-8") as f:
    pack = json.load(f)

rows = [score_row(code, summary) for code, summary in pack["factor_summaries"].items()]
growth_rows = [r for r in rows if r["category"] == "growth"]
growth_positive = [
    r
    for r in growth_rows
    if (r["ic20_mean"] or 0) > 0
    and (r["ic60_mean"] or 0) > 0
    and (r["latest_non_null"] or 0) >= 760
]
growth_exposure_positive = [
    r
    for r in rows
    if (r["growth_exposure"] or 0) > 0.05
    and (r["ic20_mean"] or 0) > 0
    and (r["ic60_mean"] or 0) > 0
    and (r["latest_non_null"] or 0) >= 760
]
all_rank = sorted(rows, key=lambda x: x["composite"], reverse=True)
growth_rank = sorted(growth_rows, key=lambda x: x["composite"], reverse=True)
growth_exposure_rank = sorted(growth_exposure_positive, key=lambda x: x["composite"], reverse=True)

rejected_growth = sorted(
    [
        r
        for r in growth_rows
        if (r["ic20_mean"] or 0) <= 0
        or (r["ic60_mean"] or 0) <= 0
        or (r["latest_non_null"] or 0) < 760
    ],
    key=lambda x: (x["ic20_mean"] or -9, x["ic60_mean"] or -9),
)

out = {
    "asof_date": pack["asof_date"],
    "rebalance_date": pack["rebalance_date"],
    "market_state": {
        "benchmark_return_20d": pack["market_state"]["returns"]["benchmark"]["return_windows"]["20"],
        "benchmark_return_60d": pack["market_state"]["returns"]["benchmark"]["return_windows"]["60"],
        "benchmark_return_120d": pack["market_state"]["returns"]["benchmark"]["return_windows"]["120"],
        "benchmark_vol_20d": pack["market_state"]["returns"]["benchmark"]["vol_windows"]["20"],
        "turnover_median_percentile_2y": pack["market_state"]["turnover"]["median_turnover_percentile_2y"],
        "fed_spread": pack["market_state"]["fed_model"]["fed_spread"],
        "rf_percentile_5y": pack["market_state"]["fed_model"]["rf_percentile_5y"],
        "index_pe_percentile_5y": pack["market_state"]["index_indicators"]["pe_ttm"]["percentile_5y"],
        "index_pb_lf_percentile_5y": pack["market_state"]["index_indicators"]["pb_lf"]["percentile_5y"],
        "dividend_yield_percentile_5y": pack["market_state"]["index_indicators"]["dividend_yield_ttm"]["percentile_5y"],
    },
    "style_state_growth": pack["style_state"]["styles"]["growth"]["inputs"]["growth"],
    "top_growth_category": growth_rank[:20],
    "top_growth_positive": sorted(growth_positive, key=lambda x: x["composite"], reverse=True)[:20],
    "top_growth_exposure_positive_all_categories": growth_exposure_rank[:25],
    "top_all_by_composite": all_rank[:25],
    "bottom_growth_rejections": rejected_growth[:20],
}

OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(OUT)

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-12-31.json"
OUTPUT = Path(__file__).resolve().parent / "value_research_summary.json"


def pick(dct, path, default=None):
    cur = dct
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def window_metric(summary, metric, window):
    if metric == "ic_mean":
        return pick(summary, ["analysis", "ic_series", "windows", window, "mean"])
    if metric == "ic_ir":
        return pick(summary, ["analysis", "ic_series", "windows", window, "ir"])
    if metric == "group_dd":
        return pick(summary, ["analysis", "drawdown", "windows", window, "group_top_relative_drawdown"])
    if metric == "ls_dd":
        return pick(summary, ["analysis", "drawdown", "windows", window, "long_short_drawdown"])
    if metric == "coverage":
        return pick(summary, ["windows", window, "coverage"])
    return None


def main():
    pack = json.loads(FEATURE_PACK.read_text())
    records = []
    for code, summary in pack["factor_summaries"].items():
        exp = summary.get("style_exposure", {})
        coverage20 = window_metric(summary, "coverage", "20")
        coverage60 = window_metric(summary, "coverage", "60")
        ic20 = window_metric(summary, "ic_mean", "20")
        ic60 = window_metric(summary, "ic_mean", "60")
        ic120 = window_metric(summary, "ic_mean", "120")
        ir20 = window_metric(summary, "ic_ir", "20")
        ir60 = window_metric(summary, "ic_ir", "60")
        dd20 = window_metric(summary, "group_dd", "20")
        dd60 = window_metric(summary, "group_dd", "60")
        btop = exp.get("value_btop")
        ey = exp.get("earnings_yield")
        beta = exp.get("beta")
        growth = exp.get("growth")
        size = exp.get("size")
        value_avg = None if btop is None or ey is None else 0.5 * (btop + ey)
        value_min = None if btop is None or ey is None else min(btop, ey)
        defensive_value = None
        if value_avg is not None and beta is not None:
            defensive_value = value_avg - 0.25 * max(beta, 0)
        recent_ic = None
        if ic20 is not None and ic60 is not None and ic120 is not None:
            recent_ic = 0.5 * ic20 + 0.3 * ic60 + 0.2 * ic120
        records.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": summary.get("category"),
                "status": summary.get("status"),
                "latest_non_null": summary.get("latest_non_null"),
                "n_symbols": summary.get("n_symbols"),
                "coverage20": coverage20,
                "coverage60": coverage60,
                "ic20": ic20,
                "ic60": ic60,
                "ic120": ic120,
                "ir20": ir20,
                "ir60": ir60,
                "dd20": dd20,
                "dd60": dd60,
                "value_btop_exp": btop,
                "earnings_yield_exp": ey,
                "beta_exp": beta,
                "growth_exp": growth,
                "size_exp": size,
                "value_avg_exp": value_avg,
                "value_min_exp": value_min,
                "defensive_value_score": defensive_value,
                "recent_ic_score": recent_ic,
                "score_path": summary.get("score_path"),
                "source_path": summary.get("source_path"),
            }
        )

    def clean_record(r):
        return {k: v for k, v in r.items() if v is not None}

    ok_records = [r for r in records if r["status"] == "ok"]
    value_like = [
        r
        for r in ok_records
        if (r.get("value_avg_exp") is not None and r["value_avg_exp"] > 0.25)
        or r["category"] in {"value", "profit"}
    ]
    ranked = sorted(
        value_like,
        key=lambda r: (
            r.get("recent_ic_score") if r.get("recent_ic_score") is not None else -9,
            r.get("defensive_value_score") if r.get("defensive_value_score") is not None else -9,
            r.get("coverage20") if r.get("coverage20") is not None else -9,
        ),
        reverse=True,
    )
    pure_value = sorted(
        [r for r in ok_records if r.get("value_min_exp") is not None],
        key=lambda r: (r["value_min_exp"], r.get("ic60") or -9, r.get("coverage20") or -9),
        reverse=True,
    )
    recent_ic_top = sorted(
        [r for r in value_like if r.get("recent_ic_score") is not None],
        key=lambda r: r["recent_ic_score"],
        reverse=True,
    )
    low_dd_value = sorted(
        [r for r in value_like if r.get("dd60") is not None and r.get("recent_ic_score") is not None],
        key=lambda r: (r["dd60"], r["recent_ic_score"]),
        reverse=True,
    )
    negative_recent = sorted(
        [r for r in value_like if r.get("ic20") is not None],
        key=lambda r: r["ic20"],
    )

    summary = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "market_state": pack["market_state"],
        "value_style_state": pack["style_state"]["styles"]["value"],
        "universe": pack["universe"],
        "factor_pool": pack["factor_pool"],
        "top_by_combined_value_and_recent_ic": [clean_record(r) for r in ranked[:20]],
        "top_by_pure_value_exposure": [clean_record(r) for r in pure_value[:20]],
        "top_value_like_by_recent_ic": [clean_record(r) for r in recent_ic_top[:20]],
        "low_drawdown_value_like": [clean_record(r) for r in low_dd_value[:20]],
        "worst_value_like_by_ic20": [clean_record(r) for r in negative_recent[:20]],
        "selected_focus": {
            code: clean_record(next(r for r in records if r["factor"] == code))
            for code in [
                "EP_LOG_OLS_RESID",
                "DIVIDEND_RATE",
                "CFP_LOG_OLS_RESID",
                "DIV_RATIO",
                "BP_LOG_OLS_RESID",
                "BP_MRQ",
                "BP_MRQ_PCT_1Y",
                "CASH_OF_NP_TTM",
            ]
            if any(r["factor"] == code for r in records)
        },
    }
    OUTPUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(OUTPUT)


if __name__ == "__main__":
    main()

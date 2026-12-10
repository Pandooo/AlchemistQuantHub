import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-05-30.json"
OUT_DIR = Path(__file__).resolve().parent


def get(dct, *keys, default=None):
    cur = dct
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def window(fs, branch, name, win, default=None):
    return get(fs, "analysis", branch, "windows", str(win), name, default=default)


def safe_float(x, default=0.0):
    try:
        if x is None:
            return default
        return float(x)
    except Exception:
        return default


def main():
    pack = json.loads(FEATURE_PACK.read_text())
    rows = []
    for code, fs in pack["factor_summaries"].items():
        if fs.get("status") != "ok":
            continue
        exposure = fs.get("style_exposure") or {}
        coverage = safe_float(fs.get("latest_non_null")) / max(safe_float(fs.get("n_symbols"), 1), 1)
        ey = safe_float(exposure.get("earnings_yield"))
        btop = safe_float(exposure.get("value_btop"))
        beta = safe_float(exposure.get("beta"))
        growth = safe_float(exposure.get("growth"))
        size = safe_float(exposure.get("size"))
        ic20 = safe_float(window(fs, "ic_series", "mean", 20))
        ic60 = safe_float(window(fs, "ic_series", "mean", 60))
        ic120 = safe_float(window(fs, "ic_series", "mean", 120))
        ir20 = safe_float(window(fs, "ic_series", "ir", 20))
        ir60 = safe_float(window(fs, "ic_series", "ir", 60))
        latest_ic = safe_float(get(fs, "analysis", "ic_series", "latest"))
        topdd20 = safe_float(window(fs, "drawdown", "group_top_relative_drawdown", 20))
        topdd60 = safe_float(window(fs, "drawdown", "group_top_relative_drawdown", 60))
        lsdd20 = safe_float(window(fs, "drawdown", "long_short_drawdown", 20))
        value_exposure = 0.55 * ey + 0.45 * btop
        defensive_bonus = max(-beta, 0.0) * 0.15
        quality_balance = max(-abs(growth), -0.3) * 0.05
        drawdown_penalty = max(-(topdd20 + 0.08), 0.0) + max(-(lsdd20 + 0.25), 0.0) * 0.2
        coverage_penalty = max(0.9 - coverage, 0.0)
        score = (
            1.4 * value_exposure
            + 0.9 * ic60
            + 0.7 * ic20
            + 0.4 * ic120
            + defensive_bonus
            + quality_balance
            - drawdown_penalty
            - coverage_penalty
        )
        rows.append(
            {
                "factor": code,
                "display_name": fs.get("display_name"),
                "category": fs.get("category"),
                "coverage": round(coverage, 4),
                "style_earnings_yield": round(ey, 4),
                "style_value_btop": round(btop, 4),
                "style_beta": round(beta, 4),
                "style_growth": round(growth, 4),
                "style_size": round(size, 4),
                "value_exposure_score": round(value_exposure, 4),
                "ic20_mean": round(ic20, 4),
                "ic60_mean": round(ic60, 4),
                "ic120_mean": round(ic120, 4),
                "ir20": round(ir20, 4),
                "ir60": round(ir60, 4),
                "latest_ic": round(latest_ic, 4),
                "topdd20": round(topdd20, 4),
                "topdd60": round(topdd60, 4),
                "lsdd20": round(lsdd20, 4),
                "score": round(score, 4),
                "score_path": fs.get("score_path"),
                "source_path": fs.get("source_path"),
            }
        )

    value_like = [
        r
        for r in rows
        if r["category"] in {"value", "profit", "other"}
        and r["coverage"] >= 0.75
        and r["value_exposure_score"] > 0.20
    ]
    value_like.sort(key=lambda r: r["score"], reverse=True)
    category_rank = {}
    for cat in sorted({r["category"] for r in rows}):
        subset = sorted([r for r in rows if r["category"] == cat], key=lambda r: r["score"], reverse=True)[:10]
        category_rank[cat] = subset

    result = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "market_state_extract": {
            "fed_spread": get(pack, "market_state", "fed_model", "fed_spread"),
            "rf_percentile_5y": get(pack, "market_state", "fed_model", "rf_percentile_5y"),
            "pe_ttm_percentile_5y": get(pack, "market_state", "index_indicators", "pe_ttm", "percentile_5y"),
            "pb_lf_percentile_5y": get(pack, "market_state", "index_indicators", "pb_lf", "percentile_5y"),
            "dividend_yield_percentile_5y": get(pack, "market_state", "index_indicators", "dividend_yield_ttm", "percentile_5y"),
            "turnover_percentile_2y": get(pack, "market_state", "turnover", "median_turnover_percentile_2y"),
            "benchmark_return_20": get(pack, "market_state", "returns", "benchmark", "return_windows", "20"),
            "benchmark_return_60": get(pack, "market_state", "returns", "benchmark", "return_windows", "60"),
            "benchmark_return_120": get(pack, "market_state", "returns", "benchmark", "return_windows", "120"),
        },
        "style_value_state": get(pack, "style_state", "styles", "value"),
        "top_value_like": value_like[:25],
        "category_rank": category_rank,
    }
    (OUT_DIR / "value_factor_ranking.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "value_factor_ranking.csv").write_text(
        "\n".join(
            [
                ",".join(
                    [
                        "factor",
                        "category",
                        "coverage",
                        "value_exposure_score",
                        "ic20_mean",
                        "ic60_mean",
                        "ic120_mean",
                        "topdd20",
                        "lsdd20",
                        "score",
                    ]
                )
            ]
            + [
                ",".join(str(r[k]) for k in ["factor", "category", "coverage", "value_exposure_score", "ic20_mean", "ic60_mean", "ic120_mean", "topdd20", "lsdd20", "score"])
                for r in value_like
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"top_value_like": value_like[:12], "output": str(OUT_DIR)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

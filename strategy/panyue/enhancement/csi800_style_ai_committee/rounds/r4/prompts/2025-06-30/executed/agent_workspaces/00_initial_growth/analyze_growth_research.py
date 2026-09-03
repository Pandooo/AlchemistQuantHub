import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-06-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-06-30.json"
OUT = Path(__file__).with_name("growth_research_summary.json")


def get(dct, path, default=None):
    cur = dct
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def finite(x):
    return isinstance(x, (int, float)) and math.isfinite(x)


def sign_consistency(values):
    vals = [v for v in values if finite(v)]
    if not vals:
        return None
    positives = sum(v > 0 for v in vals)
    negatives = sum(v < 0 for v in vals)
    return max(positives, negatives) / len(vals)


def main():
    fp = json.loads(FEATURE_PACK.read_text())
    rm = json.loads(RESOURCE_MANIFEST.read_text())
    rows = []
    for code, fs in fp["factor_summaries"].items():
        ic = get(fs, ["analysis", "ic_series"], {})
        dd = get(fs, ["analysis", "drawdown", "windows"], {})
        exp = fs.get("style_exposure") or {}
        ic20 = get(ic, ["windows", "20", "mean"])
        ic60 = get(ic, ["windows", "60", "mean"])
        ic120 = get(ic, ["windows", "120", "mean"])
        ir20 = get(ic, ["windows", "20", "ir"])
        ir60 = get(ic, ["windows", "60", "ir"])
        ir120 = get(ic, ["windows", "120", "ir"])
        latest_ic = ic.get("latest")
        top_dd20 = get(dd, ["20", "group_top_relative_drawdown"])
        top_dd60 = get(dd, ["60", "group_top_relative_drawdown"])
        ls_dd60 = get(dd, ["60", "long_short_drawdown"])
        cov20 = get(fs, ["windows", "20", "coverage"])
        growth_exp = exp.get("growth")
        ey_exp = exp.get("earnings_yield")
        btop_exp = exp.get("value_btop")
        size_exp = exp.get("size")
        beta_exp = exp.get("beta")
        ic_vals = [ic20, ic60, ic120, latest_ic]
        rows.append(
            {
                "factor": code,
                "display_name": fs.get("display_name"),
                "category": fs.get("category"),
                "status": fs.get("status"),
                "source_path": fs.get("source_path"),
                "score_path": fs.get("score_path"),
                "coverage20": cov20,
                "ic_latest": latest_ic,
                "ic20": ic20,
                "ic60": ic60,
                "ic120": ic120,
                "ir20": ir20,
                "ir60": ir60,
                "ir120": ir120,
                "ic_sign_consistency": sign_consistency(ic_vals),
                "top_dd20": top_dd20,
                "top_dd60": top_dd60,
                "ls_dd60": ls_dd60,
                "growth_exp": growth_exp,
                "earnings_yield_exp": ey_exp,
                "value_btop_exp": btop_exp,
                "size_exp": size_exp,
                "beta_exp": beta_exp,
                "latest_non_null": fs.get("latest_non_null"),
                "n_symbols": fs.get("n_symbols"),
            }
        )

    def score_growth_candidate(r):
        components = []
        for key, weight in [("ic20", 0.35), ("ic60", 0.35), ("ic120", 0.15), ("ic_latest", 0.15)]:
            v = r.get(key)
            components.append(weight * (v if finite(v) else -0.1))
        coverage_penalty = 0 if (finite(r.get("coverage20")) and r["coverage20"] >= 0.9) else -0.05
        dd_penalty = 0
        if finite(r.get("top_dd60")) and r["top_dd60"] < -0.35:
            dd_penalty -= 0.04
        if finite(r.get("ls_dd60")) and r["ls_dd60"] < -0.35:
            dd_penalty -= 0.03
        style_bonus = 0
        if r.get("category") in {"growth", "profit", "sentiment"}:
            style_bonus += 0.03
        if finite(r.get("growth_exp")) and r["growth_exp"] > 0.15:
            style_bonus += 0.02
        if finite(r.get("growth_exp")) and r["growth_exp"] < -0.15:
            style_bonus -= 0.03
        return sum(components) + coverage_penalty + dd_penalty + style_bonus

    for row in rows:
        row["growth_candidate_score"] = score_growth_candidate(row)

    growth_logic_categories = {"growth", "profit", "sentiment"}
    top_logic = sorted(
        [r for r in rows if r["category"] in growth_logic_categories and r["status"] == "ok"],
        key=lambda r: (r["growth_candidate_score"], r.get("ic60") or -9, r.get("coverage20") or 0),
        reverse=True,
    )[:30]
    top_all = sorted(
        [r for r in rows if r["status"] == "ok"],
        key=lambda r: (r["growth_candidate_score"], r.get("ic60") or -9, r.get("coverage20") or 0),
        reverse=True,
    )[:30]
    positive_growth_exp = sorted(
        [r for r in rows if finite(r.get("growth_exp"))],
        key=lambda r: r["growth_exp"],
        reverse=True,
    )[:20]
    negative_growth_exp = sorted(
        [r for r in rows if finite(r.get("growth_exp"))],
        key=lambda r: r["growth_exp"],
    )[:20]
    bad_logic = sorted(
        [
            r
            for r in rows
            if r["category"] in growth_logic_categories
            and ((finite(r.get("ic20")) and r["ic20"] < 0) or (finite(r.get("ic60")) and r["ic60"] < 0))
        ],
        key=lambda r: (r.get("ic60") if finite(r.get("ic60")) else -9, r.get("ic20") if finite(r.get("ic20")) else -9),
    )[:30]

    market = fp["market_state"]
    style = fp["style_state"]["styles"]["growth"]["inputs"]["growth"]
    out = {
        "asof_date": fp["asof_date"],
        "rebalance_date": fp["rebalance_date"],
        "feature_pack_hash": fp["feature_pack_hash"],
        "resource_manifest_hash": rm["resource_manifest_hash"],
        "factor_pool": fp["factor_pool"],
        "universe": fp["universe"],
        "growth_style_state": style,
        "market_snapshot": {
            "benchmark_return_windows": get(market, ["returns", "benchmark", "return_windows"]),
            "benchmark_vol_windows": get(market, ["returns", "benchmark", "vol_windows"]),
            "turnover": market.get("turnover"),
            "fed_model": market.get("fed_model"),
            "index_indicators": market.get("index_indicators"),
            "top_industry_returns": get(market, ["industry", "top_industry_returns"]),
        },
        "rankings": {
            "top_growth_logic_candidates": top_logic,
            "top_all_candidates_by_growth_score": top_all,
            "highest_positive_cne5_growth_exposure": positive_growth_exp,
            "most_negative_cne5_growth_exposure": negative_growth_exp,
            "rejected_growth_logic_by_recent_ic": bad_logic,
        },
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(OUT)


if __name__ == "__main__":
    main()

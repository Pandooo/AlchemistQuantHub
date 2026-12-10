import json
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-04-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-04-30.json"
OUT_DIR = Path(__file__).resolve().parent


def get_nested(obj, *keys, default=None):
    cur = obj
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def finite(value, default=0.0):
    return default if value is None else float(value)


def build_factor_table(pack):
    rows = []
    for code, item in pack["factor_summaries"].items():
        ic = get_nested(item, "analysis", "ic_series", "windows", default={}) or {}
        dd = get_nested(item, "analysis", "drawdown", "windows", default={}) or {}
        exp = item.get("style_exposure") or {}
        row = {
            "factor": code,
            "display_name": item.get("display_name"),
            "category": item.get("category"),
            "status": item.get("status"),
            "source_path": item.get("source_path"),
            "score_path": item.get("score_path"),
            "last_observed_date": item.get("last_observed_date"),
            "latest_non_null": item.get("latest_non_null"),
            "latest_std": item.get("latest_std"),
            "growth_exposure": exp.get("growth"),
            "size_exposure": exp.get("size"),
            "beta_exposure": exp.get("beta"),
            "earnings_yield_exposure": exp.get("earnings_yield"),
            "value_btop_exposure": exp.get("value_btop"),
            "latest_ic": get_nested(item, "analysis", "ic_series", "latest"),
        }
        for w in ("20", "60", "120"):
            row[f"ic_mean_{w}"] = get_nested(ic, w, "mean")
            row[f"ic_ir_{w}"] = get_nested(ic, w, "ir")
            row[f"ic_std_{w}"] = get_nested(ic, w, "std")
            row[f"coverage_{w}"] = get_nested(item, "windows", w, "coverage")
            row[f"top_rel_dd_{w}"] = get_nested(dd, w, "group_top_relative_drawdown")
            row[f"ls_dd_{w}"] = get_nested(dd, w, "long_short_drawdown")
        rows.append(row)
    df = pd.DataFrame(rows)

    # Value-judgment screen, not an optimizer: reward persistent IC, positive
    # CNE5 growth loading, coverage, and drawdown control; penalize pure price
    # noise and style mismatch.
    cat_bonus = {
        "growth": 0.08,
        "sentiment": 0.04,
        "profit": 0.03,
        "momentum": -0.02,
        "liquidity": -0.02,
        "value": -0.03,
        "size": -0.02,
        "volatility": -0.04,
        "other": 0.0,
    }
    df["ic_persistence"] = (
        0.45 * df["ic_mean_120"].fillna(0)
        + 0.35 * df["ic_mean_60"].fillna(0)
        + 0.20 * df["ic_mean_20"].fillna(0)
    )
    df["ir_persistence"] = (
        0.45 * df["ic_ir_120"].fillna(0)
        + 0.35 * df["ic_ir_60"].fillna(0)
        + 0.20 * df["ic_ir_20"].fillna(0)
    )
    df["growth_fit"] = df["growth_exposure"].fillna(0).clip(lower=-0.5, upper=0.8)
    df["coverage_score"] = df[["coverage_20", "coverage_60", "coverage_120"]].min(axis=1).fillna(0)
    df["drawdown_penalty"] = df[["top_rel_dd_20", "top_rel_dd_60", "top_rel_dd_120"]].min(axis=1).fillna(0).abs()
    df["category_bonus"] = df["category"].map(cat_bonus).fillna(0)
    df["noise_penalty"] = (
        (df["category"].isin(["momentum", "liquidity"]).astype(float) * 0.04)
        + (df["growth_exposure"].fillna(-1) < 0).astype(float) * 0.05
        + (df["ic_mean_20"].fillna(0) < -0.01).astype(float) * 0.04
    )
    df["growth_research_score"] = (
        1.25 * df["ic_persistence"]
        + 0.06 * df["ir_persistence"]
        + 0.16 * df["growth_fit"]
        + 0.10 * df["coverage_score"]
        + df["category_bonus"]
        - 0.18 * df["drawdown_penalty"]
        - df["noise_penalty"]
    )
    return df.sort_values("growth_research_score", ascending=False)


def main():
    pack = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    df = build_factor_table(pack)

    growth_related = df[
        (df["category"].isin(["growth", "sentiment", "profit", "other"]))
        | (df["growth_exposure"].fillna(-1) >= 0.12)
    ].copy()
    weak_recent = df[
        (df["category"].isin(["growth", "sentiment"]))
        & (
            (df["ic_mean_20"].fillna(0) < 0)
            | (df["growth_exposure"].isna())
            | (df["top_rel_dd_20"].fillna(0) < -0.2)
        )
    ].copy()

    columns = [
        "factor",
        "display_name",
        "category",
        "growth_research_score",
        "ic_mean_20",
        "ic_mean_60",
        "ic_mean_120",
        "ic_ir_20",
        "ic_ir_60",
        "ic_ir_120",
        "top_rel_dd_20",
        "top_rel_dd_60",
        "top_rel_dd_120",
        "growth_exposure",
        "size_exposure",
        "beta_exposure",
        "earnings_yield_exposure",
        "value_btop_exposure",
        "coverage_20",
        "coverage_60",
        "coverage_120",
        "latest_non_null",
        "source_path",
        "score_path",
    ]
    df[columns].to_csv(OUT_DIR / "growth_factor_screen_all.csv", index=False)
    growth_related[columns].head(30).to_csv(OUT_DIR / "growth_factor_screen_top30.csv", index=False)
    weak_recent[columns].sort_values("growth_research_score").head(30).to_csv(
        OUT_DIR / "growth_factor_screen_rejections.csv", index=False
    )

    style = pack["style_state"]["styles"]["growth"]["inputs"]["growth"]
    market = pack["market_state"]
    resources_by_type = {}
    for item in manifest["resources"]:
        resources_by_type[item["source_type"]] = resources_by_type.get(item["source_type"], 0) + 1
    summary = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "feature_pack_hash": pack["feature_pack_hash"],
        "resource_manifest_hash_in_file": manifest.get("resource_manifest_hash"),
        "resource_counts": resources_by_type,
        "style_growth": {
            "latest_cross_section_mean": style["latest_cross_section"]["mean"],
            "latest_cross_section_median": style["latest_cross_section"]["median"],
            "percentile_1y": style["cross_section_mean_percentile_1y"],
            "mean_20": style["cross_section_mean_windows"]["20"]["mean"],
            "mean_60": style["cross_section_mean_windows"]["60"]["mean"],
            "mean_120": style["cross_section_mean_windows"]["120"]["mean"],
            "benchmark_weighted_mean": style["benchmark_weighted_mean"],
        },
        "market": {
            "benchmark_return_20": market["returns"]["benchmark"]["return_windows"]["20"],
            "benchmark_return_60": market["returns"]["benchmark"]["return_windows"]["60"],
            "benchmark_return_120": market["returns"]["benchmark"]["return_windows"]["120"],
            "benchmark_vol_20": market["returns"]["benchmark"]["vol_windows"]["20"],
            "benchmark_vol_60": market["returns"]["benchmark"]["vol_windows"]["60"],
            "turnover_median_percentile_2y": market["turnover"]["median_turnover_percentile_2y"],
            "pe_ttm_percentile_5y": market["index_indicators"]["pe_ttm"]["percentile_5y"],
            "pb_lf_percentile_5y": market["index_indicators"]["pb_lf"]["percentile_5y"],
            "dividend_yield_percentile_5y": market["index_indicators"]["dividend_yield_ttm"]["percentile_5y"],
            "fed_spread": market["fed_model"]["fed_spread"],
            "rf_percentile_5y": market["fed_model"]["rf_percentile_5y"],
        },
        "top_growth_related": growth_related[columns].head(12).to_dict(orient="records"),
        "top_all": df[columns].head(12).to_dict(orient="records"),
        "growth_rejections": weak_recent[columns].sort_values("growth_research_score").head(12).to_dict(orient="records"),
        "category_leaders": {
            cat: group[columns].head(5).to_dict(orient="records")
            for cat, group in df.groupby("category", sort=True)
        },
    }
    (OUT_DIR / "growth_factor_screen_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2)
    )
    print(json.dumps({"rows": int(len(df)), "outputs": [
        str(OUT_DIR / "growth_factor_screen_all.csv"),
        str(OUT_DIR / "growth_factor_screen_top30.csv"),
        str(OUT_DIR / "growth_factor_screen_rejections.csv"),
        str(OUT_DIR / "growth_factor_screen_summary.json"),
    ]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

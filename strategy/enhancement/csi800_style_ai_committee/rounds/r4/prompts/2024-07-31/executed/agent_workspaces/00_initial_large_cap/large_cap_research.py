import json
from pathlib import Path

import pandas as pd


HERE = Path(__file__).resolve()
ROOT = next(p for p in HERE.parents if (p / "pyproject.toml").exists())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-07-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-07-31.json"
OUT_DIR = Path(__file__).resolve().parent


def window_value(obj, section, window, field):
    try:
        return obj["analysis"][section]["windows"][str(window)][field]
    except KeyError:
        return None


def main():
    feature = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())

    rows = []
    for code, fs in feature["factor_summaries"].items():
        style = fs.get("style_exposure") or {}
        row = {
            "factor": code,
            "display_name": fs.get("display_name"),
            "category": fs.get("category"),
            "status": fs.get("status"),
            "source_path": fs.get("source_path"),
            "score_path": fs.get("score_path"),
            "last_observed_date": fs.get("last_observed_date"),
            "latest_non_null": fs.get("latest_non_null"),
            "size_exposure": style.get("size"),
            "beta_exposure": style.get("beta"),
            "earnings_yield_exposure": style.get("earnings_yield"),
            "growth_exposure": style.get("growth"),
            "value_btop_exposure": style.get("value_btop"),
            "ic_latest": ((fs.get("analysis") or {}).get("ic_series") or {}).get("latest"),
            "ic_last_observed_date": ((fs.get("analysis") or {}).get("ic_series") or {}).get("last_observed_date"),
        }
        for window in (20, 60, 120):
            row[f"coverage_{window}"] = (fs.get("windows") or {}).get(str(window), {}).get("coverage")
            row[f"ic_mean_{window}"] = window_value(fs, "ic_series", window, "mean")
            row[f"ic_ir_{window}"] = window_value(fs, "ic_series", window, "ir")
            row[f"top_rel_dd_{window}"] = window_value(fs, "drawdown", window, "group_top_relative_drawdown")
            row[f"ls_dd_{window}"] = window_value(fs, "drawdown", window, "long_short_drawdown")
        rows.append(row)

    df = pd.DataFrame(rows)
    numeric_cols = [c for c in df.columns if c not in {"factor", "display_name", "category", "status", "source_path", "score_path", "last_observed_date", "ic_last_observed_date"}]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    eligible = df[
        (df["status"] == "ok")
        & (df["last_observed_date"] <= feature["asof_date"])
        & (df["coverage_20"] >= 0.95)
        & (df["coverage_60"] >= 0.95)
    ].copy()

    # This is only a researcher screening score, not a portfolio optimizer.
    eligible["research_score"] = (
        0.35 * eligible["size_exposure"].fillna(0)
        + 0.20 * eligible["ic_mean_20"].fillna(0)
        + 0.20 * eligible["ic_mean_60"].fillna(0)
        + 0.10 * eligible["ic_mean_120"].fillna(0)
        + 0.10 * eligible["earnings_yield_exposure"].fillna(0)
        - 0.05 * eligible["beta_exposure"].fillna(0).clip(lower=0)
    )

    top_size = eligible.sort_values("size_exposure", ascending=False).head(25)
    top_research = eligible.sort_values("research_score", ascending=False).head(30)
    anti_large = eligible.sort_values("size_exposure", ascending=True).head(20)

    cols = [
        "factor",
        "display_name",
        "category",
        "research_score",
        "size_exposure",
        "beta_exposure",
        "earnings_yield_exposure",
        "growth_exposure",
        "value_btop_exposure",
        "ic_latest",
        "ic_mean_20",
        "ic_ir_20",
        "ic_mean_60",
        "ic_ir_60",
        "ic_mean_120",
        "ic_ir_120",
        "top_rel_dd_20",
        "top_rel_dd_60",
        "top_rel_dd_120",
        "coverage_20",
        "coverage_60",
        "latest_non_null",
        "source_path",
        "score_path",
    ]
    top_size[cols].to_csv(OUT_DIR / "large_cap_top_size_exposure.csv", index=False)
    top_research[cols].to_csv(OUT_DIR / "large_cap_research_rank.csv", index=False)
    anti_large[cols].to_csv(OUT_DIR / "large_cap_anti_large_rank.csv", index=False)

    market = feature["market_state"]
    style = feature["style_state"]["styles"]["large_cap"]["inputs"]["size"]
    matrix_resources = [
        {
            "role": r.get("role"),
            "name": r.get("name"),
            "metadata_md": r.get("metadata_md"),
            "max_observed_date": r.get("max_observed_date"),
        }
        for r in manifest["resources"]
        if r.get("source_type") == "matrix"
        and r.get("role") in {"size", "turnover_month", "pe_ttm", "pb_lf", "dividend_yield_ttm", "rf_yield_curve", "industry_zx1", "universe"}
    ]

    summary = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "feature_pack_hash": feature["feature_pack_hash"],
        "feature_manifest_hash_in_file": manifest.get("resource_manifest_hash"),
        "universe": feature["universe"],
        "large_cap_style": {
            "latest_mean_size_exposure": style["latest_cross_section"]["mean"],
            "latest_median_size_exposure": style["latest_cross_section"]["median"],
            "benchmark_weighted_mean_size_exposure": style["benchmark_weighted_mean"],
            "cross_section_mean_percentile_1y": style["cross_section_mean_percentile_1y"],
            "windows": style["cross_section_mean_windows"],
        },
        "market": {
            "benchmark_returns": market["returns"]["benchmark"],
            "turnover": market["turnover"],
            "fed_model": market["fed_model"],
            "index_indicators": market["index_indicators"],
            "industry": market["industry"],
        },
        "top_size_exposure": top_size[cols].head(12).to_dict(orient="records"),
        "top_research_rank": top_research[cols].head(12).to_dict(orient="records"),
        "anti_large_rank": anti_large[cols].head(10).to_dict(orient="records"),
        "matrix_resources_used_for_context": matrix_resources,
        "data_gaps": [
            "CNE5 raw resource contains exposures only; style factor returns dret are unavailable after 2001.",
            "Initial research pack intentionally excludes all-factor correlation snapshot; post_selection_diagnostics should handle final correlation and overlap checks.",
        ],
    }
    (OUT_DIR / "large_cap_research_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps({"written": [str(OUT_DIR / name) for name in [
        "large_cap_top_size_exposure.csv",
        "large_cap_research_rank.csv",
        "large_cap_anti_large_rank.csv",
        "large_cap_research_summary.json",
    ]]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

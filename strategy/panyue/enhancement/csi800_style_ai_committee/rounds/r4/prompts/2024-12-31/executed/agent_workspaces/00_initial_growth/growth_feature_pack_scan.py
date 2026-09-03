#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


ROOT = Path.cwd()
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-12-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-12-31.json"
WORKSPACE = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/prompts/2024-12-31/executed/agent_workspaces/00_initial_growth"


def nested(obj: dict, *keys, default=None):
    cur = obj
    for key in keys:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(key)
    return default if cur is None else cur


def main() -> None:
    fp = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    rm = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    rows = []
    for code, info in fp["factor_summaries"].items():
        exp = info.get("style_exposure") or {}
        rows.append(
            {
                "factor": code,
                "display_name": info.get("display_name"),
                "category": info.get("category"),
                "last_observed_date": info.get("last_observed_date"),
                "latest_non_null": info.get("latest_non_null"),
                "growth_exposure": exp.get("growth"),
                "earnings_yield_exposure": exp.get("earnings_yield"),
                "size_exposure": exp.get("size"),
                "ic20": nested(info, "analysis", "ic_series", "windows", "20", "mean"),
                "ic60": nested(info, "analysis", "ic_series", "windows", "60", "mean"),
                "ic120": nested(info, "analysis", "ic_series", "windows", "120", "mean"),
                "ir20": nested(info, "analysis", "ic_series", "windows", "20", "ir"),
                "ir60": nested(info, "analysis", "ic_series", "windows", "60", "ir"),
                "ir120": nested(info, "analysis", "ic_series", "windows", "120", "ir"),
                "drawdown60_top_relative": nested(info, "analysis", "drawdown", "windows", "60", "group_top_relative_drawdown"),
            }
        )
    df = pd.DataFrame(rows)
    for col in df.columns:
        if col not in {"factor", "display_name", "category", "last_observed_date"}:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    eligible = df[(df["latest_non_null"] >= 700) & (df["last_observed_date"].isin(["2024-12-30", "2024-11-29"]))].copy()
    eligible["growth_research_score"] = (
        eligible["ic20"].fillna(0) * 0.35
        + eligible["ic60"].fillna(0) * 0.35
        + eligible["ic120"].fillna(0) * 0.10
        + eligible["growth_exposure"].fillna(0) * 0.10
        + eligible["ir60"].fillna(0).clip(-2, 2) * 0.10
    )

    category_summary = (
        eligible.groupby("category", dropna=False)
        .agg(
            count=("factor", "count"),
            median_growth_exposure=("growth_exposure", "median"),
            median_ic20=("ic20", "median"),
            median_ic60=("ic60", "median"),
            median_ic120=("ic120", "median"),
            median_drawdown60=("drawdown60_top_relative", "median"),
        )
        .sort_values(["median_ic60", "median_growth_exposure"], ascending=False)
        .reset_index()
    )

    growth_rank = eligible[eligible["category"].eq("growth")].sort_values("growth_research_score", ascending=False)
    summary = {
        "asof_date": fp["asof_date"],
        "rebalance_date": fp["rebalance_date"],
        "feature_pack_hash": fp.get("feature_pack_hash"),
        "resource_manifest_hash": rm.get("resource_manifest_hash"),
        "factor_count": len(df),
        "eligible_factor_count": len(eligible),
        "growth_factor_count": int((df["category"] == "growth").sum()),
        "market_state": fp["market_state"],
        "growth_style_state": fp["style_state"]["styles"]["growth"],
        "category_summary": category_summary.to_dict(orient="records"),
        "top_growth_candidates": growth_rank.head(25).to_dict(orient="records"),
        "data_gaps": {
            "op_ttm_yoy_latest_non_null": int(df.loc[df["factor"].eq("OP_TTM_YOY"), "latest_non_null"].fillna(0).iloc[0]),
            "initial_pack_excludes_factor_correlations": bool(
                not fp["research_input_contract"]["include"].get("factor_correlation_snapshot", False)
            ),
        },
    }

    WORKSPACE.mkdir(parents=True, exist_ok=True)
    df.to_csv(WORKSPACE / "feature_pack_factor_screen.csv", index=False)
    growth_rank.to_csv(WORKSPACE / "feature_pack_growth_rank.csv", index=False)
    (WORKSPACE / "feature_pack_growth_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

from __future__ import annotations

import json
import math
from pathlib import Path


ROOT = next(
    parent
    for parent in Path(__file__).resolve().parents
    if (parent / "pyproject.toml").exists()
)
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-10-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-10-31.json"
OUT = Path(__file__).with_name("large_cap_round1_revision_analysis.json")


def finite(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def get_window(summary, window: int, key: str):
    windows = summary.get("analysis", {}).get("ic_series", {}).get("windows", {})
    value = (windows.get(str(window)) or {}).get(key)
    return value if finite(value) else None


def get_drawdown(summary, window: int):
    windows = summary.get("analysis", {}).get("drawdown", {}).get("windows", {})
    value = (windows.get(str(window)) or {}).get("group_top_relative_drawdown")
    return value if finite(value) else None


def factor_dir(source_path: str) -> Path:
    path = ROOT / source_path
    return path.parent if path.name.startswith("v") else path


def summarize_factor(code: str, summary: dict) -> dict:
    exposure = summary.get("style_exposure") or {}
    source_path = summary.get("source_path") or ""
    path = factor_dir(source_path)
    return {
        "factor": code,
        "category": summary.get("category"),
        "source_path": source_path,
        "withdrawn": (path / "WITHDRAWN.md").exists(),
        "style_size": exposure.get("size"),
        "style_beta": exposure.get("beta"),
        "style_value_btop": exposure.get("value_btop"),
        "style_earnings_yield": exposure.get("earnings_yield"),
        "style_growth": exposure.get("growth"),
        "ic20_mean": get_window(summary, 20, "mean"),
        "ic60_mean": get_window(summary, 60, "mean"),
        "ic120_mean": get_window(summary, 120, "mean"),
        "ir60": get_window(summary, 60, "ir"),
        "latest_ic": summary.get("analysis", {}).get("ic_series", {}).get("latest"),
        "coverage20": (summary.get("windows", {}).get("20") or {}).get("coverage"),
        "drawdown20": get_drawdown(summary, 20),
        "drawdown60": get_drawdown(summary, 60),
        "drawdown120": get_drawdown(summary, 120),
    }


def candidate_score(row: dict) -> float:
    score = 0.0
    score += 1.3 * (row.get("style_size") or 0.0)
    score += 2.0 * max(row.get("ic20_mean") or -0.10, -0.10)
    score += 1.5 * max(row.get("ic60_mean") or -0.10, -0.10)
    score += 1.0 * max(row.get("ic120_mean") or -0.10, -0.10)
    score += 0.2 * (row.get("coverage20") or 0.0)
    score += 0.5 * (row.get("drawdown20") or 0.0)
    return score


def main() -> None:
    feature_pack = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    rows = [summarize_factor(code, summary) for code, summary in feature_pack["factor_summaries"].items()]
    for row in rows:
        row["score"] = candidate_score(row)

    non_recon_large = [
        row
        for row in rows
        if not row["withdrawn"]
        and not row["factor"].startswith("RECON")
        and (row.get("style_size") or 0.0) > 0.08
    ]
    non_recon_large = sorted(non_recon_large, key=lambda item: item["score"], reverse=True)

    withdrawn_recon = [
        row
        for row in rows
        if row["withdrawn"] or row["factor"].startswith("RECON")
    ]
    withdrawn_recon = sorted(withdrawn_recon, key=lambda item: item.get("style_size") or -99, reverse=True)

    selected_codes = [
        "VOL_1Y_STD",
        "TAKEUP",
        "REVERSE_2M_NONOPENLIMIT",
        "EXPECTED_DIVIDEND_YIELD",
        "QFII_MKTCAP",
    ]

    output = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "feature_pack_hash": feature_pack["feature_pack_hash"],
        "resource_manifest_hash_actual": manifest["resource_manifest_hash"],
        "top_non_recon_positive_size": non_recon_large[:30],
        "withdrawn_recon_positive_size": withdrawn_recon[:20],
        "selected_factor_snapshot": {
            code: next(row for row in rows if row["factor"] == code)
            for code in selected_codes
            if any(row["factor"] == code for row in rows)
        },
        "market_state": {
            "fed_model": feature_pack["market_state"].get("fed_model"),
            "returns": feature_pack["market_state"].get("returns"),
            "turnover": feature_pack["market_state"].get("turnover"),
            "index_indicators": feature_pack["market_state"].get("index_indicators"),
        },
        "style_state_large_cap": feature_pack["style_state"]["styles"].get("large_cap"),
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()

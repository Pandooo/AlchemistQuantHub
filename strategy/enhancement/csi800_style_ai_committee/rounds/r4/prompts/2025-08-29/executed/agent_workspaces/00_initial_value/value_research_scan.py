from __future__ import annotations

import csv
import json
from pathlib import Path


def find_repo_root(path: Path) -> Path:
    for parent in [path, *path.parents]:
        if (parent / "pyproject.toml").exists() and (parent / "strategy").exists():
            return parent
    raise RuntimeError(f"Cannot locate repository root from {path}")


ROOT = find_repo_root(Path(__file__).resolve())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-08-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-08-29.json"
OUT_DIR = Path(__file__).resolve().parent


def num(value: object) -> float:
    return float(value) if isinstance(value, (int, float)) else 0.0


def nested(mapping: dict, *keys: str) -> object:
    current: object = mapping
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def round_or_none(value: object, digits: int = 6) -> float | None:
    if isinstance(value, (int, float)):
        return round(float(value), digits)
    return None


def factor_row(code: str, summary: dict, lifecycle: dict[str, str | None]) -> dict:
    exposure = summary.get("style_exposure") or {}
    analysis = summary.get("analysis") or {}
    ic_windows = nested(analysis, "ic_series", "windows") or {}
    dd_windows = nested(analysis, "drawdown", "windows") or {}
    value_exposure = (num(exposure.get("value_btop")) + num(exposure.get("earnings_yield"))) / 2.0
    return {
        "factor": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "lifecycle_state": lifecycle.get(code),
        "latest_non_null": summary.get("latest_non_null"),
        "n_symbols": summary.get("n_symbols"),
        "value_exposure_composite": round(value_exposure, 6),
        "value_btop_exposure": round_or_none(exposure.get("value_btop")),
        "earnings_yield_exposure": round_or_none(exposure.get("earnings_yield")),
        "growth_exposure": round_or_none(exposure.get("growth")),
        "size_exposure": round_or_none(exposure.get("size")),
        "beta_exposure": round_or_none(exposure.get("beta")),
        "ic20_mean": round_or_none(nested(ic_windows, "20", "mean")),
        "ic20_ir": round_or_none(nested(ic_windows, "20", "ir")),
        "ic60_mean": round_or_none(nested(ic_windows, "60", "mean")),
        "ic60_ir": round_or_none(nested(ic_windows, "60", "ir")),
        "ic120_mean": round_or_none(nested(ic_windows, "120", "mean")),
        "ic120_ir": round_or_none(nested(ic_windows, "120", "ir")),
        "top_relative_dd20": round_or_none(nested(dd_windows, "20", "group_top_relative_drawdown")),
        "long_short_dd20": round_or_none(nested(dd_windows, "20", "long_short_drawdown")),
        "score_path": summary.get("score_path"),
        "source_path": summary.get("source_path"),
    }


def main() -> None:
    feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    resource_manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    lifecycle = {
        resource["name"]: resource.get("lifecycle_state")
        for resource in resource_manifest["resources"]
        if resource.get("source_type") == "factor_standard"
    }

    rows = [
        factor_row(code, summary, lifecycle)
        for code, summary in feature_pack["factor_summaries"].items()
    ]

    value_candidates = sorted(
        [
            row
            for row in rows
            if row["category"] == "value"
            and row["latest_non_null"]
            and row["value_exposure_composite"] > 0.15
        ],
        key=lambda row: (
            row["ic60_mean"] if row["ic60_mean"] is not None else -9.0,
            row["ic120_mean"] if row["ic120_mean"] is not None else -9.0,
            row["value_exposure_composite"],
        ),
        reverse=True,
    )
    registered_value_candidates = [
        row for row in value_candidates if row["lifecycle_state"] == "registered"
    ]
    top_value_exposure = sorted(
        [row for row in rows if row["latest_non_null"]],
        key=lambda row: row["value_exposure_composite"],
        reverse=True,
    )[:30]

    market_state = feature_pack["market_state"]
    style_state = feature_pack["style_state"]["styles"]["value"]["inputs"]
    dossier = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "factor_count": len(rows),
        "style_value_state": style_state,
        "market_value_state": {
            "fed_model": market_state["fed_model"],
            "index_indicators": market_state["index_indicators"],
            "turnover": market_state["turnover"],
            "returns": market_state["returns"],
            "industry": market_state["industry"],
        },
        "registered_value_candidates_by_ic60": registered_value_candidates[:20],
        "all_value_candidates_by_ic60": value_candidates[:20],
        "top_value_exposure_all_categories": top_value_exposure,
        "selected_for_human_review": [
            row
            for row in rows
            if row["factor"]
            in {
                "EXPECTED_DIVIDEND_YIELD",
                "RECON_QUART_EP",
                "RECON_PB_ROE",
                "RECON_EPTTM_ZSCORE",
                "RECON_BP",
                "BP_MRQ",
                "EP_TTM",
                "DIVIDEND_RATE",
                "BP_LOG_OLS_RESID",
            }
        ],
    }

    (OUT_DIR / "value_research_dossier.json").write_text(
        json.dumps(dossier, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    csv_path = OUT_DIR / "value_factor_scan.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(json.dumps({
        "dossier": str(OUT_DIR / "value_research_dossier.json"),
        "csv": str(csv_path),
        "value_candidates": len(value_candidates),
        "registered_value_candidates": len(registered_value_candidates),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()

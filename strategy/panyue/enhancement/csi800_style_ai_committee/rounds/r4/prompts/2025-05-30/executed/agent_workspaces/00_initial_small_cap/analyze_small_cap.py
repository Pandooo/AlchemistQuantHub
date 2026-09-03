import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-05-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-05-30.json"
OUT_DIR = Path(__file__).resolve().parent


def get_nested(obj, path, default=None):
    cur = obj
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def safe_float(value, default=None):
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def main():
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    rows = []
    for code, item in feature["factor_summaries"].items():
        analysis = item.get("analysis", {})
        ic = analysis.get("ic_series", {})
        dd = analysis.get("drawdown", {})
        style = item.get("style_exposure", {})
        windows = item.get("windows", {})
        row = {
            "factor": code,
            "display_name": item.get("display_name"),
            "category": item.get("category"),
            "status": item.get("status"),
            "last_observed_date": item.get("last_observed_date"),
            "latest_non_null": item.get("latest_non_null"),
            "n_symbols": item.get("n_symbols"),
            "coverage_20": get_nested(windows, ["20", "coverage"]),
            "coverage_60": get_nested(windows, ["60", "coverage"]),
            "coverage_120": get_nested(windows, ["120", "coverage"]),
            "size_exposure": style.get("size"),
            "small_cap_exposure": -style.get("size") if style.get("size") is not None else None,
            "beta_exposure": style.get("beta"),
            "growth_exposure": style.get("growth"),
            "earnings_yield_exposure": style.get("earnings_yield"),
            "value_btop_exposure": style.get("value_btop"),
            "ic_latest": ic.get("latest"),
            "ic20_mean": get_nested(ic, ["windows", "20", "mean"]),
            "ic20_ir": get_nested(ic, ["windows", "20", "ir"]),
            "ic60_mean": get_nested(ic, ["windows", "60", "mean"]),
            "ic60_ir": get_nested(ic, ["windows", "60", "ir"]),
            "ic120_mean": get_nested(ic, ["windows", "120", "mean"]),
            "ic120_ir": get_nested(ic, ["windows", "120", "ir"]),
            "top_dd_20": get_nested(dd, ["windows", "20", "group_top_relative_drawdown"]),
            "top_dd_60": get_nested(dd, ["windows", "60", "group_top_relative_drawdown"]),
            "top_dd_120": get_nested(dd, ["windows", "120", "group_top_relative_drawdown"]),
            "long_short_dd_20": get_nested(dd, ["windows", "20", "long_short_drawdown"]),
            "long_short_dd_60": get_nested(dd, ["windows", "60", "long_short_drawdown"]),
            "long_short_dd_120": get_nested(dd, ["windows", "120", "long_short_drawdown"]),
            "score_path": item.get("score_path"),
            "source_path": item.get("source_path"),
        }
        coverage = min(
            safe_float(row["coverage_20"], 0.0),
            safe_float(row["coverage_60"], 0.0),
            safe_float(row["coverage_120"], 0.0),
        )
        small = safe_float(row["small_cap_exposure"], 0.0)
        ic60 = safe_float(row["ic60_mean"], 0.0)
        ic120 = safe_float(row["ic120_mean"], 0.0)
        ir60 = safe_float(row["ic60_ir"], 0.0)
        dd60 = abs(safe_float(row["top_dd_60"], 0.0))
        lsdd60 = abs(safe_float(row["long_short_dd_60"], 0.0))
        beta_abs = abs(safe_float(row["beta_exposure"], 0.0))
        row["research_score"] = (
            1.40 * small
            + 2.00 * max(ic60, -0.05)
            + 1.00 * max(ic120, -0.05)
            + 0.18 * max(ir60, -1.0)
            + 0.35 * coverage
            - 0.55 * dd60
            - 0.15 * lsdd60
            - 0.08 * beta_abs
        )
        rows.append(row)

    eligible = [
        r for r in rows
        if r["status"] == "ok"
        and r["last_observed_date"] <= feature["asof_date"]
        and safe_float(r["coverage_20"], 0.0) >= 0.95
        and safe_float(r["coverage_60"], 0.0) >= 0.95
        and safe_float(r["coverage_120"], 0.0) >= 0.95
    ]
    small_aligned = sorted(
        [r for r in eligible if safe_float(r["small_cap_exposure"], 0.0) > 0.05],
        key=lambda r: r["research_score"],
        reverse=True,
    )
    pure_small = sorted(
        [r for r in eligible if safe_float(r["small_cap_exposure"], 0.0) > 0.20],
        key=lambda r: (
            safe_float(r["small_cap_exposure"], 0.0),
            safe_float(r["ic60_mean"], -9.0),
            -abs(safe_float(r["top_dd_60"], 9.0)),
        ),
        reverse=True,
    )
    ic_leaders = sorted(
        eligible,
        key=lambda r: (
            safe_float(r["ic60_mean"], -9.0),
            safe_float(r["ic120_mean"], -9.0),
            -abs(safe_float(r["top_dd_60"], 9.0)),
        ),
        reverse=True,
    )
    small_but_weak = sorted(
        [
            r for r in eligible
            if safe_float(r["small_cap_exposure"], 0.0) > 0.20
            and safe_float(r["ic60_mean"], 0.0) <= 0.0
        ],
        key=lambda r: (safe_float(r["small_cap_exposure"], 0.0), safe_float(r["ic60_mean"], 0.0)),
        reverse=True,
    )
    large_cap_conflicts = sorted(
        [r for r in eligible if safe_float(r["size_exposure"], 0.0) > 0.25],
        key=lambda r: safe_float(r["size_exposure"], 0.0),
        reverse=True,
    )

    fields = list(rows[0].keys())
    with (OUT_DIR / "small_cap_factor_screen.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: r["research_score"], reverse=True))

    summary = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "feature_pack_hash": feature["feature_pack_hash"],
        "resource_manifest_hash": manifest["resource_manifest_hash"],
        "factor_pool": feature["factor_pool"],
        "style_small_cap_state": feature["style_state"]["styles"]["small_cap"],
        "market_state_excerpt": {
            "benchmark_returns": feature["market_state"]["returns"]["benchmark"],
            "turnover": feature["market_state"]["turnover"],
            "fed_model": feature["market_state"]["fed_model"],
            "index_indicators": feature["market_state"]["index_indicators"],
        },
        "top_small_aligned_by_score": small_aligned[:20],
        "pure_small_exposure_leaders": pure_small[:20],
        "ic_leaders": ic_leaders[:20],
        "small_but_weak": small_but_weak[:20],
        "large_cap_conflicts": large_cap_conflicts[:20],
        "resource_counts": {
            "total": len(manifest["resources"]),
            "matrix": sum(1 for r in manifest["resources"] if r.get("source_type") == "matrix"),
            "factor_cache": sum(1 for r in manifest["resources"] if r.get("source_type") == "factor_cache"),
            "factor_standard": sum(1 for r in manifest["resources"] if r.get("source_type") == "factor_standard"),
        },
        "matrix_resources": [
            {
                "name": r.get("name"),
                "role": r.get("role"),
                "max_observed_date": r.get("max_observed_date"),
                "metadata_md": r.get("metadata_md"),
            }
            for r in manifest["resources"]
            if r.get("source_type") == "matrix"
        ],
    }
    (OUT_DIR / "small_cap_analysis_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({
        "wrote": [
            str(OUT_DIR / "small_cap_analysis_summary.json"),
            str(OUT_DIR / "small_cap_factor_screen.csv"),
        ],
        "top_small_aligned": [r["factor"] for r in small_aligned[:10]],
        "pure_small_exposure_leaders": [r["factor"] for r in pure_small[:10]],
        "small_but_weak": [r["factor"] for r in small_but_weak[:10]],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

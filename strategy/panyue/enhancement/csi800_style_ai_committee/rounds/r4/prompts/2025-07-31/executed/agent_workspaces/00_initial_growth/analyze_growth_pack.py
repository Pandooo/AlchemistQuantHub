import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-07-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-07-31.json"
OUT_JSON = Path(__file__).with_name("growth_analysis_summary.json")


def get_nested(obj, path, default=None):
    cur = obj
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def round_float(value, digits=6):
    if isinstance(value, (int, float)):
        return round(float(value), digits)
    return value


def collect_factor_rows(pack):
    rows = []
    for code, item in pack["factor_summaries"].items():
        analysis = item.get("analysis", {})
        ic = analysis.get("ic_series", {})
        dd = analysis.get("drawdown", {})
        windows = item.get("windows", {})
        style = item.get("style_exposure", {})
        row = {
            "factor": code,
            "display_name": item.get("display_name"),
            "category": item.get("category"),
            "status": item.get("status"),
            "last_observed_date": item.get("last_observed_date"),
            "n_symbols": item.get("n_symbols"),
            "latest_non_null": item.get("latest_non_null"),
            "growth_exposure": style.get("growth"),
            "value_btop_exposure": style.get("value_btop"),
            "earnings_yield_exposure": style.get("earnings_yield"),
            "size_exposure": style.get("size"),
            "beta_exposure": style.get("beta"),
            "ic_latest": ic.get("latest"),
            "ic20_mean": get_nested(ic, ["windows", "20", "mean"]),
            "ic20_ir": get_nested(ic, ["windows", "20", "ir"]),
            "ic60_mean": get_nested(ic, ["windows", "60", "mean"]),
            "ic60_ir": get_nested(ic, ["windows", "60", "ir"]),
            "ic120_mean": get_nested(ic, ["windows", "120", "mean"]),
            "ic120_ir": get_nested(ic, ["windows", "120", "ir"]),
            "top_dd20": get_nested(dd, ["windows", "20", "group_top_relative_drawdown"]),
            "top_dd60": get_nested(dd, ["windows", "60", "group_top_relative_drawdown"]),
            "top_dd120": get_nested(dd, ["windows", "120", "group_top_relative_drawdown"]),
            "coverage20": get_nested(windows, ["20", "coverage"]),
            "coverage60": get_nested(windows, ["60", "coverage"]),
            "coverage120": get_nested(windows, ["120", "coverage"]),
            "score_path": item.get("score_path"),
            "source_path": item.get("source_path"),
        }
        rows.append(row)
    return rows


def sort_rows(rows, key, reverse=True, limit=15, predicate=lambda row: True):
    out = [row for row in rows if predicate(row) and isinstance(row.get(key), (int, float))]
    out.sort(key=lambda row: row[key], reverse=reverse)
    return out[:limit]


def compact(row):
    keys = [
        "factor",
        "display_name",
        "category",
        "last_observed_date",
        "growth_exposure",
        "ic20_mean",
        "ic60_mean",
        "ic120_mean",
        "ic20_ir",
        "ic60_ir",
        "ic120_ir",
        "top_dd20",
        "top_dd60",
        "coverage20",
        "coverage60",
        "score_path",
        "source_path",
    ]
    return {key: round_float(row.get(key)) for key in keys if row.get(key) is not None}


def category_stats(rows, category):
    subset = [row for row in rows if row.get("category") == category]
    def vals(key):
        return [row[key] for row in subset if isinstance(row.get(key), (int, float))]
    def avg(key):
        values = vals(key)
        return round_float(sum(values) / len(values)) if values else None
    return {
        "count": len(subset),
        "avg_growth_exposure": avg("growth_exposure"),
        "avg_ic20_mean": avg("ic20_mean"),
        "avg_ic60_mean": avg("ic60_mean"),
        "avg_ic120_mean": avg("ic120_mean"),
        "positive_ic20_count": sum(1 for row in subset if isinstance(row.get("ic20_mean"), (int, float)) and row["ic20_mean"] > 0),
        "positive_ic60_count": sum(1 for row in subset if isinstance(row.get("ic60_mean"), (int, float)) and row["ic60_mean"] > 0),
        "positive_ic120_count": sum(1 for row in subset if isinstance(row.get("ic120_mean"), (int, float)) and row["ic120_mean"] > 0),
    }


def main():
    pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    rows = collect_factor_rows(pack)
    growth_rows = [row for row in rows if row.get("category") == "growth"]
    matrix_inputs = [
        item
        for item in pack.get("inputs", [])
        if item.get("source_type") == "matrix"
    ]
    resources_by_type = {}
    for item in manifest.get("resources", []):
        resources_by_type[item.get("source_type")] = resources_by_type.get(item.get("source_type"), 0) + 1

    positive_growth_candidates = [
        row for row in growth_rows
        if isinstance(row.get("growth_exposure"), (int, float))
        and row["growth_exposure"] > 0
        and isinstance(row.get("ic20_mean"), (int, float))
        and isinstance(row.get("ic60_mean"), (int, float))
    ]
    positive_growth_candidates.sort(
        key=lambda row: (
            (row.get("ic20_mean") or -9),
            (row.get("ic60_mean") or -9),
            (row.get("ic120_mean") or -9),
            (row.get("growth_exposure") or -9),
        ),
        reverse=True,
    )

    summary = {
        "pack_identity": {
            "asof_date": pack.get("asof_date"),
            "rebalance_date": pack.get("rebalance_date"),
            "feature_pack_hash": pack.get("feature_pack_hash"),
            "factor_count": len(rows),
            "resource_counts": resources_by_type,
            "universe": pack.get("universe"),
        },
        "market_state": pack.get("market_state"),
        "style_growth_state": get_nested(pack, ["style_state", "styles", "growth"]),
        "category_stats": {
            category: category_stats(rows, category)
            for category in sorted({row.get("category") for row in rows if row.get("category")})
        },
        "rankings": {
            "growth_category_by_ic20": [compact(row) for row in sort_rows(growth_rows, "ic20_mean", limit=20)],
            "growth_category_by_ic60": [compact(row) for row in sort_rows(growth_rows, "ic60_mean", limit=20)],
            "growth_category_by_ic120": [compact(row) for row in sort_rows(growth_rows, "ic120_mean", limit=20)],
            "all_by_growth_exposure": [compact(row) for row in sort_rows(rows, "growth_exposure", limit=20)],
            "growth_positive_exposure_and_recent_ic": [compact(row) for row in positive_growth_candidates[:20]],
            "growth_category_negative_recent_ic": [
                compact(row)
                for row in growth_rows
                if isinstance(row.get("ic20_mean"), (int, float)) and row["ic20_mean"] < 0
            ][:20],
        },
        "matrix_inputs": matrix_inputs,
        "read_paths": [
            str(FEATURE_PACK.relative_to(ROOT)),
            str(RESOURCE_MANIFEST.relative_to(ROOT)),
        ],
    }
    OUT_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "output": str(OUT_JSON),
        "factor_count": len(rows),
        "growth_factor_count": len(growth_rows),
        "top_growth_candidates": summary["rankings"]["growth_positive_exposure_and_recent_ic"][:10],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

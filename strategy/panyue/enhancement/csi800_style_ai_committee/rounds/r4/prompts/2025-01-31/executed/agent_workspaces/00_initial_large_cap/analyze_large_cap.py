import json
from pathlib import Path
from statistics import mean


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-01-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-01-31.json"
OUT_JSON = Path(__file__).with_name("large_cap_factor_screen.json")
OUT_TSV = Path(__file__).with_name("large_cap_factor_screen.tsv")


def get(dct, path, default=None):
    cur = dct
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def safe_float(value, default=0.0):
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


with FEATURE_PACK.open(encoding="utf-8") as f:
    fp = json.load(f)
with RESOURCE_MANIFEST.open(encoding="utf-8") as f:
    manifest = json.load(f)

rows = []
for code, item in fp["factor_summaries"].items():
    ic20 = safe_float(get(item, ["analysis", "ic_series", "windows", "20", "mean"]))
    ic60 = safe_float(get(item, ["analysis", "ic_series", "windows", "60", "mean"]))
    ic120 = safe_float(get(item, ["analysis", "ic_series", "windows", "120", "mean"]))
    ir20 = safe_float(get(item, ["analysis", "ic_series", "windows", "20", "ir"]))
    ir60 = safe_float(get(item, ["analysis", "ic_series", "windows", "60", "ir"]))
    ir120 = safe_float(get(item, ["analysis", "ic_series", "windows", "120", "ir"]))
    dd20 = safe_float(get(item, ["analysis", "drawdown", "windows", "20", "group_top_relative_drawdown"]))
    dd60 = safe_float(get(item, ["analysis", "drawdown", "windows", "60", "group_top_relative_drawdown"]))
    dd120 = safe_float(get(item, ["analysis", "drawdown", "windows", "120", "group_top_relative_drawdown"]))
    coverage20 = safe_float(get(item, ["windows", "20", "coverage"]))
    size = safe_float(get(item, ["style_exposure", "size"]))
    beta = safe_float(get(item, ["style_exposure", "beta"]))
    earn = safe_float(get(item, ["style_exposure", "earnings_yield"]))
    btop = safe_float(get(item, ["style_exposure", "value_btop"]))
    growth = safe_float(get(item, ["style_exposure", "growth"]))
    ic_avg = mean([ic20, ic60, ic120])
    ic_min = min(ic20, ic60, ic120)
    dd_worst = min(dd20, dd60, dd120)
    status = item.get("status")
    lifecycle_penalty = 0.15 if status != "ok" else 0.0
    score = (
        0.35 * size
        + 0.35 * ic_avg
        + 0.15 * ic_min
        + 0.10 * max(dd_worst, -0.20)
        + 0.05 * coverage20
        - lifecycle_penalty
    )
    rows.append(
        {
            "factor": code,
            "display_name": item.get("display_name"),
            "category": item.get("category"),
            "status": status,
            "source_path": item.get("source_path"),
            "score_path": item.get("score_path"),
            "last_observed_date": item.get("last_observed_date"),
            "latest_non_null": item.get("latest_non_null"),
            "size_exposure": size,
            "beta_exposure": beta,
            "earnings_yield_exposure": earn,
            "value_btop_exposure": btop,
            "growth_exposure": growth,
            "ic20_mean": ic20,
            "ic60_mean": ic60,
            "ic120_mean": ic120,
            "ir20": ir20,
            "ir60": ir60,
            "ir120": ir120,
            "ic_avg": ic_avg,
            "ic_min": ic_min,
            "dd20": dd20,
            "dd60": dd60,
            "dd120": dd120,
            "dd_worst": dd_worst,
            "coverage20": coverage20,
            "screen_score": score,
        }
    )

positive_size = [r for r in rows if r["status"] == "ok" and r["size_exposure"] > 0]
large_cap_quality = [
    r
    for r in positive_size
    if r["size_exposure"] >= 0.20
    and r["ic20_mean"] > 0
    and r["ic60_mean"] > 0
    and r["ic120_mean"] > 0
    and r["dd20"] >= -0.12
    and r["coverage20"] >= 0.90
]
large_cap_quality.sort(key=lambda r: r["screen_score"], reverse=True)

high_size_bad_recent = [
    r
    for r in positive_size
    if r["size_exposure"] >= 0.20
    and (r["ic20_mean"] < 0 or r["dd20"] < -0.12)
]
high_size_bad_recent.sort(key=lambda r: (r["size_exposure"], r["ic20_mean"]), reverse=True)

pure_size = [
    r for r in rows if r["category"] == "size" or r["factor"] in {"MKT_CAP", "SM_MKT_CAP"}
]
pure_size.sort(key=lambda r: r["factor"])

size_values = sorted(r["size_exposure"] for r in rows if r["status"] == "ok")
def pct(q):
    idx = int(round((len(size_values) - 1) * q))
    return size_values[idx]

summary = {
    "asof_date": fp["asof_date"],
    "rebalance_date": fp["rebalance_date"],
    "factor_count": len(rows),
    "matrix_resource_count": sum(1 for r in manifest["resources"] if r["source_type"] == "matrix"),
    "factor_cache_count": sum(1 for r in manifest["resources"] if r["source_type"] == "factor_cache"),
    "factor_standard_count": sum(1 for r in manifest["resources"] if r["source_type"] == "factor_standard"),
    "size_exposure_distribution": {
        "min": pct(0.0),
        "p25": pct(0.25),
        "median": pct(0.50),
        "p75": pct(0.75),
        "max": pct(1.0),
        "positive_count": sum(1 for r in rows if r["status"] == "ok" and r["size_exposure"] > 0),
        "strong_positive_ge_0_20_count": sum(1 for r in rows if r["status"] == "ok" and r["size_exposure"] >= 0.20),
    },
    "style_state_large_cap": get(fp, ["style_state", "styles", "large_cap"]),
    "market_state": fp["market_state"],
    "top_large_cap_quality": large_cap_quality[:20],
    "high_size_bad_recent": high_size_bad_recent[:20],
    "pure_size_factors": pure_size,
}

with OUT_JSON.open("w", encoding="utf-8") as f:
    json.dump(summary, f, ensure_ascii=False, indent=2)

headers = [
    "factor",
    "display_name",
    "category",
    "size_exposure",
    "beta_exposure",
    "earnings_yield_exposure",
    "value_btop_exposure",
    "growth_exposure",
    "ic20_mean",
    "ic60_mean",
    "ic120_mean",
    "dd20",
    "dd60",
    "dd120",
    "coverage20",
    "screen_score",
]
with OUT_TSV.open("w", encoding="utf-8") as f:
    f.write("\t".join(headers) + "\n")
    for row in large_cap_quality[:50]:
        f.write("\t".join(str(row.get(h, "")) for h in headers) + "\n")

print(json.dumps({
    "out_json": str(OUT_JSON.relative_to(ROOT)),
    "out_tsv": str(OUT_TSV.relative_to(ROOT)),
    "top_factors": [r["factor"] for r in large_cap_quality[:10]],
    "high_size_bad_recent": [r["factor"] for r in high_size_bad_recent[:10]],
}, ensure_ascii=False, indent=2))

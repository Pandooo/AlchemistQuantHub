import csv
import json
from pathlib import Path


def find_repo_root(path):
    for parent in [path, *path.parents]:
        if (parent / "pyproject.toml").exists() and (parent / "strategy").exists():
            return parent
    raise RuntimeError("cannot locate repo root")


ROOT = find_repo_root(Path(__file__).resolve())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-10-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-10-31.json"
OUT_JSON = Path(__file__).with_name("small_cap_round1_review.json")
OUT_CSV = Path(__file__).with_name("small_cap_round1_negative_size_candidates.csv")


def window_metric(summary, metric, window):
    return (
        summary.get("analysis", {})
        .get("ic_series", {})
        .get("windows", {})
        .get(str(window), {})
        .get(metric)
    )


def drawdown(summary, window):
    return (
        summary.get("analysis", {})
        .get("drawdown", {})
        .get("windows", {})
        .get(str(window), {})
        .get("group_top_relative_drawdown")
    )


def factor_dir(summary):
    source_path = summary.get("source_path") or ""
    path = ROOT / source_path
    if path.name == "factor.py" and path.parent.name.startswith("v"):
        return path.parent.parent
    return path.parent


def is_withdrawn(summary):
    fdir = factor_dir(summary)
    return (fdir / "WITHDRAWN.md").exists() or (fdir / "withdrawn").exists()


def score(summary):
    size = summary.get("style_exposure", {}).get("size")
    ic20 = window_metric(summary, "mean", 20)
    ic60 = window_metric(summary, "mean", 60)
    ic120 = window_metric(summary, "mean", 120)
    ir20 = window_metric(summary, "ir", 20)
    dd20 = drawdown(summary, 20)
    if None in (size, ic20, ic60, ic120, ir20, dd20):
        return None
    return (-size) * 0.35 + ic20 * 0.25 + ic60 * 0.2 + max(ic120, -0.05) * 0.1 + ir20 * 0.04 + max(dd20, -0.6) * 0.06


def compact(summary):
    return {
        "factor_code": summary.get("factor_code"),
        "category": summary.get("category"),
        "withdrawn": is_withdrawn(summary),
        "size_exposure": summary.get("style_exposure", {}).get("size"),
        "beta_exposure": summary.get("style_exposure", {}).get("beta"),
        "value_btop_exposure": summary.get("style_exposure", {}).get("value_btop"),
        "growth_exposure": summary.get("style_exposure", {}).get("growth"),
        "ic20_mean": window_metric(summary, "mean", 20),
        "ic60_mean": window_metric(summary, "mean", 60),
        "ic120_mean": window_metric(summary, "mean", 120),
        "ir20": window_metric(summary, "ir", 20),
        "ir60": window_metric(summary, "ir", 60),
        "dd20": drawdown(summary, 20),
        "dd60": drawdown(summary, 60),
        "dd120": drawdown(summary, 120),
        "latest_non_null": summary.get("latest_non_null"),
        "n_symbols": summary.get("n_symbols"),
        "score": score(summary),
        "source_path": summary.get("source_path"),
    }


def main():
    feature_pack = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    summaries = feature_pack["factor_summaries"]

    rows = []
    for summary in summaries.values():
        size = summary.get("style_exposure", {}).get("size")
        if size is None or size >= -0.12:
            continue
        rows.append(compact(summary))

    rows.sort(key=lambda row: (row["withdrawn"], -(row["score"] or -999), row["factor_code"]))
    with OUT_CSV.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    tracked = [
        "OVERNIGHT_CORR_COMBINED",
        "SM_MKT_CAP",
        "REVERSE_12M_NONLIMIT",
        "BP_MRQ_PCT_1Y",
        "AMOUNT_MONTHEND",
        "RECON_QUART_EP",
        "RECON_PB_ROE",
        "RECON_QUART_NP_YOY",
        "RECON_QUART_ROE",
        "RECON_EPTTM",
    ]
    review = {
        "asof_date": feature_pack.get("asof_date"),
        "rebalance_date": feature_pack.get("rebalance_date"),
        "feature_pack_hash": feature_pack.get("feature_pack_hash"),
        "resource_manifest_hash_actual": manifest.get("resource_manifest_hash"),
        "resource_manifest_hash_prompt": "5f4fe6d5c1a29eb0777566521d0cbeffcb38472848ec4fbf85371483a1af48a7",
        "negative_size_factor_count": len(rows),
        "negative_size_nonwithdrawn_count": sum(not row["withdrawn"] for row in rows),
        "negative_size_with_20_60_positive_ic_count": sum(
            (not row["withdrawn"]) and (row["ic20_mean"] or 0) > 0 and (row["ic60_mean"] or 0) > 0
            for row in rows
        ),
        "top_nonwithdrawn_negative_size": [row for row in rows if not row["withdrawn"]][:12],
        "tracked_factors": {
            code: compact(summaries[code])
            for code in tracked
            if code in summaries
        },
    }
    OUT_JSON.write_text(json.dumps(review, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

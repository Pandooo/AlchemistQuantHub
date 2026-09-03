import json
from pathlib import Path


def find_repo_root(path):
    for parent in [path.resolve(), *path.resolve().parents]:
        if (parent / "pyproject.toml").exists() and (parent / "factor").exists():
            return parent
    raise RuntimeError("cannot locate AQH repo root")


ROOT = find_repo_root(Path(__file__))
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-09-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-09-30.json"
OUT = Path(__file__).with_name("active_value_review.json")


def ic(summary, window):
    return (
        summary.get("analysis", {})
        .get("ic_series", {})
        .get("windows", {})
        .get(str(window), {})
        .get("mean")
    )


def dd(summary, window, key="group_top_relative_drawdown"):
    return (
        summary.get("analysis", {})
        .get("drawdown", {})
        .get("windows", {})
        .get(str(window), {})
        .get(key)
    )


def factor_root(summary):
    p = ROOT / summary["source_path"]
    return p.parent if p.name.startswith("v") else p


def is_withdrawn(summary):
    root = factor_root(summary)
    return (root / "WITHDRAWN.md").exists() or not (root / "latest").exists()


def active_standard_resources(manifest):
    by_name = {}
    for r in manifest["resources"]:
        if r.get("source_type") == "factor_standard":
            root = ROOT / r["source_path"]
            if root.name.startswith("v"):
                root = root.parent
            by_name[r["name"]] = {
                "source_path": r.get("source_path"),
                "validation_status": r.get("validation_status"),
                "lifecycle_state": r.get("lifecycle_state"),
                "withdrawn": (root / "WITHDRAWN.md").exists() or not (root / "latest").exists(),
            }
    return by_name


def main():
    pack = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    resources = active_standard_resources(manifest)
    rows = []
    for code, s in pack["factor_summaries"].items():
        sx = s.get("style_exposure") or {}
        is_value_like = (
            s.get("category") == "value"
            or abs(sx.get("earnings_yield") or 0) >= 0.25
            or abs(sx.get("value_btop") or 0) >= 0.25
        )
        if not is_value_like:
            continue
        root = factor_root(s)
        row = {
            "factor": code,
            "category": s.get("category"),
            "source_path": s.get("source_path"),
            "score_path": s.get("score_path"),
            "withdrawn_or_no_latest": is_withdrawn(s),
            "has_withdrawn_md": (root / "WITHDRAWN.md").exists(),
            "has_latest": (root / "latest").exists(),
            "last_observed_date": s.get("last_observed_date"),
            "latest_non_null": s.get("latest_non_null"),
            "coverage_20": (s.get("windows", {}).get("20", {}) or {}).get("coverage"),
            "ic20": ic(s, 20),
            "ic60": ic(s, 60),
            "ic120": ic(s, 120),
            "latest_ic": s.get("analysis", {}).get("ic_series", {}).get("latest"),
            "dd20_top": dd(s, 20),
            "dd60_top": dd(s, 60),
            "ls_dd60": dd(s, 60, "long_short_drawdown"),
            "value_btop": sx.get("value_btop"),
            "earnings_yield": sx.get("earnings_yield"),
            "beta": sx.get("beta"),
            "size": sx.get("size"),
            "growth": sx.get("growth"),
            "manifest": resources.get(code),
        }
        rows.append(row)

    def active_score(row):
        if row["withdrawn_or_no_latest"]:
            return -999
        ic_vals = [row.get("ic20") or 0, row.get("ic60") or 0, row.get("ic120") or 0]
        val = max(row.get("value_btop") or 0, row.get("earnings_yield") or 0)
        coverage = row.get("coverage_20") or 0
        drawdown_penalty = abs(row.get("dd60_top") or 0) * 0.2
        return 0.4 * ic_vals[0] + 0.25 * ic_vals[1] + 0.15 * ic_vals[2] + 0.15 * val + 0.05 * coverage - drawdown_penalty

    rows.sort(key=active_score, reverse=True)
    out = {
        "asof_date": pack["asof_date"],
        "resource_manifest_hash": manifest["resource_manifest_hash"],
        "active_value_like_top": [r for r in rows if not r["withdrawn_or_no_latest"]][:30],
        "withdrawn_value_like_top": [r for r in rows if r["withdrawn_or_no_latest"]][:30],
        "market_state": pack["market_state"],
        "style_state_value": pack["style_state"]["styles"].get("value"),
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)
    for r in out["active_value_like_top"][:20]:
        print(
            r["factor"],
            "cat=", r["category"],
            "ic=", (r["ic20"], r["ic60"], r["ic120"]),
            "exp=", (r["value_btop"], r["earnings_yield"]),
            "dd60=", r["dd60_top"],
            "nonnull=", r["latest_non_null"],
            "last=", r["last_observed_date"],
        )


if __name__ == "__main__":
    main()

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-06-28.json"
MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-06-28.json"
OUT = Path(__file__).with_name("value_research_tables.json")


def get(d, path, default=None):
    cur = d
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def safe_float(x):
    if x is None:
        return None
    try:
        return float(x)
    except Exception:
        return None


def row_for(code, summary):
    exposure = summary.get("style_exposure") or {}
    analysis = summary.get("analysis") or {}
    ic = analysis.get("ic_series") or {}
    dd = analysis.get("drawdown") or {}
    row = {
        "factor": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "status": summary.get("status"),
        "last_observed_date": summary.get("last_observed_date"),
        "latest_non_null": summary.get("latest_non_null"),
        "latest_mean": safe_float(summary.get("latest_mean")),
        "latest_std": safe_float(summary.get("latest_std")),
        "coverage_20": safe_float(get(summary, ["windows", "20", "coverage"])),
        "coverage_60": safe_float(get(summary, ["windows", "60", "coverage"])),
        "coverage_120": safe_float(get(summary, ["windows", "120", "coverage"])),
        "exp_beta": safe_float(exposure.get("beta")),
        "exp_size": safe_float(exposure.get("size")),
        "exp_growth": safe_float(exposure.get("growth")),
        "exp_earnings_yield": safe_float(exposure.get("earnings_yield")),
        "exp_value_btop": safe_float(exposure.get("value_btop")),
        "ic_latest": safe_float(ic.get("latest")),
        "ic_last_observed_date": ic.get("last_observed_date"),
        "ic_mean_20": safe_float(get(ic, ["windows", "20", "mean"])),
        "ic_ir_20": safe_float(get(ic, ["windows", "20", "ir"])),
        "ic_mean_60": safe_float(get(ic, ["windows", "60", "mean"])),
        "ic_ir_60": safe_float(get(ic, ["windows", "60", "ir"])),
        "ic_mean_120": safe_float(get(ic, ["windows", "120", "mean"])),
        "ic_ir_120": safe_float(get(ic, ["windows", "120", "ir"])),
        "top_rel_dd_20": safe_float(get(dd, ["windows", "20", "group_top_relative_drawdown"])),
        "top_rel_dd_60": safe_float(get(dd, ["windows", "60", "group_top_relative_drawdown"])),
        "top_rel_dd_120": safe_float(get(dd, ["windows", "120", "group_top_relative_drawdown"])),
        "ls_dd_20": safe_float(get(dd, ["windows", "20", "long_short_drawdown"])),
        "ls_dd_60": safe_float(get(dd, ["windows", "60", "long_short_drawdown"])),
        "ls_dd_120": safe_float(get(dd, ["windows", "120", "long_short_drawdown"])),
        "score_path": summary.get("score_path"),
        "source_path": summary.get("source_path"),
    }
    return row


def as_num(x, default=0.0):
    return default if x is None else x


def is_value_like(row):
    code = row["factor"].upper()
    tokens = ("BP", "EP", "SP", "CFP", "DIV", "YIELD", "VALUE", "PB_ROE", "CASH_VAL")
    return (
        row["category"] == "value"
        or any(t in code for t in tokens)
        or as_num(row["exp_value_btop"]) >= 0.25
        or as_num(row["exp_earnings_yield"]) >= 0.25
    )


def research_score(row):
    # Ranking aid only: combines PIT IC windows, value exposure, coverage and drawdown pressure.
    ic = 0.40 * as_num(row["ic_mean_20"]) + 0.30 * as_num(row["ic_mean_60"]) + 0.20 * as_num(row["ic_mean_120"])
    exposure = 0.06 * max(as_num(row["exp_value_btop"]), 0.0) + 0.04 * max(as_num(row["exp_earnings_yield"]), 0.0)
    coverage = min(as_num(row["coverage_20"]), as_num(row["coverage_60"]), as_num(row["coverage_120"]))
    coverage_penalty = -0.25 if coverage < 0.95 else 0.0
    dd_penalty = 0.0
    if row["top_rel_dd_20"] is not None and row["top_rel_dd_20"] < -0.25:
        dd_penalty -= 0.06
    if row["ls_dd_20"] is not None and row["ls_dd_20"] < -0.35:
        dd_penalty -= 0.05
    return ic + exposure + coverage_penalty + dd_penalty


def select_fields(rows):
    fields = [
        "factor",
        "display_name",
        "category",
        "latest_non_null",
        "coverage_20",
        "coverage_60",
        "coverage_120",
        "exp_value_btop",
        "exp_earnings_yield",
        "exp_growth",
        "exp_size",
        "exp_beta",
        "ic_latest",
        "ic_mean_20",
        "ic_ir_20",
        "ic_mean_60",
        "ic_ir_60",
        "ic_mean_120",
        "ic_ir_120",
        "top_rel_dd_20",
        "top_rel_dd_60",
        "ls_dd_20",
        "score_path",
        "source_path",
    ]
    return [{k: r.get(k) for k in fields} for r in rows]


def main():
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    rows = [row_for(code, summary) for code, summary in pack["factor_summaries"].items()]
    for r in rows:
        r["research_score"] = research_score(r)

    value_like = [r for r in rows if is_value_like(r)]
    usable_value_like = [
        r
        for r in value_like
        if r["status"] == "ok"
        and as_num(r["coverage_20"]) >= 0.95
        and as_num(r["coverage_60"]) >= 0.95
        and as_num(r["latest_non_null"]) >= 760
        and r["latest_std"] not in (None, 0.0)
    ]
    top_by_score = sorted(usable_value_like, key=lambda r: r["research_score"], reverse=True)[:30]
    top_by_20d_ic = sorted(usable_value_like, key=lambda r: as_num(r["ic_mean_20"], -9), reverse=True)[:25]
    pure_value_exposure = sorted(
        usable_value_like,
        key=lambda r: (as_num(r["exp_value_btop"]) + as_num(r["exp_earnings_yield"]), as_num(r["ic_mean_20"])),
        reverse=True,
    )[:25]
    rejected_gap = [
        r
        for r in value_like
        if as_num(r["latest_non_null"]) == 0
        or as_num(r["coverage_20"]) < 0.95
        or r["latest_std"] in (None, 0.0)
    ]

    value_style = pack["style_state"]["styles"]["value"]["inputs"]
    output = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "manifest_file_hash": manifest.get("resource_manifest_hash"),
        "factor_pool": pack["factor_pool"],
        "market_state": pack["market_state"],
        "value_style_state": value_style,
        "top_value_like_by_research_score": select_fields(top_by_score),
        "top_value_like_by_20d_ic": select_fields(top_by_20d_ic),
        "top_value_like_by_style_exposure": select_fields(pure_value_exposure),
        "value_like_data_gaps": select_fields(rejected_gap[:40]),
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()

from __future__ import annotations

import csv
import json
from pathlib import Path


ASOF_DATE = "2025-03-28"


def find_repo_root(start: Path) -> Path:
    for parent in [start, *start.parents]:
        if (parent / "pyproject.toml").exists() and (parent / "strategy").exists():
            return parent
    raise RuntimeError("cannot locate AQH repository root")


ROOT = find_repo_root(Path(__file__).resolve())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-03-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-03-31.json"
OUT_DIR = Path(__file__).resolve().parent


def safe_get(obj, path, default=None):
    cur = obj
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def as_float(value, default=0.0):
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def main() -> None:
    fp = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    lifecycle = {}
    source_paths = {}
    for item in manifest["resources"]:
        if item.get("source_type") == "factor_standard":
            lifecycle[item["name"]] = item.get("lifecycle_state")
            source_paths[item["name"]] = item.get("source_path")

    rows = []
    for code, info in fp["factor_summaries"].items():
        exposure = info.get("style_exposure") or {}
        analysis = info.get("analysis") or {}
        ic = safe_get(analysis, ["ic_series", "windows"], {})
        dd = safe_get(analysis, ["drawdown", "windows"], {})
        latest_non_null = as_float(info.get("latest_non_null"))
        n_symbols = as_float(info.get("n_symbols"), 800.0)
        coverage = latest_non_null / n_symbols if n_symbols else 0.0
        size_exp = as_float(exposure.get("size"))
        beta_exp = as_float(exposure.get("beta"))
        ey_exp = as_float(exposure.get("earnings_yield"))
        value_btop_exp = as_float(exposure.get("value_btop"))
        ic120 = as_float(safe_get(ic, ["120", "mean"]))
        ic60 = as_float(safe_get(ic, ["60", "mean"]))
        ic20 = as_float(safe_get(ic, ["20", "mean"]))
        dd120 = as_float(safe_get(dd, ["120", "group_top_relative_drawdown"]))
        dd60 = as_float(safe_get(dd, ["60", "group_top_relative_drawdown"]))
        dd20 = as_float(safe_get(dd, ["20", "group_top_relative_drawdown"]))
        registered = lifecycle.get(code) == "registered"
        has_current_score = info.get("status") == "ok" and coverage >= 0.75
        large_cap_quality_score = (
            0.30 * size_exp
            + 0.20 * max(ic120, -0.20)
            + 0.20 * max(ic60, -0.20)
            + 0.15 * max(ic20, -0.20)
            + 0.10 * (-min(beta_exp, 0.0))
            + 0.05 * min(max(ey_exp, -1.0), 1.0)
        )
        rows.append(
            {
                "factor": code,
                "category": info.get("category"),
                "registered": registered,
                "source_path": source_paths.get(code),
                "latest_non_null": int(latest_non_null),
                "coverage": coverage,
                "size_exposure": size_exp,
                "beta_exposure": beta_exp,
                "earnings_yield_exposure": ey_exp,
                "value_btop_exposure": value_btop_exp,
                "ic_mean_120": ic120,
                "ic_mean_60": ic60,
                "ic_mean_20": ic20,
                "top_rel_dd_120": dd120,
                "top_rel_dd_60": dd60,
                "top_rel_dd_20": dd20,
                "large_cap_quality_score": large_cap_quality_score,
                "eligible_large_cap_review": registered and has_current_score,
            }
        )

    eligible = [r for r in rows if r["eligible_large_cap_review"]]
    top_size = sorted(eligible, key=lambda r: r["size_exposure"], reverse=True)[:20]
    top_score = sorted(eligible, key=lambda r: r["large_cap_quality_score"], reverse=True)[:20]
    pure_size = [r for r in rows if r["factor"] in {"MKT_CAP", "SM_MKT_CAP", "HOLDER_NUMBER"}]
    rejected_watch = [
        r
        for r in rows
        if r["factor"]
        in {
            "MKT_CAP",
            "SM_MKT_CAP",
            "AMOUNT_1M",
            "AMOUNT_MONTHEND",
            "QUALITY_SCORE",
            "TURNOVER_MA20",
            "RECON_EPTTM_ZSCORE",
            "RECON_QUART_EP",
        }
    ]

    summary = {
        "asof_date": ASOF_DATE,
        "style_size_state": safe_get(fp, ["style_state", "styles", "large_cap", "inputs", "size"]),
        "market_state_extract": {
            "benchmark_returns": safe_get(fp, ["market_state", "returns", "benchmark", "return_windows"]),
            "benchmark_vol": safe_get(fp, ["market_state", "returns", "benchmark", "vol_windows"]),
            "turnover": fp["market_state"]["turnover"],
            "fed_model": fp["market_state"]["fed_model"],
            "valuation": {
                k: safe_get(fp, ["market_state", "index_indicators", k])
                for k in ["dividend_yield_ttm", "pe_ttm", "pb_lf", "pb_ttm"]
            },
        },
        "top_size_exposure_registered": top_size,
        "top_large_cap_quality_score": top_score,
        "pure_size_proxy_review": pure_size,
        "rejected_watch": rejected_watch,
        "data_gaps": [
            "feature_pack 未提供 2025-03-28 前的 CNE5 size 官方因子收益序列; mkt_cn_eq_stock_barra_cne5_1d_size.md 说明 dret factor returns are unavailable after 2001.",
            "部分因子当前 latest_non_null 为 0 或生命周期 withdrawn, 只能作为反证, 不纳入候选。",
        ],
    }

    summary_path = OUT_DIR / "large_cap_research_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    csv_path = OUT_DIR / "large_cap_factor_exposure_table.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: r["large_cap_quality_score"], reverse=True))

    print(json.dumps({"summary": str(summary_path), "csv": str(csv_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

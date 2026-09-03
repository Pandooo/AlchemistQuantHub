#!/usr/bin/env python3
"""Small-cap value-judgment diagnostics using only the PIT feature pack."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-12-31.json"
OUT = Path(__file__).with_name("small_cap_screening.json")


def get(dct, *keys, default=None):
    cur = dct
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def main() -> None:
    pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    factors = pack["factor_summaries"]
    rows = []
    for code, info in factors.items():
        ic = get(info, "analysis", "ic_series", default={}) or {}
        dd = get(info, "analysis", "drawdown", default={}) or {}
        exposure = info.get("style_exposure") or {}
        windows = ic.get("windows") or {}
        drawdown_windows = dd.get("windows") or {}
        row = {
            "factor": code,
            "category": info.get("category"),
            "display_name": info.get("display_name"),
            "source_path": info.get("source_path"),
            "score_path": info.get("score_path"),
            "status": info.get("status"),
            "coverage_20": get(info, "windows", "20", "coverage"),
            "coverage_60": get(info, "windows", "60", "coverage"),
            "coverage_120": get(info, "windows", "120", "coverage"),
            "size_exposure": exposure.get("size"),
            "beta_exposure": exposure.get("beta"),
            "growth_exposure": exposure.get("growth"),
            "earnings_yield_exposure": exposure.get("earnings_yield"),
            "value_btop_exposure": exposure.get("value_btop"),
            "ic_latest": ic.get("latest"),
            "ic_mean_20": get(windows, "20", "mean"),
            "ic_ir_20": get(windows, "20", "ir"),
            "ic_mean_60": get(windows, "60", "mean"),
            "ic_ir_60": get(windows, "60", "ir"),
            "ic_mean_120": get(windows, "120", "mean"),
            "ic_ir_120": get(windows, "120", "ir"),
            "top_rel_dd_20": get(drawdown_windows, "20", "group_top_relative_drawdown"),
            "top_rel_dd_60": get(drawdown_windows, "60", "group_top_relative_drawdown"),
            "top_rel_dd_120": get(drawdown_windows, "120", "group_top_relative_drawdown"),
            "ls_dd_20": get(drawdown_windows, "20", "long_short_drawdown"),
            "ls_dd_60": get(drawdown_windows, "60", "long_short_drawdown"),
            "ls_dd_120": get(drawdown_windows, "120", "long_short_drawdown"),
        }
        # Value-judgment score, not a portfolio optimizer: reward current IC,
        # persistent IC, small-cap tilt, coverage, and penalize fragile drawdown.
        if row["status"] == "ok" and row["size_exposure"] is not None:
            row["small_cap_alpha_score"] = (
                1.30 * (row["ic_mean_20"] or 0.0)
                + 0.90 * (row["ic_mean_60"] or 0.0)
                + 0.45 * (row["ic_mean_120"] or 0.0)
                + 0.20 * max(0.0, -(row["size_exposure"] or 0.0))
                + 0.05 * (row["coverage_20"] or 0.0)
                + 0.40 * max(-0.20, row["top_rel_dd_20"] or -0.20)
            )
        else:
            row["small_cap_alpha_score"] = None
        rows.append(row)

    ok_rows = [r for r in rows if r["small_cap_alpha_score"] is not None]
    negative_size = [r for r in ok_rows if r["size_exposure"] < -0.05]
    positive_recent_ic = [r for r in negative_size if (r["ic_mean_20"] or 0) > 0 and (r["ic_mean_60"] or 0) > 0]
    liquid_risk = [
        r for r in negative_size
        if r["category"] == "liquidity" or (r["top_rel_dd_20"] is not None and r["top_rel_dd_20"] < -0.10)
    ]
    output = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "style_state_small_cap": pack["style_state"]["styles"]["small_cap"],
        "market_state": pack["market_state"],
        "counts": {
            "factor_total": len(rows),
            "ok_with_size_exposure": len(ok_rows),
            "negative_size_exposure_lt_minus_0_05": len(negative_size),
            "negative_size_and_positive_ic_20_60": len(positive_recent_ic),
        },
        "top_small_cap_candidates": sorted(
            negative_size,
            key=lambda r: (
                r["small_cap_alpha_score"],
                r["ic_mean_20"] or -99,
                r["ic_mean_60"] or -99,
            ),
            reverse=True,
        )[:25],
        "strongest_negative_size_exposure": sorted(
            negative_size,
            key=lambda r: r["size_exposure"],
        )[:25],
        "positive_ic_overall": sorted(
            ok_rows,
            key=lambda r: ((r["ic_mean_20"] or -99), (r["ic_mean_60"] or -99)),
            reverse=True,
        )[:25],
        "liquidity_or_drawdown_risks": sorted(
            liquid_risk,
            key=lambda r: (r["top_rel_dd_20"] if r["top_rel_dd_20"] is not None else -99),
        )[:25],
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()

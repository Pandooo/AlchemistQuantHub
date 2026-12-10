from __future__ import annotations

import csv
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-07-31.json"
OUT_JSON = Path(__file__).with_name("value_factor_screen.json")
OUT_CSV = Path(__file__).with_name("value_factor_screen.csv")


def as_num(value):
    if isinstance(value, (int, float)) and not math.isnan(value):
        return float(value)
    return None


def window_value(summary, block, window, field):
    node = summary.get("analysis", {}).get(block, {}).get("windows", {}).get(str(window), {})
    return as_num(node.get(field))


def latest_coverage(summary, window):
    node = summary.get("windows", {}).get(str(window), {})
    return as_num(node.get("coverage"))


def row_from_summary(code, summary):
    exposures = summary.get("style_exposure", {}) or {}
    value_btop = as_num(exposures.get("value_btop"))
    earnings_yield = as_num(exposures.get("earnings_yield"))
    value_inputs = [x for x in (value_btop, earnings_yield) if x is not None]
    value_exposure = sum(value_inputs) / len(value_inputs) if value_inputs else None
    ic20 = window_value(summary, "ic_series", 20, "mean")
    ic60 = window_value(summary, "ic_series", 60, "mean")
    ic120 = window_value(summary, "ic_series", 120, "mean")
    ir20 = window_value(summary, "ic_series", 20, "ir")
    ir60 = window_value(summary, "ic_series", 60, "ir")
    ir120 = window_value(summary, "ic_series", 120, "ir")
    dd20 = window_value(summary, "drawdown", 20, "group_top_relative_drawdown")
    dd60 = window_value(summary, "drawdown", 60, "group_top_relative_drawdown")
    coverage20 = latest_coverage(summary, 20)
    stable_ic_score = sum(x for x in (ic20, ic60, ic120) if x is not None)
    recent_penalty = min(ic20 or 0.0, ic60 or 0.0)
    drawdown_penalty = min(dd20 or 0.0, dd60 or 0.0)
    value_score = (
        0.42 * (value_exposure or 0.0)
        + 0.28 * (ic60 or 0.0)
        + 0.20 * (ic120 or 0.0)
        + 0.10 * (ic20 or 0.0)
        + 0.08 * max(drawdown_penalty, -0.20)
    )
    if recent_penalty < -0.05:
        value_score += recent_penalty
    return {
        "factor": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "source_path": summary.get("source_path"),
        "score_path": summary.get("score_path"),
        "n_symbols": summary.get("n_symbols"),
        "latest_non_null": summary.get("latest_non_null"),
        "coverage20": coverage20,
        "value_btop_exposure": value_btop,
        "earnings_yield_exposure": earnings_yield,
        "value_exposure_mean": value_exposure,
        "beta_exposure": as_num(exposures.get("beta")),
        "growth_exposure": as_num(exposures.get("growth")),
        "size_exposure": as_num(exposures.get("size")),
        "ic20_mean": ic20,
        "ic60_mean": ic60,
        "ic120_mean": ic120,
        "ir20": ir20,
        "ir60": ir60,
        "ir120": ir120,
        "group_top_relative_drawdown_20": dd20,
        "group_top_relative_drawdown_60": dd60,
        "stable_ic_score": stable_ic_score,
        "value_score": value_score,
    }


def main():
    pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    rows = [row_from_summary(code, summary) for code, summary in pack["factor_summaries"].items()]

    def clean(row):
        return {
            key: (round(value, 6) if isinstance(value, float) else value)
            for key, value in row.items()
        }

    stable_value = [
        row for row in rows
        if (row["value_exposure_mean"] or 0.0) >= 0.20
        and (row["coverage20"] or 0.0) >= 0.99
        and (row["ic20_mean"] or -1.0) > 0.0
        and (row["ic60_mean"] or -1.0) > 0.0
        and (row["ic120_mean"] or -1.0) > 0.0
    ]
    pure_value = [row for row in rows if row["category"] == "value"]
    rejected_value = [
        row for row in pure_value
        if (row["value_exposure_mean"] or 0.0) >= 0.45
        and ((row["ic20_mean"] or 0.0) < -0.10 or (row["ic60_mean"] or 0.0) < -0.05)
    ]

    output = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "market_state": pack["market_state"],
        "value_style_state": pack["style_state"]["styles"]["value"],
        "top_stable_value_candidates": [clean(row) for row in sorted(stable_value, key=lambda r: r["value_score"], reverse=True)[:20]],
        "top_value_category_by_stable_ic": [clean(row) for row in sorted(pure_value, key=lambda r: r["stable_ic_score"], reverse=True)[:20]],
        "deep_value_warning_list": [clean(row) for row in sorted(rejected_value, key=lambda r: r["ic20_mean"] or 0.0)[:20]],
    }
    OUT_JSON.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")

    csv_fields = [
        "factor", "display_name", "category", "value_score", "value_exposure_mean",
        "value_btop_exposure", "earnings_yield_exposure", "ic20_mean", "ic60_mean",
        "ic120_mean", "ir20", "ir60", "ir120", "group_top_relative_drawdown_20",
        "group_top_relative_drawdown_60", "beta_exposure", "growth_exposure",
        "size_exposure", "coverage20", "source_path", "score_path",
    ]
    with OUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=csv_fields)
        writer.writeheader()
        for row in sorted(rows, key=lambda r: r["value_score"], reverse=True):
            writer.writerow({field: row.get(field) for field in csv_fields})

    print(json.dumps({
        "top_stable_value_candidates": output["top_stable_value_candidates"][:8],
        "deep_value_warning_list": output["deep_value_warning_list"][:8],
        "artifacts": [str(OUT_JSON), str(OUT_CSV)],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""PIT value-style factor screen for the 2024-11-29 committee prompt."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


def _find_repo_root(start: Path) -> Path:
    for parent in [start, *start.parents]:
        if (parent / "quant_core").exists() and (parent / "strategy").exists():
            return parent
    raise RuntimeError(f"Cannot locate AQH repo root from {start}")


ROOT = _find_repo_root(Path(__file__).resolve())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-11-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-11-29.json"
ASOF = pd.Timestamp("2024-11-28")
OUT_DIR = Path(__file__).resolve().parent


def _num(value):
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    return float(value)


def _read_ic_extra(path: str | None) -> dict:
    if not path:
        return {}
    p = ROOT / path
    if not p.exists():
        return {"ic_252_rows": 0}
    df = pd.read_parquet(p)
    if "date" in df.columns:
        dates = pd.to_datetime(df["date"])
    else:
        dates = pd.to_datetime(df.index)
    df = df.loc[dates <= ASOF].copy()
    if "ic_20d" not in df.columns:
        numeric_cols = df.select_dtypes("number").columns.tolist()
        if not numeric_cols:
            return {"ic_252_rows": len(df)}
        col = numeric_cols[0]
    else:
        col = "ic_20d"
    tail = df[col].dropna().tail(252)
    out = {"ic_252_rows": int(tail.shape[0])}
    if not tail.empty:
        out.update(
            {
                "ic_252_mean": _num(tail.mean()),
                "ic_252_std": _num(tail.std()),
                "ic_252_ir": _num(tail.mean() / tail.std()) if tail.std() else None,
                "ic_252_positive_ratio": _num((tail > 0).mean()),
            }
        )
    return out


def _read_drawdown_extra(path: str | None) -> dict:
    if not path:
        return {}
    p = ROOT / path
    if not p.exists():
        return {"dd_252_rows": 0}
    df = pd.read_parquet(p)
    if "date" in df.columns:
        dates = pd.to_datetime(df["date"])
    else:
        dates = pd.to_datetime(df.index)
    df = df.loc[dates <= ASOF].copy().tail(252)
    out = {"dd_252_rows": int(df.shape[0])}
    for col in ("group_top_relative_drawdown", "long_short_drawdown"):
        if col in df:
            s = df[col].dropna()
            out[f"{col}_252_min"] = _num(s.min()) if not s.empty else None
            out[f"{col}_latest"] = _num(s.iloc[-1]) if not s.empty else None
    return out


def main() -> None:
    fp = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    rows: list[dict] = []
    for code, item in fp["factor_summaries"].items():
        analysis = item.get("analysis", {})
        ic = analysis.get("ic_series", {})
        dd = analysis.get("drawdown", {})
        exp = item.get("style_exposure", {})
        rec = {
            "factor": code,
            "display_name": item.get("display_name"),
            "category": item.get("category"),
            "status": item.get("status"),
            "source_path": item.get("source_path"),
            "score_path": item.get("score_path"),
            "latest_non_null": item.get("latest_non_null"),
            "n_symbols": item.get("n_symbols"),
            "coverage_20": item.get("windows", {}).get("20", {}).get("coverage"),
            "coverage_60": item.get("windows", {}).get("60", {}).get("coverage"),
            "coverage_120": item.get("windows", {}).get("120", {}).get("coverage"),
            "latest_ic": ic.get("latest"),
            "ic_20_mean": ic.get("windows", {}).get("20", {}).get("mean"),
            "ic_60_mean": ic.get("windows", {}).get("60", {}).get("mean"),
            "ic_120_mean": ic.get("windows", {}).get("120", {}).get("mean"),
            "ic_20_ir": ic.get("windows", {}).get("20", {}).get("ir"),
            "ic_60_ir": ic.get("windows", {}).get("60", {}).get("ir"),
            "ic_120_ir": ic.get("windows", {}).get("120", {}).get("ir"),
            "dd_top_20": dd.get("windows", {}).get("20", {}).get("group_top_relative_drawdown"),
            "dd_top_60": dd.get("windows", {}).get("60", {}).get("group_top_relative_drawdown"),
            "dd_top_120": dd.get("windows", {}).get("120", {}).get("group_top_relative_drawdown"),
            "dd_ls_20": dd.get("windows", {}).get("20", {}).get("long_short_drawdown"),
            "dd_ls_60": dd.get("windows", {}).get("60", {}).get("long_short_drawdown"),
            "dd_ls_120": dd.get("windows", {}).get("120", {}).get("long_short_drawdown"),
            "exposure_beta": exp.get("beta"),
            "exposure_earnings_yield": exp.get("earnings_yield"),
            "exposure_growth": exp.get("growth"),
            "exposure_size": exp.get("size"),
            "exposure_value_btop": exp.get("value_btop"),
        }
        rec.update(_read_ic_extra(ic.get("path")))
        rec.update(_read_drawdown_extra(dd.get("path")))
        value_exposure = 0.55 * max(rec.get("exposure_value_btop") or 0, 0) + 0.45 * max(rec.get("exposure_earnings_yield") or 0, 0)
        rec["value_exposure_score"] = value_exposure
        rec["recent_ic_score"] = (
            0.45 * (rec.get("ic_20_mean") or 0)
            + 0.35 * (rec.get("ic_60_mean") or 0)
            + 0.20 * (rec.get("ic_120_mean") or 0)
        )
        rec["defensive_score"] = -1.0 * (rec.get("exposure_beta") or 0)
        coverage = min([x for x in (rec.get("coverage_20"), rec.get("coverage_60"), rec.get("coverage_120")) if x is not None] or [0])
        rec["coverage_min_120"] = coverage
        rec["screen_score"] = (
            0.42 * rec["value_exposure_score"]
            + 0.33 * rec["recent_ic_score"]
            + 0.15 * rec["defensive_score"]
            + 0.10 * coverage
        )
        rows.append(rec)

    df = pd.DataFrame(rows)
    value_like = df[
        (df["coverage_min_120"] >= 0.78)
        & (df["exposure_earnings_yield"].fillna(0) > 0)
        & (df["exposure_value_btop"].fillna(0) > 0)
    ].copy()
    value_category = df[df["category"].eq("value")].copy()
    quality_comp = df[
        df["category"].isin(["profit", "other", "liquidity"])
        & (df["exposure_earnings_yield"].fillna(0) > 0.15)
        & (df["exposure_value_btop"].fillna(0) > 0.10)
        & (df["ic_20_mean"].fillna(-9) > 0)
    ].copy()
    reject_watch = value_category[
        (value_category["dd_ls_120"].fillna(0) < -0.50)
        | (value_category["coverage_min_120"].fillna(0) < 0.75)
        | (value_category["ic_20_mean"].fillna(0) < 0)
    ].copy()

    sort_cols = ["screen_score", "recent_ic_score", "value_exposure_score"]
    for frame, name in [
        (df.sort_values(sort_cols, ascending=False).head(40), "all_top40"),
        (value_like.sort_values(sort_cols, ascending=False).head(40), "value_like_top40"),
        (value_category.sort_values(sort_cols, ascending=False), "value_category_all"),
        (quality_comp.sort_values(sort_cols, ascending=False).head(30), "quality_comp_top30"),
        (reject_watch.sort_values(["dd_ls_120", "coverage_min_120"], ascending=[True, True]).head(30), "reject_watch"),
    ]:
        frame.to_csv(OUT_DIR / f"{name}.csv", index=False)

    market = fp["market_state"]
    style = fp["style_state"]["styles"]["value"]["inputs"]
    summary = {
        "asof_date": fp["asof_date"],
        "rebalance_date": fp["rebalance_date"],
        "resource_manifest_hash": manifest["resource_manifest_hash"],
        "factor_pool": fp["factor_pool"],
        "market_value_snapshot": {
            "fed_spread": market["fed_model"].get("fed_spread"),
            "equity_earnings_yield": market["fed_model"].get("equity_earnings_yield"),
            "rf_latest_decimal": market["fed_model"].get("rf_latest_decimal"),
            "rf_percentile_5y": market["fed_model"].get("rf_percentile_5y"),
            "pe_ttm_latest": market["index_indicators"]["pe_ttm"].get("latest"),
            "pe_ttm_percentile_5y": market["index_indicators"]["pe_ttm"].get("percentile_5y"),
            "pb_lf_latest": market["index_indicators"]["pb_lf"].get("latest"),
            "pb_lf_percentile_5y": market["index_indicators"]["pb_lf"].get("percentile_5y"),
            "dividend_yield_ttm_latest": market["index_indicators"]["dividend_yield_ttm"].get("latest"),
            "dividend_yield_ttm_percentile_5y": market["index_indicators"]["dividend_yield_ttm"].get("percentile_5y"),
            "turnover_median_percentile_2y": market["turnover"].get("median_turnover_percentile_2y"),
            "benchmark_return_20": market["returns"]["benchmark"]["return_windows"].get("20"),
            "benchmark_return_60": market["returns"]["benchmark"]["return_windows"].get("60"),
            "benchmark_return_120": market["returns"]["benchmark"]["return_windows"].get("120"),
            "benchmark_vol_60": market["returns"]["benchmark"]["vol_windows"].get("60"),
        },
        "style_value_snapshot": style,
        "top_value_like": value_like.sort_values(sort_cols, ascending=False).head(12).to_dict("records"),
        "top_value_category": value_category.sort_values(sort_cols, ascending=False).head(12).to_dict("records"),
        "quality_comp": quality_comp.sort_values(sort_cols, ascending=False).head(12).to_dict("records"),
        "reject_watch": reject_watch.sort_values(["dd_ls_120", "coverage_min_120"], ascending=[True, True]).head(12).to_dict("records"),
    }
    (OUT_DIR / "value_research_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps({"rows": len(df), "out_dir": str(OUT_DIR), "top_value_like": [r["factor"] for r in summary["top_value_like"][:8]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()

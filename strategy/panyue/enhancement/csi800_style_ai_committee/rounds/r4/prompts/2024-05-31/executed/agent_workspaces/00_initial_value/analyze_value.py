import json
from pathlib import Path

import numpy as np
import pandas as pd


ASOF = pd.Timestamp("2024-05-30")


def _find_repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "README.md").exists() and (parent / "strategy").exists() and (parent / "factor").exists():
            return parent
    raise RuntimeError("repo root not found")


ROOT = _find_repo_root()
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-05-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-05-31.json"
OUT_DIR = Path(__file__).resolve().parent


def _to_date_index(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if "date" in out.columns:
        out["date"] = pd.to_datetime(out["date"])
        out = out.set_index("date")
    else:
        out.index = pd.to_datetime(out.index)
    return out.sort_index()


def _window_nav_return(series: pd.Series, days: int) -> float | None:
    s = series.dropna()
    s = s[s.index <= ASOF].tail(days + 1)
    if len(s) < 2:
        return None
    start = s.iloc[0]
    end = s.iloc[-1]
    if not np.isfinite(start) or start == 0:
        return None
    return float(end / start - 1.0)


def _window_ic_stats(series: pd.Series, days: int) -> dict:
    s = series.dropna()
    s = s[s.index <= ASOF].tail(days)
    if len(s) == 0:
        return {"rows": 0, "mean": None, "ir": None}
    std = float(s.std(ddof=0))
    mean = float(s.mean())
    return {"rows": int(len(s)), "mean": mean, "ir": None if std == 0 else float(mean / std)}


def _read_analysis_metric(path: str | None, column: str, windows: tuple[int, ...]) -> dict:
    if not path:
        return {}
    p = ROOT / path
    if not p.exists():
        return {}
    df = _to_date_index(pd.read_parquet(p))
    if column not in df.columns:
        return {}
    return {str(w): _window_ic_stats(df[column], w) for w in windows}


def _read_nav_metric(analysis_dir: str | None, column: str, windows: tuple[int, ...]) -> dict:
    if not analysis_dir:
        return {}
    p = ROOT / analysis_dir / "long_nav.parquet"
    if not p.exists():
        return {}
    df = _to_date_index(pd.read_parquet(p))
    if column not in df.columns:
        return {}
    return {str(w): _window_nav_return(df[column], w) for w in windows}


def _score_row(summary: dict) -> dict:
    analysis = summary.get("analysis", {})
    ic_info = analysis.get("ic_series", {})
    dd_info = analysis.get("drawdown", {})
    style = summary.get("style_exposure") or {}
    windows = ic_info.get("windows") or {}
    dd_windows = dd_info.get("windows") or {}
    value_inputs = [
        style.get("earnings_yield"),
        style.get("value_btop"),
    ]
    value_inputs = [x for x in value_inputs if x is not None and np.isfinite(x)]
    value_exposure = float(np.mean(value_inputs)) if value_inputs else None
    return {
        "factor": summary.get("factor_code"),
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "last_observed_date": summary.get("last_observed_date"),
        "source_path": summary.get("source_path"),
        "score_path": summary.get("score_path"),
        "analysis_dir": analysis.get("analysis_dir"),
        "style_earnings_yield": style.get("earnings_yield"),
        "style_value_btop": style.get("value_btop"),
        "style_growth": style.get("growth"),
        "style_size": style.get("size"),
        "value_exposure_mean": value_exposure,
        "ic20": (windows.get("20") or {}).get("mean"),
        "ir20": (windows.get("20") or {}).get("ir"),
        "ic60": (windows.get("60") or {}).get("mean"),
        "ir60": (windows.get("60") or {}).get("ir"),
        "ic120": (windows.get("120") or {}).get("mean"),
        "ir120": (windows.get("120") or {}).get("ir"),
        "dd20": (dd_windows.get("20") or {}).get("group_top_relative_drawdown"),
        "dd60": (dd_windows.get("60") or {}).get("group_top_relative_drawdown"),
        "dd120": (dd_windows.get("120") or {}).get("group_top_relative_drawdown"),
        "coverage120": ((summary.get("windows") or {}).get("120") or {}).get("coverage"),
    }


def main() -> None:
    feature_pack = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    factor_summaries = feature_pack["factor_summaries"]
    rows = [_score_row(v) for v in factor_summaries.values()]
    table = pd.DataFrame(rows)

    # Focus table: value-category factors plus non-value factors with clear CNE5 value exposure.
    focus = table[
        (table["category"].eq("value"))
        | (table["style_earnings_yield"].fillna(0) >= 0.18)
        | (table["style_value_btop"].fillna(0) >= 0.18)
    ].copy()
    for col in ["ic20", "ic60", "ic120", "ir20", "ir60", "ir120", "dd20", "dd60", "dd120"]:
        focus[col] = pd.to_numeric(focus[col], errors="coerce")
    focus["fresh_asof"] = focus["last_observed_date"].eq("2024-05-30")
    focus["evidence_score"] = (
        0.35 * focus["ic120"].fillna(-1)
        + 0.30 * focus["ic60"].fillna(-1)
        + 0.15 * focus["ic20"].fillna(-1)
        + 0.10 * focus["value_exposure_mean"].fillna(0)
        - 0.10 * focus["dd120"].fillna(-1).abs()
    )

    candidates = ["EP_TTM", "DIVIDEND_RATE", "EP_OLS_TTM", "NP_Q", "ABCM_V3_LONG"]
    rejects = ["PB_MRQ", "BP_MRQ", "BP_LOG_OLS_RESID", "QUALITY_VALUE_BLEND", "RECON_CON_EP", "VALUE_BLEND", "NP_TTM"]
    detailed = {}
    for code in candidates + rejects:
        row = table.loc[table["factor"].eq(code)].iloc[0].to_dict()
        analysis = factor_summaries[code].get("analysis", {})
        ic_path = (analysis.get("ic_series") or {}).get("path")
        row["ic_extra"] = _read_analysis_metric(ic_path, (analysis.get("ic_series") or {}).get("column", "ic_20d"), (20, 60, 120, 252))
        row["relative_nav_return"] = _read_nav_metric(analysis.get("analysis_dir"), "group_top_relative_nav", (20, 60, 120, 252))
        row["long_short_nav_return"] = _read_nav_metric(analysis.get("analysis_dir"), "group_top_long_short_nav", (20, 60, 120, 252))
        detailed[code] = row

    market = feature_pack["market_state"]
    style_value = feature_pack["style_state"]["styles"]["value"]
    audit = {
        "feature_pack": str(FEATURE_PACK.relative_to(ROOT)),
        "resource_manifest": str(RESOURCE_MANIFEST.relative_to(ROOT)),
        "resources_by_type": {},
        "matrix_roles": [
            {
                "name": r.get("name"),
                "role": r.get("role"),
                "metadata_md": r.get("metadata_md"),
                "max_observed_date": r.get("max_observed_date"),
            }
            for r in manifest["resources"]
            if r.get("source_type") == "matrix"
        ],
    }
    for r in manifest["resources"]:
        audit["resources_by_type"][r["source_type"]] = audit["resources_by_type"].get(r["source_type"], 0) + 1

    output = {
        "asof_date": feature_pack["asof_date"],
        "universe": feature_pack["universe"],
        "market_snapshot": {
            "fed_spread": market["fed_model"].get("fed_spread"),
            "equity_earnings_yield": market["fed_model"].get("equity_earnings_yield"),
            "rf_latest_decimal": market["fed_model"].get("rf_latest_decimal"),
            "rf_percentile_5y": market["fed_model"].get("rf_percentile_5y"),
            "pb_lf_latest": market["index_indicators"]["pb_lf"].get("latest"),
            "pb_lf_percentile_5y": market["index_indicators"]["pb_lf"].get("percentile_5y"),
            "pb_ttm_percentile_5y": market["index_indicators"]["pb_ttm"].get("percentile_5y"),
            "pe_ttm_latest": market["index_indicators"]["pe_ttm"].get("latest"),
            "pe_ttm_percentile_5y": market["index_indicators"]["pe_ttm"].get("percentile_5y"),
            "dividend_yield_latest": market["index_indicators"]["dividend_yield_ttm"].get("latest"),
            "dividend_yield_percentile_5y": market["index_indicators"]["dividend_yield_ttm"].get("percentile_5y"),
            "benchmark_return_20": market["returns"]["benchmark"]["return_windows"].get("20"),
            "benchmark_return_60": market["returns"]["benchmark"]["return_windows"].get("60"),
            "benchmark_return_120": market["returns"]["benchmark"]["return_windows"].get("120"),
            "benchmark_vol_20": market["returns"]["benchmark"]["vol_windows"].get("20"),
            "turnover_percentile_2y": market["turnover"].get("median_turnover_percentile_2y"),
        },
        "style_value_snapshot": style_value,
        "top_value_focus": focus.sort_values("evidence_score", ascending=False).head(30).replace({np.nan: None}).to_dict(orient="records"),
        "candidate_details": detailed,
        "resource_audit": audit,
    }
    (OUT_DIR / "value_analysis_summary.json").write_text(json.dumps(output, ensure_ascii=False, indent=2))
    focus.sort_values("evidence_score", ascending=False).to_csv(OUT_DIR / "value_focus_table.csv", index=False)


if __name__ == "__main__":
    main()

import json
from pathlib import Path

import pandas as pd


ASOF = pd.Timestamp("2024-08-29")
ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-08-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-08-30.json"
OUT = Path(__file__).with_name("value_research_results.json")

WINDOWS = {
    "1y_252": 252,
    "half_year_126": 126,
    "quarter_63": 63,
    "month_21": 21,
}


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def finite_float(value):
    try:
        if pd.isna(value):
            return None
        return float(value)
    except TypeError:
        return None


def parquet_until_asof(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path, filters=[("date", "<=", ASOF)])


def window_stats(series: pd.Series, n: int) -> dict:
    s = series.dropna().tail(n)
    if s.empty:
        return {"rows": 0, "mean": None, "std": None, "ir": None, "positive_rate": None, "latest": None}
    std = s.std()
    return {
        "rows": int(s.shape[0]),
        "mean": finite_float(s.mean()),
        "std": finite_float(std),
        "ir": finite_float(s.mean() / std) if std and not pd.isna(std) else None,
        "positive_rate": finite_float((s > 0).mean()),
        "latest": finite_float(s.iloc[-1]),
    }


def drawdown_stats(df: pd.DataFrame, n: int) -> dict:
    tail = df.tail(n)
    out = {"rows": int(tail.shape[0])}
    for col in ["group_top_relative_drawdown", "long_short_drawdown"]:
        if col in tail:
            out[col] = finite_float(tail[col].min())
    return out


def factor_time_series_stats(summary: dict) -> dict:
    analysis = summary.get("analysis", {})
    ic_info = analysis.get("ic_series", {})
    dd_info = analysis.get("drawdown", {})
    out = {}
    ic_path = ic_info.get("path")
    col = ic_info.get("column", "ic_20d")
    if ic_path:
        try:
            ic_df = parquet_until_asof(ROOT / ic_path)
            s = ic_df[col]
            out["ic_windows"] = {label: window_stats(s, n) for label, n in WINDOWS.items()}
            out["ic_last_observed"] = str(ic_df.index.max().date())
        except Exception as exc:
            out["ic_error"] = str(exc)
    dd_path = dd_info.get("path")
    if dd_path:
        try:
            dd_df = parquet_until_asof(ROOT / dd_path)
            out["drawdown_windows"] = {label: drawdown_stats(dd_df, n) for label, n in WINDOWS.items()}
            out["drawdown_last_observed"] = str(dd_df.index.max().date())
        except Exception as exc:
            out["drawdown_error"] = str(exc)
    return out


def style_exposure_score(summary: dict) -> float:
    exposure = summary.get("style_exposure") or {}
    btop = max(0.0, float(exposure.get("value_btop") or 0.0))
    ey = max(0.0, float(exposure.get("earnings_yield") or 0.0))
    beta_defense = max(0.0, -float(exposure.get("beta") or 0.0))
    growth_penalty = max(0.0, float(exposure.get("growth") or 0.0)) * 0.15
    return 0.45 * btop + 0.45 * ey + 0.10 * beta_defense - growth_penalty


def ic_quality_score(stats: dict) -> float:
    ic = stats.get("ic_windows", {})
    parts = []
    for label, weight in [("1y_252", 0.35), ("half_year_126", 0.30), ("quarter_63", 0.25), ("month_21", 0.10)]:
        row = ic.get(label, {})
        mean = row.get("mean")
        ir = row.get("ir")
        pos = row.get("positive_rate")
        if mean is not None:
            parts.append(weight * mean)
        if ir is not None:
            parts.append(0.02 * weight * max(-2.0, min(2.0, ir)))
        if pos is not None:
            parts.append(0.01 * weight * (pos - 0.5))
    return float(sum(parts))


def main():
    feature = read_json(FEATURE_PACK)
    manifest = read_json(RESOURCE_MANIFEST)

    matrix_md_reads = []
    for resource in manifest["resources"]:
        if resource.get("source_type") == "matrix" and resource.get("metadata_md"):
            md_path = ROOT / resource["metadata_md"]
            text = md_path.read_text(encoding="utf-8")
            matrix_md_reads.append(
                {
                    "name": resource["name"],
                    "role": resource.get("role"),
                    "metadata_md": resource["metadata_md"],
                    "chars": len(text),
                    "max_observed_date": resource.get("max_observed_date"),
                }
            )

    factor_rows = []
    for code, summary in feature["factor_summaries"].items():
        if summary.get("status") != "ok":
            continue
        ts_stats = factor_time_series_stats(summary)
        row = {
            "factor": code,
            "display_name": summary.get("display_name"),
            "category": summary.get("category"),
            "latest_non_null": summary.get("latest_non_null"),
            "n_symbols": summary.get("n_symbols"),
            "coverage_latest": finite_float((summary.get("latest_non_null") or 0) / (summary.get("n_symbols") or 1)),
            "style_exposure": summary.get("style_exposure") or {},
            "feature_windows": summary.get("windows") or {},
            "analysis": ts_stats,
            "score_path": summary.get("score_path"),
            "source_path": summary.get("source_path"),
        }
        row["value_exposure_score"] = style_exposure_score(summary)
        row["ic_quality_score"] = ic_quality_score(ts_stats)
        row["combined_value_research_score"] = row["value_exposure_score"] + row["ic_quality_score"]
        factor_rows.append(row)

    value_ranked = sorted(
        factor_rows,
        key=lambda x: (x["category"] == "value", x["combined_value_research_score"]),
        reverse=True,
    )
    value_category_ranked = [x for x in value_ranked if x["category"] == "value"]
    all_value_exposure_ranked = sorted(factor_rows, key=lambda x: x["value_exposure_score"], reverse=True)

    focus_codes = [
        "CFP_LOG_OLS_RESID",
        "BP_MRQ",
        "EP_TTM",
        "DIVIDEND_RATE",
        "CASH_OF_NP_TTM",
        "EP_LOG_OLS_RESID",
        "SP_LOG_OLS_RESID",
        "BP_MRQ_PCT_1Y",
        "EP_TTM_PCT_1Y",
        "DIV_RATIO",
        "DIV_RATIO2",
    ]
    focus = {row["factor"]: row for row in factor_rows if row["factor"] in focus_codes}

    standard_reads = []
    for code in focus:
        row = focus.get(code)
        if not row or not row.get("source_path"):
            continue
        factor_py = ROOT / row["source_path"] / "factor.py"
        if factor_py.exists():
            text = factor_py.read_text(encoding="utf-8")
            standard_reads.append({"factor": code, "path": str(factor_py.relative_to(ROOT)), "chars": len(text)})

    output = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "researcher": "value",
        "feature_pack_path": str(FEATURE_PACK.relative_to(ROOT)),
        "resource_manifest_path": str(RESOURCE_MANIFEST.relative_to(ROOT)),
        "market_state_extract": feature["market_state"],
        "style_state_value": feature["style_state"]["styles"]["value"],
        "factor_pool": feature["factor_pool"],
        "matrix_metadata_reads": matrix_md_reads,
        "standard_factor_reads": standard_reads,
        "top_value_category": value_category_ranked[:20],
        "top_value_exposure_all_categories": all_value_exposure_ranked[:20],
        "focus_factors": focus,
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(OUT), "factor_rows": len(factor_rows), "matrix_md_reads": len(matrix_md_reads)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

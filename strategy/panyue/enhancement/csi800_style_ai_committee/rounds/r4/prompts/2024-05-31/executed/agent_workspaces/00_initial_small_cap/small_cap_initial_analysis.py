import json
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-05-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-05-31.json"
ASOF = pd.Timestamp("2024-05-30")

SELECTED = [
    "NP_TTM_YOY",
    "HOLDER_NUMBER_INCREASE",
    "EP_OLS_TTM",
    "CASH_OF_NP_TTM",
]
WATCHLIST = [
    "OP_TTM_YOY_STB_2Y",
    "NP_Q_YOY_STB_2Y",
    "EXPECTED_DIVIDEND_YIELD",
]
REJECTED = [
    "SM_MKT_CAP",
    "MKT_CAP",
    "REVERSE_12M",
    "AMOUNT_1M",
    "KURAMOTO_SYNC_COS",
]


def load_json(path):
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def factor_summary_view(feature_pack, factor):
    s = feature_pack["factor_summaries"][factor]
    ic = s.get("analysis", {}).get("ic_series", {})
    dd = s.get("analysis", {}).get("drawdown", {})
    return {
        "factor": factor,
        "display_name": s.get("display_name"),
        "category": s.get("category"),
        "source_path": s.get("source_path"),
        "score_path": s.get("score_path"),
        "latest_non_null": s.get("latest_non_null"),
        "coverage_20d": s.get("windows", {}).get("20", {}).get("coverage"),
        "style_exposure": s.get("style_exposure"),
        "ic_latest": ic.get("latest"),
        "ic_windows": ic.get("windows"),
        "drawdown_windows": dd.get("windows"),
    }


def analysis_dir_for(manifest, factor):
    for item in manifest["resources"]:
        if item.get("source_type") == "factor_cache" and item.get("name") == factor:
            return ROOT / item["analysis_dir"]
    return None


def tail_window_stats(series, windows):
    out = {}
    series = pd.to_numeric(series, errors="coerce").dropna()
    series = series.loc[series.index <= ASOF]
    for w in windows:
        tail = series.tail(w)
        out[str(w)] = {
            "rows": int(len(tail)),
            "mean": None if tail.empty else float(tail.mean()),
            "std": None if tail.empty else float(tail.std(ddof=0)),
            "last": None if tail.empty else float(tail.iloc[-1]),
        }
    return out


def factor_timeseries_stats(manifest, factor):
    analysis_dir = analysis_dir_for(manifest, factor)
    if analysis_dir is None:
        return {"status": "missing_analysis_dir"}
    result = {"analysis_dir": str(analysis_dir.relative_to(ROOT))}
    ic_path = analysis_dir / "ic_series.parquet"
    if ic_path.exists():
        ic = pd.read_parquet(ic_path)
        if "ic_20d" in ic.columns:
            result["ic_20d_windows"] = tail_window_stats(ic["ic_20d"], [20, 60, 120, 240])
    dd_path = analysis_dir / "drawdown.parquet"
    if dd_path.exists():
        dd = pd.read_parquet(dd_path)
        for col in ["group_top_relative_drawdown", "long_short_drawdown"]:
            if col in dd.columns:
                result[f"{col}_latest"] = float(pd.to_numeric(dd.loc[dd.index <= ASOF, col], errors="coerce").dropna().iloc[-1])
    nav_path = analysis_dir / "long_nav.parquet"
    if nav_path.exists():
        nav = pd.read_parquet(nav_path)
        result["long_nav_columns"] = list(nav.columns)
    return result


def rank_small_cap_candidates(feature_pack):
    rows = []
    for factor, s in feature_pack["factor_summaries"].items():
        sx = s.get("style_exposure") or {}
        size = sx.get("size")
        ic = s.get("analysis", {}).get("ic_series", {})
        wins = ic.get("windows", {}) if isinstance(ic, dict) else {}
        dd = s.get("analysis", {}).get("drawdown", {}).get("windows", {})
        if size is None:
            continue
        ic20 = wins.get("20", {}).get("mean")
        ic60 = wins.get("60", {}).get("mean")
        ic120 = wins.get("120", {}).get("mean")
        dd60 = dd.get("60", {}).get("group_top_relative_drawdown")
        if ic20 is None or ic60 is None:
            continue
        small_or_neutral = size <= 0.08
        positive_recent = ic20 > 0 and ic60 > 0
        if not (small_or_neutral and positive_recent):
            continue
        score = (
            ic20 * 1.2
            + ic60 * 1.2
            + (ic120 or 0) * 0.6
            + min(0.0, dd60 or 0.0) * 0.25
            - max(0.0, size) * 0.2
        )
        rows.append(
            {
                "factor": factor,
                "display_name": s.get("display_name"),
                "category": s.get("category"),
                "size_exposure": size,
                "beta_exposure": sx.get("beta"),
                "ic20_mean": ic20,
                "ic60_mean": ic60,
                "ic120_mean": ic120,
                "ic60_ir": wins.get("60", {}).get("ir"),
                "latest_ic": ic.get("latest"),
                "dd60_top_relative": dd60,
                "coverage_20d": s.get("windows", {}).get("20", {}).get("coverage"),
                "small_cap_research_score": score,
            }
        )
    return sorted(rows, key=lambda x: x["small_cap_research_score"], reverse=True)[:25]


def main():
    feature_pack = load_json(FEATURE_PACK)
    manifest = load_json(RESOURCE_MANIFEST)
    factors = SELECTED + WATCHLIST + REJECTED
    output = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "feature_pack_hash": feature_pack["feature_pack_hash"],
        "resource_manifest_hash": manifest["resource_manifest_hash"],
        "market_state": feature_pack["market_state"],
        "small_cap_style_state": feature_pack["style_state"]["styles"]["small_cap"],
        "factor_views": {f: factor_summary_view(feature_pack, f) for f in factors},
        "factor_timeseries": {f: factor_timeseries_stats(manifest, f) for f in factors},
        "small_or_neutral_positive_ic_rank": rank_small_cap_candidates(feature_pack),
    }
    out_path = Path(__file__).with_name("small_cap_initial_analysis_results.json")
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(out_path)


if __name__ == "__main__":
    main()

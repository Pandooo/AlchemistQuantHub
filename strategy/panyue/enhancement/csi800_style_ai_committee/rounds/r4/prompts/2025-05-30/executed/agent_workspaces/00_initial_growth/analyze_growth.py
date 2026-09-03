import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件仍使用旧 matrix 入口或直接 matrix parquet 路径。"
    " 单独维护、调整或跑通前必须迁移到 quant_core.data.matrix.MatrixAdapter/MatrixBuilder "
    "或 /auto-data:matrix CLI。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 旧入口仅作历史 research 兼容；维护时必须迁移到 quant_core.data.matrix。

import json
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-05-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-05-30.json"
UNIVERSE_MATRIX = ROOT / ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet"
UNIVERSE_METADATA = ROOT / ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.md"
OUT_JSON = Path(__file__).with_name("growth_analysis_summary.json")
OUT_CSV = Path(__file__).with_name("growth_factor_rank.csv")


def metric(summary, path, default=None):
    cur = summary
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def signed_quality(row):
    """Rank for value judgment, not portfolio optimization."""
    ic60 = row.get("ic60_mean")
    ir60 = row.get("ic60_ir")
    ic20 = row.get("ic20_mean")
    ir20 = row.get("ic20_ir")
    latest_ic = row.get("latest_ic")
    dd60 = row.get("top_dd60")
    growth_exp = row.get("growth_exposure")
    coverage = row.get("coverage20")
    stale = row.get("stale")

    score = 0.0
    for value, weight in [
        (ic60, 4.0),
        (ir60, 2.0),
        (ic20, 2.0),
        (ir20, 1.0),
        (latest_ic, 0.7),
        (growth_exp, 1.5),
        (coverage, 0.5),
    ]:
        if value is not None:
            score += weight * float(value)
    if dd60 is not None:
        score += 0.8 * float(dd60)
    if stale:
        score -= 0.4
    return score


def rq_symbol(symbol):
    text = str(symbol)
    if text.endswith(".SZ"):
        return text[:-3] + ".XSHE"
    if text.endswith(".SH"):
        return text[:-3] + ".XSHG"
    if text.endswith(".BJ"):
        return text[:-3] + ".BJSE"
    return text


def main():
    feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    asof_date = feature_pack["asof_date"]

    rows = []
    data_gaps = []
    for code, summary in feature_pack["factor_summaries"].items():
        analysis = summary.get("analysis", {})
        ic_series = analysis.get("ic_series", {})
        drawdown = analysis.get("drawdown", {})
        style_exp = summary.get("style_exposure", {})
        row = {
            "factor": code,
            "category": summary.get("category"),
            "display_name": summary.get("display_name"),
            "last_observed_date": summary.get("last_observed_date"),
            "stale": summary.get("last_observed_date") != asof_date,
            "latest_non_null": summary.get("latest_non_null"),
            "n_symbols": summary.get("n_symbols"),
            "latest_coverage": (
                summary.get("latest_non_null") / summary.get("n_symbols")
                if summary.get("latest_non_null") is not None and summary.get("n_symbols")
                else None
            ),
            "coverage20": metric(summary, ["windows", "20", "coverage"]),
            "coverage60": metric(summary, ["windows", "60", "coverage"]),
            "latest_mean": summary.get("latest_mean"),
            "latest_std": summary.get("latest_std"),
            "latest_ic": ic_series.get("latest"),
            "ic20_mean": metric(ic_series, ["windows", "20", "mean"]),
            "ic20_ir": metric(ic_series, ["windows", "20", "ir"]),
            "ic60_mean": metric(ic_series, ["windows", "60", "mean"]),
            "ic60_ir": metric(ic_series, ["windows", "60", "ir"]),
            "ic120_mean": metric(ic_series, ["windows", "120", "mean"]),
            "ic120_ir": metric(ic_series, ["windows", "120", "ir"]),
            "top_dd20": metric(drawdown, ["windows", "20", "group_top_relative_drawdown"]),
            "top_dd60": metric(drawdown, ["windows", "60", "group_top_relative_drawdown"]),
            "top_dd120": metric(drawdown, ["windows", "120", "group_top_relative_drawdown"]),
            "growth_exposure": style_exp.get("growth"),
            "beta_exposure": style_exp.get("beta"),
            "size_exposure": style_exp.get("size"),
            "earnings_yield_exposure": style_exp.get("earnings_yield"),
            "value_btop_exposure": style_exp.get("value_btop"),
            "score_path": summary.get("score_path"),
            "analysis_dir": analysis.get("analysis_dir"),
            "source_path": summary.get("source_path"),
        }
        row["quality_score"] = signed_quality(row)
        rows.append(row)
        if summary.get("status") != "ok":
            data_gaps.append(f"{code}: status={summary.get('status')}")
        if row["stale"]:
            data_gaps.append(f"{code}: last_observed_date={summary.get('last_observed_date')} != {asof_date}")
        if row["latest_coverage"] is not None and row["latest_coverage"] < 0.9:
            data_gaps.append(f"{code}: latest_coverage={row['latest_coverage']:.3f}")

    df = pd.DataFrame(rows)
    growth_df = df[df["category"].eq("growth")].copy()
    growth_rank = growth_df.sort_values(
        ["quality_score", "ic60_mean", "ic20_mean", "growth_exposure"],
        ascending=[False, False, False, False],
    )
    all_positive_growth_exp = df[df["growth_exposure"].fillna(-999) > 0].sort_values(
        ["quality_score", "growth_exposure"], ascending=[False, False]
    )
    all_negative_growth_exp = df[df["growth_exposure"].fillna(999) < 0].sort_values(
        ["growth_exposure"], ascending=True
    )
    stale = df[df["stale"]].sort_values(["category", "factor"])

    # Candidate-specific latest cross-sectional spread among CSI800 names.
    _ = UNIVERSE_METADATA.read_text(encoding="utf-8")
    universe_df = pd.read_parquet(UNIVERSE_MATRIX)
    if isinstance(universe_df.index, pd.MultiIndex):
        ann = pd.to_datetime(universe_df.index.get_level_values("ann_date"))
        biz = pd.to_datetime(universe_df.index.get_level_values("biz_date"))
        visible = universe_df.loc[(ann <= pd.Timestamp(asof_date)) & (biz <= pd.Timestamp(asof_date))]
        if visible.empty:
            data_gaps.append(f"universe: no rows <= {asof_date}")
            universe_symbols = set()
        else:
            last_key = visible.index[-1]
            universe_latest = visible.loc[last_key]
            universe_symbols = {
                rq_symbol(symbol)
                for symbol, value in universe_latest.items()
                if pd.notna(value) and float(value) > 0
            }
    else:
        visible = universe_df.loc[pd.to_datetime(universe_df.index) <= pd.Timestamp(asof_date)]
        universe_latest = visible.iloc[-1] if not visible.empty else pd.Series(dtype=float)
        universe_symbols = {
            rq_symbol(symbol)
            for symbol, value in universe_latest.items()
            if pd.notna(value) and float(value) > 0
        }

    candidate_probe = [
        "NP_TTM_YOY",
        "NP_Q_YOY_STB_2Y",
        "OP_TTM_YOY_STB_2Y",
        "EPS_ACCELERATION",
        "FORECAST_NP_YOY_FY1",
        "FORECAST_NP_YOY_FY1_WIND",
        "SUE",
        "SUR",
        "ROE_PROTECTOR",
        "NP_TTM_ACCELERATION",
        "NP_TTM_STDADJ_ACCELERATION",
        "UMR_3M",
        "TURNOVER_1M",
    ]
    factor_paths = {
        code: feature_pack["factor_summaries"][code]["score_path"]
        for code in candidate_probe
        if code in feature_pack["factor_summaries"]
    }
    latest_spreads = {}
    for code, rel_path in factor_paths.items():
        path = ROOT / rel_path
        if not path.exists():
            data_gaps.append(f"{code}: score parquet missing at {rel_path}")
            continue
        score_df = pd.read_parquet(path)
        # Support either wide date x symbol or long tables.
        if isinstance(score_df.index, pd.MultiIndex):
            date_level = 0
            dates = pd.to_datetime(score_df.index.get_level_values(date_level))
            score_df = score_df.loc[dates <= pd.Timestamp(asof_date)]
            if score_df.empty:
                data_gaps.append(f"{code}: no score rows <= {asof_date}")
                continue
            last_date = score_df.index.get_level_values(date_level).max()
            latest = score_df.xs(last_date, level=date_level)
            series = latest.iloc[:, 0] if isinstance(latest, pd.DataFrame) else latest
        else:
            idx = pd.to_datetime(score_df.index)
            score_df = score_df.loc[idx <= pd.Timestamp(asof_date)]
            if score_df.empty:
                data_gaps.append(f"{code}: no score rows <= {asof_date}")
                continue
            last_date = score_df.index.max()
            latest = score_df.loc[last_date]
            series = latest if isinstance(latest, pd.Series) else latest.iloc[0]
        if universe_symbols:
            series = series[[symbol for symbol in series.index if str(symbol) in universe_symbols]]
        series = pd.to_numeric(series, errors="coerce").dropna()
        if series.empty:
            data_gaps.append(f"{code}: latest score all null")
            continue
        qs = series.quantile([0.1, 0.25, 0.5, 0.75, 0.9])
        latest_spreads[code] = {
            "count": int(series.count()),
            "last_observed_date": str(last_date)[:10],
            "q10": float(qs.loc[0.1]),
            "q25": float(qs.loc[0.25]),
            "median": float(qs.loc[0.5]),
            "q75": float(qs.loc[0.75]),
            "q90": float(qs.loc[0.9]),
            "top_bottom_spread_q90_q10": float(qs.loc[0.9] - qs.loc[0.1]),
        }

    matrix_resources = [
        r for r in manifest["resources"] if r.get("source_type") == "matrix"
    ]
    output = {
        "asof_date": asof_date,
        "rebalance_date": feature_pack["rebalance_date"],
        "style_growth_state": feature_pack["style_state"]["styles"]["growth"],
        "market_state": feature_pack["market_state"],
        "factor_pool": feature_pack["factor_pool"],
        "matrix_resource_count": len(matrix_resources),
        "growth_factor_top15": growth_rank.head(15).to_dict(orient="records"),
        "growth_factor_bottom10": growth_df.sort_values("quality_score").head(10).to_dict(orient="records"),
        "all_factor_top_positive_growth_exposure": all_positive_growth_exp.head(20).to_dict(orient="records"),
        "all_factor_most_negative_growth_exposure": all_negative_growth_exp.head(20).to_dict(orient="records"),
        "stale_factors": stale[["factor", "category", "last_observed_date", "score_path"]].to_dict(orient="records"),
        "latest_score_spreads": latest_spreads,
        "data_gaps": data_gaps,
        "resource_paths": {
            "feature_pack": str(FEATURE_PACK.relative_to(ROOT)),
            "resource_manifest": str(RESOURCE_MANIFEST.relative_to(ROOT)),
            "universe_metadata": str(UNIVERSE_METADATA.relative_to(ROOT)),
            "universe_matrix": str(UNIVERSE_MATRIX.relative_to(ROOT)),
        },
    }
    growth_rank.to_csv(OUT_CSV, index=False)
    OUT_JSON.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "output_json": str(OUT_JSON),
        "output_csv": str(OUT_CSV),
        "growth_top5": growth_rank.head(5)["factor"].tolist(),
        "data_gap_count": len(data_gaps),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()

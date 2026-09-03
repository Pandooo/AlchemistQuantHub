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
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-04-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-04-30.json"
OUT = Path(__file__).with_name("growth_analysis_summary.json")
ASOF = pd.Timestamp("2025-04-29")
STYLE_MATRICES = {
    "growth": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_growth.parquet",
    "beta": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_beta.parquet",
    "earnings_yield": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_earnyild.parquet",
    "size": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_size.parquet",
    "value_btop": ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_btop.parquet",
}


def metric(summary, section, window, key, default=None):
    try:
        return summary["analysis"][section]["windows"][str(window)][key]
    except Exception:
        return default


def build_factor_table(feature_pack):
    rows = []
    for code, summary in feature_pack["factor_summaries"].items():
        ic20 = metric(summary, "ic_series", 20, "mean")
        ic60 = metric(summary, "ic_series", 60, "mean")
        ic120 = metric(summary, "ic_series", 120, "mean")
        ir20 = metric(summary, "ic_series", 20, "ir")
        ir60 = metric(summary, "ic_series", 60, "ir")
        ir120 = metric(summary, "ic_series", 120, "ir")
        latest_ic = summary.get("analysis", {}).get("ic_series", {}).get("latest")
        dd20 = metric(summary, "drawdown", 20, "group_top_relative_drawdown")
        dd60 = metric(summary, "drawdown", 60, "group_top_relative_drawdown")
        dd120 = metric(summary, "drawdown", 120, "group_top_relative_drawdown")
        growth_exposure = (summary.get("style_exposure") or {}).get("growth")
        ey_exposure = (summary.get("style_exposure") or {}).get("earnings_yield")
        size_exposure = (summary.get("style_exposure") or {}).get("size")
        btop_exposure = (summary.get("style_exposure") or {}).get("value_btop")
        cov20 = summary.get("windows", {}).get("20", {}).get("coverage")
        cov60 = summary.get("windows", {}).get("60", {}).get("coverage")
        non_null = summary.get("latest_non_null")
        rows.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": summary.get("category"),
                "status": summary.get("status"),
                "last_observed_date": summary.get("last_observed_date"),
                "coverage_20": cov20,
                "coverage_60": cov60,
                "latest_non_null": non_null,
                "growth_exposure": growth_exposure,
                "earnings_yield_exposure": ey_exposure,
                "size_exposure": size_exposure,
                "value_btop_exposure": btop_exposure,
                "ic20": ic20,
                "ic60": ic60,
                "ic120": ic120,
                "ir20": ir20,
                "ir60": ir60,
                "ir120": ir120,
                "latest_ic": latest_ic,
                "dd20": dd20,
                "dd60": dd60,
                "dd120": dd120,
                "score_path": summary.get("score_path"),
                "source_path": summary.get("source_path"),
            }
        )
    df = pd.DataFrame(rows)
    for col in ["ic20", "ic60", "ic120", "growth_exposure", "coverage_20", "dd20", "dd60", "dd120"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    # Value-judgment screen only: favor recent positive IC, non-trivial 60/120d support,
    # broad coverage, and either explicit growth category or positive CNE5 growth loading.
    df["growth_logic_flag"] = (df["category"].eq("growth")) | (df["growth_exposure"].fillna(0) > 0.10)
    df["recent_quality_score"] = (
        df["ic20"].fillna(-1) * 0.45
        + df["ic60"].fillna(-1) * 0.35
        + df["ic120"].fillna(-1) * 0.20
        + df["growth_exposure"].fillna(0) * 0.04
    )
    df.loc[df["coverage_20"].fillna(0) < 0.90, "recent_quality_score"] -= 0.10
    df.loc[~df["growth_logic_flag"], "recent_quality_score"] -= 0.05
    return df


def latest_score_quantiles(root, row):
    path = root / row["score_path"]
    score = pd.read_parquet(path)
    if not isinstance(score.index, pd.DatetimeIndex):
        score.index = pd.to_datetime(score.index)
    score = score.loc[score.index <= ASOF]
    if score.empty:
        return {"latest_score_date": None}
    latest = score.iloc[-1].dropna()
    return {
        "latest_score_date": str(score.index[-1].date()),
        "score_non_null": int(latest.shape[0]),
        "score_q10": float(latest.quantile(0.10)),
        "score_median": float(latest.quantile(0.50)),
        "score_q90": float(latest.quantile(0.90)),
    }


def normalize_symbol(symbol):
    text = str(symbol)
    if text.endswith(".SZ"):
        return text[:-3] + ".XSHE"
    if text.endswith(".SH"):
        return text[:-3] + ".XSHG"
    if text.endswith(".BJ"):
        return text[:-3] + ".BJSE"
    return text


def latest_row_asof(df):
    if isinstance(df.index, pd.MultiIndex):
        frame = df.reset_index()
        date_col = "ann_date" if "ann_date" in frame.columns else frame.columns[0]
        frame[date_col] = pd.to_datetime(frame[date_col])
        frame = frame[frame[date_col] <= ASOF]
        if frame.empty:
            return None, pd.Series(dtype=float)
        row = frame.sort_values(date_col).iloc[-1]
        date = pd.Timestamp(row[date_col])
        return date, row.drop(labels=[c for c in ["ann_date", "biz_date"] if c in row.index])
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    sub = df.loc[df.index <= ASOF]
    if sub.empty:
        return None, pd.Series(dtype=float)
    return pd.Timestamp(sub.index[-1]), sub.iloc[-1]


def current_universe_and_styles(root):
    uni = pd.read_parquet(root / ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet")
    uni_date, uni_row = latest_row_asof(uni)
    universe = [normalize_symbol(c) for c, v in uni_row.items() if pd.notna(v) and float(v) > 0.5]
    style_rows = {}
    style_dates = {}
    for name, rel_path in STYLE_MATRICES.items():
        df = pd.read_parquet(root / rel_path)
        date, row = latest_row_asof(df)
        row.index = [normalize_symbol(c) for c in row.index]
        style_dates[name] = str(date.date()) if date is not None else None
        style_rows[name] = pd.to_numeric(row.reindex(universe), errors="coerce")
    style_df = pd.DataFrame(style_rows)
    return universe, str(uni_date.date()) if uni_date is not None else None, style_dates, style_df


def current_factor_style_corr(root, df, codes, style_df):
    out = {}
    for code in codes:
        rows = df[df["factor"].eq(code)]
        if rows.empty:
            continue
        path = root / rows.iloc[0]["score_path"]
        score = pd.read_parquet(path)
        date, row = latest_row_asof(score)
        row.index = [normalize_symbol(c) for c in row.index]
        score_s = pd.to_numeric(row.reindex(style_df.index), errors="coerce")
        merged = pd.concat([score_s.rename("score"), style_df], axis=1).dropna(subset=["score"])
        corrs = {}
        for col in style_df.columns:
            pair = merged[["score", col]].dropna()
            corrs[col] = float(pair["score"].corr(pair[col])) if len(pair) >= 50 else None
        out[code] = {
            "latest_score_date": str(date.date()) if date is not None else None,
            "universe_score_non_null": int(score_s.notna().sum()),
            "score_style_corr": corrs,
            "score_deciles": {
                "q10": float(score_s.dropna().quantile(0.1)) if score_s.notna().any() else None,
                "median": float(score_s.dropna().quantile(0.5)) if score_s.notna().any() else None,
                "q90": float(score_s.dropna().quantile(0.9)) if score_s.notna().any() else None,
            },
        }
    return out


def main():
    feature_pack = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    df = build_factor_table(feature_pack)
    growth_df = df[df["category"].eq("growth")].copy()
    exposure_df = df[df["growth_exposure"].fillna(0) > 0.10].copy()

    top_growth_category = growth_df.sort_values("recent_quality_score", ascending=False).head(20)
    top_growth_exposure = exposure_df.sort_values(["growth_exposure", "ic20"], ascending=False).head(20)
    rejected_watch = df[
        (df["category"].isin(["growth", "sentiment", "momentum"]))
        & ((df["coverage_20"].fillna(1) < 0.50) | (df["ic20"].fillna(0) < -0.02))
    ].sort_values(["coverage_20", "ic20"]).head(20)

    # Inspect candidate score distributions only for current/asof score values.
    candidate_probe = ["EPS_ACCELERATION", "EPS_ACCELERATION2", "EPS_ACCELERATION3", "EPS_TTM_ACCELERATION", "NP_TTM_YOY", "NP_Q_YOY", "OPER_PROFIT_YOY", "ROE_TTM", "AOG", "CON_FORECAST_NP_3MCHG"]
    score_probe = {}
    for code in candidate_probe:
        rows = df[df["factor"].eq(code)]
        if not rows.empty:
            try:
                score_probe[code] = latest_score_quantiles(ROOT, rows.iloc[0])
            except Exception as exc:
                score_probe[code] = {"error": str(exc)}

    universe, universe_date, style_dates, style_df = current_universe_and_styles(ROOT)
    candidate_corr = current_factor_style_corr(
        ROOT,
        df,
        [
            "NP_TTM_YOY",
            "OP_Q_YOY_STB_2Y",
            "RECON_QUART_NP_YOY",
            "RECON_DELTA_ROE",
            "NP_Q_YOY_STB_2Y",
            "NP_TTM_YOY_STB_2Y",
            "EPS_ACCELERATION2",
            "REVERSE_2M_NONOPENLIMIT",
            "ROE_TTM",
            "AOG",
            "CON_FORECAST_NP_3MCHG",
        ],
        style_df,
    )

    out = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "market_state": feature_pack["market_state"],
        "growth_style_state": feature_pack["style_state"]["styles"]["growth"],
        "factor_pool": feature_pack["factor_pool"],
        "resource_counts": pd.Series([r["source_type"] for r in manifest["resources"]]).value_counts().to_dict(),
        "top_growth_category": top_growth_category.to_dict(orient="records"),
        "top_positive_cne5_growth_exposure": top_growth_exposure.to_dict(orient="records"),
        "rejected_watch": rejected_watch.to_dict(orient="records"),
        "candidate_score_probe": score_probe,
        "current_universe_style_probe": {
            "universe_date": universe_date,
            "universe_count": len(universe),
            "style_dates": style_dates,
            "style_summary": style_df.describe(percentiles=[0.1, 0.5, 0.9]).to_dict(),
            "candidate_factor_style_corr": candidate_corr,
        },
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(OUT)


if __name__ == "__main__":
    main()

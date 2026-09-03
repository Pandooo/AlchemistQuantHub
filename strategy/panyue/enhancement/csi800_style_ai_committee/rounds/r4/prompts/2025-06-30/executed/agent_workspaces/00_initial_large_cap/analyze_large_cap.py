from __future__ import annotations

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

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[12]
WORKSPACE = Path(__file__).resolve().parent
ASOF = pd.Timestamp("2025-06-27")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-06-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-06-30.json"
SIZE_MATRIX = ROOT / ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_size.parquet"
UNIVERSE_MATRIX = ROOT / ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet"


def _normalize_index(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if isinstance(out.index, pd.MultiIndex):
        names = [name or f"level_{idx}" for idx, name in enumerate(out.index.names)]
        frame = out.reset_index()
        ann = names[0]
        biz = names[1] if len(names) > 1 else names[0]
        frame[ann] = pd.to_datetime(frame[ann])
        frame[biz] = pd.to_datetime(frame[biz])
        frame = frame[frame[ann] <= ASOF]
        value_cols = [c for c in frame.columns if c not in names]
        out = frame.groupby(biz, sort=True)[value_cols].last()
        out.index = pd.to_datetime(out.index)
        return out.loc[out.index <= ASOF].sort_index()
    out.index = pd.to_datetime(out.index)
    return out.loc[out.index <= ASOF].sort_index()


def _normalize_symbol(symbol: object) -> object:
    if not isinstance(symbol, str):
        return symbol
    if symbol.endswith(".XSHE"):
        return symbol[:-5] + ".SZ"
    if symbol.endswith(".XSHG"):
        return symbol[:-5] + ".SH"
    if symbol.endswith(".BJSE"):
        return symbol[:-5] + ".BJ"
    return symbol


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.columns = [_normalize_symbol(c) for c in out.columns]
    if out.columns.duplicated().any():
        out = out.T.groupby(level=0).last().T
    return out


def _to_wide_score(path: Path) -> pd.DataFrame:
    df = pd.read_parquet(path)
    if isinstance(df.index, pd.MultiIndex):
        frame = df.reset_index()
        lower = {str(c).lower(): c for c in frame.columns}
        date_col = lower.get("date") or lower.get("trade_date") or lower.get("datetime") or frame.columns[0]
        symbol_col = lower.get("symbol") or lower.get("order_book_id") or lower.get("secu_code") or frame.columns[1]
        value_candidates = [c for c in frame.columns if c not in {date_col, symbol_col}]
        value_col = "score" if "score" in value_candidates else value_candidates[-1]
        wide = frame.pivot(index=date_col, columns=symbol_col, values=value_col)
        wide.index = pd.to_datetime(wide.index)
        return _normalize_columns(wide.loc[wide.index <= ASOF].sort_index())
    if "date" in df.columns and ("symbol" in df.columns or "order_book_id" in df.columns):
        symbol_col = "symbol" if "symbol" in df.columns else "order_book_id"
        value_col = "score" if "score" in df.columns else [c for c in df.columns if c not in {"date", symbol_col}][-1]
        wide = df.pivot(index="date", columns=symbol_col, values=value_col)
        wide.index = pd.to_datetime(wide.index)
        return _normalize_columns(wide.loc[wide.index <= ASOF].sort_index())
    return _normalize_columns(_normalize_index(df))


def _window_stats(values: list[float]) -> dict[str, float | int | None]:
    arr = np.asarray([v for v in values if np.isfinite(v)], dtype=float)
    if arr.size == 0:
        return {"rows": 0, "mean": None, "std": None, "last": None, "positive_share": None}
    return {
        "rows": int(arr.size),
        "mean": float(arr.mean()),
        "std": float(arr.std(ddof=0)),
        "last": float(arr[-1]),
        "positive_share": float((arr > 0).mean()),
    }


def _corr_for_date(score_row: pd.Series, size_row: pd.Series, member_row: pd.Series) -> float:
    member = member_row.reindex(size_row.index).fillna(0).astype(float) > 0
    score = score_row.reindex(size_row.index)
    size = size_row
    mask = member & score.notna() & size.notna()
    if int(mask.sum()) < 50:
        return float("nan")
    return float(score[mask].corr(size[mask], method="spearman"))


def _latest_top_bucket(score_row: pd.Series, size_row: pd.Series, member_row: pd.Series) -> dict[str, float | int | None]:
    member = member_row.reindex(size_row.index).fillna(0).astype(float) > 0
    score = score_row.reindex(size_row.index)
    mask = member & score.notna() & size_row.notna()
    if int(mask.sum()) < 50:
        return {"count": int(mask.sum()), "top_size_mean": None, "bottom_size_mean": None, "universe_size_mean": None, "top_minus_universe": None, "top_minus_bottom": None}
    score = score[mask]
    size = size_row[mask]
    q80 = score.quantile(0.8)
    q20 = score.quantile(0.2)
    top = size[score >= q80]
    bottom = size[score <= q20]
    return {
        "count": int(mask.sum()),
        "top_size_mean": float(top.mean()),
        "bottom_size_mean": float(bottom.mean()),
        "universe_size_mean": float(size.mean()),
        "top_minus_universe": float(top.mean() - size.mean()),
        "top_minus_bottom": float(top.mean() - bottom.mean()),
    }


def main() -> None:
    fp = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    factor_summaries = fp["factor_summaries"]
    size = _normalize_index(pd.read_parquet(SIZE_MATRIX))
    universe = _normalize_index(pd.read_parquet(UNIVERSE_MATRIX))
    common_dates = size.index.intersection(universe.index)
    common_dates = common_dates[common_dates <= ASOF]
    latest_date = common_dates.max()
    dates_120 = common_dates[-120:]

    factor_paths = {
        item["name"]: ROOT / item["path"]
        for item in manifest["resources"]
        if item.get("source_type") == "factor_cache" and item.get("path")
    }

    rows = []
    missing_scores = []
    for code, summary in factor_summaries.items():
        score_path = factor_paths.get(code)
        if not score_path or not score_path.exists():
            missing_scores.append(code)
            continue
        try:
            score = _to_wide_score(score_path)
        except Exception as exc:  # noqa: BLE001
            rows.append({"factor": code, "read_error": str(exc)})
            continue
        usable_dates = dates_120.intersection(score.index)
        corr_values = []
        for dt in usable_dates:
            corr_values.append(_corr_for_date(score.loc[dt], size.loc[dt], universe.loc[dt]))
        latest_score_dates = score.index[score.index <= latest_date]
        latest_score_date = latest_score_dates.max() if len(latest_score_dates) else None
        latest_bucket = (
            _latest_top_bucket(score.loc[latest_score_date], size.loc[latest_date], universe.loc[latest_date])
            if latest_score_date is not None
            else {}
        )
        analysis = summary.get("analysis", {})
        ic = analysis.get("ic_series", {}).get("windows", {})
        dd = analysis.get("drawdown", {}).get("windows", {})
        rows.append(
            {
                "factor": code,
                "category": summary.get("category"),
                "status": summary.get("status"),
                "last_observed_date": summary.get("last_observed_date"),
                "latest_non_null": summary.get("latest_non_null"),
                "latest_score_date_for_size_check": str(latest_score_date.date()) if latest_score_date is not None else None,
                "coverage_20": summary.get("windows", {}).get("20", {}).get("coverage"),
                "coverage_60": summary.get("windows", {}).get("60", {}).get("coverage"),
                "coverage_120": summary.get("windows", {}).get("120", {}).get("coverage"),
                "feature_pack_size_exposure": summary.get("style_exposure", {}).get("size"),
                "feature_pack_beta_exposure": summary.get("style_exposure", {}).get("beta"),
                "feature_pack_growth_exposure": summary.get("style_exposure", {}).get("growth"),
                "feature_pack_value_btop_exposure": summary.get("style_exposure", {}).get("value_btop"),
                "feature_pack_earnings_yield_exposure": summary.get("style_exposure", {}).get("earnings_yield"),
                "ic20_mean": ic.get("20", {}).get("mean"),
                "ic20_ir": ic.get("20", {}).get("ir"),
                "ic60_mean": ic.get("60", {}).get("mean"),
                "ic60_ir": ic.get("60", {}).get("ir"),
                "ic120_mean": ic.get("120", {}).get("mean"),
                "ic120_ir": ic.get("120", {}).get("ir"),
                "ic_latest": analysis.get("ic_series", {}).get("latest"),
                "dd20_top_relative": dd.get("20", {}).get("group_top_relative_drawdown"),
                "dd60_top_relative": dd.get("60", {}).get("group_top_relative_drawdown"),
                "dd120_top_relative": dd.get("120", {}).get("group_top_relative_drawdown"),
                "size_corr_20": _window_stats(corr_values[-20:]),
                "size_corr_60": _window_stats(corr_values[-60:]),
                "size_corr_120": _window_stats(corr_values[-120:]),
                "latest_top_bucket": latest_bucket,
            }
        )

    df = pd.json_normalize(rows)
    df.to_csv(WORKSPACE / "large_cap_factor_size_exposure.csv", index=False)

    good = df[
        (df["status"] == "ok")
        & (df["latest_non_null"].fillna(0) >= 760)
        & (df["coverage_20"].fillna(0) >= 0.95)
        & (df["size_corr_60.mean"].fillna(-1) > 0.12)
        & (df["size_corr_60.positive_share"].fillna(0) >= 0.75)
    ].copy()
    good["score_for_large_cap"] = (
        good["size_corr_60.mean"].fillna(0) * 2.0
        + good["latest_top_bucket.top_minus_universe"].fillna(0)
        + good["ic20_mean"].fillna(0)
        + good["ic60_mean"].fillna(0) * 0.5
        - good["dd20_top_relative"].fillna(0).abs() * 0.15
    )
    ranking_cols = [
        "factor",
        "category",
        "score_for_large_cap",
        "size_corr_20.mean",
        "size_corr_60.mean",
        "size_corr_120.mean",
        "size_corr_60.positive_share",
        "latest_top_bucket.top_minus_universe",
        "latest_top_bucket.top_minus_bottom",
        "ic20_mean",
        "ic60_mean",
        "ic120_mean",
        "ic20_ir",
        "ic60_ir",
        "dd20_top_relative",
        "feature_pack_size_exposure",
        "feature_pack_beta_exposure",
        "feature_pack_growth_exposure",
        "feature_pack_value_btop_exposure",
        "feature_pack_earnings_yield_exposure",
    ]
    top_large = good.sort_values("score_for_large_cap", ascending=False)[ranking_cols].head(30)
    top_large.to_csv(WORKSPACE / "large_cap_candidate_ranking.csv", index=False)

    negative_size = df[
        (df["status"] == "ok")
        & (df["latest_non_null"].fillna(0) >= 760)
        & (df["size_corr_60.mean"].fillna(0) < -0.12)
    ].copy()
    negative_cols = [c for c in ranking_cols if c in negative_size.columns]
    negative_size = negative_size.sort_values("size_corr_60.mean")[negative_cols].head(30)
    negative_size.to_csv(WORKSPACE / "anti_large_cap_ranking.csv", index=False)

    market = fp["market_state"]
    style = fp["style_state"]["styles"]["large_cap"]["inputs"]["size"]
    summary_out = {
        "asof_date": fp["asof_date"],
        "latest_matrix_date": str(latest_date.date()),
        "n_factors_processed": int(len(df)),
        "missing_score_files": missing_scores,
        "large_cap_style_state": style,
        "market_state": {
            "returns": market["returns"],
            "turnover": market["turnover"],
            "fed_model": market["fed_model"],
            "index_indicators": market["index_indicators"],
            "industry": market["industry"],
        },
        "top_large_cap_candidates": top_large.to_dict(orient="records"),
        "top_anti_large_cap": negative_size.to_dict(orient="records"),
    }
    (WORKSPACE / "large_cap_analysis_summary.json").write_text(
        json.dumps(summary_out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

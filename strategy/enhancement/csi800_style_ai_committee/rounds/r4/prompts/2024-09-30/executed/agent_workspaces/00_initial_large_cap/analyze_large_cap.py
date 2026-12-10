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
import math
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.data.adapter import MatrixAdapter


ROOT = Path(__file__).resolve().parents[12]
ASOF = pd.Timestamp("2024-09-27")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-09-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-09-30.json"
OUT = Path(__file__).with_name("large_cap_analysis.json")

M_UNIVERSE = "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member"
M_SIZE = "mkt_cn_eq_stock_barra_cne5_1d_size"
M_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
M_TURNOVER = "ricequant_cn_eq_stock_turnover_1d_month"
M_INDUSTRY = "gild_cn_eq_stock_industry_zx1_firstindustrycode"


def fnum(x):
    if x is None:
        return None
    try:
        y = float(x)
    except Exception:
        return None
    if math.isfinite(y):
        return y
    return None


def max_drawdown(nav: pd.Series) -> float | None:
    nav = nav.dropna()
    if nav.empty:
        return None
    dd = nav / nav.cummax() - 1.0
    return fnum(dd.min())


def annual_vol(r: pd.Series) -> float | None:
    r = r.dropna()
    if len(r) < 2:
        return None
    return fnum(r.std(ddof=1) * np.sqrt(252))


def total_return(r: pd.Series) -> float | None:
    r = r.dropna()
    if r.empty:
        return None
    return fnum((1.0 + r).prod() - 1.0)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def last_existing_row(df: pd.DataFrame, date: pd.Timestamp) -> pd.Series:
    sliced = df.loc[df.index <= date]
    if sliced.empty:
        return pd.Series(dtype=float)
    return sliced.iloc[-1]


def style_spread_stats(close: pd.DataFrame, size: pd.DataFrame, universe: pd.DataFrame) -> dict:
    returns = close.pct_change(fill_method=None)
    common_dates = returns.index.intersection(size.index).intersection(universe.index)
    returns = returns.loc[common_dates]
    size_lag = size.loc[common_dates].shift(1)
    universe_lag = universe.loc[common_dates].shift(1)
    rows = []
    for dt in common_dates:
        r = returns.loc[dt]
        sz = size_lag.loc[dt]
        mem = universe_lag.loc[dt] > 0.5
        cols = r.index.intersection(sz.index).intersection(mem.index)
        valid = mem.reindex(cols).fillna(False) & r.reindex(cols).notna() & sz.reindex(cols).notna()
        if int(valid.sum()) < 200:
            continue
        rv = r.reindex(cols)[valid]
        sv = sz.reindex(cols)[valid]
        hi = sv.quantile(0.8)
        lo = sv.quantile(0.2)
        large = rv[sv >= hi]
        small = rv[sv <= lo]
        if len(large) < 20 or len(small) < 20:
            continue
        rows.append(
            {
                "date": dt,
                "large": large.mean(),
                "small": small.mean(),
                "spread_large_minus_small": large.mean() - small.mean(),
                "n_large": int(len(large)),
                "n_small": int(len(small)),
            }
        )
    df = pd.DataFrame(rows).set_index("date").sort_index()
    result = {}
    for w in (20, 60, 120, 252):
        sub = df.tail(w)
        spread_nav = (1.0 + sub["spread_large_minus_small"]).cumprod()
        result[str(w)] = {
            "rows": int(len(sub)),
            "large_return": total_return(sub["large"]),
            "small_return": total_return(sub["small"]),
            "large_minus_small_return": total_return(sub["spread_large_minus_small"]),
            "large_minus_small_ann_vol": annual_vol(sub["spread_large_minus_small"]),
            "large_minus_small_max_drawdown": max_drawdown(spread_nav),
            "spread_positive_day_share": fnum((sub["spread_large_minus_small"] > 0).mean()) if len(sub) else None,
        }
    return result


def latest_group_profile(size: pd.DataFrame, turnover: pd.DataFrame, universe: pd.DataFrame, industry: pd.Series) -> dict:
    sz = last_existing_row(size, ASOF)
    tv = last_existing_row(turnover, ASOF)
    mem = last_existing_row(universe, ASOF) > 0.5
    cols = sz.index.intersection(mem.index)
    valid = mem.reindex(cols).fillna(False) & sz.reindex(cols).notna()
    sv = sz.reindex(cols)[valid]
    hi = sv.quantile(0.8)
    lo = sv.quantile(0.2)
    large_names = sv[sv >= hi].index
    small_names = sv[sv <= lo].index
    large_tv = tv.reindex(large_names).dropna()
    small_tv = tv.reindex(small_names).dropna()
    ind_large = industry.reindex(large_names).dropna().astype(str)
    ind_small = industry.reindex(small_names).dropna().astype(str)
    return {
        "asof_member_count": int(valid.sum()),
        "large_group_count": int(len(large_names)),
        "small_group_count": int(len(small_names)),
        "size_threshold_top20": fnum(hi),
        "size_threshold_bottom20": fnum(lo),
        "large_size_mean": fnum(sv.reindex(large_names).mean()),
        "small_size_mean": fnum(sv.reindex(small_names).mean()),
        "large_turnover_median": fnum(large_tv.median()),
        "small_turnover_median": fnum(small_tv.median()),
        "large_turnover_mean": fnum(large_tv.mean()),
        "small_turnover_mean": fnum(small_tv.mean()),
        "large_top_industries": [
            {"industry": k, "count": int(v), "weight_equal": fnum(v / max(len(large_names), 1))}
            for k, v in ind_large.value_counts().head(8).items()
        ],
        "small_top_industries": [
            {"industry": k, "count": int(v), "weight_equal": fnum(v / max(len(small_names), 1))}
            for k, v in ind_small.value_counts().head(8).items()
        ],
    }


def factor_rows(feature_pack: dict) -> pd.DataFrame:
    rows = []
    for code, info in feature_pack["factor_summaries"].items():
        analysis = info.get("analysis", {})
        ic = analysis.get("ic_series", {})
        icw = ic.get("windows", {})
        ddw = analysis.get("drawdown", {}).get("windows", {})
        exposure = info.get("style_exposure", {})
        rows.append(
            {
                "factor": code,
                "display_name": info.get("display_name"),
                "category": info.get("category"),
                "score_path": info.get("score_path"),
                "status": info.get("status"),
                "coverage_latest": fnum(info.get("latest_non_null", 0) / max(info.get("n_symbols", 1), 1)),
                "size_exposure_feature_pack": fnum(exposure.get("size")),
                "beta_exposure": fnum(exposure.get("beta")),
                "growth_exposure": fnum(exposure.get("growth")),
                "value_btop_exposure": fnum(exposure.get("value_btop")),
                "earnings_yield_exposure": fnum(exposure.get("earnings_yield")),
                "ic_latest": fnum(ic.get("latest")),
                "ic20_mean": fnum(icw.get("20", {}).get("mean")),
                "ic60_mean": fnum(icw.get("60", {}).get("mean")),
                "ic120_mean": fnum(icw.get("120", {}).get("mean")),
                "ic20_ir": fnum(icw.get("20", {}).get("ir")),
                "ic60_ir": fnum(icw.get("60", {}).get("ir")),
                "ic120_ir": fnum(icw.get("120", {}).get("ir")),
                "top_dd20": fnum(ddw.get("20", {}).get("group_top_relative_drawdown")),
                "top_dd60": fnum(ddw.get("60", {}).get("group_top_relative_drawdown")),
                "top_dd120": fnum(ddw.get("120", {}).get("group_top_relative_drawdown")),
                "long_short_dd20": fnum(ddw.get("20", {}).get("long_short_drawdown")),
            }
        )
    return pd.DataFrame(rows)


def rolling_factor_size_exposure(rows: pd.DataFrame, size: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    dates = size.loc[size.index <= ASOF].tail(130).index
    size_sub = size.reindex(dates)
    universe_sub = universe.reindex(dates) > 0.5
    records = []
    for _, row in rows.iterrows():
        path = ROOT / row["score_path"]
        rec = {"factor": row["factor"], "rolling_status": "ok"}
        try:
            score = pd.read_parquet(path)
            if not isinstance(score.index, pd.DatetimeIndex):
                score.index = pd.to_datetime(score.index)
            score = score.sort_index().reindex(dates)
            cors = []
            for dt in dates:
                s = score.loc[dt]
                z = size_sub.loc[dt]
                m = universe_sub.loc[dt]
                cols = s.index.intersection(z.index).intersection(m.index)
                valid = m.reindex(cols).fillna(False) & s.reindex(cols).notna() & z.reindex(cols).notna()
                if int(valid.sum()) < 200:
                    cors.append(np.nan)
                    continue
                cors.append(s.reindex(cols)[valid].rank().corr(z.reindex(cols)[valid].rank()))
            ser = pd.Series(cors, index=dates).dropna()
            for w in (20, 60, 120):
                sub = ser.tail(w)
                rec[f"size_corr{w}_mean"] = fnum(sub.mean())
                rec[f"size_corr{w}_std"] = fnum(sub.std(ddof=1))
                rec[f"size_corr{w}_positive_share"] = fnum((sub > 0).mean()) if len(sub) else None
            rec["size_corr_latest"] = fnum(ser.iloc[-1]) if len(ser) else None
            rec["size_corr_obs"] = int(len(ser))
        except Exception as exc:
            rec["rolling_status"] = f"{type(exc).__name__}: {exc}"
        records.append(rec)
    return pd.DataFrame(records)


def top_tables(factors: pd.DataFrame) -> dict:
    factors = factors.copy()
    factors["large_quality_score"] = (
        factors["size_corr60_mean"].fillna(factors["size_exposure_feature_pack"]).fillna(0) * 0.45
        + factors["size_corr60_positive_share"].fillna(0.5) * 0.20
        + factors["coverage_latest"].fillna(0) * 0.10
        + factors["ic60_mean"].fillna(0) * 0.15
        + factors["ic120_mean"].fillna(0) * 0.10
    )
    cols = [
        "factor",
        "display_name",
        "category",
        "coverage_latest",
        "size_exposure_feature_pack",
        "size_corr_latest",
        "size_corr20_mean",
        "size_corr60_mean",
        "size_corr120_mean",
        "size_corr60_positive_share",
        "ic20_mean",
        "ic60_mean",
        "ic120_mean",
        "ic_latest",
        "top_dd60",
        "large_quality_score",
    ]
    large = factors.sort_values(["large_quality_score", "size_corr60_mean"], ascending=False)[cols].head(30)
    anti_large = factors.sort_values(["size_corr60_mean", "size_exposure_feature_pack"], ascending=True)[cols].head(20)
    positive_size_poor_ic = factors[
        (factors["size_corr60_mean"] > 0.15) & ((factors["ic20_mean"] < -0.1) | (factors["top_dd60"] < -0.25))
    ].sort_values(["ic20_mean", "top_dd60"])[cols].head(25)
    return {
        "top_large_cap_factor_screen": large.to_dict(orient="records"),
        "anti_large_cap_factor_screen": anti_large.to_dict(orient="records"),
        "positive_size_but_poor_recent_efficacy": positive_size_poor_ic.to_dict(orient="records"),
    }


def main() -> None:
    fp = read_json(FEATURE_PACK)
    manifest = read_json(RESOURCE_MANIFEST)

    adapter = MatrixAdapter(code_style="ricequant", auto_update=False)
    start = "2023-08-01"
    close = adapter.get_matrix(M_CLOSE, start=start, end=str(ASOF.date()), warn_stale=False)
    size = adapter.get_matrix(M_SIZE, start=start, end=str(ASOF.date()), warn_stale=False)
    universe = adapter.get_matrix(M_UNIVERSE, start=start, end=str(ASOF.date()), warn_stale=False)
    turnover = adapter.get_matrix(M_TURNOVER, start=start, end=str(ASOF.date()), warn_stale=False)
    industry = adapter.state_at(M_INDUSTRY, ASOF)

    common_cols = close.columns.intersection(size.columns).intersection(universe.columns)
    close = close.reindex(columns=common_cols)
    size = size.reindex(columns=common_cols)
    universe = universe.reindex(columns=common_cols)
    turnover = turnover.reindex(columns=common_cols)

    rows = factor_rows(fp)
    rolling = rolling_factor_size_exposure(rows, size, universe)
    factors = rows.merge(rolling, on="factor", how="left")

    style_state = fp["style_state"]["styles"]["large_cap"]["inputs"]["size"]
    market = fp["market_state"]
    output = {
        "asof_date": str(ASOF.date()),
        "feature_pack_hash": fp.get("feature_pack_hash"),
        "resource_manifest_hash": manifest.get("resource_manifest_hash"),
        "resource_counts": {
            "resources": len(manifest.get("resources", [])),
            "factor_summaries": len(fp.get("factor_summaries", {})),
        },
        "large_cap_style_state_from_feature_pack": style_state,
        "market_state_selected": {
            "fed_model": market.get("fed_model"),
            "benchmark_returns": market.get("returns", {}).get("benchmark"),
            "turnover": market.get("turnover"),
            "industry": market.get("industry"),
            "index_indicators": market.get("index_indicators"),
        },
        "computed_size_spread_returns": style_spread_stats(close, size, universe),
        "latest_size_group_profile": latest_group_profile(size, turnover, universe, industry),
        "factor_screens": top_tables(factors),
        "data_gaps": [
            "CNE5 raw resource exposes rsk style exposure only; official CNE5 style factor return series/dret are unavailable after 2001 in local raw, so large-vs-small return spread is reconstructed from stock returns and lagged size exposure rather than read from official Barra factor return.",
            "Initial feature pack intentionally excludes full cross-factor correlation; candidate overlap must be deferred to post_selection_diagnostics.",
            "Benchmark weights are excluded by research_input_contract; any index-weight mimicry is judged only from CNE5 size exposure and industry/turnover profile.",
        ],
        "read_paths": [
            str(FEATURE_PACK.relative_to(ROOT)),
            str(RESOURCE_MANIFEST.relative_to(ROOT)),
            ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_size.md",
            ".data/matrix/ricequant_cn_eq_stock_quote_1d_close.md",
            ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.md",
            ".data/matrix/ricequant_cn_eq_stock_turnover_1d_month.md",
            ".data/matrix/gild_cn_eq_stock_industry_zx1_firstindustrycode.md",
            ".data/cache/README.md",
            "186 factor score.parquet paths listed in resource manifest and feature_pack factor_summaries; filtered to <= 2024-09-27",
        ],
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()

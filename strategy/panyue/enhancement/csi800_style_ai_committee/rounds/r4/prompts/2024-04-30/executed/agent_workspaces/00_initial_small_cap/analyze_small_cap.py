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


ROOT = Path(__file__).resolve().parents[12]
ASOF = pd.Timestamp("2024-04-29")
WINDOWS = [20, 60, 120, 252]

FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-04-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-04-30.json"
OUT = Path(__file__).with_name("small_cap_analysis_summary.json")
CSV = Path(__file__).with_name("factor_small_cap_screen.csv")


def to_date_index(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex):
        idx = pd.to_datetime(df.index.get_level_values("biz_date"))
        out = df.copy()
        out.index = idx
        return out
    out = df.copy()
    out.index = pd.to_datetime(out.index)
    return out


def safe_float(x):
    if x is None:
        return None
    try:
        if pd.isna(x) or not math.isfinite(float(x)):
            return None
        return float(x)
    except Exception:
        return None


def max_drawdown(ret: pd.Series) -> float | None:
    ret = ret.dropna()
    if ret.empty:
        return None
    nav = (1.0 + ret).cumprod()
    dd = nav / nav.cummax() - 1.0
    return safe_float(dd.min())


def cumulative_return(ret: pd.Series) -> float | None:
    ret = ret.dropna()
    if ret.empty:
        return None
    return safe_float((1.0 + ret).prod() - 1.0)


def ann_vol(ret: pd.Series) -> float | None:
    ret = ret.dropna()
    if len(ret) < 2:
        return None
    return safe_float(ret.std() * np.sqrt(252))


def load_inputs():
    feature = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    size = to_date_index(pd.read_parquet(ROOT / ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_size.parquet"))
    member = to_date_index(pd.read_parquet(ROOT / ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet"))
    close = to_date_index(pd.read_parquet(ROOT / ".data/matrix/ricequant_cn_eq_stock_quote_1d_close.parquet"))
    turnover = to_date_index(pd.read_parquet(ROOT / ".data/matrix/ricequant_cn_eq_stock_turnover_1d_month.parquet"))
    return feature, manifest, size, member, close, turnover


def small_large_history(size, member, close, turnover):
    start = ASOF - pd.Timedelta(days=460)
    common_cols = sorted(set(size.columns) & set(member.columns) & set(close.columns) & set(turnover.columns))
    size = size.loc[(size.index <= ASOF) & (size.index >= start), common_cols]
    member = member.loc[(member.index <= ASOF) & (member.index >= start), common_cols]
    close = close.loc[(close.index <= ASOF) & (close.index >= start), common_cols]
    turnover = turnover.loc[(turnover.index <= ASOF) & (turnover.index >= start), common_cols]
    common_dates = size.index.intersection(member.index).intersection(close.index).intersection(turnover.index)
    size = size.loc[common_dates]
    member = member.loc[common_dates]
    close = close.loc[common_dates]
    turnover = turnover.loc[common_dates]

    returns = close.pct_change(fill_method=None)
    small_ret = []
    large_ret = []
    small_turnover = []
    large_turnover = []
    counts = []
    dates = []
    prev_size = size.shift(1)
    prev_member = member.shift(1)

    for dt in common_dates[1:]:
        active = prev_member.loc[dt].fillna(0) > 0
        sz = prev_size.loc[dt][active].dropna()
        rr = returns.loc[dt]
        if len(sz) < 200:
            continue
        q30 = sz.quantile(0.30)
        q70 = sz.quantile(0.70)
        small = sz.index[sz <= q30]
        large = sz.index[sz >= q70]
        sr = rr.reindex(small).replace([np.inf, -np.inf], np.nan).dropna()
        lr = rr.reindex(large).replace([np.inf, -np.inf], np.nan).dropna()
        if len(sr) < 30 or len(lr) < 30:
            continue
        dates.append(dt)
        small_ret.append(float(sr.mean()))
        large_ret.append(float(lr.mean()))
        small_turnover.append(float(turnover.loc[dt].reindex(small).median()))
        large_turnover.append(float(turnover.loc[dt].reindex(large).median()))
        counts.append({"date": dt.strftime("%Y-%m-%d"), "small_n": int(len(sr)), "large_n": int(len(lr))})

    daily = pd.DataFrame(
        {
            "small_ret": small_ret,
            "large_ret": large_ret,
            "small_minus_large": np.array(small_ret) - np.array(large_ret),
            "small_turnover_median": small_turnover,
            "large_turnover_median": large_turnover,
        },
        index=pd.DatetimeIndex(dates, name="date"),
    )

    result = {}
    for w in WINDOWS:
        sub = daily.tail(w)
        result[str(w)] = {
            "rows": int(len(sub)),
            "small_cum_return": cumulative_return(sub["small_ret"]),
            "large_cum_return": cumulative_return(sub["large_ret"]),
            "small_minus_large_cum": cumulative_return(sub["small_minus_large"]),
            "small_minus_large_mean_daily": safe_float(sub["small_minus_large"].mean()),
            "small_minus_large_ann_vol": ann_vol(sub["small_minus_large"]),
            "small_minus_large_max_drawdown": max_drawdown(sub["small_minus_large"]),
            "small_turnover_median_latest": safe_float(sub["small_turnover_median"].iloc[-1]) if len(sub) else None,
            "large_turnover_median_latest": safe_float(sub["large_turnover_median"].iloc[-1]) if len(sub) else None,
            "small_turnover_median_mean": safe_float(sub["small_turnover_median"].mean()),
            "large_turnover_median_mean": safe_float(sub["large_turnover_median"].mean()),
        }

    latest_size = size.loc[:ASOF].iloc[-1]
    latest_member = member.loc[:ASOF].iloc[-1].fillna(0) > 0
    active_size = latest_size[latest_member.reindex(latest_size.index).fillna(False)].dropna()
    result["latest_cross_section"] = {
        "date": str(size.loc[:ASOF].index[-1].date()),
        "member_count_with_size": int(active_size.shape[0]),
        "size_p10": safe_float(active_size.quantile(0.10)),
        "size_p30": safe_float(active_size.quantile(0.30)),
        "size_p50": safe_float(active_size.quantile(0.50)),
        "size_p70": safe_float(active_size.quantile(0.70)),
        "size_p90": safe_float(active_size.quantile(0.90)),
    }
    return result


def factor_screen(feature):
    rows = []
    for code, s in feature["factor_summaries"].items():
        analysis = s.get("analysis") or {}
        ic = (analysis.get("ic_series") or {}).get("windows") or {}
        dd = (analysis.get("drawdown") or {}).get("windows") or {}
        style = s.get("style_exposure") or {}
        ic20 = safe_float((ic.get("20") or {}).get("mean"))
        ic60 = safe_float((ic.get("60") or {}).get("mean"))
        ic120 = safe_float((ic.get("120") or {}).get("mean"))
        ir20 = safe_float((ic.get("20") or {}).get("ir"))
        ir60 = safe_float((ic.get("60") or {}).get("ir"))
        ir120 = safe_float((ic.get("120") or {}).get("ir"))
        latest_ic = safe_float((analysis.get("ic_series") or {}).get("latest"))
        size_exp = safe_float(style.get("size"))
        cov20 = safe_float((s.get("windows") or {}).get("20", {}).get("coverage"))
        dd20 = safe_float((dd.get("20") or {}).get("group_top_relative_drawdown"))
        dd60 = safe_float((dd.get("60") or {}).get("group_top_relative_drawdown"))
        lsdd20 = safe_float((dd.get("20") or {}).get("long_short_drawdown"))
        stable_positive = sum(1 for x in [ic20, ic60, ic120, latest_ic] if x is not None and x > 0)
        ic_avg = np.nanmean([x for x in [ic20, ic60, ic120] if x is not None]) if any(x is not None for x in [ic20, ic60, ic120]) else np.nan
        small_bonus = -size_exp if size_exp is not None else np.nan
        risk_penalty = 0.0
        for x in [dd20, dd60]:
            if x is not None:
                risk_penalty += max(0.0, -x - 0.20)
        score = (
            (ic_avg if np.isfinite(ic_avg) else -1.0)
            + 0.15 * (small_bonus if np.isfinite(small_bonus) else 0.0)
            + 0.03 * stable_positive
            - 0.25 * risk_penalty
        )
        rows.append(
            {
                "factor": code,
                "display_name": s.get("display_name"),
                "category": s.get("category"),
                "source_path": s.get("source_path"),
                "score_path": s.get("score_path"),
                "coverage20": cov20,
                "size_exposure": size_exp,
                "beta_exposure": safe_float(style.get("beta")),
                "growth_exposure": safe_float(style.get("growth")),
                "earnings_yield_exposure": safe_float(style.get("earnings_yield")),
                "value_btop_exposure": safe_float(style.get("value_btop")),
                "latest_ic": latest_ic,
                "ic20": ic20,
                "ic60": ic60,
                "ic120": ic120,
                "ir20": ir20,
                "ir60": ir60,
                "ir120": ir120,
                "top_rel_dd20": dd20,
                "top_rel_dd60": dd60,
                "long_short_dd20": lsdd20,
                "stable_positive_count": stable_positive,
                "small_cap_score": safe_float(score),
            }
        )
    table = pd.DataFrame(rows)
    table = table.sort_values(["small_cap_score", "ic20"], ascending=[False, False])
    table.to_csv(CSV, index=False)
    small_pool = table[(table["size_exposure"] <= -0.10) & (table["coverage20"].fillna(0) >= 0.70)].copy()
    small_pool = small_pool.sort_values(["small_cap_score", "ic20"], ascending=[False, False])
    return {
        "top_small_cap_candidates": small_pool.head(20).to_dict(orient="records"),
        "top_negative_size_exposure": table.sort_values("size_exposure", ascending=True).head(20).to_dict(orient="records"),
        "top_ic_all_factors": table.sort_values("ic20", ascending=False).head(20).to_dict(orient="records"),
        "screen_counts": {
            "total_factors": int(len(table)),
            "negative_size_exposure": int((table["size_exposure"] < 0).sum()),
            "small_pool_size_exp_le_neg_0_10_cov_ge_70": int(len(small_pool)),
            "small_pool_positive_ic20": int((small_pool["ic20"] > 0).sum()),
            "small_pool_positive_ic20_ic60_ic120": int(((small_pool["ic20"] > 0) & (small_pool["ic60"] > 0) & (small_pool["ic120"] > 0)).sum()),
        },
    }


def main():
    feature, manifest, size, member, close, turnover = load_inputs()
    history = small_large_history(size, member, close, turnover)
    screen = factor_screen(feature)
    summary = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "feature_pack_hash": feature["feature_pack_hash"],
        "resource_manifest_hash": manifest["resource_manifest_hash"],
        "market_state": feature["market_state"],
        "small_cap_style_state": feature["style_state"]["styles"]["small_cap"],
        "small_large_history": history,
        "factor_screen": screen,
        "paths": {
            "feature_pack": str(FEATURE_PACK.relative_to(ROOT)),
            "resource_manifest": str(RESOURCE_MANIFEST.relative_to(ROOT)),
            "factor_screen_csv": str(CSV.relative_to(ROOT)),
        },
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps({"out": str(OUT.relative_to(ROOT)), "csv": str(CSV.relative_to(ROOT))}, ensure_ascii=False))


if __name__ == "__main__":
    main()

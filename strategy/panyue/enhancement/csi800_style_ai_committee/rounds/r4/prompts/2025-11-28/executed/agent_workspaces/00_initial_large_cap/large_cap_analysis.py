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


def _find_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "CLAUDE.md").exists() and (parent / "strategy").exists():
            return parent
    raise RuntimeError("AQH project root not found")


ROOT = _find_root()
ASOF = pd.Timestamp("2025-11-27")
START = "2024-06-01"
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-11-28.json"
OUTPUT = Path(__file__).with_name("large_cap_research_results.json")


def _finite_float(x):
    if x is None:
        return None
    try:
        value = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return value


def _cum_return(r: pd.Series) -> float | None:
    r = r.dropna()
    if r.empty:
        return None
    return float((1.0 + r).prod() - 1.0)


def _ann_vol(r: pd.Series) -> float | None:
    r = r.dropna()
    if len(r) < 2:
        return None
    return float(r.std(ddof=1) * np.sqrt(252.0))


def _max_drawdown(r: pd.Series) -> float | None:
    r = r.dropna()
    if r.empty:
        return None
    nav = (1.0 + r).cumprod()
    dd = nav / nav.cummax() - 1.0
    return float(dd.min())


def _window_stats(series: pd.Series, windows: dict[str, int]) -> dict:
    out = {}
    for label, n in windows.items():
        s = series.dropna().tail(n)
        out[label] = {
            "rows": int(len(s)),
            "cum_return": _cum_return(s),
            "ann_vol": _ann_vol(s),
            "max_drawdown": _max_drawdown(s),
            "mean_daily": _finite_float(s.mean()) if len(s) else None,
        }
    return out


def _read_feature_pack() -> dict:
    return json.loads(FEATURE_PACK.read_text(encoding="utf-8"))


def _matrix(adapter: MatrixAdapter, name: str, start: str = START) -> pd.DataFrame:
    df = adapter.get_matrix(name, start=start, end=str(ASOF.date()), warn_stale=False)
    df.index = pd.to_datetime(df.index)
    df = df.loc[df.index <= ASOF]
    return df


def _as_float_frame(df: pd.DataFrame) -> pd.DataFrame:
    return df.apply(pd.to_numeric, errors="coerce")


def _size_style_returns(size: pd.DataFrame, member: pd.DataFrame, close: pd.DataFrame) -> dict:
    close = _as_float_frame(close)
    size = _as_float_frame(size)
    member = _as_float_frame(member)
    common_dates = close.index.intersection(size.index).intersection(member.index)
    close = close.loc[common_dates]
    size = size.loc[common_dates]
    member = member.loc[common_dates]
    returns = close.pct_change(fill_method=None)
    size_signal = size.shift(1)
    member_signal = member.shift(1)
    top, bottom, spread = [], [], []
    dates = []
    for dt in returns.index[1:]:
        r = returns.loc[dt]
        s = size_signal.loc[dt]
        u = member_signal.loc[dt]
        valid = r.notna() & s.notna() & (u > 0)
        if int(valid.sum()) < 100:
            continue
        sv = s[valid]
        rv = r[valid]
        q20 = sv.quantile(0.2)
        q80 = sv.quantile(0.8)
        low_mask = sv <= q20
        high_mask = sv >= q80
        if high_mask.sum() < 20 or low_mask.sum() < 20:
            continue
        high_ret = rv[high_mask].mean()
        low_ret = rv[low_mask].mean()
        dates.append(dt)
        top.append(high_ret)
        bottom.append(low_ret)
        spread.append(high_ret - low_ret)
    daily = pd.DataFrame({"high_size": top, "low_size": bottom, "high_minus_low": spread}, index=dates)
    windows = {"20d": 20, "60d": 60, "120d": 120, "252d": 252}
    return {
        "window_stats": {
            col: _window_stats(daily[col], windows)
            for col in daily.columns
        },
        "latest_daily_rows": int(len(daily)),
        "last_return_date": str(daily.index.max().date()) if len(daily) else None,
    }


def _asof_group_state(size: pd.DataFrame, member: pd.DataFrame, turnover: pd.DataFrame) -> dict:
    idx = size.index[size.index <= ASOF].max()
    s = _as_float_frame(size).loc[idx]
    u = _as_float_frame(member).loc[member.index[member.index <= ASOF].max()]
    t = _as_float_frame(turnover).loc[turnover.index[turnover.index <= ASOF].max()]
    common = s.index.intersection(u.index).intersection(t.index)
    s = s[common]
    u = u[common]
    t = t[common]
    valid = s.notna() & (u > 0)
    sv = s[valid]
    tv = t[valid]
    q20 = sv.quantile(0.2)
    q80 = sv.quantile(0.8)
    high = sv >= q80
    low = sv <= q20
    return {
        "date": str(idx.date()),
        "universe_count": int(valid.sum()),
        "size_mean": _finite_float(sv.mean()),
        "size_median": _finite_float(sv.median()),
        "high_size": {
            "count": int(high.sum()),
            "size_mean": _finite_float(sv[high].mean()),
            "turnover_median": _finite_float(tv[high].median()),
            "turnover_mean": _finite_float(tv[high].mean()),
        },
        "low_size": {
            "count": int(low.sum()),
            "size_mean": _finite_float(sv[low].mean()),
            "turnover_median": _finite_float(tv[low].median()),
            "turnover_mean": _finite_float(tv[low].mean()),
        },
        "all": {
            "turnover_median": _finite_float(tv.median()),
            "turnover_mean": _finite_float(tv.mean()),
        },
    }


def _load_score(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    try:
        df = pd.read_parquet(path)
    except Exception:
        return None
    if isinstance(df, pd.Series):
        df = df.to_frame()
    if isinstance(df.index, pd.MultiIndex):
        if "ann_date" in df.index.names and "biz_date" in df.index.names:
            df = df.reset_index(level="ann_date", drop=True).groupby(level=0).last()
        else:
            df = df.groupby(level=-1).last()
    try:
        df.index = pd.to_datetime(df.index)
    except Exception:
        return None
    df = df.loc[df.index <= ASOF]
    return _as_float_frame(df)


def _rolling_style_corr(feature_pack: dict, size: pd.DataFrame, member: pd.DataFrame) -> list[dict]:
    size = _as_float_frame(size)
    member = _as_float_frame(member)
    rows = []
    for code, summary in feature_pack["factor_summaries"].items():
        score_path = ROOT / summary["score_path"]
        score = _load_score(score_path)
        corr = pd.Series(dtype=float)
        if score is not None and not score.empty:
            dates = score.index.intersection(size.index).intersection(member.index)
            vals = []
            out_dates = []
            for dt in dates[-140:]:
                sc = score.loc[dt]
                sz = size.loc[dt]
                mb = member.loc[dt]
                common = sc.index.intersection(sz.index).intersection(mb.index)
                sc = sc[common]
                sz = sz[common]
                mb = mb[common]
                valid = sc.notna() & sz.notna() & (mb > 0)
                if int(valid.sum()) < 50:
                    vals.append(np.nan)
                else:
                    vals.append(float(sc[valid].corr(sz[valid])))
                out_dates.append(dt)
            corr = pd.Series(vals, index=out_dates).dropna()
        ic = summary.get("analysis", {}).get("ic_series", {}).get("windows", {})
        dd = summary.get("analysis", {}).get("drawdown", {}).get("windows", {})
        rows.append({
            "factor": code,
            "category": summary.get("category"),
            "display_name": summary.get("display_name"),
            "feature_style_size": _finite_float((summary.get("style_exposure") or {}).get("size")),
            "feature_style_beta": _finite_float((summary.get("style_exposure") or {}).get("beta")),
            "feature_style_value_btop": _finite_float((summary.get("style_exposure") or {}).get("value_btop")),
            "latest_non_null": int(summary.get("latest_non_null") or 0),
            "coverage_20": _finite_float((summary.get("windows") or {}).get("20", {}).get("coverage")),
            "ic20_mean": _finite_float(ic.get("20", {}).get("mean")),
            "ic60_mean": _finite_float(ic.get("60", {}).get("mean")),
            "ic120_mean": _finite_float(ic.get("120", {}).get("mean")),
            "ic_latest": _finite_float(summary.get("analysis", {}).get("ic_series", {}).get("latest")),
            "dd20_top_rel": _finite_float(dd.get("20", {}).get("group_top_relative_drawdown")),
            "rolling_size_corr_latest": _finite_float(corr.iloc[-1]) if len(corr) else None,
            "rolling_size_corr_mean20": _finite_float(corr.tail(20).mean()) if len(corr) else None,
            "rolling_size_corr_mean60": _finite_float(corr.tail(60).mean()) if len(corr) else None,
            "rolling_size_corr_std60": _finite_float(corr.tail(60).std(ddof=1)) if len(corr) > 1 else None,
            "source_path": summary.get("source_path"),
            "score_path": summary.get("score_path"),
        })
    return rows


def _rankings(rows: list[dict]) -> dict:
    df = pd.DataFrame(rows)
    eligible = df[(df["coverage_20"].fillna(0) >= 0.95) & (df["latest_non_null"] >= 700)].copy()
    eligible["ic_blend"] = (
        eligible["ic20_mean"].fillna(0) * 0.45
        + eligible["ic60_mean"].fillna(0) * 0.35
        + eligible["ic120_mean"].fillna(0) * 0.20
    )
    eligible["large_cap_score"] = (
        eligible["feature_style_size"].fillna(0) * 0.45
        + eligible["ic_blend"] * 1.5
        - eligible["dd20_top_rel"].fillna(0).abs() * 0.15
    )
    positive_size = eligible[eligible["feature_style_size"].fillna(-9) > 0.12].copy()
    fields = [
        "factor",
        "category",
        "display_name",
        "feature_style_size",
        "rolling_size_corr_latest",
        "rolling_size_corr_mean60",
        "feature_style_beta",
        "feature_style_value_btop",
        "ic20_mean",
        "ic60_mean",
        "ic120_mean",
        "ic_blend",
        "dd20_top_rel",
        "large_cap_score",
    ]
    top_size = eligible.sort_values("feature_style_size", ascending=False).head(25)[fields]
    top_score = positive_size.sort_values("large_cap_score", ascending=False).head(25)[fields]
    direct_size = eligible[eligible["category"].eq("size")].sort_values("feature_style_size", ascending=False)[fields]
    return {
        "top_positive_size_exposure": top_size.where(pd.notna(top_size), None).to_dict("records"),
        "top_large_cap_score": top_score.where(pd.notna(top_score), None).to_dict("records"),
        "size_category_factors": direct_size.where(pd.notna(direct_size), None).to_dict("records"),
    }


def main() -> None:
    fp = _read_feature_pack()
    adapter = MatrixAdapter(auto_update=False)
    size = _matrix(adapter, "mkt_cn_eq_stock_barra_cne5_1d_size")
    member = _matrix(adapter, "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member")
    close = _matrix(adapter, "ricequant_cn_eq_stock_quote_1d_close")
    turnover = _matrix(adapter, "ricequant_cn_eq_stock_turnover_1d_month")
    style_returns = _size_style_returns(size, member, close)
    group_state = _asof_group_state(size, member, turnover)
    corr_rows = _rolling_style_corr(fp, size, member)
    result = {
        "asof_date": str(ASOF.date()),
        "researcher": "large_cap",
        "inputs": {
            "feature_pack": str(FEATURE_PACK.relative_to(ROOT)),
            "matrices": [
                "mkt_cn_eq_stock_barra_cne5_1d_size",
                "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
                "ricequant_cn_eq_stock_quote_1d_close",
                "ricequant_cn_eq_stock_turnover_1d_month",
            ],
            "factor_count": len(fp["factor_summaries"]),
        },
        "style_returns": style_returns,
        "asof_group_state": group_state,
        "factor_rankings": _rankings(corr_rows),
        "factor_exposure_rows": corr_rows,
        "market_state_extract": fp["market_state"],
        "style_state_extract": fp["style_state"]["styles"]["large_cap"],
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()

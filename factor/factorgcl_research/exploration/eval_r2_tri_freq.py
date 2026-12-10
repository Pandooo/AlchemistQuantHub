#!/usr/bin/env python3
"""FactorGCL 十年三频 (d1 / w5 / m30 / FACTORGCL_MIX) P13 回测与 PRISM_VQ_MIX 同口径对标脚本。

遵循 P13 铁律与 SPEC v0.3.0:
- 回测一律在本机执行, 经 quant_core.factor.backtest.run_score_backtest (lightbacktest 引擎, 单边千 1.5);
- 月末最后交易日出信号 -> 次月首个交易日收盘成交 (entry_lag=1);
- 同池独立等权基准 (benchmark="equal_weight"), 动态历史成分使用米筐 000300 / 000905 / 000852 矩阵;
- 经 cached data_loader 复用 MatrixAdapter 数据, 避免重复读盘且确保复权/停牌/ST 逐位一致;
- 输出全历史 (2016-01-04 ~ 2026-12-02) 与 2020 起 (2020-01-01 ~ 2026-12-02) 两个窗口的:
  前 30 只 / 十分组头部 绝对年化、基准等权年化、相对年化、绝对/相对最大回撤、信息比率 (IR)、
  逐年超额收益、逐年 20 日 RankIC、三频及与 PRISM_VQ_MIX 截面秩相关、50/50 融合试探、
  Barra CNE5 风格相关暴露, 以及全市场周频/双周频调仓对比。
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest
from quant_core.matrix import MatrixAdapter

ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "factor/panyue/factorgcl_research"
PRISM_SCORES = ROOT / "factor/panyue/prism_vq_research/rounds/prism_mainmix/scores"

BARRA_CNE5 = (
    "mkt_cn_eq_stock_barra_cne5_1d_beta",
    "mkt_cn_eq_stock_barra_cne5_1d_book_to_price",
    "mkt_cn_eq_stock_barra_cne5_1d_earnings_yield",
    "mkt_cn_eq_stock_barra_cne5_1d_growth",
    "mkt_cn_eq_stock_barra_cne5_1d_leverage",
    "mkt_cn_eq_stock_barra_cne5_1d_liquidity",
    "mkt_cn_eq_stock_barra_cne5_1d_momentum",
    "mkt_cn_eq_stock_barra_cne5_1d_non_linear_size",
    "mkt_cn_eq_stock_barra_cne5_1d_residual_volatility",
    "mkt_cn_eq_stock_barra_cne5_1d_size",
)

_CACHE: dict[str, pd.DataFrame] = {}
_ADAPTER: MatrixAdapter | None = None


def _log(msg: str) -> None:
    print(f"[eval-mf {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _adapter() -> MatrixAdapter:
    global _ADAPTER
    if _ADAPTER is None:
        _ADAPTER = MatrixAdapter()
    return _ADAPTER


def _loader(name: str) -> pd.DataFrame:
    if name not in _CACHE:
        _CACHE[name] = _adapter().get_matrix(name, start="2015-06-01", end="2026-12-31", warn_stale=False)
    return _CACHE[name]


def _drop_ann(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex):
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df.copy()
    df.index = pd.to_datetime(df.index)
    return df


def _load_score_panel(path: Path, col: str = "pred_20d") -> pd.DataFrame:
    df = pd.read_parquet(path)
    if col not in df.columns:
        col = "pred" if "pred" in df.columns else [c for c in df.columns if c not in ("date", "symbol")][-1]
    df["date"] = pd.to_datetime(df["date"])
    p = df.pivot(index="date", columns="symbol", values=col).sort_index()
    p.columns = [str(c) for c in p.columns]
    return p.astype(np.float64)


def _load_pool_masks(index: pd.DatetimeIndex, cols: pd.Index) -> dict[str, pd.DataFrame | None]:
    def _m(mat_name: str) -> pd.DataFrame:
        df = _drop_ann(_loader(mat_name))
        return (df == 1).reindex(index=index, columns=cols, fill_value=False).astype(bool)

    return {
        "all_market": None,
        "hs300": _m("ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member"),
        "csi500": _m("ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member"),
        "csi1000": _m("ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member"),
    }


def _cs_spearman_mean(a: pd.DataFrame, b: pd.DataFrame, mask: pd.DataFrame | None = None) -> float:
    common_d = a.index.intersection(b.index)
    common_c = a.columns.intersection(b.columns)
    vals = []
    for dt in common_d:
        sa = a.loc[dt, common_c]
        sb = b.loc[dt, common_c]
        ok = sa.notna() & sb.notna()
        if mask is not None and dt in mask.index:
            m = mask.loc[dt].reindex(common_c, fill_value=False)
            ok = ok & m
        if int(ok.sum()) >= 20:
            vals.append(float(sa[ok].corr(sb[ok], method="spearman")))
    return float(np.mean(vals)) if vals else float("nan")


def _yearly_rankic(score: pd.DataFrame, ret_20d: pd.DataFrame, mask: pd.DataFrame | None = None) -> dict[str, float]:
    sc = score.where(mask) if mask is not None else score
    recs = []
    for dt in sc.index:
        if dt not in ret_20d.index:
            continue
        s = sc.loc[dt]
        r = ret_20d.loc[dt]
        ok = s.notna() & r.notna()
        if int(ok.sum()) < 20:
            continue
        recs.append((dt.year, float(s[ok].corr(r[ok], method="spearman"))))
    rdf = pd.DataFrame(recs, columns=["year", "ic"])
    out = {str(y): round(float(g["ic"].mean()), 4) for y, g in rdf.groupby("year")}
    out["full"] = round(float(rdf["ic"].mean()), 4)
    out["2020_plus"] = round(float(rdf[rdf["year"] >= 2020]["ic"].mean()), 4)
    return out


def _trim_nav(s: pd.Series) -> pd.Series:
    s = s.dropna().astype(float)
    if s.empty:
        return s
    moved = s.ne(1.0)
    if not bool(moved.any()):
        return s
    first = max(int(s.index.get_loc(moved.idxmax())) - 1, 0)
    return s.iloc[first:]


def _ann(nav: pd.Series) -> float:
    nav = _trim_nav(nav)
    if len(nav) < 2 or float(nav.iloc[0]) <= 0.0:
        return float("nan")
    n_days = len(nav) - 1
    return float((float(nav.iloc[-1]) / float(nav.iloc[0])) ** (252.0 / n_days) - 1.0)


def _mdd(nav: pd.Series) -> float:
    nav = _trim_nav(nav)
    if len(nav) < 2:
        return float("nan")
    peak = nav.cummax()
    dd = nav / peak - 1.0
    return float(dd.min())


def _ir(rel_nav: pd.Series) -> float:
    rel_nav = _trim_nav(rel_nav)
    r = rel_nav.pct_change().dropna()
    if len(r) < 3:
        return float("nan")
    vol = float(r.std(ddof=1) * math.sqrt(252.0))
    return float(_ann(rel_nav) / vol) if vol > 1e-12 else float("nan")


def _yearly_ret(nav: pd.Series) -> dict[str, float]:
    nav = _trim_nav(nav)
    if len(nav) < 2:
        return {}
    y = pd.concat([nav.iloc[:1], nav.resample("YE").last()]).pct_change().dropna()
    return {str(dt.year): round(float(v), 4) for dt, v in y.items()}


def _extract_bt_metrics(out_dir: Path, include_yearly: bool = False) -> dict[str, Any]:
    res: dict[str, Any] = {}
    ln_p = out_dir / "long_nav.parquet"
    sum_p = out_dir / "summary.parquet"
    gs_p = out_dir / "group_summary.parquet"
    ls_p = out_dir / "long_short_returns.parquet"

    if ln_p.exists():
        ln = pd.read_parquet(ln_p)
        for method in ("top30", "group_top"):
            lcol = f"{method}_long_nav"
            bcol = f"{method}_benchmark_nav"
            rcol = f"{method}_relative_nav"
            if lcol in ln.columns:
                l_nav = ln[lcol]
                b_nav = ln[bcol] if bcol in ln.columns else pd.Series(dtype=float)
                r_nav = ln[rcol] if rcol in ln.columns else pd.Series(dtype=float)
                trimmed = _trim_nav(l_nav)
                m: dict[str, Any] = {
                    "start": str(trimmed.index[0].date()) if len(trimmed) else None,
                    "end": str(trimmed.index[-1].date()) if len(trimmed) else None,
                    "n_days": int(len(trimmed)),
                    "abs_ann": round(_ann(l_nav), 4),
                    "bench_ann": round(_ann(b_nav), 4) if len(b_nav) else None,
                    "rel_ann": round(_ann(r_nav), 4) if len(r_nav) else None,
                    "abs_mdd": round(_mdd(l_nav), 4),
                    "rel_mdd": round(_mdd(r_nav), 4) if len(r_nav) else None,
                    "ir": round(_ir(r_nav), 4) if len(r_nav) else None,
                }
                if include_yearly and len(r_nav):
                    m["yearly_rel"] = _yearly_ret(r_nav)
                res[method] = m

    if ls_p.exists():
        ls = pd.read_parquet(ls_p)
        for method in ("group_top", "top30"):
            col = f"{method}_long_short_return"
            if col in ls.columns:
                ls_nav = (1.0 + ls[col].fillna(0.0)).cumprod()
                res.setdefault(method, {})["ls_ann"] = round(_ann(ls_nav), 4)

    if sum_p.exists():
        sdf = pd.read_parquet(sum_p)
        if len(sdf):
            row = sdf.iloc[0].to_dict()
            res["summary"] = {
                k: (round(float(v), 5) if isinstance(v, (int, float, np.floating)) and np.isfinite(v) else v)
                for k, v in row.items()
            }

    if gs_p.exists():
        gdf = pd.read_parquet(gs_p)
        res["group_ann"] = [
            {"group": str(r["group"]), "ann": round(float(r["annualized_return"]), 4)}
            for _, r in gdf.iterrows()
        ]

    bc_p = out_dir / "barra_correlation.parquet"
    if bc_p.exists():
        bdf = pd.read_parquet(bc_p)
        if not bdf.empty:
            mean_corr = {}
            for col in bdf.columns:
                v = float(bdf[col].mean(skipna=True))
                if np.isfinite(v):
                    mean_corr[str(col)] = round(v, 4)
            res["barra_corr_mean"] = mean_corr

    return res


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL 三频十年 P13 回测与 PRISM_VQ_MIX 对标")
    ap.add_argument("--out-dir", type=Path, default=PROJECT / "rounds/r2_mix/eval")
    ap.add_argument("--constraints", default="optimistic", choices=("optimistic", "realistic"))
    ap.add_argument("--pools", default="all_market,hs300,csi500,csi1000")
    ap.add_argument("--cadence-check", action="store_true", help="附加全市场周频/双周频调仓对比")
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    # 预热常用矩阵进内存缓存
    for mname in (
        "ricequant_cn_eq_stock_quote_1d_close",
        "ricequant_cn_eq_stock_quote_1d_adj_factor",
        "ricequant_cn_cs_st",
        "ricequant_cn_eq_stock_quote_1d_suspended",
        "ricequant_cn_eq_stock_universe_1d_all_market_member",
        "ricequant_cn_cs_basicinfo_listed_date",
    ):
        _loader(mname)

    # 1. 加载三频 + 三频等权合成 + PRISM_VQ_MIX 对照
    d1_p = PROJECT / "rounds/r2/preds/oos_ensemble.parquet"
    w5_p = PROJECT / "rounds/r2_w5/preds/oos_ensemble.parquet"
    m30_p = PROJECT / "rounds/r2_m30/preds/oos_ensemble.parquet"
    mix_p = PROJECT / "rounds/r2_mix/preds/oos_ensemble.parquet"

    panels: dict[str, pd.DataFrame] = {}
    for name, p in (("d1", d1_p), ("w5", w5_p), ("m30", m30_p), ("fgcl_mix", mix_p)):
        if p.exists():
            _log(f"加载 {name}: {p}")
            panels[name] = _load_score_panel(p, "pred_20d")
    if not panels:
        raise SystemExit("未找到任何 r2 集成打分文件!")

    ref_idx = panels["d1"].index
    ref_cols = panels["d1"].columns
    masks = _load_pool_masks(ref_idx, ref_cols)

    prism_map = {
        "all_market": PRISM_SCORES / "PRISM_VQ_MIX_allA.parquet",
        "hs300": PRISM_SCORES / "PRISM_VQ_MIX_csi300.parquet",
        "csi500": PRISM_SCORES / "PRISM_VQ_MIX_csi500.parquet",
        "csi1000": PRISM_SCORES / "PRISM_VQ_MIX_csi1000.parquet",
    }
    prism_panels: dict[str, pd.DataFrame] = {}
    for pool, pp in prism_map.items():
        if pp.exists():
            prism_panels[pool] = _load_score_panel(pp, "pred")

    # 2. 逐年 20 日 RankIC 审计 (P13 次日收盘复权 20 日收益)
    _log("计算 P13 次日收盘复权 20 日收益及逐年 RankIC 审计...")
    close = _drop_ann(_loader("ricequant_cn_eq_stock_quote_1d_close"))
    adj = _drop_ann(_loader("ricequant_cn_eq_stock_quote_1d_adj_factor")).ffill()
    px_adj = close * adj
    ret_20d = (px_adj.shift(-21) / px_adj.shift(-1) - 1.0).reindex(index=ref_idx, columns=ref_cols)

    yearly_ic: dict[str, dict[str, dict[str, float]]] = {}
    sel_pools = [p.strip() for p in args.pools.split(",") if p.strip()]
    for pool in sel_pools:
        yearly_ic[pool] = {}
        for name, sc in panels.items():
            yearly_ic[pool][name] = _yearly_rankic(sc, ret_20d, masks[pool])
        if pool in prism_panels:
            yearly_ic[pool]["prism_vq_mix"] = _yearly_rankic(
                prism_panels[pool].reindex(index=ref_idx, columns=ref_cols), ret_20d, masks[pool]
            )

    # 3. 截面秩相关性矩阵
    _log("计算三频两两及与 PRISM_VQ_MIX 截面秩相关...")
    corr_report: dict[str, dict[str, float]] = {}
    freq_keys = [k for k in ("d1", "w5", "m30", "fgcl_mix") if k in panels]
    for pool in sel_pools:
        corr_report[pool] = {}
        for i, k1 in enumerate(freq_keys):
            for k2 in freq_keys[i + 1 :]:
                corr_report[pool][f"{k1}_vs_{k2}"] = round(_cs_spearman_mean(panels[k1], panels[k2], masks[pool]), 4)
        if pool in prism_panels:
            for k1 in freq_keys:
                corr_report[pool][f"{k1}_vs_prism_mix"] = round(
                    _cs_spearman_mean(panels[k1], prism_panels[pool], masks[pool]), 4
                )

    # 4. 官方 P13 月度回测 (全历史 2016~2026 & 2020~2026)
    _log(f"运行官方 P13 lightbacktest 月度回测 (constraints={args.constraints})...")
    min_list = None if args.constraints == "optimistic" else 90
    std_mode = "rank_pct" if args.constraints == "optimistic" else "none"

    bt_results: dict[str, Any] = {}
    for pool in sel_pools:
        bt_results[pool] = {}
        candidates: list[tuple[str, pd.DataFrame]] = [(k, panels[k]) for k in freq_keys]
        if pool in prism_panels:
            pm_sc = prism_panels[pool].reindex(index=ref_idx, columns=ref_cols)
            candidates.append(("prism_vq_mix", pm_sc))
            if "fgcl_mix" in panels:
                fg_sc = panels["fgcl_mix"]
                both_ok = fg_sc.notna() & pm_sc.notna()
                if masks[pool] is not None:
                    both_ok = both_ok & masks[pool]
                r_fg = fg_sc.where(both_ok).rank(axis=1, pct=True)
                r_pm = pm_sc.where(both_ok).rank(axis=1, pct=True)
                candidates.append(("blend_50_50", (r_fg + r_pm) / 2.0))

        for win_name, start_dt in (("full", "2016-01-04"), ("from2020", "2020-01-01")):
            bt_results[pool][win_name] = {}
            for cname, sc_df in candidates:
                out_bt = args.out_dir / "bt" / args.constraints / pool / win_name / cname
                want_barra = (win_name == "full" and pool == "all_market" and cname in ("d1", "fgcl_mix", "prism_vq_mix"))
                items = ("summary", "group_summary", "long_nav", "long_short_returns", "long_method_summary", "ic_series")
                if want_barra:
                    items = items + ("barra_correlation",)
                params = FactorScoreBacktestParams(
                    rebalance_mode="month_end",
                    rebalance_period=21,
                    benchmark="equal_weight",
                    n_groups=10,
                    universe=pool,
                    start=start_dt,
                    end="2026-12-02",
                    entry_lag=1,
                    fuzzy_rebalance_start=False,
                    direction="high",
                    winsorize_sigma=None,
                    standardize=std_mode,
                    neutralize_industry=False,
                    neutralize_size=False,
                    min_listing_days=min_list,
                    exclude_st=True,
                    exclude_suspended=True,
                    exclude_untradeable=True,
                    long_methods=("group_top", "top30"),
                    barra_fields=BARRA_CNE5 if want_barra else None,
                    output_items=items,
                    write_processed_score=False,
                    engine="lightbacktest",
                    constraints=args.constraints,
                )
                run_score_backtest(
                    sc_df,
                    out_bt,
                    params,
                    target_universe=masks[pool],
                    data_loader=_loader,
                    write_charts=False,
                )
                bt_results[pool][win_name][cname] = _extract_bt_metrics(out_bt, include_yearly=(win_name == "full"))
                t30 = bt_results[pool][win_name][cname].get("top30", {})
                _log(
                    f"  [BT] {pool}/{win_name}/{cname}: top30 绝对={t30.get('abs_ann')} 相对={t30.get('rel_ann')} "
                    f"IR={t30.get('ir')} 相对回撤={t30.get('rel_mdd')}"
                )

    cadence_results: dict[str, Any] = {}
    if args.cadence_check and mix_p.exists():
        _log("运行全市场周频 (pred_5d) / 双周频 (pred_10d) 调仓对照...")
        for cname, col, mode, period in (
            ("week_end_5d", "pred_5d", "week_end", 5),
            ("biweekly_10d", "pred_10d", "fixed_interval", 10),
        ):
            sc_c = _load_score_panel(mix_p, col)
            cadence_results[cname] = {}
            for win_name, start_dt in (("full", "2016-01-04"), ("from2020", "2020-01-01")):
                out_bt = args.out_dir / "bt" / args.constraints / "cadence" / win_name / cname
                params = FactorScoreBacktestParams(
                    rebalance_mode=mode,
                    rebalance_period=period,
                    benchmark="equal_weight",
                    n_groups=10,
                    universe="all_market",
                    start=start_dt,
                    end="2026-12-02",
                    entry_lag=1,
                    fuzzy_rebalance_start=False,
                    direction="high",
                    winsorize_sigma=None,
                    standardize=std_mode,
                    neutralize_industry=False,
                    neutralize_size=False,
                    min_listing_days=min_list,
                    exclude_st=True,
                    exclude_suspended=True,
                    exclude_untradeable=True,
                    long_methods=("group_top", "top30"),
                    output_items=("summary", "group_summary", "long_nav", "long_short_returns", "long_method_summary", "ic_series"),
                    write_processed_score=False,
                    engine="lightbacktest",
                    constraints=args.constraints,
                )
                run_score_backtest(sc_c, out_bt, params, data_loader=_loader, write_charts=False)
                cadence_results[cname][win_name] = _extract_bt_metrics(out_bt, include_yearly=(win_name == "full"))
                t30 = cadence_results[cname][win_name].get("top30", {})
                _log(f"  [CADENCE] {cname}/{win_name}: top30 绝对={t30.get('abs_ann')} 相对={t30.get('rel_ann')} IR={t30.get('ir')}")

    report = {
        "constraints": args.constraints,
        "yearly_rankic_20d": yearly_ic,
        "cross_sectional_rank_corr": corr_report,
        "backtest": bt_results,
        "cadence_check": cadence_results,
    }
    out_json = args.out_dir / f"tri_freq_report_{args.constraints}.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    _log(f"✅ 报告已落盘 -> {out_json}")


if __name__ == "__main__":
    main()

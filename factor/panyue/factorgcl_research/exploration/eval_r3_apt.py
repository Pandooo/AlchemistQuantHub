#!/usr/bin/env python3
"""FactorGCL r3 资产定价升级 (w5_apt / d1_apt / w5_a158) 全面本机 P13 评测脚本。

对比基线: r2_d1, r2_w5, PRISM_VQ_MIX
对比维度:
  1) 模型层四判据 (日频 20d RankIC, IC 胜率, 10组单调性 rho, 多空年化)
  2) 月末单相位 Top30 / G10 (optimistic & realistic 双口径, 2016-2026 全历史 & 2020-2026)
  3) 21 相位均值 (fixed_interval=21, fuzzy_rebalance_start=True, 2020-2026) 消除单相位噪声
  4) 行业集中度 (Top30 申万一级最大单行业占比) & Barra CNE5 风格相关
  5) 多尺度 / 跨架构融合 (d1_apt+w5_apt, w5_apt+w5_a158, 最强 APT + PRISM_VQ_MIX)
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
from scipy.stats import spearmanr

from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest
from quant_core.matrix import MatrixAdapter

ROOT = Path(__file__).resolve().parents[4]
PROJECT = ROOT / "factor/panyue/factorgcl_research"
PRISM_SCORES = ROOT / "factor/panyue/prism_vq_research/rounds/prism_mainmix/scores"
BARRA = ("beta", "book_to_price", "earnings_yield", "growth", "leverage", "liquidity", "momentum", "non_linear_size", "residual_volatility", "size")

_CACHE: dict[str, pd.DataFrame] = {}
_ADAPTER: MatrixAdapter | None = None


def _log(msg: str) -> None:
    print(f"[eval-r3 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _loader(name: str) -> pd.DataFrame:
    global _ADAPTER
    if _ADAPTER is None:
        _ADAPTER = MatrixAdapter()
    if name not in _CACHE:
        _CACHE[name] = _ADAPTER.get_matrix(name, start="2015-06-01", end="2026-12-31", warn_stale=False)
    return _CACHE[name]


def _drop_ann(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex):
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df.copy()
    df.index = pd.to_datetime(df.index)
    return df


def _load_panel(path: Path, col: str) -> pd.DataFrame:
    df = pd.read_parquet(path, columns=["date", "symbol", col])
    df["date"] = pd.to_datetime(df["date"])
    p = df.pivot(index="date", columns="symbol", values=col).sort_index()
    p.columns = [str(c) for c in p.columns]
    return p.astype(np.float64)


def _trim(s: pd.Series) -> pd.Series:
    s = s.dropna().astype(float)
    mv = s.ne(1.0)
    return s.iloc[max(int(s.index.get_loc(mv.idxmax())) - 1, 0):] if mv.any() else s


def _nav_metrics(out_dir: Path) -> dict[str, Any]:
    ln = pd.read_parquet(out_dir / "long_nav.parquet")
    res: dict[str, Any] = {}
    for m in ("top30", "group_top"):
        lcol, rcol = f"{m}_long_nav", f"{m}_relative_nav"
        if lcol not in ln.columns:
            continue
        l, r = _trim(ln[lcol]), _trim(ln[rcol])
        n = max(len(l) - 1, 1)
        abs_ann = float((l.iloc[-1] / l.iloc[0]) ** (252.0 / n) - 1.0)
        rel_ann = float((r.iloc[-1] / r.iloc[0]) ** (252.0 / n) - 1.0)
        rel_mdd = float((r / r.cummax() - 1.0).min())
        vol = float(r.pct_change().dropna().std(ddof=1) * math.sqrt(252.0))
        ir = float(rel_ann / vol) if vol > 1e-12 else float("nan")
        res[m] = {"abs_ann": round(abs_ann, 4), "rel_ann": round(rel_ann, 4), "ir": round(ir, 3), "rel_mdd": round(rel_mdd, 4)}
    gs_p = out_dir / "group_summary.parquet"
    if gs_p.exists():
        gs = pd.read_parquet(gs_p)
        if len(gs) >= 5:
            res["g10_rho"] = round(float(spearmanr(np.arange(len(gs)), gs["annualized_return"]).statistic), 4)
    ls_p = out_dir / "long_short_returns.parquet"
    if ls_p.exists():
        ls = pd.read_parquet(ls_p)
        if "group_top_long_short_return" in ls.columns:
            ls_nav = (1.0 + ls["group_top_long_short_return"].fillna(0.0)).cumprod()
            ls_t = _trim(ls_nav)
            res["ls_ann"] = round(float((ls_t.iloc[-1] / ls_t.iloc[0]) ** (252.0 / max(len(ls_t) - 1, 1)) - 1.0), 4)
    return res


def _run_bt(
    sc: pd.DataFrame,
    out_dir: Path,
    pool: str,
    mask: pd.DataFrame | None,
    start: str,
    constraints: str = "optimistic",
    fuzzy: bool = False,
) -> dict[str, Any]:
    mode = "fixed_interval" if fuzzy else "month_end"
    min_list = None if constraints == "optimistic" else 90
    items = ("long_nav",) if fuzzy else ("long_nav", "group_summary", "long_short_returns")
    p = FactorScoreBacktestParams(
        rebalance_mode=mode,
        rebalance_period=21,
        benchmark="equal_weight",
        n_groups=10,
        universe=pool,
        start=start,
        end="2026-12-02",
        entry_lag=1,
        fuzzy_rebalance_start=fuzzy,
        direction="high",
        winsorize_sigma=None,
        standardize="rank_pct",
        exclude_st=True,
        exclude_suspended=True,
        exclude_untradeable=True,
        min_listing_days=min_list,
        long_methods=("top30", "group_top"),
        output_items=items,
        write_processed_score=False,
        engine="lightbacktest",
        constraints=constraints,
    )
    run_score_backtest(sc, out_dir, p, target_universe=mask, data_loader=_loader, write_charts=False)
    return _nav_metrics(out_dir)


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL r3 资产定价升级全面评测")
    ap.add_argument("--arms", default="r3_w5_apt,r3_d1_apt,r3_w5_a158")
    ap.add_argument("--out-dir", type=Path, default=PROJECT / "rounds/r3_eval")
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    # 预热公共矩阵
    for m in (
        "ricequant_cn_eq_stock_quote_1d_close",
        "ricequant_cn_eq_stock_quote_1d_adj_factor",
        "ricequant_cn_cs_st",
        "ricequant_cn_eq_stock_quote_1d_suspended",
        "ricequant_cn_eq_stock_universe_1d_all_market_member",
        "ricequant_cn_cs_basicinfo_listed_date",
        "ricequant_cn_eq_stock_industry_sw1_firstindustrycode",
    ):
        _loader(m)

    # 加载基线与各 r3 臂三路分解
    candidates: dict[str, pd.DataFrame] = {
        "base_d1": _load_panel(PROJECT / "rounds/r2/preds/oos_ensemble.parquet", "pred_20d"),
        "base_w5": _load_panel(PROJECT / "rounds/r2_w5/preds/oos_ensemble.parquet", "pred_20d"),
    }
    arm_list = [a.strip() for a in args.arms.split(",") if a.strip()]
    for arm in arm_list:
        ep = PROJECT / "rounds" / arm / "preds/oos_ensemble.parquet"
        if not ep.exists():
            _log(f"[SKIP] 缺少 {ep}")
            continue
        _log(f"加载 {arm} 三路 APT 分解: {ep}")
        candidates[f"{arm}__tot"] = _load_panel(ep, "pred_20d")
        candidates[f"{arm}__exp"] = _load_panel(ep, "ex_prior_20d")
        candidates[f"{arm}__alp"] = _load_panel(ep, "alpha_20d")

    ref_idx = candidates["base_w5"].index
    ref_cols = candidates["base_w5"].columns

    masks = {
        "all_market": None,
        "hs300": (_drop_ann(_loader("ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member")) == 1).reindex(index=ref_idx, columns=ref_cols, fill_value=False).astype(bool),
        "csi500": (_drop_ann(_loader("ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member")) == 1).reindex(index=ref_idx, columns=ref_cols, fill_value=False).astype(bool),
        "csi1000": (_drop_ann(_loader("ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member")) == 1).reindex(index=ref_idx, columns=ref_cols, fill_value=False).astype(bool),
    }
    prism_map = {
        "all_market": _load_panel(PRISM_SCORES / "PRISM_VQ_MIX_allA.parquet", "pred").reindex(index=ref_idx, columns=ref_cols),
        "hs300": _load_panel(PRISM_SCORES / "PRISM_VQ_MIX_csi300.parquet", "pred").reindex(index=ref_idx, columns=ref_cols),
        "csi500": _load_panel(PRISM_SCORES / "PRISM_VQ_MIX_csi500.parquet", "pred").reindex(index=ref_idx, columns=ref_cols),
        "csi1000": _load_panel(PRISM_SCORES / "PRISM_VQ_MIX_csi1000.parquet", "pred").reindex(index=ref_idx, columns=ref_cols),
    }

    # 1. 模型层 RankIC 与胜率 (全历史 & 2020+) + 申万一级行业集中度
    close = _drop_ann(_loader("ricequant_cn_eq_stock_quote_1d_close"))
    adj = _drop_ann(_loader("ricequant_cn_eq_stock_quote_1d_adj_factor")).ffill()
    px = close * adj
    ret20 = (px.shift(-21) / px.shift(-1) - 1.0).reindex(index=ref_idx, columns=ref_cols)
    sw1 = _drop_ann(_loader("ricequant_cn_eq_stock_industry_sw1_firstindustrycode")).reindex(index=ref_idx, columns=ref_cols)
    me_dates = pd.DatetimeIndex(pd.Series(ref_idx, index=ref_idx).groupby(ref_idx.to_period("M")).max().values)

    model_ic: dict[str, Any] = {}
    ind_conc: dict[str, Any] = {}
    _log("计算各池日频 20d RankIC、胜率及 Top30 申万一级集中度...")
    for pool in ("all_market", "hs300", "csi500", "csi1000"):
        model_ic[pool] = {}
        ind_conc[pool] = {}
        m = masks[pool]
        pool_cands = dict(candidates)
        pool_cands["prism_vq_mix"] = prism_map[pool]
        for nm, sc in pool_cands.items():
            sc_m = sc.where(m) if m is not None else sc
            ics_f, ics_20 = [], []
            for dt in ref_idx:
                s, r = sc_m.loc[dt], ret20.loc[dt]
                ok = s.notna() & r.notna()
                if int(ok.sum()) >= 30:
                    v = float(s[ok].corr(r[ok], method="spearman"))
                    ics_f.append(v)
                    if dt.year >= 2020:
                        ics_20.append(v)
            model_ic[pool][nm] = {
                "full_ic": round(float(np.mean(ics_f)), 4),
                "full_win": round(float(np.mean(np.asarray(ics_f) > 0)), 3),
                "y20_ic": round(float(np.mean(ics_20)), 4),
                "y20_win": round(float(np.mean(np.asarray(ics_20) > 0)), 3),
            }
            # Top30 最大单行业占比 (2020+)
            sh = []
            for dt in me_dates:
                if dt.year < 2020:
                    continue
                s = sc_m.loc[dt].dropna()
                if len(s) < 30:
                    continue
                inds = sw1.loc[dt].reindex(s.nlargest(30).index).dropna()
                if len(inds):
                    sh.append(float(inds.value_counts(normalize=True).iloc[0]))
            ind_conc[pool][nm] = {"mean_max_ind": round(float(np.mean(sh)), 3), "worst_max_ind": round(float(np.max(sh)), 3)}

    # 2. 全历史 & 2020+ 月末回测 (optimistic) + 21 相位均值 (2020+)
    bt_opt: dict[str, Any] = {}
    bt_ph21: dict[str, Any] = {}
    bt_real: dict[str, Any] = {}
    for pool in ("all_market", "hs300", "csi500", "csi1000"):
        bt_opt[pool] = {"full": {}, "from2020": {}}
        bt_ph21[pool] = {}
        bt_real[pool] = {"full": {}, "from2020": {}}
        m = masks[pool]
        pool_cands = dict(candidates)
        pool_cands["prism_vq_mix"] = prism_map[pool]
        for nm, sc in pool_cands.items():
            bt_opt[pool]["full"][nm] = _run_bt(sc, args.out_dir / "bt_opt" / pool / "full" / nm, pool, m, "2016-01-04", "optimistic", False)
            bt_opt[pool]["from2020"][nm] = _run_bt(sc, args.out_dir / "bt_opt" / pool / "from2020" / nm, pool, m, "2020-01-01", "optimistic", False)
            bt_ph21[pool][nm] = _run_bt(sc, args.out_dir / "bt_ph21" / pool / nm, pool, m, "2020-01-01", "optimistic", True)
            p21 = bt_ph21[pool][nm]["top30"]
            f20 = bt_opt[pool]["from2020"][nm]["top30"]
            _log(
                f"  [{pool:10s}] {nm:16s} | IC20+={model_ic[pool][nm]['y20_ic']:.4f} "
                f"| 月末20+ top30={f20['rel_ann']:+.4f}(IR {f20['ir']:.2f},MDD {f20['rel_mdd']:.3f}) "
                f"| 21相位 top30={p21['rel_ann']:+.4f}(IR {p21['ir']:.2f},MDD {p21['rel_mdd']:.3f})"
            )

        # 对核心候选补 realistic 严格约束 (base_w5, prism_vq_mix + 各 r3 臂 tot/exp/alp)
        for nm, sc in pool_cands.items():
            if nm == "base_d1":
                continue
            bt_real[pool]["full"][nm] = _run_bt(sc, args.out_dir / "bt_real" / pool / "full" / nm, pool, m, "2016-01-04", "realistic", False)
            bt_real[pool]["from2020"][nm] = _run_bt(sc, args.out_dir / "bt_real" / pool / "from2020" / nm, pool, m, "2020-01-01", "realistic", False)

    # 3. 构造组合融合试探 (d1_apt+w5_apt, w5_apt+w5_a158, 最佳 APT + PRISM_VQ_MIX)
    blend_res: dict[str, Any] = {}
    combos = []
    if "r3_d1_apt__exp" in candidates and "r3_w5_apt__tot" in candidates:
        combos.append(("d1_exp+w5_tot", candidates["r3_d1_apt__exp"], candidates["r3_w5_apt__tot"]))
    if "r3_w5_apt__tot" in candidates and "r3_w5_a158__tot" in candidates:
        combos.append(("w5_6ch+w5_a158_tot", candidates["r3_w5_apt__tot"], candidates["r3_w5_a158__tot"]))
    if "r3_w5_apt__exp" in candidates and "r3_w5_a158__exp" in candidates:
        combos.append(("w5_6ch+w5_a158_exp", candidates["r3_w5_apt__exp"], candidates["r3_w5_a158__exp"]))
    if "r3_w5_a158__tot" in candidates and "base_w5" in candidates:
        combos.append(("base_w5+w5_a158_tot", candidates["base_w5"], candidates["r3_w5_a158__tot"]))

    for pool in ("all_market", "hs300", "csi500", "csi1000"):
        blend_res[pool] = {}
        m = masks[pool]
        pool_combos = list(combos)
        if "r3_w5_a158__tot" in candidates:
            pool_combos.append(("w5_a158_tot+prism", candidates["r3_w5_a158__tot"], prism_map[pool]))
        if "r3_w5_apt__tot" in candidates:
            pool_combos.append(("w5_apt_tot+prism", candidates["r3_w5_apt__tot"], prism_map[pool]))
        for cname, sa, sb in pool_combos:
            ok = sa.notna() & sb.notna()
            if m is not None:
                ok = ok & m
            sc_b = (sa.where(ok).rank(axis=1, pct=True) + sb.where(ok).rank(axis=1, pct=True)) / 2.0
            blend_res[pool][cname] = {
                "opt_full": _run_bt(sc_b, args.out_dir / "bt_blend" / pool / "opt_full" / cname, pool, m, "2016-01-04", "optimistic", False),
                "opt_2020": _run_bt(sc_b, args.out_dir / "bt_blend" / pool / "opt_2020" / cname, pool, m, "2020-01-01", "optimistic", False),
                "ph21_2020": _run_bt(sc_b, args.out_dir / "bt_blend" / pool / "ph21_2020" / cname, pool, m, "2020-01-01", "optimistic", True),
                "real_2020": _run_bt(sc_b, args.out_dir / "bt_blend" / pool / "real_2020" / cname, pool, m, "2020-01-01", "realistic", False),
            }
            p21 = blend_res[pool][cname]["ph21_2020"]["top30"]
            _log(f"  [BLEND {pool:10s}] {cname:20s} | 21相位 top30={p21['rel_ann']:+.4f}(IR {p21['ir']:.2f},MDD {p21['rel_mdd']:.3f})")

    # 4. 全市场 Barra CNE5 风格秩相关 & 候选间秩相关
    _log("计算全市场 Barra CNE5 风格相关与候选间相关性...")
    b_mats = {b: _drop_ann(_loader(f"mkt_cn_eq_stock_barra_cne5_1d_{b}")).reindex(index=ref_idx, columns=ref_cols) for b in BARRA}
    barra_out: dict[str, dict[str, float]] = {}
    for nm, sc in {**candidates, "prism_vq_mix": prism_map["all_market"]}.items():
        row = {}
        for b, bm in b_mats.items():
            vals = []
            for dt in me_dates:
                s, bv = sc.loc[dt], bm.loc[dt]
                ok = s.notna() & bv.notna()
                if int(ok.sum()) >= 50:
                    vals.append(float(s[ok].corr(bv[ok], method="spearman")))
            row[b] = round(float(np.mean(vals)), 3)
        barra_out[nm] = row

    corr_vs_prism: dict[str, dict[str, float]] = {}
    for pool in ("all_market", "hs300", "csi500", "csi1000"):
        corr_vs_prism[pool] = {}
        m = masks[pool]
        pm = prism_map[pool]
        for nm, sc in candidates.items():
            vals = []
            for dt in me_dates:
                sa, sb = sc.loc[dt], pm.loc[dt]
                ok = sa.notna() & sb.notna()
                if m is not None:
                    ok = ok & m.loc[dt]
                if int(ok.sum()) >= 30:
                    vals.append(float(sa[ok].corr(sb[ok], method="spearman")))
            corr_vs_prism[pool][nm] = round(float(np.mean(vals)), 4)

    out_obj = {
        "model_ic": model_ic,
        "industry_concentration": ind_conc,
        "bt_optimistic": bt_opt,
        "bt_phases21_2020": bt_ph21,
        "bt_realistic": bt_real,
        "blends": blend_res,
        "barra_all_market": barra_out,
        "corr_vs_prism": corr_vs_prism,
    }
    out_p = args.out_dir / "r3_apt_report.json"
    out_p.write_text(json.dumps(out_obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    _log(f"✅ r3 评测报告已落盘 -> {out_p}")


if __name__ == "__main__":
    main()

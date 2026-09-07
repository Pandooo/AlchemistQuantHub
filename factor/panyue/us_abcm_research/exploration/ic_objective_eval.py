#!/usr/bin/env python3
"""树目标函数消融评估 (SPEC 0.4.7): regression(cs_zscore) vs cs_rank 回归 vs rank_xendcg vs lambdarank。

用户 2026-09-06: "如果树模型训练目标改为 IC 而不是收益率, 会不会改善因子的 IC 稳定性、累计收益单调性和多头收益? 快做实验来验证!"

三项指标, 每项都按相位稳健口径:
  ① 逐日 rank IC (因子 T vs T+1→T+21 收益): 均值 / IC>0 概率 / ICIR (mean/std)   —— 与相位无关
  ② 十分组单调性: 4 个 20 日相位 + 月末 的 Spearman(组序, 组累计收益) 均值与最小
  ③ Top20 多头超额: 5 相位 均值 / 最小 / 月末 (对 ^IXIC / ^SP500TR, 日历年化)
被评对象: 每个目标的 短树 / 长树 单独, 以及 raw.9 + 短.1, raw.9 + 长.1。
"""
from __future__ import annotations
import argparse, sys, warnings
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import rankdata, spearmanr
sys.path.insert(0, str(Path(__file__).resolve().parent))
import blend_sweep as B, ensemble_group_backtest as E, index_domain_backtest as IDB, multi_universe_backtest as MU, multi_universe_daily as D
from gild_vs_fmp_backtest import _wide
O = Path("factor/panyue/us_abcm_research/rounds/r3/stage2_tree")
H = 20
VARIANTS = {"regression(基线)": ("tree_score_all_market_cs_zscore_h20_agg64_h20_L31.parquet", "tree_score_all_market_cs_zscore_h20_agg64_long_y1.parquet"),
            "cs_rank 回归": ("tree_score_all_market_cs_rank_h20_abl_icrank_short.parquet", "tree_score_all_market_cs_rank_h20_abl_icrank_long.parquet"),
            "rank_xendcg": ("tree_score_all_market_cs_rank_h20_abl_xendcg_short.parquet", "tree_score_all_market_cs_rank_h20_abl_xendcg_long.parquet"),
            "lambdarank": ("tree_score_all_market_cs_rank_h20_abl_lambdarank_short.parquet", "tree_score_all_market_cs_rank_h20_abl_lambdarank_long.parquet")}
POOLS_IC = ("all_market", "sp500", "value")
BENCH = {"all_market": "^IXIC", "sp500": "^SP500TR"}


def rank_ic(a, b):
    ra, rb = rankdata(a), rankdata(b); ra -= ra.mean(); rb -= rb.mean(); d = np.sqrt((ra * ra).sum() * (rb * rb).sum())
    return (ra * rb).sum() / d if d > 0 else np.nan


def cal_ann(nav):
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25; return float(nav.iloc[-1] ** (1 / yrs) - 1)


def main():
    warnings.filterwarnings("ignore")
    ap = argparse.ArgumentParser(); ap.add_argument("--output", default=str(O / "ic_objective_eval.parquet")); a = ap.parse_args()
    import torch
    E.GROUP_COUNT, E.LEG_SIZE = 10, 20
    pack = torch.load(E.PACK_PATH, map_location="cpu", weights_only=False)
    dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize(); symbols = np.asarray(pack["symbols"]).astype(str)
    close = (_wide(E.MDL_CLOSE).reindex(index=dates, columns=symbols).to_numpy(dtype="float64") * _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols).to_numpy(dtype="float64"))
    raw, _ = E.load_ensemble_scores(); idx = raw.index; RW = B.rank_pct(raw.reindex(columns=symbols))
    masks = MU.build_masks(dates, symbols); masks["all_market"] = (np.ones((len(dates), len(symbols)), bool), {})
    pos = dates.get_indexer(idx); sig_me = D.month_end_signals(pd.DatetimeIndex(idx), dates)
    phases = {"月末": sig_me} | {f"+{o}": pos[o::20][pos[o::20] + 1 < len(dates)] for o in (0, 5, 10, 15)}
    bcache = {}

    def daily_ic(S, pool):
        mask = masks[pool][0]; ics = []
        for i, t in enumerate(pos):
            if t + 1 + H >= len(dates): break
            s = S[i]; fwd = close[t + 1 + H] / close[t + 1] - 1
            ok = np.isfinite(s) & mask[t] & np.isfinite(fwd) & np.isfinite(close[t + 1]) & (close[t + 1] > 0)
            if ok.sum() >= 30: ics.append(rank_ic(s[ok], fwd[ok]))
        ics = np.array(ics); return ics.mean(), (ics > 0).mean(), ics.mean() / ics.std()

    def phase_stats(S, pool):
        sc = pd.DataFrame(S, index=idx, columns=symbols); mask = masks[pool][0]; rhos = []; exs = {}
        for ph, sig in phases.items():
            sub = sc.loc[dates[sig]]; m = pd.DataFrame(mask, index=dates, columns=symbols).loc[dates[sig]].to_numpy()
            r = E.simulate(sub.where(m), dates, symbols, close, step=1)
            g = ((1 + r["group_returns"]).prod() - 1).to_numpy(); rhos.append(spearmanr(range(10), g).correlation)
            if pool in BENCH:
                ln = r["ls_nav"]["long"]; key = (BENCH[pool], ph)
                if key not in bcache: bcache[key] = (1 + IDB.index_returns(BENCH[pool], ln.index)[0].fillna(0)).cumprod()
                exs[ph] = (cal_ann(ln) - cal_ann(bcache[key])) * 100
        return np.mean(rhos), np.min(rhos), exs

    def load(f):
        p = O / f
        if not p.is_file(): return None
        d = pd.read_parquet(p); d.index = pd.DatetimeIndex(pd.to_datetime(d.index)).normalize(); return B.rank_pct(d.reindex(index=idx, columns=symbols))

    rows = []
    print(f"{'对象':30s} | {'全市场 IC/胜率/ICIR':>22s} | {'S&P IC/胜率/ICIR':>20s} | {'价值 IC/胜率':>12s} | {'ρ均/最小 全市':>12s} {'ρ均/最小 S&P':>12s} | {'Top20 全市 均/最小/月末':>22s} {'S&P 均/最小/月末':>18s}")
    for name, (fs, fl) in VARIANTS.items():
        S, L = load(fs), load(fl)
        objs = []
        if S is not None: objs += [(f"{name} 短树单独", S), (f"{name} raw.9+短.1", B.blend([RW, S], (0.9, 0.1)))]
        if L is not None: objs += [(f"{name} 长树单独", L), (f"{name} raw.9+长.1", B.blend([RW, L], (0.9, 0.1)))]
        if not objs: print(f"  ✗ {name}: 树文件缺失"); continue
        for label, sc in objs:
            r = {"object": label}
            for pool in POOLS_IC:
                m_, h_, ir_ = daily_ic(sc, pool); r.update({f"{pool}_ic": m_, f"{pool}_hit": h_, f"{pool}_icir": ir_})
            for pool in ("all_market", "sp500"):
                rm, rmin, exs = phase_stats(sc, pool); r.update({f"{pool}_rho_mean": rm, f"{pool}_rho_min": rmin})
                p4 = [exs[f"+{o}"] for o in (0, 5, 10, 15)]; r.update({f"{pool}_ex_p4mean": np.mean(p4), f"{pool}_ex_min": min(p4), f"{pool}_ex_me": exs["月末"]})
            rows.append(r)
            print(f"{label:30s} | {r['all_market_ic']:+.3f} {r['all_market_hit']:5.1%} {r['all_market_icir']:5.2f} | {r['sp500_ic']:+.3f} {r['sp500_hit']:5.1%} {r['sp500_icir']:5.2f} | {r['value_ic']:+.3f} {r['value_hit']:5.1%} | "
                  f"{r['all_market_rho_mean']:+.2f}/{r['all_market_rho_min']:+.2f}  {r['sp500_rho_mean']:+.2f}/{r['sp500_rho_min']:+.2f} | {r['all_market_ex_p4mean']:+5.1f}/{r['all_market_ex_min']:+5.1f}/{r['all_market_ex_me']:+5.1f}  {r['sp500_ex_p4mean']:+5.1f}/{r['sp500_ex_min']:+5.1f}/{r['sp500_ex_me']:+5.1f}", flush=True)
    r = {"object": "weekly raw 单独"}
    for pool in POOLS_IC:
        m_, h_, ir_ = daily_ic(RW, pool); r.update({f"{pool}_ic": m_, f"{pool}_hit": h_, f"{pool}_icir": ir_})
    for pool in ("all_market", "sp500"):
        rm, rmin, exs = phase_stats(RW, pool); p4 = [exs[f"+{o}"] for o in (0, 5, 10, 15)]
        r.update({f"{pool}_rho_mean": rm, f"{pool}_rho_min": rmin, f"{pool}_ex_p4mean": np.mean(p4), f"{pool}_ex_min": min(p4), f"{pool}_ex_me": exs["月末"]})
    rows.append(r)
    print(f"{'weekly raw 单独':30s} | {r['all_market_ic']:+.3f} {r['all_market_hit']:5.1%} {r['all_market_icir']:5.2f} | {r['sp500_ic']:+.3f} {r['sp500_hit']:5.1%} {r['sp500_icir']:5.2f} | {r['value_ic']:+.3f} {r['value_hit']:5.1%} | "
          f"{r['all_market_rho_mean']:+.2f}/{r['all_market_rho_min']:+.2f}  {r['sp500_rho_mean']:+.2f}/{r['sp500_rho_min']:+.2f} | {r['all_market_ex_p4mean']:+5.1f}/{r['all_market_ex_min']:+5.1f}/{r['all_market_ex_me']:+5.1f}  {r['sp500_ex_p4mean']:+5.1f}/{r['sp500_ex_min']:+5.1f}/{r['sp500_ex_me']:+5.1f}")
    pd.DataFrame(rows).to_parquet(a.output); print(f"写出 {a.output}")


if __name__ == "__main__":
    raise SystemExit(main())

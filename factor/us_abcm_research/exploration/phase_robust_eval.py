#!/usr/bin/env python3
"""相位稳健评估 (SPEC 0.4.6): 每个候选合成分数在 月末相位 + 4 个 20 日相位 (起点偏移 0/5/10/15) 下的两域超额。

背景 (2026-09-05 实测): 同一份分数, 20 日步长只改起点偏移, S&P 超额 +11.4 / −2.4 / +3.8 / +4.4, 月末 +0.8;
此前所有选点都在偏移 0 这一个相位上做, S&P 的"稳定超额"是相位假象。此后选配置以
  月末超额 (用户口径) + 4 相位均值 + 4 相位最差 三者同看, 单相位数字不再作依据。
年化按日历跨度 (E.simulate 的 periods_per_year 对稀疏日期不适用)。
"""
from __future__ import annotations
import argparse, json, sys, warnings
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import blend_sweep as B, ensemble_group_backtest as E, index_domain_backtest as IDB, multi_universe_daily as D
from gild_vs_fmp_backtest import _wide
O = Path("factor/panyue/us_abcm_research/rounds/r3/stage2_tree")
TREE = {  # tag → (short file, long file)
    "pooled96": ("tree_score_all_market_cs_zscore_h20_pooled_h20_L31.parquet", "tree_score_all_market_cs_zscore_h20_pooled_long_y1.parquet"),
    "xpath": ("tree_score_all_market_cs_zscore_h20_xpath_h20_L31.parquet", "tree_score_all_market_cs_zscore_h20_xpath_long_y1.parquet"),
    "base64": ("tree_score_all_market_cs_zscore_h20_agg64_h20_L31.parquet", "tree_score_all_market_cs_zscore_h20_agg64_long_y1.parquet"),
    "alpha96": ("tree_score_all_market_cs_zscore_h20_abl_alpha96_short.parquet", "tree_score_all_market_cs_zscore_h20_abl_alpha96_long.parquet"),
    "risk96": (None, "tree_score_all_market_cs_zscore_h20_risk96_long_y1.parquet"),
}
def abl(tag): return (f"tree_score_all_market_cs_zscore_h20_abl_{tag}_short.parquet", f"tree_score_all_market_cs_zscore_h20_abl_{tag}_long.parquet")
CANDS = [  # name, (w_raw, w_short, w_long), short_tag, long_tag
    ("weekly raw 单独", (1, 0, 0), "xpath", "xpath"),
    ("raw.9 + xpath长.1 (0.4.4 现行)", (0.9, 0, 0.1), "xpath", "xpath"),
    ("raw.9 + xpath短.1", (0.9, 0.1, 0), "xpath", "xpath"),
    ("raw.9 + pooled96长.1", (0.9, 0, 0.1), "pooled96", "pooled96"),
    ("raw.9 + pooled96短.1", (0.9, 0.1, 0), "pooled96", "pooled96"),
    ("raw.9 + α96短.1", (0.9, 0.1, 0), "alpha96", "alpha96"),
    ("raw.9 + α96短.05 + xpath长.05", (0.9, 0.05, 0.05), "alpha96", "xpath"),
    ("raw.85 + α96短.05 + xpath长.10", (0.85, 0.05, 0.10), "alpha96", "xpath"),
    ("raw.9 + base64长.1", (0.9, 0, 0.1), "base64", "base64"),
    ("raw.9 + L15短.1", (0.9, 0.1, 0), "L15", "L15"),
    ("raw.9 + L15长.1", (0.9, 0, 0.1), "L15", "L15"),
    ("raw.8 + xpath长.2", (0.8, 0, 0.2), "xpath", "xpath"),
    ("raw.95 + xpath长.05", (0.95, 0, 0.05), "xpath", "xpath"),
]
def cal_ann(nav): yrs = (nav.index[-1] - nav.index[0]).days / 365.25; return float(nav.iloc[-1] ** (1 / yrs) - 1)
def main():
    warnings.filterwarnings("ignore")
    ap = argparse.ArgumentParser(); ap.add_argument("--output", default=str(O / "phase_robust_eval.parquet")); ap.add_argument("--extra", default="", help="逗号分隔 abl 变体名, 各加 短.1 / 长.1 两候选")
    a = ap.parse_args()
    import torch
    E.GROUP_COUNT, E.LEG_SIZE = 10, 20
    pack = torch.load(E.PACK_PATH, map_location="cpu", weights_only=False)
    dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize(); symbols = np.asarray(pack["symbols"]).astype(str)
    close = (_wide(E.MDL_CLOSE).reindex(index=dates, columns=symbols).to_numpy(dtype="float64") * _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols).to_numpy(dtype="float64"))
    raw, _ = E.load_ensemble_scores(); idx = raw.index; RW = B.rank_pct(raw.reindex(columns=symbols))
    cache = {}
    def tree(tag, which):
        f = (TREE[tag] if tag in TREE else abl(tag))[0 if which == "short" else 1]
        if f is None: return np.full(RW.shape, np.nan)
        if f not in cache:
            d = pd.read_parquet(O / f); d.index = pd.DatetimeIndex(pd.to_datetime(d.index)).normalize(); cache[f] = B.rank_pct(d.reindex(index=idx, columns=symbols))
        return cache[f]
    sp_mask, _ = IDB.membership_mask(IDB.sp500_snapshots(), dates, symbols)
    spm = pd.DataFrame(sp_mask, index=dates, columns=symbols).reindex(index=idx)
    me = dates[D.month_end_signals(pd.DatetimeIndex(idx), dates)]
    phases = {"月末": (me, None)} | {f"20d+{o}": (None, o) for o in (0, 5, 10, 15)}
    bench_cache = {}
    def excess(sc_full, dom, bench, ph):
        sub_dates, off = phases[ph]
        sc = sc_full.loc[sub_dates] if sub_dates is not None else sc_full.iloc[off::20]
        m = (spm.loc[sub_dates] if sub_dates is not None else spm.iloc[off::20]) if dom == "sp500" else None
        r = E.simulate(sc.where(m.to_numpy()) if m is not None else sc, dates, symbols, close, step=1)
        ln = r["ls_nav"]["long"]; key = (bench, ph)
        if key not in bench_cache: bench_cache[key] = (1 + IDB.index_returns(bench, ln.index)[0].fillna(0)).cumprod()
        return cal_ann(ln) - cal_ann(bench_cache[key])
    cands = list(CANDS) + [c for t in filter(None, a.extra.split(",")) for c in ((f"raw.9 + {t}短.1", (0.9, 0.1, 0), t, t), (f"raw.9 + {t}长.1", (0.9, 0, 0.1), t, t))]
    rows = []
    print(f"{'候选':34s} | {'S&P 月末':>8s} {'S&P 4相位均':>9s} {'最差':>6s} | {'全市场 月末':>9s} {'4相位均':>7s} {'最差':>6s}")
    for name, w, st, lt in cands:
        sc = pd.DataFrame(B.blend([RW, tree(st, "short"), tree(lt, "long")], w), index=idx, columns=symbols)
        r = {"candidate": name, "w": str(w), "short": st, "long": lt}
        for dom, bench in (("sp500", "^SP500TR"), ("all_market", "^IXIC")):
            vals = {ph: excess(sc, dom, bench, ph) * 100 for ph in phases}
            r.update({f"{dom}_{ph}": v for ph, v in vals.items()})
            p4 = [vals[f"20d+{o}"] for o in (0, 5, 10, 15)]
            r[f"{dom}_p4_mean"] = float(np.mean(p4)); r[f"{dom}_p4_min"] = float(np.min(p4))
        rows.append(r)
        print(f"{name:34s} | {r['sp500_月末']:+8.2f} {r['sp500_p4_mean']:+9.2f} {r['sp500_p4_min']:+6.1f} | {r['all_market_月末']:+9.2f} {r['all_market_p4_mean']:+7.2f} {r['all_market_p4_min']:+6.1f}", flush=True)
    pd.DataFrame(rows).to_parquet(a.output); print(f"写出 {a.output}")
if __name__ == "__main__": raise SystemExit(main())

"""Compute benchmark NAV: remote_hy_scores_v3 / CSI300 / monthly / top30 EW / T+1 / 千1.5.

用作 web 对比基准 (替代 000300 指数): 每月末按 remote_hy_scores_v3 在沪深300 成分内排序,
取 top30 等权, 次交易日 T+1 close 调仓, 单边千1.5 费率 (与 r12 策略同口径)。

Output: rounds/r12/results/benchmark_hyv3_top30_ew.csv  (date, nav)
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parents[1] / "rounds" / "r12" / "results" / "benchmark_hyv3_top30_ew.csv"
START, END = "2020-01-01", "2026-06-12"
TOPN, COST = 30, 0.0015


def _to_obid(c: str) -> str:
    return c.replace(".SZ", ".XSHE").replace(".SH", ".XSHG")


def main():
    v3 = pd.read_parquet(ROOT / ".data/factor/result/other/remote_hy_scores_v3/score.parquet")
    if isinstance(v3.index, pd.MultiIndex):
        v3 = v3.droplevel(0)
    v3.index = pd.DatetimeIndex(v3.index)

    close = pd.read_parquet(ROOT / ".data/matrix/ricequant_cn_eq_stock_quote_1d_close_adj.parquet")
    if isinstance(close.index, pd.MultiIndex):
        close = close.droplevel(0)
    close.columns = [_to_obid(c) for c in close.columns]
    close.index = pd.DatetimeIndex(close.index)
    close = close.loc[(close.index >= START) & (close.index <= END)].sort_index()

    mem = pd.read_parquet(ROOT / ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member.parquet")
    if isinstance(mem.index, pd.MultiIndex):
        mem = mem.droplevel(0)
    mem.columns = [_to_obid(c) for c in mem.columns]
    mem.index = pd.DatetimeIndex(mem.index)

    dates = close.index
    rets = close.pct_change()

    # month-end trading days within window
    me_all = pd.Series(dates, index=dates).groupby(dates.to_period("M")).last()
    month_ends = [pd.Timestamp(d) for d in me_all.values]

    def _members(T):
        if T in mem.index:
            row = mem.loc[T]
        else:
            earlier = mem.index[mem.index <= T]
            if len(earlier) == 0:
                return None
            row = mem.loc[earlier[-1]]
        return set(row[row == 1.0].index)

    def _v3_row(T):
        if T in v3.index:
            return v3.loc[T]
        earlier = v3.index[v3.index <= T]
        return v3.loc[earlier[-1]] if len(earlier) else None

    def _next_td(T):
        later = dates[dates > T]
        return later[0] if len(later) else None

    # signal at month-end T → execute (set target) at T+1 close
    exec_targets: dict[pd.Timestamp, pd.Series] = {}
    for T in month_ends:
        csi = _members(T)
        vrow = _v3_row(T)
        if not csi or vrow is None:
            continue
        vsub = vrow.reindex(list(csi)).dropna()
        if vsub.empty:
            continue
        top = vsub.nlargest(min(TOPN, len(vsub))).index
        ed = _next_td(T)
        if ed is not None:
            exec_targets[ed] = pd.Series(1.0 / len(top), index=list(top))

    # daily simulation: drift held weights, rebalance to target at exec days (pay fee on turnover)
    nav, cur_w = 1.0, pd.Series(dtype=float)
    out = {}
    for i, d in enumerate(dates):
        if i > 0 and len(cur_w):
            r = rets.loc[d].reindex(cur_w.index).fillna(0.0)
            nav *= 1.0 + float((cur_w * r).sum())
            cur_w = cur_w * (1.0 + r)
            s = cur_w.sum()
            if s > 0:
                cur_w = cur_w / s
        if d in exec_targets:
            tgt = exec_targets[d]
            allk = cur_w.index.union(tgt.index)
            cw = cur_w.reindex(allk).fillna(0.0)
            tw = tgt.reindex(allk).fillna(0.0)
            turnover = float((tw - cw).abs().sum())
            nav *= 1.0 - turnover * COST
            cur_w = tgt.copy()
        out[d] = nav

    bench = pd.Series(out).sort_index()
    bench = bench / bench.iloc[0]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame({"date": bench.index.strftime("%Y-%m-%d"), "nav": bench.values})
    df.to_csv(OUT, index=False)
    ann = bench.iloc[-1] ** (252 / max(len(bench) - 1, 1)) - 1
    mdd = (bench / bench.cummax() - 1).min()
    print(f"saved {OUT.name}: {len(bench)} days, {df['date'].iloc[0]}~{df['date'].iloc[-1]}")
    print(f"  末值={bench.iloc[-1]:.4f}  年化={ann*100:.2f}%  最大回撤={mdd*100:.2f}%")


if __name__ == "__main__":
    main()

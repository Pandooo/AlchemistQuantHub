"""事后加的对照 (SPEC E1): 只按成交额选股, 不用任何营业部信息 —— 检验策略的超额是不是只来自「成交额大的股票」。

营业部「持仓」= 近 W 日估计净买入金额 = (强度_买 − 强度_卖) × 成交额 加总, 权重里天然带着成交额。
这里把强度全部去掉: 每个月末取沪深300 当期成分里近 W 个交易日成交额加总最大的前 M 只, 按成交额加权 (与策略的取前 M 只、按金额归一化同一做法)。
调仓日程、成交、费率与 branch_strategy.py 完全相同。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 strategy/panyue/active/lhb_branch_follow/exploration/turnover_control.py
产出: rounds/r1/nav_ctrl.parquet (列 TO_W{W}_M{M}), rounds/r1/turnover_ctrl.parquet
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
warnings.filterwarnings("ignore")
import branch_strategy as B  # noqa: E402


def main() -> None:
    from quant_core.lightbacktest.engine import LightBacktestConfig, PortfolioSchedule, run_lightbacktest
    from quant_core.lightbacktest.panels import load_market_panels
    from quant_core.matrix import MatrixAdapter
    ad = MatrixAdapter()
    br = pd.read_parquet(B.SRC / "branches.parquet").set_index("编号")
    days = pd.to_datetime(pd.read_parquet(B.SRC / f"strength_{br.index[0]}_buy.parquet", columns=["000001.XSHE"]).index)
    lo, hi = str(days[0].date()), str(days[-1].date())
    mem = B.wide(ad, "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member", lo, hi).reindex(days).fillna(0)
    cols = mem.columns[(mem > 0).any(axis=0)]
    mem = mem[cols].to_numpy() > 0
    to = np.nan_to_num(B.wide(ad, "ricequant_cn_eq_stock_quote_1d_total_turnover", lo, hi).reindex(index=days, columns=cols).to_numpy(dtype=float))
    D, C = to.shape
    me = pd.Series(np.arange(D), index=days).groupby(days.to_period("M")).last().to_numpy()
    me = me[me < D - 1]
    cs = np.cumsum(to, axis=0)
    scheds = []
    for W in B.WS:
        for M in (B.A_M, B.B_M):
            ev = []
            for t in me:
                if t + 1 < W:
                    continue
                x = cs[t] - (cs[t - W] if t - W >= 0 else 0.0)
                x = np.where(mem[t], x, 0.0)
                keep = np.argsort(-x)[:M]
                w = np.zeros(C); w[keep] = x[keep]; w = w / w.sum()
                ev.append((days[t + 1], {cols[j]: float(w[j]) for j in np.flatnonzero(w > 0)}))
            scheds.append(PortfolioSchedule(label=f"TO_W{W}_M{M}", events=ev))
    panels = load_market_panels(symbols=list(cols), start=lo, end=hi)
    res = run_lightbacktest(panels, scheds, LightBacktestConfig())
    res.nav.reindex(days).to_parquet(B.RD / "nav_ctrl.parquet")
    res.turnover.reindex(days).to_parquet(B.RD / "turnover_ctrl.parquet")
    print("完成:", list(res.nav.columns))


if __name__ == "__main__":
    main()

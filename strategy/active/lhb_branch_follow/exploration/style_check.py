"""风格检查 (SPEC §4.5 补充, 结果出来后加): 策略持仓在沪深300 内的风格位置 + 几个简单风格组合作对照。

风格 (每个月末在当期沪深300 成分内算分位, 0 = 最低 / 1 = 最高): 流通市值、近 20 日换手率、近 20 日涨幅、近 60 日日收益波动。
简单风格组合 (每月末沪深300 内取前 20 只等权, 次日收盘调仓, 同一引擎同一费率): 换手最高 / 涨幅最高 / 波动最高 / 市值最小。
从项目根运行: PYTHONPATH=$PWD .venv/bin/python3 strategy/panyue/active/lhb_branch_follow/exploration/style_check.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
import branch_strategy as BS  # noqa: E402

RD = BS.RD


def main() -> None:
    from quant_core.lightbacktest.engine import LightBacktestConfig, PortfolioSchedule, run_lightbacktest
    from quant_core.lightbacktest.panels import load_market_panels
    from quant_core.matrix import MatrixAdapter
    ad = MatrixAdapter()
    nav = pd.read_parquet(RD / "nav.parquet")
    days = nav.index
    lo, hi = "2022-10-01", str(days[-1].date())
    mem = BS.wide(ad, "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member", str(days[0].date()), hi).reindex(days).fillna(0)
    cols = mem.columns[(mem > 0).any(axis=0)]
    memv = mem[cols].to_numpy() > 0
    g = lambda n: BS.wide(ad, n, lo, hi).reindex(columns=cols)   # noqa: E731
    close, adj = g("ricequant_cn_eq_stock_quote_1d_close"), g("ricequant_cn_eq_stock_quote_1d_adj_factor")
    px = close * adj
    ret = px.pct_change()
    feats = {"流通市值": (g("ricequant_cn_eq_stock_shares_1d_circulation_a").ffill() * close),
             "近20日换手率": g("ricequant_cn_eq_stock_turnover_1d_today").rolling(20, min_periods=15).mean(),
             "近20日涨幅": px / px.shift(20) - 1, "近60日波动": ret.rolling(60, min_periods=40).std()}
    feats = {k: v.reindex(days).to_numpy() for k, v in feats.items()}
    me = pd.Series(np.arange(len(days)), index=days).groupby(days.to_period("M")).last().to_numpy()
    me = me[me < len(days) - 1]
    # 简单风格组合
    styles = {"换手最高20": ("近20日换手率", -1), "涨幅最高20": ("近20日涨幅", -1), "波动最高20": ("近60日波动", -1), "市值最小20": ("流通市值", 1)}
    scheds = []
    for lab, (f, sgn) in styles.items():
        ev = []
        for t in me:
            v = np.where(memv[t], feats[f][t], np.nan)
            ok = np.flatnonzero(np.isfinite(v))
            pick = ok[np.argsort(sgn * v[ok])[:20]]
            ev.append((days[t + 1], {cols[j]: 1 / 20 for j in pick}))
        scheds.append(PortfolioSchedule(label=lab, events=ev))
    panels = load_market_panels(symbols=list(cols), start=str(days[0].date()), end=hi)
    res = run_lightbacktest(panels, scheds, LightBacktestConfig())
    snav = res.nav.reindex(days)
    snav.to_parquet(RD / "style_nav.parquet")
    # 策略持仓的风格分位: 从 picks 重建太绕, 直接用各策略组合的逐日持仓不可得 → 用「月末目标权重」重算
    # 重新跑一次选股逻辑代价小, 这里改为读 branch_strategy 落下的目标权重
    tw = pd.read_parquet(RD / "target_weights.parquet")
    rows = []
    for k, gk in tw.groupby("组合"):
        for f in feats:
            vals = []
            for t, gt in gk.groupby("t"):
                v = np.where(memv[t], feats[f][t], np.nan)
                rk = pd.Series(v).rank(pct=True).to_numpy()
                j = gt["j"].to_numpy(); w = gt["w"].to_numpy()
                ok = np.isfinite(rk[j])
                if ok.any():
                    vals.append(float((rk[j][ok] * w[ok]).sum() / w[ok].sum()))
            rows.append({"组合": k, "风格": f, "平均分位": float(np.mean(vals))})
    pd.DataFrame(rows).pivot(index="组合", columns="风格", values="平均分位").to_csv(RD / "style_position.csv")
    start = json.load(open(RD / "start.json"))
    b = nav["HS300_INDEX"].pct_change()
    out = []
    for lab in snav.columns:
        for win, lo_ in (("2024-03 起", "2024-03-01"),):
            r = snav[lab].pct_change()[days > lo_]
            out.append({"组合": lab, "区间": win, **BS.stats(r, b[days > lo_])})
    y = []
    for lab in snav.columns:
        r = snav[lab].pct_change()[days > "2023-02-01"]
        for yr, gr in r.groupby(r.index.year):
            y.append({"组合": lab, "年": yr, **BS.stats(gr, b.reindex(gr.index))})
    pd.DataFrame(out).to_csv(RD / "style_metrics.csv", index=False)
    pd.DataFrame(y).to_csv(RD / "style_yearly.csv", index=False)
    print("ok")


if __name__ == "__main__":
    main()

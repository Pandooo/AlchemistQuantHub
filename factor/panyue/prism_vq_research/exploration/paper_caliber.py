"""原文口径对账 (SPEC.7.2.2, 偏离 P13, 用户 2026-11-29 批准, 只作对账不作结论)。

原文依据 (PDF 页码):
- p5 §5.1: TopK-DropN, K=30, N=5; 交易成本 "5 bp at open, 15 bp at close" (买 5、卖 15)
- p14 附录 C.2: g_t = log(1 + Σ w·y) 已扣成本; AR = exp(252·E[g]) − 1; SR = √252·E[g]/std(g); MDD 按财富
- p14 附录 D: 组合用 Qlib TopkDropoutStrategy 评估; 算法 D.1 (每日最多换 N 只, 等权)
- p14 附录 E: 所有回测为日度调仓
- p15 表 F.1: 沪深300 N=5 日均换手 0.3259
- 官方代码 utils/metric.py::calculate_table_metrics (仓库内无调用方): 读 'return' 与 'turnover' 两列,
  年化 = 均值 × 252, 波动 = 标准差 × √252 —— 与 Qlib 回测日报表 (report_normal) 列名一致;
  Qlib 日报表的 'return' 不含交易成本 (成本另列 'cost')。官方仓库没有组合回测代码与 Qlib 回测配置。

本脚本两种模拟:
1. qlib  —— 按 Qlib TopkDropoutStrategy + 交易所默认语义逐日记账:
   T 日打分 → T+1 收盘成交 (deal_price=close [假设: Qlib 官方基准配置]);
   先卖: 持仓与新候选合并排序后落在末 N 名的持仓全卖; 后买: 卖后现金 × 0.95 (risk_degree) 平分给新买入;
   老持仓不再平衡到等权 (随价格漂移); 涨跌幅 ≥ 9.5% 或停牌当日不能成交 (limit_threshold=0.095 [假设]);
   买 5 bp / 卖 15 bp; 忽略 100 股取整与 5 元最低佣金 (1 亿账户下可忽略)。
2. d1 —— 原文算法 D.1 字面: 每日卖分数最低的 5 只、补 5 只, 当日全部持仓等权; 成本只按换入换出计。

指标三套并列 (不判定作者用了哪一套):
- 原文式 C.5–C.7: 扣成本后日对数收益, AR = exp(252·均值) − 1
- 仓库函数 calculate_table_metrics 作用于 Qlib 日报表 'return' 列 (不含成本): 年化 = 均值 × 252
- Qlib risk_analysis 相对沪深300 超额 (扣成本): 均值 × 252, 信息比率
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

PROJECT = Path(__file__).resolve().parents[1]
BUY_COST, SELL_COST = 0.0005, 0.0015
K, N_DROP = 30, 5
RISK_DEGREE = 0.95
LIMIT = 0.095
WINDOWS = {"2022_2024": ("2022-01-01", "2024-12-31"), "2022_2025": ("2022-01-01", "2025-12-31"),
           "full": ("2022-01-01", "2099-12-31")}


def _flat(m: pd.DataFrame) -> pd.DataFrame:
    if isinstance(m.index, pd.MultiIndex):
        m = m.droplevel([n for n in m.index.names if n != "biz_date"])
    m.index = pd.to_datetime(m.index)
    return m


def load_market() -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    ad = MatrixAdapter()
    close = _flat(ad.get_matrix("ricequant_cn_eq_stock_quote_1d_close"))
    adj = _flat(ad.get_matrix("ricequant_cn_eq_stock_quote_1d_adj_factor"))
    vol = _flat(ad.get_matrix("ricequant_cn_eq_stock_quote_1d_volume"))
    px = (close * adj.reindex_like(close)).astype("float64")
    change = px.pct_change(fill_method=None)
    tradable = px.notna() & (vol.reindex_like(px) > 0) & (change.abs() < LIMIT)
    bench = _flat(ad.get_matrix("ricequant_cn_eq_index_quote_1d_close"))["000300.XSHG"]
    return px, tradable, bench


def simulate_qlib(scores: pd.DataFrame, px: pd.DataFrame, tradable: pd.DataFrame, bench: pd.Series,
                  start: str, end: str) -> pd.DataFrame:
    cal = px.index
    sig_dates = scores.index[(scores.index >= start) & (scores.index <= end)]
    value0 = 1e8
    cash, shares = value0, {}
    last_value = value0
    rows = []
    for t in sig_dates:
        pos = cal.searchsorted(t)
        if pos + 1 >= len(cal):
            break
        d = cal[pos + 1]                                      # 成交日 = T+1, 收盘价成交
        pred = scores.loc[t].dropna()
        held = list(shares)
        last = sorted(held, key=lambda c: (-pred[c]) if c in pred.index else np.inf)
        today = list(pred.drop(index=[c for c in held if c in pred.index]).sort_values(ascending=False)
                     .index[: N_DROP + K - len(last)])
        comb = sorted(set(last) | set(today), key=lambda c: (-pred[c]) if c in pred.index else np.inf)
        bottom = set(comb[-N_DROP:])
        sell = [c for c in last if c in bottom]
        buy = today[: len(sell) + K - len(last)]
        p = px.loc[d]
        ok = tradable.loc[d]
        cost = sold_val = bought_val = 0.0
        for c in held:                                         # 先卖
            if c in sell and bool(ok.get(c, False)):
                v = shares.pop(c) * p[c]
                cash += v * (1 - SELL_COST)
                cost += v * SELL_COST
                sold_val += v
        per = cash * RISK_DEGREE / len(buy) if buy else 0.0     # 后买: 卖后现金 × 0.95 平分
        for c in buy:
            if not bool(ok.get(c, False)) or not np.isfinite(p.get(c, np.nan)):
                continue
            shares[c] = shares.get(c, 0.0) + per / p[c]
            cash -= per * (1 + BUY_COST)
            cost += per * BUY_COST
            bought_val += per
        hv = sum(n * (p[c] if np.isfinite(p[c]) else px[c].loc[:d].dropna().iloc[-1]) for c, n in shares.items())
        value = cash + hv
        gross = (value - last_value + cost) / last_value       # Qlib 日报表 'return' (不含成本)
        b = bench.loc[d] / bench.loc[cal[pos]] - 1
        rows.append({"date": d, "return": gross, "cost": cost / last_value, "net": gross - cost / last_value,
                     "bench": b, "turnover": (sold_val + bought_val) / last_value, "n_hold": len(shares),
                     "cash_ratio": cash / value})
        last_value = value
    return pd.DataFrame(rows).set_index("date")


def simulate_d1(scores: pd.DataFrame, px: pd.DataFrame, bench: pd.Series, start: str, end: str) -> pd.DataFrame:
    """原文算法 D.1 字面 (等权, 成本只按换入换出); T 日打分 → T+1 收盘成交 → 赚 T+1 到 T+2。"""
    cal = px.index
    ret = px.pct_change(fill_method=None)
    held: list[str] = []
    rows = []
    for t in scores.index[(scores.index >= start) & (scores.index <= end)]:
        pos = cal.searchsorted(t)
        if pos + 2 >= len(cal):
            break
        s = scores.loc[t].dropna()
        h = [x for x in held if x in s.index]
        gone = len(held) - len(h)
        sell = list(s.loc[h].sort_values().index[:N_DROP]) if len(h) >= K else []
        keep = [x for x in h if x not in sell]
        buy = [x for x in s.sort_values(ascending=False).index[:K] if x not in keep][: max(0, K - len(keep))]
        new = keep + buy
        c = ((len(sell) + gone) * SELL_COST + len(buy) * BUY_COST) / K
        g = float(ret.loc[cal[pos + 2], new].fillna(0.0).mean())
        rows.append({"date": cal[pos + 2], "return": g, "cost": c, "net": g - c,
                     "bench": float(bench.loc[cal[pos + 2]] / bench.loc[cal[pos + 1]] - 1),
                     "turnover": (len(buy) + len(sell) + gone) / K, "n_hold": len(new)})
        held = new
    return pd.DataFrame(rows).set_index("date")


def metrics(d: pd.DataFrame) -> dict:
    g = np.log1p(d["net"])                                   # 原文式 C.4 (已扣成本)
    w = np.exp(g.cumsum())
    r = d["return"]                                          # 仓库函数读的 'return' 列 (不含成本)
    wr = np.exp(r.cumsum())
    ex = d["net"] - d["bench"]                               # Qlib excess_return_with_cost
    exc = ex.cumsum()
    return {
        "paper_AR": float(np.exp(252 * g.mean()) - 1), "paper_SR": float(np.sqrt(252) * g.mean() / g.std()),
        "paper_MDD": float((1 - w / w.cummax()).max()),
        "repo_fn_AR": float(r.mean() * 252), "repo_fn_SR": float(r.mean() / r.std() * np.sqrt(252)),
        "repo_fn_MDD": float(((wr - wr.cummax()) / wr.cummax()).min() * -1),
        "excess_AR": float(ex.mean() * 252), "excess_IR": float(np.sqrt(252) * ex.mean() / ex.std()),
        "excess_MDD": float((exc.cummax() - exc).max()),
        "cost_per_year": float(d["cost"].mean() * 252), "turnover": float(d["turnover"].mean()),
        "bench_AR": float(np.exp(252 * np.log1p(d["bench"]).mean()) - 1), "days": int(len(d)),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--round", default="r1")
    ap.add_argument("--variants", nargs="+", default=["jkp13", "rq10", "style6"])
    args = ap.parse_args(argv)
    px, tradable, bench = load_market()
    out = {}
    for v in args.variants:
        p = PROJECT / "rounds" / args.round / "preds" / v / "test_ensemble.parquet"
        if not p.exists():
            continue
        sc = pd.read_parquet(p).pivot(index="date", columns="symbol", values="pred").sort_index()
        res = {}
        for sim in ("qlib", "d1"):
            for label, (s, e) in WINDOWS.items():
                d = simulate_qlib(sc, px, tradable, bench, s, e) if sim == "qlib" else simulate_d1(sc, px, bench, s, e)
                res[f"{sim}_{label}"] = metrics(d)
                if label == "full":
                    d.to_parquet(p.with_name(f"paper_caliber_daily_{sim}.parquet"))
        out[v] = res
        q = res["qlib_2022_2024"]
        print(f"{v} qlib 2022-2024: paper_AR={q['paper_AR']:.3f} SR={q['paper_SR']:.2f} MDD={q['paper_MDD']:.3f} | "
              f"repo_fn_AR={q['repo_fn_AR']:.3f} SR={q['repo_fn_SR']:.2f} | excess={q['excess_AR']:.3f} IR={q['excess_IR']:.2f} "
              f"| cost/yr={q['cost_per_year']:.3f} turnover={q['turnover']:.3f}", flush=True)
    path = PROJECT / "rounds" / args.round / "paper_caliber_summary.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

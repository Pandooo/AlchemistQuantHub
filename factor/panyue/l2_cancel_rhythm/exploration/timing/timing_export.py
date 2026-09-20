"""择时章数据导出 (echarts 用): 指数、信号分子/分母/比值、滚动分位、分档、各档累计净值、逐年分档均值、8 组参数表、5/10/20 对比。"""
import sys, json, numpy as np, pandas as pd
sys.path.insert(0, ".")
src = open("logs/runs/timing_ratio.py").read().split("rows = []")[0]; exec(src)
ma = lambda x, n: x.rolling(n, min_periods=max(2, n // 2)).mean()
den = DEN["成交额(亿)"].replace(0, np.nan)
sig = (ma(num, 5) / ma(den, 5)).reindex(idx)
q = sig.rolling(WIN, min_periods=60).apply(lambda x: (x[:-1] < x[-1]).mean(), raw=True)
b = np.floor(q * K).clip(upper=K - 1)
pdates = pxi.index; n_px = len(pxi)
def trades(bb):
    out = {k: [] for k in range(K)}
    for k in range(K):
        last = None
        for d in bb.index[bb == k]:
            i = pos_of[d]
            if last is not None and i <= last + N_HOLD: continue
            r = hold_ret(d, N_HOLD)
            if np.isfinite(r): out[k].append((pdates[i + 1 + N_HOLD], float(r))); last = i
    return out
tr = trades(b)
nav = {}
for k in range(K):
    df = pd.DataFrame(tr[k], columns=["exit", "r"]).sort_values("exit"); nv = (1 + df.r).cumprod()
    nav[f"档{k}"] = [[d.strftime("%Y-%m-%d"), round(float(v), 4)] for d, v in zip(df.exit, nv)]
# 无条件参照
ref = []; i = pos_of[q.first_valid_index()]; i_end = pos_of[idx[-1]]
while i + 1 + N_HOLD <= i_end:
    r = hold_ret(pdates[i], N_HOLD)
    if np.isfinite(r): ref.append((pdates[i + 1 + N_HOLD], float(r)))
    i += N_HOLD + 1
df = pd.DataFrame(ref, columns=["exit", "r"]); nv = (1 + df.r).cumprod(); nav["无条件持有"] = [[d.strftime("%Y-%m-%d"), round(float(v), 4)] for d, v in zip(df.exit, nv)]
# 逐年分档均值 + ρ
yr_tbl = {}
for k in range(K):
    for d, r in tr[k]: yr_tbl.setdefault(str(d.year), {}).setdefault(k, []).append(r)
yrs = {}
for y, g in yr_tbl.items():
    m = [float(np.mean(g.get(k, [np.nan])) * 100) for k in range(K)]; n = [len(g.get(k, [])) for k in range(K)]
    rho = float(spearmanr(range(K), m).correlation) if all(len(g.get(k, [])) >= 3 for k in range(K)) else None
    yrs[y] = {"mean_pct": [round(x, 3) for x in m], "n": n, "rho": None if rho is None else round(rho, 2)}
allm = [float(np.mean([r for _, r in tr[k]]) * 100) for k in range(K)]
yrs["全期"] = {"mean_pct": [round(x, 3) for x in allm], "n": [len(tr[k]) for k in range(K)], "rho": round(float(spearmanr(range(K), allm).correlation), 2)}
# 序列 (2021-09 起): 指数 / 分子 / 分母 / 比值 / 分位
close = pxi.reindex(idx)
series = {"dates": [d.strftime("%Y-%m-%d") for d in idx], "index_close": [None if not np.isfinite(v) else round(float(v), 2) for v in close.values],
          "num_raw": [None if not np.isfinite(v) else round(float(v), 1) for v in num.reindex(idx).values],
          "den_raw": [None if not np.isfinite(v) else round(float(v), 2) for v in den.reindex(idx).values],
          "ratio": [None if not np.isfinite(v) else round(float(v), 5) for v in sig.values],
          "quantile": [None if not np.isfinite(v) else round(float(v), 3) for v in q.values],
          "bin": [None if not np.isfinite(v) else int(v) for v in b.values]}
ncmp = pd.read_csv("logs/runs/timing_n_compare.csv"); ratio_tbl = pd.read_csv("logs/runs/timing_ratio.csv")
out = {"spec": {"start": START, "win": WIN, "K": K, "hold": N_HOLD, "numerator": "沪深300 成分 · 早午开盘各 30 分 (9:30–10:00 ∪ 13:00–13:30) · 存活 ≤10 秒 · |委托价−VWAP|≥4% · 大单 ≥100 万 · 撤单笔数 (买卖合计) 的 5 日均",
                "denominator": "沪深300 成分股当日成交额 (亿) 的 5 日均", "rule": "比值 → 相对过去 120 日的分位 → 5 档; 每档触发 T+1 收盘做多指数, 静止持有 5 根 (非重叠)"},
       "series": series, "nav": nav, "years": yrs,
       "n_compare": ncmp.round(3).to_dict("records"), "ratio_compare": ratio_tbl.to_dict("records")}
json.dump(out, open("logs/runs/timing_report_data.json", "w"), ensure_ascii=False)
print("ok", {k: (len(v) if hasattr(v, "__len__") else v) for k, v in out["series"].items()}, "years", list(yrs))

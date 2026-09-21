"""择时: VWAP 距离维度 × TWAP 存活维度 的 2×2 去条件检验 (用户 2026-09-22: 第三章要有"没有 VWAP 的择时"作对照)。
口径完全一致: 沪深300 成分 · 大单 ≥100 万 · 早午开盘各 30 分 · 撤单笔数(买卖合计) 5 日均 ÷ 成分股成交额 5 日均
→ 相对过去 120 日分位 → 5 档 → 每档 T+1 收盘做多沪深300、静止持有 5 根 (非重叠) → 全期与逐年单调性。
四个变体只差两个开关: 距离 d0=|委托价−VWAP|≥4% / d1=不限距离; 存活 s0=≤10 秒 / s1=不限存活。
"""
import sys, json, numpy as np, pandas as pd
sys.path.insert(0, ".")
src = open("logs/runs/timing_ratio.py").read().split("rows = []")[0]
exec(src)                                     # 提供 V / P / pxi / idx / pos_of / hold_ret / WIN / K / N_HOLD / START / spearmanr
ma = lambda x, n: x.rolling(n, min_periods=max(2, n // 2)).mean()
den = (P["act_trade_amount"].reindex(V.index) / 1e8).replace(0, np.nan)
VAR = {
    "A 有 VWAP + ≤10 秒 (现行)": ("d0", "s0"),
    "B 无 VWAP + ≤10 秒":        ("d1", "s0"),
    "C 有 VWAP + 不限存活":      ("d0", "s1"),
    "D 无 VWAP + 不限存活":      ("d1", "s1"),
}
pdates = pxi.index; i_end = pos_of[idx[-1]]
def bins(sig):
    s = sig.reindex(idx); q = s.rolling(WIN, min_periods=60).apply(lambda x: (x[:-1] < x[-1]).mean(), raw=True)
    b = np.floor(q * K).clip(upper=K - 1); rec = []
    for k in range(K):
        last = None
        for d in b.index[b == k]:
            i = pos_of[d]
            if last is not None and i <= last + N_HOLD: continue
            r = hold_ret(d, N_HOLD)
            if np.isfinite(r): rec.append((k, d, pdates[i + 1 + N_HOLD], float(r))); last = i
    return pd.DataFrame(rec, columns=["bin", "date", "exit", "r"]), q
def rho_of(df, min_n=3):
    g = df.groupby("bin")["r"]; m = g.mean(); n = g.size()
    if len(m) < K or (n < min_n).any(): return None, m
    return float(spearmanr(m.index, m.values).correlation), m
ann = lambda x, n: ((1 + x).prod() ** (244 / max(n * N_HOLD, 1)) - 1) if n else np.nan
out, rows = {}, []
for lab, (dk, sk) in VAR.items():
    num = V[f"v3_{sk}_{dk}_t0_c"] + V[f"v4_{sk}_{dk}_t0_c"]
    sig = ma(num, 5) / ma(den, 5)
    df, q = bins(sig)
    full, m = rho_of(df)
    yr = {}
    for y, g in df.groupby(df.date.dt.year):
        if y in (2022, 2023, 2024, 2025):
            r, _ = rho_of(g); yr[str(y)] = None if r is None else round(r, 2)
    ys = [v for v in yr.values() if v is not None]
    b0, b4 = df[df.bin == 0].r, df[df.bin == K - 1].r
    sp = (b4.mean() - b0.mean()) * 100
    se = np.sqrt(b4.var(ddof=1) / len(b4) + b0.var(ddof=1) / len(b0))
    rows.append(dict(变体=lab, 日均笔数=round(float(num.loc[START:].mean()), 1), 全期ρ=round(full, 2) if full else None,
                     逐年ρ均=round(float(np.mean(ys)), 3) if ys else None, 逐年正号=f"{sum(v > 0 for v in ys)}/{len(ys)}",
                     **{f"ρ{y}": v for y, v in yr.items()},
                     档0年化=round(ann(b0, len(b0)) * 100, 1), 档4年化=round(ann(b4, len(b4)) * 100, 1),
                     顶底价差=round(sp, 2), t值=round(float(sp / 100 / se), 2) if se > 0 else None, 样本=len(df)))
    out[lab] = {"dates": [d.strftime("%Y-%m-%d") for d in idx], "q": [None if not np.isfinite(x) else round(float(x), 3) for x in q.values],
                "bin_mean_pct": [round(float(v) * 100, 3) for v in m.values], "bin_n": df.groupby("bin").size().tolist(),
                "full_rho": round(full, 2) if full else None, "yr": yr,
                "nav": {f"档{k}": [[t.strftime("%Y-%m-%d"), round(float(v), 4)] for t, v in
                                   zip(df[df.bin == k].sort_values("exit").exit, (1 + df[df.bin == k].sort_values("exit").r).cumprod())] for k in range(K)}}
T = pd.DataFrame(rows); pd.set_option("display.width", 250)
print(T.to_string(index=False)); T.to_csv("logs/runs/timing_ablation.csv", index=False)
json.dump({"table": rows, "series": out}, open("logs/runs/timing_ablation.json", "w"), ensure_ascii=False)
print("\n写出 logs/runs/timing_ablation.{csv,json}")

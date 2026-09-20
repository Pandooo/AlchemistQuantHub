"""标准择时检验 (用户 2026-09-20 指定): 信号滚动分位 → 4/5 档 → 每档触发时 T+1 收盘做多指数、静止持有 N 根 (非重叠) → 各档收益单调性。
窗口 {120, 250} × 档数 {4, 5} × 持有 {4, 5} 根。信号: 最终 (≤10秒·≥4%·早午开盘·笔数) 无/3日 + 对照 (中段)。"""
import sys, itertools, numpy as np, pandas as pd
sys.path.insert(0, ".")
from quant_core.data.matrix import MatrixAdapter
from scipy.stats import spearmanr
START = "2021-09-01"
F = pd.read_parquet(".data/cache/panyue_timing_hs300_fine_daily/panel.parquet"); F.index = pd.to_datetime(F.index)
A = MatrixAdapter(); px = A.get_matrix("ricequant_cn_eq_index_quote_1d_close", columns=["000300.XSHG"], warn_stale=False)
if px.index.nlevels > 1: px = px.groupby(level=-1).last()
px = px["000300.XSHG"].astype(float); px.index = pd.to_datetime(px.index); px = px.dropna()
def S(si, di, ti): return F[[f"s{s}_d{d}_t{t}_c" for s in si for d in di for t in ti]].sum(axis=1)
HF = [0, 1, 2]; GE4 = range(7, 13); OPEN2 = [1, 5]; MID = [2, 3, 4, 5, 6, 7]
BASE = {"最终 ≤10秒·≥4%·早午开盘·笔数": S(HF, GE4, OPEN2), "对照 ≤10秒·≥4%·中段·笔数": S(HF, GE4, MID)}
idx = F.loc[START:].index
pxi = px.reindex(px.index.union(idx)).ffill()
pos_of = {d: i for i, d in enumerate(pxi.index)}
def hold_ret(d, n):
    i = pos_of.get(d)
    if i is None or i + 1 + n >= len(pxi): return np.nan
    return float(pxi.iloc[i + 1 + n] / pxi.iloc[i + 1] - 1)          # T+1 收盘买, 持有 n 根
def std_test(s, win, K, N):
    s = s.reindex(idx)
    q = s.rolling(win, min_periods=max(30, win // 2)).apply(lambda x: (x[:-1] < x[-1]).mean(), raw=True)
    b = np.floor(q * K).clip(upper=K - 1)
    out = []
    for k in range(K):
        days = b.index[b == k]; rets = []; last = None
        for d in days:                                                    # 静止: 同档触发后 N 根内不再触发
            i = pos_of[d]
            if last is not None and i <= last + N: continue
            r = hold_ret(d, N)
            if np.isfinite(r): rets.append(r); last = i
        rets = np.array(rets)
        out.append({"档": k, "样本": len(rets), "均值%": rets.mean() * 100 if len(rets) else np.nan, "胜率": (rets > 0).mean() if len(rets) else np.nan,
                    "年化%": rets.mean() * 243 / N * 100 if len(rets) else np.nan})
    t = pd.DataFrame(out); rho = spearmanr(t["档"], t["均值%"]).correlation if t["均值%"].notna().all() else np.nan
    return t, rho
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
summary = []
for lab, base in BASE.items():
    for sm, s in [("无", base), ("3日", base.rolling(3, min_periods=2).mean())]:
        for win, K, N in itertools.product((120, 250), (5, 4), (5, 4)):
            t, rho = std_test(s, win, K, N)
            summary.append({"信号": f"{lab} · {sm}", "窗口": win, "档数": K, "持有": N, "单调ρ": round(rho, 3),
                            **{f"档{k}均值%": round(v, 3) for k, v in zip(t["档"], t["均值%"])}, "最低档胜率": round(t.iloc[0]["胜率"], 3), "最高档胜率": round(t.iloc[-1]["胜率"], 3),
                            "最低档年化%": round(t.iloc[0]["年化%"], 1), "最高档年化%": round(t.iloc[-1]["年化%"], 1), "档均样本": int(t["样本"].mean())})
df = pd.DataFrame(summary); df.to_csv("logs/runs/timing_std.csv", index=False)
print("=== 标准择时检验: 各档持有期均值收益 (%) 与单调性 ===")
for lab in df.信号.unique():
    d = df[df.信号 == lab]; print(f"\n[{lab}]")
    cols = ["窗口", "档数", "持有", "单调ρ"] + [c for c in d.columns if c.startswith("档") and c.endswith("均值%")] + ["最低档年化%", "最高档年化%", "最低档胜率", "最高档胜率", "档均样本"]
    print(d[cols].to_string(index=False))
print("\n=== 单调性汇总: 8 种 (窗口×档数×持有) 组合里 ρ≥0.8 的个数 ===")
print(df.groupby("信号")["单调ρ"].agg(均值="mean", 最小="min", 达标=lambda x: int((x >= 0.8).sum())).round(3).to_string())

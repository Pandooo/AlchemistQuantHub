"""5 日 vs 10 日 vs 20 日平滑 (分子分母各自平滑, 分母=沪深300成分成交额) 的稳健比较.
标准择时算法: 滚动分位 (120/250) × 档数 (4/5) × 持有 (4/5 根) 共 8 组, 逐年单调性 + 多空价差 + 样本量."""
import sys, itertools, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib import font_manager
for f in ["PingFang SC", "Heiti SC", "STHeiti", "Hiragino Sans GB", "Arial Unicode MS"]:
    if any(f in x.name for x in font_manager.fontManager.ttflist): plt.rcParams["font.family"] = f; break
plt.rcParams["axes.unicode_minus"] = False
sys.path.insert(0, ".")
src = open("logs/runs/timing_ratio.py").read().split("rows = []")[0]; exec(src)
ma = lambda x, n: x.rolling(n, min_periods=max(2, n // 2)).mean()
den = DEN["成交额(亿)"].replace(0, np.nan)
NS = (5, 10, 20)
SIGS = {n: ma(num, n) / ma(den, n) for n in NS}
pdates = pxi.index
YEARS = (2022, 2023, 2024, 2025)

def quant(sig, win):
    s = sig.reindex(idx); return s.rolling(win, min_periods=60).apply(lambda x: (x[:-1] < x[-1]).mean(), raw=True)

def trades(q, kb, hold):
    b = np.floor(q * kb).clip(upper=kb - 1); rec = []
    for k in range(kb):
        last = None
        for d in b.index[b == k]:
            i = pos_of[d]
            if last is not None and i <= last + hold: continue
            r = hold_ret(d, hold)
            if np.isfinite(r): rec.append((k, d, pdates[i + 1 + hold], r)); last = i
    return pd.DataFrame(rec, columns=["bin", "date", "exit", "r"])

def rho_of(df, kb, min_n=3):
    g = df.groupby("bin")["r"]; m = g.mean(); n = g.size()
    if len(m) < kb or (n < min_n).any(): return np.nan, (int(n.min()) if len(n) else 0)
    return float(spearmanr(m.index, m.values).correlation), int(n.min())

def spread_t(df, kb):
    a = df[df.bin == kb - 1].r; b = df[df.bin == 0].r
    if len(a) < 2 or len(b) < 2: return np.nan, np.nan
    d = a.mean() - b.mean(); se = np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    return d * 100, (d / se if se > 0 else np.nan)

def ann(df, k, hold):
    x = df[df.bin == k].r
    return ((1 + x).prod() ** (244 / max(len(x) * hold, 1)) - 1) * 100 if len(x) else np.nan

rows = []
for N, (win, kb, hold) in itertools.product(NS, itertools.product((120, 250), (4, 5), (4, 5))):
    df = trades(quant(SIGS[N], win), kb, hold)
    full_rho, _ = rho_of(df, kb)
    yr = {}
    for y, g in df.groupby(df.date.dt.year):
        if y in YEARS:
            r, nmin = rho_of(g, kb); sp, t = spread_t(g, kb); yr[y] = dict(rho=r, nmin=nmin, spread=sp, t=t)
    rhos = [v["rho"] for v in yr.values() if np.isfinite(v["rho"])]
    rows.append(dict(N=N, win=win, K=kb, hold=hold, full_rho=full_rho,
                     rho_mean=np.mean(rhos) if rhos else np.nan, rho_min=min(rhos) if rhos else np.nan,
                     pos=sum(r > 0 for r in rhos), nyrs=len(rhos),
                     spread_mean=np.nanmean([v["spread"] for v in yr.values()]),
                     spread_pos=sum(v["spread"] > 0 for v in yr.values() if np.isfinite(v["spread"])),
                     t_mean=np.nanmean([v["t"] for v in yr.values()]),
                     ann0=ann(df, 0, hold), annT=ann(df, kb - 1, hold), n_total=len(df),
                     **{f"rho{y}": yr.get(y, {}).get("rho", np.nan) for y in YEARS},
                     **{f"nmin{y}": yr.get(y, {}).get("nmin", 0) for y in YEARS},
                     **{f"sp{y}": yr.get(y, {}).get("spread", np.nan) for y in YEARS},
                     **{f"t{y}": yr.get(y, {}).get("t", np.nan) for y in YEARS}))
R = pd.DataFrame(rows); R.to_csv("logs/runs/timing_n_compare.csv", index=False)
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40)
print("=== 8 组参数 × 3 个窗口: 逐年 ρ (min_n=3) ===")
cols = ["N", "win", "K", "hold", "full_rho", "rho2022", "rho2023", "rho2024", "rho2025", "rho_mean", "rho_min", "pos", "nyrs", "spread_mean", "spread_pos", "t_mean", "ann0", "annT", "n_total"]
print(R[cols].round(2).to_string(index=False))
print("\n=== 按窗口汇总 (8 组参数平均) ===")
agg = R.groupby("N").agg(全期ρ均=("full_rho", "mean"), 逐年ρ均=("rho_mean", "mean"), 逐年ρ最小均=("rho_min", "mean"),
                        逐年正号=("pos", "sum"), 可评年数=("nyrs", "sum"), 价差均=("spread_mean", "mean"), 价差正号=("spread_pos", "sum"),
                        价差t均=("t_mean", "mean"), 档0年化均=("ann0", "mean"), 顶档年化均=("annT", "mean"), 样本均=("n_total", "mean"))
print(agg.round(2).to_string())
print("\n=== 逐年 (8 组平均) ===")
for y in YEARS:
    print(y, R.groupby("N")[[f"rho{y}", f"sp{y}", f"t{y}"]].mean().round(2).to_dict("index"))
print("\n=== 20 日窗 每档每年样本数 (120 分位 5 档 持 5) ===")
for N in NS:
    df = trades(quant(SIGS[N], 120), 5, 5)
    ct = df.groupby([df.date.dt.year, "bin"]).size().unstack(fill_value=0)
    print(f"N={N}\n{ct.loc[[y for y in ct.index if y in YEARS]].to_string()}")
# 信号粘滞度 + 相关
print("\n=== 信号粘滞度 (120 分位 5 档: 同档连续天数均值) 与信号间秩相关 ===")
Q = {N: quant(SIGS[N], 120) for N in NS}
for N in NS:
    b = np.floor(Q[N] * 5).clip(upper=4).dropna(); runs = (b != b.shift()).sum()
    print(f"N={N}: 平均同档连续 {len(b)/runs:.2f} 天, 换档 {runs} 次")
print("分位序列秩相关: 5v10 %.2f, 5v20 %.2f, 10v20 %.2f" % tuple(spearmanr(Q[a].dropna().align(Q[b].dropna(), join="inner")[0], Q[a].dropna().align(Q[b].dropna(), join="inner")[1]).correlation for a, b in ((5, 10), (5, 20), (10, 20))))

# 图 a: 3×5 逐年分档柱
K5, H5, W120 = 5, 5, 120
fig, axes = plt.subplots(3, 5, figsize=(16, 10), gridspec_kw={"hspace": .5, "wspace": .28})
for row, N in enumerate(NS):
    df = trades(quant(SIGS[N], W120), K5, H5)
    panels = [("全期", df)] + [(str(y), g) for y, g in df.groupby(df.date.dt.year) if y in YEARS]
    for col, (t, g) in enumerate(panels):
        ax = axes[row, col]; m = g.groupby("bin")["r"].mean() * 100; n = g.groupby("bin").size()
        rho, _ = rho_of(g, K5)
        ax.bar(m.index, m.values, color=[("#2a6f3f" if v >= 0 else "#a83a2c") for v in m.values], alpha=.85)
        ax.axhline(0, color="#888", lw=.8); ax.set_xticks(range(K5)); ax.set_xticklabels([f"档{k}\nn={n.get(k, 0)}" for k in range(K5)], fontsize=8)
        ax.set_title(f"{t}   ρ={rho:.2f}" if np.isfinite(rho) else f"{t}   ρ=n/a(样本<3)", fontsize=11, color=("#2a6f3f" if (np.isfinite(rho) and rho >= 0.5) else "#a83a2c"), fontweight="bold")
        if col == 0: ax.set_ylabel(f"{N} 日平滑", fontsize=11, fontweight="bold")
        ax.tick_params(axis="y", labelsize=8); ax.grid(alpha=.25, axis="y")
fig.suptitle("笔数 N 日均 ÷ 成交额 N 日均 · 各档持 5 根均值收益 (%) · 120 日分位 5 档 · 非重叠", fontsize=12, y=.995)
fig.savefig("logs/runs/timing_n_bins.png", dpi=130, bbox_inches="tight")

# 图 b: 净值时序 3 面板
cols_ = ["#a83a2c", "#d08a5a", "#9a9a8a", "#6aa06a", "#2a6f3f"]
def nav(tr):
    tr = tr.sort_values("exit"); return (1 + tr.r).cumprod().set_axis(tr.exit)
fig, axes = plt.subplots(3, 1, figsize=(12, 12), sharex=True, gridspec_kw={"hspace": .16})
i_end = pos_of[idx[-1]]
for ax, N in zip(axes, NS):
    q = quant(SIGS[N], W120); df = trades(q, K5, H5); start = q.first_valid_index()
    ref = []; i = pos_of[start]
    while i + 1 + H5 <= i_end:
        r = hold_ret(pdates[i], H5)
        if np.isfinite(r): ref.append((0, pdates[i], pdates[i + 1 + H5], r))
        i += H5 + 1
    rs = nav(pd.DataFrame(ref, columns=["bin", "date", "exit", "r"]))
    ax.plot(rs.index, rs.values, color="#666", lw=1.2, ls="--", label=f"无条件持有 (n={len(ref)}, 末值 {rs.iloc[-1]:.2f})")
    for k in range(K5):
        ns = nav(df[df.bin == k]); ax.step(ns.index, ns.values, where="post", color=cols_[k], lw=2.2 if k in (0, K5 - 1) else 1.3, label=f"档{k} (n={len(ns)}, 末值 {ns.iloc[-1]:.2f})")
    ax.set_yscale("log"); ax.set_yticks([0.5, 0.7, 1, 1.4, 2]); ax.set_yticklabels(["0.5", "0.7", "1", "1.4", "2"])
    ax.axhline(1, color="#999", lw=.8); ax.grid(alpha=.25, which="both")
    for y in (2022, 2023, 2024, 2025, 2026): ax.axvline(pd.Timestamp(f"{y}-01-01"), color="#bbb", lw=.8, ls=":")
    ax.set_title(f"{N} 日平滑: 笔数{N}日均 ÷ 成交额{N}日均", fontsize=12, fontweight="bold", loc="left")
    ax.legend(fontsize=8.5, loc="upper left", ncol=2, framealpha=.9); ax.set_ylabel("累计净值 (log, 仅持仓期复利)")
fig.suptitle("沪深300 择时 · 各档触发后持有 5 根的累计净值 · 120 日分位 5 档 · 非重叠 · 2021-09 起", fontsize=12)
fig.savefig("logs/runs/timing_n_nav.png", dpi=130, bbox_inches="tight")
print("\n图: logs/runs/timing_n_bins.png, logs/runs/timing_n_nav.png")

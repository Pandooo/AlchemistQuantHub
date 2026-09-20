"""读 vwap_filter_rhythm_counts.parquet → 整数秒抬升倍数表 + 直方图 PNG。"""
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib import font_manager
for f in ["PingFang SC", "Heiti SC", "STHeiti", "Hiragino Sans GB", "Arial Unicode MS"]:
    if any(f in x.name for x in font_manager.fontManager.ttflist): plt.rcParams["font.family"] = f; break
plt.rcParams["axes.unicode_minus"] = False
pd.set_option("display.width", 220); pd.set_option("display.max_columns", 30)
C = pd.read_parquet("logs/runs/vwap_filter_rhythm_counts.parquet")
DIST = ["d0_le0.3", "d1_0.3-1", "d2_1-4", "d3_4-8", "d4_ge8"]; DLAB = {"d0_le0.3": "≤0.3%", "d1_0.3-1": "0.3–1%", "d2_1-4": "1–4%", "d3_4-8": "4–8%", "d4_ge8": "≥8%"}
def series(df):
    s = df.groupby("surv")["n"].sum().reindex(range(0, 10001), fill_value=0); return s
def lift(s, k):
    pk = s.get(k * 1000, 0); nb = [s.get(k * 1000 + dlt, 0) for dlt in list(range(-100, -10, 10)) + list(range(20, 110, 10))]
    b = np.mean(nb); return pk / b if b > 0 else np.nan
rows = []
for hs in (False, True):
    for size in ("tiny", "mid", "big"):
        base = C[(C.hs300 == hs) & (C["size"] == size)] if hs else C[C["size"] == size]
        for dist in ["all"] + DIST + ["far_ge4"]:
            sub = base if dist == "all" else (base[base.dist.isin(["d3_4-8", "d4_ge8"])] if dist == "far_ge4" else base[base.dist == dist])
            s = series(sub); tot = s.sum()
            if tot == 0: continue
            L = {k: lift(s, k) for k in range(1, 10)}
            rows.append(dict(池="沪深300" if hs else "全A", 体量={"tiny": "小单<4万", "mid": "中间档", "big": "大单≥100万"}[size], 距离=("全部" if dist == "all" else ("≥4%" if dist == "far_ge4" else DLAB[dist])),
                             笔数=int(tot), 前半秒占比=s.loc[:499].sum() / tot, 整数秒占比=sum(s.get(k * 1000, 0) for k in range(1, 10)) / tot,
                             抬升3=L[3], 抬升6=L[6], 抬升9=L[9], 抬升369=np.nanmean([L[3], L[6], L[9]]), 抬升1=L[1], 抬升2=L[2], 抬升5=L[5], 抬升其他=np.nanmean([L[4], L[7], L[8]])))
T = pd.DataFrame(rows); T.to_csv("logs/runs/vwap_filter_rhythm_table.csv", index=False)
print(T.round(3).to_string(index=False))
# 图: 2 行 (大单/小单) × 2 列 (全A/沪深300), 10ms 密度, 全部 vs ≤0.3% vs ≥4%
fig, axes = plt.subplots(2, 2, figsize=(15, 8.5), gridspec_kw={"hspace": .35, "wspace": .15})
for i, size in enumerate(("big", "tiny")):
    for j, hs in enumerate((False, True)):
        ax = axes[i, j]; base = C[(C.hs300 == hs) & (C["size"] == size)] if hs else C[C["size"] == size]
        for lab, sub, col, lw in (("全部撤单", base, "#888", 1.0), ("近 VWAP ≤0.3% (机构算法区)", base[base.dist == "d0_le0.3"], "#2a5ea8", 1.2), ("远 VWAP ≥4% (过滤后)", base[base.dist.isin(["d3_4-8", "d4_ge8"])], "#a83a2c", 1.4)):
            s = series(sub); tot = s.sum()
            if tot == 0: continue
            dens = s / tot * 100; ax.plot(np.arange(0, 10001) / 1000, dens.values, color=col, lw=lw, label=f"{lab} n={int(tot):,}")
        ax.set_yscale("log"); ax.set_xlim(0, 10); ax.set_xticks(range(0, 11))
        for k in (3, 6, 9): ax.axvline(k, color="#c8a", lw=.8, ls=":")
        ax.set_title(f"{'沪深300 成分' if hs else '全 A'} · {'大单 ≥100 万' if size == 'big' else '小单 <4 万'}", fontsize=12, fontweight="bold", loc="left")
        ax.set_ylabel("每 10 ms 格占比 (%, log)"); ax.set_xlabel("撤单时长 (秒)"); ax.legend(fontsize=8.5, loc="upper right"); ax.grid(alpha=.2, which="both")
fig.suptitle("撤单时长直方图 · 六个交易日 · 连续竞价 · 10 ms 分辨率 —— VWAP 过滤前后, 3/6/9 秒尖峰是否下降", fontsize=12)
fig.savefig("logs/runs/vwap_filter_rhythm.png", dpi=130, bbox_inches="tight"); print("png ok")

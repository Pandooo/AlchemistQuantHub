"""尖峰倍数 · 全局本底口径 (用户 2026-09-21): 倍数 = 该 10 ms 格笔数 ÷ 0–30 秒内全部 10 ms 格的均值。
输出 lift30 表 (池 × 体量 × 距离档) 与亚秒表, 以及 0–10 秒直方图 (按 0–30 秒总量归一)。"""
import numpy as np, pandas as pd, json
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
C = pd.read_parquet("logs/runs/vwap_filter_rhythm30_counts.parquet")
DIST = ["d0_le0.3", "d1_0.3-1", "d2_1-4", "d3_4-8", "d4_ge8"]; DLAB = {"d0_le0.3": "≤0.3%", "d1_0.3-1": "0.3–1%", "d2_1-4": "1–4%", "d3_4-8": "4–8%", "d4_ge8": "≥8%"}
def series(df): return df.groupby("cell")["n"].sum().reindex(range(0, 30001, 10), fill_value=0)
def lifts(s):
    base = s.mean(); g = lambda ms: s.get(ms, 0) / base if base > 0 else np.nan
    return {"抬升1": g(1000), "抬升2": g(2000), "抬升3": g(3000), "抬升4": g(4000), "抬升5": g(5000), "抬升6": g(6000), "抬升7": g(7000), "抬升8": g(8000), "抬升9": g(9000),
            "抬升369": np.mean([g(3000), g(6000), g(9000)]), "抬升其他整数秒": np.mean([g(k * 1000) for k in (1, 2, 4, 5, 7, 8)]),
            "抬升_半秒": np.mean([g(500 + 1000 * j) for j in range(10)]), "抬升_四分秒": np.mean([g(250 + 500 * j) for j in range(20)]), "抬升_百毫秒整": np.mean([g(m) for m in (100, 200, 300, 400, 600, 700, 800, 900)]),
            "本底": base, "整数秒占比": sum(s.get(k * 1000, 0) for k in range(1, 10)) / s.sum(), "前半秒占比": s.loc[:490].sum() / s.sum(), "lt100ms占比": s.loc[:90].sum() / s.sum(),
            "占比_100_500": s.loc[100:490].sum() / s.sum(), "占比_500_1000": s.loc[500:990].sum() / s.sum(), "占比_1_3s": s.loc[1000:2990].sum() / s.sum(), "占比_3_10s": s.loc[3000:9990].sum() / s.sum(), "占比_10_30s": s.loc[10000:].sum() / s.sum()}
rows = []; hist = {}
for hs in (False, True):
    for size in ("tiny", "mid", "big"):
        base = C[(C.hs300 == hs) & (C["size"] == size)] if hs else C[C["size"] == size]
        for dist in ["all"] + DIST + ["far_ge4"]:
            sub = base if dist == "all" else (base[base.dist.isin(["d3_4-8", "d4_ge8"])] if dist == "far_ge4" else base[base.dist == dist])
            s = series(sub); tot = int(s.sum())
            if tot == 0: continue
            rows.append(dict(池="沪深300" if hs else "全A", 体量={"tiny": "小单<4万", "mid": "中间档", "big": "大单≥100万"}[size], 距离=("全部" if dist == "all" else ("≥4%" if dist == "far_ge4" else DLAB[dist])), 笔数=tot, **lifts(s)))
            if size != "mid" and dist in ("d0_le0.3", "far_ge4", "all"):
                hist[f"{'hs300' if hs else 'allA'}_{size}_{ {'d0_le0.3': 'near', 'far_ge4': 'far', 'all': 'all'}[dist] }"] = {"n": tot, "pct": (s.loc[:10000] / tot * 100).round(4).tolist()}
T = pd.DataFrame(rows); T.to_csv("logs/runs/vwap_lift30_table.csv", index=False)
json.dump(hist, open("logs/runs/vwap_hist30.json", "w"))
show = T[T.体量 != "中间档"][["池", "体量", "距离", "笔数", "抬升1", "抬升2", "抬升3", "抬升5", "抬升6", "抬升9", "抬升369", "抬升其他整数秒", "抬升_半秒", "抬升_四分秒", "整数秒占比", "前半秒占比"]]
print(show.round(2).to_string(index=False))
print("\n=== 远(≥4%) ÷ 近(≤0.3%) ===")
for (p, s_), g in T.groupby(["池", "体量"], sort=False):
    a = g[g.距离 == "≤0.3%"].iloc[0]; b = g[g.距离 == "≥4%"].iloc[0]
    print(f"{p} {s_}: " + "  ".join(f"{c.replace('抬升','')}={b[c]/a[c]:.2f}" for c in ["抬升3", "抬升6", "抬升9", "抬升369", "抬升1", "抬升2", "抬升5", "抬升_半秒", "抬升_四分秒"]))

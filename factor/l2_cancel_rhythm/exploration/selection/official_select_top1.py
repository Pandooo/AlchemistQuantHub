"""用户 2026-09-21 新规则 (G20 结果): 硬约束 多头组累计收益在 20 组中 TOP1 (两域); 优先级 单调性 > 年化超额 > IC > 回撤 (放松顺序反之: 先放回撤, 再 IC, 再年化, 单调性最后);
每章 2 个, 第二名与第一名相关 <0.6。池: 第二章 = 无 VWAP 口径 (全部口径, 不分水平量), 第三章 = VWAP 网格。"""
import os, sys, re, json, pathlib, numpy as np, pandas as pd
sys.path.insert(0, "logs/runs"); sys.path.insert(0, ".")
FD = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds"); D = ["全市场", "中证1000"]; RD = {"全市场": "r65", "中证1000": "r66"}
g = pd.read_csv("logs/runs/g20_domain.csv").set_index("code")
ann = lambda s: float(s.iloc[-1] / s.iloc[0]) ** (244 / max(len(s) - 1, 1)) - 1
rows = []
for c in g.index:
    r = {"code": c, "name": g.loc[c, "name"], "family": "VWAP" if c.startswith(("L2C3_VG", "L2C4_", "L2C5_")) else "无VWAP"}
    okc = True
    for d in D:
        p = FD / RD[d] / "factors" / c
        if not (p / "group_nav.parquet").exists() or pd.isna(g.loc[c, f"{d}|mono"]): okc = False; break
        gn = pd.read_parquet(p / "group_nav.parquet"); mono = g.loc[c, f"{d}|mono"]; li = 0 if mono < 0 else gn.shape[1] - 1
        fin = gn.iloc[-1]; r[f"{d}|top1"] = bool(fin.iloc[li] >= fin.max()); r[f"{d}|long_rank"] = int((fin > fin.iloc[li]).sum() + 1)
        r[f"{d}|ann_abs"] = ann(gn.iloc[:, li]); r[f"{d}|cum_long"] = float(fin.iloc[li] - 1)
        for k in ("mono", "ic", "ic_win", "ann_rel", "ann_ew", "mdd_abs", "ls", "cov"): r[f"{d}|{k}"] = g.loc[c, f"{d}|{k}"]
    if okc: rows.append(r)
df = pd.DataFrame(rows).set_index("code")
for d in D: df[f"{d}|amono"] = df[f"{d}|mono"].abs(); df[f"{d}|aic"] = df[f"{d}|ic"].abs()
# 方向一致 + 覆盖率
df = df[(np.sign(df["全市场|mono"]) == np.sign(df["中证1000|mono"])) & (df["全市场|cov"] >= 0.2) & (df["中证1000|cov"] >= 0.2)]
hard = df[df["全市场|top1"] & df["中证1000|top1"]]
print(f"两域可评 {len(df)}; 硬约束 (多头组两域 TOP1) 通过 {len(hard)}: 无VWAP {int((hard.family=='无VWAP').sum())} · VWAP {int((hard.family=='VWAP').sum())}")
df.to_csv("logs/runs/top1_domain.csv")
def corr_matrix(cl):
    S = {c: pd.read_parquet(FD / "r65" / "factors" / c / "score.parquet") for c in cl}
    for c in S: S[c].index = pd.to_datetime(S[c].index)
    dates = sorted(set.intersection(*[set(s.index) for s in S.values()]))[::10]; acc = None; cnt = None
    for d in dates:
        F = pd.DataFrame({c: S[c].loc[d] for c in cl}).rank(); Cm = F.corr(min_periods=100).values; gd = np.isfinite(Cm)
        acc = np.where(gd, Cm, 0) if acc is None else acc + np.where(gd, Cm, 0); cnt = gd.astype(int) if cnt is None else cnt + gd.astype(int)
    return pd.DataFrame(np.where(cnt > 0, acc / np.maximum(cnt, 1), np.nan), index=cl, columns=cl)
def passes(r, mono, annr, ic, mdd): return all(r[f"{d}|amono"] >= mono and r[f"{d}|ann_rel"] >= annr and r[f"{d}|aic"] >= ic and r[f"{d}|mdd_abs"] >= -mdd for d in D)
def ladder(pool, M):
    chosen = []
    for mono in (0.95, 0.90, 0.85, 0.80, 0.0):
        for annr in (0.15, 0.10, 0.08, 0.05, 0.0):
            for ic in (0.10, 0.08, 0.06, 0.04, 0.0):
                for mdd in (0.30, 0.40, 0.50, 1.0):
                    for c in pool.sort_values("全市场|amono", ascending=False).index:
                        if c in [x[0] for x in chosen] or not passes(pool.loc[c], mono, annr, ic, mdd): continue
                        if all(abs(M.loc[c, x]) < 0.6 for x, _ in chosen): chosen.append((c, f"单调≥{mono} 年化≥{annr:.0%} IC≥{ic} 回撤≤{mdd:.0%}"))
                        if len(chosen) >= 2: return chosen
    return chosen
cols = ["name"] + [f"{d}|{k}" for d in D for k in ("mono", "ann_rel", "ann_abs", "ann_ew", "ic", "mdd_abs", "ls", "long_rank")]
pd.set_option("display.width", 300); pd.set_option("display.max_colwidth", 48)
out = {}
for fam in ("无VWAP", "VWAP"):
    pool = hard[hard.family == fam]
    if len(pool) == 0: print(fam, "无通过硬约束者"); continue
    M = corr_matrix(list(pool.index)); ch = ladder(pool, M)
    print(f"\n=== {fam} · 硬约束通过 {len(pool)} 个, 按单调性排 (前 12) ===")
    print(pool.sort_values("全市场|amono", ascending=False)[cols].head(12).to_string(float_format=lambda v: f"{v:.3f}"))
    print("选出:"); [print(f"  [{lvl}] {c} — {pool.loc[c,'name']}") for c, lvl in ch]
    if len(ch) == 2: print("  相关:", round(float(M.loc[ch[0][0], ch[1][0]]), 3))
    out[fam] = {"chosen": ch, "corr": (float(M.loc[ch[0][0], ch[1][0]]) if len(ch) == 2 else None), "n_pool": int(len(pool))}
json.dump(out, open("logs/runs/official_selected_top1.json", "w"), ensure_ascii=False, indent=1)

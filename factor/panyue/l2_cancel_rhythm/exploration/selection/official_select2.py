"""正式因子: 字典序放松阶梯 (IC > 回撤 > 单调性 > 年化, 即先放松年化, 再单调, 再回撤, IC 最后), 相关 ≤0.6 贪心。用已算好的 official_corr.csv。"""
import pandas as pd, numpy as np, json, itertools
df = pd.read_csv("logs/runs/four_domain.csv"); D = ["全市场", "中证1000"]
M = pd.read_csv("logs/runs/official_corr.csv", index_col=0)
ok = df[df.code.isin(M.index)].set_index("code")
for d in D: ok[f"{d}|aic"] = ok[f"{d}|ic"].abs(); ok[f"{d}|amono"] = ok[f"{d}|mono"].abs()
def passes(c, ic, mdd, mono, ann):
    r = ok.loc[c]; return all(r[f"{d}|aic"] >= ic and r[f"{d}|mdd_abs"] >= -mdd and r[f"{d}|amono"] >= mono and r[f"{d}|ann_rel"] >= ann for d in D)
chosen = []; log = []
for ic in (0.10, 0.09, 0.08):
    for mdd in (0.40, 0.50, 1.0):
        for mono in (0.95, 0.90, 0.80):
            for ann in (0.15, 0.08, 0.05, 0.0):
                pool = [c for c in ok.sort_values("全市场|ic", key=lambda s: -s.abs()).index if passes(c, ic, mdd, mono, ann) and c not in [x[0] for x in chosen]]
                lvl = f"IC≥{ic} 回撤≤{mdd:.0%} 单调≥{mono} 年化≥{ann:.0%}"
                for c in pool:
                    if all(abs(M.loc[c, x]) <= 0.6 for x, _ in chosen):
                        chosen.append((c, lvl)); log.append((lvl, c))
                        if len(chosen) >= 3: break
                if len(chosen) >= 3: break
            if len(chosen) >= 3: break
        if len(chosen) >= 3: break
    if len(chosen) >= 3: break
cols = ["name"] + [f"{d}|{k}" for d in D for k in ("ic", "ic_win", "mono", "ann_rel", "mdd_abs", "ls", "cov")]
pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 70)
print("=== 字典序阶梯选出 ===")
for c, lvl in chosen: print(f"[{lvl}] {c} — {ok.loc[c, 'name']}"); print("   ", ok.loc[c, cols[1:]].astype(float).round(3).to_dict())
sel = [c for c, _ in chosen]; print("相关:\n", M.loc[sel, sel].round(2).to_string())
json.dump({"chosen": chosen}, open("logs/runs/official_selected.json", "w"), ensure_ascii=False, indent=1)
# 与第一名相关 ≤0.6 的候选全表 (供人工复核)
c1 = sel[0]; alt = ok[[abs(M.loc[c, c1]) <= 0.6 for c in ok.index]].copy(); alt["ρ_vs_1"] = [M.loc[c, c1] for c in alt.index]
alt = alt.sort_values("全市场|ic", key=lambda s: -s.abs())
print("\n=== 与第一名相关 ≤0.6 的全部候选 (按全市场 |IC|) ===")
print(alt[cols + ["ρ_vs_1"]].head(15).to_string(float_format=lambda v: f"{v:.3f}"))

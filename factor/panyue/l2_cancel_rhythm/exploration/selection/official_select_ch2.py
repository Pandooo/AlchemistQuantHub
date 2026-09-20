"""第二章正式因子 (无 VWAP 增强): r55 (全市场) + r64 (中证1000) 的 161 个第三章口径因子, 同一套阶梯 + 相关 ≤0.6, 选 2 个。
输出 logs/runs/ch2_domain.csv (两域指标) 与 logs/runs/official_selected_ch2.json。"""
import os, sys, re, json, pathlib, numpy as np, pandas as pd
os.environ.setdefault("VG_GRID", "c5"); sys.path.insert(0, "logs/runs"); sys.path.insert(0, ".")
from vg_data import read
FD = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds")
src = pathlib.Path("factor/panyue/l2_cancel_rhythm/exploration/factor_grid_full.py").read_text()
NAMES = dict(re.findall(r'factor_code = "(L2C[0-9A-Z_]+)"\s*\n\s*factor_name = "([^"]+)"', src))
codes = sorted(d.name for d in (FD / "r64" / "factors").iterdir() if d.is_dir())
rows = []
for c in codes:
    r = {"code": c, "name": NAMES.get(c, c)}
    for dom, rnd in (("全市场", "r55"), ("中证1000", "r64")):
        rec = read(FD / rnd / "factors" / c, series=False, dom_label=dom)
        for k in ("ls", "ann_rel", "ic", "ic_win", "mono", "mdd_abs", "cov", "sparse", "nobt"): r[f"{dom}|{k}"] = rec.get(k)
    rows.append(r)
df = pd.DataFrame(rows); df.to_csv("logs/runs/ch2_domain.csv", index=False)
D = ["全市场", "中证1000"]; ok = df.copy()
for d in D: ok = ok[(ok[f"{d}|sparse"] != True) & (ok[f"{d}|nobt"] != True) & ok[f"{d}|ls"].notna() & (ok[f"{d}|cov"] >= 0.2)]
ok = ok[np.sign(ok["全市场|mono"]) == np.sign(ok["中证1000|mono"])]
for d in D: ok[f"{d}|aic"] = ok[f"{d}|ic"].abs(); ok[f"{d}|amono"] = ok[f"{d}|mono"].abs()
ok = ok[(np.sign(ok["全市场|ic"]) == np.sign(ok["全市场|mono"])) & (np.sign(ok["中证1000|ic"]) == np.sign(ok["中证1000|mono"]))].set_index("code")
print("两域可评且方向一致:", len(ok), "/", len(df))
cand = ok[(ok["全市场|aic"] >= 0.05) & (ok["中证1000|aic"] >= 0.05)]; print("|IC|≥0.05 两域候选:", len(cand))
# 截面秩相关 (r55 分数, 抽样日期)
S = {c: pd.read_parquet(FD / "r55" / "factors" / c / "score.parquet") for c in cand.index}
for c in S: S[c].index = pd.to_datetime(S[c].index)
dates = sorted(set.intersection(*[set(s.index) for s in S.values()]))[::10]
acc = None; cnt = None; cl = list(cand.index)
for d in dates:
    F = pd.DataFrame({c: S[c].loc[d] for c in cl}).rank(); Cm = F.corr(min_periods=100).values; good = np.isfinite(Cm)
    acc = np.where(good, Cm, 0) if acc is None else acc + np.where(good, Cm, 0); cnt = good.astype(int) if cnt is None else cnt + good.astype(int)
M = pd.DataFrame(np.where(cnt > 0, acc / np.maximum(cnt, 1), np.nan), index=cl, columns=cl); M.to_csv("logs/runs/official_corr_ch2.csv")
def passes(c, ic, mdd, mono, ann):
    r = ok.loc[c]; return all(r[f"{d}|aic"] >= ic and r[f"{d}|mdd_abs"] >= -mdd and r[f"{d}|amono"] >= mono and r[f"{d}|ann_rel"] >= ann for d in D)
chosen = []
for ic in (0.10, 0.09, 0.08, 0.07, 0.06, 0.05):
    for mdd in (0.40, 0.50, 1.0):
        for mono in (0.95, 0.90, 0.80):
            for ann in (0.15, 0.08, 0.05, 0.0):
                pool = [c for c in cand.sort_values("全市场|ic", key=lambda s: -s.abs()).index if passes(c, ic, mdd, mono, ann) and c not in [x[0] for x in chosen]]
                lvl = f"IC≥{ic} 回撤≤{mdd:.0%} 单调≥{mono} 年化≥{ann:.0%}"
                for c in pool:
                    if all(abs(M.loc[c, x]) <= 0.5 for x, _ in chosen): chosen.append((c, lvl))
                    if len(chosen) >= 2: break
                if len(chosen) >= 2: break
            if len(chosen) >= 2: break
        if len(chosen) >= 2: break
    if len(chosen) >= 2: break
cols = ["name"] + [f"{d}|{k}" for d in D for k in ("ic", "ic_win", "mono", "ann_rel", "mdd_abs", "ls", "cov")]
pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 60)
for c, lvl in chosen: print(f"[{lvl}] {c} — {ok.loc[c, 'name']}"); print("   ", ok.loc[c, cols[1:]].astype(float).round(3).to_dict())
sel = [c for c, _ in chosen]; print("相关:\n", M.loc[sel, sel].round(2).to_string())
json.dump({"chosen": chosen}, open("logs/runs/official_selected_ch2.json", "w"), ensure_ascii=False, indent=1)
print("\n=== 全市场 |IC| 前 12 (两域) ===")
print(ok.sort_values("全市场|ic", key=lambda s: -s.abs())[cols].head(12).to_string(float_format=lambda v: f"{v:.3f}"))

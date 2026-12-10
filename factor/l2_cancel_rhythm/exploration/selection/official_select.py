"""正式因子筛选: 两域 (全市场+中证1000) 门槛 + 相关性 ≤0.6 贪心, 放松顺序 年化 → 单调性 → 回撤 (IC 最后)。"""
import pandas as pd, numpy as np, pathlib, itertools, json
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40); pd.set_option("display.max_colwidth", 70)
df = pd.read_csv("logs/runs/four_domain.csv"); D = ["全市场", "中证1000"]
ok = df.copy()
for d in D: ok = ok[(ok[f"{d}|sparse"] != True) & (ok[f"{d}|nobt"] != True) & ok[f"{d}|ls"].notna() & (ok[f"{d}|cov"] >= 0.2)]
ok = ok[np.sign(ok["全市场|mono"]) == np.sign(ok["中证1000|mono"])]
for d in D: ok[f"{d}|aic"] = ok[f"{d}|ic"].abs(); ok[f"{d}|amono"] = ok[f"{d}|mono"].abs()
ok = ok[(np.sign(ok["全市场|ic"]) == np.sign(ok["全市场|mono"])) & (np.sign(ok["中证1000|ic"]) == np.sign(ok["中证1000|mono"]))]
cand = ok[(ok["全市场|aic"] >= 0.08) & (ok["中证1000|aic"] >= 0.08) & (ok["全市场|amono"] >= 0.8) & (ok["中证1000|amono"] >= 0.8)].copy()
cand["sumic"] = cand["全市场|aic"] + cand["中证1000|aic"]; cand = cand.sort_values("sumic", ascending=False)
codes = cand.code.tolist(); print("候选", len(codes), flush=True)
FD = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds/r61/factors")
# 抽样日期上的截面秩相关均值
S = {}
for c in codes:
    s = pd.read_parquet(FD / c / "score.parquet"); s.index = pd.to_datetime(s.index); S[c] = s
dates = sorted(set.intersection(*[set(s.index) for s in S.values()])); dates = dates[::10]; print("抽样日期", len(dates), flush=True)
acc = None; cnt = None
for d in dates:
    F = pd.DataFrame({c: S[c].loc[d] for c in codes}).rank()
    Cm = F.corr(method="pearson", min_periods=100).values
    good = np.isfinite(Cm)
    acc = np.where(good, Cm, 0) if acc is None else acc + np.where(good, Cm, 0); cnt = good.astype(int) if cnt is None else cnt + good.astype(int)
M = pd.DataFrame(np.where(cnt > 0, acc / np.maximum(cnt, 1), np.nan), index=codes, columns=codes)
M.to_csv("logs/runs/official_corr.csv")
LADDER = [("L1 原条件", .10, .40, .95, .15), ("L2 年化→8%", .10, .40, .95, .08), ("L3 年化→5%", .10, .40, .95, .05), ("L4 年化不限", .10, .40, .95, 0),
          ("L5 单调→0.9", .10, .40, .90, 0), ("L6 单调→0.8", .10, .40, .80, 0), ("L7 回撤→50%", .10, .50, .80, 0), ("L8 回撤不限", .10, 1, .80, 0),
          ("L9 IC→0.09", .09, 1, .80, 0), ("L10 IC→0.08", .08, 1, .80, 0)]
def passes(r, ic, mdd, mono, ann): return all(r[f"{d}|aic"] >= ic and r[f"{d}|mdd_abs"] >= -mdd and r[f"{d}|amono"] >= mono and r[f"{d}|ann_rel"] >= ann for d in D)
chosen = []
for name, *args in LADDER:
    pool = [c for c in codes if passes(cand.set_index("code").loc[c], *args) and c not in [x[0] for x in chosen]]
    for c in pool:
        if all(abs(M.loc[c, x]) <= 0.6 for x, _ in chosen): chosen.append((c, name))
        if len(chosen) >= 3: break
    print(f"{name}: 通过 {len(pool)} 个, 累计选中 {len(chosen)}")
    if len(chosen) >= 3: break
print("\n=== 正式因子 (贪心, 相关 ≤0.6) ===")
cols = ["code", "name"] + [f"{d}|{k}" for d in D for k in ("ic", "ic_win", "mono", "ann_rel", "mdd_abs", "ls")]
for c, lvl in chosen:
    r = cand.set_index("code").loc[c]; print(lvl, "|", c, "|", r["name"]); print("   ", {k: round(float(r[k]), 3) for k in cols[2:]})
print("相关矩阵:\n", M.loc[[c for c, _ in chosen], [c for c, _ in chosen]].round(2).to_string())
# 备选: 与已选相关 ≤0.6 的下一梯队
print("\n=== L2 级 (IC≥0.10 单调≥0.95 回撤≤40% 年化≥8%) 全部通过者与其相关 ===")
l2 = [c for c in codes if passes(cand.set_index("code").loc[c], .10, .40, .95, .08)]
print(M.loc[l2, l2].round(2).to_string())
json.dump({"chosen": chosen, "L2": l2}, open("logs/runs/official_selected.json", "w"), ensure_ascii=False, indent=1)

"""最终正式因子筛选 (用户 2026-09-21 规则):
硬条件 = 两域多头组名次第一 + 两域覆盖率 >80%; 只在 TWAP 池 (VWAP 因子全部抛弃)。
八个维度各取前 2 名 (共 16): IC 正/负、IC 胜率 正向/反向、单调性 正/负、多头超额最高、多头回撤最小。
再算两两截面秩相关, 贪心保留组内最大相关最小的 3–5 个。
"""
import json, re, pathlib, itertools, numpy as np, pandas as pd
FD = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds")
NAMES = {}
for f in ("factor_grid_full.py", "factor_smooth_variants.py"):
    p = pathlib.Path("factor/panyue/l2_cancel_rhythm/exploration") / f
    if p.exists(): NAMES.update(dict(re.findall(r'factor_code = "(L2C[0-9A-Z_]+)"\s*\n\s*factor_name = "([^"]+)"', p.read_text())))
d = json.load(open("logs/runs/bench_data.json"))
rows = []
for c, v in d["fac"].items():
    if v["f"] != "twap": continue
    a, b = v["m"].get("A"), v["m"].get("B")
    if not a or not b: continue
    rows.append(dict(code=c, name=NAMES.get(c, v["n"]), sm=v["sm"], cell=v["cell"],
                     rkA=a["rk"], rkB=b["rk"], cov=min(a["cov"], b["cov"]),
                     ic=a["ic"], icw=a["icw"], mono=a["mono"], ar=a["ar"], ae=a["ae"], md=a["md"], ls=a["ls"],
                     icB=b["ic"], monoB=b["mono"], arB=b["ar"]))
t = pd.DataFrame(rows)
h = t[(t["rkA"] == 1) & (t["rkB"] == 1) & (t["cov"] > 0.8)].copy().set_index("code")
print(f"TWAP 池 {len(t)} → 硬条件 (两域多头名次第一 + 覆盖率>80%) {len(h)}")
pos, neg = h[h["ic"] > 0], h[h["ic"] < 0]
picks = {
    "IC 最高 (正向)":      pos.nlargest(2, "ic").index.tolist(),
    "IC 最低 (负向)":      neg.nsmallest(2, "ic").index.tolist(),
    "IC 胜率最高 (正向)":  pos.nlargest(2, "icw").index.tolist(),
    "IC 胜率最低 (负向)":  neg.nsmallest(2, "icw").index.tolist(),
    "单调性最高 (正向)":   h.nlargest(2, "mono").index.tolist(),
    "单调性最低 (负向)":   h.nsmallest(2, "mono").index.tolist(),
    "多头超额最高":        h.nlargest(2, "ar").index.tolist(),
    "多头回撤最小":        h.nlargest(2, "md").index.tolist(),
}
sel = []
for k, v in picks.items():
    print(f"  {k:18s}: " + " · ".join(f"{c} ({h.loc[c,'name']})" for c in v))
    sel += v
uniq = sorted(set(sel)); print(f"\n16 个入围 (去重后 {len(uniq)} 个)")
S = {}
for c in uniq:
    s = pd.read_parquet(FD / "r65" / "factors" / c / "score.parquet"); s.index = pd.to_datetime(s.index); S[c] = s
dates = sorted(set.intersection(*[set(s.index) for s in S.values()]))[::10]
acc = cnt = None
for dt in dates:
    F = pd.DataFrame({c: S[c].loc[dt] for c in uniq}).rank(); C = F.corr(min_periods=100).values; g = np.isfinite(C)
    acc = np.where(g, C, 0) if acc is None else acc + np.where(g, C, 0); cnt = g.astype(int) if cnt is None else cnt + g.astype(int)
M = pd.DataFrame(np.where(cnt > 0, acc / np.maximum(cnt, 1), np.nan), index=uniq, columns=uniq)
M.to_csv("logs/runs/final_corr.csv")
pd.set_option("display.width", 300); pd.set_option("display.max_colwidth", 40)
print("\n=== 入围 16 (按 |单调性| 排) ===")
print(h.loc[uniq, ["name", "sm", "mono", "ic", "icw", "ar", "ae", "md", "ls", "cov", "monoB", "icB", "arB"]]
      .sort_values("mono", key=abs, ascending=False).to_string(float_format=lambda v: f"{v:.3f}"))
# 贪心: 组内最大两两 |相关| 最小的 k 个
def best_subset(k):
    best, bv = None, 9
    for comb in itertools.combinations(uniq, k):
        mx = max(abs(M.loc[a, b]) for a, b in itertools.combinations(comb, 2))
        if mx < bv: bv, best = mx, comb
    return best, bv
print("\n=== 组内最大两两相关最小的子集 ===")
res = {}
for k in (3, 4, 5):
    comb, mx = best_subset(k)
    print(f"  {k} 个 (组内最大 |相关| {mx:.3f}): " + " · ".join(f"{c}" for c in comb))
    for c in comb: print(f"      {c:32s} {h.loc[c,'name']}")
    res[k] = {"codes": list(comb), "max_corr": round(float(mx), 3)}
json.dump({"hard_pool": len(h), "picks": picks, "shortlist": uniq, "subsets": res}, open("logs/runs/final_selection.json", "w"), ensure_ascii=False, indent=1)
print("\n相关矩阵 (入围 16):"); print(M.round(2).to_string())

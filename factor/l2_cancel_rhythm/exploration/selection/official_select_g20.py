"""20 组版正式因子筛选 (用户 2026-09-21): 单调性优先级最高 (20 组 Spearman), 再 IC, 再回撤, 再年化; 每章 2 个, 同章相关 ≤0.5.
读 r65 (全市场 20 组) / r66 (中证1000 20 组); 多头超额同时给「对市值加权基准」与「对同池等权」两口径."""
import os, sys, re, json, pathlib, numpy as np, pandas as pd
os.environ.setdefault("VG_GRID", "c5"); sys.path.insert(0, "logs/runs"); sys.path.insert(0, ".")
from vg_data import read
FD = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds"); D = ["全市场", "中证1000"]; RD = {"全市场": "r65", "中证1000": "r66"}
src = pathlib.Path("factor/panyue/l2_cancel_rhythm/exploration/factor_grid_full.py").read_text()
NAMES = dict(re.findall(r'factor_code = "(L2C[0-9A-Z_]+)"\s*\n\s*factor_name = "([^"]+)"', src))
codes = json.load(open("logs/runs/g20_codes.json"))
ann = lambda s: float(s.iloc[-1] / s.iloc[0]) ** (244 / max(len(s) - 1, 1)) - 1
rows = []
for c in codes:
    r = {"code": c, "name": NAMES.get(c, c), "family": "无VWAP" if not c.startswith(("L2C3_VG", "L2C4_", "L2C5_")) else "VWAP"}
    for d in D:
        p = FD / RD[d] / "factors" / c
        if not (p / "summary.parquet").exists(): r[f"{d}|nobt"] = True; continue
        rec = read(p, series=False, dom_label=d)
        for k in ("ls", "ann_rel", "ic", "ic_win", "mono", "mdd_abs", "cov", "sparse", "nobt"): r[f"{d}|{k}"] = rec.get(k)
        try:
            gn = pd.read_parquet(p / "group_nav.parquet"); neg = (rec.get("mono") or 0) < 0; li = 0 if neg else gn.shape[1] - 1
            r[f"{d}|ann_ew"] = ann(gn.iloc[:, li] / gn.mean(axis=1)); r[f"{d}|n_groups"] = gn.shape[1]
        except Exception: r[f"{d}|ann_ew"] = None
    rows.append(r)
df = pd.DataFrame(rows); df.to_csv("logs/runs/g20_domain.csv", index=False)
ok = df.copy()
for d in D: ok = ok[(ok[f"{d}|sparse"] != True) & (ok[f"{d}|nobt"] != True) & ok[f"{d}|ls"].notna() & (ok[f"{d}|cov"] >= 0.2)]
ok = ok[np.sign(ok["全市场|mono"]) == np.sign(ok["中证1000|mono"])]
for d in D: ok[f"{d}|aic"] = ok[f"{d}|ic"].abs(); ok[f"{d}|amono"] = ok[f"{d}|mono"].abs()
ok = ok[(np.sign(ok["全市场|ic"]) == np.sign(ok["全市场|mono"])) & (np.sign(ok["中证1000|ic"]) == np.sign(ok["中证1000|mono"]))].set_index("code")
print("20 组两域可评且方向一致:", len(ok), "/", len(df), "| 已回测", int(df["全市场|ls"].notna().sum()), "/", int(df["中证1000|ls"].notna().sum()))
def caliber(code):
    if code.startswith(("L2C3_VG", "L2C4_", "L2C5_")): return "VWAP"
    if re.search(r"_(CNT|AMT|FILL|AVGAMT)$", code) or "SV_AMT_" in code or "SV_AVGAMT_" in code: return "水平量"
    return "无VWAP-alpha型"
ok["口径"] = ok.index.map(caliber)
def corr_matrix(cl, rd):
    S = {c: pd.read_parquet(FD / rd / "factors" / c / "score.parquet") for c in cl}
    for c in S: S[c].index = pd.to_datetime(S[c].index)
    dates = sorted(set.intersection(*[set(s.index) for s in S.values()]))[::10]; acc = None; cnt = None
    for d in dates:
        F = pd.DataFrame({c: S[c].loc[d] for c in cl}).rank(); Cm = F.corr(min_periods=100).values; g = np.isfinite(Cm)
        acc = np.where(g, Cm, 0) if acc is None else acc + np.where(g, Cm, 0); cnt = g.astype(int) if cnt is None else cnt + g.astype(int)
    return pd.DataFrame(np.where(cnt > 0, acc / np.maximum(cnt, 1), np.nan), index=cl, columns=cl)
def ladder(pool, M, want=2):
    def passes(c, mono, ic, mdd, ann_):
        r = pool.loc[c]; return all(r[f"{d}|amono"] >= mono and r[f"{d}|aic"] >= ic and r[f"{d}|mdd_abs"] >= -mdd and r[f"{d}|ann_rel"] >= ann_ for d in D)
    chosen = []
    for mono in (0.95, 0.90, 0.85, 0.80):
        for ic in (0.10, 0.09, 0.08, 0.07, 0.06, 0.05):
            for mdd in (0.40, 0.50, 1.0):
                for ann_ in (0.15, 0.08, 0.05, 0.0):
                    for c in [c for c in pool.sort_values("全市场|amono", ascending=False).index if passes(c, mono, ic, mdd, ann_) and c not in [x[0] for x in chosen]]:
                        if all(abs(M.loc[c, x]) <= 0.5 for x, _ in chosen): chosen.append((c, f"单调≥{mono} IC≥{ic} 回撤≤{mdd:.0%} 年化≥{ann_:.0%}"))
                        if len(chosen) >= want: return chosen
    return chosen
cols = ["name"] + [f"{d}|{k}" for d in D for k in ("mono", "ic", "ic_win", "ann_rel", "ann_ew", "mdd_abs", "ls", "cov")]
pd.set_option("display.width", 260); pd.set_option("display.max_colwidth", 52)
out = {}
for fam, sel_fn in (("ch2", lambda o: o[o.口径 == "无VWAP-alpha型"]), ("ch2_all", lambda o: o[o.口径 != "VWAP"]), ("ch3", lambda o: o[o.口径 == "VWAP"])):
    pool = sel_fn(ok)
    if len(pool) < 2: print(fam, "池不足"); continue
    cl = list(pool.sort_values("全市场|aic", ascending=False).head(400).index); M = corr_matrix(cl, RD["全市场"]); pool = pool.loc[cl]
    ch = ladder(pool, M); print(f"\n=== {fam} ({len(pool)} 候选) ===")
    for c, lvl in ch: print(f"[{lvl}] {c} — {pool.loc[c, 'name']}"); print("   ", pool.loc[c, cols[1:]].astype(float).round(3).to_dict())
    if len(ch) == 2: print("相关:", round(float(M.loc[ch[0][0], ch[1][0]]), 3))
    out[fam] = {"chosen": ch, "corr": (float(M.loc[ch[0][0], ch[1][0]]) if len(ch) == 2 else None)}
    print("单调性前 8:"); print(pool.sort_values("全市场|amono", ascending=False)[cols].head(8).to_string(float_format=lambda v: f"{v:.3f}"))
json.dump(out, open("logs/runs/official_selected_g20.json", "w"), ensure_ascii=False, indent=1)

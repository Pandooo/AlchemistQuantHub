"""正式因子章数据导出 (方向已处理): 多头端 = 单调性为负时的最低分组 (第 0 组)。相对净值 = 组净值 ÷ 基准净值。"""
import os, sys, json, re, pathlib, numpy as np, pandas as pd
os.environ.setdefault("VG_GRID", "c5"); sys.path.insert(0, "logs/runs"); sys.path.insert(0, ".")
from vg_data import bench_for
FD = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds"); four = pd.read_csv("logs/runs/g20_domain.csv").set_index("code")
four10 = pd.concat([pd.read_csv("logs/runs/four_domain.csv"), pd.read_csv("logs/runs/ch2_domain.csv")]).drop_duplicates("code").set_index("code")
ALL = json.load(open("logs/runs/official_selected_all.json")); sel = [(c, lvl, "ch2") for c, lvl in ALL["ch2"]] + [(c, lvl, "ch3") for c, lvl in ALL["ch3"]]
src = pathlib.Path("factor/panyue/l2_cancel_rhythm/exploration/factor_grid_full.py").read_text()
ROUND = {"L2C3_VG_": "r55", "L2C4_": "r57", "L2C5_": "r59"}
def rnd(c, dom, ch):
    return "r65" if dom == "全市场" else "r66"   # 20 组轮次 (2026-09-21 用户: 分 20 组再测)
def cls_info(c):
    i = src.find(f'factor_code = "{c}"'); start = src.rfind("\nclass ", 0, i); end = src.find("\nclass ", i); body = src[start:end if end > 0 else None]
    g = lambda k: (re.search(rf'{k}\s*=\s*"([^"]*)"', body) or [None, None])[1]
    deps = re.findall(r'format\("([^"]+)"\)', body)
    return {"class": re.search(r"class\s+(\w+)", body).group(1), "factor_name": g("factor_name"), "description": g("description"), "deps": deps, "calc": body[body.find("def calc"):].strip()}
ann = lambda s: float(s.iloc[-1] / s.iloc[0]) ** (244 / max(len(s) - 1, 1)) - 1
mdd = lambda s: float((s / s.cummax() - 1).min())
out = {"factors": [], "roles": {}}
for k, (c, lvl, ch) in enumerate(sel):
    rec = {"code": c, "level": lvl, "chapter": ch, "meta": cls_info(c), "metrics": {}, "domains": {}}
    for dom in ("全市场", "中证1000"):
        if f"{dom}|ic" not in four.columns or pd.isna(four.loc[c, f"{dom}|ic"]): rec["metrics"][dom] = None; continue
        rec["metrics"][dom] = {kk: (None if pd.isna(four.loc[c, f"{dom}|{kk}"]) else round(float(four.loc[c, f"{dom}|{kk}"]), 4)) for kk in ("ic", "ic_win", "mono", "ann_rel", "ann_ew", "mdd_abs", "ls", "cov")}
        rec["metrics"][dom]["mono10"] = None if (c not in four10.index or f"{dom}|mono" not in four10.columns or pd.isna(four10.loc[c, f"{dom}|mono"])) else round(float(four10.loc[c, f"{dom}|mono"]), 4)
    for dom in ("全市场", "中证1000"):
        d = FD / rnd(c, dom, ch) / "factors" / c
        gn = pd.read_parquet(d / "group_nav.parquet"); ln = pd.read_parquet(d / "long_nav.parquet"); ic = pd.read_parquet(d / "ic_series.parquet").iloc[:, 0]
        gn.index = pd.to_datetime(gn.index); ln.index = pd.to_datetime(ln.index); ic.index = pd.to_datetime(ic.index)
        b = bench_for(dom, gn.index); b = pd.Series(np.asarray(b, dtype=float), index=gn.index) if not isinstance(b, pd.Series) else b.reindex(gn.index)
        neg = four.loc[c, f"{dom}|mono"] < 0; li = 0 if neg else gn.shape[1] - 1; si = gn.shape[1] - 1 if neg else 0
        rel = gn.div(b, axis=0); rel = rel / rel.iloc[0]
        long_abs = gn.iloc[:, li] / gn.iloc[0, li]; long_rel = rel.iloc[:, li]; short_rel = rel.iloc[:, si]; ls = long_rel / short_rel
        sgn = -1.0 if neg else 1.0; ics = ic * sgn; cum = ics.fillna(0).cumsum()
        step = max(1, len(gn) // 320); ix = list(range(0, len(gn), step)) + ([len(gn) - 1] if (len(gn) - 1) % step else [])
        dates = [gn.index[i].strftime("%Y-%m-%d") for i in ix]
        yr = {}
        for y, g in ics.groupby(ics.index.year):
            lr = long_rel[long_rel.index.year == y]; lsy = ls[ls.index.year == y]; la = long_abs[long_abs.index.year == y]
            yr[str(y)] = {"ic": round(float(g.mean()), 4), "ic_win": round(float((g > 0).mean()), 3), "n": int(g.size),
                          "long_rel": round(float(lr.iloc[-1] / lr.iloc[0] - 1), 4) if len(lr) > 1 else None, "long_abs": round(float(la.iloc[-1] / la.iloc[0] - 1), 4) if len(la) > 1 else None,
                          "ls": round(float(lsy.iloc[-1] / lsy.iloc[0] - 1), 4) if len(lsy) > 1 else None}
        rec["domains"][dom] = {"long_group": int(li), "dates": dates, "groups_rel": {f"G{j+1}": [round(float(rel.iloc[i, j]), 4) for i in ix] for j in range(gn.shape[1])},
                               "long_abs": [round(float(long_abs.iloc[i]), 4) for i in ix], "bench_abs": [round(float(b.iloc[i] / b.iloc[0]), 4) for i in ix],
                               "long_rel": [round(float(long_rel.iloc[i]), 4) for i in ix], "ls": [round(float(ls.iloc[i]), 4) for i in ix],
                               "cum_ic": [round(float(cum.reindex(gn.index).ffill().iloc[i]), 4) for i in ix],
                               "stats": {"long_ann_abs": round(ann(long_abs) * 100, 2), "long_ann_rel": round(ann(long_rel) * 100, 2), "ls_ann": round(ann(ls) * 100, 2), "long_mdd_abs": round(mdd(long_abs) * 100, 2), "long_mdd_rel": round(mdd(long_rel) * 100, 2),
                                         "ic_mean": round(float(ics.mean()), 4), "ic_win": round(float((ics > 0).mean()), 3), "icir": round(float(ics.mean() / ics.std()), 3)},
                               "yearly": yr, "group_ann_rel": [round(ann(rel.iloc[:, j]) * 100, 2) for j in range(gn.shape[1])]}
    out["factors"].append(rec)
out["roles"] = {}
for i, (c, lvl, ch) in enumerate([x for x in sel if x[2] == "ch2"]): out["roles"][c] = '第二章 无 VWAP 因子 ' + '①②'[i]
for i, (c, lvl, ch) in enumerate([x for x in sel if x[2] == "ch3"]): out["roles"][c] = ('第三章 VWAP 因子 A' if i == 0 else '第三章 备选 (与 A 相关 ≥0.6)')
out["corr_ch2"] = ALL.get("corr_ch2"); out["corr_ch3"] = ALL.get("corr_ch3"); out["rule"] = ALL.get("rule"); out["hard_pass"] = ALL.get("hard_pass"); out["tilt"] = ALL.get("tilt")
ch2m = pd.read_csv("logs/runs/g20_domain.csv").set_index("code")
out["alt_ch2"] = [{"code": c, "level": l, "name": ch2m.loc[c, "name"], **{f"{d}|{k}": (None if pd.isna(ch2m.loc[c, f"{d}|{k}"]) else round(float(ch2m.loc[c, f"{d}|{k}"]), 3)) for d in ("全市场", "中证1000") for k in ("ic", "mono", "ann_rel", "ann_ew", "mdd_abs", "ls")}} for c, l in ALL.get("ch2_mechanical", [])]
json.dump(out, open("logs/runs/factor_report_data.json", "w"), ensure_ascii=False)
for f in out["factors"]:
    print(f["code"], "| deps", f["meta"]["deps"])
    for dom in ("全市场", "中证1000"): print("  ", dom, f["domains"][dom]["stats"], "| 十组相对年化", f["domains"][dom]["group_ann_rel"])

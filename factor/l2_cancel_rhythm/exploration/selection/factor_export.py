"""正式因子章数据导出 (方向已处理): 多头端 = 单调性为负时的最低分组 (第 0 组)。相对净值 = 组净值 ÷ 基准净值。
正式因子名单以 SPEC §6.4 为准 (2026-10-13 用户看复选页后指定两个, 见 E18); 复选漏斗读 logs/runs/robust_review_data.json。"""
import os, sys, json, re, pathlib, numpy as np, pandas as pd
os.environ.setdefault("VG_GRID", "c5"); sys.path.insert(0, "logs/runs"); sys.path.insert(0, ".")
from vg_data import bench_for
FD = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds"); from vg_data import read as _vgread   # 现场读回测产物, 池外因子也能取到
OFFICIAL = ["L2C3_TINY_ALL_AVGAMT_N5", "L2C3_DIFF_OC_TINY_N5"]          # SPEC §6.4
RULE = "稳健门槛 (样本 ≥100 笔/股/天 · 条件 ≤2 类 · 两域单调 |ρ|≥0.8 同向 · 覆盖率 >80% · |IC|≥0.03) 圈出候选批次 → 用户看两域分组柱状图与净值指定"
RV = json.load(open("logs/runs/robust_review_data.json"))
sel = [(c, "终版两因子 (用户 2026-10-13 指定)", "ch2") for c in OFFICIAL]
src = "".join(pathlib.Path(f"factor/panyue/l2_cancel_rhythm/exploration/{f}").read_text() for f in ("factor_grid_full.py", "factor_smooth_variants.py"))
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
        _r = _vgread(FD / rnd(c, dom, ch) / "factors" / c, series=False, dom_label=dom)
        rec["metrics"][dom] = {kk: (None if _r.get(vk) is None else round(float(_r[vk]), 4)) for kk, vk in
                               (("ic", "ic"), ("ic_win", "ic_win"), ("mono", "mono"), ("ann_rel", "ann_rel"), ("mdd_abs", "mdd_abs"), ("ls", "ls"), ("cov", "cov"))}
        rec["metrics"][dom]["mono10"] = None
        _gn = pd.read_parquet(FD / rnd(c, dom, ch) / "factors" / c / "group_nav.parquet")
        _li = 0 if (rec["metrics"][dom]["mono"] or 0) < 0 else _gn.shape[1] - 1
        rec["metrics"][dom]["ann_ew"] = round(ann(_gn.iloc[:, _li] / _gn.mean(axis=1)), 4)    # 多头组相对同池等权 (20 组均值)
    for dom in ("全市场", "中证1000"):
        d = FD / rnd(c, dom, ch) / "factors" / c
        gn = pd.read_parquet(d / "group_nav.parquet"); ln = pd.read_parquet(d / "long_nav.parquet"); ic = pd.read_parquet(d / "ic_series.parquet").iloc[:, 0]
        gn.index = pd.to_datetime(gn.index); ln.index = pd.to_datetime(ln.index); ic.index = pd.to_datetime(ic.index)
        b = bench_for(dom, gn.index); b = pd.Series(np.asarray(b, dtype=float), index=gn.index) if not isinstance(b, pd.Series) else b.reindex(gn.index)
        neg = (rec["metrics"][dom]["mono"] or 0) < 0; li = 0 if neg else gn.shape[1] - 1; si = gn.shape[1] - 1 if neg else 0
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
for i, (c, lvl, ch) in enumerate([x for x in sel if x[2] == "ch2"]): out["roles"][c] = '正式因子 ' + '①②③④⑤'[i]
for i, (c, lvl, ch) in enumerate([x for x in sel if x[2] == "ch3"]): out["roles"][c] = '第三章 备选'
S = {c: pd.read_parquet(FD / "r65" / "factors" / c / "score.parquet") for c in OFFICIAL}
for v in S.values(): v.index = pd.to_datetime(v.index)
_ds = sorted(set.intersection(*[set(v.index) for v in S.values()]))[::10]          # 每 10 个交易日一个截面
out["corr_ch2"] = round(float(np.nanmean([S[OFFICIAL[0]].loc[d].rank().corr(S[OFFICIAL[1]].loc[d].rank()) for d in _ds])), 3)
out["corr_ch3"] = None; out["rule"] = RULE; out["tilt"] = None
out["screen"] = {"funnel": RV["funnel"], "n_total": RV["n_total"], "n_cells": RV["n_cells"], "n_batch": len(RV["batch"])}
out["alt_ch2"] = []
json.dump(out, open("logs/runs/factor_report_data.json", "w"), ensure_ascii=False)
for f in out["factors"]:
    print(f["code"], "| deps", f["meta"]["deps"])
    for dom in ("全市场", "中证1000"): print("  ", dom, f["domains"][dom]["stats"], "| 十组相对年化", f["domains"][dom]["group_ann_rel"])

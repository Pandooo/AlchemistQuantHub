"""第三章 (VWAP 约束) 数据导出: 直方图序列 / 节拍抬升表 / 语义拆解 / 因子距离梯度 / 无 VWAP 口径对照。"""
import os, sys, json, re, numpy as np, pandas as pd, pathlib
os.environ.setdefault("VG_GRID", "c5"); sys.path.insert(0, "logs/runs"); sys.path.insert(0, ".")
from vg_data import read
C = pd.read_parquet("logs/runs/vwap_filter_rhythm_counts.parquet")
def series(df): return df.groupby("surv")["n"].sum().reindex(range(0, 10001), fill_value=0)
hist = {}
for hs in (False, True):
    for size in ("big", "tiny"):
        base = C[(C.hs300 == hs) & (C["size"] == size)] if hs else C[C["size"] == size]
        for lab, sub in (("near", base[base.dist == "d0_le0.3"]), ("far", base[base.dist.isin(["d3_4-8", "d4_ge8"])]), ("all", base)):
            s = series(sub); tot = int(s.sum()); dens = (s / tot * 100).round(4)
            hist[f"{'hs300' if hs else 'allA'}_{size}_{lab}"] = {"n": tot, "pct": dens.tolist()}
lift = pd.read_csv("logs/runs/vwap_filter_rhythm_table.csv"); sub = pd.read_csv("logs/runs/vwap_filter_subsec_table.csv")
sem = pd.read_parquet("logs/runs/vwap_dist_semantics_sample.parquet"); far = sem[sem.d.abs() >= 0.04]; lim = far[far.order_type.isin(["0", "A", "2"])]
g = lim.gap.abs(); s_ = lim.s.abs()
semantics = {"n_all": int(len(sem)), "n_far": int(len(far)), "far_share": round(len(far) / len(sem), 4),
             "placeholder_share": round(float(far.order_type.isin(["U", "1"]).mean()), 4),
             "gap_bins": {"<0.5%": round(float((g < .005).mean()), 3), "0.5–2%": round(float(((g >= .005) & (g < .02)).mean()), 3), "2–4%": round(float(((g >= .02) & (g < .04)).mean()), 3), "≥4%": round(float((g >= .04).mean()), 3)},
             "stock_dev_bins": {"<1%": round(float((s_ < .01).mean()), 3), "1–3%": round(float(((s_ >= .01) & (s_ < .03)).mean()), 3), "≥3%": round(float((s_ >= .03).mean()), 3)},
             "stock_dev_median": round(float(s_.median()), 4),
             "dir_sign": {"买·高于VWAP": round(float(((lim.direction == 1) & (lim.d > 0)).mean()), 3), "买·低于VWAP": round(float(((lim.direction == 1) & (lim.d < 0)).mean()), 3),
                          "卖·高于VWAP": round(float(((lim.direction == -1) & (lim.d > 0)).mean()), 3), "卖·低于VWAP": round(float(((lim.direction == -1) & (lim.d < 0)).mean()), 3)},
             "orderpair_2020": {"days": ["20200803", "20200804"], "far_n": [355, 352], "touch0": [0.870, 0.795], "lv1_3": [0.039, 0.094], "lv4_10": [0.011, 0.023], "gt10": [0.079, 0.088], "ref_gap_lt05": [0.918, 0.855], "near_touch0_control": [0.588, 0.721]},
             "by_day": [{"date": d, "n": int(len(x)), "far_share": round(float((x.d.abs() >= .04).mean()), 3), "far_touch": round(float((x[x.d.abs() >= .04].gap.abs() < .005).mean()), 3), "far_stockdev3": round(float((x[x.d.abs() >= .04].s.abs() >= .03).mean()), 3)} for d, x in sem.groupby("date")]}
grad = pd.read_csv("logs/runs/vwap_factor_gradient.csv")
# 无 VWAP 口径 (第三章 178 个非网格因子, r55 全市场) 对照
FD = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds/r55/factors")
src = pathlib.Path("factor/panyue/l2_cancel_rhythm/exploration/factor.py").read_text()
NAMES = dict(re.findall(r'factor_code = "(L2C[0-9A-Z_]+)"\s*\n\s*factor_name = "([^"]+)"', src))
rows = []
for d in sorted(FD.iterdir()):
    if not d.is_dir() or d.name.startswith("L2C3_VG"): continue
    r = read(d, series=False, dom_label="全市场"); rows.append(dict(code=d.name, name=NAMES.get(d.name, d.name), ic=r.get("ic"), mono=r.get("mono"), ann_rel=r.get("ann_rel"), ls=r.get("ls"), mdd=r.get("mdd_abs"), cov=r.get("cov")))
nv = pd.DataFrame(rows); nv["aic"] = nv.ic.abs()
four = pd.read_csv("logs/runs/four_domain.csv")
def summ(df, lab):
    ok = df[df.ls.notna()] if "ls" in df else df
    return {"family": lab, "n": int(len(df)), "n_dir": int(ok.ls.notna().sum()), "ls_median": round(float(ok.ls.median()), 3), "ls_p90": round(float(ok.ls.quantile(.9)), 3), "ls_max": round(float(ok.ls.max()), 3),
            "aic_median": round(float(df.aic.median()), 3), "aic_p90": round(float(df.aic.quantile(.9)), 3), "aic_max": round(float(df.aic.max()), 3)}
fam = [summ(nv, "第三章 无 VWAP 口径 (178)")]
for pref, lab in (("L2C3_VG_", "VWAP 网格 4 档 (848)"), ("L2C4_", "第四轮 VWAP 8 档 (192)"), ("L2C5_", "第五轮 存活×距离 (224)")):
    x = four[four.code.str.startswith(pref)].rename(columns={"全市场|ls": "ls", "全市场|ic": "ic"}); x["aic"] = x.ic.abs(); fam.append(summ(x, lab))
top_nv = nv.sort_values("aic", ascending=False).head(8)[["code", "name", "ic", "mono", "ann_rel", "ls", "mdd"]].round(3).to_dict("records")
out = {"hist": hist, "lift": lift.round(3).to_dict("records"), "subsec": sub.round(3).to_dict("records"), "semantics": semantics, "gradient": grad.round(3).to_dict("records"), "families": fam, "top_novwap": top_nv}
json.dump(out, open("logs/runs/vwap_report_data.json", "w"), ensure_ascii=False)
print(json.dumps(fam, ensure_ascii=False, indent=1)); print(pd.DataFrame(top_nv).to_string(index=False)); print("semantics", json.dumps(semantics["gap_bins"]), semantics["stock_dev_bins"], semantics["dir_sign"])

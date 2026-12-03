"""「风格增强与基金复现」看板的数据: 从 r17–r27 已落盘的结果汇成若干份小表, 落 rounds/fund_dashboard/data/。
只汇总与对齐, 不做新的研究计算 (每期各部分的贡献 = 滞后权重 × 该部分当期收益, 是已落盘两项的乘积)。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/build_fund_dashboard_data.py"""
from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import domain_lib as DL  # noqa: E402
import r17_lib as RL  # noqa: E402
import r17_sel as SEL  # noqa: E402
from r17_lib import CN, EL, PL, STY  # noqa: E402

R = PL.ROUNDS
OUT = HERE.parents[1] / "rounds" / "fund_dashboard" / "data"
OUT.mkdir(parents=True, exist_ok=True)
SN = [CN[s] for s in STY]; KEY = dict(zip(SN, STY))                                  # 低波红利 → lvd …
GK = {"近 10 年前 5%": "10y", "近 5 年前 5%": "5y", "近 3 年前 5%": "3y"}
T0, TS, TR, sig, ext = DL.T0, DL.TS, DL.TR, DL.sig, DL.C.P["exit"]
jl = lambda p: json.loads((R / p).read_text(encoding="utf-8"))  # noqa: E731
ds = lambda d: pd.Timestamp(d).strftime("%Y-%m-%d")  # noqa: E731
SIDX = {d: i for i, d in enumerate(DL.sig)}
xd = lambda d: pd.Timestamp(DL.C.P["exit"][SIDX[d]]).strftime("%Y-%m-%d")  # 持有期结束日  # noqa: E731
BUILT = {}


def clean(v):
    if isinstance(v, (np.floating, float)):
        return None if (np.isnan(v) or np.isinf(v)) else float(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    return v


def save(name: str, rows: list[dict], nd: int = 3):
    rows = [{k: (round(v, nd) if isinstance(v, float) else v) for k, v in ((k, clean(v)) for k, v in r.items())} for r in rows]
    (OUT / f"{name}.json").write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n]\n", encoding="utf-8")
    BUILT[name] = {"rows": len(rows), "kb": round((OUT / f"{name}.json").stat().st_size / 1024, 1)}


S26, S27 = jl("r26/results/r26_summary.json"), jl("r27/results/r27_summary.json")
THETA = S27["采用的门槛"]
NEW, RES_A, RES_R, OLD_D, NOAI, CONTRACT = "新模型·持仓域", "残差也全A选·持仓域", "残差域内按残差收益选·持仓域", "上一轮·五风格域内选·持仓域", "不用AI类因子·持仓域", "新模型·合同域"
PK = pickle.loads((R / "r27" / "results" / "fund_detail.pkl").read_bytes())
RT = pd.read_csv(R / "r27" / "results" / "head_fund_skewed.csv", dtype={"基金": str})
S23 = jl("r23/results/r23_summary.json")

# ---------- 1. 各组: 几种做法并列
LAB = {"nodom": "不分域 · 全市场的风格增强", CONTRACT: "按合同域 · 现行模型", OLD_D: "按持仓域 · 五个风格都做 · 全部域内选因子", NOAI: "按持仓域 · 现行模型，但不用 AI 类因子",
       RES_A: "按持仓域 · 残差增强也在全 A 上选因子", RES_R: "按持仓域 · 残差增强在域内按残差收益选因子", NEW: "按持仓域 · 现行模型"}
rows = []
for gn, g in S27["各组"].items():
    nd = S23[gn]["对比"]["不分域"]
    rows.append({"id": f"{GK[gn]}-nodom", "group": GK[gn], "group_name": gn, "method": "nodom", "method_name": LAB["nodom"], "order": 1, "n": g["头部只数"], "fund_ann": g["头部等权年化%"], "model_ann": nd["组内等权: 模型年化%"],
                 "beaten": 100 - nd["跑赢模型的占比%"], "corr": nd["月度相关 (中位)"], "excess": nd["超额 (每年%)"], "pick": nd["选股"]["每年%"], "pick_t": nd["选股"]["t"], "pos": nd["仓位择时"]["每年%"], "sty": nd["风格择时"]["每年%"]})
    for i, key in enumerate((CONTRACT, OLD_D, NOAI, RES_A, RES_R, NEW)):
        c = g["对比"][key]
        mk = {CONTRACT: "contract", OLD_D: "old_d", NOAI: "noai", RES_A: "res_a", RES_R: "res_r", NEW: "new"}[key]
        rows.append({"id": f"{GK[gn]}-{mk}", "group": GK[gn], "group_name": gn, "method": mk, "method_name": LAB[key], "order": i + 2, "n": g["头部只数"], "fund_ann": g["头部等权年化%"],
                     "model_ann": c["模型年化 (组内等权)%"], "base_ann": c["只持有域内风格组合年化%"], "beaten": c["被模型跑赢的基金%"], "corr": c["月度相关中位"], "excess": c["超额 (每年%)"], "pick": c["选股 (每年%)"], "pick_t": c["选股t"],
                     "pos": c["仓位择时 (每年%)"], "sty": c["风格择时 (每年%)"]})
save("fd_groups", rows, 2)

# ---------- 2. 各组的净值与累计拆分、分年
rows, yrows = [], []
for gn in GK:
    e = PK["series"][f"{gn}|{NEW}"]; ea, ed = PK["series"][f"{gn}|{RES_A}"], PK["series"][f"{gn}|{NOAI}"]
    nav = lambda x: (1 + x).cumprod()  # noqa: E731
    f_, m_, b_, a_, d_ = nav(e["基金"]), nav(e["模型"]), nav(e["标准模型"]), nav(ea["模型"]), nav(ed["模型"])
    cp, cq, cs = e["选股(扣偏差)"].cumsum() * 100, e["仓位择时(扣偏差)"].cumsum() * 100, e["风格择时(扣偏差)"].cumsum() * 100
    for d in e.index:
        rows.append({"group": GK[gn], "date": xd(d), "fund": f_[d], "model": m_[d], "base": b_[d], "res_a": a_[d], "noai": d_[d], "pick": cp[d], "pos": cq[d], "sty": cs[d]})
    for y, v in S27["各组"][gn]["分年(新模型·持仓域)"].items():
        yrows.append({"id": f"{GK[gn]}-{y}", "group": GK[gn], "year": int(y), "fund": v["基金%"], "model": v["模型%"], "pick": v["选股%"]})
save("fd_group_nav", rows, 4); save("fd_group_year", yrows, 1)

# ---------- 3. 各域的模型
DT = pd.read_csv(R / "r26" / "results" / "domain_table.csv"); SLV = pd.read_csv(R / "r26" / "results" / "sleeve_table.csv")
OLD = pd.read_csv(R / "r24" / "results" / "selection_compare.csv")
V2 = {nm: DL.build_domain_v2(nm, mk, THETA) for nm, mk in DL.DOMAINS.items()}
rows, srows, nrows = [], [], []
lx = lambda a, b: np.log1p(a) - np.log1p(b)  # noqa: E731
for i, r in DT.iterrows():
    nm = r["域"]; d = V2[nm]
    rows.append({"domain": nm, "order": i, "type": r["类型"], "size": int(r["域内月均只数"]), "n_hold": int(r["持有只数"]), "sel": "全 A 选" if (r["选因子"] == "全A选" or nm == "全市场") else "域内选", "keep_now": r["最新保留"], "keep_n": r["平均保留个数"],
                 "ic": r["合成分域内秩相关均值"] * 100, "ic_win": r["合成分秩相关月胜率%"], "alpha_ex": r["残差部分比域基准每年多%"], "alpha_ir": r["残差部分信息比率"], "alpha_mdd": r["残差部分相对最大回撤%"], "alpha_h1": r["残差部分前段每年多%"],
                 "alpha_h2": r["残差部分后段每年多%"], "alpha_win": r["残差部分月度跑赢%"], "alpha_ann": r["残差部分年化%"], "bench_ann": r["域基准年化%"], "enh_ex": r["保留风格的增强比域基准每年多%(平均)"],
                 "enh_vs_base": r["保留风格的增强比域内风格组合每年多%(平均)"], "enh_mdd": r["保留风格的增强相对回撤%(平均)"],
                 "alt_ex": r["对照(全A选)残差部分比域基准每年多%"], "alt_r": r["对照(域内选·残差收益)残差部分比域基准每年多%"], "noai_ex": r["不用AI·残差部分比域基准每年多%"],
                 "noai_enh": r["不用AI·保留风格的增强比域基准每年多%(平均)"], "prev_a": r["上一轮(全A选·五风格去暴露)残差部分每年多%"], "prev_d": r["上一轮(域内选·五风格去暴露)残差部分每年多%"]})
    kp = d["keep"].loc[d["built"].values]; tl = d["tilt"].iloc[T0:TS]
    for s in SN:
        q = SLV[(SLV["域"] == nm) & (SLV["风格"] == s) & ((SLV["门槛"] == THETA) | SLV["门槛"].isna())]
        o = OLD[(OLD["域"] == nm) & (OLD["风格"] == s) & (OLD["口径"] == "全A选")]
        srows.append({"id": f"{nm}-{KEY[s]}", "domain": nm, "order": i, "type": r["类型"], "style": KEY[s], "style_name": s, "tilt": float(tl[s].mean()), "tilt_now": float(d["roll"][s].iloc[-1]), "keep_pct": float(kp[s].mean() * 100),
                      "kept_now": bool(d["keep"][s].iloc[-1]), "enh_ex": float(q["比域基准每年多%"].iloc[0]) if len(q) else None, "enh_vs_base": float(q["比域内风格组合每年多%"].iloc[0]) if len(q) else None,
                      "ir": float(q["信息比率"].iloc[0]) if len(q) else None, "mdd": float(q["相对最大回撤%"].iloc[0]) if len(q) else None, "months": int(q["月数"].iloc[0]) if len(q) else 0,
                      "all5_vs_base": float(o["每年多%"].iloc[0]) if len(o) else None})
    m, a_ = d["bench_net"], d["alpha_net"][d["sel_resid"]]; e = d["enh_net"][d["sel"]]
    cum = {"alpha": lx(a_, m).fillna(0).cumsum()} | {KEY[s]: lx(e[s], m).cumsum() for s in SN}
    for dte in m.index:
        if np.isnan(a_[dte]):
            continue
        nrows.append({"domain": nm, "date": xd(dte), "alpha": float(np.exp(cum["alpha"][dte])), **{KEY[s]: (float(np.exp(cum[KEY[s]][dte])) if not np.isnan(e.at[dte, s]) else None) for s in SN}})
save("fd_domains", rows, 2); save("fd_domain_style", srows, 2); save("fd_domain_nav", nrows, 4)
save("fd_theta", [{"theta": r["门槛"], "n": r["组合数"], "h1": r["前段中位"], "h2": r["后段中位"], "full": r["全样本中位"], "ir": r["信息比率中位"], "mdd": r["相对回撤中位"], "vs_base": r["比域内风格组合中位"], "picked": bool(r["门槛"] == THETA)}
                  for r in S26["门槛三档"]], 2)
save("fd_premise", [{"id": f"{r['门槛']}-{r['归类']}", "theta": r["门槛"], "kind": r["归类"], "n": S26["前提的检验(组合数)"][f"{r['门槛']}|{r['归类']}"], "enh_ex": r["增强比域基准每年多%"], "enh_vs_base": r["增强比域内风格组合每年多%"],
                     "base_ex": r["域内风格组合比域基准每年多%"], "ir": r["增强对域基准的信息比率"], "win": r["增强对域基准的月度跑赢%"]} for r in S26["前提的检验(中位数)"]], 2)

# ---------- 4. 逐只基金: 汇总与逐期
pre = NEW + ": "
frows = []
for _, r in RT.iterrows():
    frows.append({"id": f"{GK[r['组']]}-{r['基金']}", "group": GK[r["组"]], "fund": r["基金"], "name": r["简称"], "hd": r["持仓域"], "cd": r["合同域"], "cov": r["持仓域覆盖%"], "ann": r["窗口年化%"], "fund_ann": r[pre + "基金年化%"],
                  "model_ann": r[pre + "模型年化%"], "base_ann": r[pre + "只持有风格组合年化%"], "corr": r[pre + "月度相关"], "r2": r[pre + "回归解释比例"], "excess": r[pre + "超额%"], "pick": r[pre + "选股%"], "pos": r[pre + "仓位择时%"],
                  "sty": r[pre + "风格择时%"], "bias": r[pre + "估计偏差%"], "position": r[pre + "平均仓位"] * 100, "beat": bool(r[pre + "跑赢模型"]), "months": int(r[pre + "月数"]), "bench": r["业绩基准"],
                  "rset": "all"})
frows.sort(key=lambda r: (r["group"], -r["ann"]))
W0 = {"10y": "2016-07-29", "5y": "2021-07-30", "3y": "2023-07-31"}
USED = sorted({r["hd"] for r in frows if r["hd"] != "全市场"})                       # 残差增强用域内选的因子集; 全市场的域内选就是全 A 选
for r in frows:
    r["rset"] = f"res{USED.index(r['hd'])}" if r["hd"] in USED else "all"
SET_FROM = {"all": min(W0.values())} | {f"res{i}": min(W0[r["group"]] for r in frows if r["hd"] == nm) for i, nm in enumerate(USED)}
save("fd_funds", frows, 2)
AK = STY + ["b", "c"]; AN = SN + ["域基准", "现金"]
rows = []
for gn, gk in GK.items():
    for f, dd in PK["detail"][gn].items():
        hd = RT.loc[(RT["组"] == gn) & (RT["基金"] == f), "持仓域"].iloc[0]; d = V2[hd]
        RM = d["enh_net"][d["sel"]].assign(域基准=d["alpha_net"][d["sel_resid"]], 现金=0.0)[AN].reindex(dd.index).fillna(0.0)
        for dte, x in dd.iterrows():
            rec = {"g": gk, "f": f, "d": ds(dte), "fr": x["基金"] * 100, "mr": x["模型"] * 100, "pk": (x["选股"] + x["择时偏差"]) * 100, "pt": (x["仓位择时"] - x["仓位偏差"]) * 100, "st": (x["风格择时"] - x["风格偏差"]) * 100, "r2": x["解释比例"]}
            for k, a_ in zip(AK, AN):
                rec[f"l_{k}"] = x[f"滞后_{a_}"] * 100; rec[f"c_{k}"] = x[f"同期_{a_}"] * 100
                if k != "c" and x[f"滞后_{a_}"] > 0:
                    rec[f"r_{k}"] = RM.at[dte, a_] * 100
            rows.append({k: v for k, v in rec.items() if not (k[:2] in ("l_", "c_") and abs(v) < 0.005)})          # 权重为 0 的不写, 页面按 0 读
save("fd_fund_m", rows, 2)

# ---------- 5. 每月入选的因子 (登记采用的口径): 全 A 选的一套 + 用到的域内选
META = pd.read_parquet(EL.CACHE / "meta.parquet").sort_index()
CAT = {"other": "外部或模型打分", "profit": "盈利", "growth": "成长", "value": "估值", "momentum": "动量", "reversal": "反转", "liquidity": "流动性", "volatility": "波动", "size": "规模", "sentiment": "情绪"}
LBL = pd.read_parquet(R / "r17" / "results" / "factor_style_labels_monthly.parquet").set_index(["date", "code"])["标签"]
FA = DL.factors()
used = USED; AI = DL.ai_mask()
SETS = {"all": ("全 A 选 (风格增强, 所有域共用)", V2["沪深300"], "全A选", DL.IC_ALL)} | {
    f"res{i}": (f"{nm} · 域内选 (残差增强)", V2[nm], "域内选", FA.domain_ic(DL.DOMAINS[nm], DL.RET, min_n=60)) for i, nm in enumerate(used)}
rows = []
for sk, (title, d, kind, IC) in SETS.items():
    for t, st in sorted(d["sets"].items()):
        if ds(sig[t]) < SET_FROM[sk]:                                                # 只留头部基金的窗口用得到的月份
            continue
        fsel, w = st[kind]; ts = SEL.tstat(IC, t)[fsel]; wn = np.abs(w) / np.abs(w).sum() * 100
        for j in np.argsort(-wn):
            code = META["code"].iloc[fsel[j]]
            rows.append({"set": sk, "d": ds(sig[t]), "code": code, "cat": CAT.get(META["category"].iloc[fsel[j]], "其他"), "kind": "AI 类" if AI[fsel[j]] else "其他", "label": LBL.get((sig[t], code), "—"), "w": float(wn[j]), "dir": "正向" if w[j] >= 0 else "反向", "t": float(ts[j])})
save("fd_fset", rows, 2)
AY = pd.read_csv(R / "r26" / "results" / "ai_dependence.csv", header=[0, 1], index_col=0)
save("fd_ai", [{"year": int(y), "n_all": r.iloc[0], "w_all": r.iloc[1], "n_dom": r.iloc[2], "w_dom": r.iloc[3]} for y, r in AY.iterrows()], 1)

# ---------- 6. 前几轮: 三档、残差 alpha、达标基金
TP = pd.read_csv(R / "r17" / "results" / "tier_pick.csv"); TP = TP[TP["方案"] == "A7 最大化信息比率加权"]
TK = {"相对回撤 ≤ 2%": "t2", "相对回撤 ≤ 5%": "t5", "相对回撤 ≤ 10%": "t10"}
save("fd_tiers", [{"id": f"{KEY[r['风格']]}-{TK[r['档']]}", "style": KEY[r["风格"]], "style_name": r["风格"], "tier": TK[r["档"]], "tier_name": r["档"], "config": r["配置"], "ex": r["年化相对%"], "mdd": r["相对最大回撤%"], "win": r["月度跑赢%"],
                    "ir": r["信息比率"], "h1": r["前段年化相对%"], "h2": r["后段年化相对%"], "ic_win": r["范围内秩相关月胜率%"], "oos": "守住" if r["样本外: 后段守住"] else "没守住"} for _, r in TP.iterrows()], 2)
RN = pd.read_csv(R / "r17" / "results" / "tier_relative_nav.csv", index_col=0, parse_dates=True); rows = []
for s in SN:
    cfg = {TK[r["档"]]: f"A7 最大化信息比率加权 | {s} | {r['配置']}" for _, r in TP[TP["风格"] == s].iterrows()}
    for dte in RN.index:
        rows.append({"style": KEY[s], "date": ds(dte), **{k: float(RN.at[dte, c]) for k, c in cfg.items()}})
save("fd_tier_nav", rows, 4)
AS = pd.read_csv(R / "r18" / "results" / "alpha_stability.csv"); AS = AS[~AS["组合"].str.startswith("对照")]
save("fd_alpha", [{"config": r["组合"], "ann": r["实际年化%"], "mdd": r["实际最大回撤%"], "alpha": r["alpha年化%"], "ir": r["alpha信息比率"], "win": r["alpha月度为正%"], "neg_years": int(r["alpha为负的年份"]), "h1": r["前段alpha年化%"],
                    "h2": r["后段alpha年化%"], "stable": "稳定" if r["alpha稳定"] else "不稳定"} for _, r in AS.iterrows()], 2)
AL = pd.read_csv(R / "r18" / "results" / "alpha_series.csv", index_col=0, parse_dates=True)
ACOLS = {"a1": "行业×市值分层·市值加权·每层保留 1/5", "a2": "只按行业分层·市值平方根加权·保留 1/5", "a3": "不分层·市值平方根加权·取前 10%", "a4": "不分层·等权·取前 5%"}
ACOLS = {k: c for k, c in ACOLS.items() if c in AL.columns}
big = float(AL[list(ACOLS.values())].abs().max().max())
cumal = AL[list(ACOLS.values())].fillna(0).cumsum() * (100 if big < 1 else 1)
save("fd_alpha_nav", [{"date": ds(dte), **{k: float(cumal.at[dte, c]) for k, c in ACOLS.items()}} for dte in AL.index], 2)
S19 = jl("r19/results/r19b_summary.json")
save("fd_qualified", [{"group": k, "alive": g["存续基金只数"], "n": g["达标只数"], "share": g["达标占比%"], "fund_med": g["基金年化中位%"], "model_med": g["加强模型年化中位%"], "beat": g["跑赢加强模型的占比%"],
                        "all_beat": S19["all_funds_reference"][k]["跑赢加强模型的占比%"]} for k, g in S19["groups"].items()], 1)

# ---------- 7. 一行的总述
g5, g10, g3 = (S27["各组"][k] for k in ("近 5 年前 5%", "近 10 年前 5%", "近 3 年前 5%"))
save("fd_meta", [{"id": "all", "asof": ds(ext[TR - 1]), "signal_asof": ds(sig[TS - 1]), "theta": THETA, "n_domains": len(DT), "n_skew": int((DT["类型"] == "偏科域").sum()), "months": int(TR - T0),
                  "alpha_pos_h2": S26["残差部分后段为正的域"], "alpha_med_skew": S26["残差部分比域基准每年多(中位数)"]["偏科域"], "alpha_med_broad": S26["残差部分比域基准每年多(中位数)"]["宽基域"],
                  "alpha_labels": "|".join(ACOLS.values()), "ai_n": S26["AI类因子个数"], "n_factors": S26["因子总数"],
                  "res_dom_share": S26["残差部分选因子口径的比较"]["域内选 对 全A选"]["全样本"]["更高的域占比%"], "res_dom_diff": S26["残差部分选因子口径的比较"]["域内选 对 全A选"]["全样本"]["差的中位数"],
                  "res_all_med": S26["残差部分比域基准每年多(全部域中位数)"], "res_noai_med": S26["不用AI·残差部分比域基准每年多(中位数)"], "enh_all_med": S26["保留风格的增强(中位数)"], "enh_noai_med": S26["不用AI·保留风格的增强(中位数)"]}], 2)
(OUT / "_built.json").write_text(json.dumps(BUILT, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(BUILT, ensure_ascii=False, indent=1)); print("用到域内选因子集的域:", used); print("DONE")

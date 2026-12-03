"""r26 (SPEC.4.47): 小域全 A 选因子、偏科域只做保留的风格。
  1. 12 个偏科域的风格偏向与标签 (门槛三档)。
  2. 前提的检验: 上一轮五个风格都做的增强里, 被保留与被丢弃的风格谁更好。
  3. 门槛按前段定档; 采用档下各域的模型 (保留风格的增强、残差部分) 的表现; 另一种选因子口径、上一轮的做法作对照。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r26_skewed_domain_enhance.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_lib as DL  # noqa: E402
import r17_lib as RL  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r26" / "results"
OUT.mkdir(parents=True, exist_ok=True)
SN = [CN[s] for s in STY]; TH = list(DL.THETAS); H2 = RL.H2
lx = lambda a, b: (np.log1p(a) - np.log1p(b))  # noqa: E731
yr = lambda x: float(x.mean() * 1200) if len(x) else np.nan  # noqa: E731

V2 = {nm: {th: DL.build_domain_v2(nm, mk, th) for th in (TH if nm in DL.SKEW else [None])} for nm, mk in DL.DOMAINS.items()}
OLD = {nm: DL.build_domain_styles(nm, mk) for nm, mk in DL.DOMAINS.items()}
print("各域建好", flush=True)

# ---------- 1. 偏向与标签
rows = []
for nm in DL.SKEW:
    for th in TH:
        d = V2[nm][th]; kp = d["keep"].loc[d["built"].values]
        rows.append({"域": nm, "门槛": th, "有模型的月数": int(len(kp)), **{f"{s}·保留月份%": float(kp[s].mean() * 100) for s in SN}, "平均保留个数": float(kp.sum(axis=1).mean()),
                     "最新保留": "、".join(s for s in SN if d["keep"][s].iloc[-1]), **{f"{s}·最新滚动偏向": float(d["roll"][s].iloc[-1]) for s in SN}})
LAB = pd.DataFrame(rows); LAB.round(3).to_csv(OUT / "skew_labels.csv", index=False, encoding="utf-8")

# ---------- 2. 前提的检验 (上一轮: 五个风格都做 · 全 A 选)
rows = []
for nm in DL.SKEW:
    o = OLD[nm]; e, b, m = o["enh_net"]["全A选"], o["base_net"], o["bench_net"]
    for th in TH:
        kp = V2[nm][th]["keep"].reindex(e.index)
        for s in SN:
            ok = e[s].notna() & b[s].notna() & m.notna()
            for tag, sel in (("保留", ok & kp[s].fillna(False).astype(bool)), ("丢弃", ok & ~kp[s].fillna(True).astype(bool))):
                if sel.sum() < 24:
                    continue
                xm, xb = lx(e.loc[sel, s], m[sel]), lx(e.loc[sel, s], b.loc[sel, s]); xs = lx(b.loc[sel, s], m[sel])
                rows.append({"域": nm, "门槛": th, "风格": s, "归类": tag, "月数": int(sel.sum()), "增强比域基准每年多%": yr(xm), "增强比域内风格组合每年多%": yr(xb), "域内风格组合比域基准每年多%": yr(xs),
                             "增强对域基准的信息比率": float(xm.mean() / xm.std() * np.sqrt(12)), "增强对域基准的月度跑赢%": float((xm > 0).mean() * 100)})
PRE = pd.DataFrame(rows); PRE.round(3).to_csv(OUT / "premise_keep_vs_drop.csv", index=False, encoding="utf-8")
pre_sum = PRE.groupby(["门槛", "归类"])[["增强比域基准每年多%", "增强比域内风格组合每年多%", "域内风格组合比域基准每年多%", "增强对域基准的信息比率", "增强对域基准的月度跑赢%"]].median()
pre_cnt = PRE.groupby(["门槛", "归类"]).size()
print("前提的检验 (中位数):\n", pre_sum.round(2).to_string(), "\n", pre_cnt.to_string(), flush=True)

# ---------- 3. 门槛定档: 前段, 保留风格的增强比域基准每年多的中位数
rows = []
for nm, dd in V2.items():
    for th, d in dd.items():
        e, b, m, a_ = d["enh_net"][d["sel"]], d["base_net"], d["bench_net"], d["alpha_net"][d["sel"]]
        for s in SN:
            ok = e[s].notna() & b[s].notna() & m.notna()
            if ok.sum() < 24:
                continue
            xm, xb = lx(e.loc[ok, s], m[ok]), lx(e.loc[ok, s], b.loc[ok, s]); mt, _ = RL.rel_metrics(e.loc[ok, s], m[ok]); f1, f2 = xm.index < H2, xm.index >= H2
            rows.append({"域": nm, "偏科": d["skew"], "门槛": th, "选因子": d["sel"], "风格": s, "月数": int(ok.sum()), "比域基准每年多%": yr(xm), "前段比域基准每年多%": yr(xm[f1]) if f1.sum() >= 12 else np.nan,
                         "后段比域基准每年多%": yr(xm[f2]) if f2.sum() >= 12 else np.nan, "比域内风格组合每年多%": yr(xb), "信息比率": mt["信息比率"], "相对最大回撤%": mt["相对最大回撤%"], "月度跑赢%": mt["月度跑赢%"]})
SLV = pd.DataFrame(rows); SLV.round(3).to_csv(OUT / "sleeve_table.csv", index=False, encoding="utf-8")
sk = SLV[SLV["偏科"]]
th_tab = sk.groupby("门槛").agg(组合数=("风格", "size"), 前段中位=("前段比域基准每年多%", "median"), 后段中位=("后段比域基准每年多%", "median"), 全样本中位=("比域基准每年多%", "median"),
                              信息比率中位=("信息比率", "median"), 相对回撤中位=("相对最大回撤%", "median"), 比域内风格组合中位=("比域内风格组合每年多%", "median"))
f = th_tab["前段中位"].values; mono_up, mono_dn = bool(np.all(np.diff(f) > 0)), bool(np.all(np.diff(f) < 0))
if (mono_up or mono_dn) and abs(f[-1] - f[0]) >= 0.5:
    PICK = TH[-1] if mono_up else TH[0]; why = f"前段中位数随门槛{'单调升' if mono_up else '单调降'} ({' / '.join(f'{x:.2f}' for x in f)}), 取端点"
else:
    PICK = 0.2; why = f"前段中位数不单调或首尾相差不足 0.5 个点 ({' / '.join(f'{x:.2f}' for x in f)}), 取中间档"
print("门槛三档:\n", th_tab.round(2).to_string(), "\n采用", PICK, "—", why, flush=True)

# ---------- 4. 采用档下各域的模型
rows = []
for nm, dd in V2.items():
    d = dd[PICK] if nm in DL.SKEW else dd[None]; o = OLD[nm]; m = d["bench_net"]; kp = d["keep"].loc[d["built"].values]
    rec = {"域": nm, "类型": "偏科域" if d["skew"] else "宽基域", "域内月均只数": round(d["size_mean"]), "持有只数": d["N"], "选因子": d["sel"], "平均保留个数": float(kp.sum(axis=1).mean()),
           "最新保留": "、".join(s for s in SN if d["keep"][s].iloc[-1]), "合成分域内秩相关均值": float(d["ic"].mean()), "合成分秩相关月胜率%": float((d["ic"] > 0).mean() * 100)}
    for v in DL.RESID_KINDS:
        a_ = d["alpha_net"][v]; ok = a_.notna() & m.notna(); mt, _ = RL.rel_metrics(a_[ok], m[ok]); x = lx(a_[ok], m[ok]); tag = "残差部分" if v == d["sel_resid"] else f"对照({v})残差部分"
        rec |= {f"{tag}比域基准每年多%": mt["年化相对%"], f"{tag}信息比率": mt["信息比率"], f"{tag}相对最大回撤%": mt["相对最大回撤%"]}
        if v != d["sel_resid"]:
            rec |= {f"{tag}前段每年多%": yr(x[x.index < H2]) if (x.index < H2).sum() >= 12 else np.nan, f"{tag}后段每年多%": yr(x[x.index >= H2])}
        if v == d["sel_resid"]:
            rec |= {"残差部分前段每年多%": yr(x[x.index < H2]) if (x.index < H2).sum() >= 12 else np.nan, "残差部分后段每年多%": yr(x[x.index >= H2]), "残差部分月度跑赢%": mt["月度跑赢%"], "残差部分年化%": float((1 + a_[ok]).prod() ** (12 / ok.sum()) - 1) * 100,
                    "域基准年化%": float((1 + m[ok]).prod() ** (12 / ok.sum()) - 1) * 100, "月数": int(ok.sum())}
    for v in DL.SEL_KINDS:                                                           # 上一轮: 对五个风格都去暴露
        a_ = o["alpha_net"][v].where(d["alpha_net"][d["sel_resid"]].notna()); ok = a_.notna() & m.notna(); rec[f"上一轮({v}·五风格去暴露)残差部分每年多%"] = RL.rel_metrics(a_[ok], m[ok])[0]["年化相对%"]
    s_ = SLV[(SLV["域"] == nm) & ((SLV["门槛"] == PICK) | SLV["门槛"].isna())]
    rec |= {"保留风格的增强比域基准每年多%(平均)": float(s_["比域基准每年多%"].mean()), "保留风格的增强比域内风格组合每年多%(平均)": float(s_["比域内风格组合每年多%"].mean()), "保留风格的增强相对回撤%(平均)": float(s_["相对最大回撤%"].mean())}
    n_ = DL.build_domain_v2(nm, DL.DOMAINS[nm], PICK, no_ai=True)                    # 对照: 不用 AI 类因子
    an = n_["alpha_net"][n_["sel_resid"]]; ok = an.notna() & m.notna(); en = n_["enh_net"][n_["sel"]]
    exs = [yr(lx(en.loc[q, s], m[q])) for s in SN for q in [en[s].notna() & m.notna()] if q.sum() >= 24]
    rec |= {"不用AI·残差部分比域基准每年多%": RL.rel_metrics(an[ok], m[ok])[0]["年化相对%"], "不用AI·保留风格的增强比域基准每年多%(平均)": float(np.mean(exs)) if exs else np.nan,
            "不用AI·合成分域内秩相关均值": float(n_["ic"].mean())}
    rows.append(rec)
DOM = pd.DataFrame(rows); DOM.round(3).to_csv(OUT / "domain_table.csv", index=False, encoding="utf-8")


def judge(hi, lo):                                                                   # 残差部分两种选因子口径的比较 (事前规则同 SPEC.4.45)
    col = lambda v, part: (f"残差部分{part}每年多%" if part else "残差部分比域基准每年多%") if v == "域内选" else (f"对照({v})残差部分{part}每年多%" if part else f"对照({v})残差部分比域基准每年多%")  # noqa: E731
    r = {}
    for tag, part in (("全样本", ""), ("前段", "前段"), ("后段", "后段")):
        dlt = (DOM[col(hi, part)] - DOM[col(lo, part)]).dropna()
        r[tag] = {"更高的域占比%": float((dlt > 0).mean() * 100), "差的中位数": float(dlt.median()), "域数": int(len(dlt))}
    r["成立"] = bool(all(r[t]["更高的域占比%"] > 60 and r[t]["差的中位数"] > 0 for t in ("全样本", "前段", "后段")))
    return r


JUDGE = {"域内选 对 全A选": judge("域内选", "全A选"), "域内选·残差收益 对 全A选": judge("域内选·残差收益", "全A选"), "域内选·残差收益 对 域内选": judge("域内选·残差收益", "域内选")}
print("残差部分选因子口径的比较:\n", json.dumps(JUDGE, ensure_ascii=False, indent=1), flush=True)

AI = DL.ai_mask(); FAo = DL.factors()
pd.DataFrame({"code": FAo.codes, "AI类": AI, "类别": FAo.meta["category"].values, "来源": FAo.meta["origin"].values}).to_csv(OUT / "ai_factor_list.csv", index=False, encoding="utf-8")
rows = []
for nm, dd in V2.items():
    d = dd[PICK] if nm in DL.SKEW else dd[None]
    for t, st in d["sets"].items():
        for kind in ("全A选", "域内选"):
            fs, w = st[kind]; wn = np.abs(w) / np.abs(w).sum()
            rows.append({"域": nm, "口径": kind, "年": DL.sig[t].year, "个数": int(AI[fs].sum()), "权重%": float(wn[AI[fs]].sum() * 100)})
AIS = pd.DataFrame(rows)
ai_year = pd.concat({"全A选 (风格部分)": AIS[(AIS["口径"] == "全A选") & (AIS["域"] == "全市场")].groupby("年")[["个数", "权重%"]].mean(),
                     "域内选 (残差部分, 各域平均)": AIS[AIS["口径"] == "域内选"].groupby("年")[["个数", "权重%"]].mean()}, axis=1)
ai_year.round(2).to_csv(OUT / "ai_dependence.csv", encoding="utf-8")
ai_dom = AIS[(AIS["口径"] == "域内选") & (AIS["年"] >= 2022)].groupby("域", sort=False)[["个数", "权重%"]].mean()
print("AI 类因子", int(AI.sum()), "个 / 共", len(AI)); print(ai_year.round(1).to_string()); print("2022 年以来各域域内选:\n", ai_dom.round(1).T.to_string(), flush=True)
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40)

SUMM = {"门槛三档": json.loads(th_tab.round(3).reset_index().to_json(orient="records", force_ascii=False)), "采用的门槛": PICK, "采用的理由": why,
        "前提的检验(中位数)": json.loads(pre_sum.round(3).reset_index().to_json(orient="records", force_ascii=False)), "前提的检验(组合数)": {f"{k[0]}|{k[1]}": int(v) for k, v in pre_cnt.items()},
        "残差部分比域基准每年多(中位数)": {"偏科域": float(DOM.loc[DOM["类型"] == "偏科域", "残差部分比域基准每年多%"].median()), "宽基域": float(DOM.loc[DOM["类型"] == "宽基域", "残差部分比域基准每年多%"].median())},
        "残差部分后段为正的域": int((DOM["残差部分后段每年多%"] > 0).sum()), "域数": int(len(DOM)), "残差部分选因子口径的比较": JUDGE, "AI类因子个数": int(AI.sum()), "因子总数": int(len(AI)),
        "不用AI·残差部分比域基准每年多(中位数)": float(DOM["不用AI·残差部分比域基准每年多%"].median()), "残差部分比域基准每年多(全部域中位数)": float(DOM["残差部分比域基准每年多%"].median()),
        "不用AI·保留风格的增强(中位数)": float(DOM["不用AI·保留风格的增强比域基准每年多%(平均)"].median()), "保留风格的增强(中位数)": float(DOM["保留风格的增强比域基准每年多%(平均)"].median())}
print(DOM[["域", "最新保留", "残差部分比域基准每年多%", "对照(全A选)残差部分比域基准每年多%", "对照(域内选·残差收益)残差部分比域基准每年多%", "不用AI·残差部分比域基准每年多%", "残差部分信息比率", "残差部分相对最大回撤%",
           "保留风格的增强比域基准每年多%(平均)", "不用AI·保留风格的增强比域基准每年多%(平均)"]].round(2).to_string(), flush=True)
(OUT / "r26_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print("DONE")

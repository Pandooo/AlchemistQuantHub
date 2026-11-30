"""对账锚点补充 (SPEC.4.78): 主导风格池轮动与互换实验所需的中间结果, 追加到 live/rounds/repro_anchors/。
内容: 持有期收益抽样、六个风格得分全样本面板、逐月主导风格 (两种定法)、风格池抽样、质量门逐月入选因子与权重、
综合因子得分抽样、按内部写法 (去前视) 复刻的 18 域逐月净收益与抽样持仓。只读已有口径, 轮动部分沿用第四十轮的实现。
用法: STYLE_LIVE=1 PYTHONPATH=.:strategy/panyue/tool/style_index_monitor/exploration .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/export_rotation_anchors.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r40_internal_diff_ablation as A  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "repro_anchors"; MANF = OUT / "MANIFEST.json"
MAN = json.loads(MANF.read_text(encoding="utf-8"))
C, sig, cols = A.C, A.sig, A.C.cols
SAMPLE = [pd.Timestamp(d) for d in ("2015-06-30", "2020-12-31", "2026-06-30")]
KS = [int(np.flatnonzero(sig == d)[0]) for d in SAMPLE]
INT = A.INTERNAL | {"滞后": 2}                                     # 内部写法, 去前视 (窗口止于 t−2)
FK_INT = (INT["单调"], INT["加权"], INT["缺值"], INT["滞后"], INT["最少期数"])
FK_OUR = (A.MINE["单调"], A.MINE["加权"], A.MINE["缺值"], A.MINE["滞后"], A.MINE["最少期数"])


def save(df, name, note):
    f = OUT / name
    df.to_parquet(f) if name.endswith(".parquet") else df.to_csv(f, encoding="utf-8")
    MAN["文件"][name] = {"说明": note, "行数": int(len(df)), "列数": int(df.shape[1])}
    print(name, df.shape, flush=True)


# 02 持有期收益抽样
save(pd.DataFrame({d.strftime("%Y-%m-%d"): C.RET[k] for d, k in zip(SAMPLE, KS)}, index=cols), "02_holding_return_sample.parquet",
     "抽样月末的持有期收益 (换仓日收盘 → 了结日收盘, 后复权; 停牌无价格为空), 行 = 股票; 用来核对收益对齐与复权")
# 21b 风格得分全样本
for s in STY:
    save(C.S5[s].astype("float32").rename(columns=str), f"21b_style_score_full_{CN[s]}.parquet",
         f"{CN[s]}风格得分全样本面板 (行 = 信号月末, 列 = 股票; 范围内缺失记 0, 范围外为空); 供互换实验直接当风格池输入")
# 60 逐月主导风格
d = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
rows = []
for t in range(A.T0, A.TR):
    w = (1 + d.loc[:sig[t]]).groupby(pd.Grouper(freq="W-FRI")).prod().sub(1).tail(156)
    y, X = w["bench"].values, w[STY].values
    b = np.linalg.lstsq(np.column_stack([np.ones(len(y)), X]), y, rcond=None)[0][1:]
    c = b * np.array([np.cov(X[:, i], y)[0, 1] for i in range(len(STY))]) / np.var(y, ddof=1)
    rows.append({"月末": sig[t], **{f"单风格解释度_{CN[s]}": A.r2(X[:, [i]], y) for i, s in enumerate(STY)}, **{f"线性贡献_{CN[s]}": float(c[i]) for i, s in enumerate(STY)},
                 "六风格合计解释度": A.r2(X, y), "周数": len(y), "主导风格_单风格解释度法(内部)": "、".join(CN[s] for s in A.DOM["单风格"][t]),
                 "主导风格_线性贡献法(我方第三十九轮)": "、".join(CN[s] for s in A.DOM["贡献"][t])})
save(pd.DataFrame(rows).set_index("月末"), "60_dominant_style_monthly.csv",
     "每月主导风格: 过去 156 周 (W-FRI) 中证全指全收益周收益对六条风格指数周收益; 各风格单独解释度、六风格回归的线性贡献、两种定法选出的风格")
# 61 风格池抽样 (内部写法: 单风格解释度法 + 域内各风格前 40% 并集)
pm = pd.DataFrame(0, index=cols, columns=[f"{dom}|{d.strftime('%Y-%m-%d')}" for dom in ("全市场", "沪深300") for d in SAMPLE], dtype="int8")
for dom in ("全市场", "沪深300"):
    for d_, k in zip(SAMPLE, KS):
        di = np.flatnonzero(A.DL.DOMAINS[dom][k]); pm.iloc[A.pool_of(k, di, "单风格", "并集"), pm.columns.get_loc(f"{dom}|{d_.strftime('%Y-%m-%d')}")] = 1
save(pm, "61_style_pool_sample.parquet", "抽样月末的主导风格池 (内部写法: 单风格解释度定主导风格, 域内该风格得分前 40%), 1 = 在池内")
# 62 质量门逐月入选因子与权重 (两种口径)
rows = []
for nm, (mono, wk, miss, lag, mincnt) in (("内部写法去前视", FK_INT), ("我方第三十九轮", FK_OUR)):
    for t in range(A.T0, A.TR):
        f, ir, ts, lo, hi = A.gate(t, mono, lag, mincnt)
        if len(f) < 5:
            continue
        w = A.weights(f, ir, ts, lo, hi, wk)
        rows += [{"口径": nm, "月末": sig[t], "因子": str(A.FA.codes[j]), "秩相关t值": float(ts[i]), "IR": float(ir[i]), "权重(带方向, 未归一)": float(w[i])} for i, j in enumerate(f)]
save(pd.DataFrame(rows), "62_rotation_gate_monthly.parquet",
     "每月通过质量门的因子 (全 A 评估; 窗口 = 第 t−61 至 t−2 期): 内部写法 = 单月单调性 (t−2 期)、最大化信息比率权重、不设期数下限; 我方 = 60 月平均单调性、IR 权重、至少 48 期")
# 63 综合因子得分抽样
S_int, _ = A.composites(FK_INT); S_our, _ = A.composites(FK_OUR)
save(pd.DataFrame({f"{nm}|{d_.strftime('%Y-%m-%d')}": S[k] for nm, S in (("内部写法去前视", S_int), ("我方第三十九轮", S_our)) for d_, k in zip(SAMPLE, KS)}, index=cols).astype("float32"),
     "63_composite_score_sample.parquet", "抽样月末的综合因子得分 (Σ 权重 × (分位 − 0.5) ÷ Σ|权重|; 只在可投股票上有值)")
# 64 / 65 复刻的逐月净收益与抽样持仓 (内部写法去前视, 每域取前 20 只等权)
NET2 = pd.read_pickle(PL.ROUNDS / "r40" / "results" / "r40_nets.pkl")["NET2"]
net = {}
for dom in A.DL.DOMAINS:
    a, b = NET2[(dom, "内部口径·窗口 t−2")]; net[(dom, "风格池内")] = a; net[(dom, "不加池")] = b; net[(dom, "域基准(市值加权, 不扣费)")] = A.bench_of(dom)
NT = pd.DataFrame(net); NT.columns = [f"{a}|{b}" for a, b in NT.columns]
save(NT, "64_rotation_replica_monthly_net.csv", "按内部写法 (去前视) 在我方数据上复刻的 18 个域逐月净收益 (扣费单边千分之 1.5), 行 = 信号月末, 收益落在其后持有期")
hold = []
for dom in ("全市场", "沪深300"):
    for d_, k in zip(SAMPLE, KS):
        di = np.flatnonzero(A.DL.DOMAINS[dom][k]); pl = A.pool_of(k, di, "单风格", "并集")
        for lab, univ_ in (("风格池内", pl), ("不加池", di)):
            hold += [{"域": dom, "月末": d_, "组合": lab, "名次": r + 1, "股票": cols[j], "综合因子得分": float(S_int[k, j])} for r, j in enumerate(A.top(univ_, S_int[k, univ_], 20))]
save(pd.DataFrame(hold), "65_rotation_holdings_sample.csv", "抽样月末复刻组合的持仓 (前 20 名等权), 全市场与沪深300")
MAN["轮动补充(2026-11-27)"] = "60–65 为主导风格池轮动的中间结果 (SPEC.4.78); 02 与 21b 供收益对齐核对与互换实验"
MANF.write_text(json.dumps(MAN, ensure_ascii=False, indent=1), encoding="utf-8")
print("DONE")

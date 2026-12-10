"""第四十五轮之二 (SPEC.4.86): 主导风格序列对账 (锚点 C) 与池子增量归因。纯描述性。
一 内部主导风格程序 (原样移植自内部 rot6_all19) 分别跑 内部锚点 B / 我方现行指数 / 我方成分 + 内部指数写法, 报与锚点 C 的逐月一致率;
二 第四十四轮框架 (内部原样配置、我方数据) 上把主导风格换成上述序列, 报池子增量 (池内 减 不加池, 每年个点)。
须先跑 r45a。用法: STYLE_LIVE=1 PYTHONPATH=.:strategy/panyue/tool/style_index_monitor/exploration .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r45b_dominant_pool.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_lib as EV  # noqa: E402
import r40_internal_diff_ablation as A  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

R45 = PL.ROUNDS / "r45"; IN, OUT = R45 / "inputs", R45 / "results"
NM = {CN[s]: s for s in STY}
WIDE = ["全市场", "沪深300", "中证500", "中证800", "中证1000", "中证2000"]


def internal_dominant(d: pd.DataFrame, bench: pd.Series, sigs) -> dict:
    """内部 rot6_all19 主导风格程序: 周五收盘周收益, 截至月末最近 156 周, 中证全指周收益对风格周收益回归;
    单风格解释度降序逐个加入, 联合解释度 ≥ 0.5 即停 (有效周数 < 78 跳过)。返回 {月末: [风格...]}。"""
    nav = (1 + d[STY].fillna(0)).cumprod().resample("W-FRI").last(); xr = nav.pct_change()
    bw = (1 + bench.fillna(0)).cumprod().resample("W-FRI").last().pct_change()
    out = {}
    for s in sigs:
        y = bw[bw.index <= s].tail(156).dropna(); X = xr.reindex(y.index).dropna(); y = y.reindex(X.index)
        Xv, yv = X[STY].to_numpy(), y.to_numpy(); m = np.all(np.isfinite(Xv), 1) & np.isfinite(yv)
        if m.sum() < 78:
            continue
        Xv, yv = Xv[m], yv[m]

        def r2(c):
            Z = np.column_stack([np.ones(len(yv))] + [Xv[:, k] for k in c]); e = yv - Z @ np.linalg.lstsq(Z, yv, rcond=None)[0]
            return 1 - (e ** 2).sum() / ((yv - yv.mean()) ** 2).sum()
        ch = []
        for _, k in sorted([(r2([k]), k) for k in range(len(STY))], reverse=True):
            ch.append(k)
            if r2(ch) >= 0.5:
                break
        out[s] = [STY[k] for k in ch]
    return out


C_ = pd.read_csv(IN / "anchor_C_dominant.csv", encoding="utf-8-sig", dtype={"sig": str})
C_["sig"] = pd.to_datetime(C_["sig"]); ANC = {r.sig: [NM[x] for x in r.chosen.split("、")] if isinstance(r.chosen, str) else [] for r in C_.itertuples()}
B = pd.read_csv(IN / "anchor_B_index_daily.csv", encoding="utf-8-sig", index_col=0); B.index = pd.to_datetime(B.index.astype(str))
B = B.rename(columns={CN[s]: s for s in STY}).loc["2010-01-01":]
OURS = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
VI = pd.read_csv(OUT / "index_daily_internal_writing.csv", index_col=0, parse_dates=True)
b985 = B["bench_000985"]
sigs = [A.sig[t] for t in A.DOM["单风格"]]
SEQ = {"内部锚点 B 指数 (检验程序)": internal_dominant(B, b985, sigs),
       "我方现行指数": internal_dominant(OURS, b985.reindex(OURS.index), sigs),
       "我方成分 + 内部指数写法": internal_dominant(VI, b985.reindex(VI.index), sigs)}
SEQ["内部锚点 C 序列"] = {s: ANC[s] for s in sigs if s in ANC}
lab = lambda v: "、".join(CN[x] for x in v)  # noqa: E731
AG = []
for k, v in SEQ.items():
    j = [s for s in v if s in ANC]
    AG.append({"序列": k, "月数": len(j), "与锚点 C 一致率": np.mean([v[s] == ANC[s] for s in j])})
TA = pd.DataFrame(AG); TA.round(3).to_csv(OUT / "dominant_agreement.csv", index=False, encoding="utf-8")
SQ = pd.DataFrame({k: pd.Series({s: lab(x) for s, x in v.items()}) for k, v in SEQ.items()}); SQ.to_csv(OUT / "dominant_sequences.csv", encoding="utf-8")
yr = {k: SQ[k].groupby(SQ.index.year).agg(lambda x: x.value_counts().to_dict()) for k in SQ}
print(TA.round(3).to_string()); print(pd.DataFrame(yr).to_string(), flush=True)

# ── 池子增量 ──
POS = {s: t for t, s in enumerate(A.sig)}
for k in ("内部锚点 C 序列", "我方成分 + 内部指数写法", "我方现行指数"):
    A.DOM[k] = {POS[s]: {x: 1 / len(v) for x in v} for s, v in SEQ[k].items() if s in POS and v}
INT = pd.read_csv(IN / "internal_rot6_all19_q40_summary.csv", encoding="utf-8-sig").pivot(index="domain", columns="ver", values="ex_pp")
INT = INT.apply(lambda c: c.astype(str).str.replace("+", "", regex=False).astype(float))
DOMS = [d for d in A.DL.DOMAINS if d in INT.index]
assert set(WIDE) <= set(DOMS), DOMS
miss = [s for s in sigs if s not in ANC]; assert len(miss) <= 2, miss[:5]          # 锚点 C 月末与我方信号月末对齐
ROWS, NETS = [], {}
for dom in DOMS:
    for k in ("单风格", "我方现行指数", "我方成分 + 内部指数写法", "内部锚点 C 序列"):
        try:
            a, b = A.backtest(A.INTERNAL | {"主导": k}, dom)
        except Exception as ex:  # noqa: BLE001
            print("跳过", dom, k, ex); continue
        x = (np.log1p(a) - np.log1p(b)).dropna(); NETS[(dom, k)] = (a, b)
        ROWS.append({"域": dom, "主导风格序列": "第四十四轮复刻" if k == "单风格" else k, "池子增量%": x.mean() * 1200, "NW t": EV.nw_t(x), "月数": len(x),
                     "2021–2023%": x[(x.index >= "2021-01-01") & (x.index < "2024-01-01")].mean() * 1200})
    ROWS.append({"域": dom, "主导风格序列": "内部报出值", "池子增量%": INT.loc[dom, "风格池增强"] - INT.loc[dom, "无风格筛选"]})
    print("域", dom, flush=True)
TP = pd.DataFrame(ROWS); TP.round(3).to_csv(OUT / "pool_increment.csv", index=False, encoding="utf-8"); pd.to_pickle(NETS, OUT / "r45_nets.pkl")
pv = TP.pivot(index="域", columns="主导风格序列", values="池子增量%")
pv.loc["18 域平均"] = pv.mean(); pv.loc["宽基六域平均"] = pv.loc[[d for d in WIDE if d in pv.index]].mean()
pd.set_option("display.width", 250); print(pv.round(2).to_string()); print(TP.pivot(index="域", columns="主导风格序列", values="NW t").round(2).to_string())
(OUT / "r45_summary.json").write_text(json.dumps({"一致率": TA.round(3).to_dict("records"), "池子增量": pv.round(3).reset_index().to_dict("records")}, ensure_ascii=False, indent=1), encoding="utf-8")
print("DONE")

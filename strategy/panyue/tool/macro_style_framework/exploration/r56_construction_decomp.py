"""第五十六轮 (SPEC.4.109, 描述性): 拆解主线与「全市场」域的构造差异。
规模下限 (有 / 无) × 选股数 (前 10% / 前 100 只) × 加权 (平方根市值 / 等权) 共 8 种构造; 同一风格得分与指数引擎, 毛收益。
每种构造用 vol_slope_lib.analyse 出第五十五轮同一套指标, 再算三个因素的主效应与两两交互。
输出 live/rounds/r56/results/。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r56_construction_decomp.py"""
from __future__ import annotations

import itertools
import json
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

assert os.environ.get("STYLE_LIVE") == "1", "须在延伸样本上运行 (STYLE_LIVE=1)"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1] / "style_index_monitor" / "exploration"))
import style_lib as L  # noqa: E402
from vol_slope_lib import analyse  # noqa: E402

OUT = HERE.parent / "live" / "rounds" / "r56" / "results"; OUT.mkdir(parents=True, exist_ok=True)
SRC = HERE.parents[1] / "style_index_monitor" / "live" / "rounds" / "r13" / "results"
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]
P = L.build_cache()
ENG = {"有下限": L.Engine(P), "无下限": L.Engine(P, cover=None)}
SC = {s: pd.read_parquet(SRC / f"style_score_{s}.parquet").reindex(index=P["univ"].index, columns=P["univ"].columns) for s in STY}


def picks_top(E, score: pd.DataFrame, n: int):
    R = score.values; out = []
    for k in range(len(E.e)):
        r = R[k]; ok = np.flatnonzero(~np.isnan(r) & E.pool[k])
        out.append(ok[np.argsort(r[ok], kind="stable")[-min(n, len(ok)):]] if len(ok) >= 2 * n else np.array([], dtype=int))
    return out


def chars(E, picks):
    nn = [len(p) for p in picks if len(p)]
    mv = [np.median(E.mv[k, p]) for k, p in enumerate(picks) if len(p)]
    return float(np.mean(nn)), float(np.median(mv)) / 1e8


ROWS, SER, CH = [], {}, {}
for (scope, cnt, wt) in itertools.product(("有下限", "无下限"), ("前10%", "前100只"), ("平方根市值", "等权")):
    E = ENG[scope]; name = f"{scope} · {cnt} · {wt}"
    D = {}; nh, mv = [], []
    for s in STY:
        pk = E.picks(SC[s].rank(axis=1)) if cnt == "前10%" else picks_top(E, SC[s], 100)
        D[s] = E.index(pk, "sqrt_mv" if wt == "平方根市值" else "equal")
        a, b = chars(E, pk); nh.append(a); mv.append(b)
    R = pd.DataFrame(D); R["bench"] = E.bench.reindex(R.index)
    R = R.replace([np.inf, -np.inf], np.nan)
    row, ser = analyse(R, name)
    row.update({"选股范围": scope, "选股数": cnt, "加权": wt, "平均持股数": float(np.mean(nh)), "持仓流通市值中位数(亿)": float(np.median(mv))})
    ROWS.append(row); SER[name] = ser; print(name, "完成", flush=True)
RES = pd.DataFrame(ROWS)
# 端点核对
r55 = pd.read_csv(HERE.parent / "live" / "rounds" / "r55" / "results" / "domain_vol_slope.csv").set_index("域")
CHK = {"主线 (有下限·前10%·平方根)": {"本轮 增量": float(RES.iloc[0]["收力度−固定 年化%"]), "第五十五轮": float(r55.loc["主线 · 六风格指数 (相对中证全指)", "收力度−固定 年化%"])},
       "全市场域 (无下限·前100只·等权)": {"本轮 增量": float(RES.set_index("域").loc["无下限 · 前100只 · 等权", "收力度−固定 年化%"]), "第五十五轮": float(r55.loc["全市场", "收力度−固定 年化%"])}}
# 主效应与两两交互 (2^3 析因, 描述)
F = {"选股范围": ("有下限", "无下限"), "选股数": ("前10%", "前100只"), "加权": ("平方根市值", "等权")}
MET = ["收力度−固定 年化%", "高减低 t", "崩盘频率 高组%", "熊市 上行斜率"]
eff = {}
for f, (a, b) in F.items():
    eff[f"主效应 · {f}: {b} − {a}"] = {m: float(RES.loc[RES[f] == b, m].mean() - RES.loc[RES[f] == a, m].mean()) for m in MET}
for (f1, (a1, b1)), (f2, (a2, b2)) in itertools.combinations(F.items(), 2):
    x1 = np.where(RES[f1] == b1, 1, -1); x2 = np.where(RES[f2] == b2, 1, -1)
    eff[f"交互 · {f1} × {f2}"] = {m: float((RES[m] * x1 * x2).mean()) for m in MET}
EFF = pd.DataFrame(eff).T
# 大涨频率 (高波动组)
boom = {}
for k, v in SER.items():
    y = v["倾斜收益%"]; ng = 5 if len(y) >= 100 else 3; g = pd.qcut(v["倾斜波动%"].rank(method="first"), ng, labels=False)
    boom[k] = float((y >= y.quantile(0.9))[g == ng - 1].mean() * 100)
RES["大涨频率 高组%"] = RES["域"].map(boom)
RES.to_csv(OUT / "construction_grid.csv", index=False, encoding="utf-8-sig"); EFF.to_csv(OUT / "factor_effects.csv", encoding="utf-8-sig")
pickle.dump(SER, open(OUT / "series.pkl", "wb"))
(OUT / "r56_summary.json").write_text(json.dumps({"端点核对": CHK}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 40)
print(RES[["域", "平均持股数", "持仓流通市值中位数(亿)", "崩盘频率 高组%", "大涨频率 高组%", "高减低 t", "收力度−固定 年化%", "收力度−固定 t", "规则 最大回撤%", "固定 最大回撤%", "熊市 上行斜率"]].round(2).to_string())
print(EFF.round(2).to_string()); print(json.dumps(CHK, ensure_ascii=False, indent=1))

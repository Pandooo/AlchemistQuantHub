"""机构买卖差报告 (SPEC §4.31, E30b): 3 种训练方式 × 3 档平滑 × 2 个回测域 (每 20 个交易日调仓, 20 组) → inst_report.html。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/inst_report.py
产出: logs/runs/lhb_l2_trial/inst_report/index.html
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
ROOT = HERE.parents[3]
RDS = HERE.parent / "rounds"
OUT = ROOT / "logs/runs/lhb_l2_trial/inst_report"
UNIV = {"r19": "沪深300", "r20": "中证500"}
TRAIN = {"YR": "按年滚动 (过去 2 年)", "HTD": "逐日 · 全历史到今天", "Y1": "逐日 · 过去 1 年"}
NS = (1, 5, 20)


def r6(v):
    return None if v is None or not np.isfinite(v) else round(float(v), 6)


def ann(nav: pd.Series) -> float:
    nav = nav.dropna()
    return float((nav.iloc[-1] / nav.iloc[0]) ** (244 / max(len(nav) - 1, 1)) - 1)


def mdd(nav: pd.Series) -> float:
    nav = nav.dropna()
    return float((nav / nav.cummax() - 1).min())


def one(rd: str, code: str) -> dict:
    d = RDS / rd / "factors" / code
    gn, ln = pd.read_parquet(d / "group_nav.parquet"), pd.read_parquet(d / "long_nav.parquet")
    ic = pd.read_parquet(d / "ic_series.parquet")
    ic = ic[ic.columns[0]].dropna()
    bm = ln["benchmark_nav"]
    rel = gn.div(bm, axis=0)
    g_rann = [ann(rel[c]) for c in gn.columns]
    tvals = []
    for off in range(20):                                   # 每 20 日取一个 (不重叠), 20 个起点各算一次 t
        s = ic.iloc[off::20]
        tvals.append(s.mean() / s.std(ddof=1) * np.sqrt(len(s)))
    s0 = ic.iloc[0::20]
    rho = pd.Series(g_rann).corr(pd.Series(np.arange(len(g_rann))), method="spearman")
    top, bot = gn.columns[-1], gn.columns[0]
    ls = ln["long_short_nav"]
    yr = []
    for y, g in ic.groupby(ic.index.year):
        idx = rel.index[rel.index.year == y]
        f = lambda s: float(s.loc[idx].iloc[-1] / s.loc[idx].iloc[0] - 1) if len(idx) > 1 else None   # noqa: E731
        yr.append({"年": int(y), "IC均值": r6(g.mean()), "IC胜率": r6((g > 0).mean()), "最高组相对": r6(f(rel[top])), "多空": r6(f(ls))})
    step = np.unique(np.concatenate([np.arange(0, len(gn), 2), [len(gn) - 1]]))
    return {"stats": {"IC均值": r6(ic.mean()), "IC胜率": r6((ic > 0).mean()), "t(起点0)": r6(s0.mean() / s0.std(ddof=1) * np.sqrt(len(s0))),
                      "t(20个起点平均)": r6(float(np.mean(tvals))), "组序秩相关": r6(rho),
                      "最高组绝对年化": r6(ann(gn[top])), "最高组相对年化": r6(ann(rel[top])), "最高组最大回撤": r6(mdd(gn[top])), "最高组相对最大回撤": r6(mdd(rel[top])),
                      "最低组相对年化": r6(ann(rel[bot])), "多空年化": r6(ann(ls)), "多空最大回撤": r6(mdd(ls)), "基准年化": r6(ann(bm))},
            "groups": [r6(v) for v in g_rann], "yearly": yr,
            "dates": [str(x.date()) for x in gn.index[step]],
            "rel": [[r6(v) for v in rel[c].to_numpy()[step]] for c in gn.columns],
            "top_abs": [r6(v) for v in (gn[top] / gn[top].dropna().iloc[0]).to_numpy()[step]],
            "bm": [r6(v) for v in (bm / bm.dropna().iloc[0]).to_numpy()[step]],
            "ls": [r6(v) for v in ls.to_numpy()[step]],
            "cumic": {"dates": [str(x.date()) for x in ic.index[::2]], "v": [r6(v) for v in ic.cumsum().to_numpy()[::2]]}}


def main() -> None:
    data = {"univ": UNIV, "train": TRAIN, "ns": list(NS), "cells": {}}
    for rd in UNIV:
        for tg in TRAIN:
            for n in NS:
                code = f"LHBFP_INST_NET_{tg}_N{n}"
                data["cells"][f"{rd}|{tg}|{n}"] = one(rd, code)
    OUT.mkdir(parents=True, exist_ok=True)
    notes = OUT / "notes.json"                               # 结论文字 (结果出来后人工撰写)
    data["notes"] = json.loads(notes.read_text(encoding="utf-8")) if notes.exists() else []
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    ds = [d for v in data["cells"].values() if v for d in (v["dates"][0], v["dates"][-1])]
    lo, hi = min(ds), max(ds)
    last = f"{hi[:4]} 年只有 {int(lo[5:7]) if lo[:4] == hi[:4] else 1}–{int(hi[5:7])} 月" if hi[5:7] != "12" else "末年为整年"
    (OUT / "index.html").write_text((HERE / "inst_report.html").read_text(encoding="utf-8").replace("/*__DATA__*/null", payload)
                                    .replace("__RANGE__", f"{lo} ~ {hi}").replace("__LASTYEAR__", last), encoding="utf-8")
    rows = [{"域": UNIV[k.split("|")[0]], "训练": k.split("|")[1], "平滑": k.split("|")[2], **v["stats"]} for k, v in data["cells"].items()]
    pd.set_option("display.width", 250)
    print(pd.DataFrame(rows).round(3).to_string(index=False))
    print(f"{len(payload) / 1e6:.1f} MB", file=sys.stderr)


if __name__ == "__main__":
    main()

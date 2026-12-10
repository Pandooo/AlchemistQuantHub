"""r4 新基准报告数据 (SPEC §4.9): 策略净值 / 相对沪深300 指数走势 / 指标与分年 / 营业部暴露因子 20 组回测 → r4_report.html。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 strategy/panyue/active/lhb_branch_follow/exploration/r4_report.py
产出: logs/runs/lhb_branch_follow/r4_report/index.html
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import branch_strategy as BS  # noqa: E402
from strategy_report import regress  # noqa: E402

R = HERE.parent / "rounds"
OUT = BS.ROOT / "logs/runs/lhb_branch_follow/r4_report"
LO = pd.Timestamp("2024-05-31")          # 新基准第一次决策的月末; 净值从这天归一
SERIES = {"新基准 · 先选营业部": ("r4/base", "A_W120_L360_月度模型_base"), "新基准 · 不选营业部": ("r4/base", "CA_W120_L360_月度模型_base"),
          "旧基准 · 先选营业部": ("r2", "A_W20_L360_月度模型"), "沪深300 等权": ("r4/base", "HS300_EW"), "沪深300 指数": ("r4/base", "HS300_INDEX")}
FACTORS = {"入选 10 家营业部": "LHBBF_A_W120", "全部够格营业部 (对照)": "LHBBF_CA_W120"}


def r6(v):
    return None if v is None or not np.isfinite(v) else round(float(v), 6)


def main() -> None:
    nav = pd.DataFrame({k: pd.read_parquet(R / d / "nav.parquet")[c] for k, (d, c) in SERIES.items()})
    nav = nav[nav.index >= LO]
    nav = nav / nav.iloc[0]
    ret = nav.pct_change().iloc[1:]
    b = ret["沪深300 指数"]
    sn = pd.read_parquet(BS.RD / "style_nav.parquet").pct_change()
    X = sn.sub(b, axis=0).reindex(ret.index).assign(EW=ret["沪深300 等权"] - b)
    metrics, yearly = [], []
    for k in nav.columns:
        if k == "沪深300 指数":
            continue
        st = BS.stats(ret[k], b)
        rg = regress(ret[k] - b, X.drop(columns="EW") if k == "沪深300 等权" else X)
        metrics.append({"组合": k, **{a: r6(v) for a, v in st.items()}, "扣风格后年化": r6(rg["扣风格后年化"]), "扣风格t": r6(rg["t"])})
        for y, g in ret[k].groupby(ret.index.year):
            yearly.append({"组合": k, "年": int(y), "年化超额": r6(BS.stats(g, b.reindex(g.index))["年化超额"]), "天数": len(g)})
    d_sel = ret["新基准 · 先选营业部"] - ret["新基准 · 不选营业部"]
    rg = regress(d_sel, X)
    md = (1 + d_sel).groupby(d_sel.index.to_period("M")).prod() - 1
    sel = {"扣风格后年化": r6(rg["扣风格后年化"]), "扣风格t": r6(rg["t"]), "月度胜率": r6((md > 0).mean()), "月数": len(md)}
    pk = pd.read_parquet(R / "r4/base/picks.parquet")
    pk = pk[pk["入选"] > 0]
    top = pk["入选营业部"].str.split(";").explode().value_counts().head(12)
    pool = {"有持仓": [int(pk["有持仓的营业部"].min()), int(pk["有持仓的营业部"].max())], "回看够长": [int(pk["回看期够长的"].min()), int(pk["回看期够长的"].max())], "期数": len(pk)}

    fac = {}
    for lab, code in FACTORS.items():
        d = R / "r4/base/factors" / code
        gn, ln = pd.read_parquet(d / "group_nav.parquet"), pd.read_parquet(d / "long_nav.parquet")
        g, bm = gn[gn.index >= LO], ln["benchmark_nav"][ln.index >= LO]
        g, bm = g / g.iloc[0], bm / bm.iloc[0]
        n = len(g) - 1
        rel = g.div(bm, axis=0)
        ann = g.iloc[-1] ** (244 / n) - 1
        rann = rel.iloc[-1] ** (244 / n) - 1
        dd = (g / g.cummax() - 1).min()
        rdd = (rel / rel.cummax() - 1).min()
        ic = pd.read_parquet(d / "ic_series.parquet")["ic_21d"].dropna()
        ic = ic[ic.index >= LO]
        icm = ic.groupby(ic.index.to_period("M")).first()            # 每个调仓月末一个值, 不重叠
        rho = pd.Series(rann.to_numpy()).corr(pd.Series(np.arange(len(rann))), method="spearman")
        top_g = g.columns[-1]
        fac[lab] = {"code": code, "groups": [{"组": f"G{i + 1}", "绝对年化": r6(ann.iloc[i]), "相对年化": r6(rann.iloc[i]), "最大回撤": r6(dd.iloc[i]), "相对最大回撤": r6(rdd.iloc[i])} for i in range(len(ann))],
                    "ic": {"月份": [str(p) for p in icm.index], "值": [r6(v) for v in icm.to_numpy()]},
                    "stats": {"IC均值": r6(icm.mean()), "IC胜率": r6((icm > 0).mean()), "IC_t": r6(icm.mean() / icm.std(ddof=1) * np.sqrt(len(icm))), "期数": len(icm),
                              "组序单调性": r6(rho), "多头绝对年化": r6(ann.iloc[-1]), "多头相对年化": r6(rann.iloc[-1]), "多头最大回撤": r6(dd.iloc[-1]), "多头相对最大回撤": r6(rdd.iloc[-1])},
                    "top_nav": [r6(v) for v in g[top_g].to_numpy()], "top_rel": [r6(v) for v in rel[top_g].to_numpy()], "bot_rel": [r6(v) for v in rel[g.columns[0]].to_numpy()],
                    "dates": [str(x.date()) for x in g.index]}
    data = {"dates": [str(x.date()) for x in nav.index], "nav": {k: [r6(v) for v in nav[k].to_numpy()] for k in nav.columns},
            "rel": {k: [r6(v) for v in (nav[k] / nav["沪深300 指数"]).to_numpy()] for k in nav.columns if k != "沪深300 指数"},
            "metrics": metrics, "yearly": yearly, "sel": sel, "top": top.to_dict(), "pool": pool, "fac": fac}
    OUT.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (OUT / "index.html").write_text((HERE / "r4_report.html").read_text(encoding="utf-8").replace("/*__DATA__*/null", payload), encoding="utf-8")
    print(json.dumps({"metrics": metrics, "sel": sel, "fac_stats": {k: v["stats"] for k, v in fac.items()}}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

"""营业部策略报告: 读 rounds/r1 产物 → 指标 / 分年 / 风格 / 扣风格回归 / 入选营业部 + 相对净值时序 → 内嵌进 strategy_report.html。
从项目根运行: PYTHONPATH=$PWD .venv/bin/python3 strategy/panyue/active/lhb_branch_follow/exploration/strategy_report.py
产出: logs/runs/lhb_branch_follow/report/index.html
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
ROOT = HERE.parents[4]
RD = HERE.parent / "rounds" / "r1"
OUT = ROOT / "logs/runs/lhb_branch_follow/report"
LO = "2024-03-01"


def regress(y: pd.Series, X: pd.DataFrame) -> dict:
    d = pd.concat([y.rename("y"), X], axis=1).dropna()
    A = np.column_stack([np.ones(len(d)), d[X.columns].to_numpy()])
    beta, *_ = np.linalg.lstsq(A, d["y"].to_numpy(), rcond=None)
    e = d["y"].to_numpy() - A @ beta
    cov = np.linalg.inv(A.T @ A) * (e @ e) / (len(d) - A.shape[1])
    return {"扣风格后年化": float(beta[0] * 244), "t": float(beta[0] / np.sqrt(cov[0, 0])), "风格解释比例": float(1 - (e @ e) / ((d["y"] - d["y"].mean()) ** 2).sum())}


def main() -> None:
    nav, sn = pd.read_parquet(RD / "nav.parquet"), pd.read_parquet(RD / "style_nav.parquet")
    r, s = nav.pct_change(), sn.pct_change()
    b = r["HS300_INDEX"]
    X = s[s.index > LO].sub(b[b.index > LO], axis=0).assign(EW=(r["HS300_EW"] - b)[r.index > LO])
    m = pd.read_csv(RD / "metrics.csv")
    reg = {k: regress((r[k] - b)[r.index > LO], X) for k in m["组合"].unique() if k != "HS300_EW"}
    for v, c in (("A", "CA"), ("B", "CB")):
        for W in (1, 20, 60):
            for L in (360, 180):
                reg[f"{v}−{c}_W{W}_L{L}"] = regress((r[f"{v}_W{W}_L{L}"] - r[f"{c}_W{W}_L{L}"])[r.index > LO], X)
    y = pd.read_csv(RD / "yearly.csv")
    sy = pd.read_csv(RD / "style_yearly.csv")
    sp = pd.read_csv(RD / "style_position.csv").set_index("组合")
    pk = pd.read_parquet(RD / "picks.parquet")
    top = {f"{v}_W{W}_L{L}": g["入选营业部"].str.split(";").explode().value_counts().head(12).to_dict() for (W, L, v), g in pk.groupby(["W", "L", "版本"])}
    step = np.unique(np.concatenate([np.arange(0, len(nav), 3), [len(nav) - 1]]))
    rel = {}
    for k in list(nav.columns) + list(sn.columns):
        v = (nav[k] if k in nav else sn[k])
        rr = (v / nav["HS300_INDEX"])
        rel[k] = [None if not np.isfinite(x) else round(float(x), 4) for x in rr.to_numpy()[step]]
    clean = lambda v: None if isinstance(v, float) and not np.isfinite(v) else (round(v, 4) if isinstance(v, float) else v)   # noqa: E731
    data = {"metrics": [{k: clean(v) for k, v in row.items()} for row in m.to_dict("records")], "reg": {k: {a: clean(b_) for a, b_ in v.items()} for k, v in reg.items()},
            "yearly": [{k: clean(v) for k, v in row.items()} for row in y.to_dict("records")] + [{k: clean(v) for k, v in row.items()} for row in sy.to_dict("records")],
            "style": {k: {a: clean(float(b_)) for a, b_ in row.items()} for k, row in sp.to_dict("index").items()}, "top": top, "rel": rel,
            "dates": [str(d.date()) for d in nav.index[step]], "start": json.load(open(RD / "start.json"))}
    # r2: 按月滚动的营业部模型 (SPEC §4.7)
    R2 = HERE.parent / "rounds" / "r2"
    if (R2 / "nav.parquet").exists():
        n2 = pd.read_parquet(R2 / "nav.parquet")
        r2 = n2.pct_change()
        b2 = r2["HS300_INDEX"]
        X2 = s[s.index > "2024-01-01"].sub(b2[b2.index > "2024-01-01"], axis=0).assign(EW=(r2["HS300_EW"] - b2)[r2.index > "2024-01-01"])
        keys2 = ["A_W20_L360_月度模型", "CA_W20_L360_月度模型", "A_W20_L360_按年模型", "CA_W20_L360_按年模型"]
        reg2 = {k: regress((r2[k] - b2)[r2.index > "2024-01-01"], X2) for k in keys2}
        reg2["选营业部增量·月度模型"] = regress((r2[keys2[0]] - r2[keys2[1]])[r2.index > "2024-01-01"], X2)
        reg2["选营业部增量·按年模型"] = regress((r2[keys2[2]] - r2[keys2[3]])[r2.index > "2024-01-01"], X2)
        m2 = pd.read_csv(R2 / "metrics.csv")
        y2 = pd.read_csv(R2 / "yearly.csv")
        pk2 = pd.read_parquet(R2 / "picks.parquet")
        i0 = int(np.searchsorted(n2.index, pd.Timestamp("2023-12-29")))
        st2 = np.unique(np.concatenate([np.arange(i0, len(n2), 3), [len(n2) - 1]]))
        rel2 = {k: [None if not np.isfinite(x) else round(float(x), 4) for x in (n2[k] / n2["HS300_INDEX"]).to_numpy()[st2] / (n2[k] / n2["HS300_INDEX"]).to_numpy()[st2][0]] for k in keys2 + ["HS300_EW"]}
        data["r2"] = {"metrics": [{k: clean(v) for k, v in row.items()} for row in m2[m2["区间"] == "各自起点"].to_dict("records")],
                      "reg": {k: {a_: clean(b_) for a_, b_ in v.items()} for k, v in reg2.items()},
                      "yearly": [{k: clean(v) for k, v in row.items()} for row in y2.to_dict("records")],
                      "pool": {"有持仓": [int(pk2["有持仓的营业部"].min()), int(pk2["有持仓的营业部"].max())], "回看够长": [int(pk2["回看期够长的"].min()), int(pk2["回看期够长的"].max())]},
                      "top": pk2["入选营业部"].str.split(";").explode().value_counts().head(12).to_dict(),
                      "rel": rel2, "dates": [str(d.date()) for d in n2.index[st2]]}
    notes = OUT / "notes.json"
    data["notes"] = json.loads(notes.read_text(encoding="utf-8")) if notes.exists() else {}
    OUT.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (OUT / "index.html").write_text((HERE / "strategy_report.html").read_text(encoding="utf-8").replace("/*__DATA__*/null", payload), encoding="utf-8")
    print(f"ok {len(payload) / 1e6:.1f} MB", file=sys.stderr)


if __name__ == "__main__":
    main()

"""营业部优选跟随回测报告 (SPEC E1): 读 rounds/r1 的净值与入选记录 → 汇总 → 内嵌进 report.html。

每个配置 (持仓窗口 W × 回看期 L × 版本) 与三个对照比较 (都从该配置自己的起点算):
    不选营业部  当期全部有资格营业部等权合并持仓, 取同样多的股票 (版本 A 20 只 / B 30 只)
    成交额前 M  不用任何营业部信息, 沪深300 当期成分里近 W 日成交额最大的前 M 只, 按成交额加权 (turnover_control.py, 事后加)
    沪深300 等权
显著性用月度超额: t = 月均值 ÷ 标准差 × √月数。分年超额是区间累计值 (不年化, 2023 与 2026 不是整年)。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 strategy/panyue/active/lhb_branch_follow/exploration/report.py
产出: logs/runs/lhb_branch_follow/report_turnover/index.html (+ data.json)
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
OUT = ROOT / "logs/runs/lhb_branch_follow/report_turnover"  # 与 strategy_report.py 的 report/ 分开 (2026-11-18 两边曾写同一目录)
WS, LS = (1, 20, 60), (360, 180)
M_OF = {"A": 20, "B": 30}
TOP_BRANCH = 15


def monthly(r: pd.Series) -> pd.Series:
    return r.groupby(r.index.to_period("M")).apply(lambda s: float(np.prod(1 + s) - 1))


def rel_stats(r: pd.Series, c: pd.Series) -> dict:
    """r 相对 c: 年化 (按日累计比值), 月度超额的 t 与胜率。"""
    n = len(r)
    rel = (1 + r).cumprod() / (1 + c).cumprod()
    m = monthly(r - c)
    return {"ann": float(rel.iloc[-1] ** (244 / n) - 1), "t": float(m.mean() / m.std(ddof=1) * np.sqrt(len(m))) if m.std(ddof=1) > 0 else None,
            "win": float((m > 0).mean()), "mdd": float((rel / rel.cummax() - 1).min())}


def r4(a) -> list:
    return [None if not np.isfinite(x) else round(float(x), 4) for x in a]


def build() -> dict:
    nav = pd.read_parquet(RD / "nav.parquet").join(pd.read_parquet(RD / "nav_ctrl.parquet"))
    tov = pd.read_parquet(RD / "turnover.parquet").join(pd.read_parquet(RD / "turnover_ctrl.parquet"))
    start = json.loads((RD / "start.json").read_text(encoding="utf-8"))
    picks = pd.read_parquet(RD / "picks.parquet")
    ret = nav.pct_change()
    common = max(pd.Timestamp(v) for k, v in start.items() if k.endswith("_L360"))
    data = {"configs": [], "common": str(common.date()), "end": str(nav.index[-1].date())}
    for W in WS:
        for L in LS:
            for ver in ("A", "B"):
                key = f"{ver}_W{W}_L{L}"
                ctl = {"strat": key, "nosel": f"C{ver}_W{W}_L{L}", "turn": f"TO_W{W}_M{M_OF[ver]}", "ew": "HS300_EW", "idx": "HS300_INDEX"}
                s0 = pd.Timestamp(start[key])
                sub = nav.loc[nav.index >= s0 - pd.Timedelta(days=1)]
                sub = sub.loc[sub.index >= sub.index[sub.index < s0][-1]] if (sub.index < s0).any() else sub
                base = sub.iloc[0]
                series = {k: r4((sub[c] / base[c]).to_numpy()) for k, c in ctl.items()}
                rr = ret.loc[ret.index > s0]
                stats = {}
                for win, lo in (("own", s0), ("common", common)):
                    r = ret.loc[ret.index > lo]
                    stats[win] = {"start": str(lo.date()), "months": int(len(monthly(r[key]))),
                                  "abs": float((1 + r[key]).prod() ** (244 / len(r)) - 1),
                                  **{f"vs_{k}": rel_stats(r[key], r[c]) for k, c in ctl.items() if k != "strat"},
                                  "turnover": float(tov[key][tov.index > lo].sum() * 244 / len(r))}
                yearly = []
                for y, g in rr.groupby(rr.index.year):
                    row = {"year": int(y), "days": int(len(g))}
                    for k, c in ctl.items():
                        row[k] = float((1 + g[c]).prod() - 1)
                    yearly.append(row)
                pk = picks[(picks["W"] == W) & (picks["L"] == L) & (picks["版本"] == ver)].sort_values("月末")
                months = pk["月末"].str[:7].tolist()
                names, wts = [], []
                for _, r in pk.iterrows():
                    nm, w = r["入选营业部"].split(";"), [float(x) for x in r["入选权重"].split(";")]
                    names.append(nm); wts.append(dict(zip(nm, w)))
                cnt = pd.Series([n for ns in names for n in ns]).value_counts()
                top = list(cnt.index[:TOP_BRANCH])
                heat = [[i, j, round(wts[i].get(b, 0.0), 4)] for i in range(len(months)) for j, b in enumerate(top) if wts[i].get(b, 0.0) > 0]
                data["configs"].append({"key": key, "W": W, "L": L, "ver": ver, "start": str(s0.date()), "dates": [str(d.date()) for d in sub.index],
                                        "series": series, "stats": stats, "yearly": yearly,
                                        "picks": {"months": months, "branches": top, "count": [int(cnt[b]) for b in top], "heat": heat,
                                                  "eligible": pk["有资格营业部"].astype(int).tolist(), "n_sel": pk["入选"].astype(int).tolist(),
                                                  "distinct": int(cnt.size)}})
    return data


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    data = build()
    notes = OUT / "notes.json"
    data["notes"] = json.loads(notes.read_text(encoding="utf-8")) if notes.exists() else {}
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (OUT / "data.json").write_text(payload, encoding="utf-8")
    html = (HERE / "report.html").read_text(encoding="utf-8").replace("/*__DATA__*/null", payload)
    (OUT / "index.html").write_text(html, encoding="utf-8")
    print(f"index.html {len(html) / 1e6:.1f} MB; 配置 {len(data['configs'])} 个", file=sys.stderr)

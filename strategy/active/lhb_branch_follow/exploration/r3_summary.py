"""r3 变种汇总 (SPEC §4.8): 把 r2 基线与 r3 各变种放到同一段共同区间里比。

每个变种两条线: 选营业部 (版本 A) / 不选营业部 (同一批营业部等权, 对照)。
「选营业部的增量」= A 与对照的月度收益差, 报年化均值与 t 值 (月度不重叠);
另报扣风格后的年化与 t (与 r2 同口径: 日度超额对 4 个简单风格组合 + 沪深300 等权的超额回归, 取截距)。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 strategy/panyue/active/lhb_branch_follow/exploration/r3_summary.py
产出: rounds/r3/summary.csv, rounds/r3/summary_yearly.csv
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import branch_strategy as BS  # noqa: E402
from strategy_report import regress  # noqa: E402

R = BS.ROOT / "strategy/panyue/active/lhb_branch_follow/rounds"
VARIANTS = {"基线 (持仓20日·门槛100·回看一年)": "r2", "持仓60日": "r3/W60", "持仓120日": "r3/W120", "持仓240日": "r3/W240",
            "营业部门槛50次": "r3/n50", "全历史训练": "r3/all"}


def main() -> None:
    navs, starts = {}, {}
    for name, d in VARIANTS.items():
        p = R / d / "nav.parquet"
        if not p.exists():
            print(f"缺 {d}, 跳过", flush=True)
            continue
        nv, st = pd.read_parquet(p), json.load(open(R / d / "start.json"))
        a = next(k for k in nv.columns if k.startswith("A_") and "按年" not in k)
        ca = next(k for k in nv.columns if k.startswith("CA_") and "按年" not in k)
        navs[name] = (nv[a], nv[ca])
        starts[name] = max(pd.Timestamp(st[a]), pd.Timestamp(st[ca]))
        bench, ew = nv["HS300_INDEX"], nv["HS300_EW"]
    common = max(v for k, v in starts.items() if k != "持仓240日")      # 240 日版起点晚 5 个月, 另设一个含它的共同区间
    common2 = max(starts.values())
    sn = pd.read_parquet(BS.RD / "style_nav.parquet").pct_change()
    br = bench.pct_change()
    Xall = sn.sub(br, axis=0).assign(EW=ew.pct_change() - br)
    rows, yrows = [], []
    for win, lo_of in (("各自起点", lambda n: starts[n]), ("共同区间", lambda n: common), ("共同区间·含240日", lambda n: common2)):
        for name, (a, ca) in navs.items():
            lo = lo_of(name)
            if lo < starts[name]:
                continue
            b = bench.pct_change()[bench.index > lo]
            for lab, s in (("选营业部", a), ("不选营业部", ca)):
                r = s.pct_change()[s.index > lo]
                rows.append({"区间": win, "起点": str(lo.date()), "变种": name, "组合": lab, **BS.stats(r, b)})
            ma = a[a.index >= lo].resample("ME").last().pct_change().dropna()
            mc = ca[ca.index >= lo].resample("ME").last().pct_change().dropna()
            d = (ma - mc).dropna()
            X = Xall[Xall.index > lo]
            for lab, s in (("选营业部", a), ("不选营业部", ca)):
                rg = regress((s.pct_change() - br)[s.index > lo], X)
                rows[-2 if lab == "选营业部" else -1].update({"扣风格后年化": rg["扣风格后年化"], "扣风格t": rg["t"]})
            rg = regress((a.pct_change() - ca.pct_change())[a.index > lo], X)
            rows.append({"区间": win, "起点": str(lo.date()), "变种": name, "组合": "选营业部增量",
                         "年化超额": float(d.mean() * 12), "增量t值": float(d.mean() / d.std(ddof=1) * np.sqrt(len(d))), "月数": len(d),
                         "月度胜率": float((d > 0).mean()), "扣风格后年化": rg["扣风格后年化"], "扣风格t": rg["t"]})
    for name, (a, ca) in navs.items():
        lo = common
        for lab, s in (("选营业部", a), ("不选营业部", ca)):
            r = s.pct_change()[s.index > lo]
            for y, g in r.groupby(r.index.year):
                yrows.append({"变种": name, "组合": lab, "年": y, **BS.stats(g, bench.pct_change().reindex(g.index))})
    out = R / "r3"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out / "summary.csv", index=False)
    pd.DataFrame(yrows).to_csv(out / "summary_yearly.csv", index=False)
    s = pd.DataFrame(rows)
    cols = [c for c in ["区间", "起点", "变种", "组合", "年化收益", "年化超额", "超额夏普", "超额最大回撤", "月度胜率", "增量t值", "扣风格后年化", "扣风格t", "月数"] if c in s]
    print(s[cols].round(3).to_string(index=False))
    print(f"共同区间起点 {common.date()} / 含 240 日 {common2.date()}", flush=True)


if __name__ == "__main__":
    main()

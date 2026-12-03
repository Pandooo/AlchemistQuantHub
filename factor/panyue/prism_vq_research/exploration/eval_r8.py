"""r8 周线版对候选一的配对比较 (SPEC.4.30; 本机运行, AQH 根目录, PYTHONPATH=项目根)。

复用 eval_r5 的打分集成 (种子 0–4 截面秩均值) 与标准月度回测 (前 10% 相对域内等权, 已扣费), 另算:
  ① 标准月度回测的逐月相对收益: 各自年化超额 / 跟踪波动 (逐月相对收益标准差年化) / 信息比率 / 相对净值最大回撤,
     两者逐月差的均值与 Newey-West t (滞后 3); 窗口 2018 / 2021 / 2024 起
  ② 逐日指标的逐月配对差: 5 日 / 20 日秩 IC、头部 10% 的 5 日与 20 日超额 (相对当日成分等权), 月均值的差与 t
  ③ 两者打分的逐日截面秩相关 (全期与逐年)
用法: python .../eval_r8.py <基准> <对比> [--tag r8_w5]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_r5 as E  # noqa: E402

NW_LAG = 3


def nw_t(x) -> tuple[float, float, int]:
    x = pd.Series(x).dropna().to_numpy(float)
    n = len(x)
    if n < 6:
        return np.nan, np.nan, n
    m, e = x.mean(), x - x.mean()
    v = e @ e / n
    for k in range(1, NW_LAG + 1):
        v += 2 * (1 - k / (NW_LAG + 1)) * (e[k:] @ e[:-k]) / n
    return m, m / np.sqrt(v / n), n


def monthly_rel(name: str) -> pd.Series:
    """标准月度回测: 前 10% 相对域内等权净值 → 逐月相对收益。"""
    ln = pd.read_parquet(E.run_bt(name) / "long_nav.parquet")
    moved = ln["long_nav"].ne(1.0) | ln["benchmark_nav"].ne(1.0)
    ln = ln.iloc[max(ln.index.get_loc(moved.idxmax()) - 1, 0):]
    rel = ln["long_nav"] / ln["benchmark_nav"]
    return rel.resample("ME").last().pct_change().dropna()


def rel_stats(m: pd.Series) -> dict:
    nav = (1 + m).cumprod()
    ann = float(nav.iloc[-1]) ** (12 / len(m)) - 1
    te = float(m.std() * np.sqrt(12))
    return {"年化超额": ann, "跟踪波动": te, "信息比率": ann / te, "相对回撤": float((nav / np.maximum(nav.cummax(), 1.0) - 1).min())}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("other")
    ap.add_argument("--tag", default=None)
    a = ap.parse_args(argv)
    rows = []
    mb, mo = monthly_rel(a.base), monthly_rel(a.other)
    for w, st in E.WINDOWS.items():
        b, o = mb[mb.index >= st], mo[mo.index >= st]
        d = (o - b).dropna()
        m, t, n = nw_t(d)
        sb, so = rel_stats(b), rel_stats(o)
        rows.append({"窗口": w, "月数": n, **{f"基准 {k}": v for k, v in sb.items()}, **{f"对比 {k}": v for k, v in so.items()},
                     "逐月差均值": m, "逐月差 t": t})
    t1 = pd.DataFrame(rows)

    sb, so = E.score(a.base), E.score(a.other)
    rows = []
    for w, st in {"全期 (2016 起)": None, **E.WINDOWS}.items():
        db, do = E.daily_series(sb, st), E.daily_series(so, st)
        for col in ("ic", "ic20", "top", "top20"):
            if col not in db.columns:
                continue
            x = pd.concat([db[col], do[col]], axis=1, keys=["b", "o"]).dropna()
            mm = x.groupby(x.index.to_period("M")).mean()
            m, t, n = nw_t(mm["o"] - mm["b"])
            rows.append({"窗口": w, "指标": col, "基准": x["b"].mean(), "对比": x["o"].mean(), "逐月差均值": m, "逐月差 t": t, "月数": n})
    t2 = pd.DataFrame(rows)

    df = sb.merge(so, on=["date", "symbol"], suffixes=("_b", "_o")).dropna()
    rc = df.groupby("date").apply(lambda x: stats.spearmanr(x["pred_b"], x["pred_o"])[0])
    t3 = rc.groupby(rc.index.year).mean().rename("截面秩相关").to_frame()
    t3.loc["全期"] = rc.mean()

    pd.set_option("display.width", 320)
    pd.set_option("display.max_columns", 40)
    print("① 标准月度回测 (前 10% 相对域内等权, 已扣费)\n", t1.round(4).to_string(index=False))
    print("\n② 逐日指标 (逐月配对差)\n", t2.round(4).to_string(index=False))
    print("\n③ 打分截面秩相关\n", t3.round(3).T.to_string())
    if a.tag:
        out = E.OUT / "report"
        out.mkdir(parents=True, exist_ok=True)
        t1.to_csv(out / f"{a.tag}_monthly_versus.csv", index=False, encoding="utf-8")
        t2.to_csv(out / f"{a.tag}_daily_versus.csv", index=False, encoding="utf-8")
        t3.to_csv(out / f"{a.tag}_rankcorr.csv", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

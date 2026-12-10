"""三周期子因子合成探索 · 诊断 (只读, 不训练): 三版 (日线候选一 / 30 分钟线 / 周线) 的互补信息落在哪、头部分歧股的后续表现、
"哪版更好" 能否延续。为合成方向选型提供依据 (用户 2026-12-03: "探索三周期的子因子如何合成一个更强的正式因子")。

素材: 三版完整轮次各 5 种子集成 (eval_r5.ensemble), 三集等权 = 三者截面百分位等权平均 (同 SPEC.8.39)。
标签: rounds/r5/inputs/labels_hs300.parquet (沪深300 逐日成分; 20 日收益 C_{t+20}/C_{t+1} − 1, 到 2026-07-20 的信号日)。
口径: 超额 = 相对当日成分等权; 20 日超额年化 ×252/20; 逐月 = 月末信号日的不重叠样本。

在 AQH 根目录运行: PYTHONPATH=. .venv/bin/python3 factor/panyue/prism_vq_research/exploration/combo_diag.py
输出: rounds/r5/report/combo_diag_*.csv
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_r5 as E  # noqa: E402
from build_pack_tf15 import SOURCES  # noqa: E402

REP = E.OUT / "report"
LAB = {"D": "日线", "M": "30 分钟线", "W": "周线", "EW": "三集等权"}
WINDOWS = {"2018起": "2018-01-01", "2020起": "2020-01-01", "2024起": "2024-01-01"}
K20 = 252 / 20


def _t(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.mean() / x.std(ddof=1) * np.sqrt(len(x))) if len(x) > 2 else np.nan


def panel() -> pd.DataFrame:
    """(日期, 股票) × [D, M, W, EW 的当日百分位, 5 / 20 日超额]; 只留三版都有分且有 20 日标签的行。"""
    parts = []
    for k, (full, _) in SOURCES.items():
        e = E.ensemble(full, E.DEFAULT_SEEDS)
        assert e.attrs["seeds"] == list(E.DEFAULT_SEEDS), (k, e.attrs)
        parts.append(e.set_index(["date", "symbol"])["pred"].rename(k))
    x = pd.concat(parts, axis=1, join="inner").reset_index()
    lab = E.label_frame()
    x = x.merge(lab, on=["date", "symbol"], how="inner").dropna(subset=["ret_20d"])
    g = x.groupby("date")
    for k in ("D", "M", "W"):
        x[k] = g[k].rank(pct=True)
    x["EW"] = x[["D", "M", "W"]].mean(axis=1)
    x["EW"] = x.groupby("date")["EW"].rank(pct=True)
    x["ex20"] = x["ret_20d"] - g["ret_20d"].transform("mean")
    x["ex5"] = x["ret"] - g["ret"].transform("mean")
    return x


def deciles(x: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for w, st in WINDOWS.items():
        y = x[x["date"] >= st]
        for k in ("D", "M", "W", "EW"):
            dec = np.minimum((y[k] * 10).apply(np.ceil), 10).astype(int)
            prof = y.groupby([y["date"], dec])["ex20"].mean().groupby(level=1).mean() * K20 * 100
            rows.append({"窗口": w, "打分": LAB[k], **{f"第{i}组": prof.get(i, np.nan) for i in range(1, 11)}})
    return pd.DataFrame(rows)


def overlap(x: pd.DataFrame) -> pd.DataFrame:
    """头部 10% 集合两两重合度 (逐日 |A∩B| / |A| 的均值) 与三集等权头部来自各版头部的比例。"""
    top = {k: x[k] > 0.9 for k in ("D", "M", "W", "EW")}
    rows = []
    for a, b in (("D", "M"), ("D", "W"), ("M", "W"), ("EW", "D"), ("EW", "M"), ("EW", "W")):
        both = (top[a] & top[b]).groupby(x["date"]).sum() / top[a].groupby(x["date"]).sum()
        rows.append({"组合": f"{LAB[a]} 头部 ∩ {LAB[b]} 头部 / {LAB[a]} 头部", "2018起": both[both.index >= "2018-01-01"].mean(),
                     "2024起": both[both.index >= "2024-01-01"].mean()})
    return pd.DataFrame(rows)


def agreement(x: pd.DataFrame) -> pd.DataFrame:
    """日线头部 10% 内按另两版的看法分组: 20 日超额 (年化) 与占比。检验 "另两版看空的头部股是否拖累" (否决式合成的依据)。"""
    rows = []
    for w, st in WINDOWS.items():
        y = x[(x["date"] >= st) & (x["D"] > 0.9)].copy()
        mn = y[["M", "W"]].min(axis=1)
        y["组"] = np.select([mn >= 0.5, mn >= 0.2], ["另两版都在上半区", "另两版最低在 20%–50%"], "另两版至少一个在后 20%")
        for gname, gy in y.groupby("组"):
            daily = gy.groupby("date")["ex20"].mean()
            rows.append({"窗口": w, "日线头部内分组": gname, "占比": len(gy) / len(y), "20日超额(年化,%)": daily.mean() * K20 * 100,
                         "逐月t": _t(daily.groupby(daily.index.to_period("M")).mean())})
    return pd.DataFrame(rows)


def persistence(x: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """逐月 (月末信号日, 不重叠): 各版头部 10% 的 20 日超额。① 各版对三集等权的月度差的一阶自相关; ② 滚动择优: 每月取过去 12 个月
    (只用信号日前已兑现的月份, 即跳过最近 1 个月) 头部超额最高的版本, 其下月头部超额对三集等权。"""
    me = x.groupby(x["date"].dt.to_period("M"))["date"].max()
    y = x[x["date"].isin(me.values)]
    m = pd.DataFrame({k: y[y[k] > 0.9].groupby("date")["ex20"].mean() for k in ("D", "M", "W", "EW")}) * 100
    ac = []
    for k in ("D", "M", "W"):
        d = m[k] - m["EW"]
        ac.append({"版本": LAB[k], "对三集等权月度差均值(个点)": d.mean(), "一阶自相关": d.autocorr(1),
                   "12个月滚动均值与下月的相关": d.rolling(12).mean().shift(2).corr(d)})
    trail = m[["D", "M", "W"]].rolling(12).mean().shift(2)   # 信号日 t 时, t−1 月的 20 日收益尚未兑现 → 跳过
    pick = trail.idxmax(axis=1).dropna()
    got = pd.Series([m.loc[i, pick[i]] for i in pick.index], index=pick.index)
    rows = []
    for w, st in WINDOWS.items():
        sel = got.index >= st
        d = (got - m["EW"].reindex(got.index))[sel]
        rows.append({"窗口": w, "月数": int(sel.sum()), "滚动择优 头部20日超额(月均,个点)": got[sel].mean(), "三集等权": m["EW"].reindex(got.index)[sel].mean(),
                     "差(个点)": d.mean(), "差 t": _t(d), "选中占比 日/30分/周": "/".join(f"{(pick[sel] == k).mean():.2f}" for k in ("D", "M", "W"))})
    return pd.DataFrame(ac), pd.DataFrame(rows)


def main() -> int:
    x = panel()
    print(f"面板 {len(x)} 行, {x['date'].min().date()} ~ {x['date'].max().date()}, 日均 {x.groupby('date').size().mean():.0f} 只")
    pd.set_option("display.width", 300)
    pd.set_option("display.max_columns", 30)
    out = {"deciles": deciles(x), "overlap": overlap(x), "agreement": agreement(x)}
    out["persist_ac"], out["persist_pick"] = persistence(x)
    for k, t in out.items():
        t.to_csv(REP / f"combo_diag_{k}.csv", index=False, encoding="utf-8")
        print(f"\n== {k}\n{t.round(3).to_string(index=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

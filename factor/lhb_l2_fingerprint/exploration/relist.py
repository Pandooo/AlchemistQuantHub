"""「模型挑出的未上榜票, 后来有没有真上榜」(SPEC §4.18 四)。

只读 market.py 的 e14 全天打分 (未上榜对照, 每市场每天 500 只) 与样本清单里的上榜真值, 不读逐笔, 不读第一层。
对每个未上榜票-日, 看它此后 1 / 3 / 5 个交易日内是否上榜、上榜时榜上有没有该类席位; 逐日把未上榜票按打分分 5 组, 比较各组的后续比率。
三种打分各做一遍: 完整模型 (日线基准量 + 委托特征) / 只用日线基准量 (对照) / 只取模型里委托特征的那部分。
事后补充 (不在预先写下的规则里):
  · 在日线基准量打分的每一组内部, 再按委托特征部分分 5 组 —— 直接量「委托特征在基准之上的增量」。
  · 「上榜且有该类席位」= 「会不会上榜」×「上榜后榜上有没有该类席位」。模型学的是后一项 (上榜票里谁在榜), 所以另做一张表:
    只看此后 k 日内确实上榜的那些未上榜票-日, 当日打分对「榜上有没有该类席位」的 AUC (逐月算再平均)。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/relist.py
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/e14_relist_{groups,summary,cond}.csv
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import intraday as I  # noqa: E402
import market as M  # noqa: E402

OUT = M.OUT
HORIZONS = (1, 3, 5)
NG = 5
KIND = {"f": "完整模型", "b": "只用日线基准量", "z": "只取委托特征部分", "zb": "基准同组内按委托特征部分"}
RATIO_MIN, MONTH_MIN = 1.5, 0.70


def _cut(x: pd.Series) -> pd.Series:
    return pd.qcut(x.rank(method="first"), NG, labels=False) if x.notna().sum() >= NG else pd.Series(np.nan, index=x.index)


def market_frame(mk: str) -> pd.DataFrame:
    """某市场全部有打分的未上榜票-日: 打分分组 + 此后 k 日的上榜结局。"""
    bags = pd.read_parquet(OUT / "bags500.parquet")
    bags = bags[bags["market"] == mk]
    days = np.sort(bags["date"].unique())
    codes = pd.Index(bags["thscode"].unique())
    lst = bags[bags["is_listed"]]
    ci, di = codes.get_indexer(lst["thscode"]), np.searchsorted(days, lst["date"].to_numpy())
    flags = {"listed": np.ones(len(lst), bool), **{t: (lst[f"share_{t}"] > 0).to_numpy() for t in M.TN}}
    cum = {}
    for k, v in flags.items():                       # 沿日期方向的累计上榜次数, 用于取「此后 k 日内有没有」
        a = np.zeros((len(codes), len(days) + 1), np.int32)
        np.add.at(a, (ci[v], di[v] + 1), 1)
        cum[k] = np.cumsum(a, axis=1)
    sc = pd.read_parquet(OUT / f"e14_{mk}_scores.parquet")
    sc = sc[(sc["w"] == I.DAY) & ~sc["is_listed"]].copy()
    c, d = codes.get_indexer(sc["thscode"]), np.searchsorted(days, sc["date"].to_numpy())
    for h in HORIZONS:
        ok = d + h < len(days)                       # 样本末尾不足 h 日的不算
        hi = np.minimum(d + h + 1, len(days))
        for k in flags:
            sc[f"{k}_{h}"] = np.where(ok, cum[k][c, hi] - cum[k][c, d + 1] > 0, np.nan)
    by = sc.groupby("date", sort=False)
    for t in M.TN:
        for kind in ("f", "b", "z"):
            sc[f"g_{kind}_{t}"] = by[f"{kind}_{t}"].transform(_cut)
        sc[f"g_zb_{t}"] = sc.groupby(["date", f"g_b_{t}"], sort=False)[f"z_{t}"].transform(_cut)
    sc["month"] = sc["date"].dt.strftime("%Y-%m")
    sc["market"] = mk
    return sc


def tabulate(sc: pd.DataFrame, scope: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    grp, summ = [], []
    for t in M.TN:
        for kind in KIND:
            g = f"g_{kind}_{t}"
            for h in HORIZONS:
                for oc, col in (("上榜", f"listed_{h}"), ("上榜且有该类席位", f"{t}_{h}")):
                    x = sc[[g, col, "month"]].dropna()
                    r = x.groupby(g)[col].agg(["mean", "sum", "size"])
                    for gi, row in r.iterrows():
                        grp.append({"范围": scope, "目标": t, "打分": KIND[kind], "此后几日": h, "结局": oc, "组": int(gi) + 1, "比率": row["mean"], "事件数": int(row["sum"]), "票日": int(row["size"])})
                    mm = x[x[g].isin([0, NG - 1])].groupby(["month", g])[col].mean().unstack()
                    lo, hi = r.loc[0, "mean"], r.loc[NG - 1, "mean"]
                    summ.append({"范围": scope, "目标": t, "打分": KIND[kind], "此后几日": h, "结局": oc, "最低组": lo, "最高组": hi, "比值": hi / lo if lo > 0 else np.nan,
                                 "最高组高于最低组的月份占比": float((mm[NG - 1] > mm[0]).mean()), "月数": len(mm), "事件数": int(r["sum"].sum())})
    return pd.DataFrame(grp), pd.DataFrame(summ)


def conditional(sc: pd.DataFrame, scope: str) -> pd.DataFrame:
    """只看此后 h 日内确实上榜的未上榜票-日: 当日打分对「榜上有没有该类席位」的 AUC。逐月 (正反例各 ≥ 5) 算再平均; 两市合并时逐 (市场, 月) 算, 因为两市各用各的模型。"""
    rows = []
    for t in M.TN:
        for h in HORIZONS:
            x = sc[sc[f"listed_{h}"] == 1]
            for kind in ("f", "b", "z"):
                v = x[[f"{kind}_{t}", f"{t}_{h}", "month", "market"]].dropna()
                a = []
                for _, g in v.groupby(["market", "month"]):
                    y = g[f"{t}_{h}"].to_numpy()
                    if min(y.sum(), len(y) - y.sum()) >= 5:
                        a.append(M.auc(y, g[f"{kind}_{t}"].to_numpy()))
                a = pd.Series(a, dtype=float)
                rows.append({"范围": scope, "目标": t, "此后几日": h, "打分": KIND[kind], "AUC": a.mean(), "高于0.5的月份占比": (a > 0.5).mean(), "t": M.tstat(a - 0.5), "可算的月数": len(a),
                             "后来上榜的票日": len(v), "其中有该类席位": int(v[f"{t}_{h}"].sum())})
    return pd.DataFrame(rows)


def main() -> None:
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 400)
    frames = {mk: market_frame(mk) for mk in ("SZ", "SH")}
    both = pd.concat(frames.values(), ignore_index=True)
    grp, summ = zip(*[tabulate(x, n) for n, x in (("两市合并", both), ("深市", frames["SZ"]), ("沪市", frames["SH"]))])
    grp, summ = pd.concat(grp, ignore_index=True), pd.concat(summ, ignore_index=True)
    grp.to_csv(OUT / "e14_relist_groups.csv", index=False); summ.to_csv(OUT / "e14_relist_summary.csv", index=False)
    summ["通过"] = (summ["比值"] > RATIO_MIN) & (summ["最高组高于最低组的月份占比"] >= MONTH_MIN)
    print(f"未上榜票-日 (有打分): 两市 {len(both)}, 深市 {len(frames['SZ'])}, 沪市 {len(frames['SH'])}; 区间 {both['date'].min().date()} ~ {both['date'].max().date()}, {both['date'].nunique()} 天")
    base = both[[f"listed_{h}" for h in HORIZONS]].mean()
    print("未上榜票此后 1 / 3 / 5 日内上榜的总体比率:", base.round(4).to_dict())
    for scope in ("两市合并", "深市", "沪市"):
        for oc in ("上榜且有该类席位", "上榜"):
            s = summ[(summ["范围"] == scope) & (summ["结局"] == oc)]
            print(f"\n==== [{scope}] 结局 = {oc}: 最高组 ÷ 最低组 (括号 = 最高组高于最低组的月份占比), 各列 = 此后 1 / 3 / 5 日 ====")
            cell = s.assign(v=s["比值"].map("{:.2f}".format) + " (" + s["最高组高于最低组的月份占比"].map("{:.0%}".format) + ")" + np.where(s["通过"], " ✓", ""))
            print(cell.pivot(index=["目标", "打分"], columns="此后几日", values="v").reindex(pd.MultiIndex.from_product([M.TN, list(KIND.values())])).to_string())
    s = summ[(summ["范围"] == "两市合并") & (summ["结局"] == "上榜且有该类席位") & (summ["此后几日"] == 1)]
    print("\n两市合并、此后 1 日、上榜且有该类席位: 各组比率 (%)")
    g = grp[(grp["范围"] == "两市合并") & (grp["结局"] == "上榜且有该类席位") & (grp["此后几日"] == 1)]
    print((g.pivot(index=["目标", "打分"], columns="组", values="比率") * 100).round(3).reindex(pd.MultiIndex.from_product([M.TN, list(KIND.values())])).to_string())
    print("事件数 (此后 1 日内上榜且有该类席位的未上榜票-日):", s[s["打分"] == "完整模型"].set_index("目标")["事件数"].to_dict())
    p = summ[(summ["范围"] == "两市合并") & (summ["结局"] == "上榜且有该类席位")].pivot_table(index="打分", columns="此后几日", values="通过", aggfunc="sum").reindex(list(KIND.values()))
    print(f"\n预设判定 (比值 > {RATIO_MIN} 且最高组高于最低组的月份占比 ≥ {MONTH_MIN:.0%}), 两市合并、上榜且有该类席位, 8 个目标里通过的个数:"); print(p.to_string())

    cond = pd.concat([conditional(x, n) for n, x in (("两市合并", both), ("深市", frames["SZ"]), ("沪市", frames["SH"]))], ignore_index=True)
    cond.to_csv(OUT / "e14_relist_cond.csv", index=False)
    print("\n==== 事后补充: 只看后来确实上榜的未上榜票-日, 当日打分对「榜上有没有该类席位」的 AUC (逐月平均; 括号 = 高于 0.5 的月份占比) ====")
    for scope in ("两市合并", "深市", "沪市"):
        c = cond[cond["范围"] == scope]
        cell = c.assign(v=c["AUC"].map("{:.3f}".format) + " (" + c["高于0.5的月份占比"].map("{:.0%}".format) + ")")
        print(f"[{scope}]"); print(cell.pivot(index="目标", columns=["此后几日", "打分"], values="v").reindex(M.TN).to_string())
    c = cond[(cond["范围"] == "两市合并") & (cond["打分"] == "完整模型")]
    print("样本量 (两市合并): 后来上榜的票-日 / 其中有该类席位"); print(c.assign(v=c["后来上榜的票日"].astype(str) + " / " + c["其中有该类席位"].astype(str)).pivot(index="目标", columns="此后几日", values="v").reindex(M.TN).to_string())
    c = cond[cond["范围"] == "两市合并"].pivot_table(index="目标", columns=["此后几日", "打分"], values="t").reindex(M.TN)
    print("AUC − 0.5 的逐月 t 值 (两市合并):"); print(c.round(1).to_string())


if __name__ == "__main__":
    main()

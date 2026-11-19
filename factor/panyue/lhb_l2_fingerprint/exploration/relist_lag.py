"""「上榜前第 k 天的打分, 能不能认出上榜日榜上有没有该类席位」—— 事后补充检验的前视 / 解释性核查 (SPEC §4.18 四; 只读 e14 打分与样本清单)。

三个问题:
  1. 换成前 2 / 3 / 5 / 10 / 20 天还认不认得出? 认得出且不衰减 → 是股票自身的长期属性, 不是「前一天有人在交易」。
  2. 剔除此前 20 个交易日内上过榜的股票后还成立吗? 不成立 → 只是「前几天榜上已经公布过同一批席位」。
  3. 用「这只股票此前 60 个交易日内上榜时, 榜上有该类席位的比例」这一公开信息来认, 能到多少? 委托特征在它之上还有没有增量?

从项目根运行:  PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/relist_lag.py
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
LAGS = (1, 2, 3, 5, 10, 20)
FRESH, HIST = 20, 60


def frame(mk: str) -> pd.DataFrame:
    bags = pd.read_parquet(OUT / "bags500.parquet")
    bags = bags[bags["market"] == mk]
    days = np.sort(bags["date"].unique())
    codes = pd.Index(bags["thscode"].unique())
    lst = bags[bags["is_listed"]]
    ci, di = codes.get_indexer(lst["thscode"]), np.searchsorted(days, lst["date"].to_numpy())
    flags = {"listed": np.ones(len(lst), bool), **{t: (lst[f"share_{t}"] > 0).to_numpy() for t in M.TN}}
    cum = {}
    for k, v in flags.items():
        a = np.zeros((len(codes), len(days) + 1), np.int32)
        np.add.at(a, (ci[v], di[v] + 1), 1)
        cum[k] = np.cumsum(a, axis=1)          # cum[:, j] = 第 j 天之前 (不含) 的累计次数
    cols = ["date", "thscode", "w", "is_listed"] + [f"{k}_{t}" for k in ("f", "b", "z") for t in M.TN]
    sc = pd.read_parquet(OUT / f"e14_{mk}_scores.parquet", columns=cols, filters=[("w", "==", I.DAY)])
    sc = sc[~sc["is_listed"]].copy()
    c, d = codes.get_indexer(sc["thscode"]), np.searchsorted(days, sc["date"].to_numpy())
    n = len(days)
    for k in LAGS:
        ok = d + k < n
        j = np.minimum(d + k, n - 1)
        hit = cum["listed"][c, j + 1] - cum["listed"][c, j] > 0          # 恰好在第 d+k 天上榜
        sc[f"L{k}"] = ok & hit
        for t in M.TN:
            sc[f"{t}_{k}"] = cum[t][c, j + 1] - cum[t][c, j] > 0
        lo = np.maximum(d - FRESH, 0)
        sc[f"fresh{k}"] = cum["listed"][c, j] - cum["listed"][c, lo] == 0   # [d−20, d+k−1] 内没上过榜
    lo = np.maximum(d - HIST, 0)
    nl = cum["listed"][c, d] - cum["listed"][c, lo]                         # 第 d 天之前 60 日内上榜次数 (第 d 天收盘时全部已公布)
    sc["n_hist"] = nl
    for t in M.TN:
        sc[f"h_{t}"] = np.where(nl > 0, (cum[t][c, d] - cum[t][c, lo]) / np.maximum(nl, 1), np.nan)
    sc["month"] = sc["date"].dt.strftime("%Y-%m")
    sc["market"] = mk
    return sc


def auc_by_month(x: pd.DataFrame, s: str, y: str) -> tuple[float, float, int, int]:
    v = x[[s, y, "month", "market"]].dropna()
    a = []
    for _, g in v.groupby(["market", "month"]):
        yy = g[y].to_numpy()
        if min(yy.sum(), len(yy) - yy.sum()) >= 5:
            a.append(M.auc(yy, g[s].to_numpy()))
    a = pd.Series(a, dtype=float)
    return a.mean(), M.tstat(a - 0.5), len(a), len(v)


def pooled(x: pd.DataFrame, s: str, y: str) -> float:
    """样本少、逐月算不动时用: 各市场内合并算 AUC, 再按样本量加权。"""
    v = x[[s, y, "market"]].dropna()
    r = [(M.auc(g[y].to_numpy(), g[s].to_numpy()), len(g)) for _, g in v.groupby("market") if 0 < g[y].sum() < len(g)]
    return float(np.average([a for a, _ in r], weights=[w for _, w in r])) if r else np.nan


def main() -> None:
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
    sc = pd.concat([frame(mk) for mk in ("SZ", "SH")], ignore_index=True)
    name = {"f": "完整模型", "b": "只用日线状态", "z": "只取委托特征部分"}
    rows = []
    for k in LAGS:
        x = sc[sc[f"L{k}"]]
        xf = x[x[f"fresh{k}"]]
        for t in M.TN:
            for kind in ("f", "b", "z"):
                a, ts, nm, nn = auc_by_month(x, f"{kind}_{t}", f"{t}_{k}")
                af, tf, nmf, nnf = auc_by_month(xf, f"{kind}_{t}", f"{t}_{k}")
                rows.append({"提前几天": k, "目标": t, "打分": name[kind], "AUC": a, "t": ts, "月数": nm, "票日": nn,
                             "AUC_近20日未上榜": af, "t_近20日未上榜": tf, "月数_": nmf, "票日_": nnf, "合并AUC_近20日未上榜": pooled(xf, f"{kind}_{t}", f"{t}_{k}")})
    r = pd.DataFrame(rows)
    r.to_csv(OUT / "e14_prelist_lag.csv", index=False)
    for col, title in (("AUC", "全部"), ("AUC_近20日未上榜", "剔除此前 20 个交易日内上过榜的 (逐月平均)"), ("合并AUC_近20日未上榜", "同上 (市场内合并)")):
        print(f"\n==== {title}: 各列 = 提前几天 ====")
        print(r.pivot(index=["目标", "打分"], columns="提前几天", values=col).reindex(pd.MultiIndex.from_product([M.TN, list(name.values())])).round(3).to_string())
    print("\n样本量 (票-日): 全部 / 近 20 日未上榜")
    s = r[r["打分"] == "完整模型"]
    print(s.assign(v=s["票日"].astype(str) + " / " + s["票日_"].astype(str)).pivot(index="目标", columns="提前几天", values="v").reindex(M.TN).to_string())
    print("\nt 值 (只取委托特征部分): 全部 / 近 20 日未上榜")
    s = r[r["打分"] == "只取委托特征部分"]
    print(s.assign(v=s["t"].round(1).astype(str) + " / " + s["t_近20日未上榜"].round(1).astype(str)).pivot(index="目标", columns="提前几天", values="v").reindex(M.TN).to_string())

    # 问题 3: 公开的历史榜单信息能认到多少; 委托特征部分在它之上的增量 (提前 1 天)
    x = sc[sc["L1"]]
    print(f"\n==== 提前 1 天: 此前 {HIST} 日内上过榜的占 {float((x['n_hist'] > 0).mean()):.1%} ({int((x['n_hist'] > 0).sum())} / {len(x)}) ====")
    out = []
    for t in M.TN:
        h = x[x["n_hist"] > 0]
        a_h = pooled(h, f"h_{t}", f"{t}_1")
        a_z = pooled(h, f"z_{t}", f"{t}_1")
        # 在历史比例相同的层内 (0 / 中间 / 1) 看委托特征部分
        hh = h.assign(layer=np.select([h[f"h_{t}"] == 0, h[f"h_{t}"] == 1], [0, 2], 1))
        parts = [(M.auc(g[f"{t}_1"].to_numpy(), g[f"z_{t}"].to_numpy()), len(g)) for _, g in hh.groupby(["market", "layer"]) if 5 <= g[f"{t}_1"].sum() <= len(g) - 5]
        a_in = float(np.average([a for a, _ in parts], weights=[w for _, w in parts])) if parts else np.nan
        n0 = x[x["n_hist"] == 0]
        out.append({"目标": t, "有历史榜单的票日": len(h), "历史榜上比例": a_h, "委托特征部分": a_z, "历史比例同层内的委托特征部分": a_in, "无历史榜单的票日": len(n0), "无历史榜单: 委托特征部分": pooled(n0, f"z_{t}", f"{t}_1"),
                    "无历史榜单: 只用日线状态": pooled(n0, f"b_{t}", f"{t}_1")})
    print(pd.DataFrame(out).round(3).to_string(index=False))


if __name__ == "__main__":
    main()

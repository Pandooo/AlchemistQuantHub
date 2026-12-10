"""量化通道席位的日级指纹 (SPEC §4.11 第一部分, E7)。量化通道 = 中金上海分公司 + 华鑫上海分公司 (用户 2026-11-14 定)。

1  样本外 AUC: 滚动 (过去 3 个月学、预判下 1 个月), 「状态 + E4 的 58 个特征」对比「只用状态」; 机构专用 / 拉萨系 / 量化通道 并排。
2  同一只股票内部的 AUC (是当日状态还是股票属性)。
3  与机构专用分不分得开: 只取「机构专用与量化通道恰好一个在榜」的票-日, 滚动训练一个二选一模型。
4  方向 (后视镜口径): 主要特征对三类席位占前五构成的偏秩相关 (控制状态与月份), 并排。

从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/quant.py
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/{e7q_scores.parquet, e7q_monthly.csv, e7q_directions.csv}
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import QuantileTransformer

sys.path.insert(0, str(Path(__file__).parent))
import dims_eval as D  # noqa: E402
import extrap as E  # noqa: E402
import features as F  # noqa: E402
import rolling as R  # noqa: E402
import screen as S  # noqa: E402

warnings.filterwarnings("ignore")
OUT = F.OUT
SNAP = OUT / "snapshot_2024"
STATE = list(R.STATE)
GROUPS = ("inst", "lasa", "quant")
CN = {"inst": "机构专用", "lasa": "拉萨系", "quant": "量化通道"}
TG = [f"{g}_{s}" for g in GROUPS for s in ("buy", "sell")]
SEL = [f"2024-{m:02d}" for m in range(4, 13)]
HEAD = ["g16_int_all", "g16_b1", "d1_n_share", "g17_le20ms", "g17_b100", "g7_c_lt100", "g7_c_100_1s", "g7_c_gt10m", "g7_wait_med",
        "F7_fast_cancel_share", "F6_cancel_share", "F5_life_median", "F1_size_median", "F2_size_dispersion", "g8_gini", "g8_big1m", "g8_small1w",
        "g9_deep", "g10_full_fill", "g10_sweep", "g10_partial_cancel", "g14_hit_size", "F4_taker_share", "d4_chain_share", "d4_gap_cv", "d5_q1000"]


def labels(d: pd.DataFrame) -> pd.DataFrame:
    """四类互斥席位的标签沿用 rolling.labels; 量化通道是其他营业部的子集, 单独加。"""
    d = R.labels(d)
    for s in ("buy", "sell"):
        d[f"has_quant_{s}"] = (d[f"share_quant_{s}"] > 0).astype(int)
        d[f"comp_quant_{s}"] = d[f"share_quant_{s}"] / d[f"top5_{s}"].where(d[f"top5_{s}"] > 0)
    return d


def prep(tr: pd.DataFrame, te: pd.DataFrame, cols: list[str]):
    med = tr[cols].median().fillna(0.0)
    qt = QuantileTransformer(n_quantiles=min(200, len(tr)), output_distribution="uniform", random_state=0)
    return qt.fit_transform(tr[cols].fillna(med).to_numpy(dtype=float)) - 0.5, qt.transform(te[cols].fillna(med).to_numpy(dtype=float)) - 0.5


def frames(bags: pd.DataFrame, extra: pd.DataFrame):
    months = sorted(bags["month"].unique())
    for tm in [m for m in months if all(R.month_add(m, -k) in months for k in range(1, R.TRAIN_MONTHS + 1))]:
        tr_m = [R.month_add(tm, -k) for k in range(1, R.TRAIN_MONTHS + 1)]
        d = bags[bags["is_listed"] & bags["month"].isin(tr_m + [tm])].merge(R.wide_features(tm), on=["date", "thscode"], how="left").merge(extra, on=["date", "thscode"], how="left")
        d = labels(d)
        yield tm, d[d["month"].isin(tr_m)], d[d["month"] == tm].copy()


def main() -> None:
    pd.set_option("display.width", 300); pd.set_option("display.max_rows", 200); pd.set_option("display.max_columns", 60)
    kept = pd.read_csv(SNAP / "e4_kept.csv")
    kcols = STATE + [c for f in kept.loc[kept["保留"], "特征"] for c in S.cols_of(f)]
    ns = len(STATE)
    extra = D.load_dims().merge(S.load_dims2(), on=["date", "thscode"], how="inner")
    bags = pd.read_parquet(OUT / "bags.parquet")
    rows, parts, duel = [], [], []
    for tm, tr, te in frames(bags, extra):
        xtr, xte = prep(tr, te, kcols)
        for t in TG:
            y = tr[f"has_{t}"].to_numpy()
            te[f"k_{t}"] = LogisticRegression(C=1.0, max_iter=3000).fit(xtr, y).predict_proba(xte)[:, 1]
            te[f"s_{t}"] = LogisticRegression(C=1.0, max_iter=3000).fit(xtr[:, :ns], y).predict_proba(xte[:, :ns])[:, 1]
            rows.append({"检验月": tm, "目标": t, "进榜率": te[f"has_{t}"].mean(), "只用状态": roc_auc_score(te[f"has_{t}"], te[f"s_{t}"]), "状态+58个": roc_auc_score(te[f"has_{t}"], te[f"k_{t}"])})
        # 机构专用 vs 量化通道 二选一: 只取恰好一个在榜的票-日
        for s in ("buy", "sell"):
            mtr = (tr[f"has_inst_{s}"] + tr[f"has_quant_{s}"]) == 1
            mte = (te[f"has_inst_{s}"] + te[f"has_quant_{s}"]) == 1
            ytr, yte = tr.loc[mtr, f"has_quant_{s}"].to_numpy(), te.loc[mte, f"has_quant_{s}"].to_numpy()
            if min(ytr.sum(), len(ytr) - ytr.sum()) < 20 or min(yte.sum(), len(yte) - yte.sum()) < 5:
                continue
            a = LogisticRegression(C=1.0, max_iter=3000).fit(xtr[mtr.to_numpy()], ytr).predict_proba(xte[mte.to_numpy()])[:, 1]
            b = LogisticRegression(C=1.0, max_iter=3000).fit(xtr[mtr.to_numpy()][:, :ns], ytr).predict_proba(xte[mte.to_numpy()][:, :ns])[:, 1]
            duel.append({"检验月": tm, "榜": s, "n": int(mte.sum()), "其中量化": int(yte.sum()), "只用状态": roc_auc_score(yte, b), "状态+58个": roc_auc_score(yte, a)})
        parts.append(te[["date", "symbol", "thscode", "month", "is_listed"] + [f"has_{t}" for t in TG] + [f"k_{t}" for t in TG] + [f"s_{t}" for t in TG]])
    m = pd.DataFrame(rows); m["增量"] = m["状态+58个"] - m["只用状态"]
    m.to_csv(OUT / "e7q_monthly.csv", index=False)
    sc = pd.concat(parts, ignore_index=True); sc.to_parquet(OUT / "e7q_scores.parquet", index=False)

    print("==== 1 样本外 AUC (滚动; 状态 + 58 个特征 对比 只用状态) ====")
    for name, sub in (("2024 年 9 个检验月", m[m["检验月"].isin(SEL)]), ("2024 年以外 11 个检验月 (2023-10~12, 2025-01~08)", m[~m["检验月"].str.startswith("2024")]), ("全部 23 个检验月", m)):
        g = sub.groupby("目标", sort=False)
        t = pd.DataFrame({"进榜率": g["进榜率"].mean(), "只用状态": g["只用状态"].mean(), "状态+58个": g["状态+58个"].mean(), "增量": g["增量"].mean(),
                          "增量t": g["增量"].apply(S.tstat), "为正月数": g["增量"].apply(lambda x: f"{int((x > 0).sum())}/{len(x)}"), "最低月AUC": g["状态+58个"].min()})
        print(f"[{name}]"); print(t.round(3).to_string())
    piv = m.pivot(index="检验月", columns="目标", values="状态+58个")[TG]
    print("\n逐月 AUC (状态 + 58 个):"); print(piv.round(3).to_string())

    print("\n==== 2 同一只股票内部的 AUC (上榜日之间配对) ====")
    rng = np.random.default_rng(E.SEED)
    out = []
    for t in TG:
        a = E.within_auc(sc, f"k_{t}", f"has_{t}", False).set_index("symbol"); b = E.within_auc(sc, f"s_{t}", f"has_{t}", False).set_index("symbol")
        ck, cs, pr = a["conc"].to_numpy(), b["conc"].reindex(a.index).to_numpy(), a["pairs"].to_numpy()
        pick = rng.integers(0, len(pr), size=(E.N_BOOT, len(pr)))
        bk = ck[pick].sum(axis=1) / pr[pick].sum(axis=1)
        out.append({"目标": t, "股票数": len(pr), "配对数": int(pr.sum()), "跨股票AUC": roc_auc_score(sc[f"has_{t}"], sc[f"k_{t}"]), "同股票_只用状态": cs.sum() / pr.sum(),
                    "同股票_状态+58个": ck.sum() / pr.sum(), "95%下限": np.quantile(bk, .025), "95%上限": np.quantile(bk, .975)})
    print(pd.DataFrame(out).round(3).to_string(index=False))

    print("\n==== 3 与机构专用分不分得开 (只取两者恰好一个在榜的票-日; 目标 = 是量化通道) ====")
    d = pd.DataFrame(duel); d["增量"] = d["状态+58个"] - d["只用状态"]
    g = d.groupby("榜")
    print(pd.DataFrame({"检验月数": g.size(), "月均票日": g["n"].mean(), "只用状态": g["只用状态"].mean(), "状态+58个": g["状态+58个"].mean(), "增量": g["增量"].mean(), "增量t": g["增量"].apply(S.tstat)}).round(3).to_string())
    lab = sc[[f"has_{t}" for t in TG]].corr().round(2)
    print("\n六个标签之间的相关 (上榜票-日):"); print(lab.to_string())
    print("\n六个打分之间的秩相关:"); print(sc[[f"k_{t}" for t in TG]].corr(method="spearman").round(2).to_string())

    print("\n==== 4 方向 (后视镜口径, 26 个月全部上榜票-日; 控制状态与月份后, 特征对该类席位占前五构成的偏秩相关) ====")
    lst = labels(bags[bags["is_listed"]].merge(R.wide_features(R.FULL), on=["date", "thscode"], how="left").merge(extra, on=["date", "thscode"], how="left"))
    F.N_PERM = 0
    rng = np.random.default_rng(F.SEED)
    rows = []
    for f in HEAD:
        rec = {"特征": f}
        for g_ in GROUPS:
            for s in ("buy", "sell"):
                col = f"bag__{f}" if f in S.BAG_LEVEL else f"{s}__{f}"
                if col not in lst.columns:
                    continue
                coef = F.partial_test(lst, col, f"comp_{g_}_{s}", rng)["coef"]
                mc = D.monthly(lst, col, f"comp_{g_}_{s}"); ok = np.isfinite(mc)
                rec[f"{CN[g_]}_{'买' if s == 'buy' else '卖'}"] = coef
                rec[f"{CN[g_]}_{'买' if s == 'buy' else '卖'}_同号月"] = f"{int((np.sign(mc[ok]) == np.sign(coef)).sum())}/{int(ok.sum())}"
        rows.append(rec)
    t = pd.DataFrame(rows); t.to_csv(OUT / "e7q_directions.csv", index=False)
    print(t[["特征"] + [c for c in t.columns if c != "特征" and not c.endswith("同号月")]].round(2).to_string(index=False))
    print("\n量化通道的同号月数:"); print(t[["特征", "量化通道_买_同号月", "量化通道_卖_同号月"]].to_string(index=False))


if __name__ == "__main__":
    main()

"""107 个假设特征的三步过滤 (SPEC §4.8, E4)。规则预先写在规约里, 一视同仁。

第一步  单特征样本外筛选: 滚动 (过去 3 个月学、预判下 1 个月),「状态 + 这一个特征」对比「只用状态」;
        四个主要目标里至少两个的 AUC 增量均值 > 0 且 t > 2 → 通过。
第二步  去冗余: 通过者按四个目标平均增量从大到小排, 与已保留特征的秩相关绝对值 ≥ 0.8 的剔除。
第三步  合并验证:「状态 + 全部保留特征」对比 E3 的最好模型 (E2 特征 + 九个维度 + 状态)。

输入: logs/runs/lhb_l2_trial/{bags.parquet, e2_base.parquet, e2_f9f10.parquet, dims_<日>.parquet, dims2_<日>.parquet}
从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/screen.py
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/{e4_single_monthly.csv, e4_single.csv, e4_kept.csv, e4_merged.csv}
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
import features as F  # noqa: E402
import rolling as R  # noqa: E402

warnings.filterwarnings("ignore")
OUT = F.OUT
TARGETS = D.TARGETS
TG = [f"{g}_{s}" for g, s in TARGETS]
REDUNDANT = 0.8

FAMILIES2 = {
    "G1 成交记录类型": ["g1_bb", "g1_bs", "g1_sb", "g1_ss", "g1_ll", "g1_ls", "g1_sl"],
    "G2 孤立成交": ["g2_iso_share", "g2_iso_imb", "g2_noniso_imb"],
    "G3 成交不平衡": ["g3_imb_all", "g3_imb_open30", "g3_imb_close27", "g3_imb_big"],
    "G4 委托流不平衡": ["g4_order_imb", "g4_cancel_imb", "g4_net_imb", "g4_imb_vol"],
    "G5 价格路径": ["g5_rv", "g5_rsj", "g5_max1m", "g5_pv_corr"],
    "G6 流动性与冲击": ["g6_amihud", "g6_lambda", "g6_resil"],
    "G7 存活时长分布": ["g7_c_lt100", "g7_c_100_1s", "g7_c_1_10s", "g7_c_gt10m", "g7_wait_med"],
    "G8 尺寸分布": ["g8_big1m", "g8_small1w", "g8_gini", "g8_p99_p50"],
    "G9 委托价位": ["g9_dev_med", "g9_dev_iqr", "g9_improve", "g9_deep", "g9_limit"],
    "G10 成交结局": ["g10_partial_cancel", "g10_nfill", "g10_full_fill", "g10_sweep"],
    "G11 大单后的跟随": ["g11_follow"],
    "G12 涨跌停价上的撤单": ["g12_limit_cancel", "g12_limit_fast"],
    "G13 日内路径": ["g13_time_com", "g13_top5m", "g13_am_share"],
    "G14 对手结构": ["g14_hit_age", "g14_hit_fresh", "g14_hit_size"],
    "G16 整数秒节拍族": ["g16_b1", "g16_b2", "g16_b5", "g16_b10", "g16_b30", "g16_b60", "g16_int_all"],
    "G17 亚秒节拍族": ["g17_le20ms", "g17_b100", "g17_b250", "g17_b500"],
}
BAG2 = {f for k in ("G1 成交记录类型", "G2 孤立成交", "G3 成交不平衡", "G4 委托流不平衡", "G5 价格路径", "G6 流动性与冲击") for f in FAMILIES2[k]}
FAMILIES = {"E1 订单画像": list(F.FEATS), **D.DIMS, **FAMILIES2}
BAG_LEVEL = D.BAG_LEVEL | BAG2
FAMILY_OF = {f: k for k, v in FAMILIES.items() for f in v}


def cols_of(f: str) -> list[str]:
    return [f"bag__{f}"] if f in BAG_LEVEL else [f"buy__{f}", f"sell__{f}"]


def load_dims2() -> pd.DataFrame:
    d = pd.concat([pd.read_parquet(p) for p in sorted(OUT.glob("dims2_*.parquet"))], ignore_index=True)
    feats = [c for v in FAMILIES2.values() for c in v]
    w = d.pivot(index=["date", "thscode"], columns="side", values=[c for c in feats if c not in BAG2])
    w.columns = [f"{s}__{c}" for c, s in w.columns]
    bag = d.groupby(["date", "thscode"])[sorted(BAG2)].first()
    bag.columns = [f"bag__{c}" for c in bag.columns]
    return w.join(bag).reset_index()


def tstat(x: pd.Series) -> float:
    sd = x.std(ddof=1)
    return float(x.mean() / (sd / np.sqrt(len(x)))) if sd > 0 else np.nan


def fit_auc(tr: pd.DataFrame, te: pd.DataFrame, cols: list[str]) -> dict:
    med = tr[cols].median().fillna(0.0)
    qt = QuantileTransformer(n_quantiles=min(200, len(tr)), output_distribution="uniform", random_state=0)
    Xtr = qt.fit_transform(tr[cols].fillna(med).to_numpy(dtype=float)) - 0.5
    Xte = qt.transform(te[cols].fillna(med).to_numpy(dtype=float)) - 0.5
    out = {}
    for g, s in TARGETS:
        pr = LogisticRegression(C=1.0, max_iter=3000).fit(Xtr, tr[f"has_{g}_{s}"].to_numpy()).predict_proba(Xte)[:, 1]
        out[f"{g}_{s}"] = roc_auc_score(te[f"has_{g}_{s}"].to_numpy(), pr)
    return out


def frames(bags: pd.DataFrame, extra: pd.DataFrame):
    months = sorted(bags["month"].unique())
    test_months = [m for m in months if all(R.month_add(m, -k) in months for k in range(1, R.TRAIN_MONTHS + 1))]
    for tm in test_months:
        tr_m = [R.month_add(tm, -k) for k in range(1, R.TRAIN_MONTHS + 1)]
        d = bags[bags["is_listed"] & bags["month"].isin(tr_m + [tm])].merge(R.wide_features(tm), on=["date", "thscode"], how="left").merge(extra, on=["date", "thscode"], how="left")
        d = R.labels(d)
        yield tm, d[d["month"].isin(tr_m)], d[d["month"] == tm]


def step1(bags: pd.DataFrame, extra: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for tm, tr, te in frames(bags, extra):
        base = fit_auc(tr, te, list(R.STATE))
        for f in FAMILY_OF:
            a = fit_auc(tr, te, list(R.STATE) + cols_of(f))
            rows += [{"检验月": tm, "特征": f, "目标": t, "AUC": a[t], "增量": a[t] - base[t]} for t in TG]
        print(f"单特征筛选 {tm} 完成", flush=True)
    m = pd.DataFrame(rows)
    m.to_csv(OUT / "e4_single_monthly.csv", index=False)
    out = []
    for f, g in m.groupby("特征", sort=False):
        rec = {"家族": FAMILY_OF[f], "特征": f}
        n_ok = 0
        for t in TG:
            x = g.loc[g["目标"] == t, "增量"]
            rec[f"{t}_增量"], rec[f"{t}_t"] = x.mean(), tstat(x)
            n_ok += int(x.mean() > 0 and tstat(x) > 2)
        rec["平均增量"] = float(np.mean([rec[f"{t}_增量"] for t in TG]))
        rec["显著目标数"], rec["通过"] = n_ok, n_ok >= 2
        out.append(rec)
    s = pd.DataFrame(out)
    s.to_csv(OUT / "e4_single.csv", index=False)
    return s


def step2(single: pd.DataFrame, lst: pd.DataFrame) -> pd.DataFrame:
    """去冗余用的秩相关在全年上榜票-日上算 (只用特征之间的关系, 不碰标签)。E1 的 F9/F10 取全年基准的版本。"""
    passed = single[single["通过"]].sort_values("平均增量", ascending=False)
    allc = [c for f in passed["特征"] for c in cols_of(f)]
    rk = lst[allc].rank()
    corr = rk.corr().abs()
    kept, rows = [], []
    for _, r in passed.iterrows():
        f = r["特征"]
        worst, who = 0.0, ""
        for k in kept:
            c = float(corr.loc[cols_of(f), cols_of(k)].to_numpy().max())
            if c > worst:
                worst, who = c, k
        keep = worst < REDUNDANT
        if keep:
            kept.append(f)
        rows.append({"家族": r["家族"], "特征": f, "平均增量": r["平均增量"], "显著目标数": r["显著目标数"], "与已保留者最高秩相关": worst, "最像": who, "保留": keep})
    k = pd.DataFrame(rows)
    k.to_csv(OUT / "e4_kept.csv", index=False)
    return k


def step3(bags: pd.DataFrame, extra: pd.DataFrame, kept: list[str], single: pd.DataFrame) -> pd.DataFrame:
    e2_cols = [f"{s}__{f}" for s in ("buy", "sell") for f in F.FEATS]
    e3_best = e2_cols + list(R.STATE) + [c for dim in D.DIMS for c in D.cols_of(dim)]
    all109 = list(R.STATE) + [c for f in FAMILY_OF for c in cols_of(f)]
    passed = list(single.loc[single["通过"], "特征"])
    specs = {
        "只用状态": list(R.STATE),
        "E2 模型 (10 个订单特征)": e2_cols + list(R.STATE),
        "E3 最好模型 (E2 + 九个维度)": e3_best,
        f"E4 保留的 {len(kept)} 个特征": list(R.STATE) + [c for f in kept for c in cols_of(f)],
        f"E4 通过第一步的 {len(passed)} 个 (不去冗余)": list(R.STATE) + [c for f in passed for c in cols_of(f)],
        f"全部 {len(FAMILY_OF)} 个 (不筛选)": all109,
    }
    rows = []
    for tm, tr, te in frames(bags, extra):
        for name, cols in specs.items():
            a = fit_auc(tr, te, cols)
            rows += [{"检验月": tm, "模型": name, "目标": t, "AUC": a[t]} for t in TG]
        print(f"合并验证 {tm} 完成", flush=True)
    m = pd.DataFrame(rows)
    m.to_csv(OUT / "e4_merged.csv", index=False)
    return m


def nonlinear(bags: pd.DataFrame, extra: pd.DataFrame, kept: list[str]) -> None:
    """事后补充 (不在预设规则内): 把线性映射换成梯度提升树, 看 0.82 附近的上限是特征不够还是模型形式太简单。"""
    from sklearn.ensemble import HistGradientBoostingClassifier

    e2_cols = [f"{s}__{f}" for s in ("buy", "sell") for f in F.FEATS]
    specs = {
        "E3 最好模型的特征": e2_cols + list(R.STATE) + [c for dim in D.DIMS for c in D.cols_of(dim)],
        f"E4 保留的 {len(kept)} 个": list(R.STATE) + [c for f in kept for c in cols_of(f)],
        f"全部 {len(FAMILY_OF)} 个": list(R.STATE) + [c for f in FAMILY_OF for c in cols_of(f)],
    }
    rows = []
    for tm, tr, te in frames(bags, extra):
        for name, cols in specs.items():
            for g, s in TARGETS:
                m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_depth=3, l2_regularization=1.0, random_state=0)
                pr = m.fit(tr[cols].to_numpy(dtype=float), tr[f"has_{g}_{s}"].to_numpy()).predict_proba(te[cols].to_numpy(dtype=float))[:, 1]
                rows.append({"检验月": tm, "模型": name, "目标": f"{g}_{s}", "AUC": roc_auc_score(te[f"has_{g}_{s}"].to_numpy(), pr)})
        print(f"梯度提升树 {tm} 完成", flush=True)
    m = pd.DataFrame(rows)
    m.to_csv(OUT / "e4_nonlinear.csv", index=False)
    piv = m.pivot_table(index="模型", columns="目标", values="AUC", sort=False)[TG]
    piv["平均"] = piv.mean(axis=1)
    print("\n==== 事后补充: 换成梯度提升树的样本外 AUC (9 个检验月平均) ====")
    print(piv.round(4).to_string())


def directions(bags: pd.DataFrame, extra: pd.DataFrame) -> None:
    """保留特征的方向 (后视镜口径, 只作解读用): 全年上榜票-日上, 控制状态与月份后对机构专用 / 拉萨系占前五构成的秩相关。"""
    kept = pd.read_csv(OUT / "e4_kept.csv")
    kept = kept[kept["保留"]]
    lst = R.labels(bags[bags["is_listed"]].merge(R.wide_features(R.FULL), on=["date", "thscode"], how="left").merge(extra, on=["date", "thscode"], how="left"))
    F.N_PERM = 200
    rng = np.random.default_rng(F.SEED)
    rows = []
    for _, r in kept.iterrows():
        f = r["特征"]
        rec = {"家族": r["家族"], "特征": f, "平均增量": r["平均增量"]}
        for g in ("inst", "lasa"):
            for side in ("buy", "sell"):
                col = f"bag__{f}" if f in BAG_LEVEL else f"{side}__{f}"
                a = F.partial_test(lst, col, f"comp_{g}_{side}", rng)
                mc = D.monthly(lst, col, f"comp_{g}_{side}"); ok = np.isfinite(mc)
                rec[f"{g}_{side}"] = a["coef"]
                rec[f"{g}_{side}_同号月"] = f"{int((np.sign(mc[ok]) == np.sign(a['coef'])).sum())}/{int(ok.sum())}"
        rows.append(rec)
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "e4_directions.csv", index=False)
    pd.set_option("display.width", 280); pd.set_option("display.max_rows", 200)
    print(t.round(3).to_string(index=False))


def main() -> None:
    bags = pd.read_parquet(OUT / "bags.parquet")
    extra = D.load_dims().merge(load_dims2(), on=["date", "thscode"], how="outer")
    if "--directions" in sys.argv:
        directions(bags, extra)
        return
    print(f"特征表: {len(extra)} 个票-日, {extra['date'].nunique()} 天; 待筛特征 {len(FAMILY_OF)} 个, 分 {len(FAMILIES)} 个家族", flush=True)
    pd.set_option("display.width", 280); pd.set_option("display.max_rows", 200)

    single = step1(bags, extra)
    print(f"\n==== 第一步 单特征样本外筛选: {int(single['通过'].sum())} / {len(single)} 通过 ====")
    fam = single.groupby("家族", sort=False).agg(特征数=("特征", "size"), 通过数=("通过", "sum"), 最好平均增量=("平均增量", "max"))
    print(fam.round(4).to_string())
    show = single.sort_values("平均增量", ascending=False)[["家族", "特征"] + [f"{t}_增量" for t in TG] + ["平均增量", "显著目标数", "通过"]]
    print("\n按四个目标平均增量排序 (全部):"); print(show.round(4).to_string(index=False))

    lst = bags[bags["is_listed"]].merge(R.wide_features(R.FULL), on=["date", "thscode"], how="left").merge(extra, on=["date", "thscode"], how="left")
    k = step2(single, lst)
    kept = list(k.loc[k["保留"], "特征"])
    print(f"\n==== 第二步 去冗余 (秩相关 ≥ {REDUNDANT} 剔除): 保留 {len(kept)} / {len(k)} ====")
    print(k.round(4).to_string(index=False))

    m = step3(bags, extra, kept, single)
    piv = m.pivot_table(index="模型", columns="目标", values="AUC", sort=False)[TG]
    piv["平均"] = piv.mean(axis=1)
    print("\n==== 第三步 合并验证: 样本外 AUC (9 个检验月平均) ====")
    print(piv.round(4).to_string())
    ref = m[m["模型"] == "E3 最好模型 (E2 + 九个维度)"].set_index(["检验月", "目标"])["AUC"]
    for name in m["模型"].unique():
        if name.startswith("E4") or name.startswith("全部"):
            cur = m[m["模型"] == name].set_index(["检验月", "目标"])["AUC"]
            diff = (cur - ref).unstack("目标")[TG]
            print(f"  {name} 相对 E3 最好模型: " + "  ".join(f"{t} {diff[t].mean():+.4f} (t {tstat(diff[t]):.1f})" for t in TG))
    nonlinear(bags, extra, kept)


if __name__ == "__main__":
    main()

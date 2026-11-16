"""分时段识别的检验 (SPEC §4.11 第二部分, E7)。由 intraday.py test 调用, 也可直接运行。

甲  基准: 「状态 + 全天版 28 个时段特征」对比「只用状态」与「状态 + 58 个」(后者取 quant.py 的结果)。
乙  每个时段单独识别: 7 个滚动一小时时段各自单独建模 (训练与检验都只用该时段的特征)。
丙  加总契合: 模型只用全天特征训练, 再用到 4 个不重叠小时各自的特征上, 按委托金额占比加权平均, 与全天打分比。
丁  集中度: 最大 / 均值 / 最小小时打分的区分力; 日内极差; 涨停时刻锚点。

输入: logs/runs/lhb_l2_trial/{bags.parquet, win_2024<日>.parquet, px_<日>.parquet, e7q_monthly.csv}
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/{e7_scores.parquet, e7_by_window.csv, e7_additive.csv, e7_limit_anchor.csv}
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import QuantileTransformer

sys.path.insert(0, str(Path(__file__).parent))
import features as F  # noqa: E402
import intraday as I  # noqa: E402
import quant as Q  # noqa: E402
import rolling as R  # noqa: E402
import screen as S  # noqa: E402

warnings.filterwarnings("ignore")
OUT = F.OUT
STATE = list(R.STATE)
TG = Q.TG
WCOLS = [f"{s}__{f}" for s in ("buy", "sell") for f in I.FEATS]
HEAD = ["g16_int_all", "g16_b1", "g7_c_100_1s", "F7_fast_cancel_share", "g17_le20ms", "g7_wait_med", "g9_deep", "g8_gini", "g8_big1m", "g10_full_fill"]
WN = I.WINDOWS


def load(ws: tuple[int, ...] = tuple(range(7)) + (I.DAY,)) -> tuple[pd.DataFrame, dict]:
    """ws = 要载入的时段编号 (默认一小时层 + 全天; 逐日文件里还有 30 分钟与 10 分钟两层)。"""
    bags = pd.read_parquet(OUT / "bags.parquet")
    bags = Q.labels(bags[bags["is_listed"] & bags["month"].str.startswith(I.YEAR)].copy())
    keys = bags[["date", "thscode"]]
    w = pd.concat([pd.read_parquet(p, filters=[("w", "in", list(ws))]).merge(keys, on=["date", "thscode"])
                   for p in sorted(OUT.glob(f"win_{I.YEAR}*.parquet"))], ignore_index=True)
    thin = w["n_ord"] < I.MIN_ORDERS
    w.loc[thin, I.FEATS] = np.nan
    few = w["n_can"] < I.MIN_CANCELS
    w.loc[few, sorted(I.CANCEL_BASED)] = np.nan
    wide = {}
    for k, g in w.groupby("w"):
        p = g.pivot(index=["date", "thscode"], columns="side", values=I.FEATS)
        p.columns = [f"{s}__{c}" for c, s in p.columns]
        a = g.groupby(["date", "thscode"]).agg(amt=("w_amt", "sum"), nmax=("n_ord", "max"))   # nmax: 买卖两个方向里较多一方的委托数
        wide[int(k)] = bags[["date", "thscode"]].merge(p.join(a).reset_index(), on=["date", "thscode"], how="left").set_index(["date", "thscode"])
    bags = bags.set_index(["date", "thscode"], drop=False)
    print(f"{I.YEAR} 年上榜票-日 {len(bags)}, {bags['date'].nunique()} 天; 时段特征缺失率 (委托不足 {I.MIN_ORDERS} 笔): "
          + ", ".join(f"{I.label(k)} {wide[k][WCOLS[0]].isna().mean():.3f}" for k in sorted(wide)), flush=True)
    return bags, wide


def fit_qt(x: pd.DataFrame):
    med = x.median().fillna(0.0)
    qt = QuantileTransformer(n_quantiles=min(200, len(x)), output_distribution="uniform", random_state=0).fit(x.fillna(med).to_numpy(dtype=float))
    return lambda z: qt.transform(z.fillna(med).to_numpy(dtype=float)) - 0.5


def run(bags: pd.DataFrame, wide: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    months = sorted(bags["month"].unique())
    test_months = [m for m in months if all(R.month_add(m, -k) in months for k in range(1, R.TRAIN_MONTHS + 1))]
    auc_rows, sc_parts = [], []
    for tm in test_months:
        tr_m = [R.month_add(tm, -k) for k in range(1, R.TRAIN_MONTHS + 1)]
        tr, te = bags[bags["month"].isin(tr_m)], bags[bags["month"] == tm]
        X = lambda idx, k: pd.concat([bags.loc[idx, STATE], wide[k].loc[idx, WCOLS]], axis=1)
        sc = te[["date", "thscode", "symbol", "month", "high", "limit_up"] + [f"has_{t}" for t in TG]].copy()
        # 只用状态
        tf = fit_qt(tr[STATE]); xs_tr, xs_te = tf(tr[STATE]), tf(te[STATE])
        # 全天模型 (甲), 并原样用到各时段特征上 (丙 / 丁)
        tf = fit_qt(X(tr.index, I.DAY)); xd_tr = tf(X(tr.index, I.DAY))
        xd_te = {k: tf(X(te.index, k)) for k in [I.DAY] + list(range(7))}
        # 每个时段自己的模型 (乙)
        own = {}
        for k in range(7):
            t2 = fit_qt(X(tr.index, k)); own[k] = (t2(X(tr.index, k)), t2(X(te.index, k)))
        for t in TG:
            ytr, yte = tr[f"has_{t}"].to_numpy(), te[f"has_{t}"].to_numpy()
            ms = LogisticRegression(C=1.0, max_iter=3000).fit(xs_tr, ytr)
            md = LogisticRegression(C=1.0, max_iter=3000).fit(xd_tr, ytr)
            rec = {"检验月": tm, "目标": t, "只用状态": roc_auc_score(yte, ms.decision_function(xs_te))}
            sc[f"zD_{t}"] = md.decision_function(xd_te[I.DAY])
            rec["全天28个"] = roc_auc_score(yte, sc[f"zD_{t}"])
            for k in range(7):
                sc[f"z{k}_{t}"] = md.decision_function(xd_te[k])
                mo = LogisticRegression(C=1.0, max_iter=3000).fit(own[k][0], ytr)
                sc[f"o{k}_{t}"] = mo.decision_function(own[k][1])
                rec[f"时段{k}"] = roc_auc_score(yte, sc[f"o{k}_{t}"])
            auc_rows.append(rec)
        for k in I.HOURS:
            sc[f"amt{k}"] = wide[k].loc[te.index, "amt"].to_numpy()
        sc_parts.append(sc)
        print(f"{tm} 完成 (训练 {len(tr)}, 检验 {len(te)})", flush=True)
    return pd.DataFrame(auc_rows), pd.concat(sc_parts, ignore_index=True)


def part_ab(a: pd.DataFrame) -> None:
    ref = pd.read_csv(OUT / "e7q_monthly.csv")
    ref = ref[ref["检验月"].isin(a["检验月"].unique())].groupby("目标")["状态+58个"].mean()
    g = a.groupby("目标", sort=False)
    t = pd.DataFrame({"只用状态": g["只用状态"].mean(), "状态+全天28个": g["全天28个"].mean(), "状态+58个": ref.reindex([k for k, _ in g])})
    t["28个保留的提升占比"] = (t["状态+全天28个"] - t["只用状态"]) / (t["状态+58个"] - t["只用状态"])
    print(f"\n==== 甲 基准: 精简的 28 个时段特征 (全天版) 保留了多少 ({I.YEAR} 年 {a['检验月'].nunique()} 个检验月) ====")
    print(t.round(3).to_string())

    print("\n==== 乙 每个时段单独识别 (该时段自己的模型, 样本外 AUC) ====")
    cols = [f"时段{k}" for k in range(7)]
    m = g[["只用状态"] + cols + ["全天28个"]].mean()
    m.columns = ["只用状态"] + [WN[k] for k in range(7)] + ["全天"]
    print(m.round(3).to_string())
    inc = pd.DataFrame({WN[k]: g.apply(lambda x, k=k: S.tstat(x[f"时段{k}"] - x["只用状态"])) for k in range(7)})
    print("\n相对只用状态的增量 t 值 (逐月):"); print(inc.round(1).to_string())
    ok = {WN[k]: int(sum((g.get_group(t_)[f"时段{k}"] - g.get_group(t_)["只用状态"]).mean() > 0 and S.tstat(g.get_group(t_)[f"时段{k}"] - g.get_group(t_)["只用状态"]) > 2 for t_ in TG)) for k in I.HOURS}
    print(f"\n预设判定 (4 个不重叠小时, 每个小时至少 4 个目标显著): {ok} ⇒ {'通过' if all(v >= 4 for v in ok.values()) else '未通过'}")
    keep = m[[WN[k] for k in range(7)]].sub(m["只用状态"], axis=0).div(m["全天"] - m["只用状态"], axis=0)
    print("\n单个时段拿到的提升 ÷ 全天拿到的提升:"); print(keep.round(2).to_string())
    m.to_csv(OUT / "e7_by_window.csv")


def part_dir(bags: pd.DataFrame, wide: dict) -> None:
    F.N_PERM = 0
    rng = np.random.default_rng(F.SEED)
    rows = []
    for f in HEAD:
        for g_ in Q.GROUPS:
            for s in ("buy", "sell"):
                rec = {"特征": f, "目标": f"{Q.CN[g_]}{'买' if s == 'buy' else '卖'}"}
                for k in [I.DAY] + list(range(7)):
                    d = bags.reset_index(drop=True).copy()
                    d["x"] = wide[k][f"{s}__{f}"].to_numpy()
                    rec[WN.get(k, "全天")] = F.partial_test(d, "x", f"comp_{g_}_{s}", rng)["coef"]
                rows.append(rec)
    t = pd.DataFrame(rows)
    wc = [WN[k] for k in range(7)]
    t["同号时段数"] = (np.sign(t[wc].to_numpy()) == np.sign(t["全天"].to_numpy())[:, None]).sum(axis=1)
    strong = t[t["全天"].abs() >= 0.1]
    print("\n==== 乙 (续) 主要特征在各时段的方向 (后视镜口径; 控制状态与月份后对该类席位占前五构成的偏秩相关) ====")
    print(f"全天系数绝对值 ≥ 0.1 的 (特征, 目标) 共 {len(strong)} 对: 7 个时段全部同号的 {int((strong['同号时段数'] == 7).sum())} 对, 至少 6 个同号的 {int((strong['同号时段数'] >= 6).sum())} 对")
    print(strong.round(2).to_string(index=False))


def part_c(sc: pd.DataFrame) -> pd.DataFrame:
    amt = sc[[f"amt{k}" for k in I.HOURS]].fillna(0).to_numpy()
    wgt = amt / amt.sum(axis=1, keepdims=True)
    rows = []
    for t in TG:
        z = sc[[f"z{k}_{t}" for k in I.HOURS]].to_numpy()
        sc[f"zbar_{t}"] = (z * wgt).sum(axis=1); sc[f"zeq_{t}"] = z.mean(axis=1)
        sc[f"zmax_{t}"] = z.max(axis=1); sc[f"zmin_{t}"] = z.min(axis=1)
        y = sc[f"has_{t}"]
        mon = sc.groupby("month").apply(lambda g: spearmanr(g[f"zbar_{t}"], g[f"zD_{t}"]).correlation)
        rec = {"目标": t, "秩相关_加总对全天": spearmanr(sc[f"zbar_{t}"], sc[f"zD_{t}"]).correlation, "逐月秩相关最低": mon.min(),
               "AUC_全天打分": roc_auc_score(y, sc[f"zD_{t}"]), "AUC_加总打分": roc_auc_score(y, sc[f"zbar_{t}"]), "AUC_等权加总": roc_auc_score(y, sc[f"zeq_{t}"]),
               "AUC_最大小时": roc_auc_score(y, sc[f"zmax_{t}"]), "AUC_最小小时": roc_auc_score(y, sc[f"zmin_{t}"]),
               "加总均值−全天均值": float((sc[f"zbar_{t}"] - sc[f"zD_{t}"]).mean())}
        for k in I.HOURS:
            rec[f"AUC_{WN[k]}"] = roc_auc_score(y, sc[f"z{k}_{t}"])
        rec["通过"] = bool(rec["秩相关_加总对全天"] >= 0.8 and rec["AUC_加总打分"] >= rec["AUC_全天打分"] - 0.02)
        rows.append(rec)
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "e7_additive.csv", index=False)
    print("\n==== 丙 加总契合: 全天模型用到 4 个不重叠小时上, 按委托金额加权平均, 与全天打分比 (检验月上榜票-日合并) ====")
    print(t[["目标", "秩相关_加总对全天", "逐月秩相关最低", "AUC_全天打分", "AUC_加总打分", "AUC_等权加总", "加总均值−全天均值", "通过"]].round(3).to_string(index=False))
    print(f"预设判定 (6 个目标里至少 4 个通过): {int(t['通过'].sum())} 个 ⇒ {'通过' if t['通过'].sum() >= 4 else '未通过'}")
    print("\n全天模型用到单个小时上的 AUC:"); print(t[["目标"] + [f"AUC_{WN[k]}" for k in I.HOURS]].round(3).to_string(index=False))
    return t


def part_d(sc: pd.DataFrame, add: pd.DataFrame) -> None:
    print("\n==== 丁 集中度 (描述) ====")
    print("① 一天 4 个小时打分的 最大 / 加权均值 / 最小 去分全天标签的 AUC:")
    print(add[["目标", "AUC_最大小时", "AUC_加总打分", "AUC_最小小时"]].round(3).to_string(index=False))
    rows = []
    for t in TG:
        rng_ = sc[f"zmax_{t}"] - sc[f"zmin_{t}"]
        y = sc[f"has_{t}"] == 1
        rows.append({"目标": t, "有该类席位时的日内极差": rng_[y].mean(), "没有时": rng_[~y].mean(), "极差去分标签的AUC": roc_auc_score(y, rng_)})
    print("\n② 4 个小时打分的日内极差 (对数几率):"); print(pd.DataFrame(rows).round(3).to_string(index=False))

    # ③ 涨停时刻锚点: 首次触及涨停价所在的小时; 小时打分先减去「同月同小时」的均值, 去掉一天里固有的时段差异
    up = sc[sc["high"] >= sc["limit_up"] - 1e-6].copy()
    first = []
    for d, g in up.groupby("date"):
        px = pd.read_parquet(OUT / f"px_{d:%Y%m%d}.parquet", columns=["thscode", "bucket", "last_px"])
        px = px.merge(g[["thscode", "limit_up"]], on="thscode")
        hit = px[px["last_px"] >= px["limit_up"] - 1e-6].groupby("thscode")["bucket"].min()
        first.append(pd.DataFrame({"date": d, "thscode": hit.index, "hit_bucket": hit.to_numpy()}))
    up = up.merge(pd.concat(first, ignore_index=True), on=["date", "thscode"], how="inner")
    up["hit_hour"] = np.minimum(up["hit_bucket"] // 1200, 3).astype(int)
    print(f"\n③ 涨停时刻锚点: 检验月里触及涨停的上榜票-日 {len(up)} 个; 首次触板所在小时的分布: "
          + ", ".join(f"{WN[I.HOURS[h]]} {int((up['hit_hour'] == h).sum())}" for h in range(4)))
    rows = []
    for t in [x for x in TG if x.endswith("buy")]:
        z = up[[f"z{k}_{t}" for k in I.HOURS]].to_numpy().copy()
        for mth in up["month"].unique():
            mm = (sc["month"] == mth).to_numpy()
            base = sc.loc[mm, [f"z{k}_{t}" for k in I.HOURS]].mean().to_numpy()
            z[(up["month"] == mth).to_numpy()] -= base
        hh = up["hit_hour"].to_numpy()
        at = z[np.arange(len(z)), hh]
        other = (z.sum(axis=1) - at) / 3
        diff = at - other
        y = (up[f"has_{t}"] == 1).to_numpy()
        se = lambda x: x.std(ddof=1) / np.sqrt(len(x))
        tval = (diff[y].mean() - diff[~y].mean()) / np.sqrt(se(diff[y]) ** 2 + se(diff[~y]) ** 2)
        rows.append({"目标": t, "有该类席位的天数": int(y.sum()), "没有的天数": int((~y).sum()),
                     "有席位: 触板小时 − 其余小时": diff[y].mean(), "没有席位: 触板小时 − 其余小时": diff[~y].mean(), "两者之差": diff[y].mean() - diff[~y].mean(), "差的t值": tval,
                     "有席位: 触板小时是最高分小时的占比": float((z[y].argmax(axis=1) == hh[y]).mean()), "没有席位: 同上": float((z[~y].argmax(axis=1) == hh[~y]).mean())})
    t = pd.DataFrame(rows); t.to_csv(OUT / "e7_limit_anchor.csv", index=False)
    print(t.round(3).to_string(index=False))


def main() -> None:
    pd.set_option("display.width", 320); pd.set_option("display.max_rows", 200); pd.set_option("display.max_columns", 60)
    bags, wide = load()
    a, sc = run(bags, wide)
    part_ab(a)
    part_dir(bags, wide)
    add = part_c(sc)
    part_d(sc, add)
    sc.to_parquet(OUT / "e7_scores.parquet", index=False)


if __name__ == "__main__":
    main()

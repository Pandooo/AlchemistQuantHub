"""九个扩展维度的检验 (SPEC §4.7, E3)。

E3-a  后视镜口径: 全年上每个特征对四类席位构成的秩相关 (控制当日状态与月份), 逐月同号月数; 核对 18 个预设方向。
E3-b  滚动 (不含未来数据): 基准 = E2 的「10 个订单特征 + 状态」; 逐个维度加进去看样本外 AUC 增量, 另给「状态 + 单个维度」的独立表现。

输入: logs/runs/lhb_l2_trial/{bags.parquet, e2_base.parquet, e2_f9f10.parquet, dims_<日>.parquet}
从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/dims_eval.py
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/{e3a.csv, e3a_prereg.csv, e3b_monthly.csv, e3b_summary.csv}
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
import features as F  # noqa: E402
import rolling as R  # noqa: E402

warnings.filterwarnings("ignore")
OUT = F.OUT
F.N_PERM = 500

DIMS = {
    "D1 三秒整撤单": ["d1_n_share", "d1_amt_share", "d1_lift"],
    "D2 撤单前价格走向": ["d2_toward_3s", "d2_toward_30s", "d2_move_3s", "d2_move_30s"],
    "D3 撤后重挂": ["d3_repost_share", "d3_gap_med", "d3_reprice"],
    "D4 连发链": ["d4_chain_share", "d4_chain_len", "d4_gap_cv", "d4_int_gap", "d4x_chain_share", "d4x_chain_len"],
    "D5 整数偏好": ["d5_q1000", "d5_q10000", "d5_one_lot", "d5_round_amt"],
    "D6 成交后价格走向": ["d6_taker_3s", "d6_taker_30s", "d6_taker_300s", "d6_maker_30s"],
    "D7 价格跳动响应": ["d7_cancel_fast", "d7_order_fast"],
    "D8 买卖同步": ["d8_order_corr", "d8_cancel_corr", "d8_both_share"],
    "D9 时段与集合竞价": ["d9_open_auc", "d9_close_auc", "d9_open_auc_cancel", "d9_open30", "d9_close27"],
}
BAG_LEVEL = set(DIMS["D8 买卖同步"])
# 预先写下的方向 (SPEC §4.7): 代表特征, 机构专用符号, 拉萨系符号
PREREG = {
    "D1 三秒整撤单": ("d1_n_share", +1, -1), "D2 撤单前价格走向": ("d2_toward_3s", +1, -1), "D3 撤后重挂": ("d3_repost_share", +1, -1),
    "D4 连发链": ("d4_chain_share", +1, -1), "D5 整数偏好": ("d5_q1000", -1, +1), "D6 成交后价格走向": ("d6_taker_30s", +1, -1),
    "D7 价格跳动响应": ("d7_cancel_fast", +1, -1), "D8 买卖同步": ("d8_order_corr", +1, -1), "D9 时段与集合竞价": ("d9_open_auc", -1, +1),
}
TARGETS = [("inst", "buy"), ("inst", "sell"), ("lasa", "buy"), ("lasa", "sell")]


def load_dims() -> pd.DataFrame:
    d = pd.concat([pd.read_parquet(f) for f in sorted(OUT.glob("dims_*.parquet"))], ignore_index=True)
    feats = [c for cols in DIMS.values() for c in cols]
    w = d.pivot(index=["date", "thscode"], columns="side", values=[c for c in feats if c not in BAG_LEVEL])
    w.columns = [f"{s}__{c}" for c, s in w.columns]
    bag = d.groupby(["date", "thscode"])[sorted(BAG_LEVEL)].first()
    bag.columns = [f"bag__{c}" for c in bag.columns]
    return w.join(bag).reset_index()


def cols_of(dim: str) -> list[str]:
    out = []
    for c in DIMS[dim]:
        out += [f"bag__{c}"] if c in BAG_LEVEL else [f"buy__{c}", f"sell__{c}"]
    return out


def monthly(lst: pd.DataFrame, col: str, label: str) -> np.ndarray:
    mc = []
    for mm in sorted(lst["month"].unique()):
        d = lst.loc[lst["month"] == mm, [col, label] + F.CONTROLS].dropna()
        if len(d) < 60 or d[col].std() == 0 or d[label].std() == 0:
            mc.append(np.nan); continue
        X = np.column_stack([np.ones(len(d))] + [F.rank01(d[c]) if c != "hit_limit" else d[c].to_numpy(dtype=float) for c in F.CONTROLS])
        X = X[:, [i for i in range(X.shape[1]) if X[:, i].std() > 0 or i == 0]]
        Qm, _ = np.linalg.qr(X)
        r = lambda z: z - Qm @ (Qm.T @ z)
        mc.append(float(np.corrcoef(r(F.rank01(d[col])), r(F.rank01(d[label])))[0, 1]))
    return np.array(mc)


def e3a(lst: pd.DataFrame) -> None:
    rng = np.random.default_rng(F.SEED)
    rows = []
    for dim, feats in DIMS.items():
        for f in feats:
            for side in ("buy", "sell"):
                col = f"bag__{f}" if f in BAG_LEVEL else f"{side}__{f}"
                for g in F.GROUPS:
                    label = f"comp_{g}_{side}"
                    a = F.partial_test(lst, col, label, rng)
                    mc = monthly(lst, col, label); ok = np.isfinite(mc)
                    rows.append({"维度": dim, "特征": f, "榜": side, "席位": g, "n": a["n"], "系数": a["coef"], "p": a["p"],
                                 "同号月数": int((np.sign(mc[ok]) == np.sign(a["coef"])).sum()), "月数": int(ok.sum())})
    t = pd.DataFrame(rows); t.to_csv(OUT / "e3a.csv", index=False)
    pd.set_option("display.width", 260)
    print(f"\n==== E3-a 后视镜口径: 全年上榜票-日 {len(lst)}; 每格 = 控制状态与月份后的秩相关 (买入榜 / 卖出榜) ====")
    piv = t.pivot_table(index=["维度", "特征"], columns=["席位", "榜"], values="系数", sort=False)[[(g, s) for g in ("inst", "lasa", "other", "connect") for s in ("buy", "sell")]]
    print(piv.round(3).to_string())
    stable = t[(t["p"] < 0.05) & (t["同号月数"] >= 0.8 * t["月数"])]
    print(f"\n{len(t)} 个 (特征 × 榜 × 席位) 组合里 p<0.05 的 {int((t['p'] < 0.05).sum())} 个, 其中八成以上月份同号的 {len(stable)} 个")
    pr = []
    for dim, (f, s_inst, s_lasa) in PREREG.items():
        for g, sign in (("inst", s_inst), ("lasa", s_lasa)):
            sub = t[(t["特征"] == f) & (t["席位"] == g)].set_index("榜")
            okb = [bool(np.sign(sub.loc[s, "系数"]) == sign and sub.loc[s, "p"] < 0.05) for s in ("buy", "sell")]
            pr.append({"维度": dim, "代表特征": f, "席位": g, "预期": "+" if sign > 0 else "−",
                       "买入榜系数": sub.loc["buy", "系数"], "买入榜同号月": f"{sub.loc['buy', '同号月数']}/{sub.loc['buy', '月数']}",
                       "卖出榜系数": sub.loc["sell", "系数"], "卖出榜同号月": f"{sub.loc['sell', '同号月数']}/{sub.loc['sell', '月数']}",
                       "两侧都成立": all(okb), "两侧都显著反向": bool(all(np.sign(sub.loc[s, "系数"]) == -sign and sub.loc[s, "p"] < 0.05 for s in ("buy", "sell")))})
    p = pd.DataFrame(pr); p.to_csv(OUT / "e3a_prereg.csv", index=False)
    print("\n预设方向核对 (18 个):"); print(p.round(3).to_string(index=False))
    print(f"两侧都成立 {int(p['两侧都成立'].sum())} / 18; 两侧都显著反向 {int(p['两侧都显著反向'].sum())} / 18")


def e3b(bags: pd.DataFrame, dims: pd.DataFrame) -> None:
    months = sorted(bags["month"].unique())
    test_months = [m for m in months if all(R.month_add(m, -k) in months for k in range(1, R.TRAIN_MONTHS + 1))]
    e2_cols = [f"{s}__{f}" for s in ("buy", "sell") for f in F.FEATS]
    specs = {"基准(E2 特征+状态)": e2_cols + R.STATE}
    for dim in DIMS:
        specs[f"基准+{dim}"] = e2_cols + R.STATE + cols_of(dim)
        specs[f"状态+{dim}"] = R.STATE + cols_of(dim)
    specs["基准+九个维度"] = e2_cols + R.STATE + [c for dim in DIMS for c in cols_of(dim)]
    specs["只用状态"] = list(R.STATE)
    rows = []
    for tm in test_months:
        tr_m = [R.month_add(tm, -k) for k in range(1, R.TRAIN_MONTHS + 1)]
        d = bags[bags["is_listed"] & bags["month"].isin(tr_m + [tm])].merge(R.wide_features(tm), on=["date", "thscode"], how="left").merge(dims, on=["date", "thscode"], how="left")
        d = R.labels(d)
        tr, te = d[d["month"].isin(tr_m)], d[d["month"] == tm]
        for name, cols in specs.items():
            med = tr[cols].median()
            qt = QuantileTransformer(n_quantiles=min(200, len(tr)), output_distribution="uniform", random_state=0)
            Xtr = qt.fit_transform(tr[cols].fillna(med).to_numpy(dtype=float)) - 0.5
            Xte = qt.transform(te[cols].fillna(med).to_numpy(dtype=float)) - 0.5
            for g, s in TARGETS:
                ytr, yte = tr[f"has_{g}_{s}"].to_numpy(), te[f"has_{g}_{s}"].to_numpy()
                pr = LogisticRegression(C=1.0, max_iter=3000).fit(Xtr, ytr).predict_proba(Xte)[:, 1]
                rows.append({"检验月": tm, "模型": name, "目标": f"{g}_{s}", "AUC": roc_auc_score(yte, pr)})
        print(f"滚动 {tm} 完成", flush=True)
    m = pd.DataFrame(rows); m.to_csv(OUT / "e3b_monthly.csv", index=False)
    piv = m.pivot_table(index=["模型", "检验月"], columns="目标", values="AUC")
    base = piv.loc["基准(E2 特征+状态)"]; state = piv.loc["只用状态"]
    def tstat(x):
        return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if x.std(ddof=1) > 0 else np.nan
    tg = [f"{g}_{s}" for g, s in TARGETS]
    out = []
    for name in specs:
        cur = piv.loc[name]
        ref = state if name.startswith("状态+") or name == "基准(E2 特征+状态)" else base
        rec = {"模型": name, "对照": "只用状态" if ref is state else "基准"}
        n_ok = 0
        for c in tg:
            diff = cur[c] - ref[c]
            rec[f"{c}_AUC"] = cur[c].mean(); rec[f"{c}_增量"] = diff.mean(); rec[f"{c}_t"] = tstat(diff) if name != "只用状态" else np.nan
            n_ok += int(diff.mean() > 0 and tstat(diff) > 2) if name != "只用状态" else 0
        rec["显著目标数"] = n_ok
        out.append(rec)
    s = pd.DataFrame(out); s.to_csv(OUT / "e3b_summary.csv", index=False)
    pd.set_option("display.width", 280)
    print(f"\n==== E3-b 滚动: 检验月 {test_months[0]} ~ {test_months[-1]}; 四个目标的样本外 AUC (9 个月平均) ====")
    show = s[["模型", "对照"] + [f"{c}_AUC" for c in tg]].copy()
    print(show.round(3).to_string(index=False))
    print("\n叠加在基准模型上的增量 (均值, 括号内 t):")
    for _, r in s[s["模型"].str.startswith("基准+")].iterrows():
        print(f"  {r['模型']:<22s} " + "  ".join(f"{c} {r[f'{c}_增量']:+.3f} ({r[f'{c}_t']:.1f})" for c in tg) + f"   → 显著目标 {r['显著目标数']} / 4 {'【有增量】' if r['显著目标数'] >= 2 else ''}")
    print("\n单独表现 (状态 + 单个维度, 相对只用状态的增量):")
    for _, r in s[s["模型"].str.startswith("状态+")].iterrows():
        print(f"  {r['模型']:<22s} " + "  ".join(f"{c} {r[f'{c}_增量']:+.3f} ({r[f'{c}_t']:.1f})" for c in tg))


def main() -> None:
    bags = pd.read_parquet(OUT / "bags.parquet")
    dims = load_dims()
    print(f"维度特征: {len(dims)} 个票-日, {dims['date'].nunique()} 天, {dims.shape[1] - 2} 列", flush=True)
    lst = R.labels(bags[bags["is_listed"]].merge(dims, on=["date", "thscode"], how="left"))
    e3a(lst)
    e3b(bags, dims)


if __name__ == "__main__":
    main()

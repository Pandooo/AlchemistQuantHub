"""全年扩展 + 滚动验证 (SPEC §4.6, E2)。

E2-a  全年重复 E1 的 9 个预设方向 (基准全样本拟合, 性质仍是后视镜), 逐月给系数。
E2-b  滚动验证: 检验月 M 只用 M 之前 3 个自然月 —— 条件分位数基准、特征缩放、「订单特征 + 状态 → 席位构成」的映射都只在训练窗上学,
      再对 M 月每个上榜票-日做预判; 与「只用当日状态」的对照模型比样本外表现。

输入: logs/runs/lhb_l2_trial/{bags.parquet, orders_<日>.parquet, px_<日>.parquet}
从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/rolling.py            # 两遍扫描 + 检验
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/rolling.py --tests    # 只重跑检验 (特征已缓存)
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/e2_{qreg.json, base.parquet, f9f10.parquet, e2a.csv, e2b_monthly.csv, e2b_summary.csv}
"""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import QuantileTransformer

sys.path.insert(0, str(Path(__file__).parent))
import features as F  # noqa: E402

warnings.filterwarnings("ignore")

OUT = F.OUT
TRAIN_MONTHS = 3
CELLS_PER_BAG = 100          # 每个 (票-日, 方向) 抽多少个 3 秒格进基准拟合池
STATE = ["ret", "amplitude", "turnover_rate", "ln_float_cap", "hit_limit", "up_day"]
BASE = F.FEATS[:8]
FULL = "FULL"


def base_features(o: pd.DataFrame, panel: dict) -> dict:
    """F1–F8: 只用当日数据, 与条件分位数基准无关。"""
    out = {}
    amt = o["amt"].to_numpy(dtype=float)
    if len(amt) >= 30 and amt.sum() > 0:
        la = np.log(amt)
        out["F1_size_median"] = float(np.median(la))
        out["F2_size_dispersion"] = float(np.quantile(la, 0.9) - np.quantile(la, 0.1))
        k = max(1, int(np.ceil(0.01 * len(amt))))
        out["F3_top1pct_share"] = float(np.sort(amt)[-k:].sum() / amt.sum())
        known = o["known_amt"].to_numpy(dtype=float).sum()
        out["F4_taker_share"] = float(o["taker_amt"].to_numpy(dtype=float).sum() / known) if known > 0 else np.nan
        life = o["life_ms"].to_numpy(dtype=float)
        ok = np.isfinite(life) & (life >= 0)
        out["F5_life_median"] = F.wmedian(np.log(life[ok] + 10.0), amt[ok])
        ca = o["cancel_amt"].to_numpy(dtype=float)
        out["F6_cancel_share"] = float(ca.sum() / amt.sum())
        out["F7_fast_cancel_share"] = float(ca[o["fast_cancel"].to_numpy()].sum() / ca.sum()) if ca.sum() > 0 else np.nan
    a = panel["amt"]
    out["F8_time_hhi"] = float(((a / a.sum()) ** 2).sum())
    return out


def f9f10(panel: dict, beta: np.ndarray) -> tuple[float, float]:
    """给定一套基准系数, 算意外放量占比与方向性。"""
    flag = (panel["v"] - (beta[0] + panel["X"] @ beta[1:]) > 0) & panel["ok"]
    a = panel["amt"]; p = panel["px"]
    f9 = float(a[flag].sum() / a.sum())
    idx = np.where(flag)[0]
    if len(idx) == 0 or a[idx].sum() <= 0:
        return f9, np.nan
    am = idx < F.SESS[0][1]
    lo = np.clip(idx - F.LAG, 0, F.NB - 1); hi = np.clip(idx + F.LAG, 0, F.NB - 1)
    lo = np.where(am, lo, np.maximum(lo, F.SESS[1][0])); hi = np.where(am, np.minimum(hi, F.SESS[0][1] - 1), hi)
    return f9, float(np.average(p[hi] / p[lo] - 1, weights=a[idx]))


def fit_q(X: np.ndarray, y: np.ndarray, rng) -> np.ndarray:
    idx = rng.choice(len(y), size=min(F.N_FIT, len(y)), replace=False)
    return np.asarray(sm.QuantReg(y[idx], sm.add_constant(X[idx], has_constant="add")).fit(q=F.Q, max_iter=3000).params)


def month_add(m: str, k: int) -> str:
    return str((pd.Period(m, freq="M") + k))


def scan(bags: pd.DataFrame, days: list) -> None:
    # 随机数逐日独立、逐训练窗独立 (SPEC §4.9): 以后往前或往后追加日期, 不改变已有日期抽到的格子与已有训练窗的拟合
    def fit_rng(tag: str, side: int):
        return np.random.default_rng([F.SEED, 0 if tag == FULL else int(tag.replace("-", "")), side + 1])
    months = sorted(bags["month"].unique())
    test_months = [m for m in months if all(month_add(m, -k) in months for k in range(1, TRAIN_MONTHS + 1))]
    # ---- 第一遍: 按月攒基准拟合池 ----
    pool = {(m, s): ([], []) for m in months for s in (1, -1)}
    for i, day in enumerate(days):
        day = pd.Timestamp(day); m = day.strftime("%Y-%m")
        rng = np.random.default_rng([F.SEED, int(day.strftime("%Y%m%d"))])
        _, panels = F.day_panel(day, bags[bags["date"] == day])
        for (code, side), pn in panels.items():
            ok = np.where(pn["ok"])[0]
            take = rng.choice(ok, size=CELLS_PER_BAG, replace=False)
            pool[(m, side)][0].append(pn["X"][take].astype(np.float32)); pool[(m, side)][1].append(pn["v"][take].astype(np.float32))
        if (i + 1) % 20 == 0:
            print(f"第一遍 {i + 1}/{len(days)}", flush=True)
    pool = {k: (np.vstack(x).astype(float), np.concatenate(y).astype(float)) for k, (x, y) in pool.items() if x}
    coef = {}
    for s in (1, -1):
        X = np.vstack([pool[(m, s)][0] for m in months if (m, s) in pool]); y = np.concatenate([pool[(m, s)][1] for m in months if (m, s) in pool])
        coef[(FULL, s)] = fit_q(X, y, fit_rng(FULL, s))
        for tm in test_months:
            tr = [month_add(tm, -k) for k in range(1, TRAIN_MONTHS + 1)]
            X = np.vstack([pool[(m, s)][0] for m in tr]); y = np.concatenate([pool[(m, s)][1] for m in tr])
            coef[(tm, s)] = fit_q(X, y, fit_rng(tm, s))
    (OUT / "e2_qreg.json").write_text(json.dumps({f"{k[0]}|{F.SIDES[k[1]]}": v.tolist() for k, v in coef.items()}, ensure_ascii=False, indent=1))
    names = ["const"] + F.X_NAMES
    for s in (1, -1):
        tab = pd.DataFrame({k[0]: v for k, v in coef.items() if k[1] == s}, index=names).T
        print(f"\n条件分位数基准系数 ({F.SIDES[s]}): 全样本与各检验月的训练窗"); print(tab.round(3).to_string(), flush=True)

    # ---- 第二遍: 基础特征 (一次) + 各套基准下的 F9 / F10 ----
    base_rows, f_rows = [], []
    for i, day in enumerate(days):
        day = pd.Timestamp(day); m = day.strftime("%Y-%m")
        orders, panels = F.day_panel(day, bags[bags["date"] == day])
        og = {k: g for k, g in orders.groupby(["thscode", "side"], sort=False)}
        # 这一天要用到的基准: 全样本; 自己作检验月; 自己落在别的检验月的训练窗里
        sets = [FULL] + [tm for tm in test_months if tm == m or m in [month_add(tm, -k) for k in range(1, TRAIN_MONTHS + 1)]]
        for (code, side), pn in panels.items():
            base_rows.append({"date": day, "thscode": code, "side": F.SIDES[side], **base_features(og[(code, side)], pn)})
            for st in sets:
                f9, f10 = f9f10(pn, coef[(st, side)])
                f_rows.append({"date": day, "thscode": code, "side": F.SIDES[side], "baseline": st, "F9_surprise_share": f9, "F10_surprise_direction": f10})
        if (i + 1) % 20 == 0:
            print(f"第二遍 {i + 1}/{len(days)}", flush=True)
    pd.DataFrame(base_rows).to_parquet(OUT / "e2_base.parquet", index=False)
    pd.DataFrame(f_rows).to_parquet(OUT / "e2_f9f10.parquet", index=False)


def wide_features(baseline: str) -> pd.DataFrame:
    base = pd.read_parquet(OUT / "e2_base.parquet")
    f = pd.read_parquet(OUT / "e2_f9f10.parquet")
    f = f[f["baseline"] == baseline].drop(columns="baseline")
    d = base.merge(f, on=["date", "thscode", "side"], how="left")
    w = d.pivot(index=["date", "thscode"], columns="side")
    w.columns = [f"{s}__{c}" for c, s in w.columns]
    return w.reset_index()


def labels(lst: pd.DataFrame) -> pd.DataFrame:
    lst = lst.copy()
    for s in ("buy", "sell"):
        lst[f"top5_{s}"] = lst[[f"share_{g}_{s}" for g in F.GROUPS]].sum(axis=1)
        for g in F.GROUPS:
            lst[f"comp_{g}_{s}"] = lst[f"share_{g}_{s}"] / lst[f"top5_{s}"].where(lst[f"top5_{s}"] > 0)
            lst[f"has_{g}_{s}"] = (lst[f"share_{g}_{s}"] > 0).astype(int)
    return lst


def e2a(bags: pd.DataFrame) -> None:
    """全年重复 E1 的 9 个预设方向 (全样本基准), 逐月系数。"""
    rng = np.random.default_rng(F.SEED)
    lst = labels(bags[bags["is_listed"]].merge(wide_features(FULL), on=["date", "thscode"], how="left"))
    months = sorted(lst["month"].unique())
    print(f"\n==== E2-a 全年重复 E1 (后视镜口径): 上榜票-日 {len(lst)}, {len(months)} 个月 ====")
    rows = []
    for hyp, label, side, f, sign in F.HYPOTHESES:
        col = f"{side}__{f}"
        a = F.partial_test(lst, col, label, rng)
        b = F.partial_test(lst, col, label.replace("share_", "comp_"), rng)
        mc = []
        for mm in months:
            sub = lst[lst["month"] == mm]
            d = sub[[col, label] + F.CONTROLS].dropna()
            if len(d) < 60:
                mc.append(np.nan); continue
            X = np.column_stack([np.ones(len(d))] + [F.rank01(d[c]) if c != "hit_limit" else d[c].to_numpy(dtype=float) for c in F.CONTROLS])
            X = X[:, [i for i in range(X.shape[1]) if X[:, i].std() > 0 or i == 0]]
            Qm, _ = np.linalg.qr(X)
            r = lambda z: z - Qm @ (Qm.T @ z)
            mc.append(float(np.corrcoef(r(F.rank01(d[col])), r(F.rank01(d[label])))[0, 1]))
        mc = np.array(mc); ok = np.isfinite(mc)
        rows.append({"假设": hyp, "标签": label.replace("share_", ""), "特征": f"{side}:{f}", "预期": "+" if sign > 0 else "−", "n": a["n"],
                     "系数": a["coef"], "p": a["p"], "构成标签系数": b["coef"], "构成p": b["p"],
                     "同号月数": int((np.sign(mc[ok]) == sign).sum()), "月数": int(ok.sum()),
                     "逐月系数": " ".join(f"{x:+.2f}" if np.isfinite(x) else "  na" for x in mc),
                     "成立": bool(np.sign(a["coef"]) == sign and a["p"] < 0.05)})
    t = pd.DataFrame(rows); t.to_csv(OUT / "e2a.csv", index=False)
    pd.set_option("display.width", 260)
    print(t.round(4).to_string(index=False))
    print(f"成立 {int(t['成立'].sum())} / 9; 其中逐月同号超过八成的 {int((t['成立'] & (t['同号月数'] >= 0.8 * t['月数'])).sum())} 个")


def e2b(bags: pd.DataFrame) -> None:
    """滚动验证: 过去 3 个月学, 预判下 1 个月。"""
    months = sorted(bags["month"].unique())
    test_months = [m for m in months if all(month_add(m, -k) in months for k in range(1, TRAIN_MONTHS + 1))]
    feat_cols = [f"{s}__{f}" for s in ("buy", "sell") for f in F.FEATS]
    if not test_months:
        print("\nE2-b: 没有任何月份具备完整的前 3 个月训练窗, 跳过"); return
    rows = []
    for tm in test_months:
        tr_m = [month_add(tm, -k) for k in range(1, TRAIN_MONTHS + 1)]
        d = labels(bags[bags["is_listed"] & bags["month"].isin(tr_m + [tm])].merge(wide_features(tm), on=["date", "thscode"], how="left"))
        tr, te = d[d["month"].isin(tr_m)], d[d["month"] == tm]
        med = tr[feat_cols + STATE].median()
        def prep(cols):
            qt = QuantileTransformer(n_quantiles=min(200, len(tr)), output_distribution="uniform", random_state=0)
            a = qt.fit_transform(tr[cols].fillna(med[cols]).to_numpy(dtype=float)) - 0.5
            b = qt.transform(te[cols].fillna(med[cols]).to_numpy(dtype=float)) - 0.5
            return a, b
        Xf_tr, Xf_te = prep(feat_cols + STATE)
        Xs_tr, Xs_te = prep(STATE)
        for s in ("buy", "sell"):
            for g in F.GROUPS:
                rec = {"检验月": tm, "席位": g, "榜": s, "训练n": len(tr), "检验n": len(te)}
                yb_tr, yb_te = tr[f"has_{g}_{s}"].to_numpy(), te[f"has_{g}_{s}"].to_numpy()
                rec["检验月进榜率"] = float(yb_te.mean())
                if 0 < yb_tr.mean() < 1 and 0 < yb_te.mean() < 1:
                    pf = LogisticRegression(C=1.0, max_iter=2000).fit(Xf_tr, yb_tr).predict_proba(Xf_te)[:, 1]
                    ps = LogisticRegression(C=1.0, max_iter=2000).fit(Xs_tr, yb_tr).predict_proba(Xs_te)[:, 1]
                    rec["AUC_订单加状态"] = roc_auc_score(yb_te, pf); rec["AUC_只用状态"] = roc_auc_score(yb_te, ps)
                yc = f"comp_{g}_{s}"
                mtr, mte = tr[yc].notna().to_numpy(), te[yc].notna().to_numpy()
                if mtr.sum() > 100 and mte.sum() > 30 and tr.loc[mtr, yc].std() > 0 and te.loc[mte, yc].std() > 0:
                    ytr = F.rank01(tr.loc[mtr, yc]) - 0.5
                    pf = Ridge(alpha=1.0).fit(Xf_tr[mtr], ytr).predict(Xf_te[mte])
                    ps = Ridge(alpha=1.0).fit(Xs_tr[mtr], ytr).predict(Xs_te[mte])
                    rec["秩相关_订单加状态"] = spearmanr(pf, te.loc[mte, yc]).correlation
                    rec["秩相关_只用状态"] = spearmanr(ps, te.loc[mte, yc]).correlation
                rows.append(rec)
    m = pd.DataFrame(rows)
    m["AUC增量"] = m["AUC_订单加状态"] - m["AUC_只用状态"]
    m["秩相关增量"] = m["秩相关_订单加状态"] - m["秩相关_只用状态"]
    m.to_csv(OUT / "e2b_monthly.csv", index=False)
    def tstat(x):
        x = x.dropna()
        return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 and x.std(ddof=1) > 0 else np.nan
    g = m.groupby(["席位", "榜"])
    summ = pd.DataFrame({
        "检验月数": g["AUC增量"].count(), "进榜率": g["检验月进榜率"].mean(),
        "AUC_只用状态": g["AUC_只用状态"].mean(), "AUC_订单加状态": g["AUC_订单加状态"].mean(),
        "AUC增量": g["AUC增量"].mean(), "AUC增量t": g["AUC增量"].apply(tstat), "AUC增量为正的月数": g["AUC增量"].apply(lambda x: int((x > 0).sum())),
        "秩相关_只用状态": g["秩相关_只用状态"].mean(), "秩相关_订单加状态": g["秩相关_订单加状态"].mean(),
        "秩相关增量": g["秩相关增量"].mean(), "秩相关增量t": g["秩相关增量"].apply(tstat),
    }).reset_index()
    summ.to_csv(OUT / "e2b_summary.csv", index=False)
    pd.set_option("display.width", 260)
    print(f"\n==== E2-b 滚动验证: 检验月 {test_months[0]} ~ {test_months[-1]} ({len(test_months)} 个), 训练窗 = 之前 {TRAIN_MONTHS} 个月 ====")
    print(summ.round(3).to_string(index=False))
    ok = summ[(summ["AUC增量"] > 0) & (summ["AUC增量t"] > 2)]
    print(f"\n预设门槛: 8 个二分类目标中至少 4 个「样本外 AUC 增量均值 > 0 且 t > 2」 → 达到 {len(ok)} 个: {[f'{r.席位}_{r.榜}' for r in ok.itertuples()]}")
    piv = m.pivot_table(index="检验月", columns=["席位", "榜"], values="AUC增量")
    print("\n逐月 AUC 增量 (订单加状态 − 只用状态):"); print(piv.round(3).to_string())
    piv2 = m.pivot_table(index="检验月", columns=["席位", "榜"], values="AUC_订单加状态")
    print("\n逐月 AUC (订单加状态):"); print(piv2.round(3).to_string())


def main() -> None:
    bags = pd.read_parquet(OUT / "bags.parquet")
    days = sorted(d for d in bags["date"].unique() if (OUT / f"orders_{pd.Timestamp(d):%Y%m%d}.parquet").exists())
    bags = bags[bags["date"].isin(days)]
    print(f"交易日 {len(days)}; 票-日 {len(bags)} (上榜 {int(bags['is_listed'].sum())}); 各月交易日: {bags.groupby('month')['date'].nunique().to_dict()}", flush=True)
    if "--tests" not in sys.argv:
        scan(bags, days)
    e2a(bags)
    e2b(bags)


if __name__ == "__main__" and "--robust" not in sys.argv:
    main()


# ---------------------------------------------------------------------------------------------
# E2-c 稳健性复核 (事后, 不改变 §4.6 的预设判定)。从项目根运行:
#     .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/rolling.py --robust
# 疑点: 同一只股票常连续多天上榜且席位构成相近, 「按时间」的样本外不等于「按股票」的样本外 —— 模型可能只是记住了股票。
#   ① 只在「训练窗里没上过榜的股票」上评价   ② 对照模型的状态量加厚 (再加 对数股价 / 对数成交额 / 是否创业板)
# ---------------------------------------------------------------------------------------------
def e2c(bags: pd.DataFrame) -> None:
    bags = bags.copy()
    bags["ln_close"] = np.log(bags["close"]); bags["ln_turnover_amt"] = np.log(bags["turnover_amt"])
    bags["is_gem"] = bags["thscode"].str[:1].eq("3").astype(int)
    rich = STATE + ["ln_close", "ln_turnover_amt", "is_gem"]
    months = sorted(bags["month"].unique())
    test_months = [m for m in months if all(month_add(m, -k) in months for k in range(1, TRAIN_MONTHS + 1))]
    feat_cols = [f"{s}__{f}" for s in ("buy", "sell") for f in F.FEATS]
    rows = []
    for tm in test_months:
        tr_m = [month_add(tm, -k) for k in range(1, TRAIN_MONTHS + 1)]
        d = labels(bags[bags["is_listed"] & bags["month"].isin(tr_m + [tm])].merge(wide_features(tm), on=["date", "thscode"], how="left"))
        tr, te = d[d["month"].isin(tr_m)], d[d["month"] == tm]
        unseen = ~te["thscode"].isin(set(tr["thscode"])).to_numpy()
        med = tr[feat_cols + rich].median()
        def prep(cols):
            qt = QuantileTransformer(n_quantiles=min(200, len(tr)), output_distribution="uniform", random_state=0)
            return (qt.fit_transform(tr[cols].fillna(med[cols]).to_numpy(dtype=float)) - 0.5,
                    qt.transform(te[cols].fillna(med[cols]).to_numpy(dtype=float)) - 0.5)
        Xf = prep(feat_cols + rich); Xs = prep(rich); Xo = prep(feat_cols)
        for s in ("buy", "sell"):
            for g in ("inst", "connect", "lasa"):
                ytr, yte = tr[f"has_{g}_{s}"].to_numpy(), te[f"has_{g}_{s}"].to_numpy()
                pf = LogisticRegression(C=1.0, max_iter=2000).fit(Xf[0], ytr).predict_proba(Xf[1])[:, 1]
                ps = LogisticRegression(C=1.0, max_iter=2000).fit(Xs[0], ytr).predict_proba(Xs[1])[:, 1]
                po = LogisticRegression(C=1.0, max_iter=2000).fit(Xo[0], ytr).predict_proba(Xo[1])[:, 1]
                rec = {"检验月": tm, "席位": g, "榜": s, "检验n": len(te), "新股票n": int(unseen.sum()),
                       "AUC_加厚状态": roc_auc_score(yte, ps), "AUC_订单加状态": roc_auc_score(yte, pf), "AUC_只用订单": roc_auc_score(yte, po)}
                if 0 < yte[unseen].mean() < 1:
                    rec["新股票_AUC_加厚状态"] = roc_auc_score(yte[unseen], ps[unseen]); rec["新股票_AUC_订单加状态"] = roc_auc_score(yte[unseen], pf[unseen])
                rows.append(rec)
    m = pd.DataFrame(rows)
    m["增量"] = m["AUC_订单加状态"] - m["AUC_加厚状态"]; m["新股票_增量"] = m["新股票_AUC_订单加状态"] - m["新股票_AUC_加厚状态"]
    m.to_csv(OUT / "e2c_monthly.csv", index=False)
    def tstat(x):
        x = x.dropna()
        return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 and x.std(ddof=1) > 0 else np.nan
    g = m.groupby(["席位", "榜"])
    summ = pd.DataFrame({
        "AUC_加厚状态": g["AUC_加厚状态"].mean(), "AUC_只用订单": g["AUC_只用订单"].mean(), "AUC_订单加状态": g["AUC_订单加状态"].mean(),
        "增量": g["增量"].mean(), "增量t": g["增量"].apply(tstat), "为正月数": g["增量"].apply(lambda x: int((x > 0).sum())),
        "新股票占比": (g["新股票n"].sum() / g["检验n"].sum()),
        "新股票_AUC_加厚状态": g["新股票_AUC_加厚状态"].mean(), "新股票_AUC_订单加状态": g["新股票_AUC_订单加状态"].mean(),
        "新股票_增量": g["新股票_增量"].mean(), "新股票_增量t": g["新股票_增量"].apply(tstat), "新股票_为正月数": g["新股票_增量"].apply(lambda x: int((x > 0).sum())),
    }).reset_index()
    summ.to_csv(OUT / "e2c_summary.csv", index=False)
    pd.set_option("display.width", 260)
    print("\n==== E2-c 稳健性: 对照模型状态量加厚 + 只看训练窗里没上过榜的股票 ====")
    print(summ.round(3).to_string(index=False))


if __name__ == "__main__" and "--robust" in sys.argv:
    _b = pd.read_parquet(OUT / "bags.parquet")
    _days = [d for d in _b["date"].unique() if (OUT / f"orders_{pd.Timestamp(d):%Y%m%d}.parquet").exists()]
    e2c(_b[_b["date"].isin(_days)])

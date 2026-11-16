"""异常筛选 + 票-日特征 + 检验 (SPEC §4.3–4.5, §8)。

输入: logs/runs/lhb_l2_trial/{bags.parquet, orders_<日>.parquet, px_<日>.parquet} (由 sample.py / extract.py 产出)
从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/features.py
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/{qreg.json, features.parquet, tests.csv, tests_all.csv}
"""

from __future__ import annotations

import json
import os
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

warnings.filterwarnings("ignore")

OUT = Path("logs/runs/lhb_l2_trial")
NB = 4740                     # 3 秒格数: 上午 0..2399, 下午 2400..4739
SESS = ((0, 2400), (2400, NB))
LAG = 10                      # 过去 30 秒 = 10 格
Q = 0.8
N_FIT = 500_000
SEED = 20261113
N_PERM = 2000
SMOKE = int(os.environ.get("LHB_SMOKE", "0"))   # >0: 只取头几天做冒烟测试 (拟合样本与置换次数同步缩小)
if SMOKE:
    N_FIT, N_PERM = 100_000, 200
SIDES = {1: "buy", -1: "sell"}
GROUPS = ("inst", "connect", "lasa", "other")
CONTROLS = ["ret", "amplitude", "turnover_rate", "ln_float_cap", "hit_limit"]
X_NAMES = ["r", "abs_r", "v_lag1", "v_lag30s", "open30", "close30", "near_limit", "ln_activity"]

# 预先写下的 9 个方向性预测 (SPEC §4.5): (假设, 标签, 特征所在方向, 特征, 预期符号)
HYPOTHESES = [
    ("H1", "share_inst_buy", "buy", "F2_size_dispersion", -1),
    ("H1", "share_inst_buy", "buy", "F4_taker_share", -1),
    ("H1", "share_inst_buy", "buy", "F5_life_median", +1),
    ("H2", "share_lasa_buy", "buy", "F4_taker_share", +1),
    ("H2", "share_lasa_buy", "buy", "F8_time_hhi", +1),
    ("H3", "share_other_buy", "buy", "F3_top1pct_share", +1),
    ("H3", "share_other_buy", "buy", "F8_time_hhi", +1),
    ("H4", "share_inst_sell", "sell", "F2_size_dispersion", -1),
    ("H4", "share_inst_sell", "sell", "F4_taker_share", -1),
]
FEATS = ["F1_size_median", "F2_size_dispersion", "F3_top1pct_share", "F4_taker_share", "F5_life_median",
         "F6_cancel_share", "F7_fast_cancel_share", "F8_time_hhi", "F9_surprise_share", "F10_surprise_direction"]


def wmedian(x: np.ndarray, w: np.ndarray) -> float:
    if len(x) == 0 or w.sum() <= 0:
        return np.nan
    o = np.argsort(x)
    c = np.cumsum(w[o])
    return float(x[o][np.searchsorted(c, 0.5 * c[-1])])


def dense_px(px: pd.DataFrame) -> np.ndarray:
    """格末最新成交价, 格内无成交沿用上一格; 当日首笔成交之前用首笔价回填 (这些格 r = 0)。"""
    a = np.full(NB, np.nan)
    a[px["bucket"].to_numpy()] = px["last_px"].to_numpy()
    s = pd.Series(a).ffill().bfill()
    return s.to_numpy()


def day_panel(day: pd.Timestamp, bags_day: pd.DataFrame):
    """一天内每个 (股票, 方向) 的 3 秒格协变量, 以及原始委托表。"""
    d = day.strftime("%Y%m%d")
    orders = pd.read_parquet(OUT / f"orders_{d}.parquet")
    px = pd.read_parquet(OUT / f"px_{d}.parquet")
    lim = bags_day.set_index("thscode")[["limit_up", "limit_down"]]
    amt_b = orders.groupby(["thscode", "side", "bucket"], sort=False)["amt"].sum()
    panels = {}
    px_map = {k: dense_px(g) for k, g in px.groupby("thscode")}
    in_sess = np.zeros(NB, dtype=bool)          # 每个时段去掉头 10 格
    for a, b in SESS:
        in_sess[a + LAG:b] = True
    open30 = (np.arange(NB) < 600).astype(float)
    close30 = (np.arange(NB) >= NB - 540).astype(float)
    for (code, side), s in amt_b.groupby(level=[0, 1], sort=False):
        if code not in px_map or code not in lim.index:
            continue
        amt = np.zeros(NB)
        amt[s.index.get_level_values(2).to_numpy()] = s.to_numpy()
        mean = amt.mean()
        if mean <= 0:
            continue
        v = amt / mean
        p = px_map[code]
        if not np.isfinite(p).all() or (p <= 0).any():
            continue
        r = np.zeros(NB); r[1:] = p[1:] / p[:-1] - 1
        r[SESS[1][0]] = 0.0                      # 跨午休的价格变动不算作一格收益
        v1 = np.zeros(NB); v1[1:] = v[:-1]
        cs = np.concatenate([[0.0], np.cumsum(v)])
        m = np.zeros(NB); m[LAG:] = (cs[LAG:NB] - cs[:NB - LAG]) / LAG
        lu, ld = lim.loc[code, "limit_up"], lim.loc[code, "limit_down"]
        # 涨跌停价为 0 = 当日无涨跌停限制 (新股上市初期 / 退市整理期首日), 不算贴近
        near = np.zeros(NB)
        if lu > 0:
            near = np.maximum(near, (np.abs(p - lu) / lu < 0.01).astype(float))
        if ld > 0:
            near = np.maximum(near, (np.abs(p - ld) / ld < 0.01).astype(float))
        act = np.log(max((amt > 0).mean(), 1.0 / NB))
        X = np.column_stack([r, np.abs(r), v1, m, open30, close30, near, np.full(NB, act)])
        panels[(code, side)] = {"v": v, "X": X, "amt": amt, "px": p, "ok": in_sess}
    return orders, panels


def fit_quantile(samples: dict) -> dict:
    """买卖各一条 0.8 分位回归; 另抽一个子样本复核系数。"""
    res = {}
    rng = np.random.default_rng(SEED)
    for side, (X, y) in samples.items():
        fits = []
        for _ in range(2):
            idx = rng.choice(len(y), size=min(N_FIT, len(y)), replace=False)
            m = sm.QuantReg(y[idx], sm.add_constant(X[idx], has_constant="add")).fit(q=Q, max_iter=3000)
            fits.append(np.asarray(m.params))
        res[side] = {"coef": fits[0].tolist(), "coef_check": fits[1].tolist(),
                     "names": ["const"] + X_NAMES, "n_cells": int(len(y)),
                     "share_zero": float((y == 0).mean())}
    return res


def bag_features(orders: pd.DataFrame, panel: dict, flag: np.ndarray) -> dict:
    """一个 (股票, 方向) 的特征: 全部委托口径 + 只取净意外放量格内的口径。"""
    out = {}
    for tag, o in (("", orders), ("_s", orders[flag[orders["bucket"].to_numpy()]])):
        amt = o["amt"].to_numpy(dtype=float)
        if len(amt) < 30 or amt.sum() <= 0:
            for f in FEATS[:7]:
                out[f + tag] = np.nan
            continue
        la = np.log(amt)
        out["F1_size_median" + tag] = float(np.median(la))
        out["F2_size_dispersion" + tag] = float(np.quantile(la, 0.9) - np.quantile(la, 0.1))
        k = max(1, int(np.ceil(0.01 * len(amt))))
        out["F3_top1pct_share" + tag] = float(np.sort(amt)[-k:].sum() / amt.sum())
        known = o["known_amt"].to_numpy(dtype=float).sum()
        out["F4_taker_share" + tag] = float(o["taker_amt"].to_numpy(dtype=float).sum() / known) if known > 0 else np.nan
        life = o["life_ms"].to_numpy(dtype=float)
        ok = np.isfinite(life) & (life >= 0)
        out["F5_life_median" + tag] = wmedian(np.log(life[ok] + 10.0), amt[ok])
        ca = o["cancel_amt"].to_numpy(dtype=float)
        out["F6_cancel_share" + tag] = float(ca.sum() / amt.sum())
        out["F7_fast_cancel_share" + tag] = float(ca[o["fast_cancel"].to_numpy()].sum() / ca.sum()) if ca.sum() > 0 else np.nan
    a = panel["amt"]; tot = a.sum()
    out["F8_time_hhi"] = float(((a / tot) ** 2).sum())
    out["F9_surprise_share"] = float(a[flag].sum() / tot)
    p = panel["px"]; idx = np.where(flag)[0]
    if len(idx) and a[idx].sum() > 0:
        lo = np.clip(idx - LAG, 0, NB - 1); hi = np.clip(idx + LAG, 0, NB - 1)
        # 不跨午休: 上午的格子窗口截在上午, 下午的截在下午
        am = idx < SESS[0][1]
        lo = np.where(am, lo, np.maximum(lo, SESS[1][0])); hi = np.where(am, np.minimum(hi, SESS[0][1] - 1), hi)
        out["F10_surprise_direction"] = float(np.average(p[hi] / p[lo] - 1, weights=a[idx]))
    else:
        out["F10_surprise_direction"] = np.nan
    out["n_orders"] = int(len(orders)); out["n_flag_cells"] = int(flag.sum())
    return out


def rank01(x: pd.Series) -> np.ndarray:
    return (x.rank(method="average").to_numpy() - 0.5) / len(x)


def partial_test(df: pd.DataFrame, feat: str, label: str, rng, controls=True) -> dict:
    d = df[[feat, label, "month", "up_day"] + CONTROLS].dropna()
    n = len(d)
    if n < 60:
        return {"n": n, "coef": np.nan, "p": np.nan}
    f = rank01(d[feat]); y = rank01(d[label])
    if controls:
        months = sorted(d["month"].unique())[1:]          # 月份固定效应 (去掉一个月作基准)
        X = np.column_stack([np.ones(n)] + [(d["month"] == mm).astype(float).to_numpy() for mm in months]
                            + [rank01(d[c]) if c != "hit_limit" else d[c].to_numpy(dtype=float) for c in CONTROLS])
        X = X[:, [i for i in range(X.shape[1]) if X[:, i].std() > 0 or i == 0]]
        Qm, _ = np.linalg.qr(X)
        res = lambda z: z - Qm @ (Qm.T @ z)
    else:
        res = lambda z: z - z.mean()
    fr = res(f); fr = fr / np.linalg.norm(fr)
    stat = lambda yy: float(fr @ (lambda e: e / np.linalg.norm(e))(res(yy)))
    obs = stat(y)
    strata = (d["month"].astype(str) + "_" + d["up_day"].astype(str)).to_numpy()
    groups = [np.where(strata == s)[0] for s in np.unique(strata)]
    cnt = 0
    for _ in range(N_PERM):
        yp = y.copy()
        for g in groups:
            yp[g] = y[rng.permutation(g)]
        cnt += abs(stat(yp)) >= abs(obs)
    return {"n": n, "coef": obs, "p": (cnt + 1) / (N_PERM + 1)}


def main() -> None:
    bags = pd.read_parquet(OUT / "bags.parquet")
    days = sorted(d for d in bags["date"].unique() if (OUT / f"orders_{pd.Timestamp(d):%Y%m%d}.parquet").exists())
    if SMOKE:
        days = days[:SMOKE]
        bags = bags[bags["date"].isin(days)]
    print(f"交易日 {len(days)} / {bags['date'].nunique()}" + (" (冒烟测试)" if SMOKE else ""))
    rng = np.random.default_rng(SEED)

    # ---- 第一遍: 攒分位数回归的拟合样本 (每个票-日-方向随机取一小部分格子, 控制内存) ----
    samp = {1: ([], []), -1: ([], [])}
    n_cells = {1: 0, -1: 0}
    for day in days:
        day = pd.Timestamp(day)
        _, panels = day_panel(day, bags[bags["date"] == day])
        for (code, side), pn in panels.items():
            ok = np.where(pn["ok"])[0]
            n_cells[side] += len(ok)
            take = rng.choice(ok, size=300, replace=False)
            samp[side][0].append(pn["X"][take]); samp[side][1].append(pn["v"][take])
    samples = {s: (np.vstack(x), np.concatenate(y)) for s, (x, y) in samp.items()}
    qr = fit_quantile(samples)
    for s in qr:
        qr[s]["n_cells_total"] = n_cells[s]
    (OUT / "qreg.json").write_text(json.dumps({SIDES[s]: v for s, v in qr.items()}, ensure_ascii=False, indent=1))
    for s, v in qr.items():
        print(f"\n分位数回归 ({SIDES[s]}, q={Q}): 拟合格子 {min(N_FIT, v['n_cells'])} / 抽样池 {v['n_cells']} / 全部 {v['n_cells_total']}, 空格占比 {v['share_zero']:.3f}")
        print(pd.DataFrame({"系数": v["coef"], "复核子样本": v["coef_check"]}, index=v["names"]).round(4).T.to_string())

    # ---- 第二遍: 判定净意外放量格, 算特征 ----
    rows = []
    flag_share = {1: [], -1: []}
    for day in days:
        day = pd.Timestamp(day)
        orders, panels = day_panel(day, bags[bags["date"] == day])
        og = {k: g for k, g in orders.groupby(["thscode", "side"], sort=False)}
        for (code, side), pn in panels.items():
            beta = np.asarray(qr[side]["coef"])
            qhat = beta[0] + pn["X"] @ beta[1:]
            flag = (pn["v"] - qhat > 0) & pn["ok"]
            flag_share[side].append(flag[pn["ok"]].mean())
            feats = bag_features(og[(code, side)], pn, flag)
            rows.append({"date": day, "thscode": code, "side": SIDES[side], **feats})
    feat = pd.DataFrame(rows)
    feat.to_parquet(OUT / "features.parquet", index=False)
    print("\n净意外放量格占比 (应接近 0.2): 买 %.3f 卖 %.3f" % (np.mean(flag_share[1]), np.mean(flag_share[-1])))

    wide = feat.pivot(index=["date", "thscode"], columns="side")
    wide.columns = [f"{s}__{c}" for c, s in wide.columns]
    df = bags.merge(wide.reset_index(), on=["date", "thscode"], how="left")
    lst = df[df["is_listed"]].copy()
    print(f"上榜票-日 {len(lst)} (6 月 {int((lst['month'] == '2024-06').sum())} / 10 月 {int((lst['month'] == '2024-10').sum())}); 对照 {int((~df['is_listed']).sum())}")
    cmp_cols = [f"buy__{f}" for f in FEATS]
    print("\n特征中位数: 上榜 vs 对照 (买单)")
    print(pd.DataFrame({"上榜": lst[cmp_cols].median(), "对照": df[~df["is_listed"]][cmp_cols].median()}).round(4).T.to_string())

    # ---- 检验: 9 个预设方向 ----
    out = []
    for scope, tag in (("全部委托", ""), ("仅净意外放量格", "_s")):
        for hyp, label, side, f, sign in HYPOTHESES:
            col = f"{side}__{f}{tag if f in FEATS[:7] else ''}"
            if tag and f not in FEATS[:7]:
                continue
            a = partial_test(lst, col, label, rng, controls=True)
            u = partial_test(lst, col, label, rng, controls=False)
            m6 = partial_test(lst[lst["month"] == "2024-06"], col, label, rng, controls=True)
            m10 = partial_test(lst[lst["month"] == "2024-10"], col, label, rng, controls=True)
            out.append({"口径": scope, "假设": hyp, "标签": label, "特征": f"{side}:{f}", "预期": "+" if sign > 0 else "−", "n": a["n"],
                        "系数(控制状态)": a["coef"], "p": a["p"], "系数(不控制)": u["coef"], "p(不控制)": u["p"],
                        "6月系数": m6["coef"], "10月系数": m10["coef"],
                        "方向对且p<0.05": bool(np.sign(a["coef"]) == sign and a["p"] < 0.05),
                        "两月同号且对": bool(np.sign(m6["coef"]) == sign and np.sign(m10["coef"]) == sign)})
    tests = pd.DataFrame(out)
    tests.to_csv(OUT / "tests.csv", index=False)
    pd.set_option("display.width", 250)
    print("\n==== 9 个预设方向的检验 ====")
    print(tests.round(4).to_string(index=False))
    for scope in tests["口径"].unique():
        t = tests[tests["口径"] == scope]
        ok = int(t["方向对且p<0.05"].sum()); stable = int((t["方向对且p<0.05"] & t["两月同号且对"]).sum())
        print(f"[{scope}] 成立 {ok} / {len(t)}; 其中两月符号一致 {stable}")

    # ---- 全量披露 (不用于判定): 每个特征 × 每个标签 ----
    allr = []
    for side in ("buy", "sell"):
        for f in FEATS:
            for g in GROUPS:
                label = f"share_{g}_{side}"
                a = partial_test(lst, f"{side}__{f}", label, rng, controls=True)
                allr.append({"方向": side, "特征": f, "标签": label, "n": a["n"], "系数": a["coef"], "p": a["p"]})
    alld = pd.DataFrame(allr)
    alld.to_csv(OUT / "tests_all.csv", index=False)
    print(f"\n全量披露: {len(alld)} 个 (特征 × 标签) 组合里 p<0.05 的有 {int((alld['p'] < 0.05).sum())} 个 (纯随机期望约 {len(alld) * 0.05:.0f} 个)")
    print(alld.pivot_table(index=["方向", "特征"], columns="标签", values="系数").round(3).to_string())


if __name__ == "__main__":
    main()

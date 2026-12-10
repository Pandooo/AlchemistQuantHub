"""两层模型第三版 (SPEC §4.21): 第二层由拟合改为归纳。第一层 (异常的量) 沿用 twolayer.py, 不改。

第二层: 席位定域; 用第一层的半小时标签对各半小时加权, 得到「该票当天异动时段里各项行为偏离了多少」; 同一交易日内比较「k 在榜」与「k 不在榜」两个域 →
归纳出偏多 / 偏少两个特征集合 (训练窗) → 验证窗检验归纳是否准确 → 检验月应用。两个读数: 甲 = 偏多集合里各行为对异动的贡献之和 (第一层权重); 乙 = 偏多集合的平均偏离 − 偏少集合的平均偏离。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/induct.py run SZ
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/induct.py report
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/e18_<市场>_{metrics.csv, folds.json, strength.parquet}
"""
from __future__ import annotations

import json
import os
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import rollfit as R  # noqa: E402
import twolayer as T  # noqa: E402

warnings.filterwarnings("ignore")
OUT = R.OUT
TN = R.TN
GRID_N = (8, 16, 32, 64)
T_MIN, SIGN_MIN, N_PERIOD = R.T_MIN, R.SIGN_MIN, R.N_PERIOD
VAL_PERIOD, VAL_SIGN = 6, 4
READ = {"A": "甲 贡献口径", "B": "乙 偏离口径"}
NOWEIGHT = os.environ.get("LHBFP_NOWEIGHT") == "1"      # 消融: 不用第一层的标签加权, 各半小时等权
TAG = "e18nw" if NOWEIGHT else "e18"


def weighted_dev(P: T.Panel2, days: np.ndarray, w: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """上榜票-日: 目标值加权的偏离 g[n, 264] —— 当天异动的那些半小时里, 各项行为相对自身常态偏离了多少。"""
    d, i = T.listed_rows(P, days)
    if NOWEIGHT:
        return d, i, P.ubar[d, i]
    g = np.full((len(d), T.P2), np.nan, np.float32)
    for dd in np.unique(d):
        r = np.flatnonzero(d == dd)
        x = np.asarray(P.x2[dd], dtype=np.float32)[i[r]]                       # [m, 8, 264]
        y = np.clip(np.nan_to_num(P.comp[dd, i[r]]) @ w, 0, None) * P.rowok[dd, i[r]]   # [m, 8] 半小时标签, 小于 0 记 0
        sw = y.sum(axis=1)
        ok = sw > 0
        g[r[ok]] = (y[ok][:, :, None] * x[ok]).sum(axis=1) / sw[ok][:, None]
    keep = np.isfinite(g[:, 0])
    return d[keep], i[keep], g[keep]


def contrast(g: np.ndarray, has: np.ndarray, d: np.ndarray, period: np.ndarray, n_period: int) -> np.ndarray:
    """逐期: 同一交易日内「k 在榜」与「k 不在榜」g 的均值之差 (= 带交易日固定效应的差)。返回 [期, 264]。"""
    out = np.full((n_period, g.shape[1]), np.nan)
    for p in range(n_period):
        r = period == p
        if r.sum() < 30 or has[r].min() == has[r].max():
            continue
        hd = R.demean(has[r, None].astype(float), d[r])[:, 0]
        gd = R.demean(g[r].astype(float), d[r])
        v = (hd ** 2).sum()
        if v > 1e-9:
            out[p] = (gd * hd[:, None]).sum(axis=0) / v
    return out


def induce(g: np.ndarray, has: np.ndarray, d: np.ndarray, days: np.ndarray) -> dict:
    period = np.minimum(np.searchsorted(days, d) * N_PERIOD // len(days), N_PERIOD - 1)
    c = contrast(g, has, d, period, N_PERIOD)
    n = np.isfinite(c).sum(axis=0)
    with np.errstate(all="ignore"):
        t = np.nan_to_num(np.nanmean(c, axis=0) / (np.nanstd(c, axis=0, ddof=1) / np.sqrt(np.maximum(n, 1))))
    pos, neg = (c > 0).sum(axis=0), (c < 0).sum(axis=0)
    inmean = g[has].mean(axis=0) if has.any() else np.zeros(g.shape[1])
    up = np.flatnonzero((t >= T_MIN) & (pos >= SIGN_MIN) & (inmean > 0))
    dn = np.flatnonzero((t <= -T_MIN) & (neg >= SIGN_MIN))
    return {"t": t, "up": up[np.argsort(-t[up])], "dn": dn[np.argsort(t[dn])]}


def confirm(g: np.ndarray, has: np.ndarray, d: np.ndarray, days: np.ndarray, feat: np.ndarray, sign: int) -> np.ndarray:
    """验证窗: 归纳出的方向是否还在 (均值同号且 6 期里至少 4 期同号)。返回布尔数组。"""
    if len(feat) == 0:
        return np.zeros(0, bool)
    period = np.minimum(np.searchsorted(days, d) * VAL_PERIOD // len(days), VAL_PERIOD - 1)
    c = contrast(g[:, feat], has, d, period, VAL_PERIOD) * sign
    return (np.nanmean(c, axis=0) > 0) & ((c > 0).sum(axis=0) >= VAL_SIGN)


def readout(P: T.Panel2, days: np.ndarray, L1: dict, up: np.ndarray, dn: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """全市场 [天, 股票]: 甲 = 偏多集合里各行为对异动的贡献之和 (全天); 乙 = 偏多集合的平均偏离 − 偏少集合的平均偏离 (全天均值)。"""
    live = P.traded[days] & (P.nbd[days].max(axis=2) >= T.MIN_BARS)
    u = P.ubar[days]                                                        # [天, 股票, 264] 各特征的全天平均偏离
    nv = P.nbd[days].astype(np.float32)                                     # [天, 股票, 2] 有效半小时数
    b = L1["beta"][1:].astype(np.float32)
    a = np.zeros(live.shape, np.float32)
    if len(up):
        side = (up >= T.F1).astype(int)
        for s_ in (0, 1):
            f = up[side == s_]
            if len(f):
                a += (u[:, :, f] @ b[f]) * nv[:, :, s_]                      # 全天合计 = 平均 × 有效半小时数
    a = a * L1["m"][None, :]
    bb = (u[:, :, up].mean(axis=2) if len(up) else 0) - (u[:, :, dn].mean(axis=2) if len(dn) else 0)
    bb = np.broadcast_to(bb, live.shape) if np.ndim(bb) == 0 else bb
    return np.where(live & (len(up) > 0), a, np.nan), np.where(live & (len(up) + len(dn) > 0), bb, np.nan)


def run(market: str) -> None:
    P = T.Panel2(market)
    rows, folds, daily = [], {}, []
    for tm in R.TEST_MONTHS:
        t0 = time.time()
        tr = P.idx([R.month_add(tm, -k) for k in range(R.VAL_M + 1, R.VAL_M + R.TRAIN_M + 1)])
        va = P.idx([R.month_add(tm, -k) for k in range(1, R.VAL_M + 1)])
        te = P.idx([tm])
        tv = np.concatenate([tr, va])
        z, rule = R.rule_model(P, tr, va)
        w = np.array([rule["coef"][k] for k in ("r_up", "r_dn", "r_amp", "r_to")])
        L1 = T.layer1(P, tv, w)
        dtr, itr, gtr = weighted_dev(P, tr, w)
        dva, iva, gva = weighted_dev(P, va, w)
        dte, ite, gte = weighted_dev(P, te, w)
        span = np.arange(max(te[0] - (R.STD_REF + R.LAG_D + 5), 0), te[-1] + 1)
        pos = {d: k for k, d in enumerate(span)}
        te_s = np.array([pos[d] for d in te])
        N = len(P.codes)
        out_d = {"date": np.repeat(P.days[te], N), "thscode": np.tile(P.codes, len(te)), "z": z[te].ravel(), "listed": P.listed[te].ravel()}
        fold = {}
        for t in TN:
            ind = induce(gtr, P.has[t][dtr, itr], dtr, tr)
            hv = P.has[t][dva, iva]
            ok_up, ok_dn = confirm(gva, hv, dva, va, ind["up"], 1), confirm(gva, hv, dva, va, ind["dn"], -1)
            info = {"n_up": int(len(ind["up"])), "n_dn": int(len(ind["dn"])), "confirm_up": float(ok_up.mean()) if len(ok_up) else None, "confirm_dn": float(ok_dn.mean()) if len(ok_dn) else None,
                    "confirm_up_top16": float(ok_up[:16].mean()) if len(ok_up) else None, "confirm_dn_top16": float(ok_dn[:16].mean()) if len(ok_dn) else None}
            # 验证窗定 n: 两个读数各自选
            val = {"A": {}, "B": {}}
            sets = {}
            for n in GRID_N:
                up, dn = ind["up"][:n][ok_up[:n]], ind["dn"][:n][ok_dn[:n]]
                sets[n] = (up, dn)
                ra, rb = readout(P, va, L1, up, dn)
                for key, sc in (("A", ra), ("B", rb)):
                    val[key][n] = float(np.nanmean([T.auc_listed(P, va[P.month[va] == m], t, sc[P.month[va] == m])[0] for m in np.unique(P.month[va])]))
            hte = P.has[t][dte, ite]
            for key in ("A", "B"):
                n = max(val[key], key=lambda q: -1 if not np.isfinite(val[key][q]) else val[key][q])
                up, dn = sets[n]
                sc = readout(P, span, L1, up, dn)[0 if key == "A" else 1]
                row = {"market": market, "month": tm, "target": t, "read": key, "n": n, "n_up": int(len(up)), "n_dn": int(len(dn)), "val_auc": val[key][n]}
                if np.isfinite(sc[te_s]).any():
                    zs = R.standardize(sc)
                    ok = P.listed[te] & np.isfinite(zs[te_s]); y = P.has[t][te]
                    a_g, n_l, n_p = T.auc_listed(P, te, t, sc[te_s])
                    # 检验月: 归纳出的方向是否仍成立 (整月的同日差)
                    feats, signs = np.r_[up, dn].astype(int), np.r_[np.ones(len(up)), -np.ones(len(dn))]
                    hold = np.nan
                    if len(feats) and 0 < hte.sum() < len(hte):
                        c = contrast(gte[:, feats], hte, dte, np.zeros(len(dte), int), 1)[0] * signs
                        hold = float((c > 0).mean())
                    row.update({"n_listed": n_l, "n_pos": n_p, "auc": a_g, "auc_z": T.auc_listed(P, te, t, z[te])[0], "auc_lag20": T.auc_listed(P, te, t, sc[te_s - R.LAG_D])[0], "hold_test": hold,
                                "sig_pos": float((zs[te_s][ok & y] > R.SIG).mean()) if (ok & y).any() else np.nan, "n_sig_pos": int((ok & y).sum()),
                                "sig_neg": float((zs[te_s][ok & ~y] > R.SIG).mean()) if (ok & ~y).any() else np.nan,
                                "sig_unlisted": float((zs[te_s][~P.listed[te] & np.isfinite(zs[te_s])] > R.SIG).mean())})
                    out_d[f"{t}_{key}"] = sc[te_s].ravel().astype(np.float32)
                else:
                    out_d[f"{t}_{key}"] = np.full(len(te) * N, np.nan, np.float32)
                rows.append(row)
                info[f"set_{key}"] = {"n": n, "up": [T.name_of(int(f)) for f in up], "dn": [T.name_of(int(f)) for f in dn], "val_auc": {str(q): round(v, 4) for q, v in val[key].items()}}
            fold[t] = info
        folds[tm] = {"layer1": {"rel": round(L1["rel"], 3)}, "targets": fold}
        dfd = pd.DataFrame(out_d)
        daily.append(dfd[np.isfinite(dfd["z"])])
        done = pd.DataFrame([r for r in rows if r["month"] == tm and "auc" in r])
        msg = " / ".join(f"{READ[k]} {done[done['read'] == k]['auc'].mean():.3f}" for k in ("A", "B")) if len(done) else "无"
        cu = np.nanmean([v["confirm_up"] for v in fold.values() if v["confirm_up"] is not None]); cd = np.nanmean([v["confirm_dn"] for v in fold.values() if v["confirm_dn"] is not None])
        print(f"[{market}] {tm}: 归纳出 偏多 {np.mean([v['n_up'] for v in fold.values()]):.0f} / 偏少 {np.mean([v['n_dn'] for v in fold.values()]):.0f} 个 (每目标平均), 验证窗被验证 {cu:.0%} / {cd:.0%}; 认得出是谁: {msg}; {time.time() - t0:.0f}s", flush=True)
    pd.DataFrame(rows).to_csv(OUT / f"{TAG}_{market}_metrics.csv", index=False)
    (OUT / f"{TAG}_{market}_folds.json").write_text(json.dumps(folds, ensure_ascii=False, indent=1), encoding="utf-8")
    pd.concat(daily, ignore_index=True).to_parquet(OUT / f"{TAG}_{market}_strength.parquet", index=False)


def report() -> None:
    pd.set_option("display.width", 280); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
    for mk in ("SZ", "SH"):
        if not (OUT / f"{TAG}_{mk}_metrics.csv").exists():
            continue
        m = pd.read_csv(OUT / f"{TAG}_{mk}_metrics.csv")
        folds = json.loads((OUT / f"{TAG}_{mk}_folds.json").read_text(encoding="utf-8"))
        e16 = pd.read_csv(OUT / f"e16_{mk}_metrics.csv").groupby("target")[["auc", "auc_like"]].mean() if (OUT / f"e16_{mk}_metrics.csv").exists() else None
        print(f"\n================ {mk} ================")
        conf = pd.DataFrame([{"target": t, **{k: x[k] for k in ("n_up", "n_dn", "confirm_up", "confirm_dn", "confirm_up_top16", "confirm_dn_top16")}} for v in folds.values() for t, x in v["targets"].items()])
        print("归纳 (训练窗) 与验证 (验证窗): 每轮归纳出的个数 / 被验证的比例 / 其中 |t| 最大的 16 个被验证的比例 (12 轮平均)")
        print(conf.groupby("target", sort=False).mean(numeric_only=True).reindex(TN).round(2).T.to_string())
        m["auc_zbest"] = np.maximum(m["auc_z"], 1 - m["auc_z"])
        for key in ("A", "B"):
            x = m[m["read"] == key]
            g = x.groupby("target", sort=False)
            tab = pd.DataFrame({"有读数的月数": g["auc"].count(), "认得出是谁": g["auc"].mean(), "高于0.5的月数": g["auc"].apply(lambda v: int((v > 0.5).sum())), "异动程度": g["auc_zbest"].mean(), "20日前的读数": g["auc_lag20"].mean(),
                                "检验月方向仍成立": g["hold_test"].mean(), "集合大小 偏多": g["n_up"].mean(), "偏少": g["n_dn"].mean()})
            wv = x.dropna(subset=["sig_pos"])
            sig = wv.groupby("target", sort=False).apply(lambda v: pd.Series({"有该席位: 信号占比": np.average(v["sig_pos"], weights=v["n_sig_pos"]), "无该席位: 信号占比": v["sig_neg"].mean(), "未上榜": v["sig_unlisted"].mean()}))
            tab = tab.join(sig).reindex(TN)
            if e16 is not None:
                tab["E16 像谁"], tab["E16 强度"] = e16["auc_like"].reindex(TN), e16["auc"].reindex(TN)
            print(f"\n读数{READ[key]}:"); print(tab.round(3).to_string())
            A = (tab["有该席位: 信号占比"] >= 0.15) & (tab["有该席位: 信号占比"] > tab["无该席位: 信号占比"])
            B = (tab["认得出是谁"] >= 0.60) & (tab["高于0.5的月数"] >= 9)
            C = tab["认得出是谁"] > tab["异动程度"]
            Dd = tab["20日前的读数"] < 0.53
            print("判据 (8 个里通过的个数): A 异动信号", int(A.sum()), "| B 认得出是谁", int(B.sum()), "| C 高于异动程度本身", int(C.sum()), "| D 20 日前认不出", int(Dd.sum()))
        pick: dict = {}
        for v in folds.values():
            for t, x in v["targets"].items():
                for f in x["set_B"]["up"]:
                    pick.setdefault(t, {}).setdefault("+" + f, 0); pick[t]["+" + f] += 1
                for f in x["set_B"]["dn"]:
                    pick.setdefault(t, {}).setdefault("−" + f, 0); pick[t]["−" + f] += 1
        print("\n各目标归纳出的特征 (读数乙的集合; 括号 = 12 轮里出现的轮数; 只列 ≥ 8 轮的, 最多 12 个):")
        for t in TN:
            it = sorted(pick.get(t, {}).items(), key=lambda kv: -kv[1])
            print(f"  {t}: " + ", ".join(f"{f}({n})" for f, n in it if n >= 8)[:900])


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "run":
        run(sys.argv[2])
    elif len(sys.argv) >= 2 and sys.argv[1] == "report":
        report()
    else:
        print(__doc__)

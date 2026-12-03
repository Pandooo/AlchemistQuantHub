"""r5 诊断 (SPEC.4.23): 华源 V3 的预测能力有多少落在我们现有输入 (Alpha158 + 因子库 415 个) 张成的空间里。

在沪深300 成分内, 每日把各特征与 V3 都换成截面百分位:
  1) 各特征与 V3 的日均截面秩相关 (看 V3 偏向哪些已知因子);
  2) 用 573 个特征当日截面去拟合 V3 (岭回归 / LightGBM, 逐年滚动: 用 2018 ~ Y−1 年拟合、预测 Y 年), 得到 "仿 V3";
  3) 把 V3 逐日对 "仿 V3" 做截面回归, 拆成 可由现有特征解释的部分 与 残差, 分别算对 5 日 / 20 日收益的秩 IC。
残差仍带大部分 IC → V3 用了我们没有的信息; 仿 V3 就带走大部分 IC → 信息我们有, 差在目标或模型。
云端 CPU 环境运行:
    python diag_v3_span.py --pack <…/rounds/r2_libai/cache/pack> --out <目录>
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

L = 20


def log(msg: str) -> None:
    print(f"[v3span {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def day_ic(p: np.ndarray, y: np.ndarray, day: np.ndarray) -> float:
    df = pd.DataFrame({"p": p, "y": y, "d": day}).dropna()
    r = df.groupby("d")[["p", "y"]].rank()
    r["d"] = df["d"]
    return float(r.groupby("d")[["p", "y"]].apply(lambda x: x["p"].corr(x["y"])).mean())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", type=int, default=24)
    a = ap.parse_args(argv)
    pack, out = Path(a.pack), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    meta = json.loads((pack / "meta.json").read_text(encoding="utf-8"))
    names = meta["feature_names"]
    iv = [i for i, x in enumerate(names) if x.upper().endswith("HY_SCORES_V3")]
    log(f"候选列 {[names[i] for i in range(len(names)) if 'HY_SCORES' in names[i].upper()]}")
    assert len(iv) == 1, iv
    iv = iv[0]
    dates, syms = pd.to_datetime(meta["dates"]), np.array(meta["symbols"])
    D = len(dates)
    member, first_idx = np.load(pack / "member.npy"), np.load(pack / "first_idx.npy")
    labels = np.load(pack / "labels.npy", mmap_mode="r")
    feat = np.load(pack / "feat_raw.npy", mmap_mode="r")
    t = np.arange(D)
    base = member & (t[:, None] >= first_idx[None, :]) & (t[:, None] >= L - 1) & (dates >= "2018-01-01")[:, None]
    di, si = np.nonzero(base)
    v_raw = np.asarray(feat[:, :, iv])[di, si]
    ok = np.isfinite(v_raw)
    di, si, v_raw = di[ok], si[ok], v_raw[ok]
    n, F = len(di), 573
    log(f"V3 列 {names[iv]} (下标 {iv}); 样本 {n} 行 ({dates[di[0]].date()} ~ {dates[di[-1]].date()})")
    X = np.empty((n, F), dtype=np.float32)
    v = np.empty(n, dtype=np.float32)
    cs, cn = np.zeros(F), np.zeros(F)
    pos = np.concatenate([[0], np.cumsum(np.bincount(di, minlength=D))])
    for d in np.unique(di):
        lo, hi = pos[d], pos[d + 1]
        blk = pd.DataFrame(np.asarray(feat[d, si[lo:hi], :F], dtype=np.float32))
        xr = ((blk.rank(pct=True) - 0.5) * 3.46).to_numpy(np.float32)
        vr = ((pd.Series(v_raw[lo:hi]).rank(pct=True) - 0.5) * 3.46).to_numpy(np.float32)
        X[lo:hi], v[lo:hi] = xr, vr
        c = pd.DataFrame(xr).corrwith(pd.Series(vr)).to_numpy()
        m = np.isfinite(c)
        cs[m] += c[m]
        cn[m] += 1
    corr = pd.Series(cs / np.maximum(cn, 1), index=names[:F]).sort_values()
    corr.to_csv(out / "feature_corr_with_v3.csv", header=["日均截面秩相关"], encoding="utf-8")
    log("与 V3 最负相关的 15 个特征: " + ", ".join(f"{k} {x:+.2f}" for k, x in corr.head(15).items()))
    log("与 V3 最正相关的 15 个特征: " + ", ".join(f"{k} {x:+.2f}" for k, x in corr.tail(15)[::-1].items()))
    log(f"|相关| ≥ 0.2 的特征 {int((corr.abs() >= 0.2).sum())} 个, 其中 Alpha158 {int((corr.abs() >= 0.2)[[k for k in names[:158]]].sum())} 个")

    r5, r20 = np.asarray(labels[:, :, 4])[di, si], np.asarray(labels[:, :, 19])[di, si]
    X0 = np.nan_to_num(X, nan=0.0)
    yr = dates[di].year.to_numpy()
    mim = {k: np.full(n, np.nan, np.float32) for k in ("ridge", "lgb")}
    import lightgbm as lgb
    for Y in range(2020, 2027):
        tr, te = yr < Y, yr == Y
        G, g = X0[tr].T.astype(np.float64) @ X0[tr], X0[tr].T.astype(np.float64) @ v[tr]
        mim["ridge"][te] = X0[te] @ np.linalg.solve(G + 1e3 * np.eye(F), g)
        m = lgb.train({"objective": "regression", "learning_rate": 0.05, "num_leaves": 31, "min_data_in_leaf": 200, "feature_fraction": 0.5,
                       "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 10.0, "max_bin": 63, "num_threads": a.threads, "verbose": -1},
                      lgb.Dataset(X[tr], v[tr], params={"max_bin": 63}), num_boost_round=400)
        mim["lgb"][te] = m.predict(X[te])
        log(f"Y{Y}: 仿 V3 与 V3 的日均秩相关 岭 {day_ic(mim['ridge'][te], v[te], di[te]):.3f} / 树 {day_ic(mim['lgb'][te], v[te], di[te]):.3f}")
    te = yr >= 2020
    rows = [{"打分": "V3 本身", "IC 5日": day_ic(v[te], r5[te], di[te]), "IC 20日": day_ic(v[te], r20[te], di[te])}]
    for k, p in mim.items():
        df = pd.DataFrame({"v": v[te], "p": p[te], "d": di[te]})
        df["pr"] = (df.groupby("d")["p"].rank(pct=True) - 0.5) * 3.46
        g = df.groupby("d")
        beta = g.apply(lambda x: (x["v"] * x["pr"]).sum() / (x["pr"] ** 2).sum())
        res = df["v"] - df["d"].map(beta) * df["pr"]
        r2 = 1 - (res ** 2).sum() / (df["v"] ** 2).sum()
        rows.append({"打分": f"仿 V3 ({k})", "IC 5日": day_ic(df["pr"].to_numpy(), r5[te], di[te]), "IC 20日": day_ic(df["pr"].to_numpy(), r20[te], di[te]),
                     "与 V3 秩相关": day_ic(df["pr"].to_numpy(), v[te], di[te]), "解释度": r2})
        rows.append({"打分": f"V3 残差 (剔除仿 V3 {k})", "IC 5日": day_ic(res.to_numpy(), r5[te], di[te]), "IC 20日": day_ic(res.to_numpy(), r20[te], di[te])})
    tab = pd.DataFrame(rows)
    tab.to_csv(out / "v3_span.csv", index=False, encoding="utf-8")
    print(tab.round(4).to_string(index=False))
    keep = pd.DataFrame({"date": dates[di[te]], "symbol": syms[si[te]], "v3": v[te], "mimic_ridge": mim["ridge"][te], "mimic_lgb": mim["lgb"][te]})
    keep.to_parquet(out / "v3_mimic.parquet", index=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

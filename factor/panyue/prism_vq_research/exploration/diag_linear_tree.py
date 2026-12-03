"""r5 诊断 (SPEC.4.23): 同样的输入, 最简单的线性 / 树模型能做到什么水平 —— 判断与华源 V3 的差距主要在输入还是在模型。

只用每只股票**当日**的特征截面 (不看 20 日序列), 每日把各特征换成成分内截面百分位; 模型年 Y 的切分与训练器一致
(训练 2010-02-02 ~ Y−2 年末、验证 Y−1 年、测试 Y 年, 各段末按目标周期留隔离带)。标签 = 未来收益的截面排序标签。
  ridge   岭回归 (闭式解), 惩罚系数在验证年按日均秩 IC 取最优
  lgb     LightGBM 回归, 验证年早停
特征集: a158 (Alpha158 的 158 个) / lib (因子库 415 个) / cat (两者 573 个)。目标周期: 标签下标 4 (5 日) / 19 (20 日)。
不依赖 quant_core / torch, 在云端 CPU 环境跑:
    python diag_linear_tree.py --pack <…/rounds/r2_libcat/cache/pack> --out <目录> [--years 2018 … 2026] [--models ridge lgb]
产物: <out>/preds.parquet (date, symbol, <模型>_<特征集>_h<周期>, …) 与 <out>/summary.csv (逐年测试秩 IC)。
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

L, H = 20, 5
TRAIN_START = "2010-02-02"
SETS = {"a158": slice(0, 158), "lib": slice(158, None), "cat": slice(0, None)}


def log(msg: str) -> None:
    print(f"[diag {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def rank_label(v: np.ndarray, day: np.ndarray) -> np.ndarray:
    s = pd.Series(v)
    return ((s.groupby(day).rank(pct=True) - 0.5) * 3.46).to_numpy(np.float32)


def daily_ic(pred: np.ndarray, y: np.ndarray, day: np.ndarray) -> float:
    df = pd.DataFrame({"p": pred, "y": y, "d": day}).dropna()
    r = df.groupby("d")[["p", "y"]].rank()
    r["d"] = df["d"]
    return float(r.groupby("d")[["p", "y"]].apply(lambda x: x["p"].corr(x["y"])).mean())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--years", type=int, nargs="+", default=list(range(2018, 2027)))
    ap.add_argument("--models", nargs="+", default=["ridge", "lgb"])
    ap.add_argument("--sets", nargs="+", default=["a158", "lib", "cat"])
    ap.add_argument("--targets", type=int, nargs="+", default=[4, 19])
    ap.add_argument("--threads", type=int, default=28)
    a = ap.parse_args(argv)
    pack, out = Path(a.pack), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    meta = json.loads((pack / "meta.json").read_text(encoding="utf-8"))
    dates, syms = pd.to_datetime(meta["dates"]), np.array(meta["symbols"])
    D = len(dates)
    member, first_idx = np.load(pack / "member.npy"), np.load(pack / "first_idx.npy")
    labels = np.load(pack / "labels.npy", mmap_mode="r")
    feat = np.load(pack / "feat_raw.npy", mmap_mode="r")
    t = np.arange(D)
    base = member & (t[:, None] >= first_idx[None, :]) & (t[:, None] >= L - 1) & (dates >= TRAIN_START)[:, None]
    di, si = np.nonzero(base)
    n, F = len(di), feat.shape[2]
    log(f"样本 {n} 行 ({dates[di[0]].date()} ~ {dates[di[-1]].date()}), 特征 {F}")
    X = np.empty((n, F), dtype=np.float32)                 # 每日成分内截面百分位, 缺失保留 NaN
    pos = np.concatenate([[0], np.cumsum(np.bincount(di, minlength=D))])
    for d in np.unique(di):
        lo, hi = pos[d], pos[d + 1]
        blk = pd.DataFrame(np.asarray(feat[d, si[lo:hi], :], dtype=np.float32))
        X[lo:hi] = ((blk.rank(pct=True) - 0.5) * 3.46).to_numpy(np.float32)
    log("特征截面百分位完成")
    raw = {h: np.asarray(labels[:, :, h])[di, si] for h in sorted({*a.targets, 4, 19})}
    y = {h: rank_label(raw[h], di) for h in a.targets}
    X0 = np.nan_to_num(X, nan=0.0)                         # 岭回归用: 缺失填 0 (截面中位)

    def seg(lo: str, hi: str, h: int) -> np.ndarray:
        idx = np.nonzero((dates >= lo) & (dates <= hi))[0]
        idx = idx[: len(idx) - (h + 1)]                    # 段末隔离带: 标签窗口不越过段末
        return np.isin(di, idx)

    res, rows = {}, []
    for Y in a.years:
        te = np.isin(di, np.nonzero((dates >= f"{Y}-01-01") & (dates <= f"{Y}-12-31"))[0])
        for h in a.targets:
            ok = np.isfinite(y[h])
            tr, va = seg(TRAIN_START, f"{Y - 2}-12-31", h) & ok, seg(f"{Y - 1}-01-01", f"{Y - 1}-12-31", h) & ok
            for sn in a.sets:
                cols = SETS[sn]
                if "ridge" in a.models:
                    A, b = X0[tr][:, cols], y[h][tr]
                    G, g = A.T.astype(np.float64) @ A, A.T.astype(np.float64) @ b
                    best = (-9, None, None)
                    for lam in (1e2, 1e3, 1e4, 1e5, 1e6):
                        w = np.linalg.solve(G + lam * np.eye(G.shape[0]), g)
                        ic = daily_ic(X0[va][:, cols] @ w, y[h][va], di[va])
                        if ic > best[0]:
                            best = (ic, lam, w)
                    p = (X0[te][:, cols] @ best[2]).astype(np.float32)
                    res.setdefault(f"ridge_{sn}_h{h + 1}", np.full(n, np.nan, np.float32))[te] = p
                    rows.append({"年": Y, "模型": "ridge", "特征集": sn, "目标": h + 1, "验证 IC": best[0], "超参": best[1],
                                 "测试 IC(5日)": daily_ic(p, raw[4][te], di[te]), "测试 IC(20日)": daily_ic(p, raw[19][te], di[te])})
                    log(f"Y{Y} ridge {sn} h{h + 1}: λ={best[1]:.0e} 验证 {best[0]:.4f} 测试 5日 {rows[-1]['测试 IC(5日)']:.4f} 20日 {rows[-1]['测试 IC(20日)']:.4f}")
                if "lgb" in a.models:
                    import lightgbm as lgb
                    t0 = time.time()
                    dtr = lgb.Dataset(X[tr][:, cols], y[h][tr], params={"max_bin": 63}, free_raw_data=True)
                    dva = lgb.Dataset(X[va][:, cols], y[h][va], reference=dtr)
                    m = lgb.train({"objective": "regression", "learning_rate": 0.05, "num_leaves": 31, "min_data_in_leaf": 300,
                                   "feature_fraction": 0.5, "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 10.0,
                                   "max_bin": 63, "num_threads": a.threads, "verbose": -1, "seed": 0},
                                  dtr, num_boost_round=1500, valid_sets=[dva], callbacks=[lgb.early_stopping(100, verbose=False)])
                    p = m.predict(X[te][:, cols], num_iteration=m.best_iteration).astype(np.float32)
                    res.setdefault(f"lgb_{sn}_h{h + 1}", np.full(n, np.nan, np.float32))[te] = p
                    rows.append({"年": Y, "模型": "lgb", "特征集": sn, "目标": h + 1, "验证 IC": daily_ic(m.predict(X[va][:, cols], num_iteration=m.best_iteration), y[h][va], di[va]),
                                 "超参": m.best_iteration, "测试 IC(5日)": daily_ic(p, raw[4][te], di[te]), "测试 IC(20日)": daily_ic(p, raw[19][te], di[te])})
                    log(f"Y{Y} lgb {sn} h{h + 1}: {m.best_iteration} 棵 验证 {rows[-1]['验证 IC']:.4f} 测试 5日 {rows[-1]['测试 IC(5日)']:.4f} 20日 {rows[-1]['测试 IC(20日)']:.4f} ({time.time() - t0:.0f}s)")
        pd.DataFrame(rows).to_csv(out / "summary.csv", index=False, encoding="utf-8")
        keep = np.isin(di, np.nonzero(dates >= f"{a.years[0]}-01-01")[0])
        df = pd.DataFrame({"date": dates[di[keep]], "symbol": syms[si[keep]], **{k: v[keep] for k, v in res.items()}})
        tmp = out / "preds.parquet.tmp"
        df.to_parquet(tmp, index=False)
        tmp.replace(out / "preds.parquet")
    tab = pd.DataFrame(rows).groupby(["模型", "特征集", "目标"])[["验证 IC", "测试 IC(5日)", "测试 IC(20日)"]].mean().round(4)
    print(tab.to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

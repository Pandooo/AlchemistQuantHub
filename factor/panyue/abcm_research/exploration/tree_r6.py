#!/usr/bin/env python3
"""r6 Stage-2 树 —— SPEC §4.2 `server_single_tree` 口径 (weekly 单路投影)。

    W_Y     = mean_seed(weak_weekly,Y,seed)                  # 3 seed 平均 → 32 维
    y_train = cs_zscore(y_neu, ddof=1)                       # 逐日截面
    Tree_Y  = LGBM(prior OOS years, num_leaves=200, min_data_in_leaf=1000,
                   n_estimators=200, subsample=.5, colsample=.8, seed=42, lr=.1)
    score_Y = Tree_Y(W_Y)

训练库是 expanding prior-year OOS: 目标年 Y 的树只吃 [2018, Y-1] 的 serving weak。
紧邻目标年的那一段 (Y-1) 按源码做尾裁 —— 源码写 `<= valid_dates[-12]`, 字面效果
是保留倒数第 12 日、丢弃最后 11 个交易日 (fwd10 需要 t+11 的价格, 不裁就泄漏)。

★ 两处与华源原版的**已声明偏差**, 不可当作完整复现:
  1. **单路而非三路**: 华源 W_Y = concat[daily, intraday, weekly] 共 96 维,
     我们只训了 weekly, 故为 32 维。SPEC §4.2 明确把它定义为 per-path ablation,
     "不是华源原版三/五路终端因子"。
  2. **masked weak 而非 raw-unmasked**: stage1_serving 的 weak 已把 path
     eligibility 外的值写成 NaN。严格复现需要 sidecar 重推 raw-unmasked weak;
     这里按 huayuan_long_ensemble 的 `outer_join(...).fillna(0)` 语义把 NaN 填 0。

2018 年没有 prior OOS 库, 不出树分 (SPEC: "无前序的 2017 仅对 alpha 列等权"),
正式候选从 2019 开始。

────────────────────────────────────────────────────────────────────────────
短树 (`--mode short`, SPEC §4.2 huayuan_short_ensemble):

    for target_month M:
        train  = M 前 12 个完整月, 且 dates <= valid_dates[-12]
        Tree_M = lgb.train(与 LONG 相同树参数)
        score_M = Tree_M(W_M in month M)

与长树的唯一差异是训练窗: 长树用 expanding 的全部 prior 年, 短树只用最近 12 个
完整月 —— 一条是长期稳定、一条是近期时变。

★ 短树多一层偏差: 华源用 year(M) 的 checkpoint 对 [M-12月, M] **重新推理** weak,
  我们没有重推能力, 只能把各年 serving weak 拼接, 于是训练窗跨年时前后段来自
  不同 checkpoint。这在年初几个月最明显 (12 个月窗里 11 个月来自上一年模型)。

组合 (`--mode combine`, [用户裁决 2026-09-10] 长:短 = 1:3):
  SPEC 原文「材料没有二次组合口径, 本轮不输出其加权和」—— 配比由用户指定。
  两棵树先各自**逐日截面 zscore** 再加权: 长树训练集 800 万行、短树约 100 万行,
  预测值离散度天然不同, 不标准化则「1:3」无确定含义, 实际权重会被量纲差异决定。
"""
from __future__ import annotations

import argparse
import glob
import re
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
ROUND = ROOT / "factor/panyue/abcm_research/rounds/r6"
SERVING = ROUND / "results/stage1_serving/weekly_r6_growth_tilt"
Y_NEU = ROUND / "cache/y_neu_knn240.npz"
OUT_DIR = ROUND / "factors/ABCM_R6_TREE"

SEEDS = (990203, 3407, 1729)
TAIL_TRIM = 11          # 源码 `<= valid_dates[-12]` 的字面效果
LGB_PARAMS = {
    "objective": "regression",
    "boosting_type": "gbdt",
    "num_leaves": 200,
    "min_data_in_leaf": 1000,
    "subsample": 0.5,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "learning_rate": 0.1,
    "seed": 42,
    "num_threads": 6,
    "verbose": -1,
}
NUM_ROUNDS = 200


def _load_weak_year(year: int) -> tuple[np.ndarray, pd.DatetimeIndex, np.ndarray]:
    """读该年三个 seed 的 weak 并做 mean_seed → (T, N, 32)。"""
    stacks, dates, symbols = [], None, None
    for s in SEEDS:
        f = SERVING / str(year) / f"seed_{s}_weak.npz"
        if not f.exists():
            raise SystemExit(f"[FAIL] 缺 weak: {f}")
        d = np.load(f, allow_pickle=True)
        w = d["weak"].astype(np.float32)
        dt = pd.to_datetime(pd.Index(d["dates"]), format="%Y%m%d")
        sym = np.asarray(d["symbols"])
        if dates is None:
            dates, symbols = dt, sym
        else:
            if not dt.equals(dates):
                raise SystemExit(f"[FAIL] {year} seed {s} 日期轴与首个 seed 不一致")
            if not np.array_equal(sym, symbols):
                raise SystemExit(f"[FAIL] {year} seed {s} 股票轴与首个 seed 不一致")
        stacks.append(w)
    arr = np.stack(stacks, axis=0)                 # (n_seed, T, N, 32)
    n_valid = np.isfinite(arr).sum(axis=0)
    mean = np.nanmean(arr, axis=0)
    mean[n_valid == 0] = np.nan
    return mean.astype(np.float32), dates, symbols


def _cs_zscore(frame: pd.DataFrame) -> pd.DataFrame:
    """逐日截面 zscore (ddof=1, 与源码 cs_zscore 一致)。"""
    mu = frame.mean(axis=1)
    sd = frame.std(axis=1, ddof=1)
    return frame.sub(mu, axis=0).div(sd.replace(0.0, np.nan), axis=0)


def _year_table(year: int, y_neu: pd.DataFrame) -> pd.DataFrame:
    """该年的 (日期, 股票) 长表: 32 维特征 + 标签。"""
    w, dates, symbols = _load_weak_year(year)
    T, N, F = w.shape
    lab = y_neu.reindex(index=dates, columns=pd.Index(symbols))
    lab = _cs_zscore(lab)

    # ★ NaN → 0 (huayuan_long_ensemble 的 outer_join.fillna(0) 语义)
    flat = np.nan_to_num(w.reshape(T * N, F), nan=0.0, posinf=0.0, neginf=0.0)
    idx = pd.MultiIndex.from_product([dates, pd.Index(symbols)], names=["date", "symbol"])
    tab = pd.DataFrame(flat, index=idx, columns=[f"f{j:02d}" for j in range(F)])
    tab["y"] = lab.to_numpy().reshape(-1)
    return tab


LONG_DIR = ROUND / "factors/ABCM_R6_TREE"
SHORT_DIR = ROUND / "factors/ABCM_R6_TREE_SHORT"
COMBO_DIR = ROUND / "factors/ABCM_R6_TREE_COMBO"


def _fit_predict(train: pd.DataFrame, tgt: pd.DataFrame,
                 feat_cols: list[str]) -> pd.DataFrame:
    """训一棵树并预测目标段, 返回 date × symbol 宽表 (无效格点置 NaN)。"""
    ds = lgb.Dataset(train[feat_cols].to_numpy(dtype=np.float32),
                     label=train["y"].to_numpy(dtype=np.float32),
                     feature_name=feat_cols, free_raw_data=True)
    booster = lgb.train(LGB_PARAMS, ds, num_boost_round=NUM_ROUNDS)
    x = tgt[feat_cols].to_numpy(dtype=np.float32)
    s = pd.Series(booster.predict(x), index=tgt.index, name="score")
    wide = s.unstack("symbol")
    allzero = (x == 0).all(axis=1)
    wide = wide.mask(pd.Series(allzero, index=tgt.index).unstack("symbol"))
    return wide


def _trim_tail(tab: pd.DataFrame, n: int = TAIL_TRIM) -> pd.DataFrame:
    d = tab.index.get_level_values("date").unique().sort_values()
    keep = d[:-n] if len(d) > n else d[:0]
    return tab.loc[tab.index.get_level_values("date").isin(keep)]


def _run_short(target_years: list[int], table) -> pd.DataFrame:
    """逐月训练: 训练窗 = 目标月前 12 个完整月 (跨年则拼接)。"""
    years = sorted({y for Y in target_years for y in (Y - 1, Y)} | set(target_years))
    years = [y for y in years if y >= 2018]
    big = pd.concat([table(y) for y in years]).sort_index()
    dates = big.index.get_level_values("date")
    months = pd.PeriodIndex(dates, freq="M")
    big = big.assign(_m=months)

    out = []
    targets = [p for p in sorted(set(months))
               if p.year in target_years]
    for M in targets:
        lo = M - 12
        win = big[(big["_m"] >= lo) & (big["_m"] < M)]
        if win.empty:
            continue
        win = _trim_tail(win.drop(columns="_m"))
        win = win[np.isfinite(win["y"].to_numpy())]
        n_months = int(pd.PeriodIndex(
            win.index.get_level_values("date"), freq="M").nunique())
        if n_months < 12:
            print(f"  [skip] {M}: 训练窗只有 {n_months} 个月 (<12), 不出分")
            continue
        tgt = big[big["_m"] == M].drop(columns="_m")
        feat_cols = [c for c in win.columns if c != "y"]
        wide = _fit_predict(win, tgt, feat_cols)
        out.append(wide)
        print(f"  {M}: 训练 {len(win):,} 行 / {n_months} 月 → 预测 {wide.shape[0]} 日")
    if not out:
        raise SystemExit("[FAIL] 短树无任何月份产出")
    return pd.concat(out).sort_index()


def _cs_z(df: pd.DataFrame) -> pd.DataFrame:
    mu = df.mean(axis=1)
    sd = df.std(axis=1, ddof=1)
    return df.sub(mu, axis=0).div(sd.replace(0.0, np.nan), axis=0)


def _combine(w_long: float, w_short: float) -> pd.DataFrame:
    """长短加权 —— 先各自逐日截面 zscore 再加权 (见模块文档)。"""
    a = pd.read_parquet(LONG_DIR / "score.parquet")
    b = pd.read_parquet(SHORT_DIR / "score.parquet")
    a.index, b.index = pd.to_datetime(a.index), pd.to_datetime(b.index)
    idx = a.index.intersection(b.index)
    cols = a.columns.intersection(b.columns)
    print(f"长树 {a.shape} / 短树 {b.shape} → 共同 {len(idx)} 日 × {len(cols)} 股")
    za, zb = _cs_z(a.loc[idx, cols]), _cs_z(b.loc[idx, cols])
    tot = w_long + w_short
    out = (za * (w_long / tot)).add(zb * (w_short / tot), fill_value=np.nan)
    # 任一侧缺失即置 NaN: 用单侧顶替会让该格点的实际配比变成 1:0 或 0:1
    out = out.where(za.notna() & zb.notna())
    return out.astype("float32")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="long", choices=("long", "short", "combine"))
    ap.add_argument("--years", default="2019-2026", help="出树分的年份 (2018 无 prior)")
    ap.add_argument("--w-long", type=float, default=1.0)
    ap.add_argument("--w-short", type=float, default=3.0)
    args = ap.parse_args()
    a, b = (int(x) for x in args.years.split("-"))
    target_years = list(range(a, b + 1))

    if args.mode == "combine":
        df = _combine(args.w_long, args.w_short)
        COMBO_DIR.mkdir(parents=True, exist_ok=True)
        df.to_parquet(COMBO_DIR / "score.parquet")
        nn = df.notna().sum(axis=1)
        print(f"[OK] 长短组合 ({args.w_long:g}:{args.w_short:g}) → "
              f"{df.shape[0]} 日 × {df.shape[1]} 股")
        print(f"     区间 {df.index[0].date()} → {df.index[-1].date()}")
        print(f"     逐日非空: 中位 {int(nn.median())}, 最小 {int(nn.min())}")
        print(f"     落点 {COMBO_DIR / 'score.parquet'}")
        return 0

    z = np.load(Y_NEU, allow_pickle=True)
    y_neu = pd.DataFrame(
        z["y_neu"],
        index=pd.to_datetime(pd.Index(z["dates"]), format="%Y%m%d"),
        columns=pd.Index(z["symbols"]),
    )
    print(f"y_neu: {y_neu.shape[0]} 日 × {y_neu.shape[1]} 股 "
          f"({y_neu.index[0].date()} → {y_neu.index[-1].date()})")

    cache: dict[int, pd.DataFrame] = {}
    def table(y: int) -> pd.DataFrame:
        if y not in cache:
            cache[y] = _year_table(y, y_neu)
        return cache[y]

    if args.mode == "short":
        df = _run_short(target_years, table)
        df.index = pd.to_datetime(df.index)
        df.index.name = "date"
        df = df.astype("float32")
        SHORT_DIR.mkdir(parents=True, exist_ok=True)
        df.to_parquet(SHORT_DIR / "score.parquet")
        nn = df.notna().sum(axis=1)
        print(f"\n[OK] 短树 → {df.shape[0]} 日 × {df.shape[1]} 股")
        print(f"     区间 {df.index[0].date()} → {df.index[-1].date()}")
        print(f"     逐日非空: 中位 {int(nn.median())}, 最小 {int(nn.min())}")
        print(f"     落点 {SHORT_DIR / 'score.parquet'}")
        return 0

    preds: list[pd.DataFrame] = []
    for Y in target_years:
        prior = list(range(2018, Y))
        parts = []
        for py in prior:
            t = table(py)
            if py == Y - 1:                       # ★ 只对紧邻目标年做尾裁
                d = t.index.get_level_values("date").unique().sort_values()
                keep = d[:-TAIL_TRIM] if len(d) > TAIL_TRIM else d[:0]
                t = t.loc[t.index.get_level_values("date").isin(keep)]
            parts.append(t)
        train = pd.concat(parts)
        train = train[np.isfinite(train["y"].to_numpy())]
        feat_cols = [c for c in train.columns if c != "y"]
        if train.empty:
            print(f"[warn] {Y}: 训练集为空, 跳过")
            continue

        ds = lgb.Dataset(train[feat_cols].to_numpy(dtype=np.float32),
                         label=train["y"].to_numpy(dtype=np.float32),
                         feature_name=feat_cols, free_raw_data=True)
        booster = lgb.train(LGB_PARAMS, ds, num_boost_round=NUM_ROUNDS)

        tgt = table(Y)
        pred = booster.predict(tgt[feat_cols].to_numpy(dtype=np.float32))
        s = pd.Series(pred, index=tgt.index, name="score")
        wide = s.unstack("symbol")
        # 特征全 0 的格点 = 该股当日不在 path eligibility 内, 树的输出无意义 → 置 NaN
        allzero = (tgt[feat_cols].to_numpy(dtype=np.float32) == 0).all(axis=1)
        mask = pd.Series(allzero, index=tgt.index).unstack("symbol")
        wide = wide.mask(mask)
        preds.append(wide)
        print(f"  {Y}: 训练 {len(train):,} 行 (prior {prior[0]}-{prior[-1]}), "
              f"预测 {wide.shape[0]} 日 × {int(wide.notna().sum(axis=1).median())} 股(中位)")

    if not preds:
        print("[FAIL] 无任何年份产出")
        return 1
    df = pd.concat(preds).sort_index()
    df.index = pd.to_datetime(df.index)
    df.index.name = "date"
    if df.index.has_duplicates:
        print("[FAIL] 日期重复")
        return 1
    df = df.astype("float32")

    LONG_DIR.mkdir(parents=True, exist_ok=True)
    df.to_parquet(LONG_DIR / "score.parquet")
    nn = df.notna().sum(axis=1)
    print(f"\n[OK] Stage-2 树因子 → {df.shape[0]} 日 × {df.shape[1]} 股")
    print(f"     区间 {df.index[0].date()} → {df.index[-1].date()}")
    print(f"     逐日非空: 中位 {int(nn.median())}, 最小 {int(nn.min())}")
    print(f"     落点 {LONG_DIR / 'score.parquet'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

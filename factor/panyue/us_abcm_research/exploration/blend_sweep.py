#!/usr/bin/env python3
"""三方合成比例扫描: 原始标签 (Stage-1) × 短树 (月更) × 长树 (年更)。

用户 2026-09-05: "构建短树长树和原始标签, 三个按比例搭配构建新的因子集。短树每月更新权重,
长树每年更新, 你的任务是找到合适的比例, 然后再做多域回测"。

## 合成方式

三个分数各自逐日截面 `rank_pct − 0.5`, 再按权重 (w_raw, w_short, w_long) 线性合成 ——
即 arXiv 2608.27076 的 rank aggregation。权重在单纯形上以 0.1 步长枚举 (66 个点)。
某日某成分缺失 (如长树 2020 年无训练年) 时, 权重在**可用成分上重新归一**。

## 评价口径 (与多域回测一致)

10 组 / 多头 Top20 / 20 日调仓; 全市场对 ^IXIC, S&P 500 对 ^SP500TR。
选点判据: 两域**同时**为正超额 → 取 (S&P500 超额 + 全市场超额) 最大者, 并报出平台
(相邻点也为正) 而非单点, 防止选到尖点。

用法:
    python blend_sweep.py --output-dir <dir> --long <long_tree.parquet> --short <short_tree.parquet>
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ensemble_group_backtest as E  # noqa: E402
import index_domain_backtest as IDB  # noqa: E402
from gild_vs_fmp_backtest import _wide  # noqa: E402

N_GROUPS, TOP_N, STEP = 10, 20, 20


def rank_pct(df: pd.DataFrame) -> np.ndarray:
    a = df.to_numpy(dtype="float64")
    out = np.full(a.shape, np.nan)
    for t in range(a.shape[0]):
        v = np.isfinite(a[t]); k = int(v.sum())
        if k >= 2:
            out[t, v] = np.argsort(np.argsort(a[t, v])) / (k - 1) - 0.5
    return out


def blend(parts: list[np.ndarray], weights: tuple[float, ...]) -> np.ndarray:
    acc = np.zeros(parts[0].shape); wsum = np.zeros(parts[0].shape)
    for p, w in zip(parts, weights, strict=True):
        if w <= 0:
            continue
        ok = np.isfinite(p)
        acc[ok] += w * p[ok]; wsum[ok] += w
    return np.where(wsum > 0, acc / np.where(wsum > 0, wsum, 1.0), np.nan)


def evaluate(score: np.ndarray, score_idx, dates, symbols, close, masks, benches) -> dict:
    """score 落在 score_idx (1676 个信号日) 上; simulate 的第二参数必须是**完整 pack 日期轴**
    (5199 行, 与 close 同轴) —— 传成 score_idx 会让 close[ep] 行错位, 曾把 raw=1.0 的
    S&P 超额从 +12.07% 算成 -15.52%。"""
    sc = pd.DataFrame(score, index=score_idx, columns=symbols)
    out = {}
    for dom, mask in masks.items():
        used = sc.where(mask) if mask is not None else sc
        res = E.simulate(used, dates, symbols, close, step=STEP)
        ppy = res["periods_per_year"]
        ln, lr = res["ls_nav"]["long"], res["ls_returns"]["long"]
        b_ret = benches[dom].reindex(ln.index)
        yearly_pos = 0
        for y, g in lr.groupby(lr.index.year):
            b = b_ret.reindex(g.index).fillna(0.0)
            yearly_pos += int(((1 + g).prod() - 1) > ((1 + b).prod() - 1))
        n = len(lr.dropna())
        ann = ln.iloc[-1] ** (ppy / max(n, 1)) - 1
        bann = (1 + b_ret.fillna(0)).prod() ** (ppy / max(n, 1)) - 1
        out[dom] = {"ann": float(ann), "excess": float(ann - bann),
                    "sharpe": float(lr.mean() / lr.std() * np.sqrt(ppy)) if lr.std() > 0 else float("nan"),
                    "mdd": float((ln / ln.cummax() - 1).min()), "pos_years": yearly_pos}
    return out


def main() -> int:
    warnings.filterwarnings("ignore")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--short", required=True)
    ap.add_argument("--long", required=True)
    ap.add_argument("--step-size", type=float, default=0.1)
    ap.add_argument("--materialize", default=None, metavar="W_RAW,W_SHORT,W_LONG",
                    help="不扫描, 只按给定权重合成并写 <output-dir>/blend_<tag>.parquet 供多域回测")
    ap.add_argument("--tag", default="three_way")
    ap.add_argument("--raw-mode", default="weekly", choices=["weekly", "daily", "dual"],
                    help="raw 成分: weekly=现行 weekly alpha_mean; daily=daily alpha_mean; "
                         "dual=两路径 alpha_mean 逐日 rank 等权 (跨路径线性基线, SPEC 0.4.3 ④b)")
    ap.add_argument("--w-raw-min", type=float, default=0.0,
                    help="只扫 w_raw ≥ 此值的格点 (粗扫定位平台后, 用 0.05 步长在平台内细扫)")
    a = ap.parse_args()
    out_dir = Path(a.output_dir); out_dir.mkdir(parents=True, exist_ok=True)

    import torch

    E.GROUP_COUNT, E.LEG_SIZE = N_GROUPS, TOP_N
    pack = torch.load(E.PACK_PATH, map_location="cpu", weights_only=False)
    dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize()
    symbols = np.asarray(pack["symbols"]).astype(str)
    close = (_wide(E.MDL_CLOSE).reindex(index=dates, columns=symbols).to_numpy(dtype="float64")
             * _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols).to_numpy(dtype="float64"))

    raw, _ = E.load_ensemble_scores()          # weekly alpha_mean (3 seed 等权), 也定义信号日轴
    idx = raw.index
    def load(p):  # noqa: E306
        d = pd.read_parquet(p); d.index = pd.DatetimeIndex(pd.to_datetime(d.index)).normalize()
        return d.reindex(index=idx, columns=symbols)
    if a.raw_mode == "weekly":
        raw_rank = rank_pct(raw.reindex(columns=symbols))
    else:
        daily_root = E.SERVING_ROOT.parent / "us_abcm_daily_r3_ohlcv_ohlc4_ex_atri"
        daily, _ = E.load_ensemble_scores(serving_root=daily_root)
        daily_rank = rank_pct(daily.reindex(index=idx, columns=symbols))
        if a.raw_mode == "daily":
            raw_rank = daily_rank
        else:  # dual: 两路径 rank 等权 (缺失一方时退化为另一方)
            raw_rank = blend([rank_pct(raw.reindex(columns=symbols)), daily_rank], (0.5, 0.5))
        print(f"  raw 成分 = {a.raw_mode}")
    parts = [raw_rank, rank_pct(load(a.short)), rank_pct(load(a.long))]
    for name, p in zip(("raw", "short", "long"), parts, strict=True):
        print(f"  {name:5s} 有效 {np.isfinite(p).mean():.1%}")
    if a.materialize:
        w = tuple(float(x) for x in a.materialize.split(","))
        assert len(w) == 3 and abs(sum(w) - 1) < 1e-6, f"权重须三项且和为 1: {w}"
        out = pd.DataFrame(blend(parts, w), index=idx, columns=symbols)
        f = out_dir / f"blend_{a.tag}.parquet"; out.to_parquet(f)
        print(f"  合成 raw {w[0]:.2f} / short {w[1]:.2f} / long {w[2]:.2f} → {f}  有效 {np.isfinite(out.to_numpy()).mean():.1%}")
        return 0

    sp_mask, _ = IDB.membership_mask(IDB.sp500_snapshots(), dates, symbols)
    masks = {"all_market": None,
             "sp500": pd.DataFrame(sp_mask, index=dates, columns=symbols).reindex(index=idx).to_numpy()}
    # 基准收益按事件日网格取一次 (所有 blend 共用)
    probe = E.simulate(raw.reindex(columns=symbols), dates, symbols, close, step=STEP)
    ev = probe["ls_nav"].index
    benches = {"all_market": IDB.index_returns("^IXIC", ev)[0],
               "sp500": IDB.index_returns("^SP500TR", ev)[0]}

    k = int(round(1 / a.step_size))
    grid = [(i / k, j / k, (k - i - j) / k) for i, j in product(range(k + 1), repeat=2)
            if i + j <= k and i / k >= a.w_raw_min - 1e-9]
    print(f"  扫描 {len(grid)} 个格点 (步长 {1/k:.2f}, w_raw ≥ {a.w_raw_min})")
    rows = []
    for w in grid:
        r = evaluate(blend(parts, w), idx, dates, symbols, close, masks, benches)
        rows.append({"w_raw": w[0], "w_short": w[1], "w_long": w[2],
                     **{f"{d}_{m}": r[d][m] for d in r for m in r[d]}})
        print(f"  raw {w[0]:.2f} short {w[1]:.2f} long {w[2]:.2f} | 全市场 {r['all_market']['excess']:+7.2%} "
              f"SR {r['all_market']['sharpe']:.2f} | S&P {r['sp500']['excess']:+7.2%} SR {r['sp500']['sharpe']:.2f} "
              f"正 {r['sp500']['pos_years']}/7", flush=True)
    df = pd.DataFrame(rows)
    df.to_parquet(out_dir / "blend_sweep.parquet")
    both = df[(df.all_market_excess > 0) & (df.sp500_excess > 0)].copy()
    both["score"] = both.all_market_excess + both.sp500_excess
    best = both.sort_values("score", ascending=False).head(8)
    print("\n两域同正、按超额之和排序前 8:")
    print(best[["w_raw", "w_short", "w_long", "all_market_excess", "sp500_excess",
                "sp500_sharpe", "sp500_pos_years"]].to_string(index=False))
    (out_dir / "blend_sweep_top.json").write_bytes(
        json.dumps(best.to_dict("records"), ensure_ascii=False, indent=2).encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

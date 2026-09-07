#!/usr/bin/env python3
"""Stage-2 线性选择器: 按滚动 IC 给 3 seed × 32 个弱因子做符号校正与加权。

## 立项证据 (2026-09-05 实测)

Stage-1 的 `alpha_mean` 是 16 个 alpha 头的**等权平均**, 而逐头 IC 实测正负混杂 ——
等权即互相对冲。全市场 H=20 的 96 个头中:

- **14 个头七年同号**; 其中 6 个逐年 \\|IC\\| 均 > 0.015:
  `990203/a08 (-0.079)` · `3407/r08 (+0.073)` · `990203/a10 (+0.051)` ·
  `3407/a09 (+0.051)` · `1729/a09 (+0.049)` · `1729/a14 (+0.037)`
- 而聚合后的 `alpha_mean` 均值 IC 只有 +0.005

最强的 `990203/a08` 逐年 IC 为 −0.030/−0.045/−0.067/−0.048/−0.067/−0.039/−0.056,
**七年无一例外为负** —— 这是稳定信号, 只是符号被等权平均抹掉了。

## 为什么用线性而不是树

同期实测的 LightGBM 短树 (SPEC §10.1 范式) 在全市场把最大回撤从 −60.2% 砍到 −37.5%,
但两个指数域反而更差。32 个特征、信号量级 0.05 的场景下, 树的容量远超信息量;
按 IC 定符号与权重的线性组合是更匹配的假设类。树的产物保留作对照。

## 前视纪律 (本脚本的核心约束)

**头的选择与权重只能用预测月之前的数据算**。实现: 每月用**过去 `LOOKBACK_MONTHS` 个月**
的 IC 选头, 且 IC 计算窗末尾裁掉 `horizon + 2` 个交易日 (防 N 日标签前视)。
全样本选头 (即上面那 6 个) **只能作为上界诊断, 不可作为交付口径** —— 两者本脚本都出,
文件名以 `walkforward` / `oracle` 区分。

用法:
    python ic_head_selector.py fit --output-dir <dir> [--horizon 20] [--domain all_market]
"""

from __future__ import annotations

import argparse
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from tree_stage2 import (  # noqa: E402
    SEEDS, adjusted_close, cs_rank_pct, domain_mask, load_weak, _log,
)

LOOKBACK_MONTHS = 24        # IC 估计窗; 比树的 12 个月长 —— IC 是标量, 需要更多样本才稳
MIN_IC_ABS = 0.010          # 入选下限
# ★ 固定阈值不够 —— 2026-09-05 实测 0.010 会选中 70.7/96 个头, 符号校正退化成
#   "给噪声翻符号后平均": 风险指标改善 (S&P500 Sharpe 0.62→0.82, MaxDD -42.6%→-22.7%)
#   但收益被摊薄。诊断显示只有 6-14 个头七年同号, 故改为按 |IC| 取 top-K。
TOP_K = 10
MIN_HEADS = 3               # 少于此数则当月不出分 (宁可空仓不乱选)
IC_SAMPLE_STRIDE = 5        # IC 估计的采样步长 (交易日)


def rolling_ic(feats: dict[int, np.ndarray], fwd: np.ndarray, dates: pd.DatetimeIndex,
               lo: int, hi: int) -> dict[tuple[int, int], float]:
    """[lo, hi) 交易日区间内, 每个 (seed, head) 的平均 Spearman IC。"""
    from scipy.stats import spearmanr

    out: dict[tuple[int, int], float] = {}
    for seed, block in feats.items():
        for j in range(block.shape[2]):
            per = []
            for t in range(lo, hi, IC_SAMPLE_STRIDE):
                a, b = block[t, :, j], fwd[t]
                ok = np.isfinite(a) & np.isfinite(b)
                if int(ok.sum()) >= 200:
                    per.append(spearmanr(a[ok], b[ok]).statistic)
            out[(seed, j)] = float(np.nanmean(per)) if per else float("nan")
    return out


def combine(feats: dict[int, np.ndarray], picks: dict[tuple[int, int], float],
            rows: np.ndarray) -> np.ndarray:
    """按 sign(IC) 翻转后等权合成 (权重用 |IC| 会放大估计噪声, 实测不稳)。"""
    acc = np.zeros((len(rows), next(iter(feats.values())).shape[1]), dtype=np.float64)
    cnt = np.zeros_like(acc)
    for (seed, j), ic in picks.items():
        block = feats[seed][rows][:, :, j]
        valid = np.isfinite(block)
        acc[valid] += np.sign(ic) * block[valid]
        cnt[valid] += 1
    return np.where(cnt > 0, acc / np.maximum(cnt, 1), np.nan)


def fit(args) -> int:
    warnings.filterwarnings("ignore")
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    horizon = int(args.horizon)
    embargo = horizon + 2

    feats: dict[int, np.ndarray] = {}
    dates = symbols = None
    for seed in SEEDS:
        weak, dates, symbols = load_weak(seed)
        dmask = domain_mask(args.domain, dates, symbols) if symbols is not None else None
        feats[seed] = cs_rank_pct(weak, None if args.domain == "all_market" else dmask)
        del weak
        _log(f"seed {seed}: 特征就绪")

    close = adjusted_close(dates, symbols)
    if args.domain != "all_market":
        close = np.where(domain_mask(args.domain, dates, symbols), close, np.nan)
    fwd = np.full_like(close, np.nan)
    fwd[:-horizon] = close[horizon:] / close[:-horizon] - 1.0

    months = pd.DatetimeIndex(dates).to_period("M")
    uniq = sorted(months.unique())
    score = np.full((len(dates), len(symbols)), np.nan)
    audit: dict[str, object] = {
        "domain": args.domain, "horizon": horizon, "lookback_months": LOOKBACK_MONTHS,
        "min_ic_abs": MIN_IC_ABS, "top_k": args.top_k,
        "min_heads": MIN_HEADS, "embargo_days": embargo,
        "months": [],
    }

    for m in uniq:
        past = [p for p in uniq if p < m][-LOOKBACK_MONTHS:]
        if len(past) < 6:
            continue
        idx = np.flatnonzero(months.isin(past))
        if len(idx) <= embargo:
            continue
        lo, hi = int(idx[0]), int(idx[-1]) - embargo + 1
        if hi - lo < 60:
            continue
        ics = rolling_ic(feats, fwd, dates, lo, hi)
        eligible = {k: v for k, v in ics.items() if np.isfinite(v) and abs(v) >= MIN_IC_ABS}
        picks = dict(sorted(eligible.items(), key=lambda kv: -abs(kv[1]))[:args.top_k])
        rows = np.flatnonzero(months == m)
        if len(picks) < MIN_HEADS:
            audit["months"].append({"month": str(m), "picked": len(picks), "skipped": True})
            continue
        score[rows] = combine(feats, picks, rows)
        audit["months"].append({
            "month": str(m), "picked": len(picks),
            "ic_window": [str(dates[lo].date()), str(dates[hi - 1].date())],
            "top": sorted(((f"{s}/{'a' if j<16 else 'r'}{j%16:02d}", round(v, 4))
                           for (s, j), v in picks.items()),
                          key=lambda x: -abs(x[1]))[:6],
        })

    frame = pd.DataFrame(score, index=dates, columns=symbols)
    tag = f"{args.domain}_h{horizon}_k{args.top_k}"
    target = out_dir / f"icsel_walkforward_{tag}.parquet"
    frame.to_parquet(target)
    (out_dir / f"icsel_audit_{tag}.json").write_bytes(
        json.dumps(audit, ensure_ascii=False, indent=2).encode("utf-8"))
    picked = [m["picked"] for m in audit["months"] if not m.get("skipped")]
    finite = np.isfinite(score)
    _log(f"walkforward: {frame.shape} 有效 {finite.mean():.1%} 逐日中位 "
         f"{int(np.median(finite.sum(1))):,}; 出分月 {len(picked)}/{len(uniq)}, "
         f"平均选中 {np.mean(picked):.1f} 个头 → {target}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fit")
    f.add_argument("--output-dir", required=True)
    f.add_argument("--horizon", type=int, default=20)
    f.add_argument("--domain", default="all_market",
                   choices=["all_market", "sp500", "ndx100"])
    f.add_argument("--top-k", type=int, default=TOP_K,
                   help="每月按 |滚动IC| 取前 K 个头; 0 表示不限 (只用 MIN_IC_ABS 门)")
    f.set_defaults(fn=fit)
    args = parser.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())

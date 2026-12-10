#!/usr/bin/env python3
"""多域多策略 · 日度净值引擎: 月末信号 / T+1 收盘建仓 / 持有期内权重随价格漂移 / 每日净值 / 换手计费。

用户 2026-09-05: "测 top20 和 top10 多域策略; 回测的可视化要求日度净值; 回测周期改为 month end"。

## 与 ensemble_group_backtest.simulate 的口径关系

同: T0 出信号、T+1 收盘成交 (P13); 组内 / 多头等权建仓; 资格 = 信号日分数有限 ∧ 建仓日收盘价有限且 >0;
    单边千 1.5 按换手计费 (首次全额买入计一次, 期末全额清算计一次); 持有期内不再平衡, 权重随价格漂移;
    期内价格缺失 (退市) 以最后有效价冻结 (即之后收益为 0), 下次调仓按冻结价清算。
异: 调仓日 = **每个自然月最后一个交易日出信号** (原为固定 20 交易日步长, 起点 = 首个分数日);
    净值 **逐交易日**计 (原只在调仓点采样), 因此 MaxDD / Sharpe 用日频 (ppy=252), 与旧报告的调仓点口径不可直接比。
    基准同样逐日: 指数用 `fmp_global_benchmark_eod_1d_close` 日线; 池内等权基准用同一引擎 (不计费)。

输出 schema 与 multi_universe_backtest.py 一致 ({key}__nav.parquet / {key}__group_nav.parquet / multi_universe.json),
图表与报告脚本直接复用。

用法:
    python multi_universe_daily.py --output-dir <dir> --score-parquet <f> --top-n 20 [--score-desc ...]
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ensemble_group_backtest as E  # noqa: E402
import index_domain_backtest as IDB  # noqa: E402
import multi_universe_backtest as MU  # noqa: E402
from gild_vs_fmp_backtest import _wide  # noqa: E402

COST = 0.0015          # 单边, P13
PPY = 252
N_GROUPS = 10


def month_end_signals(score_dates: pd.DatetimeIndex, dates: pd.DatetimeIndex) -> np.ndarray:
    """每个自然月最后一个 **有分数的交易日** 的位置 (在 pack 日期轴上); 要求 T+1 存在。"""
    s = pd.Series(np.arange(len(score_dates)), index=score_dates)
    last_in_month = s.groupby(score_dates.to_period("M")).max().to_numpy()
    sig = dates.get_indexer(score_dates[last_in_month])
    sig = sig[(sig >= 0) & (sig + 1 < len(dates))]
    return sig


def daily_paths(close: np.ndarray, weights: list[np.ndarray], entry: np.ndarray, exit_: np.ndarray,
                cost: float) -> tuple[np.ndarray, np.ndarray]:
    """给定各期建仓权重 (期 i 在 entry[i] 收盘成交, 持有到 exit[i]=entry[i+1] 收盘), 返回逐日 NAV 与逐期换手。

    价格缺失前向冻结; 期内权重随价格漂移; 换手 = |w_new − w_old_drifted|_1, 费 = cost × 换手, 在成交日扣。
    NAV 轴 = dates[entry[0] : exit[-1]+1], 第 0 天 (建仓日) 净值 = 1 − cost×换手_0。
    """
    T = exit_[-1] - entry[0] + 1
    nav = np.empty(T); nav[:] = np.nan
    turn = np.zeros(len(entry) + 1)
    level = 1.0
    prev_drift = None
    for i, (ep, xp) in enumerate(zip(entry, exit_, strict=True)):
        w = weights[i]                                  # (N,) 建仓权重, 和 ≤ 1 (余为现金)
        turn[i] = np.abs(w - prev_drift).sum() if prev_drift is not None else w.sum()
        level *= (1.0 - cost * turn[i])
        px = close[ep:xp + 1]                           # (L, N) 含建仓日与清算日
        p = pd.DataFrame(px).ffill().to_numpy()         # 期内缺价冻结
        base = p[0]
        ok = np.isfinite(base) & (base > 0) & (w > 0)
        ratio = np.ones_like(px)
        ratio[:, ok] = p[:, ok] / base[ok]
        vals = w[None, :] * ratio                       # (L, N)
        gross = (1.0 - w.sum()) + vals.sum(axis=1)      # 现金 + 持仓
        seg = level * gross                             # 建仓日 = level
        a = ep - entry[0]
        nav[a:a + len(seg)] = seg                       # 清算日会被下一期建仓日覆盖 (同一天, 先算成交前净值)
        level = seg[-1]
        prev_drift = vals[-1] / gross[-1] if gross[-1] > 0 else np.zeros_like(w)
    turn[-1] = np.abs(prev_drift).sum() if prev_drift is not None else 0.0
    nav[-1] *= (1.0 - cost * turn[-1])                  # 期末全额清算 (与 E.simulate 一致)
    return nav, turn


def select_weights(scores: pd.DataFrame, mask: np.ndarray, dates: pd.DatetimeIndex, close: np.ndarray,
                   sig: np.ndarray, ent: np.ndarray, top_n: int, n_groups: int
                   ) -> tuple[list[np.ndarray], list[list[np.ndarray]], list[np.ndarray], list[int]]:
    """逐期: 多头 Top-N 权重, n_groups 组权重 (G01 低分→Gn 高分), 池内等权权重, 可用只数。"""
    N = close.shape[1]
    long_w, group_w, eqw_w, elig = [], [], [], []
    for sp, ep in zip(sig, ent, strict=True):
        s = scores.loc[dates[sp]].to_numpy(dtype="float64")
        ok = np.isfinite(s) & mask[sp] & np.isfinite(close[ep]) & (close[ep] > 0)
        idx = np.flatnonzero(ok); elig.append(len(idx))
        lw = np.zeros(N); gw = [np.zeros(N) for _ in range(n_groups)]; ew = np.zeros(N)
        if len(idx) >= max(top_n, n_groups):
            order = idx[np.argsort(s[idx], kind="stable")]
            lw[order[-top_n:]] = 1.0 / top_n
            for g, members in enumerate(np.array_split(order, n_groups)):
                if len(members):
                    gw[g][members] = 1.0 / len(members)
        pool = np.flatnonzero(mask[sp] & np.isfinite(close[ep]) & (close[ep] > 0))
        if len(pool):
            ew[pool] = 1.0 / len(pool)
        long_w.append(lw); group_w.append(gw); eqw_w.append(ew)
    return long_w, group_w, eqw_w, elig


def bench_daily_nav(ticker: str, axis: pd.DatetimeIndex) -> pd.Series:
    frame = _wide(IDB.BENCH_MATRIX)
    if ticker not in frame.columns:
        raise SystemExit(f"{IDB.BENCH_MATRIX} 无 {ticker}")
    s = frame[ticker].dropna().reindex(axis, method="ffill")
    return s / s.iloc[0]


def main() -> int:
    warnings.filterwarnings("ignore")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--score-parquet", required=True)
    ap.add_argument("--top-n", type=int, default=20)
    ap.add_argument("--score-desc", default=None)
    ap.add_argument("--universes", default=None, help="逗号分隔, 只跑这些池 (缺省全部 7 个)")
    a = ap.parse_args()
    out_dir = Path(a.output_dir); out_dir.mkdir(parents=True, exist_ok=True)

    import torch

    pack = torch.load(E.PACK_PATH, map_location="cpu", weights_only=False)
    dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize()
    symbols = np.asarray(pack["symbols"]).astype(str)
    close = (_wide(E.MDL_CLOSE).reindex(index=dates, columns=symbols).to_numpy(dtype="float64")
             * _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols).to_numpy(dtype="float64"))
    scores = pd.read_parquet(a.score_parquet)
    scores.index = pd.DatetimeIndex(pd.to_datetime(scores.index)).normalize()
    scores = scores.reindex(columns=symbols)

    sig = month_end_signals(pd.DatetimeIndex(scores.index), dates)
    ent = sig + 1
    ext = np.r_[ent[1:], min(ent[-1] + 1, len(dates) - 1) if ent[-1] + 1 < len(dates) else len(dates) - 1]
    # 最后一期: 持有到分数末日之后的最后一个可用交易日 (pack 轴末端)
    last_close_ok = np.flatnonzero(np.isfinite(close).any(axis=1))[-1]
    ext[-1] = max(ent[-1] + 1, min(last_close_ok, len(dates) - 1))
    keep = ext > ent
    sig, ent, ext = sig[keep], ent[keep], ext[keep]
    axis = dates[ent[0]:ext[-1] + 1]
    print(f"月末信号 {len(sig)} 期: 首信号 {dates[sig[0]].date()} → 首建仓 {dates[ent[0]].date()}, 末清算 {dates[ext[-1]].date()}, 日轴 {len(axis)} 天")

    masks = MU.build_masks(dates, symbols)
    payload = {"config": {"n_groups": N_GROUPS, "top_n": a.top_n, "step": "month_end",
                          "rebalance_desc": "月末信号 · T+1 收盘建仓 · 日度净值",
                          "engine": "multi_universe_daily", "cost_single_side": COST,
                          "score": a.score_parquet, "style_pct": MU.STYLE_PCT, "score_desc": a.score_desc},
               "universes": {}}
    keys = a.universes.split(",") if a.universes else list(MU.UNIVERSES)
    for key in keys:
        cfg = MU.UNIVERSES[key]
        mask, audit = masks[key]
        lw, gw, ew, elig = select_weights(scores, mask, dates, close, sig, ent, a.top_n, N_GROUPS)
        long_nav, long_turn = daily_paths(close, lw, ent, ext, COST)
        group_nav = np.column_stack([daily_paths(close, [g[k] for g in gw], ent, ext, COST)[0] for k in range(N_GROUPS)])
        eqw_nav, _ = daily_paths(close, ew, ent, ext, 0.0)
        long_nav = pd.Series(long_nav, index=axis); eqw_nav = pd.Series(eqw_nav, index=axis)
        if cfg["bench"]:
            b_nav = bench_daily_nav(cfg["bench"], axis); b_info = {"ticker": cfg["bench"], "freq": "daily"}
        else:
            b_nav = eqw_nav.copy(); b_info = {"ticker": "EQW", "note": "池内等权买入持有 (月末重构), 不计费, 日度"}
        long_ret, b_ret, eqw_ret = long_nav.pct_change(), b_nav.pct_change(), eqw_nav.pct_change()
        rel = long_nav / b_nav
        yearly = {}
        for y, g in long_ret.dropna().groupby(long_ret.dropna().index.year):
            n = (1 + g).cumprod(); b = b_ret.reindex(g.index).fillna(0.0)
            yearly[str(y)] = {"long": float(n.iloc[-1] - 1), "bench": float((1 + b).prod() - 1),
                              "excess": float(n.iloc[-1] - 1 - ((1 + b).prod() - 1)),
                              "max_drawdown": float((n / n.cummax() - 1).min())}
        entry = {
            **{k: cfg[k] for k in ("label", "bench", "bench_label", "rule")},
            "membership": audit, "eligible_median": float(np.median(elig)),
            "benchmark_info": b_info,
            "long": MU.stats(long_nav, long_ret, PPY), "bench_stats": MU.stats(b_nav, b_ret, PPY),
            "eqw_stats": MU.stats(eqw_nav, eqw_ret, PPY),
            "turnover_mean_per_rebalance": float(np.mean(long_turn[1:-1])) if len(long_turn) > 2 else float("nan"),
            "yearly": yearly,
            "group_total_return": [float(group_nav[-1, k] - 1) for k in range(N_GROUPS)],
        }
        payload["universes"][key] = entry
        pd.DataFrame({"long_nav": long_nav, "bench_nav": b_nav, "relative_nav": rel, "eqw_nav": eqw_nav}).to_parquet(out_dir / f"{key}__nav.parquet")
        pd.DataFrame(group_nav, index=axis, columns=[f"G{k+1:02d}" for k in range(N_GROUPS)]).to_parquet(out_dir / f"{key}__group_nav.parquet")
        L, B = entry["long"], entry["bench_stats"]
        pos = sum(1 for r in yearly.values() if r["excess"] > 0)
        print(f"[{cfg['label']:<18}] 成分中位 {audit.get('median_members_per_day', '?'):>5}  "
              f"Top{a.top_n} {L['ann_return']:+7.2%} SR {L['sharpe']:.2f} DD {L['max_drawdown']:+.1%} 换手 {entry['turnover_mean_per_rebalance']:.2f}  |  "
              f"基准 {B['ann_return']:+7.2%} DD {B['max_drawdown']:+.1%}  超额 {L['ann_return']-B['ann_return']:+7.2%}  正 {pos}/{len(yearly)}")
    (out_dir / "multi_universe.json").write_bytes(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
    print(f"\n写出 {out_dir}/multi_universe.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

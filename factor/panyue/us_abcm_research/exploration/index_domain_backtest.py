#!/usr/bin/env python3
"""指数域内的多头表现: S&P 500 与 NASDAQ-100, 各自对标本域全收益指数。

用户 2026-09-05: "标普域内回测多头应该和 sp500 指数比较; 再来个纳斯达克域内回测,
和纳斯达克指数比较"。

## 基准必须用**全收益**指数

策略净值用复权价 (含分红) 计算, 拿价格指数比会系统性高估超额:
`^GSPC` 年化 +13.81% vs `^SP500TR` +15.52% —— 差 1.7 个百分点全是股息。
故本脚本一律对标 TR 口径:

| 域 | 成分来源 | 基准 |
|---|---|---|
| S&P 500 | `us_sp500_constituent.members` 941 份历史快照 (PIT) | `^SP500TR` |
| NASDAQ-100 | 当前 102 只 + `us_nasdaq100_constituent_change` 444 条进出事件回滚 | `^XNDX` |

另附**域内等权**作第二基准 —— 它回答"从域内挑 30 只 vs 等权买下全域", 是纯选股能力的
度量; TR 指数则是市值加权口径, 回答"能否跑赢可买的被动产品"。两者都要看:
S&P 500 实测等权 +12.63%/年 而 TR 指数 +15.52%/年, 差 2.9 个百分点是大盘股集中度贡献,
不是选股能力。

## PIT 成分重建

- **S&P 500**: `members` 列本身就是每个变更日的全量快照, 取 `snapshot_date <= T` 的最近一份。
- **NASDAQ-100**: 只有当前快照 + 进出事件, 故从今天回滚 ——
  `members_before(D) = members_after(D) - {当日加入} + {当日剔除}`。

## ticker → chain_id

走 `gild_vs_fmp_backtest.ticker_to_chain_intervals()` 的 1201 历史区间 + `_norm_ticker`,
且**按日期做区间匹配** (同一 ticker 可对多条链: 退市复用 / 借壳)。

用法:
    python index_domain_backtest.py --output-dir <dir>
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ensemble_group_backtest as E  # noqa: E402
from gild_vs_fmp_backtest import _wide, ticker_to_chain_intervals  # noqa: E402
from matrix.gild.us_eq_stock_universe import _norm_ticker  # noqa: E402

BENCH_MATRIX = "fmp_global_benchmark_eod_1d_close"
DOMAINS = {
    # all_market 无成分限制, 基准取纳斯达克综合 (可投资域最接近的宽基)
    "all_market": {"label": "全市场", "bench": "^IXIC", "bench_label": "^IXIC 纳斯达克综合"},
    "sp500": {"label": "S&P 500", "bench": "^SP500TR", "bench_label": "S&P 500 全收益"},
    "ndx100": {"label": "NASDAQ-100", "bench": "^XNDX", "bench_label": "NASDAQ-100 全收益"},
}


def _raw(dataset: str) -> pd.DataFrame:
    files = sorted(glob.glob(f".data/raw/fmp/{dataset}/*.parquet"))
    if not files:
        raise SystemExit(f"缺 raw: .data/raw/fmp/{dataset}")
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def sp500_snapshots() -> pd.Series:
    raw = _raw("us_sp500_constituent")
    hist = raw[raw.date.notna() & raw.members.notna()].copy()
    hist["date"] = pd.to_datetime(hist.date, errors="coerce")
    hist = hist.dropna(subset=["date"]).sort_values("date")
    return pd.Series(
        [frozenset(_norm_ticker(t) for t in str(m).split(",") if t.strip())
         for m in hist.members],
        index=pd.DatetimeIndex(hist.date.values),
    ).groupby(level=0).last()


def ndx100_snapshots() -> pd.Series:
    """从当前成分回滚出历史快照。"""
    current = frozenset(_norm_ticker(s) for s in _raw("us_nasdaq100_constituent").symbol.dropna())
    events = _raw("us_nasdaq100_constituent_change").copy()
    events["date"] = pd.to_datetime(events.date, errors="coerce")
    events = events.dropna(subset=["date"]).sort_values("date", ascending=False)

    members = set(current)
    out: dict[pd.Timestamp, frozenset] = {pd.Timestamp.today().normalize(): frozenset(members)}
    for day, group in events.groupby("date", sort=False):
        # 该日之前的成分 = 该日之后的成分 - 当日加入 + 当日剔除
        for record in group.itertuples(index=False):
            added = _norm_ticker(record.symbol) if pd.notna(record.symbol) else ""
            removed = _norm_ticker(record.removedTicker) if pd.notna(record.removedTicker) else ""
            if added:
                members.discard(added)
            if removed:
                members.add(removed)
        out[pd.Timestamp(day)] = frozenset(members)
    return pd.Series(out).sort_index()


def membership_mask(snaps: pd.Series, dates: pd.DatetimeIndex,
                    symbols: np.ndarray) -> tuple[np.ndarray, dict]:
    mapping = ticker_to_chain_intervals()
    position = {c: i for i, c in enumerate(map(str, symbols))}
    by_ticker: dict[str, list[tuple[str, pd.Timestamp, pd.Timestamp]]] = {}
    for record in mapping.itertuples(index=False):
        by_ticker.setdefault(str(record.tk), []).append(
            (record.chain_id, pd.Timestamp(record.start), pd.Timestamp(record.end))
        )
    mask = np.zeros((len(dates), len(symbols)), dtype=bool)
    snap_dates = snaps.index.to_numpy("datetime64[ns]")
    unmatched: set[str] = set()
    for i, day in enumerate(dates):
        j = int(np.searchsorted(snap_dates, np.datetime64(day), "right")) - 1
        if j < 0:
            continue
        for ticker in snaps.iloc[j]:
            hit = False
            for chain, lo, hi in by_ticker.get(ticker, ()):
                if lo <= day <= hi and chain in position:
                    mask[i, position[chain]] = True
                    hit = True
            if not hit:
                unmatched.add(ticker)
    return mask, {
        "snapshots": int(len(snaps)),
        "range": [str(snaps.index[0].date()), str(snaps.index[-1].date())],
        "median_members_per_day": int(np.median(mask.sum(axis=1))),
        "unmatched_tickers": len(unmatched),
        "unmatched_sample": sorted(unmatched)[:12],
    }


def index_returns(ticker: str, event_dates: pd.DatetimeIndex) -> tuple[pd.Series, dict]:
    """指数在各 event_date 之间的区间收益 (与策略同 rebalance 网格)。"""
    frame = _wide(BENCH_MATRIX)
    if ticker not in frame.columns:
        raise SystemExit(f"{BENCH_MATRIX} 无 {ticker}")
    series = frame[ticker].dropna()
    aligned = series.reindex(event_dates, method="ffill")
    return aligned.pct_change(), {
        "ticker": ticker,
        "range": [str(series.index[0].date()), str(series.index[-1].date())],
        "truncated": bool(event_dates[-1] > series.index[-1]),
        "ffill_events": int((~event_dates.isin(series.index)).sum()),
    }


def equal_weight_returns(mask: np.ndarray, close: np.ndarray, dates: pd.DatetimeIndex,
                         entry: np.ndarray, exit_: np.ndarray,
                         signal: np.ndarray) -> pd.Series:
    """域内等权买入持有 (不计费; 作为纯选股能力的对照基准)。"""
    out, idx = [], []
    for k in range(len(entry)):
        ok = (mask[signal[k]] & np.isfinite(close[entry[k]]) & (close[entry[k]] > 0)
              & np.isfinite(close[exit_[k]]))
        members = np.flatnonzero(ok)
        idx.append(dates[entry[k]])
        out.append(float(np.mean(close[exit_[k], members] / close[entry[k], members] - 1.0))
                   if len(members) >= 30 else np.nan)
    return pd.Series(out, index=pd.DatetimeIndex(idx)).dropna()


def stats(nav: pd.Series, returns: pd.Series, ppy: float) -> dict:
    returns = returns.dropna()
    return {
        "total_return": float(nav.iloc[-1] - 1.0),
        "ann_return": float(nav.iloc[-1] ** (ppy / max(len(returns), 1)) - 1.0)
        if nav.iloc[-1] > 0 else float("nan"),
        "ann_vol": float(returns.std() * np.sqrt(ppy)),
        # 算术 Sharpe —— ensemble_group_backtest 的 `年化/波动` 在强复利下虚高
        "sharpe": float(returns.mean() / returns.std() * np.sqrt(ppy))
        if returns.std() > 0 else float("nan"),
        "max_drawdown": float((nav / nav.cummax() - 1.0).min()),
        "win_rate": float((returns > 0).mean()),
    }


def main() -> int:
    warnings.filterwarnings("ignore")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--step", type=int, default=5)
    parser.add_argument("--score-parquet", default="",
                        help="外部分数面板 (日 × chain_id); 缺省用 Stage-1 的 3 seed alpha 均值")
    parser.add_argument("--tag", default="stage1", help="产物文件名后缀")
    args = parser.parse_args()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    import torch

    pack = torch.load(E.PACK_PATH, map_location="cpu", weights_only=False)
    dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize()
    symbols = np.asarray(pack["symbols"]).astype(str)
    close = (
        _wide(E.MDL_CLOSE).reindex(index=dates, columns=symbols).to_numpy(dtype="float64")
        * _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols).to_numpy(dtype="float64")
    )
    if args.score_parquet:
        scores = pd.read_parquet(args.score_parquet)
        scores.index = pd.DatetimeIndex(pd.to_datetime(scores.index)).normalize()
        scores = scores.reindex(columns=symbols)
        score_meta = {"source": args.score_parquet, "shape": list(scores.shape)}
        print(f"外部分数面板: {scores.shape} "
              f"{scores.index[0].date()} → {scores.index[-1].date()} "
              f"有效 {float(np.isfinite(scores.to_numpy()).mean()):.1%}")
    else:
        scores, score_meta = E.load_ensemble_scores()

    # 与 E.simulate 同一套 rebalance 网格
    score_dates = pd.DatetimeIndex(pd.to_datetime(scores.index)).normalize()
    signal = dates.get_indexer(score_dates)[::args.step]
    signal = signal[signal + 1 < len(dates)]
    entry = signal + 1
    exit_ = np.r_[entry[1:], len(dates) - 1]
    keep = exit_ > entry
    signal, entry, exit_ = signal[keep], entry[keep], exit_[keep]

    snapshot_builders = {"sp500": sp500_snapshots, "ndx100": ndx100_snapshots}
    full = np.ones((len(dates), len(symbols)), dtype=bool)
    payload = {"score_meta": score_meta, "step": args.step, "domains": {}}

    for key, cfg in DOMAINS.items():
        if key == "all_market":
            mask = full
            audit = {"snapshots": 0, "range": ["-", "-"],
                     "median_members_per_day": int(len(symbols)),
                     "unmatched_tickers": 0, "unmatched_sample": []}
        else:
            mask, audit = membership_mask(snapshot_builders[key](), dates, symbols)
        used = scores.where(
            pd.DataFrame(mask, index=dates, columns=symbols).reindex(index=scores.index).to_numpy()
        )
        result = E.simulate(used, dates, symbols, close, step=args.step)
        ppy = result["periods_per_year"]
        event_dates = result["ls_nav"].index

        bench_ret, bench_info = index_returns(cfg["bench"], event_dates)
        bench_nav = (1.0 + bench_ret.fillna(0.0)).cumprod()
        eqw_ret = equal_weight_returns(mask, close, dates, entry, exit_, signal)
        eqw_nav = (1.0 + eqw_ret).cumprod()

        long_nav, long_ret = result["ls_nav"]["long"], result["ls_returns"]["long"]
        entry_out = {
            "label": cfg["label"], "bench_label": cfg["bench_label"],
            "eligible_median": float(result["eligible"].median()),
            "membership": audit, "benchmark": bench_info,
            "long": stats(long_nav, long_ret, ppy),
            "bench": stats(bench_nav, bench_ret, ppy),
            "eqw": stats(eqw_nav, eqw_ret, ppy),
            "group_total_return": [float(result["group_nav"][c].iloc[-1] - 1.0)
                                   for c in result["group_nav"].columns],
            "nav": {
                "long": {str(k.date()): float(v) for k, v in long_nav.items()},
                "bench": {str(k.date()): float(v) for k, v in bench_nav.items()},
                "eqw": {str(k.date()): float(v) for k, v in eqw_nav.items()},
            },
        }
        yearly = {}
        for year, grp in long_ret.groupby(long_ret.index.year):
            nav = (1.0 + grp).cumprod()
            b = bench_ret.reindex(grp.index).fillna(0.0)
            q = eqw_ret.reindex(grp.index).fillna(0.0)
            yearly[str(year)] = {
                "long": float(nav.iloc[-1] - 1.0),
                "bench": float((1.0 + b).prod() - 1.0),
                "eqw": float((1.0 + q).prod() - 1.0),
                "excess_vs_bench": float(nav.iloc[-1] - 1.0 - ((1.0 + b).prod() - 1.0)),
                "excess_vs_eqw": float(nav.iloc[-1] - 1.0 - ((1.0 + q).prod() - 1.0)),
                "max_drawdown": float((nav / nav.cummax() - 1.0).min()),
                "sharpe": float(grp.mean() / grp.std() * np.sqrt(ppy))
                if grp.std() > 0 else float("nan"),
            }
        entry_out["yearly"] = yearly
        payload["domains"][key] = entry_out

        L, B, Q = entry_out["long"], entry_out["bench"], entry_out["eqw"]
        print(f"[{cfg['label']:11s}] 成分中位 {audit['median_members_per_day']:>4}  "
              f"可选池 {entry_out['eligible_median']:.0f}")
        print(f"    多头        年化 {L['ann_return']:+7.2%}  Sharpe {L['sharpe']:5.2f}  "
              f"MaxDD {L['max_drawdown']:+7.2%}")
        print(f"    {cfg['bench_label']:11s} 年化 {B['ann_return']:+7.2%}  Sharpe {B['sharpe']:5.2f}  "
              f"MaxDD {B['max_drawdown']:+7.2%}   → 超额 {L['ann_return']-B['ann_return']:+.2%}")
        print(f"    域内等权     年化 {Q['ann_return']:+7.2%}  Sharpe {Q['sharpe']:5.2f}  "
              f"MaxDD {Q['max_drawdown']:+7.2%}   → 超额 {L['ann_return']-Q['ann_return']:+.2%}")

    target = out_dir / f"index_domains_{args.tag}.json"
    target.write_bytes(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
    print(f"\n写出 {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

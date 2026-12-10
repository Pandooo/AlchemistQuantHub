#!/usr/bin/env python3
"""同一份 5-seed ensemble 因子, 换价格源 (gild vs FMP) 的回测对比。

回答用户 2026-09-04 的提问: "如果使用 gild 数据 + 现有因子做回测是否结果会有不同?"

**只换价格源, 别的一概不动** —— 直接复用 `ensemble_group_backtest.simulate`,
所以 T0 出信号 / T+1 收盘建仓 / 单边 0.0015 / 20 分组 / 多空各固定 30 只 / 逐年口径
全部与既有回测逐字一致。因子值 (score) 也是同一份, 未重算。

## 价格源

| | FMP (基线) | gild (新) |
|---|---|---|
| 名义价 | `fmp_us_acs_eod_mdl_1d_close` | `gild_us_eq_stock_1d_close` |
| 复权 | `..._total_return_adj_factor` (全收益) | `gild_us_eq_stock_1d_adj_factor` (前复权/原始) |
| 身份轴 | ticker | chain_id → 经血缘桥翻回 ticker |

★ 两者**复权口径不同**: FMP 是全收益 (含股息再投), gild 前复权同样含分红调整,
但两家对分红的处理细节与生效日可能不一致 —— 故净值绝对值不可逐点比对, 应看
**结构性差异** (极端收益、分组单调性、多空方向) 而非小数点。

## ticker → chain_id 映射

lineage 表的 ticker 是 basicinfo 的**当前** secucode, 直接匹配只有 87.96% 命中
(ABC 已改名 COR 之类的历史票全丢)。故走 `us_eq_stock_universe.resolve_ticker_intervals`
的 1201 历史区间 + `_norm_ticker` 归一 (剥离 `^A` / `.WD` / `!AA` 类别后缀),
命中率 99.67% (7,019/7,042), 未命中 23 个仅占 score 有效格 0.065%。

用法:
    python gild_vs_fmp_backtest.py --output-dir <dir> [--modes hold_short,hold_long]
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
from matrix.gild.us_eq_stock_universe import (  # noqa: E402
    _norm_ticker,
    resolve_ticker_intervals,
    resolve_universe,
)

GILD_CLOSE = "gild_us_eq_stock_1d_close"
GILD_FACTOR = "gild_us_eq_stock_1d_adj_factor"
LINEAGE = "gild_us_eq_stock_chain_lineage"
RAW = Path(".data/raw/gild")


def _read_raw(dataset: str) -> pd.DataFrame:
    files = sorted((RAW / dataset).glob("*.parquet"))
    if not files:
        raise SystemExit(f"缺 raw: {RAW / dataset}")
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def _wide(name: str) -> pd.DataFrame:
    from quant_core.data.matrix import MatrixAdapter

    frame = MatrixAdapter().get_matrix(name)
    if isinstance(frame.index, pd.MultiIndex):
        frame.index = frame.index.get_level_values("biz_date")
    return frame.sort_index()


def ticker_to_chain_intervals() -> pd.DataFrame:
    """(ticker, start, end) → chain_id, 用 1201 历史区间而非当前 secucode。"""
    lineage_dir = Path(".data/matrix") / LINEAGE
    lineage = pd.concat(
        [pd.read_parquet(f) for f in sorted(lineage_dir.glob("*.parquet"))],
        ignore_index=True,
    )
    innercode_to_chain = lineage.set_index("innercode").chain_id

    universe = resolve_universe(_read_raw("us_eq_stock_basicinfo"),
                               _read_raw("us_eq_stock_secu_changes"))
    intervals = resolve_ticker_intervals(universe, _read_raw("us_eq_stock_secu_changes"))
    intervals["tk"] = intervals.ticker.map(_norm_ticker)
    intervals["chain_id"] = intervals.innercode.map(innercode_to_chain)
    intervals = intervals.dropna(subset=["chain_id"])

    # 当前 secucode 兜底: 1201 只在发生过代码变更时才有区间, 从未改名的票不在其中
    fallback = lineage.assign(tk=lineage.ticker.map(_norm_ticker))[
        ["tk", "start", "end", "chain_id"]
    ]
    return pd.concat(
        [intervals[["tk", "start", "end", "chain_id"]], fallback], ignore_index=True
    ).dropna(subset=["tk", "chain_id"])


def build_gild_close(dates: pd.DatetimeIndex, symbols: np.ndarray) -> tuple[np.ndarray, dict]:
    """gild 复权价落到 (dates × ticker) 轴。"""
    nominal = _wide(GILD_CLOSE)
    factor = _wide(GILD_FACTOR)
    adjusted = (nominal * factor).reindex(index=dates)

    mapping = ticker_to_chain_intervals()
    wanted = set(map(str, symbols))
    mapping = mapping[mapping.tk.isin(wanted)]

    position = {ticker: i for i, ticker in enumerate(map(str, symbols))}
    out = np.full((len(dates), len(symbols)), np.nan)
    date_values = dates.to_numpy("datetime64[ns]")
    chain_position = {c: i for i, c in enumerate(adjusted.columns)}
    values = adjusted.to_numpy(dtype="float64")

    filled, skipped = 0, 0
    for record in mapping.itertuples(index=False):
        col_out = position.get(str(record.tk))
        col_in = chain_position.get(record.chain_id)
        if col_out is None or col_in is None:
            skipped += 1
            continue
        lo = int(np.searchsorted(date_values, np.datetime64(pd.Timestamp(record.start)), "left"))
        hi = int(np.searchsorted(date_values, np.datetime64(pd.Timestamp(record.end)), "right"))
        if hi <= lo:
            continue
        block = values[lo:hi, col_in]
        target = out[lo:hi, col_out]
        # 同 ticker 多条链落在同一区间时, 先到先得 —— 只填当前还是 NaN 的格子,
        # 避免后来的链把已解析的价格覆盖掉 (撞码票的两条链本就不该互相覆盖)。
        take = np.isnan(target) & np.isfinite(block)
        target[take] = block[take]
        filled += int(take.sum())

    covered = np.isfinite(out).any(axis=0).sum()
    return out, {
        "mapped_intervals": int(len(mapping)),
        "skipped_intervals": int(skipped),
        "filled_cells": int(filled),
        "covered_symbols": int(covered),
        "total_symbols": int(len(symbols)),
    }


LEGS = ("long", "short", "long_short", "group_long", "group_short")


def summarize(result: dict, periods_per_year: float) -> dict:
    """逐腿的总收益 / 年化 / Sharpe / 最大回撤。"""
    navs = result["ls_nav"]
    returns_all = result["ls_returns"]
    out: dict[str, dict] = {}
    for leg in LEGS:
        nav, returns = navs[leg], returns_all[leg].dropna()
        total = float(nav.iloc[-1] - 1.0)          # nav 起于 (1+r0), 非 1.0
        out[leg] = {
            "total_return": total,
            "annual": float(
                (nav.iloc[-1]) ** (periods_per_year / max(len(returns), 1)) - 1.0
            ) if nav.iloc[-1] > 0 else float("nan"),
            "sharpe": float(returns.mean() / returns.std() * np.sqrt(periods_per_year))
            if returns.std() > 0 else float("nan"),
            "max_drawdown": float((nav / nav.cummax() - 1.0).min()),
            "went_negative": bool((nav <= 0).any()),
        }
    group_nav = result["group_nav"]
    out["_groups"] = {
        col: float(group_nav[col].iloc[-1] - 1.0) for col in group_nav.columns
    }
    return out


def main() -> int:
    warnings.filterwarnings("ignore")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--modes", default="hold_short,hold_long")
    args = parser.parse_args()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    import torch

    pack = torch.load(E.PACK_PATH, map_location="cpu", weights_only=False)
    dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize()
    symbols = np.asarray(pack["symbols"]).astype(str)

    fmp_close = (
        _wide(E.MDL_CLOSE).reindex(index=dates, columns=symbols).to_numpy(dtype="float64")
        * _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols).to_numpy(dtype="float64")
    )
    gild_close, gild_meta = build_gild_close(dates, symbols)
    print(f"gild 价格覆盖: {gild_meta['covered_symbols']:,}/{gild_meta['total_symbols']:,} 标的, "
          f"{gild_meta['filled_cells']:,} 格")
    both = np.isfinite(fmp_close) & np.isfinite(gild_close)
    print(f"两源共同有效 {int(both.sum()):,} 格; "
          f"仅 FMP {int((np.isfinite(fmp_close) & ~np.isfinite(gild_close)).sum()):,}, "
          f"仅 gild {int((np.isfinite(gild_close) & ~np.isfinite(fmp_close)).sum()):,}")

    scores, score_meta = E.load_ensemble_scores()
    if not pd.Index(scores.columns.astype(str)).equals(pd.Index(symbols)):
        raise SystemExit("score 与 pack 的 symbol 轴不一致")

    payload = {"score_meta": score_meta, "gild_mapping": gild_meta, "modes": {}}
    for mode in [m.strip() for m in args.modes.split(",")]:
        step = E.MODE_STEPS[mode]
        entry: dict = {}
        # 三组: FMP 剔 6 只 (既有基线) / gild 剔同样 6 只 (同口径) / gild 不剔 (看是否还需要剔)
        for label, close, excluded in (
            ("fmp_excl6", fmp_close, E.EXCLUDE_SYMBOLS),
            ("gild_excl6", gild_close, E.EXCLUDE_SYMBOLS),
            ("gild_full", gild_close, ()),
        ):
            used = scores.copy()
            dropped = [s for s in excluded if s in used.columns]
            if dropped:
                used[dropped] = np.nan
            result = E.simulate(used, dates, symbols, close, step=step)
            _, bench_info = E.load_benchmark(result["ls_nav"].index)
            metrics = summarize(result, result["periods_per_year"])
            entry[label] = {
                "excluded": list(dropped),
                "periods_per_year": result["periods_per_year"],
                "eligible_median": float(result["eligible"].median()),
                "metrics": metrics,
                "nav": {
                    leg: {
                        str(k.date()): float(v)
                        for k, v in result["ls_nav"][leg].items()
                    }
                    for leg in LEGS
                },
                "benchmark": bench_info,
            }
            print(f"  [{mode}/{label}] 多头 {metrics['long']['total_return']:+.2%} | "
                  f"空头 {metrics['short']['total_return']:+.2%} | "
                  f"多空 {metrics['long_short']['total_return']:+.2%} "
                  f"(Sharpe {metrics['long_short']['sharpe']:.2f}, "
                  f"MaxDD {metrics['long_short']['max_drawdown']:.2%}) "
                  f"可选池中位 {entry[label]['eligible_median']:.0f}")
        payload["modes"][mode] = entry

    target = out_dir / "gild_vs_fmp.json"
    target.write_bytes(
        json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    )
    print(f"\n写出 {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

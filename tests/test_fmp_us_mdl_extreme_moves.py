"""FMP 美股可建模池: 复权后日度极端波动排查。

复权价在**消费层**算 (SPEC 0.3.37 "matrix 不做业务的事情"):

    adj_close = fmp_us_acs_eod_mdl_1d_close x fmp_us_acs_eod_mdl_1d_total_return_adj_factor
    r_t = adj_close_t / adj_close_{t-1} - 1

两种用法:

* pytest 门 —— 断言池层不含超过物理上限的日收益, 供回归使用::

      .venv/bin/pytest tests/test_fmp_us_mdl_extreme_moves.py

* 独立排查报告 —— 给人逐条核查异常标的与异常时间区间::

      .venv/bin/python tests/test_fmp_us_mdl_extreme_moves.py --out <dir>

报告含四张表: ① 单日收益排行 ② 按标的聚合的异常次数 ③ 按日期聚合的异常次数
(同日多标的聚簇 = 疑似 provider 批量脏数据) ④ 按标的的连续异常区间。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MX_OPEN = "fmp_us_acs_eod_mdl_1d_open"
MX_HIGH = "fmp_us_acs_eod_mdl_1d_high"
MX_LOW = "fmp_us_acs_eod_mdl_1d_low"
MX_CLOSE = "fmp_us_acs_eod_mdl_1d_close"
MX_FACTOR = "fmp_us_acs_eod_mdl_1d_total_return_adj_factor"
MX_ACTIVE = "fmp_us_acs_eod_mdl_1d_is_active"

# 真实股票单日收益的物理上限: 生物科技二元事件 (FDA/临床) 顶到 +500~800%,
# meme 挤空同量级。matrix 层已把 |r| > +1000% 的 bar 置空 (自建全收益因子的
# MAX_DAILY_TOTAL_RETURN), 所以池层理应一条都不剩。
HARD_CAP = 10.0            # +1000%
# 报告阈值: 低于硬上限但仍值得人工核查的量级
REVIEW_UP = 1.00           # +100%
REVIEW_DOWN = -0.70        # -70%
# 连续异常区间: 窗口内异常日达到该比例即标记
RANGE_WINDOW = 20
RANGE_MIN_HITS = 3


def _load_wide(name: str) -> pd.DataFrame:
    from quant_core.data.adapter import MatrixAdapter

    frame = MatrixAdapter(ROOT / ".data" / "matrix").get_matrix(name)
    if isinstance(frame.index, pd.MultiIndex):
        idx = pd.to_datetime(frame.index.get_level_values(0))
        frame = frame.copy()
        frame.index = idx
        frame = frame[~frame.index.duplicated(keep="last")]
    frame.index = pd.to_datetime(frame.index)
    return frame.sort_index()


def compute_returns() -> tuple[pd.DataFrame, pd.DataFrame]:
    """返回 (复权价, 日收益) —— 均为 [date x symbol] 宽表。"""
    close = _load_wide(MX_CLOSE)
    factor = _load_wide(MX_FACTOR).reindex(index=close.index, columns=close.columns)
    if list(factor.columns) != list(close.columns) or not factor.index.equals(close.index):
        raise AssertionError("池层价格与复权因子不同轴, 契约被破坏")

    adjusted = close.to_numpy(dtype="float64") * factor.to_numpy(dtype="float64")
    step = np.full(adjusted.shape, np.nan)
    step[1:] = adjusted[1:] / adjusted[:-1] - 1.0
    return (
        pd.DataFrame(adjusted, index=close.index, columns=close.columns),
        pd.DataFrame(step, index=close.index, columns=close.columns),
    )


def _long_extremes(returns: pd.DataFrame, threshold_up: float, threshold_down: float) -> pd.DataFrame:
    values = returns.to_numpy(dtype="float64")
    mask = np.isfinite(values) & ((values > threshold_up) | (values < threshold_down))
    rows, cols = np.nonzero(mask)
    if rows.size == 0:
        return pd.DataFrame(columns=["date", "symbol", "ret"])
    return pd.DataFrame(
        {
            "date": returns.index[rows],
            "symbol": returns.columns[cols],
            "ret": values[rows, cols],
        }
    ).sort_values("ret", key=lambda s: s.abs(), ascending=False, ignore_index=True)


def _consecutive_ranges(returns: pd.DataFrame, extremes: pd.DataFrame) -> pd.DataFrame:
    """按标的找「窗口内异常日聚簇」的时间区间。"""
    if extremes.empty:
        return pd.DataFrame(columns=["symbol", "start", "end", "hits", "max_abs_ret"])
    out = []
    for symbol, group in extremes.groupby("symbol", sort=False):
        dates = pd.DatetimeIndex(sorted(group["date"].unique()))
        positions = returns.index.get_indexer(dates)
        start = 0
        while start < len(positions):
            end = start
            while (
                end + 1 < len(positions)
                and positions[end + 1] - positions[start] < RANGE_WINDOW
            ):
                end += 1
            hits = end - start + 1
            if hits >= RANGE_MIN_HITS:
                window = group[group["date"].isin(dates[start : end + 1])]
                out.append(
                    {
                        "symbol": symbol,
                        "start": dates[start].date().isoformat(),
                        "end": dates[end].date().isoformat(),
                        "hits": hits,
                        "max_abs_ret": float(window["ret"].abs().max()),
                    }
                )
            start = end + 1
    if not out:
        return pd.DataFrame(columns=["symbol", "start", "end", "hits", "max_abs_ret"])
    return pd.DataFrame(out).sort_values(
        ["hits", "max_abs_ret"], ascending=False, ignore_index=True
    )


def build_report(out_dir: Path) -> dict[str, object]:
    adjusted, returns = compute_returns()
    active = _load_wide(MX_ACTIVE).reindex(index=returns.index, columns=returns.columns)
    close = _load_wide(MX_CLOSE)

    finite = np.isfinite(returns.to_numpy(dtype="float64"))
    observed = int(finite.sum())
    flat = returns.to_numpy(dtype="float64")[finite]

    over_cap = _long_extremes(returns, HARD_CAP, -1.0)
    review = _long_extremes(returns, REVIEW_UP, REVIEW_DOWN)

    # 每条异常补上下文 + OHLC 分解, 供人判断是真行情还是数据错。
    #
    # 判据: **尺度重标**是开盘即跳到新水平、盘中振幅极小 (BHAT 2022-08-18 跳空
    # +884% 而盘中 -3.1%; 该日名义价 0.0194→0.185 ≈ 一次未登记的 1:10 缩股);
    # **真实事件**是盘中拉升 (GLSI 2020-12-09 跳空 +209% 后盘中再 +255%, 最高冲到
    # 开盘价 9.8 倍)。
    # ★ 该判据**不足以定论** —— 真实消息跳空同样开盘即跳 (ICPT 2014-01-09 NASH
    #   数据: 跳空 +220% 盘中仅 +19%), 需外部行情源交叉验证。
    if not review.empty:
        opens, highs, lows = _load_wide(MX_OPEN), _load_wide(MX_HIGH), _load_wide(MX_LOW)
        ctx = []
        for row in review.itertuples(index=False):
            pos = returns.index.get_loc(row.date)
            col = close.columns.get_loc(row.symbol)
            prev_close = float(close.iat[pos - 1, col])
            o = float(opens.iat[pos, col])
            h = float(highs.iat[pos, col])
            low = float(lows.iat[pos, col])
            c = float(close.iat[pos, col])
            gap = (o / prev_close - 1.0) if prev_close else float("nan")
            intraday = (c / o - 1.0) if o else float("nan")
            span = ((h - low) / o) if o else float("nan")
            ctx.append(
                {
                    "adj_prev": float(adjusted.iat[pos - 1, adjusted.columns.get_loc(row.symbol)]),
                    "adj_now": float(adjusted.iat[pos, adjusted.columns.get_loc(row.symbol)]),
                    "nominal_prev": prev_close,
                    "nominal_open": o,
                    "nominal_high": h,
                    "nominal_low": low,
                    "nominal_close": c,
                    "gap": gap,
                    "intraday": intraday,
                    "hl_span": span,
                    # 仅作线索, 非定论: 开盘跳空主导且盘中几乎无波动
                    "looks_rescaled": bool(
                        np.isfinite(gap) and np.isfinite(span)
                        and abs(gap) > 1.0 and span < 0.25
                    ),
                }
            )
        review = pd.concat([review, pd.DataFrame(ctx)], axis=1)

    by_symbol = (
        review.groupby("symbol")
        .agg(hits=("ret", "size"), max_abs_ret=("ret", lambda s: float(s.abs().max())))
        .sort_values(["hits", "max_abs_ret"], ascending=False)
        .reset_index()
        if not review.empty
        else pd.DataFrame(columns=["symbol", "hits", "max_abs_ret"])
    )
    by_date = (
        review.groupby(review["date"].dt.date)
        .agg(hits=("ret", "size"), max_abs_ret=("ret", lambda s: float(s.abs().max())))
        .sort_values(["hits", "max_abs_ret"], ascending=False)
        .reset_index()
        .rename(columns={"date": "date"})
        if not review.empty
        else pd.DataFrame(columns=["date", "hits", "max_abs_ret"])
    )
    ranges = _consecutive_ranges(returns, review)

    summary = {
        "matrix_close": MX_CLOSE,
        "matrix_factor": MX_FACTOR,
        "shape": list(returns.shape),
        "date_range": [str(returns.index[0].date()), str(returns.index[-1].date())],
        "return_observations": observed,
        "support_stock_days": int((active.to_numpy(dtype="float64") > 0.5).sum()),
        "std": float(np.nanstd(flat)) if observed else float("nan"),
        "max": float(np.nanmax(flat)) if observed else float("nan"),
        "min": float(np.nanmin(flat)) if observed else float("nan"),
        "over_hard_cap": int(len(over_cap)),
        "review_rows": int(len(review)),
        "review_symbols": int(by_symbol.shape[0]),
        "clustered_ranges": int(ranges.shape[0]),
        "looks_rescaled": int(review["looks_rescaled"].sum()) if "looks_rescaled" in review else 0,
        "thresholds": {
            "hard_cap": HARD_CAP,
            "review_up": REVIEW_UP,
            "review_down": REVIEW_DOWN,
            "range_window": RANGE_WINDOW,
            "range_min_hits": RANGE_MIN_HITS,
        },
    }
    for name, quantile in [("q0.01%", 0.0001), ("q1%", 0.01), ("q50%", 0.5), ("q99%", 0.99), ("q99.99%", 0.9999)]:
        summary[name] = float(np.nanquantile(flat, quantile)) if observed else float("nan")

    out_dir.mkdir(parents=True, exist_ok=True)
    review.to_csv(out_dir / "extreme_moves.csv", index=False)
    by_symbol.to_csv(out_dir / "extreme_by_symbol.csv", index=False)
    by_date.to_csv(out_dir / "extreme_by_date.csv", index=False)
    ranges.to_csv(out_dir / "extreme_ranges.csv", index=False)
    (out_dir / "summary.json").write_text(
        __import__("json").dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "summary": summary,
        "review": review,
        "by_symbol": by_symbol,
        "by_date": by_date,
        "ranges": ranges,
        "over_cap": over_cap,
    }


def test_no_return_over_hard_cap() -> None:
    """池层不得含 |r| > +1000% 的日收益 —— matrix 层已置空, 出现即回归。"""
    _, returns = compute_returns()
    over = _long_extremes(returns, HARD_CAP, -1.0)
    assert over.empty, f"池层出现超硬上限日收益 {len(over)} 条: {over.head(10).to_dict('records')}"


def test_axes_consistent() -> None:
    """价格 / 复权因子 / 支持区间掩码三者必须同 columns 同 index。"""
    close = _load_wide(MX_CLOSE)
    for name in (MX_FACTOR, MX_ACTIVE):
        other = _load_wide(name)
        assert list(other.columns) == list(close.columns), f"{name} columns 与 {MX_CLOSE} 不一致"
        assert other.index.equals(close.index), f"{name} index 与 {MX_CLOSE} 不一致"


def main() -> int:
    parser = argparse.ArgumentParser(description="池层复权后日度极端波动排查")
    parser.add_argument("--out", default="logs/dq_reports/us_mdl_extreme_moves")
    parser.add_argument("--top", type=int, default=40, help="终端打印前 N 行")
    args = parser.parse_args()

    result = build_report(Path(args.out))
    s = result["summary"]
    print(f"矩阵      {s['matrix_close']} x {s['matrix_factor']}")
    print(f"形状      {s['shape'][0]} x {s['shape'][1]}   {s['date_range'][0]} → {s['date_range'][1]}")
    print(f"收益观测  {s['return_observations']:,}   支持区间 stock-days {s['support_stock_days']:,}")
    print(f"std       {s['std']:.4f}   max {s['max']:+.2%}   min {s['min']:+.2%}")
    print(f"分位      q0.01%={s['q0.01%']:+.2%}  q1%={s['q1%']:+.2%}  q50%={s['q50%']:+.2%}  "
          f"q99%={s['q99%']:+.2%}  q99.99%={s['q99.99%']:+.2%}")
    print(f"超硬上限 (|r|>{HARD_CAP*100:.0f}%)  {s['over_hard_cap']}   "
          f"待核查 (>+{REVIEW_UP*100:.0f}% 或 <{REVIEW_DOWN*100:.0f}%) {s['review_rows']:,} 条 / "
          f"{s['review_symbols']:,} 只   聚簇区间 {s['clustered_ranges']}")
    print(f"疑似尺度重标 (跳空主导 + 盘中振幅 <25%)  {s['looks_rescaled']:,} 条 "
          f"— 仅线索, 真实消息跳空同形态, 需外部源定论")

    review = result["review"]
    if not review.empty:
        print(f"\n── 单日收益排行 (前 {args.top}) ──")
        head = review.head(args.top).copy()
        head["date"] = head["date"].dt.date
        head["ret"] = head["ret"].map(lambda v: f"{v:+.2%}")
        for col in ("gap", "intraday", "hl_span"):
            if col in head.columns:
                head[col] = head[col].map(lambda v: f"{v:+.1%}" if pd.notna(v) else "-")
        head = head.drop(columns=[c for c in ("nominal_prev","nominal_high","nominal_low","adj_prev","adj_now") if c in head.columns])
        for col in ("nominal_open", "nominal_close"):
            if col in head.columns:
                head[col] = head[col].map(lambda v: f"{v:.4g}")
        print(head.to_string(index=False))

        print(f"\n── 异常次数最多的标的 (前 20) ──")
        print(result["by_symbol"].head(20).to_string(index=False))

        print(f"\n── 异常聚簇的日期 (前 20; 同日多标的 = 疑似批量脏数据) ──")
        print(result["by_date"].head(20).to_string(index=False))

        ranges = result["ranges"]
        if not ranges.empty:
            print(f"\n── 连续异常时间区间 (前 25) ──")
            print(ranges.head(25).to_string(index=False))

    print(f"\n报告已写入 {Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

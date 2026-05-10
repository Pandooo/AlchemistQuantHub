"""
pre_backtest.py — 回测前处理模板
职责: 策略信号 → WeightFrame → RQAlphaPlusRunner → 标准化输出
生成方式: agent 复制此模板到 rounds/r{N}/, 仅需定制标 [CUSTOMIZE] 的函数和配置

== 禁止从头自写 ==
此模板包含标准化的引擎调用和输出保存逻辑, agent 不得绕过。
只需填充 [CUSTOMIZE] 标记的函数 + 顶部配置常量。

== 因子策略自动跑多头+空头+多空三腿 ==
signal_to_weights 返回 long_weights + short_weights,
main() 自动跑三次引擎生成 _nav_table.csv 含 long_cost/short_cost/ls_cost。

输入: 策略 exploration 代码产出的信号 + .cache/ 市场数据
输出: _nav_table.csv (含多空列), _trade_log.csv, position_weights.parquet,
      benchmark_nav.csv, _backtest_config.json, factor.parquet(因子策略)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve()
while not (ROOT / "quant_core").exists():
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from quant_core.factor.ops.engine.unified import RQAlphaPlusRunner
from quant_core.factor.ops.engine.unified.contracts import AssetUniverse, WeightFrame
from quant_core.factor.ops.engine.unified.cost_models import SimpleBpsCost

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# [CUSTOMIZE] 配置常量 — agent 从 SPEC §4 提取并填入
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

ROUND_DIR = Path(__file__).resolve().parent
STRATEGY_DIR = ROUND_DIR.parents[1]  # strategy/research/{user}/{name}/

STRATEGY_NAME = ""             # [CUSTOMIZE] 策略英文名
STRATEGY_TYPE = "factor"       # [CUSTOMIZE] "factor" | "timing" | "hybrid"
BACKTEST_START = "2010-01-01"  # [CUSTOMIZE] SPEC §4 回测起始日
BACKTEST_END = "2024-12-31"    # [CUSTOMIZE] SPEC §4 回测结束日
BENCHMARK_CODE = "000985.CSI"  # [CUSTOMIZE] SPEC §4 基准代码
REBALANCE_FREQ = "1mo"         # [CUSTOMIZE] "1d"/"1w"/"1mo" (引擎 freq 参数)
FEE_BPS = 5                    # [CUSTOMIZE] SPEC 单边手续费 bps
N_GROUPS = 10                  # [CUSTOMIZE] 分组数 (因子策略用)
IS_END = None                  # [CUSTOMIZE] IS 期结束日期, 如 "2022-11-01" (可选)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# [CUSTOMIZE] 数据加载函数 — agent 必须填充实现
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def load_signals() -> pd.DataFrame:
    """
    [CUSTOMIZE] 加载策略信号。

    Returns: DataFrame, index=date(DatetimeIndex), columns=symbols, values=signal/factor

    典型实现:
        sys.path.insert(0, str(STRATEGY_DIR / "exploration"))
        from signals import compute_signal
        return compute_signal(...)
    """
    # agent 替换此处
    pass


def signal_to_weights(
    signals: pd.DataFrame,
) -> dict:
    """
    [CUSTOMIZE] 将信号转换为目标权重。

    Returns: dict 包含以下键:
      "long_weights":    DataFrame (index=rebalance_date, columns=symbols, values=weight)
      "rebalance_dates": DatetimeIndex
      "short_weights":   DataFrame 或 None (因子策略应返回空头权重)

    ★ 因子策略必须同时返回 long_weights 和 short_weights ★
    long = top 组等权, short = bottom 组等权

    典型实现 (因子策略, N分组取首尾):
        ranked = signals.rank(axis=1, pct=True)
        long_mask = ranked >= (1 - 1/N_GROUPS)  # top 组
        short_mask = ranked <= (1/N_GROUPS)      # bottom 组
        long_w = long_mask.astype(float).div(long_mask.sum(axis=1), axis=0).fillna(0)
        short_w = short_mask.astype(float).div(short_mask.sum(axis=1), axis=0).fillna(0)
        return {"long_weights": long_w, "short_weights": short_w, "rebalance_dates": signals.index}

    典型实现 (择时策略, 无空头):
        weights = signals.applymap(lambda x: 1.0 if x > threshold else 0.0)
        return {"long_weights": weights, "short_weights": None, "rebalance_dates": signals.index}
    """
    # agent 替换此处
    pass


def load_market_data() -> tuple[pd.DataFrame, pd.Series]:
    """
    [CUSTOMIZE] 加载回测所需价格数据。

    Returns:
      prices:           DataFrame, index=date(DatetimeIndex), columns=symbols, values=close
      benchmark_prices: Series, index=date — ★ 必须返回, 不可为 None ★

    典型实现:
        prices = pd.read_parquet(".cache/gild/cn_eq_stock_quote_1d/close.parquet")
        bm = pd.read_parquet(".cache/gild/cn_eq_index_quote/close.parquet")["000985.CSI"]
        return prices, bm
    """
    # agent 替换此处
    pass


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 引擎调用辅助 (禁止修改)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def _run_engine(weights_df: pd.DataFrame, rebalance_dates, prices: pd.DataFrame,
                benchmark_prices: pd.Series | None) -> object:
    """跑一次 RQAlphaPlusRunner, 返回 NavFrame。"""
    symbols = weights_df.columns.tolist()
    wf = WeightFrame(
        target_weights=weights_df,
        rebalance_dates=rebalance_dates,
        asset_universe=AssetUniverse.from_codes(symbols),
        max_leverage=1.0,
    )
    wf.validate(strict=True)
    engine = RQAlphaPlusRunner(cost_model=SimpleBpsCost(bps=FEE_BPS))
    return engine.run(weight_frame=wf, prices=prices,
                      benchmark_prices=benchmark_prices, freq=REBALANCE_FREQ)


def _nav_to_series(nav_frame, normalize: bool = True) -> pd.Series:
    """从 NavFrame 提取净值序列。"""
    tbl = nav_frame.nav_table()
    col = "nav" if "nav" in tbl.columns else tbl.columns[0]
    s = tbl[col].astype(float)
    if normalize and s.iloc[0] != 0:
        s = s / s.iloc[0]
    return s


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 主流程 — 禁止修改
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def main():
    # ── A-1: 加载信号 ──
    signals = load_signals()
    if signals is None or signals.empty:
        raise RuntimeError("load_signals() 未实现或返回空 — agent 必须填充 [CUSTOMIZE] 函数")

    # ── A-2: 信号→权重 ──
    result = signal_to_weights(signals)
    if result is None:
        raise RuntimeError("signal_to_weights() 未实现 — agent 必须填充 [CUSTOMIZE] 函数")
    long_weights = result["long_weights"]
    short_weights = result.get("short_weights")
    rebalance_dates = result["rebalance_dates"]

    # ── A-3: 加载市场数据 ──
    market = load_market_data()
    if market is None:
        raise RuntimeError("load_market_data() 未实现 — agent 必须填充 [CUSTOMIZE] 函数")
    prices, benchmark_prices = market
    if benchmark_prices is None:
        raise RuntimeError("load_market_data() 必须返回 benchmark_prices, 不可为 None")

    # ━━ 跑引擎: 多头 (必须) ━━
    print(f"  Running long leg ... (shape={long_weights.shape})")
    nav_long = _run_engine(long_weights, rebalance_dates, prices, benchmark_prices)
    long_nav_series = _nav_to_series(nav_long)

    # ━━ 跑引擎: 空头 (因子策略必须, 择时策略可选) ━━
    short_nav_series = None
    ls_nav_series = None
    if short_weights is not None and not short_weights.empty:
        print(f"  Running short leg ... (shape={short_weights.shape})")
        nav_short = _run_engine(short_weights, rebalance_dates, prices, benchmark_prices)
        short_nav_series = _nav_to_series(nav_short)

        # 多空 = 多头 / 空头 (做多头组 + 做空尾组)
        common_idx = long_nav_series.index.intersection(short_nav_series.index)
        ls_nav_series = (long_nav_series.reindex(common_idx) / short_nav_series.reindex(common_idx))
        ls_nav_series = ls_nav_series / ls_nav_series.iloc[0]

    # ━━ 保存 _nav_table.csv (含多空列) ━━
    nav_table = pd.DataFrame(index=long_nav_series.index)
    nav_table.index.name = "date"

    # 从引擎原始输出获取含费/不含费
    long_tbl = nav_long.nav_table()
    nav_table["nav"] = long_tbl["nav"] if "nav" in long_tbl.columns else long_tbl.iloc[:, 0]
    nav_table["long_cost"] = long_nav_series
    if "ret" in long_tbl.columns:
        nav_table["ret"] = long_tbl["ret"]

    if short_nav_series is not None:
        nav_table["short_cost"] = short_nav_series.reindex(nav_table.index)
    if ls_nav_series is not None:
        nav_table["ls_cost"] = ls_nav_series.reindex(nav_table.index)

    nav_table.to_csv(ROUND_DIR / "_nav_table.csv")
    print(f"  _nav_table.csv saved: columns={list(nav_table.columns)}")

    # ━━ 保存 trade_log ━━
    nav_long.trade_log().to_csv(ROUND_DIR / "_trade_log.csv")

    # ━━ 保存持仓权重 ━━
    long_weights.to_parquet(ROUND_DIR / "position_weights.parquet")

    # ━━ 保存基准净值 (必须, 不在条件分支里) ━━
    bm_nav = (benchmark_prices / benchmark_prices.iloc[0]).round(6)
    pd.DataFrame({
        "date": bm_nav.index.strftime("%Y-%m-%d"),
        "benchmark_code": BENCHMARK_CODE,
        "nav": bm_nav.values,
    }).to_csv(ROUND_DIR / "benchmark_nav.csv", index=False)
    print(f"  benchmark_nav.csv saved: {BENCHMARK_CODE}")

    # ━━ 因子策略: 保存因子值 ━━
    if STRATEGY_TYPE == "factor":
        signals.to_parquet(ROUND_DIR / "factor.parquet")

    # ━━ 保存回测配置 (post_backtest.py 读取) ━━
    config = {
        "strategy_name": STRATEGY_NAME,
        "strategy_type": STRATEGY_TYPE,
        "backtest_start": BACKTEST_START,
        "backtest_end": BACKTEST_END,
        "benchmark_code": BENCHMARK_CODE,
        "rebalance_freq": REBALANCE_FREQ,
        "fee_bps": FEE_BPS,
        "n_groups": N_GROUPS,
        "is_end": IS_END,
        "has_short": short_nav_series is not None,
    }
    with open(ROUND_DIR / "_backtest_config.json", "w") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)

    print(f"pre_backtest 完成: {ROUND_DIR}")
    print(f"  Long final NAV:  {long_nav_series.iloc[-1]:.4f}")
    if short_nav_series is not None:
        print(f"  Short final NAV: {short_nav_series.iloc[-1]:.4f}")
        print(f"  L/S final NAV:   {ls_nav_series.iloc[-1]:.4f}")
    print(f"  区间: {BACKTEST_START} ~ {BACKTEST_END}")


if __name__ == "__main__":
    main()

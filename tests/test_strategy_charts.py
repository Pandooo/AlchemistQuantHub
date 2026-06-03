from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.strategy import (
    BacktestResult,
    NavFrame,
    render_strategy_backtest_charts,
    render_strategy_backtest_charts_from_files,
)


def _sample_result() -> BacktestResult:
    dates = pd.bdate_range("2024-01-02", periods=90)
    ret = pd.Series(0.001 + 0.01 * np.sin(np.arange(len(dates)) / 6.0), index=dates)
    nav = (1 + ret).cumprod()
    bench = (1 + pd.Series(0.0006 + 0.006 * np.cos(np.arange(len(dates)) / 8.0), index=dates)).cumprod()
    portfolio = pd.DataFrame(
        {
            "cash": np.linspace(200_000, 120_000, len(dates)),
            "market_value": np.linspace(800_000, 1_050_000, len(dates)),
            "total_value": nav * 1_000_000,
            "unit_net_value": nav,
        },
        index=dates,
    )
    trade_dates = dates[::7]
    trades = pd.DataFrame(
        {
            "datetime": trade_dates,
            "trading_datetime": trade_dates,
            "order_book_id": ["000001.XSHE"] * len(trade_dates),
            "side": ["BUY" if i % 2 == 0 else "SELL" for i in range(len(trade_dates))],
            "last_quantity": np.arange(1, len(trade_dates) + 1) * 100,
            "last_price": np.linspace(10.0, 12.0, len(trade_dates)),
            "transaction_cost": np.linspace(1.0, 2.0, len(trade_dates)),
        }
    )
    positions = pd.concat(
        [
            pd.DataFrame(
                {
                    "order_book_id": ["000001.XSHE", "000002.XSHE", "600000.XSHG"],
                    "market_value": [300_000 + i * 500, 250_000 + i * 300, 200_000 + i * 200],
                },
                index=[date, date, date],
            )
            for i, date in enumerate(dates[::5])
        ]
    )
    return BacktestResult(
        nav=NavFrame(nav=nav, benchmark_nav=bench),
        portfolio=portfolio,
        trades=trades,
        positions=positions,
        summary={
            "strategy_name": "SAMPLE_STRATEGY",
            "total_returns": float(nav.iloc[-1] / nav.iloc[0] - 1),
            "annualized_returns": 0.12,
            "excess_annual_returns": 0.04,
            "sharpe": 1.2,
            "information_ratio": 0.6,
            "max_drawdown": -0.08,
            "turnover": 3.5,
            "win_rate": 0.55,
        },
    )


def test_strategy_charts_render_standard_outputs(tmp_path: Path) -> None:
    paths = render_strategy_backtest_charts(_sample_result(), tmp_path)
    expected = {
        "nav.png",
        "long_nav.png",
        "drawdown.png",
        "annual_heatmap.png",
        "annual_table_actual.png",
        "rolling_metrics.png",
        "portfolio_exposure.png",
        "trade_activity.png",
        "position_count.png",
        "summary_snapshot.png",
    }
    produced = {path.name for path in paths.values()}
    assert expected.issubset(produced)
    for name in expected:
        path = tmp_path / "charts" / name
        assert path.exists()
        assert path.stat().st_size > 0


def test_strategy_charts_rebuild_from_files(tmp_path: Path) -> None:
    result = _sample_result()
    nav = result.nav.nav
    pd.DataFrame({"date": nav.index, "unit_net_value": nav.values}).to_csv(tmp_path / "nav.csv", index=False)
    bench = result.nav.benchmark_nav
    pd.DataFrame({"date": bench.index, "benchmark_nav": bench.values}).to_csv(tmp_path / "benchmark_nav.csv", index=False)
    result.portfolio.to_parquet(tmp_path / "portfolio.parquet")
    result.trades.to_csv(tmp_path / "trades.csv", index=False)
    result.positions.to_parquet(tmp_path / "positions.parquet")
    (tmp_path / "summary.json").write_text('{"strategy_name": "SAMPLE_STRATEGY", "sharpe": 1.2}', encoding="utf-8")

    paths = render_strategy_backtest_charts_from_files(tmp_path)

    assert "long_nav" in paths
    assert (tmp_path / "charts" / "long_nav.png").exists()
    assert (tmp_path / "charts" / "portfolio_exposure.png").exists()

from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from quant_core.factor import charts as charts_mod
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest
from quant_core.factor.charts import render_score_backtest_charts


def _sample_panel() -> tuple[pd.DataFrame, pd.DataFrame]:
    dates = pd.bdate_range("2024-01-02", periods=40)
    symbols = [f"S{i:02d}" for i in range(9)]
    base_score = np.tile(np.arange(len(symbols), dtype=float), (len(dates), 1))
    score = pd.DataFrame(base_score, index=dates, columns=symbols)
    drift = np.linspace(0.0005, 0.003, len(symbols))
    daily = np.ones((len(dates), len(symbols))) * (1.0 + drift.reshape(1, -1))
    close = pd.DataFrame(
        100.0 * np.cumprod(daily, axis=0),
        index=dates,
        columns=symbols,
    )
    return score, close


def test_run_score_backtest_writes_standard_outputs(tmp_path: Path) -> None:
    score, close = _sample_panel()
    universe = pd.DataFrame(True, index=score.index, columns=score.columns)
    tradeable = pd.DataFrame(True, index=close.index, columns=close.columns)
    params = FactorScoreBacktestParams(
        rebalance_period=5,
        n_groups=3,
        universe="all_market",
        start="2024-01-02",
        end="2024-02-20",
        entry_lag=1,
        fuzzy_rebalance_start=True,
        standardize="rank_pct",
        winsorize_sigma=3.0,
    )

    score_path = tmp_path / "score.parquet"
    score.to_parquet(score_path)
    output = run_score_backtest(
        score_path,
        tmp_path,
        params,
        close=close,
        target_universe=universe,
        tradeable=tradeable,
    )

    required = {
        "summary.parquet",
        "summary_by_year.parquet",
        "group_nav.parquet",
        "long_nav.parquet",
        "long_short_returns.parquet",
        "start_offset_long_nav.parquet",
        "ic_series.parquet",
        "cumulative_ic.parquet",
        "coverage.parquet",
        "drawdown.parquet",
        "barra_correlation.parquet",
        "autocorrelation.parquet",
        "group_summary.parquet",
        "params.json",
        "warnings.json",
    }
    produced = {p.name for p in tmp_path.iterdir()}
    assert required.issubset(produced)
    assert not any(name.startswith("low_frequency_") for name in produced)
    assert not any(name.startswith("forward_returns_") for name in produced)
    assert {"long_nav", "benchmark_nav", "long_relative_nav", "long_short_nav"}.issubset(
        output.long_nav.columns
    )
    assert output.start_offset_long_nav.shape[1] >= 2
    assert "long_annualized_return" in output.summary.columns
    assert "long_annualized_return" not in output.summary_by_year.columns
    assert "target_coverage" in output.coverage.columns
    assert "ic_5d" in output.ic_series.columns
    assert "annualized_return" in output.group_summary.columns

    expected_charts = {
        "long_nav.png",
        "short_nav.png",
        "long_short_nav.png",
        "cumulative_ic.png",
        "groups_nav.png",
        "annual_table_actual.png",
        "annual_table_diff.png",
        "annual_heatmap.png",
        "funnel.png",
        "factor_distribution.png",
        "autocorrelation.png",
    }
    removed_charts = {
        "ic_cum_ic.png",
        "long_excess_drawdown.png",
        "long_benchmark_excess_nav.png",
        "group_nav_bar.png",
        "groups_cum.png",
        "group_return_bar.png",
        "coverage.png",
        "coverage_series.png",
        "summary_by_year.png",
    }
    produced_charts = {p.name for p in (tmp_path / "charts").glob("*.png")}
    assert expected_charts.issubset(produced_charts)
    assert produced_charts.isdisjoint(removed_charts)
    for name in removed_charts:
        (tmp_path / "charts" / name).write_bytes(b"stale")
    charts = render_score_backtest_charts(tmp_path)
    produced_charts = {p.name for p in (tmp_path / "charts").glob("*.png")}
    assert produced_charts.isdisjoint(removed_charts)
    assert "long_nav" in charts
    assert "autocorrelation" in charts
    assert {"coverage", "coverage_series", "ic_cum_ic", "long_benchmark_excess_nav"}.isdisjoint(charts)


def test_backtest_params_expose_user_help() -> None:
    help_map = FactorScoreBacktestParams.param_help()
    assert "收益评价窗口" in help_map["rebalance_period"]
    assert "行业分类体系" in help_map["industry_scheme"]
    assert "偏股混合基金指数" in help_map["benchmark"]


def test_groups_nav_chart_keeps_cumulative_bar_panel(tmp_path: Path, monkeypatch) -> None:
    dates = pd.bdate_range("2024-01-02", periods=5)
    group_nav = pd.DataFrame(
        {
            "G1": [1.0, 1.01, 1.02, 1.03, 1.04],
            "G2": [1.0, 1.00, 1.03, 1.05, 1.08],
            "G3": [1.0, 0.99, 1.01, 1.04, 1.09],
        },
        index=dates,
    )
    captured: dict[str, int] = {}

    def fake_savefig(fig: Figure, *args, **kwargs) -> None:
        captured["axes"] = len(fig.axes)
        captured["line_count"] = len(fig.axes[0].lines)
        captured["bar_count"] = len(fig.axes[1].patches)

    monkeypatch.setattr(Figure, "savefig", fake_savefig)

    charts_mod._plot_groups_nav(group_nav, tmp_path / "groups_nav.png", "TEST")

    assert captured == {"axes": 2, "line_count": 3, "bar_count": 3}

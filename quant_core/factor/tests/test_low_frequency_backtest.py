import pandas as pd

from quant_core.factor.low_frequency_backtest import (
    benchmark_returns_from_valid_scores,
    compute_low_frequency_backtest,
)


def test_low_frequency_backtest_writes_standard_nav_metrics() -> None:
    idx = pd.to_datetime(["2020-01-03", "2020-01-17", "2020-01-31"])
    group_returns = pd.DataFrame({0: [0.00, -0.01, 0.02], 1: [0.02, 0.01, 0.03]}, index=idx)
    scores = pd.DataFrame({"A": [1.0, 2.0, 3.0], "B": [0.5, 1.5, 2.5]}, index=idx)
    forward = pd.DataFrame({"A": [0.02, 0.01, 0.03], "B": [0.00, -0.01, 0.02]}, index=idx)

    result = compute_low_frequency_backtest(
        group_returns,
        horizon=10,
        factor_values=scores,
        forward_returns=forward,
        entry_lag=1,
    )

    assert list(result.nav.columns) == [
        "long_nav",
        "benchmark_nav",
        "long_excess_nav",
        "long_short_nav",
    ]
    assert "long_excess_drawdown" in result.drawdown.columns
    assert len(result.group_summary) == 2
    assert result.metrics["entry_lag"] == 1


def test_benchmark_uses_only_valid_score_and_return_pairs() -> None:
    idx = pd.to_datetime(["2020-01-03", "2020-01-17"])
    scores = pd.DataFrame({"A": [1.0, None], "B": [2.0, 3.0]}, index=idx)
    forward = pd.DataFrame({"A": [0.10, 0.20], "B": [0.00, 0.04]}, index=idx)

    benchmark = benchmark_returns_from_valid_scores(scores, forward)

    assert benchmark.iloc[0] == 0.05
    assert benchmark.iloc[1] == 0.04

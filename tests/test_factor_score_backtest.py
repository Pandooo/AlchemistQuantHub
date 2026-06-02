from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from quant_core.factor import charts as charts_mod
from quant_core.factor.backtest import (
    FactorScoreBacktestParams,
    compute_cross_factor_pairwise_correlations,
    normalize_score_backtest_output_items,
    run_score_backtest,
    score_backtest_outputs_require_price,
    summarize_cross_factor_pairwise_windows,
)
from quant_core.factor.charts import render_score_backtest_charts
from quant_core.factor.runner import FactorRunner
from data.pipeline.sources.factor_standard.pipeline import (
    FactorBacktestSpec,
    FactorStandardPipeline,
    _DEFAULT_CLOSE_FIELD,
    _FACTOR_PAIRWISE_CORR_DIRNAME,
    _normalized_modes,
    _normalized_periods,
    _normalized_pools,
)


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


def test_factor_close_defaults_use_ricequant() -> None:
    assert FactorRunner().close_field == "ricequant_cn_eq_stock_quote_1d_close"
    assert _DEFAULT_CLOSE_FIELD == "ricequant_cn_eq_stock_quote_1d_close"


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
        close_field=None,
        adj_factor_field=None,
        min_listing_days=None,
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
        barra_factors={"beta": score * 0.5},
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
        "barra_regression.parquet",
        "autocorrelation.parquet",
        "group_summary.parquet",
        "long_method_summary.parquet",
        "period_labels.parquet",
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
    assert {"group_top_long_nav", "top50_long_nav", "top100_long_nav"}.issubset(output.long_nav.columns)
    assert output.start_offset_long_nav.shape[1] >= 2
    assert "long_annualized_return" in output.summary.columns
    assert "long_annualized_return" not in output.summary_by_year.columns
    assert "target_coverage" in output.coverage.columns
    assert "ic_5d" in output.ic_series.columns
    assert "annualized_return" in output.group_summary.columns
    assert set(output.long_method_summary["long_method"]) == {"group_top", "top50", "top100"}
    assert {"cumulative_return", "relative_return", "sharpe", "calmar"}.issubset(
        output.period_labels.columns
    )
    assert "group_top__beta" in output.barra_correlation.columns
    assert "top50__beta__beta" in output.barra_regression.columns
    assert "barra_corr_beta" in output.period_labels.columns
    assert "barra_beta_beta" in output.period_labels.columns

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


def test_run_score_backtest_can_write_only_barra_regression_without_prices(tmp_path: Path) -> None:
    score, _close = _sample_panel()
    growth = score.copy()
    quality_pattern = np.tile(np.array([0.0, 1.0, 2.0], dtype=float), 3)
    quality = pd.DataFrame(
        np.tile(quality_pattern, (len(score.index), 1)),
        index=score.index,
        columns=score.columns,
    )
    params = FactorScoreBacktestParams(
        rebalance_period=5,
        n_groups=3,
        universe="all_market",
        start="2024-01-02",
        end="2024-02-20",
        entry_lag=1,
        fuzzy_rebalance_start=False,
        standardize="rank_pct",
        winsorize_sigma=3.0,
        close_field=None,
        adj_factor_field=None,
        min_listing_days=None,
        exclude_st=False,
        exclude_suspended=False,
        exclude_untradeable=False,
        output_items="barra_regression",
    )

    output = run_score_backtest(
        score,
        tmp_path,
        params,
        barra_factors={"growth": growth, "quality": quality},
    )

    produced = {p.name for p in tmp_path.iterdir()}
    assert "barra_regression.parquet" in produced
    assert "summary.parquet" not in produced
    assert "long_nav.parquet" not in produced
    assert "ic_series.parquet" not in produced
    assert "charts" not in produced
    assert output.summary.empty
    assert output.long_nav.empty
    assert "top50__beta__growth" in output.barra_regression.columns
    assert output.barra_regression["top50__beta__growth"].notna().any()


def test_score_backtest_output_selection_aliases() -> None:
    assert normalize_score_backtest_output_items("style") == (
        "barra_correlation",
        "barra_regression",
    )
    assert not score_backtest_outputs_require_price("barra_regression")
    assert score_backtest_outputs_require_price("summary")


def test_cross_factor_pairwise_correlations_have_window_stats() -> None:
    dates = pd.bdate_range("2024-01-02", periods=8)
    symbols = [f"S{i:02d}" for i in range(5)]
    base = pd.DataFrame(np.arange(40, dtype=float).reshape(8, 5), index=dates, columns=symbols)
    scores = {
        "FA": base,
        "FB": base * 2.0,
        "FC": base.iloc[:, ::-1].set_axis(symbols, axis=1),
    }

    out = compute_cross_factor_pairwise_correlations(scores, windows=("1w", "ytd"), min_symbols=3)

    daily = out["pairwise_by_date"]
    stats = out["pairwise_window_stats"]
    assert not daily.empty
    assert not stats.empty
    assert ("FA", "FB") in daily.reset_index().set_index(["factor_a", "factor_b"]).index
    assert {"corr_mean", "corr_abs_mean", "corr_last", "n_obs"}.issubset(stats.columns)


def test_pairwise_window_summary_can_scope_incremental_dates() -> None:
    dates = pd.bdate_range("2024-01-02", periods=6)
    daily = pd.DataFrame(
        {
            "date": list(dates) * 2,
            "factor_a": ["FA"] * 6 + ["FA"] * 6,
            "factor_b": ["FB"] * 6 + ["FC"] * 6,
            "corr": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, -0.1, -0.2, -0.3, -0.4, -0.5, -0.6],
            "n_symbols": [5] * 12,
        }
    ).set_index(["date", "factor_a", "factor_b"])

    stats = summarize_cross_factor_pairwise_windows(
        daily,
        windows=("1w", "ytd"),
        target_dates=[dates[-1]],
        target_pairs={("FA", "FB")},
    )

    rows = stats.reset_index()
    assert set(rows["date"]) == {dates[-1]}
    assert set(rows["factor_b"]) == {"FB"}
    assert set(rows["horizon"]) == {"1w", "ytd"}


def test_factor_corr_pipeline_official_dir_and_incrementals(tmp_path: Path) -> None:
    dates = pd.bdate_range("2024-01-02", periods=5)
    symbols = [f"S{i:02d}" for i in range(4)]
    base = pd.DataFrame(np.arange(20, dtype=float).reshape(5, 4), index=dates, columns=symbols)
    cache_root = tmp_path / "factor"
    for code, frame in {
        "FA": base.iloc[:4],
        "FB": base.iloc[:4] * 2.0,
    }.items():
        score_dir = cache_root / "quality" / code.lower()
        score_dir.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(score_dir / "score.parquet")

    pipeline = FactorStandardPipeline(cache_root=cache_root)
    pipeline.list_factors = lambda: [
        {"factor_code": "FA", "style": "quality"},
        {"factor_code": "FB", "style": "quality"},
    ]

    init_result = pipeline.run_factor_corr_init(windows=("1w",), min_symbols=3, force=True)
    assert init_result["status"] == "done"
    out_dir = cache_root / _FACTOR_PAIRWISE_CORR_DIRNAME
    assert out_dir.exists()
    assert (out_dir / "pairwise_by_date.parquet").exists()
    assert (out_dir / "pairwise_window_stats.parquet").exists()
    assert (out_dir / "watermark.json").exists()
    assert not (cache_root / "_cross_factor_correlation").exists()

    for code, frame in {
        "FA": base,
        "FB": base * 2.0,
    }.items():
        (cache_root / "quality" / code.lower() / "score.parquet").unlink()
        frame.to_parquet(cache_root / "quality" / code.lower() / "score.parquet")
    time_result = pipeline.run_factor_corr_update_time(windows=("1w",), min_symbols=3)
    assert time_result["status"] == "done"
    daily_after_time = pd.read_parquet(out_dir / "pairwise_by_date.parquet")
    assert len(daily_after_time) == 5
    repeat_result = pipeline.run_factor_corr_update_time(windows=("1w",), min_symbols=3)
    assert repeat_result["status"] == "skipped"
    assert len(pd.read_parquet(out_dir / "pairwise_by_date.parquet")) == 5

    score_dir = cache_root / "quality" / "fc"
    score_dir.mkdir(parents=True, exist_ok=True)
    base.iloc[:, ::-1].set_axis(symbols, axis=1).to_parquet(score_dir / "score.parquet")
    pipeline.list_factors = lambda: [
        {"factor_code": "FA", "style": "quality"},
        {"factor_code": "FB", "style": "quality"},
        {"factor_code": "FC", "style": "quality"},
    ]
    factor_result = pipeline.run_factor_corr_update_factor(["FC"], windows=("1w",), min_symbols=3)
    assert factor_result["status"] == "done"
    pairs = pd.read_parquet(out_dir / "pairwise_by_date.parquet").reset_index()
    pair_set = set(map(tuple, pairs[["factor_a", "factor_b"]].drop_duplicates().to_numpy()))
    assert ("FA", "FC") in pair_set
    assert ("FB", "FC") in pair_set


def test_factor_standard_backtest_defaults_expand_to_analysis_grid() -> None:
    spec = FactorBacktestSpec(rebalance_periods=None, pools=None, preprocess_modes=None)

    assert _normalized_periods(spec) == (5, 10, 20)
    assert _normalized_pools(spec) == (
        "all_market",
        "000985.xshg",
        "932000.indx",
        "000852.xshg",
        "000906.xshg",
        "000905.xshg",
        "000300.xshg",
        "000016.xshg",
        "000510.xshg",
    )
    assert _normalized_modes(spec) == ("raw", "neutralized")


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

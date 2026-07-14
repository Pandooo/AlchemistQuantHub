from __future__ import annotations

import importlib.util
import multiprocessing
import sys
from concurrent.futures import Future, ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from quant_core.factor import rqalpha_group_backtest as group_backtest
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest


def _ts(value: str) -> pd.Timestamp:
    return pd.Timestamp(value)


def _load_run_params_module():
    script_path = (
        Path(__file__).resolve().parents[1]
        / "agent/skills/factor/backtest/scripts/run_params_from_spec.py"
    )
    spec = importlib.util.spec_from_file_location(
        "_test_factor_run_params_from_spec",
        script_path,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_calendar_mode_params_preserve_defaults_and_allow_explicit_horizons() -> None:
    assert FactorScoreBacktestParams().normalized_rebalance_periods() == (21,)
    assert FactorScoreBacktestParams(
        rebalance_mode="month_end",
        rebalance_period=20,
    ).normalized_rebalance_periods() == (20,)
    assert FactorScoreBacktestParams(
        rebalance_mode="week_end",
    ).normalized_rebalance_periods() == (5,)
    assert FactorScoreBacktestParams(
        rebalance_mode="week_end",
        rebalance_period=7,
    ).normalized_rebalance_periods() == (7,)
    assert FactorScoreBacktestParams(
        rebalance_mode="fixed_interval",
        rebalance_period=5,
    ).normalized_rebalance_periods() == (5,)

    with pytest.raises(ValueError, match="explicit for fixed_interval"):
        FactorScoreBacktestParams(rebalance_mode="fixed_interval").validate()
    with pytest.raises(ValueError, match="must be positive"):
        FactorScoreBacktestParams(
            rebalance_mode="week_end",
            rebalance_period=0,
        ).validate()
    with pytest.raises(ValueError, match="week_end"):
        FactorScoreBacktestParams(rebalance_mode="quarter_end").validate()


def test_spec_and_cli_propagate_rebalance_mode_and_horizon() -> None:
    module = _load_run_params_module()
    spec_text = """
## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner)

| 参数 | 当前值 | 来源 |
|---|---|---|
| start | 2026-01-01 | test |
| end | 2026-06-30 | test |
| universe | all_market | test |
| adj_factor_field | 不复权 | test |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 来源 |
|---|---|---|
| rebalance_mode | month_end | test |
| rebalance_period | 20 | test |
| winsorize_sigma | None | test |
| standardize | none | test |
| adj_factor_field | 不复权 | test |
"""

    from_spec = module.build_factor_run_params_from_spec(spec_text)
    assert from_spec.backtest.rebalance_mode == "month_end"
    assert from_spec.backtest.normalized_rebalance_periods() == (20,)

    from_cli = module.build_factor_run_params_from_spec(
        spec_text,
        rebalance_mode="week_end",
        rebalance_period=5,
    )
    assert from_cli.backtest.rebalance_mode == "week_end"
    assert from_cli.backtest.normalized_rebalance_periods() == (5,)


def test_official_calendar_ends_do_not_fall_back_to_truncated_score_dates() -> None:
    monthly_calendar = pd.bdate_range("2026-04-01", "2026-06-01")
    monthly_scores = monthly_calendar[monthly_calendar <= _ts("2026-05-14")]
    month_pairs = group_backtest.month_end_schedule(
        monthly_scores,
        monthly_calendar,
        entry_lag=1,
    )
    assert month_pairs == [(_ts("2026-04-30"), _ts("2026-05-01"))]
    assert _ts("2026-05-14") not in {signal for signal, _ in month_pairs}

    weekly_calendar = pd.bdate_range("2026-05-04", "2026-05-18")
    weekly_scores = weekly_calendar[weekly_calendar <= _ts("2026-05-14")]
    week_pairs = group_backtest.week_end_schedule(
        weekly_scores,
        weekly_calendar,
        entry_lag=1,
    )
    assert week_pairs == [(_ts("2026-05-08"), _ts("2026-05-11"))]
    assert _ts("2026-05-14") not in {signal for signal, _ in week_pairs}


def test_week_end_schedule_uses_holiday_short_week_and_next_trading_day() -> None:
    trade_dates = pd.to_datetime([
        "2026-09-28",
        "2026-09-29",
        "2026-09-30",
        "2026-10-09",
        "2026-10-12",
        "2026-10-13",
        "2026-10-14",
        "2026-10-15",
        "2026-10-16",
        "2026-10-19",
    ])
    pairs = group_backtest.week_end_schedule(trade_dates, trade_dates, entry_lag=1)
    assert pairs == [
        (_ts("2026-09-30"), _ts("2026-10-09")),
        (_ts("2026-10-09"), _ts("2026-10-12")),
        (_ts("2026-10-16"), _ts("2026-10-19")),
    ]


def _empty_group_result(index: pd.Index) -> dict[str, object]:
    return {
        "long_nav": pd.DataFrame(index=index),
        "long_short_returns": pd.DataFrame(index=index),
        "group_nav": pd.DataFrame(index=index),
        "start_offset_long_nav": pd.DataFrame(index=index),
        "warnings": [],
    }


@pytest.mark.parametrize(
    ("mode", "period", "expected_column"),
    [
        ("month_end", 20, "ic_20d"),
        ("week_end", 5, "ic_5d"),
    ],
)
def test_run_score_backtest_keeps_full_schedule_calendar_and_uses_horizon(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    period: int,
    expected_column: str,
) -> None:
    full_dates = pd.bdate_range("2026-01-02", periods=36)
    score_dates = full_dates[:30]
    symbols = [f"{index:06d}.XSHE" for index in range(1, 13)]
    score_values = np.vstack([
        np.arange(1, len(symbols) + 1, dtype=float) + day / 100.0
        for day in range(len(score_dates))
    ])
    close_values = np.vstack([
        np.power(1.0 + np.arange(1, len(symbols) + 1) / 1000.0, day)
        for day in range(len(full_dates))
    ])
    score = pd.DataFrame(score_values, index=score_dates, columns=symbols)
    close = pd.DataFrame(close_values, index=full_dates, columns=symbols)
    captured: dict[str, pd.DatetimeIndex] = {}

    def fake_group_runner(processed_score: pd.DataFrame, **kwargs):
        captured["trade_dates"] = pd.DatetimeIndex(kwargs["trade_dates"])
        return _empty_group_result(processed_score.index)

    monkeypatch.setattr(group_backtest, "run_factor_group_backtests", fake_group_runner)
    params = FactorScoreBacktestParams(
        rebalance_mode=mode,
        rebalance_period=period,
        n_groups=2,
        end=score_dates[-1].date().isoformat(),
        standardize="none",
        winsorize_sigma=None,
        min_listing_days=None,
        exclude_st=False,
        exclude_suspended=False,
        exclude_untradeable=False,
        close_field=None,
        adj_factor_field=None,
        long_methods=("group_top",),
        output_items=("ic_series",),
    )
    output = run_score_backtest(
        score,
        tmp_path / mode,
        params,
        close=close,
        write_charts=False,
    )

    assert captured["trade_dates"].equals(full_dates)
    assert list(output.ic_series.columns) == [expected_column]


class _ImmediateFuture:
    def __init__(self, value):
        self._value = value

    def result(self):
        return self._value


class _ImmediatePool:
    submitted: dict[str, object] = {}

    def __init__(self, *args, **kwargs) -> None:
        type(self).submitted = {}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def submit(self, fn, spec):
        type(self).submitted[spec.label] = spec
        nav_index = pd.to_datetime(["2026-01-05", "2026-01-06", "2026-01-07"])
        values = {
            "group_0": [1.0, 2.0, 2.0],
            "group_1": [1.0, 4.0, 4.0],
            "benchmark_equal_weight": [1.0, 1.5, 1.6],
        }[spec.label]
        return _ImmediateFuture((spec.label, pd.Series(values, index=nav_index)))


def _run_group_backtest_with_benchmark(
    monkeypatch: pytest.MonkeyPatch,
    benchmark: str,
    *,
    executor: object | None = None,
) -> dict[str, object]:
    dates = pd.to_datetime(["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"])
    symbols = ["000001.XSHE", "000002.XSHE", "000003.XSHE", "000004.XSHE"]
    score = pd.DataFrame(
        [
            [1.0, 2.0, 3.0, 4.0],
            [1.0, np.nan, 3.0, 4.0],
            [1.0, 2.0, 3.0, 4.0],
            [1.0, 2.0, 3.0, 4.0],
        ],
        index=dates,
        columns=symbols,
    )
    tradeable = pd.DataFrame(True, index=dates, columns=symbols)
    target = tradeable.copy()
    target.loc[dates[0], "000004.XSHE"] = False
    params = FactorScoreBacktestParams(
        rebalance_mode="fixed_interval",
        rebalance_period=1,
        benchmark=benchmark,
        n_groups=2,
        long_methods=("group_top",),
    )
    if executor is None:
        monkeypatch.setattr(group_backtest, "ProcessPoolExecutor", _ImmediatePool)
    else:
        monkeypatch.setattr(
            group_backtest,
            "_validate_shared_rqalpha_executor",
            lambda _executor: None,
        )
        monkeypatch.setattr(
            group_backtest,
            "ProcessPoolExecutor",
            lambda *_args, **_kwargs: pytest.fail(
                "explicit shared executor must bypass local pool creation"
            ),
        )
    monkeypatch.setattr(group_backtest, "as_completed", lambda futures: list(futures))
    return group_backtest.run_factor_group_backtests(
        score,
        params=params,
        tradeable=tradeable,
        target_universe=target,
        trade_dates=dates,
        max_workers=1,
        executor=executor,
    )


def test_explicit_equal_weight_runs_independent_full_pool_portfolio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = _run_group_backtest_with_benchmark(monkeypatch, "equal_weight")

    assert set(_ImmediatePool.submitted) == {
        "group_0",
        "group_1",
        "benchmark_equal_weight",
    }
    benchmark_spec = _ImmediatePool.submitted["benchmark_equal_weight"]
    assert benchmark_spec.schedule[0] == (
        "2026-01-05",
        ["000001.XSHE", "000002.XSHE", "000003.XSHE"],
    )
    assert result["long_nav"]["benchmark_nav"].iloc[-1] == pytest.approx(1.6)
    assert result["long_nav"]["benchmark_nav"].iloc[-1] != pytest.approx(3.0)


def test_non_equal_weight_missing_benchmark_keeps_legacy_group_mean_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = _run_group_backtest_with_benchmark(monkeypatch, "missing_named_benchmark")

    assert set(_ImmediatePool.submitted) == {"group_0", "group_1"}
    assert result["long_nav"]["benchmark_nav"].iloc[-1] == pytest.approx(3.0)


def test_explicit_shared_executor_reuses_caller_owned_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shared = _ImmediatePool()

    result = _run_group_backtest_with_benchmark(
        monkeypatch,
        "equal_weight",
        executor=shared,
    )

    assert set(_ImmediatePool.submitted) == {
        "group_0",
        "group_1",
        "benchmark_equal_weight",
    }
    assert result["long_nav"]["benchmark_nav"].iloc[-1] == pytest.approx(1.6)


def test_shared_rqalpha_executor_accepts_spawn_single_use_process_pool() -> None:
    with ProcessPoolExecutor(
        max_workers=1,
        mp_context=multiprocessing.get_context("spawn"),
        max_tasks_per_child=1,
    ) as executor:
        group_backtest._validate_shared_rqalpha_executor(executor)


def test_shared_rqalpha_executor_rejects_thread_pool() -> None:
    with ThreadPoolExecutor(max_workers=1) as executor:
        with pytest.raises(TypeError, match="ProcessPoolExecutor"):
            group_backtest._validate_shared_rqalpha_executor(executor)  # type: ignore[arg-type]


def test_run_score_backtest_rejects_invalid_executor_before_io(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "must-not-be-created"
    with ThreadPoolExecutor(max_workers=1) as executor:
        with pytest.raises(TypeError, match="ProcessPoolExecutor"):
            run_score_backtest(
                tmp_path / "missing-score.parquet",
                output_dir,
                FactorScoreBacktestParams(),
                executor=executor,  # type: ignore[arg-type]
            )
    assert not output_dir.exists()


def test_shared_rqalpha_executor_rejects_reusable_processes() -> None:
    with ProcessPoolExecutor(
        max_workers=1,
        mp_context=multiprocessing.get_context("spawn"),
    ) as executor:
        with pytest.raises(ValueError, match="max_tasks_per_child=1"):
            group_backtest._validate_shared_rqalpha_executor(executor)


@pytest.mark.skipif(
    "fork" not in multiprocessing.get_all_start_methods(),
    reason="platform has no fork context",
)
def test_shared_rqalpha_executor_rejects_fork_context() -> None:
    with ProcessPoolExecutor(
        max_workers=1,
        mp_context=multiprocessing.get_context("fork"),
    ) as executor:
        with pytest.raises(ValueError, match="spawn context"):
            group_backtest._validate_shared_rqalpha_executor(executor)


class _CountingExecutor:
    def __init__(self) -> None:
        self.submitted: list[tuple[object, object, Future]] = []

    def submit(self, fn, spec):
        future = Future()
        self.submitted.append((fn, spec, future))
        return future


def _equal_weight_spec(
    *,
    members: tuple[str, ...] = ("000001.XSHE", "000002.XSHE"),
) -> object:
    return group_backtest._RunSpec(
        label="benchmark_equal_weight",
        schedule=[("2026-01-05", list(members))],
        start_date="2026-01-02",
        end_date="2026-01-07",
        universe=list(members),
        matrix_root="/matrix",
    )


def test_equal_weight_single_flight_submits_exact_spec_once() -> None:
    executor = _CountingExecutor()
    cache = group_backtest.EqualWeightSingleFlight()

    first, first_hit = cache.submit(executor, _equal_weight_spec())
    second, second_hit = cache.submit(executor, _equal_weight_spec())
    changed, changed_hit = cache.submit(
        executor,
        _equal_weight_spec(members=("000001.XSHE", "000003.XSHE")),
    )

    assert first is second
    assert first is not changed
    assert first_hit is False
    assert second_hit is True
    assert changed_hit is False
    assert len(executor.submitted) == 2


def test_equal_weight_single_flight_is_atomic_under_concurrent_submit() -> None:
    executor = _CountingExecutor()
    cache = group_backtest.EqualWeightSingleFlight()

    with ThreadPoolExecutor(max_workers=64) as callers:
        submitted = list(
            callers.map(
                lambda _index: cache.submit(executor, _equal_weight_spec()),
                range(64),
            )
        )

    futures = [future for future, _cache_hit in submitted]
    assert all(future is futures[0] for future in futures)
    assert sum(not cache_hit for _future, cache_hit in submitted) == 1
    assert len(executor.submitted) == 1


def test_equal_weight_single_flight_evicts_failed_future() -> None:
    executor = _CountingExecutor()
    cache = group_backtest.EqualWeightSingleFlight()

    first, _ = cache.submit(executor, _equal_weight_spec())
    first.set_exception(RuntimeError("boom"))
    retry, cache_hit = cache.submit(executor, _equal_weight_spec())

    assert retry is not first
    assert cache_hit is False
    assert len(executor.submitted) == 2


@pytest.mark.parametrize(
    "failed_result",
    [
        ("benchmark_equal_weight", None),
        ("benchmark_equal_weight", pd.Series(dtype=float)),
        (
            "wrong_label",
            pd.Series(
                [1.0],
                index=pd.to_datetime(["2026-01-05"]),
            ),
        ),
    ],
    ids=["none-nav", "empty-nav", "label-drift"],
)
def test_equal_weight_single_flight_evicts_invalid_result(
    failed_result: tuple[str, pd.Series | None],
) -> None:
    executor = _CountingExecutor()
    cache = group_backtest.EqualWeightSingleFlight()

    first, _ = cache.submit(executor, _equal_weight_spec())
    first.set_result(failed_result)
    retry, cache_hit = cache.submit(executor, _equal_weight_spec())

    assert retry is not first
    assert cache_hit is False
    assert len(executor.submitted) == 2


class _ResolvedNavExecutor:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def submit(self, _fn, spec):
        self.counts[spec.label] = self.counts.get(spec.label, 0) + 1
        dates = pd.to_datetime(["2026-01-05", "2026-01-06", "2026-01-07"])
        values = {
            "group_0": [1.0, 0.9, 1.1],
            "group_1": [1.0, 1.1, 1.2],
            "benchmark_equal_weight": [1.0, 1.05, 1.08],
        }[spec.label]
        future = Future()
        future.set_result((spec.label, pd.Series(values, index=dates)))
        return future


def test_equal_weight_single_flight_preserves_nav_and_reuses_only_benchmark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dates = pd.to_datetime(["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"])
    symbols = ["000001.XSHE", "000002.XSHE", "000003.XSHE", "000004.XSHE"]
    score = pd.DataFrame(
        np.arange(16, dtype=float).reshape(4, 4),
        index=dates,
        columns=symbols,
    )
    tradeable = pd.DataFrame(True, index=dates, columns=symbols)
    params = FactorScoreBacktestParams(
        rebalance_mode="fixed_interval",
        rebalance_period=1,
        benchmark="equal_weight",
        n_groups=2,
        long_methods=("group_top",),
    )
    executor = _ResolvedNavExecutor()
    cache = group_backtest.EqualWeightSingleFlight()
    monkeypatch.setattr(
        group_backtest,
        "_validate_shared_rqalpha_executor",
        lambda _executor: None,
    )

    first = group_backtest.run_factor_group_backtests(
        score,
        params=params,
        tradeable=tradeable,
        target_universe=tradeable,
        trade_dates=dates,
        executor=executor,
        equal_weight_cache=cache,
    )
    second = group_backtest.run_factor_group_backtests(
        score + 100.0,
        params=params,
        tradeable=tradeable,
        target_universe=tradeable,
        trade_dates=dates,
        executor=executor,
        equal_weight_cache=cache,
    )

    pd.testing.assert_frame_equal(first["long_nav"], second["long_nav"], check_exact=True)
    assert first["benchmark_cache_hit"] is False
    assert second["benchmark_cache_hit"] is True
    assert executor.counts == {
        "group_0": 2,
        "group_1": 2,
        "benchmark_equal_weight": 1,
    }

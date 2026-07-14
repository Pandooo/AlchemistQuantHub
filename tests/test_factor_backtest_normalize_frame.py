from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from quant_core.factor import backtest as factor_backtest
from quant_core.factor import rqalpha_group_backtest as group_backtest


def _legacy_normalize_frame(
    frame: pd.DataFrame,
    name: str = "frame",
) -> pd.DataFrame:
    """Reference implementation from before the shallow-frame optimization."""

    if frame is None:
        raise ValueError(f"{name} is required")
    out = frame.copy()
    if isinstance(out.index, pd.MultiIndex) and out.index.nlevels == 2:
        level_names = list(out.index.names)
        drop_level = "ann_date" if "ann_date" in level_names else 0
        out = out.reset_index(level=drop_level, drop=True)
        out = out[~out.index.duplicated(keep="last")]
    out.index = pd.to_datetime(out.index)
    out = out.sort_index()
    out.columns = pd.Index([str(column) for column in out.columns])
    return out.sort_index(axis=1)


def _readonly_values(rows: int, columns: int) -> np.ndarray:
    values: np.ndarray = np.arange(
        rows * columns,
        dtype=np.float64,
    ).reshape(rows, columns)
    values.flags.writeable = False
    return values


@pytest.mark.parametrize("copy_on_write", [False, True])
def test_normalize_frame_metadata_fast_path_shares_values_without_mutating_input(
    copy_on_write: bool,
) -> None:
    source = pd.DataFrame(
        _readonly_values(3, 2),
        index=pd.Index(
            ["2026-01-02", "2026-01-05", "2026-01-06"],
            name="trade_dt",
        ),
        columns=pd.Index([1, 2], name="symbol"),
        copy=False,
    )
    before = source.copy(deep=True)

    with pd.option_context("mode.copy_on_write", copy_on_write):
        actual = factor_backtest._normalize_frame(source, "source")
        expected = _legacy_normalize_frame(source, "source")

    pd.testing.assert_frame_equal(actual, expected)
    pd.testing.assert_frame_equal(source, before)
    assert np.shares_memory(
        source.to_numpy(copy=False),
        actual.to_numpy(copy=False),
    )


@pytest.mark.parametrize("copy_on_write", [False, True])
def test_normalize_frame_pit_fast_path_drops_axis_metadata_without_copying_values(
    copy_on_write: bool,
) -> None:
    index = pd.MultiIndex.from_arrays(
        [
            pd.to_datetime(["2026-01-02", "2026-04-01"]),
            pd.to_datetime(["2025-12-31", "2026-03-31"]),
        ],
        names=["ann_date", "biz_date"],
    )
    source = pd.DataFrame(
        _readonly_values(2, 2),
        index=index,
        columns=["a", "b"],
        copy=False,
    )
    before = source.copy(deep=True)

    with pd.option_context("mode.copy_on_write", copy_on_write):
        actual = factor_backtest._normalize_frame(source, "pit")
        expected = _legacy_normalize_frame(source, "pit")

    pd.testing.assert_frame_equal(actual, expected)
    pd.testing.assert_frame_equal(source, before)
    assert np.shares_memory(
        source.to_numpy(copy=False),
        actual.to_numpy(copy=False),
    )


@pytest.mark.parametrize("copy_on_write", [False, True])
def test_normalize_frame_reordering_path_keeps_legacy_pit_semantics(
    copy_on_write: bool,
) -> None:
    index = pd.MultiIndex.from_arrays(
        [
            pd.to_datetime(["2026-04-01", "2026-01-02", "2026-01-03"]),
            pd.to_datetime(["2026-03-31", "2025-12-31", "2025-12-31"]),
        ],
        names=["ann_date", "biz_date"],
    )
    source = pd.DataFrame(
        [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]],
        index=index,
        columns=["b", "a"],
    )
    before = source.copy(deep=True)
    expected = pd.DataFrame(
        [[6.0, 5.0], [2.0, 1.0]],
        index=pd.DatetimeIndex(
            ["2025-12-31", "2026-03-31"],
            name="biz_date",
        ),
        columns=["a", "b"],
    )

    with pd.option_context("mode.copy_on_write", copy_on_write):
        actual = factor_backtest._normalize_frame(source, "pit")

    pd.testing.assert_frame_equal(actual, expected)
    pd.testing.assert_frame_equal(source, before)


def _empty_group_result(index: pd.Index) -> dict[str, object]:
    return {
        "long_nav": pd.DataFrame(index=index),
        "long_short_returns": pd.DataFrame(index=index),
        "group_nav": pd.DataFrame(index=index),
        "start_offset_long_nav": pd.DataFrame(index=index),
        "warnings": [],
    }


@pytest.mark.parametrize("copy_on_write", [False, True])
def test_score_backtest_shallow_normalization_preserves_outputs_and_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    copy_on_write: bool,
) -> None:
    full_dates = pd.bdate_range("2026-01-02", periods=36)
    score_dates = full_dates[:30]
    symbols = [f"{number:06d}.XSHE" for number in range(1, 13)]
    score = pd.DataFrame(
        np.vstack([np.arange(1, len(symbols) + 1, dtype=float) + day / 100.0 for day in range(len(score_dates))]),
        index=score_dates,
        columns=symbols,
    )
    close = pd.DataFrame(
        np.vstack(
            [
                np.power(
                    1.0 + np.arange(1, len(symbols) + 1) / 1000.0,
                    day,
                )
                for day in range(len(full_dates))
            ]
        ),
        index=full_dates,
        columns=symbols,
    )
    target_universe = pd.DataFrame(
        True,
        index=full_dates,
        columns=symbols,
        dtype=bool,
    )
    target_universe.loc[full_dates[0], symbols[-1]] = False
    tradeable = pd.DataFrame(
        True,
        index=full_dates,
        columns=symbols,
        dtype=bool,
    )
    st = pd.DataFrame(False, index=full_dates, columns=symbols, dtype=bool)
    suspended = st.copy()
    listed_days = pd.DataFrame(
        500.0,
        index=full_dates,
        columns=symbols,
    )
    inputs: Mapping[str, pd.DataFrame] = {
        "score": score,
        "close": close,
        "target_universe": target_universe,
        "tradeable": tradeable,
        "st": st,
        "suspended": suspended,
        "listed_days": listed_days,
    }
    before = {name: frame.copy(deep=True) for name, frame in inputs.items()}

    def fake_group_runner(processed_score: pd.DataFrame, **_kwargs: object):
        return _empty_group_result(processed_score.index)

    monkeypatch.setattr(
        group_backtest,
        "run_factor_group_backtests",
        fake_group_runner,
    )
    params = factor_backtest.FactorScoreBacktestParams(
        rebalance_mode="month_end",
        rebalance_period=20,
        n_groups=2,
        end=score_dates[-1].date().isoformat(),
        standardize="rank_pct",
        winsorize_sigma=None,
        min_listing_days=365,
        exclude_st=True,
        exclude_suspended=True,
        exclude_untradeable=True,
        close_field=None,
        adj_factor_field=None,
        output_items=("ic_series", "coverage"),
        write_processed_score=False,
    )
    shallow_normalize = factor_backtest._normalize_frame

    with pd.option_context("mode.copy_on_write", copy_on_write):
        monkeypatch.setattr(
            factor_backtest,
            "_normalize_frame",
            _legacy_normalize_frame,
        )
        legacy = factor_backtest.run_score_backtest(
            score,
            tmp_path / "legacy",
            params,
            close=close,
            target_universe=target_universe,
            tradeable=tradeable,
            st=st,
            suspended=suspended,
            listed_days=listed_days,
            write_charts=False,
        )
        monkeypatch.setattr(
            factor_backtest,
            "_normalize_frame",
            shallow_normalize,
        )
        shallow = factor_backtest.run_score_backtest(
            score,
            tmp_path / "shallow",
            params,
            close=close,
            target_universe=target_universe,
            tradeable=tradeable,
            st=st,
            suspended=suspended,
            listed_days=listed_days,
            write_charts=False,
        )

    for name in (
        "processed_score",
        "ic_series",
        "cumulative_ic",
        "coverage",
    ):
        pd.testing.assert_frame_equal(
            getattr(shallow, name),
            getattr(legacy, name),
        )
    for name, frame in inputs.items():
        pd.testing.assert_frame_equal(frame, before[name])

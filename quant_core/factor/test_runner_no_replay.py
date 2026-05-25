from __future__ import annotations

import pandas as pd
import pytest

from quant_core.factor import BaseFactor, Dependency, FactorRunner


class CountingFactor(BaseFactor):
    factor_code = "COUNTING_FACTOR"
    factor_name = "Counting Factor"
    author = "test"
    version = "v1"
    category = "TEST"
    market = "CN_STOCK"
    frequency = "D"
    description = "Counts calc calls to prove FactorRunner does not replay-cache."
    dependencies = (Dependency("feature", window=2),)
    calls = 0

    def calc(self, data):
        type(self).calls += 1
        return data["feature"].iloc[-1]


def _frames() -> dict[str, pd.DataFrame]:
    dates = pd.bdate_range("2024-01-02", periods=8).strftime("%Y-%m-%d")
    symbols = ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"]
    feature = pd.DataFrame(
        [
            [row + col for col in range(len(symbols))]
            for row in range(len(dates))
        ],
        index=dates,
        columns=symbols,
        dtype=float,
    )
    close = pd.DataFrame(
        [
            [10 + row * (col + 1) for col in range(len(symbols))]
            for row in range(len(dates))
        ],
        index=dates,
        columns=symbols,
        dtype=float,
    )
    return {"feature": feature, "close": close}


def test_factor_runner_recomputes_and_does_not_create_replay_cache(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    frames = _frames()

    def loader(field: str) -> pd.DataFrame:
        return frames[field]

    CountingFactor.calls = 0
    runner = FactorRunner(user="test", factor_name="counting", close_field="close")

    first = runner.run(
        factor=CountingFactor,
        start="2024-01-02",
        end="2024-01-11",
        horizons=(1,),
        n_groups=2,
        data_loader=loader,
    )
    second = runner.run(
        factor=CountingFactor,
        start="2024-01-02",
        end="2024-01-11",
        horizons=(1,),
        n_groups=2,
        data_loader=loader,
    )

    assert CountingFactor.calls == len(first.factor_values.index) + len(second.factor_values.index)
    assert not (tmp_path / ".data/cache/_replay").exists()
    assert "from_replay_cache" not in first.metrics


def test_factor_runner_rejects_removed_replay_args():
    runner = FactorRunner(user="test", factor_name="counting", close_field="close")
    with pytest.raises(TypeError, match="已废弃 ReplayCache"):
        runner.run(
            factor=CountingFactor,
            start="2024-01-02",
            end="2024-01-11",
            replay=True,
        )


def test_factor_runner_requires_explicit_backtest_contract(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    frames = _frames()

    def loader(field: str) -> pd.DataFrame:
        return frames[field]

    runner = FactorRunner(user="test", factor_name="counting", close_field="close")
    with pytest.raises(ValueError, match="显式 horizons"):
        runner.run(
            factor=CountingFactor,
            start="2024-01-02",
            end="2024-01-11",
            n_groups=2,
            data_loader=loader,
        )
    with pytest.raises(ValueError, match="显式 n_groups"):
        runner.run(
            factor=CountingFactor,
            start="2024-01-02",
            end="2024-01-11",
            horizons=(1,),
            data_loader=loader,
        )


def test_factor_runner_forward_returns_use_t_plus_one_entry(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    frames = _frames()

    def loader(field: str) -> pd.DataFrame:
        return frames[field]

    runner = FactorRunner(user="test", factor_name="counting", close_field="close")
    result = runner.run(
        factor=CountingFactor,
        start="2024-01-02",
        end="2024-01-11",
        horizons=(2,),
        n_groups=2,
        entry_lag=1,
        data_loader=loader,
    )
    expected = frames["close"].shift(-3) / frames["close"].shift(-1) - 1.0
    pd.testing.assert_frame_equal(
        result.forward_returns[2].reindex_like(expected),
        expected,
        check_names=False,
    )

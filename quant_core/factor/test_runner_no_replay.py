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

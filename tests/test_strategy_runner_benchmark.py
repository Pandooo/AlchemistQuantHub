from __future__ import annotations

from pathlib import Path

import pandas as pd

from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.rqalpha_runner import BacktestResult
from quant_core.strategy.strategy_base import StrategyBase


class DummyStrategy(StrategyBase):
    strategy_code = "DUMMY_STRATEGY"
    strategy_name = "Dummy Strategy"
    author = "test"
    version = "0.1.0"
    category = "active"
    market = "CN_STOCK"
    frequency = "1d"
    description = "dummy"

    prepared_benchmark = None

    def prepare(self, context: dict) -> None:
        type(self).prepared_benchmark = context["spec_params"].get("benchmark")

    def handle_bar(self, context, bar_dict) -> None:
        return None


def test_strategy_runner_explicit_empty_benchmark_overrides_spec(tmp_path: Path, monkeypatch) -> None:
    import quant_core.strategy.runner as runner_mod

    spec = tmp_path / "SPEC.md"
    spec.write_text(
        """
# SPEC — dummy

## 9. 回测区间与预期

| 参数 | 值 |
|---|---|
| `start_date` | `2024-01-02` |
| `end_date` | `2024-01-03` |
| `initial_cash` | `1000000` |
| `benchmark` | `000852.XSHG` |
| `frequency` | `1d` |
""".strip(),
        encoding="utf-8",
    )

    captured = {}

    class FakeEngine:
        def run(self, strategy, **kwargs):
            captured.update(kwargs)
            index = pd.bdate_range("2024-01-02", periods=2)
            nav = pd.Series([1.0, 1.01], index=index)
            return BacktestResult(
                nav=NavFrame(nav=nav),
                portfolio=pd.DataFrame(),
                summary={},
                positions=pd.DataFrame(),
                trades=pd.DataFrame(),
            )

    monkeypatch.setattr(runner_mod, "RQAlphaPlusRunner", FakeEngine)

    result = runner_mod.StrategyRunner().run(
        DummyStrategy,
        spec_md_path=spec,
        benchmark="",
    )

    assert result.strategy_code == "DUMMY_STRATEGY"
    assert captured["benchmark"] == ""
    assert DummyStrategy.prepared_benchmark == ""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from quant_core.data.rqalpha_bridge.cost import (
    SINGLE_SIDE_COST,
    FlatRateStockCostDecider,
)
from quant_core.factor import rqalpha_group_backtest as group_backtest


def test_flat_rate_cost_is_symmetric_p13_and_has_no_separate_tax() -> None:
    decider = FlatRateStockCostDecider()
    buy = SimpleNamespace(last_price=10.0, last_quantity=100)
    sell = SimpleNamespace(last_price=10.0, last_quantity=-100)

    assert SINGLE_SIDE_COST == pytest.approx(0.0015)
    assert decider.get_trade_commission(buy) == pytest.approx(1.5)
    assert decider.get_trade_commission(sell) == pytest.approx(1.5)
    assert decider.get_trade_tax(buy) == 0.0
    assert decider.get_trade_tax(sell) == 0.0


def test_group_backtest_run_single_passes_flat_rate_explicitly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class FakeRunner:
        def run(self, strategy, **kwargs):
            captured.update(kwargs)
            nav = pd.Series(
                [1.0, 1.01],
                index=pd.to_datetime(["2026-01-05", "2026-01-06"]),
            )
            return SimpleNamespace(nav=SimpleNamespace(nav=nav))

    monkeypatch.setattr(group_backtest, "RQAlphaPlusRunner", FakeRunner)
    spec = group_backtest._RunSpec(
        label="fee_probe",
        schedule=[("2026-01-05", ["000001.XSHE"])],
        start_date="2026-01-05",
        end_date="2026-01-06",
        universe=["000001.XSHE"],
        matrix_root=None,
    )

    label, nav = group_backtest._run_single(spec)

    assert label == "fee_probe"
    assert nav is not None
    assert captured["single_side_cost"] == pytest.approx(0.0015)
    assert captured["use_flat_rate_cost"] is True


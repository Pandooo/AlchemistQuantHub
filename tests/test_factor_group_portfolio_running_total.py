from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from quant_core.factor import rqalpha_group_backtest as group_backtest
from quant_core.strategy import RQAlphaPlusRunner, rqalpha_runner


class _Position:
    def __init__(self, equity: float = 0.0) -> None:
        self.equity = equity


class _Account:
    def __init__(
        self,
        *,
        total_cash: float,
        total_value: float,
        equities: dict[str, float] | None = None,
    ) -> None:
        self.total_cash = total_cash
        self.total_value_reads = 0
        self._total_value = total_value
        self._positions = {
            order_book_id: _Position(equity)
            for order_book_id, equity in (equities or {}).items()
        }

    @property
    def total_value(self) -> float:
        self.total_value_reads += 1
        return self._total_value

    @total_value.setter
    def total_value(self, value: float) -> None:
        self._total_value = value

    def get_position(self, order_book_id: str) -> _Position:
        return self._positions.setdefault(order_book_id, _Position())


def test_running_total_orders_in_sequence_and_uses_actual_cash_equity_deltas(
    monkeypatch,
):
    account = _Account(
        total_cash=700.0,
        total_value=1_000.0,
        equities={"000001.XSHE": 100.0, "000002.XSHE": 200.0},
    )
    calls: list[tuple[str, float]] = []
    fills = {
        "000001.XSHE": (-100.0, 90.0),
        "000002.XSHE": (-50.0, 45.0),
    }

    def fake_order_target_value(order_book_id: str, target_value: float) -> None:
        calls.append((order_book_id, target_value))
        cash_delta, equity_delta = fills[order_book_id]
        account.total_cash += cash_delta
        account.get_position(order_book_id).equity += equity_delta

    monkeypatch.setattr(group_backtest, "order_target_value", fake_order_target_value)

    running_total = 1_000.0
    for order_book_id in ("000001.XSHE", "000002.XSHE"):
        running_total = group_backtest._order_target_percent_with_running_total(
            account,
            order_book_id,
            0.25,
            running_total,
        )

    assert calls == [
        ("000001.XSHE", 250.0),
        ("000002.XSHE", 247.5),
    ]
    assert running_total == pytest.approx(985.0)


def test_running_total_stays_unchanged_when_order_is_rejected_or_unfilled(
    monkeypatch,
):
    account = _Account(
        total_cash=700.0,
        total_value=1_000.0,
        equities={"000001.XSHE": 300.0},
    )
    calls: list[tuple[str, float]] = []
    monkeypatch.setattr(
        group_backtest,
        "order_target_value",
        lambda order_book_id, target_value: calls.append(
            (order_book_id, target_value)
        ),
    )

    running_total = group_backtest._order_target_percent_with_running_total(
        account,
        "000001.XSHE",
        0.4,
        1_000.0,
    )

    assert calls == [("000001.XSHE", 400.0)]
    assert running_total == 1_000.0


def test_running_total_strategy_zeroes_exits_before_target_orders(monkeypatch):
    calls: list[tuple[object, ...]] = []
    account = _Account(total_cash=500.0, total_value=1_000.0)
    context = SimpleNamespace(
        now=pd.Timestamp("2024-01-03 15:00:00"),
        next_idx=0,
        portfolio=SimpleNamespace(
            positions={"000001.XSHE": object(), "000003.XSHE": object()}
        ),
        stock_account=account,
    )
    strategy = group_backtest.FactorGroupPortfolio(
        schedule=[
            (
                pd.Timestamp("2024-01-03"),
                ["000001.XSHE", "000002.XSHE"],
            )
        ],
        use_running_total_optimization=True,
    )

    monkeypatch.setattr(
        group_backtest,
        "update_universe",
        lambda members: calls.append(("universe", tuple(members))),
    )
    monkeypatch.setattr(
        group_backtest,
        "order_target_percent",
        lambda order_book_id, target_percent: calls.append(
            ("percent", order_book_id, target_percent)
        ),
    )

    def fake_running_order(
        _account: _Account,
        order_book_id: str,
        target_percent: float,
        running_total: float,
    ) -> float:
        calls.append(("running", order_book_id, target_percent, running_total))
        next_total = running_total - 1.0
        _account.total_value = next_total
        return next_total

    monkeypatch.setattr(
        group_backtest,
        "_order_target_percent_with_running_total",
        fake_running_order,
    )

    strategy.handle_bar(context, {})

    assert calls == [
        (
            "universe",
            ("000001.XSHE", "000002.XSHE", "000003.XSHE"),
        ),
        ("percent", "000003.XSHE", 0.0),
        ("running", "000001.XSHE", 0.5, 1_000.0),
        ("running", "000002.XSHE", 0.5, 999.0),
    ]
    assert account.total_value_reads == 2


def test_running_total_strategy_fails_closed_on_untracked_account_side_effect(
    monkeypatch,
):
    account = _Account(total_cash=1_000.0, total_value=1_000.0)
    context = SimpleNamespace(
        now=pd.Timestamp("2024-01-03 15:00:00"),
        next_idx=0,
        portfolio=SimpleNamespace(positions={}),
        stock_account=account,
    )
    strategy = group_backtest.FactorGroupPortfolio(
        schedule=[
            (
                pd.Timestamp("2024-01-03"),
                ["000001.XSHE"],
            )
        ],
        use_running_total_optimization=True,
    )

    monkeypatch.setattr(group_backtest, "update_universe", lambda _members: None)

    def fake_running_order(
        _account: _Account,
        _order_book_id: str,
        _target_percent: float,
        running_total: float,
    ) -> float:
        # 模拟未知 broker/mod 同时改变了非目标持仓或其他会计分量。
        _account.total_value = running_total - 10.0
        return running_total

    monkeypatch.setattr(
        group_backtest,
        "_order_target_percent_with_running_total",
        fake_running_order,
    )

    with pytest.raises(RuntimeError, match="running-total invariant violated"):
        strategy.handle_bar(context, {})

    assert account.total_value_reads == 2


def test_running_total_strategy_accepts_scale_appropriate_float_roundoff(
    monkeypatch,
):
    account = _Account(total_cash=100_000_000.0, total_value=100_000_000.0)
    context = SimpleNamespace(
        now=pd.Timestamp("2024-01-03 15:00:00"),
        next_idx=0,
        portfolio=SimpleNamespace(positions={}),
        stock_account=account,
    )
    strategy = group_backtest.FactorGroupPortfolio(
        schedule=[
            (
                pd.Timestamp("2024-01-03"),
                ["000001.XSHE"],
            )
        ],
        use_running_total_optimization=True,
    )

    monkeypatch.setattr(group_backtest, "update_universe", lambda _members: None)
    monkeypatch.setattr(
        group_backtest,
        "_order_target_percent_with_running_total",
        lambda _account, _order_book_id, _target_percent, running_total: (
            running_total + 5e-5
        ),
    )

    strategy.handle_bar(context, {})

    assert account.total_value_reads == 2


def test_run_single_reraises_invariant_swallowed_by_rqalpha(monkeypatch):
    import rqalpha

    swallowed: list[Exception] = []

    def fake_run_func(*, config, **callbacks):
        del config
        handle_bar = callbacks["handle_bar"]
        assert handle_bar.__name__ == handle_bar.__wrapped__.__name__
        account = _Account(total_cash=1_000.0, total_value=1_000.0)
        context = SimpleNamespace(
            now=pd.Timestamp("2024-01-03 15:00:00"),
            portfolio=SimpleNamespace(positions={}),
            stock_account=account,
        )
        callbacks["init"](context)
        try:
            handle_bar(context, {})
        except Exception as exc:
            # 对齐 RQAlpha 5.6.5 main.run：吞掉 callback Exception 并返回 None。
            swallowed.append(exc)
            return None
        raise AssertionError("fixture must trigger the running-total invariant")

    def fail_invariant(_account, _running_total) -> None:
        raise group_backtest._RunningTotalInvariantError(
            "running-total invariant violated after rebalance"
        )

    monkeypatch.setattr(rqalpha, "run_func", fake_run_func)
    monkeypatch.setattr(
        rqalpha_runner,
        "_reset_rqalpha_api_dispatch_cache",
        lambda: 0,
    )
    monkeypatch.setattr(group_backtest, "update_universe", lambda _members: None)
    monkeypatch.setattr(
        group_backtest,
        "_order_target_percent_with_running_total",
        lambda _account, _order_book_id, _target_percent, running_total: running_total,
    )
    monkeypatch.setattr(
        group_backtest,
        "_assert_running_total_matches_account",
        fail_invariant,
    )
    spec = group_backtest._RunSpec(
        label="group_0",
        schedule=[("2024-01-03", ["000001.XSHE"])],
        start_date="2024-01-02",
        end_date="2024-01-05",
        universe=["000001.XSHE"],
        matrix_root=None,
        use_running_total_optimization=True,
    )

    with pytest.raises(
        RuntimeError,
        match="running-total invariant violated",
    ) as raised:
        group_backtest._run_single(spec)

    assert len(swallowed) == 1
    assert isinstance(swallowed[0], group_backtest._RunningTotalInvariantError)
    assert raised.value is swallowed[0]


def test_callback_exception_bridge_keeps_unlisted_business_exception_behavior(
    monkeypatch,
):
    import rqalpha

    swallowed: list[Exception] = []

    def fake_run_func(*, config, **callbacks):
        del config
        context = SimpleNamespace(
            now=pd.Timestamp("2024-01-03 15:00:00"),
            portfolio=SimpleNamespace(positions={}),
        )
        callbacks["init"](context)
        try:
            callbacks["handle_bar"](context, {})
        except Exception as exc:
            swallowed.append(exc)
            return None
        raise AssertionError("fixture must trigger the business exception")

    strategy = group_backtest.FactorGroupPortfolio(
        schedule=[
            (
                pd.Timestamp("2024-01-03"),
                ["000001.XSHE"],
            )
        ],
    )
    monkeypatch.setattr(rqalpha, "run_func", fake_run_func)
    monkeypatch.setattr(
        rqalpha_runner,
        "_reset_rqalpha_api_dispatch_cache",
        lambda: 0,
    )
    monkeypatch.setattr(group_backtest, "update_universe", lambda _members: None)

    def raise_business_error(
        _order_book_id: str,
        _target_percent: float,
    ) -> None:
        raise ValueError("ordinary order callback failure")

    monkeypatch.setattr(
        group_backtest,
        "order_target_percent",
        raise_business_error,
    )

    result = RQAlphaPlusRunner().run(
        strategy,
        start_date="2024-01-02",
        end_date="2024-01-05",
        callback_exception_types=(group_backtest._RunningTotalInvariantError,),
    )

    assert len(swallowed) == 1
    assert isinstance(swallowed[0], ValueError)
    assert result.nav.nav.empty


def test_default_runner_path_does_not_install_callback_exception_bridge(
    monkeypatch,
):
    import rqalpha

    def fake_run_func(*, config, **callbacks):
        del config
        assert "handle_bar" in callbacks
        return None

    monkeypatch.setattr(rqalpha, "run_func", fake_run_func)
    monkeypatch.setattr(
        rqalpha_runner,
        "_reset_rqalpha_api_dispatch_cache",
        lambda: 0,
    )
    monkeypatch.setattr(
        rqalpha_runner._CallbackExceptionBridge,
        "wrap",
        lambda *_args, **_kwargs: pytest.fail(
            "default path must not install the callback exception bridge"
        ),
    )

    result = RQAlphaPlusRunner().run(
        group_backtest.FactorGroupPortfolio(schedule=[]),
        start_date="2024-01-02",
        end_date="2024-01-05",
    )

    assert result.nav.nav.empty


def test_default_strategy_path_keeps_order_target_percent_behavior(monkeypatch):
    calls: list[tuple[object, ...]] = []
    context = SimpleNamespace(
        now=pd.Timestamp("2024-01-03 15:00:00"),
        next_idx=0,
        portfolio=SimpleNamespace(
            positions={"000001.XSHE": object(), "000003.XSHE": object()}
        ),
    )
    strategy = group_backtest.FactorGroupPortfolio(
        schedule=[
            (
                pd.Timestamp("2024-01-03"),
                ["000001.XSHE", "000002.XSHE"],
            )
        ]
    )

    monkeypatch.setattr(group_backtest, "update_universe", lambda _members: None)
    monkeypatch.setattr(
        group_backtest,
        "order_target_percent",
        lambda order_book_id, target_percent: calls.append(
            (order_book_id, target_percent)
        ),
    )
    monkeypatch.setattr(
        group_backtest,
        "_order_target_percent_with_running_total",
        lambda *_args, **_kwargs: pytest.fail("default path must not use optimization"),
    )

    strategy.handle_bar(context, {})

    assert strategy.use_running_total_optimization is False
    assert calls == [
        ("000003.XSHE", 0.0),
        ("000001.XSHE", 0.5),
        ("000002.XSHE", 0.5),
    ]

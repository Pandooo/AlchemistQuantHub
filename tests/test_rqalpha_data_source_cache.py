from __future__ import annotations

from collections import OrderedDict
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from quant_core.data.rqalpha_bridge.constraints import BacktestConstraints
from quant_core.data.rqalpha_bridge.data_source import (
    _DEFAULT_STRUCTURED_BAR_CACHE_SIZE,
    MatrixDataSource,
)


class _MissingInstrumentSource:
    def __init__(
        self,
        cache_size: int = _DEFAULT_STRUCTURED_BAR_CACHE_SIZE,
    ) -> None:
        self.resolve_calls = 0
        self._structured_bar_cache_size = cache_size
        self._structured_bars_cache: OrderedDict[str, np.ndarray] = OrderedDict()

    def _build_structured_bars(self, _order_book_id: str) -> np.ndarray:
        self.resolve_calls += 1
        return np.array([], dtype=np.float64)

    _structured_bars = MatrixDataSource._structured_bars


def test_structured_bar_cache_covers_full_a_share_working_set() -> None:
    source = _MissingInstrumentSource()
    for index in range(5_000):
        source._structured_bars(f"stock-{index}")
    for index in range(5_000):
        source._structured_bars(f"stock-{index}")

    assert source.resolve_calls == 5_000


def test_structured_bar_cache_is_isolated_per_datasource() -> None:
    first = _MissingInstrumentSource()
    second = _MissingInstrumentSource()

    first_value = first._structured_bars("stock-0")
    assert first._structured_bars("stock-0") is first_value
    assert second._structured_bars("stock-0") is not first_value
    assert first.resolve_calls == 1
    assert second.resolve_calls == 1


def test_structured_bar_cache_is_bounded_and_uses_lru_order() -> None:
    source = _MissingInstrumentSource(cache_size=3)
    first = source._structured_bars("stock-0")
    source._structured_bars("stock-1")
    source._structured_bars("stock-2")

    assert source._structured_bars("stock-0") is first
    source._structured_bars("stock-3")

    assert list(source._structured_bars_cache) == [
        "stock-2",
        "stock-0",
        "stock-3",
    ]
    source._structured_bars("stock-1")
    assert source.resolve_calls == 5
    assert len(source._structured_bars_cache) == 3


@pytest.mark.parametrize("value", [0, -1, True, 1.5, "8192", None])
def test_structured_bar_cache_requires_a_positive_integer(value) -> None:
    with pytest.raises(ValueError, match="structured_bar_cache_size"):
        MatrixDataSource(
            matrix_adapter=_PITSnapshotAdapter(),
            structured_bar_cache_size=value,
        )


class _PITSnapshotAdapter:
    is_preloaded = True

    def __init__(self) -> None:
        self.calls: list[tuple[str, pd.Timestamp, str, str]] = []

    def get_matrix(self, name: str, *, T, start: str, end: str, **_kwargs):  # noqa: N803
        cutoff = pd.Timestamp(T).normalize()
        self.calls.append((name, cutoff, start, end))
        base = {
            "open": 10.0,
            "high": 11.0,
            "low": 9.0,
            "close": 10.5,
            "volume": 1_000.0,
            "total_turnover": 20_000.0,
        }
        field = max((key for key in base if name.endswith(key)), key=len)
        value = base[field] + cutoff.day
        return pd.DataFrame(
            {
                "000001.XSHE": [value],
                "600000.XSHG": [value + 1.0],
            },
            index=pd.DatetimeIndex([cutoff], name="biz_date"),
        )


def test_get_bar_consumes_one_pit_snapshot_per_field_and_date() -> None:
    adapter = _PITSnapshotAdapter()
    fields = {
        field: f"quote_{field}"
        for field in ("open", "high", "low", "close", "volume", "total_turnover")
    }
    source = MatrixDataSource(matrix_adapter=adapter, stock_fields=fields)
    first = SimpleNamespace(type="CS", order_book_id="000001.XSHE")
    second = SimpleNamespace(type="CS", order_book_id="600000.XSHG")

    first_bar = source.get_bar(first, pd.Timestamp("2024-01-02"), "1d")
    second_bar = source.get_bar(second, pd.Timestamp("2024-01-02"), "1d")

    assert first_bar["close"] == 12.5
    assert second_bar["close"] == 13.5
    assert len(adapter.calls) == 6
    assert all(call[1:] == (pd.Timestamp("2024-01-02"), "2024-01-02", "2024-01-02") for call in adapter.calls)

    source.get_bar(first, pd.Timestamp("2024-01-03"), "1d")
    assert len(adapter.calls) == 12
    assert all(call[1] <= pd.Timestamp("2024-01-03") for call in adapter.calls)


def test_get_bar_reuses_recent_dates_when_rqalpha_alternates_lookups() -> None:
    adapter = _PITSnapshotAdapter()
    fields = {
        field: f"quote_{field}"
        for field in ("open", "high", "low", "close", "volume", "total_turnover")
    }
    source = MatrixDataSource(
        matrix_adapter=adapter,
        stock_fields=fields,
        bar_cache_dates=2,
    )
    first = SimpleNamespace(type="CS", order_book_id="000001.XSHE")
    second = SimpleNamespace(type="CS", order_book_id="600000.XSHG")

    source.get_bar(first, pd.Timestamp("2024-01-02 15:00:00"), "1d")
    source.get_bar(first, pd.Timestamp("2024-01-03 15:00:00"), "1d")
    source.get_bar(second, pd.Timestamp("2024-01-02 15:00:00"), "1d")

    assert len(adapter.calls) == 12
    assert {call[1] for call in adapter.calls} == {
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    }


def test_get_bar_date_lru_is_bounded_and_reloads_evicted_dates() -> None:
    adapter = _PITSnapshotAdapter()
    fields = {
        field: f"quote_{field}"
        for field in ("open", "high", "low", "close", "volume", "total_turnover")
    }
    source = MatrixDataSource(
        matrix_adapter=adapter,
        stock_fields=fields,
        bar_cache_dates=2,
    )
    instrument = SimpleNamespace(type="CS", order_book_id="000001.XSHE")

    for date in ("2024-01-02", "2024-01-03", "2024-01-04", "2024-01-02"):
        source.get_bar(instrument, pd.Timestamp(date), "1d")

    assert len(adapter.calls) == 24
    assert list(source._bar_date_lru) == [
        pd.Timestamp("2024-01-04"),
        pd.Timestamp("2024-01-02"),
    ]


@pytest.mark.parametrize("value", [0, -1, True])
def test_get_bar_date_cache_requires_a_positive_integer(value) -> None:
    with pytest.raises(ValueError, match="positive integer"):
        MatrixDataSource(matrix_adapter=_PITSnapshotAdapter(), bar_cache_dates=value)


class _CrossSectionAdapter:
    is_preloaded = True
    strict_preload = True

    def __init__(self, values: dict[str, dict[str, float]]) -> None:
        self.values = values
        self.calls: list[tuple[str, pd.Timestamp]] = []

    def get_matrix(self, name: str, *, T, start: str, end: str, **_kwargs):  # noqa: N803
        cutoff = pd.Timestamp(T).normalize()
        assert start == cutoff.strftime("%Y-%m-%d")
        assert end == cutoff.strftime("%Y-%m-%d")
        self.calls.append((name, cutoff))
        return pd.DataFrame(
            [self.values[name]],
            index=pd.DatetimeIndex([cutoff], name="biz_date"),
        )


def _base_cross_section_values(
    symbols: tuple[str, ...],
) -> tuple[dict[str, str], dict[str, dict[str, float]]]:
    fields = {
        field: f"quote_{field}"
        for field in ("open", "high", "low", "close", "volume", "total_turnover")
    }
    values = {
        matrix_name: {
            symbol: float(position + field_position + 1)
            for position, symbol in enumerate(symbols)
        }
        for field_position, matrix_name in enumerate(fields.values())
    }
    return fields, values


def test_preloaded_daily_cross_section_is_immutable_and_universe_scoped() -> None:
    symbols = ("000001.XSHE", "000002.XSHE", "000003.XSHE")
    fields, values = _base_cross_section_values(symbols)
    values[fields["close"]][symbols[1]] = np.nan
    adapter = _CrossSectionAdapter(values)
    source = MatrixDataSource(
        matrix_adapter=adapter,
        stock_fields=fields,
        universe=[symbols[0], symbols[1]],
    )
    instruments = [SimpleNamespace(type="CS", order_book_id=symbol) for symbol in symbols]
    dt = pd.Timestamp("2024-01-02 15:00:00")

    first = source.get_bar(instruments[0], dt, "1d")
    missing_close = source.get_bar(instruments[1], dt, "1d")
    outside_universe = source.get_bar(instruments[2], dt, "1d")
    repeated = source.get_bar(instruments[0], dt, "1d")

    assert first is not None
    assert repeated is not None
    assert first["datetime"] == repeated["datetime"]
    assert missing_close is None
    assert outside_universe is None
    assert len(adapter.calls) == 6
    cross_section = next(iter(source._bar_cross_section_cache.values()))
    assert cross_section.positions == {symbols[0]: 0, symbols[1]: 1}
    assert not cross_section.values.flags.writeable
    with pytest.raises(ValueError):
        cross_section.values["close"][0] = 0.0


def test_preloaded_daily_cross_section_vectorizes_derived_price_limits() -> None:
    symbols = ("000001.XSHE", "300001.XSHE")
    fields, values = _base_cross_section_values(symbols)
    fields["prev_close"] = "quote_prev_close"
    values[fields["prev_close"]] = {symbols[0]: 10.0, symbols[1]: 20.0}
    adapter = _CrossSectionAdapter(values)
    source = MatrixDataSource(
        matrix_adapter=adapter,
        stock_fields=fields,
        constraints=BacktestConstraints.realistic(),
    )
    dt = pd.Timestamp("2024-01-02")

    main = source.get_bar(SimpleNamespace(type="CS", order_book_id=symbols[0]), dt, "1d")
    chinext = source.get_bar(SimpleNamespace(type="CS", order_book_id=symbols[1]), dt, "1d")

    assert main is not None and chinext is not None
    assert main["limit_up"] == pytest.approx(11.0)
    assert main["limit_down"] == pytest.approx(9.0)
    assert chinext["limit_up"] == pytest.approx(24.0)
    assert chinext["limit_down"] == pytest.approx(16.0)
    assert len(adapter.calls) == 7


def test_preloaded_daily_cross_section_vectorizes_matrix_price_limits() -> None:
    symbols = ("000001.XSHE", "300001.XSHE")
    fields, values = _base_cross_section_values(symbols)
    values["limit_up"] = {symbols[0]: 11.5, symbols[1]: 25.0}
    values["limit_down"] = {symbols[0]: 8.5, symbols[1]: 15.0}
    constraints = BacktestConstraints.strict(
        limit_up_field="limit_up",
        limit_down_field="limit_down",
    )
    constraints.price_limit.sell_check = False
    adapter = _CrossSectionAdapter(values)
    source = MatrixDataSource(
        matrix_adapter=adapter,
        stock_fields=fields,
        constraints=constraints,
    )

    bar = source.get_bar(
        SimpleNamespace(type="CS", order_book_id=symbols[0]),
        pd.Timestamp("2024-01-02"),
        "1d",
    )

    assert bar is not None
    assert bar["limit_up"] == pytest.approx(11.5)
    assert np.isnan(bar["limit_down"])
    assert len(adapter.calls) == 8


class _PITHistoryAdapter:
    is_preloaded = True
    strict_preload = True

    def __init__(self) -> None:
        self.calls: list[tuple[str, pd.Timestamp, str, tuple[str, ...]]] = []

    def get_matrix(self, name: str, *, T, end: str, columns=None, **_kwargs):  # noqa: N803
        cutoff = pd.Timestamp(T).normalize()
        requested = tuple(columns or ("000001.XSHE", "600000.XSHG"))
        self.calls.append((name, cutoff, end, requested))
        dates = pd.date_range("2024-01-02", cutoff, freq="B", name="biz_date")
        base = 10.0 if name.endswith("prev_close") else 20.0
        all_values = {
            "000001.XSHE": np.arange(len(dates), dtype=float) + base,
            "600000.XSHG": np.arange(len(dates), dtype=float) + base + 100.0,
        }
        return pd.DataFrame(
            {symbol: all_values[symbol] for symbol in requested},
            index=dates,
        )


def test_preloaded_history_and_derived_limits_are_cut_off_at_current_bar() -> None:
    adapter = _PITHistoryAdapter()
    fields = {
        field: f"quote_{field}"
        for field in (
            "open",
            "high",
            "low",
            "close",
            "volume",
            "total_turnover",
            "prev_close",
        )
    }
    source = MatrixDataSource(
        matrix_adapter=adapter,
        stock_fields=fields,
        constraints=BacktestConstraints.realistic(),
    )
    source._structured_bars = lambda *_args: (_ for _ in ()).throw(  # type: ignore[method-assign]
        AssertionError("preloaded history must not use a full-history cache")
    )
    instrument = SimpleNamespace(type="CS", order_book_id="000001.XSHE")

    history = source.history_bars(
        instrument,
        2,
        "1d",
        None,
        pd.Timestamp("2024-01-04"),
    )

    assert len(history) == 2
    assert history.dtype.names[-2:] == ("limit_up", "limit_down")
    assert history["limit_up"].tolist() == pytest.approx([12.1, 13.2])
    assert history["limit_down"].tolist() == pytest.approx([9.9, 10.8])
    assert len(adapter.calls) == 7
    assert all(call[1] == pd.Timestamp("2024-01-04") for call in adapter.calls)
    assert all(call[2] == "2024-01-04" for call in adapter.calls)


def test_preloaded_close_history_panel_is_shared_across_instruments() -> None:
    adapter = _PITHistoryAdapter()
    fields = {
        field: f"quote_{field}"
        for field in ("open", "high", "low", "close", "volume", "total_turnover")
    }
    source = MatrixDataSource(matrix_adapter=adapter, stock_fields=fields)
    first = SimpleNamespace(type="CS", order_book_id="000001.XSHE")
    second = SimpleNamespace(type="CS", order_book_id="600000.XSHG")

    first_close = source.history_bars(
        first, 1, "1d", "close", pd.Timestamp("2024-01-04")
    )
    second_close = source.history_bars(
        second, 1, "1d", "close", pd.Timestamp("2024-01-04")
    )

    assert first_close.tolist() == [22.0]
    assert second_close.tolist() == [122.0]
    assert len(adapter.calls) == 1
    assert adapter.calls[0][0] == fields["close"]


def test_preloaded_history_prunes_unrequested_bar_fields() -> None:
    adapter = _PITHistoryAdapter()
    fields = {
        field: f"quote_{field}"
        for field in ("open", "high", "low", "close", "volume", "total_turnover")
    }
    source = MatrixDataSource(matrix_adapter=adapter, stock_fields=fields)
    instrument = SimpleNamespace(type="CS", order_book_id="000001.XSHE")

    volume = source.history_bars(
        instrument, 2, "1d", "volume", pd.Timestamp("2024-01-04")
    )

    assert volume.tolist() == [21.0, 22.0]
    assert [call[0] for call in adapter.calls] == [fields["close"], fields["volume"]]


def test_preloaded_history_cache_keeps_cutoffs_pit_isolated() -> None:
    adapter = _PITHistoryAdapter()
    fields = {
        field: f"quote_{field}"
        for field in ("open", "high", "low", "close", "volume", "total_turnover")
    }
    source = MatrixDataSource(
        matrix_adapter=adapter,
        stock_fields=fields,
        bar_cache_dates=2,
    )
    instrument = SimpleNamespace(type="CS", order_book_id="000001.XSHE")

    early = source.history_bars(
        instrument, 1, "1d", "close", pd.Timestamp("2024-01-03")
    )
    late = source.history_bars(
        instrument, 1, "1d", "close", pd.Timestamp("2024-01-04")
    )
    early_again = source.history_bars(
        instrument, 1, "1d", "close", pd.Timestamp("2024-01-03")
    )

    assert early.tolist() == [21.0]
    assert late.tolist() == [22.0]
    assert early_again.tolist() == early.tolist()
    assert len(adapter.calls) == 2


class _LargePITHistoryAdapter:
    is_preloaded = True
    strict_preload = True

    def __init__(self, symbols: tuple[str, ...]) -> None:
        self.symbols = symbols
        self.calls = 0

    def get_matrix(self, _name: str, *, T, end: str, **_kwargs):  # noqa: N803
        cutoff = pd.Timestamp(T).normalize()
        assert end == cutoff.strftime("%Y-%m-%d")
        self.calls += 1
        dates = pd.date_range("2024-01-02", cutoff, freq="B", name="biz_date")
        values = np.arange(len(dates), dtype=float)[:, None]
        return pd.DataFrame(
            np.broadcast_to(values, (len(dates), len(self.symbols))),
            index=dates,
            columns=self.symbols,
        )


def test_preloaded_close_history_is_one_adapter_call_for_full_market() -> None:
    symbols = tuple(f"{position:06d}.XSHE" for position in range(5_000))
    adapter = _LargePITHistoryAdapter(symbols)
    source = MatrixDataSource(
        matrix_adapter=adapter,
        stock_fields={"close": "quote_close"},
    )

    for symbol in symbols:
        history = source.history_bars(
            SimpleNamespace(type="CS", order_book_id=symbol),
            1,
            "1d",
            "close",
            pd.Timestamp("2024-01-04"),
        )
        assert history.tolist() == [2.0]

    assert adapter.calls == 1

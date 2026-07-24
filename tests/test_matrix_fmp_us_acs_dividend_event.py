"""FMP 美股现金分红事件 class-first matrix 契约回归。"""

from __future__ import annotations

import pandas as pd
import pytest

from matrix.fmp.us_acs_dividend_event import FmpUsAcsDividendEventMatrix
from quant_core.matrix.raw_loader import MatrixBuildError

_SESSIONS = pd.to_datetime(
    [
        "2024-01-05",
        "2024-01-08",
        "2024-01-09",
        "2024-01-10",
        "2024-01-11",
        "2024-01-12",
        "2024-01-15",
        "2024-01-16",
        "2024-01-17",
        "2024-01-18",
        "2024-01-19",
    ]
)


def _calendar(sessions: pd.DatetimeIndex = _SESSIONS) -> pd.DataFrame:
    index = pd.MultiIndex.from_arrays(
        [sessions, sessions],
        names=["ann_date", "biz_date"],
    )
    return pd.DataFrame({"us": 1.0}, index=index)


class _FakeContext:
    def __init__(
        self,
        raw: pd.DataFrame,
        *,
        calendar: pd.DataFrame | None = None,
        since: pd.Timestamp | None = None,
    ):
        self.raw = raw
        self.calendar = _calendar() if calendar is None else calendar
        self.since = since
        self.raw_calls: list[tuple[object, dict[str, object]]] = []
        self.matrix_calls: list[tuple[object, dict[str, object]]] = []

    def load_raw(self, dependency, **kwargs):
        self.raw_calls.append((dependency, kwargs))
        return self.raw.copy()

    def load_matrix(self, name, **kwargs):
        self.matrix_calls.append((name, kwargs))
        return self.calendar.copy()


def _row(
    *,
    symbol: str = "AAPL",
    ex_date: str = "2024-01-10",
    record_date: str = "2024-01-11",
    payment_date: str | None = "2024-01-13",
    declaration_date: str | None = "2024-01-08",
    adj_dividend: object = 0.10,
    dividend: object = 0.11,
) -> dict[str, object]:
    return {
        "symbol": symbol,
        "date": ex_date,
        "recordDate": record_date,
        "paymentDate": payment_date,
        "declarationDate": declaration_date,
        "adjDividend": adj_dividend,
        "dividend": dividend,
        "yield": 0.5,
        "frequency": "Quarterly",
    }


def test_dividend_matrix_maps_sessions_uses_adj_dividend_and_aggregates():
    raw = pd.DataFrame(
        [
            _row(
                record_date="2024-01-11",
                payment_date="2024-01-13",
                declaration_date="2024-01-08",
                adj_dividend=0.10,
                dividend=0.11,
            ),
            _row(
                record_date="2024-01-12",
                payment_date="2024-01-14",
                declaration_date="2024-01-09",
                adj_dividend=0.20,
                dividend=0.21,
            ),
        ]
    )
    since = pd.Timestamp("2024-01-01")
    ctx = _FakeContext(raw, since=since)

    events = FmpUsAcsDividendEventMatrix().build(ctx)

    assert len(events) == 1
    event = events.iloc[0]
    assert event["order_book_id"] == "AAPL"
    assert event["announcement_date"] == pd.Timestamp("2024-01-08")
    assert event["ex_dividend_date"] == pd.Timestamp("2024-01-10")
    assert event["book_closure_date"] == pd.Timestamp("2024-01-09")
    assert event["payable_date"] == pd.Timestamp("2024-01-15")
    assert event["dividend_cash_before_tax"] == pytest.approx(0.30)
    assert event["provider_dividend_sum"] == pytest.approx(0.32)
    assert event["provider_record_dates"] == "2024-01-11;2024-01-12"
    assert event["provider_payment_dates"] == "2024-01-13;2024-01-14"
    assert event["round_lot"] == 1
    assert event["raw_event_count"] == 2
    assert len(event["raw_event_sha256"]) == 64

    dependency, kwargs = ctx.raw_calls[0]
    assert dependency.ref == ".data/raw/fmp/us_acs_dividend_event"
    assert kwargs["date_col"] == "date"
    assert kwargs["start"] == since
    assert kwargs["loader"]["overlap_days"] == 180
    assert ctx.matrix_calls == [
        ("fmp_us_all_market_trading_calendar_1d_is_open", {"keep_ann": True})
    ]


def test_dividend_matrix_rejects_non_session_ex_date():
    raw = pd.DataFrame([_row(ex_date="2024-01-13")])

    with pytest.raises(MatrixBuildError, match="ex-date 非官方 US session"):
        FmpUsAcsDividendEventMatrix().build(_FakeContext(raw))


def test_dividend_matrix_rejects_overlapping_receivables():
    raw = pd.DataFrame(
        [
            _row(
                ex_date="2024-01-10",
                payment_date="2024-01-17",
                adj_dividend=0.10,
            ),
            _row(
                ex_date="2024-01-15",
                record_date="2024-01-16",
                payment_date="2024-01-19",
                declaration_date="2024-01-12",
                adj_dividend=0.20,
            ),
        ]
    )

    with pytest.raises(MatrixBuildError, match="跨期重叠"):
        FmpUsAcsDividendEventMatrix().build(_FakeContext(raw))


def test_dividend_matrix_rejects_same_ex_date_with_conflicting_payable_sessions():
    raw = pd.DataFrame(
        [
            _row(payment_date="2024-01-13", adj_dividend=0.10),
            _row(
                record_date="2024-01-12",
                payment_date="2024-01-16",
                adj_dividend=0.20,
            ),
        ]
    )

    with pytest.raises(MatrixBuildError, match="同 ex-date payable 不唯一"):
        FmpUsAcsDividendEventMatrix().build(_FakeContext(raw))


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda frame: frame.assign(adjDividend=-0.1), "adjDividend 含负值"),
        (lambda frame: frame.assign(adjDividend="bad"), "adjDividend 含空/无穷"),
        (
            lambda frame: frame.assign(declarationDate="2024-01-11"),
            "日期逆序",
        ),
        (lambda frame: frame.assign(paymentDate="2024-01-09"), "日期逆序"),
    ],
)
def test_dividend_matrix_fails_closed_on_invalid_event_data(mutation, message: str):
    raw = mutation(pd.DataFrame([_row()]))

    with pytest.raises(MatrixBuildError, match=message):
        FmpUsAcsDividendEventMatrix().build(_FakeContext(raw))

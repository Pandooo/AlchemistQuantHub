"""FMP 分红事件 raw 拉取契约回归。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from data.pipeline.sources.fmp.fetcher import FmpFetcher

_REQUIRED_FIELDS = (
    "symbol",
    "date",
    "recordDate",
    "paymentDate",
    "declarationDate",
    "adjDividend",
    "dividend",
    "yield",
    "frequency",
)
_DATE_FIELDS = ("date", "recordDate", "paymentDate", "declarationDate")
_NUMERIC_FIELDS = ("adjDividend", "dividend", "yield")


def _row(
    date: str,
    *,
    symbol: str | None = None,
    adj_dividend: object = "0.24",
) -> dict[str, object]:
    row: dict[str, object] = {
        "date": date,
        "recordDate": "2024-02-12",
        "paymentDate": "2024-02-15",
        "declarationDate": "2024-01-25",
        "adjDividend": adj_dividend,
        "dividend": "0.24",
        "yield": "0.5",
        "frequency": "Quarterly",
    }
    if symbol is not None:
        row["symbol"] = symbol
    return row


def _fetch_one(fetcher: FmpFetcher, symbol: str = "aapl") -> pd.DataFrame:
    return fetcher._fetch_one_symbol_event(
        symbol=symbol,
        endpoint="dividends",
        date_from="2024-01-01",
        date_to="2024-12-31",
        date_col="date",
        date_fields=_DATE_FIELDS,
        numeric_fields=_NUMERIC_FIELDS,
        required_fields=_REQUIRED_FIELDS,
    )


def test_symbol_event_requests_full_history_once_then_filters_locally(
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[tuple[str, dict[str, object], dict[str, object]]] = []

    def fake_request(
        endpoint: str,
        params: dict[str, object],
        **kwargs: object,
    ) -> list[dict[str, object]]:
        calls.append((endpoint, params, kwargs))
        return [
            _row("2023-12-29"),
            _row("2024-02-09"),
            _row("2025-01-03"),
        ]

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)
    frame = _fetch_one(FmpFetcher())

    assert calls == [
        (
            "dividends",
            {"symbol": "AAPL"},
            {"max_retries": 8, "timeout": 90},
        )
    ]
    assert frame["symbol"].tolist() == ["AAPL"]
    assert frame["date"].tolist() == [pd.Timestamp("2024-02-09")]
    assert frame["adjDividend"].tolist() == [pytest.approx(0.24)]
    assert pd.api.types.is_datetime64_ns_dtype(frame["paymentDate"])
    assert pd.api.types.is_float_dtype(frame["yield"])


def test_symbol_event_normalizes_provider_optional_date_sentinels_to_missing(
    monkeypatch: pytest.MonkeyPatch,
):
    row = _row("2024-02-09")
    row["recordDate"] = "0000-00-00"
    row["declarationDate"] = "0001-01-01"
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        lambda *_args, **_kwargs: [row],
    )

    frame = _fetch_one(FmpFetcher())

    assert pd.isna(frame.loc[0, "recordDate"])
    assert pd.isna(frame.loc[0, "declarationDate"])
    assert frame.loc[0, "paymentDate"] == pd.Timestamp("2024-02-15")


def test_symbol_event_manifest_declares_full_history_request_shape(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    universe_dir = tmp_path / "us_acs_info"
    universe_dir.mkdir()
    pd.DataFrame({"symbol": ["aapl"]}).to_parquet(
        universe_dir / "snapshot.parquet",
        index=False,
    )
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        lambda *_args, **_kwargs: [_row("2024-02-09", symbol="AAPL")],
    )
    config: dict[str, Any] = {
        "mode": "symbol_event",
        "endpoint": "dividends",
        "universe_dataset": "us_acs_info",
        "universe_filename": "snapshot.parquet",
        "start_date": "2024-01-01",
        "end_date": "2024-12-31",
        "date_col": "date",
        "date_fields": list(_DATE_FIELDS),
        "numeric_fields": list(_NUMERIC_FIELDS),
        "required_raw_fields": list(_REQUIRED_FIELDS),
        "required_finite_fields": ["adjDividend"],
        "required_symbols": ["AAPL"],
        "symbol_workers": 1,
        "sleep": 0,
        "emit_fetch_manifest": True,
        "require_complete_universe": True,
    }

    results = list(FmpFetcher(tmp_path).fetch("us_acs_dividend_event", config))

    assert len(results) == 2
    manifest = results[0].metadata["universe_manifest"]
    assert manifest["requestShape"] == (
        "one full-history request per symbol; filter locally to query range"
    )
    assert manifest["universeSymbols"] == ["AAPL"]
    assert manifest["queryFrom"] == "2024-01-01"
    assert manifest["queryTo"] == "2024-12-31"
    assert results[1].metadata == {
        "symbol": "AAPL",
        "empty": False,
        "had_existing_data": False,
    }


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"date": "2024-02-09"}, "必须返回 list"),
        ([_row("2024-02-09"), "bad row"], "含非对象记录"),
        ([_row("2024-02-09", symbol="MSFT")], "provider symbol 不匹配"),
        (
            [{key: value for key, value in _row("2024-02-09").items() if key != "yield"}],
            "缺必需 raw 字段",
        ),
        ([_row("not-a-date")], "date 含无效日期"),
        ([_row("")], "主事件日期含空值"),
        ([_row("2024-02-09", adj_dividend="not-a-number")], "adjDividend 含非数值"),
    ],
)
def test_symbol_event_rejects_malformed_provider_payload(
    monkeypatch: pytest.MonkeyPatch,
    payload: object,
    message: str,
):
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        lambda *_args, **_kwargs: payload,
    )

    with pytest.raises(RuntimeError, match=message):
        _fetch_one(FmpFetcher())


def test_symbol_event_pipeline_surfaces_symbol_error_instead_of_silent_empty(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        lambda *_args, **_kwargs: {"unexpected": "mapping"},
    )
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.mask_key",
        lambda value: value,
    )
    config = {
        "mode": "symbol_event",
        "endpoint": "dividends",
        "symbols": ["AAPL"],
        "start_date": "2024-01-01",
        "end_date": "2024-12-31",
        "date_col": "date",
        "date_fields": list(_DATE_FIELDS),
        "numeric_fields": list(_NUMERIC_FIELDS),
        "required_raw_fields": list(_REQUIRED_FIELDS),
        "symbol_workers": 1,
        "sleep": 0,
    }

    results = list(FmpFetcher(tmp_path).fetch("us_acs_dividend_event", config))

    assert len(results) == 1
    assert results[0].df.empty
    assert results[0].metadata["symbol"] == "AAPL"
    assert "必须返回 list" in results[0].metadata["error"]

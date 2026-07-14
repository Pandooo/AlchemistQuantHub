"""FMP 官方美股交易日历 raw 管线契约回归。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from data.pipeline.sources.fmp.fetcher import FmpFetcher
from data.pipeline.sources.fmp.pipeline import FmpPipeline
from data.pipeline.sources.fmp.storage import FmpStorage

EXCHANGES = ("NASDAQ", "NYSE", "AMEX")
DATE_FROM = "2005-01-01"
DATE_TO = "2026-07-14"


def _dataset_config(**overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "mode": "exchange_calendar",
        "holidays_endpoint": "holidays-by-exchange",
        "market_hours_endpoint": "exchange-market-hours",
        "exchanges": list(EXCHANGES),
        "start_date": DATE_FROM,
        "end_date": DATE_TO,
        "date_col": "date",
        "dedup_keys": ["queryExchange", "date"],
        "sleep": 0,
    }
    config.update(overrides)
    return config


def _pipeline_config() -> dict[str, Any]:
    return {
        "source_name": "fmp",
        "cache_root": "fmp",
        "defaults": {
            "start_year": 2005,
            "date_col": "date",
            "dedup_keys": ["queryExchange", "date"],
        },
        "update": {"overlap_days": 5},
        "datasets": {"us_exchange_calendar": _dataset_config()},
    }


def _holiday_rows(exchange: str) -> list[dict[str, Any]]:
    return [
        {
            "exchange": exchange,
            "date": "2026-07-03",
            "name": "Independence Day",
            "isClosed": True,
            "adjOpenTime": None,
            "adjCloseTime": None,
            "isFullyClosed": None,
            "providerExtension": f"full-{exchange}",
        },
        {
            "exchange": exchange,
            "date": "2025-11-28",
            "name": "Thanksgiving Early Close",
            "isClosed": None,
            "adjOpenTime": None,
            "adjCloseTime": "13:00",
            "isFullyClosed": False,
            "providerExtension": f"early-{exchange}",
        },
    ]


def _market_hours(exchange: str) -> list[dict[str, Any]]:
    return [
        {
            "exchange": exchange,
            "openingHour": "09:30",
            "closingHour": "16:00",
            "timezone": "America/New_York",
            "isMarketOpen": False,
        }
    ]


def test_exchange_calendar_fetches_each_exchange_in_order_and_preserves_schema(monkeypatch):
    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_request(endpoint: str, params: dict[str, Any], **_kwargs: Any):
        calls.append((endpoint, dict(params)))
        exchange = str(params["exchange"])
        if endpoint == "holidays-by-exchange":
            return _holiday_rows(exchange)
        if endpoint == "exchange-market-hours":
            return _market_hours(exchange)
        raise AssertionError(f"unexpected endpoint: {endpoint}")

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)

    results = list(FmpFetcher().fetch("us_exchange_calendar", _dataset_config()))

    holiday_calls = [params for endpoint, params in calls if endpoint == "holidays-by-exchange"]
    market_hours_calls = [params for endpoint, params in calls if endpoint == "exchange-market-hours"]
    assert holiday_calls == [{"exchange": exchange, "from": DATE_FROM, "to": DATE_TO} for exchange in EXCHANGES]
    assert market_hours_calls == [{"exchange": exchange} for exchange in EXCHANGES]
    assert len(calls) == 2 * len(EXCHANGES)
    assert len(results) == 1
    frame = results[0].df
    assert len(frame) == 2 * len(EXCHANGES)
    assert {
        "exchange",
        "date",
        "name",
        "isClosed",
        "adjOpenTime",
        "adjCloseTime",
        "isFullyClosed",
        "providerExtension",
        "queryExchange",
        "queryFrom",
        "queryTo",
        "provenance",
        "fetchedAtUtc",
    } <= set(frame.columns)
    assert str(frame["isClosed"].dtype) == "boolean"
    assert str(frame["isFullyClosed"].dtype) == "boolean"
    assert pd.api.types.is_datetime64_ns_dtype(frame["date"].dtype)
    assert set(frame["queryExchange"]) == set(EXCHANGES)
    assert set(frame["queryFrom"]) == {DATE_FROM}
    assert set(frame["queryTo"]) == {DATE_TO}
    assert set(frame["provenance"]) == {"fmp:stable/holidays-by-exchange"}
    assert frame["fetchedAtUtc"].astype(str).str.len().gt(0).all()

    full_close = frame.loc[(frame["queryExchange"] == "NASDAQ") & (frame["date"] == pd.Timestamp("2026-07-03"))].iloc[0]
    early_close = frame.loc[(frame["queryExchange"] == "NASDAQ") & (frame["date"] == pd.Timestamp("2025-11-28"))].iloc[
        0
    ]
    assert bool(full_close["isClosed"])
    assert pd.isna(full_close["isFullyClosed"])
    assert pd.isna(early_close["isClosed"])
    assert not bool(early_close["isFullyClosed"])
    assert early_close["adjCloseTime"] == "13:00"
    assert set(frame["providerExtension"]) == {f"full-{exchange}" for exchange in EXCHANGES} | {
        f"early-{exchange}" for exchange in EXCHANGES
    }


@pytest.mark.parametrize(
    ("failure_kind", "error_pattern"),
    [
        ("exchange_mismatch", r"exchange|交易所"),
        ("out_of_range", r"range|范围|越界"),
        ("duplicate", r"duplicate|重复"),
    ],
)
def test_exchange_calendar_rejects_invalid_provider_rows(
    monkeypatch,
    failure_kind: str,
    error_pattern: str,
):
    def fake_request(endpoint: str, params: dict[str, Any], **_kwargs: Any):
        exchange = str(params["exchange"])
        if endpoint == "exchange-market-hours":
            return _market_hours(exchange)

        rows = _holiday_rows(exchange)
        if exchange == "NASDAQ" and failure_kind == "exchange_mismatch":
            rows[0]["exchange"] = "NYSE"
        elif exchange == "NASDAQ" and failure_kind == "out_of_range":
            rows[0]["date"] = "2004-12-31"
        elif exchange == "NASDAQ" and failure_kind == "duplicate":
            rows.append(dict(rows[0]))
        return rows

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)

    with pytest.raises((RuntimeError, ValueError), match=error_pattern):
        list(FmpFetcher().fetch("us_exchange_calendar", _dataset_config()))


def test_exchange_calendar_partial_request_failure_yields_nothing(monkeypatch):
    calls: list[tuple[str, str]] = []

    def fake_request(endpoint: str, params: dict[str, Any], **_kwargs: Any):
        exchange = str(params["exchange"])
        calls.append((endpoint, exchange))
        if endpoint == "exchange-market-hours" and exchange == "NYSE":
            raise RuntimeError("fixture partial failure")
        if endpoint == "holidays-by-exchange":
            return _holiday_rows(exchange)
        return _market_hours(exchange)

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)

    iterator = FmpFetcher().fetch("us_exchange_calendar", _dataset_config())
    with pytest.raises(RuntimeError, match="partial failure"):
        next(iterator)
    assert calls[-1] == ("exchange-market-hours", "NYSE")
    holiday_exchanges = [exchange for endpoint, exchange in calls if endpoint == "holidays-by-exchange"]
    market_hours_exchanges = [exchange for endpoint, exchange in calls if endpoint == "exchange-market-hours"]
    assert holiday_exchanges == list(EXCHANGES[: len(holiday_exchanges)])
    assert market_hours_exchanges == ["NASDAQ", "NYSE"]


def test_exchange_calendar_update_is_always_full_replace(monkeypatch):
    pipeline = FmpPipeline(config=_pipeline_config())
    calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def fake_run_dataset(name: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        calls.append((name, args, kwargs))
        return {"dataset": name, "rows": 711, "errors": 0}

    monkeypatch.setattr(pipeline, "run_dataset", fake_run_dataset)

    result = pipeline.update_dataset("us_exchange_calendar")

    assert result == {"dataset": "us_exchange_calendar", "rows": 711, "errors": 0}
    assert len(calls) == 1
    name, args, kwargs = calls[0]
    assert name == "us_exchange_calendar"
    assert args == ()
    assert kwargs["force"] is True
    assert kwargs["replace"] is True
    assert kwargs.get("incremental_start") is None


def test_storage_save_json_is_atomic_and_verify_ignores_json(tmp_path: Path, monkeypatch):
    storage = FmpStorage(tmp_path)
    dataset = "us_exchange_calendar"
    target = tmp_path / dataset / "market_hours.json"
    replacements: list[tuple[Path, Path]] = []
    original_replace = Path.replace

    def recording_replace(source: Path, destination: Path):
        replacements.append((source, Path(destination)))
        return original_replace(source, destination)

    monkeypatch.setattr(Path, "replace", recording_replace)

    storage.save_json(
        {"provider": "FMP", "description": "美股市场常规开闭市时间"},
        dataset,
        filename="market_hours.json",
    )
    storage.save(
        pd.DataFrame(
            {
                "queryExchange": ["NASDAQ"],
                "date": pd.to_datetime(["2026-07-03"]),
                "isClosed": pd.Series([True], dtype="boolean"),
            }
        ),
        dataset,
        dedup_keys=["queryExchange", "date"],
        year=2026,
        write_mode="replace",
    )

    assert replacements
    json_replacements = [pair for pair in replacements if pair[1] == target]
    assert len(json_replacements) == 1
    assert json_replacements[0][0] != target
    assert json.loads(target.read_text(encoding="utf-8")) == {
        "provider": "FMP",
        "description": "美股市场常规开闭市时间",
    }
    assert "美股市场" in target.read_text(encoding="utf-8")
    assert not list((tmp_path / dataset).glob("*.tmp"))

    verification = storage.verify_dataset(dataset)
    assert verification["exists"] is True
    assert verification["files"] == 1
    assert verification["schemas"] == {"2026": 3}
    assert verification["inconsistent"] is False

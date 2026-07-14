"""FMP us_acs_info 多 endpoint 字段级合并回归。"""

from __future__ import annotations

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from data.pipeline.sources.fmp.fetcher import (
    merge_us_acs_info_sources,
    restrict_us_acs_info_to_existing_symbols,
)

AS_OF_DATE = pd.Timestamp("2026-07-14")


def _screener_fixture() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "symbol": "BOTH",
                "companyName": "Screener Company Name",
                "exchange": "Nasdaq Global Select",
                "exchangeShortName": "NASDAQ",
                "country": "US",
                "sector": "Technology",
                "marketCap": 123_456.0,
                "isEtf": False,
                "isFund": False,
                "isActivelyTrading": True,
                "ipoDate": "2010-01-01",
                "delistedDate": "2099-01-01",
            },
            {
                "symbol": "SCREEN_ONLY",
                "companyName": "Screener Only Inc.",
                "exchange": "New York Stock Exchange",
                "exchangeShortName": "NYSE",
                "country": "US",
                "sector": "Industrials",
                "marketCap": 654_321.0,
                "isEtf": False,
                "isFund": False,
                "isActivelyTrading": True,
                "ipoDate": "2015-05-05",
                "delistedDate": None,
            },
        ]
    )


def _delisted_fixture() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "symbol": "BOTH",
                "companyName": "Delisted Endpoint Name",
                "exchange": "NASDAQ",
                "ipoDate": "2001-02-03",
                "delistedDate": "2022-06-30",
            },
            {
                "symbol": "DELISTED_ONLY",
                "companyName": "Delisted Only Ltd.",
                "exchange": "AMEX",
                "ipoDate": "2005-03-04",
                "delistedDate": "2020-07-08",
            },
        ]
    )


def test_merge_coalesces_endpoint_dates_and_preserves_screener_fields_and_sources():
    merged = merge_us_acs_info_sources(
        _screener_fixture(),
        _delisted_fixture(),
        as_of_date=AS_OF_DATE,
    ).set_index("symbol")

    assert set(merged.index) == {"BOTH", "SCREEN_ONLY", "DELISTED_ONLY"}

    overlap = merged.loc["BOTH"]
    assert overlap["ipoDate"] == pd.Timestamp("2001-02-03")
    assert overlap["delistedDate"] == pd.Timestamp("2022-06-30")
    assert overlap["ipoDate_source"] == "fmp:delisted-companies"
    assert overlap["delistedDate_source"] == "fmp:delisted-companies"
    assert overlap["universe_source"] == "company-screener+delisted-companies"

    assert overlap["companyName"] == "Screener Company Name"
    assert overlap["exchange"] == "Nasdaq Global Select"
    assert overlap["exchangeShortName"] == "NASDAQ"
    assert overlap["sector"] == "Technology"
    assert overlap["marketCap"] == 123_456.0
    assert bool(overlap["isActivelyTrading"]) is True

    screener_only = merged.loc["SCREEN_ONLY"]
    assert screener_only["universe_source"] == "company-screener"
    assert screener_only["ipoDate"] == pd.Timestamp("2015-05-05")
    assert screener_only["ipoDate_source"] == "fmp:company-screener"
    assert pd.isna(screener_only["delistedDate"])
    assert pd.isna(screener_only["delistedDate_source"])

    delisted_only = merged.loc["DELISTED_ONLY"]
    assert delisted_only["universe_source"] == "delisted-companies"
    assert delisted_only["ipoDate"] == pd.Timestamp("2005-03-04")
    assert delisted_only["delistedDate"] == pd.Timestamp("2020-07-08")
    assert delisted_only["ipoDate_source"] == "fmp:delisted-companies"
    assert delisted_only["delistedDate_source"] == "fmp:delisted-companies"
    assert delisted_only["country"] == "US"
    assert delisted_only["exchangeShortName"] == "AMEX"
    assert bool(delisted_only["isEtf"]) is False
    assert bool(delisted_only["isFund"]) is False
    assert bool(delisted_only["isActivelyTrading"]) is False
    assert delisted_only["as_of_date"] == AS_OF_DATE


def test_merge_selects_latest_duplicate_delisted_record_as_one_coherent_row():
    delisted = pd.DataFrame(
        [
            {
                "symbol": "DUP",
                "companyName": "Older Identity",
                "exchange": "NYSE",
                "ipoDate": "1990-01-01",
                "delistedDate": "2020-01-02",
            },
            {
                "symbol": "DUP",
                "companyName": "Latest Identity",
                "exchange": "NASDAQ",
                "ipoDate": "2010-03-04",
                "delistedDate": "2024-05-06",
            },
        ]
    )

    merged = merge_us_acs_info_sources(
        pd.DataFrame(columns=["symbol"]),
        delisted,
        as_of_date=AS_OF_DATE,
    ).set_index("symbol")

    assert list(merged.index) == ["DUP"]
    latest = merged.loc["DUP"]
    assert latest["companyName"] == "Latest Identity"
    assert latest["exchange"] == "NASDAQ"
    assert latest["ipoDate"] == pd.Timestamp("2010-03-04")
    assert latest["delistedDate"] == pd.Timestamp("2024-05-06")


def test_merge_is_stable_when_both_endpoint_input_orders_are_reversed():
    screener = _screener_fixture()
    delisted = pd.concat(
        [
            _delisted_fixture(),
            pd.DataFrame(
                [
                    {
                        "symbol": "BOTH",
                        "companyName": "Older Delisted Record",
                        "exchange": "NYSE",
                        "ipoDate": "1999-01-01",
                        "delistedDate": "2020-01-01",
                    }
                ]
            ),
        ],
        ignore_index=True,
    )

    forward = merge_us_acs_info_sources(screener, delisted, as_of_date=AS_OF_DATE)
    reversed_inputs = merge_us_acs_info_sources(
        screener.iloc[::-1].reset_index(drop=True),
        delisted.iloc[::-1].reset_index(drop=True),
        as_of_date=AS_OF_DATE,
    )

    assert_frame_equal(forward, reversed_inputs)


def test_refresh_can_freeze_existing_candidate_symbols_without_silent_drift(tmp_path):
    snapshot = tmp_path / "snapshot.parquet"
    pd.DataFrame({"symbol": ["KEEP_B", "KEEP_A"]}).to_parquet(snapshot, index=False)
    provider = pd.DataFrame(
        {
            "symbol": ["NEW_CANDIDATE", "KEEP_A", "KEEP_B"],
            "ipoDate": pd.to_datetime(["2026-01-01", "2001-01-01", "2002-01-01"]),
        }
    )

    restricted, audit = restrict_us_acs_info_to_existing_symbols(provider, snapshot)

    assert restricted["symbol"].tolist() == ["KEEP_A", "KEEP_B"]
    assert audit == {
        "applied": True,
        "existing_symbols": 2,
        "provider_symbols": 3,
        "dropped_new_symbols": 1,
        "dropped_new_symbol_sample": ["NEW_CANDIDATE"],
    }

    with pytest.raises(RuntimeError, match="拒绝静默收缩"):
        restrict_us_acs_info_to_existing_symbols(
            provider.loc[provider["symbol"] != "KEEP_B"],
            snapshot,
        )

"""FMP us_acs_info 多 endpoint 字段级合并回归。"""

from __future__ import annotations

import hashlib
from datetime import date

import numpy as np
import pandas as pd
import pyarrow as pa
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
        "existing_symbols_sha256": hashlib.sha256(b"KEEP_A\nKEEP_B").hexdigest(),
        "provider_symbols": 3,
        "current_filtered_provider_symbols": 3,
        "current_unfiltered_provider_symbols": 3,
        "dropped_new_symbols": 1,
        "dropped_new_symbol_sample": ["NEW_CANDIDATE"],
        "dropped_new_symbol_symbols": ["NEW_CANDIDATE"],
        "legacy_provenance_gaps": [],
        "selection_sources": {
            "current_filtered": {
                "count": 2,
                "symbols": ["KEEP_A", "KEEP_B"],
            },
            "current_unfiltered_preserved": {"count": 0, "symbols": []},
            "existing_snapshot_carry_forward": {"count": 0, "symbols": []},
        },
    }


def test_freeze_preserves_current_unfiltered_rows_and_carries_forward_endpoint_misses(
    tmp_path,
):
    snapshot = tmp_path / "snapshot.parquet"
    pd.DataFrame(
        [
            {
                "symbol": "FILTERED",
                "companyName": "Old Filtered",
                "universe_source": "old:filtered",
                "ipoDate_source": "old:filtered",
                "as_of_date": pd.Timestamp("2026-07-13"),
            },
            {
                "symbol": "PRESERVED",
                "companyName": "Old Preserved",
                "universe_source": "old:preserved",
                "ipoDate_source": "old:preserved",
                "as_of_date": pd.Timestamp("2026-07-13"),
            },
            {
                "symbol": "CARRY",
                "companyName": "Old Carry",
                "universe_source": "old:carry",
                "ipoDate_source": "old:carry",
                "as_of_date": pd.Timestamp("2026-07-13"),
            },
        ]
    ).to_parquet(snapshot, index=False)
    current_filtered = pd.DataFrame(
        [
            {
                "symbol": "FILTERED",
                "companyName": "Current Filtered",
                "universe_source": "company-screener",
                "ipoDate_source": "fmp:company-screener",
                "as_of_date": AS_OF_DATE,
            },
            {
                "symbol": "NEW_FILTERED",
                "companyName": "New Filtered",
                "universe_source": "company-screener",
                "ipoDate_source": "fmp:company-screener",
                "as_of_date": AS_OF_DATE,
            },
        ]
    )
    current_unfiltered = pd.DataFrame(
        [
            {
                "symbol": "FILTERED",
                "companyName": "Unfiltered Shadow",
                "universe_source": "delisted-companies",
                "ipoDate_source": "fmp:delisted-companies",
                "as_of_date": AS_OF_DATE,
            },
            {
                "symbol": "PRESERVED",
                "companyName": "Current Preserved",
                "universe_source": "company-screener+delisted-companies",
                "ipoDate_source": "fmp:delisted-companies",
                "as_of_date": AS_OF_DATE,
            },
            {
                "symbol": "NEW_FILTERED",
                "companyName": "New Filtered",
                "universe_source": "company-screener",
                "ipoDate_source": "fmp:company-screener",
                "as_of_date": AS_OF_DATE,
            },
            {
                "symbol": "NEW_UNFILTERED",
                "companyName": "New Unfiltered",
                "universe_source": "delisted-companies",
                "ipoDate_source": "fmp:delisted-companies",
                "as_of_date": AS_OF_DATE,
            },
        ]
    )

    restricted, audit = restrict_us_acs_info_to_existing_symbols(
        current_filtered,
        snapshot,
        current_unfiltered=current_unfiltered,
    )
    restricted = restricted.set_index("symbol")

    assert list(restricted.index) == ["CARRY", "FILTERED", "PRESERVED"]
    assert restricted.loc["FILTERED", "companyName"] == "Current Filtered"
    assert restricted.loc["FILTERED", "universe_source"] == "company-screener"
    assert restricted.loc["PRESERVED", "companyName"] == "Current Preserved"
    assert restricted.loc["PRESERVED", "universe_source"] == "company-screener+delisted-companies"
    assert restricted.loc["PRESERVED", "ipoDate_source"] == "fmp:delisted-companies"
    assert restricted.loc["PRESERVED", "as_of_date"] == AS_OF_DATE
    assert restricted.loc["CARRY", "companyName"] == "Old Carry"
    assert restricted.loc["CARRY", "universe_source"] == "old:carry"
    assert restricted.loc["CARRY", "as_of_date"] == pd.Timestamp("2026-07-13")

    assert audit["provider_symbols"] == 2
    assert audit["current_unfiltered_provider_symbols"] == 4
    assert audit["dropped_new_symbol_symbols"] == ["NEW_FILTERED"]
    assert audit["selection_sources"] == {
        "current_filtered": {"count": 1, "symbols": ["FILTERED"]},
        "current_unfiltered_preserved": {"count": 1, "symbols": ["PRESERVED"]},
        "existing_snapshot_carry_forward": {"count": 1, "symbols": ["CARRY"]},
    }


def test_freeze_rejects_filtered_symbol_absent_from_unfiltered_endpoint_rows(tmp_path):
    snapshot = tmp_path / "snapshot.parquet"
    pd.DataFrame({"symbol": ["KEEP"]}).to_parquet(snapshot, index=False)

    with pytest.raises(ValueError, match="unfiltered snapshot 不存在"):
        restrict_us_acs_info_to_existing_symbols(
            pd.DataFrame({"symbol": ["KEEP"]}),
            snapshot,
            current_unfiltered=pd.DataFrame({"symbol": ["OTHER"]}),
        )


def test_freeze_rejects_empty_existing_symbol_set(tmp_path):
    snapshot = tmp_path / "snapshot.parquet"
    pd.DataFrame({"symbol": pd.Series(dtype="string")}).to_parquet(snapshot, index=False)

    with pytest.raises(ValueError, match="symbol 集为空"):
        restrict_us_acs_info_to_existing_symbols(
            pd.DataFrame({"symbol": ["CURRENT"]}),
            snapshot,
        )


def test_freeze_schema_prefers_current_union_and_never_backfills_provider_rows(tmp_path):
    snapshot = tmp_path / "snapshot.parquet"
    pd.DataFrame(
        [
            {
                "symbol": "FILTERED",
                "providerShared": "old-filtered",
                "existingOnly": "old-filtered-only",
            },
            {
                "symbol": "PRESERVED",
                "providerShared": "old-preserved",
                "existingOnly": "old-preserved-only",
            },
            {
                "symbol": "CARRY",
                "providerShared": "old-carry",
                "existingOnly": "old-carry-only",
            },
        ]
    ).to_parquet(snapshot, index=False)
    current_unfiltered = pd.DataFrame(
        [
            {
                "symbol": "FILTERED",
                "unfilteredOnly": "unfiltered-shadow",
                "providerShared": "unfiltered-shadow",
            },
            {
                "symbol": "PRESERVED",
                "unfilteredOnly": "current-preserved",
                "providerShared": pd.NA,
            },
        ]
    )
    current_filtered = pd.DataFrame(
        [
            {
                "symbol": "FILTERED",
                "providerShared": pd.NA,
                "filteredOnly": "current-filtered",
            }
        ]
    )

    restricted, _ = restrict_us_acs_info_to_existing_symbols(
        current_filtered,
        snapshot,
        current_unfiltered=current_unfiltered,
    )

    assert restricted.columns.tolist() == [
        "symbol",
        "unfilteredOnly",
        "providerShared",
        "filteredOnly",
        "existingOnly",
    ]
    rows = restricted.set_index("symbol")
    assert pd.isna(rows.loc["FILTERED", "providerShared"])
    assert pd.isna(rows.loc["FILTERED", "existingOnly"])
    assert pd.isna(rows.loc["PRESERVED", "providerShared"])
    assert pd.isna(rows.loc["PRESERVED", "existingOnly"])
    assert rows.loc["CARRY", "providerShared"] == "old-carry"
    assert rows.loc["CARRY", "existingOnly"] == "old-carry-only"


def test_freeze_audits_only_carry_forward_legacy_provenance_gaps(tmp_path):
    snapshot = tmp_path / "snapshot.parquet"
    pd.DataFrame(
        [
            {
                "symbol": "CARRY_B",
                "ipoDate": pd.Timestamp("2002-02-02"),
                "delistedDate": pd.NaT,
            },
            {
                "symbol": "CURRENT",
                "ipoDate": pd.Timestamp("2003-03-03"),
                "delistedDate": pd.NaT,
            },
            {
                "symbol": "CARRY_A",
                "ipoDate": pd.Timestamp("2001-01-01"),
                "delistedDate": pd.Timestamp("2020-04-05"),
            },
        ]
    ).to_parquet(snapshot, index=False)
    current = pd.DataFrame(
        [
            {
                "symbol": "CURRENT",
                "ipoDate": pd.Timestamp("2013-03-03"),
                "ipoDate_source": "",
                "delistedDate": pd.NaT,
                "delistedDate_source": pd.NA,
            }
        ]
    )

    restricted, audit = restrict_us_acs_info_to_existing_symbols(current, snapshot)

    assert audit["legacy_provenance_gaps"] == [
        {
            "symbol": "CARRY_A",
            "date_field": "delistedDate",
            "source_field": "delistedDate_source",
            "reason": "pre_provenance_snapshot",
        },
        {
            "symbol": "CARRY_A",
            "date_field": "ipoDate",
            "source_field": "ipoDate_source",
            "reason": "pre_provenance_snapshot",
        },
        {
            "symbol": "CARRY_B",
            "date_field": "ipoDate",
            "source_field": "ipoDate_source",
            "reason": "pre_provenance_snapshot",
        },
    ]
    carried = restricted.set_index("symbol")
    assert carried.loc["CARRY_A", "ipoDate"] == pd.Timestamp("2001-01-01")
    assert carried.loc["CARRY_A", "delistedDate"] == pd.Timestamp("2020-04-05")
    assert pd.isna(carried.loc["CARRY_A", "ipoDate_source"])
    assert pd.isna(carried.loc["CARRY_A", "delistedDate_source"])


def test_freeze_canonicalizes_legacy_strings_and_current_dates_without_day_shift(tmp_path):
    snapshot = tmp_path / "snapshot.parquet"
    pd.DataFrame(
        [
            {
                "symbol": "CARRY",
                "ipoDate": "2001-02-03",
                "delistedDate": pd.Timestamp("2020-04-05"),
            },
            {
                "symbol": "CURRENT",
                "ipoDate": "1999-01-01",
                "delistedDate": pd.Timestamp("2019-01-01"),
            },
        ]
    ).to_parquet(snapshot, index=False)
    current = pd.DataFrame(
        [
            {
                "symbol": "CURRENT",
                "ipoDate": pd.Timestamp("2013-06-07 23:30:00-04:00"),
                "delistedDate": date(2024, 8, 9),
            }
        ]
    )

    restricted, _ = restrict_us_acs_info_to_existing_symbols(current, snapshot)

    assert str(restricted["ipoDate"].dtype) == "datetime64[ns]"
    assert str(restricted["delistedDate"].dtype) == "datetime64[ns]"
    rows = restricted.set_index("symbol")
    assert rows.loc["CARRY", "ipoDate"] == pd.Timestamp("2001-02-03")
    assert rows.loc["CARRY", "delistedDate"] == pd.Timestamp("2020-04-05")
    assert rows.loc["CURRENT", "ipoDate"] == pd.Timestamp("2013-06-07")
    assert rows.loc["CURRENT", "delistedDate"] == pd.Timestamp("2024-08-09")
    pa.Table.from_pandas(restricted, preserve_index=False)


@pytest.mark.parametrize(
    "bad_value, message",
    [
        (123, "含数值日期"),
        (np.int64(456), "含数值日期"),
        (1.5, "含数值日期"),
        (np.float64(2.5), "含数值日期"),
        ("07/14/2026", "含非 ISO 日期"),
        ("not-a-date", "含非 ISO 日期"),
        (True, "含非日期类型"),
        (np.bool_(False), "含非日期类型"),
    ],
)
def test_freeze_rejects_numeric_or_invalid_nonempty_dates(tmp_path, bad_value, message):
    snapshot = tmp_path / "snapshot.parquet"
    pd.DataFrame({"symbol": ["CARRY"], "ipoDate": [bad_value]}).to_parquet(
        snapshot,
        index=False,
    )

    with pytest.raises(ValueError, match=message):
        restrict_us_acs_info_to_existing_symbols(
            pd.DataFrame(columns=["symbol", "ipoDate"]),
            snapshot,
        )

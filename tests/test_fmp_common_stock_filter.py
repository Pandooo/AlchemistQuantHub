"""FMP 美股普通股 universe 分类回归。"""

from __future__ import annotations

import pandas as pd

from agent.skills.data.fmp.scripts import fmp_us_eod
from data.pipeline.sources.fmp.fetcher import filter_us_acs_common_stocks


def _frame(rows: list[tuple[str, str, object, object, str]]) -> pd.DataFrame:
    return pd.DataFrame(
        rows,
        columns=["symbol", "companyName", "isEtf", "isFund", "exchangeShortName"],
    ).assign(universe_source="fixture")


def test_common_filter_excludes_high_confidence_non_common_and_preserves_lookalikes():
    info = _frame(
        [
            ("AAPL", "Apple Inc.", "false", "false", "NASDAQ"),
            ("FLAG", "Provider Flag ETF", "true", "false", "NYSE"),
            ("BCM", "iPath Pure Beta Broad Commodity ETN", False, False, "AMEX"),
            ("UPV", "ProShares Ultra FTSE Europe", False, False, "NYSE"),
            ("CBX", "IEX Test Common Stock ZXIET", False, False, "NYSE"),
            ("ZXZZT", "SuperMontage TEST", False, False, "NASDAQ"),
            ("AENTW", "Alliance Entertainment Holding Corporation", False, False, "NASDAQ"),
            ("AEHR", "Aehr Test Systems", False, False, "NASDAQ"),
            ("ACIW", "ACI Worldwide, Inc.", False, False, "NASDAQ"),
            ("DOW", "Dow Inc.", False, False, "NYSE"),
            ("ETN", "Eaton Corporation plc", False, False, "NYSE"),
            ("ADS", "Example plc American Depositary Shares", False, False, "NASDAQ"),
            (
                "PREF",
                "Example Depositary Shares Each Representing Series A Preferred Stock",
                False,
                False,
                "NYSE",
            ),
            ("PARAP", "Parapa Company Class B Common Stock", False, False, "NASDAQ"),
        ]
    )
    filtered, audit = filter_us_acs_common_stocks(
        info,
        known_non_common_reference={"BCM": ("IPATHPUREBETABROADCOMMODITYETN",)},
    )

    kept = set(filtered["symbol"])
    assert {"AAPL", "AEHR", "ACIW", "DOW", "ETN", "ADS", "PARAP"} <= kept
    assert {"FLAG", "BCM", "UPV", "CBX", "ZXZZT", "AENTW", "PREF"}.isdisjoint(kept)
    reasons = {record["symbol"]: record["reason"] for record in audit["excluded_records"]}
    assert reasons["FLAG"] == "isEtf"
    assert reasons["BCM"] == "fmp_etf_list"
    assert reasons["AENTW"] == "nasdaq_fifth_letter_warrant"
    assert reasons["CBX"] == "exchange_test_security"


def test_etf_reference_requires_symbol_and_normalized_name_match():
    info = _frame([("BCM", "Blue Copper Mining Common Stock", False, False, "NYSE")])
    filtered, audit = filter_us_acs_common_stocks(
        info,
        known_non_common_reference={"BCM": ("IPATHPUREBETABROADCOMMODITYETN",)},
    )
    assert filtered["symbol"].tolist() == ["BCM"]
    assert audit["excluded_rows"] == 0


def test_skill_script_uses_canonical_filter_function():
    assert fmp_us_eod.filter_us_acs_common_stocks is filter_us_acs_common_stocks


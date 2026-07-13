"""FMP us_acs_mkt_cap — 美股日度历史市值 raw-direct matrix。

raw: .data/raw/fmp/us_acs_mkt_cap/{year}.parquet
产出: fmp_us_acs_mkt_cap_1d_market_cap
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class FmpUsAcsMktCap1dMarketCapMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_mkt_cap_1d_market_cap"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_mkt_cap"
    matrix_source = "fmp.us_acs_mkt_cap - marketCap"
    transform_desc = "OTV dual index (ann==biz=date); direct raw field pivot"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "split-adjusted"
    frequency = "1d"
    known_limitations = (
        "marketCap = price × shares outstanding (total market cap, not float).",
        "5000-row API cap: ~400 oldest days of 2005 may be missing for some symbols.",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "marketCap",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "symbol", "marketCap"],
        "dropna_subset": ["marketCap"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_mkt_cap",
            ref_type="raw",
            fields=("symbol", "date", "marketCap"),
        ),
    )

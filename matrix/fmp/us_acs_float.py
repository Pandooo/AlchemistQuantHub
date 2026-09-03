"""FMP ``shares-float`` 当前快照的机械 OV matrices。"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class FmpUsAcsFloatStaticOutstandingSharesMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_float_static_outstanding_shares"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_acs_float"
    raw_cache_dir = "fmp/us_acs_float"
    matrix_source = "fmp.us_acs_float - outstandingShares"
    transform_desc = "OV current snapshot; mechanical provider field projection"
    scope = "FMP shares-float 当前有记录的美股证券子集"
    adjusted = "provider current snapshot"
    frequency = "static"
    known_limitations = (
        "NON_PIT current snapshot；不得回填为历史总股本。",
        "覆盖是 FMP universe 子集，缺失不表示零股本。",
    )
    fields_spec = {
        "symbol_col": "symbol",
        "field": "outstandingShares",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "outstandingShares"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_float",
            ref_type="raw",
            fields=("symbol", "outstandingShares"),
        ),
    )


class FmpUsAcsFloatStaticFloatSharesMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_float_static_float_shares"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_acs_float"
    raw_cache_dir = "fmp/us_acs_float"
    matrix_source = "fmp.us_acs_float - floatShares"
    transform_desc = "OV current snapshot; mechanical provider field projection"
    scope = "FMP shares-float 当前有记录的美股证券子集"
    adjusted = "provider current snapshot"
    frequency = "static"
    known_limitations = (
        "NON_PIT current snapshot；不得回填为历史自由流通股本。",
        "缺失不表示零；provider floatShares 与 freeFloat 可能不完全自洽。",
    )
    fields_spec = {
        "symbol_col": "symbol",
        "field": "floatShares",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "floatShares"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_float",
            ref_type="raw",
            fields=("symbol", "floatShares"),
        ),
    )


class FmpUsAcsFloatStaticFreeFloatPctMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_float_static_free_float_pct"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_acs_float"
    raw_cache_dir = "fmp/us_acs_float"
    matrix_source = "fmp.us_acs_float - freeFloat"
    transform_desc = "OV current snapshot; mechanical provider field projection"
    scope = "FMP shares-float 当前有记录的美股证券子集"
    adjusted = "provider current snapshot"
    frequency = "static"
    known_limitations = (
        "NON_PIT current snapshot；不得回填为历史自由流通比例。",
        "provider 原字段偶有超出 0..100，matrix 不截断也不替供应商修值。",
    )
    fields_spec = {
        "symbol_col": "symbol",
        "field": "freeFloat",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "freeFloat"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_float",
            ref_type="raw",
            fields=("symbol", "freeFloat"),
        ),
    )


class FmpUsAcsFloatStaticProviderAsOfMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_float_static_provider_as_of"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_acs_float"
    raw_cache_dir = "fmp/us_acs_float"
    matrix_source = "fmp.us_acs_float - date"
    transform_desc = "OV per-symbol provider as-of timestamp; mechanical projection"
    scope = "FMP shares-float 当前有记录的美股证券子集"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = (
        "该值是每个 symbol 的 provider as-of 时间，不是历史日频股本状态。",
        "不同 symbol 的时间戳不同，少数记录明显陈旧。",
    )
    fields_spec = {
        "symbol_col": "symbol",
        "field": "date",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "date"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_float",
            ref_type="raw",
            fields=("symbol", "date"),
        ),
    )

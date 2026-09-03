"""FMP 美股全证券主表当前快照 matrices。"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW_REF = ".data/raw/fmp/us_security_master_snapshot"
_RAW_DATASET = "fmp_us_security_master_snapshot"
_LIMITATIONS = (
    "NON_PIT current snapshot；不得把当前分类回填到历史日期。",
    "退市端点未提供证券类型时保持未知，不把未知误写为普通股。",
    "当前快照按 provider isAdr 与证券全名排除 ADR/ADS；历史时点仍需永久证券标识与 PIT 身份源。",
)


class FmpUsSecurityStaticIsEtfMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_is_etf"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - isEtf"
    transform_desc = "OV current snapshot; provider tri-state ETF flag"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "isEtf"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "isEtf"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "isEtf")),
    )


class FmpUsSecurityStaticIsFundMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_is_fund"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - isFund"
    transform_desc = "OV current snapshot; provider tri-state fund flag"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "isFund"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "isFund"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "isFund")),
    )


class FmpUsSecurityStaticIsActivelyTradingMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_is_actively_trading"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - isActivelyTrading"
    transform_desc = "OV current snapshot; provider tri-state active flag"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "isActivelyTrading"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "isActivelyTrading"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "isActivelyTrading")),
    )


class FmpUsSecurityStaticIsCommonStockCandidateMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_is_common_stock_candidate"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - isCommonStockCandidate"
    transform_desc = "OV current snapshot; parameter-free classification result, unknown preserved"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "isCommonStockCandidate"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "isCommonStockCandidate"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(
            ref=_RAW_REF,
            ref_type="raw",
            fields=("symbol", "isCommonStockCandidate"),
        ),
    )


class FmpUsSecurityStaticFilterReasonMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_filter_reason"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - common_stock_filter_reason"
    transform_desc = "OV current snapshot; exact deterministic exclusion reason"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "common_stock_filter_reason"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "common_stock_filter_reason"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(
            ref=_RAW_REF,
            ref_type="raw",
            fields=("symbol", "common_stock_filter_reason"),
        ),
    )


class FmpUsSecurityStaticListedDateMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_listed_date"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - ipoDate"
    transform_desc = "OV current snapshot; provider-reported listing date"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "ipoDate"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "ipoDate"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "ipoDate")),
    )


class FmpUsSecurityStaticDelistedDateMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_delisted_date"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - delistedDate"
    transform_desc = "OV current snapshot; provider-reported delisting date"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "delistedDate"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "delistedDate"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "delistedDate")),
    )


class FmpUsSecurityStaticAsOfMatrix(BaseMatrix):
    matrix_name = "fmp_us_security_static_as_of"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - as_of_date"
    transform_desc = "OV snapshot collection date"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS
    fields_spec = {"symbol_col": "symbol", "field": "as_of_date"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "as_of_date"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "as_of_date")),
    )


class FmpUsSecurityStaticIndustryMatrix(BaseMatrix):
    """provider 行业标签；SPAC/空壳识别的确定性判据 (industry == "Shell Companies")。"""

    matrix_name = "fmp_us_security_static_industry"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - industry"
    transform_desc = "OV current snapshot; provider industry label"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS + (
        "行业为当前快照标签: 已完成并购的 SPAC 显示的是并购后实体行业, "
        "其并购前的信托钉价区间无法由本字段识别, 需 mergers-acquisitions 事实源。",
    )
    fields_spec = {"symbol_col": "symbol", "field": "industry"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "industry"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "industry")),
    )


class FmpUsSecurityStaticCompanyNameMatrix(BaseMatrix):
    """provider 证券全名; ADR/优先股等非普通股的名称证据来源。"""

    matrix_name = "fmp_us_security_static_company_name"
    source = "fmp"
    author = "panyue"
    form = "OV"
    raw_dataset = "fmp_us_security_master_snapshot"
    raw_cache_dir = "fmp/us_security_master_snapshot"
    matrix_source = "fmp.us_security_master_snapshot - companyName"
    transform_desc = "OV current snapshot; provider security full name"
    scope = "NASDAQ/NYSE/AMEX current + provider delisted securities"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = _LIMITATIONS + (
        "证券全名是当前快照: 改名后只保留新名, 历史名称见 global_symbol_change_event。",
    )
    fields_spec = {"symbol_col": "symbol", "field": "companyName"}
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["symbol", "companyName"],
        "drop_duplicates_subset": ["symbol"],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=("symbol", "companyName")),
    )

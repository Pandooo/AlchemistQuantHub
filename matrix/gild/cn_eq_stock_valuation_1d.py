"""gild cn_eq_stock_valuation_1d dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: gild_stock_valuation_1d_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class GildCnEqStockValuation1dDividendratioMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_valuation_1d_dividendratio"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_valuation_1d"
    raw_cache_dir = "gild/cn_eq_stock_valuation_1d"
    matrix_source = "gild.cn_eq_stock_valuation_1d - dividendratio"
    transform_desc = "OTV dual index (ann==biz=tradingday); direct valuation field pivot"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("聚源原始单位为元；2027 future placeholder partition excluded by value/date filtering.",)
    fields_spec = {
        "date_col": "tradingday",
        "ann_date_col": "tradingday",
        "biz_date_col": "tradingday",
        "symbol_col": "secucode",
        "field": "dividendratio",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "select_columns": ["tradingday", "secucode", "dividendratio"],
        "dropna_subset": ["dividendratio"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_valuation_1d",
            ref_type="raw",
            fields=("secucode", "tradingday", "dividendratio"),
        ),
    )


class GildCnEqStockValuation1dNegotiablemvMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_valuation_1d_negotiablemv"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_valuation_1d"
    raw_cache_dir = "gild/cn_eq_stock_valuation_1d"
    matrix_source = "gild.cn_eq_stock_valuation_1d - negotiablemv"
    transform_desc = "OTV dual index (ann==biz=tradingday); direct valuation field pivot"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("聚源原始单位为元；2027 future placeholder partition excluded by value/date filtering.",)
    fields_spec = {
        "date_col": "tradingday",
        "ann_date_col": "tradingday",
        "biz_date_col": "tradingday",
        "symbol_col": "secucode",
        "field": "negotiablemv",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "select_columns": ["tradingday", "secucode", "negotiablemv"],
        "dropna_subset": ["negotiablemv"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_valuation_1d",
            ref_type="raw",
            fields=("secucode", "tradingday", "negotiablemv"),
        ),
    )


class GildCnEqStockValuation1dPbMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_valuation_1d_pb"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_valuation_1d"
    raw_cache_dir = "gild/cn_eq_stock_valuation_1d"
    matrix_source = "gild.cn_eq_stock_valuation_1d - pb"
    transform_desc = "OTV dual index (ann==biz=tradingday); direct valuation field pivot"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("聚源原始单位为元；2027 future placeholder partition excluded by value/date filtering.",)
    fields_spec = {
        "date_col": "tradingday",
        "ann_date_col": "tradingday",
        "biz_date_col": "tradingday",
        "symbol_col": "secucode",
        "field": "pb",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "select_columns": ["tradingday", "secucode", "pb"],
        "dropna_subset": ["pb"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_valuation_1d",
            ref_type="raw",
            fields=("secucode", "tradingday", "pb"),
        ),
    )


class GildCnEqStockValuation1dPeMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_valuation_1d_pe"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_valuation_1d"
    raw_cache_dir = "gild/cn_eq_stock_valuation_1d"
    matrix_source = "gild.cn_eq_stock_valuation_1d - pe"
    transform_desc = "OTV dual index (ann==biz=tradingday); direct valuation field pivot"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("聚源原始单位为元；2027 future placeholder partition excluded by value/date filtering.",)
    fields_spec = {
        "date_col": "tradingday",
        "ann_date_col": "tradingday",
        "biz_date_col": "tradingday",
        "symbol_col": "secucode",
        "field": "pe",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "select_columns": ["tradingday", "secucode", "pe"],
        "dropna_subset": ["pe"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_valuation_1d",
            ref_type="raw",
            fields=("secucode", "tradingday", "pe"),
        ),
    )


class GildCnEqStockValuation1dTotalmvMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_valuation_1d_totalmv"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_valuation_1d"
    raw_cache_dir = "gild/cn_eq_stock_valuation_1d"
    matrix_source = "gild.cn_eq_stock_valuation_1d - totalmv"
    transform_desc = "OTV dual index (ann==biz=tradingday); direct valuation field pivot"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("聚源原始单位为元；2027 future placeholder partition excluded by value/date filtering.",)
    fields_spec = {
        "date_col": "tradingday",
        "ann_date_col": "tradingday",
        "biz_date_col": "tradingday",
        "symbol_col": "secucode",
        "field": "totalmv",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "select_columns": ["tradingday", "secucode", "totalmv"],
        "dropna_subset": ["totalmv"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_valuation_1d",
            ref_type="raw",
            fields=("secucode", "tradingday", "totalmv"),
        ),
    )

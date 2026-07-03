"""gild cn_eq_stock_quote_1d dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: gild_stock_quote_1d_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class GildCnEqStockQuote1dClosePriceMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_quote_1d_close_price"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_quote_1d"
    raw_cache_dir = "gild/cn_eq_stock_quote_1d"
    matrix_source = "gild.cn_eq_stock_quote_1d - close_price"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct stock quote field pivot"
    scope = "A 股全市场 (沪深，不含北交所)"
    adjusted = "不复权；adj_factor 为比例复权因子字段本身"
    frequency = "1d"
    known_limitations = ("adj_factor 由离线 merge 注入；最新 incr 包可能缺 adj_factor，loader 会保留年度分区中的有效值。", "不含北交所和 B 股。")
    fields_spec = {
        "date_col": "trading_day",
        "ann_date_col": "trading_day",
        "biz_date_col": "trading_day",
        "symbol_col": "secu_code",
        "field": "close_price",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "select_columns": ["trading_day", "secu_code", "close_price"],
        "dropna_subset": ["close_price"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_quote_1d",
            ref_type="raw",
            fields=("secu_code", "trading_day", "close_price"),
        ),
    )


class GildCnEqStockQuote1dHighPriceMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_quote_1d_high_price"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_quote_1d"
    raw_cache_dir = "gild/cn_eq_stock_quote_1d"
    matrix_source = "gild.cn_eq_stock_quote_1d - high_price"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct stock quote field pivot"
    scope = "A 股全市场 (沪深，不含北交所)"
    adjusted = "不复权；adj_factor 为比例复权因子字段本身"
    frequency = "1d"
    known_limitations = ("adj_factor 由离线 merge 注入；最新 incr 包可能缺 adj_factor，loader 会保留年度分区中的有效值。", "不含北交所和 B 股。")
    fields_spec = {
        "date_col": "trading_day",
        "ann_date_col": "trading_day",
        "biz_date_col": "trading_day",
        "symbol_col": "secu_code",
        "field": "high_price",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "select_columns": ["trading_day", "secu_code", "high_price"],
        "dropna_subset": ["high_price"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_quote_1d",
            ref_type="raw",
            fields=("secu_code", "trading_day", "high_price"),
        ),
    )


class GildCnEqStockQuote1dLowPriceMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_quote_1d_low_price"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_quote_1d"
    raw_cache_dir = "gild/cn_eq_stock_quote_1d"
    matrix_source = "gild.cn_eq_stock_quote_1d - low_price"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct stock quote field pivot"
    scope = "A 股全市场 (沪深，不含北交所)"
    adjusted = "不复权；adj_factor 为比例复权因子字段本身"
    frequency = "1d"
    known_limitations = ("adj_factor 由离线 merge 注入；最新 incr 包可能缺 adj_factor，loader 会保留年度分区中的有效值。", "不含北交所和 B 股。")
    fields_spec = {
        "date_col": "trading_day",
        "ann_date_col": "trading_day",
        "biz_date_col": "trading_day",
        "symbol_col": "secu_code",
        "field": "low_price",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "select_columns": ["trading_day", "secu_code", "low_price"],
        "dropna_subset": ["low_price"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_quote_1d",
            ref_type="raw",
            fields=("secu_code", "trading_day", "low_price"),
        ),
    )


class GildCnEqStockQuote1dPrevCloseMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_quote_1d_prev_close"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_quote_1d"
    raw_cache_dir = "gild/cn_eq_stock_quote_1d"
    matrix_source = "gild.cn_eq_stock_quote_1d - prev_close"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct stock quote field pivot"
    scope = "A 股全市场 (沪深，不含北交所)"
    adjusted = "不复权；adj_factor 为比例复权因子字段本身"
    frequency = "1d"
    known_limitations = ("adj_factor 由离线 merge 注入；最新 incr 包可能缺 adj_factor，loader 会保留年度分区中的有效值。", "不含北交所和 B 股。")
    fields_spec = {
        "date_col": "trading_day",
        "ann_date_col": "trading_day",
        "biz_date_col": "trading_day",
        "symbol_col": "secu_code",
        "field": "prev_close",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "select_columns": ["trading_day", "secu_code", "prev_close"],
        "dropna_subset": ["prev_close"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_quote_1d",
            ref_type="raw",
            fields=("secu_code", "trading_day", "prev_close"),
        ),
    )


class GildCnEqStockQuote1dTurnoverValueMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_quote_1d_turnover_value"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_quote_1d"
    raw_cache_dir = "gild/cn_eq_stock_quote_1d"
    matrix_source = "gild.cn_eq_stock_quote_1d - turnover_value"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct stock quote field pivot"
    scope = "A 股全市场 (沪深，不含北交所)"
    adjusted = "不复权；adj_factor 为比例复权因子字段本身"
    frequency = "1d"
    known_limitations = ("adj_factor 由离线 merge 注入；最新 incr 包可能缺 adj_factor，loader 会保留年度分区中的有效值。", "不含北交所和 B 股。")
    fields_spec = {
        "date_col": "trading_day",
        "ann_date_col": "trading_day",
        "biz_date_col": "trading_day",
        "symbol_col": "secu_code",
        "field": "turnover_value",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "select_columns": ["trading_day", "secu_code", "turnover_value"],
        "dropna_subset": ["turnover_value"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_quote_1d",
            ref_type="raw",
            fields=("secu_code", "trading_day", "turnover_value"),
        ),
    )


class GildCnEqStockQuote1dTurnoverVolumeMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_quote_1d_turnover_volume"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_quote_1d"
    raw_cache_dir = "gild/cn_eq_stock_quote_1d"
    matrix_source = "gild.cn_eq_stock_quote_1d - turnover_volume"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct stock quote field pivot"
    scope = "A 股全市场 (沪深，不含北交所)"
    adjusted = "不复权；adj_factor 为比例复权因子字段本身"
    frequency = "1d"
    known_limitations = ("adj_factor 由离线 merge 注入；最新 incr 包可能缺 adj_factor，loader 会保留年度分区中的有效值。", "不含北交所和 B 股。")
    fields_spec = {
        "date_col": "trading_day",
        "ann_date_col": "trading_day",
        "biz_date_col": "trading_day",
        "symbol_col": "secu_code",
        "field": "turnover_volume",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "select_columns": ["trading_day", "secu_code", "turnover_volume"],
        "dropna_subset": ["turnover_volume"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_quote_1d",
            ref_type="raw",
            fields=("secu_code", "trading_day", "turnover_volume"),
        ),
    )

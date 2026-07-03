"""ricequant cn_cs_quote_1d dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_quote_1d_direct_fields, ricequant_quote_1d_prev_close_direct_field_align_symbols。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockQuote1dLimitDownMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_limit_down"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_quote_1d"
    raw_cache_dir = "ricequant/cn_cs_quote_1d"
    matrix_source = "ricequant.cn_cs_quote_1d - limit_down"
    transform_desc = "OTV dual index (ann==biz=date); direct raw field pivot"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("米筐 OHLCV 早于 2000-01-04 不可获取；价格字段为未复权原始值。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "limit_down",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "limit_down"],
        "dropna_subset": ["limit_down"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_quote_1d",
            ref_type="raw",
            fields=("secu_code", "date", "limit_down"),
        ),
    )


class RicequantCnEqStockQuote1dLimitUpMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_limit_up"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_quote_1d"
    raw_cache_dir = "ricequant/cn_cs_quote_1d"
    matrix_source = "ricequant.cn_cs_quote_1d - limit_up"
    transform_desc = "OTV dual index (ann==biz=date); direct raw field pivot"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("米筐 OHLCV 早于 2000-01-04 不可获取；价格字段为未复权原始值。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "limit_up",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "limit_up"],
        "dropna_subset": ["limit_up"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_quote_1d",
            ref_type="raw",
            fields=("secu_code", "date", "limit_up"),
        ),
    )


class RicequantCnEqStockQuote1dPrevCloseMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_prev_close"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_quote_1d"
    raw_cache_dir = "ricequant/cn_cs_quote_1d"
    matrix_source = "ricequant.cn_cs_quote_1d - prev_close"
    transform_desc = "OTV dual index (ann==biz=date); direct raw field pivot; columns reindexed to ricequant close symbol universe"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("米筐 OHLCV 早于 2000-01-04 不可获取；价格字段为未复权原始值。", "prev_close 对个别历史代码可能全为空；matrix 保留同源 close 列宇宙并以 NaN 表示缺值，避免依赖列错位。")
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "prev_close",
        "symbols_from_matrix": "ricequant_cn_eq_stock_quote_1d_close",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "prev_close"],
        "dropna_subset": ["prev_close"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_quote_1d",
            ref_type="raw",
            fields=("secu_code", "date", "prev_close"),
        ),
    )

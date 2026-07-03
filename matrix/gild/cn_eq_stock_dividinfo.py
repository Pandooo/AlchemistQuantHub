"""gild cn_eq_stock_dividinfo dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: gild_dividend_event_direct_fields, gild_dividend_event_exdividate_days。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class GildCnEqStockDividinfoEventEventprocedureMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_dividinfo_event_eventprocedure"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/cn_eq_stock_dividinfo"
    date_col = "latestinfopubldate"
    unique_key = ("secucode", "latestinfopubldate", "enddate")
    matrix_source = "gild.cn_eq_stock_dividinfo event raw-state - eventprocedure"
    transform_desc = "OTV PIT event: ann=latestinfopubldate, biz=enddate; direct dividend event field without annual/TTM aggregation"
    scope = "A 股全市场分红事件"
    adjusted = "不复权"
    frequency = "event"
    known_limitations = ("保留分红事件原始状态；年度、连续分红、TTM、3Y 聚合必须由消费端计算。", "同一 ann/biz/symbol 多事件由 OTV 形态按输入顺序保留最后一条；需要完整事件多键保留时应补事件型 handler。")
    fields_spec = {
        "date_col": "latestinfopubldate",
        "ann_date_col": "latestinfopubldate",
        "biz_date_col": "enddate",
        "symbol_col": "symbol",
        "field": "eventprocedure",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secucode", "exchange", "latestinfopubldate", "enddate", "eventprocedure"],
        "derive_fields": [{
            "name": "symbol_from_code_exchange",
            "code": "secucode",
            "exchange": "exchange",
            "field": "symbol",
        }],
        "dropna_subset": ["latestinfopubldate", "enddate", "symbol", "eventprocedure"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_dividinfo",
            ref_type="raw",
            fields=("secucode", "exchange", "latestinfopubldate", "enddate", "eventprocedure"),
        ),
    )


class GildCnEqStockDividinfoEventExdividateDaysMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_dividinfo_event_exdividate_days"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/cn_eq_stock_dividinfo"
    date_col = "latestinfopubldate"
    unique_key = ("secucode", "latestinfopubldate", "enddate")
    matrix_source = "gild.cn_eq_stock_dividinfo event raw-state - exdividate"
    transform_desc = "OTV PIT event: ann=latestinfopubldate, biz=enddate; exdividate encoded as days since 1970-01-01"
    scope = "A 股全市场分红事件"
    adjusted = "不复权"
    frequency = "event"
    known_limitations = ("日期值以 epoch days 存储，消费端需转回 Timestamp 后按除权日自然年聚合。", "年度、连续分红、TTM、3Y 聚合必须由消费端计算。")
    fields_spec = {
        "date_col": "latestinfopubldate",
        "ann_date_col": "latestinfopubldate",
        "biz_date_col": "enddate",
        "symbol_col": "symbol",
        "field": "exdividate_days",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secucode", "exchange", "latestinfopubldate", "enddate", "exdividate"],
        "derive_fields": [{
            "name": "symbol_from_code_exchange",
            "code": "secucode",
            "exchange": "exchange",
            "field": "symbol",
        }, {
            "name": "date_days_since_epoch",
            "source": "exdividate",
            "field": "exdividate_days",
        }],
        "dropna_subset": ["latestinfopubldate", "enddate", "symbol", "exdividate_days"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_dividinfo",
            ref_type="raw",
            fields=("secucode", "exchange", "latestinfopubldate", "enddate", "exdividate"),
        ),
    )


class GildCnEqStockDividinfoEventIfdividendMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_dividinfo_event_ifdividend"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/cn_eq_stock_dividinfo"
    date_col = "latestinfopubldate"
    unique_key = ("secucode", "latestinfopubldate", "enddate")
    matrix_source = "gild.cn_eq_stock_dividinfo event raw-state - ifdividend"
    transform_desc = "OTV PIT event: ann=latestinfopubldate, biz=enddate; direct dividend event field without annual/TTM aggregation"
    scope = "A 股全市场分红事件"
    adjusted = "不复权"
    frequency = "event"
    known_limitations = ("保留分红事件原始状态；年度、连续分红、TTM、3Y 聚合必须由消费端计算。", "同一 ann/biz/symbol 多事件由 OTV 形态按输入顺序保留最后一条；需要完整事件多键保留时应补事件型 handler。")
    fields_spec = {
        "date_col": "latestinfopubldate",
        "ann_date_col": "latestinfopubldate",
        "biz_date_col": "enddate",
        "symbol_col": "symbol",
        "field": "ifdividend",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secucode", "exchange", "latestinfopubldate", "enddate", "ifdividend"],
        "derive_fields": [{
            "name": "symbol_from_code_exchange",
            "code": "secucode",
            "exchange": "exchange",
            "field": "symbol",
        }],
        "dropna_subset": ["latestinfopubldate", "enddate", "symbol", "ifdividend"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_dividinfo",
            ref_type="raw",
            fields=("secucode", "exchange", "latestinfopubldate", "enddate", "ifdividend"),
        ),
    )


class GildCnEqStockDividinfoEventTotalcashdivicomrmbMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_dividinfo_event_totalcashdivicomrmb"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/cn_eq_stock_dividinfo"
    date_col = "latestinfopubldate"
    unique_key = ("secucode", "latestinfopubldate", "enddate")
    matrix_source = "gild.cn_eq_stock_dividinfo event raw-state - totalcashdivicomrmb"
    transform_desc = "OTV PIT event: ann=latestinfopubldate, biz=enddate; direct dividend event field without annual/TTM aggregation"
    scope = "A 股全市场分红事件"
    adjusted = "不复权"
    frequency = "event"
    known_limitations = ("保留分红事件原始状态；年度、连续分红、TTM、3Y 聚合必须由消费端计算。", "同一 ann/biz/symbol 多事件由 OTV 形态按输入顺序保留最后一条；需要完整事件多键保留时应补事件型 handler。")
    fields_spec = {
        "date_col": "latestinfopubldate",
        "ann_date_col": "latestinfopubldate",
        "biz_date_col": "enddate",
        "symbol_col": "symbol",
        "field": "totalcashdivicomrmb",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secucode", "exchange", "latestinfopubldate", "enddate", "totalcashdivicomrmb"],
        "derive_fields": [{
            "name": "symbol_from_code_exchange",
            "code": "secucode",
            "exchange": "exchange",
            "field": "symbol",
        }],
        "dropna_subset": ["latestinfopubldate", "enddate", "symbol", "totalcashdivicomrmb"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_dividinfo",
            ref_type="raw",
            fields=("secucode", "exchange", "latestinfopubldate", "enddate", "totalcashdivicomrmb"),
        ),
    )

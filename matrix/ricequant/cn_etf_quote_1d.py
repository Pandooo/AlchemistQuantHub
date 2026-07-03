"""ricequant cn_etf_quote_1d dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_etf_quote_1d_close_direct, ricequant_etf_quote_1d_volume_direct。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEtfQuote1dCloseMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_etf_quote_1d_close"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_etf_quote_1d"
    raw_cache_dir = "ricequant/cn_etf_quote_1d"
    matrix_source = "ricequant.cn_etf_quote_1d - close"
    transform_desc = "OTV direct ETF post-adjusted close pivot (ann==biz=date)"
    scope = "中国 ETF 市场：本地 RiceQuant cn_etf_quote_1d 缓存内全部 ETF (后复权收盘)"
    adjusted = "后复权 (post)"
    frequency = "1d"
    known_limitations = ("后复权 (adjust_type=post) 收盘价，含分红再投，总收益口径；绝对值非裸价。", "覆盖范围跟随本地 cn_etf_quote_1d raw 缓存；各 ETF 自上市日起有值。")
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "close",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "close"],
        "dropna_subset": ["close"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_etf_quote_1d",
            ref_type="raw",
            fields=("secu_code", "date", "close"),
        ),
    )


class RicequantCnEtfQuote1dVolumeMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_etf_quote_1d_volume"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_etf_quote_1d"
    raw_cache_dir = "ricequant/cn_etf_quote_1d"
    matrix_source = "ricequant.cn_etf_quote_1d - volume"
    transform_desc = "OTV direct ETF volume pivot (ann==biz=date)"
    scope = "中国 ETF 市场：本地 RiceQuant cn_etf_quote_1d 缓存内全部 ETF 成交量"
    adjusted = "不复权 (volume)"
    frequency = "1d"
    known_limitations = ("成交量 (份)；分红不调整，仅份额折算/拆分影响。", "覆盖范围跟随本地 cn_etf_quote_1d raw 缓存；各 ETF 自上市日起有值。")
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "volume",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "volume"],
        "dropna_subset": ["volume"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_etf_quote_1d",
            ref_type="raw",
            fields=("secu_code", "date", "volume"),
        ),
    )

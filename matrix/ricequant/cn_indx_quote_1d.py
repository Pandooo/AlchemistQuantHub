"""ricequant cn_indx_quote_1d dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_index_quote_1d_close_direct。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqIndexQuote1dCloseMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_index_quote_1d_close"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_indx_quote_1d"
    raw_cache_dir = "ricequant/cn_indx_quote_1d"
    matrix_source = "ricequant.cn_indx_quote_1d - close"
    transform_desc = "OTV direct index close pivot (ann==biz=date)"
    scope = "中国指数市场：本地 RiceQuant cn_indx_quote_1d 缓存内全部指数"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("指数点位无复权概念；覆盖范围跟随本地 cn_indx_quote_1d raw 缓存。",)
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
            ref=".data/raw/ricequant/cn_indx_quote_1d",
            ref_type="raw",
            fields=("secu_code", "date", "close"),
        ),
    )


class RicequantCnIndxQuote1dCloseMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_indx_quote_1d_close"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_indx_quote_1d"
    raw_cache_dir = "ricequant/cn_indx_quote_1d"
    matrix_source = "ricequant.cn_indx_quote_1d - close"
    transform_desc = "OTV direct index close pivot (ann==biz=date)"
    scope = "中国指数市场：本地 RiceQuant cn_indx_quote_1d 缓存内全部指数，保留 legacy cn_indx matrix 命名"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("指数点位无复权概念；覆盖范围跟随本地 cn_indx_quote_1d raw 缓存。", "该 matrix 保留历史 cn_indx 命名；新建指数行情 matrix 优先使用 cn_eq_index 命名。")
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
            ref=".data/raw/ricequant/cn_indx_quote_1d",
            ref_type="raw",
            fields=("secu_code", "date", "close"),
        ),
    )

"""ricequant cn_cs_shares_1d dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_shares_1d_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockShares1dCirculationAMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_shares_1d_circulation_a"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_shares_1d"
    raw_cache_dir = "ricequant/cn_cs_shares_1d"
    matrix_source = "ricequant.cn_cs_shares_1d - circulation_a"
    transform_desc = "OTV direct daily share-capital field (ann=biz=date)"
    scope = "A 股全市场股本数据"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("股本字段单位为股；覆盖范围和字段非空区间跟随本地 RiceQuant cn_cs_shares_1d raw 缓存。", "日频股本数据 ann_date 与 biz_date 均使用 RiceQuant 返回日期。")
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "circulation_a",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["date", "secu_code", "circulation_a"],
        "dropna_subset": ["date", "secu_code", "circulation_a"],
        "drop_duplicates_subset": ["date", "secu_code"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_shares_1d",
            ref_type="raw",
            fields=("date", "secu_code", "circulation_a"),
        ),
    )


class RicequantCnEqStockShares1dTotalMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_shares_1d_total"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_shares_1d"
    raw_cache_dir = "ricequant/cn_cs_shares_1d"
    matrix_source = "ricequant.cn_cs_shares_1d - total"
    transform_desc = "OTV direct daily share-capital field (ann=biz=date)"
    scope = "A 股全市场股本数据"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("股本字段单位为股；覆盖范围和字段非空区间跟随本地 RiceQuant cn_cs_shares_1d raw 缓存。", "日频股本数据 ann_date 与 biz_date 均使用 RiceQuant 返回日期。")
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "total",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["date", "secu_code", "total"],
        "dropna_subset": ["date", "secu_code", "total"],
        "drop_duplicates_subset": ["date", "secu_code"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_shares_1d",
            ref_type="raw",
            fields=("date", "secu_code", "total"),
        ),
    )

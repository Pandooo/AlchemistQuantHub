"""gild cn_eq_stock_fininfo_bs_pit dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: gild_financial_bs_pit_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class GildCnEqStockFininfoBsPitSewithoutmiMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_fininfo_bs_pit_sewithoutmi"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/cn_eq_stock_fininfo/bs/pit"
    date_col = "infopubldate"
    unique_key = ("secu_code", "enddate", "infopubldate")
    matrix_source = "gild.cn_eq_stock_fininfo/bs/pit - sewithoutmi"
    transform_desc = "OTV dual index PIT: ann=infopubldate, biz=enddate (资产负债表 PIT)"
    scope = "A 股全市场 (聚源 JYDB PIT_BalanceSheetAll)"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("聚源资产负债表 PIT; SEWithoutMI = 归属母公司股东权益 (不含少数股东权益)。", "注意 bs/pit 表 symbol 列为 secu_code (is/* 子表为 secucode)。")
    fields_spec = {
        "date_col": "infopubldate",
        "ann_date_col": "infopubldate",
        "biz_date_col": "enddate",
        "symbol_col": "secu_code",
        "field": "sewithoutmi",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "infopubldate", "enddate", "sewithoutmi"],
        "dropna_subset": ["infopubldate", "enddate", "sewithoutmi"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_fininfo/bs/pit",
            ref_type="raw",
            fields=("secu_code", "infopubldate", "enddate", "sewithoutmi"),
        ),
    )

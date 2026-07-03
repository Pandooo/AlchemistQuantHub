"""ricequant cn_cs_suspended_1d dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_sparse_status_flags。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockQuote1dSuspendedMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_suspended"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_suspended_1d"
    raw_cache_dir = "ricequant/cn_cs_suspended_1d"
    matrix_source = "ricequant.cn_cs_suspended_1d - suspended flag"
    transform_desc = "Sparse OTV flag; row existence is encoded as 1.0"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("Raw contains only suspended rows; absence means not suspended and is represented as NaN in matrix.",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "suspended",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["date", "secu_code"],
        "add_constant_field": {
            "field": "suspended",
            "value": 1.0,
        },
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_suspended_1d",
            ref_type="raw",
            fields=("date", "secu_code"),
        ),
    )

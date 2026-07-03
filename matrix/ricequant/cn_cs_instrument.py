"""ricequant cn_cs_instrument dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_basicinfo_listed_date_snapshot。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnCsBasicinfoListedDateMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_cs_basicinfo_listed_date"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OV"
    raw_dataset = "rq_cn_cs_instrument"
    raw_cache_dir = "ricequant/cn_cs_instrument"
    matrix_source = "ricequant.cn_cs_instrument.listed_date"
    transform_desc = "OV single-field snapshot"
    scope = "A 股全市场（不含北交所）"
    adjusted = "不复权"
    frequency = "static"
    known_limitations = ("cn_cs_instrument 是当前/冻结快照，不可当作历史状态回填；listed_date 字段自身可作为静态属性使用。",)
    fields_spec = {
        "symbol_col": "secu_code",
        "field": "listed_date",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_snapshot",
        "select_columns": ["secu_code", "listed_date"],
        "drop_duplicates_subset": ["secu_code"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_instrument",
            ref_type="raw",
            fields=("secu_code", "listed_date"),
        ),
    )

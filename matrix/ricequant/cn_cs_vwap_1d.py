"""ricequant cn_cs_vwap_1d dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_vwap_1d_direct。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockVwap1dVwapMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_vwap_1d_vwap"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_vwap_1d"
    raw_cache_dir = "ricequant/cn_cs_vwap_1d"
    matrix_source = "ricequant.cn_cs_vwap_1d - vwap"
    transform_desc = "OTV direct VWAP pivot (ann==biz=date)"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("停牌日无记录；VWAP 为 RQData 日频全天成交量加权均价。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "vwap",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "vwap"],
        "dropna_subset": ["vwap"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_vwap_1d",
            ref_type="raw",
            fields=("secu_code", "date", "vwap"),
        ),
    )

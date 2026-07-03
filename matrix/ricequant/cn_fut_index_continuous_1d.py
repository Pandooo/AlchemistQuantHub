"""ricequant cn_fut_index_continuous_1d dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_fut_index_continuous_1d_close_direct。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnFutIndexContinuous1dCloseMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_fut_index_continuous_1d_close"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_fut_index_continuous_1d"
    raw_cache_dir = "ricequant/cn_fut_index_continuous_1d"
    matrix_source = "ricequant.cn_fut_index_continuous_1d - close"
    transform_desc = "OTV direct stock-index-futures continuous (prev_close_spread) close pivot (ann==biz=date)"
    scope = "股指期货主力连续合约 (IF/IC/IH/IM, prev_close_spread 回补连续收盘)"
    adjusted = "prev_close_spread 连续回补"
    frequency = "1d"
    known_limitations = ("prev_close_spread 回补连续收盘, 绝对点位非真实报价, 仅用于收益率; IM 自 2022-07 起。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "underlying_symbol",
        "field": "close",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "underlying_symbol", "close"],
        "dropna_subset": ["close"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_fut_index_continuous_1d",
            ref_type="raw",
            fields=("underlying_symbol", "date", "close"),
        ),
    )

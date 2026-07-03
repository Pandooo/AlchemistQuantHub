"""gogoal consensus_roll dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: gogoal_consensus_roll_raw_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class GogoalCnEqStockConsensusRollRaw1dConEpsRollMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_roll_raw_1d_con_eps_roll"
    matrix_class = "raw_direct"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus_roll"
    raw_cache_dir = "gogoal/consensus_roll"
    matrix_source = "gogoal.consensus_roll raw-state - con_eps_roll"
    transform_desc = "OTV direct supplier roll field; no extra smoothing, blending, or forward-fill transform"
    scope = "A 股全市场 GoGoal 滚动一致预期"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("字段本身是供应商 consensus_roll 结果；消费端若需再平滑或重构，必须在消费层实现。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_date",
        "symbol_col": "stock_code",
        "field": "con_eps_roll",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_eps_roll"],
        "dropna_subset": ["stock_code", "con_date", "con_eps_roll"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus_roll",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_eps_roll"),
        ),
    )


class GogoalCnEqStockConsensusRollRaw1dConNpRollMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll"
    matrix_class = "raw_direct"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus_roll"
    raw_cache_dir = "gogoal/consensus_roll"
    matrix_source = "gogoal.consensus_roll raw-state - con_np_roll"
    transform_desc = "OTV direct supplier roll field; no extra smoothing, blending, or forward-fill transform"
    scope = "A 股全市场 GoGoal 滚动一致预期"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("字段本身是供应商 consensus_roll 结果；消费端若需再平滑或重构，必须在消费层实现。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_date",
        "symbol_col": "stock_code",
        "field": "con_np_roll",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_np_roll"],
        "dropna_subset": ["stock_code", "con_date", "con_np_roll"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus_roll",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_np_roll"),
        ),
    )

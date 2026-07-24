"""gogoal consensus dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: gogoal_consensus_by_year_direct_fields。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError
from quant_core.matrix.symbol_normalize import normalize_symbol_series


class GogoalCnEqStockConsensusByYearConEpsMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_eps"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_eps"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_eps",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_eps"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_eps"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_eps"),
        ),
    )


class GogoalCnEqStockConsensusByYearConEpsTypeMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_eps_type"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_eps_type"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_eps_type",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_eps_type"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_eps_type"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_eps_type"),
        ),
    )


class GogoalCnEqStockConsensusByYearConNaMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_na"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_na"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_na",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_na"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_na"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_na"),
        ),
    )


class GogoalCnEqStockConsensusByYearConNpMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_np"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_np"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_np",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_np"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_np"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_np"),
        ),
    )


class GogoalCnEqStockConsensusByYearConNpTypeMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_np_type"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_np_type"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_np_type",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_np_type"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_np_type"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_np_type"),
        ),
    )


class GogoalCnEqStockConsensusByYearConNpYoyMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_np_yoy"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_np_yoy"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_np_yoy",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_np_yoy"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_np_yoy"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_np_yoy"),
        ),
    )


class GogoalCnEqStockConsensusByYearConNpcgrate2yMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_npcgrate_2y"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_npcgrate_2y"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_npcgrate_2y",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_npcgrate_2y"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_npcgrate_2y"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_npcgrate_2y"),
        ),
    )


class GogoalCnEqStockConsensusByYearConNpgrate13wMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_npgrate_13w"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_npgrate_13w"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_npgrate_13w",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_npgrate_13w"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_npgrate_13w"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_npgrate_13w"),
        ),
    )


class GogoalCnEqStockConsensusByYearConNpgrate1wMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_npgrate_1w"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_npgrate_1w"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_npgrate_1w",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_npgrate_1w"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_npgrate_1w"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_npgrate_1w"),
        ),
    )


class GogoalCnEqStockConsensusByYearConNpgrate26wMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_npgrate_26w"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_npgrate_26w"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_npgrate_26w",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_npgrate_26w"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_npgrate_26w"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_npgrate_26w"),
        ),
    )


class GogoalCnEqStockConsensusByYearConNpgrate4wMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_npgrate_4w"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_npgrate_4w"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_npgrate_4w",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_npgrate_4w"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_npgrate_4w"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_npgrate_4w"),
        ),
    )


class GogoalCnEqStockConsensusByYearConNpgrate52wMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_npgrate_52w"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_npgrate_52w"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_npgrate_52w",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_npgrate_52w"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_npgrate_52w"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_npgrate_52w"),
        ),
    )


class GogoalCnEqStockConsensusByYearConOrMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_or"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_or"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_or",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_or"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_or"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_or"),
        ),
    )


class GogoalCnEqStockConsensusByYearConOrTypeMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_or_type"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_or_type"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_or_type",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_or_type"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_or_type"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_or_type"),
        ),
    )


class GogoalCnEqStockConsensusByYearConOrYoyMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_or_yoy"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_or_yoy"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_or_yoy",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_or_yoy"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_or_yoy"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_or_yoy"),
        ),
    )


class GogoalCnEqStockConsensusByYearConPbMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_pb"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_pb"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_pb",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_pb"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_pb"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_pb"),
        ),
    )


class GogoalCnEqStockConsensusByYearConPeMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_pe"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_pe"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_pe",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_pe"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_pe"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_pe"),
        ),
    )


class GogoalCnEqStockConsensusByYearConPegMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_peg"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_peg"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_peg",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_peg"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_peg"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_peg"),
        ),
    )


class GogoalCnEqStockConsensusByYearConPsMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_ps"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_ps"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_ps",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_ps"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_ps"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_ps"),
        ),
    )


class GogoalCnEqStockConsensusByYearConRoeMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_roe"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_consensus"
    raw_cache_dir = "gogoal/consensus"
    matrix_source = "gogoal.consensus raw-state by con_year - con_roe"
    transform_desc = "OTV PIT event: ann=con_date, biz=con_year-12-31; direct consensus field, no FY0/FY1/FY2 filtering"
    scope = "A 股全市场 GoGoal 一致预期"
    adjusted = "不复权"
    frequency = "1d/by_year"
    known_limitations = ("matrix 保留 con_year 业务期；FY0/FY1/FY2 选择和跨年 blend 必须由消费端计算。",)
    fields_spec = {
        "date_col": "con_date",
        "ann_date_col": "con_date",
        "biz_date_col": "con_year_date",
        "symbol_col": "stock_code",
        "field": "con_roe",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["stock_code", "con_date", "con_year", "con_roe"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "source": "con_year",
            "field": "con_year_date",
        },
        "dropna_subset": ["stock_code", "con_date", "con_year_date", "con_roe"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_roe"),
        ),
    )


class GogoalCnEqStockConsensusFyDailyMatrix(BaseMatrix):
    """将绝对 ``con_year`` 归一化为截面日的 FY0/FY1/FY2 日频状态。

    这里的 FYh 恒等于 ``con_year = year(con_date) + h``，不使用供应商每年
    5 月 1 日切换的“基准年槽位”。raw 是每日完整快照，因此非交易日直接丢弃，
    不把周末快照移动或前向填充到下一交易日。
    """

    matrix_name = "gogoal_cn_eq_stock_consensus_fy0_1d_con_eps"
    source = "gogoal"
    author = "panyue"
    matrix_source = "gogoal.consensus con_year daily snapshot normalization"
    transform_desc = (
        "daily snapshot: fy=con_year-year(con_date), keep fy in {0,1,2}; "
        "pivot EPS/type by stock on the same raw key; align only to CN trading sessions"
    )
    derivation = (
        "source_normalized: absolute forecast year is converted to calendar-relative "
        "FY0/FY1/FY2 without using the supplier May-1 base-year convention"
    )
    scope = "A 股全市场 GoGoal 一致预期 FY0/FY1/FY2"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "con_date 按供应商数据合同视为当日收盘后可见，只适用于 T 日收盘后出信号、T+1 交易。",
        "不前向填充、不筛 EPS 正负、不筛预测类型；有效性与质量权重由消费端定义。",
        "少量历史记录若系统 entrytime 晚于 con_date，多时点入库回放需要独立数据版本。",
    )
    outputs = (
        MatrixOutput(
            matrix_name="gogoal_cn_eq_stock_consensus_fy0_1d_con_eps",
            md_overrides={"transform_desc": "con_year=year(con_date)+0 daily con_eps snapshot"},
        ),
        MatrixOutput(
            matrix_name="gogoal_cn_eq_stock_consensus_fy1_1d_con_eps",
            md_overrides={"transform_desc": "con_year=year(con_date)+1 daily con_eps snapshot"},
        ),
        MatrixOutput(
            matrix_name="gogoal_cn_eq_stock_consensus_fy2_1d_con_eps",
            md_overrides={"transform_desc": "con_year=year(con_date)+2 daily con_eps snapshot"},
        ),
        MatrixOutput(
            matrix_name="gogoal_cn_eq_stock_consensus_fy0_1d_con_eps_type",
            md_overrides={"transform_desc": "con_year=year(con_date)+0 daily con_eps_type snapshot"},
        ),
        MatrixOutput(
            matrix_name="gogoal_cn_eq_stock_consensus_fy1_1d_con_eps_type",
            md_overrides={"transform_desc": "con_year=year(con_date)+1 daily con_eps_type snapshot"},
        ),
        MatrixOutput(
            matrix_name="gogoal_cn_eq_stock_consensus_fy2_1d_con_eps_type",
            md_overrides={"transform_desc": "con_year=year(con_date)+2 daily con_eps_type snapshot"},
        ),
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/consensus",
            ref_type="raw",
            fields=("stock_code", "con_date", "con_year", "con_eps", "con_eps_type"),
        ),
        MatrixDependency(
            ref="ricequant_cn_all_market_trading_calendar_1d_is_open",
            ref_type="matrix",
        ),
    )

    _OUTPUT_NAMES = {
        (0, "con_eps"): "gogoal_cn_eq_stock_consensus_fy0_1d_con_eps",
        (1, "con_eps"): "gogoal_cn_eq_stock_consensus_fy1_1d_con_eps",
        (2, "con_eps"): "gogoal_cn_eq_stock_consensus_fy2_1d_con_eps",
        (0, "con_eps_type"): "gogoal_cn_eq_stock_consensus_fy0_1d_con_eps_type",
        (1, "con_eps_type"): "gogoal_cn_eq_stock_consensus_fy1_1d_con_eps_type",
        (2, "con_eps_type"): "gogoal_cn_eq_stock_consensus_fy2_1d_con_eps_type",
    }

    def build(self, ctx):
        raw_dep, calendar_dep = self.dependencies
        raw = ctx.load_raw(
            raw_dep,
            loader={
                "type": "ParquetPartitionLoader",
                "mode": "full_history",
                "select_columns": [
                    "stock_code",
                    "con_date",
                    "con_year",
                    "con_eps",
                    "con_eps_type",
                ],
            },
            date_col="con_date",
            unique_key=("stock_code", "con_date", "con_year"),
            start=ctx.since,
        )
        raw["con_date"] = pd.to_datetime(raw["con_date"], errors="coerce").dt.normalize()
        raw["con_year"] = pd.to_numeric(raw["con_year"], errors="coerce").astype("Int64")
        raw["con_eps"] = pd.to_numeric(raw["con_eps"], errors="coerce")
        raw["con_eps_type"] = pd.to_numeric(raw["con_eps_type"], errors="coerce")
        raw = raw.dropna(subset=["stock_code", "con_date", "con_year"]).copy()
        raw["symbol"] = normalize_symbol_series(raw["stock_code"], "stock")
        raw["fy"] = raw["con_year"] - raw["con_date"].dt.year
        raw = raw.loc[raw["fy"].isin((0, 1, 2))].copy()
        if raw.empty:
            raise MatrixBuildError("GoGoal consensus 无 FY0/FY1/FY2 有效快照")

        duplicate = raw.duplicated(["con_date", "symbol", "fy"], keep=False)
        if duplicate.any():
            sample = raw.loc[duplicate, ["con_date", "symbol", "fy"]].head(5)
            raise MatrixBuildError(
                "GoGoal consensus 归一化后出现 (con_date,symbol,fy) 重复键: "
                f"{sample.to_dict(orient='records')}"
            )

        calendar = ctx.load_matrix(calendar_dep.ref, warn_stale=False)
        if "cn" not in calendar.columns:
            raise MatrixBuildError(f"交易日历 {calendar_dep.ref} 缺少 cn 列")
        sessions = pd.DatetimeIndex(
            pd.to_datetime(calendar.index[calendar["cn"].eq(1.0)]),
            name="date",
        ).sort_values()
        lower = raw["con_date"].min()
        upper = raw["con_date"].max()
        sessions = sessions[(sessions >= lower) & (sessions <= upper)]
        raw = raw.loc[raw["con_date"].isin(sessions)].copy()
        observed_dates = pd.DatetimeIndex(raw["con_date"].drop_duplicates()).sort_values()
        missing_sessions = sessions.difference(observed_dates)
        if not missing_sessions.empty:
            sample = [str(value.date()) for value in missing_sessions[:5]]
            raise MatrixBuildError(
                "GoGoal consensus 在正式交易日缺少整日 FY0/FY1/FY2 快照: "
                f"count={len(missing_sessions)}, sample={sample}"
            )

        symbols = pd.Index(sorted(raw["symbol"].drop_duplicates()), name="symbol")
        output_index = pd.MultiIndex.from_arrays(
            [sessions, sessions], names=["ann_date", "biz_date"]
        )
        frames: dict[str, pd.DataFrame] = {}
        for horizon in (0, 1, 2):
            horizon_raw = raw.loc[raw["fy"].eq(horizon)]
            for field in ("con_eps", "con_eps_type"):
                wide = horizon_raw.pivot(index="con_date", columns="symbol", values=field)
                wide = wide.reindex(index=sessions, columns=symbols).astype("float32")
                wide.index = output_index
                frames[self._OUTPUT_NAMES[(horizon, field)]] = wide
        return frames

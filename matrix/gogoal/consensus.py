"""gogoal consensus dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: gogoal_consensus_by_year_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class GogoalCnEqStockConsensusByYearConEpsMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_consensus_by_year_con_eps"
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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
    matrix_class = "raw_direct"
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

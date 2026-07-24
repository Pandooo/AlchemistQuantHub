"""RiceQuant A股融资融券余额 raw-direct matrix。"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockMargin1dTotalBalanceMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_margin_1d_total_balance"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_margin_1d"
    raw_cache_dir = "ricequant/cn_cs_margin_1d"
    matrix_source = "ricequant.cn_cs_margin_1d - total_balance"
    transform_desc = "OTV direct margin total-balance pivot (ann==biz=date); missing rows remain missing"
    scope = "A 股融资融券有报告标的"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "两融制度自 2010-03-31 起；早期标的与字段覆盖较窄。",
        "缺行或空值不等于余额为零，消费端必须保留缺失指示与覆盖统计。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "total_balance",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "total_balance"],
        "dropna_subset": ["date", "secu_code"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_margin_1d",
            ref_type="raw",
            fields=("date", "secu_code", "total_balance"),
        ),
    )

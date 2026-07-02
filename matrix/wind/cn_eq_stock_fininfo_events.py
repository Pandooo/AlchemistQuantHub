"""wind 财报 (利润表 MRQ) 公告事件 matrix (raw_direct, OTV 事件直转 pivot)。

M2 class-base 迁移: 契约 ``wind_fininfo_is_mrq_statement408001000_ann_event``
直译 — raw dataset ``wind/cn_eq_stock_fininfo/is/MRQ`` 过滤
statement_type=408001000 的公告事件旗标 (常量 1.0, AOG 类旧因子消费);
仅作事件输入, 不作为财务值 PIT 证据。

raw_direct 纯声明: 不覆盖 build() (返回 None), runner 用 form + fields_spec 走
raw_to_matrix.convert (OTV pivot, ann=coalesce(actual_ann_dt, ann_dt) /
biz=report_period 报告期)。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_KEY_COLS = ["wind_code", "ann_dt", "actual_ann_dt", "report_period", "statement_type"]


class FininfoIsMrqStatement408001000AnnEventMatrix(BaseMatrix):
    """利润表 MRQ statement_type=408001000 公告事件旗标 (AOG 类旧因子消费)。"""

    matrix_name = "wind_cn_eq_stock_fininfo_is_mrq_statement408001000_ann_event"
    matrix_class = "raw_direct"
    source = "wind"
    author = "panyue"
    form = "OTV"
    raw_dataset = "wind_cn_eq_stock_fininfo_is"
    raw_cache_dir = "wind/cn_eq_stock_fininfo/is/MRQ"
    matrix_source = "wind.cn_eq_stock_fininfo/is/MRQ statement_type=408001000"
    transform_desc = (
        "OTV event flag: ann=coalesce(actual_ann_dt, ann_dt), biz=report_period, "
        "value=1 for statement_type=408001000"
    )
    scope = "Wind A 股利润表 MRQ 公告事件"
    adjusted = "not applicable"
    frequency = "event/report_period"
    known_limitations = (
        "该契约仅保留公告事件旗标，不承载财务值语义。Wind 财务值 raw 为追溯修正快照，"
        "不得据此推断财务值具备严格 PIT 版本链。",
    )
    fields_spec = {  # noqa: RUF012 — 类级只读声明
        "date_col": "pit_ann_dt",
        "ann_date_col": "pit_ann_dt",
        "biz_date_col": "report_period",
        "symbol_col": "wind_code",
        "field": "statement408001000_ann_event",
    }
    loader = {  # noqa: RUF012 — 类级只读声明
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": [*_KEY_COLS],
        "row_filter": {"column": "statement_type", "equals": "408001000"},
        "add_constant_field": {"field": "statement408001000_ann_event", "value": 1.0},
        "derive_fields": [
            {
                "name": "coalesce",
                "sources": ["actual_ann_dt", "ann_dt"],
                "field": "pit_ann_dt",
            }
        ],
        "dropna_subset": [
            "wind_code",
            "pit_ann_dt",
            "report_period",
            "statement408001000_ann_event",
        ],
        "drop_duplicates_subset": ["wind_code", "report_period", "pit_ann_dt"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/wind/cn_eq_stock_fininfo/is/MRQ",
            ref_type="raw",
            fields=tuple(_KEY_COLS),
        ),
    )

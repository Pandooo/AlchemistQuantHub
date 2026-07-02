"""wind 业绩快报公告事件 matrix (raw_direct, OTV 事件直转 pivot)。

M2 class-base 迁移: 契约 ``wind_profitexpress_ann_event`` 直译 — raw dataset
``wind/cn_eq_stock_profitexpress`` 的业绩快报公告事件旗标 (常量 1.0, AOG 类
旧因子消费)。

raw_direct 纯声明: 不覆盖 build() (返回 None), runner 用 form + fields_spec 走
raw_to_matrix.convert (OTV pivot, ann=ann_dt 公告日 / biz=report_period 报告期)。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_KEY_COLS = ["wind_code", "ann_dt", "report_period"]


class ProfitExpressAnnEventMatrix(BaseMatrix):
    """业绩快报公告事件旗标 (AOG 类旧因子消费)。"""

    matrix_name = "wind_cn_eq_stock_profitexpress_ann_event"
    matrix_class = "raw_direct"
    source = "wind"
    author = "panyue"
    form = "OTV"
    raw_dataset = "wind_cn_eq_stock_profitexpress"
    raw_cache_dir = "wind/cn_eq_stock_profitexpress"
    matrix_source = "wind.cn_eq_stock_profitexpress"
    transform_desc = (
        "OTV event flag: ann=ann_dt, biz=report_period, "
        "value=1 for profit express announcement"
    )
    scope = "Wind A 股业绩快报公告事件"
    adjusted = "not applicable"
    frequency = "event/report_period"
    known_limitations = (
        "本地 raw 目前仅覆盖已导入年份；旧样本若缺历史 raw，该事件矩阵无法凭空补齐。",
    )
    fields_spec = {  # noqa: RUF012 — 类级只读声明
        "date_col": "ann_dt",
        "ann_date_col": "ann_dt",
        "biz_date_col": "report_period",
        "symbol_col": "wind_code",
        "field": "profitexpress_ann_event",
    }
    loader = {  # noqa: RUF012 — 类级只读声明
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": [*_KEY_COLS],
        "add_constant_field": {"field": "profitexpress_ann_event", "value": 1.0},
        "dropna_subset": [*_KEY_COLS, "profitexpress_ann_event"],
        "drop_duplicates_subset": ["wind_code", "report_period", "ann_dt"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/wind/cn_eq_stock_profitexpress",
            ref_type="raw",
            fields=tuple(_KEY_COLS),
        ),
    )

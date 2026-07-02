"""wind 业绩预告 matrix (raw_direct, OTV 事件直转 pivot)。

M2 class-base 迁移: raw dataset ``wind/cn_eq_stock_profitnotice`` 炸开为 3 个
raw_direct matrix, 共享 raw 装载声明 (契约 wind_profitnotice_firstann_event /
wind_profitnotice_pit_direct_fields 直译):

- wind_cn_eq_stock_profitnotice_firstann_event      ← 首次公告事件旗标 (常量 1.0)
- wind_cn_eq_stock_profitnotice_pit_net_parent_firm ← PIT 归母净利润 (万元→元)
- wind_cn_eq_stock_profitnotice_pit_netprofitmin    ← PIT 预告净利润下限 (万元→元)

raw_direct 纯声明: 不覆盖 build() (返回 None), runner 用 form + fields_spec 走
raw_to_matrix.convert (OTV pivot, ann=首次公告日 / biz=报告期)。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW_PATH = ".data/raw/wind/cn_eq_stock_profitnotice"
_KEY_COLS = ["wind_code", "s_profitnotice_firstanndate", "s_profitnotice_period"]


class _ProfitNoticeBase(BaseMatrix):
    """共享声明基类 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    matrix_class = "raw_direct"
    source = "wind"
    author = "panyue"
    form = "OTV"
    raw_dataset = "wind_cn_eq_stock_profitnotice"
    raw_cache_dir = "wind/cn_eq_stock_profitnotice"
    adjusted = "not applicable"
    frequency = "event/report_period"


class ProfitNoticeFirstAnnEventMatrix(_ProfitNoticeBase):
    """业绩预告首次公告事件旗标 (AOG 类旧因子消费)。"""

    matrix_name = "wind_cn_eq_stock_profitnotice_firstann_event"
    matrix_source = "wind.cn_eq_stock_profitnotice"
    transform_desc = (
        "OTV event flag: ann=s_profitnotice_firstanndate, biz=s_profitnotice_period, "
        "value=1 for first profit notice announcement"
    )
    scope = "Wind A 股业绩预告首次公告事件"
    known_limitations = (
        "本地 raw 目前仅覆盖已导入年份；旧样本若缺历史 raw，该事件矩阵无法凭空补齐。",
    )
    fields_spec = {  # noqa: RUF012 — 类级只读声明
        "date_col": "s_profitnotice_firstanndate",
        "ann_date_col": "s_profitnotice_firstanndate",
        "biz_date_col": "s_profitnotice_period",
        "symbol_col": "wind_code",
        "field": "profitnotice_firstann_event",
    }
    loader = {  # noqa: RUF012 — 类级只读声明
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": [*_KEY_COLS],
        "add_constant_field": {"field": "profitnotice_firstann_event", "value": 1.0},
        "dropna_subset": [*_KEY_COLS, "profitnotice_firstann_event"],
        "drop_duplicates_subset": [
            "wind_code",
            "s_profitnotice_period",
            "s_profitnotice_firstanndate",
        ],
    }
    dependencies = (
        MatrixDependency(ref=_RAW_PATH, ref_type="raw", fields=tuple(_KEY_COLS)),
    )


class _PitFieldBase(_ProfitNoticeBase):
    """PIT 直接字段共享基类: 字段改名 + 万元→元 (×10000)。

    子类只需覆盖: matrix_name / matrix_source / _raw_field / _field。
    """

    scope = "Wind A 股业绩预告 PIT"

    _raw_field: str = ""  # raw 原始列名 (s_profitnotice_*)
    _field: str = ""  # matrix 输出字段名

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls._raw_field:
            return
        raw_field, field = cls._raw_field, cls._field
        cls.transform_desc = (
            "OTV PIT event: ann=s_profitnotice_firstanndate, biz=s_profitnotice_period; "
            f"raw field {raw_field} × 10000 (万元→元)"
        )
        cls.known_limitations = (
            "万元→元换算; 预告稀疏事件数据; netprofitmin 在原始 md 中使用 NVL(min,max) "
            f"但本契约直取 {raw_field}, 消费端如需 fallback 应自行处理。",
        )
        cls.fields_spec = {
            "date_col": "s_profitnotice_firstanndate",
            "ann_date_col": "s_profitnotice_firstanndate",
            "biz_date_col": "s_profitnotice_period",
            "symbol_col": "wind_code",
            "field": field,
        }
        cls.loader = {
            "type": "ParquetPartitionLoader",
            "mode": "full_history",
            "select_columns": [*_KEY_COLS, raw_field],
            "dropna_subset": [*_KEY_COLS, raw_field],
            "drop_duplicates_subset": [
                "wind_code",
                "s_profitnotice_period",
                "s_profitnotice_firstanndate",
            ],
            "rename_field": {"from": raw_field, "to": field},
            "unit_scale": {"field": field, "factor": 10000},
        }
        cls.dependencies = (
            MatrixDependency(
                ref=_RAW_PATH,
                ref_type="raw",
                fields=(*_KEY_COLS, raw_field),
            ),
        )


class ProfitNoticePitNetParentFirmMatrix(_PitFieldBase):
    matrix_name = "wind_cn_eq_stock_profitnotice_pit_net_parent_firm"
    matrix_source = "wind.cn_eq_stock_profitnotice PIT - net_parent_firm"
    _raw_field = "s_profitnotice_net_parent_firm"
    _field = "net_parent_firm"


class ProfitNoticePitNetProfitMinMatrix(_PitFieldBase):
    matrix_name = "wind_cn_eq_stock_profitnotice_pit_netprofitmin"
    matrix_source = "wind.cn_eq_stock_profitnotice PIT - netprofitmin"
    _raw_field = "s_profitnotice_netprofitmin"
    _field = "netprofitmin"

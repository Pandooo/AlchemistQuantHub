"""wind 滚动一致预测 legacy 基础因子字段 matrix (raw_direct, OTV 直转 pivot)。

M2 批量迁移: raw dataset ``cn_eq_stock_consensus_rolling`` (AShareConsensusRollingData
落地) 按旧基础因子需要炸开为 字段 (est_oper_revenue / net_profit) × rolling_type
(YOY / YOY2) 四个 matrix, 共享 raw 加载 + form/loader 声明 —— 一 dataset 一文件多类。

raw_direct 纯声明: 不覆盖 build() (返回 None), runner 用 form + fields_spec 走
raw_to_matrix.convert (OTV pivot)。与 registry 契约 _build_raw_full 走同一
load_raw_frame + convert, 逐字节 parity。契约: wind_consensus_rolling_legacy_fields
(raw 表保留全 rolling_type, 本组仅按 row_filter 筛 YOY/YOY2)。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class _ConsensusRollingBase(BaseMatrix):
    """共享声明基类 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    matrix_class = "raw_direct"
    source = "wind"
    author = "panyue"
    form = "OTV"
    raw_dataset = "wind_cn_eq_stock_consensus_rolling"
    raw_cache_dir = "wind/cn_eq_stock_consensus_rolling"
    scope = "Wind A 股 rolling consensus legacy fields"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("raw 表保留全 rolling_type；本 matrix 只按旧基础因子需要筛选 YOY/YOY2。",)

    # 子类只需覆盖: matrix_name / matrix_source / _field / _rolling_type
    _field: str = ""
    _rolling_type: str = ""

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls._field:
            return
        field = cls._field
        rolling_type = cls._rolling_type
        cls.transform_desc = (
            f"OTV direct Wind rolling consensus field filtered by "
            f"rolling_type={rolling_type} (ann=biz=est_dt)"
        )
        cls.fields_spec = {
            "date_col": "est_dt",
            "ann_date_col": "est_dt",
            "biz_date_col": "est_dt",
            "symbol_col": "wind_code",
            "field": field,
        }
        cls.loader = {
            "type": "ParquetPartitionLoader",
            "mode": "full_history",
            "select_columns": ["wind_code", "est_dt", "rolling_type", field],
            "row_filter": {"column": "rolling_type", "equals": rolling_type},
            "dropna_subset": ["wind_code", "est_dt", field],
            "drop_duplicates_subset": ["wind_code", "est_dt"],
        }
        cls.dependencies = (
            MatrixDependency(
                ref=".data/raw/wind/cn_eq_stock_consensus_rolling",
                ref_type="raw",
                fields=("wind_code", "est_dt", "rolling_type", field),
            ),
        )


class ConsensusRollingEstOperRevenueYoyMatrix(_ConsensusRollingBase):
    matrix_name = "wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy"
    matrix_source = "wind.cn_eq_stock_consensus_rolling - est_oper_revenue/YOY"
    _field = "est_oper_revenue"
    _rolling_type = "YOY"


class ConsensusRollingEstOperRevenueYoy2Matrix(_ConsensusRollingBase):
    matrix_name = "wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy2"
    matrix_source = "wind.cn_eq_stock_consensus_rolling - est_oper_revenue/YOY2"
    _field = "est_oper_revenue"
    _rolling_type = "YOY2"


class ConsensusRollingNetProfitYoyMatrix(_ConsensusRollingBase):
    matrix_name = "wind_cn_eq_stock_consensus_rolling_net_profit_yoy"
    matrix_source = "wind.cn_eq_stock_consensus_rolling - net_profit/YOY"
    _field = "net_profit"
    _rolling_type = "YOY"


class ConsensusRollingNetProfitYoy2Matrix(_ConsensusRollingBase):
    matrix_name = "wind_cn_eq_stock_consensus_rolling_net_profit_yoy2"
    matrix_source = "wind.cn_eq_stock_consensus_rolling - net_profit/YOY2"
    _field = "net_profit"
    _rolling_type = "YOY2"

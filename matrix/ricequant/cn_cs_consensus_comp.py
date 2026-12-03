"""RiceQuant A 股一致预期综合指标 raw-direct matrix (2026-11-24)。

用途: 朝阳永续一致预期 raw 停更期间的接替源 (与朝阳永续口径的截面秩相关 0.94–0.99,
见 strategy/panyue/tool/style_index_monitor/SPEC.md 4.45)。字段按需添加, 不一次性全量铺开。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW_REF = ".data/raw/ricequant/cn_cs_consensus_comp"


class _ConsensusCompBase(BaseMatrix):
    """同源一致预期字段的声明式 OTV 基类。"""

    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_consensus_comp"
    raw_cache_dir = "ricequant/cn_cs_consensus_comp"
    transform_desc = "OTV direct supplier consensus pivot (ann==biz=date); no rescaling or imputation"
    scope = "A 股有分析师覆盖的股票 (每日约 2400–2800 只)"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "供应商在数据日当天收盘后生成 (源创建时间约 16 点, 米筐入库约 20 点), 当日收盘后可用, 不可用于当日盘中。",
        "t1 / t2 指「最近一个已披露年报的财年」之后的第一、第二个财年; 年报披露季 (1–4 月) 同一截面上各股票的 t1 可能指向不同财年。",
        "本地 raw 自 2022-01-04 起; 2026 年 1 月至 4 月中旬缺失 (首次落地晚于该区间, 增量更新不回补)。",
        "无分析师覆盖的股票当日无记录, 不做填充。",
    )
    _field = ""

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls.matrix_name:
            return
        if not cls._field:
            raise ValueError(f"{cls.__name__} 必须声明 _field")
        cls.matrix_source = f"ricequant.cn_cs_consensus_comp raw-direct - {cls._field}"
        cls.rebuild_hint = f".venv/bin/python3 -m quant_core.matrix build {cls.matrix_name}"
        cls.fields_spec = {
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "secu_code",
            "field": cls._field,
        }
        cls.loader = {
            "type": "ParquetPartitionLoader",
            "mode": "incremental_with_overlap",
            "overlap_days": 10,
            "merge_policy": "keep_last",
            "select_columns": ["date", "secu_code", cls._field],
            "dropna_subset": ["date", "secu_code", cls._field],
        }
        cls.dependencies = (
            MatrixDependency(
                ref=_RAW_REF,
                ref_type="raw",
                fields=("date", "secu_code", cls._field),
            ),
        )


class ConsensusCompNetProfitGrowthT1Matrix(_ConsensusCompBase):
    matrix_name = "ricequant_cn_eq_stock_consensus_comp_1d_con_net_profit_growth_ratio_t1"
    _field = "comp_con_net_profit_growth_ratio_t1"


class ConsensusCompNetProfitGrowthT2Matrix(_ConsensusCompBase):
    matrix_name = "ricequant_cn_eq_stock_consensus_comp_1d_con_net_profit_growth_ratio_t2"
    _field = "comp_con_net_profit_growth_ratio_t2"


class ConsensusCompRevenueGrowthT1Matrix(_ConsensusCompBase):
    matrix_name = "ricequant_cn_eq_stock_consensus_comp_1d_con_operating_revenue_growth_ratio_t1"
    _field = "comp_con_operating_revenue_growth_ratio_t1"


class ConsensusCompNetProfitFtmMatrix(_ConsensusCompBase):
    matrix_name = "ricequant_cn_eq_stock_consensus_comp_1d_con_net_profit_ftm"
    _field = "comp_con_net_profit_ftm"

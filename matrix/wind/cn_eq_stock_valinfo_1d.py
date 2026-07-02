"""wind A 股估值 matrix (raw_direct, OTV 直转 pivot)。

M2 批量迁移: raw dataset ``wind/cn_eq_stock_valinfo`` (AShareEODDerivativeIndicator
落地) 直接字段炸开成 9 个字段 matrix, 共享 raw 加载 + form/loader 声明 —— 一 dataset
一文件多类。

- 8 个契约直译 (wind_stock_valinfo_1d_direct_fields / wind_stock_valinfo_1d_tot_shr_today):
  loader dropna 含指标列 (指标 NaN 行剔除)。
- s_dq_mv 原 custom builder (``data/pipeline/sources/wind/cn_eq_stock_valinfo/
  build_valinfo_matrix.py``, 契约 wind_stock_valinfo_direct): 考证后其 build 本质仍是
  纯 OTV 直转 pivot —— 脚本 fields_spec 的 ``symbols`` 全集 reindex 为 no-op (pivot 列
  本就等于全体 wind_code), 年份分区过滤 ``<= 当前年`` 亦为 no-op (超前分区 2027 为空);
  唯一实质口径差异是 dropna 仅 (wind_code, trade_dt) 不含指标列 (保留指标全 NaN 行/列),
  该口径由 loader ``dropna_subset`` 声明式承载, 故按 raw_direct 纯声明迁移, 不覆盖
  build()。parity 硬门: 旧脚本产 frame vs 新类同 raw 逐值一致。

raw_direct 纯声明: 不覆盖 build() (返回 None), runner 用 form + fields_spec 走
raw_to_matrix.convert (OTV pivot)。与 registry 契约 _build_raw_full 走同一
load_raw_frame + convert, 逐字节 parity。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW_PATH = ".data/raw/wind/cn_eq_stock_valinfo"


class _ValInfoBase(BaseMatrix):
    """共享声明基类 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    matrix_class = "raw_direct"
    source = "wind"
    author = "panyue"
    form = "OTV"
    raw_dataset = "wind_cn_eq_stock_valinfo"
    raw_cache_dir = "wind/cn_eq_stock_valinfo"
    transform_desc = "OTV direct Wind stock valuation field (ann=biz=trade_dt)"
    scope = "Wind A 股估值日频字段"
    adjusted = "不复权"
    frequency = "1d"

    # 子类只需覆盖: matrix_name / matrix_source / _field (+可选 scope 等)
    _field: str = ""
    # 旧 custom builder 口径 (s_dq_mv): dropna 不含指标列, 保留指标全 NaN 行/列
    _dropna_field: bool = True

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls._field:
            return
        field = cls._field
        cls.fields_spec = {
            "date_col": "trade_dt",
            "ann_date_col": "trade_dt",
            "biz_date_col": "trade_dt",
            "symbol_col": "wind_code",
            "field": field,
        }
        dropna = ["trade_dt", "wind_code", field] if cls._dropna_field else ["trade_dt", "wind_code"]
        cls.loader = {
            "type": "ParquetPartitionLoader",
            "mode": "full_history",
            "select_columns": ["trade_dt", "wind_code", field],
            "dropna_subset": dropna,
            "drop_duplicates_subset": ["trade_dt", "wind_code"],
        }
        cls.dependencies = (
            MatrixDependency(
                ref=_RAW_PATH,
                ref_type="raw",
                fields=("trade_dt", "wind_code", field),
            ),
        )


class ValInfoNetIncrCashCashEquTtmMatrix(_ValInfoBase):
    matrix_name = "wind_cn_eq_stock_valinfo_1d_net_incr_cash_cash_equ_ttm"
    matrix_source = "wind.cn_eq_stock_valinfo - net_incr_cash_cash_equ_ttm"
    _field = "net_incr_cash_cash_equ_ttm"


class ValInfoNetProfitParentCompTtmMatrix(_ValInfoBase):
    matrix_name = "wind_cn_eq_stock_valinfo_1d_net_profit_parent_comp_ttm"
    matrix_source = "wind.cn_eq_stock_valinfo - net_profit_parent_comp_ttm"
    _field = "net_profit_parent_comp_ttm"


class ValInfoOperRevTtmMatrix(_ValInfoBase):
    matrix_name = "wind_cn_eq_stock_valinfo_1d_oper_rev_ttm"
    matrix_source = "wind.cn_eq_stock_valinfo - oper_rev_ttm"
    _field = "oper_rev_ttm"


class ValInfoPriceDivDpsMatrix(_ValInfoBase):
    matrix_name = "wind_cn_eq_stock_valinfo_1d_s_price_div_dps"
    matrix_source = "wind.cn_eq_stock_valinfo - s_price_div_dps"
    _field = "s_price_div_dps"


class ValInfoValMvMatrix(_ValInfoBase):
    matrix_name = "wind_cn_eq_stock_valinfo_1d_s_val_mv"
    matrix_source = "wind.cn_eq_stock_valinfo - s_val_mv"
    _field = "s_val_mv"


class ValInfoValPbNewMatrix(_ValInfoBase):
    matrix_name = "wind_cn_eq_stock_valinfo_1d_s_val_pb_new"
    matrix_source = "wind.cn_eq_stock_valinfo - s_val_pb_new"
    _field = "s_val_pb_new"


class ValInfoValPeTtmMatrix(_ValInfoBase):
    matrix_name = "wind_cn_eq_stock_valinfo_1d_s_val_pe_ttm"
    matrix_source = "wind.cn_eq_stock_valinfo - s_val_pe_ttm"
    _field = "s_val_pe_ttm"


class ValInfoTotShrTodayMatrix(_ValInfoBase):
    matrix_name = "wind_cn_eq_stock_valinfo_1d_tot_shr_today"
    matrix_source = "wind.cn_eq_stock_valinfo - tot_shr_today"
    scope = "Wind A 股当日总股本"
    _field = "tot_shr_today"


class ValInfoDqMvMatrix(_ValInfoBase):
    """当日流通市值 — 迁移自 legacy custom builder (口径见模块 docstring)。"""

    matrix_name = "wind_cn_eq_stock_valinfo_1d_s_dq_mv"
    matrix_source = "wind.cn_eq_stock_valinfo — s_dq_mv"
    transform_desc = (
        "OTV dual-index pivot trade_dt x wind_code -> s_dq_mv; legacy builder 口径: "
        "dropna 仅 (wind_code, trade_dt) 不含指标列, 保留指标全 NaN 行/列 (symbols 全集)"
    )
    scope = "A 股全市场"
    known_limitations = (
        "Wind 供应商估值衍生字段直落, 不做跨源融合或业务筛选",
        "行情估值类双 index 为 ann_date == biz_date == trade_dt",
        "Wind 个股估值不是新研究默认主源, 主要用于严格复现和供应商口径对齐",
    )
    same_type_diff_source = (
        {
            "path": "matrix/gild_cn_eq_stock_valuation_1d_totalmv",
            "diff_desc": "Gild 总市值字段, 供应商口径不同",
        },
        {
            "path": "matrix/ricequant_cn_eq_stock_valuation_1d_market_cap",
            "diff_desc": "RiceQuant 总市值字段, 平台默认 A 股估值源",
        },
    )
    _field = "s_dq_mv"
    _dropna_field = False

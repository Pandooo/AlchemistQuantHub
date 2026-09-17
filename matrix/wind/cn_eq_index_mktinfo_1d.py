"""wind 指数日行情 matrix (raw_direct, OTV 直转 pivot)。

M2 批量迁移: raw dataset ``cn_eq_index_mktinfo_1d`` (AIndexEODPrices 落地) 直接字段
炸开成多个字段 matrix, 共享 raw 加载 + form/loader 声明 —— 一 dataset 一文件多类。

raw_direct 纯声明: 不覆盖 build() (返回 None), runner 用 form + fields_spec 走
raw_to_matrix.convert (OTV pivot)。与 registry 契约 _build_raw_full 走同一
load_raw_frame + convert, 逐字节 parity。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class _IndexMktInfoBase(BaseMatrix):
    """共享声明基类 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    source = "wind"
    author = "panyue"
    form = "OTV"
    raw_dataset = "wind_cn_eq_index_mktinfo_1d"
    raw_cache_dir = "wind_legacy/cn_eq_index_mktinfo_1d"
    transform_desc = "OTV direct index market field (ann=biz=trade_dt)"
    scope = "Wind 指数日行情"
    adjusted = "不复权"
    frequency = "1d"

    # 子类只需覆盖: matrix_name / _field / matrix_source
    _field: str = ""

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
        cls.loader = {
            "type": "ParquetPartitionLoader",
            "mode": "full_history",
            "select_columns": ["trade_dt", "wind_code", field],
            "dropna_subset": ["trade_dt", "wind_code", field],
            "drop_duplicates_subset": ["trade_dt", "wind_code"],
        }
        cls.dependencies = (
            MatrixDependency(
                ref=".data/raw/wind_legacy/cn_eq_index_mktinfo_1d",
                ref_type="raw",
                fields=("trade_dt", "wind_code", field),
            ),
        )


class IndexMktInfoLowMatrix(_IndexMktInfoBase):
    matrix_name = "wind_cn_eq_index_mktinfo_1d_s_dq_low"
    matrix_source = "wind.cn_eq_index_mktinfo_1d - s_dq_low"
    _field = "s_dq_low"


class IndexMktInfoHighMatrix(_IndexMktInfoBase):
    matrix_name = "wind_cn_eq_index_mktinfo_1d_s_dq_high"
    matrix_source = "wind.cn_eq_index_mktinfo_1d - s_dq_high"
    _field = "s_dq_high"


class IndexMktInfoOpenMatrix(_IndexMktInfoBase):
    matrix_name = "wind_cn_eq_index_mktinfo_1d_s_dq_open"
    matrix_source = "wind.cn_eq_index_mktinfo_1d - s_dq_open"
    _field = "s_dq_open"


class IndexMktInfoPrecloseMatrix(_IndexMktInfoBase):
    matrix_name = "wind_cn_eq_index_mktinfo_1d_s_dq_preclose"
    matrix_source = "wind.cn_eq_index_mktinfo_1d - s_dq_preclose"
    _field = "s_dq_preclose"

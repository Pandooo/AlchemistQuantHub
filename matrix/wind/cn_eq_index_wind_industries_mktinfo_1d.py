"""wind 行业/主题指数日行情 matrix (raw_direct, OTV 直转 pivot)。

M2 批量迁移: raw dataset ``cn_eq_index_wind_industries_mktinfo_1d``
(AIndexWindIndustriesEOD 落地) 直接字段 matrix。

raw_direct 纯声明: 不覆盖 build() (返回 None), runner 用 form + fields_spec 走
raw_to_matrix.convert (OTV pivot)。与 registry 契约 _build_raw_full 走同一
load_raw_frame + convert, 逐字节 parity。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class WindIndustriesMktInfoCloseMatrix(BaseMatrix):
    matrix_name = "wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_close"
    matrix_class = "raw_direct"
    source = "wind"
    author = "panyue"
    form = "OTV"
    raw_dataset = "wind_cn_eq_index_wind_industries_mktinfo_1d"
    raw_cache_dir = "wind/cn_eq_index_wind_industries_mktinfo_1d"
    matrix_source = "wind.cn_eq_index_wind_industries_mktinfo_1d - s_dq_close"
    transform_desc = "OTV direct Wind industry index market field (ann=biz=trade_dt)"
    scope = "Wind 行业/主题指数日行情"
    adjusted = "不复权"
    frequency = "1d"
    fields_spec = {  # noqa: RUF012 — 类级只读声明
        "date_col": "trade_dt",
        "ann_date_col": "trade_dt",
        "biz_date_col": "trade_dt",
        "symbol_col": "wind_code",
        "field": "s_dq_close",
    }
    loader = {  # noqa: RUF012 — 类级只读声明
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["trade_dt", "wind_code", "s_dq_close"],
        "dropna_subset": ["trade_dt", "wind_code", "s_dq_close"],
        "drop_duplicates_subset": ["trade_dt", "wind_code"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/wind/cn_eq_index_wind_industries_mktinfo_1d",
            ref_type="raw",
            fields=("trade_dt", "wind_code", "s_dq_close"),
        ),
    )

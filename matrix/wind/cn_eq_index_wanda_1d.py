"""wind 万得全 A 指数 (881001.WI) 日行情 matrix (raw_direct, OTV 直转 pivot)。

M2 存量迁移: raw dataset ``wind/cn_eq_index_wanda`` 的直转字段 matrix。

治理裁决 (2026-07-02): 原 wind_cn_eq_index_wanda_1d_close (契约 wind_index_wanda_close)
与本 matrix 数值完全相同 (同一 raw 字段 s_dq_close, 8667x1 单指数), 属语义重复 —
已退役删除, 消费侧统一更换为本 matrix (wind_cn_eq_index_wanda_1d_s_dq_close)。

raw_direct 纯声明: 不覆盖 build() (返回 None), runner 用 form + fields_spec 走
raw_to_matrix.convert (OTV pivot)。与 registry 契约 _build_raw_full 走同一
load_raw_frame + convert, 逐字节 parity。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class WandaIndexSDqCloseMatrix(BaseMatrix):
    """契约 wind_index_wanda_1d_direct_fields — 万得全 A 收盘价 (881001.WI 基准)。"""

    matrix_name = "wind_cn_eq_index_wanda_1d_s_dq_close"
    matrix_class = "raw_direct"
    source = "wind"
    author = "panyue"
    form = "OTV"
    raw_dataset = "wind_cn_eq_index_wanda"  # RawCatalog 名 (提供 date_col / unique_key)
    raw_cache_dir = "wind/cn_eq_index_wanda"
    matrix_source = "wind.cn_eq_index_wanda - s_dq_close"
    transform_desc = "OTV direct Wind All-A index field (ann=biz=trade_dt)"
    scope = "Wind 万得全 A 指数"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "单指数 matrix (881001.WI); 原重复 matrix wind_cn_eq_index_wanda_1d_close 已退役 (2026-07-02), 消费侧统一用本 matrix。",
    )
    fields_spec = {  # noqa: RUF012 — 类级只读默认, 消费端 dict() 复制
        "date_col": "trade_dt",
        "ann_date_col": "trade_dt",
        "biz_date_col": "trade_dt",
        "symbol_col": "wind_code",
        "field": "s_dq_close",
    }
    loader = {  # noqa: RUF012 — 同 fields_spec
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["trade_dt", "wind_code", "s_dq_close"],
        "dropna_subset": ["trade_dt", "wind_code", "s_dq_close"],
        "drop_duplicates_subset": ["trade_dt", "wind_code"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/wind/cn_eq_index_wanda",
            ref_type="raw",
            fields=("trade_dt", "wind_code", "s_dq_close"),
        ),
    )

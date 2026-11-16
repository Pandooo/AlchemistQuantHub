"""wind 泛化指数收盘价 matrix (source_normalized, 双 raw 同构合并)。

M2 custom builder 真迁移: 逻辑提炼自
``data/pipeline/sources/wind/build_legacy_single_factor_matrices.py`` 的
``build_all_index_close_matrix()`` (executor 契约 ``wind_index_close_all_source_normalized``
的 ``_run_multi_output_custom`` 分支调用点)。

原函数的派生链 = 两张同构 raw (普通指数 AIndexEODPrices + Wind 行业/自编指数
AIndexWindIndustriesEOD) 归一 → concat → (trade_dt, s_info_windcode) 去重 (源顺序 keep last,
wind_industries 胜) → 标准 OTV pivot。pivot 段原本委托 ``raw_to_matrix.convert`` 内的
OTVHandler + normalize_columns —— 本类 build() 复用同一批 quant_core 构建工具
(非复制实现), 与旧函数产物逐字节 parity。
"""

from __future__ import annotations

import pandas as pd

from quant_core.data.adapter.form_handlers.otv_handler import OTVHandler
from quant_core.data.adapter.symbol_normalize import normalize_columns
from quant_core.matrix import BaseMatrix, MatrixDependency

_CLOSE_COLUMNS = ["s_info_windcode", "trade_dt", "s_dq_close"]


class IndexCloseAllMatrix(BaseMatrix):
    matrix_name = "wind_cn_eq_index_1d_s_dq_close"
    source = "wind"
    author = "panyue"
    matrix_source = (
        "wind.cn_eq_index_mktinfo_1d + wind.cn_eq_index_wind_industries_mktinfo_1d — s_dq_close"
    )
    derivation = (
        "同一 Wind 数据源内将普通指数 AIndexEODPrices 与 Wind 行业/自编指数 "
        "AIndexWindIndustriesEOD 的同结构字段 (trade_dt, s_info_windcode, s_dq_close) "
        "合并为统一指数收盘价矩阵；不做收益、筛选、滚动或因子层业务处理。"
        "重复 (trade_dt, s_info_windcode) 按源顺序保留最后一条 (wind_industries 胜)。"
    )
    transform_desc = (
        "OTV source-normalized union of Wind ordinary and Wind self/industry index closes"
    )
    scope = "Wind 普通指数 + Wind 行业/自编指数全量"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "该矩阵合并同一 Wind 源内两张指数行情表的收盘价字段；raw 原始表结构仍分别保留。",
        "第二个上游 raw 为 [[raw/wind/AIndexWindIndustriesEOD/README|cn_eq_index_wind_industries_mktinfo_1d]]。",
        "需要特定指数时由消费侧按 s_info_windcode 切列，例如 UMR 因子使用 881001.WI。",
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/wind/AIndexEODPrices",
            ref_type="raw",
            fields=("s_info_windcode", "trade_dt", "s_dq_close"),
        ),
        MatrixDependency(
            ref=".data/raw/wind/AIndexWindIndustriesEOD",
            ref_type="raw",
            fields=("s_info_windcode", "trade_dt", "s_dq_close"),
        ),
    )

    def build(self, ctx):
        frames: list[pd.DataFrame] = []
        for dep in self.dependencies:
            df = ctx.load_raw(dep, loader={"select_columns": list(_CLOSE_COLUMNS)})
            df["s_info_windcode"] = df["s_info_windcode"].astype(str).str.strip().str.upper()
            df["trade_dt"] = pd.to_datetime(df["trade_dt"], errors="coerce").dt.normalize()
            df["s_dq_close"] = pd.to_numeric(df["s_dq_close"], errors="coerce")
            df = df.dropna(subset=["s_info_windcode", "trade_dt"])
            df = df[_CLOSE_COLUMNS].dropna(subset=["s_dq_close"])
            df["source_dataset"] = dep.ref.rstrip("/").rsplit("/", 1)[-1]
            frames.append(df)
        raw = pd.concat(frames, ignore_index=True)
        raw = (
            raw.sort_values(["trade_dt", "s_info_windcode", "source_dataset"])
            .drop_duplicates(subset=["trade_dt", "s_info_windcode"], keep="last")
        )
        wide = OTVHandler().fit(
            raw[_CLOSE_COLUMNS],
            {
                "date_col": "trade_dt",
                "ann_date_col": "trade_dt",
                "biz_date_col": "trade_dt",
                "symbol_col": "s_info_windcode",
                "field": "s_dq_close",
                "symbols": sorted(raw["s_info_windcode"].drop_duplicates()),
            },
        )
        return normalize_columns(wide, "index")

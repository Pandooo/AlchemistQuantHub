"""ricequant cn_cs_connect_1d 陆股通持股 raw_direct matrix (class-base)。

考证源 (逻辑真搬, 不 import 原脚本):
``data/pipeline/sources/ricequant/cn_cs_connect_1d/build_connect_matrices.py``
(``_load_raw_for_field`` 清洗 + ``build_from_raw(form="OTV")`` 成形链)。

产出 (2 个, 有消费方; ``adjusted_holding_ratio`` 无消费 → RETIRE, 不迁):
- ricequant_cn_eq_stock_connect_1d_shares_holding
- ricequant_cn_eq_stock_connect_1d_holding_ratio

成形口径: 原脚本经 ``MatrixBuilder.build_from_raw(form="OTV")`` 落盘; 本类覆盖
``build()`` (raw_direct 允许文件级 raw 选择/清洗场景覆盖, 语义仍是机械直转) —
在 build 内显式复用同一 ``OTVHandler.fit`` (ann==biz=trading_date, float32,
symbols=清洗后全集) + ``normalize_columns``, 与旧 convert 路径逐字节一致。

清洗口径 (原 ``_load_raw_for_field`` 原样): secu_code strip + 剔空串,
trading_date to_datetime.normalize, 字段 to_numeric, dropna(secu, date),
按 (secu, date) 排序后 drop_duplicates keep last。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

_RAW_CONNECT = ".data/raw/ricequant/cn_cs_connect_1d"
_BASE_COLS = ("secu_code", "trading_date")


def _load_clean_field(ctx, dep: MatrixDependency, field: str) -> pd.DataFrame:
    """全量装载 + 原脚本清洗 (逐字节对齐旧 _load_raw_for_field)。"""
    raw = ctx.load_raw(dep, loader={"select_columns": [*_BASE_COLS, field]})
    if raw.empty:
        raise ValueError(f"empty raw after load for field={field}")
    raw = raw.copy()
    raw["secu_code"] = raw["secu_code"].astype(str).str.strip()
    raw["trading_date"] = pd.to_datetime(raw["trading_date"], errors="coerce").dt.normalize()
    raw[field] = pd.to_numeric(raw[field], errors="coerce")
    raw = raw.dropna(subset=["secu_code", "trading_date"])
    raw = raw[raw["secu_code"].ne("")]
    raw = raw.sort_values(["secu_code", "trading_date"])
    raw = raw.drop_duplicates(["secu_code", "trading_date"], keep="last")
    return raw.reset_index(drop=True)


class _ConnectFieldBase(BaseMatrix):
    """陆股通字段直转基类 (下划线开头 → 不被 registry 发现)。"""

    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "ricequant/cn_cs_connect_1d"
    transform_desc = "OTV dual index (ann==biz=trading_date); direct RiceQuant stock connect field"
    scope = "A 股陆股通持股汇总"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "RiceQuant get_stock_connect starts after stock-connect launch dates; "
        "early dates may only cover Shanghai connect names.",
        "holding_ratio fields keep RiceQuant source units and denominator definitions.",
        "This builder only creates raw-direct matrices; rolling northbound factors "
        "are computed in factor layer.",
    )
    _field: str = ""

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls.matrix_name:
            return
        if not cls._field:
            raise ValueError(f"{cls.__name__} 必须声明 _field")
        cls.matrix_source = f"ricequant.cn_cs_connect_1d raw-direct - {cls._field}"
        cls.rebuild_hint = f".venv/bin/python3 -m quant_core.matrix build {cls.matrix_name}"
        cls.dependencies = (
            MatrixDependency(
                ref=_RAW_CONNECT,
                ref_type="raw",
                fields=(*_BASE_COLS, cls._field),
            ),
        )

    def build(self, ctx):
        raw = _load_clean_field(ctx, self.dependencies[0], self._field)
        symbols = sorted(raw["secu_code"].drop_duplicates().astype(str))
        fitted = OTVHandler().fit(
            raw,
            {
                "date_col": "trading_date",
                "ann_date_col": "trading_date",
                "biz_date_col": "trading_date",
                "symbol_col": "secu_code",
                "field": self._field,
                "symbols": symbols,
            },
        )
        return normalize_columns(fitted, parse_asset_cat(self.matrix_name))


class ConnectSharesHoldingMatrix(_ConnectFieldBase):
    matrix_name = "ricequant_cn_eq_stock_connect_1d_shares_holding"
    _field = "shares_holding"


class ConnectHoldingRatioMatrix(_ConnectFieldBase):
    matrix_name = "ricequant_cn_eq_stock_connect_1d_holding_ratio"
    _field = "holding_ratio"

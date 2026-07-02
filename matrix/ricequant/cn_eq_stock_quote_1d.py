"""ricequant 日行情 matrix (raw_direct, OTV 直转 pivot)。

P1 raw_direct pilot: 一个 raw dataset (cn_cs_quote_1d) 炸开成多个字段 matrix, 共享
raw 加载 + form/loader 声明 —— 演示"一 dataset 一文件多类"。

raw_direct 纯声明: 不覆盖 build() (返回 None), runner 用 form + fields_spec 走
raw_to_matrix.convert (OTV pivot)。与 registry 契约 _build_raw_full 走同一 load_raw_frame
+ convert, 逐字节 parity。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class _QuoteBase(BaseMatrix):
    """共享声明基类 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_quote_1d"  # RawCatalog 名 (提供 date_col / unique_key)
    transform_desc = "OTV dual index (ann==biz=date); direct raw field pivot"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("米筐 OHLCV 早于 2000-01-04 不可获取；价格字段为未复权原始值。",)

    # 子类只需覆盖: matrix_name / _field / matrix_source
    _field: str = ""

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls._field:
            return
        field = cls._field
        cls.fields_spec = {
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "secu_code",
            "field": field,
        }
        cls.loader = {"select_columns": ["date", "secu_code", field], "dropna_subset": [field]}
        cls.dependencies = (
            MatrixDependency(
                ref=".data/raw/ricequant/cn_cs_quote_1d",
                ref_type="raw",
                fields=("secu_code", "date", field),
            ),
        )


class QuoteOpenMatrix(_QuoteBase):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_open"
    matrix_source = "ricequant.cn_cs_quote_1d - open"
    _field = "open"


class QuoteHighMatrix(_QuoteBase):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_high"
    matrix_source = "ricequant.cn_cs_quote_1d - high"
    _field = "high"


class QuoteLowMatrix(_QuoteBase):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_low"
    matrix_source = "ricequant.cn_cs_quote_1d - low"
    _field = "low"


class QuoteCloseMatrix(_QuoteBase):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_close"
    matrix_source = "ricequant.cn_cs_quote_1d - close"
    _field = "close"


class QuoteVolumeMatrix(_QuoteBase):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_volume"
    matrix_source = "ricequant.cn_cs_quote_1d - volume"
    _field = "volume"


class QuoteTurnoverMatrix(_QuoteBase):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_total_turnover"
    matrix_source = "ricequant.cn_cs_quote_1d - total_turnover"
    _field = "total_turnover"

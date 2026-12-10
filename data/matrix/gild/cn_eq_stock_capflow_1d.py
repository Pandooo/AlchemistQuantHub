"""gild cn_eq_stock_capflow_1d — A 股个股交易资金流向 (日频, 4 档 × {buy/sell} × {value/volume})。

2026-09-16 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_capflow_1d`` 改为
原表镜像 ``QT_TradingCapitalFlow`` + ``SecuMain`` (代码轴)。

★ 原表是**长表**: 一行 = (InnerCode, TradingDate, QuoteType, ValueRange), 四个档位
  各占一行, 只有 BuyValue / SellValue / BuyVolume / SellVolume 四个值列。上一代在
  导出侧用 Oracle 条件聚合把它摊成 16 列宽表, 现在这层透视挪到构建层:
  每个产物 = 筛一个 ValueRange + 取一个值列 + pivot。

  ValueRange: 1=[0,5万) 小单 s / 2=[5万,30万) 中单 m / 3=[30万,100万) 大单 l /
              4=[100万,+∞) 超大单 xl        (与上一代 SQL 的 CASE 映射逐档一致)
  QuoteType 固定 = 1 (Level-1 行情), 与上一代一样只取这一类。

★ 代码轴的市场口径变了: 上一代是 `SecuMarket IN (83, 90, 81)`, 81 是**三板市场**
  (北交所在聚源里是 18)。新版取 (83, 90, 18) —— 北交所进来, 三板出去。

★ 16 个产物各自独立读一遍原表 (5,790 万行), 没有合成单类多产出。一次装载 16 个
  宽表约 3GB, 加上原表本身会把 24GB 内存打到边缘; 拆开跑慢但稳。

聚源 QT_TradingCapitalFlow 仅含二级市场, 不含大宗交易。
注意: 本地档位阈值 (5w/30w/100w) 与华泰报告 C 投资者类型阈值 (4w/20w/100w) 存在差异, 见 SPEC §5.3。
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import COMPANY_MARKETS, a_share_code_map
from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_RAW = ".data/raw/gild/QT_TradingCapitalFlow"
_SECU = ".data/raw/gild/SecuMain"
_SECU_COLS = ("innercode", "secucode", "secumarket", "secucategory")

#: Level-1 行情 —— 原表里唯一的取值, 显式筛一次防以后新增别的行情类型
_QUOTE_TYPE_L1 = 1

#: 产物后缀 → 原表 ValueRange
_RANGE = {"s": 1, "m": 2, "l": 3, "xl": 4}
#: 产物前缀 → 原表值列
_MEASURE = {"buy_value": "buyvalue", "sell_value": "sellvalue",
            "buy_volume": "buyvolume", "sell_volume": "sellvolume"}

_KL = (
    "不含大宗交易; 北交所 2021-11-15 前无数据; 档位阈值 5w/30w/100w 与华泰报告 4w/20w/100w 有差异",
    "★ 2026-09-16 起代码轴的市场是 (83, 90, 18) —— 上一代写的是 (83, 90, 81), "
    "而 81 在聚源里是三板市场, 北交所是 18。",
)


class _CapflowBase(BaseMatrix):
    """共享装配: 筛 QuoteType=1 + 一个档位 → 贴代码轴 → OTV pivot。"""

    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/QT_TradingCapitalFlow"
    transform_desc = (
        "filter QuoteType=1 and one ValueRange; join SecuMain for secu_code; "
        "OTV dual index (ann==biz=tradingdate)"
    )
    scope = "A 股全市场 (沪深主板/创业板/科创板 + 北交所)"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = _KL

    #: 子类覆盖
    _field: str = ""

    @property
    def _range_key(self) -> str:
        return self._field.rsplit("_", 1)[1]

    @property
    def _measure_key(self) -> str:
        return self._field.rsplit("_", 1)[0]

    def build(self, ctx):
        raw_dep, secu_dep = self.dependencies
        raw = ctx.load_raw(raw_dep, loader={"select_columns": list(raw_dep.fields)})
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(_SECU_COLS)})

        value_col = _MEASURE[self._measure_key]
        sel = raw[(raw["quotetype"] == _QUOTE_TYPE_L1)
                  & (raw["valuerange"] == _RANGE[self._range_key])]
        df = pd.DataFrame({
            "secucode": sel["innercode"].map(
                a_share_code_map(secu, markets=COMPANY_MARKETS)),
            "tradingdate": pd.to_datetime(sel["tradingdate"], errors="coerce").dt.normalize(),
            self._field: pd.to_numeric(sel[value_col], errors="coerce"),
        })
        df = df.dropna(subset=["secucode", "tradingdate", self._field])

        wide = OTVHandler().fit(df, {
            "date_col": "tradingdate",
            "ann_date_col": "tradingdate",
            "biz_date_col": "tradingdate",
            "symbol_col": "secucode",
            "field": self._field,
            "symbols": sorted(df["secucode"].drop_duplicates().astype(str)),
        })
        return normalize_columns(wide, "stock")


class GildCnEqStockCapflow1dBuyValueSMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_value_s"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=1 — buy_value_s"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "buy_value_s",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "buyvalue")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "buy_value_s"

class GildCnEqStockCapflow1dSellValueSMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_value_s"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=1 — sell_value_s"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "sell_value_s",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "sellvalue")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "sell_value_s"

class GildCnEqStockCapflow1dBuyVolumeSMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_volume_s"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=1 — buy_volume_s"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "buy_volume_s",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "buyvolume")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "buy_volume_s"

class GildCnEqStockCapflow1dSellVolumeSMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_volume_s"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=1 — sell_volume_s"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "sell_volume_s",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "sellvolume")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "sell_volume_s"

class GildCnEqStockCapflow1dBuyValueMMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_value_m"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=2 — buy_value_m"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "buy_value_m",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "buyvalue")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "buy_value_m"

class GildCnEqStockCapflow1dSellValueMMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_value_m"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=2 — sell_value_m"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "sell_value_m",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "sellvalue")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "sell_value_m"

class GildCnEqStockCapflow1dBuyVolumeMMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_volume_m"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=2 — buy_volume_m"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "buy_volume_m",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "buyvolume")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "buy_volume_m"

class GildCnEqStockCapflow1dSellVolumeMMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_volume_m"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=2 — sell_volume_m"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "sell_volume_m",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "sellvolume")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "sell_volume_m"

class GildCnEqStockCapflow1dBuyValueLMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_value_l"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=3 — buy_value_l"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "buy_value_l",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "buyvalue")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "buy_value_l"

class GildCnEqStockCapflow1dSellValueLMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_value_l"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=3 — sell_value_l"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "sell_value_l",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "sellvalue")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "sell_value_l"

class GildCnEqStockCapflow1dBuyVolumeLMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_volume_l"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=3 — buy_volume_l"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "buy_volume_l",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "buyvolume")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "buy_volume_l"

class GildCnEqStockCapflow1dSellVolumeLMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_volume_l"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=3 — sell_volume_l"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "sell_volume_l",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "sellvolume")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "sell_volume_l"

class GildCnEqStockCapflow1dBuyValueXLMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_value_xl"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=4 — buy_value_xl"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "buy_value_xl",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "buyvalue")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "buy_value_xl"

class GildCnEqStockCapflow1dSellValueXLMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_value_xl"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=4 — sell_value_xl"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "sell_value_xl",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "sellvalue")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "sell_value_xl"

class GildCnEqStockCapflow1dBuyVolumeXLMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_buy_volume_xl"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=4 — buy_volume_xl"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "buy_volume_xl",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "buyvolume")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "buy_volume_xl"

class GildCnEqStockCapflow1dSellVolumeXLMatrix(_CapflowBase):
    matrix_name = "gild_cn_eq_stock_capflow_1d_sell_volume_xl"
    matrix_source = "gild.QT_TradingCapitalFlow ValueRange=4 — sell_volume_xl"
    fields_spec = {
        "date_col": "tradingdate", "ann_date_col": "tradingdate",
        "biz_date_col": "tradingdate", "symbol_col": "secucode", "field": "sell_volume_xl",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "tradingdate", "quotetype", "valuerange", "sellvolume")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )
    _field = "sell_volume_xl"

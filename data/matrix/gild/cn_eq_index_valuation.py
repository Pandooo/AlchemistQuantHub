"""gild 指数估值日频 matrix。

2026-09-16 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_index_valuation``
改为原表镜像 ``LC_IndexDerivative`` + ``SecuMain`` (指数代码轴)。字段本身同源
(两代都是 ``LC_IndexDerivative.FreeFloatMV``), 迁移只换取数路径与代码轴。

★ 代码轴改为读 ``SecuMain.SecuMarket`` 真值, 不再猜交易所。上一代把裸代码交给
  ``normalize_columns(df, "index")``, 那个函数的规则是"399 开头 → .SZ, 其余 → .SH"。
  对沪深两市挂牌的宽基 (000300 / 000905 / 000016 …) 这条规则**碰巧是对的**,
  出错的是另外两类:

    · 深市国证系列 980xxx (21 只, 如 980017 国证芯片) —— 在**深交所**,
      被标成 `.SH`; 北交所 2 只同理。
    · 场外发布的指数 2904 只 (SecuMarket=84: 中证 93xxxx / 申万 801xxx /
      天相 998xxx) —— 交易所属性根本不存在, 却被一律缀上 `.SH`。

  新版对前者给出正确后缀, 对后者用**裸 6 位代码** —— 聚源没给它们交易所归属,
  编一个后缀只会把申万/天相的指数误标。

  另外旧产物 8079 列里有 4626 列是 `H30016` / `CI005152` / `HSI52` /
  `932318CNY010` 这种未规范化的裸串 —— 恒生、中信、跨境多币种指数被原样塞进
  列轴。新版按 SecuMarket 收敛到境内指数, 境外指数不再进这张 A 股域的矩阵。

★ 数值与旧产物的差异来自**上游修订**, 不是迁移引入。原表 `UpdateTime` 显示
  连 2010 年的行都在 2025-11 之后被重算过; 逐年对账: 2005/2010/2015 三年新旧
  相等率 99.5%~100%, 2020 年起降到 17%, 2023-2025 只有 7%~10%, 且旧值系统性
  偏大 0.15%~0.35% —— 自由流通股本口径调整会追溯修正近几年, 老数据已定稿。
  全表**没有一处"旧有值新缺失"**, 新增 18,678 个单元格。

  旧产物另有 26 个非交易日的行 (2007-10-02~05 国庆、2025-12-20 周六等),
  新表没有。

产物 (OTV, ann==biz=tradingday): gild_cn_eq_index_valuation_1d_free_float_mv
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import index_symbol_map
from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.otv_handler import OTVHandler

_DERIV = ".data/raw/gild/LC_IndexDerivative"
_SECU = ".data/raw/gild/SecuMain"

_DERIV_COLS = ("indexcode", "tradingday", "freefloatmv")
_SECU_COLS = ("innercode", "secucode", "secumarket", "secucategory")


class GildCnEqIndexValuation1dFreeFloatMvMatrix(BaseMatrix):
    """指数自由流通市值，用于按官方宽基规模合成组合域基准。"""

    matrix_name = "gild_cn_eq_index_valuation_1d_free_float_mv"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/LC_IndexDerivative"
    matrix_source = "gild.LC_IndexDerivative.FreeFloatMV + SecuMain (指数代码轴)"
    transform_desc = (
        "OTV dual index (ann==biz=tradingday); join SecuMain (SecuCategory=4) "
        "for index symbol by real SecuMarket; pivot TradingDay x symbol -> free_float_mv"
    )
    scope = "境内股票指数 (沪深北交易所挂牌 + 中证/申万/天相等场外发布)"
    adjusted = "不适用；单位为元"
    frequency = "1d"
    known_limitations = (
        "不同指数的历史起点由聚源原表决定；中证2000 (932000) 从 2023-08-11 起有值。",
        "该字段是指数成分自由流通市值汇总，不是指数点位或可交易价格。",
        "★ 2026-09-16 起列名交易所后缀改为读 SecuMain.SecuMarket 真值, 不再按代码段猜。"
        "沪深宽基 (000300/000905/000016 …) 的列名不变; 变的是深市国证 980xxx (21 只, "
        ".SH → .SZ)、北交所 2 只, 以及 2904 只场外指数 (`.SH` → 裸码)。",
        "场外发布的指数 (SecuMarket=84, 含中证 93xxxx / 申万 801xxx / 天相 998xxx) "
        "用**裸 6 位代码**作列名 —— 聚源没给它们交易所归属, 编一个后缀会把申万/天相"
        "的指数误标成中证。",
        "不含境外指数 (恒生 / 跨境多币种变体)。旧产物把它们以未规范化的裸串混在列轴里。",
    )
    fields_spec = {
        "date_col": "tradingday",
        "ann_date_col": "tradingday",
        "biz_date_col": "tradingday",
        "symbol_col": "symbol",
        "field": "free_float_mv",
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_DERIV, ref_type="raw", fields=_DERIV_COLS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )

    def build(self, ctx):
        deriv_dep, secu_dep = self.dependencies
        raw = ctx.load_raw(deriv_dep, loader={"select_columns": list(_DERIV_COLS)})
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(_SECU_COLS)})

        df = pd.DataFrame({
            "symbol": raw["indexcode"].map(index_symbol_map(secu)),
            "tradingday": pd.to_datetime(raw["tradingday"], errors="coerce").dt.normalize(),
            "free_float_mv": pd.to_numeric(raw["freefloatmv"], errors="coerce"),
        })
        df = df.dropna(subset=["symbol", "tradingday", "free_float_mv"])

        return OTVHandler().fit(df, {
            "date_col": "tradingday",
            "ann_date_col": "tradingday",
            "biz_date_col": "tradingday",
            "symbol_col": "symbol",
            "field": "free_float_mv",
            "symbols": sorted(df["symbol"].drop_duplicates().astype(str)),
        })

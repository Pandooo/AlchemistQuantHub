"""gild A 股个股日行情 matrix (单类多产出)。

2026-09-15 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_quote_1d`` 改为
聚源原表镜像 ``QT_DailyQuote`` (主板/创业板) ∪ ``LC_STIBDailyQuote`` (科创板)
+ ``SecuMain`` (代码轴)。

上一代宽表在导出侧做了三件事, 现在全部挪进 ``build()``:
  · 两张行情表的 UNION —— 科创板 688/689 在独立表里, 漏了就整片丢
  · JOIN SecuMain 拿 secu_code —— 原表主键是 InnerCode
  · 列名 ClosePrice → close_price 之类的业务命名

★ QT_DailyQuote 收的是**全资产** (股票/债券/基金/指数, 2023 年 874 万行里只有
  108 万行是 A 股), 靠 SecuMain 的 SecuCategory/SecuMarket 筛出 A 股 —— 这一步
  漏了会把债券基金一起 pivot 进来。

产物 (OTV, ann==biz=trading_day): gild_cn_eq_stock_quote_1d_{close_price,
high_price, low_price, prev_close, turnover_value, turnover_volume}
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import a_share_code_map
from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_MAIN = ".data/raw/gild/QT_DailyQuote"
_STIB = ".data/raw/gild/LC_STIBDailyQuote"
_SECU = ".data/raw/gild/SecuMain"

#: 聚源字典原名 → 上一代 matrix 字段名。产物名沿用后者, 不改。
_FIELDS: tuple[tuple[str, str], ...] = (
    ("closeprice", "close_price"),
    ("highprice", "high_price"),
    ("lowprice", "low_price"),
    ("prevcloseprice", "prev_close"),
    ("turnovervalue", "turnover_value"),
    ("turnovervolume", "turnover_volume"),
)
_QUOTE_COLS = ("innercode", "tradingday", *(src for src, _ in _FIELDS))
_SECU_COLS = ("innercode", "secucode", "secumarket", "secucategory")


def _output(field: str) -> MatrixOutput:
    src = dict((dst, s) for s, dst in _FIELDS)[field]
    return MatrixOutput(
        matrix_name=f"gild_cn_eq_stock_quote_1d_{field}",
        fields_spec={"field": field},
        md_overrides={
            "matrix_source": f"gild.QT_DailyQuote ∪ LC_STIBDailyQuote — {src}",
            "raw_fields": ["innercode", "tradingday", src],
            "extract_snippet": (
                "union QT_DailyQuote + LC_STIBDailyQuote; join SecuMain "
                "(SecuCategory=1, SecuMarket 83/90) for secu_code; "
                f"pivot TradingDay x secu_code -> {src}"
            ),
        },
    )


class GildCnEqStockQuote1dMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_quote_1d_close_price"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/QT_DailyQuote"
    matrix_source = "gild.QT_DailyQuote ∪ LC_STIBDailyQuote — A 股日行情 6 字段"
    transform_desc = "OTV dual index (ann==biz=trading_day); direct stock quote field pivot"
    scope = "A 股全市场 (沪深主板/创业板/科创板; SecuMain SecuCategory=1 且 SecuMarket 83/90, 不含北交所与 B 股)"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "不含北交所和 B 股 —— 与上一代口径一致; 北交所数据在 raw 里有 (SecuMarket=18), "
        "纳入属 universe 变更, 需单独决策。",
        "复权因子不在本组产物内 (adj_factor / open_price 两个 matrix 已退役)。",
    )
    # ★ outputs 内联字面量调用 (AST 分派/投影按产出名命中的前提, 禁改回生成式)
    outputs = (
        _output("close_price"),
        _output("high_price"),
        _output("low_price"),
        _output("prev_close"),
        _output("turnover_value"),
        _output("turnover_volume"),
    )
    dependencies = (
        MatrixDependency(ref=_MAIN, ref_type="raw", fields=_QUOTE_COLS),
        MatrixDependency(ref=_STIB, ref_type="raw", fields=_QUOTE_COLS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )

    def build(self, ctx):
        main_dep, stib_dep, secu_dep = self.dependencies
        parts = []
        for dep in (main_dep, stib_dep):
            parts.append(ctx.load_raw(dep, loader={"select_columns": list(dep.fields)}))
        quote = pd.concat(parts, ignore_index=True)
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(secu_dep.fields)})
        codes = a_share_code_map(secu)   # 默认含科创板 CDR (九号公司 689009)

        quote["secu_code"] = quote["innercode"].map(codes)
        quote = quote[quote["secu_code"].notna()]
        quote["trading_day"] = pd.to_datetime(quote["tradingday"], errors="coerce").dt.normalize()
        quote = quote.dropna(subset=["trading_day"])
        for src, dst in _FIELDS:
            quote[dst] = pd.to_numeric(quote[src], errors="coerce")

        symbols = sorted(quote["secu_code"].drop_duplicates().astype(str))
        handler = OTVHandler()
        frames: dict[str, pd.DataFrame] = {}
        for out in self.outputs:
            field = out.fields_spec["field"]
            # 与上一代 loader 的 dropna_subset=[field] 一致: 该字段为空的行不进 pivot
            sub = quote.dropna(subset=[field])
            wide = handler.fit(sub, {
                "date_col": "trading_day",
                "ann_date_col": "trading_day",
                "biz_date_col": "trading_day",
                "symbol_col": "secu_code",
                "field": field,
                "symbols": symbols,
            })
            frames[out.matrix_name] = normalize_columns(wide, "stock")
        return frames

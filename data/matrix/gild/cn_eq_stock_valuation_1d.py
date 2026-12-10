"""gild A 股个股日估值指标 matrix (单类多产出)。

2026-09-15 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_valuation_1d``
改为 ``LC_DIndicesForValuation`` (主板/创业板) ∪ ``LC_STIBDIndiForValue``
(科创板) + ``SecuMain`` (代码轴)。

★★ 两张表**同名列含义不同**, 按列名 union 会静默混口径 —— 必须按语义逐字段映射:

    语义          主板 LC_DIndicesForValuation   科创板 LC_STIBDIndiForValue
    滚动市盈率     PE                             PETTM
    滚动股息率%    DividendRatio                  DividendRatioTTM
    静态股息率%    DividendRatioLYR               DividendRatio      ← 同名反义
    市净率MRQ      PB                             PB
    总市值         TotalMV                        TotalMV
    A/B股流通市值  NegotiableMV                   NegotiableMV

  `DividendRatio` 在主板是**滚动**股息率, 在科创板是**静态**股息率。直接按名字
  拼表, 科创板那批股票的股息率就会悄悄变成另一个口径, 而数值范围相近、
  不会报错也不会显眼 —— 这类错误只能靠对字典逐字段核出来。

产物 (OTV, ann==biz=tradingday): gild_cn_eq_stock_valuation_1d_{pe, pb,
dividendratio, totalmv, negotiablemv}
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import a_share_code_map
from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_MAIN = ".data/raw/gild/LC_DIndicesForValuation"
_STIB = ".data/raw/gild/LC_STIBDIndiForValue"
_SECU = ".data/raw/gild/SecuMain"

#: 产物字段 → (主板列名, 科创板列名)。
#: ★ 按语义配对, 不按名字 —— 见文件头的对照表。
#: ★ 用**实际 parquet 列名**而不是字典里的写法: 主板表落地的是小写 `pe` / `pb`
#:   (字典写 PE / PB), 而 ctx.load_raw 对 select_columns 里不存在的列会**静默造
#:   一列全 NaN**, 不报错 —— 我第一版按字典大小写写, 主板 pe/pb 整列变空,
#:   对账时表现为"新产物少了一万多行"。
_FIELDS: dict[str, tuple[str, str]] = {
    "pe": ("pe", "pettm"),                        # 滚动市盈率
    "pb": ("pb", "pb"),                           # 市净率 MRQ
    # ★ 口径已统一为**滚动**股息率 (用户 2026-09-15 裁定: 追求逻辑正确)。
    #   上一代按列名 union, 而两张表的 DividendRatio 反义 (主板=滚动, 科创板=静态),
    #   于是 688/689 那批股票的 dividendratio 一直是静态口径。逐点对账证实:
    #   旧产物科创板部分 vs STIB.DividendRatio 差异 0, vs DividendRatioTTM
    #   差异 287,840 个单元格 —— 现在取后者, 与主板口径一致。
    #   **这是一次有意的口径变更**: 重建后科创板的 dividendratio 数值会变,
    #   消费该字段的因子需要重跑。
    "dividendratio": ("dividendratio", "dividendratiottm"),
    "totalmv": ("totalmv", "totalmv"),            # 总市值
    "negotiablemv": ("negotiablemv", "negotiablemv"),         # A/B 股流通市值
}
_MAIN_COLS = ("innercode", "tradingday", *dict.fromkeys(m for m, _ in _FIELDS.values()))
_STIB_COLS = ("innercode", "tradingday", *dict.fromkeys(s for _, s in _FIELDS.values()))
_SECU_COLS = ("innercode", "secucode", "secumarket", "secucategory")


def _output(field: str) -> MatrixOutput:
    main_col, stib_col = _FIELDS[field]
    return MatrixOutput(
        matrix_name=f"gild_cn_eq_stock_valuation_1d_{field}",
        fields_spec={"field": field},
        md_overrides={
            "matrix_source": (f"gild.LC_DIndicesForValuation.{main_col} ∪ "
                              f"LC_STIBDIndiForValue.{stib_col}"),
            "raw_fields": ["innercode", "tradingday", main_col, stib_col],
            "extract_snippet": (
                f"union LC_DIndicesForValuation.{main_col} + LC_STIBDIndiForValue.{stib_col} "
                "(按语义配对, 非同名); join SecuMain for secu_code; "
                f"pivot TradingDay x secu_code -> {field}"
            ),
        },
    )


class GildCnEqStockValuation1dMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_valuation_1d_pe"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/LC_DIndicesForValuation"
    matrix_source = "gild.LC_DIndicesForValuation ∪ LC_STIBDIndiForValue — A 股日估值 5 字段"
    transform_desc = "OTV dual index (ann==biz=tradingday); direct valuation field pivot"
    scope = "A 股全市场 (沪深主板/创业板/科创板 + 科创板 CDR; 不含北交所与 B 股)"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "pe 为滚动市盈率 (主板 pe, 科创板 PETTM), 按语义配对而非按名字。",
        "★ dividendratio 为**滚动**股息率, 主板科创板口径已统一 (主板 DividendRatio, "
        "科创板 DividendRatioTTM)。2026-09-15 前的旧产物里科创板 (688/689) 用的是**静态**"
        "股息率 —— 上一代按列名 union 而两表 DividendRatio 反义所致, 已修正。"
        "跨这个时点比较该字段的历史研究结果时需注意口径变更。",
        "不含北交所和 B 股 —— 与上一代口径一致。",
    )
    # ★ outputs 内联字面量调用 (AST 分派/投影按产出名命中的前提, 禁改回生成式)
    outputs = (
        _output("pe"),
        _output("pb"),
        _output("dividendratio"),
        _output("totalmv"),
        _output("negotiablemv"),
    )
    dependencies = (
        MatrixDependency(ref=_MAIN, ref_type="raw", fields=_MAIN_COLS),
        MatrixDependency(ref=_STIB, ref_type="raw", fields=_STIB_COLS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )

    def build(self, ctx):
        main_dep, stib_dep, secu_dep = self.dependencies
        main = ctx.load_raw(main_dep, loader={"select_columns": list(main_dep.fields)})
        stib = ctx.load_raw(stib_dep, loader={"select_columns": list(stib_dep.fields)})

        def norm(frame: pd.DataFrame, which: int) -> pd.DataFrame:
            out = pd.DataFrame({
                "innercode": frame["innercode"],
                "tradingday": pd.to_datetime(frame["tradingday"], errors="coerce").dt.normalize(),
            })
            for field, cols in _FIELDS.items():
                out[field] = pd.to_numeric(frame[cols[which]], errors="coerce")
            return out

        val = pd.concat([norm(main, 0), norm(stib, 1)], ignore_index=True)
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(secu_dep.fields)})
        val["secucode"] = val["innercode"].map(a_share_code_map(secu))
        val = val[val["secucode"].notna()].dropna(subset=["tradingday"])

        symbols = sorted(val["secucode"].drop_duplicates().astype(str))
        handler = OTVHandler()
        frames: dict[str, pd.DataFrame] = {}
        for out_spec in self.outputs:
            field = out_spec.fields_spec["field"]
            sub = val.dropna(subset=[field])      # 与上一代 dropna_subset=[field] 一致
            wide = handler.fit(sub, {
                "date_col": "tradingday",
                "ann_date_col": "tradingday",
                "biz_date_col": "tradingday",
                "symbol_col": "secucode",
                "field": field,
                "symbols": symbols,
            })
            frames[out_spec.matrix_name] = normalize_columns(wide, "stock")
        return frames

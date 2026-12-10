"""gild A 股分红事件 matrix (单类多产出)。

2026-09-16 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_dividinfo`` 改为
原表镜像 ``LC_Dividend`` (主板/创业板) ∪ ``LC_STIBDividend`` (科创板) +
``SecuMain`` (代码轴)。★ 顺带补上科创板 —— 旧产物 4861 列里 688/689 一列都没有。

★★ 两张表必须按语义配对, 三处名字对不上、一处**同名不同编码**:

    语义                    主板 LC_Dividend        科创板 LC_STIBDividend
    最新信息发布日 (ann)     LatestInfoPublDate      InfoPublDate
    公司合计派现金额 (元)     TotalCashDiviComRMB     TotalCashDivi
    除权除息日              ExDiviDate              ExDiviDate      (同名同义)
    事件进程                EventProcedure          EventProcedure  (同名同义, 编码一致)
    是否分红                IfDividend: 0=否 1=是   IfDividend: 2=否 1=是   ← ★同名不同编码

  "否" 在主板是 0、在科创板是 2, 两边的 1 都是 "是"。直接 union 的话, 下游按
  `ifdividend == 0` 筛 "不分红" 会把科创板那 4,695 条全漏掉, 而按 `== 1` 筛又
  看不出问题 —— 典型的不报错、不显眼、只在某一类筛法下出错。
  取值语义已用旁证确认: 主板 0 与科创板 2 的行, 派现/送股/转增四个字段**全为空**;
  两边的 24 (只转增) / 25 (派现+转增) 编码则是一致的。
  **本 matrix 统一到主板编码**: 科创板的 2 落库时改写成 0。

产物 (OTV PIT event, ann=最新信息发布日, biz=enddate):
  gild_cn_eq_stock_dividinfo_event_{eventprocedure, ifdividend,
                                    totalcashdivicomrmb, exdividate_days}
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import a_share_code_map
from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_MAIN = ".data/raw/gild/LC_Dividend"
_STIB = ".data/raw/gild/LC_STIBDividend"
_SECU = ".data/raw/gild/SecuMain"
_SECU_COLS = ("innercode", "secucode", "secumarket", "secucategory")

#: 天数编码的基准日 —— 与上一代 `date_days_since_epoch` 派生器一致
_EPOCH = pd.Timestamp("1970-01-01")

#: 科创板表里"否"的编码, 统一改写成主板的 0
_STIB_NO_DIVIDEND = 2

_MAIN_COLS = ("innercode", "latestinfopubldate", "enddate", "jsid",
              "eventprocedure", "ifdividend", "totalcashdivicomrmb", "exdividate")
_STIB_COLS = ("innercode", "infopubldate", "enddate", "jsid",
              "eventprocedure", "ifdividend", "totalcashdivi", "exdividate")


def _output(field: str, main_col: str, stib_col: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name=f"gild_cn_eq_stock_dividinfo_event_{field}",
        fields_spec={"field": field},
        md_overrides={
            "matrix_source": f"gild.LC_Dividend.{main_col} ∪ LC_STIBDividend.{stib_col}",
            "raw_fields": ["innercode", "latestinfopubldate", "enddate", main_col, stib_col],
            "extract_snippet": (
                "union 主板+科创板分红表 (按语义配对, 非同名); join SecuMain for secu_code; "
                f"sort by jsid; pivot ann=最新信息发布日 x biz=enddate -> {field}"
            ),
        },
    )


class GildCnEqStockDividinfoEventMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_dividinfo_event_eventprocedure"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/LC_Dividend"
    date_col = "latestinfopubldate"
    unique_key = ("secucode", "latestinfopubldate", "enddate")
    matrix_source = "gild.LC_Dividend ∪ LC_STIBDividend — A 股分红事件 4 字段"
    transform_desc = (
        "union 主板+科创板 (按语义配对列); join SecuMain for secu_code; "
        "OTV PIT event: ann=最新信息发布日, biz=enddate"
    )
    scope = "A 股全市场分红事件 (含科创板与北交所)"
    adjusted = "不复权"
    frequency = "event"
    known_limitations = (
        "保留分红事件原始状态；年度、连续分红、TTM、3Y 聚合必须由消费端计算。",
        "★ 同一 (代码, 报告期, 最新信息发布日) 可以有多条分红记录 (中期/末期、不同分红对象、"
        "方案变更), OTV 形态一个坐标只放得下一个值 —— 本 matrix 按 JSID 取最后写入的那条。"
        "因此 totalcashdivicomrmb **不是当期合计派现总额**, 要总额必须在消费端按事件求和。"
        "与上一代逐点对账只有 8~15 处不同, 全是这类多记录选谁的差别 (上一代取 parquet "
        "物理顺序的最后一条, 不确定; 现在按 JSID 确定)。",
        "★ ann_date 已规范化到日期。上一代没做 normalize, latestinfopubldate 带时分秒直接"
        "进了行索引 —— 旧产物 9,096 行里有 1,032 行是 `2026-06-23 19:33:52` 这种, 同一天的"
        "分红事件被拆成多行, PIT 切片 `ann_date <= T` 在 T 当天会出现\"只看得见上午那几条\""
        "的诡异行为, groupby(biz_date).last() 的语义也被破坏。",
        "exdividate_days 以 epoch days 存储，消费端需转回 Timestamp 后按除权日自然年聚合。",
        "★ ifdividend 已统一到主板编码 (0=否, 1=是)。科创板原表用 2 表示"
        "\"否\", 本 matrix 落库时改写成 0 —— 不改的话下游按 `== 0` 筛不分红会"
        "漏掉科创板 4,695 条。24 (只转增) / 25 (派现+转增) 两边编码本就一致。",
        "★ 2026-09-16 起含科创板 —— 上一代只接主板表, 688/689 一列都没有。",
    )
    fields_spec = {
        "date_col": "latestinfopubldate",
        "ann_date_col": "latestinfopubldate",
        "biz_date_col": "enddate",
        "symbol_col": "secucode",
        "field": "eventprocedure",
    }  # noqa: RUF012
    # ★ outputs 内联字面量调用 (AST 分派/投影按产出名命中的前提, 禁改回生成式)
    outputs = (
        _output("eventprocedure", "EventProcedure", "EventProcedure"),
        _output("ifdividend", "IfDividend", "IfDividend"),
        _output("totalcashdivicomrmb", "TotalCashDiviComRMB", "TotalCashDivi"),
        _output("exdividate_days", "ExDiviDate", "ExDiviDate"),
    )
    dependencies = (
        MatrixDependency(ref=_MAIN, ref_type="raw", fields=_MAIN_COLS),
        MatrixDependency(ref=_STIB, ref_type="raw", fields=_STIB_COLS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )

    def build(self, ctx):
        main_dep, stib_dep, secu_dep = self.dependencies

        def norm(dep, ann_col: str, cash_col: str, *, stib: bool) -> pd.DataFrame:
            raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
            ifdiv = pd.to_numeric(raw["ifdividend"], errors="coerce")
            if stib:
                # 科创板的"否"是 2, 改写成主板的 0 (见文件头)
                ifdiv = ifdiv.replace(_STIB_NO_DIVIDEND, 0)
            exdivi = pd.to_datetime(raw["exdividate"], errors="coerce").dt.normalize()
            return pd.DataFrame({
                "innercode": raw["innercode"],
                "latestinfopubldate": pd.to_datetime(raw[ann_col], errors="coerce").dt.normalize(),
                "enddate": pd.to_datetime(raw["enddate"], errors="coerce").dt.normalize(),
                "jsid": pd.to_numeric(raw["jsid"], errors="coerce"),
                "eventprocedure": pd.to_numeric(raw["eventprocedure"], errors="coerce"),
                "ifdividend": ifdiv,
                "totalcashdivicomrmb": pd.to_numeric(raw[cash_col], errors="coerce"),
                "exdividate_days": (exdivi - _EPOCH).dt.days,
            })

        df = pd.concat([norm(main_dep, "latestinfopubldate", "totalcashdivicomrmb", stib=False),
                        norm(stib_dep, "infopubldate", "totalcashdivi", stib=True)],
                       ignore_index=True)
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(_SECU_COLS)})
        df["secucode"] = df["innercode"].map(a_share_code_map(secu))
        df = df.dropna(subset=["secucode", "latestinfopubldate", "enddate"])
        df = df.sort_values(["secucode", "enddate", "latestinfopubldate", "jsid"], kind="stable")

        symbols = sorted(df["secucode"].drop_duplicates().astype(str))
        handler = OTVHandler()
        frames: dict[str, pd.DataFrame] = {}
        for out_spec in self.outputs:
            field = out_spec.fields_spec["field"]
            sub = df.dropna(subset=[field])   # 与上一代 dropna_subset=[field] 一致
            wide = handler.fit(sub, {
                "date_col": "latestinfopubldate",
                "ann_date_col": "latestinfopubldate",
                "biz_date_col": "enddate",
                "symbol_col": "secucode",
                "field": field,
                "symbols": symbols,
            })
            frames[out_spec.matrix_name] = normalize_columns(wide, "stock")
        return frames

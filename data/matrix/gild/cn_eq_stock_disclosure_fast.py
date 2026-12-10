"""gild A 股业绩快报 3 字段事件 matrix (单类多产出)。

2026-09-16 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_express`` 改为
原表镜像 ``LC_FSPerformedLetters`` (主板/创业板) ∪ ``LC_STIBPerformLetters``
(科创板) + ``SecuMain`` (公司轴)。三个字段在两张表里**同名同义**, 直接 union。

代码轴换成公司轴后顺带修一处: 上一代按 `secumarket` 判后缀 (83→SH / 90→SZ /
其余看代码首位 6·9→SH 否则 SZ), 北交所的 4·8 开头代码会被判成 `.SZ`。现在走
`normalize_columns` 的标准规则, 北交所落 `.BJ`。旧产物 4226 列里北交所一列没有。

产物 (OTV PIT event, ann=infopubldate, biz=enddate):
  gild_cn_eq_stock_express_event_{npparentcompanyowners, operatingrevenue, operatingprofit}
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import a_share_company_map
from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_MAIN = ".data/raw/gild/LC_FSPerformedLetters"
_STIB = ".data/raw/gild/LC_STIBPerformLetters"
_SECU = ".data/raw/gild/SecuMain"

_FIELDS = ("npparentcompanyowners", "operatingrevenue", "operatingprofit")
_BASE_COLS = ("companycode", "infopubldate", "enddate", "ifnew", "jsid")
_SECU_COLS = ("companycode", "secucode", "secumarket", "secucategory")


def _express_output(field: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name=f"gild_cn_eq_stock_express_event_{field}",
        fields_spec={"field": field},
        md_overrides={
            "matrix_source": (f"gild.LC_FSPerformedLetters.{field} ∪ "
                              f"LC_STIBPerformLetters.{field}"),
            "raw_fields": [*_BASE_COLS, field],
            "extract_snippet": (
                "union 主板+科创板快报表; join SecuMain by CompanyCode; "
                f"sort by secucode,enddate,infopubldate,ifnew,jsid; pivot field={field}"
            ),
        },
    )


class DisclosureFastExpressEventMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_express_event_npparentcompanyowners"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/LC_FSPerformedLetters"
    matrix_source = "gild.LC_FSPerformedLetters ∪ LC_STIBPerformLetters — 业绩快报 3 字段"
    transform_desc = (
        "union 主板+科创板; join SecuMain by CompanyCode; "
        "OTV PIT event: ann=infopubldate, biz=enddate"
    )
    scope = "A 股全市场业绩快报披露股票 (含科创板与北交所)"
    adjusted = "不复权"
    frequency = "event/PIT"
    known_limitations = (
        "业绩快报为自愿披露事件，非全市场完整截面",
        "不在 matrix 层与正式财报合并；消费端按复现公式决定报告期选择和缺失处理",
        "同一 (代码, 报告期, 公告日) 多条记录按 (ifnew, jsid) 排序后取最后一条",
        "★ 2026-09-16 起北交所落 .BJ —— 上一代按代码首位判后缀会把 4/8 开头判成 .SZ。",
    )
    # ★ outputs 内联字面量调用 (AST 分派/投影按产出名命中的前提, 禁改回生成式)
    outputs = (
        _express_output("npparentcompanyowners"),
        _express_output("operatingrevenue"),
        _express_output("operatingprofit"),
    )
    dependencies = (
        MatrixDependency(ref=_MAIN, ref_type="raw", fields=_BASE_COLS + _FIELDS),
        MatrixDependency(ref=_STIB, ref_type="raw", fields=_BASE_COLS + _FIELDS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )

    def build(self, ctx):
        main_dep, stib_dep, secu_dep = self.dependencies

        def norm(dep) -> pd.DataFrame:
            raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
            out = pd.DataFrame({
                "companycode": raw["companycode"],
                "infopubldate": pd.to_datetime(raw["infopubldate"], errors="coerce").dt.normalize(),
                "enddate": pd.to_datetime(raw["enddate"], errors="coerce").dt.normalize(),
                "ifnew": pd.to_numeric(raw["ifnew"], errors="coerce"),
                "jsid": pd.to_numeric(raw["jsid"], errors="coerce"),
            })
            for f in _FIELDS:
                out[f] = pd.to_numeric(raw[f], errors="coerce")
            return out

        df = pd.concat([norm(main_dep), norm(stib_dep)], ignore_index=True)
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(_SECU_COLS)})
        codes = a_share_company_map(secu).rename("secucode").reset_index()
        df = df.merge(codes, on="companycode", how="inner")
        df = df.dropna(subset=["secucode", "infopubldate", "enddate"])
        df = df.sort_values(["secucode", "enddate", "infopubldate", "ifnew", "jsid"],
                            kind="stable").reset_index(drop=True)

        symbols = sorted(df["secucode"].drop_duplicates().astype(str))
        handler = OTVHandler()
        frames: dict[str, pd.DataFrame] = {}
        for out_spec in self.outputs:
            field = out_spec.fields_spec["field"]
            wide = handler.fit(df, {
                "date_col": "infopubldate",
                "ann_date_col": "infopubldate",
                "biz_date_col": "enddate",
                "symbol_col": "secucode",
                "field": field,
                "symbols": symbols,
            })
            frames[out_spec.matrix_name] = normalize_columns(wide, "stock")
        return frames

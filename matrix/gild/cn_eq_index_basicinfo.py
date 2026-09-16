"""gild 中信一级行业指数码 → 行业码的 OV 静态映射。

2026-09-16 迁移: raw 从上一代业务宽表 (``gild_legacy/cn_eq_index_basicinfo`` 的
``all.parquet`` + ``gild_legacy/cn_eq_stock_industry`` 的 ``classification.parquet``)
改为原表镜像 ``LC_IndexBasicInfo`` + ``LC_ExgIndustry`` + ``SecuMain`` (指数轴)。
筛选条件、按行业中文名 join、OV 落盘一步没改。

★ 顺带修掉一处目录纪律问题: 上一代的 build() 里直接 `pd.read_parquet(<硬编码路径>)`
  读两个具体文件, 绕过了 `ctx.load_raw` —— 依赖声明写的是 A 路径, 实际读的是 B
  路径, 两者不一致也不会有人发现。现在两条依赖都走 ctx。

映射方式: LC_IndexBasicInfo 里筛现行的中信 2019 一级行业指数 (industrystandard=37
& indextype=30 & componenttype=1001 & indexdesigntype=1 & relationship=5 &
enddate 为空 & 指数代码形如 CI005xxx), 指数简称去掉 "中信" 前缀后, 与
LC_ExgIndustry (standard=37 & ifperformed=1) 的一级行业中文名对齐。
424 个 CI005xxx 指数里能对上一级行业名的正好 30 个, 其余是二三级行业指数。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.ov_handler import OVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_INDEX = ".data/raw/gild/LC_IndexBasicInfo"
_INDUSTRY = ".data/raw/gild/LC_ExgIndustry"
_SECU = ".data/raw/gild/SecuMain"

#: 中信行业 2019 版
_CITIC_2019 = 37
#: 行业指数 / 成分类型 / 设计类型 / 与主指数关系 —— 与上一代逐值一致
_INDEX_TYPE = 30
_COMPONENT_TYPE = 1001
_DESIGN_TYPE = 1
_RELATIONSHIP = 5
#: 证券类别 4 = 指数
_INDEX_CATEGORY = 4

_INDEX_COLS = ("indexcode", "industrystandard", "indextype", "componenttype",
               "indexdesigntype", "relationship", "enddate")
_INDUSTRY_COLS = ("standard", "ifperformed", "firstindustrycode", "firstindustryname")
_SECU_COLS = ("innercode", "secucode", "secuabbr", "secucategory")


class IndexBasicinfoStaticCitic1FirstIndustryCodeMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode"
    source = "gild"
    author = "panyue"
    form = "OV"
    raw_cache_dir = "gild/LC_IndexBasicInfo"
    matrix_source = "gild.LC_IndexBasicInfo + LC_ExgIndustry standard=37 + SecuMain"
    transform_desc = (
        "OV static mapping: CITIC 2019 level-1 industry index code -> "
        "Gild stock-industry firstindustrycode, joined by current industry Chinese name."
    )
    scope = "CITIC 2019 level-1 A-share industry indexes, 30 industries"
    adjusted = "not applicable"
    frequency = "static"
    known_limitations = (
        "Static dictionary mapping; historical stock membership still comes from "
        "gild_cn_eq_stock_industry_zx1_firstindustrycode event_state_snapshot.",
        "Index quote CI005030 starts in 2017; before that date the industry can be "
        "present in stock industry mapping but has no tradable index quote.",
        "按行业中文名 join —— 聚源若改了指数简称或行业名, 对不上的那个行业会静默少一列; "
        "产物应当恰好 30 列 (中信 2019 一级行业数)。",
    )
    dependencies = (
        MatrixDependency(ref=_INDEX, ref_type="raw", fields=_INDEX_COLS),
        MatrixDependency(ref=_INDUSTRY, ref_type="raw", fields=_INDUSTRY_COLS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )

    def build(self, ctx):
        index_dep, industry_dep, secu_dep = self.dependencies
        raw_index = ctx.load_raw(index_dep, loader={"select_columns": list(_INDEX_COLS)})
        industry = ctx.load_raw(industry_dep, loader={"select_columns": list(_INDUSTRY_COLS)})
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(_SECU_COLS)})

        code_map = (
            industry.loc[
                industry["standard"].eq(_CITIC_2019) & industry["ifperformed"].eq(1),
                ["firstindustrycode", "firstindustryname"],
            ]
            .drop_duplicates()
            .copy()
        )
        code_map["industry_name_key"] = code_map["firstindustryname"].astype(str).str.strip()

        idx = secu[secu["secucategory"].eq(_INDEX_CATEGORY)].drop_duplicates("innercode")
        selected = raw_index.loc[
            raw_index["industrystandard"].eq(_CITIC_2019)
            & raw_index["indextype"].eq(_INDEX_TYPE)
            & raw_index["componenttype"].eq(_COMPONENT_TYPE)
            & raw_index["indexdesigntype"].eq(_DESIGN_TYPE)
            & raw_index["relationship"].eq(_RELATIONSHIP)
            & raw_index["enddate"].isna(),
            ["indexcode"],
        ].copy()
        selected["secucode"] = selected["indexcode"].map(idx.set_index("innercode")["secucode"])
        selected["secuabbr"] = selected["indexcode"].map(idx.set_index("innercode")["secuabbr"])
        selected = selected[selected["secucode"].astype(str).str.fullmatch(r"CI005\d{3}", na=False)]
        selected["industry_name_key"] = (
            selected["secuabbr"].astype(str).str.replace(r"^中信", "", regex=True).str.strip()
        )

        mapped = selected.merge(code_map, on="industry_name_key", how="left")
        mapped["firstindustrycode"] = pd.to_numeric(mapped["firstindustrycode"], errors="coerce")
        mapped = mapped.dropna(subset=["firstindustrycode"]).sort_values("secucode")
        fitted = OVHandler().fit(mapped, {"symbol_col": "secucode", "field": "firstindustrycode"})
        return normalize_columns(fitted, "index")

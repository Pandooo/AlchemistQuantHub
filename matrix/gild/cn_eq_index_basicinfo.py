"""gild CITIC 一级行业指数码→行业码 OV 静态映射 (executor 内联 builder 真迁移)。

class-base 迁移自 ``quant_core/matrix/executor.py`` 内联方法
``_build_gild_citic_index_map`` (契约 ``gild_index_basicinfo_citic1_map``):
逻辑复制进 ``build()``; executor custom 分支的删除由主线处理, 本文件不改 executor。

派生链 = 读 gild cn_eq_index_basicinfo all.parquet (筛 industrystandard=37 &
indextype=30 & componenttype=1001 & indexdesigntype=1 & relationship=5 &
enddate isna 的现行 CI005*** 一级行业指数) + cn_eq_stock_industry
classification.parquet (standard=37 & ifperformed=1 的行业码字典), secuabbr 去
"中信" 前缀后按行业中文名 join → OV 单行静态映射 (columns=CI005xxx,
value=firstindustrycode)。``OVHandler().fit`` + ``normalize_columns`` 复用
``raw_to_matrix.convert`` 内同一批构建工具 — 与旧 executor 产物逐字节 parity。

两个 raw 文件均为文件级选择 (industry 目录混 classification/change 两文件,
loader 无文件级选择), 按声明 raw 依赖直接读文件。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.ov_handler import OVHandler
from quant_core.matrix.symbol_normalize import normalize_columns


class IndexBasicinfoStaticCitic1FirstIndustryCodeMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OV"
    raw_cache_dir = "gild/cn_eq_index_basicinfo"
    matrix_source = "gild.cn_eq_index_basicinfo + gild.cn_eq_stock_industry standard=37"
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
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_index_basicinfo",
            ref_type="raw",
            fields=(
                "secucode",
                "secuabbr",
                "industrystandard",
                "indextype",
                "componenttype",
                "indexdesigntype",
                "relationship",
                "enddate",
            ),
        ),
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_industry",
            ref_type="raw",
            fields=("standard", "ifperformed", "firstindustrycode", "firstindustryname"),
        ),
    )

    def build(self, ctx):
        raw_index = pd.read_parquet(
            ctx.project_root / ".data" / "raw" / "gild" / "cn_eq_index_basicinfo" / "all.parquet"
        )
        industry = pd.read_parquet(
            ctx.project_root
            / ".data"
            / "raw"
            / "gild"
            / "cn_eq_stock_industry"
            / "classification.parquet"
        )
        code_map = (
            industry.loc[
                industry["standard"].eq(37) & industry["ifperformed"].eq(1),
                ["firstindustrycode", "firstindustryname"],
            ]
            .drop_duplicates()
            .copy()
        )
        code_map["industry_name_key"] = code_map["firstindustryname"].astype(str).str.strip()
        selected = raw_index.loc[
            raw_index["industrystandard"].eq(37)
            & raw_index["indextype"].eq(30)
            & raw_index["componenttype"].eq(1001)
            & raw_index["indexdesigntype"].eq(1)
            & raw_index["relationship"].eq(5)
            & raw_index["enddate"].isna(),
            ["secucode", "secuabbr"],
        ].copy()
        selected = selected[selected["secucode"].astype(str).str.fullmatch(r"CI005\d{3}", na=False)]
        selected["industry_name_key"] = (
            selected["secuabbr"].astype(str).str.replace(r"^中信", "", regex=True).str.strip()
        )
        mapped = selected.merge(code_map, on="industry_name_key", how="left")
        mapped["firstindustrycode"] = pd.to_numeric(mapped["firstindustrycode"], errors="coerce")
        mapped = mapped.dropna(subset=["firstindustrycode"]).sort_values("secucode")
        fitted = OVHandler().fit(mapped, {"symbol_col": "secucode", "field": "firstindustrycode"})
        return normalize_columns(fitted, "index")

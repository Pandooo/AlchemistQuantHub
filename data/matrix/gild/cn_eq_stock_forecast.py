"""gild A 股业绩预告 (累计利润) matrix。

2026-09-16 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_forecast``
改为原表镜像 ``LC_PerformanceForecast`` (主板/创业板) ∪ ``LC_STIBPerformForecast``
(科创板) + ``SecuMain`` (公司轴)。

★ 顺带补上**一直缺席的科创板** —— 旧产物 4810 列里 688/689 开头一列都没有。
  科创板的业绩预告在单独的 `LC_STIBPerformForecast` 表, 上一代没接。

★★ 两张表装同一个数的列名不同, 必须按语义配对:

      语义                    主板 LC_PerformanceForecast   科创板 LC_STIBPerformForecast
      预计累计利润下限 (元)    EProfitFloor                  EValueFloor

  科创板表**根本没有 EProfitFloor 列**, 而主板表的 EValueFloor 在
  forecastobject=10 的 13.5 万行里**全是空的**。按列名拼表的话, 科创板会整体
  落空。两边量级一致 (中位数 3500 万 vs 4300 万元), 确认是同一口径。

产物 (OTV, ann=infopubldate, biz=enddate):
  gild_cn_eq_stock_forecast_object10_eprofitfloor
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import a_share_company_map
from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_MAIN = ".data/raw/gild/LC_PerformanceForecast"
_STIB = ".data/raw/gild/LC_STIBPerformForecast"
_SECU = ".data/raw/gild/SecuMain"

#: 预告对象 10 = 累计利润 (其余: 20 营业收入 / 30 每股收益 / 40 净利润增长率 …)
_OBJECT_CUM_PROFIT = 10
_FIELD = "eprofitfloor"

#: (依赖, 该表装"预计累计利润下限"的列名) —— 按语义配对, 不按名字
_MAIN_COLS = ("companycode", "infopubldate", "enddate", "forecastobject", "jsid", "eprofitfloor")
_STIB_COLS = ("companycode", "infopubldate", "enddate", "forecastobject", "jsid", "evaluefloor")
_SECU_COLS = ("companycode", "secucode", "secumarket", "secucategory")


class GildCnEqStockForecastObject10EprofitfloorMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_forecast_object10_eprofitfloor"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/LC_PerformanceForecast"
    matrix_source = (
        "gild.LC_PerformanceForecast.EProfitFloor ∪ LC_STIBPerformForecast.EValueFloor "
        "(forecastobject=10) + SecuMain (公司轴)"
    )
    transform_desc = (
        "filter forecastobject=10; union 主板+科创板 (按语义配对列); "
        "join SecuMain by CompanyCode; OTV PIT: ann=infopubldate, biz=enddate"
    )
    scope = "A 股业绩预告 forecastobject=10 累计利润 (含科创板与北交所)"
    adjusted = "不复权"
    frequency = "event/PIT"
    known_limitations = (
        "仅 forecastobject=10 (累计利润); 不含营业收入/每股收益/增长率等其他预告对象。",
        "值为预计区间的**下限** (EProfitFloor / EValueFloor), 单位元; 上限未进 matrix。",
        "★ 2026-09-16 起含科创板 —— 上一代只接主板表, 688/689 一列都没有。",
        "同一 (代码, 报告期, 公告日) 多行时按 JSID 取最后写入的版本。",
        "★ 原表偶有量级异常值, 且聚源 2026-08 改写过一批历史行 (原表 XGRQ 可查)。"
        "与上一代逐点对账只有 6 处数值不同, 但其中能看出问题的有: 600975 新窗能源"
        "2020Q3 预计利润下限 1.8 万亿元 (2026-08-07 新写入), 603227 圣元环保 2020H1"
        "从 506 万被改成 506 元量级 (2026-08-10 改写)。消费端做极值裁剪时要留意。",
    )
    fields_spec = {
        "date_col": "infopubldate",
        "ann_date_col": "infopubldate",
        "biz_date_col": "enddate",
        "symbol_col": "secucode",
        "field": _FIELD,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(ref=_MAIN, ref_type="raw", fields=_MAIN_COLS),
        MatrixDependency(ref=_STIB, ref_type="raw", fields=_STIB_COLS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )

    def build(self, ctx):
        main_dep, stib_dep, secu_dep = self.dependencies

        def norm(dep, value_col: str) -> pd.DataFrame:
            raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
            sel = raw[raw["forecastobject"] == _OBJECT_CUM_PROFIT]
            return pd.DataFrame({
                "companycode": sel["companycode"],
                "infopubldate": pd.to_datetime(sel["infopubldate"], errors="coerce").dt.normalize(),
                "enddate": pd.to_datetime(sel["enddate"], errors="coerce").dt.normalize(),
                "jsid": pd.to_numeric(sel["jsid"], errors="coerce"),
                _FIELD: pd.to_numeric(sel[value_col], errors="coerce"),
            })

        df = pd.concat([norm(main_dep, "eprofitfloor"), norm(stib_dep, "evaluefloor")],
                       ignore_index=True)
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(_SECU_COLS)})
        codes = a_share_company_map(secu).rename("secucode").reset_index()
        df = df.merge(codes, on="companycode", how="inner")
        df = df.dropna(subset=["secucode", "infopubldate", "enddate", _FIELD])

        # 同一坐标多行时让 JSID 最大的排最后 —— pivot 取最后一行
        df = df.sort_values(["secucode", "enddate", "infopubldate", "jsid"], kind="stable")
        wide = OTVHandler().fit(df, {
            "date_col": "infopubldate",
            "ann_date_col": "infopubldate",
            "biz_date_col": "enddate",
            "symbol_col": "secucode",
            "field": _FIELD,
            "symbols": sorted(df["secucode"].drop_duplicates().astype(str)),
        })
        return normalize_columns(wide, "stock")

"""wind 正式财报 IS Original/Adjusted/OA PIT matrix (contract_candidate 考证迁移, class-base)。

考证源 (逻辑真搬进 build(), 不 import 原脚本):
- ``factor/panyue/legacy_whf_factors_daily/rounds/r0_smoke/build_formal_oa_merge.py``
  - ``build_group_long()`` + ``long_to_matrix()`` → Original (408001000+408005000) /
    Adjusted (408004000+408050000) 单侧 PIT pivot (source_normalized 四类);
  - ``build_oa_merged()`` → WHF financial_statement.py get_data() 的 OA 合并复现
    (factor 两类, 上游 = 本文件 Original/Adjusted 四类)。

parity 结论 (2026-07-02, 同当前 raw):
- 六类均: 旧脚本 == 新类 (逐字节, check_exact); OA 侧旧脚本为 raw 长表级合并, 新类为
  上游 matrix stack 级合并 (float32 存储值 roundtrip 无损, 合并裁决只依赖键不依赖值)。
- vs 现存 parquet (2026-06-09 构建): 纯 raw 水位漂移 — raw cn_eq_stock_fininfo 已于
  2026-06-25 重拉, 共同 (index, columns) 上值 0 不等 / 0 丢失, 重建仅新增 59/13/60
  (net_profit 侧) 与 59/13/60 (oper_rev 侧) 个新公告行; 逻辑忠实, 重算即刷新水位。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW_FININFO_IS_MRQ = ".data/raw/wind/cn_eq_stock_fininfo/is/MRQ"

# WHF get_data() 口径的 statement_type 组 (组内高码优先)
_ORIGINAL_TYPES = ("408001000", "408005000")  # 原始合并 + 更正前
_ADJUSTED_TYPES = ("408004000", "408050000")  # 调整合并 + 调整前


def _pit_group_pivot(raw: pd.DataFrame, types: tuple[str, ...], field: str) -> pd.DataFrame:
    """statement_type 组过滤 + 组内优先级去重 + PIT pivot。

    原 build_formal_oa_merge.build_group_long + long_to_matrix 原样搬运:
    同 (ann_date, biz_date, stock) 多版本时 sort(stock,biz,ann,statement_type)
    keep='last' → 组内高码 (更正/调整前) 胜出; 值 NaN 行在去重后剔除。
    """
    df = raw[raw["statement_type"].isin(list(types))].copy()
    df = df.dropna(subset=["actual_ann_dt", "report_period"])
    df["ann_date"] = pd.to_datetime(df["actual_ann_dt"], format="%Y%m%d", errors="coerce")
    df["biz_date"] = pd.to_datetime(df["report_period"], format="%Y%m%d", errors="coerce")
    df = df.dropna(subset=["ann_date", "biz_date"])
    df["value"] = pd.to_numeric(df[field], errors="coerce")
    long = df[["ann_date", "biz_date", "wind_code", "value", "statement_type"]]
    long = long.sort_values(["wind_code", "biz_date", "ann_date", "statement_type"])
    long = long.drop_duplicates(subset=["ann_date", "biz_date", "wind_code"], keep="last")
    long = long.dropna(subset=["value"])
    pivot = long.pivot_table(
        index=["ann_date", "biz_date"],
        columns="wind_code",
        values="value",
        aggfunc="last",
    )
    pivot.columns.name = None
    return pivot.sort_index().astype("float32")


# ── Original / Adjusted 单侧 PIT (source_normalized: statement_type 组过滤) ────


class _FininfoStGroupBase(BaseMatrix):
    """共享声明基类 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    matrix_class = "source_normalized"
    source = "wind"
    author = "panyue"
    scope = "A 股全市场 (正式财报披露公司)"
    adjusted = "不复权 (财报原值)"
    frequency = "event/report_period"

    # 子类只需覆盖: matrix_name / matrix_source / known_limitations /
    # same_type_diff_source / _field / _types
    _field: str = ""
    _types: tuple[str, ...] = ()

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls._field:
            return
        types_desc = ", ".join(cls._types)
        cls.derivation = (
            f"filter(statement_type in ({types_desc})) → dropna(actual_ann_dt, report_period) → "
            "to_datetime(%Y%m%d) → sort(wind_code, biz_date, ann_date, statement_type) → "
            "drop_duplicates((ann_date,biz_date,wind_code), keep=last) [组内高码优先] → "
            f"dropna(value) → pivot_table(index=(ann_date,biz_date), columns=wind_code, "
            f"values={cls._field}, aggfunc=last) → float32"
        )
        cls.transform_desc = (
            f"statement_type in ({types_desc}) 组合并; 同 (ann_date, biz_date, stock) 内 "
            f"{cls._types[-1]} 优先; ann=actual_ann_dt, biz=report_period; "
            f"pivot 字段 {cls._field} (元)"
        )
        cls.dependencies = (
            MatrixDependency(
                ref=_RAW_FININFO_IS_MRQ,
                ref_type="raw",
                fields=(
                    "wind_code",
                    "actual_ann_dt",
                    "report_period",
                    "statement_type",
                    cls._field,
                ),
            ),
        )

    def build(self, ctx):
        dep = self.dependencies[0]
        raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
        return _pit_group_pivot(raw, self._types, self._field)


class FininfoIsOriginalPitNetProfitMatrix(_FininfoStGroupBase):
    matrix_name = "wind_cn_eq_stock_fininfo_is_original_pit_net_profit"
    matrix_source = "wind.AShareIncomeStatement (cn_eq_stock_fininfo IS MRQ) - Original 归母净利润"
    known_limitations = (
        "statement_type: 408001000 (原始合并) + 408005000 (更正前); WHF get_data() Original 侧",
        "单位: 元 (raw 原生, 无换算)",
    )
    same_source_other = (
        {
            "path": "matrix/wind_cn_eq_stock_fininfo_is_oa_pit_net_profit",
            "diff_desc": "OA (Original+Adjusted merged) 合并版",
        },
    )
    _field = "net_profit_excl_min_int_inc"
    _types = _ORIGINAL_TYPES


class FininfoIsOriginalPitOperRevMatrix(_FininfoStGroupBase):
    matrix_name = "wind_cn_eq_stock_fininfo_is_original_pit_oper_rev"
    matrix_source = "wind.AShareIncomeStatement (cn_eq_stock_fininfo IS MRQ) - Original 营业收入"
    known_limitations = (
        "statement_type: 408001000 (原始合并) + 408005000 (更正前); WHF get_data() Original 侧",
        "单位: 元 (raw 原生, 无换算)",
    )
    same_source_other = (
        {
            "path": "matrix/wind_cn_eq_stock_fininfo_is_oa_pit_oper_rev",
            "diff_desc": "OA (Original+Adjusted merged) 合并版",
        },
    )
    _field = "oper_rev"
    _types = _ORIGINAL_TYPES


class FininfoIsAdjustedPitNetProfitMatrix(_FininfoStGroupBase):
    matrix_name = "wind_cn_eq_stock_fininfo_is_adjusted_pit_net_profit"
    matrix_source = "wind.AShareIncomeStatement (cn_eq_stock_fininfo IS MRQ) - Adjusted 归母净利润"
    known_limitations = (
        "statement_type: 408004000 (调整合并) + 408050000 (调整前); WHF get_data() Adjusted 侧",
        "Adjusted 报表可能含后验修正, 非严格 PIT",
        "单位: 元 (raw 原生, 无换算)",
    )
    same_source_other = (
        {
            "path": "matrix/wind_cn_eq_stock_fininfo_is_original_pit_net_profit",
            "diff_desc": "Original (408001000+408005000) 侧",
        },
    )
    _field = "net_profit_excl_min_int_inc"
    _types = _ADJUSTED_TYPES


class FininfoIsAdjustedPitOperRevMatrix(_FininfoStGroupBase):
    matrix_name = "wind_cn_eq_stock_fininfo_is_adjusted_pit_oper_rev"
    matrix_source = "wind.AShareIncomeStatement (cn_eq_stock_fininfo IS MRQ) - Adjusted 营业收入"
    known_limitations = (
        "statement_type: 408004000 (调整合并) + 408050000 (调整前); WHF get_data() Adjusted 侧",
        "Adjusted 报表可能含后验修正, 非严格 PIT",
        "单位: 元 (raw 原生, 无换算)",
    )
    same_source_other = (
        {
            "path": "matrix/wind_cn_eq_stock_fininfo_is_original_pit_oper_rev",
            "diff_desc": "Original (408001000+408005000) 侧",
        },
    )
    _field = "oper_rev"
    _types = _ADJUSTED_TYPES


# ── OA 合并 (factor: 上游是本文件 Original/Adjusted matrix) ────────────────────


class _FininfoOaMergeBase(BaseMatrix):
    """共享声明基类: WHF get_data() OA 合并 (下划线开头 → 不被发现)。"""

    matrix_class = "factor"
    source = "wind"
    author = "panyue"
    owner_code = "LEGACY_WHF_FACTORS_DAILY"
    scope = "A 股全市场 (正式财报披露公司)"
    adjusted = "不复权 (财报原值)"
    frequency = "event/report_period"
    known_limitations = (
        "Adjusted 含后验修正, 非严格 PIT; 与 RQ PIT 全版本存在差异",
    )

    # 子类只需覆盖: matrix_name / matrix_source / same_type_diff_source / _sources
    _sources: tuple[tuple[str, int], ...] = ()  # ((上游 matrix 名, priority), ...) 升序

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls._sources:
            return
        cls.dependencies = tuple(
            MatrixDependency(ref=name, ref_type="matrix") for name, _ in cls._sources
        )
        priority_desc = " < ".join(f"{name}(p={pri})" for name, pri in cls._sources)
        cls.derivation = (
            "各上游 astype(float64) → stack 长表 → concat → "
            "sort(stock,biz_date,ann_date,priority) → "
            "drop_duplicates((ann_date,biz_date,stock), keep=last) → "
            "pivot_table(index=(ann_date,biz_date), columns=stock, aggfunc=last) → float32; "
            f"优先级升序: {priority_desc}"
        )
        cls.transform_desc = (
            "WHF financial_statement.py get_data() OA 合并复现: 同 (ann_date,biz_date,stock) "
            "时 Adjusted 优先 (NaN 行已在上游剔除, Original 自动补位=Flag2); 不同 ann_date "
            "多版本保留 (消费端 PIT 切片取最晚公告=Flag3); 不同 biz_date 时 Q0 取最大 "
            "biz_date=Flag1; " + priority_desc
        )
        if not cls.rebuild_hint:
            cls.rebuild_hint = f".venv/bin/python3 -m quant_core.matrix build {cls.matrix_name}"

    def build(self, ctx):
        parts: list[pd.DataFrame] = []
        for name, pri in self._sources:
            mat = ctx.load_matrix(name, keep_ann=True).astype("float64")
            stacked = mat.stack(future_stack=True).dropna()
            stacked.name = "value"
            long = stacked.reset_index()
            long.columns = ["ann_date", "biz_date", "stock", "value"]
            long["priority"] = pri
            parts.append(long)
        combined = pd.concat(parts, ignore_index=True)
        combined = combined.sort_values(["stock", "biz_date", "ann_date", "priority"])
        combined = combined.drop_duplicates(subset=["ann_date", "biz_date", "stock"], keep="last")
        pivot = combined.pivot_table(
            index=["ann_date", "biz_date"],
            columns="stock",
            values="value",
            aggfunc="last",
        )
        pivot.columns.name = None
        return pivot.sort_index().astype("float32")


class FininfoIsOaPitNetProfitMatrix(_FininfoOaMergeBase):
    matrix_name = "wind_cn_eq_stock_fininfo_is_oa_pit_net_profit"
    matrix_source = "wind 正式财报归母净利润 Original + Adjusted PIT 合并 (WHF get_data OA 口径)"
    same_type_diff_source = (
        {
            "path": "matrix/ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company",
            "diff_desc": "RQ 正式财报 PIT 全版本 (优先源)",
        },
    )
    _sources = (
        ("wind_cn_eq_stock_fininfo_is_original_pit_net_profit", 0),
        ("wind_cn_eq_stock_fininfo_is_adjusted_pit_net_profit", 1),
    )


class FininfoIsOaPitOperRevMatrix(_FininfoOaMergeBase):
    matrix_name = "wind_cn_eq_stock_fininfo_is_oa_pit_oper_rev"
    matrix_source = "wind 正式财报营业收入 Original + Adjusted PIT 合并 (WHF get_data OA 口径)"
    same_type_diff_source = (
        {
            "path": "matrix/ricequant_cn_eq_stock_fin_is_all_operating_revenue",
            "diff_desc": "RQ 正式财报 PIT 全版本 (优先源)",
        },
    )
    _sources = (
        ("wind_cn_eq_stock_fininfo_is_original_pit_oper_rev", 0),
        ("wind_cn_eq_stock_fininfo_is_adjusted_pit_oper_rev", 1),
    )

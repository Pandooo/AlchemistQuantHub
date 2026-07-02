"""wind 业绩快报/预告 PIT matrix (contract_candidate 考证迁移, class-base)。

考证源 (逻辑真搬进 build(), 不 import 原脚本):
- ``factor/panyue/legacy_whf_factors_daily/exploration/build_wind_pit_matrices.py``
  ``build_express_matrices()`` → 快报单源 PIT pivot (source_normalized 两类)。
- ``factor/panyue/legacy_whf_factors_daily/exploration/build_whf_combined_pit.py``
  ``combine_matrices_whf()`` → WHF 多源优先级合并 (factor 五类; 非 OA 组合的输入
  组成按现存 ``.data/matrix/*.md`` §2 描述, 重建结果与现存 parquet 逐字节一致)。

parity 结论 (2026-07-02, 同当前 raw / 上游 matrix):
- profitexpress_pit_net_profit / _pit_oper_rev: 旧脚本 == 新类 == 现存 parquet。
- finexpress_pit_net_profit / _pit_oper_rev: 按 .md 重建 == 现存 parquet (PASS vs existing)。
- finexpress_oa_pit_net_profit / _oa_pit_oper_rev: 旧脚本 == 新类 == 现存 parquet。
- finnoticeexpress_oa_pit_net_profit: 旧脚本 == 新类; 与现存 parquet 存在漂移 —
  上游 wind_cn_eq_stock_profitnotice_pit_netprofitmin 已于 2026-06-25 契约化重建
  (直取 netprofitmin, 去掉 NVL(min,max) 与 ann-biz>=-90d 过滤), 现存组合产物 (2026-06-09)
  锚定旧上游, 重算即刷新。
- finnoticeexpress_pit_net_profit (非 OA 三合一): 无现行源码, 按 .md 重建与现存
  parquet 不一致 (同为 notice 上游配方漂移) → NO_SOURCE, 不在本文件落类。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW_PROFITEXPRESS = ".data/raw/wind/cn_eq_stock_profitexpress"


def _pit_pivot(
    df: pd.DataFrame,
    ann_col: str,
    biz_col: str,
    symbol_col: str,
    value_col: str,
) -> pd.DataFrame:
    """PIT 事件 pivot (原 build_wind_pit_matrices.build_pit_matrix 原样搬运)。

    (ann_date, biz_date, symbol) 多版本时 sort 后 keep='last'。
    """
    work = df[[ann_col, biz_col, symbol_col, value_col]].copy()
    work = work.dropna(subset=[ann_col, biz_col, symbol_col, value_col])
    work[ann_col] = pd.to_datetime(work[ann_col], format="%Y%m%d", errors="coerce")
    work[biz_col] = pd.to_datetime(work[biz_col], format="%Y%m%d", errors="coerce")
    work = work.dropna(subset=[ann_col, biz_col])
    work = work.sort_values([ann_col, biz_col, symbol_col])
    work = work.drop_duplicates(subset=[ann_col, biz_col, symbol_col], keep="last")
    pivot = work.pivot_table(
        index=[ann_col, biz_col],
        columns=symbol_col,
        values=value_col,
        aggfunc="last",
    )
    pivot.index.names = ["ann_date", "biz_date"]
    pivot.columns.name = None
    return pivot.sort_index().astype("float32")


def _combine_whf(source_list: list[tuple[pd.DataFrame, int]]) -> pd.DataFrame:
    """WHF 多源优先级合并 (原 build_whf_combined_pit.combine_matrices_whf 原样搬运)。

    同 (ann_date, biz_date, stock): priority 高者胜; 不同 ann_date 的多版本全部保留
    (PIT MultiIndex 由消费端 ``get_matrix(T=...)`` 自然裁决)。
    """
    parts: list[pd.DataFrame] = []
    for mat, pri in source_list:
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


# ── 快报单源 PIT (source_normalized: NVL 公告日归一 + PIT pivot) ──────────────


class _ExpressPitBase(BaseMatrix):
    """共享声明基类 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    matrix_class = "source_normalized"
    source = "wind"
    author = "panyue"
    scope = "A 股全市场 (业绩快报披露公司)"
    adjusted = "不复权 (财报原值)"
    frequency = "event/report_period"
    known_limitations = (
        "快报覆盖面 <30% 上市公司, 早期年份覆盖更少",
        "单位: 元 (raw 原生, 无换算)",
    )

    # 子类只需覆盖: matrix_name / matrix_source / _field
    _field: str = ""

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls._field:
            return
        cls.derivation = (
            "eff_ann_dt = NVL(actual_ann_dt, ann_dt); dropna → to_datetime(%Y%m%d) → "
            "sort(ann,biz,symbol) → drop_duplicates((ann,biz,symbol), keep=last) → "
            f"pivot_table(index=(ann_date,biz_date), columns=wind_code, values={cls._field}, "
            "aggfunc=last) → float32"
        )
        cls.transform_desc = (
            f"PIT 双 index 宽表: ann=NVL(actual_ann_dt, ann_dt), biz=report_period; "
            f"pivot 快报字段 {cls._field} (元)"
        )
        cls.dependencies = (
            MatrixDependency(
                ref=_RAW_PROFITEXPRESS,
                ref_type="raw",
                fields=("wind_code", "actual_ann_dt", "ann_dt", "report_period", cls._field),
            ),
        )

    def build(self, ctx):
        dep = self.dependencies[0]
        raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
        raw["eff_ann_dt"] = raw["actual_ann_dt"].fillna(raw["ann_dt"])
        return _pit_pivot(raw, "eff_ann_dt", "report_period", "wind_code", self._field)


class ProfitExpressPitNetProfitMatrix(_ExpressPitBase):
    matrix_name = "wind_cn_eq_stock_profitexpress_pit_net_profit"
    matrix_source = "wind.AShareProfitExpress (cn_eq_stock_profitexpress) - 归母净利润"
    _field = "net_profit_excl_min_int_inc"


class ProfitExpressPitOperRevMatrix(_ExpressPitBase):
    matrix_name = "wind_cn_eq_stock_profitexpress_pit_oper_rev"
    matrix_source = "wind.AShareProfitExpress (cn_eq_stock_profitexpress) - 营业收入"
    _field = "oper_rev"


# ── WHF 多源优先级合并 (factor: 上游是其他 matrix) ────────────────────────────


class _WhfCombinedPitBase(BaseMatrix):
    """共享声明基类: WHF concat + 优先级去重合并 (下划线开头 → 不被发现)。"""

    matrix_class = "factor"
    source = "wind"
    author = "panyue"
    owner_code = "LEGACY_WHF_FACTORS_DAILY"
    scope = "A 股全市场"
    adjusted = "不复权 (财报原值)"
    frequency = "event/report_period"

    # 子类只需覆盖: matrix_name / matrix_source / known_limitations / _sources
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
            "WHF 多源 PIT 合并: 同 (ann_date,biz_date,stock) 高优先级胜出, "
            "不同 ann_date 多版本保留 (消费端 PIT 切片裁决); " + priority_desc
        )
        if not cls.rebuild_hint:
            cls.rebuild_hint = f".venv/bin/python3 -m quant_core.matrix build {cls.matrix_name}"

    def build(self, ctx):
        mats = [
            (ctx.load_matrix(name, keep_ann=True).astype("float64"), pri)
            for name, pri in self._sources
        ]
        return _combine_whf(mats)


class FinExpressPitNetProfitMatrix(_WhfCombinedPitBase):
    matrix_name = "wind_cn_eq_stock_finexpress_pit_net_profit"
    matrix_source = "wind 快报NP + 正式NP(408001000) 二源合并 (WHF get_express_data Original 口径)"
    known_limitations = (
        "formal 上游 fininfo_is_pit_net_profit 契约状态 blocked_non_pit_snapshot (Wind 追溯修正快照, 非严格 PIT), 仅旧公式对照用",
        "仅 Original (408001000) 口径; OA 合并口径见 wind_cn_eq_stock_finexpress_oa_pit_net_profit",
    )
    same_source_other = (
        {
            "path": "matrix/wind_cn_eq_stock_finexpress_oa_pit_net_profit",
            "diff_desc": "OA (Original+Adjusted merged) 正式财报口径版本",
        },
    )
    _sources = (
        ("wind_cn_eq_stock_profitexpress_pit_net_profit", 0),
        ("wind_cn_eq_stock_fininfo_is_pit_net_profit", 2),
    )


class FinExpressPitOperRevMatrix(_WhfCombinedPitBase):
    matrix_name = "wind_cn_eq_stock_finexpress_pit_oper_rev"
    matrix_source = "wind 快报OR + 正式OR(408001000) 二源合并 (WHF get_express_data Original 口径)"
    known_limitations = (
        "formal 上游 fininfo_is_pit_oper_rev 契约状态 blocked_non_pit_snapshot (Wind 追溯修正快照, 非严格 PIT), 仅旧公式对照用",
        "仅 Original (408001000) 口径; OA 合并口径见 wind_cn_eq_stock_finexpress_oa_pit_oper_rev",
    )
    same_source_other = (
        {
            "path": "matrix/wind_cn_eq_stock_finexpress_oa_pit_oper_rev",
            "diff_desc": "OA (Original+Adjusted merged) 正式财报口径版本",
        },
    )
    _sources = (
        ("wind_cn_eq_stock_profitexpress_pit_oper_rev", 0),
        ("wind_cn_eq_stock_fininfo_is_pit_oper_rev", 2),
    )


class FinExpressOaPitNetProfitMatrix(_WhfCombinedPitBase):
    matrix_name = "wind_cn_eq_stock_finexpress_oa_pit_net_profit"
    matrix_source = "wind 快报NP + 正式NP(OA merged) 二源合并 (WHF get_express_data + get_data OA 口径)"
    known_limitations = (
        "Wind formal 可能含后验修正合并, 严格 PIT 应优先 RQ 全版本财报",
    )
    same_source_other = (
        {
            "path": "matrix/wind_cn_eq_stock_finexpress_pit_net_profit",
            "diff_desc": "仅 Original (408001000) 正式财报口径版本",
        },
    )
    _sources = (
        ("wind_cn_eq_stock_profitexpress_pit_net_profit", 0),
        ("wind_cn_eq_stock_fininfo_is_oa_pit_net_profit", 2),
    )


class FinExpressOaPitOperRevMatrix(_WhfCombinedPitBase):
    matrix_name = "wind_cn_eq_stock_finexpress_oa_pit_oper_rev"
    matrix_source = "wind 快报OR + 正式OR(OA merged) 二源合并 (WHF get_express_data + get_data OA 口径)"
    known_limitations = (
        "Wind formal 可能含后验修正合并, 严格 PIT 应优先 RQ 全版本财报",
    )
    same_source_other = (
        {
            "path": "matrix/wind_cn_eq_stock_finexpress_pit_oper_rev",
            "diff_desc": "仅 Original (408001000) 正式财报口径版本",
        },
    )
    _sources = (
        ("wind_cn_eq_stock_profitexpress_pit_oper_rev", 0),
        ("wind_cn_eq_stock_fininfo_is_oa_pit_oper_rev", 2),
    )


class FinNoticeExpressOaPitNetProfitMatrix(_WhfCombinedPitBase):
    matrix_name = "wind_cn_eq_stock_finnoticeexpress_oa_pit_net_profit"
    matrix_source = "wind 预告NP(WHF口径) + 快报NP + 正式NP(OA merged) 三源合并 (WHF get_notice_data + get_data OA 口径)"
    known_limitations = (
        "notice 上游用 WHF 旧口径版 whf_cn_eq_stock_profitnotice_pit_netprofitmin (双版本共存治理裁决 2026-07-02: NVL 回填 + -90d 过滤, 与 2026-06-09 历史组合产物口径一致); 忠实 raw 版预告见 wind_cn_eq_stock_profitnotice_pit_netprofitmin",
        "Wind formal 可能含后验修正合并, 严格 PIT 应优先 RQ 全版本财报",
    )
    same_type_diff_source = (
        {
            "path": "matrix/ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company",
            "diff_desc": "RQ 正式财报 PIT 全版本 (与 RQ forecast 组合可替代)",
        },
    )
    _sources = (
        ("whf_cn_eq_stock_profitnotice_pit_netprofitmin", -1),
        ("wind_cn_eq_stock_profitexpress_pit_net_profit", 0),
        ("wind_cn_eq_stock_fininfo_is_oa_pit_net_profit", 2),
    )


class FinNoticeExpressPitNetProfitMatrix(_WhfCombinedPitBase):
    """非 OA 版三源合并 — 2026-07-02 按当前上游重定义 (治理裁决)。

    原产物 (2026-06-09) 无现行构建源码, 重建残差不可归因; 本类为重定义: 与 OA 版
    同构逻辑, formal 上游用 Original (408001000) 口径。产物与历史版本不逐字节可比。
    """

    matrix_name = "wind_cn_eq_stock_finnoticeexpress_pit_net_profit"
    matrix_source = "wind 预告NP(WHF口径) + 快报NP + 正式NP(408001000) 三源合并 (WHF get_notice_data Original 口径)"
    known_limitations = (
        "2026-07-02 按当前上游重定义 (原 2026-06-09 产物无现行源码, 残差不可归因); 与历史产物不逐字节可比",
        "formal 上游 fininfo_is_pit_net_profit 契约状态 blocked_non_pit_snapshot (Wind 追溯修正快照, 非严格 PIT), 仅旧公式对照用",
        "notice 上游用 WHF 旧口径版 whf_cn_eq_stock_profitnotice_pit_netprofitmin (与 OA 版同链一致)",
        "仅 Original (408001000) 口径; OA 合并口径见 wind_cn_eq_stock_finnoticeexpress_oa_pit_net_profit",
    )
    same_source_other = (
        {
            "path": "matrix/wind_cn_eq_stock_finnoticeexpress_oa_pit_net_profit",
            "diff_desc": "OA (Original+Adjusted merged) 正式财报口径版本 (推荐)",
        },
    )
    _sources = (
        ("whf_cn_eq_stock_profitnotice_pit_netprofitmin", -1),
        ("wind_cn_eq_stock_profitexpress_pit_net_profit", 0),
        ("wind_cn_eq_stock_fininfo_is_pit_net_profit", 2),
    )

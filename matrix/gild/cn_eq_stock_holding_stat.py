"""gild 股东持股统计 QFII 9 指标 matrix (custom builder 真迁移, 单类多产出)。

class-base 迁移自 ``data/pipeline/sources/gild/cn_eq_stock_holding_stat/
build_holding_stat_matrices.py`` (executor 契约 ``gild_holding_stat_qfii`` 的
``_run_multi_output_custom`` 分支调用点): 逻辑真搬进 ``build()``, 不 import 原脚本。

原脚本结构 = 一次 ``_load_raw()`` 全量装载 → 循环 QFII 9 字段各落一个 OTV matrix,
故迁为**单类多产出** (``build()`` 返回 dict[matrix_name → frame] + ``outputs``
声明, 主类 matrix_name 取其中一个真实产物名)。每字段 pivot 复用
``OTVHandler().fit`` + ``normalize_columns`` (与 ``raw_to_matrix.convert`` 同一批
quant_core 构建工具, 非复制实现) — 与旧脚本产物逐字节 parity。

产物 (matrix_class=raw_direct, 对齐原产物 .md §1; OTV, ann=ann_date, biz=enddate):
gild_cn_eq_stock_holding_stat_{qfiiholdings, qfiiholdprop, qfiiholdingsa,
qfiiholdpropa, qfiiholdingst, qfiiholdpropt, qfiiholdtnumber, qfiiholdanum,
qfiiholdingsnum}
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_BASE_COLS = ("secu_code", "ann_date", "enddate", "source_jsid", "jsid")

def _qfii_output(matrix_name: str, field: str) -> MatrixOutput:
    """单产出声明 — field 存 fields_spec 供 build 循环取用 (outputs 即名单唯一事实源)。"""
    return MatrixOutput(
        matrix_name=matrix_name,
        fields_spec={"field": field},
        md_overrides={
            "matrix_source": f"gild.cn_eq_stock_holding_stat — {field}",
            "raw_fields": [*_BASE_COLS, field],
            "extract_snippet": (
                "read all yearly partitions; sort by secu_code,enddate,ann_date,"
                f"source_jsid,jsid; pivot field={field}"
            ),
        },
    )


class HoldingStatQfiiMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_holding_stat_qfiiholdings"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/cn_eq_stock_holding_stat"
    matrix_source = "gild.cn_eq_stock_holding_stat — QFII 供应商统计 9 字段"
    transform_desc = (
        "OTV: pivot MultiIndex(ann_date,enddate) x secu_code -> supplier QFII statistic field"
    )
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "quarterly/PIT"
    known_limitations = (
        "raw 来源为 LC_StockHoldingSt 主表-only，科创板 688/689 覆盖不完整",
        "字段为聚源供应商统计口径，不是逐持有人明细二次聚合",
        "不在 matrix 层乘价格；消费端决定使用数量、比例或金额口径",
    )
    # ★ outputs 内联字面量调用 (AST 分派/投影按产出名命中的前提, 禁改回生成式)
    outputs = (
        _qfii_output("gild_cn_eq_stock_holding_stat_qfiiholdings", "qfiiholdings"),
        _qfii_output("gild_cn_eq_stock_holding_stat_qfiiholdprop", "qfiiholdprop"),
        _qfii_output("gild_cn_eq_stock_holding_stat_qfiiholdingsa", "qfiiholdingsa"),
        _qfii_output("gild_cn_eq_stock_holding_stat_qfiiholdpropa", "qfiiholdpropa"),
        _qfii_output("gild_cn_eq_stock_holding_stat_qfiiholdingst", "qfiiholdingst"),
        _qfii_output("gild_cn_eq_stock_holding_stat_qfiiholdpropt", "qfiiholdpropt"),
        _qfii_output("gild_cn_eq_stock_holding_stat_qfiiholdtnumber", "qfiiholdtnumber"),
        _qfii_output("gild_cn_eq_stock_holding_stat_qfiiholdanum", "qfiiholdanum"),
        _qfii_output("gild_cn_eq_stock_holding_stat_qfiiholdingsnum", "qfiiholdingsnum"),
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_holding_stat",
            ref_type="raw",
            fields=_BASE_COLS + tuple(out.fields_spec["field"] for out in outputs),
        ),
    )

    def build(self, ctx):
        dep = self.dependencies[0]
        raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
        raw["secu_code"] = raw["secu_code"].astype(str).str.zfill(6)
        raw["ann_date"] = pd.to_datetime(raw["ann_date"], errors="coerce").dt.normalize()
        raw["enddate"] = pd.to_datetime(raw["enddate"], errors="coerce").dt.normalize()
        for field in (out.fields_spec["field"] for out in self.outputs):
            raw[field] = pd.to_numeric(raw[field], errors="coerce")
        raw["source_jsid"] = pd.to_numeric(raw["source_jsid"], errors="coerce")
        raw["jsid"] = pd.to_numeric(raw["jsid"], errors="coerce")
        raw = raw.dropna(subset=["secu_code", "ann_date", "enddate"])
        raw = raw.sort_values(["secu_code", "enddate", "ann_date", "source_jsid", "jsid"])

        symbols = sorted(raw["secu_code"].drop_duplicates().astype(str))
        handler = OTVHandler()
        frames: dict[str, pd.DataFrame] = {}
        for name, field in ((out.matrix_name, out.fields_spec["field"]) for out in self.outputs):
            wide = handler.fit(
                raw,
                {
                    "date_col": "ann_date",
                    "ann_date_col": "ann_date",
                    "biz_date_col": "enddate",
                    "symbol_col": "secu_code",
                    "field": field,
                    "symbols": symbols,
                },
            )
            frames[name] = normalize_columns(wide, "stock")
        return frames


# ── 声明式契约直译追加 (2026-07-03 全量 class 化, 契约: gild_holding_stat_legacy_reportdate_fields) ──


class GildCnEqStockHoldingStatLegacyReportdateQfiiholdingsMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_holding_stat_legacy_reportdate_qfiiholdings"
    matrix_class = "source_normalized"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_holding_stat"
    raw_cache_dir = "gild/cn_eq_stock_holding_stat"
    matrix_source = "gild.cn_eq_stock_holding_stat legacy report-date visibility - qfiiholdings"
    transform_desc = "OTV legacy visibility pivot: ann=enddate, biz=enddate, value=qfiiholdings"
    derivation = "legacy audit visibility: use supplier enddate as both ann_date and biz_date only for old sample reproduction; strict PIT matrix keeps supplier visible ann_date separately."
    scope = "A 股全市场持股统计 legacy visibility"
    adjusted = "not applicable"
    frequency = "quarterly/legacy"
    known_limitations = ("仅用于旧版抽样复现审计；严格 PIT 使用 gild_cn_eq_stock_holding_stat_qfiiholdings 等专用 builder 产物。",)
    fields_spec = {
        "date_col": "enddate",
        "ann_date_col": "enddate",
        "biz_date_col": "enddate",
        "symbol_col": "trade_code",
        "field": "qfiiholdings",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "exchange", "enddate", "qfiiholdings"],
        "derive_field": {
            "name": "symbol_from_code_exchange",
            "code": "secu_code",
            "exchange": "exchange",
            "field": "trade_code",
        },
        "dropna_subset": ["trade_code", "enddate", "qfiiholdings"],
        "drop_duplicates_subset": ["trade_code", "enddate"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_holding_stat",
            ref_type="raw",
            fields=("secu_code", "exchange", "enddate", "qfiiholdings"),
        ),
    )

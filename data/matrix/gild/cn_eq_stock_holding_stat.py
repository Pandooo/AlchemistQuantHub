"""gild 股东持股统计 QFII 9 指标 matrix (单类多产出)。

2026-09-15 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_holding_stat``
改为聚源原表镜像 ``gild/LC_StockHoldingSt`` + ``gild/SecuMain``。

上一代宽表是在导出侧 JOIN 好的, 直接带着 ``secu_code`` / ``ann_date`` 两个
派生列。原表镜像只有原始列, 所以这两步挪进 ``build()``:
  · ``secu_code``  ← ``InnerCode`` 经 SecuMain 映射 (见 matrix.gild.cn_identity)
  · ``ann_date``   ← ``COALESCE(InsertTime, StatDate, UpdateTime, EndDate)``
    (与上一代导出 SQL 的构造口径一致, 见 legacy README「可见日」)

产物名、列轴、数值口径全部不变 —— 迁移只换取数路径, 不改语义。

产物 (OTV, ann=ann_date, biz=enddate):
gild_cn_eq_stock_holding_stat_{qfiiholdings, qfiiholdprop, qfiiholdingsa,
qfiiholdpropa, qfiiholdingst, qfiiholdpropt, qfiiholdtnumber, qfiiholdanum,
qfiiholdingsnum} 及其 legacy_reportdate_ 变体。
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import a_share_code_map
from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_RAW = ".data/raw/gild/LC_StockHoldingSt"
_SECU = ".data/raw/gild/SecuMain"

#: 聚源字典原名 → 上一代 matrix 的字段名 (全小写)。产物名沿用小写, 不改。
_QFII: tuple[tuple[str, str], ...] = (
    ("qfiiholdings", "qfiiholdings"),
    ("qfiiholdprop", "qfiiholdprop"),
    ("qfiiholdingsa", "qfiiholdingsa"),
    ("qfiiholdpropa", "qfiiholdpropa"),
    ("qfiiholdingst", "qfiiholdingst"),
    ("qfiiholdpropt", "qfiiholdpropt"),
    ("qfiiholdtnumber", "qfiiholdtnumber"),
    ("qfiiholdanum", "qfiiholdanum"),
    ("qfiiholdingsnum", "qfiiholdingsnum"),
)
#: 可见日的构造顺序 —— 与上一代导出 SQL 的 COALESCE 顺序严格一致
_ANN_SOURCES = ("inserttime", "statdate", "updatetime", "enddate")
#: 去重: EndDate 既是业务日也是可见日的最后兜底, 两处都列会让 select_columns
#: 出现重复列名, pandas 取到的就不是 Series 而是 DataFrame
_RAW_COLS = tuple(dict.fromkeys(("innercode", "enddate", "jsid", *_ANN_SOURCES)))
_SECU_COLS = ("innercode", "secucode", "secumarket", "secucategory")


def _qfii_output(matrix_name: str, field: str) -> MatrixOutput:
    """单产出声明 — field 存 fields_spec 供 build 循环取用 (outputs 即名单唯一事实源)。"""
    return MatrixOutput(
        matrix_name=matrix_name,
        fields_spec={"field": field},
        md_overrides={
            "matrix_source": f"gild.LC_StockHoldingSt — {field}",
            "raw_fields": [*_RAW_COLS, dict(zip([v for _, v in _QFII],
                                                [k for k, _ in _QFII]))[field]],
            "extract_snippet": (
                "read LC_StockHoldingSt all yearly partitions; join SecuMain for secu_code; "
                "ann_date=COALESCE(InsertTime,StatDate,UpdateTime,EndDate); "
                f"sort by secu_code,EndDate,ann_date,jsid; pivot field={field}"
            ),
        },
    )


def _load(ctx, deps) -> tuple[pd.DataFrame, pd.Series]:
    """装载原表 + SecuMain 映射。两个依赖各走 ctx.load_raw, 不绕过 API。"""
    raw = ctx.load_raw(deps[0], loader={"select_columns": list(deps[0].fields)})
    secu = ctx.load_raw(deps[1], loader={"select_columns": list(deps[1].fields)})
    return raw, a_share_code_map(secu)


def _prepare(raw: pd.DataFrame, codes: pd.Series) -> pd.DataFrame:
    """贴代码轴 + 构造可见日 + 类型规整。非 A 股的行在这里被筛掉。"""
    out = raw.copy()
    out["secu_code"] = out["innercode"].map(codes)
    out = out[out["secu_code"].notna()]
    ann = pd.Series(pd.NaT, index=out.index, dtype="datetime64[ns]")
    for col in _ANN_SOURCES:                       # COALESCE: 先到先得, 不覆盖已有值
        ann = ann.fillna(pd.to_datetime(out[col], errors="coerce"))
    out["ann_date"] = ann.dt.normalize()
    out["enddate"] = pd.to_datetime(out["enddate"], errors="coerce").dt.normalize()
    out["jsid"] = pd.to_numeric(out["jsid"], errors="coerce")
    return out.dropna(subset=["secu_code", "ann_date", "enddate"])


class HoldingStatQfiiMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_holding_stat_qfiiholdings"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/LC_StockHoldingSt"
    matrix_source = "gild.LC_StockHoldingSt — QFII 供应商统计 9 字段"
    transform_desc = (
        "OTV: pivot MultiIndex(ann_date,enddate) x secu_code -> supplier QFII statistic field"
    )
    scope = "A 股全市场 (SecuMain SecuCategory=1, SecuMarket 83/90; 不含北交所)"
    adjusted = "不复权"
    frequency = "quarterly/PIT"
    known_limitations = (
        "raw 来源为 LC_StockHoldingSt 主表-only，科创板 688/689 覆盖不完整 "
        "(授权库查 LC_STIBStockHoldingSt 返回 ORA-00942)",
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
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=_RAW_COLS + tuple(k for k, _ in _QFII)),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )

    def build(self, ctx):
        raw, codes = _load(ctx, self.dependencies)
        frame = _prepare(raw, codes)
        for src, dst in _QFII:
            frame[dst] = pd.to_numeric(frame[src], errors="coerce")
        frame = frame.sort_values(["secu_code", "enddate", "ann_date", "jsid"])

        symbols = sorted(frame["secu_code"].drop_duplicates().astype(str))
        handler = OTVHandler()
        frames: dict[str, pd.DataFrame] = {}
        for name, field in ((o.matrix_name, o.fields_spec["field"]) for o in self.outputs):
            # ★ 同一 (ann_date, enddate, secu_code) 下 raw 常有多行 (聚源多次重发同一
            #   报告期), 其中一部分该字段为空。pivot 取重复组里的最后一行 —— 若那行恰好
            #   是空值就会把真值盖掉 (实测 000987 的 2007-12-31 / 2008-06-30 等 9 个单元格
            #   正是这么丢的)。这里按"该字段是否非空"再稳定排一次, 让有值的行排到最后。
            #   不能改成 dropna(subset=[field]): 那会把整个 (ann,biz) 行从索引里抹掉,
            #   而旧产物是保留这些全空行的 (行轴会从 6,523 掉到 1,904)。
            sub = frame.assign(_has=frame[field].notna()).sort_values(
                "_has", kind="stable").drop(columns="_has")
            wide = handler.fit(sub, {
                "date_col": "ann_date",
                "ann_date_col": "ann_date",
                "biz_date_col": "enddate",
                "symbol_col": "secu_code",
                "field": field,
                "symbols": symbols,
            })
            frames[name] = normalize_columns(wide, "stock")
        return frames


class HoldingStatLegacyReportdateMatrix(BaseMatrix):
    """旧版按报告期可见性的复现产物 (ann=biz=enddate), 仅供抽样审计。"""

    matrix_name = "gild_cn_eq_stock_holding_stat_legacy_reportdate_qfiiholdings"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/LC_StockHoldingSt"
    matrix_source = "gild.LC_StockHoldingSt legacy report-date visibility - qfiiholdings"
    transform_desc = "OTV legacy visibility pivot: ann=enddate, biz=enddate, value=qfiiholdings"
    derivation = (
        "legacy audit visibility: use supplier enddate as both ann_date and biz_date only "
        "for old sample reproduction; strict PIT matrix keeps supplier visible ann_date separately."
    )
    scope = "A 股全市场持股统计 legacy visibility"
    adjusted = "not applicable"
    frequency = "quarterly/legacy"
    known_limitations = (
        "仅用于旧版抽样复现审计；严格 PIT 使用 gild_cn_eq_stock_holding_stat_qfiiholdings 等专用 builder 产物。",
    )
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw",
                         fields=("innercode", "enddate", "qfiiholdings")),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )

    def build(self, ctx):
        raw = ctx.load_raw(self.dependencies[0],
                           loader={"select_columns": list(self.dependencies[0].fields)})
        secu = ctx.load_raw(self.dependencies[1],
                            loader={"select_columns": list(self.dependencies[1].fields)})
        codes = a_share_code_map(secu)
        frame = raw.copy()
        frame["secu_code"] = frame["innercode"].map(codes)
        frame = frame[frame["secu_code"].notna()]
        frame["enddate"] = pd.to_datetime(frame["enddate"], errors="coerce").dt.normalize()
        frame["qfiiholdings"] = pd.to_numeric(frame["qfiiholdings"], errors="coerce")
        frame = frame.dropna(subset=["secu_code", "enddate", "qfiiholdings"])
        frame = frame.drop_duplicates(subset=["secu_code", "enddate"], keep="last")
        wide = OTVHandler().fit(frame, {
            "date_col": "enddate",
            "ann_date_col": "enddate",
            "biz_date_col": "enddate",
            "symbol_col": "secu_code",
            "field": "qfiiholdings",
            "symbols": sorted(frame["secu_code"].drop_duplicates().astype(str)),
        })
        return normalize_columns(wide, "stock")

# ════════ 机构 / 公募持股比例 (2026-11-23 新增, 消费方: style_index_monitor 的「机构定价缺位」特征) ════════
#: 只落机构合计口径。公募口径 FundsHoldProp 在原表里 2013 年以来各报告期全为空 (2026-11-23 实测), 不落 matrix。
_INST: tuple[str, ...] = ("institutionsholdprop",)


def _inst_output(matrix_name: str, field: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name=matrix_name,
        fields_spec={"field": field},
        md_overrides={
            "matrix_source": f"gild.LC_StockHoldingSt — {field}",
            "raw_fields": [*_RAW_COLS, field],
            "extract_snippet": (
                "read LC_StockHoldingSt all yearly partitions; join SecuMain for secu_code; "
                "ann_date=COALESCE(InsertTime,StatDate,UpdateTime,EndDate); "
                f"sort by secu_code,EndDate,ann_date,jsid; pivot field={field}"
            ),
        },
    )


class HoldingStatInstitutionMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_holding_stat_institutionsholdprop"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/LC_StockHoldingSt"
    matrix_source = "gild.LC_StockHoldingSt — 机构持有无限售流通 A 股的比例"
    transform_desc = (
        "OTV: pivot MultiIndex(ann_date,enddate) x secu_code -> supplier institution holding proportion field"
    )
    scope = "A 股全市场 (SecuMain SecuCategory=1, SecuMarket 83/90; 不含北交所)"
    adjusted = "不复权"
    frequency = "quarterly/PIT"
    known_limitations = (
        "raw 来源为 LC_StockHoldingSt 主表-only, 科创板 688/689 覆盖不完整",
        "字段为聚源供应商统计口径: InstitutionsHoldProp = 机构持有无限售流通 A 股数量合计占无限售流通 A 股的比例 (%), "
        "来自定期报告披露的股东持股统计, 一季报与三季报只有前十大口径, 偏低",
        "可见日: COALESCE(InsertTime, StatDate, UpdateTime, EndDate) 落在 [报告期, 法定披露截止日] 内则沿用, 否则取法定截止日 "
        "(一季报与年报 4-30, 半年报 8-31, 三季报 10-31); 原可见日对早年记录是入库时间 (90 分位滞后 1244 天), 不能直接当公告日",
        "该报告期无机构持有时原表为空值而非 0; 两个字段都为空的行不入表",
    )
    # ★ outputs 内联字面量调用 (AST 分派/投影按产出名命中的前提, 禁改回生成式)
    outputs = (
        _inst_output("gild_cn_eq_stock_holding_stat_institutionsholdprop", "institutionsholdprop"),
    )
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw", fields=_RAW_COLS + _INST),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_COLS),
    )

    def build(self, ctx):
        raw, codes = _load(ctx, self.dependencies)
        frame = _prepare(raw, codes)
        for f in _INST:
            frame[f] = pd.to_numeric(frame[f], errors="coerce")
        frame = frame[frame[list(_INST)].notna().any(axis=1)].copy()
        # ★ 可见日修正 (只对本类): COALESCE(InsertTime, …) 对早年记录取到的是入库时间 —— 实测有机构数据的行里
        #   「可见日 − 报告期」的 90 分位是 1244 天 (批量回补), 按它做时点切片历史会大片不可见;
        #   另有个别行可见日早于报告期。定期报告有法定披露截止日 (一季报与年报 4-30, 半年报 8-31, 三季报 10-31),
        #   截止日当天全市场已披露完毕。规则: 原可见日落在 [报告期, 截止日] 内则沿用, 否则取截止日。
        end = frame["enddate"]
        y, m = end.dt.year, end.dt.month
        deadline = pd.to_datetime(pd.DataFrame({
            "year": y + (m == 12).astype(int),
            "month": m.map({3: 4, 6: 8, 9: 10, 12: 4}).fillna(1).astype(int), "day": 1})) + pd.offsets.MonthEnd(0)
        deadline = deadline.where(m.isin([3, 6, 9, 12]), end + pd.Timedelta(days=60))
        ok = (frame["ann_date"] >= end) & (frame["ann_date"] <= deadline)
        frame["ann_date"] = frame["ann_date"].where(ok, deadline).dt.normalize()
        frame = frame.sort_values(["secu_code", "enddate", "ann_date", "jsid"])
        symbols = sorted(frame["secu_code"].drop_duplicates().astype(str))
        handler = OTVHandler()
        frames: dict[str, pd.DataFrame] = {}
        for name, field in ((o.matrix_name, o.fields_spec["field"]) for o in self.outputs):
            sub = frame.assign(_has=frame[field].notna()).sort_values("_has", kind="stable").drop(columns="_has")
            wide = handler.fit(sub, {"date_col": "ann_date", "ann_date_col": "ann_date", "biz_date_col": "enddate",
                                     "symbol_col": "secu_code", "field": field, "symbols": symbols})
            frames[name] = normalize_columns(wide, "stock")
        return frames

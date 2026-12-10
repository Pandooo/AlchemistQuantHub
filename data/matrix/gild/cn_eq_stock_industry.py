r"""gild 行业分类 event-state snapshot matrix (单文件多类, 共享 raw 装载)。

2026-09-15 迁移: raw 从上一代业务宽表 ``gild_legacy/cn_eq_stock_industry``
(classification.parquet / change.parquet 两文件) 改为聚源原表镜像:

    分类  ``LC_ExgIndustry`` (主板/创业板) ∪ ``LC_STIBExgIndustry`` (科创板 622 家)
    变更  ``LC_ExgIndChange`` (申万 2021, standard=41)
    代码轴 ``SecuMain`` (companycode → secucode)

★★ 顺带改掉一处**上一代的错误逻辑** (用户 2026-09-15 授权: 逻辑不对就用新的):

  上一代靠一条正则白名单 (`^(00[0-3]|30[0-2]|60[0135]|68[89]|430|8[378]\d|920)\d{3}$`)
  从"全资产行业分类"里挑 A 股 —— 它只看代码的**数字形态**, 挡不住形态相同但
  根本不是 A 股的码。实测旧产物 7,820 列里有 **1,689 列是污染**, 例如 `003050`:
  SecuMain 里它对应「Ｇ联通」股改临时码 (market=640)、一只债券基金、以及
  长江铝指数 —— 三个都不是深市主板 A 股。

  现在走 SecuMain: companycode → 仅 (SecuCategory ∈ {1 A股, 41 CDR}) ×
  (SecuMarket ∈ {83 沪, 90 深, 18 北}) × 6 位纯数字代码。污染**结构性消失**,
  不用再维护会随交易所新增代码段而失效的白名单。

  ★ 因此新产物的列轴比旧的**窄**且更干净 (少掉那 1,689 列), 不是丢数据。

产物 (事件态 OTV 宽表, ann==biz=事件日):
- gild_cn_eq_stock_industry_zx1_firstindustrycode ← 中信 standard=37
- gild_cn_eq_stock_industry_sw1_firstindustrycode ← 申万 9/24/38 + 变更表 41
- gild_cn_eq_stock_universe_1d_sw_tmt_member      ← 申万一级 TMT 四行业 0/1 日频
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import DEFAULT_CATEGORIES
from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.event_state import (
    build_event_state_snapshots,
    event_state_snapshots_to_otv,
)
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_CLS_MAIN = ".data/raw/gild/LC_ExgIndustry"
_CLS_STIB = ".data/raw/gild/LC_STIBExgIndustry"
_CHANGE = ".data/raw/gild/LC_ExgIndChange"
_SECU = ".data/raw/gild/SecuMain"

#: 分类/变更表共用的取数列 (三张表列名一致)
_CLS_FIELDS = ("companycode", "infopubldate", "canceldate", "standard", "firstindustrycode")
_CLS_FIELDS_L2 = ("companycode", "infopubldate", "canceldate", "standard", "secondindustrycode")
_SECU_FIELDS = ("innercode", "secucode", "secumarket", "secucategory", "companycode")

#: 行业分类覆盖全 A 股, 含北交所 —— 与行情类 matrix 的沪深口径不同, 是有意的:
#: 北交所股票有行业归属这件事本身成立, 而它们的行情在 gild 里另有出处。
#: 消费端若要与行情对齐, 按行情 matrix 的列轴取交集即可。
_INDUSTRY_MARKETS = (83, 90, 18)


def _company_to_code(secu: pd.DataFrame) -> pd.Series:
    """companycode → 6 位 A 股代码。

    一个 companycode 对应多只 A 股的只有 4 例 (601268/601399 这类换码), 这里保留
    全部对应关系 —— 每个代码在事件快照里各占一列, 不会互相覆盖。
    """
    sel = secu[
        secu["secucategory"].isin(DEFAULT_CATEGORIES)
        & secu["secumarket"].isin(_INDUSTRY_MARKETS)
    ].copy()
    sel = sel[sel["secucode"].astype(str).str.match(r"^\d{6}$")]
    return sel.set_index("companycode")["secucode"].astype(str)


def _normalize_classification(raw: pd.DataFrame, standards: tuple[str, ...],
                              code_map: pd.Series, what: str,
                              value_col: str = "firstindustrycode") -> pd.DataFrame:
    """区间行归一 + 贴 A 股代码轴 (非 A 股的行在这里被筛掉)。"""
    need_fields = ("companycode", "infopubldate", "canceldate", "standard", value_col)
    missing = set(need_fields) - set(raw.columns)
    if missing:
        raise ValueError(f"{what} 缺列: {sorted(missing)}; 实际 {list(raw.columns)[:10]}")
    df = raw.loc[raw["standard"].astype(str).isin(standards), list(need_fields)].copy()
    df["standard"] = df["standard"].astype(str)
    df = df.merge(code_map.rename("secucode"), left_on="companycode",
                  right_index=True, how="inner")
    df["infopubldate"] = pd.to_datetime(df["infopubldate"]).dt.normalize()
    df["canceldate"] = pd.to_datetime(df["canceldate"], errors="coerce").dt.normalize()
    df[value_col] = pd.to_numeric(df[value_col], errors="coerce")
    return df.dropna(subset=["infopubldate", "secucode", value_col])


def _load_raw(ctx, deps, classification_standards, change_standards,
              value_col: str = "firstindustrycode") -> pd.DataFrame:
    """装载分类 (主板 ∪ 科创板) + 变更, 贴代码轴, 拼成一张长表。"""
    main_dep, stib_dep, chg_dep, secu_dep = deps
    secu = ctx.load_raw(secu_dep, loader={"select_columns": list(secu_dep.fields)})
    codes = _company_to_code(secu)
    frames = []
    for dep, what in ((main_dep, "LC_ExgIndustry"), (stib_dep, "LC_STIBExgIndustry")):
        raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
        frames.append(_normalize_classification(raw, classification_standards, codes, what, value_col))
    if change_standards:
        raw = ctx.load_raw(chg_dep, loader={"select_columns": list(chg_dep.fields)})
        frames.append(_normalize_classification(raw, change_standards, codes, "LC_ExgIndChange", value_col))
    return pd.concat(frames, ignore_index=True).sort_values(
        ["infopubldate", "secucode", "standard"])


class _IndustryStateBase(BaseMatrix):
    """共享声明基类 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    source = "gild"
    author = "panyue"
    form = "OTV"

    transform_desc = (
        "event_state_snapshot: raw intervals -> event-date complete symbol industry state"
    )
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "event_state_snapshot"
    raw_cache_dir = "gild/LC_ExgIndustry"
    dependencies = (
        MatrixDependency(ref=_CLS_MAIN, ref_type="raw", fields=_CLS_FIELDS),
        MatrixDependency(ref=_CLS_STIB, ref_type="raw", fields=_CLS_FIELDS),
        MatrixDependency(ref=_CHANGE, ref_type="raw", fields=_CLS_FIELDS),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_FIELDS),
    )

    # 子类覆盖: matrix_name / matrix_source / known_limitations + 三个 scheme 参数
    _value_col: str = "firstindustrycode"
    _classification_standards: tuple[str, ...] = ()
    _change_standards: tuple[str, ...] = ()
    _priority: dict[str, int] = {}  # noqa: RUF012 — 类级只读配置, build 内 dict() 复制

    def build(self, ctx):
        vcol = self._value_col
        raw_df = _load_raw(ctx, self.dependencies,
                           self._classification_standards, self._change_standards,
                           value_col=vcol)
        snapshots = build_event_state_snapshots(
            raw_df,
            symbol_col="secucode",
            start_col="infopubldate",
            end_col="canceldate",
            value_col=vcol,
            priority_col="standard",
            priority_map=dict(self._priority),
            dtype="float32",
        )
        long_df = event_state_snapshots_to_otv(
            snapshots,
            date_col="infopubldate",
            symbol_col="secucode",
            value_col=vcol,
        )
        wide = OTVHandler().fit(
            long_df,
            {
                "date_col": "infopubldate",
                "ann_date_col": "infopubldate",
                "biz_date_col": "infopubldate",
                "symbol_col": "secucode",
                "field": vcol,
                "symbols": list(snapshots.columns),
            },
        )
        return normalize_columns(wide, "stock")


class IndustryZx1FirstIndustryCodeMatrix(_IndustryStateBase):
    matrix_name = "gild_cn_eq_stock_industry_zx1_firstindustrycode"
    matrix_source = "gild LC_ExgIndustry classification ZX1 standard=37"
    known_limitations = (
        "沿用既有 zx1 matrix 的中信 standard=37 一级行业口径",
        "列轴由 SecuMain 决定: companycode → (SecuCategory ∈ {1 A股, 41 CDR}) × "
        "(SecuMarket ∈ {83 沪, 90 深, 18 北}) × 6 位纯数字代码。"
        "★ 2026-09-15 前的旧产物用的是正则白名单 (只看代码数字形态), 7,820 列里有 1,689 列"
        "是污染 —— 如 003050 实为「Ｇ联通」股改临时码/债券基金/长江铝指数, 都不是深市 A 股。"
        "新产物列轴更窄且干净, 不是丢数据。",
        "index 为行业事件发生日期, 不是日频交易日",
        "NaN 表示该事件日无 active 行业状态, 消费端不得列级 ffill 覆盖",
    )
    _classification_standards = ("37",)
    _priority = {"37": 1}  # noqa: RUF012


class IndustrySw1FirstIndustryCodeMatrix(_IndustryStateBase):
    matrix_name = "gild_cn_eq_stock_industry_sw1_firstindustrycode"
    matrix_source = "gild LC_ExgIndustry + LC_ExgIndChange PIT stitched SW1/SW2021"
    known_limitations = (
        "PIT 拼接申万行业: standard=41 新版发布前沿用 9/24/38, 发布后由 41 接管",
        "列轴由 SecuMain 决定: companycode → (SecuCategory ∈ {1 A股, 41 CDR}) × "
        "(SecuMarket ∈ {83 沪, 90 深, 18 北}) × 6 位纯数字代码。"
        "★ 2026-09-15 前的旧产物用的是正则白名单 (只看代码数字形态), 7,820 列里有 1,689 列"
        "是污染 —— 如 003050 实为「Ｇ联通」股改临时码/债券基金/长江铝指数, 都不是深市 A 股。"
        "新产物列轴更窄且干净, 不是丢数据。",
        "index 为行业事件发生日期, 不是日频交易日",
        "NaN 表示该事件日无 active 行业状态, 消费端不得列级 ffill 覆盖",
    )
    _classification_standards = ("9", "24", "38")
    _change_standards = ("41",)
    _priority = {"9": 1, "24": 2, "38": 3, "41": 4}  # noqa: RUF012


class IndustrySw2SecondIndustryCodeMatrix(_IndustryStateBase):
    matrix_name = "gild_cn_eq_stock_industry_sw2_secondindustrycode"
    matrix_source = "gild LC_ExgIndustry + LC_STIBExgIndustry + LC_ExgIndChange PIT stitched SW2/SW2021"
    dependencies = (
        MatrixDependency(ref=_CLS_MAIN, ref_type="raw", fields=_CLS_FIELDS_L2),
        MatrixDependency(ref=_CLS_STIB, ref_type="raw", fields=_CLS_FIELDS_L2),
        MatrixDependency(ref=_CHANGE, ref_type="raw", fields=_CLS_FIELDS_L2),
        MatrixDependency(ref=_SECU, ref_type="raw", fields=_SECU_FIELDS),
    )
    known_limitations = (
        "PIT 拼接申万二级行业: standard=41 (申万 2021 变更表, 133 个二级行业) 新版发布前沿用 "
        "standard=9/24/38 (申万历史版 87/104/196 个二级行业), 发布后由 41 接管, 口径与 sw1 matrix 同一张 priority 表。",
        "列轴由 SecuMain 决定: companycode → (SecuCategory ∈ {1 A股, 41 CDR}) × "
        "(SecuMarket ∈ {83 沪, 90 深, 18 北}) × 6 位纯数字代码。",
        "聚源 raw 导出止于 2026-09-02; 消费端在 2026-09-02 之后按最近已知事件日快照沿用 (row-level as-of 展开)。",
        "index 为行业事件发生日期, 不是日频交易日; NaN 表示该事件日无 active 行业状态, 消费端不得列级 ffill 覆盖。",
    )
    _value_col = "secondindustrycode"
    _classification_standards = ("9", "24", "38")
    _change_standards = ("41",)
    _priority = {"9": 1, "24": 2, "38": 3, "41": 4}  # noqa: RUF012


# ─────────────────────────────────────────────────────────────────────────────
# 板块 universe (行业口径聚合, 不是指数成分)
# ─────────────────────────────────────────────────────────────────────────────

_CAL_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"

# 申万一级 TMT 四行业。已逐 standard 实测: 9/24/38/41 四个版本下这四个代码的
# firstindustryname 完全一致 (电子/计算机/传媒/通信), 故 PIT 拼接不会串义。
_SW_TMT_CODES = (270000, 710000, 720000, 730000)


class SwTmtMemberMatrix(_IndustryStateBase):
    """申万一级「电子+计算机+传媒+通信」= TMT 板块日频成分 (0/1)。

    与 ``gild_cn_eq_stock_universe_1d_*_member`` 那批的差别: 那些的上游是指数公司
    发布的成分名单 (gild.cn_eq_index_members), 本 matrix 的上游是申万行业分类 ——
    TMT 不是任何一家指数公司的指数, 是行业口径的板块聚合, 业界通行定义即这四个
    申万一级行业。放在本文件而非 universe_membership.py, 是因为它与 sw1 行业
    matrix 共用同一条 PIT 拼接管线 (``build_event_state_snapshots`` +
    ``_priority``), 同文件复用比跨文件 import 私有函数干净。

    ★ 不经 sw1 matrix 中转: 那张 event_state_snapshot matrix 落盘 12GB (146 个年/日块),
    全量装载会 OOM。本类直接从同一份 raw 出发, 走**同一套** _normalize_classification +
    build_event_state_snapshots + 同一张 _priority 表, 口径与 sw1 matrix 逐值一致。

    ★ 展开方式: 事件快照里的 NaN 是**显式状态** (该股当时无 active 行业归属, 未上市/
    已退市/无分类), 不是缺失。先把行业码映射成 0/1 再沿交易日历前向填充 —— NaN 经
    isin 落 False→0, 于是 ffill 只在「非事件日」这一种真缺失上工作, 不会把退市股永远
    留在池子里 (这正是 sw1 matrix .md 里「不得列级 ffill」警告的那个坑)。
    """

    matrix_name = "gild_cn_eq_stock_universe_1d_sw_tmt_member"
    matrix_source = "gild LC_ExgIndustry + LC_ExgIndChange — 申万一级 270000/710000/720000/730000"
    transform_desc = (
        "申万一级 PIT 事件快照 → TMT 四行业 0/1 指示 → 交易日历前向填充 → date × symbol 0/1"
    )
    frequency = "1d"
    scope = "A股 申万一级 TMT 板块 (电子/计算机/传媒/通信) 历史成分"
    owner_code = "data/matrix/gild/cn_eq_stock_industry.py"
    rebuild_hint = "raw 更新后直接 build 本 matrix, 无需先重建 sw1 matrix (两者从同一 raw 各自构建)"
    known_limitations = (
        "TMT 非指数公司发布的指数, 是行业口径板块聚合; 成分数 (2026 年约 1,225 只) 远大于"
        "中证TMT(100只)等官方指数 —— 本 matrix 回答「整个 TMT 板块」, 官方指数回答「TMT 龙头」, "
        "两者不可互相替代。",
        "申万最老版 (standard=9) 只有 270000 电子, 无 710000/720000/730000 —— 计算机/传媒/通信 "
        "当时归在「信息设备」「信息服务」等已废弃口径下。故 2014 版普及前的板块成分只含电子, "
        "严重偏窄; 消费端起点建议不早于 2014。",
        "PIT 拼接申万行业: standard=41 新版发布前沿用 9/24/38, 发布后由 41 接管 (与 "
        "gild_cn_eq_stock_industry_sw1_firstindustrycode 同一张 priority 表)",
        "上游是事件式发布, 本 matrix 沿交易日历前向填充成日频; 两个事件日之间无行业变更可言, "
        "故展开不引入信息损失。",
        f"日历锚使用 {_CAL_MATRIX}",
    )
    _classification_standards = ("9", "24", "38")
    _change_standards = ("41",)
    _priority = {"9": 1, "24": 2, "38": 3, "41": 4}  # noqa: RUF012

    def build(self, ctx):
        from quant_core.data.universe_membership import load_calendar

        raw_df = _load_raw(ctx, self.dependencies,
                           self._classification_standards, self._change_standards)
        snapshots = build_event_state_snapshots(
            raw_df,
            symbol_col="secucode",
            start_col="infopubldate",
            end_col="canceldate",
            value_col="firstindustrycode",
            priority_col="standard",
            priority_map=dict(self._priority),
            dtype="float32",
        )

        # ★ 先映射后展开 (见类文档)
        member = snapshots.isin(_SW_TMT_CODES).astype("float32")
        member.index = pd.to_datetime(member.index)
        member = member[~member.index.duplicated(keep="last")].sort_index()

        calendar = load_calendar(project_root=ctx.project_root, matrix_root=ctx.matrix_root)
        axis = calendar.union(member.index).sort_values()
        member = (
            member.reindex(index=axis).ffill().reindex(index=calendar).fillna(0.0)
        ).astype("float32")

        member.index = pd.MultiIndex.from_arrays(
            [member.index, member.index], names=["ann_date", "biz_date"]
        )
        return normalize_columns(member, "stock")

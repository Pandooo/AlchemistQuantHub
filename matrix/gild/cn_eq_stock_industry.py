"""gild 行业分类 event-state snapshot matrix (custom builder 真迁移, class-base)。

class-base 迁移自 ``data/pipeline/sources/gild/cn_eq_stock_industry/
build_industry_matrix.py`` ``build_matrix(scheme)`` (executor 契约
``gild_industry_matrix`` 的 custom 分支调用点): 逻辑真搬进 ``build()``, 不 import
原脚本。

派生链 = 按文件分别读 classification.parquet / change.parquet (两文件在同一 raw
目录且 standard 过滤集不同, loader 无文件级选择 — 按声明 raw 依赖直接读文件) →
``_normalize_classification`` 区间归一 → ``build_event_state_snapshots``
(区间 [infopubldate, canceldate) → 事件日全量状态快照, standard 优先级裁决) →
``event_state_snapshots_to_otv`` 长表 → ``OTVHandler().fit`` +
``normalize_columns`` (复用 ``raw_to_matrix.convert`` 内同一批 quant_core 构建
工具, 非复制实现) — 与旧脚本产物逐字节 parity。

产物 (matrix_class=raw_direct, 对齐原产物 .md §1; 事件态 OTV 宽表, ann==biz=事件日):
- gild_cn_eq_stock_industry_zx1_firstindustrycode ← classification standard=37
- gild_cn_eq_stock_industry_sw1_firstindustrycode ← classification 9/24/38 + change 41
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.event_state import (
    build_event_state_snapshots,
    event_state_snapshots_to_otv,
)
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_RAW_DIR = ".data/raw/gild_legacy/cn_eq_stock_industry"
_RAW_FIELDS = (
    "secucode",
    "infopubldate",
    "canceldate",
    "standard",
    "standard_name",
    "firstindustrycode",
)

# ★ A 股代码白名单 (2026-09-09 修)
# raw cn_eq_stock_industry 已不再只含 A 股: standard 9/24/38/41 下共 161,603 个唯一
# secucode, 其中 10.8 万个是债券 (9 位, 如 011103001)、另有港股/海外代码 (G2/X2/DE 前缀),
# 真正的 A 股只有 7,820 个。原实现只做 zfill(6) 不做资产过滤, 用新 raw 重建会把 16 万个
# 非股票代码全部落成 matrix 列 (实测 12GB, 且行业矩阵语义被污染)。
# 覆盖: 深主板 000-003 / 创业板 300-302 / 沪主板 600·601·603·605 / 科创板 688·689 /
#       北交所 430·83x·87x·88x·920。已与行情 matrix 列对账: 无真 A 股被此规则排除。
_A_SHARE_CODE = re.compile(r"^(?:00[0-3]|30[0-2]|60[0135]|68[89]|430|8[378][0-9]|920)\d{3}$")


def _normalize_classification(
    raw: pd.DataFrame, standards: tuple[str, ...], path: Path
) -> pd.DataFrame:
    """区间行归一 (原脚本 _normalize_classification 原样搬运)。"""
    required = set(_RAW_FIELDS)
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"{path} missing columns: {sorted(missing)}")

    df = raw.loc[raw["standard"].astype(str).isin(standards), list(_RAW_FIELDS)].copy()
    df["standard"] = df["standard"].astype(str)
    df["secucode"] = df["secucode"].astype(str).str.zfill(6)
    df["infopubldate"] = pd.to_datetime(df["infopubldate"]).dt.normalize()
    df["canceldate"] = pd.to_datetime(df["canceldate"], errors="coerce").dt.normalize()
    df["firstindustrycode"] = pd.to_numeric(df["firstindustrycode"], errors="coerce")
    df = df.dropna(subset=["infopubldate", "secucode", "firstindustrycode"])
    # ★ 只保留 A 股 (见 _A_SHARE_CODE 注释): 本文件两张 matrix 均为 cn_eq_stock 域,
    #   债券/港股行业分类不属于其语义, 且不过滤会让列轴从 7,820 炸到 161,603。
    return df[df["secucode"].map(lambda c: bool(_A_SHARE_CODE.match(c)))]


class _IndustryStateBase(BaseMatrix):
    """共享声明基类 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/cn_eq_stock_industry"
    transform_desc = (
        "event_state_snapshot: raw intervals -> event-date complete symbol industry state"
    )
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "event_state_snapshot"
    dependencies = (
        MatrixDependency(ref=_RAW_DIR, ref_type="raw", fields=_RAW_FIELDS),
    )

    # 子类覆盖: matrix_name / matrix_source / known_limitations + 三个 scheme 参数
    _classification_standards: tuple[str, ...] = ()
    _change_standards: tuple[str, ...] = ()
    _priority: dict[str, int] = {}  # noqa: RUF012 — 类级只读配置, build 内 dict() 复制

    def build(self, ctx):
        raw_dir = ctx.project_root / _RAW_DIR
        path = raw_dir / "classification.parquet"
        if not path.exists():
            raise FileNotFoundError(f"missing raw file: {path}")
        frames = [
            _normalize_classification(pd.read_parquet(path), self._classification_standards, path)
        ]
        if self._change_standards:
            change_path = raw_dir / "change.parquet"
            if not change_path.exists():
                raise FileNotFoundError(f"missing raw file: {change_path}")
            frames.append(
                _normalize_classification(
                    pd.read_parquet(change_path), self._change_standards, change_path
                )
            )
        raw_df = pd.concat(frames, ignore_index=True).sort_values(
            ["infopubldate", "secucode", "standard"]
        )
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
        long_df = event_state_snapshots_to_otv(
            snapshots,
            date_col="infopubldate",
            symbol_col="secucode",
            value_col="firstindustrycode",
        )
        wide = OTVHandler().fit(
            long_df,
            {
                "date_col": "infopubldate",
                "ann_date_col": "infopubldate",
                "biz_date_col": "infopubldate",
                "symbol_col": "secucode",
                "field": "firstindustrycode",
                "symbols": list(snapshots.columns),
            },
        )
        return normalize_columns(wide, "stock")


class IndustryZx1FirstIndustryCodeMatrix(_IndustryStateBase):
    matrix_name = "gild_cn_eq_stock_industry_zx1_firstindustrycode"
    matrix_source = "gild LC_ExgIndustry classification ZX1 standard=37"
    known_limitations = (
        "沿用既有 zx1 matrix 的中信 standard=37 一级行业口径",
        "raw cn_eq_stock_industry 已扩为全资产行业分类 (161,603 个唯一 secucode, 其中 10.8 万为债券、另有港股/海外代码); 本 matrix 按 _A_SHARE_CODE 白名单只保留 A 股 7,820 只。2026-09-09 前的历史版本无此过滤 (当时 raw 只含 A 股), 若见到列数远超 8,000 的旧产物即为污染版, 须重建。",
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
        "raw cn_eq_stock_industry 已扩为全资产行业分类 (161,603 个唯一 secucode, 其中 10.8 万为债券、另有港股/海外代码); 本 matrix 按 _A_SHARE_CODE 白名单只保留 A 股 7,820 只。2026-09-09 前的历史版本无此过滤 (当时 raw 只含 A 股), 若见到列数远超 8,000 的旧产物即为污染版, 须重建。",
        "index 为行业事件发生日期, 不是日频交易日",
        "NaN 表示该事件日无 active 行业状态, 消费端不得列级 ffill 覆盖",
    )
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
    owner_code = "matrix/gild/cn_eq_stock_industry.py"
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

        raw_dir = ctx.project_root / _RAW_DIR
        frames = [
            _normalize_classification(
                pd.read_parquet(raw_dir / "classification.parquet"),
                self._classification_standards,
                raw_dir / "classification.parquet",
            ),
            _normalize_classification(
                pd.read_parquet(raw_dir / "change.parquet"),
                self._change_standards,
                raw_dir / "change.parquet",
            ),
        ]
        raw_df = pd.concat(frames, ignore_index=True).sort_values(
            ["infopubldate", "secucode", "standard"]
        )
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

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

from pathlib import Path

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.event_state import (
    build_event_state_snapshots,
    event_state_snapshots_to_otv,
)
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_RAW_DIR = ".data/raw/gild/cn_eq_stock_industry"
_RAW_FIELDS = (
    "secucode",
    "infopubldate",
    "canceldate",
    "standard",
    "standard_name",
    "firstindustrycode",
)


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
    return df.dropna(subset=["infopubldate", "secucode", "firstindustrycode"])


class _IndustryStateBase(BaseMatrix):
    """共享声明基类 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    matrix_class = "raw_direct"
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
        "index 为行业事件发生日期, 不是日频交易日",
        "NaN 表示该事件日无 active 行业状态, 消费端不得列级 ffill 覆盖",
    )
    _classification_standards = ("9", "24", "38")
    _change_standards = ("41",)
    _priority = {"9": 1, "24": 2, "38": 3, "41": 4}  # noqa: RUF012

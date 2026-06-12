"""analysis_store — 因子参数网格回测缓存 (analysis 域) 的命名与寻址约定

设计 (2026-06-11, 与 .data 三域对齐):

- 物理落点: {paths.factor.analysis}/<category>/<name>/<cell>/
- cell 扁平命名: ``universe-csi800__type-neutralized__forward-10__groups-20``
  - kv 对之间用双下划线 ``__`` 分隔, key 与 value 之间用单连字符 ``-``
  - 已知 key 固定顺序 (universe/type/forward/groups), 未来新增 key 按字母序排在其后,
    保证同一参数集只有唯一 canonical 目录名
  - value 全小写; 禁止包含 ``__`` 与 ``/``
- cell 内最小产物: group_nav.parquet + ic_series.parquet (+ long_nav/summary/coverage),
  由 legacy 标准回测 (quant_core.factor.backtest.run_score_backtest) 生成 — 单一口径,
  不引入 fast 近似实现
- meta.json 记录窗口/score 水位/engine 版本, 支持增量追平与口径灰度重建

结构参数 (universe/type/forward/groups) 决定 cell; 时间区间等视图参数不进 cell 键,
消费端从序列产物在线切片。
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from pathlib import Path

from quant_core.runtime.paths import factor_analysis_root

# 已知结构参数的 canonical 顺序; 新参数 (不在此列) 编码时按字母序排在其后
CELL_KEY_ORDER: tuple[str, ...] = ("universe", "type", "forward", "groups")

# canonical 跑批网格
CANONICAL_UNIVERSES: tuple[str, ...] = ("all_market", "csi800", "hs300")
CANONICAL_TYPES: tuple[str, ...] = ("raw", "neutralized")
CANONICAL_FORWARDS: tuple[int, ...] = (5, 10, 20)
CANONICAL_GROUPS: tuple[int, ...] = (10, 20)
CANONICAL_REBALANCE_MODES: tuple[str, ...] = ("month_end", "fixed_interval")


@dataclass(frozen=True)
class AnalysisCell:
    """一个参数网格单元 (结构参数组合)。"""

    universe: str
    type: str
    forward: int
    groups: int
    rebalance_mode: str = "month_end"

    def to_dict(self) -> dict:
        d: dict = {
            "universe": self.universe,
            "type": self.type,
            "forward": int(self.forward),
            "groups": int(self.groups),
        }
        if self.rebalance_mode != "fixed_interval":
            d["rebalance_mode"] = self.rebalance_mode
        return d

    @property
    def name(self) -> str:
        return encode_cell(self.to_dict())


def canonical_grid() -> tuple[AnalysisCell, ...]:
    """canonical 跑批网格的全部 cell 组合。

    月末 cells: forward=0 (占位), rebalance_mode=month_end
    固定间隔 cells: forward=N, rebalance_mode=fixed_interval (旧兼容)
    """
    cells: list[AnalysisCell] = []
    for u, t, g in product(CANONICAL_UNIVERSES, CANONICAL_TYPES, CANONICAL_GROUPS):
        cells.append(AnalysisCell(universe=u, type=t, forward=0, groups=g, rebalance_mode="month_end"))
        for f in CANONICAL_FORWARDS:
            cells.append(AnalysisCell(universe=u, type=t, forward=f, groups=g, rebalance_mode="fixed_interval"))
    return tuple(cells)


def _normalize_value(value) -> str:
    text = str(value).strip().lower()
    if not text:
        raise ValueError("cell 参数 value 不能为空")
    if "__" in text or "/" in text:
        raise ValueError(f"cell 参数 value 含保留符 ('__' 或 '/'): {text!r}")
    return text


def encode_cell(params: dict) -> str:
    """结构参数 dict → canonical cell 目录名。

    已知 key 按 CELL_KEY_ORDER 排序, 未知 key 按字母序排在其后 —
    新增参数维度无需改目录层级, 旧 cell 名保持稳定。
    """
    if not params:
        raise ValueError("cell 参数不能为空")
    keys = {str(k).strip().lower(): v for k, v in params.items()}
    ordered = [k for k in CELL_KEY_ORDER if k in keys]
    ordered += sorted(k for k in keys if k not in CELL_KEY_ORDER)
    return "__".join(f"{k}-{_normalize_value(keys[k])}" for k in ordered)


def decode_cell(name: str) -> dict:
    """cell 目录名 → 参数 dict (value 均为字符串)。非法名抛 ValueError。"""
    params: dict[str, str] = {}
    for piece in str(name).split("__"):
        if "-" not in piece:
            raise ValueError(f"非法 cell 段 (缺少 'key-value'): {piece!r} in {name!r}")
        key, value = piece.split("-", 1)
        if not key or not value:
            raise ValueError(f"非法 cell 段: {piece!r} in {name!r}")
        if key in params:
            raise ValueError(f"cell 重复 key {key!r}: {name!r}")
        params[key] = value
    return params


def is_cell_name(name: str) -> bool:
    """判断目录名是否符合 cell 命名 (用于扫描时与旧布局/杂项目录区分)。"""
    try:
        params = decode_cell(name)
    except ValueError:
        return False
    return "universe" in params and "forward" in params


def factor_cell_dir(category: str, name: str, cell: AnalysisCell | dict | str) -> Path:
    """解析单个 cell 的物理目录: {paths.factor.analysis}/<category>/<name>/<cell>/"""
    if isinstance(cell, AnalysisCell):
        cell_name = cell.name
    elif isinstance(cell, dict):
        cell_name = encode_cell(cell)
    else:
        cell_name = str(cell)
    return factor_analysis_root() / str(category).strip().lower() / str(name).strip().lower() / cell_name


def factor_analysis_dir(category: str, name: str) -> Path:
    """单因子 analysis 域根目录。"""
    return factor_analysis_root() / str(category).strip().lower() / str(name).strip().lower()

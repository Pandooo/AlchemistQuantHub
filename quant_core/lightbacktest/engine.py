"""向量化组合回测引擎 — 轻量、快速、带 A 股交易约束的目标持仓执行器。

## 定位

RQAlpha 逐单撮合精确但资源消耗大 (每个组合一个进程、每日逐 order 事件流)。本引擎
在**日频 + 收盘执行 + 目标持仓**这一最常见的场景下, 用 numpy 在 (组合 × 标的) 维度
一次性完成撮合与记账, 同一份行情面板可同时驱动几十个组合 (分组 / 多空腿 / 基准 /
交错偏移), 单因子全套分组回测由数十分钟降到秒级。

## 与 RQAlpha 的语义对齐 (逐条, 见 README「约束对照表」)

- 执行价 = 当日收盘 (`matching_type=current_bar`), 可选比例滑点 (买加卖减, 夹在涨跌停内)
- 卖出优先、买入其次: 卖出回笼现金当日可用 (RQAlpha `current_bar` 撮合是即时的)
- 整手规则: 主板/创业板 100 股一手; 科创板首笔 ≥ 200 股后 1 股递增; 北交所 ≥ 100 股后
  1 股递增 (与 RQAlpha `_round_order_quantity` 同规则); 权重目标的买入按
  `floor(可用资金 / (价格 × (1+费率)))` 取整, 卖出向零取整; 目标为 0 时清仓可含零股
- 数量目标 (`HoldingPlan` QUANTITY): 按 `order_shares(差额)` 语义, 现金不足整单拒绝
- 费率: 单边对称固定比例 (平台铁律 `SINGLE_SIDE_COST`), 无最低佣金
- 涨跌停: 买单在 `执行价 ≥ 涨停价` 时拒单, 卖单在 `执行价 ≤ 跌停价` 时拒单 (可分侧关闭)
- 停牌 / 无量: 不可下单, 持仓按最后有效价估值继续持有
- 成交量约束: 单日成交 ≤ `round(当日成交量 × pct)` 并按整手向下取整, 超出部分作废 (市价单语义)
- T+1: 目标持仓调仓下同一标的当日只会单向交易, 天然满足; 不额外建模
- 复权连续: 用后复权因子比值把送转 / 分红折算进持仓数量 (RQAlpha 乐观模式**不做**这一步,
  会把除权日价格跳空记成亏损; 对照 RQAlpha 时用 `corporate_actions="none"`)
- 退市: 价格序列终止后按最后有效价清算 (可关闭以对照 RQAlpha 的"持仓冻结")
- 现金不足 (权重目标): 逐单先到先得 (同 RQAlpha 顺序下单) 或按比例缩量, 二选一
- 追单: `retry_pending=True` 时被拒 / 未成交的目标在后续交易日继续尝试 (HoldingPlan 中继语义)

## 不做的事

- 不做盘中撮合 / 分钟级 / tick; 不做限价单; 不做融资融券做空 (多空用两腿合成)
- 不解释信号: 只接收「某日希望持有的目标权重或数量」(与 `HoldingPlan` 同构)
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from quant_core.data.rqalpha_bridge.constraints import BacktestConstraints, infer_board_type
from quant_core.data.rqalpha_bridge.constraints import SINGLE_SIDE_COST

__all__ = [
    "MarketPanels",
    "PortfolioSchedule",
    "LightBacktestConfig",
    "LightBacktestResult",
    "run_lightbacktest",
    "symbol_lot_rules",
]

# RQAlpha matcher 判定"触及涨跌停"时的价格容差 (rqalpha_mod_sys_simulation.matcher.LIMIT_PRICE_VALID_THRESHOLD)
_LIMIT_PRICE_TOL = 1e-7
WEIGHT = "weight"
QUANTITY = "quantity"


# ---------------------------------------------------------------------------
# 输入契约
# ---------------------------------------------------------------------------
@dataclass
class MarketPanels:
    """执行层所需的行情面板 (全部 (T, N) numpy 数组, 与 dates × symbols 对齐)。

    只有 `close` 必填。其余面板缺省时对应约束自动降级为"不生效", 与
    `BacktestConstraints` 的"数据驱动 + 按需开关"原则一致。价格一律为**原始价**;
    复权由 `adj_factor` (后复权因子) 折算进持仓数量。
    """

    dates: pd.DatetimeIndex
    symbols: pd.Index
    close: np.ndarray
    adj_factor: np.ndarray | None = None
    open_: np.ndarray | None = None
    volume: np.ndarray | None = None
    prev_close: np.ndarray | None = None
    limit_up: np.ndarray | None = None
    limit_down: np.ndarray | None = None
    suspended: np.ndarray | None = None
    diagnostics: dict[str, Any] = field(default_factory=dict)

    _FIELDS = ("close", "adj_factor", "open_", "volume", "prev_close", "limit_up", "limit_down", "suspended")

    def __post_init__(self) -> None:
        self.dates = pd.DatetimeIndex(self.dates)
        self.symbols = pd.Index(self.symbols)
        shape = (len(self.dates), len(self.symbols))
        for name in self._FIELDS:
            arr = getattr(self, name)
            if arr is None:
                continue
            arr = np.asarray(arr)
            if arr.shape != shape:
                raise ValueError(f"MarketPanels.{name} 形状 {arr.shape} 与 (dates, symbols)={shape} 不符")
            if name == "suspended":
                arr = arr.astype(bool)
            else:
                arr = arr.astype("float64")
                if name in ("limit_up", "limit_down"):
                    # 米筐把"无涨跌停" (新股前 5 日等) 编码为 0; 0/负值一律视为无限价, 否则
                    # 买单会被 `执行价 ≥ 0` 恒真拒掉, 滑点夹限还会把买价夹成 0 → 数量 inf
                    arr = np.where(arr > 0, arr, np.nan)
            setattr(self, name, arr)

    @classmethod
    def from_frames(
        cls,
        close: pd.DataFrame,
        *,
        adj_factor: pd.DataFrame | None = None,
        open_: pd.DataFrame | None = None,
        volume: pd.DataFrame | None = None,
        prev_close: pd.DataFrame | None = None,
        limit_up: pd.DataFrame | None = None,
        limit_down: pd.DataFrame | None = None,
        suspended: pd.DataFrame | None = None,
    ) -> "MarketPanels":
        """从 DataFrame 构造; 其余面板按 close 的 (index, columns) 对齐 (缺失填 NaN / False)。"""
        close = close.sort_index()
        idx, cols = close.index, close.columns

        def align(frame: pd.DataFrame | None, as_bool: bool = False) -> np.ndarray | None:
            if frame is None:
                return None
            out = frame.reindex(index=idx, columns=cols)
            if as_bool:
                return out.fillna(False).astype(bool).to_numpy()
            return out.to_numpy(dtype="float64")

        return cls(
            dates=pd.DatetimeIndex(idx),
            symbols=pd.Index(cols),
            close=close.to_numpy(dtype="float64"),
            adj_factor=align(adj_factor),
            open_=align(open_),
            volume=align(volume),
            prev_close=align(prev_close),
            limit_up=align(limit_up),
            limit_down=align(limit_down),
            suspended=align(suspended, as_bool=True),
        )

    def derive_price_limits(self, board_pcts: Mapping[str, tuple[float, float]]) -> None:
        """无涨跌停 matrix 时按 `prev_close × 板别幅度` 推算 (与 rqalpha_bridge derived 模式同规则)。"""
        if self.prev_close is None:
            raise ValueError("derived 模式的涨跌停需要 prev_close 面板")
        up_pct = np.empty(len(self.symbols))
        down_pct = np.empty(len(self.symbols))
        for j, symbol in enumerate(self.symbols):
            up_pct[j], down_pct[j] = board_pcts.get(infer_board_type(_digits(symbol)), (0.10, 0.10))
        self.limit_up = np.round(self.prev_close * (1.0 + up_pct[None, :]), 2)
        self.limit_down = np.round(self.prev_close * (1.0 - down_pct[None, :]), 2)


@dataclass
class PortfolioSchedule:
    """一个组合的目标持仓事件流: [(执行日, {symbol: 目标}), ...]。

    执行日必须是 `MarketPanels.dates` 中的交易日 (调用方已按 T+entry_lag 映射)。
    `target_type="weight"`: 目标为权重, `{}` 表示清仓, 权重之和可 < 1 (剩余为现金), 不可 > 1;
    `target_type="quantity"`: 目标为持仓股数 (整数), 未列出的标的视为目标 0 (清仓)。
    """

    label: str
    events: Sequence[tuple[pd.Timestamp, Mapping[str, float]]]
    target_type: str = WEIGHT


@dataclass(frozen=True)
class LightBacktestConfig:
    """执行层参数。约束类字段通常由 `from_constraints()` 从 `BacktestConstraints` 派生。"""

    initial_cash: float = 100_000_000.0
    single_side_cost: float = SINGLE_SIDE_COST
    lot_rule: str = "cn_board"             # "cn_board" (按板别整手) | "none" (不取整) | "fixed" (统一 round_lot)
    round_lot: int = 100                   # lot_rule="fixed" 时的统一整手数
    price_type: str = "close"              # "close" (当日收盘) | "open" (当日开盘, 需 open_ 面板)
    slippage_bps: float = 0.0
    price_limit: bool = False
    price_limit_buy_check: bool = True
    price_limit_sell_check: bool = True
    suspension: bool = False               # True: 停牌日不可交易 (需 suspended 面板)
    inactive_limit: bool = False           # True: 成交量为 0 的日子不可交易 (需 volume 面板)
    volume_limit_pct: float | None = None  # 单日成交 ≤ 当日成交量 × pct (需 volume 面板)
    corporate_actions: str = "adj_factor"  # "adj_factor" | "none"
    delist_liquidate: bool = True          # 价格序列终止后按最后有效价清算
    cash_shortfall_policy: str = "sequential"  # "sequential" (逐单先到先得, 同 RQAlpha) | "prorata"
    retry_pending: bool = False            # 未成交目标是否在后续交易日继续追单 (HoldingPlan 中继语义)
    record_positions: bool = False         # 是否记录逐日持仓数量 (T, P, N)
    record_trades: bool = False            # 是否记录逐笔成交

    @classmethod
    def from_constraints(
        cls,
        constraints: BacktestConstraints | Mapping[str, Any] | None,
        **overrides: Any,
    ) -> "LightBacktestConfig":
        """把平台统一的 `BacktestConstraints` 翻译成执行层开关 (数据面板缺失时由引擎自动降级)。"""
        bc = constraints if isinstance(constraints, BacktestConstraints) else BacktestConstraints.from_dict(constraints)
        base: dict[str, Any] = {
            "price_limit": bc.price_limit.mode != "off",
            "price_limit_buy_check": bool(bc.price_limit.buy_check),
            "price_limit_sell_check": bool(bc.price_limit.sell_check),
            "suspension": bc.suspension.mode != "off",
            "inactive_limit": bc.suspension.mode == "derived_zero_volume",
            "volume_limit_pct": bc.volume_limit_pct,
            "slippage_bps": float(bc.slippage_bps or 0.0),
        }
        base.update(overrides)
        return cls(**base)

    def validate(self) -> None:
        if self.initial_cash <= 0:
            raise ValueError("initial_cash 必须为正")
        if not 0.0 <= self.single_side_cost < 1.0:
            raise ValueError("single_side_cost 必须位于 [0, 1)")
        if self.lot_rule not in ("cn_board", "none", "fixed"):
            raise ValueError("lot_rule 只支持 cn_board / none / fixed")
        if self.round_lot < 1:
            raise ValueError("round_lot 必须 ≥ 1")
        if self.price_type not in ("close", "open"):
            raise ValueError("price_type 只支持 close / open")
        if self.corporate_actions not in ("adj_factor", "none"):
            raise ValueError("corporate_actions 只支持 adj_factor / none")
        if self.cash_shortfall_policy not in ("sequential", "prorata"):
            raise ValueError("cash_shortfall_policy 只支持 sequential / prorata")
        if self.volume_limit_pct is not None and not 0.0 < float(self.volume_limit_pct) <= 1.0:
            raise ValueError("volume_limit_pct 必须位于 (0, 1]")
        if not 0.0 <= self.slippage_bps < 10_000:
            raise ValueError("slippage_bps 必须位于 [0, 10000)")


# ---------------------------------------------------------------------------
# 输出契约
# ---------------------------------------------------------------------------
@dataclass
class LightBacktestResult:
    """全部组合的逐日结果 (列 = 组合 label)。"""

    nav: pd.DataFrame            # 单位净值 (总值 / initial_cash; 首段起点 1.0, 续算段衔接前段)
    total_value: pd.DataFrame    # 账户总值
    cash: pd.DataFrame           # 现金
    turnover: pd.DataFrame       # 当日成交额 / 交易前总值 (双边合计)
    cost: pd.DataFrame           # 当日交易费用 (绝对金额)
    n_positions: pd.DataFrame    # 当日持仓只数
    rejected_value: pd.DataFrame  # 因约束未能成交的目标金额 (涨跌停 / 停牌 / 无行情 / 成交量截断 / 现金不足)
    diagnostics: dict[str, Any] = field(default_factory=dict)
    positions: np.ndarray | None = None      # (T, P, N) 持仓数量, 仅 record_positions=True
    trades: pd.DataFrame | None = None       # 逐笔成交, 仅 record_trades=True
    final_positions: list[dict[str, float]] = field(default_factory=list)  # 期末持仓 {symbol: qty}
    pending_symbols: list[list[str]] = field(default_factory=list)          # 期末仍待追单的标的

    @property
    def labels(self) -> list[str]:
        return list(self.nav.columns)


# ---------------------------------------------------------------------------
# 内部工具
# ---------------------------------------------------------------------------
def _digits(symbol: Any) -> str:
    return "".join(ch for ch in str(symbol).split(".")[0] if ch.isdigit())


def symbol_lot_rules(symbols: pd.Index, rule: str, round_lot: int) -> tuple[np.ndarray, np.ndarray]:
    """每个标的的 (最小申报数量, 递增单位)。

    - cn_board: 科创板 (688/689) 最小 200 股后 1 股递增; 北交所 (43/82/83/87) 最小 100 股后
      1 股递增; 其余 100 股整手 (与 RQAlpha `_round_order_quantity` 一致)
    - fixed: 全部按 `round_lot` 整手
    - none: 不取整 (最小 0, 单位 1 —— 数量仍截断为整数股)
    """
    n = len(symbols)
    if rule == "none":
        return np.zeros(n), np.ones(n)
    if rule == "fixed":
        return np.full(n, float(round_lot)), np.full(n, float(round_lot))
    min_qty = np.full(n, 100.0)
    step = np.full(n, 100.0)
    for j, symbol in enumerate(symbols):
        board = infer_board_type(_digits(symbol))
        if board == "STAR":
            min_qty[j], step[j] = 200.0, 1.0
        elif board == "BJ":
            min_qty[j], step[j] = 100.0, 1.0
    return min_qty, step


def _round_qty(qty: np.ndarray, min_qty: np.ndarray, step: np.ndarray) -> np.ndarray:
    """按递增单位向零取整; 绝对值不足最小申报数量的记 0。"""
    out = np.trunc(qty / step) * step
    return np.where(np.abs(out) < min_qty, 0.0, out)


def _last_valid_positions(valid: np.ndarray) -> np.ndarray:
    """每列最后一个有效价格的行号; 全无效为 -1。"""
    t_idx = np.where(valid, np.arange(valid.shape[0])[:, None], -1)
    return t_idx.max(axis=0)


def _events_by_date(
    schedules: Sequence[PortfolioSchedule],
    dates: pd.DatetimeIndex,
    symbols: pd.Index,
) -> tuple[dict[int, list[tuple[int, np.ndarray, str]]], list[str]]:
    """把事件流展开成 {日期行号: [(组合序号, 目标向量, 目标类型), ...]}。"""
    date_pos = {pd.Timestamp(d): i for i, d in enumerate(dates)}
    col_pos = {s: j for j, s in enumerate(symbols)}
    events: dict[int, list[tuple[int, np.ndarray, str]]] = {}
    warnings: list[str] = []
    n = len(symbols)
    for p, schedule in enumerate(schedules):
        kind = str(schedule.target_type).lower()
        if kind not in (WEIGHT, QUANTITY):
            raise ValueError(f"{schedule.label}: target_type 只支持 weight / quantity, 收到 {schedule.target_type!r}")
        seen: set[int] = set()
        for when, targets in schedule.events:
            ts = pd.Timestamp(when).normalize()
            pos = date_pos.get(ts)
            if pos is None:
                warnings.append(f"{schedule.label}: 执行日 {ts.date()} 不在模拟日历内, 事件跳过")
                continue
            if pos in seen:
                raise ValueError(f"{schedule.label}: 执行日 {ts.date()} 有重复事件")
            seen.add(pos)
            vec = np.zeros(n, dtype="float64")
            unknown = 0
            for symbol, value in targets.items():
                j = col_pos.get(symbol)
                if j is None:
                    unknown += 1
                    continue
                v = float(value)
                if not math.isfinite(v) or v < 0:
                    raise ValueError(f"{schedule.label}: {symbol} 目标值非法 {value!r}")
                if kind == QUANTITY and not v.is_integer():
                    raise ValueError(f"{schedule.label}: {symbol} 目标数量必须是整数, 收到 {value!r}")
                vec[j] += v
            if unknown:
                warnings.append(f"{schedule.label}: {ts.date()} 有 {unknown} 个目标标的不在行情面板中, 忽略")
            if kind == WEIGHT and vec.sum() > 1.0 + 1e-9:
                raise ValueError(f"{schedule.label}: {ts.date()} 目标权重之和 {vec.sum():.6f} > 1")
            events.setdefault(pos, []).append((p, vec, kind))
    return events, warnings


# ---------------------------------------------------------------------------
# 主循环
# ---------------------------------------------------------------------------
def run_lightbacktest(
    panels: MarketPanels,
    schedules: Sequence[PortfolioSchedule],
    config: LightBacktestConfig | None = None,
    *,
    start: pd.Timestamp | str | None = None,
    end: pd.Timestamp | str | None = None,
    initial_positions: Sequence[Mapping[str, float] | None] | None = None,
    initial_cash: Sequence[float] | None = None,
    initial_pending: Sequence[tuple[np.ndarray, np.ndarray, str] | None] | None = None,
) -> LightBacktestResult:
    """按目标持仓事件流同时模拟多个组合。

    Args:
        panels: 行情面板 (原始价格; 复权由 `adj_factor` 折算进持仓数量)。
        schedules: 每个组合一条事件流; 组合之间完全独立 (各自现金账户), 只共享行情。
        config: 执行层参数; None = 平台默认 (千 1.5 费率, 按板别整手, 无约束, 复权连续)。
        start / end: 模拟窗口 (含); None 表示用 panels 的完整日历。
        initial_positions: 可选每个组合的期初持仓 {symbol: quantity} (中继续算用)。
        initial_cash: 可选每个组合的期初现金 (中继续算用); None 时全部为 config.initial_cash。
            净值基数始终是 config.initial_cash, 续算段的净值会衔接前段。
        initial_pending: 可选每个组合期初待追单状态 (中继续算用, 与 `pending_state` 输出同构)。
    """
    cfg = config or LightBacktestConfig()
    cfg.validate()
    if not schedules:
        raise ValueError("schedules 为空")
    labels = [s.label for s in schedules]
    if len(set(labels)) != len(labels):
        raise ValueError("PortfolioSchedule.label 必须唯一")

    all_dates = panels.dates
    lo = 0 if start is None else int(all_dates.searchsorted(pd.Timestamp(start).normalize(), side="left"))
    hi = len(all_dates) if end is None else int(all_dates.searchsorted(pd.Timestamp(end).normalize(), side="right"))
    if hi <= lo:
        raise ValueError("start/end 裁剪后没有交易日")
    sl = slice(lo, hi)
    dates = all_dates[sl]
    symbols = panels.symbols
    T, N, P = len(dates), len(symbols), len(schedules)

    close = panels.close[sl]
    valid = np.isfinite(close) & (close > 0)
    if cfg.price_type == "open":
        if panels.open_ is None:
            raise ValueError("price_type=open 需要 open_ 面板")
        exec_panel = panels.open_[sl]
    else:
        exec_panel = close

    adj = None
    if cfg.corporate_actions == "adj_factor" and panels.adj_factor is not None:
        # 从完整面板 ffill 再切片, 窗口首日也能拿到此前最后一个有效因子
        adj = pd.DataFrame(panels.adj_factor).ffill().to_numpy(dtype="float64")[sl]
    volume = panels.volume[sl] if panels.volume is not None else None
    suspended = panels.suspended[sl] if (cfg.suspension and panels.suspended is not None) else None
    limit_up = panels.limit_up[sl] if (cfg.price_limit and panels.limit_up is not None) else None
    limit_down = panels.limit_down[sl] if (cfg.price_limit and panels.limit_down is not None) else None

    events, warnings = _events_by_date(schedules, dates, symbols)
    degraded: list[str] = []
    if cfg.price_limit and (panels.limit_up is None or panels.limit_down is None):
        degraded.append("price_limit: 缺涨跌停面板, 不生效")
    if cfg.suspension and panels.suspended is None:
        degraded.append("suspension: 缺停牌面板, 不生效")
    if (cfg.volume_limit_pct or cfg.inactive_limit) and volume is None:
        degraded.append("volume_limit/inactive_limit: 缺成交量面板, 不生效")
    if cfg.corporate_actions == "adj_factor" and panels.adj_factor is None:
        degraded.append("corporate_actions: 缺复权因子面板, 送转/分红不折算")
    warnings.extend(degraded)

    # 退市判定在**完整面板**上算 (不受 start/end 切片影响): 价格序列在面板末尾之前终止才算退市;
    # 窗口末仍停牌 / 数据尾部滞后的标的不会因为"本段最后几天没价"被误清算
    valid_full = np.isfinite(panels.close) & (panels.close > 0)
    last_valid_full = _last_valid_positions(valid_full)
    ends_before_panel_end = (last_valid_full >= 0) & (last_valid_full < (len(all_dates) - 1))
    last_valid = np.where(ends_before_panel_end, last_valid_full - lo, np.iinfo(np.int64).max)
    delisted_symbols: set[str] = set()
    min_qty, step = symbol_lot_rules(symbols, cfg.lot_rule, cfg.round_lot)
    rate = float(cfg.single_side_cost)
    slip = float(cfg.slippage_bps) / 10_000.0
    base_cash = float(cfg.initial_cash)

    q = np.zeros((P, N), dtype="float64")
    cash = np.full(P, base_cash, dtype="float64")
    if initial_cash is not None:
        cash = np.asarray(list(initial_cash), dtype="float64").copy()
        if cash.shape != (P,):
            raise ValueError("initial_cash 长度必须等于组合数")
    col_pos = {s: j for j, s in enumerate(symbols)}
    if initial_positions is not None:
        for p, holdings in enumerate(initial_positions):
            for symbol, quantity in (holdings or {}).items():
                j = col_pos.get(symbol)
                if j is not None:
                    q[p, j] = float(quantity)
                elif float(quantity) != 0.0:
                    warnings.append(
                        f"{labels[p]}: 期初持仓 {symbol} ({quantity}) 不在行情面板中, 已丢弃 — 该市值不会计入净值"
                    )

    # 窗口前最后有效价, 供窗口首日停牌/缺价的期初持仓估值
    if lo > 0:
        prior = pd.DataFrame(panels.close[:lo]).ffill().iloc[-1].to_numpy(dtype="float64")
        last_px = np.where(np.isfinite(prior) & (prior > 0), prior, np.nan)
        # 续算段首日恰为除权日: 期初持仓要先按 adj[lo]/adj[lo-1] 折算 (主循环 t=0 不做这一步)
        if adj is not None and q.any():
            adj_full = pd.DataFrame(panels.adj_factor).ffill().to_numpy(dtype="float64")
            prev_adj, cur_adj = adj_full[lo - 1], adj_full[lo]
            ok = np.isfinite(prev_adj) & np.isfinite(cur_adj) & (prev_adj > 0) & (cur_adj > 0)
            ratio0 = np.where(ok, cur_adj / prev_adj, 1.0)
            if not np.all(ratio0 == 1.0):
                q *= ratio0[None, :]
    else:
        last_px = np.full(N, np.nan)

    # retry_pending: 每个组合未完成的 (目标向量, 待追单掩码, 目标类型)
    pending: list[tuple[np.ndarray, np.ndarray, str] | None] = list(initial_pending) if initial_pending else [None] * P
    if len(pending) != P:
        raise ValueError("initial_pending 长度必须等于组合数")

    nav = np.empty((T, P)); tv_out = np.empty((T, P)); cash_out = np.empty((T, P))
    turn_out = np.zeros((T, P)); cost_out = np.zeros((T, P))
    npos_out = np.zeros((T, P), dtype="int64"); rej_out = np.zeros((T, P))
    positions_out = np.zeros((T, P, N), dtype="float64") if cfg.record_positions else None
    pending_out = np.zeros((T, P, N), dtype=bool) if (cfg.record_positions and cfg.retry_pending) else None
    trade_rows: list[tuple[Any, ...]] = []
    stats = {"n_events": 0, "n_retry_events": 0, "n_rejected_orders": 0, "n_partial_fills": 0, "n_delist_liquidations": 0}

    def record_trades(t: int, p: int, idx: np.ndarray, side: str, price: np.ndarray, qty: np.ndarray, value: np.ndarray, fee: np.ndarray) -> None:
        if not cfg.record_trades:
            return
        for k in np.flatnonzero(qty > 0):
            trade_rows.append((dates[t], p, int(idx[k]), side, float(price[k]), float(qty[k]), float(value[k]), float(fee[k])))

    for t in range(T):
        px = close[t]
        v = valid[t]
        # ── 复权连续: 持仓数量按后复权因子比值折算 (送转加股 / 分红再投) ──
        if adj is not None and t > 0 and q.any():
            prev_adj, cur_adj = adj[t - 1], adj[t]
            ok = np.isfinite(prev_adj) & np.isfinite(cur_adj) & (prev_adj > 0) & (cur_adj > 0)
            ratio = np.where(ok, cur_adj / prev_adj, 1.0)
            if not np.all(ratio == 1.0):
                q *= ratio[None, :]
        mark = np.where(v, px, last_px)
        last_px = mark
        mark_safe = np.where(np.isfinite(mark), mark, 0.0)

        # ── 退市清算: 价格序列已终止的持仓按最后有效价卖出 ──
        if cfg.delist_liquidate:
            dead = t > last_valid
            if dead.any():
                dead_idx = np.flatnonzero(dead)
                held = q[:, dead_idx] > 0
                if held.any():
                    sell_px = mark_safe[dead_idx]
                    proceeds = q[:, dead_idx] * sell_px[None, :]
                    fee = proceeds * rate
                    cash += (proceeds - fee).sum(axis=1)
                    cost_out[t] += fee.sum(axis=1)
                    turn_out[t] += proceeds.sum(axis=1)
                    stats["n_delist_liquidations"] += int(held.sum())
                    delisted_symbols.update(str(symbols[j]) for j in dead_idx[held.any(axis=0)])
                    for p in np.flatnonzero(held.any(axis=1)):
                        record_trades(t, int(p), dead_idx, "SELL", sell_px, q[p, dead_idx], proceeds[p], fee[p])
                    q[:, dead_idx] = 0.0

        total_value = cash + (q * mark_safe[None, :]).sum(axis=1)
        pre_trade_value = total_value.copy()

        # ── 当日事件 (含追单) ──
        todays: list[tuple[int, np.ndarray, str, np.ndarray | None]] = [
            (p, vec, kind, None) for p, vec, kind in events.get(t, [])
        ]
        if cfg.retry_pending:
            active = {p for p, _, _, _ in todays}
            for p in range(P):
                if p not in active and pending[p] is not None:
                    vec_prev, mask_prev, kind_prev = pending[p]
                    todays.append((p, vec_prev, kind_prev, mask_prev))
                    stats["n_retry_events"] += 1
        if todays:
            exec_px = exec_panel[t]
            tradable = v & np.isfinite(exec_px) & (exec_px > 0)
            if suspended is not None:
                tradable &= ~suspended[t]
            if cfg.inactive_limit and volume is not None:
                vol_t = volume[t]
                tradable &= ~(np.isfinite(vol_t) & (vol_t <= 0))
            buy_ok = tradable.copy()
            sell_ok = tradable.copy()
            if limit_up is not None and cfg.price_limit_buy_check:
                lu = limit_up[t]
                buy_ok &= ~(np.isfinite(lu) & (exec_px >= lu - _LIMIT_PRICE_TOL))
            if limit_down is not None and cfg.price_limit_sell_check:
                ld = limit_down[t]
                sell_ok &= ~(np.isfinite(ld) & (exec_px <= ld + _LIMIT_PRICE_TOL))
            # 不可交易标的的价格置 0: 它们的成交量恒为 0, 但 0 × NaN 会污染现金账户
            safe_px = np.where(tradable, exec_px, 0.0)
            buy_px = safe_px * (1.0 + slip)
            sell_px = safe_px * (1.0 - slip)
            if slip > 0:
                # 滑点夹在涨跌停内; 只在对应侧检查打开时夹 (与桥接 buy_check=False → limit_up 置 NaN 一致)
                if limit_up is not None and cfg.price_limit_buy_check:
                    buy_px = np.where(np.isfinite(limit_up[t]), np.minimum(buy_px, limit_up[t]), buy_px)
                if limit_down is not None and cfg.price_limit_sell_check:
                    sell_px = np.where(np.isfinite(limit_down[t]), np.maximum(sell_px, limit_down[t]), sell_px)
            # 价格非正的标的一律不可交易 (防 0 价 → 数量 inf)
            buy_ok &= buy_px > 0
            sell_ok &= sell_px > 0
            cap = None
            if cfg.volume_limit_pct is not None and volume is not None:
                vol_t = volume[t]
                raw_cap = np.where(np.isfinite(vol_t), np.round(vol_t * float(cfg.volume_limit_pct)), np.inf)
                cap = np.where(np.isfinite(raw_cap), np.trunc(raw_cap / step) * step, np.inf)
                cap = np.maximum(cap, 0.0)

            for p, vec, kind, mask in todays:
                stats["n_events"] += 1
                scope = np.ones(N, dtype=bool) if mask is None else mask
                cur_qty = q[p]
                cur_value = cur_qty * mark_safe
                traded = np.zeros(N, dtype=bool)
                intended = np.zeros(N, dtype=bool)
                if kind == WEIGHT:
                    w = vec
                    target_value = total_value[p] * w
                    delta = np.where(scope, target_value - cur_value, 0.0)
                    clear_all = w <= 0
                else:
                    target_qty = vec
                    delta_qty = np.where(scope, target_qty - cur_qty, 0.0)
                    delta = delta_qty * mark_safe
                    clear_all = target_qty <= 0

                # ── 卖出 (含清仓): 目标为 0 时全卖 (可含零股), 否则按整手向零取整 ──
                want_sell = (delta < 0) & (cur_qty > 0)
                if want_sell.any():
                    if kind == WEIGHT:
                        with np.errstate(divide="ignore", invalid="ignore"):
                            raw = np.where(want_sell, -delta / sell_px, 0.0)
                        raw = np.where(np.isfinite(raw), raw, 0.0)
                    else:
                        raw = np.where(want_sell, -delta_qty, 0.0)
                    sell_qty = np.where(clear_all, cur_qty, np.minimum(_round_qty(raw, min_qty, step), cur_qty))
                    sell_qty = np.where(want_sell, sell_qty, 0.0)
                    intended |= sell_qty > 0
                    blocked = want_sell & ~sell_ok & (sell_qty > 0)
                    if blocked.any():
                        rej_out[t, p] += float((sell_qty[blocked] * mark_safe[blocked]).sum())
                        stats["n_rejected_orders"] += int(blocked.sum())
                        sell_qty = np.where(blocked, 0.0, sell_qty)
                    if cap is not None:
                        capped = sell_qty > cap
                        if capped.any():
                            rej_out[t, p] += float(((sell_qty - cap)[capped] * sell_px[capped]).sum())
                            stats["n_partial_fills"] += int(capped.sum())
                            sell_qty = np.minimum(sell_qty, cap)
                    proceeds = sell_qty * sell_px
                    fee = proceeds * rate
                    cash[p] += float((proceeds - fee).sum())
                    q[p] = cur_qty - sell_qty
                    cost_out[t, p] += float(fee.sum())
                    turn_out[t, p] += float(proceeds.sum())
                    traded |= sell_qty > 0
                    sel = np.flatnonzero(sell_qty > 0)
                    record_trades(t, p, sel, "SELL", sell_px[sel], sell_qty[sel], proceeds[sel], fee[sel])

                # ── 买入 ──
                want_buy = (delta > 0) & ~clear_all
                if want_buy.any():
                    blocked = want_buy & ~buy_ok
                    if blocked.any():
                        rej_out[t, p] += float(delta[blocked].sum())
                        stats["n_rejected_orders"] += int(blocked.sum())
                        intended |= blocked
                        want_buy &= buy_ok
                if want_buy.any():
                    idx = np.flatnonzero(want_buy)
                    unit_cost = buy_px[idx] * (1.0 + rate)
                    m_qty, m_step = min_qty[idx], step[idx]
                    if kind == WEIGHT:
                        # 权重目标: 先按目标金额算整手, 现金不足时逐单先到先得 (同 RQAlpha) 或按比例
                        desired = delta[idx]
                        qty = _round_qty(desired / unit_cost, m_qty, m_step)
                        if cap is not None:
                            over = qty > cap[idx]
                            if over.any():
                                rej_out[t, p] += float(((qty - cap[idx])[over] * buy_px[idx][over]).sum())
                                stats["n_partial_fills"] += int(over.sum())
                                qty = np.minimum(qty, cap[idx])
                        intended[idx] |= qty > 0
                        spend = qty * unit_cost
                        avail = float(cash[p])
                        if spend.sum() > avail + 1e-9:
                            pre_cut_spend = spend.copy()
                            if cfg.cash_shortfall_policy == "prorata":
                                scale = avail / spend.sum() if spend.sum() > 0 else 0.0
                                qty = _round_qty(qty * scale, m_qty, m_step)
                            else:
                                cum = np.cumsum(spend)
                                k = int(np.searchsorted(cum, avail + 1e-9, side="right"))
                                remaining = avail - (cum[k - 1] if k > 0 else 0.0)
                                for i in range(k, len(idx)):
                                    if remaining <= 0:
                                        qty[i:] = 0.0
                                        break
                                    q_i = float(_round_qty(np.array([min(desired[i], remaining) / unit_cost[i]]), m_qty[i:i + 1], m_step[i:i + 1])[0])
                                    if cap is not None:
                                        q_i = min(q_i, float(cap[idx[i]]))
                                    qty[i] = q_i
                                    remaining -= q_i * unit_cost[i]
                            spend = qty * unit_cost
                            # 只记因现金不足被砍掉的部分; 整手取整残差不算拒单
                            rej_out[t, p] += float(np.maximum(pre_cut_spend - spend, 0.0).sum())
                    else:
                        # 数量目标: order_shares(差额) 语义 — 整手取整; 现金不足整单拒绝 (RQAlpha cash validator)
                        qty = _round_qty(delta_qty[idx], m_qty, m_step)
                        if cap is not None:
                            over = qty > cap[idx]
                            if over.any():
                                rej_out[t, p] += float(((qty - cap[idx])[over] * buy_px[idx][over]).sum())
                                stats["n_partial_fills"] += int(over.sum())
                                qty = np.minimum(qty, cap[idx])
                        intended[idx] |= qty > 0
                        spend = qty * unit_cost
                        cum = np.cumsum(spend)
                        avail = float(cash[p])
                        unaffordable = cum > avail + 1e-9
                        if unaffordable.any():
                            # 逐单校验: 超出可用现金的单子整单拒绝, 后续更便宜的单子仍可成交
                            remaining = avail
                            for i in range(len(idx)):
                                if spend[i] > remaining + 1e-9:
                                    rej_out[t, p] += float(spend[i])
                                    stats["n_rejected_orders"] += 1
                                    qty[i] = 0.0
                                else:
                                    remaining -= spend[i]
                            spend = qty * unit_cost
                    value = qty * buy_px[idx]
                    fee = value * rate
                    cash[p] -= float((value + fee).sum())
                    q[p, idx] += qty
                    cost_out[t, p] += float(fee.sum())
                    turn_out[t, p] += float(value.sum())
                    traded[idx] |= qty > 0
                    record_trades(t, p, idx, "BUY", buy_px[idx], qty, value, fee)

                # ── 追单 (HoldingPlan 中继语义, 与 _HoldingPlanStrategy.after_trading 的完成判定一致):
                #    权重目标: 数量有变化即完成 (部分成交也算), 一股未成才追;
                #    数量目标: 必须达到目标股数才完成, 被成交量/现金截断的部分次日继续 ──
                if cfg.retry_pending:
                    if kind == WEIGHT:
                        unmet = scope & intended & ~traded
                    else:
                        unmet = scope & intended & (q[p] != vec)
                    pending[p] = (vec, unmet, kind) if unmet.any() else None
                total_value[p] = cash[p] + float((q[p] * mark_safe).sum())
            if not np.all(cash >= -1e-6):
                bad = int(np.nanargmin(np.where(np.isfinite(cash), cash, -np.inf)))
                raise RuntimeError(f"内部错误: 组合 {labels[bad]} 现金异常 {cash[bad]} @ {dates[t].date()}")

        total_value = cash + (q * mark_safe[None, :]).sum(axis=1)
        nav[t] = total_value / base_cash
        tv_out[t] = total_value
        cash_out[t] = cash
        npos_out[t] = (q > 0).sum(axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            turn_out[t] = np.where(pre_trade_value > 0, turn_out[t] / pre_trade_value, 0.0)
        if positions_out is not None:
            positions_out[t] = q
        if pending_out is not None:
            for p in range(P):
                if pending[p] is not None:
                    pending_out[t, p] = pending[p][1]

    def frame(arr: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(arr, index=dates, columns=labels)

    trades = None
    if cfg.record_trades:
        trades = pd.DataFrame(
            trade_rows,
            columns=["date", "portfolio", "symbol", "side", "price", "quantity", "value", "cost"],
        )
        if len(trades):
            trades["portfolio"] = trades["portfolio"].map(lambda p: labels[int(p)])
            trades["symbol"] = trades["symbol"].map(lambda j: str(symbols[int(j)]))
    final_positions = [
        {str(symbols[j]): float(q[p, j]) for j in np.flatnonzero(q[p] > 0)} for p in range(P)
    ]
    pending_symbols = [
        sorted(str(symbols[j]) for j in np.flatnonzero(pending[p][1])) if pending[p] is not None else []
        for p in range(P)
    ]
    return LightBacktestResult(
        nav=frame(nav),
        total_value=frame(tv_out),
        cash=frame(cash_out),
        turnover=frame(turn_out),
        cost=frame(cost_out),
        n_positions=frame(npos_out),
        rejected_value=frame(rej_out),
        diagnostics={
            "n_dates": int(T),
            "n_symbols": int(N),
            "n_portfolios": int(P),
            **stats,
            "config": dict(cfg.__dict__),
            "degraded_constraints": degraded,
            "warnings": warnings,
            "delisted_symbols": sorted(delisted_symbols),
            "pending_state": pending,
            "pending_history": pending_out,
        },
        positions=positions_out,
        trades=trades,
        final_positions=final_positions,
        pending_symbols=pending_symbols,
    )

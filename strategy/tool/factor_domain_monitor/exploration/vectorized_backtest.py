#!/usr/bin/env python3
"""factor_domain_monitor 专用批量向量回测器。

本文件不是 quant_core 公共回测引擎。它只实现本策略 SPEC §6.6 的固定
long-only、T+1 close、等权目标状态机，并以 RQAlphaPlusRunner 为语义基准。
交易日仍顺序推进；同一交易日的账户与证券状态使用 numpy 矩阵批量更新。
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import importlib.util
import json
import math
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd


ENGINE_NAME = "factor_domain_vector_v1"
ENGINE_VERSION = "1.1.1"
NAV_GATE_TOLERANCE = 1e-3
INITIAL_CASH = 100_000_000.0
SINGLE_SIDE_COST = 0.0015
SLIPPAGE_RATE = 5.0 / 10_000.0
VOLUME_LIMIT_PCT = 0.05
NAV_DECIMALS = 6
PRICE_LIMIT_ABS_TOL = 1e-7
ROUND_LOT = 100
MARKET_ORDER_MAX_SHARES = 50_000
STOCK_CLOSE_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"
STOCK_VOLUME_MATRIX = "ricequant_cn_eq_stock_quote_1d_volume"
STOCK_LIMIT_UP_MATRIX = "ricequant_cn_eq_stock_quote_1d_limit_up"
STOCK_LIMIT_DOWN_MATRIX = "ricequant_cn_eq_stock_quote_1d_limit_down"
DIVIDEND_MATRIX = "ricequant_cn_eq_stock_dividend_event"
SPLIT_MATRIX = "ricequant_cn_eq_stock_split_event"

TRADE_COLUMNS = [
    "datetime",
    "trading_datetime",
    "order_book_id",
    "symbol",
    "side",
    "position_effect",
    "exec_id",
    "tax",
    "commission",
    "last_quantity",
    "last_price",
    "order_id",
    "transaction_cost",
]


@dataclass(frozen=True)
class VectorAccountSpec:
    """一个独立候选账户的不可变输入。"""

    strategy_code: str
    start_date: pd.Timestamp
    end_date: pd.Timestamp
    target_map: Mapping[pd.Timestamp, Mapping[str, float]]
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        start = pd.Timestamp(self.start_date).normalize()
        end = pd.Timestamp(self.end_date).normalize()
        if not self.strategy_code:
            raise ValueError("strategy_code 不能为空")
        if end < start:
            raise ValueError(f"{self.strategy_code} end_date 早于 start_date")
        object.__setattr__(self, "start_date", start)
        object.__setattr__(self, "end_date", end)


@dataclass(frozen=True)
class DividendBookEvent:
    stock_index: int
    per_share: float
    payable_index: int


@dataclass
class VectorMarketData:
    """已对齐交易日和证券轴的撮合、限制交易及公司行动输入。"""

    calendar: pd.DatetimeIndex
    symbols: tuple[str, ...]
    close: np.ndarray
    volume: np.ndarray
    limit_up: np.ndarray
    limit_down: np.ndarray
    suspended: np.ndarray
    split_by_date: Mapping[int, Sequence[tuple[int, float]]] = field(default_factory=dict)
    dividend_book_by_date: Mapping[int, Sequence[DividendBookEvent]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.calendar = pd.DatetimeIndex(self.calendar).normalize().sort_values().unique()
        self.symbols = tuple(str(symbol) for symbol in self.symbols)
        if len(self.symbols) != len(set(self.symbols)):
            raise ValueError("market symbols 存在重复")
        shape = (len(self.calendar), len(self.symbols))
        for name in ("close", "volume", "limit_up", "limit_down", "suspended"):
            value = np.asarray(getattr(self, name))
            if value.shape != shape:
                raise ValueError(f"{name} shape={value.shape}, 预期={shape}")
            if name == "suspended":
                value = value.astype(bool, copy=False)
            else:
                value = value.astype(np.float64, copy=False)
            setattr(self, name, value)


@dataclass
class VectorAccountResult:
    strategy_code: str
    nav: pd.Series
    cash: pd.Series
    market_value: pd.Series
    transaction_cost: pd.Series
    final_positions: pd.DataFrame
    trades: pd.DataFrame
    trade_count: int
    traded_notional: float
    final_cash: float
    final_total_value: float


@dataclass
class VectorBatchResult:
    accounts: dict[str, VectorAccountResult]
    elapsed_seconds: float
    input_sha256: str
    diagnostics: dict[str, Any]


@dataclass
class PreparedVectorAccount:
    spec: VectorAccountSpec
    strategy_cls: type
    eligibility: pd.DataFrame
    sleeve_holdings: pd.DataFrame
    period_ic: pd.DataFrame
    watermark: Mapping[str, Any]


def _is_star(symbol: str) -> bool:
    code = str(symbol).split(".", 1)[0].zfill(6)
    return code.startswith(("688", "689"))


def _is_bj(symbol: str) -> bool:
    code = str(symbol).split(".", 1)[0].zfill(6)
    return code.startswith(("43", "82", "83", "87"))


def _round_lot(symbol: str) -> int:
    return 1 if _is_star(symbol) or _is_bj(symbol) else ROUND_LOT


def _round_requested_quantity(symbol: str, quantity: np.ndarray) -> np.ndarray:
    """复刻 rqalpha stock `_round_order_quantity` 的 A 股数量取整。"""
    q = np.trunc(quantity).astype(np.int64, copy=False)
    if _is_star(symbol):
        return np.where(np.abs(q) < 200, 0, q)
    if _is_bj(symbol):
        return np.where(np.abs(q) < 100, 0, q)
    return np.trunc(q / ROUND_LOT).astype(np.int64) * ROUND_LOT


def _round_sell_fill(symbol: str, quantity: np.ndarray, holdings: np.ndarray) -> np.ndarray:
    """按交易板块约束整理卖出成交量，完整清仓允许零股。"""
    q = np.maximum(np.trunc(quantity).astype(np.int64, copy=False), 0)
    held = np.maximum(np.trunc(holdings).astype(np.int64, copy=False), 0)
    full_liquidation = (q > 0) & (q == held)
    if _is_star(symbol):
        return np.where(full_liquidation, q, np.where(q < 200, 0, q))
    if _is_bj(symbol):
        return np.where(full_liquidation, q, np.where(q < 100, 0, q))
    rounded = (q // ROUND_LOT) * ROUND_LOT
    return np.where(full_liquidation, q, rounded)


def _volume_cap(volume: np.ndarray, symbols: Sequence[str]) -> np.ndarray:
    raw = np.rint(np.nan_to_num(volume, nan=0.0) * VOLUME_LIMIT_PCT).astype(np.int64)
    raw = np.minimum(raw, MARKET_ORDER_MAX_SHARES)
    round_lots = np.asarray([_round_lot(symbol) for symbol in symbols], dtype=np.int64)
    return np.maximum((raw // round_lots) * round_lots, 0)


def _valid_positive(values: np.ndarray) -> np.ndarray:
    return np.isfinite(values) & (values > 0.0)


def _reaches_limit(close: np.ndarray, limit: np.ndarray, *, buy: bool) -> np.ndarray:
    valid_limit = np.isfinite(limit) & (limit > 0.0)
    if buy:
        reached = (close >= limit) | np.isclose(close, limit, rtol=0.0, atol=PRICE_LIMIT_ABS_TOL)
    else:
        reached = (close <= limit) | np.isclose(close, limit, rtol=0.0, atol=PRICE_LIMIT_ABS_TOL)
    return valid_limit & reached


def _trade_price(close: np.ndarray, limit_up: np.ndarray, limit_down: np.ndarray, *, buy: bool) -> np.ndarray:
    # RQAlpha PriceRatioSlippage uses ``price + direction * price * rate``.
    # Keep that operation order: multiplication by ``1 +/- rate`` differs by
    # one binary ulp at half ticks and can change the exported 4-decimal trade.
    price = close + close * SLIPPAGE_RATE if buy else close - close * SLIPPAGE_RATE
    price = np.where(np.isfinite(limit_up) & (limit_up > 0.0), np.minimum(price, limit_up), price)
    price = np.where(np.isfinite(limit_down) & (limit_down > 0.0), np.maximum(price, limit_down), price)
    return price


def _valuation_prices(close: np.ndarray) -> np.ndarray:
    frame = pd.DataFrame(close).ffill()
    return np.nan_to_num(frame.to_numpy(dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)


def _hash_batch_inputs(accounts: Sequence[VectorAccountSpec], market: VectorMarketData) -> str:
    digest = hashlib.sha256()
    digest.update(ENGINE_NAME.encode("utf-8"))
    digest.update(ENGINE_VERSION.encode("utf-8"))
    digest.update("\n".join(market.symbols).encode("utf-8"))
    digest.update(market.calendar.asi8.tobytes())
    for array in (market.close, market.volume, market.limit_up, market.limit_down, market.suspended):
        digest.update(np.ascontiguousarray(array).tobytes())
    for account in accounts:
        digest.update(account.strategy_code.encode("utf-8"))
        digest.update(account.start_date.isoformat().encode("utf-8"))
        digest.update(account.end_date.isoformat().encode("utf-8"))
        for date, target in sorted(account.target_map.items(), key=lambda item: pd.Timestamp(item[0])):
            digest.update(pd.Timestamp(date).normalize().isoformat().encode("utf-8"))
            for symbol, weight in sorted(target.items()):
                digest.update(f"{symbol}:{float(weight):.17g}".encode("utf-8"))
    return digest.hexdigest()


def _build_signal_events(
    accounts: Sequence[VectorAccountSpec],
    market: VectorMarketData,
) -> dict[int, list[tuple[int, np.ndarray, np.ndarray]]]:
    date_pos = {pd.Timestamp(date).normalize(): index for index, date in enumerate(market.calendar)}
    symbol_pos = {symbol: index for index, symbol in enumerate(market.symbols)}
    events: dict[int, list[tuple[int, np.ndarray, np.ndarray]]] = {}
    for account_index, account in enumerate(accounts):
        for raw_date, raw_target in account.target_map.items():
            date = pd.Timestamp(raw_date).normalize()
            if date < account.start_date or date > account.end_date:
                continue
            if date not in date_pos:
                raise ValueError(f"{account.strategy_code} 执行日不在交易日历: {date.date()}")
            symbols: list[int] = []
            weights: list[float] = []
            total_weight = 0.0
            for symbol, raw_weight in sorted(raw_target.items()):
                if symbol not in symbol_pos:
                    raise ValueError(f"{account.strategy_code} 目标证券不在 market symbols: {symbol}")
                weight = float(raw_weight)
                if not math.isfinite(weight) or weight < 0.0:
                    raise ValueError(f"{account.strategy_code} 非法目标权重: {symbol}={weight}")
                if weight == 0.0:
                    continue
                symbols.append(symbol_pos[symbol])
                weights.append(weight)
                total_weight += weight
            if total_weight > 1.0 + 1e-10:
                raise ValueError(f"{account.strategy_code} 目标权重和超过 1: {total_weight}")
            events.setdefault(date_pos[date], []).append(
                (
                    account_index,
                    np.asarray(symbols, dtype=np.int32),
                    np.asarray(weights, dtype=np.float64),
                )
            )
    return events


def _append_trades(
    rows: list[dict[str, Any]],
    *,
    collect: bool,
    calendar_date: pd.Timestamp,
    account_indices: np.ndarray,
    stock_index: int,
    quantities: np.ndarray,
    prices: np.ndarray,
    side: str,
    symbols: tuple[str, ...],
    trade_sequence: np.ndarray,
) -> None:
    if not collect or len(account_indices) == 0:
        return
    timestamp = pd.Timestamp(calendar_date).replace(hour=15)
    symbol = symbols[stock_index]
    plain_symbol = symbol.split(".", 1)[0]
    for account_index, quantity, price in zip(account_indices, quantities, prices, strict=True):
        sequence = int(trade_sequence[account_index])
        trade_sequence[account_index] += 1
        commission = float(quantity * price * SINGLE_SIDE_COST)
        rows.append(
            {
                "account_index": int(account_index),
                "datetime": timestamp,
                "trading_datetime": timestamp,
                "order_book_id": symbol,
                "symbol": plain_symbol,
                "side": side,
                "position_effect": "OPEN" if side == "BUY" else "CLOSE",
                "exec_id": sequence,
                "tax": 0.0,
                "commission": commission,
                "last_quantity": int(quantity),
                "last_price": round(float(price), 4),
                "order_id": sequence,
                "transaction_cost": commission,
            }
        )


def run_vector_batch(
    accounts: Sequence[VectorAccountSpec],
    market: VectorMarketData,
    *,
    collect_trades: bool = False,
) -> VectorBatchResult:
    """批量执行独立账户；不做任何因子、域或目标持仓业务判断。"""
    started = time.perf_counter()
    accounts = tuple(accounts)
    if not accounts:
        raise ValueError("accounts 不能为空")
    if len({account.strategy_code for account in accounts}) != len(accounts):
        raise ValueError("strategy_code 重复")

    account_count = len(accounts)
    stock_count = len(market.symbols)
    date_count = len(market.calendar)
    date_pos = {pd.Timestamp(date).normalize(): index for index, date in enumerate(market.calendar)}
    start_indices = np.asarray([date_pos.get(account.start_date, -1) for account in accounts], dtype=np.int32)
    end_indices = np.asarray([date_pos.get(account.end_date, -1) for account in accounts], dtype=np.int32)
    if np.any(start_indices < 0) or np.any(end_indices < 0):
        missing = [
            account.strategy_code
            for account, start, end in zip(accounts, start_indices, end_indices, strict=True)
            if start < 0 or end < 0
        ]
        raise ValueError(f"账户起止日不在交易日历: {missing[:5]}")

    signals = _build_signal_events(accounts, market)
    valuation = _valuation_prices(market.close)
    shares = np.zeros((account_count, stock_count), dtype=np.int64)
    latest_target = np.zeros((account_count, stock_count), dtype=np.float64)
    pending_sell = np.zeros((account_count, stock_count), dtype=bool)
    pending_adjust = np.zeros((account_count, stock_count), dtype=bool)
    was_restriction_blocked = np.zeros((account_count, stock_count), dtype=bool)
    has_target = np.zeros(account_count, dtype=bool)
    cash = np.full(account_count, INITIAL_CASH, dtype=np.float64)
    receivable = np.zeros((account_count, stock_count), dtype=np.float64)
    payable_index = np.full((account_count, stock_count), -1, dtype=np.int32)
    trade_count = np.zeros(account_count, dtype=np.int64)
    traded_notional = np.zeros(account_count, dtype=np.float64)
    cumulative_cost = np.zeros(account_count, dtype=np.float64)
    trade_sequence = np.zeros(account_count, dtype=np.int64)

    nav_matrix = np.full((date_count, account_count), np.nan, dtype=np.float64)
    cash_matrix = np.full_like(nav_matrix, np.nan)
    market_value_matrix = np.full_like(nav_matrix, np.nan)
    transaction_cost_matrix = np.full_like(nav_matrix, np.nan)
    trade_rows: list[dict[str, Any]] = []
    restriction_counts = {
        "invalid_or_suspended_block_count": 0,
        "buy_limit_block_count": 0,
        "sell_limit_block_count": 0,
        "volume_partial_fill_count": 0,
        "cash_reject_count": 0,
        "recovered_trade_count": 0,
        "signal_overwrite_pending_count": 0,
        "dividend_holder_event_count": 0,
        "split_holder_event_count": 0,
    }

    for date_index, date in enumerate(market.calendar):
        active = (start_indices <= date_index) & (date_index <= end_indices)
        if not active.any():
            continue

        due = payable_index == date_index
        if due.any():
            cash += np.where(due, receivable, 0.0).sum(axis=1)
            receivable[due] = 0.0
            payable_index[due] = -1

        for event in market.dividend_book_by_date.get(date_index, ()):
            if event.payable_index < date_index:
                raise ValueError(f"股息到账日早于登记处理日: stock_index={event.stock_index}")
            holders = active & (shares[:, event.stock_index] > 0)
            if holders.any():
                restriction_counts["dividend_holder_event_count"] += int(holders.sum())
                receivable[holders, event.stock_index] = (
                    shares[holders, event.stock_index].astype(np.float64) * float(event.per_share)
                )
                payable_index[holders, event.stock_index] = int(event.payable_index)
                if event.payable_index == date_index:
                    cash[holders] += receivable[holders, event.stock_index]
                    receivable[holders, event.stock_index] = 0.0
                    payable_index[holders, event.stock_index] = -1

        for stock_index, ratio in market.split_by_date.get(date_index, ()):
            if not math.isfinite(ratio) or ratio <= 0.0:
                raise ValueError(f"非法 split ratio: stock_index={stock_index}, ratio={ratio}")
            holders = active & (shares[:, stock_index] != 0)
            if holders.any():
                restriction_counts["split_holder_event_count"] += int(holders.sum())
                shares[holders, stock_index] = np.rint(
                    shares[holders, stock_index].astype(np.float64) * float(ratio)
                ).astype(np.int64)

        current_price = valuation[date_index]
        market_value = shares @ current_price
        total = cash + market_value + receivable.sum(axis=1)
        invalid_total = active & ~np.isfinite(total)
        if invalid_total.any():
            broken = [accounts[index].strategy_code for index in np.flatnonzero(invalid_total)[:5]]
            raise FloatingPointError(f"公司行动后账户权益非有限值: date={date.date()}, accounts={broken}")

        for account_index, stock_indices, weights in signals.get(date_index, ()):
            restriction_counts["signal_overwrite_pending_count"] += int(
                (pending_sell[account_index] | pending_adjust[account_index]).sum()
            )
            latest_target[account_index] = 0.0
            if len(stock_indices):
                latest_target[account_index, stock_indices] = weights
            current = shares[account_index] > 0
            pending_sell[account_index] = current & (latest_target[account_index] == 0.0)
            pending_adjust[account_index] = latest_target[account_index] > 0.0
            was_restriction_blocked[account_index] &= (
                pending_sell[account_index] | pending_adjust[account_index]
            )
            has_target[account_index] = True

        active_accounts = active & has_target
        if active_accounts.any():
            close = market.close[date_index]
            volume = market.volume[date_index]
            limit_up = market.limit_up[date_index]
            limit_down = market.limit_down[date_index]
            suspended = market.suspended[date_index]
            valid_bar = _valid_positive(close) & _valid_positive(volume) & ~suspended
            cap = _volume_cap(volume, market.symbols)
            sell_locked = _reaches_limit(close, limit_down, buy=False)
            buy_locked = _reaches_limit(close, limit_up, buy=True)
            sell_price = _trade_price(close, limit_up, limit_down, buy=False)
            buy_price = _trade_price(close, limit_up, limit_down, buy=True)

            all_pending = (pending_sell | pending_adjust) & active_accounts[:, None]
            invalid_pending = all_pending & ~valid_bar[None, :]
            restriction_counts["invalid_or_suspended_block_count"] += int(invalid_pending.sum())
            was_restriction_blocked |= invalid_pending

            outside_sell_limit_block = (
                pending_sell & active_accounts[:, None] & valid_bar[None, :] & sell_locked[None, :]
            )
            restriction_counts["sell_limit_block_count"] += int(outside_sell_limit_block.sum())
            was_restriction_blocked |= outside_sell_limit_block

            sell_mask = pending_sell & active_accounts[:, None] & valid_bar[None, :] & ~sell_locked[None, :]
            sell_qty = np.minimum(shares, cap[None, :]) * sell_mask
            for stock_index in np.flatnonzero(sell_mask.any(axis=0)):
                sell_qty[:, stock_index] = _round_sell_fill(
                    market.symbols[int(stock_index)],
                    sell_qty[:, stock_index],
                    shares[:, stock_index],
                )
            actual_sell = sell_qty > 0
            redeploy_accounts = np.zeros(account_count, dtype=bool)
            if actual_sell.any():
                recovered_sell = actual_sell & was_restriction_blocked
                partial_sell = actual_sell & (sell_qty < shares)
                restriction_counts["volume_partial_fill_count"] += int(partial_sell.sum())
                restriction_counts["recovered_trade_count"] += int(recovered_sell.sum())
                was_restriction_blocked |= partial_sell
                executable_sell_price = np.where(actual_sell, sell_price[None, :], 0.0)
                executable_close = np.where(actual_sell, close[None, :], 0.0)
                sell_notional = sell_qty * executable_sell_price
                proceeds = sell_notional * (1.0 - SINGLE_SIDE_COST)
                cash += proceeds.sum(axis=1)
                shares -= sell_qty
                cost = sell_notional.sum(axis=1) * SINGLE_SIDE_COST
                cumulative_cost += cost
                traded_notional += sell_notional.sum(axis=1)
                trade_count += actual_sell.sum(axis=1)
                total += (proceeds - sell_qty * executable_close).sum(axis=1)
                redeploy_accounts = actual_sell.any(axis=1)
                if collect_trades:
                    for stock_index in np.flatnonzero(actual_sell.any(axis=0)):
                        account_indices = np.flatnonzero(actual_sell[:, stock_index])
                        _append_trades(
                            trade_rows,
                            collect=True,
                            calendar_date=date,
                            account_indices=account_indices,
                            stock_index=int(stock_index),
                            quantities=sell_qty[account_indices, stock_index],
                            prices=np.full(len(account_indices), sell_price[stock_index]),
                            side="SELL",
                            symbols=market.symbols,
                            trade_sequence=trade_sequence,
                        )
            pending_sell &= shares > 0
            was_restriction_blocked &= pending_sell | pending_adjust

            # 逐账户基准只在“当日确有目标外卖出成交”时临时重算全部
            # 目标内证券，用卖出释放的现金重新配置；这些临时候选不能写回
            # pending_adjust，否则会在下一日继续做并不存在于基准待办集中的调权。
            adjust_today = pending_adjust | (
                redeploy_accounts[:, None] & (latest_target > 0.0)
            )
            symbols_to_adjust = sorted(
                np.flatnonzero((adjust_today & active_accounts[:, None]).any(axis=0)),
                key=lambda index: market.symbols[int(index)],
            )
            for stock_index in symbols_to_adjust:
                candidates = active_accounts & adjust_today[:, stock_index]
                if not candidates.any():
                    continue
                weight = latest_target[:, stock_index]
                delta_value = total * weight - shares[:, stock_index].astype(np.float64) * close[stock_index]
                order_qty = np.zeros(account_count, dtype=np.int64)

                buy_candidates = candidates & (delta_value > 0.0)
                if buy_candidates.any() and valid_bar[stock_index]:
                    buy_cash = np.minimum(delta_value[buy_candidates], cash[buy_candidates])
                    raw_qty = np.floor(buy_cash / close[stock_index]).astype(np.int64)
                    rounded = _round_requested_quantity(market.symbols[stock_index], raw_qty)
                    required_at_close = rounded.astype(np.float64) * close[stock_index] * (1.0 + SINGLE_SIDE_COST)
                    while np.any((rounded > 0) & (required_at_close > buy_cash + 1e-8)):
                        reduce = (rounded > 0) & (required_at_close > buy_cash + 1e-8)
                        # rqalpha Instrument.round_lot 对 A 股（含科创板）均为 100；
                        # 科创板只在最终申报数量校验时允许 200 股以上按 1 股递增。
                        rounded[reduce] -= ROUND_LOT
                        rounded = np.maximum(rounded, 0)
                        rounded = _round_requested_quantity(market.symbols[stock_index], rounded)
                        required_at_close = rounded.astype(np.float64) * close[stock_index] * (
                            1.0 + SINGLE_SIDE_COST
                        )
                    order_qty[np.flatnonzero(buy_candidates)] = rounded

                sell_candidates = candidates & (delta_value < 0.0)
                if sell_candidates.any() and valid_bar[stock_index]:
                    raw_amount = np.trunc(delta_value[sell_candidates] / close[stock_index]).astype(np.int64)
                    available = shares[sell_candidates, stock_index]
                    raw_amount = np.maximum(raw_amount, -available)
                    full_liquidation = np.abs(raw_amount) == available
                    rounded = _round_requested_quantity(market.symbols[stock_index], raw_amount)
                    rounded = np.where(full_liquidation, raw_amount, rounded)
                    order_qty[np.flatnonzero(sell_candidates)] = rounded

                no_order = candidates & valid_bar[stock_index] & (order_qty == 0)
                pending_adjust[no_order, stock_index] = False
                was_restriction_blocked[no_order, stock_index] = False

                buy_order = candidates & (order_qty > 0)
                buy_limit_block = buy_order & valid_bar[stock_index] & buy_locked[stock_index]
                restriction_counts["buy_limit_block_count"] += int(buy_limit_block.sum())
                was_restriction_blocked[buy_limit_block, stock_index] = True
                if buy_order.any() and valid_bar[stock_index] and not buy_locked[stock_index]:
                    order_accounts = np.flatnonzero(buy_order)
                    requested = order_qty[order_accounts]
                    filled = np.minimum(requested, cap[stock_index])
                    # Capacity clipping happens inside RQAlpha's matcher after
                    # order creation.  The clipped buy still has to satisfy the
                    # board minimum (STAR 200, BJ 100); e.g. a 199-share STAR
                    # capacity is rejected rather than executed as an odd lot.
                    filled = _round_requested_quantity(market.symbols[stock_index], filled)
                    enough_cash = (
                        filled.astype(np.float64)
                        * buy_price[stock_index]
                        * (1.0 + SINGLE_SIDE_COST)
                        <= cash[order_accounts] + 1e-8
                    )
                    restriction_counts["cash_reject_count"] += int((~enough_cash).sum())
                    was_restriction_blocked[order_accounts[~enough_cash], stock_index] = True
                    filled = np.where(enough_cash, filled, 0)
                    executed = filled > 0
                    if executed.any():
                        executed_accounts = order_accounts[executed]
                        executed_qty = filled[executed]
                        restriction_counts["recovered_trade_count"] += int(
                            was_restriction_blocked[executed_accounts, stock_index].sum()
                        )
                        partial = executed_qty < requested[executed]
                        restriction_counts["volume_partial_fill_count"] += int(partial.sum())
                        was_restriction_blocked[executed_accounts[partial], stock_index] = True
                        notional = executed_qty.astype(np.float64) * buy_price[stock_index]
                        outflow = notional * (1.0 + SINGLE_SIDE_COST)
                        cash[executed_accounts] -= outflow
                        shares[executed_accounts, stock_index] += executed_qty
                        cost = notional * SINGLE_SIDE_COST
                        cumulative_cost[executed_accounts] += cost
                        traded_notional[executed_accounts] += notional
                        trade_count[executed_accounts] += 1
                        total[executed_accounts] += (
                            executed_qty.astype(np.float64) * close[stock_index] - outflow
                        )
                        _append_trades(
                            trade_rows,
                            collect=collect_trades,
                            calendar_date=date,
                            account_indices=executed_accounts,
                            stock_index=int(stock_index),
                            quantities=executed_qty,
                            prices=np.full(len(executed_accounts), buy_price[stock_index]),
                            side="BUY",
                            symbols=market.symbols,
                            trade_sequence=trade_sequence,
                        )

                sell_order = candidates & (order_qty < 0)
                sell_limit_block = sell_order & valid_bar[stock_index] & sell_locked[stock_index]
                restriction_counts["sell_limit_block_count"] += int(sell_limit_block.sum())
                was_restriction_blocked[sell_limit_block, stock_index] = True
                if sell_order.any() and valid_bar[stock_index] and not sell_locked[stock_index]:
                    order_accounts = np.flatnonzero(sell_order)
                    requested = np.minimum(-order_qty[order_accounts], shares[order_accounts, stock_index])
                    filled = np.minimum(requested, cap[stock_index])
                    filled = _round_sell_fill(
                        market.symbols[stock_index],
                        filled,
                        shares[order_accounts, stock_index],
                    )
                    executed = filled > 0
                    if executed.any():
                        executed_accounts = order_accounts[executed]
                        executed_qty = filled[executed]
                        restriction_counts["recovered_trade_count"] += int(
                            was_restriction_blocked[executed_accounts, stock_index].sum()
                        )
                        partial = executed_qty < requested[executed]
                        restriction_counts["volume_partial_fill_count"] += int(partial.sum())
                        was_restriction_blocked[executed_accounts[partial], stock_index] = True
                        notional = executed_qty.astype(np.float64) * sell_price[stock_index]
                        proceeds = notional * (1.0 - SINGLE_SIDE_COST)
                        cash[executed_accounts] += proceeds
                        shares[executed_accounts, stock_index] -= executed_qty
                        cost = notional * SINGLE_SIDE_COST
                        cumulative_cost[executed_accounts] += cost
                        traded_notional[executed_accounts] += notional
                        trade_count[executed_accounts] += 1
                        total[executed_accounts] += (
                            proceeds - executed_qty.astype(np.float64) * close[stock_index]
                        )
                        _append_trades(
                            trade_rows,
                            collect=collect_trades,
                            calendar_date=date,
                            account_indices=executed_accounts,
                            stock_index=int(stock_index),
                            quantities=executed_qty,
                            prices=np.full(len(executed_accounts), sell_price[stock_index]),
                            side="SELL",
                            symbols=market.symbols,
                            trade_sequence=trade_sequence,
                        )

        market_value = shares @ current_price
        total = cash + market_value + receivable.sum(axis=1)
        invalid_total = active & ~np.isfinite(total)
        if invalid_total.any():
            broken = [accounts[index].strategy_code for index in np.flatnonzero(invalid_total)[:5]]
            raise FloatingPointError(f"交易后账户权益非有限值: date={date.date()}, accounts={broken}")
        nav_matrix[date_index, active] = np.round(total[active] / INITIAL_CASH, NAV_DECIMALS)
        cash_matrix[date_index, active] = np.round(cash[active], 4)
        market_value_matrix[date_index, active] = np.round(market_value[active], 4)
        transaction_cost_matrix[date_index, active] = np.round(cumulative_cost[active], 4)

    trade_frame = pd.DataFrame(trade_rows)
    results: dict[str, VectorAccountResult] = {}
    for account_index, account in enumerate(accounts):
        mask = np.arange(date_count)
        mask = (mask >= start_indices[account_index]) & (mask <= end_indices[account_index])
        dates = market.calendar[mask]
        nav = pd.Series(nav_matrix[mask, account_index], index=dates, name="unit_net_value")
        cash_series = pd.Series(cash_matrix[mask, account_index], index=dates, name="cash")
        market_series = pd.Series(market_value_matrix[mask, account_index], index=dates, name="market_value")
        cost_series = pd.Series(
            transaction_cost_matrix[mask, account_index], index=dates, name="transaction_cost"
        )
        final_price = valuation[end_indices[account_index]]
        held = np.flatnonzero(shares[account_index] != 0)
        positions = pd.DataFrame(
            {
                "order_book_id": [market.symbols[index] for index in held],
                "symbol": [market.symbols[index].split(".", 1)[0] for index in held],
                "quantity": shares[account_index, held].astype(float),
                "last_price": np.round(final_price[held], 4),
                "avg_price": np.nan,
                "market_value": np.round(shares[account_index, held] * final_price[held], 4),
            },
            index=pd.DatetimeIndex([account.end_date] * len(held), name="date"),
        )
        if collect_trades and not trade_frame.empty:
            account_trades = trade_frame.loc[trade_frame["account_index"].eq(account_index)].drop(
                columns="account_index"
            )
            account_trades = account_trades.reindex(columns=TRADE_COLUMNS).reset_index(drop=True)
        else:
            account_trades = pd.DataFrame(columns=TRADE_COLUMNS)
        results[account.strategy_code] = VectorAccountResult(
            strategy_code=account.strategy_code,
            nav=nav,
            cash=cash_series,
            market_value=market_series,
            transaction_cost=cost_series,
            final_positions=positions,
            trades=account_trades,
            trade_count=int(trade_count[account_index]),
            traded_notional=float(traded_notional[account_index]),
            final_cash=float(cash[account_index]),
            final_total_value=float(nav.iloc[-1] * INITIAL_CASH),
        )

    return VectorBatchResult(
        accounts=results,
        elapsed_seconds=time.perf_counter() - started,
        input_sha256=_hash_batch_inputs(accounts, market),
        diagnostics={
            "engine": ENGINE_NAME,
            "engine_version": ENGINE_VERSION,
            "account_count": account_count,
            "date_count": date_count,
            "stock_count": stock_count,
            "signal_event_count": int(sum(len(events) for events in signals.values())),
            "target_security_count": int(
                sum(len(target) for account in accounts for target in account.target_map.values())
            ),
            "max_target_security_count": int(
                max(
                    (len(target) for account in accounts for target in account.target_map.values()),
                    default=0,
                )
            ),
            "trade_count": int(trade_count.sum()),
            "collect_trades": bool(collect_trades),
            "restriction_counts": restriction_counts,
        },
    )


def _load_monitor_module() -> Any:
    path = Path(__file__).with_name("strategy.py")
    module_name = "factor_domain_monitor_strategy_for_vector"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载策略模块: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _normalize_date(value: Any) -> pd.Timestamp | None:
    if value is None or pd.isna(value):
        return None
    date = pd.Timestamp(value).normalize()
    return None if pd.isna(date) else date


def _load_event_frames(adapter: Any, monitor: Any) -> tuple[pd.DataFrame, pd.DataFrame]:
    del monitor
    dividend = adapter.get_matrix(DIVIDEND_MATRIX, warn_stale=False)
    split = adapter.get_matrix(SPLIT_MATRIX, warn_stale=False)
    return (
        dividend.copy() if dividend is not None else pd.DataFrame(),
        split.copy() if split is not None else pd.DataFrame(),
    )


def _corporate_action_maps(
    calendar: pd.DatetimeIndex,
    symbols: tuple[str, ...],
    dividend: pd.DataFrame,
    split: pd.DataFrame,
) -> tuple[dict[int, list[DividendBookEvent]], dict[int, list[tuple[int, float]]]]:
    from quant_core.data.rqalpha_bridge.field_mapping import to_obid

    date_pos = {pd.Timestamp(date).normalize(): index for index, date in enumerate(calendar)}
    symbol_pos = {symbol: index for index, symbol in enumerate(symbols)}
    dividend_groups: dict[tuple[int, int], dict[str, Any]] = {}
    if not dividend.empty and "order_book_id" in dividend.columns:
        for row in dividend.itertuples(index=False):
            symbol = to_obid(getattr(row, "order_book_id"))
            if symbol not in symbol_pos:
                continue
            book_date = _normalize_date(getattr(row, "book_closure_date", None))
            if book_date not in date_pos:
                continue
            process_index = date_pos[book_date] + 1
            if process_index >= len(calendar):
                continue
            cash = float(getattr(row, "dividend_cash_before_tax", 0.0) or 0.0)
            round_lot = float(getattr(row, "round_lot", 1.0) or 1.0)
            if not math.isfinite(cash) or not math.isfinite(round_lot) or round_lot <= 0.0:
                continue
            payable = _normalize_date(getattr(row, "payable_date", None))
            if payable is None:
                payable = _normalize_date(getattr(row, "ex_dividend_date", None))
            payable_index = date_pos.get(payable, len(calendar) + 1)
            key = (process_index, symbol_pos[symbol])
            state = dividend_groups.setdefault(
                key,
                {"per_share": 0.0, "payable_index": int(payable_index)},
            )
            state["per_share"] += cash / round_lot

    dividend_by_date: dict[int, list[DividendBookEvent]] = {}
    for (process_index, stock_index), state in sorted(dividend_groups.items()):
        dividend_by_date.setdefault(process_index, []).append(
            DividendBookEvent(
                stock_index=stock_index,
                per_share=float(state["per_share"]),
                payable_index=int(state["payable_index"]),
            )
        )

    split_groups: dict[tuple[int, int], float] = {}
    if not split.empty and "order_book_id" in split.columns:
        for row in split.itertuples(index=False):
            symbol = to_obid(getattr(row, "order_book_id"))
            if symbol not in symbol_pos:
                continue
            ex_date = _normalize_date(getattr(row, "ex_date", None))
            if ex_date not in date_pos:
                continue
            ratio = float(getattr(row, "split_factor", 1.0) or 1.0)
            if math.isfinite(ratio) and ratio > 0.0 and not math.isclose(ratio, 1.0):
                key = (date_pos[ex_date], symbol_pos[symbol])
                split_groups[key] = split_groups.get(key, 1.0) * ratio
    split_by_date: dict[int, list[tuple[int, float]]] = {}
    for (date_index, stock_index), ratio in sorted(split_groups.items()):
        split_by_date.setdefault(date_index, []).append((stock_index, ratio))
    return dividend_by_date, split_by_date


def _load_domain_market(
    monitor: Any,
    adapter: Any,
    *,
    domain_code: str,
    end_date: pd.Timestamp,
) -> tuple[VectorMarketData, pd.DataFrame, pd.DataFrame]:
    calendar = monitor._trading_calendar(
        adapter,
        monitor.BACKTEST_START_DATE,
        pd.Timestamp(end_date).strftime("%Y-%m-%d"),
    )
    eligible, _ = monitor._domain_state_panels(adapter, calendar, domain_code)
    symbols = tuple(str(symbol) for symbol in eligible.columns)

    def panel(name: str, *, fill: float | None = None) -> pd.DataFrame:
        frame = adapter.load_panel(name, calendar=calendar, universe=list(symbols)).reindex(
            index=calendar,
            columns=symbols,
        )
        return frame.fillna(fill) if fill is not None else frame

    close = panel(STOCK_CLOSE_MATRIX)
    volume = panel(STOCK_VOLUME_MATRIX)
    limit_up = panel(STOCK_LIMIT_UP_MATRIX)
    limit_down = panel(STOCK_LIMIT_DOWN_MATRIX)
    suspended = panel(monitor.SUSPENDED_MATRIX, fill=0.0).gt(0.5)
    close_adj = panel(monitor.STOCK_CLOSE_ADJ_MATRIX)
    dividend, split = _load_event_frames(adapter, monitor)
    dividend_by_date, split_by_date = _corporate_action_maps(
        calendar,
        symbols,
        dividend,
        split,
    )
    market = VectorMarketData(
        calendar=calendar,
        symbols=symbols,
        close=close.to_numpy(dtype=np.float64),
        volume=volume.to_numpy(dtype=np.float64),
        limit_up=limit_up.to_numpy(dtype=np.float64),
        limit_down=limit_down.to_numpy(dtype=np.float64),
        suspended=suspended.to_numpy(dtype=bool),
        split_by_date=split_by_date,
        dividend_book_by_date=dividend_by_date,
    )
    return market, eligible, close_adj


def _select_column(frame: pd.DataFrame, code: str) -> pd.Series:
    candidates = [code]
    if code.endswith(".XSHG"):
        candidates.append(code.replace(".XSHG", ".SH"))
    elif code.endswith(".XSHE"):
        candidates.append(code.replace(".XSHE", ".SZ"))
    columns = {str(column): column for column in frame.columns}
    selected = next((columns[item] for item in candidates if item in columns), None)
    if selected is None:
        raise ValueError(f"指数矩阵找不到列 {code}")
    series = pd.to_numeric(frame[selected], errors="coerce")
    series.index = pd.DatetimeIndex(pd.to_datetime(series.index)).normalize()
    return series.groupby(level=0).last().sort_index()


def _benchmark_level(
    monitor: Any,
    adapter: Any,
    domain_code: str,
    calendar: pd.DatetimeIndex,
) -> pd.Series:
    benchmark = monitor.domains.benchmark(domain_code)
    close_frame = adapter.get_matrix(
        benchmark.close_matrix,
        start=calendar.min().strftime("%Y-%m-%d"),
        end=calendar.max().strftime("%Y-%m-%d"),
        universe=list(benchmark.components),
        warn_stale=False,
    )
    if benchmark.kind == "official_index":
        return _select_column(close_frame, benchmark.components[0]).reindex(calendar).ffill()
    component_close = pd.DataFrame(
        {
            component: _select_column(close_frame, component).reindex(calendar).ffill()
            for component in benchmark.components
        },
        index=calendar,
    )
    weight_frame = adapter.get_matrix(
        benchmark.weight_matrix,
        start=calendar.min().strftime("%Y-%m-%d"),
        end=calendar.max().strftime("%Y-%m-%d"),
        universe=list(benchmark.components),
        warn_stale=False,
    )
    raw_weight = pd.DataFrame(
        {
            component: _select_column(weight_frame, component).reindex(calendar).ffill()
            for component in benchmark.components
        },
        index=calendar,
    ).shift(benchmark.weight_lag)
    weights = raw_weight.div(raw_weight.sum(axis=1), axis=0)
    returns = component_close.pct_change(fill_method=None)
    valid = returns.notna().all(axis=1) & raw_weight.notna().all(axis=1) & raw_weight.gt(0.0).all(axis=1)
    composite = (weights * returns).sum(axis=1).where(valid)
    composite.iloc[0] = 0.0
    if composite.isna().any():
        missing = ", ".join(date.strftime("%Y-%m-%d") for date in composite.index[composite.isna()][:5])
        raise ValueError(f"{domain_code} 组合基准缺值: {missing}")
    return (1.0 + composite).cumprod()


def _prepare_accounts(
    monitor: Any,
    adapter: Any,
    strategy_classes: Sequence[type],
    windows: Mapping[str, Mapping[str, Any]],
    market: VectorMarketData,
    eligible: pd.DataFrame,
    close_adj: pd.DataFrame,
) -> list[PreparedVectorAccount]:
    by_factor: dict[str, list[type]] = {}
    for strategy_cls in strategy_classes:
        by_factor.setdefault(str(strategy_cls.factor_code), []).append(strategy_cls)
    prepared: list[PreparedVectorAccount] = []
    for factor_code, factor_classes in sorted(by_factor.items()):
        score, stock_axis = monitor._load_factor_score(factor_code, market.calendar, market.symbols)
        grouped: dict[tuple[str, str], list[type]] = {}
        for strategy_cls in factor_classes:
            grouped.setdefault((strategy_cls.domain_code, strategy_cls.rebalance_frequency), []).append(strategy_cls)
        for (domain_code, frequency), cell_classes in sorted(grouped.items()):
            window = dict(windows[cell_classes[0].strategy_code])
            if any(dict(windows[item.strategy_code]) != window for item in cell_classes):
                raise ValueError(f"同 cell top/bottom 动态窗口不一致: {factor_code}/{domain_code}/{frequency}")
            start = pd.Timestamp(window["start_date"]).normalize()
            end = pd.Timestamp(window["end_date"]).normalize()
            cell_calendar = market.calendar[market.calendar <= end]
            cell_eligible = eligible.reindex(index=cell_calendar)
            params = dict(monitor.parameter_sets.resolve(monitor.PARAMETER_SET_ID))
            params["cell_start_date"] = start.strftime("%Y-%m-%d")
            target_maps, eligibility, holdings, cell_score, cell_stock_axis, schedule = monitor._build_factor_targets(
                factor_code,
                domain_code,
                frequency,
                cell_calendar,
                cell_eligible,
                params,
                prepared_score=score,
                prepared_stock_axis=stock_axis,
            )
            period_ic = monitor._build_period_ic(
                adapter,
                cell_calendar,
                cell_eligible,
                cell_score,
                cell_stock_axis,
                eligibility,
                schedule,
                prepared_close_adj=close_adj,
            )
            for strategy_cls in sorted(cell_classes, key=lambda item: item.strategy_code):
                side = strategy_cls.candidate_side
                prepared.append(
                    PreparedVectorAccount(
                        spec=VectorAccountSpec(
                            strategy_code=strategy_cls.strategy_code,
                            start_date=start,
                            end_date=end,
                            target_map=target_maps[side],
                            metadata={
                                "factor": factor_code,
                                "domain": domain_code,
                                "rebalance_frequency": frequency,
                                "candidate_side": side,
                            },
                        ),
                        strategy_cls=strategy_cls,
                        eligibility=eligibility,
                        sleeve_holdings=holdings.loc[
                            holdings["candidate_side"].eq(side)
                        ].reset_index(drop=True),
                        period_ic=period_ic,
                        watermark=window,
                    )
                )
    return prepared


def _benchmark_nav_for_account(level: pd.Series, dates: pd.DatetimeIndex) -> pd.Series:
    aligned = pd.to_numeric(level, errors="coerce").reindex(dates).ffill()
    if aligned.isna().any() or float(aligned.iloc[0]) <= 0.0:
        raise ValueError("基准无法对齐账户净值日期")
    return aligned / float(aligned.iloc[0])


def _write_account_artifacts(
    prepared: PreparedVectorAccount,
    result: VectorAccountResult,
    benchmark_level: pd.Series,
    output_dir: Path,
    *,
    input_sha256: str,
    elapsed_seconds: float,
) -> dict[str, Any]:
    from quant_core.strategy.nav_frame import NavFrame

    output_dir.mkdir(parents=True, exist_ok=True)
    nav = result.nav.astype(float)
    benchmark_nav = _benchmark_nav_for_account(benchmark_level, pd.DatetimeIndex(nav.index))
    frame = NavFrame(nav=nav, benchmark_nav=benchmark_nav)
    stats = frame.summary()
    turnover = result.traded_notional / INITIAL_CASH
    stats.update(
        {
            "annualized_returns": stats["annualized_return"],
            "total_returns": stats["cum_return"],
            "turnover": turnover,
            "trades": result.trade_count,
            "portfolio_rows": len(nav),
        }
    )
    nav_frame = pd.DataFrame(
        {
            "date": nav.index,
            "unit_net_value": nav.to_numpy(),
            "daily_return": nav.pct_change(fill_method=None).fillna(0.0).to_numpy(),
            "drawdown": (nav / nav.cummax() - 1.0).to_numpy(),
        }
    )
    nav_frame.to_csv(output_dir / "nav.csv", index=False)
    pd.DataFrame({"date": benchmark_nav.index, "benchmark_nav": benchmark_nav.to_numpy()}).to_csv(
        output_dir / "benchmark_nav.csv",
        index=False,
    )
    portfolio = pd.DataFrame(
        {
            "cash": result.cash,
            "total_value": nav * INITIAL_CASH,
            "market_value": result.market_value,
            "unit_net_value": nav,
            "units": INITIAL_CASH,
            "static_unit_net_value": nav.shift(1).fillna(1.0),
        }
    )
    portfolio.index.name = "date"
    portfolio.to_parquet(output_dir / "portfolio.parquet")
    result.final_positions.to_parquet(output_dir / "positions.parquet")
    result.trades.reindex(columns=TRADE_COLUMNS).to_csv(output_dir / "trades.csv", index=False)
    prepared.eligibility.to_parquet(output_dir / "eligibility.parquet", index=False)
    prepared.sleeve_holdings.to_parquet(output_dir / "sleeve_holdings.parquet", index=False)
    prepared.period_ic.to_parquet(output_dir / "period_ic.parquet", index=False)
    watermark_row = {
        "strategy_code": prepared.spec.strategy_code,
        **dict(prepared.spec.metadata),
        **dict(prepared.watermark),
    }
    pd.DataFrame([watermark_row]).to_parquet(output_dir / "backtest_watermark.parquet", index=False)
    summary = {
        "strategy_name": prepared.spec.strategy_code,
        "start_date": prepared.spec.start_date.strftime("%Y-%m-%d"),
        "end_date": prepared.spec.end_date.strftime("%Y-%m-%d"),
        "strategy_file": "strategy.py",
        "run_type": "BACKTEST",
        "starting_cash": f"STOCK:{INITIAL_CASH}",
        "STOCK": INITIAL_CASH,
        "total_value": result.final_total_value,
        "cash": result.final_cash,
        "total_returns": stats["cum_return"],
        "annualized_returns": stats["annualized_return"],
        "unit_net_value": float(nav.iloc[-1]),
        "units": INITIAL_CASH,
        "max_drawdown": abs(stats["max_drawdown"]),
        "turnover": turnover,
        "vector_engine": ENGINE_NAME,
        "vector_engine_version": ENGINE_VERSION,
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    pd.DataFrame([stats]).to_csv(output_dir / "statistic_all.csv", index=False)
    report = [
        f"# Backtest Report — {prepared.spec.strategy_code}",
        "",
        f"- 引擎: `{ENGINE_NAME}` `{ENGINE_VERSION}`",
        f"- 区间: {prepared.spec.start_date.date()} ~ {prepared.spec.end_date.date()}",
        "- 总体: ✅ PASS",
        "- A10: 正式批量入口已校验 RQAlpha 等价性审计",
        "",
        "## 核心指标",
        "",
        f"- 累计收益: {stats['cum_return']:.6f}",
        f"- Sharpe: {stats['sharpe']:.6f}",
        f"- 最大回撤: {stats['max_drawdown']:.6f}",
        f"- 成交笔数: {result.trade_count}",
    ]
    (output_dir / "BACKTEST_REPORT.md").write_text("\n".join(report), encoding="utf-8")
    audit = {
        "engine": ENGINE_NAME,
        "engine_version": ENGINE_VERSION,
        "strategy_code": prepared.spec.strategy_code,
        "input_sha256": input_sha256,
        "elapsed_seconds": elapsed_seconds,
        "positions_scope": "final",
        "trades_materialized": not result.trades.empty,
        "trade_count": result.trade_count,
    }
    (output_dir / "vector_engine_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return stats


def _economic_trade_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=["date", "order_book_id", "side", "last_quantity", "last_price"])
    out = frame.copy()
    out["date"] = pd.to_datetime(out["datetime"]).dt.normalize()
    out["last_quantity"] = pd.to_numeric(out["last_quantity"], errors="raise").astype(np.int64)
    out["last_price"] = pd.to_numeric(out["last_price"], errors="raise").round(4)
    return out.loc[:, ["date", "order_book_id", "side", "last_quantity", "last_price"]].sort_values(
        ["date", "order_book_id", "side", "last_quantity", "last_price"],
        kind="mergesort",
    ).reset_index(drop=True)


def _compare_reference(result: VectorAccountResult, reference_dir: Path) -> dict[str, Any]:
    reference_nav = pd.read_csv(reference_dir / "nav.csv", parse_dates=["date"]).set_index("date")
    reference_series = pd.to_numeric(reference_nav["unit_net_value"], errors="raise")
    reference_series.index = pd.DatetimeIndex(reference_series.index).normalize()
    date_match = reference_series.index.equals(pd.DatetimeIndex(result.nav.index))
    if date_match and len(reference_series):
        nav_delta = np.abs(reference_series.to_numpy() - result.nav.to_numpy())
        nav_error = float(np.max(nav_delta))
        first_nav_mismatch = next(
            (
                {
                    "date": reference_series.index[index].strftime("%Y-%m-%d"),
                    "reference": float(reference_series.iloc[index]),
                    "vector": float(result.nav.iloc[index]),
                    "abs_error": float(nav_delta[index]),
                }
                for index in np.flatnonzero(nav_delta > 1e-8)[:1]
            ),
            None,
        )
        first_nav_gate_breach = next(
            (
                {
                    "date": reference_series.index[index].strftime("%Y-%m-%d"),
                    "reference": float(reference_series.iloc[index]),
                    "vector": float(result.nav.iloc[index]),
                    "abs_error": float(nav_delta[index]),
                }
                for index in np.flatnonzero(nav_delta > NAV_GATE_TOLERANCE)[:1]
            ),
            None,
        )
    else:
        nav_error = math.inf
        first_nav_mismatch = None
        first_nav_gate_breach = None
    reference_trades = _economic_trade_frame(pd.read_csv(reference_dir / "trades.csv"))
    vector_trades = _economic_trade_frame(result.trades)
    trades_equal = reference_trades.equals(vector_trades)
    trade_keys = ["date", "order_book_id", "side", "last_quantity", "last_price"]
    reference_diff = reference_trades.copy()
    vector_diff = vector_trades.copy()
    reference_diff["occurrence"] = reference_diff.groupby(trade_keys, dropna=False).cumcount()
    vector_diff["occurrence"] = vector_diff.groupby(trade_keys, dropna=False).cumcount()
    trade_diff = reference_diff.merge(
        vector_diff,
        on=trade_keys + ["occurrence"],
        how="outer",
        indicator=True,
    )
    trade_diff = trade_diff.loc[trade_diff["_merge"].ne("both")].head(6).copy()
    if not trade_diff.empty:
        trade_diff["date"] = pd.to_datetime(trade_diff["date"]).dt.strftime("%Y-%m-%d")
    trade_diff_sample = trade_diff.drop(columns="occurrence").to_dict(orient="records")
    trade_core_keys = ["date", "order_book_id", "side", "last_quantity"]
    reference_core = reference_trades.loc[:, trade_core_keys].copy()
    vector_core = vector_trades.loc[:, trade_core_keys].copy()
    reference_core["occurrence"] = reference_core.groupby(trade_core_keys, dropna=False).cumcount()
    vector_core["occurrence"] = vector_core.groupby(trade_core_keys, dropna=False).cumcount()
    trade_core_diff = reference_core.merge(
        vector_core,
        on=trade_core_keys + ["occurrence"],
        how="outer",
        indicator=True,
    )
    trade_core_diff = trade_core_diff.loc[trade_core_diff["_merge"].ne("both")].head(10).copy()
    if not trade_core_diff.empty:
        trade_core_diff["date"] = pd.to_datetime(trade_core_diff["date"]).dt.strftime("%Y-%m-%d")
    trade_core_diff_sample = trade_core_diff.drop(columns="occurrence").to_dict(orient="records")
    reference_positions = pd.read_parquet(reference_dir / "positions.parquet")
    if not reference_positions.empty and isinstance(reference_positions.index, pd.DatetimeIndex):
        reference_positions = reference_positions.loc[reference_positions.index == reference_positions.index.max()]
    reference_qty = (
        reference_positions.groupby("order_book_id")["quantity"].last().astype(float).sort_index()
        if not reference_positions.empty
        else pd.Series(dtype=float)
    )
    vector_qty = (
        result.final_positions.groupby("order_book_id")["quantity"].last().astype(float).sort_index()
        if not result.final_positions.empty
        else pd.Series(dtype=float)
    )
    positions_equal = reference_qty.equals(vector_qty)
    position_diff = pd.concat(
        [reference_qty.rename("reference"), vector_qty.rename("vector")],
        axis=1,
    ).fillna(0.0)
    position_diff = position_diff.loc[~np.isclose(position_diff["reference"], position_diff["vector"])]
    return {
        "strategy_code": result.strategy_code,
        "date_match": date_match,
        "nav_max_abs_error": nav_error,
        "first_nav_mismatch": first_nav_mismatch,
        "first_nav_gate_breach": first_nav_gate_breach,
        "trades_equal": trades_equal,
        "reference_trade_count": len(reference_trades),
        "vector_trade_count": len(vector_trades),
        "trade_diff_sample": trade_diff_sample,
        "trade_core_equal": not trade_core_diff_sample,
        "trade_core_diff_sample": trade_core_diff_sample,
        "positions_equal": positions_equal,
        "position_diff_sample": position_diff.head(6).reset_index().to_dict(orient="records"),
        "status": "PASS" if date_match and nav_error <= NAV_GATE_TOLERANCE else "FAIL",
    }


def _chunks(values: Sequence[str], size: int) -> list[tuple[str, ...]]:
    return [tuple(values[index : index + size]) for index in range(0, len(values), size)]


def _selected_classes(monitor: Any, patterns: str | None) -> list[type]:
    classes = list(monitor.iter_cell_strategy_classes())
    if not patterns:
        return classes
    requested = [item.strip() for item in patterns.split(",") if item.strip()]
    selected = [
        strategy_cls
        for strategy_cls in classes
        if any(fnmatch.fnmatch(strategy_cls.strategy_code, pattern) for pattern in requested)
    ]
    if not selected:
        raise ValueError(f"--only 未匹配候选账户: {patterns}")
    return selected


def _run_workload(
    monitor: Any,
    strategy_classes: Sequence[type],
    *,
    chunk_factors: int,
    collect_trades: bool,
    output_round: Path | None = None,
    skip_existing: bool = False,
    reference_round: Path | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    from quant_core.data.matrix import MatrixAdapter

    adapter = MatrixAdapter(Path.cwd() / ".data" / "matrix")
    spec_path = Path(__file__).resolve().parents[1] / "SPEC.md"
    windows = monitor.resolve_strategy_backtest_windows(
        strategy_classes=strategy_classes,
        spec_path=spec_path,
    )
    by_domain: dict[str, list[type]] = {}
    for strategy_cls in strategy_classes:
        by_domain.setdefault(strategy_cls.domain_code, []).append(strategy_cls)
    summaries: list[dict[str, Any]] = []
    comparisons: list[dict[str, Any]] = []
    batches: list[dict[str, Any]] = []
    for domain_code, domain_classes in sorted(by_domain.items()):
        domain_end = max(pd.Timestamp(windows[item.strategy_code]["end_date"]) for item in domain_classes)
        market, eligible, close_adj = _load_domain_market(
            monitor,
            adapter,
            domain_code=domain_code,
            end_date=domain_end,
        )
        benchmark_level = _benchmark_level(monitor, adapter, domain_code, market.calendar)
        factors = sorted({str(item.factor_code) for item in domain_classes})
        for factor_chunk in _chunks(factors, chunk_factors):
            chunk_classes = [item for item in domain_classes if item.factor_code in factor_chunk]
            if output_round is not None and skip_existing:
                chunk_classes = [
                    item
                    for item in chunk_classes
                    if not (output_round / "strategies" / item.strategy_code / "summary.json").exists()
                ]
                if not chunk_classes:
                    continue
            prepared = _prepare_accounts(
                monitor,
                adapter,
                chunk_classes,
                windows,
                market,
                eligible,
                close_adj,
            )
            batch = run_vector_batch(
                [item.spec for item in prepared],
                market,
                collect_trades=collect_trades,
            )
            batch_record = {
                **batch.diagnostics,
                "domain": domain_code,
                "factors": list(factor_chunk),
                "elapsed_seconds": batch.elapsed_seconds,
                "input_sha256": batch.input_sha256,
            }
            batches.append(batch_record)
            print(
                f"[{domain_code}] factors={len(factor_chunk)} accounts={len(prepared)} "
                f"elapsed={batch.elapsed_seconds:.1f}s trades={batch.diagnostics['trade_count']}",
                flush=True,
            )
            for item in prepared:
                result = batch.accounts[item.spec.strategy_code]
                if reference_round is not None:
                    reference_dir = reference_round / "strategies" / item.spec.strategy_code
                    if not reference_dir.exists():
                        raise FileNotFoundError(f"缺少 RQAlpha 参考账户: {reference_dir}")
                    comparisons.append(_compare_reference(result, reference_dir))
                if output_round is not None:
                    stats = _write_account_artifacts(
                        item,
                        result,
                        benchmark_level,
                        output_round / "strategies" / item.spec.strategy_code,
                        input_sha256=batch.input_sha256,
                        elapsed_seconds=batch.elapsed_seconds,
                    )
                    summaries.append(
                        {
                            "strategy_code": item.spec.strategy_code,
                            "status": "PASS",
                            "start_date": item.spec.start_date.strftime("%Y-%m-%d"),
                            "end_date": item.spec.end_date.strftime("%Y-%m-%d"),
                            **stats,
                        }
                    )
    return summaries, comparisons, batches


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="factor_domain_monitor 专用批量向量回测")
    parser.add_argument("--self-check", action="store_true", help="只检查策略模块与引擎契约可加载")
    parser.add_argument("--mode", choices=("gate", "formal"), help="RQAlpha 等价性门控或正式批量")
    parser.add_argument("--only", help="逗号分隔的 strategy_code fnmatch；gate 必填")
    parser.add_argument("--reference-round", type=Path, help="gate 使用的 RQAlpha round")
    parser.add_argument("--round-dir", type=Path, help="formal 写入的目标 round")
    parser.add_argument("--gate-audit", type=Path, help="formal 必须读取的 PASS 门控审计")
    parser.add_argument("--audit-out", type=Path, help="审计 JSON 输出路径")
    parser.add_argument("--chunk-factors", type=int, default=16)
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument("--collect-trades", action="store_true")
    args = parser.parse_args(argv)
    if args.self_check:
        monitor = _load_monitor_module()
        classes = monitor.iter_cell_strategy_classes()
        payload = {
            "engine": ENGINE_NAME,
            "engine_version": ENGINE_VERSION,
            "candidate_accounts": len(classes),
            "expected_candidate_accounts": monitor.EXPECTED_CANDIDATE_ACCOUNTS,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if len(classes) == monitor.EXPECTED_CANDIDATE_ACCOUNTS else 2
    if args.mode is None:
        parser.error("必须指定 --mode gate|formal 或 --self-check")
    if args.chunk_factors < 1:
        parser.error("--chunk-factors 必须大于 0")
    monitor = _load_monitor_module()
    strategy_classes = _selected_classes(monitor, args.only)
    if args.mode == "gate":
        if not args.only or args.reference_round is None or args.audit_out is None:
            parser.error("gate 必须提供 --only、--reference-round、--audit-out")
        if not args.collect_trades:
            parser.error("gate 必须提供 --collect-trades 比较逐笔经济成交")
        _, comparisons, batches = _run_workload(
            monitor,
            strategy_classes,
            chunk_factors=args.chunk_factors,
            collect_trades=True,
            reference_round=args.reference_round.resolve(),
        )
        status = "PASS" if comparisons and all(item["status"] == "PASS" for item in comparisons) else "FAIL"
        audit = {
            "engine": ENGINE_NAME,
            "engine_version": ENGINE_VERSION,
            "status": status,
            "nav_tolerance": NAV_GATE_TOLERANCE,
            "hard_gate_dimensions": ["date_match", "nav_max_abs_error"],
            "diagnostic_dimensions": ["trades_equal", "trade_core_equal", "positions_equal"],
            "cases": comparisons,
            "batches": batches,
            "synthetic_regression": "tests/test_factor_domain_monitor_vectorized.py",
        }
        args.audit_out.parent.mkdir(parents=True, exist_ok=True)
        args.audit_out.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(audit, ensure_ascii=False, indent=2))
        return 0 if status == "PASS" else 3

    if args.round_dir is None or args.gate_audit is None:
        parser.error("formal 必须提供 --round-dir 与 --gate-audit")
    gate = json.loads(args.gate_audit.read_text(encoding="utf-8"))
    if gate.get("status") != "PASS" or gate.get("engine_version") != ENGINE_VERSION:
        raise RuntimeError("A10 RQAlpha 等价性门控未通过或引擎版本不匹配")
    round_dir = args.round_dir.resolve()
    round_dir.mkdir(parents=True, exist_ok=True)
    summaries, _, batches = _run_workload(
        monitor,
        strategy_classes,
        chunk_factors=args.chunk_factors,
        collect_trades=args.collect_trades,
        output_round=round_dir,
        skip_existing=args.skip_existing,
    )
    summary_path = round_dir / "strategies" / "_summary.csv"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(summaries).sort_values("strategy_code").to_csv(summary_path, index=False)
    audit = {
        "engine": ENGINE_NAME,
        "engine_version": ENGINE_VERSION,
        "status": "PASS",
        "candidate_accounts_written": len(summaries),
        "requested_accounts": len(strategy_classes),
        "gate_audit": str(args.gate_audit),
        "batches": batches,
    }
    audit_path = args.audit_out or (round_dir / "vector_engine_audit.json")
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(audit, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

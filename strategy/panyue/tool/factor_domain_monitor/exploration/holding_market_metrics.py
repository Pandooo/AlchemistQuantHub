"""按因子多头目标持仓聚合股票市场状态指标。

本模块只消费 round 已冻结的 ``sleeve_holdings``/``sleeve_nav`` 与 matrix，
不重跑股票账户，也不修改方向选择。目标持仓在 execution date 当日生效；没有
新目标时延续上一目标。股票因子缺值时按当日有效目标权重重新归一。
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from scipy import sparse

from quant_core.data.matrix import MatrixAdapter

LOGGER = logging.getLogger(__name__)

STOCK_CLOSE_ADJ_MATRIX = "ricequant_cn_eq_stock_quote_1d_close_adj"
STOCK_CLOSE_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"
STOCK_AMOUNT_MATRIX = "ricequant_cn_eq_stock_quote_1d_total_turnover"
STOCK_LIMIT_UP_MATRIX = "ricequant_cn_eq_stock_quote_1d_limit_up"
STOCK_LIMIT_DOWN_MATRIX = "ricequant_cn_eq_stock_quote_1d_limit_down"

HOLDING_METRIC_RETURN_BASIS = "selected_long_target_weighted_stock_market_state"
HOLDING_METRIC_HORIZONS = (5, 10, 20, 60, 120)
HOLDING_METRIC_MIN_PERIODS = {5: 5, 10: 8, 20: 15, 60: 45, 120: 100}


@dataclass(frozen=True)
class HoldingMetricDefinition:
    code: str
    input_kind: str
    direction: str
    description: str


HOLDING_METRIC_DEFINITIONS: tuple[HoldingMetricDefinition, ...] = (
    HoldingMetricDefinition(
        "holding_momentum_return",
        "holding_weighted_stock_adjusted_close_return",
        "higher",
        "股票 h 日后复权收盘收益的目标权重均值",
    ),
    HoldingMetricDefinition(
        "holding_nonlimit_reversal",
        "holding_weighted_stock_nonlimit_log_reversal",
        "higher",
        "剔除收盘触及涨跌停日后的 h 日对数收益和取负，再按目标权重聚合",
    ),
    HoldingMetricDefinition(
        "holding_return_volatility",
        "holding_weighted_stock_return_std",
        "lower",
        "股票 h 日日收益样本标准差的目标权重均值，不年化",
    ),
    HoldingMetricDefinition(
        "holding_amount_mean",
        "holding_weighted_stock_amount_mean",
        "higher",
        "股票 h 日平均成交额的目标权重均值",
    ),
    HoldingMetricDefinition(
        "holding_amount_floor",
        "holding_weighted_stock_amount_min",
        "higher",
        "股票 h 日最小成交额的目标权重均值",
    ),
    HoldingMetricDefinition(
        "holding_positive_breadth",
        "holding_weight_share_positive_horizon_return",
        "higher",
        "h 日收益严格为正的有效目标持仓权重占比",
    ),
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_panel(
    panel: pd.DataFrame,
    *,
    dates: pd.DatetimeIndex,
    symbols: Sequence[str],
) -> pd.DataFrame:
    frame = panel.copy()
    frame.index = pd.to_datetime(frame.index).normalize()
    if frame.index.duplicated().any():
        raise ValueError("市场 matrix 日期重复")
    frame.columns = frame.columns.astype(str)
    return frame.sort_index().reindex(index=dates, columns=list(symbols))


def build_stock_holding_feature_panels(
    *,
    close_adj: pd.DataFrame,
    close: pd.DataFrame,
    amount: pd.DataFrame,
    limit_up: pd.DataFrame,
    limit_down: pd.DataFrame,
    horizon: int,
    min_periods: int,
) -> dict[str, pd.DataFrame]:
    """按 standard 因子公式族构建一个周期的股票层日频指标。"""
    if horizon < 1:
        raise ValueError("holding metric horizon 必须 >= 1")
    if min_periods < 1 or min_periods > horizon:
        raise ValueError("holding metric min_periods 必须处于 [1, horizon]")
    frames = (close_adj, close, amount, limit_up, limit_down)
    reference_index = close_adj.index
    reference_columns = close_adj.columns
    if any(not frame.index.equals(reference_index) for frame in frames[1:]):
        raise ValueError("股票市场指标输入日期轴不一致")
    if any(not frame.columns.equals(reference_columns) for frame in frames[1:]):
        raise ValueError("股票市场指标输入证券轴不一致")

    numeric_amount = amount.apply(pd.to_numeric, errors="coerce")
    traded = numeric_amount.gt(0.0)
    traded_close_adj = close_adj.apply(pd.to_numeric, errors="coerce").where(traded)
    traded_close = close.apply(pd.to_numeric, errors="coerce").where(traded)
    numeric_limit_up = limit_up.apply(pd.to_numeric, errors="coerce")
    numeric_limit_down = limit_down.apply(pd.to_numeric, errors="coerce")

    close_observations = traded_close_adj.notna().rolling(horizon).sum()
    momentum = traded_close_adj.pct_change(horizon, fill_method=None).where(
        close_observations.ge(min_periods)
    )
    daily_return = traded_close_adj.pct_change(fill_method=None)
    volatility = daily_return.rolling(horizon, min_periods=min_periods).std(ddof=1)

    valid_raw_close = traded_close.notna()
    limit_hit = (
        valid_raw_close
        & numeric_limit_up.gt(0.0)
        & traded_close.sub(numeric_limit_up).abs().le(1e-6)
    ) | (
        valid_raw_close
        & numeric_limit_down.gt(0.0)
        & traded_close.sub(numeric_limit_down).abs().le(1e-6)
    )
    nonlimit_log_return = np.log(traded_close_adj.where(traded_close_adj.gt(0.0))).diff().mask(limit_hit)
    reversal = nonlimit_log_return.rolling(horizon, min_periods=min_periods).sum().mul(-1.0)

    amount_mean = numeric_amount.rolling(horizon, min_periods=min_periods).mean()
    amount_floor = numeric_amount.rolling(horizon, min_periods=min_periods).min()
    positive_breadth = momentum.gt(0.0).astype(float).where(momentum.notna())
    return {
        "holding_momentum_return": momentum,
        "holding_nonlimit_reversal": reversal,
        "holding_return_volatility": volatility,
        "holding_amount_mean": amount_mean,
        "holding_amount_floor": amount_floor,
        "holding_positive_breadth": positive_breadth,
    }


def aggregate_sparse_target_features(
    weights: sparse.csr_matrix,
    feature_values: np.ndarray,
) -> np.ndarray:
    """将 symbol×feature 数组按 cell×symbol 目标权重聚合。"""
    if feature_values.ndim != 2:
        raise ValueError("feature_values 必须是 symbol×feature 二维数组")
    if weights.shape[1] != feature_values.shape[0]:
        raise ValueError("目标权重证券轴与股票指标证券轴不一致")
    valid = np.isfinite(feature_values)
    numerator = weights @ np.where(valid, feature_values, 0.0)
    denominator = weights @ valid.astype(np.float32)
    with np.errstate(divide="ignore", invalid="ignore"):
        result = np.asarray(numerator) / np.asarray(denominator)
    result[np.asarray(denominator) <= 0.0] = np.nan
    return result


def _cell_axes(direction: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray, list[str], list[str], list[str]]:
    required = {
        "factor",
        "domain",
        "rebalance_frequency",
        "selected_long_side",
    }
    missing = required.difference(direction.columns)
    if missing:
        raise KeyError(f"direction_selection 缺列: {sorted(missing)}")
    cells = direction.loc[:, sorted(required)].copy()
    cells = cells.sort_values(["factor", "domain", "rebalance_frequency"]).reset_index(drop=True)
    if cells.duplicated(["factor", "domain", "rebalance_frequency"]).any():
        raise ValueError("direction_selection cell 重复")
    factors = sorted(cells["factor"].astype(str).unique())
    domains = sorted(cells["domain"].astype(str).unique())
    frequencies = sorted(cells["rebalance_frequency"].astype(str).unique())
    factor_pos = {value: index for index, value in enumerate(factors)}
    domain_pos = {value: index for index, value in enumerate(domains)}
    frequency_pos = {value: index for index, value in enumerate(frequencies)}
    lookup = np.full((len(factors), len(domains), len(frequencies)), -1, dtype=np.int32)
    for cell_id, row in enumerate(cells.itertuples(index=False)):
        lookup[
            factor_pos[str(row.factor)],
            domain_pos[str(row.domain)],
            frequency_pos[str(row.rebalance_frequency)],
        ] = cell_id
    return cells, lookup, factors, domains, frequencies


def _arrow_indices(values: pa.Array, labels: Sequence[str], *, field: str) -> np.ndarray:
    indices = pc.index_in(values, value_set=pa.array(list(labels), type=pa.string()))
    result = indices.to_numpy(zero_copy_only=False).astype(np.int32, copy=False)
    if np.any(result < 0):
        unknown = pc.unique(pc.filter(values, pc.less(indices, 0))).to_pylist()[:5]
        raise ValueError(f"{field} 出现未注册值: {unknown}")
    return result


def _batch_cell_ids(
    batch: pa.RecordBatch,
    *,
    lookup: np.ndarray,
    factors: Sequence[str],
    domains: Sequence[str],
    frequencies: Sequence[str],
) -> np.ndarray:
    factor_idx = _arrow_indices(batch.column("factor"), factors, field="factor")
    domain_idx = _arrow_indices(batch.column("domain"), domains, field="domain")
    frequency_idx = _arrow_indices(
        batch.column("rebalance_frequency"), frequencies, field="rebalance_frequency"
    )
    result = lookup[factor_idx, domain_idx, frequency_idx]
    if np.any(result < 0):
        raise ValueError("round 产物出现 direction_selection 未注册 cell")
    return result


def _datetime_positions(values: pa.Array, dates: pd.DatetimeIndex, *, field: str) -> np.ndarray:
    date_values = dates.to_numpy(dtype="datetime64[ns]")
    observed = values.to_numpy(zero_copy_only=False).astype("datetime64[ns]")
    positions = np.searchsorted(date_values, observed).astype(np.int32)
    valid = positions < len(date_values)
    if valid.any():
        valid[valid] &= date_values[positions[valid]] == observed[valid]
    if not valid.all():
        raise ValueError(f"{field} 含不在 sleeve 日期轴内的日期")
    return positions


def _load_cell_date_mask(
    path: Path,
    *,
    dates: pd.DatetimeIndex,
    lookup: np.ndarray,
    factors: Sequence[str],
    domains: Sequence[str],
    frequencies: Sequence[str],
) -> np.ndarray:
    cell_count = int((lookup >= 0).sum())
    mask = np.zeros((len(dates), cell_count), dtype=bool)
    parquet = pq.ParquetFile(path)
    for batch in parquet.iter_batches(
        batch_size=500_000,
        columns=["date", "factor", "domain", "rebalance_frequency"],
    ):
        date_idx = _datetime_positions(batch.column("date"), dates, field="sleeve_nav.date")
        cell_idx = _batch_cell_ids(
            batch,
            lookup=lookup,
            factors=factors,
            domains=domains,
            frequencies=frequencies,
        )
        mask[date_idx, cell_idx] = True
    return mask


def _holding_symbols(path: Path) -> list[str]:
    symbols: set[str] = set()
    parquet = pq.ParquetFile(path)
    for batch in parquet.iter_batches(batch_size=1_000_000, columns=["symbol"]):
        symbols.update(str(value) for value in pc.unique(batch.column("symbol")).to_pylist())
    return sorted(symbols)


HoldingUpdate = tuple[np.ndarray, np.ndarray, np.ndarray]


def _load_holding_updates(
    path: Path,
    *,
    dates: pd.DatetimeIndex,
    symbols: Sequence[str],
    lookup: np.ndarray,
    factors: Sequence[str],
    domains: Sequence[str],
    frequencies: Sequence[str],
) -> dict[int, list[HoldingUpdate]]:
    updates: dict[int, list[HoldingUpdate]] = {}
    parquet = pq.ParquetFile(path)
    symbol_values = pa.array(list(symbols), type=pa.string())
    columns = [
        "execution_date",
        "factor",
        "domain",
        "rebalance_frequency",
        "symbol",
        "weight",
    ]
    for batch in parquet.iter_batches(batch_size=500_000, columns=columns):
        date_idx = _datetime_positions(
            batch.column("execution_date"), dates, field="sleeve_holdings.execution_date"
        )
        cell_idx = _batch_cell_ids(
            batch,
            lookup=lookup,
            factors=factors,
            domains=domains,
            frequencies=frequencies,
        )
        symbol_idx_arrow = pc.index_in(batch.column("symbol"), value_set=symbol_values)
        symbol_idx = symbol_idx_arrow.to_numpy(zero_copy_only=False).astype(np.int32, copy=False)
        if np.any(symbol_idx < 0):
            raise ValueError("sleeve_holdings 出现未注册证券")
        weights = batch.column("weight").to_numpy(zero_copy_only=False).astype(np.float32, copy=False)
        valid = np.isfinite(weights) & (weights > 0.0)
        if not valid.all():
            date_idx = date_idx[valid]
            cell_idx = cell_idx[valid]
            symbol_idx = symbol_idx[valid]
            weights = weights[valid]
        for position in np.unique(date_idx):
            selected = date_idx == position
            updates.setdefault(int(position), []).append(
                (cell_idx[selected].copy(), symbol_idx[selected].copy(), weights[selected].copy())
            )
    return updates


def _apply_updates(
    current: list[tuple[np.ndarray, np.ndarray] | None],
    parts: Sequence[HoldingUpdate],
) -> None:
    cell_idx = np.concatenate([part[0] for part in parts])
    symbol_idx = np.concatenate([part[1] for part in parts])
    weights = np.concatenate([part[2] for part in parts])
    order = np.lexsort((symbol_idx, cell_idx))
    cell_idx = cell_idx[order]
    symbol_idx = symbol_idx[order]
    weights = weights[order]
    boundaries = np.flatnonzero(np.r_[True, cell_idx[1:] != cell_idx[:-1], True])
    for start, stop in zip(boundaries[:-1], boundaries[1:], strict=True):
        cell = int(cell_idx[start])
        symbols = symbol_idx[start:stop]
        target_weights = weights[start:stop]
        total = float(target_weights.sum())
        if not math.isfinite(total) or total <= 0.0:
            raise ValueError(f"cell={cell} 目标权重和非法: {total}")
        current[cell] = (symbols, target_weights / total)


def _current_weight_matrix(
    current: Sequence[tuple[np.ndarray, np.ndarray] | None],
    *,
    symbol_count: int,
) -> sparse.csr_matrix:
    row_parts: list[np.ndarray] = []
    column_parts: list[np.ndarray] = []
    weight_parts: list[np.ndarray] = []
    for cell_id, target in enumerate(current):
        if target is None:
            continue
        symbols, weights = target
        row_parts.append(np.full(len(symbols), cell_id, dtype=np.int32))
        column_parts.append(symbols)
        weight_parts.append(weights)
    if not row_parts:
        return sparse.csr_matrix((len(current), symbol_count), dtype=np.float32)
    return sparse.csr_matrix(
        (
            np.concatenate(weight_parts),
            (np.concatenate(row_parts), np.concatenate(column_parts)),
        ),
        shape=(len(current), symbol_count),
        dtype=np.float32,
    )


def _load_market_features(
    adapter: MatrixAdapter,
    *,
    output_dates: pd.DatetimeIndex,
    symbols: Sequence[str],
    horizons: Sequence[int],
) -> tuple[np.ndarray, list[tuple[str, int]], dict[str, Any]]:
    warmup_start = (output_dates.min() - pd.DateOffset(days=400)).strftime("%Y-%m-%d")
    end_date = output_dates.max().strftime("%Y-%m-%d")
    close_adj_raw = adapter.load_panel(
        STOCK_CLOSE_ADJ_MATRIX, start=warmup_start, end=end_date, universe=list(symbols)
    )
    market_dates = pd.DatetimeIndex(pd.to_datetime(close_adj_raw.index).normalize()).sort_values().unique()
    panels = {
        "close_adj": _normalize_panel(close_adj_raw, dates=market_dates, symbols=symbols),
        "close": _normalize_panel(
            adapter.load_panel(STOCK_CLOSE_MATRIX, start=warmup_start, end=end_date, universe=list(symbols)),
            dates=market_dates,
            symbols=symbols,
        ),
        "amount": _normalize_panel(
            adapter.load_panel(STOCK_AMOUNT_MATRIX, start=warmup_start, end=end_date, universe=list(symbols)),
            dates=market_dates,
            symbols=symbols,
        ),
        "limit_up": _normalize_panel(
            adapter.load_panel(STOCK_LIMIT_UP_MATRIX, start=warmup_start, end=end_date, universe=list(symbols)),
            dates=market_dates,
            symbols=symbols,
        ),
        "limit_down": _normalize_panel(
            adapter.load_panel(STOCK_LIMIT_DOWN_MATRIX, start=warmup_start, end=end_date, universe=list(symbols)),
            dates=market_dates,
            symbols=symbols,
        ),
    }
    if not output_dates.isin(market_dates).all():
        missing = output_dates[~output_dates.isin(market_dates)]
        raise ValueError(f"股票市场 matrix 缺少 sleeve 交易日: {missing[:5].tolist()}")

    feature_parts: list[np.ndarray] = []
    pairs: list[tuple[str, int]] = []
    definitions = {item.code for item in HOLDING_METRIC_DEFINITIONS}
    for horizon in horizons:
        min_periods = HOLDING_METRIC_MIN_PERIODS[int(horizon)]
        feature_panels = build_stock_holding_feature_panels(
            **panels,
            horizon=int(horizon),
            min_periods=min_periods,
        )
        if set(feature_panels) != definitions:
            raise AssertionError("股票市场指标公式与注册项不一致")
        for definition in HOLDING_METRIC_DEFINITIONS:
            pairs.append((definition.code, int(horizon)))
            feature_parts.append(
                feature_panels[definition.code]
                .reindex(output_dates)
                .to_numpy(dtype=np.float32, copy=True)
            )
    features = np.stack(feature_parts, axis=0)
    audit = {
        "warmup_start": warmup_start,
        "market_start": str(market_dates.min().date()),
        "market_end": str(market_dates.max().date()),
        "symbol_count": len(symbols),
        "matrix_names": [
            STOCK_CLOSE_ADJ_MATRIX,
            STOCK_CLOSE_MATRIX,
            STOCK_AMOUNT_MATRIX,
            STOCK_LIMIT_UP_MATRIX,
            STOCK_LIMIT_DOWN_MATRIX,
        ],
    }
    return features, pairs, audit


def _aggregate_all_dates(
    *,
    features: np.ndarray,
    updates: dict[int, list[HoldingUpdate]],
    cell_date_mask: np.ndarray,
    symbol_count: int,
    output_path: Path,
) -> np.memmap:
    metric_count, date_count, feature_symbol_count = features.shape
    if feature_symbol_count != symbol_count:
        raise ValueError("feature symbol_count 不一致")
    cell_count = cell_date_mask.shape[1]
    values = np.memmap(
        output_path,
        mode="w+",
        dtype="float32",
        shape=(date_count, cell_count, metric_count),
    )
    values[:] = np.nan
    current: list[tuple[np.ndarray, np.ndarray] | None] = [None] * cell_count
    update_dates = sorted(updates)
    for update_number, start in enumerate(update_dates):
        _apply_updates(current, updates[start])
        stop = update_dates[update_number + 1] if update_number + 1 < len(update_dates) else date_count
        if stop <= start:
            continue
        weights = _current_weight_matrix(current, symbol_count=symbol_count)
        block = features[:, start:stop, :]
        flat = block.transpose(2, 1, 0).reshape(symbol_count, -1)
        aggregated = aggregate_sparse_target_features(weights, flat)
        aggregated = aggregated.reshape(cell_count, stop - start, metric_count).transpose(1, 0, 2)
        aggregated = np.where(cell_date_mask[start:stop, :, None], aggregated, np.nan)
        values[start:stop] = aggregated.astype(np.float32, copy=False)
        if update_number % 50 == 0 or update_number + 1 == len(update_dates):
            LOGGER.info(
                "持仓指标聚合进度 update=%s/%s date_rows=%s/%s",
                update_number + 1,
                len(update_dates),
                stop,
                date_count,
            )
    values.flush()
    return values


def _write_metric_cube(
    path: Path,
    *,
    cells: pd.DataFrame,
    dates: pd.DatetimeIndex,
    cell_date_mask: np.ndarray,
    values: np.memmap,
    metric_pairs: Sequence[tuple[str, int]],
) -> tuple[int, dict[str, int]]:
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.unlink(missing_ok=True)
    writer: pq.ParquetWriter | None = None
    row_count = 0
    valid_counts = {code: 0 for code, _ in metric_pairs}
    try:
        for cell_id, cell in enumerate(cells.itertuples(index=False)):
            mask = cell_date_mask[:, cell_id]
            cell_dates = dates[mask]
            cell_values = np.asarray(values[mask, cell_id, :])
            observations = len(cell_dates)
            if observations == 0:
                continue
            pair_count = len(metric_pairs)
            flat_values = cell_values.T.reshape(-1).astype(float, copy=False)
            metric_codes = [code for code, _ in metric_pairs]
            horizons = [horizon for _, horizon in metric_pairs]
            frame = pd.DataFrame(
                {
                    "date": np.tile(cell_dates.to_numpy(dtype="datetime64[ns]"), pair_count),
                    "factor": str(cell.factor),
                    "domain": str(cell.domain),
                    "rebalance_frequency": str(cell.rebalance_frequency),
                    "selected_side": str(cell.selected_long_side),
                    "horizon": np.repeat(np.asarray(horizons, dtype=np.int16), observations),
                    "metric": np.repeat(np.asarray(metric_codes, dtype=object), observations),
                    "return_basis": HOLDING_METRIC_RETURN_BASIS,
                    "value": flat_values,
                }
            )
            table = pa.Table.from_pandas(frame, preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(
                    temp_path,
                    table.schema,
                    compression="zstd",
                    use_dictionary=True,
                )
            writer.write_table(table, row_group_size=len(table))
            row_count += len(frame)
            for pair_index, code in enumerate(metric_codes):
                valid_counts[code] += int(np.isfinite(cell_values[:, pair_index]).sum())
            if cell_id % 250 == 0 or cell_id + 1 == len(cells):
                LOGGER.info(
                    "持仓指标落盘进度 cell=%s/%s rows=%s",
                    cell_id + 1,
                    len(cells),
                    row_count,
                )
    finally:
        if writer is not None:
            writer.close()
    if writer is None or not temp_path.exists():
        raise RuntimeError("holding market metric cube 未写出")
    temp_path.replace(path)
    return row_count, valid_counts


def build_holding_market_metric_artifact(
    round_dir: str | Path,
    *,
    adapter: MatrixAdapter | None = None,
    horizons: Sequence[int] = HOLDING_METRIC_HORIZONS,
) -> dict[str, Any]:
    """从既有 round 目标持仓增量构建 daily_holdings 指标长表。"""
    round_path = Path(round_dir)
    results_dir = round_path / "results"
    source_paths = {
        "direction_selection": results_dir / "direction_selection.parquet",
        "sleeve_holdings": results_dir / "sleeve_holdings.parquet",
        "sleeve_nav": results_dir / "sleeve_nav.parquet",
    }
    missing = [str(path) for path in source_paths.values() if not path.exists()]
    if missing:
        raise FileNotFoundError(f"持仓市场指标缺少源产物: {missing}")
    normalized_horizons = tuple(int(value) for value in horizons)
    if normalized_horizons != HOLDING_METRIC_HORIZONS:
        raise ValueError(f"holding metric horizons 必须固定为 {HOLDING_METRIC_HORIZONS}")

    direction = pd.read_parquet(source_paths["direction_selection"])
    cells, lookup, factors, domains, frequencies = _cell_axes(direction)
    LOGGER.info("持仓指标开始 round=%s cells=%s", round_path.name, len(cells))
    nav_dates = pd.read_parquet(source_paths["sleeve_nav"], columns=["date"])
    dates = pd.DatetimeIndex(pd.to_datetime(nav_dates["date"]).dt.normalize().unique()).sort_values()
    cell_date_mask = _load_cell_date_mask(
        source_paths["sleeve_nav"],
        dates=dates,
        lookup=lookup,
        factors=factors,
        domains=domains,
        frequencies=frequencies,
    )
    symbols = _holding_symbols(source_paths["sleeve_holdings"])
    LOGGER.info("持仓证券轴完成 symbols=%s dates=%s", len(symbols), len(dates))
    updates = _load_holding_updates(
        source_paths["sleeve_holdings"],
        dates=dates,
        symbols=symbols,
        lookup=lookup,
        factors=factors,
        domains=domains,
        frequencies=frequencies,
    )
    LOGGER.info("目标持仓更新表完成 execution_dates=%s", len(updates))
    matrix_adapter = adapter or MatrixAdapter()
    features, metric_pairs, market_audit = _load_market_features(
        matrix_adapter,
        output_dates=dates,
        symbols=symbols,
        horizons=normalized_horizons,
    )
    LOGGER.info("股票层市场指标完成 feature_pairs=%s", len(metric_pairs))

    output_path = results_dir / "holding_market_metric_cube.parquet"
    with tempfile.TemporaryDirectory(prefix="fdm_holding_metrics_") as temp_dir:
        values = _aggregate_all_dates(
            features=features,
            updates=updates,
            cell_date_mask=cell_date_mask,
            symbol_count=len(symbols),
            output_path=Path(temp_dir) / "values.f32",
        )
        row_count, valid_counts = _write_metric_cube(
            output_path,
            cells=cells,
            dates=dates,
            cell_date_mask=cell_date_mask,
            values=values,
            metric_pairs=metric_pairs,
        )
        del values
    LOGGER.info("持仓市场指标完成 rows=%s artifact=%s", row_count, output_path)

    manifest = {
        "schema_version": "1.0.0",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source_round": round_path.name,
        "holding_semantics": "latest_selected_long_target_effective_on_execution_date",
        "actual_fill_semantics": "not_used_stock_backtest_nav_retains_execution_constraints",
        "missing_stock_policy": "renormalize_valid_target_weight_no_coverage_gate",
        "return_basis": HOLDING_METRIC_RETURN_BASIS,
        "horizons": list(normalized_horizons),
        "minimum_periods": {
            str(key): int(value) for key, value in HOLDING_METRIC_MIN_PERIODS.items()
        },
        "metrics": [
            {
                "code": item.code,
                "input_kind": item.input_kind,
                "direction": item.direction,
                "description": item.description,
            }
            for item in HOLDING_METRIC_DEFINITIONS
        ],
        "source_sha256": {name: _sha256(path) for name, path in source_paths.items()},
        "market": market_audit,
        "cell_count": len(cells),
        "date_start": str(dates.min().date()),
        "date_end": str(dates.max().date()),
        "date_count": len(dates),
        "execution_update_dates": len(updates),
        "row_count": int(row_count),
        "valid_rows_by_metric": valid_counts,
        "artifact": output_path.name,
        "artifact_sha256": _sha256(output_path),
    }
    manifest_path = results_dir / "holding_market_metrics_manifest.json"
    manifest_tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    manifest_tmp.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    manifest_tmp.replace(manifest_path)
    return manifest

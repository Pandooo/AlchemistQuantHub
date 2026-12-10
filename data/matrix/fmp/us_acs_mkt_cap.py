"""FMP us_acs_mkt_cap — 美股日度历史市值 source-normalized matrix。

raw: .data/raw/fmp/us_acs_mkt_cap/{year}.parquet
产出: fmp_us_acs_mkt_cap_1d_market_cap
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.raw_loader import MatrixBuildError

_CLOSE_MATRIX = "fmp_us_acs_eod_1d_close"
_MARKET_CAP_MATRIX = "fmp_us_acs_mkt_cap_1d_market_cap"
_NOMINAL_CLOSE_MATRIX = "fmp_us_acs_eod_nominal_1d_close"
_NOMINAL_VOLUME_MATRIX = "fmp_us_acs_eod_nominal_1d_volume"

SHARE_SEGMENT_LOG10_JUMP = 0.02
MAX_OBSERVATION_GAP_DAYS = 10
MAX_REPAIR_ISLAND_SEGMENTS = 3
MAX_ANCHOR_RATIO = 1.5
MAX_POWER_RESIDUAL = 0.08
MAX_CORRECTED_REFERENCE_RATIO = 1.35
MIN_CROSS_SECTION_SIZE = 200
HARD_EXTREME_Q95_MULTIPLE = 128.0
ILLIQUID_EXTREME_Q95_MULTIPLE = 16.0
MIN_DOLLAR_TURNOVER = 1e-5
SEGMENT_QUARANTINE_FRACTION = 0.25


@dataclass(frozen=True)
class MarketCapRepairResult:
    """修复值与逐区间审计记录。"""

    frame: pd.DataFrame
    repairs: tuple[dict[str, Any], ...]
    quarantines: tuple[dict[str, Any], ...]
    invalid_input_rows: int
    direct_quarantine_rows: int
    final_quarantine_rows: int


@dataclass(frozen=True)
class _ShareSegment:
    positions: np.ndarray
    level: float
    run_id: int


def _biz_dates(index: pd.Index) -> pd.DatetimeIndex:
    if isinstance(index, pd.MultiIndex):
        return pd.DatetimeIndex(index.get_level_values(-1))
    return pd.DatetimeIndex(index)


def _share_segments(shares: pd.Series) -> list[_ShareSegment]:
    """按股本水平和长缺口分段；长缺口两侧绝不互作修复锚点。"""

    values = shares.to_numpy(dtype="float64", na_value=np.nan)
    valid_positions = np.flatnonzero(np.isfinite(values) & (values > 0))
    if not len(valid_positions):
        return []
    observed = values[valid_positions]
    dates = _biz_dates(shares.index).to_numpy(dtype="datetime64[D]")[valid_positions]
    log_jump = np.zeros(len(observed), dtype=bool)
    long_gap = np.zeros(len(observed), dtype=bool)
    if len(observed) > 1:
        log_jump[1:] = np.abs(np.diff(np.log10(observed))) > SHARE_SEGMENT_LOG10_JUMP
        long_gap[1:] = np.diff(dates).astype("timedelta64[D]").astype(int) > MAX_OBSERVATION_GAP_DAYS
    segment_starts = np.flatnonzero(log_jump | long_gap)
    segment_starts = segment_starts[segment_starts > 0]
    local_groups = np.split(np.arange(len(observed)), segment_starts)
    run_ids = np.cumsum(long_gap)
    return [
        _ShareSegment(
            positions=valid_positions[group],
            level=float(np.median(observed[group])),
            run_id=int(run_ids[group[0]]),
        )
        for group in local_groups
        if len(group)
    ]


def repair_symbol_decimal_scale_islands(
    market_cap: pd.Series,
    split_adjusted_close: pd.Series,
) -> tuple[pd.Series, tuple[dict[str, Any], ...]]:
    """仅修复被两侧一致股本锚定的 10^k 错位岛；其余值不猜。"""

    cap = pd.to_numeric(market_cap, errors="coerce").astype("float64")
    close = pd.to_numeric(split_adjusted_close, errors="coerce").astype("float64")
    valid = np.isfinite(cap) & cap.gt(0) & np.isfinite(close) & close.gt(0)
    repaired = cap.where(valid)
    shares = cap.div(close).where(valid)
    segments = _share_segments(shares)
    if len(segments) < 3:
        return repaired, ()

    records: list[dict[str, Any]] = []
    claimed: set[int] = set()
    dates = _biz_dates(repaired.index)
    for width in range(1, MAX_REPAIR_ISLAND_SEGMENTS + 1):
        for first in range(1, len(segments) - width):
            last = first + width - 1
            involved = range(first - 1, last + 2)
            if any(index in claimed for index in range(first, last + 1)):
                continue
            if len({segments[index].run_id for index in involved}) != 1:
                continue
            left = segments[first - 1].level
            right = segments[last + 1].level
            if left <= 0 or right <= 0:
                continue
            anchor_ratio = max(left, right) / min(left, right)
            if anchor_ratio > MAX_ANCHOR_RATIO:
                continue
            reference = float(np.sqrt(left * right))
            candidates: list[tuple[int, float, float]] = []
            for index in range(first, last + 1):
                log_ratio = float(np.log10(segments[index].level / reference))
                power = int(np.rint(log_ratio))
                residual = abs(log_ratio - power)
                multiplier = 10.0 ** (-power)
                corrected = segments[index].level * multiplier
                if (
                    power == 0
                    or abs(power) > 9
                    or residual > MAX_POWER_RESIDUAL
                    or not (
                        reference / MAX_CORRECTED_REFERENCE_RATIO
                        <= corrected
                        <= reference * MAX_CORRECTED_REFERENCE_RATIO
                    )
                ):
                    candidates = []
                    break
                candidates.append((power, residual, multiplier))
            if not candidates:
                continue
            for offset, index in enumerate(range(first, last + 1)):
                power, residual, multiplier = candidates[offset]
                positions = segments[index].positions
                repaired.iloc[positions] = repaired.iloc[positions] * multiplier
                records.append(
                    {
                        "start": pd.Timestamp(dates[positions[0]]),
                        "end": pd.Timestamp(dates[positions[-1]]),
                        "rows": int(len(positions)),
                        "raw_shares_level": float(segments[index].level),
                        "reference_shares_level": reference,
                        "decimal_power": power,
                        "multiplier": multiplier,
                        "power_residual": residual,
                        "anchor_ratio": anchor_ratio,
                    }
                )
                claimed.add(index)
    return repaired, tuple(records)


def _assert_repair_input(name: str, frame: pd.DataFrame) -> None:
    if not isinstance(frame.index, pd.MultiIndex) or frame.index.nlevels != 2:
        raise MatrixBuildError(f"{name} 必须是双 index matrix")
    ann_dates = pd.DatetimeIndex(frame.index.get_level_values("ann_date"))
    biz_dates = pd.DatetimeIndex(frame.index.get_level_values("biz_date"))
    if not ann_dates.equals(biz_dates) or biz_dates.has_duplicates:
        raise MatrixBuildError(f"{name} 必须满足 ann_date==biz_date 且日期唯一")
    if frame.columns.has_duplicates:
        raise MatrixBuildError(f"{name} 含重复 symbol 列")


def build_repaired_market_cap_view(
    market_cap: pd.DataFrame,
    split_adjusted_close: pd.DataFrame,
    nominal_close: pd.DataFrame,
    actual_volume: pd.DataFrame,
) -> MarketCapRepairResult:
    """构造保守修复市值：高置信十进制纠偏，无法证明的极端分段隔离。"""

    if not isinstance(market_cap.index, pd.MultiIndex) or market_cap.index.nlevels != 2:
        raise MatrixBuildError(f"{_MARKET_CAP_MATRIX} 必须是双 index matrix")
    if market_cap.columns.has_duplicates:
        raise MatrixBuildError(f"{_MARKET_CAP_MATRIX} 含重复 symbol 列")
    for name, frame in (
        (_CLOSE_MATRIX, split_adjusted_close),
        (_NOMINAL_CLOSE_MATRIX, nominal_close),
        (_NOMINAL_VOLUME_MATRIX, actual_volume),
    ):
        _assert_repair_input(name, frame)

    symbols = market_cap.columns
    close = split_adjusted_close.reindex(index=market_cap.index, columns=symbols)
    nominal = nominal_close.reindex(index=market_cap.index, columns=symbols)
    volume = actual_volume.reindex(index=market_cap.index, columns=symbols)
    clean = pd.DataFrame(index=market_cap.index, columns=symbols, dtype="float32")
    repair_records: list[dict[str, Any]] = []
    invalid_input_rows = 0
    for symbol in symbols:
        cap_series = market_cap[symbol]
        close_series = close[symbol]
        valid = (
            np.isfinite(cap_series)
            & cap_series.gt(0)
            & np.isfinite(close_series)
            & close_series.gt(0)
        )
        invalid_input_rows += int(cap_series.notna().sum() - valid.sum())
        repaired, records = repair_symbol_decimal_scale_islands(cap_series, close_series)
        clean[symbol] = repaired.astype("float32")
        repair_records.extend({"symbol": str(symbol), **record} for record in records)

    values = clean.to_numpy(dtype="float64", copy=True)
    nominal_values = nominal.to_numpy(dtype="float64", copy=False)
    volume_values = volume.to_numpy(dtype="float64", copy=False)
    direct_quarantine = np.zeros(values.shape, dtype=bool)
    for row_index in range(len(clean)):
        row = values[row_index]
        finite = row[np.isfinite(row) & (row > 0)]
        if len(finite) < MIN_CROSS_SECTION_SIZE:
            continue
        q95 = float(np.quantile(finite, 0.95))
        valid = np.isfinite(row) & (row > 0)
        hard = valid & (row > HARD_EXTREME_Q95_MULTIPLE * q95)
        dollar_turnover = np.full(row.shape, np.nan, dtype="float64")
        np.divide(
            nominal_values[row_index] * volume_values[row_index],
            row,
            out=dollar_turnover,
            where=valid,
        )
        illiquid_extreme = (
            valid
            & (row > ILLIQUID_EXTREME_Q95_MULTIPLE * q95)
            & np.isfinite(dollar_turnover)
            & (dollar_turnover < MIN_DOLLAR_TURNOVER)
        )
        direct_quarantine[row_index] = hard | illiquid_extreme

    final_quarantine = direct_quarantine.copy()
    quarantine_records: list[dict[str, Any]] = []
    dates = _biz_dates(clean.index)
    for column_index, symbol in enumerate(symbols):
        repaired_shares = clean[symbol].astype("float64").div(close[symbol].astype("float64"))
        for segment in _share_segments(repaired_shares):
            positions = segment.positions
            direct_rows = int(direct_quarantine[positions, column_index].sum())
            if direct_rows and direct_rows / len(positions) >= SEGMENT_QUARANTINE_FRACTION:
                final_quarantine[positions, column_index] = True
            final_rows = int(final_quarantine[positions, column_index].sum())
            if not final_rows:
                continue
            quarantined_positions = positions[final_quarantine[positions, column_index]]
            raw_values = market_cap.iloc[quarantined_positions, column_index].astype("float64")
            quarantine_records.append(
                {
                    "symbol": str(symbol),
                    "start": pd.Timestamp(dates[quarantined_positions[0]]),
                    "end": pd.Timestamp(dates[quarantined_positions[-1]]),
                    "rows": final_rows,
                    "segment_rows": int(len(positions)),
                    "direct_gate_rows": direct_rows,
                    "expanded_rows": final_rows - direct_rows,
                    "max_raw_market_cap": float(raw_values.max()),
                    "shares_level": float(segment.level),
                }
            )

    values[final_quarantine] = np.nan
    output = pd.DataFrame(values.astype("float32"), index=clean.index, columns=symbols)
    return MarketCapRepairResult(
        frame=output,
        repairs=tuple(repair_records),
        quarantines=tuple(quarantine_records),
        invalid_input_rows=invalid_input_rows,
        direct_quarantine_rows=int(direct_quarantine.sum()),
        final_quarantine_rows=int(final_quarantine.sum()),
    )


class FmpUsAcsMktCap1dMarketCapMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_mkt_cap_1d_market_cap"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_mkt_cap"
    matrix_source = "fmp.us_acs_mkt_cap - marketCap"
    transform_desc = "OTV dual index (ann==biz=date); nonpositive marketCap -> NaN, axes preserved"
    derivation = "source_normalized"
    scope = "美股全市场 (NYSE/NASDAQ/AMEX common stocks)"
    adjusted = "economic total market value; no split/cash adjustment"
    frequency = "1d"
    known_limitations = (
        "marketCap = price × shares outstanding (total market cap, not float).",
        "Provider implied shares contain some 10^k scale errors; consume the repaired matrix for research.",
        "5000-row API cap: ~400 oldest days of 2005 may be missing for some symbols.",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "symbol",
        "field": "marketCap",
    }
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "symbol", "marketCap"],
    }
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_mkt_cap",
            ref_type="raw",
            fields=("symbol", "date", "marketCap"),
        ),
        MatrixDependency(
            ref="fmp_us_acs_eod_1d_close",
            ref_type="matrix",
            fields=(),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(
            self.definition().dependencies[0],
            loader=self.loader,
            date_col="date",
            unique_key=("date", "symbol"),
            start=ctx.since,
        )
        if "marketCap" not in raw.columns:
            raise ValueError("FMP us_acs_mkt_cap raw 缺字段: marketCap")
        normalized = raw[["date", "symbol", "marketCap"]].copy()
        normalized["date"] = pd.to_datetime(normalized["date"], errors="coerce").dt.normalize()
        if normalized["date"].isna().any():
            raise MatrixBuildError("FMP us_acs_mkt_cap raw 含无效 date")
        raw_symbols = pd.Index(
            sorted(normalized["symbol"].dropna().astype(str).unique()),
            name="symbol",
        )
        if raw_symbols.empty:
            raise MatrixBuildError("FMP us_acs_mkt_cap raw 无有效 symbol")
        market_cap = pd.to_numeric(normalized["marketCap"], errors="coerce")
        normalized["marketCap"] = market_cap.mask(market_cap.le(0))
        wide = OTVHandler().fit(normalized, self.fields_spec)

        close = ctx.load_matrix(_CLOSE_MATRIX, keep_ann=True)
        if not isinstance(close.index, pd.MultiIndex) or close.index.nlevels != 2:
            raise MatrixBuildError(f"{_CLOSE_MATRIX} 必须是双 index matrix")
        ann_dates = pd.DatetimeIndex(close.index.get_level_values("ann_date"))
        biz_dates = pd.DatetimeIndex(close.index.get_level_values("biz_date"))
        if not ann_dates.equals(biz_dates) or biz_dates.has_duplicates:
            raise MatrixBuildError(f"{_CLOSE_MATRIX} 必须满足 ann_date==biz_date 且日期唯一")
        return wide.reindex(index=close.index, columns=raw_symbols).astype("float32")


class FmpUsAcsMktCap1dMarketCapRepairedMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_mkt_cap_1d_market_cap_repaired"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "FMP provider marketCap + full close + nominal dollar volume integrity gates"
    transform_desc = (
        "bracketed exact 10^k implied-share repair; unresolved cross-sectional/turnover "
        "extreme share segments -> NaN"
    )
    derivation = (
        "provider marketCap; repair only 10^k islands bracketed by consistent implied shares; "
        "quarantine unsupported extreme segments"
    )
    owner_code = "data/matrix/fmp/us_acs_mkt_cap.py"
    rebuild_hint = (
        ".venv/bin/python3 -m quant_core.matrix build "
        "fmp_us_acs_mkt_cap_1d_market_cap_repaired --force"
    )
    scope = "FMP 美股历史市值数值修复层；证券类型与永久身份由消费端另行过滤"
    adjusted = "economic total market value; no split/cash adjustment"
    frequency = "1d"
    known_limitations = (
        "原始 provider matrix 原样保留；本矩阵只修复被前后股本锚点共同证明的十进制错位。",
        "无法证明正确缩放倍数的极端区间整段保持 NaN，不做 winsorize 或插值。",
        "当前规则不修复 ticker 复用、ADR/ADS 单位、share-class/issuer 重复计权。",
        "5000-row API cap 造成的历史缺口不回填。",
    )
    dependencies = (
        MatrixDependency(ref=_MARKET_CAP_MATRIX, ref_type="matrix", fields=("marketCap",)),
        MatrixDependency(ref=_CLOSE_MATRIX, ref_type="matrix", fields=("close",)),
        MatrixDependency(ref=_NOMINAL_CLOSE_MATRIX, ref_type="matrix", fields=("close",)),
        MatrixDependency(ref=_NOMINAL_VOLUME_MATRIX, ref_type="matrix", fields=("volume",)),
    )

    def build(self, ctx):
        result = build_repaired_market_cap_view(
            ctx.load_matrix(_MARKET_CAP_MATRIX, keep_ann=True),
            ctx.load_matrix(_CLOSE_MATRIX, keep_ann=True),
            ctx.load_matrix(_NOMINAL_CLOSE_MATRIX, keep_ann=True),
            ctx.load_matrix(_NOMINAL_VOLUME_MATRIX, keep_ann=True),
        )
        return result.frame

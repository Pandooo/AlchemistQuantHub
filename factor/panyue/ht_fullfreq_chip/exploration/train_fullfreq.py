#!/usr/bin/env python3
"""SPEC v0.2.2 full-frequency trainers for ``ht_fullfreq_chip``.

The trainer has one data boundary: :class:`quant_core.matrix.MatrixAdapter`.
It shares feature/model builders with ``factor.py`` and only writes exact
serving-period checkpoints plus their manifests.  It never builds data packs
or emits factor predictions.

Formal A/B protocol:

* observations start in 2013 and are sampled every five trading days;
* labels are cross-sectional z-scores of the T+1 to T+11 adjusted return;
* the ordered sample is split 4:1 into train/validation;
* models are retrained for each calendar half-year with seeds 0, 1, and 2;
* Adam(0.005), negative IC, 100 epochs, and patience 10;
* all tensors are moved to the selected device once by ``GpuPack`` or the
  indexed-window pack, and every epoch is protected by the atomic
  ``.resume.pt`` contract in train_common.

30-minute training remains blocked until the report's 22 features are known.
HF-GRU remains blocked until the 27 Level2-derived matrices are delivered.
No proxy or fallback is accepted for either leaf.

Formal ``train`` is additionally hard-blocked by
``P14_GPU_WINDOW_PACK_PENDING`` before any MatrixAdapter construction or large
matrix read.  ``plan``/``validate``/``selftest`` remain read-only or synthetic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import pandas as pd
import torch
from torch import Tensor, nn
from train_common import (
    CheckpointMetadata,
    GpuPack,
    IndexedGpuWindowPack,
    TrainConfig,
    checkpoint_file,
    cross_sectional_ic,
    negative_ic_loss,
    train_model,
    year_manifest_file,
)

import factor as factor_impl
from quant_core.matrix import MatrixAdapter

CHECKPOINT_VERSION = 2
SPEC_VERSION = "0.2.2"
TRAINER_BUILDER_VERSION = "ht_fullfreq_chip.train_fullfreq.builder.v0.2.2"
SAMPLE_START = pd.Timestamp("2013-01-01")
# SPEC fixes the earliest A/B input load to 2012.  The shared LF builder checks
# the true daily/weekly/monthly period counts (40/20/12), so it never reaches
# back into 2011 merely to satisfy a blanket 252-row approximation.
LOAD_START = "2012-01-01"
LABEL_ENTRY_LAG = 1
LABEL_EXIT_LAG = 11
SAMPLE_STEP = 5
TRAIN_FRACTION = 0.8
LEARNING_RATE = 0.005
MAX_EPOCHS = 100
PATIENCE = 10
NOMINAL_SYMBOL_BATCH = 5000
AB_SEEDS = tuple(int(seed) for seed in factor_impl.AB_SEEDS)

ALL_MARKET = "ricequant_cn_eq_stock_universe_1d_all_market_member"

INTRADAY_PATTERNS = (
    factor_impl.MINUTE_OPEN,
    factor_impl.MINUTE_HIGH,
    factor_impl.MINUTE_LOW,
    factor_impl.MINUTE_CLOSE,
    factor_impl.MINUTE_VOLUME,
    factor_impl.MINUTE_AMOUNT,
)
LF_MATRICES = (
    factor_impl.OPEN_1D,
    factor_impl.HIGH_1D,
    factor_impl.LOW_1D,
    factor_impl.CLOSE_1D,
    factor_impl.VWAP_1D,
    factor_impl.VOLUME_1D,
    factor_impl.AMOUNT_1D,
)
LABEL_MATRICES = (factor_impl.CLOSE_1D, factor_impl.ADJ_1D, ALL_MARKET)

FACTOR_BY_LEAF = {
    "15m": "HT_FULLFREQ_15M",
    "30m": "HT_FULLFREQ_30M",
    "hf": "HT_FULLFREQ_HF_DL",
    "lf": "HT_FULLFREQ_LF_MT",
}
VARIANTS_BY_LEAF = {
    "15m": ("gru", "patch1", "patch2"),
    "30m": ("gru", "patch1", "patch2"),
    "hf": ("gru",),
    "lf": ("multitask",),
}
STATIC_BLOCKS = {
    "30m": {
        "code": "A30_FEATURE_DEFINITIONS_MISSING",
        "message": "A 报告未披露 30m 的 22 项特征名称与公式，禁止代理或自创特征。",
        "next": "补齐原始 22 项清单/公式后，先更新 SPEC 与 factor.py schema，再实现 matrix 契约。",
    },
    "hf": {
        "code": "LEVEL2_27_MATRICES_MISSING",
        "message": "B 报告的 27 个 Level2 聚合因子尚无已确认 source/schema/matrix。",
        "next": "用户提供 Level2 schema 后按 SPEC §5.7 聚合并经 raw→BaseMatrix→matrix 接入。",
    },
}

FORMAL_TRAINING_BLOCKS = (
    {
        "code": "P14_GPU_WINDOW_PACK_PENDING",
        "message": (
            "公共 IndexedGpuWindowPack 与合成 15m/LF device-side gather、partial-period "
            "聚合及推理构建器 parity 已通过；正式 15m/LF 仍缺真实 matrix 的分块一次装载、"
            "lineage、训练推理全链 parity 与 CUDA 显存/no-sync 审计。"
            "禁止读取巨量 1min matrix、在 CPU 堆叠所有样本窗口或生成正式 checkpoint。"
        ),
        "next": (
            "完成正式数据 assembler：15m 常驻确定性日聚合 base；LF 常驻日频 raw base + "
            "截至 T 的周/月索引；验证训练/推理同核和显存峰值后再解除。"
        ),
    },
    {
        "code": "MATRIX_LINEAGE_SCHEMA_HASH_PENDING",
        "message": (
            "正式训练尚无来自 matrix contract 的真实 version/schema SHA256 lineage；"
            "禁止用矩阵名、自算占位 hash 或 selftest 元数据生成正式 checkpoint。"
        ),
        "next": "接入可信 matrix contract/version/schema hash 后再构造正式 CheckpointMetadata。",
    },
)


class TrainingBlocked(RuntimeError):  # noqa: N818 - domain status, not a generic exception
    """A data/research contract is missing; changing parameters is forbidden."""

    def __init__(self, code: str, message: str, **context: Any) -> None:
        self.code = str(code)
        self.message = str(message)
        self.context = dict(context)
        super().__init__(self.message)

    def payload(self) -> dict[str, Any]:
        return {
            "status": "BLOCK",
            "code": self.code,
            "message": self.message,
            "context": self.context,
        }


@dataclass(frozen=True)
class ServingPeriod:
    year: int
    half: str
    train_asof: str
    serving_start: str
    serving_end: str


@dataclass(frozen=True)
class PreparedData:
    train: GpuPack | IndexedGpuWindowPack
    validation: GpuPack | IndexedGpuWindowPack
    label_start: str
    label_cutoff: str
    train_dates: tuple[str, ...]
    validation_dates: tuple[str, ...]


def _json_print(payload: Mapping[str, Any]) -> None:
    print(json.dumps(dict(payload), ensure_ascii=False, sort_keys=True, indent=2))


def _stable_hash(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _period(year: int, half: str) -> ServingPeriod:
    if half == "h1":
        return ServingPeriod(
            year=int(year),
            half=half,
            train_asof=f"{int(year) - 1:04d}-12-31",
            serving_start=f"{int(year):04d}-01-01",
            serving_end=f"{int(year):04d}-06-30",
        )
    if half == "h2":
        return ServingPeriod(
            year=int(year),
            half=half,
            train_asof=f"{int(year):04d}-06-30",
            serving_start=f"{int(year):04d}-07-01",
            serving_end=f"{int(year):04d}-12-31",
        )
    raise ValueError("half must be h1 or h2")


def _variant(leaf: str, value: str | None) -> str:
    allowed = VARIANTS_BY_LEAF[leaf]
    if value is None:
        if len(allowed) != 1:
            raise ValueError(f"{leaf} requires --variant from {allowed}")
        return allowed[0]
    if value not in allowed:
        raise ValueError(f"unsupported variant {value!r} for {leaf}; expected {allowed}")
    return value


def _mode(leaf: str, variant: str, half: str) -> str:
    """Unique path key: same variant/year H1 and H2 can never overwrite."""

    return f"{leaf}_{variant}_serve_{half}"


def _model_config(
    leaf: str,
    variant: str,
    *,
    batch_dates: int = 1,
) -> dict[str, Any]:
    factor_code = FACTOR_BY_LEAF[leaf]
    if int(batch_dates) <= 0:
        raise ValueError("batch_dates must be positive")
    try:
        frozen = factor_impl.frozen_model_recipe(factor_code, variant)
    except ValueError as exc:
        block = STATIC_BLOCKS.get(leaf)
        if block is None:
            raise
        raise TrainingBlocked(
            block["code"], block["message"], next=block["next"]
        ) from exc
    loss_contract = (
        "sum_three_negative_ic_plus_pairwise_prediction_correlation_lambda_0.01"
        if leaf == "lf"
        else "negative_cross_sectional_ic"
    )
    feature_builder = (
        "factor._minute_tensor+factor._preprocess_15m"
        if leaf == "15m"
        else "factor.build_low_frequency_inputs"
    )
    return {
        **frozen,
        # These fields intentionally duplicate the code-frozen values: the
        # complete executable recipe, including trainer-only batching, is one
        # config hash rather than a model-architecture-only hash.
        "optimizer": "Adam",
        "learning_rate": LEARNING_RATE,
        "optimizer_config": {
            "betas": [0.9, 0.999],
            "eps": 1e-8,
            "weight_decay": 0.0,
            "amsgrad": False,
        },
        "learning_rate_schedule": "constant",
        "max_epochs": MAX_EPOCHS,
        "early_stop_patience": PATIENCE,
        "early_stop_min_delta": 0.0,
        "maximize_metric": True,
        "gradient_clip": None,
        "load_start": LOAD_START,
        "sample_start": SAMPLE_START.date().isoformat(),
        "sample_step_trading_days": SAMPLE_STEP,
        "train_validation_split": "time_ordered_4_to_1",
        "train_fraction": TRAIN_FRACTION,
        "label_entry_lag": LABEL_ENTRY_LAG,
        "label_exit_lag": LABEL_EXIT_LAG,
        "label_order": "pit_membership_mask_forward_return_then_cs_zscore",
        "batch_dates": int(batch_dates),
        "nominal_symbol_batch": NOMINAL_SYMBOL_BATCH,
        "batch_policy": "date_batches_with_full_membership_cross_section",
        "shuffle_dates": True,
        "loss": "negative_cross_sectional_ic",
        "loss_contract": loss_contract,
        "schedule_kind": "half_year",
        "retrain_schedule": "calendar_half_year",
        "feature_builder": feature_builder,
        "builder_version": TRAINER_BUILDER_VERSION,
    }


def _requirements(leaf: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return (exact matrices, glob patterns)."""

    if leaf == "15m":
        return LABEL_MATRICES, INTRADAY_PATTERNS
    if leaf == "lf":
        return tuple(dict.fromkeys((*LF_MATRICES, *LABEL_MATRICES))), ()
    return (), ()


def dependency_plan(adapter: MatrixAdapter, leaf: str) -> dict[str, Any]:
    factor_code = FACTOR_BY_LEAF[leaf]
    if leaf in STATIC_BLOCKS:
        block = STATIC_BLOCKS[leaf]
        return {
            "status": "BLOCK",
            "leaf": leaf,
            "factor_code": factor_code,
            "blocks": [block, *FORMAL_TRAINING_BLOCKS],
            "matrix_only": True,
            "fallback": False,
        }

    exact, patterns = _requirements(leaf)
    exact_state = {name: bool(adapter.exists(name)) for name in exact}
    pattern_state = {pattern: adapter.list_matching(pattern) for pattern in patterns}
    missing_exact = [name for name, ready in exact_state.items() if not ready]
    missing_patterns = [name for name, matches in pattern_state.items() if not matches]
    blocks: list[dict[str, Any]] = [dict(block) for block in FORMAL_TRAINING_BLOCKS]
    if missing_exact or missing_patterns:
        blocks.append(
            {
                "code": "MATRIX_DEPENDENCIES_MISSING",
                "message": "训练所需 matrix 尚未齐备；不得改窗口、字段或训练起点绕过。",
                "missing_exact": missing_exact,
                "missing_patterns": missing_patterns,
                "next": "使用 /auto-data:matrix 按现有 BaseMatrix 契约构建/更新缺失 matrix。",
            }
        )
    return {
        "status": "READY" if not blocks else "BLOCK",
        "leaf": leaf,
        "factor_code": factor_code,
        "matrix_only": True,
        "fallback": False,
        "exact": exact_state,
        "patterns": pattern_state,
        "blocks": blocks,
    }


def _normalize_frame(frame: pd.DataFrame) -> pd.DataFrame:
    value = frame.copy()
    if isinstance(value.index, pd.MultiIndex):
        raise ValueError("MatrixAdapter must return a PIT-flattened frame, not MultiIndex")
    value.index = pd.DatetimeIndex(pd.to_datetime(value.index)).tz_localize(None)
    value.columns = pd.Index([str(column) for column in value.columns])
    value = value.sort_index()
    if value.index.has_duplicates:
        value = value.groupby(level=0, sort=True).last()
    return value


def _load_exact(
    adapter: MatrixAdapter,
    name: str,
    *,
    start: str,
    end: str,
) -> pd.DataFrame:
    try:
        frame = adapter.get_matrix(name, T=end, start=start, end=end)
    except Exception as exc:
        raise TrainingBlocked(
            "MATRIX_LOAD_FAILED",
            f"matrix {name} 加载失败；禁止用其他数据或缩短参数绕过。",
            matrix=name,
            start=start,
            end=end,
            error=f"{type(exc).__name__}: {exc}",
        ) from exc
    frame = _normalize_frame(frame)
    if frame.empty:
        raise TrainingBlocked(
            "MATRIX_EMPTY",
            f"matrix {name} 在所需窗口为空。",
            matrix=name,
            start=start,
            end=end,
        )
    return frame


def _load_pattern(
    adapter: MatrixAdapter,
    pattern: str,
    *,
    start: str,
    end: str,
) -> pd.DataFrame:
    names = adapter.list_matching(pattern)
    if not names:
        raise TrainingBlocked(
            "MATRIX_GLOB_EMPTY",
            f"matrix glob {pattern} 没有匹配项。",
            pattern=pattern,
            next="构建 SPEC §5.2 所列年度 1min matrix 分块。",
        )
    frames: list[pd.DataFrame] = []
    failures: dict[str, str] = {}
    for name in names:
        try:
            frame = adapter.get_matrix(name, T=end, start=start, end=end)
            frame = _normalize_frame(frame)
        except Exception as exc:
            failures[name] = f"{type(exc).__name__}: {exc}"
            continue
        if not frame.empty:
            frames.append(frame)
    if failures:
        raise TrainingBlocked(
            "MATRIX_PARTITION_LOAD_FAILED",
            f"matrix glob {pattern} 有分块加载失败；不允许跳过分块。",
            pattern=pattern,
            failures=failures,
        )
    if not frames:
        raise TrainingBlocked(
            "MATRIX_GLOB_WINDOW_EMPTY",
            f"matrix glob {pattern} 在所需窗口为空。",
            pattern=pattern,
            start=start,
            end=end,
        )
    combined = pd.concat(frames, axis=0, join="outer").sort_index()
    if combined.index.has_duplicates:
        combined = combined.groupby(level=0, sort=True).last()
    return combined


def _historical_membership_columns(
    universe: pd.DataFrame,
    *,
    train_asof: str,
) -> pd.Index:
    """PIT symbol axis = union of symbols ever selected through train_asof."""

    cutoff = pd.Timestamp(train_asof)
    history = universe.loc[universe.index <= cutoff]
    if history.empty:
        raise TrainingBlocked(
            "PIT_MEMBERSHIP_HISTORY_EMPTY",
            "all_market membership 在 train_asof 及以前无历史；禁止退化为字段全历史列交集。",
            train_asof=train_asof,
        )
    selected = history.fillna(0.0).astype(float).gt(0.0).any(axis=0)
    columns = pd.Index([str(value) for value in selected.index[selected]])
    if columns.empty:
        raise TrainingBlocked(
            "PIT_MEMBERSHIP_SYMBOL_UNION_EMPTY",
            "train_asof 及以前从未有证券进入 PIT all_market membership。",
            train_asof=train_asof,
        )
    return columns


def _cs_zscore(frame: pd.DataFrame) -> pd.DataFrame:
    values = frame.astype(float)
    count = values.notna().sum(axis=1)
    mean = values.mean(axis=1, skipna=True)
    std = values.std(axis=1, skipna=True, ddof=0)
    result = values.sub(mean, axis=0).div(std.where(std > 1e-12), axis=0)
    return result.where(count >= 2)


def _labels_and_dates(
    close: pd.DataFrame,
    adjustment: pd.DataFrame,
    universe: pd.DataFrame,
    *,
    columns: pd.Index,
    train_asof: str,
) -> tuple[pd.DataFrame, tuple[pd.Timestamp, ...], str, str]:
    calendar = close.index.intersection(adjustment.index).sort_values()
    calendar = calendar[calendar <= pd.Timestamp(train_asof)]
    adjusted = close.reindex(index=calendar, columns=columns) * adjustment.reindex(
        index=calendar, columns=columns
    )
    forward = adjusted.shift(-LABEL_EXIT_LAG) / adjusted.shift(-LABEL_ENTRY_LAG) - 1.0
    # The label cross-section is the PIT universe at signal date T.  Masking
    # after z-scoring would let out-of-universe securities change every member's
    # label; membership must therefore be applied to raw forward returns first.
    pit_membership = (
        universe.reindex(index=calendar, columns=columns).fillna(0.0).astype(float) > 0.0
    )
    labels = _cs_zscore(forward.where(pit_membership))

    eligible_positions = [
        position
        for position, value in enumerate(calendar)
        if value >= SAMPLE_START
        and position + LABEL_EXIT_LAG < len(calendar)
        and calendar[position + LABEL_EXIT_LAG] <= pd.Timestamp(train_asof)
    ]
    sampled_positions = eligible_positions[::SAMPLE_STEP]
    if len(sampled_positions) < 5:
        raise TrainingBlocked(
            "INSUFFICIENT_PROTOCOL_SAMPLES",
            "按 2013 起、每 5 个交易日、label_end<=train_asof 后样本不足。",
            train_asof=train_asof,
            samples=len(sampled_positions),
        )
    dates = tuple(pd.Timestamp(calendar[position]) for position in sampled_positions)
    label_start = pd.Timestamp(
        calendar[sampled_positions[0] + LABEL_ENTRY_LAG]
    ).date().isoformat()
    label_cutoff = (
        pd.Timestamp(calendar[sampled_positions[-1] + LABEL_EXIT_LAG])
        .date()
        .isoformat()
    )
    return labels, dates, label_start, label_cutoff


def _split_count(n_dates: int) -> int:
    count = int(np.floor(n_dates * TRAIN_FRACTION))
    if count <= 0 or count >= n_dates:
        raise TrainingBlocked(
            "TRAIN_VALIDATION_SPLIT_EMPTY",
            "时间顺序 4:1 划分无法同时形成训练集和验证集。",
            n_dates=n_dates,
        )
    return count


def _membership(
    universe: pd.DataFrame,
    dates: Sequence[pd.Timestamp],
    columns: pd.Index,
) -> Tensor:
    # This matrix is documented as a dense daily PIT 0/1 panel.  Missing is
    # therefore not forward-filled and is treated as not in the universe.
    values = universe.reindex(index=pd.DatetimeIndex(dates), columns=columns)
    return torch.from_numpy(values.to_numpy(dtype=float) > 0.0)


def _lf_window_indices(
    calendar: pd.DatetimeIndex,
    sample_dates: Sequence[pd.Timestamp],
) -> dict[str, Tensor]:
    """Build PIT daily/weekly/monthly indices; every period ends at sample T."""

    normalized_calendar = pd.DatetimeIndex(calendar).normalize()
    position_by_date = {date_value: index for index, date_value in enumerate(normalized_calendar)}
    sample_positions: list[int] = []
    for value in sample_dates:
        normalized = pd.Timestamp(value).normalize()
        if normalized not in position_by_date:
            raise ValueError(f"LF sample date {normalized.date()} is outside the base calendar")
        sample_positions.append(position_by_date[normalized])

    daily = np.full((len(sample_positions), 40), -1, dtype=np.int64)
    grouped: dict[str, list[list[np.ndarray]]] = {"weekly": [], "monthly": []}
    for sample_index, position in enumerate(sample_positions):
        if position < 39:
            raise ValueError("LF daily40 index lacks visible history")
        daily[sample_index] = np.arange(position - 39, position + 1, dtype=np.int64)
        visible = normalized_calendar[: position + 1]
        for name, frequency, length in (
            ("weekly", "W", 20),
            ("monthly", "M", 12),
        ):
            periods = visible.to_period(frequency)
            ordered = pd.Index(periods.unique())
            if len(ordered) < length:
                raise ValueError(f"LF {name} index lacks {length} visible periods")
            selected = ordered[-length:]
            rows = [np.flatnonzero(periods == period).astype(np.int64) for period in selected]
            if any(len(row) == 0 or int(row[-1]) > position for row in rows):
                raise AssertionError(f"LF {name} period index contains future/empty rows")
            grouped[name].append(rows)

    result: dict[str, Tensor] = {"daily_index": torch.from_numpy(daily)}
    for name in ("weekly", "monthly"):
        samples = grouped[name]
        max_width = max(len(row) for rows in samples for row in rows)
        n_periods = 20 if name == "weekly" else 12
        values = np.full(
            (len(sample_positions), n_periods, max_width),
            -1,
            dtype=np.int64,
        )
        for sample_index, rows in enumerate(samples):
            for period_index, row in enumerate(rows):
                values[sample_index, period_index, : len(row)] = row
        result[f"{name}_index"] = torch.from_numpy(values)
    return result


def _pack_pair(
    data: Mapping[str, Tensor],
    labels: Tensor,
    mask: Tensor,
    *,
    dates: Sequence[pd.Timestamp],
    symbols: Sequence[str],
    device: str,
) -> tuple[GpuPack, GpuPack, tuple[str, ...], tuple[str, ...]]:
    split = _split_count(len(dates))

    def subset(values: Mapping[str, Tensor], start: int, end: int) -> dict[str, Tensor]:
        return {name: tensor[start:end] for name, tensor in values.items()}

    train_dates = tuple(pd.Timestamp(value).date().isoformat() for value in dates[:split])
    validation_dates = tuple(
        pd.Timestamp(value).date().isoformat() for value in dates[split:]
    )
    train = GpuPack.from_data(
        subset(data, 0, split),
        labels[:split],
        mask[:split],
        device=device,
        dates=train_dates,
        symbols=symbols,
    )
    validation = GpuPack.from_data(
        subset(data, split, len(dates)),
        labels[split:],
        mask[split:],
        device=device,
        dates=validation_dates,
        symbols=symbols,
    )
    return train, validation, train_dates, validation_dates


def _prepare_15m(
    adapter: MatrixAdapter,
    period: ServingPeriod,
    *,
    device: str,
) -> PreparedData:
    minute = {
        pattern: _load_pattern(adapter, pattern, start=LOAD_START, end=period.train_asof)
        for pattern in INTRADAY_PATTERNS
    }
    close = _load_exact(
        adapter, factor_impl.CLOSE_1D, start=LOAD_START, end=period.train_asof
    )
    adjustment = _load_exact(
        adapter, factor_impl.ADJ_1D, start=LOAD_START, end=period.train_asof
    )
    universe = _load_exact(adapter, ALL_MARKET, start=LOAD_START, end=period.train_asof)
    columns = _historical_membership_columns(
        universe, train_asof=period.train_asof
    )
    # Membership is the sole symbol-axis authority.  Required fields are
    # reindexed to that historical PIT union; their all-history columns must
    # never shrink or expand the training universe by intersection.
    minute = {name: frame.reindex(columns=columns) for name, frame in minute.items()}
    close = close.reindex(columns=columns)
    adjustment = adjustment.reindex(columns=columns)
    universe = universe.reindex(columns=columns)
    labels, dates, label_start, label_cutoff = _labels_and_dates(
        close,
        adjustment,
        universe,
        columns=columns,
        train_asof=period.train_asof,
    )

    feature_rows: list[Tensor] = []
    for date_value in dates:
        sliced = {name: frame.loc[: date_value + pd.Timedelta(hours=23)] for name, frame in minute.items()}
        try:
            tensor, built_columns = factor_impl._minute_tensor(sliced, 15, 20)
        except Exception as exc:
            raise TrainingBlocked(
                "INTRADAY_FEATURE_BUILD_FAILED",
                "共享 15m 特征构建器未能严格生成 20日×16根×6项；不降窗口。",
                sample_date=date_value.date().isoformat(),
                error=f"{type(exc).__name__}: {exc}",
            ) from exc
        if list(built_columns) != list(columns):
            raise TrainingBlocked(
                "SYMBOL_ALIGNMENT_DRIFT",
                "15m 训练与推理共享构建器返回的证券列发生漂移。",
                sample_date=date_value.date().isoformat(),
            )
        active = _membership(universe, (date_value,), columns)[0]
        tensor = tensor.masked_fill(
            ~active[:, None, None, None], float("nan")
        )
        feature_rows.append(factor_impl._preprocess_15m(tensor))

    features = torch.stack(feature_rows, dim=0)
    label_tensor = torch.from_numpy(
        labels.reindex(index=pd.DatetimeIndex(dates), columns=columns).to_numpy(dtype=np.float32)
    )
    membership = _membership(universe, dates, columns)
    finite_features = torch.isfinite(features).flatten(start_dim=2).all(dim=2)
    mask = membership & finite_features & torch.isfinite(label_tensor)
    # Padding is excluded from loss and selected out before model/BN execution.
    features = torch.nan_to_num(features, nan=0.0, posinf=0.0, neginf=0.0)
    data = {"features": features, "eligible": mask.to(dtype=torch.float32)}
    train, validation, train_dates, validation_dates = _pack_pair(
        data,
        label_tensor,
        mask,
        dates=dates,
        symbols=columns,
        device=device,
    )
    return PreparedData(
        train=train,
        validation=validation,
        label_start=label_start,
        label_cutoff=label_cutoff,
        train_dates=train_dates,
        validation_dates=validation_dates,
    )


def _prepare_lf(
    adapter: MatrixAdapter,
    period: ServingPeriod,
    *,
    device: str,
) -> PreparedData:
    names = tuple(dict.fromkeys((*LF_MATRICES, factor_impl.ADJ_1D, ALL_MARKET)))
    frames = {
        name: _load_exact(adapter, name, start=LOAD_START, end=period.train_asof)
        for name in names
    }
    columns = _historical_membership_columns(
        frames[ALL_MARKET], train_asof=period.train_asof
    )
    frames = {name: frame.reindex(columns=columns) for name, frame in frames.items()}
    labels, dates, label_start, label_cutoff = _labels_and_dates(
        frames[factor_impl.CLOSE_1D],
        frames[factor_impl.ADJ_1D],
        frames[ALL_MARKET],
        columns=columns,
        train_asof=period.train_asof,
    )

    rows: dict[str, list[Tensor]] = {"daily": [], "weekly": [], "monthly": []}
    for date_value in dates:
        active = (
            frames[ALL_MARKET]
            .reindex(index=[date_value], columns=columns)
            .fillna(0.0)
            .astype(float)
            .gt(0.0)
            .iloc[0]
        )
        sliced = {
            name: frames[name].loc[:date_value].where(active, axis="columns")
            for name in LF_MATRICES
        }
        try:
            inputs, built_columns = factor_impl.build_low_frequency_inputs(sliced)
        except Exception as exc:
            raise TrainingBlocked(
                "LOW_FREQUENCY_FEATURE_BUILD_FAILED",
                "共享 LF 特征构建器未能生成日40/周20/月12输入；不降窗口。",
                sample_date=date_value.date().isoformat(),
                error=f"{type(exc).__name__}: {exc}",
            ) from exc
        if list(built_columns) != list(columns):
            raise TrainingBlocked(
                "SYMBOL_ALIGNMENT_DRIFT",
                "LF 训练与推理共享构建器返回的证券列发生漂移。",
                sample_date=date_value.date().isoformat(),
            )
        for name, tensor in inputs.items():
            rows[name].append(tensor)

    tensors = {name: torch.stack(values, dim=0) for name, values in rows.items()}
    label_tensor = torch.from_numpy(
        labels.reindex(index=pd.DatetimeIndex(dates), columns=columns).to_numpy(dtype=np.float32)
    )
    membership = _membership(frames[ALL_MARKET], dates, columns)
    finite_features = torch.ones_like(label_tensor, dtype=torch.bool)
    for tensor in tensors.values():
        finite_features &= torch.isfinite(tensor).flatten(start_dim=2).all(dim=2)
    mask = membership & finite_features & torch.isfinite(label_tensor)
    tensors = {
        name: torch.nan_to_num(value, nan=0.0, posinf=0.0, neginf=0.0)
        for name, value in tensors.items()
    }
    data = {**tensors, "eligible": mask.to(dtype=torch.float32)}
    train, validation, train_dates, validation_dates = _pack_pair(
        data,
        label_tensor,
        mask,
        dates=dates,
        symbols=columns,
        device=device,
    )
    return PreparedData(
        train=train,
        validation=validation,
        label_start=label_start,
        label_cutoff=label_cutoff,
        train_dates=train_dates,
        validation_dates=validation_dates,
    )


def _single_input_forward(model: nn.Module, data: Mapping[str, Tensor]) -> Tensor:
    features = data["features"]
    eligible = data["eligible"] > 0.5
    rows: list[Tensor] = []
    for date_index in range(features.shape[0]):
        valid = torch.nonzero(eligible[date_index], as_tuple=False).reshape(-1)
        row = torch.zeros(features.shape[1], device=features.device, dtype=features.dtype)
        if int(valid.numel()) >= 2:
            prediction = model(features[date_index].index_select(0, valid)).reshape(-1)
            row = row.index_copy(0, valid, prediction)
        rows.append(row)
    return torch.stack(rows, dim=0)


def _lf_objective() -> tuple[Any, Any]:
    state: dict[str, tuple[Tensor, Tensor, Tensor]] = {}

    def forward(model: nn.Module, data: Mapping[str, Tensor]) -> Tensor:
        eligible = data["eligible"] > 0.5
        main_rows: list[Tensor] = []
        task_rows: list[list[Tensor]] = [[], [], []]
        for date_index in range(eligible.shape[0]):
            valid = torch.nonzero(eligible[date_index], as_tuple=False).reshape(-1)
            row_tasks = [
                torch.zeros(eligible.shape[1], device=eligible.device, dtype=data["daily"].dtype)
                for _ in range(3)
            ]
            if int(valid.numel()) >= 2:
                output = model(
                    data["daily"][date_index].index_select(0, valid),
                    data["weekly"][date_index].index_select(0, valid),
                    data["monthly"][date_index].index_select(0, valid),
                )
                for task_index in range(3):
                    row_tasks[task_index] = row_tasks[task_index].index_copy(
                        0, valid, output[task_index].reshape(-1)
                    )
            for task_index, row in enumerate(row_tasks):
                task_rows[task_index].append(row)
            main_rows.append(torch.stack(row_tasks, dim=0).mean(dim=0))
        tasks = tuple(torch.stack(values, dim=0) for values in task_rows)
        state["tasks"] = tasks  # loss is called immediately after this forward.
        return torch.stack(main_rows, dim=0)

    def finite_mean(values: Tensor, anchor: Tensor) -> Tensor:
        valid = torch.isfinite(values)
        count = valid.sum()
        total = torch.where(valid, values, torch.zeros_like(values)).sum()
        return torch.where(
            count > 0,
            total / count.clamp_min(1).to(dtype=values.dtype),
            anchor.sum() * 0.0,
        )

    def loss(prediction: Tensor, target: Tensor, mask: Tensor) -> Tensor:
        tasks = state.get("tasks")
        if tasks is None:
            raise RuntimeError("LF loss called before LF forward")
        value = sum(negative_ic_loss(task, target, mask) for task in tasks)
        penalty = prediction.sum() * 0.0
        for left, right in ((0, 1), (0, 2), (1, 2)):
            penalty = penalty + finite_mean(
                cross_sectional_ic(tasks[left], tasks[right], mask), prediction
            )
        return value + 0.01 * penalty

    return forward, loss


def _scaler_metadata(leaf: str, *, fit_cutoff: str) -> dict[str, Any]:
    if leaf == "15m":
        payload: dict[str, Any] = {
            "kind": "deterministic_per_sample",
            "fit_scope": "T_and_earlier_only",
            "steps": [
                "each_symbol_feature_series_divide_own_time_mean",
                "same_position_feature_membership_cross_sectional_zscore",
            ],
            "shared_builder": "factor._preprocess_15m",
        }
    else:
        payload = {
            "kind": "deterministic_per_sample",
            "fit_scope": "T_and_earlier_only",
            "steps": [
                "sequence_values_divide_last_value",
                "same_position_feature_membership_cross_sectional_zscore",
            ],
            "shared_builder": "factor.build_low_frequency_inputs",
        }
    payload["fit_cutoff"] = str(fit_cutoff)
    payload["builder_version"] = TRAINER_BUILDER_VERSION
    payload["content_hash"] = factor_impl.config_hash(payload)
    return payload


def _timeline(prepared: PreparedData, period: ServingPeriod) -> dict[str, str]:
    return {
        "train_start": prepared.train_dates[0],
        "train_end": prepared.train_dates[-1],
        "validation_start": prepared.validation_dates[0],
        "validation_end": prepared.validation_dates[-1],
        "label_start": prepared.label_start,
        "label_end": prepared.label_cutoff,
        "test_start": period.serving_start,
        "test_end": period.serving_end,
    }


def _validate_lineage_contract(
    lineage: Mapping[str, Any],
    *,
    factor_code: str,
    train_asof: str,
    preprocess_hash: str,
) -> dict[str, Any]:
    payload = dict(lineage)
    required = {
        "matrix_names",
        "matrix_versions",
        "matrix_schema_hashes",
        "coverage_cutoff",
        "feature_order_hash",
        "preprocess_hash",
        "units",
        "adjustment",
    }
    missing = sorted(required.difference(payload))
    if missing:
        raise TrainingBlocked(
            "MATRIX_LINEAGE_SCHEMA_HASH_PENDING",
            "正式 checkpoint lineage 缺少必填字段；禁止用占位值生成 artifact。",
            missing=missing,
        )
    names = tuple(str(value) for value in payload["matrix_names"])
    versions = payload["matrix_versions"]
    schema_hashes = payload["matrix_schema_hashes"]
    if not names or not isinstance(versions, Mapping) or not isinstance(schema_hashes, Mapping):
        raise TrainingBlocked(
            "MATRIX_LINEAGE_SCHEMA_HASH_PENDING",
            "matrix_names/versions/schema hashes 必须是非空真实 contract。",
        )
    if set(versions) != set(names) or set(schema_hashes) != set(names):
        raise TrainingBlocked(
            "MATRIX_LINEAGE_SCHEMA_HASH_PENDING",
            "matrix_versions/schema_hashes 必须逐项覆盖 matrix_names。",
        )
    if any(len(str(value)) != 64 for value in schema_hashes.values()):
        raise TrainingBlocked(
            "MATRIX_LINEAGE_SCHEMA_HASH_PENDING",
            "matrix_schema_hashes 必须是真实 64 位 SHA256。",
        )
    expected_feature_hash = factor_impl.schema_hash(factor_code)
    if payload["feature_order_hash"] != expected_feature_hash:
        raise TrainingBlocked(
            "FEATURE_ORDER_HASH_MISMATCH",
            "lineage feature_order_hash 与 factor.py 冻结 schema 不一致。",
        )
    if payload["preprocess_hash"] != preprocess_hash:
        raise TrainingBlocked(
            "PREPROCESS_HASH_MISMATCH",
            "lineage preprocess_hash 与 scaler content_hash 不一致。",
        )
    if pd.Timestamp(str(payload["coverage_cutoff"])) > pd.Timestamp(train_asof):
        raise TrainingBlocked(
            "LINEAGE_COVERAGE_AFTER_TRAIN_ASOF",
            "lineage coverage_cutoff 不得晚于 train_asof。",
        )
    payload["matrix_names"] = list(names)
    payload["matrix_versions"] = {str(key): str(value) for key, value in versions.items()}
    payload["matrix_schema_hashes"] = {
        str(key): str(value) for key, value in schema_hashes.items()
    }
    return payload


def _metadata(
    leaf: str,
    variant: str,
    period: ServingPeriod,
    seed: int,
    prepared: PreparedData,
    model_config: Mapping[str, Any],
    *,
    lineage: Mapping[str, Any],
    membership_version: str,
    membership_sha256: str,
    artifact_purpose: str = "formal",
    runtime_overrides: Mapping[str, Any] | None = None,
) -> CheckpointMetadata:
    factor_code = FACTOR_BY_LEAF[leaf]
    scaler = _scaler_metadata(leaf, fit_cutoff=period.train_asof)
    lineage_payload = _validate_lineage_contract(
        lineage,
        factor_code=factor_code,
        train_asof=period.train_asof,
        preprocess_hash=str(scaler["content_hash"]),
    )
    symbols = prepared.train.symbols
    if symbols is None or len(symbols) != prepared.train.n_symbols:
        raise ValueError("prepared GPU pack must retain the exact symbol axis")
    symbol_inventory = sorted({str(symbol) for symbol in symbols})
    if len(symbol_inventory) != prepared.train.n_symbols:
        raise ValueError("prepared GPU pack symbol axis must be unique")
    if not membership_version or len(str(membership_sha256)) != 64:
        raise TrainingBlocked(
            "MEMBERSHIP_LINEAGE_PENDING",
            "membership_version 与真实 membership_sha256 是正式 metadata 必填项。",
        )
    return CheckpointMetadata(
        checkpoint_version=CHECKPOINT_VERSION,
        code_version=factor_impl.VERSION,
        spec_version=SPEC_VERSION,
        recipe_version=factor_impl.MODEL_RECIPE_VERSION,
        factor_code=factor_code,
        model_variant=variant,
        mode=_mode(leaf, variant, period.half),
        year=period.year,
        seed=int(seed),
        expected_seeds=AB_SEEDS,
        schema_hash=factor_impl.schema_hash(factor_code),
        config_hash=factor_impl.config_hash(model_config),
        train_asof=period.train_asof,
        symbol_universe_asof=period.train_asof,
        label_cutoff=prepared.label_cutoff,
        serving_start=period.serving_start,
        serving_end=period.serving_end,
        symbol_count=prepared.train.n_symbols,
        universe_policy={
            "code": "all_market",
            "pit": True,
            "membership_dataset": ALL_MARKET,
            "membership_version": str(membership_version),
            "membership_sha256": str(membership_sha256),
            "membership_cutoff": period.train_asof,
            "symbol_inventory": symbol_inventory,
            "symbol_hash": factor_impl.symbol_inventory_hash(symbol_inventory),
        },
        eligibility_policy={
            "artifact_purpose": str(artifact_purpose),
            "runtime_overrides": dict(runtime_overrides or {}),
            "sample_start": SAMPLE_START.date().isoformat(),
            "load_start": LOAD_START,
            "sample_step_trading_days": SAMPLE_STEP,
            "ordered_train_validation_split": "4:1",
            "symbol_axis": "pit_membership_ever_selected_union_through_train_asof",
            "label_order": "pit_membership_mask_forward_return_then_cs_zscore",
            "label_entry_lag": LABEL_ENTRY_LAG,
            "label_exit_lag": LABEL_EXIT_LAG,
            "label_end_le_train_asof": True,
            "finite_shared_features": True,
            "invalid_padding_excluded_before_model": True,
            "batch_policy": "one_date_full_cross_section",
            "report_nominal_symbol_batch": NOMINAL_SYMBOL_BATCH,
            "train_dates": [prepared.train_dates[0], prepared.train_dates[-1]],
            "validation_dates": [
                prepared.validation_dates[0],
                prepared.validation_dates[-1],
            ],
        },
        scaler=scaler,
        model_config=dict(model_config),
        timeline=_timeline(prepared, period),
        lineage=lineage_payload,
        schedule_kind="half_year",
    )


def _selftest_lineage(leaf: str, period: ServingPeriod) -> dict[str, Any]:
    factor_code = FACTOR_BY_LEAF[leaf]
    scaler = _scaler_metadata(leaf, fit_cutoff=period.train_asof)
    names = (
        "selftest_intraday_features",
        "selftest_adjusted_close",
        "selftest_pit_membership",
    )
    return {
        "matrix_names": list(names),
        "matrix_versions": {name: "selftest.v1" for name in names},
        "matrix_schema_hashes": {
            name: _stable_hash({"selftest_matrix": name, "version": 1})
            for name in names
        },
        "coverage_cutoff": period.train_asof,
        "feature_order_hash": factor_impl.schema_hash(factor_code),
        "preprocess_hash": scaler["content_hash"],
        "units": {
            "features": "synthetic_standardized",
            "label": "synthetic_adjusted_return",
            "membership": "synthetic_bool",
        },
        "adjustment": "synthetic_selftest_only",
    }


def _block_p14_formal_training() -> None:
    block = FORMAL_TRAINING_BLOCKS[0]
    raise TrainingBlocked(
        block["code"], block["message"], next=block["next"]
    )


def cmd_plan(args: argparse.Namespace) -> int:
    adapter = MatrixAdapter(args.matrix_root)
    payload = dependency_plan(adapter, args.leaf)
    payload.update(
        {
            "serve_year": int(args.serve_year),
            "half": args.half,
            "period": _period(args.serve_year, args.half).__dict__,
            "load_start": LOAD_START,
            "variants": list(VARIANTS_BY_LEAF[args.leaf]),
            "seeds": list(AB_SEEDS),
        }
    )
    _json_print(payload)
    return 0 if payload["status"] == "READY" else 2


def cmd_status(_args: argparse.Namespace) -> int:
    """Report immutable gates without MatrixAdapter or artifact I/O."""

    _json_print(
        {
            "status": "BLOCK",
            "formal_training": "disabled",
            "load_start": LOAD_START,
            "formal_blocks": list(FORMAL_TRAINING_BLOCKS),
            "leaf_blocks": dict(STATIC_BLOCKS),
            "allowed_commands": ["plan", "status", "validate", "selftest"],
        }
    )
    return 2


def cmd_train(_args: argparse.Namespace) -> int:
    # The complete command body is the hard gate.  No dormant formal-training
    # implementation is retained below it, so deleting one raise cannot revive
    # CPU window stacking, MatrixAdapter reads, or checkpoint writes.
    _block_p14_formal_training()


def _validate_manifest(
    root: Path,
    leaf: str,
    variant: str,
    period: ServingPeriod,
    *,
    allow_synthetic: bool = False,
) -> dict[str, Any]:
    model_config = _model_config(leaf, variant, batch_dates=1)
    scaler = _scaler_metadata(leaf, fit_cutoff=period.train_asof)
    stub_lineage = _selftest_lineage(leaf, period)
    stub_validation_start = (
        pd.Timestamp(period.train_asof) - pd.DateOffset(years=1) + pd.Timedelta(days=1)
    )
    stub_train_end = stub_validation_start - pd.Timedelta(days=1)
    stub = CheckpointMetadata(
        checkpoint_version=CHECKPOINT_VERSION,
        code_version=factor_impl.VERSION,
        spec_version=SPEC_VERSION,
        recipe_version=factor_impl.MODEL_RECIPE_VERSION,
        factor_code=FACTOR_BY_LEAF[leaf],
        model_variant=variant,
        mode=_mode(leaf, variant, period.half),
        year=period.year,
        seed=AB_SEEDS[0],
        expected_seeds=AB_SEEDS,
        schema_hash=factor_impl.schema_hash(FACTOR_BY_LEAF[leaf]),
        config_hash=factor_impl.config_hash(model_config),
        train_asof=period.train_asof,
        symbol_universe_asof=period.train_asof,
        label_cutoff=period.train_asof,
        serving_start=period.serving_start,
        serving_end=period.serving_end,
        symbol_count=1,
        universe_policy={
            "code": "all_market",
            "pit": True,
            "membership_dataset": ALL_MARKET,
            "membership_version": "validate_path_stub.v1",
            "membership_sha256": _stable_hash("validate_path_stub_membership"),
            "membership_cutoff": period.train_asof,
            "symbol_hash": _stable_hash(["VALIDATE_PATH_STUB"]),
        },
        eligibility_policy={"source": "validate_path_stub"},
        scaler=scaler,
        model_config=model_config,
        timeline={
            "train_start": SAMPLE_START.date().isoformat(),
            "train_end": stub_train_end.date().isoformat(),
            "validation_start": stub_validation_start.date().isoformat(),
            "validation_end": period.train_asof,
            "label_start": (SAMPLE_START + pd.Timedelta(days=1)).date().isoformat(),
            "label_end": period.train_asof,
            "test_start": period.serving_start,
            "test_end": period.serving_end,
        },
        lineage=stub_lineage,
        schedule_kind="half_year",
    )
    path = year_manifest_file(root, stub)
    issues: list[str] = []
    if not path.exists():
        issues.append("manifest_missing")
        return {"status": "BLOCK", "manifest": str(path), "issues": issues}
    payload = json.loads(path.read_text(encoding="utf-8"))
    required = {
        "checkpoint_version", "code_version", "spec_version", "recipe_version",
        "factor_code", "model_variant", "mode", "year",
        "expected_seeds", "schema_hash", "config_hash", "train_asof",
        "symbol_universe_asof", "label_cutoff", "serving_start", "serving_end",
        "symbol_count", "universe_policy", "eligibility_policy", "scaler",
        "model_config", "timeline", "lineage", "schedule_kind", "checkpoints", "complete",
    }
    missing = sorted(required.difference(payload))
    issues.extend(f"missing_{key}" for key in missing)
    expected = {
        "checkpoint_version": CHECKPOINT_VERSION,
        "code_version": factor_impl.VERSION,
        "spec_version": SPEC_VERSION,
        "recipe_version": factor_impl.MODEL_RECIPE_VERSION,
        "factor_code": FACTOR_BY_LEAF[leaf],
        "model_variant": variant,
        "mode": stub.mode,
        "year": period.year,
        "expected_seeds": list(AB_SEEDS),
        "schema_hash": stub.schema_hash,
        "train_asof": period.train_asof,
        "symbol_universe_asof": period.train_asof,
        "serving_start": period.serving_start,
        "serving_end": period.serving_end,
        "schedule_kind": "half_year",
    }
    for key, value in expected.items():
        if payload.get(key) != value:
            issues.append(f"{key}_mismatch")
    if isinstance(payload.get("model_config"), Mapping):
        if payload.get("config_hash") != factor_impl.config_hash(payload["model_config"]):
            issues.append("internal_config_hash_mismatch")
        try:
            batch_dates = int(payload["model_config"]["batch_dates"])
            expected_model_config = _model_config(
                leaf, variant, batch_dates=batch_dates
            )
            if dict(payload["model_config"]) != expected_model_config:
                issues.append("code_frozen_model_recipe_mismatch")
        except (KeyError, TypeError, ValueError, TrainingBlocked):
            issues.append("model_config_recipe_invalid")
    else:
        issues.append("model_config_invalid")
    try:
        if pd.Timestamp(str(payload["label_cutoff"])) > pd.Timestamp(str(payload["train_asof"])):
            issues.append("label_cutoff_after_train_asof")
        if pd.Timestamp(str(payload["symbol_universe_asof"])) > pd.Timestamp(
            str(payload["train_asof"])
        ):
            issues.append("universe_asof_after_train_asof")
    except (KeyError, TypeError, ValueError):
        issues.append("pit_dates_invalid")
    try:
        factor_impl._validate_timeline(
            FACTOR_BY_LEAF[leaf],
            payload,
            pd.Timestamp(period.serving_start),
            path,
        )
        factor_impl._validate_manifest_semantics(
            FACTOR_BY_LEAF[leaf],
            variant,
            payload,
            path,
            allow_synthetic=allow_synthetic,
        )
        universe_policy = payload["universe_policy"]
        if not isinstance(universe_policy, Mapping):
            raise ValueError("universe_policy must be mapping")
        if not universe_policy.get("membership_version"):
            raise ValueError("universe_policy missing membership_version")
        if len(str(universe_policy.get("membership_sha256", ""))) != 64:
            raise ValueError("universe_policy membership_sha256 invalid")
        scaler_payload = payload["scaler"]
        if not isinstance(scaler_payload, Mapping):
            raise ValueError("scaler must be mapping")
        _validate_lineage_contract(
            payload["lineage"],
            factor_code=FACTOR_BY_LEAF[leaf],
            train_asof=str(payload["train_asof"]),
            preprocess_hash=str(scaler_payload.get("content_hash", "")),
        )
    except Exception as exc:  # noqa: BLE001 - return all validation issues
        issues.append(f"manifest_semantics_invalid:{type(exc).__name__}:{exc}")
    checkpoints = payload.get("checkpoints") or {}
    if not isinstance(checkpoints, Mapping):
        issues.append("checkpoints_inventory_invalid")
        checkpoints = {}
    if set(checkpoints) != {str(seed) for seed in AB_SEEDS}:
        issues.append("seed_inventory_mismatch")
    for seed in AB_SEEDS:
        item = checkpoints.get(str(seed))
        if not isinstance(item, Mapping):
            continue
        relative = Path(str(item.get("path", "")))
        if (
            relative.is_absolute()
            or len(relative.parts) != 1
            or relative.name in {"", ".", ".."}
        ):
            issues.append(f"seed_{seed}_checkpoint_path_invalid")
            continue
        checkpoint_path = path.parent / relative
        if not checkpoint_path.exists():
            issues.append(f"seed_{seed}_checkpoint_missing")
            continue
        try:
            if int(item.get("size_bytes", -1)) != checkpoint_path.stat().st_size:
                issues.append(f"seed_{seed}_checkpoint_size_mismatch")
        except (TypeError, ValueError):
            issues.append(f"seed_{seed}_checkpoint_size_invalid")
        if item.get("sha256") != _file_sha256(checkpoint_path):
            issues.append(f"seed_{seed}_checkpoint_sha256_mismatch")
        try:
            checkpoint_payload = torch.load(
                checkpoint_path, map_location="cpu", weights_only=False
            )
        except Exception as exc:
            issues.append(f"seed_{seed}_checkpoint_unreadable:{type(exc).__name__}")
            continue
        shared_keys = (
            "checkpoint_version", "code_version", "spec_version", "recipe_version",
            "factor_code", "model_variant", "mode", "year", "expected_seeds",
            "schema_hash", "config_hash", "train_asof", "symbol_universe_asof",
            "label_cutoff", "serving_start", "serving_end", "symbol_count",
            "universe_policy", "eligibility_policy", "scaler", "model_config",
            "timeline", "lineage", "schedule_kind",
        )
        for key in (*shared_keys, "seed", "state_dict"):
            if key not in checkpoint_payload:
                issues.append(f"seed_{seed}_checkpoint_missing_{key}")
        if checkpoint_payload.get("seed") != seed:
            issues.append(f"seed_{seed}_identity_mismatch")
        for key in shared_keys:
            if checkpoint_payload.get(key) != payload.get(key):
                issues.append(f"seed_{seed}_{key}_mismatch")
    if not bool(payload.get("complete")):
        issues.append("ensemble_incomplete")
    return {
        "status": "READY" if not issues else "BLOCK",
        "manifest": str(path),
        "issues": issues,
        "mode": stub.mode,
        "model_variant": variant,
        "serving_start": period.serving_start,
        "serving_end": period.serving_end,
    }


def cmd_validate(args: argparse.Namespace) -> int:
    leaf = args.leaf
    variant = _variant(leaf, args.variant)
    if leaf in STATIC_BLOCKS:
        raise TrainingBlocked(
            STATIC_BLOCKS[leaf]["code"],
            STATIC_BLOCKS[leaf]["message"],
            next=STATIC_BLOCKS[leaf]["next"],
        )
    payload = _validate_manifest(
        Path(args.checkpoint_root),
        leaf,
        variant,
        _period(args.serve_year, args.half),
    )
    _json_print(payload)
    return 0 if payload["status"] == "READY" else 2


def _assert_lf_indexed_materializer() -> None:
    """Check partial-period indices, torch aggregation, common mask and lazy pack."""

    calendar = pd.bdate_range("2018-01-02", periods=320)
    n_symbols = 6
    time_axis = torch.arange(len(calendar), dtype=torch.float32)[:, None]
    symbol_axis = torch.arange(n_symbols, dtype=torch.float32)[None, :]
    open_value = 10.0 + 0.01 * time_axis + 0.07 * symbol_axis
    high = open_value * (1.02 + 0.0001 * symbol_axis)
    low = open_value * (0.98 - 0.0001 * symbol_axis)
    close = open_value * (1.0 + 0.001 * torch.sin(time_axis / 9.0 + symbol_axis))
    vwap = (open_value + high + low + close) / 4.0
    volume = 1000.0 + 3.0 * time_axis + 11.0 * symbol_axis
    amount = vwap * volume
    base = torch.stack((open_value, high, low, close, vwap, volume, amount), dim=-1)
    sample_dates = tuple(pd.Timestamp(value) for value in calendar[-6:])
    indices = _lf_window_indices(calendar, sample_dates)
    sample_positions = [int(calendar.get_loc(value)) for value in sample_dates]
    for sample_index, position in enumerate(sample_positions):
        for name, index_tensor in indices.items():
            visible = index_tensor[sample_index]
            visible = visible[visible >= 0]
            if not len(visible) or int(visible.max()) > position:
                raise AssertionError(f"{name} contains a future or empty LF window")

    weekly_raw = factor_impl.aggregate_lf_period_torch(
        base,
        indices["weekly_index"][:1],
    )[0]
    monthly_raw = factor_impl.aggregate_lf_period_torch(
        base,
        indices["monthly_index"][:1],
    )[0]
    first_position = sample_positions[0]
    symbols = pd.Index([f"S{index:04d}" for index in range(n_symbols)])
    visible_base = base[: first_position + 1].numpy()
    frame_names = ("open", "high", "low", "close", "vwap", "volume", "amount")
    frames = {
        name: pd.DataFrame(
            visible_base[..., field_index],
            index=calendar[: first_position + 1],
            columns=symbols,
        )
        for field_index, name in enumerate(frame_names)
    }
    expected_weekly = factor_impl._period_aggregate(frames, "W", 20)
    expected_monthly = factor_impl._period_aggregate(frames, "M", 12)
    if not torch.allclose(weekly_raw, expected_weekly, atol=2e-4, rtol=2e-6):
        raise AssertionError("torch weekly partial-period aggregation diverged from inference")
    if not torch.allclose(monthly_raw, expected_monthly, atol=2e-4, rtol=2e-6):
        raise AssertionError("torch monthly partial-period aggregation diverged from inference")

    def raw_inputs(sample_index: Tensor) -> dict[str, Tensor]:
        daily_index = indices["daily_index"].index_select(0, sample_index)
        daily = base.index_select(0, daily_index.reshape(-1)).reshape(
            len(sample_index),
            40,
            n_symbols,
            7,
        ).permute(0, 2, 1, 3)[..., :6]
        return {
            "daily": daily,
            "weekly": factor_impl.aggregate_lf_period_torch(
                base,
                indices["weekly_index"].index_select(0, sample_index),
            ),
            "monthly": factor_impl.aggregate_lf_period_torch(
                base,
                indices["monthly_index"].index_select(0, sample_index),
            ),
        }

    probe_inputs = raw_inputs(torch.tensor([0], dtype=torch.long))
    partial = {name: value.clone() for name, value in probe_inputs.items()}
    partial["monthly"][:, -1, 0, 0] = float("nan")
    partial_output, partial_eligible = factor_impl.preprocess_lf_torch(
        partial,
        torch.ones(1, n_symbols, dtype=torch.bool),
    )
    excluded = {name: torch.nan_to_num(value, nan=1e9) for name, value in partial.items()}
    excluded_active = torch.ones(1, n_symbols, dtype=torch.bool)
    excluded_active[:, -1] = False
    excluded_output, _ = factor_impl.preprocess_lf_torch(excluded, excluded_active)
    if bool(partial_eligible[0, -1]):
        raise AssertionError("incomplete LF frequency entered cross-sectional preprocessing")
    for name in ("daily", "weekly", "monthly"):
        if not torch.allclose(
            partial_output[name][:, :-1],
            excluded_output[name][:, :-1],
            atol=1e-5,
            rtol=0.0,
            equal_nan=True,
        ):
            raise AssertionError(f"rejected LF sample contaminated {name} CS features")

    active = torch.ones(len(sample_dates), n_symbols, dtype=torch.bool)
    active[:, -1] = False

    def materialize_lf(
        resident: Mapping[str, Tensor],
        sample_index: Tensor,
    ) -> Mapping[str, Tensor]:
        daily_index = resident["daily_index"].index_select(0, sample_index)
        daily = resident["base"].index_select(0, daily_index.reshape(-1)).reshape(
            len(sample_index),
            40,
            n_symbols,
            7,
        ).permute(0, 2, 1, 3)[..., :6]
        raw = {
            "daily": daily,
            "weekly": factor_impl.aggregate_lf_period_torch(
                resident["base"],
                resident["weekly_index"].index_select(0, sample_index),
            ),
            "monthly": factor_impl.aggregate_lf_period_torch(
                resident["base"],
                resident["monthly_index"].index_select(0, sample_index),
            ),
        }
        normalized, eligible = factor_impl.preprocess_lf_torch(
            raw,
            resident["active"].index_select(0, sample_index) > 0.5,
        )
        return {
            **{
                name: torch.nan_to_num(value, nan=0.0, posinf=0.0, neginf=0.0)
                for name, value in normalized.items()
            },
            "eligible": eligible.to(dtype=base.dtype),
        }

    all_raw = raw_inputs(torch.arange(len(sample_dates), dtype=torch.long))
    _, eligible = factor_impl.preprocess_lf_torch(all_raw, active)
    labels = close[sample_positions]
    labels = labels - labels.mean(dim=1, keepdim=True)
    labels = labels / labels.std(dim=1, keepdim=True, unbiased=False).clamp_min(1e-6)
    pack = IndexedGpuWindowPack.from_data(
        {"base": base, **indices, "active": active},
        labels,
        eligible & torch.isfinite(labels),
        materialize=materialize_lf,
        device="cpu",
        dates=[str(value.date()) for value in sample_dates],
        symbols=[str(value) for value in symbols],
    )
    batch = pack.batch(torch.arange(len(sample_dates), dtype=torch.long))
    if not isinstance(batch.data, Mapping) or set(batch.data) != {
        "daily",
        "weekly",
        "monthly",
        "eligible",
    }:
        raise AssertionError("LF indexed materializer returned the wrong contract")
    train_view = pack.view(0, 4)
    validation_view = pack.view(4, 6)
    if train_view.resident["base"].data_ptr() != validation_view.resident["base"].data_ptr():
        raise AssertionError("LF indexed views duplicated resident daily base")


def cmd_selftest(_args: argparse.Namespace) -> int:
    torch.manual_seed(19)
    np.random.seed(19)
    _assert_lf_indexed_materializer()

    # PIT label ordering: C is part of the historical membership union but is
    # not a member on sampled dates.  Its extreme return must be masked before
    # A/B are cross-sectionally standardized.
    label_calendar = pd.bdate_range("2013-01-01", periods=45)
    steps = np.arange(len(label_calendar), dtype=float)
    label_close = pd.DataFrame(
        {
            "A": np.exp(0.001 * steps),
            "B": np.exp(-0.001 * steps),
            "C": np.exp(0.100 * steps),
        },
        index=label_calendar,
    )
    label_adjustment = pd.DataFrame(
        1.0, index=label_calendar, columns=label_close.columns
    )
    label_membership = pd.DataFrame(
        0.0, index=label_calendar, columns=label_close.columns
    )
    label_membership.loc[:, ["A", "B"]] = 1.0
    label_membership.loc[label_calendar[-1], "C"] = 1.0
    label_columns = _historical_membership_columns(
        label_membership, train_asof=label_calendar[-1].date().isoformat()
    )
    if list(label_columns) != ["A", "B", "C"]:
        raise AssertionError("PIT historical membership union is not authoritative")
    label_frame, label_dates, _, _ = _labels_and_dates(
        label_close,
        label_adjustment,
        label_membership,
        columns=label_columns,
        train_asof=label_calendar[-1].date().isoformat(),
    )
    first_label = label_frame.loc[label_dates[0]]
    if not pd.isna(first_label["C"]):
        raise AssertionError("out-of-universe forward return entered the label")
    if not (
        np.isclose(float(first_label["A"]), 1.0, atol=1e-5)
        and np.isclose(float(first_label["B"]), -1.0, atol=1e-5)
    ):
        raise AssertionError("membership was not applied before label CS zscore")

    probe = torch.randn(1, 5, 20, 16, 6) + 5.0
    probe[0, -1, 0, 0, 0] = float("nan")
    partial_features, partial_eligible = factor_impl.preprocess_15m_torch(
        probe,
        torch.ones(1, 5, dtype=torch.bool),
    )
    excluded_probe = torch.nan_to_num(probe, nan=1e9)
    excluded_active = torch.ones(1, 5, dtype=torch.bool)
    excluded_active[:, -1] = False
    excluded_features, _ = factor_impl.preprocess_15m_torch(
        excluded_probe,
        excluded_active,
    )
    if bool(partial_eligible[0, -1]):
        raise AssertionError("incomplete 15m sample entered cross-sectional preprocessing")
    if not torch.allclose(
        partial_features[:, :-1],
        excluded_features[:, :-1],
        atol=1e-6,
        rtol=0.0,
    ):
        raise AssertionError("rejected 15m sample changed another symbol's CS features")

    n_dates, n_symbols, window = 6, 20, 20
    daily_base = torch.randn(n_dates + window - 1, n_symbols, 16, 6) + 5.0
    window_index = (
        torch.arange(n_dates, dtype=torch.long)[:, None]
        + torch.arange(window, dtype=torch.long)[None, :]
    )
    active = torch.ones(n_dates, n_symbols, dtype=torch.bool)
    active[:, -1] = False

    def materialize_15m(
        resident: Mapping[str, Tensor],
        sample_index: Tensor,
    ) -> Mapping[str, Tensor]:
        indices = resident["window_index"].index_select(0, sample_index)
        selected = resident["daily_base"].index_select(0, indices.reshape(-1))
        selected = selected.reshape(
            indices.shape[0],
            indices.shape[1],
            n_symbols,
            16,
            6,
        ).permute(0, 2, 1, 3, 4)
        selected_active = resident["active"].index_select(0, sample_index) > 0.5
        features, eligible = factor_impl.preprocess_15m_torch(
            selected,
            selected_active,
        )
        return {
            "features": torch.nan_to_num(features, nan=0.0, posinf=0.0, neginf=0.0),
            "eligible": eligible.to(dtype=features.dtype),
        }

    last_bar = daily_base[window - 1 : window - 1 + n_dates, :, -1]
    labels = last_bar[..., 3] - 0.25 * last_bar[..., 0]
    labels = labels - labels.mean(dim=1, keepdim=True)
    labels = labels / labels.std(dim=1, keepdim=True, unbiased=False).clamp_min(1e-6)
    all_features, all_eligible = factor_impl.preprocess_15m_torch(
        daily_base.unfold(0, window, 1).permute(0, 1, 4, 2, 3),
        active,
    )
    del all_features
    mask = all_eligible & torch.isfinite(labels)
    indexed = IndexedGpuWindowPack.from_data(
        {
            "daily_base": daily_base,
            "window_index": window_index,
            "active": active,
        },
        labels,
        mask,
        materialize=materialize_15m,
        device="cpu",
        dates=[f"2019-01-{day:02d}" for day in range(2, 8)],
        symbols=[f"S{index:04d}" for index in range(n_symbols)],
    )
    train = indexed.view(0, 4)
    validation = indexed.view(4, 6)
    if train.resident["daily_base"].data_ptr() != validation.resident["daily_base"].data_ptr():
        raise AssertionError("train/validation indexed views duplicated the resident 15m base")
    period = _period(2020, "h1")
    model_config = _model_config("15m", "gru", batch_dates=1)
    prepared = PreparedData(
        train=train,
        validation=validation,
        label_start="2019-01-03",
        label_cutoff="2019-12-20",
        train_dates=tuple(str(value) for value in train.dates or ()),
        validation_dates=tuple(str(value) for value in validation.dates or ()),
    )
    selftest_lineage = _selftest_lineage("15m", period)
    membership_sha256 = _stable_hash(
        {
            "kind": "synthetic_selftest_membership",
            "dates": [*prepared.train_dates, *prepared.validation_dates],
            "symbols": list(train.symbols or ()),
        }
    )
    with TemporaryDirectory(prefix="aqh_train_fullfreq_") as tmp:
        for seed in AB_SEEDS:
            metadata = _metadata(
                "15m",
                "gru",
                period,
                seed,
                prepared,
                model_config,
                lineage=selftest_lineage,
                membership_version="selftest.membership.v1",
                membership_sha256=membership_sha256,
                artifact_purpose="selftest_only",
                runtime_overrides={
                    "learning_rate": LEARNING_RATE,
                    "epochs": 1,
                    "patience": 3,
                    "min_delta": 0.0,
                    "gradient_clip": None,
                    "maximize_metric": True,
                    "batch_dates": 1,
                    "shuffle_dates": False,
                },
            )
            torch.manual_seed(seed + 101)
            model = factor_impl.build_model("HT_FULLFREQ_15M", "gru", model_config)
            result = train_model(
                model,
                torch.optim.Adam(model.parameters(), lr=LEARNING_RATE),
                train,
                checkpoint_root=tmp,
                metadata=metadata,
                config=TrainConfig(
                    epochs=1,
                    batch_dates=1,
                    patience=3,
                    shuffle_dates=False,
                ),
                validation_pack=validation,
                forward_fn=_single_input_forward,
            )
            if result.resume_path.exists():
                raise AssertionError("formal checkpoint must remove resume file")
        manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
        if not manifest["complete"] or manifest["schedule_kind"] != "half_year":
            raise AssertionError("half-year manifest completeness failed")
        if tuple(manifest["expected_seeds"]) != AB_SEEDS:
            raise AssertionError("A/B complete-seed contract failed")
        if manifest["model_variant"] != "gru" or manifest["mode"] != "15m_gru_serve_h1":
            raise AssertionError("variant/mode identity failed")
        if manifest["config_hash"] != factor_impl.config_hash(manifest["model_config"]):
            raise AssertionError("factor.py config_hash gate would reject manifest")
        if manifest["schema_hash"] != factor_impl.schema_hash("HT_FULLFREQ_15M"):
            raise AssertionError("factor.py schema_hash gate would reject manifest")
        validated = _validate_manifest(
            Path(tmp),
            "15m",
            "gru",
            period,
            allow_synthetic=True,
        )
        if validated["status"] != "READY":
            raise AssertionError(f"manifest validation failed: {validated}")
        for seed in AB_SEEDS:
            seed_metadata = CheckpointMetadata(
                **{**metadata.__dict__, "seed": seed}
            )
            if not checkpoint_file(tmp, seed_metadata).exists():
                raise AssertionError(f"checkpoint missing for seed {seed}")
        previous_root = os.environ.get("AQH_HT_FULLFREQ_CHIP_CHECKPOINT_DIR")
        os.environ["AQH_HT_FULLFREQ_CHIP_CHECKPOINT_DIR"] = tmp
        factor_impl._MODEL_CACHE.clear()
        try:
            try:
                factor_impl._exact_models(
                    "HT_FULLFREQ_15M",
                    ("gru",),
                    pd.Timestamp("2020-03-02"),
                    AB_SEEDS,
                )
            except ValueError as exc:
                if "non-formal checkpoint purpose" not in str(exc):
                    raise
            else:
                raise AssertionError("production loader accepted selftest checkpoints")
            exact = factor_impl._exact_models(
                "HT_FULLFREQ_15M",
                ("gru",),
                pd.Timestamp("2020-03-02"),
                AB_SEEDS,
                allow_synthetic=True,
            )
            if len(exact["gru"]) != len(AB_SEEDS):
                raise AssertionError("factor.py exact-period seed loader failed")
        finally:
            factor_impl._MODEL_CACHE.clear()
            if previous_root is None:
                os.environ.pop("AQH_HT_FULLFREQ_CHIP_CHECKPOINT_DIR", None)
            else:
                os.environ["AQH_HT_FULLFREQ_CHIP_CHECKPOINT_DIR"] = previous_root

    # Objective wiring must retain all three task IC terms and correlation penalty.
    lf_model = factor_impl.build_model(
        "HT_FULLFREQ_LF_MT",
        "multitask",
        _model_config("lf", "multitask", batch_dates=1),
    )
    lf_data = {
        "daily": torch.randn(1, n_symbols, 40, 6),
        "weekly": torch.randn(1, n_symbols, 20, 6),
        "monthly": torch.randn(1, n_symbols, 12, 6),
        "eligible": torch.ones(1, n_symbols),
    }
    lf_forward, lf_loss = _lf_objective()
    prediction = lf_forward(lf_model, lf_data)
    loss = lf_loss(prediction, labels[:1], torch.ones(1, n_symbols, dtype=torch.bool))
    if not torch.isfinite(loss):
        raise AssertionError("LF objective is not finite")
    loss.backward()

    if dependency_plan(_SelftestAdapter(), "30m")["status"] != "BLOCK":
        raise AssertionError("30m must remain blocked")
    if dependency_plan(_SelftestAdapter(), "hf")["status"] != "BLOCK":
        raise AssertionError("HF must remain blocked")
    lf_plan = dependency_plan(_SelftestAdapter(), "lf")
    if any(
        block["code"] == "LF_252_ROW_CONSTRUCT_CONTRACT_PENDING"
        for block in lf_plan["blocks"]
    ):
        raise AssertionError("obsolete LF 252-row approximation block remains")
    if not any(
        block["code"] == "P14_GPU_WINDOW_PACK_PENDING"
        for block in lf_plan["blocks"]
    ):
        raise AssertionError("LF formal P14 GPU window-pack block is missing")
    plan_15m = dependency_plan(_SelftestAdapter(), "15m")
    if not any(
        block["code"] == "P14_GPU_WINDOW_PACK_PENDING"
        for block in plan_15m["blocks"]
    ):
        raise AssertionError("formal P14 GPU window-pack block is missing")
    try:
        _block_p14_formal_training()
    except TrainingBlocked as exc:
        if exc.code != "P14_GPU_WINDOW_PACK_PENDING":
            raise AssertionError("formal train raised the wrong hard block") from exc
    else:
        raise AssertionError("formal P14 training gate did not block")
    print("train_fullfreq selftest PASS")
    return 0


class _SelftestAdapter:
    def exists(self, _name: str) -> bool:
        return True

    def list_matching(self, pattern: str) -> list[str]:
        return [pattern.replace("*", "2019")]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    plan = subparsers.add_parser("plan", help="read-only matrix/BLOCK readiness plan")
    plan.add_argument("--leaf", choices=tuple(FACTOR_BY_LEAF), required=True)
    plan.add_argument("--serve-year", type=int, required=True)
    plan.add_argument("--half", choices=("h1", "h2"), required=True)
    plan.add_argument("--matrix-root", default=".data/matrix")
    plan.set_defaults(func=cmd_plan)

    status = subparsers.add_parser(
        "status",
        help="report formal-training hard blocks without matrix/artifact I/O",
    )
    status.set_defaults(func=cmd_status)

    train = subparsers.add_parser(
        "train",
        help="BLOCKED: formal training awaits P14 GPU window-pack + real lineage",
    )
    train.add_argument("--leaf", choices=tuple(FACTOR_BY_LEAF), required=True)
    train.add_argument("--variant", choices=("gru", "patch1", "patch2", "multitask"))
    train.add_argument("--serve-year", type=int, required=True)
    train.add_argument("--half", choices=("h1", "h2"), required=True)
    train.add_argument("--seed", type=int, required=True)
    train.add_argument("--matrix-root", default=".data/matrix")
    train.add_argument("--checkpoint-root", required=True)
    train.add_argument("--device", default="cuda")
    train.add_argument("--batch-dates", type=int, default=1)
    train.set_defaults(func=cmd_train)

    validate = subparsers.add_parser("validate", help="validate exact-period seed inventory")
    validate.add_argument("--leaf", choices=tuple(FACTOR_BY_LEAF), required=True)
    validate.add_argument("--variant", choices=("gru", "patch1", "patch2", "multitask"))
    validate.add_argument("--serve-year", type=int, required=True)
    validate.add_argument("--half", choices=("h1", "h2"), required=True)
    validate.add_argument("--checkpoint-root", required=True)
    validate.set_defaults(func=cmd_validate)

    selftest = subparsers.add_parser("selftest", help="CPU-only temporary checkpoint test")
    selftest.set_defaults(func=cmd_selftest)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except TrainingBlocked as exc:
        _json_print(exc.payload())
        return 2


if __name__ == "__main__":
    sys.exit(main())

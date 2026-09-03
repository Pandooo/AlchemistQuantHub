#!/usr/bin/env python3
"""Train the SPEC v0.2 chip-age model from AQH matrices only.

The only formal target implemented here is ``HT_CHIP_LAYER`` (four chip-age
channels).  Investor-type and dynamic-flow models remain explicit data-contract
blocks.  This trainer never reads raw/cache/score artifacts and never exports
predictions; its only persistent outputs are exact-period checkpoints and their
manifests under an explicitly supplied checkpoint root.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import pandas as pd
import torch
from torch import Tensor, nn

import factor as factor_impl
from factor import (
    ADJ_1D,
    CLOSE_1D,
    HIGH_1D,
    LOW_1D,
    SUSPENDED_1D,
    TURNOVER_1D,
    VWAP_1D,
    _exact_models,
    build_chip_age_history_golden,
    build_chip_age_input,
    build_model,
)
from train_common import (
    CheckpointMetadata,
    GpuPack,
    TrainConfig,
    train_model,
)
from quant_core.matrix import MatrixAdapter


FACTOR_CODE = "HT_CHIP_LAYER"
MODEL_VARIANT = "chip"
MODE = "chip_age_annual"
EXPECTED_SEEDS = (0, 1, 2, 3, 4)
UNIVERSE_FIELD = "gild_cn_eq_stock_universe_1d_csi_all_member"
LABEL_HORIZON = 10
TRAIN_YEARS = 10
VALIDATION_YEARS = 1
MIN_FEATURE_HISTORY = 130
LEARNING_RATE = 1e-3
WEIGHT_DECAY = 1e-4
TRAIN_AGE_BLOCKER = "P14_GPU_WINDOW_PACK_PENDING"
FORMAL_LINEAGE_BLOCKER = "MATRIX_LINEAGE_METADATA_PENDING"
CHIP_STATE_BLOCKERS = (
    factor_impl.CHIP_EXACT_REBIN_BLOCKER,
    factor_impl.CHIP_INFERENCE_BLOCKER,
    factor_impl.CHIP_GENESIS_BLOCKER,
)

SCALER_BASE = {
    "kind": "online_chip_joint_normalization_sqrt",
    "fit": "none",
    "price_grid": {"bins": 32, "log_range": [-0.7, 0.7]},
}
ELIGIBILITY_POLICY = {
    "universe_membership": UNIVERSE_FIELD,
    "finite_chip_tensor": True,
    "finite_label": True,
    "label_horizon": "T+1_to_T+11",
    "label_end_not_after_train_asof": True,
}

MATRIX_FIELDS = (
    LOW_1D,
    HIGH_1D,
    CLOSE_1D,
    VWAP_1D,
    TURNOVER_1D,
    ADJ_1D,
    SUSPENDED_1D,
)


def _model_config(
    *,
    epochs: int,
    patience: int,
    batch_dates: int,
    min_delta: float,
    gradient_clip: float | None,
    shuffle_dates: bool,
    maximize_metric: bool = True,
) -> dict[str, Any]:
    """Resolve the complete seed-independent recipe hashed by checkpoints."""

    frozen = factor_impl.frozen_model_recipe(FACTOR_CODE, MODEL_VARIANT)
    return {
        **frozen,
        "resolved_training": {
            "seed_independent": True,
            "expected_seeds": list(EXPECTED_SEEDS),
            "optimizer": {
                "name": "AdamW",
                "learning_rate": LEARNING_RATE,
                "weight_decay": WEIGHT_DECAY,
            },
            "loss": "negative_cross_sectional_ic",
            "label": {
                "return": "adjusted_close_T+1_to_T+11",
                "cross_sectional_zscore": True,
                "horizon_trading_days": LABEL_HORIZON,
            },
            "split": {
                "train_years": TRAIN_YEARS,
                "validation_years": VALIDATION_YEARS,
                "test_years": 1,
                "schedule_kind": "annual",
                "sample_step_trading_days": 1,
            },
            "epochs": int(epochs),
            "patience": int(patience),
            "batch_dates": int(batch_dates),
            "min_delta": float(min_delta),
            "gradient_clip": None if gradient_clip is None else float(gradient_clip),
            "shuffle_dates": bool(shuffle_dates),
            "maximize_metric": bool(maximize_metric),
        },
    }


def _scaler_contract(fit_cutoff: str) -> dict[str, Any]:
    payload = {**SCALER_BASE, "fit_cutoff": str(fit_cutoff)}
    return {**payload, "content_hash": factor_impl.config_hash(payload)}


def _stable_sha256(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _symbol_hash(symbols: Sequence[str]) -> str:
    return factor_impl.symbol_inventory_hash(symbols)


def _universe_policy(
    *,
    membership_cutoff: str,
    symbols: Sequence[str],
    membership_version: str,
    membership_sha256: str,
) -> dict[str, Any]:
    if len(str(membership_sha256)) != 64:
        raise ValueError("membership_sha256 must be a 64-character SHA256")
    symbol_inventory = sorted({str(symbol) for symbol in symbols})
    if not symbol_inventory:
        raise ValueError("symbol inventory must be non-empty")
    return {
        "source": UNIVERSE_FIELD,
        "code": "csi_all",
        "pit": True,
        "dense_matrix": False,
        "membership_dataset": UNIVERSE_FIELD,
        "membership_version": str(membership_version),
        "membership_sha256": str(membership_sha256),
        "membership_cutoff": str(membership_cutoff),
        "symbol_inventory": symbol_inventory,
        "symbol_hash": _symbol_hash(symbol_inventory),
    }


def _lineage_contract(
    *,
    matrix_names: Sequence[str],
    matrix_versions: Mapping[str, str],
    matrix_schema_hashes: Mapping[str, str],
    coverage_cutoff: str,
    preprocess_hash: str,
    units: Mapping[str, str],
    adjustment: Mapping[str, Any],
    source: str,
) -> dict[str, Any]:
    names = tuple(str(name) for name in matrix_names)
    if not names or len(set(names)) != len(names):
        raise ValueError("matrix_names must be non-empty and unique")
    for label, values in (
        ("matrix_versions", matrix_versions),
        ("matrix_schema_hashes", matrix_schema_hashes),
        ("units", units),
    ):
        missing = sorted(set(names).difference(values))
        if missing:
            raise ValueError(f"{label} missing matrices: {missing}")
    if any(len(str(matrix_schema_hashes[name])) != 64 for name in names):
        raise ValueError("every matrix schema hash must be a 64-character SHA256")
    return {
        "matrix_names": list(names),
        "matrix_versions": {name: str(matrix_versions[name]) for name in names},
        "matrix_schema_hashes": {
            name: str(matrix_schema_hashes[name]) for name in names
        },
        "coverage_cutoff": str(coverage_cutoff),
        "feature_order_hash": factor_impl.schema_hash(FACTOR_CODE),
        "preprocess_hash": str(preprocess_hash),
        "units": {name: str(units[name]) for name in names},
        "adjustment": dict(adjustment),
        "source": str(source),
    }


def _log(message: str) -> None:
    print(f"[train_chip] {message}", flush=True)


def _normalize_panel(frame: pd.DataFrame, name: str) -> pd.DataFrame:
    """Normalize a MatrixAdapter result without introducing future fills."""

    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError(f"matrix {name!r} is empty or not a DataFrame")
    value = frame.copy()
    if isinstance(value.index, pd.MultiIndex):
        if value.index.nlevels != 2:
            raise ValueError(f"matrix {name!r} must have a two-level PIT index")
        level = "ann_date" if "ann_date" in value.index.names else 0
        value.index = pd.to_datetime(value.index.get_level_values(level))
        value = value[~value.index.duplicated(keep="last")]
    else:
        value.index = pd.to_datetime(value.index)
    if value.index.has_duplicates:
        raise ValueError(f"matrix {name!r} has duplicate visible dates")
    value.columns = pd.Index([str(column) for column in value.columns], name="symbol")
    if value.columns.has_duplicates:
        raise ValueError(f"matrix {name!r} has duplicate symbols")
    return value.sort_index().sort_index(axis=1)


def _load_matrix_panels() -> dict[str, pd.DataFrame]:
    adapter = MatrixAdapter()
    names = (*MATRIX_FIELDS, UNIVERSE_FIELD)
    panels: dict[str, pd.DataFrame] = {}
    for name in names:
        _log(f"loading matrix {name}")
        panels[name] = _normalize_panel(
            adapter.get_matrix(name, warn_stale=False),
            name,
        )
    return _align_panels(panels)


def _align_panels(panels: Mapping[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    if set(panels) != {*MATRIX_FIELDS, UNIVERSE_FIELD}:
        missing = sorted({*MATRIX_FIELDS, UNIVERSE_FIELD}.difference(panels))
        raise ValueError(f"training panels missing fields: {missing}")
    dates: pd.DatetimeIndex | None = None
    symbols: pd.Index | None = None
    for frame in panels.values():
        index = pd.DatetimeIndex(frame.index)
        columns = pd.Index([str(column) for column in frame.columns])
        dates = index if dates is None else dates.intersection(index, sort=False)
        symbols = columns if symbols is None else symbols.intersection(columns, sort=False)
    if dates is None or symbols is None or dates.empty or symbols.empty:
        raise ValueError("chip training matrices have no common date/symbol coverage")
    dates = dates.sort_values()
    symbols = symbols.sort_values()
    return {
        name: frame.reindex(index=dates, columns=symbols)
        for name, frame in panels.items()
    }


def _parse_iso_date(value: str, field: str) -> pd.Timestamp:
    try:
        result = pd.Timestamp(value).normalize()
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"{field} must be an ISO date, got {value!r}") from exc
    if str(result.date()) != str(value)[:10]:
        raise ValueError(f"{field} must be YYYY-MM-DD, got {value!r}")
    return result


def _parse_seeds(value: str) -> tuple[int, ...]:
    seeds = tuple(int(item.strip()) for item in value.split(",") if item.strip())
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("--seeds must contain unique comma-separated integers")
    unknown = sorted(set(seeds).difference(EXPECTED_SEEDS))
    if unknown:
        raise ValueError(f"unsupported seeds {unknown}; expected subset of {EXPECTED_SEEDS}")
    return seeds


def _cross_sectional_zscore(values: pd.DataFrame, membership: pd.DataFrame) -> pd.DataFrame:
    result = pd.DataFrame(np.nan, index=values.index, columns=values.columns, dtype=float)
    for date_value in values.index:
        row = pd.to_numeric(values.loc[date_value], errors="coerce").astype(float)
        member = membership.loc[date_value].fillna(0).astype(float) > 0
        valid = member & row.notna() & np.isfinite(row)
        if int(valid.sum()) < 2:
            continue
        std = float(row.loc[valid].std(ddof=0))
        if not np.isfinite(std) or std <= 0.0:
            continue
        result.loc[date_value, valid] = (
            row.loc[valid] - float(row.loc[valid].mean())
        ) / std
    return result


def _label_frame(
    close: pd.DataFrame,
    adj: pd.DataFrame,
    membership: pd.DataFrame,
) -> pd.DataFrame:
    adjusted_close = close.astype(float) * adj.astype(float)
    # Signal is observed at T close; label is the endpoint return T+1 close -> T+11 close.
    forward = adjusted_close.shift(-11) / adjusted_close.shift(-1) - 1.0
    return _cross_sectional_zscore(forward, membership)


def _eligible_positions(
    dates: pd.DatetimeIndex,
    *,
    serving_year: int,
    train_asof: pd.Timestamp,
) -> tuple[list[int], list[int], pd.Timestamp]:
    years = dates.year
    train_start_year = serving_year - TRAIN_YEARS - VALIDATION_YEARS
    train_end_year = serving_year - VALIDATION_YEARS - 1
    validation_year = serving_year - 1
    train: list[int] = []
    validation: list[int] = []
    label_end_dates: list[pd.Timestamp] = []
    for position, date_value in enumerate(dates):
        if position < MIN_FEATURE_HISTORY - 1 or position + 11 >= len(dates):
            continue
        label_end = dates[position + 11]
        if label_end > train_asof:
            continue
        if train_start_year <= date_value.year <= train_end_year:
            train.append(position)
            label_end_dates.append(label_end)
        elif date_value.year == validation_year:
            validation.append(position)
            label_end_dates.append(label_end)
    observed_train_years = sorted({dates[position].year for position in train})
    expected_train_years = list(range(train_start_year, train_end_year + 1))
    if observed_train_years != expected_train_years:
        raise RuntimeError(
            "10-year training coverage is incomplete: "
            f"expected={expected_train_years}, observed={observed_train_years}"
        )
    if not validation:
        raise RuntimeError(f"validation year {validation_year} has no eligible samples")
    if not label_end_dates:
        raise RuntimeError("no labels satisfy label_end <= train_asof")
    return train, validation, max(label_end_dates)


def _feature_samples(
    panels: Mapping[str, pd.DataFrame],
    positions: Sequence[int],
) -> Tensor:
    """Exercise factor.py's blocked reference builder on small synthetic data."""

    samples: list[Tensor] = []
    fields = {name: panels[name] for name in MATRIX_FIELDS}
    total = len(positions)
    for order, position in enumerate(positions, start=1):
        visible = {name: frame.iloc[: position + 1] for name, frame in fields.items()}
        tensor, columns = build_chip_age_input(visible)
        expected_columns = pd.Index(panels[CLOSE_1D].columns)
        if not columns.equals(expected_columns):
            raise ValueError("factor.py chip builder changed symbol order")
        if tensor.shape[1:] != (30, 4, 32):
            raise ValueError(f"unexpected chip tensor shape: {tuple(tensor.shape)}")
        samples.append(tensor)
        if order == 1 or order % 20 == 0 or order == total:
            _log(f"feature build {order}/{total}: {panels[CLOSE_1D].index[position].date()}")
    if not samples:
        raise RuntimeError("no chip feature samples were built")
    return torch.stack(samples, dim=0)


def _model_forward(model: nn.Module, data: Tensor | Mapping[str, Tensor]) -> Tensor:
    if not isinstance(data, Mapping) or set(data) != {"chip", "eligible"}:
        raise TypeError("HT_CHIP_LAYER expects {'chip', 'eligible'} GPU-resident inputs")
    chip = data["chip"]
    eligible = data["eligible"].to(dtype=torch.bool)
    if chip.ndim != 5:
        raise ValueError(f"expected date,symbol,30,4,32 tensor; got {tuple(chip.shape)}")
    if eligible.shape != chip.shape[:2]:
        raise ValueError("eligible mask must match the chip tensor's date x symbol dimensions")
    rows: list[Tensor] = []
    for date_index in range(chip.shape[0]):
        valid = eligible[date_index]
        prediction = torch.full(
            (chip.shape[1],),
            float("nan"),
            dtype=chip.dtype,
            device=chip.device,
        )
        if int(valid.sum()) >= 2:
            prediction[valid] = model(chip[date_index, valid]).squeeze(-1)
        rows.append(prediction)
    return torch.stack(rows, dim=0)


def _make_pack(
    features: Tensor,
    positions: Sequence[int],
    panels: Mapping[str, pd.DataFrame],
    labels: pd.DataFrame,
    *,
    device: str,
) -> GpuPack:
    dates = pd.DatetimeIndex(panels[CLOSE_1D].index)
    symbols = pd.Index(panels[CLOSE_1D].columns)
    selected_dates = dates[list(positions)]
    selected_labels = labels.iloc[list(positions)].to_numpy(dtype=np.float32)
    membership = (
        panels[UNIVERSE_FIELD].iloc[list(positions)].fillna(0).to_numpy(dtype=float) > 0
    )
    finite_features = torch.isfinite(features).flatten(start_dim=2).all(dim=2).cpu().numpy()
    model_eligible = membership & finite_features
    mask = model_eligible & np.isfinite(selected_labels)
    # Masked samples must not inject NaN into CNN/BN. They remain excluded from every IC/loss.
    clean_features = torch.nan_to_num(features, nan=0.0, posinf=0.0, neginf=0.0)
    return GpuPack.from_data(
        {
            "chip": clean_features,
            "eligible": model_eligible.astype(np.float32),
        },
        selected_labels,
        mask,
        device=device,
        dates=[str(value.date()) for value in selected_dates],
        symbols=[str(value) for value in symbols],
    )


def _timeline_from_positions(
    dates: pd.DatetimeIndex,
    train_positions: Sequence[int],
    validation_positions: Sequence[int],
    *,
    label_cutoff: pd.Timestamp,
    serving_start: pd.Timestamp,
    serving_end: pd.Timestamp,
) -> dict[str, str]:
    if not train_positions or not validation_positions:
        raise ValueError("timeline requires non-empty train and validation positions")
    first_signal = min(int(position) for position in train_positions)
    if first_signal + 1 >= len(dates):
        raise ValueError("timeline has no T+1 label start")
    return {
        "train_start": str(dates[first_signal].date()),
        "train_end": str(dates[max(int(position) for position in train_positions)].date()),
        "validation_start": str(
            dates[min(int(position) for position in validation_positions)].date()
        ),
        "validation_end": str(
            dates[max(int(position) for position in validation_positions)].date()
        ),
        "label_start": str(dates[first_signal + 1].date()),
        "label_end": str(label_cutoff.date()),
        "test_start": str(serving_start.date()),
        "test_end": str(serving_end.date()),
    }


def _formal_universe_policy(
    *,
    membership_cutoff: pd.Timestamp,
    symbols: Sequence[str],
) -> dict[str, Any]:
    del membership_cutoff, symbols
    raise RuntimeError(
        f"{FORMAL_LINEAGE_BLOCKER}: formal membership_version and "
        "membership_sha256 must come from audited matrix metadata; do not infer "
        "them from a loaded DataFrame"
    )


def _formal_lineage(
    *,
    coverage_cutoff: pd.Timestamp,
    preprocess_hash: str,
) -> dict[str, Any]:
    del coverage_cutoff, preprocess_hash
    raise RuntimeError(
        f"{FORMAL_LINEAGE_BLOCKER}: formal matrix_versions, matrix_schema_hashes, "
        "coverage cutoff, units, and adjustment metadata are not yet supplied by "
        "the matrix metadata contract; no placeholder hashes are permitted"
    )


def _metadata(
    *,
    serving_year: int,
    seed: int,
    serving_start: pd.Timestamp,
    serving_end: pd.Timestamp,
    train_asof: pd.Timestamp,
    symbol_universe_asof: pd.Timestamp,
    label_cutoff: pd.Timestamp,
    symbol_count: int,
    universe_policy: Mapping[str, Any],
    scaler: Mapping[str, Any],
    model_config: Mapping[str, Any],
    timeline: Mapping[str, Any],
    lineage: Mapping[str, Any],
    artifact_purpose: str = "formal",
) -> CheckpointMetadata:
    return CheckpointMetadata(
        checkpoint_version=factor_impl.CHECKPOINT_VERSION,
        code_version=factor_impl.VERSION,
        spec_version=factor_impl.VERSION,
        recipe_version=factor_impl.MODEL_RECIPE_VERSION,
        factor_code=FACTOR_CODE,
        model_variant=MODEL_VARIANT,
        mode=MODE,
        year=serving_year,
        seed=seed,
        expected_seeds=EXPECTED_SEEDS,
        schema_hash=factor_impl.schema_hash(FACTOR_CODE),
        config_hash=factor_impl.config_hash(model_config),
        train_asof=str(train_asof.date()),
        symbol_universe_asof=str(symbol_universe_asof.date()),
        label_cutoff=str(label_cutoff.date()),
        serving_start=str(serving_start.date()),
        serving_end=str(serving_end.date()),
        symbol_count=symbol_count,
        universe_policy=dict(universe_policy),
        eligibility_policy={
            **ELIGIBILITY_POLICY,
            "artifact_purpose": str(artifact_purpose),
        },
        scaler=dict(scaler),
        model_config=dict(model_config),
        timeline=dict(timeline),
        lineage=dict(lineage),
        schedule_kind="annual",
    )


def cmd_train_age(args: argparse.Namespace) -> int:
    del args
    raise RuntimeError(
        f"{TRAIN_AGE_BLOCKER}: formal train-age is disabled before any matrix "
        "load or checkpoint write until an exact fixed-genesis chip projection "
        "base can feed the validated indexed GPU window pack"
    )


def _synthetic_panels(n_dates: int = 145, n_symbols: int = 8) -> dict[str, pd.DataFrame]:
    dates = pd.bdate_range("2018-01-02", periods=n_dates)
    symbols = pd.Index([f"S{index:04d}.XSHG" for index in range(n_symbols)])
    time_axis = np.arange(n_dates, dtype=float)[:, None]
    symbol_axis = np.arange(n_symbols, dtype=float)[None, :]
    close = 10.0 + 0.012 * time_axis + 0.08 * symbol_axis
    oscillation = 0.002 * np.sin(time_axis / 7.0 + symbol_axis / 5.0)
    low = close * (0.985 + oscillation)
    high = close * (1.015 + oscillation)
    vwap = (low + high + close) / 3.0
    turnover = 0.8 + 0.2 * np.cos(time_axis / 11.0 + symbol_axis / 3.0)
    adj = np.ones_like(close)

    def frame(values: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(values, index=dates, columns=symbols)

    panels = {
        LOW_1D: frame(low),
        HIGH_1D: frame(high),
        CLOSE_1D: frame(close),
        VWAP_1D: frame(vwap),
        TURNOVER_1D: frame(turnover),
        ADJ_1D: frame(adj),
        SUSPENDED_1D: frame(np.zeros_like(close)),
        UNIVERSE_FIELD: frame(np.ones_like(close)),
    }
    return _align_panels(panels)


def _assert_chip_golden_oracle() -> None:
    """Exercise the exact bounded oracle at the information-loss boundaries."""

    def single_symbol_panels() -> dict[str, pd.DataFrame]:
        return _synthetic_panels(n_dates=130, n_symbols=1)

    def assign(
        panels: Mapping[str, pd.DataFrame],
        field: str,
        values: np.ndarray,
    ) -> None:
        panels[field].iloc[:, 0] = np.asarray(values, dtype=float)

    # A cohort that spent a day beyond the left grid tail must return to its
    # physical-price bin when the reference close returns.  Recursive 32-bin
    # shifting cannot pass this case because the tail location was discarded.
    tail_case = single_symbol_panels()
    reference = np.full(130, 1000.0)
    reference[0] = 1.0
    reference[-1] = 1.0
    for field in (LOW_1D, HIGH_1D, VWAP_1D):
        assign(tail_case, field, reference)
    assign(tail_case, CLOSE_1D, reference)
    turnover = np.zeros(130)
    turnover[0] = 50.0
    assign(tail_case, TURNOVER_1D, turnover)
    tail_history, _ = build_chip_age_history_golden(tail_case, tail=2)
    tail_mass = tail_history.square().numpy()
    center_bin = int(
        np.clip(
            np.searchsorted(factor_impl.PRICE_BIN_EDGES, 0.0, side="right") - 1,
            0,
            factor_impl.PRICE_BINS - 1,
        )
    )
    if int(np.argmax(tail_mass[0, 0, 3])) != 0:
        raise AssertionError("golden oracle did not preserve the out-of-grid left tail")
    if int(np.argmax(tail_mass[1, 0, 3])) != center_bin:
        raise AssertionError("golden oracle lost physical tail position on grid return")

    # Calendar age advances through a suspension even though turnover is zero.
    suspension_case = single_symbol_panels()
    for field in (LOW_1D, HIGH_1D, CLOSE_1D, VWAP_1D, ADJ_1D):
        assign(suspension_case, field, np.ones(130))
    turnover = np.zeros(130)
    turnover[0] = 50.0
    assign(suspension_case, TURNOVER_1D, turnover)
    suspended = np.zeros(130)
    suspended[1:3] = 1.0
    assign(suspension_case, SUSPENDED_1D, suspended)
    suspension_history, _ = build_chip_age_history_golden(suspension_case)
    suspension_mass = suspension_history.square().numpy()
    if not np.isclose(suspension_mass[1, 0, 0].sum(), 1.0, atol=1e-6):
        raise AssertionError("age-2 cohort left the [1,2] group during suspension")
    if not np.isclose(suspension_mass[2, 0, 1].sum(), 1.0, atol=1e-6):
        raise AssertionError("suspension did not migrate age 2 to age 3")
    if not np.isclose(suspension_mass[9, 0, 1].sum(), 1.0, atol=1e-6):
        raise AssertionError("age-10 cohort left the [3,10] group")
    if not np.isclose(suspension_mass[10, 0, 2].sum(), 1.0, atol=1e-6):
        raise AssertionError("age 10 did not migrate to age 11")
    if not np.isclose(suspension_mass[99, 0, 2].sum(), 1.0, atol=1e-6):
        raise AssertionError("age-100 cohort left the [11,100] group")
    if not np.isclose(suspension_mass[100, 0, 3].sum(), 1.0, atol=1e-6):
        raise AssertionError("age 100 did not migrate to age 101+")

    # tau=1 clears every older cohort before inserting the target-day cohort.
    clear_case = single_symbol_panels()
    price = np.ones(130)
    price[1:] = 2.0
    for field in (LOW_1D, HIGH_1D, CLOSE_1D, VWAP_1D):
        assign(clear_case, field, price)
    assign(clear_case, ADJ_1D, np.ones(130))
    turnover = np.zeros(130)
    turnover[0] = 50.0
    turnover[1] = 100.0
    assign(clear_case, TURNOVER_1D, turnover)
    clear_history, _ = build_chip_age_history_golden(clear_case)
    clear_mass = clear_history.square().numpy()
    if not np.isclose(clear_mass[1, 0, 0].sum(), 1.0, atol=1e-6):
        raise AssertionError("tau=1 did not leave exactly one normalized new cohort")
    if not np.isclose(clear_mass[1, 0, 1:].sum(), 0.0, atol=1e-6):
        raise AssertionError("tau=1 retained an older age group")

    # A split-adjustment jump that preserves absolute adjusted prices must not
    # change any projected feature.
    baseline = single_symbol_panels()
    adjusted = single_symbol_panels()
    for panels in (baseline, adjusted):
        turnover = np.zeros(130)
        turnover[0] = 50.0
        assign(panels, TURNOVER_1D, turnover)
        assign(panels, SUSPENDED_1D, np.zeros(130))
    for field in (LOW_1D, HIGH_1D, CLOSE_1D, VWAP_1D):
        assign(baseline, field, np.full(130, 10.0))
        split_price = np.full(130, 5.0)
        split_price[0] = 10.0
        assign(adjusted, field, split_price)
    assign(baseline, ADJ_1D, np.ones(130))
    split_adj = np.full(130, 2.0)
    split_adj[0] = 1.0
    assign(adjusted, ADJ_1D, split_adj)
    baseline_history, _ = build_chip_age_history_golden(baseline, tail=1)
    adjusted_history, _ = build_chip_age_history_golden(adjusted, tail=1)
    if not torch.allclose(baseline_history, adjusted_history, atol=1e-6, rtol=0.0):
        raise AssertionError("absolute adjusted-price invariance failed")

    random_history, _ = build_chip_age_history_golden(_synthetic_panels())
    mass = random_history.square().sum(dim=(2, 3))
    finite = torch.isfinite(mass)
    if not finite.any() or not torch.allclose(
        mass[finite],
        torch.ones_like(mass[finite]),
        atol=2e-5,
        rtol=0.0,
    ):
        raise AssertionError("golden chip mass is not normalized")


def _selftest_contract(
    panels: Mapping[str, pd.DataFrame],
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    dict[str, str],
    pd.Timestamp,
    dict[str, Any],
]:
    model_config = _model_config(
        epochs=1,
        patience=2,
        batch_dates=2,
        min_delta=0.0,
        gradient_clip=None,
        shuffle_dates=False,
    )
    train_asof = pd.Timestamp("2019-12-20")
    coverage_cutoff = pd.Timestamp(panels[CLOSE_1D].index[-1]).normalize()
    scaler = _scaler_contract(str(train_asof.date()))
    symbols = [str(symbol) for symbol in panels[CLOSE_1D].columns]
    membership_sha256 = _stable_sha256(
        {
            "kind": "selftest_all_members",
            "dataset": UNIVERSE_FIELD,
            "coverage_start": str(panels[CLOSE_1D].index[0].date()),
            "coverage_end": str(coverage_cutoff.date()),
            "symbols": symbols,
        }
    )
    universe_policy = _universe_policy(
        membership_cutoff=str(coverage_cutoff.date()),
        symbols=symbols,
        membership_version="selftest.synthetic.v1",
        membership_sha256=membership_sha256,
    )
    names = (*MATRIX_FIELDS, UNIVERSE_FIELD)
    matrix_versions = {name: "selftest.synthetic.v1" for name in names}
    matrix_schema_hashes = {
        name: _stable_sha256(
            {
                "selftest": True,
                "matrix": name,
                "layout": "date_x_symbol_float64",
            }
        )
        for name in names
    }
    units = {
        LOW_1D: "synthetic_price",
        HIGH_1D: "synthetic_price",
        CLOSE_1D: "synthetic_price",
        VWAP_1D: "synthetic_price",
        TURNOVER_1D: "percentage_points",
        ADJ_1D: "dimensionless_adjustment_factor",
        SUSPENDED_1D: "boolean_0_1",
        UNIVERSE_FIELD: "boolean_0_1",
    }
    lineage = _lineage_contract(
        matrix_names=names,
        matrix_versions=matrix_versions,
        matrix_schema_hashes=matrix_schema_hashes,
        coverage_cutoff=str(coverage_cutoff.date()),
        preprocess_hash=str(scaler["content_hash"]),
        units=units,
        adjustment={
            "kind": "selftest_synthetic",
            "price_inputs": "synthetic_unadjusted",
            "label_price": "close_times_adj_factor",
            "adj_factor_matrix": ADJ_1D,
        },
        source="selftest.synthetic_only",
    )
    timeline = {
        "train_start": "2009-01-05",
        "train_end": "2018-12-28",
        "validation_start": "2019-01-02",
        "validation_end": "2019-12-06",
        "label_start": "2009-01-06",
        "label_end": "2019-12-20",
        "test_start": "2020-01-02",
        "test_end": "2020-12-31",
        "source": "selftest.synthetic_only",
    }
    return model_config, scaler, universe_policy, timeline, coverage_cutoff, lineage


def cmd_selftest(_: argparse.Namespace) -> int:
    """Run feature/model/checkpoint/resume checks entirely inside a temp directory."""

    torch.manual_seed(0)
    np.random.seed(0)
    _assert_chip_golden_oracle()
    panels = _synthetic_panels()
    positions = list(range(130, 134))
    features = _feature_samples(panels, positions)
    labels = pd.DataFrame(
        np.vstack(
            [
                np.linspace(-1.0, 1.0, panels[CLOSE_1D].shape[1])
                + 0.03 * index * np.sin(np.arange(panels[CLOSE_1D].shape[1]))
                for index in range(len(panels[CLOSE_1D]))
            ]
        ),
        index=panels[CLOSE_1D].index,
        columns=panels[CLOSE_1D].columns,
    )
    pack = _make_pack(features, positions, panels, labels, device="cpu")
    (
        model_config,
        scaler,
        universe_policy,
        timeline,
        coverage_cutoff,
        lineage,
    ) = _selftest_contract(panels)
    with TemporaryDirectory(prefix="aqh_ht_chip_selftest_") as temporary:
        root = Path(temporary)
        last_result = None
        for seed in EXPECTED_SEEDS:
            torch.manual_seed(seed)
            model = build_model(FACTOR_CODE, MODEL_VARIANT, model_config)
            optimizer = torch.optim.AdamW(
                model.parameters(), lr=LEARNING_RATE, weight_decay=WEIGHT_DECAY
            )
            metadata = _metadata(
                serving_year=2020,
                seed=seed,
                serving_start=pd.Timestamp("2020-01-02"),
                serving_end=pd.Timestamp("2020-12-31"),
                train_asof=pd.Timestamp("2019-12-20"),
                symbol_universe_asof=coverage_cutoff,
                label_cutoff=pd.Timestamp("2019-12-20"),
                symbol_count=pack.n_symbols,
                universe_policy=universe_policy,
                scaler=scaler,
                model_config=model_config,
                timeline=timeline,
                lineage=lineage,
                artifact_purpose="selftest_only",
            )
            last_result = train_model(
                model,
                optimizer,
                pack,
                checkpoint_root=root,
                metadata=metadata,
                config=TrainConfig(
                    epochs=1,
                    batch_dates=2,
                    patience=2,
                    gradient_clip=None,
                    shuffle_dates=False,
                ),
                validation_pack=pack,
                forward_fn=_model_forward,
            )
            if last_result.resume_path.exists():
                raise AssertionError("formal checkpoint did not remove resume file")
        if last_result is None:
            raise AssertionError("selftest did not train any seed")
        if not last_result.checkpoint_path.exists() or not last_result.manifest_path.exists():
            raise AssertionError("selftest did not create checkpoint + manifest")
        manifest = json.loads(last_result.manifest_path.read_text(encoding="utf-8"))
        if not manifest.get("complete") or tuple(manifest["expected_seeds"]) != EXPECTED_SEEDS:
            raise AssertionError("five-seed exact-period manifest is incomplete")
        payload = torch.load(last_result.checkpoint_path, map_location="cpu", weights_only=False)
        restored = build_model(FACTOR_CODE, MODEL_VARIANT, model_config)
        restored.load_state_dict(payload["state_dict"], strict=True)
        restored.eval()
        with torch.no_grad():
            prediction = _model_forward(restored, pack.data)
        if prediction.shape != pack.labels.shape or not torch.isfinite(prediction).all():
            raise AssertionError("restored model inference failed")
        previous_root = os.environ.get("AQH_HT_FULLFREQ_CHIP_CHECKPOINT_DIR")
        os.environ["AQH_HT_FULLFREQ_CHIP_CHECKPOINT_DIR"] = str(root)
        try:
            try:
                _exact_models(
                    FACTOR_CODE,
                    (MODEL_VARIANT,),
                    pd.Timestamp("2020-06-30"),
                    EXPECTED_SEEDS,
                )
            except ValueError as exc:
                if "non-formal checkpoint purpose" not in str(exc):
                    raise
            else:
                raise AssertionError("production loader accepted selftest checkpoints")
            loaded = _exact_models(
                FACTOR_CODE,
                (MODEL_VARIANT,),
                pd.Timestamp("2020-06-30"),
                EXPECTED_SEEDS,
                allow_synthetic=True,
            )
        finally:
            if previous_root is None:
                os.environ.pop("AQH_HT_FULLFREQ_CHIP_CHECKPOINT_DIR", None)
            else:
                os.environ["AQH_HT_FULLFREQ_CHIP_CHECKPOINT_DIR"] = previous_root
        if len(loaded[MODEL_VARIANT]) != len(EXPECTED_SEEDS):
            raise AssertionError("factor.py exact loader did not accept the five-seed manifest")
    _log(
        "selftest PASS: exact bounded chip oracle + CPU training + "
        "checkpoint/manifest + cleanup; production rebin/inference remain BLOCK"
    )
    return 0


def cmd_plan(_: argparse.Namespace) -> int:
    print(
        json.dumps(
            {
                "factor_code": FACTOR_CODE,
                "status": "BLOCK",
                "blockers": [
                    TRAIN_AGE_BLOCKER,
                    FORMAL_LINEAGE_BLOCKER,
                    *CHIP_STATE_BLOCKERS,
                ],
                "next": [
                    "keep the bounded longdouble golden oracle as the production-engine oracle",
                    "design a separately reviewed compiled/sharded exact state engine",
                    "fix observable genesis so 101+ is independent of run start",
                    "inject historical PIT membership and listed-date state semantics",
                    "stream one exact date,symbol,4,32 projection base into GPU before epoch 0",
                    "use IndexedGpuWindowPack for 30-day windows without full materialization",
                    "derive PIT symbols only through train_asof",
                    "supply audited matrix/universe versions and SHA256 metadata",
                    "validate CPU fallback against the shared factor feature path",
                ],
            },
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
    )
    return 0


def cmd_status(_: argparse.Namespace) -> int:
    print(
        json.dumps(
            {
                "factor_code": FACTOR_CODE,
                "formal_train_age": "BLOCK",
                "blockers": [
                    TRAIN_AGE_BLOCKER,
                    FORMAL_LINEAGE_BLOCKER,
                    *CHIP_STATE_BLOCKERS,
                ],
                "allowed_commands": ["plan", "status", "validate", "selftest"],
                "matrix_load_permitted": False,
                "formal_checkpoint_write_permitted": False,
            },
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
    )
    return 0


def cmd_validate(_: argparse.Namespace) -> int:
    """Validate static contracts only; never load a matrix or write a checkpoint."""

    try:
        cmd_train_age(argparse.Namespace())
    except RuntimeError as exc:
        if not str(exc).startswith(TRAIN_AGE_BLOCKER):
            raise
    else:
        raise AssertionError("train-age hard gate is not active")

    required_metadata_fields = {
        "code_version",
        "spec_version",
        "recipe_version",
        "timeline",
        "lineage",
    }
    available_fields = set(getattr(CheckpointMetadata, "__dataclass_fields__", {}))
    missing = sorted(required_metadata_fields.difference(available_fields))
    if missing:
        raise RuntimeError(f"CHECKPOINT_METADATA_CONTRACT_PENDING: missing {missing}")

    model_config = _model_config(
        epochs=1,
        patience=2,
        batch_dates=2,
        min_delta=0.0,
        gradient_clip=None,
        shuffle_dates=False,
    )
    frozen = factor_impl.frozen_model_recipe(FACTOR_CODE, MODEL_VARIANT)
    mismatched = {
        key: (model_config.get(key), value)
        for key, value in frozen.items()
        if model_config.get(key) != value
    }
    if mismatched:
        raise AssertionError(f"resolved model recipe diverges from factor.py: {mismatched}")
    resolved = model_config.get("resolved_training")
    required_training = {
        "seed_independent",
        "expected_seeds",
        "optimizer",
        "loss",
        "label",
        "split",
        "epochs",
        "patience",
        "batch_dates",
        "min_delta",
        "gradient_clip",
        "shuffle_dates",
        "maximize_metric",
    }
    if not isinstance(resolved, Mapping):
        raise AssertionError("model_config.resolved_training must be a mapping")
    missing_training = sorted(required_training.difference(resolved))
    if missing_training:
        raise AssertionError(f"resolved training recipe missing {missing_training}")
    print(
        json.dumps(
            {
                "status": "PASS_STATIC_ONLY",
                "train_age_blocker": TRAIN_AGE_BLOCKER,
                "production_inference_blockers": list(CHIP_STATE_BLOCKERS),
                "config_hash": factor_impl.config_hash(model_config),
                "checkpoint_metadata_fields": sorted(required_metadata_fields),
            },
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
    )
    return 0


def cmd_blocked(target: str) -> int:
    if target == "investor":
        reason = (
            "BLOCK_SOURCE_SELECTION: choose Gild-2009 proxy or exact proprietary Level2; "
            "the two histories must not be mixed"
        )
    else:
        reason = (
            "BLOCK_THRESHOLD_DEFINITIONS: report C does not disclose the main-peak and "
            "low/near/high cost-region thresholds for the 20 dynamic-flow features"
        )
    raise RuntimeError(reason)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SPEC v0.2 chip-age checkpoint trainer")
    subparsers = parser.add_subparsers(dest="command", required=True)

    train = subparsers.add_parser("train-age", help="train annual HT_CHIP_LAYER checkpoints")
    train.add_argument("--serving-year", type=int, required=True)
    train.add_argument("--serving-start", required=True, help="exact first served date, YYYY-MM-DD")
    train.add_argument("--serving-end", required=True, help="exact last served date, YYYY-MM-DD")
    train.add_argument("--checkpoint-root", required=True)
    train.add_argument("--seeds", default="0,1,2,3,4")
    train.add_argument("--epochs", type=int, required=True, help="explicit because C does not freeze max epochs")
    train.add_argument("--patience", type=int, required=True, help="explicit because C does not freeze patience")
    train.add_argument("--batch-dates", type=int, default=1)
    train.add_argument("--min-delta", type=float, default=0.0)
    train.add_argument("--gradient-clip", type=float, default=0.0, help="0 disables clipping")
    train.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    train.add_argument("--require-complete", action="store_true")
    train.add_argument("--write-platform-registry", action="store_true")

    subparsers.add_parser("plan", help="show the no-I/O P14 completion plan")
    subparsers.add_parser("status", help="show formal training gates without loading data")
    subparsers.add_parser("validate", help="validate static recipe/metadata contracts only")
    subparsers.add_parser("selftest", help="temp-only CPU smoke test")
    subparsers.add_parser("train-investor", help="always BLOCK until source selection")
    subparsers.add_parser("train-dynamic", help="always BLOCK until thresholds are disclosed")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "train-age":
        return cmd_train_age(args)
    if args.command == "plan":
        return cmd_plan(args)
    if args.command == "status":
        return cmd_status(args)
    if args.command == "validate":
        return cmd_validate(args)
    if args.command == "selftest":
        return cmd_selftest(args)
    if args.command == "train-investor":
        return cmd_blocked("investor")
    if args.command == "train-dynamic":
        return cmd_blocked("dynamic")
    raise AssertionError(f"unhandled command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())

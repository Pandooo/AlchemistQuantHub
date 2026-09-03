#!/usr/bin/env python3
"""Shared, PIT-auditable training primitives for ``ht_fullfreq_chip``.

This module deliberately owns no data loading and emits no factor scores.  A
caller supplies already aligned date x symbol tensors and explicit checkpoint
metadata.  The same code works on CUDA and on the CPU self-test fallback.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import torch
from torch import Tensor, nn
from torch.optim import Optimizer


TensorInput = Tensor | np.ndarray | Sequence[float]
DataInput = TensorInput | Mapping[str, TensorInput]
BatchData = Tensor | dict[str, Tensor]
ForwardFn = Callable[[nn.Module, BatchData], Tensor]
LossFn = Callable[[Tensor, Tensor, Tensor], Tensor]
EpochCallback = Callable[["EpochSummary"], None]
IndexedMaterializer = Callable[[Mapping[str, Tensor], Tensor], BatchData]


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds")


def _json_ready(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Tensor):
        return value.detach().cpu().tolist()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"value is not JSON serializable: {type(value).__name__}")


def canonical_json(value: Any) -> str:
    """Return stable UTF-8 JSON text for hashing and manifests."""

    return json.dumps(
        _json_ready(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def stable_hash(value: Any) -> str:
    """SHA-256 of the canonical JSON representation of ``value``."""

    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _file_sha256(path: str | Path) -> str:
    """Return the SHA-256 digest of an immutable artifact file."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_torch_save(payload: Any, path: str | Path) -> Path:
    """Save a torch payload through a same-directory tmp + ``os.replace``."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.tmp")
    try:
        torch.save(payload, tmp)
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink()
    return target


def _atomic_json_save(payload: Mapping[str, Any], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.tmp")
    text = json.dumps(_json_ready(payload), ensure_ascii=False, sort_keys=True, indent=2)
    try:
        tmp.write_text(f"{text}\n", encoding="utf-8")
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink()
    return target


def _as_device_tensor(value: TensorInput, *, device: torch.device, dtype: torch.dtype) -> Tensor:
    tensor = value if isinstance(value, Tensor) else torch.as_tensor(value)
    return tensor.to(device=device, dtype=dtype, non_blocking=device.type == "cuda")


def _move_data_once(data: DataInput, *, device: torch.device, dtype: torch.dtype) -> BatchData:
    if isinstance(data, Mapping):
        if not data:
            raise ValueError("data mapping must not be empty")
        return {
            str(name): _as_device_tensor(value, device=device, dtype=dtype)
            for name, value in data.items()
        }
    return _as_device_tensor(data, device=device, dtype=dtype)


def _data_tensors(data: BatchData) -> tuple[Tensor, ...]:
    if isinstance(data, Mapping):
        return tuple(data.values())
    return (data,)


def _index_data(data: BatchData, date_index: Tensor) -> BatchData:
    if isinstance(data, Mapping):
        return {name: value.index_select(0, date_index) for name, value in data.items()}
    return data.index_select(0, date_index)


@dataclass(frozen=True)
class GpuBatch:
    """One date batch; the symbol dimension is never flattened away."""

    data: BatchData
    labels: Tensor
    mask: Tensor
    date_index: Tensor


class GpuPack:
    """Date x symbol data resident on one device for the full training run.

    ``data`` may be one tensor or a named tensor mapping.  Every tensor must
    have leading dimensions ``(n_dates, n_symbols)``.  ``date_batches`` only
    performs device-side ``index_select``; it never transfers batch data from
    the host.
    """

    def __init__(
        self,
        data: BatchData,
        labels: Tensor,
        mask: Tensor,
        *,
        dates: Sequence[Any] | None = None,
        symbols: Sequence[str] | None = None,
    ) -> None:
        if labels.ndim != 2:
            raise ValueError(f"labels must be date x symbol, got shape={tuple(labels.shape)}")
        if mask.shape != labels.shape or mask.dtype != torch.bool:
            raise ValueError("mask must be bool with the same date x symbol shape as labels")
        for tensor in _data_tensors(data):
            if tensor.ndim < 2 or tuple(tensor.shape[:2]) != tuple(labels.shape):
                raise ValueError(
                    "every data tensor must preserve leading date x symbol dimensions; "
                    f"data={tuple(tensor.shape)}, labels={tuple(labels.shape)}"
                )
            if tensor.device != labels.device:
                raise ValueError("data, labels, and mask must reside on the same device")
        if mask.device != labels.device:
            raise ValueError("data, labels, and mask must reside on the same device")
        if dates is not None and len(dates) != labels.shape[0]:
            raise ValueError("dates length does not match n_dates")
        if symbols is not None and len(symbols) != labels.shape[1]:
            raise ValueError("symbols length does not match n_symbols")
        self.data = data
        self.labels = labels
        self.mask = mask
        self.dates = tuple(dates) if dates is not None else None
        self.symbols = tuple(str(symbol) for symbol in symbols) if symbols is not None else None

    @classmethod
    def from_data(
        cls,
        data: DataInput,
        labels: TensorInput,
        mask: TensorInput | None = None,
        *,
        device: str | torch.device | None = None,
        dtype: torch.dtype = torch.float32,
        dates: Sequence[Any] | None = None,
        symbols: Sequence[str] | None = None,
    ) -> "GpuPack":
        resolved_device = torch.device(
            device if device is not None else ("cuda" if torch.cuda.is_available() else "cpu")
        )
        resident_data = _move_data_once(data, device=resolved_device, dtype=dtype)
        resident_labels = _as_device_tensor(labels, device=resolved_device, dtype=dtype)
        resident_mask = (
            torch.ones_like(resident_labels, dtype=torch.bool)
            if mask is None
            else _as_device_tensor(mask, device=resolved_device, dtype=torch.bool)
        )
        return cls(
            resident_data,
            resident_labels,
            resident_mask,
            dates=dates,
            symbols=symbols,
        )

    @property
    def device(self) -> torch.device:
        return self.labels.device

    @property
    def n_dates(self) -> int:
        return int(self.labels.shape[0])

    @property
    def n_symbols(self) -> int:
        return int(self.labels.shape[1])

    def batch(self, date_index: Tensor) -> GpuBatch:
        if date_index.device != self.device:
            raise ValueError("date_index must already be on the pack device")
        if date_index.dtype != torch.long:
            date_index = date_index.to(dtype=torch.long)
        return GpuBatch(
            data=_index_data(self.data, date_index),
            labels=self.labels.index_select(0, date_index),
            mask=self.mask.index_select(0, date_index),
            date_index=date_index,
        )

    def date_batches(self, batch_dates: int, *, shuffle: bool) -> Iterator[GpuBatch]:
        if batch_dates <= 0:
            raise ValueError("batch_dates must be positive")
        order = (
            torch.randperm(self.n_dates, device=self.device)
            if shuffle
            else torch.arange(self.n_dates, device=self.device)
        )
        for start in range(0, self.n_dates, batch_dates):
            yield self.batch(order[start : start + batch_dates])


class IndexedGpuWindowPack:
    """GPU-resident base storage with device-side lazy sample materialization.

    ``resident`` contains canonical base fields, PIT masks, window indices and
    scaler buffers.  They are transferred exactly once by :meth:`from_data`.
    ``materialize`` receives only resident tensors plus a device-side sample
    index and must use pure torch operations to return tensors whose leading
    dimensions are ``batch_date x symbol``.  Overlapping windows therefore do
    not exist as persistent copies.

    The class intentionally does not prescribe one index layout: 15-minute,
    daily/weekly/monthly and chip inputs need different pure-torch gather and
    aggregation kernels.  Formal trainers remain blocked until their concrete
    materializers and parity tests are supplied.
    """

    def __init__(
        self,
        resident: Mapping[str, Tensor],
        labels: Tensor,
        mask: Tensor,
        *,
        materialize: IndexedMaterializer,
        dates: Sequence[Any] | None = None,
        symbols: Sequence[str] | None = None,
        sample_lookup: Tensor | None = None,
    ) -> None:
        if not resident:
            raise ValueError("resident tensor mapping must not be empty")
        if labels.ndim != 2:
            raise ValueError(f"labels must be date x symbol, got shape={tuple(labels.shape)}")
        if mask.shape != labels.shape or mask.dtype != torch.bool:
            raise ValueError("mask must be bool with the same date x symbol shape as labels")
        if mask.device != labels.device:
            raise ValueError("labels and mask must reside on the same device")
        for name, tensor in resident.items():
            if not isinstance(tensor, Tensor):
                raise TypeError(f"resident[{name!r}] must be a torch Tensor")
            if tensor.device != labels.device:
                raise ValueError("resident tensors, labels, and mask must share one device")
        if dates is not None and len(dates) != labels.shape[0]:
            raise ValueError("dates length does not match n_dates")
        if symbols is not None and len(symbols) != labels.shape[1]:
            raise ValueError("symbols length does not match n_symbols")
        resolved_lookup = (
            torch.arange(labels.shape[0], device=labels.device, dtype=torch.long)
            if sample_lookup is None
            else sample_lookup
        )
        if (
            resolved_lookup.device != labels.device
            or resolved_lookup.dtype != torch.long
            or resolved_lookup.ndim != 1
            or len(resolved_lookup) != labels.shape[0]
        ):
            raise ValueError("sample_lookup must be a device-side long vector of n_dates")
        self.resident = dict(resident)
        self.labels = labels
        self.mask = mask
        self.materialize = materialize
        self.dates = tuple(dates) if dates is not None else None
        self.symbols = tuple(str(symbol) for symbol in symbols) if symbols is not None else None
        self.sample_lookup = resolved_lookup

    @classmethod
    def from_data(
        cls,
        resident: Mapping[str, TensorInput],
        labels: TensorInput,
        mask: TensorInput | None,
        *,
        materialize: IndexedMaterializer,
        device: str | torch.device | None = None,
        dtype: torch.dtype = torch.float32,
        dates: Sequence[Any] | None = None,
        symbols: Sequence[str] | None = None,
    ) -> "IndexedGpuWindowPack":
        resolved_device = torch.device(
            device if device is not None else ("cuda" if torch.cuda.is_available() else "cpu")
        )
        resident_tensors: dict[str, Tensor] = {}
        for name, value in resident.items():
            tensor = value if isinstance(value, Tensor) else torch.as_tensor(value)
            target_dtype = dtype if tensor.is_floating_point() else tensor.dtype
            resident_tensors[str(name)] = tensor.to(
                device=resolved_device,
                dtype=target_dtype,
                non_blocking=resolved_device.type == "cuda",
            )
        resident_labels = _as_device_tensor(labels, device=resolved_device, dtype=dtype)
        resident_mask = (
            torch.ones_like(resident_labels, dtype=torch.bool)
            if mask is None
            else _as_device_tensor(mask, device=resolved_device, dtype=torch.bool)
        )
        return cls(
            resident_tensors,
            resident_labels,
            resident_mask,
            materialize=materialize,
            dates=dates,
            symbols=symbols,
        )

    @property
    def device(self) -> torch.device:
        return self.labels.device

    @property
    def n_dates(self) -> int:
        return int(self.labels.shape[0])

    @property
    def n_symbols(self) -> int:
        return int(self.labels.shape[1])

    @property
    def resident_bytes(self) -> int:
        tensors = (*self.resident.values(), self.labels, self.mask)
        return sum(int(tensor.numel() * tensor.element_size()) for tensor in tensors)

    def batch(self, date_index: Tensor) -> GpuBatch:
        if date_index.device != self.device:
            raise ValueError("date_index must already be on the pack device")
        if date_index.dtype != torch.long:
            date_index = date_index.to(dtype=torch.long)
        selected_labels = self.labels.index_select(0, date_index)
        selected_mask = self.mask.index_select(0, date_index)
        source_index = self.sample_lookup.index_select(0, date_index)
        data = self.materialize(self.resident, source_index)
        for tensor in _data_tensors(data):
            if tensor.device != self.device:
                raise ValueError("materialized tensors must stay on the pack device")
            if tensor.ndim < 2 or tuple(tensor.shape[:2]) != tuple(selected_labels.shape):
                raise ValueError(
                    "materialized tensors must preserve leading batch_date x symbol; "
                    f"data={tuple(tensor.shape)}, labels={tuple(selected_labels.shape)}"
                )
        return GpuBatch(
            data=data,
            labels=selected_labels,
            mask=selected_mask,
            date_index=date_index,
        )

    def view(self, start: int, end: int) -> "IndexedGpuWindowPack":
        """Return a sample-axis view while sharing every resident base tensor."""

        if not (0 <= int(start) < int(end) <= self.n_dates):
            raise ValueError("view requires 0 <= start < end <= n_dates")
        dates = None if self.dates is None else self.dates[int(start) : int(end)]
        return IndexedGpuWindowPack(
            self.resident,
            self.labels[int(start) : int(end)],
            self.mask[int(start) : int(end)],
            materialize=self.materialize,
            dates=dates,
            symbols=self.symbols,
            sample_lookup=self.sample_lookup[int(start) : int(end)],
        )

    def date_batches(self, batch_dates: int, *, shuffle: bool) -> Iterator[GpuBatch]:
        if batch_dates <= 0:
            raise ValueError("batch_dates must be positive")
        order = (
            torch.randperm(self.n_dates, device=self.device)
            if shuffle
            else torch.arange(self.n_dates, device=self.device)
        )
        for start in range(0, self.n_dates, batch_dates):
            yield self.batch(order[start : start + batch_dates])


def cross_sectional_ic(
    prediction: Tensor,
    target: Tensor,
    mask: Tensor | None = None,
    *,
    min_symbols: int = 2,
    eps: float = 1e-12,
) -> Tensor:
    """Pearson IC for each date, preserving the date x symbol layout."""

    if prediction.ndim == 1:
        prediction = prediction.unsqueeze(0)
    if target.ndim == 1:
        target = target.unsqueeze(0)
    if prediction.shape != target.shape or prediction.ndim != 2:
        raise ValueError(
            "prediction and target must share date x symbol shape, got "
            f"{tuple(prediction.shape)} and {tuple(target.shape)}"
        )
    valid = torch.isfinite(prediction) & torch.isfinite(target)
    if mask is not None:
        if mask.shape != target.shape:
            raise ValueError("mask shape must match target")
        valid = valid & mask.to(dtype=torch.bool)

    count = valid.sum(dim=1)
    safe_count = count.clamp_min(1).to(dtype=prediction.dtype)
    pred_zero = torch.where(valid, prediction, torch.zeros_like(prediction))
    target_zero = torch.where(valid, target, torch.zeros_like(target))
    pred_mean = pred_zero.sum(dim=1) / safe_count
    target_mean = target_zero.sum(dim=1) / safe_count
    pred_centered = torch.where(valid, prediction - pred_mean[:, None], torch.zeros_like(prediction))
    target_centered = torch.where(valid, target - target_mean[:, None], torch.zeros_like(target))
    numerator = (pred_centered * target_centered).sum(dim=1)
    denominator = torch.sqrt(
        pred_centered.square().sum(dim=1) * target_centered.square().sum(dim=1)
    )
    ic = numerator / denominator.clamp_min(eps)
    usable = (count >= int(min_symbols)) & torch.isfinite(denominator) & (denominator > eps)
    return torch.where(usable, ic, torch.full_like(ic, float("nan")))


def mean_cross_sectional_ic(prediction: Tensor, target: Tensor, mask: Tensor) -> Tensor:
    values = cross_sectional_ic(prediction, target, mask)
    valid = torch.isfinite(values)
    count = valid.sum()
    total = torch.where(valid, values, torch.zeros_like(values)).sum()
    mean = total / count.clamp_min(1).to(dtype=values.dtype)
    return torch.where(count > 0, mean, torch.full_like(mean, float("nan")))


def negative_ic_loss(prediction: Tensor, target: Tensor, mask: Tensor) -> Tensor:
    """Negative mean cross-sectional IC; invalid dates contribute no gradient."""

    ic = cross_sectional_ic(prediction, target, mask)
    valid = torch.isfinite(ic)
    count = valid.sum()
    total = torch.where(valid, ic, torch.zeros_like(ic)).sum()
    mean = total / count.clamp_min(1).to(dtype=ic.dtype)
    return torch.where(count > 0, -mean, prediction.sum() * 0.0)


def _safe_component(value: str, field: str) -> str:
    raw = str(value).strip()
    if not raw or raw in {".", ".."} or "/" in raw or "\\" in raw:
        raise ValueError(f"{field} is not a safe path component: {value!r}")
    return raw


def _iso_date(value: str, field: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValueError(f"{field} must be YYYY-MM-DD, got {value!r}") from exc


@dataclass(frozen=True)
class CheckpointMetadata:
    checkpoint_version: int
    code_version: str
    spec_version: str
    recipe_version: str
    factor_code: str
    model_variant: str
    mode: str
    year: int
    seed: int
    expected_seeds: tuple[int, ...]
    schema_hash: str
    config_hash: str
    train_asof: str
    symbol_universe_asof: str
    label_cutoff: str
    serving_start: str
    serving_end: str
    symbol_count: int
    universe_policy: Mapping[str, Any]
    eligibility_policy: Mapping[str, Any]
    scaler: Mapping[str, Any]
    model_config: Mapping[str, Any]
    timeline: Mapping[str, Any]
    lineage: Mapping[str, Any]
    schedule_kind: str = "annual"

    def __post_init__(self) -> None:
        _safe_component(self.factor_code, "factor_code")
        _safe_component(self.mode, "mode")
        if int(self.checkpoint_version) <= 0:
            raise ValueError("checkpoint_version must be positive")
        for field, value in (
            ("code_version", self.code_version),
            ("spec_version", self.spec_version),
            ("recipe_version", self.recipe_version),
        ):
            if not str(value).strip():
                raise ValueError(f"{field} must be non-empty")
        expected = tuple(sorted(set(int(seed) for seed in self.expected_seeds)))
        if not expected or expected != tuple(int(seed) for seed in self.expected_seeds):
            raise ValueError("expected_seeds must be a non-empty sorted unique tuple")
        if int(self.seed) not in expected:
            raise ValueError("seed must be included in expected_seeds")
        if int(self.symbol_count) <= 0:
            raise ValueError("symbol_count must be positive")
        if not self.schema_hash or not self.config_hash:
            raise ValueError("schema_hash and config_hash are required")
        train_asof = _iso_date(self.train_asof, "train_asof")
        universe_asof = _iso_date(self.symbol_universe_asof, "symbol_universe_asof")
        label_cutoff = _iso_date(self.label_cutoff, "label_cutoff")
        serving_start = _iso_date(self.serving_start, "serving_start")
        serving_end = _iso_date(self.serving_end, "serving_end")
        if universe_asof > train_asof:
            raise ValueError("symbol_universe_asof must not exceed train_asof")
        if label_cutoff > train_asof:
            raise ValueError("label_cutoff must not exceed train_asof")
        if train_asof >= serving_start:
            raise ValueError("train_asof must precede serving_start")
        if serving_end < serving_start:
            raise ValueError("serving_end must not precede serving_start")
        if serving_start.year != int(self.year):
            raise ValueError("year must equal serving_start.year")
        if self.schedule_kind not in {"annual", "half_year", "custom"}:
            raise ValueError("schedule_kind must be annual, half_year, or custom")
        if self.schedule_kind == "annual" and serving_end.year != serving_start.year:
            raise ValueError("annual serving interval must stay within one calendar year")
        half_year_intervals = {
            (date(serving_start.year, 1, 1), date(serving_start.year, 6, 30)),
            (date(serving_start.year, 7, 1), date(serving_start.year, 12, 31)),
        }
        if self.schedule_kind == "half_year" and (
            serving_start,
            serving_end,
        ) not in half_year_intervals:
            raise ValueError("half_year serving interval must be Jan-Jun or Jul-Dec")
        _json_ready(self.universe_policy)
        _json_ready(self.eligibility_policy)
        _json_ready(self.scaler)
        _json_ready(self.model_config)
        for field, value in (("timeline", self.timeline), ("lineage", self.lineage)):
            if not isinstance(value, Mapping) or not value:
                raise ValueError(f"{field} must be a non-empty mapping")
            _json_ready(value)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["expected_seeds"] = list(self.expected_seeds)
        return _json_ready(payload)

    def identity(self) -> dict[str, Any]:
        # Resume compatibility is stricter than architecture compatibility:
        # a changed PIT universe, eligibility mask, scaler, cutoff, lineage or
        # serving schedule must never inherit an old optimizer state.
        return self.to_dict()


def checkpoint_file(root: str | Path, metadata: CheckpointMetadata) -> Path:
    """Return ``root/factor_code/mode/year_YYYY_seed_N.pt``."""

    return (
        Path(root)
        / _safe_component(metadata.factor_code, "factor_code")
        / _safe_component(metadata.mode, "mode")
        / f"year_{int(metadata.year):04d}_seed_{int(metadata.seed)}.pt"
    )


def resume_file(checkpoint: str | Path) -> Path:
    checkpoint_path = Path(checkpoint)
    return checkpoint_path.with_name(f"{checkpoint_path.name}.resume.pt")


def year_manifest_file(root: str | Path, metadata: CheckpointMetadata) -> Path:
    return (
        Path(root)
        / _safe_component(metadata.factor_code, "factor_code")
        / _safe_component(metadata.mode, "mode")
        / f"year_{int(metadata.year):04d}_manifest.json"
    )


def _checkpoint_summary(checkpoint: Path, training: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "path": checkpoint.name,
        "size_bytes": checkpoint.stat().st_size,
        "sha256": _file_sha256(checkpoint),
        "training": _json_ready(training),
    }


def write_year_manifest(
    root: str | Path,
    metadata: CheckpointMetadata,
    checkpoint: str | Path,
    *,
    training: Mapping[str, Any],
) -> Path:
    """Atomically update the exact-period year inventory for one seed.

    The manifest is an inventory, not a scheduler.  ``schedule_kind`` and exact
    serving dates remain explicit, so a half-year mode is never represented as
    an annual training schedule.
    """

    checkpoint_path = Path(checkpoint)
    if not checkpoint_path.exists():
        raise FileNotFoundError(checkpoint_path)
    target = year_manifest_file(root, metadata)
    existing: dict[str, Any] = {}
    if target.exists():
        loaded = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"invalid year manifest: {target}")
        existing = loaded

    metadata_dict = metadata.to_dict()
    shared_keys = (
        "checkpoint_version",
        "code_version",
        "spec_version",
        "recipe_version",
        "factor_code",
        "model_variant",
        "mode",
        "year",
        "expected_seeds",
        "schema_hash",
        "config_hash",
        "train_asof",
        "symbol_universe_asof",
        "label_cutoff",
        "serving_start",
        "serving_end",
        "symbol_count",
        "universe_policy",
        "eligibility_policy",
        "scaler",
        "model_config",
        "timeline",
        "lineage",
        "schedule_kind",
    )
    for key in shared_keys:
        if key in existing and existing[key] != metadata_dict[key]:
            raise ValueError(f"year manifest conflict for {key}: {target}")

    checkpoints = dict(existing.get("checkpoints") or {})
    checkpoints[str(metadata.seed)] = _checkpoint_summary(checkpoint_path, training)
    completed_seeds = sorted(int(seed) for seed in checkpoints)
    manifest = {key: metadata_dict[key] for key in shared_keys}
    manifest.update(
        {
            "seed": completed_seeds,
            "checkpoints": checkpoints,
            "state_dict": {
                "storage": "torch_checkpoint",
                "by_seed": {seed: item["path"] for seed, item in checkpoints.items()},
            },
            "complete": completed_seeds == list(metadata.expected_seeds),
            "registry_semantics": "inventory_only",
            "updated_at": _utc_now(),
        }
    )
    return _atomic_json_save(manifest, target)


def write_annual_platform_registry(
    root: str | Path,
    metadata: CheckpointMetadata,
    *,
    output: str | Path | None = None,
) -> Any:
    """Call the platform annual inventory only for a genuinely annual mode."""

    if metadata.schedule_kind != "annual":
        raise ValueError(
            "quant_core.runtime.write_checkpoint_registry is annual inventory; "
            "half-year/custom modes must retain their exact-period manifest only"
        )
    contiguous = tuple(range(len(metadata.expected_seeds)))
    if metadata.expected_seeds != contiguous:
        raise ValueError("platform registry requires contiguous seeds starting at zero")
    from quant_core.runtime import write_checkpoint_registry

    return write_checkpoint_registry(
        root,
        output=output,
        expected_seed_count=len(metadata.expected_seeds),
        factor_code=metadata.factor_code,
    )


@dataclass(frozen=True)
class TrainConfig:
    epochs: int
    batch_dates: int = 1
    patience: int = 10
    min_delta: float = 0.0
    gradient_clip: float | None = None
    shuffle_dates: bool = True
    maximize_metric: bool = True

    def __post_init__(self) -> None:
        if self.epochs <= 0 or self.batch_dates <= 0 or self.patience <= 0:
            raise ValueError("epochs, batch_dates, and patience must be positive")
        if self.min_delta < 0:
            raise ValueError("min_delta must be non-negative")
        if self.gradient_clip is not None and self.gradient_clip <= 0:
            raise ValueError("gradient_clip must be positive or None")


@dataclass(frozen=True)
class EpochSummary:
    epoch: int
    train_loss: float
    train_ic: float
    validation_ic: float
    selection_metric: float
    best_metric: float
    best_epoch: int
    bad_epochs: int


@dataclass(frozen=True)
class TrainResult:
    checkpoint_path: Path
    manifest_path: Path
    resume_path: Path
    start_epoch: int
    completed_epoch: int
    resumed_from_epoch: int | None
    best_epoch: int
    best_metric: float
    history: tuple[EpochSummary, ...]


def _call_model(model: nn.Module, data: BatchData, forward_fn: ForwardFn | None) -> Tensor:
    if forward_fn is not None:
        output = forward_fn(model, data)
    elif isinstance(data, Mapping):
        output = model(**data)
    else:
        output = model(data)
    if output.ndim == 3 and output.shape[-1] == 1:
        output = output.squeeze(-1)
    if output.ndim == 1:
        output = output.unsqueeze(0)
    return output


def _capture_rng() -> dict[str, Any]:
    return {
        "torch_rng_state": torch.get_rng_state(),
        "numpy_rng_state": np.random.get_state(),
        "cuda_rng_state_all": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None,
    }


def _restore_rng(payload: Mapping[str, Any]) -> None:
    torch_state = payload.get("torch_rng_state")
    numpy_state = payload.get("numpy_rng_state")
    cuda_states = payload.get("cuda_rng_state_all")
    if torch_state is None or numpy_state is None:
        raise ValueError("resume payload is missing torch/numpy RNG state")
    torch.set_rng_state(torch_state.cpu())
    np.random.set_state(numpy_state)
    if cuda_states is not None:
        if not torch.cuda.is_available():
            raise RuntimeError("resume contains CUDA RNG state but CUDA is unavailable")
        torch.cuda.set_rng_state_all([state.cpu() for state in cuda_states])


def _clone_state_dict(model: nn.Module) -> dict[str, Tensor]:
    return {name: value.detach().clone() for name, value in model.state_dict().items()}


def _aggregate_batches(
    model: nn.Module,
    pack: GpuPack | IndexedGpuWindowPack,
    *,
    batch_dates: int,
    forward_fn: ForwardFn | None,
) -> tuple[Tensor, Tensor]:
    metric_sum = torch.zeros((), device=pack.device)
    metric_count = torch.zeros((), device=pack.device)
    with torch.no_grad():
        for batch in pack.date_batches(batch_dates, shuffle=False):
            prediction = _call_model(model, batch.data, forward_fn)
            ic = cross_sectional_ic(prediction, batch.labels, batch.mask)
            valid = torch.isfinite(ic)
            metric_sum = metric_sum + torch.where(valid, ic, torch.zeros_like(ic)).sum()
            metric_count = metric_count + valid.sum().to(metric_count.dtype)
    mean = metric_sum / metric_count.clamp_min(1.0)
    mean = torch.where(metric_count > 0, mean, torch.full_like(mean, float("nan")))
    return mean, metric_count


def train_model(
    model: nn.Module,
    optimizer: Optimizer,
    train_pack: GpuPack | IndexedGpuWindowPack,
    *,
    checkpoint_root: str | Path,
    metadata: CheckpointMetadata,
    config: TrainConfig,
    validation_pack: GpuPack | IndexedGpuWindowPack | None = None,
    loss_fn: LossFn = negative_ic_loss,
    forward_fn: ForwardFn | None = None,
    epoch_callback: EpochCallback | None = None,
) -> TrainResult:
    """Train with GPU-resident date batches and an epoch-atomic resume file."""

    if validation_pack is not None and validation_pack.device != train_pack.device:
        raise ValueError("train and validation packs must use the same device")
    if metadata.symbol_count != train_pack.n_symbols:
        raise ValueError("metadata.symbol_count does not match train_pack.n_symbols")

    device = train_pack.device
    model.to(device)
    checkpoint_path = checkpoint_file(checkpoint_root, metadata)
    resume_path = resume_file(checkpoint_path)
    start_epoch = 0
    resumed_from_epoch: int | None = None
    best_metric = -math.inf if config.maximize_metric else math.inf
    best_epoch = -1
    bad_epochs = 0
    best_state_dict = _clone_state_dict(model)
    history: list[EpochSummary] = []

    if resume_path.exists():
        resume = torch.load(resume_path, map_location=device, weights_only=False)
        if resume.get("checkpoint_identity") != metadata.identity():
            raise ValueError(f"resume checkpoint identity mismatch: {resume_path}")
        model.load_state_dict(resume["model_state_dict"])
        optimizer.load_state_dict(resume["optimizer_state_dict"])
        early_stop = resume["early_stop"]
        best_metric = float(early_stop["best_metric"])
        best_epoch = int(early_stop["best_epoch"])
        bad_epochs = int(early_stop["bad_epochs"])
        best_state_dict = resume["best_state_dict"]
        resumed_from_epoch = int(resume["epoch"])
        start_epoch = resumed_from_epoch + 1
        history = [EpochSummary(**item) for item in resume.get("history", [])]
        _restore_rng(resume)

    completed_epoch = start_epoch - 1
    for epoch in range(start_epoch, config.epochs):
        model.train()
        loss_sum = torch.zeros((), device=device)
        loss_weight = torch.zeros((), device=device)
        train_ic_sum = torch.zeros((), device=device)
        train_ic_count = torch.zeros((), device=device)

        for batch in train_pack.date_batches(config.batch_dates, shuffle=config.shuffle_dates):
            prediction = _call_model(model, batch.data, forward_fn)
            if prediction.shape != batch.labels.shape:
                raise ValueError(
                    f"model output must be date x symbol: {tuple(prediction.shape)} "
                    f"!= {tuple(batch.labels.shape)}"
                )
            loss = loss_fn(prediction, batch.labels, batch.mask)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            if config.gradient_clip is not None:
                torch.nn.utils.clip_grad_norm_(model.parameters(), config.gradient_clip)
            optimizer.step()

            n_dates = torch.tensor(float(batch.labels.shape[0]), device=device)
            loss_sum = loss_sum + loss.detach() * n_dates
            loss_weight = loss_weight + n_dates
            ic = cross_sectional_ic(prediction.detach(), batch.labels, batch.mask)
            valid_ic = torch.isfinite(ic)
            train_ic_sum = train_ic_sum + torch.where(valid_ic, ic, torch.zeros_like(ic)).sum()
            train_ic_count = train_ic_count + valid_ic.sum().to(train_ic_count.dtype)

        train_loss = loss_sum / loss_weight.clamp_min(1.0)
        train_ic = train_ic_sum / train_ic_count.clamp_min(1.0)
        train_ic = torch.where(
            train_ic_count > 0, train_ic, torch.full_like(train_ic, float("nan"))
        )

        validation_ic = torch.full((), float("nan"), device=device)
        if validation_pack is not None:
            model.eval()
            validation_ic, _ = _aggregate_batches(
                model,
                validation_pack,
                batch_dates=config.batch_dates,
                forward_fn=forward_fn,
            )
        selection_metric = validation_ic if validation_pack is not None else train_ic

        # Exactly one explicit metric synchronization per epoch.
        epoch_values = torch.stack((train_loss, train_ic, validation_ic, selection_metric))
        loss_value, train_ic_value, validation_ic_value, metric_value = (
            epoch_values.detach().cpu().tolist()
        )
        improved = math.isfinite(metric_value) and (
            metric_value > best_metric + config.min_delta
            if config.maximize_metric
            else metric_value < best_metric - config.min_delta
        )
        if improved:
            best_metric = float(metric_value)
            best_epoch = epoch
            bad_epochs = 0
            best_state_dict = _clone_state_dict(model)
        else:
            bad_epochs += 1

        summary = EpochSummary(
            epoch=epoch,
            train_loss=float(loss_value),
            train_ic=float(train_ic_value),
            validation_ic=float(validation_ic_value),
            selection_metric=float(metric_value),
            best_metric=float(best_metric),
            best_epoch=best_epoch,
            bad_epochs=bad_epochs,
        )
        history.append(summary)
        resume_payload = {
            "checkpoint_identity": metadata.identity(),
            "epoch": epoch,
            "model_state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "best_state_dict": best_state_dict,
            "early_stop": {
                "best_metric": best_metric,
                "best_epoch": best_epoch,
                "bad_epochs": bad_epochs,
                "patience": config.patience,
                "min_delta": config.min_delta,
                "maximize_metric": config.maximize_metric,
            },
            "history": [asdict(item) for item in history],
            **_capture_rng(),
        }
        _atomic_torch_save(resume_payload, resume_path)
        completed_epoch = epoch

        if epoch_callback is not None:
            epoch_callback(summary)
        if bad_epochs >= config.patience:
            break

    if best_epoch < 0 or not math.isfinite(best_metric):
        raise RuntimeError("training produced no finite cross-sectional IC; resume retained")

    model.load_state_dict(best_state_dict)
    training_summary = {
        "best_metric": best_metric,
        "best_epoch": best_epoch,
        "completed_epoch": completed_epoch,
        "start_epoch": start_epoch,
        "resumed_from_epoch": resumed_from_epoch,
    }
    checkpoint_payload = {
        **metadata.to_dict(),
        "state_dict": model.state_dict(),
        "training": training_summary,
        "saved_at": _utc_now(),
    }
    _atomic_torch_save(checkpoint_payload, checkpoint_path)
    manifest_path = write_year_manifest(
        checkpoint_root,
        metadata,
        checkpoint_path,
        training=training_summary,
    )
    if resume_path.exists():
        resume_path.unlink()

    return TrainResult(
        checkpoint_path=checkpoint_path,
        manifest_path=manifest_path,
        resume_path=resume_path,
        start_epoch=start_epoch,
        completed_epoch=completed_epoch,
        resumed_from_epoch=resumed_from_epoch,
        best_epoch=best_epoch,
        best_metric=best_metric,
        history=tuple(history),
    )


class _TinyModel(nn.Module):
    def __init__(self, n_features: int) -> None:
        super().__init__()
        self.linear = nn.Linear(n_features, 1)

    def forward(self, data: Tensor) -> Tensor:
        return self.linear(data).squeeze(-1)


class _ExpectedSelftestInterrupt(RuntimeError):
    pass


def selftest() -> None:
    """Exercise IC, atomic resume, continuation, and final cleanup in /tmp."""

    torch.manual_seed(7)
    np.random.seed(7)
    n_dates, n_symbols, n_features, window = 6, 24, 3, 3
    base = torch.randn(n_dates + window - 1, n_symbols, n_features)
    window_index = (
        torch.arange(n_dates, dtype=torch.long)[:, None]
        + torch.arange(window, dtype=torch.long)[None, :]
    )
    data = torch.stack(
        [base[index : index + window].mean(dim=0) for index in range(n_dates)],
        dim=0,
    )
    labels = data[..., 0] - 0.35 * data[..., 1] + 0.15 * data[..., 2]
    mask = torch.ones(n_dates, n_symbols, dtype=torch.bool)
    mask[:, -1] = False
    dense_pack = GpuPack.from_data(data, labels, mask, device="cpu")

    def materialize_window(
        resident: Mapping[str, Tensor],
        sample_index: Tensor,
    ) -> Tensor:
        indices = resident["window_index"].index_select(0, sample_index)
        selected = resident["base"].index_select(0, indices.reshape(-1))
        shape = (indices.shape[0], indices.shape[1], n_symbols, n_features)
        return selected.reshape(shape).mean(dim=1)

    pack = IndexedGpuWindowPack.from_data(
        {"base": base, "window_index": window_index},
        labels,
        mask,
        materialize=materialize_window,
        device="cpu",
    )
    all_dates = torch.arange(n_dates, dtype=torch.long)
    indexed_batch = pack.batch(all_dates)
    dense_batch = dense_pack.batch(all_dates)
    if not isinstance(indexed_batch.data, Tensor) or not isinstance(dense_batch.data, Tensor):
        raise AssertionError("indexed/dense selftest expected tensor data")
    if not torch.allclose(indexed_batch.data, dense_batch.data, atol=1e-7, rtol=0.0):
        raise AssertionError("indexed GPU window materialization diverged from dense windows")
    persistent_window_bytes = int(
        n_dates * n_symbols * window * n_features * torch.empty((), dtype=torch.float32).element_size()
    )
    if pack.resident_bytes >= persistent_window_bytes + labels.numel() * labels.element_size():
        raise AssertionError("indexed pack did not eliminate persistent overlapping windows")
    train_view = pack.view(0, 4)
    validation_view = pack.view(4, n_dates)
    if (
        train_view.resident["base"].data_ptr()
        != validation_view.resident["base"].data_ptr()
    ):
        raise AssertionError("indexed train/validation views duplicated resident base storage")
    if not torch.allclose(
        train_view.batch(torch.arange(4)).data,
        dense_pack.batch(torch.arange(4)).data,
        atol=1e-7,
        rtol=0.0,
    ):
        raise AssertionError("indexed sample lookup changed view semantics")

    perfect_ic = cross_sectional_ic(labels * 2.0, labels, mask)
    if not torch.allclose(perfect_ic, torch.ones_like(perfect_ic), atol=1e-5):
        raise AssertionError(f"cross-sectional IC selftest failed: {perfect_ic}")

    model_config = {"type": "linear", "features": n_features}
    schema = {"shape": ["date", "symbol", "feature"], "features": n_features}
    scaler_without_hash = {
        "kind": "identity",
        "fit_cutoff": "2019-12-20",
        "说明": "自测",
    }
    scaler = {
        **scaler_without_hash,
        "content_hash": stable_hash(scaler_without_hash),
    }
    timeline = {
        "train_start": "2017-01-03",
        "train_end": "2018-12-28",
        "validation_start": "2019-01-02",
        "validation_end": "2019-12-20",
        "label_start": "2017-01-03",
        "label_end": "2019-12-20",
        "test_start": "2020-01-02",
        "test_end": "2020-12-31",
    }
    lineage = {
        "matrix_names": ["selftest_feature_matrix"],
        "matrix_versions": {"selftest_feature_matrix": "v1"},
        "matrix_schema_hashes": {
            "selftest_feature_matrix": stable_hash(
                {"index": "date", "columns": "symbol", "dtype": "float32"}
            )
        },
        "coverage_cutoff": "2019-12-20",
        "feature_order_hash": stable_hash(schema),
        "preprocess_hash": scaler["content_hash"],
        "units": {"feature_0": "dimensionless"},
        "adjustment": "none",
    }
    metadata = CheckpointMetadata(
        checkpoint_version=2,
        code_version="0.2.2",
        spec_version="0.2.2",
        recipe_version="ht_fullfreq_chip.recipe.v0.2.2",
        factor_code="HT_TRAIN_COMMON_SELFTEST",
        model_variant="tiny_linear",
        mode="annual",
        year=2020,
        seed=0,
        expected_seeds=(0,),
        schema_hash=stable_hash(schema),
        config_hash=stable_hash(model_config),
        train_asof="2019-12-20",
        symbol_universe_asof="2019-12-20",
        label_cutoff="2019-12-20",
        serving_start="2020-01-02",
        serving_end="2020-12-31",
        symbol_count=n_symbols,
        universe_policy={
            "code": "selftest",
            "pit": True,
            "membership_dataset": "selftest_membership",
            "membership_version": "v1",
            "membership_sha256": stable_hash(
                {"dataset": "selftest_membership", "version": "v1"}
            ),
            "membership_cutoff": "2019-12-20",
            "symbol_hash": stable_hash([f"S{index:04d}" for index in range(n_symbols)]),
        },
        eligibility_policy={"说明": "仅自测", "finite_label": True},
        scaler=scaler,
        model_config=model_config,
        timeline=timeline,
        lineage=lineage,
        schedule_kind="annual",
    )
    config = TrainConfig(
        epochs=3,
        batch_dates=2,
        patience=5,
        gradient_clip=5.0,
        shuffle_dates=False,
    )

    with TemporaryDirectory(prefix="aqh_train_common_") as tmp:
        root = Path(tmp)
        expected_checkpoint = checkpoint_file(root, metadata)
        expected_resume = resume_file(expected_checkpoint)

        first_model = _TinyModel(n_features)
        first_optimizer = torch.optim.Adam(first_model.parameters(), lr=0.05)

        def interrupt_after_first_epoch(summary: EpochSummary) -> None:
            if summary.epoch == 0:
                raise _ExpectedSelftestInterrupt("simulated interruption")

        try:
            train_model(
                first_model,
                first_optimizer,
                pack,
                checkpoint_root=root,
                metadata=metadata,
                config=config,
                validation_pack=pack,
                epoch_callback=interrupt_after_first_epoch,
            )
        except _ExpectedSelftestInterrupt:
            pass
        else:
            raise AssertionError("selftest interruption was not raised")

        if not expected_resume.exists() or expected_checkpoint.exists():
            raise AssertionError("atomic resume was not retained after interruption")
        resume_payload = torch.load(expected_resume, map_location="cpu", weights_only=False)
        for key in (
            "checkpoint_identity",
            "model_state_dict",
            "optimizer_state_dict",
            "early_stop",
            "epoch",
            "torch_rng_state",
            "numpy_rng_state",
            "cuda_rng_state_all",
        ):
            if key not in resume_payload:
                raise AssertionError(f"resume payload missing {key}")
        if resume_payload["checkpoint_identity"].get("timeline") != timeline:
            raise AssertionError("resume identity did not bind timeline")
        if resume_payload["checkpoint_identity"].get("lineage") != lineage:
            raise AssertionError("resume identity did not bind lineage")

        changed_metadata = CheckpointMetadata(
            **{
                **metadata.__dict__,
                "timeline": {**timeline, "train_start": "2017-01-04"},
                "lineage": {
                    **lineage,
                    "units": {"feature_0": "changed_for_identity_test"},
                },
            }
        )
        changed_model = _TinyModel(n_features)
        changed_optimizer = torch.optim.Adam(changed_model.parameters(), lr=0.05)
        try:
            train_model(
                changed_model,
                changed_optimizer,
                pack,
                checkpoint_root=root,
                metadata=changed_metadata,
                config=config,
                validation_pack=pack,
            )
        except ValueError as exc:
            if "resume checkpoint identity mismatch" not in str(exc):
                raise
        else:
            raise AssertionError("changed timeline/lineage did not invalidate resume")

        resumed_epochs: list[int] = []
        resumed_model = _TinyModel(n_features)
        resumed_optimizer = torch.optim.Adam(resumed_model.parameters(), lr=0.05)
        result = train_model(
            resumed_model,
            resumed_optimizer,
            pack,
            checkpoint_root=root,
            metadata=metadata,
            config=config,
            validation_pack=pack,
            epoch_callback=lambda summary: resumed_epochs.append(summary.epoch),
        )
        if result.resumed_from_epoch != 0 or result.start_epoch != 1:
            raise AssertionError("training did not continue from the saved epoch")
        if not resumed_epochs or resumed_epochs[0] != 1:
            raise AssertionError(f"unexpected resumed epoch sequence: {resumed_epochs}")
        if not result.checkpoint_path.exists() or result.resume_path.exists():
            raise AssertionError("formal checkpoint save did not remove resume")
        payload = torch.load(result.checkpoint_path, map_location="cpu", weights_only=False)
        required = {
            "checkpoint_version",
            "code_version",
            "spec_version",
            "recipe_version",
            "factor_code",
            "model_variant",
            "seed",
            "expected_seeds",
            "schema_hash",
            "config_hash",
            "train_asof",
            "symbol_universe_asof",
            "label_cutoff",
            "serving_start",
            "serving_end",
            "symbol_count",
            "universe_policy",
            "eligibility_policy",
            "scaler",
            "model_config",
            "timeline",
            "lineage",
            "schedule_kind",
            "state_dict",
        }
        missing = required.difference(payload)
        if missing:
            raise AssertionError(f"formal checkpoint missing fields: {sorted(missing)}")
        manifest_text = result.manifest_path.read_text(encoding="utf-8")
        if "说明" not in manifest_text or "\\u8bf4\\u660e" in manifest_text:
            raise AssertionError("manifest JSON did not preserve UTF-8 text")
        manifest = json.loads(manifest_text)
        if manifest["seed"] != [0] or not manifest["complete"]:
            raise AssertionError("year manifest seed gate is incorrect")
        shared_keys = (
            "checkpoint_version",
            "code_version",
            "spec_version",
            "recipe_version",
            "factor_code",
            "model_variant",
            "mode",
            "year",
            "expected_seeds",
            "schema_hash",
            "config_hash",
            "train_asof",
            "symbol_universe_asof",
            "label_cutoff",
            "serving_start",
            "serving_end",
            "symbol_count",
            "universe_policy",
            "eligibility_policy",
            "scaler",
            "model_config",
            "timeline",
            "lineage",
            "schedule_kind",
        )
        for key in shared_keys:
            if payload[key] != manifest[key]:
                raise AssertionError(f"checkpoint/manifest field mismatch: {key}")
        item = manifest["checkpoints"]["0"]
        expected_size = result.checkpoint_path.stat().st_size
        expected_sha = _file_sha256(result.checkpoint_path)
        if item.get("size_bytes") != expected_size:
            raise AssertionError("manifest checkpoint size_bytes mismatch")
        if item.get("sha256") != expected_sha or len(expected_sha) != 64:
            raise AssertionError("manifest checkpoint SHA256 mismatch")

    print("train_common selftest PASS")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ht_fullfreq_chip common training primitives")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("selftest", help="run CPU-only temporary-directory checks")
    args = parser.parse_args(argv)
    if args.command == "selftest":
        selftest()
        return 0
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())

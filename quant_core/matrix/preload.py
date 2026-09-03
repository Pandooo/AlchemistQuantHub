"""Local read-only mmap bundles for preloaded matrix frames.

This module is deliberately independent from :class:`MatrixAdapter` and from
the RQAlpha bridge.  A coordinator can build one bundle from already loaded
physical matrix frames, while ``spawn`` workers attach to the same local files
without re-reading the remote matrix store.  PIT slicing remains the caller's
responsibility; the bundle stores the complete physical frame, not a
``get_matrix(T=...)`` result.

The format is intentionally strict:

* the bundle directory appears atomically only after every payload and the
  manifest have been fsynced;
* every ndarray payload is opened with ``numpy.load(..., mmap_mode="r")``;
* callers must provide and match an exact bundle identity and exact per-frame
  source identities, preventing accidental reuse after a source snapshot changes;
* source identity and query semantics are separate manifest objects.  Every
  frame carries a fail-closed semantic contract (index levels, watermark,
  event-state behaviour, and non-PIT warning state), so mmap transport cannot
  silently change :class:`MatrixAdapter` behaviour;
* cleanup refuses to remove a directory that is not a valid, identity-matched
  preload bundle.

Only NumPy fixed-width dtypes are supported.  Object and pandas extension
dtypes are rejected because reconstructing them would require per-worker
materialisation and would violate the read-only mmap contract.  Matrix callers
should normalise date/string fields to fixed-width NumPy representations before
building a bundle, or leave small unsupported frames on the ordinary path.

Axis metadata uses pickle to preserve arbitrary pandas Index/MultiIndex
objects.  Attach only bundles created locally by the same trusted AQH runtime;
this is not an interchange format for untrusted input.
"""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import shutil
import sys
import uuid
import warnings
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

# Python 3.10 兼容: datetime.UTC 是 3.11+ 别名, 远端 GPU Pod 仍是 3.10。
UTC = timezone.utc
from pathlib import Path
from typing import Any, Final

import numpy as np
import pandas as pd

_FORMAT: Final = "aqh_matrix_preload"
_FORMAT_VERSION: Final = 2
_MANIFEST_NAME: Final = "manifest.json"
_HASH_CHUNK_BYTES: Final = 8 * 1024 * 1024


class MatrixPreloadError(RuntimeError):
    """Base error for preload bundle operations."""


class MatrixPreloadBuildError(MatrixPreloadError):
    """Raised when a bundle cannot be built safely."""


class MatrixPreloadIntegrityError(MatrixPreloadError):
    """Raised when a bundle is incomplete, corrupt, or structurally invalid."""


class MatrixPreloadIdentityError(MatrixPreloadError):
    """Raised when the expected source identity does not match the manifest."""


class MatrixPreloadUnsupportedDtypeError(MatrixPreloadBuildError):
    """Raised when a frame cannot be represented as a read-only mmap."""


JsonIdentity = Mapping[str, Any]


@dataclass(frozen=True)
class MatrixPreloadFrameSemantics:
    """Query semantics that must survive physical-frame transport.

    ``watermark=None`` is an explicit value (for a frame with no storage
    watermark), not a missing key.  Likewise ``non_pit=False`` must be paired
    with ``non_pit_warning=None``.  Requiring every field prevents a worker
    from silently choosing ordinary-PIT/event-state defaults when metadata was
    accidentally omitted by the coordinator.
    """

    index_nlevels: int
    watermark: str | None
    event_state_snapshot: bool
    non_pit: bool
    non_pit_warning: str | None

    def __post_init__(self) -> None:
        if isinstance(self.index_nlevels, bool) or not isinstance(self.index_nlevels, int):
            raise ValueError("index_nlevels must be an integer")
        if self.index_nlevels < 1:
            raise ValueError("index_nlevels must be >= 1")
        if self.watermark is not None:
            if not isinstance(self.watermark, str) or not self.watermark.strip():
                raise ValueError("watermark must be null or a non-empty timestamp string")
            try:
                normalised = pd.Timestamp(self.watermark).strftime("%Y-%m-%d")
            except (TypeError, ValueError) as exc:
                raise ValueError("watermark must be null or a valid timestamp string") from exc
            object.__setattr__(self, "watermark", normalised)
        if not isinstance(self.event_state_snapshot, bool):
            raise ValueError("event_state_snapshot must be a boolean")
        if not isinstance(self.non_pit, bool):
            raise ValueError("non_pit must be a boolean")
        if self.non_pit:
            if not isinstance(self.non_pit_warning, str) or not self.non_pit_warning.strip():
                raise ValueError("non_pit=True requires a non-empty non_pit_warning")
        elif self.non_pit_warning is not None:
            raise ValueError("non_pit=False requires non_pit_warning=null")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> MatrixPreloadFrameSemantics:
        """Parse an exact semantic mapping; missing/unknown keys fail closed."""

        if not isinstance(value, Mapping):
            raise ValueError("frame semantics must be a mapping")
        required = {
            "index_nlevels",
            "watermark",
            "event_state_snapshot",
            "non_pit",
            "non_pit_warning",
        }
        actual = set(value)
        if actual != required:
            raise ValueError(
                "frame semantics keys must match the contract exactly; "
                f"missing={sorted(required - actual)}, extra={sorted(actual - required)}"
            )
        return cls(**{key: value[key] for key in sorted(required)})

    def to_dict(self) -> dict[str, Any]:
        """Return a detached JSON-compatible representation."""

        return asdict(self)


def _absolute_path(path: str | os.PathLike[str]) -> Path:
    """Return an absolute path without resolving (and hiding) symlinks."""

    return Path(os.path.abspath(os.path.expanduser(os.fspath(path))))


def _canonical_json(value: Any) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    except (TypeError, ValueError) as exc:
        raise MatrixPreloadIdentityError("preload identity must contain only finite, JSON-serialisable values") from exc


def _normalise_identity(identity: JsonIdentity, *, label: str) -> dict[str, Any]:
    if not isinstance(identity, Mapping):
        raise MatrixPreloadIdentityError(f"{label} must be a mapping")
    try:
        normalised = json.loads(_canonical_json(identity))
    except json.JSONDecodeError as exc:  # pragma: no cover - json.dumps output is valid JSON
        raise MatrixPreloadIdentityError(f"{label} is not valid JSON") from exc
    if not isinstance(normalised, dict):  # defensive; Mapping always serialises as an object
        raise MatrixPreloadIdentityError(f"{label} must serialise to a JSON object")
    return normalised


def _normalise_frame_source_identities(
    identities: Mapping[str, JsonIdentity],
    *,
    frame_names: set[str] | None = None,
) -> dict[str, dict[str, Any]]:
    if not isinstance(identities, Mapping):
        raise MatrixPreloadIdentityError("frame_source_identities must be a mapping")
    actual_names = set(identities)
    if not all(isinstance(name, str) and name for name in actual_names):
        raise MatrixPreloadIdentityError("frame identity names must be non-empty strings")
    if frame_names is not None and actual_names != frame_names:
        missing = sorted(frame_names - actual_names)
        extra = sorted(actual_names - frame_names)
        raise MatrixPreloadIdentityError(
            "frame_source_identities must match frames exactly; "
            f"missing={missing}, extra={extra}"
        )
    return {
        name: _normalise_identity(identity, label=f"frame identity {name!r}")
        for name, identity in sorted(identities.items())
    }


def _resolve_frame_source_identities(
    frame_source_identities: Mapping[str, JsonIdentity] | None,
    legacy_frame_identities: Mapping[str, JsonIdentity] | None,
    *,
    label: str,
) -> Mapping[str, JsonIdentity]:
    """Resolve the deprecated ambiguous argument without weakening v2 metadata."""

    if frame_source_identities is not None and legacy_frame_identities is not None:
        raise MatrixPreloadIdentityError(
            f"{label} and deprecated frame_identities cannot both be provided"
        )
    if frame_source_identities is not None:
        return frame_source_identities
    if legacy_frame_identities is None:
        raise MatrixPreloadIdentityError(f"{label} is required")
    warnings.warn(
        "frame_identities is deprecated; use frame_source_identities to keep "
        "source identity separate from frame_semantics",
        DeprecationWarning,
        stacklevel=3,
    )
    return legacy_frame_identities


def _normalise_frame_semantics(
    semantics: Mapping[str, MatrixPreloadFrameSemantics | Mapping[str, Any]],
    *,
    frame_names: set[str] | None = None,
    error_type: type[MatrixPreloadError] = MatrixPreloadIntegrityError,
) -> dict[str, dict[str, Any]]:
    if not isinstance(semantics, Mapping):
        raise error_type("frame_semantics must be a mapping")
    actual_names = set(semantics)
    if not all(isinstance(name, str) and name for name in actual_names):
        raise error_type("frame semantic names must be non-empty strings")
    if frame_names is not None and actual_names != frame_names:
        missing = sorted(frame_names - actual_names)
        extra = sorted(actual_names - frame_names)
        raise error_type(
            f"frame_semantics must match frames exactly; missing={missing}, extra={extra}"
        )

    result: dict[str, dict[str, Any]] = {}
    for name, value in sorted(semantics.items()):
        try:
            parsed = (
                value
                if isinstance(value, MatrixPreloadFrameSemantics)
                else MatrixPreloadFrameSemantics.from_mapping(value)
            )
        except ValueError as exc:
            raise error_type(f"invalid frame semantics for {name!r}: {exc}") from exc
        result[name] = parsed.to_dict()
    return result


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(_HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def _fsync_directory(path: Path) -> None:
    """Best-effort directory fsync for durable rename ordering."""

    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        # Some filesystems do not support fsync on directories.  The atomic
        # rename still protects readers from observing a partial manifest.
        pass
    finally:
        os.close(descriptor)


def _write_bytes(path: Path, payload: bytes) -> dict[str, Any]:
    with path.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    return {
        "path": path.name,
        "size": path.stat().st_size,
        "sha256": hashlib.sha256(payload).hexdigest(),
    }


def _write_npy(path: Path, values: np.ndarray) -> dict[str, Any]:
    with path.open("xb") as stream:
        np.save(stream, values, allow_pickle=False)
        stream.flush()
        os.fsync(stream.fileno())
    return {
        "path": path.name,
        "size": path.stat().st_size,
        "sha256": _sha256(path),
    }


def _write_manifest_atomic(path: Path, manifest: Mapping[str, Any]) -> None:
    payload = (
        json.dumps(
            manifest,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            indent=2,
        )
        + "\n"
    ).encode("utf-8")
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        _fsync_directory(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def _dtype_runs(frame: pd.DataFrame, *, frame_name: str) -> list[tuple[int, int, np.dtype[Any]]]:
    dtypes: list[np.dtype[Any]] = []
    for position, pandas_dtype in enumerate(frame.dtypes.tolist()):
        try:
            dtype = np.dtype(pandas_dtype)
        except TypeError as exc:
            raise MatrixPreloadUnsupportedDtypeError(
                f"frame {frame_name!r} column {position} has non-NumPy dtype {pandas_dtype!s}"
            ) from exc
        if dtype.hasobject or dtype.kind == "U":
            raise MatrixPreloadUnsupportedDtypeError(
                f"frame {frame_name!r} column {position} has dtype {pandas_dtype!s}; "
                "object/unicode values cannot be attached as a zero-copy read-only mmap"
            )
        dtypes.append(dtype)

    runs: list[tuple[int, int, np.dtype[Any]]] = []
    start = 0
    while start < len(dtypes):
        stop = start + 1
        while stop < len(dtypes) and dtypes[stop] == dtypes[start]:
            stop += 1
        runs.append((start, stop, dtypes[start]))
        start = stop
    return runs


def _write_frame(
    root: Path,
    *,
    ordinal: int,
    name: str,
    frame: pd.DataFrame,
    source_identity: Mapping[str, Any],
    semantics: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(frame, pd.DataFrame):
        raise MatrixPreloadBuildError(f"frame {name!r} must be a pandas DataFrame")
    if semantics["index_nlevels"] != frame.index.nlevels:
        raise MatrixPreloadBuildError(
            f"frame {name!r} semantic index_nlevels={semantics['index_nlevels']} "
            f"does not match physical frame index_nlevels={frame.index.nlevels}"
        )

    frame_dir_name = f"frame-{ordinal:04d}"
    frame_dir = root / frame_dir_name
    frame_dir.mkdir()

    index_meta = _write_bytes(
        frame_dir / "index.pkl",
        pickle.dumps(frame.index, protocol=pickle.HIGHEST_PROTOCOL),
    )
    columns_meta = _write_bytes(
        frame_dir / "columns.pkl",
        pickle.dumps(frame.columns, protocol=pickle.HIGHEST_PROTOCOL),
    )

    blocks: list[dict[str, Any]] = []
    for block_number, (start, stop, dtype) in enumerate(_dtype_runs(frame, frame_name=name)):
        values = frame.iloc[:, start:stop].to_numpy(dtype=dtype, copy=True)
        values = np.ascontiguousarray(values)
        if values.shape != (len(frame.index), stop - start):
            raise MatrixPreloadBuildError(f"frame {name!r} block {block_number} has unexpected shape {values.shape}")
        payload_meta = _write_npy(frame_dir / f"values-{block_number:04d}.npy", values)
        blocks.append(
            {
                **payload_meta,
                "column_start": start,
                "column_stop": stop,
                "dtype": dtype.str,
                "shape": list(values.shape),
                "nbytes": values.nbytes,
            }
        )

    _fsync_directory(frame_dir)
    return {
        "name": name,
        "source_identity": source_identity,
        "semantics": semantics,
        "directory": frame_dir_name,
        "shape": [len(frame.index), len(frame.columns)],
        "index": index_meta,
        "columns": columns_meta,
        "blocks": blocks,
    }


def _resolve_member(root: Path, relative: Any, *, label: str) -> Path:
    if not isinstance(relative, str) or not relative:
        raise MatrixPreloadIntegrityError(f"{label} path must be a non-empty string")
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise MatrixPreloadIntegrityError(f"{label} path escapes bundle: {relative!r}")
    canonical_root = root.resolve(strict=False)
    resolved = (root / candidate).resolve(strict=False)
    try:
        resolved.relative_to(canonical_root)
    except ValueError as exc:
        raise MatrixPreloadIntegrityError(f"{label} path escapes bundle: {relative!r}") from exc
    return resolved


def _read_json_manifest(root: Path) -> dict[str, Any]:
    if root.is_symlink():
        raise MatrixPreloadIntegrityError(f"bundle root must not be a symlink: {root}")
    manifest_path = root / _MANIFEST_NAME
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise MatrixPreloadIntegrityError(f"missing regular {_MANIFEST_NAME}: {root}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MatrixPreloadIntegrityError(f"cannot read preload manifest: {manifest_path}") from exc
    if not isinstance(manifest, dict):
        raise MatrixPreloadIntegrityError("preload manifest must be a JSON object")
    if manifest.get("format") != _FORMAT:
        raise MatrixPreloadIntegrityError(
            f"unsupported preload format/version: {manifest.get('format')!r}/{manifest.get('format_version')!r}"
        )
    if manifest.get("format_version") != _FORMAT_VERSION:
        if manifest.get("format_version") == 1:
            raise MatrixPreloadIntegrityError(
                "preload format v1 lacks explicit fail-closed frame semantics; "
                "rebuild the local bundle with format v2"
            )
        raise MatrixPreloadIntegrityError(
            f"unsupported preload format/version: {manifest.get('format')!r}/{manifest.get('format_version')!r}"
        )
    if not isinstance(manifest.get("frames"), list):
        raise MatrixPreloadIntegrityError("preload manifest frames must be a list")
    if not isinstance(manifest.get("identity"), dict):
        raise MatrixPreloadIntegrityError("preload manifest identity must be an object")
    expected_runtime = {
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "byteorder": sys.byteorder,
    }
    runtime = manifest.get("runtime")
    if runtime != expected_runtime:
        raise MatrixPreloadIntegrityError(
            "preload runtime mismatch; local mmap bundles are environment-bound: "
            f"expected={_canonical_json(expected_runtime)}, "
            f"actual={_canonical_json(runtime) if isinstance(runtime, dict) else runtime!r}"
        )
    return manifest


def _validate_contract(
    manifest: Mapping[str, Any],
    *,
    expected_identity: JsonIdentity,
    expected_frame_source_identities: Mapping[str, JsonIdentity],
    expected_frame_semantics: Mapping[
        str, MatrixPreloadFrameSemantics | Mapping[str, Any]
    ],
) -> tuple[
    dict[str, Any],
    dict[str, dict[str, Any]],
    dict[str, dict[str, Any]],
]:
    expected = _normalise_identity(expected_identity, label="expected_identity")
    expected_sources = _normalise_frame_source_identities(
        expected_frame_source_identities
    )
    expected_semantics = _normalise_frame_semantics(expected_frame_semantics)
    if set(expected_sources) != set(expected_semantics):
        raise MatrixPreloadIntegrityError(
            "expected frame source identities and semantics must name the same frames; "
            f"sources={sorted(expected_sources)}, semantics={sorted(expected_semantics)}"
        )
    actual = _normalise_identity(manifest["identity"], label="manifest identity")

    raw_frames = manifest["frames"]
    actual_sources: dict[str, dict[str, Any]] = {}
    raw_semantics: dict[str, Mapping[str, Any]] = {}
    for position, entry in enumerate(raw_frames):
        if not isinstance(entry, dict):
            raise MatrixPreloadIntegrityError(f"frame entry {position} must be an object")
        name = entry.get("name")
        if not isinstance(name, str) or not name:
            raise MatrixPreloadIntegrityError(f"frame entry {position} has an invalid name")
        if name in actual_sources:
            raise MatrixPreloadIntegrityError(f"duplicate frame entry {name!r}")
        raw_identity = entry.get("source_identity")
        if not isinstance(raw_identity, dict):
            raise MatrixPreloadIntegrityError(
                f"frame {name!r} source_identity must be an object"
            )
        actual_sources[name] = _normalise_identity(
            raw_identity,
            label=f"manifest frame source identity {name!r}",
        )
        raw_semantic = entry.get("semantics")
        if not isinstance(raw_semantic, dict):
            raise MatrixPreloadIntegrityError(
                f"frame {name!r} semantics must be an object"
            )
        raw_semantics[name] = raw_semantic
    actual_semantics = _normalise_frame_semantics(raw_semantics)
    if set(actual_sources) != set(actual_semantics):  # defensive: populated together above
        raise MatrixPreloadIntegrityError(
            "manifest frame source identities and semantics name different frames"
        )

    if _canonical_json(actual) != _canonical_json(expected):
        raise MatrixPreloadIdentityError(
            f"bundle identity mismatch; expected={_canonical_json(expected)}, actual={_canonical_json(actual)}"
        )
    if set(actual_sources) != set(expected_sources):
        raise MatrixPreloadIdentityError(
            "frame source identity names mismatch; "
            f"expected={sorted(expected_sources)}, actual={sorted(actual_sources)}"
        )
    for name in sorted(actual_sources):
        if _canonical_json(actual_sources[name]) != _canonical_json(expected_sources[name]):
            raise MatrixPreloadIdentityError(
                f"frame source identity mismatch for {name!r}; "
                f"expected={_canonical_json(expected_sources[name])}, "
                f"actual={_canonical_json(actual_sources[name])}"
            )
    if set(actual_semantics) != set(expected_semantics):
        raise MatrixPreloadIntegrityError(
            "frame semantic names mismatch; "
            f"expected={sorted(expected_semantics)}, actual={sorted(actual_semantics)}"
        )
    for name in sorted(actual_semantics):
        if _canonical_json(actual_semantics[name]) != _canonical_json(
            expected_semantics[name]
        ):
            raise MatrixPreloadIntegrityError(
                f"frame semantics mismatch for {name!r}; "
                f"expected={_canonical_json(expected_semantics[name])}, "
                f"actual={_canonical_json(actual_semantics[name])}"
            )
    return actual, actual_sources, actual_semantics


def _validate_payload_file(
    path: Path,
    metadata: Mapping[str, Any],
    *,
    label: str,
    verify_hash: bool,
) -> None:
    if not path.is_file() or path.is_symlink():
        raise MatrixPreloadIntegrityError(f"{label} is not a regular file: {path}")
    expected_size = metadata.get("size")
    if not isinstance(expected_size, int) or expected_size < 0:
        raise MatrixPreloadIntegrityError(f"{label} has invalid size metadata")
    actual_size = path.stat().st_size
    if actual_size != expected_size:
        raise MatrixPreloadIntegrityError(f"{label} size mismatch; expected={expected_size}, actual={actual_size}")
    expected_hash = metadata.get("sha256")
    if not isinstance(expected_hash, str) or len(expected_hash) != 64:
        raise MatrixPreloadIntegrityError(f"{label} has invalid sha256 metadata")
    if verify_hash and _sha256(path) != expected_hash:
        raise MatrixPreloadIntegrityError(f"{label} sha256 mismatch")


def _read_axis(
    frame_root: Path,
    metadata: Any,
    *,
    label: str,
    expected_length: int,
) -> pd.Index:
    if not isinstance(metadata, dict):
        raise MatrixPreloadIntegrityError(f"{label} metadata must be an object")
    path = _resolve_member(frame_root, metadata.get("path"), label=label)
    # Axes are small and pickle is executed on load, so always verify its hash
    # before unpickling, independently of the large-value checksum option.
    _validate_payload_file(path, metadata, label=label, verify_hash=True)
    try:
        axis = pickle.loads(path.read_bytes())
    except Exception as exc:
        raise MatrixPreloadIntegrityError(f"cannot decode {label}") from exc
    if not isinstance(axis, pd.Index):
        raise MatrixPreloadIntegrityError(f"{label} is not a pandas Index")
    if len(axis) != expected_length:
        raise MatrixPreloadIntegrityError(f"{label} length mismatch; expected={expected_length}, actual={len(axis)}")
    return axis


def _shape(metadata: Any, *, label: str) -> tuple[int, int]:
    if (
        not isinstance(metadata, list)
        or len(metadata) != 2
        or not all(isinstance(value, int) and value >= 0 for value in metadata)
    ):
        raise MatrixPreloadIntegrityError(f"{label} must be [non-negative rows, non-negative columns]")
    return metadata[0], metadata[1]


def _load_frame(
    root: Path,
    entry: Mapping[str, Any],
    *,
    verify_hashes: bool,
) -> tuple[pd.DataFrame, list[np.memmap]]:
    name = entry["name"]
    rows, columns_count = _shape(entry.get("shape"), label=f"frame {name!r} shape")
    frame_root = _resolve_member(root, entry.get("directory"), label=f"frame {name!r} directory")
    if not frame_root.is_dir() or frame_root.is_symlink():
        raise MatrixPreloadIntegrityError(f"frame {name!r} directory is invalid: {frame_root}")

    index = _read_axis(
        frame_root,
        entry.get("index"),
        label=f"frame {name!r} index",
        expected_length=rows,
    )
    columns = _read_axis(
        frame_root,
        entry.get("columns"),
        label=f"frame {name!r} columns",
        expected_length=columns_count,
    )
    semantics = MatrixPreloadFrameSemantics.from_mapping(entry["semantics"])
    if semantics.index_nlevels != index.nlevels:
        raise MatrixPreloadIntegrityError(
            f"frame {name!r} semantic index_nlevels={semantics.index_nlevels} "
            f"does not match attached index_nlevels={index.nlevels}"
        )

    raw_blocks = entry.get("blocks")
    if not isinstance(raw_blocks, list):
        raise MatrixPreloadIntegrityError(f"frame {name!r} blocks must be a list")

    arrays: list[np.memmap] = []
    # The production market frames are normally one homogeneous 2-D block.
    # Do not manufacture thousands of Series for that path; mixed-dtype frames
    # need the per-column construction only to prevent pandas consolidation.
    column_arrays: dict[int, pd.Series[Any]] | None = {} if len(raw_blocks) > 1 else None
    next_column = 0
    try:
        for block_number, metadata in enumerate(raw_blocks):
            if not isinstance(metadata, dict):
                raise MatrixPreloadIntegrityError(f"frame {name!r} block {block_number} metadata must be an object")
            start = metadata.get("column_start")
            stop = metadata.get("column_stop")
            if not isinstance(start, int) or not isinstance(stop, int) or start != next_column or stop <= start:
                raise MatrixPreloadIntegrityError(
                    f"frame {name!r} block {block_number} has non-contiguous column bounds {start!r}:{stop!r}"
                )
            path = _resolve_member(frame_root, metadata.get("path"), label=f"frame {name!r} block {block_number}")
            _validate_payload_file(
                path,
                metadata,
                label=f"frame {name!r} block {block_number}",
                verify_hash=verify_hashes,
            )
            try:
                array = np.load(path, allow_pickle=False, mmap_mode="r")
            except (OSError, ValueError) as exc:
                raise MatrixPreloadIntegrityError(f"cannot mmap frame {name!r} block {block_number}") from exc
            if not isinstance(array, np.memmap):
                raise MatrixPreloadIntegrityError(f"frame {name!r} block {block_number} is not mmap-backed")

            expected_shape = _shape(metadata.get("shape"), label=f"frame {name!r} block {block_number} shape")
            if array.shape != expected_shape or expected_shape != (rows, stop - start):
                raise MatrixPreloadIntegrityError(
                    f"frame {name!r} block {block_number} shape mismatch; "
                    f"manifest={expected_shape}, mmap={array.shape}, frame={(rows, stop - start)}"
                )
            try:
                expected_dtype = np.dtype(metadata.get("dtype"))
            except (TypeError, ValueError) as exc:
                raise MatrixPreloadIntegrityError(
                    f"frame {name!r} block {block_number} has invalid dtype metadata"
                ) from exc
            if array.dtype != expected_dtype:
                raise MatrixPreloadIntegrityError(
                    f"frame {name!r} block {block_number} dtype mismatch; "
                    f"expected={expected_dtype}, actual={array.dtype}"
                )
            if metadata.get("nbytes") != array.nbytes:
                raise MatrixPreloadIntegrityError(f"frame {name!r} block {block_number} nbytes mismatch")
            if array.flags.writeable:
                raise MatrixPreloadIntegrityError(f"frame {name!r} block {block_number} is unexpectedly writeable")

            arrays.append(array)
            if column_arrays is not None:
                for local_column, global_column in enumerate(range(start, stop)):
                    column_arrays[global_column] = pd.Series(array[:, local_column], index=index, copy=False)
            next_column = stop

        if next_column != columns_count:
            raise MatrixPreloadIntegrityError(
                f"frame {name!r} block coverage mismatch; covered={next_column}, columns={columns_count}"
            )

        if columns_count == 0:
            frame = pd.DataFrame(index=index, columns=columns)
        elif len(raw_blocks) == 1:
            # Preserve the single homogeneous ndarray as one pandas block.  This
            # is the common wide-matrix path and avoids thousands of Series.
            frame = pd.DataFrame(arrays[0], index=index, columns=columns, copy=False)
        else:
            # Constructing from one Series per column prevents pandas from
            # consolidating non-adjacent equal-dtype runs into private copies.
            if column_arrays is None:  # pragma: no cover - guarded by raw_blocks length
                raise MatrixPreloadIntegrityError(f"frame {name!r} mixed block assembly is unavailable")
            frame = pd.DataFrame(column_arrays, index=index, copy=False)
            frame.columns = columns

        if len(raw_blocks) == 1:
            # A single check over the pandas block is sufficient for a
            # homogeneous 5000-column market matrix.  The previous per-column
            # iloc/Series path dominated spawn attachment even though every
            # column was only another view of this same mmap.
            frame_values = frame.to_numpy(copy=False)
            if frame_values.flags.writeable or (frame_values.size and not np.shares_memory(frame_values, arrays[0])):
                raise MatrixPreloadIntegrityError(f"frame {name!r} lost the read-only mmap contract")
        else:
            # Mixed-dtype frames are uncommon and cannot expose one public 2-D
            # zero-copy view, so retain the strict per-column check there.
            for position in range(columns_count):
                column_values = frame.iloc[:, position].to_numpy(copy=False)
                if column_values.flags.writeable:
                    raise MatrixPreloadIntegrityError(
                        f"frame {name!r} column {position} lost the read-only mmap contract"
                    )
        return frame, arrays
    except Exception:
        for array in arrays:
            mmap = getattr(array, "_mmap", None)
            if mmap is not None:
                mmap.close()
        raise


def validate_matrix_preload_bundle(
    root: str | os.PathLike[str],
    *,
    expected_identity: JsonIdentity,
    expected_frame_source_identities: Mapping[str, JsonIdentity] | None = None,
    expected_frame_semantics: Mapping[
        str, MatrixPreloadFrameSemantics | Mapping[str, Any]
    ] | None = None,
    expected_frame_identities: Mapping[str, JsonIdentity] | None = None,
    verify_hashes: bool = False,
) -> dict[str, Any]:
    """Validate a bundle without retaining any mmap attachments.

    Large value-file hashes are optional so routine worker attachment does not
    turn into another full data scan.  File sizes, NumPy headers, shapes,
    dtypes, read-only mapping, axis hashes, and exact identities are always
    checked.
    """

    bundle = MatrixPreloadBundle.attach(
        root,
        expected_identity=expected_identity,
        expected_frame_source_identities=expected_frame_source_identities,
        expected_frame_semantics=expected_frame_semantics,
        expected_frame_identities=expected_frame_identities,
        verify_hashes=verify_hashes,
    )
    try:
        return bundle.manifest
    finally:
        bundle.close()


class MatrixPreloadBundle:
    """An attached collection of local, read-only mmap-backed DataFrames."""

    def __init__(
        self,
        root: Path,
        manifest: dict[str, Any],
        frames: dict[str, pd.DataFrame],
        arrays: list[np.memmap],
        identity: dict[str, Any],
        frame_source_identities: dict[str, dict[str, Any]],
        frame_semantics: dict[str, dict[str, Any]],
    ) -> None:
        self.root = root
        self._manifest = manifest
        self._frames = frames
        self._arrays = arrays
        self._identity = identity
        self._frame_source_identities = frame_source_identities
        self._frame_semantics = frame_semantics
        self._closed = False

    @classmethod
    def build(
        cls,
        root: str | os.PathLike[str],
        frames: Mapping[str, pd.DataFrame],
        *,
        identity: JsonIdentity,
        frame_source_identities: Mapping[str, JsonIdentity] | None = None,
        frame_semantics: Mapping[
            str, MatrixPreloadFrameSemantics | Mapping[str, Any]
        ] | None = None,
        frame_identities: Mapping[str, JsonIdentity] | None = None,
        verify_hashes_on_attach: bool = False,
    ) -> MatrixPreloadBundle:
        """Build a new bundle and return a validated read-only attachment.

        ``root`` must not exist.  Replacing a stale bundle is intentionally a
        separate, identity-checked cleanup operation; silently overwriting it
        would make concurrent workers observe different snapshots.
        """

        target = _absolute_path(root)
        if target.exists() or target.is_symlink():
            raise MatrixPreloadBuildError(f"preload bundle target already exists: {target}")
        if not isinstance(frames, Mapping):
            raise MatrixPreloadBuildError("frames must be a mapping")
        frame_names = set(frames)
        if not all(isinstance(name, str) and name for name in frame_names):
            raise MatrixPreloadBuildError("frame names must be non-empty strings")
        normalised_identity = _normalise_identity(identity, label="identity")
        resolved_source_identities = _resolve_frame_source_identities(
            frame_source_identities,
            frame_identities,
            label="frame_source_identities",
        )
        normalised_frame_source_identities = _normalise_frame_source_identities(
            resolved_source_identities,
            frame_names=frame_names,
        )
        if frame_semantics is None:
            raise MatrixPreloadBuildError(
                "frame_semantics is required; query semantics cannot be inferred "
                "safely from physical frame values"
            )
        normalised_frame_semantics = _normalise_frame_semantics(
            frame_semantics,
            frame_names=frame_names,
            error_type=MatrixPreloadBuildError,
        )

        target.parent.mkdir(parents=True, exist_ok=True)
        staging = target.parent / f".{target.name}.building-{uuid.uuid4().hex}"
        try:
            staging.mkdir(mode=0o700)
            frame_entries = [
                _write_frame(
                    staging,
                    ordinal=ordinal,
                    name=name,
                    frame=frames[name],
                    source_identity=normalised_frame_source_identities[name],
                    semantics=normalised_frame_semantics[name],
                )
                for ordinal, name in enumerate(sorted(frame_names))
            ]
            manifest: dict[str, Any] = {
                "format": _FORMAT,
                "format_version": _FORMAT_VERSION,
                "bundle_id": uuid.uuid4().hex,
                "created_at_utc": datetime.now(UTC).isoformat(),
                "runtime": {
                    "python": sys.version.split()[0],
                    "numpy": np.__version__,
                    "pandas": pd.__version__,
                    "byteorder": sys.byteorder,
                },
                "identity": normalised_identity,
                "frames": frame_entries,
            }
            _write_manifest_atomic(staging / _MANIFEST_NAME, manifest)
            _fsync_directory(staging)
            if target.exists() or target.is_symlink():
                raise MatrixPreloadBuildError(f"preload bundle target appeared during build: {target}")
            os.replace(staging, target)
            _fsync_directory(target.parent)
        except MatrixPreloadError:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        except Exception as exc:
            shutil.rmtree(staging, ignore_errors=True)
            raise MatrixPreloadBuildError(f"failed to build preload bundle: {target}") from exc

        return cls.attach(
            target,
            expected_identity=normalised_identity,
            expected_frame_source_identities=normalised_frame_source_identities,
            expected_frame_semantics=normalised_frame_semantics,
            verify_hashes=verify_hashes_on_attach,
        )

    @classmethod
    def attach(
        cls,
        root: str | os.PathLike[str],
        *,
        expected_identity: JsonIdentity,
        expected_frame_source_identities: Mapping[str, JsonIdentity] | None = None,
        expected_frame_semantics: Mapping[
            str, MatrixPreloadFrameSemantics | Mapping[str, Any]
        ] | None = None,
        expected_frame_identities: Mapping[str, JsonIdentity] | None = None,
        verify_hashes: bool = False,
    ) -> MatrixPreloadBundle:
        """Attach to an existing bundle after strict identity validation."""

        bundle_root = _absolute_path(root)
        manifest = _read_json_manifest(bundle_root)
        resolved_source_identities = _resolve_frame_source_identities(
            expected_frame_source_identities,
            expected_frame_identities,
            label="expected_frame_source_identities",
        )
        if expected_frame_semantics is None:
            raise MatrixPreloadIntegrityError(
                "expected_frame_semantics is required; preload attach is fail-closed"
            )
        identity, frame_source_identities, frame_semantics = _validate_contract(
            manifest,
            expected_identity=expected_identity,
            expected_frame_source_identities=resolved_source_identities,
            expected_frame_semantics=expected_frame_semantics,
        )
        frames: dict[str, pd.DataFrame] = {}
        arrays: list[np.memmap] = []
        try:
            for entry in manifest["frames"]:
                frame, frame_arrays = _load_frame(
                    bundle_root,
                    entry,
                    verify_hashes=verify_hashes,
                )
                frames[entry["name"]] = frame
                arrays.extend(frame_arrays)
        except Exception:
            for array in arrays:
                mmap = getattr(array, "_mmap", None)
                if mmap is not None:
                    mmap.close()
            raise
        return cls(
            bundle_root,
            manifest,
            frames,
            arrays,
            identity,
            frame_source_identities,
            frame_semantics,
        )

    @property
    def manifest(self) -> dict[str, Any]:
        """Return a detached JSON copy of the manifest."""

        return json.loads(json.dumps(self._manifest, ensure_ascii=False))

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._frames))

    @property
    def closed(self) -> bool:
        return self._closed

    def frame(self, name: str) -> pd.DataFrame:
        """Return a shallow frame view whose values remain read-only mmap data."""

        if self._closed:
            raise MatrixPreloadError("preload bundle is closed")
        try:
            frame = self._frames[name]
        except KeyError as exc:
            raise KeyError(f"unknown preloaded matrix frame: {name!r}") from exc
        return frame.copy(deep=False)

    def frame_source_identity(self, name: str) -> dict[str, Any]:
        """Return a detached source-snapshot identity for one frame."""

        if self._closed:
            raise MatrixPreloadError("preload bundle is closed")
        try:
            value = self._frame_source_identities[name]
        except KeyError as exc:
            raise KeyError(f"unknown preloaded matrix frame: {name!r}") from exc
        return json.loads(json.dumps(value, ensure_ascii=False))

    def frame_semantics(self, name: str) -> MatrixPreloadFrameSemantics:
        """Return the validated query semantics for one attached frame."""

        if self._closed:
            raise MatrixPreloadError("preload bundle is closed")
        try:
            value = self._frame_semantics[name]
        except KeyError as exc:
            raise KeyError(f"unknown preloaded matrix frame: {name!r}") from exc
        return MatrixPreloadFrameSemantics.from_mapping(value)

    def close(self) -> None:
        """Release this process's mmap handles.

        Frames previously returned by :meth:`frame` must not be used after
        close; they are shallow views of these mappings.
        """

        if self._closed:
            return
        self._frames.clear()
        for array in self._arrays:
            mmap = getattr(array, "_mmap", None)
            if mmap is not None:
                mmap.close()
        self._arrays.clear()
        self._closed = True

    def cleanup(self) -> None:
        """Close and identity-safely remove this bundle directory."""

        identity = self._identity
        frame_source_identities = self._frame_source_identities
        frame_semantics = self._frame_semantics
        self.close()
        cleanup_matrix_preload_bundle(
            self.root,
            expected_identity=identity,
            expected_frame_source_identities=frame_source_identities,
            expected_frame_semantics=frame_semantics,
        )

    def __enter__(self) -> MatrixPreloadBundle:
        if self._closed:
            raise MatrixPreloadError("preload bundle is closed")
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def __getstate__(self) -> dict[str, Any]:
        raise TypeError(
            "MatrixPreloadBundle cannot be pickled; pass root, source identities, "
            "and frame semantics to each spawn worker and call attach()"
        )


def cleanup_matrix_preload_bundle(
    root: str | os.PathLike[str],
    *,
    expected_identity: JsonIdentity,
    expected_frame_source_identities: Mapping[str, JsonIdentity] | None = None,
    expected_frame_semantics: Mapping[
        str, MatrixPreloadFrameSemantics | Mapping[str, Any]
    ] | None = None,
    expected_frame_identities: Mapping[str, JsonIdentity] | None = None,
    missing_ok: bool = False,
) -> None:
    """Remove an identity-matched bundle and nothing else."""

    bundle_root = _absolute_path(root)
    if not bundle_root.exists() and not bundle_root.is_symlink():
        if missing_ok:
            return
        raise MatrixPreloadIntegrityError(f"preload bundle does not exist: {bundle_root}")
    manifest = _read_json_manifest(bundle_root)
    resolved_source_identities = _resolve_frame_source_identities(
        expected_frame_source_identities,
        expected_frame_identities,
        label="expected_frame_source_identities",
    )
    if expected_frame_semantics is None:
        raise MatrixPreloadIntegrityError(
            "expected_frame_semantics is required; preload cleanup is fail-closed"
        )
    _validate_contract(
        manifest,
        expected_identity=expected_identity,
        expected_frame_source_identities=resolved_source_identities,
        expected_frame_semantics=expected_frame_semantics,
    )
    shutil.rmtree(bundle_root)
    _fsync_directory(bundle_root.parent)


__all__ = [
    "MatrixPreloadBuildError",
    "MatrixPreloadBundle",
    "MatrixPreloadError",
    "MatrixPreloadIdentityError",
    "MatrixPreloadIntegrityError",
    "MatrixPreloadUnsupportedDtypeError",
    "MatrixPreloadFrameSemantics",
    "cleanup_matrix_preload_bundle",
    "validate_matrix_preload_bundle",
]

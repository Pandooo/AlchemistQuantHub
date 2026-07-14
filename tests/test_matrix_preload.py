from __future__ import annotations

import json
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from quant_core.matrix import preload
from quant_core.matrix.preload import (
    MatrixPreloadBuildError,
    MatrixPreloadBundle,
    MatrixPreloadIdentityError,
    MatrixPreloadIntegrityError,
    MatrixPreloadUnsupportedDtypeError,
    cleanup_matrix_preload_bundle,
    validate_matrix_preload_bundle,
)


def _identity() -> dict[str, Any]:
    return {"matrix_root": "/srv/aqh/.data/matrix", "snapshot": "2026-07-14T08:00:00Z"}


def _frame_source_identities() -> dict[str, dict[str, Any]]:
    return {
        "close": {"layout": "year_blocks", "generation": "g-close", "files": 9},
        "mixed": {"layout": "fixture", "generation": "g-mixed", "files": 1},
    }


def _frame_semantics() -> dict[str, dict[str, Any]]:
    return {
        name: {
            "index_nlevels": 2,
            "watermark": "2024-01-04",
            "event_state_snapshot": False,
            "non_pit": False,
            "non_pit_warning": None,
        }
        for name in ("close", "mixed")
    }


def _frames() -> dict[str, pd.DataFrame]:
    index = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-02")),
            (pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-03")),
            (pd.Timestamp("2024-01-04"), pd.Timestamp("2024-01-04")),
        ],
        names=["ann_date", "biz_date"],
    )
    close = pd.DataFrame(
        np.array(
            [
                [10.0, 20.0],
                [10.5, np.nan],
                [11.0, 21.0],
            ],
            dtype=np.float32,
        ),
        index=index,
        columns=pd.Index(["000001.XSHE", "600000.XSHG"], name="order_book_id"),
    )
    mixed = pd.DataFrame(
        {
            "float_left": pd.Series([1.5, 2.5, 3.5], index=index, dtype=np.float32),
            "integer": pd.Series([1, 2, 3], index=index, dtype=np.int64),
            "float_right": pd.Series([4.5, 5.5, 6.5], index=index, dtype=np.float32),
        },
        index=index,
    )
    return {"close": close, "mixed": mixed}


def _spawn_attach_and_read(
    args: tuple[
        str,
        dict[str, Any],
        dict[str, dict[str, Any]],
        dict[str, dict[str, Any]],
    ],
) -> tuple[int, float, bool, str | None]:
    root, identity, frame_source_identities, frame_semantics = args
    with MatrixPreloadBundle.attach(
        root,
        expected_identity=identity,
        expected_frame_source_identities=frame_source_identities,
        expected_frame_semantics=frame_semantics,
    ) as bundle:
        frame = bundle.frame("close")
        writeable = bool(frame.to_numpy(copy=False).flags.writeable)
        error_name: str | None = None
        try:
            frame.iat[0, 0] = 999.0
        except Exception as exc:  # worker result records the concrete pandas/numpy error
            error_name = type(exc).__name__
        return os.getpid(), float(frame.iloc[:, 0].sum()), writeable, error_name


def test_build_and_attach_preserve_axes_dtypes_and_read_only_mmap(tmp_path: Path) -> None:
    root = tmp_path / "preload"
    original = _frames()
    bundle = MatrixPreloadBundle.build(
        root,
        original,
        identity=_identity(),
        frame_source_identities=_frame_source_identities(),
        frame_semantics=_frame_semantics(),
    )
    try:
        assert bundle.names == ("close", "mixed")
        for name, expected in original.items():
            actual = bundle.frame(name)
            pd.testing.assert_index_equal(actual.index, expected.index)
            pd.testing.assert_index_equal(actual.columns, expected.columns)
            assert actual.dtypes.tolist() == expected.dtypes.tolist()
            for position in range(actual.shape[1]):
                np.testing.assert_array_equal(
                    actual.iloc[:, position].to_numpy(copy=False),
                    expected.iloc[:, position].to_numpy(copy=False),
                )
                assert not actual.iloc[:, position].to_numpy(copy=False).flags.writeable

        close = bundle.frame("close")
        with pytest.raises(ValueError, match="read-only"):
            close.iat[0, 0] = 999.0
        assert bundle.frame("close").iat[0, 0] == pytest.approx(10.0)

        detached_manifest = bundle.manifest
        assert detached_manifest["format_version"] == 2
        assert set(detached_manifest["frames"][0]) >= {
            "source_identity",
            "semantics",
        }
        assert "identity" not in detached_manifest["frames"][0]
        detached_manifest["identity"]["snapshot"] = "mutated"
        assert bundle.manifest["identity"]["snapshot"] == _identity()["snapshot"]
    finally:
        bundle.close()

    validate_matrix_preload_bundle(
        root,
        expected_identity=_identity(),
        expected_frame_source_identities=_frame_source_identities(),
        expected_frame_semantics=_frame_semantics(),
        verify_hashes=True,
    )


def test_spawn_workers_attach_same_bundle_without_pickling_parent_handle(tmp_path: Path) -> None:
    root = tmp_path / "preload"
    bundle = MatrixPreloadBundle.build(
        root,
        {"close": _frames()["close"]},
        identity=_identity(),
        frame_source_identities={"close": _frame_source_identities()["close"]},
        frame_semantics={"close": _frame_semantics()["close"]},
    )
    with pytest.raises(TypeError, match="cannot be pickled"):
        bundle.__getstate__()
    bundle.close()

    args = (
        str(root),
        _identity(),
        {"close": _frame_source_identities()["close"]},
        {"close": _frame_semantics()["close"]},
    )
    context = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=2, mp_context=context) as executor:
        results = list(executor.map(_spawn_attach_and_read, [args, args]))

    assert [result[1] for result in results] == pytest.approx([31.5, 31.5])
    assert all(not result[2] for result in results)
    assert all(result[3] == "ValueError" for result in results)


def test_wide_homogeneous_attach_validates_one_mmap_block_not_each_column(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "wide-preload"
    columns = pd.Index([f"stock-{position:04d}" for position in range(5_000)], name="order_book_id")
    frame = pd.DataFrame(
        np.arange(10_000, dtype=np.float32).reshape(2, 5_000),
        index=pd.date_range("2024-01-02", periods=2, name="biz_date"),
        columns=columns,
    )
    identity = {"snapshot": "wide-fixture"}
    frame_source_identities = {"wide": {"generation": "g-wide"}}
    frame_semantics = {
        "wide": {
            "index_nlevels": 1,
            "watermark": "2024-01-03",
            "event_state_snapshot": False,
            "non_pit": False,
            "non_pit_warning": None,
        }
    }
    built = MatrixPreloadBundle.build(
        root,
        {"wide": frame},
        identity=identity,
        frame_source_identities=frame_source_identities,
        frame_semantics=frame_semantics,
    )
    built.close()

    series_init_calls = 0
    original_series_init = pd.Series.__init__

    def counted_series_init(self: pd.Series, *args: Any, **kwargs: Any) -> None:
        nonlocal series_init_calls
        series_init_calls += 1
        original_series_init(self, *args, **kwargs)

    monkeypatch.setattr(pd.Series, "__init__", counted_series_init)
    attached = MatrixPreloadBundle.attach(
        root,
        expected_identity=identity,
        expected_frame_source_identities=frame_source_identities,
        expected_frame_semantics=frame_semantics,
    )
    try:
        wide = attached.frame("wide")
        assert wide.shape == (2, 5_000)
        assert not wide.to_numpy(copy=False).flags.writeable
        # The homogeneous path validates the one pandas/mmap block.  It must
        # not reconstruct or inspect all 5000 columns as individual Series.
        assert series_init_calls == 0
    finally:
        attached.close()


def test_build_never_publishes_partial_manifest_or_staging_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "preload"

    def fail_manifest(*_: object, **__: object) -> None:
        raise OSError("simulated manifest fsync failure")

    monkeypatch.setattr(preload, "_write_manifest_atomic", fail_manifest)
    with pytest.raises(MatrixPreloadBuildError, match="failed to build"):
        MatrixPreloadBundle.build(
            root,
            {"close": _frames()["close"]},
            identity=_identity(),
            frame_source_identities={"close": _frame_source_identities()["close"]},
            frame_semantics={"close": _frame_semantics()["close"]},
        )

    assert not root.exists()
    assert not list(tmp_path.glob(".preload.building-*"))


def test_attach_and_cleanup_require_exact_source_identities_and_semantics(
    tmp_path: Path,
) -> None:
    root = tmp_path / "preload"
    bundle = MatrixPreloadBundle.build(
        root,
        {"close": _frames()["close"]},
        identity=_identity(),
        frame_source_identities={"close": _frame_source_identities()["close"]},
        frame_semantics={"close": _frame_semantics()["close"]},
    )
    bundle.close()

    wrong_bundle = {**_identity(), "snapshot": "stale"}
    with pytest.raises(MatrixPreloadIdentityError, match="bundle identity mismatch"):
        MatrixPreloadBundle.attach(
            root,
            expected_identity=wrong_bundle,
            expected_frame_source_identities={
                "close": _frame_source_identities()["close"]
            },
            expected_frame_semantics={"close": _frame_semantics()["close"]},
        )

    wrong_frame = {
        "close": {
            **_frame_source_identities()["close"],
            "generation": "stale",
        }
    }
    with pytest.raises(MatrixPreloadIdentityError, match="source identity mismatch"):
        MatrixPreloadBundle.attach(
            root,
            expected_identity=_identity(),
            expected_frame_source_identities=wrong_frame,
            expected_frame_semantics={"close": _frame_semantics()["close"]},
        )

    with pytest.raises(MatrixPreloadIdentityError, match="source identity names mismatch"):
        MatrixPreloadBundle.attach(
            root,
            expected_identity=_identity(),
            expected_frame_source_identities={},
            expected_frame_semantics={},
        )

    wrong_semantics = {
        "close": {**_frame_semantics()["close"], "event_state_snapshot": True}
    }
    with pytest.raises(MatrixPreloadIntegrityError, match="semantics mismatch"):
        MatrixPreloadBundle.attach(
            root,
            expected_identity=_identity(),
            expected_frame_source_identities={
                "close": _frame_source_identities()["close"]
            },
            expected_frame_semantics=wrong_semantics,
        )

    with pytest.raises(MatrixPreloadIdentityError):
        cleanup_matrix_preload_bundle(
            root,
            expected_identity=wrong_bundle,
            expected_frame_source_identities={
                "close": _frame_source_identities()["close"]
            },
            expected_frame_semantics={"close": _frame_semantics()["close"]},
        )
    assert root.is_dir()

    cleanup_matrix_preload_bundle(
        root,
        expected_identity=_identity(),
        expected_frame_source_identities={
            "close": _frame_source_identities()["close"]
        },
        expected_frame_semantics={"close": _frame_semantics()["close"]},
    )
    assert not root.exists()


def test_validation_detects_same_size_payload_tampering(tmp_path: Path) -> None:
    root = tmp_path / "preload"
    bundle = MatrixPreloadBundle.build(
        root,
        {"close": _frames()["close"]},
        identity=_identity(),
        frame_source_identities={"close": _frame_source_identities()["close"]},
        frame_semantics={"close": _frame_semantics()["close"]},
    )
    manifest = bundle.manifest
    bundle.close()

    entry = manifest["frames"][0]
    payload = root / entry["directory"] / entry["blocks"][0]["path"]
    with payload.open("r+b") as stream:
        stream.seek(-1, os.SEEK_END)
        last = stream.read(1)
        stream.seek(-1, os.SEEK_END)
        stream.write(bytes([last[0] ^ 0x01]))
        stream.flush()

    # Header/shape/size checks are intentionally cheap for routine attachment;
    # full hash validation is the explicit audit path.
    cheap = MatrixPreloadBundle.attach(
        root,
        expected_identity=_identity(),
        expected_frame_source_identities={
            "close": _frame_source_identities()["close"]
        },
        expected_frame_semantics={"close": _frame_semantics()["close"]},
    )
    cheap.close()
    with pytest.raises(MatrixPreloadIntegrityError, match="sha256 mismatch"):
        validate_matrix_preload_bundle(
            root,
            expected_identity=_identity(),
            expected_frame_source_identities={
                "close": _frame_source_identities()["close"]
            },
            expected_frame_semantics={"close": _frame_semantics()["close"]},
            verify_hashes=True,
        )


def test_semantic_contract_is_required_and_matches_physical_index(tmp_path: Path) -> None:
    frame = _frames()["close"]
    source_identity = {"close": _frame_source_identities()["close"]}

    with pytest.raises(MatrixPreloadBuildError, match="frame_semantics is required"):
        MatrixPreloadBundle.build(
            tmp_path / "missing-semantics",
            {"close": frame},
            identity=_identity(),
            frame_source_identities=source_identity,
        )

    missing_non_pit = {
        "close": {
            key: value
            for key, value in _frame_semantics()["close"].items()
            if key != "non_pit"
        }
    }
    with pytest.raises(MatrixPreloadBuildError, match=r"missing=\['non_pit'\]"):
        MatrixPreloadBundle.build(
            tmp_path / "missing-non-pit",
            {"close": frame},
            identity=_identity(),
            frame_source_identities=source_identity,
            frame_semantics=missing_non_pit,
        )

    wrong_levels = {
        "close": {**_frame_semantics()["close"], "index_nlevels": 1}
    }
    with pytest.raises(MatrixPreloadBuildError, match="physical frame index_nlevels=2"):
        MatrixPreloadBundle.build(
            tmp_path / "wrong-index-levels",
            {"close": frame},
            identity=_identity(),
            frame_source_identities=source_identity,
            frame_semantics=wrong_levels,
        )

    valid_root = tmp_path / "manifest-semantic-tamper"
    valid = MatrixPreloadBundle.build(
        valid_root,
        {"close": frame},
        identity=_identity(),
        frame_source_identities=source_identity,
        frame_semantics={"close": _frame_semantics()["close"]},
    )
    valid.close()
    manifest_path = valid_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["frames"][0]["semantics"].pop("non_pit_warning")
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False),
        encoding="utf-8",
    )
    with pytest.raises(MatrixPreloadIntegrityError, match="non_pit_warning"):
        MatrixPreloadBundle.attach(
            valid_root,
            expected_identity=_identity(),
            expected_frame_source_identities=source_identity,
            expected_frame_semantics={"close": _frame_semantics()["close"]},
        )


def test_attach_rejects_runtime_mismatch(tmp_path: Path) -> None:
    root = tmp_path / "runtime-mismatch"
    source_identity = {"close": _frame_source_identities()["close"]}
    frame_semantics = {"close": _frame_semantics()["close"]}
    bundle = MatrixPreloadBundle.build(
        root,
        {"close": _frames()["close"]},
        identity=_identity(),
        frame_source_identities=source_identity,
        frame_semantics=frame_semantics,
    )
    bundle.close()

    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["runtime"]["numpy"] = "incompatible-runtime"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False),
        encoding="utf-8",
    )

    with pytest.raises(MatrixPreloadIntegrityError, match="runtime mismatch"):
        MatrixPreloadBundle.attach(
            root,
            expected_identity=_identity(),
            expected_frame_source_identities=source_identity,
            expected_frame_semantics=frame_semantics,
        )


def test_v1_bundle_is_rejected_and_legacy_identity_keyword_only_aliases_v2(
    tmp_path: Path,
) -> None:
    frame = _frames()["close"]
    source_identity = {"close": _frame_source_identities()["close"]}
    frame_semantics = {"close": _frame_semantics()["close"]}

    with pytest.warns(DeprecationWarning, match="frame_identities is deprecated"):
        legacy_keyword_bundle = MatrixPreloadBundle.build(
            tmp_path / "legacy-keyword",
            {"close": frame},
            identity=_identity(),
            frame_identities=source_identity,
            frame_semantics=frame_semantics,
        )
    legacy_keyword_bundle.cleanup()

    root = tmp_path / "v1-rejected"
    current = MatrixPreloadBundle.build(
        root,
        {"close": frame},
        identity=_identity(),
        frame_source_identities=source_identity,
        frame_semantics=frame_semantics,
    )
    current.close()
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["format_version"] = 1
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False),
        encoding="utf-8",
    )

    with pytest.raises(MatrixPreloadIntegrityError, match="format v1 lacks explicit"):
        MatrixPreloadBundle.attach(
            root,
            expected_identity=_identity(),
            expected_frame_source_identities=source_identity,
            expected_frame_semantics=frame_semantics,
        )


def test_object_dtype_is_rejected_without_publishing_bundle(tmp_path: Path) -> None:
    root = tmp_path / "preload"
    frame = pd.DataFrame({"listed_date": ["2020-01-01", None]})
    with pytest.raises(MatrixPreloadUnsupportedDtypeError, match="zero-copy read-only mmap"):
        MatrixPreloadBundle.build(
            root,
            {"listed": frame},
            identity=_identity(),
            frame_source_identities={"listed": {"generation": "g-listed"}},
            frame_semantics={
                "listed": {
                    "index_nlevels": 1,
                    "watermark": None,
                    "event_state_snapshot": False,
                    "non_pit": False,
                    "non_pit_warning": None,
                }
            },
        )
    assert not root.exists()


def test_cleanup_refuses_symlink_even_when_target_is_valid_bundle(tmp_path: Path) -> None:
    target = tmp_path / "preload"
    bundle = MatrixPreloadBundle.build(
        target,
        {"close": _frames()["close"]},
        identity=_identity(),
        frame_source_identities={"close": _frame_source_identities()["close"]},
        frame_semantics={"close": _frame_semantics()["close"]},
    )
    bundle.close()
    link = tmp_path / "preload-link"
    link.symlink_to(target, target_is_directory=True)

    with pytest.raises(MatrixPreloadIntegrityError, match="must not be a symlink"):
        cleanup_matrix_preload_bundle(
            link,
            expected_identity=_identity(),
            expected_frame_source_identities={
                "close": _frame_source_identities()["close"]
            },
            expected_frame_semantics={"close": _frame_semantics()["close"]},
        )
    assert target.is_dir()

    cleanup_matrix_preload_bundle(
        target,
        expected_identity=_identity(),
        expected_frame_source_identities={
            "close": _frame_source_identities()["close"]
        },
        expected_frame_semantics={"close": _frame_semantics()["close"]},
    )
    assert not target.exists()

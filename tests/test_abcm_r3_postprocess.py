"""ABCM r3 独立 postprocess 的算法语义与原子产物回归。"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
EXPLORATION = ROOT / "factor" / "panyue" / "abcm_research" / "exploration"
if str(EXPLORATION) not in sys.path:
    sys.path.insert(0, str(EXPLORATION))

import factor_r2 as fm  # noqa: E402
import postprocess_r3 as post  # noqa: E402
import train_r2 as trainer  # noqa: E402


def _fixture_pack_snapshot(
    *,
    path: str,
    round_name: str,
    dates: np.ndarray,
    symbols: np.ndarray,
    close: np.ndarray,
    feature: np.ndarray,
    day_feature: np.ndarray,
    base: np.ndarray,
    array_overrides: dict[str, np.ndarray] | None = None,
) -> post.PackSnapshot:
    shape = close.shape
    arrays: dict[str, np.ndarray] = {
        "dates": np.asarray(dates),
        "symbols": np.asarray(symbols).astype(str),
        "close_adj": np.asarray(close, dtype=np.float32),
        "y_mse": np.zeros(shape, dtype=np.float32),
        "y_rsq": np.ones(shape, dtype=np.float32),
        "y_eval": np.full(shape, 2.0, dtype=np.float32),
        "base_train_mask": np.asarray(base, dtype=bool),
        "feat_day_available": np.asarray(day_feature, dtype=bool),
        "feature_eligibility": np.asarray(feature, dtype=bool),
        "scaler": np.arange(6, dtype=np.float32),
    }
    if path == "intraday":
        arrays["bars_rel"] = np.zeros(shape + (6, 8), dtype=np.float32)
        arrays["minute_available"] = np.asarray(feature, dtype=bool)
    else:
        arrays["fields"] = np.zeros(shape + (6,), dtype=np.float32)
    arrays.update(array_overrides or {})
    array_identity = {key: post._array_identity(value, key=key) for key, value in arrays.items()}
    provenance: dict[str, Any] = {
        "built_at": "2026-07-20 00:00:00",
        "code_sha256": {"train_r2.py": "same", "factor_r2.py": "same"},
        "recipe": f"fixture-{path}",
        "matrices": [f"fixture_{path}"],
        "mask_recipe": "fixture-mask",
    }
    file_sha = post._json_sha256(
        {
            "path": path,
            "arrays": array_identity,
            "provenance": provenance,
        }
    )
    return post.PackSnapshot(
        path=path,
        variant=f"{path}_{round_name}",
        pack_variant=f"{path}_r3_pack",
        pack_path=f"/fixture/{path}.pt",
        pack_file_sha256=file_sha,
        pack_file_size=123,
        dates=np.asarray(dates),
        symbols=np.asarray(symbols).astype(str),
        close_adj=np.asarray(close, dtype=np.float32),
        feature_eligibility=np.asarray(feature, dtype=bool),
        feat_day_available=np.asarray(day_feature, dtype=bool),
        base_train_mask=np.asarray(base, dtype=bool),
        array_identity=array_identity,
        provenance=provenance,
    )


def test_close_return_recipes_and_knn_numpy_torch_cpu_match():
    close = np.array(
        [
            [10.0, 20.0],
            [11.0, np.nan],
            [np.nan, 22.0],
            [12.0, 24.0],
        ]
    )
    expected_daily = pd.DataFrame(close).ffill().pct_change(fill_method=None).to_numpy(dtype=np.float64)
    np.testing.assert_allclose(post.daily_returns_ffill(close), expected_daily, equal_nan=True)

    expected_forward = np.full_like(close, np.nan, dtype=np.float64)
    expected_forward[0] = close[3] / close[1] - 1.0
    np.testing.assert_allclose(post.forward_returns(close, horizon=2), expected_forward, equal_nan=True)

    rng = np.random.default_rng(20260713)
    daily = rng.normal(size=(14, 7)).astype(np.float64)
    fwd = rng.normal(size=(14, 7)).astype(np.float64)
    numpy_label = post.knn240_labels_numpy(daily, fwd, corr_window=5, top_k=3)
    torch_label = post.knn240_labels_torch(daily, fwd, device="cpu", corr_window=5, top_k=3, log_every=0)
    assert np.array_equal(np.isfinite(numpy_label), np.isfinite(torch_label))
    np.testing.assert_allclose(numpy_label, torch_label, rtol=2e-5, atol=2e-6, equal_nan=True)


def test_huayuan_label_is_daily_ddof1_zscore_on_feature_rows():
    raw = np.array(
        [
            [1.0, 2.0, 3.0, 100.0],
            [7.0, 7.0, 7.0, np.nan],
        ],
        dtype=np.float32,
    )
    eligibility = np.array(
        [
            [True, True, True, False],
            [True, True, True, False],
        ]
    )
    actual = post.cross_section_zscore_ddof1(raw, eligibility)
    np.testing.assert_allclose(actual[0, :3], np.array([-1.0, 0.0, 1.0], dtype=np.float32))
    assert np.isnan(actual[0, 3])
    assert np.isnan(actual[1]).all()  # 截面 std=0 与 pandas transform 一致为 NaN


def test_path_column_orders_and_huayuan_outer_fill_zero_are_explicit():
    shape = (2, 3, fm.N_ALPHA + fm.N_RISK)
    blocks = {
        "daily": np.full(shape, 1.0, dtype=np.float32),
        "weekly": np.full(shape, 2.0, dtype=np.float32),
        "intraday": np.full(shape, 3.0, dtype=np.float32),
    }
    eligible = {path: np.ones(shape[:2], dtype=bool) for path in blocks}
    eligible["weekly"][0, 1] = False

    server = post.combine_path_blocks(blocks, order=post.SERVER_PATH_ORDER, fill_ineligible=False)
    assert np.all(server[..., :32] == 1.0)
    assert np.all(server[..., 32:64] == 3.0)
    assert np.all(server[..., 64:] == 2.0)

    huayuan = post.combine_path_blocks(
        blocks, order=post.HUAYUAN_PATH_ORDER, eligibilities=eligible, fill_ineligible=True
    )
    assert np.all(huayuan[..., :32] == 1.0)
    assert np.all(huayuan[..., 64:] == 3.0)
    assert np.all(huayuan[0, 1, 32:64] == 0.0)
    assert np.all(huayuan[1, 1, 32:64] == 2.0)


def test_r4_head_contract_uses_16_per_path_and_48_combined():
    path_dims = {path: 16 for path in post.PATHS}
    shape = (2, 3, 16)
    blocks = {path: np.full(shape, index + 1, dtype=np.float32) for index, path in enumerate(post.HUAYUAN_PATH_ORDER)}
    eligibility = {path: np.ones(shape[:2], dtype=bool) for path in blocks}
    combined = post.combine_path_blocks(
        blocks, order=post.HUAYUAN_PATH_ORDER, eligibilities=eligibility, fill_ineligible=True, path_dims=path_dims
    )
    assert combined.shape == (2, 3, 48)
    contract = post._round_head_contract("r4")
    assert {path: (dims.alpha, dims.risk, dims.weak) for path, dims in contract.items()} == {
        path: (8, 8, 16) for path in post.PATHS
    }


def test_label_snapshot_alignment_rejects_cross_path_axis_drift():
    dates = pd.bdate_range("2020-01-01", periods=3).to_numpy()
    symbols = np.array(["A", "B"])
    close = np.arange(6, dtype=np.float32).reshape(3, 2) + 10
    mask = np.ones(close.shape, dtype=bool)
    snapshots = {
        path: _fixture_pack_snapshot(
            path=path,
            round_name="r3",
            dates=dates,
            symbols=symbols,
            close=close,
            feature=mask,
            day_feature=mask,
            base=mask,
        )
        for path in post.PATHS
    }
    post._validate_label_pack_snapshots(snapshots)
    snapshots["weekly"] = _fixture_pack_snapshot(
        path="weekly",
        round_name="r3",
        dates=dates[::-1],
        symbols=symbols,
        close=close[::-1],
        feature=mask[::-1],
        day_feature=mask[::-1],
        base=mask[::-1],
    )
    with pytest.raises(RuntimeError, match="日期轴"):
        post._validate_label_pack_snapshots(snapshots)


def test_existing_r3_pack_identity_sidecar_is_strictly_read_only(tmp_path):
    root = tmp_path / "r3-labels"
    manifest = {
        "round": "r3",
        "backend": "numpy",
        "arrays": {"fixture": 1},
    }
    post._atomic_json(root / "manifest.json", manifest)
    identity = {"daily": {"identity_sha256": "a" * 64}}
    post._atomic_json(
        root / post._LABEL_PACK_IDENTITY_SIDECAR,
        {
            "schema_version": post.SCHEMA_VERSION,
            "kind": "knn240_label_pack_identity_upgrade",
            "round": "r3",
            "source_manifest_sha256": post._sha256_file(root / "manifest.json"),
            "source_arrays": manifest["arrays"],
            "pack_identity": identity,
            "verification": ("deterministic recompute; exact equality for all five arrays"),
            "verification_backend": "numpy",
            "verification_device": "cpu",
            "created_by_postprocess_code_sha256": "b" * 64,
        },
    )
    before = {
        path.relative_to(root): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file()
    }
    assert post._resolve_label_pack_identity(root, manifest) == identity
    after = {
        path.relative_to(root): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file()
    }
    assert after == before


def test_label_reference_round_override_must_not_alias_source_and_target(tmp_path, monkeypatch):
    monkeypatch.setenv("AQH_FACTOR_ROUND_DIR", str(tmp_path / "ambiguous"))
    with pytest.raises(RuntimeError, match="alias"):
        post._label_reference_roots(round_name="r4", source_round="r3")

    monkeypatch.setenv("AQH_FACTOR_ROUND_DIR", str(tmp_path / "rounds" / "r4"))
    target, source = post._label_reference_roots(round_name="r4", source_round="r3")
    assert target != source
    assert target.parts[-5:-3] == ("r4", "cache")
    assert source.parts[-5:-3] == ("r3", "cache")


def test_r4_stage2_parent_attestation_avoids_worker_pack_load_and_large_rehash(tmp_path, monkeypatch):
    roots = {round_name: tmp_path / round_name / "labels" for round_name in ("r3", "r4")}
    monkeypatch.setattr(post, "_label_root", lambda round_name: roots[round_name])
    source_root = roots["r3"]
    source_root.mkdir(parents=True)
    dates = pd.bdate_range("2017-01-02", "2017-12-29").to_numpy()
    symbols = np.array(["A", "B"])
    shape = (len(dates), len(symbols))
    arrays = {
        "dates": dates,
        "symbols": symbols,
        "server_y_neu": np.ones(shape, dtype=np.float32),
        "huayuan_y_neu": np.ones(shape, dtype=np.float32),
        "feature_union": np.ones(shape, dtype=bool),
    }
    for key, value in arrays.items():
        post._atomic_npy(source_root / f"{key}.npy", value)
    source_manifest = {
        "schema_version": post.SCHEMA_VERSION,
        "kind": "knn240_fwd10_numeric_labels",
        "round": "r3",
        "backend": "numpy",
        "close_source": "pack",
        "corr_window": 240,
        "top_k": 30,
        "axes": {
            "shape": list(shape),
            "dates_sha256": post._sha256_array(dates),
            "symbols_sha256": post._sha256_array(symbols),
        },
        "arrays": {key: {"sha256": post._sha256_file(source_root / f"{key}.npy")} for key in arrays},
    }
    post._atomic_json(source_root / "manifest.json", source_manifest)

    pack_identity: dict[str, dict[str, dict[str, object]]] = {"target": {}, "source": {}}
    for scope in pack_identity:
        for path_name in post.PATHS:
            pack_path = tmp_path / f"{scope}-{path_name}.pt"
            pack_path.write_bytes((f"{scope}-{path_name}-pack" * 3).encode())
            pack_identity[scope][path_name] = {
                "pack_path": str(pack_path.resolve()),
                "payload_identity": {
                    "pack_file_sha256": post._sha256_file(pack_path),
                    "pack_file_size": pack_path.stat().st_size,
                },
            }
    reference_root = roots["r4"]
    reference_root.mkdir(parents=True)
    reference_manifest = {
        "schema_version": post.SCHEMA_VERSION,
        "kind": "knn240_fwd10_numeric_labels_reference",
        "round": "r4",
        "source_round": "r3",
        "source_manifest_path": str((source_root / "manifest.json").resolve()),
        "source_manifest_sha256": post._sha256_file(source_root / "manifest.json"),
        "source_arrays": source_manifest["arrays"],
        "pack_identity": pack_identity,
        "head_dims": {path_name: {"alpha_dim": 8, "risk_dim": 8, "weak_dim": 16} for path_name in post.PATHS},
    }
    post._atomic_json(reference_root / "manifest.json", reference_manifest)
    labels = post.LabelCache(
        dates=arrays["dates"],
        symbols=arrays["symbols"],
        server_y_neu=arrays["server_y_neu"],
        huayuan_y_neu=arrays["huayuan_y_neu"],
        feature_union=arrays["feature_union"],
        manifest=reference_manifest,
    )

    def full_parent_validation(round_name, *, use_stage2_attestation=True):
        assert round_name == "r4"
        assert use_stage2_attestation is False
        return labels

    monkeypatch.setattr(post, "load_label_cache", full_parent_validation)
    work_root = tmp_path / "node-local"
    work_root.mkdir()
    attestation_path = work_root / "input_attestation.json"
    key = "a" * 64
    post.prepare_stage2_input_attestation(
        round_name="r4",
        launch_id="r4-fixture-launch",
        master_pid=os.getpid(),
        work_root=work_root,
        output=attestation_path,
        key=key,
        target_years=[2018],
        year_workers=1,
    )
    assert oct(attestation_path.stat().st_mode & 0o777) == "0o400"

    def no_pack_snapshot(*_args, **_kwargs):
        raise AssertionError("worker 不得重新 torch.load pack")

    monkeypatch.setattr(post, "_pack_snapshot", no_pack_snapshot)
    real_sha256_file = post._sha256_file

    def no_large_rehash(path, *args, **kwargs):
        candidate = Path(path)
        if candidate.suffix in {".pt", ".npy"}:
            raise AssertionError("worker 不得重新全量哈希 pack/label array")
        return real_sha256_file(candidate, *args, **kwargs)

    monkeypatch.setattr(post, "_sha256_file", no_large_rehash)
    fast = post._load_stage2_attested_label_cache(
        attestation_path=attestation_path,
        key=key,
        launch_id="r4-fixture-launch",
        master_pid=os.getpid(),
        work_root=work_root,
        require_node_local=False,
    )
    np.testing.assert_array_equal(fast.server_y_neu, arrays["server_y_neu"])

    tampered_pack = Path(pack_identity["target"]["daily"]["pack_path"])
    tampered_pack.chmod(0o600)
    tampered_pack.write_bytes(tampered_pack.read_bytes() + b"tamper")
    with pytest.raises(RuntimeError, match="stat token 过期"):
        post._load_stage2_attested_label_cache(
            attestation_path=attestation_path,
            key=key,
            launch_id="r4-fixture-launch",
            master_pid=os.getpid(),
            work_root=work_root,
            require_node_local=False,
        )


def test_r4_tree_work_root_never_falls_back_to_round_cache(tmp_path, monkeypatch):
    monkeypatch.delenv(post._STAGE2_WORK_ROOT_ENV, raising=False)
    with pytest.raises(RuntimeError, match="禁止.*回退"):
        post._tree_work_root("r4", "huayuan")

    node_local = tmp_path / "node-local"
    node_local.mkdir()
    monkeypatch.setenv(post._STAGE2_WORK_ROOT_ENV, str(node_local))
    actual = post._tree_work_root("r4", "huayuan", "Y=2018")
    assert actual == node_local.resolve() / f"worker-{os.getpid()}" / "tree_work" / "huayuan" / "Y=2018"
    assert "postprocess_r4" not in str(actual)


class _SquarePredictor:
    def predict(self, values):
        array = np.asarray(values)
        return array[:, 0] ** 2

    def __repr__(self):
        return "_SquarePredictor()"


def _square_factory(_features, _labels, _params):
    return _SquarePredictor()


def test_seed_mean_before_tree_and_tree_mean_after_prediction_do_not_commute():
    train = [np.full((3, 1), value, dtype=np.float32) for value in (1, 2, 3, 4, 5)]
    test = [np.full((2, 1), value, dtype=np.float32) for value in (1, 2, 3, 4, 5)]
    labels = np.arange(3, dtype=np.float32)

    server = post.server_seed_first_predict(train, test, labels, _square_factory)
    huayuan = post.huayuan_tree_first_predict(train, test, labels, _square_factory)
    np.testing.assert_allclose(server, np.full(2, 9.0))
    np.testing.assert_allclose(huayuan, np.full(2, 11.0))
    assert not np.array_equal(server, huayuan)


def test_server_embargo_preserves_literal_12_semantics():
    assert post.server_embargo_mask(20, boundary_year=False).sum() == 20
    server = post.server_embargo_mask(20, boundary_year=True)
    assert server.sum() == 8
    assert server[:8].all() and not server[8:].any()


@pytest.mark.parametrize("valid_count", [0, 1, 11])
def test_huayuan_long_embargo_rejects_fewer_than_12_valid_dates(valid_count):
    dates = pd.bdate_range("2025-01-01", periods=20).to_numpy()
    row_has = np.zeros(len(dates), dtype=bool)
    row_has[:valid_count] = True
    with pytest.raises(RuntimeError, match="有效截面不足12.*valid_dates\\[-12\\]"):
        post.huayuan_embargo_mask(dates, row_has)


@pytest.mark.parametrize(
    ("valid_count", "expected_cutoff_position", "expected_kept"),
    [(12, 0, 1), (20, 8, 9)],
)
def test_huayuan_long_embargo_preserves_literal_minus12_boundary(
    valid_count,
    expected_cutoff_position,
    expected_kept,
):
    dates = pd.bdate_range("2025-01-01", periods=20).to_numpy()
    row_has = np.zeros(len(dates), dtype=bool)
    row_has[:valid_count] = True
    keep, cutoff = post.huayuan_embargo_mask(dates, row_has)
    assert cutoff == pd.Timestamp(dates[expected_cutoff_position])
    assert keep.sum() == expected_kept
    assert keep[:expected_kept].all() and not keep[expected_kept:].any()


def test_checkpoint_identity_is_target_year_and_code_sha_specific():
    code = {"train_r2.py": "a", "factor_r2.py": "b"}
    payload = {
        "state_dict": {"weight": object()},
        "manifest": {
            "path": "daily",
            "variant": "daily_r3_faithful",
            "model_year": 2022,
            "seed": 42,
            "code_sha256": code,
        },
    }
    manifest = post.validate_checkpoint_identity(
        payload, path="daily", variant="daily_r3_faithful", model_year=2022, seed=42, expected_code_sha256=code
    )
    assert manifest["model_year"] == 2022

    with pytest.raises(ValueError, match="身份不匹配"):
        post.validate_checkpoint_identity(
            payload, path="daily", variant="daily_r3_faithful", model_year=2021, seed=42, expected_code_sha256=code
        )
    with pytest.raises(ValueError, match="code SHA"):
        post.validate_checkpoint_identity(
            payload,
            path="daily",
            variant="daily_r3_faithful",
            model_year=2022,
            seed=42,
            expected_code_sha256={**code, "train_r2.py": "changed"},
        )


def test_legacy_r4_weekly_sha_is_scoped_and_daily_rejects_it():
    legacy = dict(trainer.LEGACY_R4_WEEKLY_CODE_SHA256)
    with post._trainer_runtime("weekly", "r4"):
        payload = {
            "state_dict": {"weight": object()},
            "manifest": {
                "path": "weekly",
                "variant": trainer.VARIANT,
                "model_year": 2022,
                "seed": 42,
                "alpha_count": 8,
                "risk_count": 8,
                "code_sha256": legacy,
            },
        }
        post.validate_checkpoint_identity(
            payload,
            path="weekly",
            variant=trainer.VARIANT,
            model_year=2022,
            seed=42,
            expected_code_sha256=trainer._code_sha256(),
            expected_head_dims=post.HeadDims(8, 8),
        )

    with post._trainer_runtime("daily", "r4"):
        payload["manifest"].update(
            {
                "path": "daily",
                "variant": trainer.VARIANT,
            }
        )
        with pytest.raises(ValueError, match="code SHA"):
            post.validate_checkpoint_identity(
                payload,
                path="daily",
                variant=trainer.VARIANT,
                model_year=2022,
                seed=42,
                expected_code_sha256=trainer._code_sha256(),
                expected_head_dims=post.HeadDims(8, 8),
            )

    with post._trainer_runtime("weekly", "r4"):
        payload["manifest"].update(
            {
                "path": "daily",
                "variant": trainer.R4_VARIANTS["daily"],
            }
        )
        with pytest.raises(ValueError, match="code SHA"):
            post.validate_checkpoint_identity(
                payload,
                path="daily",
                variant=trainer.R4_VARIANTS["daily"],
                model_year=2022,
                seed=42,
                expected_code_sha256=trainer._code_sha256(),
                expected_head_dims=post.HeadDims(8, 8),
            )


def test_r3_legacy_checkpoint_without_head_dims_remains_compatible_only_in_r3():
    with post._trainer_runtime("daily", "r3"):
        payload = {
            "state_dict": {"weight": object()},
            "manifest": {
                "path": "daily",
                "variant": trainer.VARIANT,
                "model_year": 2022,
                "seed": 42,
                "code_sha256": dict(trainer.LEGACY_R3_CODE_SHA256),
            },
        }
        post.validate_checkpoint_identity(
            payload,
            path="daily",
            variant=trainer.VARIANT,
            model_year=2022,
            seed=42,
            expected_code_sha256=trainer._code_sha256(),
            expected_head_dims=post.HeadDims(fm.N_ALPHA, fm.N_RISK),
        )

    with post._trainer_runtime("daily", "r4"):
        payload["manifest"].update(
            {
                "path": "daily",
                "variant": trainer.VARIANT,
                "code_sha256": trainer._code_sha256(),
            }
        )
        with pytest.raises(ValueError, match="head dims"):
            post.validate_checkpoint_identity(
                payload,
                path="daily",
                variant=trainer.VARIANT,
                model_year=2022,
                seed=42,
                expected_code_sha256=trainer._code_sha256(),
                expected_head_dims=post.HeadDims(8, 8),
            )


def test_prediction_mask_is_label_independent_and_returns_a_copy():
    feature = np.array([[True, False], [False, True]])
    label_a = np.array([[np.nan, 1.0], [2.0, np.nan]])
    label_b = np.array([[1.0, np.nan], [np.nan, 2.0]])
    mask_a = post.prediction_mask(feature, label_a)
    mask_b = post.prediction_mask(feature, label_b)
    assert np.array_equal(mask_a, feature)
    assert np.array_equal(mask_b, feature)
    mask_a[0, 0] = False
    assert feature[0, 0]  # 不得把调用方 pack mask 原地改写


def _chunk_fixture(tmp_path: Path):
    dates = pd.bdate_range("2020-01-01", periods=2).to_numpy()
    symbols = np.array(["000001.XSHE", "000002.XSHE"])
    path_mask = np.array([[True, False], [True, True]])
    day_mask = np.ones((2, 2), dtype=bool)
    weak = np.arange(2 * 2 * 32, dtype=np.float32).reshape(2, 2, 32)
    identity = {
        "schema_version": post.SCHEMA_VERSION,
        "kind": "test-long",
        "round": "r3",
        "path": "daily",
        "variant": "daily_r3_faithful",
        "model_year": 2020,
        "seed": 42,
        "calendar_year": 2020,
        "raw_unmasked": True,
        "shape": [2, 2, 32],
        "dates_sha256": post._sha256_array(dates),
        "symbols_sha256": post._sha256_array(symbols),
        "path_eligibility_sha256": post._sha256_array(path_mask),
        "day_base_eligibility_sha256": post._sha256_array(day_mask),
    }
    return tmp_path / "calendar_year=2020", identity, weak, dates, symbols, path_mask, day_mask


def test_long_chunk_write_is_atomic_idempotent_and_rejects_content_drift(tmp_path):
    directory, identity, weak, dates, symbols, path_mask, day_mask = _chunk_fixture(tmp_path)
    first = post.write_long_chunk(
        directory,
        identity=identity,
        weak=weak,
        dates=dates,
        symbols=symbols,
        path_eligibility=path_mask,
        day_base_eligibility=day_mask,
    )
    second = post.write_long_chunk(
        directory,
        identity=identity,
        weak=weak.copy(),
        dates=dates,
        symbols=symbols,
        path_eligibility=path_mask,
        day_base_eligibility=day_mask,
    )
    assert first == second
    assert not list(tmp_path.glob("*.tmp.*"))
    assert np.isfinite(np.load(directory / "weak.npy")).all()

    changed = weak.copy()
    changed[0, 0, 0] += 1
    with pytest.raises(RuntimeError, match="请求内容漂移"):
        post.write_long_chunk(
            directory,
            identity=identity,
            weak=changed,
            dates=dates,
            symbols=symbols,
            path_eligibility=path_mask,
            day_base_eligibility=day_mask,
        )


def test_long_chunk_manifest_rejects_checkpoint_specific_identity_drift(tmp_path):
    directory, identity, weak, dates, symbols, path_mask, day_mask = _chunk_fixture(tmp_path)
    post.write_long_chunk(
        directory,
        identity=identity,
        weak=weak,
        dates=dates,
        symbols=symbols,
        path_eligibility=path_mask,
        day_base_eligibility=day_mask,
    )
    with pytest.raises(ValueError, match="model_year"):
        post._validate_chunk_manifest(directory, {**identity, "model_year": 2021}, verify_files=False)


def test_r4_long_chunk_persists_dynamic_head_dimensions(tmp_path):
    dates = pd.bdate_range("2020-01-01", periods=2).to_numpy()
    symbols = np.array(["A", "B"])
    mask = np.ones((2, 2), dtype=bool)
    weak = np.arange(2 * 2 * 16, dtype=np.float32).reshape(2, 2, 16)
    identity = {
        "schema_version": post.SCHEMA_VERSION,
        "kind": "abcm_r4_long_raw_weak_calendar_chunk",
        "round": "r4",
        "path": "weekly",
        "variant": "weekly_r4_faithful",
        "model_year": 2020,
        "seed": 42,
        "calendar_year": 2020,
        "raw_unmasked": True,
        "alpha_dim": 8,
        "risk_dim": 8,
        "weak_dim": 16,
        "shape": [2, 2, 16],
        "dates_sha256": post._sha256_array(dates),
        "symbols_sha256": post._sha256_array(symbols),
        "path_eligibility_sha256": post._sha256_array(mask),
        "day_base_eligibility_sha256": post._sha256_array(mask),
    }
    directory = tmp_path / "calendar_year=2020"
    manifest = post.write_long_chunk(
        directory,
        identity=identity,
        weak=weak,
        dates=dates,
        symbols=symbols,
        path_eligibility=mask,
        day_base_eligibility=mask,
    )
    assert manifest["alpha_dim"] == 8
    assert manifest["risk_dim"] == 8
    assert manifest["weak_dim"] == 16
    assert np.load(directory / "weak.npy").shape[-1] == 16


def test_verified_long_cache_rehashes_same_size_damaged_chunk(tmp_path):
    directory, identity, weak, dates, symbols, path_mask, day_mask = _chunk_fixture(tmp_path)
    post.write_long_chunk(
        directory,
        identity=identity,
        weak=weak,
        dates=dates,
        symbols=symbols,
        path_eligibility=path_mask,
        day_base_eligibility=day_mask,
    )
    post._VERIFIED_LONG_CHUNKS.clear()
    post._validate_chunk_manifest_cached(directory, identity)
    assert str(directory.resolve()) in post._VERIFIED_LONG_CHUNKS

    damaged = np.load(directory / "weak.npy", allow_pickle=False, mmap_mode="r+")
    damaged[0, 0, 0] += 0.5
    damaged.flush()
    del damaged

    with pytest.raises(ValueError, match="文件 SHA 漂移"):
        post._validate_chunk_manifest_cached(directory, identity)


def test_target_long_strictly_matches_serving_axes_masks_and_effective_values(tmp_path, monkeypatch):
    directory = tmp_path / "calendar_year=2020"
    directory.mkdir()
    dates = pd.bdate_range("2020-01-02", periods=2).to_numpy()
    symbols = np.array(["A", "B"])
    width = int(post.TR.ALPHA_COUNT + post.TR.RISK_COUNT)
    weak = np.arange(2 * 2 * width, dtype=np.float32).reshape(2, 2, width)
    path_mask = np.array([[True, False], [True, True]], dtype=bool)
    day_mask = np.ones((2, 2), dtype=bool)
    for name, value in (
        ("weak.npy", weak),
        ("dates.npy", dates),
        ("symbols.npy", symbols),
        ("path_eligibility.npy", path_mask),
        ("day_base_eligibility.npy", day_mask),
    ):
        with (directory / name).open("wb") as handle:
            np.save(handle, value, allow_pickle=False)

    positions = np.array([0, 1], dtype=np.int64)
    pack = {
        "feature_eligibility": path_mask.copy(),
        "feat_day_available": day_mask.copy(),
    }
    monkeypatch.setattr(
        post.TR,
        "_expected_serving_axes",
        lambda _pack, _year: (positions, pd.DatetimeIndex(dates), symbols),
    )
    serving_root = tmp_path / "serving"
    serving_path = serving_root / "2020" / "seed_42_weak.npz"
    serving_path.parent.mkdir(parents=True)

    def write_serving(values):
        np.savez(
            serving_path,
            weak=values,
            path=np.array(post.TR.RECIPE.path),
            variant=np.array(post.TR.VARIANT),
            year=np.int64(2020),
            seed=np.int64(42),
            alpha_dim=np.int64(post.TR.ALPHA_COUNT),
            risk_dim=np.int64(post.TR.RISK_COUNT),
        )

    serving_weak = np.full(weak.shape, np.nan, dtype=np.float32)
    serving_weak[np.broadcast_to(path_mask[..., None], weak.shape)] = weak[
        np.broadcast_to(path_mask[..., None], weak.shape)
    ]
    write_serving(serving_weak)
    monkeypatch.setattr(post.TR, "SERVING_ROOT", serving_root)
    post._validate_target_chunk_against_serving(directory, pack, 2020, 42)

    drifted_mask = path_mask.copy()
    drifted_mask[0, 0] = False
    np.save(directory / "path_eligibility.npy", drifted_mask, allow_pickle=False)
    with pytest.raises(RuntimeError, match="path eligibility"):
        post._validate_target_chunk_against_serving(directory, pack, 2020, 42)
    np.save(directory / "path_eligibility.npy", path_mask, allow_pickle=False)

    drifted_dates = dates.copy()
    drifted_dates[0] += np.timedelta64(1, "D")
    np.save(directory / "dates.npy", drifted_dates, allow_pickle=False)
    with pytest.raises(RuntimeError, match="日期轴"):
        post._validate_target_chunk_against_serving(directory, pack, 2020, 42)
    np.save(directory / "dates.npy", dates, allow_pickle=False)

    corrupted_serving = serving_weak.copy()
    corrupted_serving[0, 0, 0] += 1.0
    write_serving(corrupted_serving)
    with pytest.raises(AssertionError, match="raw weak"):
        post._validate_target_chunk_against_serving(directory, pack, 2020, 42)


def _r4_recovery_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    roots = {name: tmp_path / name / "cache" for name in ("r3", "r4")}
    monkeypatch.setattr(post, "_cache_root", lambda round_name: roots[round_name])
    dates = pd.bdate_range("2020-01-02", periods=2).to_numpy()
    symbols = np.array(["000001.XSHE", "000002.XSHE"])
    path_mask = np.array([[True, False], [True, True]], dtype=bool)
    day_mask = np.ones((2, 2), dtype=bool)
    weak = np.arange(2 * 2 * 16, dtype=np.float32).reshape(2, 2, 16)
    identity = post._long_identity(
        round_name="r4",
        path="weekly",
        variant="weekly_r4_faithful",
        model_year=2020,
        seed=42,
        calendar_year=2020,
        checkpoint_sha256="a" * 64,
        code_sha256={"train_r2.py": "b" * 64, "factor_r2.py": "c" * 64},
        dates=dates,
        symbols=symbols,
        path_eligibility=path_mask,
        day_base_eligibility=day_mask,
        head_dims=post.HeadDims(8, 8),
        serving_reference_sha256="d" * 64,
    )
    directory = post._long_chunk_dir("r4", "weekly", 2020, 42, 2020)
    post.write_long_chunk(
        directory,
        identity=identity,
        weak=weak,
        dates=dates,
        symbols=symbols,
        path_eligibility=path_mask,
        day_base_eligibility=day_mask,
    )
    return roots, directory, identity, weak, dates, symbols, path_mask, day_mask


@pytest.mark.parametrize("damage", ["sha", "orphan"])
def test_r4_unique_owner_quarantines_corrupt_or_orphan_long_chunk_and_recomputes(
    tmp_path,
    monkeypatch,
    damage,
):
    roots, directory, identity, weak, dates, symbols, path_mask, day_mask = _r4_recovery_fixture(tmp_path, monkeypatch)
    if damage == "sha":
        damaged = np.load(directory / "weak.npy", allow_pickle=False, mmap_mode="r+")
        damaged[0, 0, 0] += 0.5
        damaged.flush()
        del damaged
    else:
        (directory / "manifest.json").unlink()

    launch_id = "r4-recovery-fixture"
    monkeypatch.setenv("AQH_R4_LAUNCH_ID", launch_id)
    monkeypatch.setenv("AQH_R4_STAGE2_LONG_OWNER", "gpu0_worker0|weekly|990203,42")

    manifest = post._write_long_chunk_from_predictor(
        directory,
        identity=identity,
        positions=[10, 11],
        dates=dates,
        symbols=symbols,
        path_eligibility=path_mask,
        day_base_eligibility=day_mask,
        predictor=lambda position: np.full((2, 16), float(position), dtype=np.float32),
    )
    assert manifest == post._validate_chunk_manifest(
        directory,
        identity,
        verify_files=True,
        scan_weak_values=True,
    )
    regenerated = np.load(directory / "weak.npy", allow_pickle=False)
    np.testing.assert_array_equal(regenerated[0], np.full((2, 16), 10.0, dtype=np.float32))
    np.testing.assert_array_equal(regenerated[1], np.full((2, 16), 11.0, dtype=np.float32))
    assert not np.array_equal(regenerated, weak)

    quarantine_parent = (
        roots["r4"] / "quarantine" / "long" / launch_id / "gpu0_worker0" / "weekly" / "model_year=2020" / "seed=42"
    )
    quarantined = list(quarantine_parent.glob("calendar_year=2020.quarantine.*"))
    assert len(quarantined) == 1
    assert (quarantined[0] / "quarantine.json").is_file()
    assert (quarantined[0] / "weak.npy").is_file()
    assert (quarantined[0] / "manifest.json").is_file() is (damage == "sha")


def test_r4_corrupt_long_chunk_wrong_owner_cannot_move_or_recompute(tmp_path, monkeypatch):
    roots, directory, identity, _weak, dates, symbols, path_mask, day_mask = _r4_recovery_fixture(tmp_path, monkeypatch)
    damaged = np.load(directory / "weak.npy", allow_pickle=False, mmap_mode="r+")
    damaged[0, 0, 0] += 0.5
    damaged.flush()
    del damaged
    monkeypatch.setenv("AQH_R4_LAUNCH_ID", "r4-wrong-owner-fixture")
    monkeypatch.setenv("AQH_R4_STAGE2_LONG_OWNER", "gpu1_worker0|intraday|42")

    predictor_called = False

    def predictor(_position):
        nonlocal predictor_called
        predictor_called = True
        return np.zeros((2, 16), dtype=np.float32)

    with pytest.raises(RuntimeError, match="owner token 不覆盖当前坐标"):
        post._write_long_chunk_from_predictor(
            directory,
            identity=identity,
            positions=[10, 11],
            dates=dates,
            symbols=symbols,
            path_eligibility=path_mask,
            day_base_eligibility=day_mask,
            predictor=predictor,
        )
    assert directory.is_dir()
    assert not predictor_called
    assert not (roots["r4"] / "quarantine").exists()


def test_r4_unique_owner_quarantines_hard_kill_staging_orphan_before_skip(tmp_path, monkeypatch):
    roots, directory, identity, _weak, dates, symbols, path_mask, day_mask = _r4_recovery_fixture(tmp_path, monkeypatch)
    orphan = directory.with_name(f"{directory.name}.tmp.123.456")
    orphan.mkdir()
    (orphan / "partial.bin").write_bytes(b"uncommitted")
    monkeypatch.setenv("AQH_R4_LAUNCH_ID", "r4-staging-fixture")
    monkeypatch.setenv("AQH_R4_STAGE2_LONG_OWNER", "gpu0_worker0|weekly|42")

    def predictor(_position):
        raise AssertionError("正式 chunk 完整时不得重算")

    post._write_long_chunk_from_predictor(
        directory,
        identity=identity,
        positions=[10, 11],
        dates=dates,
        symbols=symbols,
        path_eligibility=path_mask,
        day_base_eligibility=day_mask,
        predictor=predictor,
    )
    assert not orphan.exists()
    quarantine_parent = (
        roots["r4"]
        / "quarantine"
        / "long"
        / "r4-staging-fixture"
        / "gpu0_worker0"
        / "weekly"
        / "model_year=2020"
        / "seed=42"
    )
    moved = list(quarantine_parent.glob(f"{orphan.name}.orphan.*"))
    assert len(moved) == 1
    assert (moved[0] / "partial.bin").read_bytes() == b"uncommitted"
    assert (moved[0] / "quarantine.json").is_file()


def test_r3_corrupt_long_chunk_remains_read_only(tmp_path, monkeypatch):
    roots = {name: tmp_path / name / "cache" for name in ("r3", "r4")}
    monkeypatch.setattr(post, "_cache_root", lambda round_name: roots[round_name])
    dates = pd.bdate_range("2020-01-02", periods=2).to_numpy()
    symbols = np.array(["A", "B"])
    mask = np.ones((2, 2), dtype=bool)
    weak = np.ones((2, 2, 32), dtype=np.float32)
    identity = post._long_identity(
        round_name="r3",
        path="daily",
        variant="daily_r3_faithful",
        model_year=2020,
        seed=42,
        calendar_year=2020,
        checkpoint_sha256="a" * 64,
        code_sha256={"train_r2.py": "b" * 64},
        dates=dates,
        symbols=symbols,
        path_eligibility=mask,
        day_base_eligibility=mask,
        head_dims=post.HeadDims(16, 16),
        serving_reference_sha256="c" * 64,
    )
    directory = post._long_chunk_dir("r3", "daily", 2020, 42, 2020)
    post.write_long_chunk(
        directory,
        identity=identity,
        weak=weak,
        dates=dates,
        symbols=symbols,
        path_eligibility=mask,
        day_base_eligibility=mask,
    )
    damaged = np.load(directory / "weak.npy", allow_pickle=False, mmap_mode="r+")
    damaged[0, 0, 0] += 1.0
    damaged.flush()
    del damaged

    with pytest.raises(RuntimeError, match="R3 LONG 严格只读"):
        post._write_long_chunk_from_predictor(
            directory,
            identity=identity,
            positions=[10, 11],
            dates=dates,
            symbols=symbols,
            path_eligibility=mask,
            day_base_eligibility=mask,
            predictor=lambda _position: np.zeros((2, 32), dtype=np.float32),
        )
    assert directory.is_dir()
    assert not (roots["r3"] / "quarantine").exists()


def _tree_result_fixture(tmp_path: Path, *, candidate: str = "combined"):
    root = tmp_path / "results"
    score = pd.DataFrame(
        [[1.0, np.nan], [2.0, 3.0]],
        index=pd.DatetimeIndex(pd.bdate_range("2020-01-02", periods=2).to_numpy()),
        columns=["000001.XSHE", "000002.XSHE"],
        dtype=np.float32,
    )
    semantics = {
        "history": "fixture expanding history",
        "tree_params": {"num_leaves": 7},
    }
    inputs = [
        {"kind": "long", "calendar_year": 2019, "sha": "a"},
        {"kind": "long", "calendar_year": 2020, "sha": "b"},
    ]
    label_manifest = {"kind": "label-cache", "sha": "label-a"}
    manifest = post._write_tree_result(
        root=root,
        mode="server_single_tree",
        candidate=candidate,
        target_year=2020,
        score=score,
        model=_SquarePredictor(),
        semantics=semantics,
        input_manifests=inputs,
        sample_count=123,
        feature_dim=96 if candidate == "combined" else 32,
        label_manifest=label_manifest,
    )
    expected = post._tree_expected_manifest_fields(
        mode="server_single_tree",
        candidate=candidate,
        target_year=2020,
        seed=None,
        score_shape=score.shape,
        semantics=semantics,
        input_manifests=inputs,
        sample_count=123,
        feature_dim=96 if candidate == "combined" else 32,
        label_manifest=label_manifest,
    )
    directory = post._tree_year_dir(
        root=root, mode="server_single_tree", candidate=candidate, target_year=2020, seed=None
    )
    return directory, score, semantics, inputs, label_manifest, manifest, expected


def test_tree_completion_gate_binds_identity_and_rejects_numeric_drift(tmp_path):
    directory, score, _, _, _, manifest, expected = _tree_result_fixture(tmp_path)
    completed = post._tree_completion_gate(directory, expected)
    assert completed.complete
    assert completed.manifest == manifest

    with pytest.raises(RuntimeError, match="sample_count.*漂移"):
        post._tree_completion_gate(directory, {**expected, "sample_count": 124})

    drifted = score.copy()
    drifted.iloc[0, 0] += 1.0
    drifted.to_parquet(directory / "score.parquet")
    with pytest.raises(RuntimeError, match="score SHA 漂移"):
        post._tree_completion_gate(directory, expected)


def test_tree_completion_gate_rejects_missing_bound_field_and_artifact(tmp_path):
    directory, _, _, _, _, manifest, expected = _tree_result_fixture(tmp_path, candidate="daily")
    missing_seed = dict(manifest)
    missing_seed.pop("seed")
    (directory / "manifest.json").write_bytes(
        post.json.dumps(
            missing_seed,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        ).encode("utf-8")
    )
    with pytest.raises(RuntimeError, match="字段 seed 漂移"):
        post._tree_completion_gate(directory, expected)

    (directory / "manifest.json").write_bytes(
        post.json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        ).encode("utf-8")
    )
    (directory / "model.txt").unlink()
    with pytest.raises(RuntimeError, match="产物缺失/为空"):
        post._tree_completion_gate(directory, expected)


@pytest.mark.parametrize(
    ("field", "replacement"),
    [
        ("round", "r3"),
        ("mode", "server_single_tree"),
        ("candidate", "weekly"),
        ("target_year", 2021),
        ("seed", 990203),
        ("feature_dim", 16),
        ("label_manifest_sha256", "0" * 64),
        ("input_manifest_sha256", ["0" * 64]),
        ("postprocess_code_sha256", "0" * 64),
        ("score_sha256", "0" * 64),
        ("model_sha256", "0" * 64),
        ("head_dims", {"weekly": {"alpha_dim": 16}}),
    ],
)
def test_r4_huayuan_long_aggregate_revalidates_every_bound_identity(tmp_path, field, replacement):
    root = tmp_path / "results"
    score = pd.DataFrame([[1.0, 2.0]], index=pd.DatetimeIndex(["2020-01-02"]), columns=["A", "B"], dtype=np.float32)
    inputs = [{"kind": "long", "sha": "input-a"}]
    labels = {"kind": "labels", "sha": "label-a"}
    heads = {path: post.HeadDims(8, 8) for path in post.PATHS}
    post._write_tree_result(
        root=root,
        mode="huayuan_long_ensemble",
        candidate="combined",
        target_year=2020,
        seed=42,
        score=score,
        model=_SquarePredictor(),
        semantics={"kind": "fixture"},
        input_manifests=inputs,
        sample_count=2,
        feature_dim=48,
        label_manifest=labels,
        round_name="r4",
        head_contract=heads,
    )
    directory = post._tree_year_dir(
        root=root, mode="huayuan_long_ensemble", candidate="combined", target_year=2020, seed=42
    )
    expected_inputs = post._manifest_input_ids(inputs)
    post._validate_huayuan_aggregate_input(
        directory=directory,
        round_name="r4",
        mode="huayuan_long_ensemble",
        candidate="combined",
        target_year=2020,
        seed=42,
        expected_feature_dim=48,
        expected_head_contract=heads,
        expected_label_manifest_sha256=post._json_sha256(labels),
        expected_input_manifest_sha256=expected_inputs,
    )

    manifest_path = directory / "manifest.json"
    manifest = post.json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest[field] = replacement
    manifest_path.write_bytes(
        post.json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        ).encode("utf-8")
    )
    with pytest.raises(RuntimeError, match="漂移"):
        post._validate_huayuan_aggregate_input(
            directory=directory,
            round_name="r4",
            mode="huayuan_long_ensemble",
            candidate="combined",
            target_year=2020,
            seed=42,
            expected_feature_dim=48,
            expected_head_contract=heads,
            expected_label_manifest_sha256=post._json_sha256(labels),
            expected_input_manifest_sha256=expected_inputs,
        )


def test_tree_orphans_from_pre_manifest_crash_are_atomically_replaced(tmp_path):
    root = tmp_path / "results"
    directory = post._tree_year_dir(
        root=root, mode="server_single_tree", candidate="combined", target_year=2020, seed=None
    )
    directory.mkdir(parents=True)
    orphan_score = pd.DataFrame([[-99.0]], index=pd.DatetimeIndex(["2020-01-02"]), columns=["OLD"])
    orphan_score.to_parquet(directory / "score.parquet")
    (directory / "model.txt").write_text("orphan", encoding="utf-8")

    status = post._tree_completion_gate(directory, {})
    assert not status.complete
    assert status.replace_orphans

    score = pd.DataFrame([[1.0, 2.0]], index=pd.DatetimeIndex(["2020-01-03"]), columns=["A", "B"], dtype=np.float32)
    semantics = {"history": "recomputed after crash"}
    inputs = [{"kind": "long", "sha": "fresh"}]
    labels = {"kind": "labels", "sha": "fresh"}
    post._write_tree_result(
        root=root,
        mode="server_single_tree",
        candidate="combined",
        target_year=2020,
        score=score,
        model=_SquarePredictor(),
        semantics=semantics,
        input_manifests=inputs,
        sample_count=5,
        feature_dim=96,
        label_manifest=labels,
        replace_orphans=True,
    )
    expected = post._tree_expected_manifest_fields(
        mode="server_single_tree",
        candidate="combined",
        target_year=2020,
        seed=None,
        score_shape=score.shape,
        semantics=semantics,
        input_manifests=inputs,
        sample_count=5,
        feature_dim=96,
        label_manifest=labels,
    )
    assert post._tree_completion_gate(directory, expected).complete
    pd.testing.assert_frame_equal(pd.read_parquet(directory / "score.parquet"), score)


def test_fit_server_rerun_skips_fully_completed_target_before_training(tmp_path, monkeypatch):
    result_root = tmp_path / "results"
    dates_2017 = pd.bdate_range("2017-01-02", periods=13).to_numpy()
    dates_2018 = pd.bdate_range("2018-01-02", periods=2).to_numpy()
    symbols = np.array(["000001.XSHE", "000002.XSHE"])
    label_dates = np.concatenate([dates_2017, dates_2018])
    labels = post.LabelCache(
        dates=label_dates,
        symbols=symbols,
        server_y_neu=np.ones((len(label_dates), 2), dtype=np.float32),
        huayuan_y_neu=np.ones((len(label_dates), 2), dtype=np.float32),
        feature_union=np.ones((len(label_dates), 2), dtype=bool),
        manifest={"kind": "fixture-labels", "sha": "labels"},
    )
    input_manifests = [{"kind": "fixture-long", "sha": "complete"}]

    def chunk(year):
        dates = dates_2017 if year == 2017 else dates_2018
        shape = (len(dates), len(symbols))
        return post.LongChunk(
            directory=tmp_path / f"long-{year}",
            weak=np.zeros(shape + (32,), dtype=np.float32),
            dates=dates,
            symbols=symbols,
            path_eligibility=np.ones(shape, dtype=bool),
            day_base_eligibility=np.ones(shape, dtype=bool),
            manifest=input_manifests[0],
        )

    semantics_base = {
        "path_order": list(post.SERVER_PATH_ORDER),
        "seed_order": "mean raw weak before fitting one tree",
        "history": "expanding prior OOS years from 2017",
        "embargo": "only target-1 chunk drops exact final 12 date rows",
        "label": "raw KNN240 peer-neutral fwd10",
        "tree_params": dict(post.SERVER_TREE_PARAMS),
        "diagnostic_warning": ("per-path uses combined tree params and shared day/base sample domain"),
    }
    score = pd.DataFrame(np.ones((2, 2), dtype=np.float32), index=pd.DatetimeIndex(dates_2018), columns=symbols)
    for candidate in ("combined", *post.SERVER_PATH_ORDER):
        semantics = semantics_base if candidate == "combined" else {**semantics_base, "per_path_diagnostic": candidate}
        post._write_tree_result(
            root=result_root,
            mode="server_single_tree",
            candidate=candidate,
            target_year=2018,
            score=score,
            model=_SquarePredictor(),
            semantics=semantics,
            input_manifests=input_manifests,
            sample_count=2,
            feature_dim=(96 if candidate == "combined" else 32),
            label_manifest=labels.manifest,
        )

    monkeypatch.setattr(post, "_result_root", lambda _round: result_root)
    monkeypatch.setattr(post, "load_label_cache", lambda _round: labels)
    monkeypatch.setattr(post, "_collect_server_input_manifests", lambda _round, _target, _seeds: input_manifests)
    monkeypatch.setattr(
        post, "load_long_chunk", lambda _round, _path, _model_year, _seed, calendar_year: chunk(calendar_year)
    )

    def fail_materialize(**_kwargs):
        raise AssertionError("已完整年份不得进入训练 materialization")

    monkeypatch.setattr(post, "_materialize_rows", fail_materialize)
    manifests = post.fit_server(round_name="r3", target_years=[2018], seeds=post.SEEDS)
    assert all(len(items) == 1 for items in manifests.values())


def test_fit_huayuan_rerun_skips_each_completed_year_seed_candidate(tmp_path, monkeypatch):
    result_root = tmp_path / "results"
    dates = pd.bdate_range("2018-01-02", periods=2).to_numpy()
    symbols = np.array(["000001.XSHE", "000002.XSHE"])
    shape = (len(dates), len(symbols))
    target_manifest = {"kind": "target-long", "sha": "target"}
    target = post.DenseWeakYear(
        dates=dates,
        symbols=symbols,
        blocks={path: np.zeros(shape + (32,), dtype=np.float32) for path in post.HUAYUAN_PATH_ORDER},
        path_eligibility={path: np.ones(shape, dtype=bool) for path in post.HUAYUAN_PATH_ORDER},
        day_base_eligibility=np.ones(shape, dtype=bool),
        input_manifests=[target_manifest],
    )
    labels = post.LabelCache(
        dates=dates,
        symbols=symbols,
        server_y_neu=np.ones(shape, dtype=np.float32),
        huayuan_y_neu=np.ones(shape, dtype=np.float32),
        feature_union=np.ones(shape, dtype=bool),
        manifest={"kind": "fixture-labels", "sha": "labels"},
    )
    history_manifest = {"kind": "history-long", "sha": "history"}
    cutoff = pd.Timestamp("2017-12-15")
    score = pd.DataFrame(np.ones(shape, dtype=np.float32), index=pd.DatetimeIndex(dates), columns=symbols)
    for seed in post.SEEDS:
        for candidate in ("combined", *post.HUAYUAN_PATH_ORDER):
            semantics = {
                "path_order": list(post.HUAYUAN_PATH_ORDER),
                "seed_order": "one LONG tree per seed; aggregation deferred",
                "checkpoint_history": "checkpoint Y=2018 re-infers [Y-11,Y]",
                "missing_paths": "outer union; ineligible path block filled with 0",
                "embargo": ("train date <= valid_dates[-12] inclusive; actual final 11 dates dropped"),
                "embargo_cutoff": str(cutoff.date()),
                "label": ("KNN240 peer-neutral then daily cs-zscore ddof=1 on candidate feature rows"),
                "tree_params": {
                    **post.HUAYUAN_TREE_PARAMS,
                    "seed": int(seed),
                    "num_boost_round": 200,
                },
                "per_path_diagnostic": (candidate if candidate != "combined" else None),
            }
            post._write_tree_result(
                root=result_root,
                mode="huayuan_long_ensemble",
                candidate=candidate,
                target_year=2018,
                seed=int(seed),
                score=score,
                model=_SquarePredictor(),
                semantics=semantics,
                input_manifests=[history_manifest, target_manifest],
                sample_count=7,
                feature_dim=(96 if candidate == "combined" else 32),
                label_manifest=labels.manifest,
            )

    monkeypatch.setattr(post, "_result_root", lambda _round: result_root)
    monkeypatch.setattr(post, "load_label_cache", lambda _round: labels)
    monkeypatch.setattr(post, "_huayuan_training_plan", lambda **_kwargs: ({}, {}, 7, cutoff, [history_manifest]))
    monkeypatch.setattr(post, "_load_huayuan_year", lambda *_args, **_kwargs: target)

    def fail_materialize(**_kwargs):
        raise AssertionError("已完整 year×seed×candidate 不得重新训练")

    monkeypatch.setattr(post, "_materialize_rows", fail_materialize)
    manifests = post.fit_huayuan(round_name="r3", target_years=[2018], seeds=post.SEEDS)
    assert all(len(items) == len(post.SEEDS) for items in manifests.values())


def test_r4_label_cache_is_read_only_reference_to_exact_r3_identity(tmp_path, monkeypatch):
    monkeypatch.setattr(post, "_cache_root", lambda round_name: tmp_path / round_name)
    dates = pd.bdate_range("2020-01-01", periods=3).to_numpy()
    symbols = np.array(["A", "B"])
    close = np.arange(6, dtype=np.float32).reshape(3, 2) + 10
    feature = np.ones((3, 2), dtype=bool)
    intraday_feature = feature.copy()
    intraday_feature[0, 1] = False
    server = np.arange(6, dtype=np.float32).reshape(3, 2)
    huayuan = post.cross_section_zscore_ddof1(server, feature)
    source_root = post._label_root("r3")
    arrays = {
        "dates": dates,
        "symbols": symbols,
        "server_y_neu": server,
        "huayuan_y_neu": huayuan,
        "feature_union": feature,
    }
    for key, value in arrays.items():
        post._atomic_npy(source_root / f"{key}.npy", value)
    snapshots = {
        (path, round_name): _fixture_pack_snapshot(
            path=path,
            round_name=round_name,
            dates=dates,
            symbols=symbols,
            close=close,
            feature=(intraday_feature if path == "intraday" else feature),
            day_feature=feature,
            base=(intraday_feature if path == "intraday" else feature),
        )
        for path in post.PATHS
        for round_name in ("r3", "r4")
    }

    def snapshot(path, round_name):
        return snapshots[(path, round_name)]

    monkeypatch.setattr(post, "_pack_snapshot", snapshot)
    source_manifest = {
        "schema_version": post.SCHEMA_VERSION,
        "kind": "knn240_fwd10_numeric_labels",
        "round": "r3",
        "backend": "numpy",
        "device": "cpu",
        "close_source": "pack",
        "corr_window": 240,
        "top_k": 30,
        "axes": {
            "shape": [3, 2],
            "dates_sha256": post._sha256_array(dates),
            "symbols_sha256": post._sha256_array(symbols),
        },
        "arrays": {key: {"sha256": post._sha256_file(source_root / f"{key}.npy")} for key in arrays},
        "sample_counts": {"server_finite": 6, "huayuan_finite": 6},
        "semantics": {"label": "fixture"},
        "pack_code_sha256": {"train_r2.py": "same", "factor_r2.py": "same"},
        "pack_identity": {path: post._snapshot_identity(snapshots[(path, "r3")]) for path in post.PATHS},
    }
    post._atomic_json(source_root / "manifest.json", source_manifest)
    reference = post.reuse_label_cache(round_name="r4", source_round="r3")
    assert reference["kind"] == "knn240_fwd10_numeric_labels_reference"
    target = post.load_label_cache("r4")
    np.testing.assert_array_equal(target.server_y_neu, server)
    assert not (post._label_root("r4") / "server_y_neu.npy").exists()

    original_weekly = snapshots[("weekly", "r4")]
    snapshots[("weekly", "r4")] = _fixture_pack_snapshot(
        path="weekly",
        round_name="r4",
        dates=dates,
        symbols=symbols,
        close=close,
        feature=feature,
        day_feature=feature,
        base=feature,
        array_overrides={"scaler": np.arange(6, dtype=np.float32) + 1},
    )
    with pytest.raises(RuntimeError, match="array=scaler"):
        post.reuse_label_cache(round_name="r4", source_round="r3")
    snapshots[("weekly", "r4")] = original_weekly

    source_manifest["top_k"] = 31
    (source_root / "manifest.json").write_bytes(
        post.json.dumps(
            source_manifest,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        ).encode("utf-8")
    )
    with pytest.raises(RuntimeError, match="source manifest SHA"):
        post.load_label_cache("r4")


@pytest.mark.parametrize(
    ("tamper", "legacy_sidecar"),
    [(False, False), (True, False), (False, True)],
)
def test_legacy_r3_label_identity_requires_exact_deterministic_recompute(
    tmp_path,
    monkeypatch,
    tamper,
    legacy_sidecar,
):
    monkeypatch.setattr(post, "_cache_root", lambda round_name: tmp_path / round_name)
    dates = pd.bdate_range("2019-01-02", periods=260).to_numpy()
    symbols = np.array([f"S{index:02d}" for index in range(32)])
    rng = np.random.default_rng(20260720)
    returns = rng.normal(0.0003, 0.01, size=(len(dates), len(symbols)))
    close = (100.0 * np.exp(np.cumsum(returns, axis=0))).astype(np.float32)
    feature = np.ones(close.shape, dtype=bool)
    arrays = post.build_label_cache_from_arrays(
        close, dates, symbols, feature_union=feature, backend="numpy", corr_window=240, top_k=30
    )
    if tamper:
        finite = np.argwhere(np.isfinite(arrays["server_y_neu"]))
        assert len(finite)
        row, column = finite[0]
        arrays["server_y_neu"] = arrays["server_y_neu"].copy()
        arrays["server_y_neu"][row, column] += np.float32(0.25)
    server_finite = np.isfinite(
        post.build_label_cache_from_arrays(
            close, dates, symbols, feature_union=feature, backend="numpy", corr_window=240, top_k=30
        )["server_y_neu"]
    )
    snapshots = {
        (path, round_name): _fixture_pack_snapshot(
            path=path,
            round_name=round_name,
            dates=dates,
            symbols=symbols,
            close=close,
            feature=feature,
            day_feature=feature,
            base=server_finite,
        )
        for path in post.PATHS
        for round_name in ("r3", "r4")
    }
    monkeypatch.setattr(post, "_pack_snapshot", lambda path, round_name: snapshots[(path, round_name)])

    source_root = post._label_root("r3")
    for key, value in arrays.items():
        post._atomic_npy(source_root / f"{key}.npy", value)
    manifest = {
        "schema_version": post.SCHEMA_VERSION,
        "kind": "knn240_fwd10_numeric_labels",
        "round": "r3",
        "backend": "numpy",
        "device": "cpu",
        "close_source": "pack",
        "corr_window": 240,
        "top_k": 30,
        "axes": {
            "shape": list(close.shape),
            "dates_sha256": post._sha256_array(dates),
            "symbols_sha256": post._sha256_array(symbols),
        },
        "arrays": {key: {"sha256": post._sha256_file(source_root / f"{key}.npy")} for key in arrays},
        "sample_counts": {},
        "semantics": {},
    }
    post._atomic_json(source_root / "manifest.json", manifest)
    if legacy_sidecar:
        legacy_identity = {
            path: {
                key: value
                for key, value in post._snapshot_identity(snapshots[(path, "r3")]).items()
                if key != "payload_identity"
            }
            for path in post.PATHS
        }
        post._atomic_json(
            source_root / post._LABEL_PACK_IDENTITY_SIDECAR,
            {
                "schema_version": post.SCHEMA_VERSION,
                "kind": "knn240_label_pack_identity_upgrade",
                "round": "r3",
                "source_manifest_sha256": post._sha256_file(source_root / "manifest.json"),
                "source_arrays": manifest["arrays"],
                "pack_identity": legacy_identity,
                "verification": ("deterministic recompute; exact equality for all five arrays"),
                "verification_backend": "numpy",
                "verification_device": "cpu",
                "created_by_postprocess_code_sha256": "b" * 64,
            },
        )
    source_before = {
        path.relative_to(source_root): path.read_bytes() for path in source_root.rglob("*") if path.is_file()
    }
    if tamper:
        with pytest.raises(RuntimeError, match="无法由当前 pack 精确重现"):
            post.reuse_label_cache(round_name="r4", source_round="r3", migration_device="cpu")
        assert not (source_root / post._LABEL_PACK_IDENTITY_SIDECAR).exists()
        assert {
            path.relative_to(source_root): path.read_bytes() for path in source_root.rglob("*") if path.is_file()
        } == source_before
    else:
        reference = post.reuse_label_cache(round_name="r4", source_round="r3", migration_device="cpu")
        assert (source_root / post._LABEL_PACK_IDENTITY_SIDECAR).exists() is legacy_sidecar
        assert {
            path.relative_to(source_root): path.read_bytes() for path in source_root.rglob("*") if path.is_file()
        } == source_before
        assert reference["source_label_pack_identity"] == {
            path: post._snapshot_identity(snapshots[(path, "r3")]) for path in post.PATHS
        }
        assert reference["source_label_pack_identity_source"] == ("r4_reference_deterministic_recompute")
        verification = reference["source_label_pack_identity_verification"]
        assert verification["kind"] == ("knn240_label_pack_identity_reference_attestation")
        assert verification["source_manifest_sha256"] == post._sha256_file(source_root / "manifest.json")
        assert verification["storage_policy"] == ("R4 reference namespace only; R3 source read-only")
        assert reference["source_label_pack_identity_verification_sha256"] == post._json_sha256(verification)
        np.testing.assert_array_equal(post.load_label_cache("r4").server_y_neu, arrays["server_y_neu"])

        reference_path = post._label_root("r4") / "manifest.json"
        original_reference = reference_path.read_bytes()
        tampered_reference = post.json.loads(original_reference.decode("utf-8"))
        tampered_reference["top_k"] = 31
        reference_path.write_bytes(
            post.json.dumps(
                tampered_reference,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            ).encode("utf-8")
        )
        with pytest.raises(RuntimeError, match="顶层语义"):
            post.load_label_cache("r4")

        reference_path.write_bytes(original_reference)
        tampered_reference = post.json.loads(reference_path.read_text(encoding="utf-8"))
        tampered_reference["source_label_pack_identity_verification"]["storage_policy"] = "tampered"
        reference_path.write_bytes(
            post.json.dumps(
                tampered_reference,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            ).encode("utf-8")
        )
        with pytest.raises(RuntimeError, match="重算证明漂移"):
            post.load_label_cache("r4")


def test_huayuan_short_window_is_prior_12_months_and_literal_minus12():
    dates = pd.bdate_range("2022-12-01", "2024-03-15").to_numpy()
    row_has = np.ones(len(dates), dtype=bool)
    keep, cutoff, start, end = post.huayuan_short_window_mask(dates, "2024-03", row_has)
    index = pd.DatetimeIndex(dates)
    in_window = (index >= pd.Timestamp("2023-03-01")) & (index < pd.Timestamp("2024-03-01"))
    valid_dates = index[in_window]
    assert start == pd.Timestamp("2023-03-01")
    assert end == pd.Timestamp("2024-03-01")
    assert cutoff == valid_dates[-12]
    assert keep.sum() == len(valid_dates) - 11
    assert not keep[index < start].any()
    assert not keep[index >= end].any()


def test_r4_short_trains_each_month_seed_and_aggregates_independent_formal(tmp_path, monkeypatch):
    result_root = tmp_path / "results"
    cache_root = tmp_path / "cache"
    work_root = tmp_path / "node-local-stage2"
    work_root.mkdir()
    monkeypatch.setenv(post._STAGE2_WORK_ROOT_ENV, str(work_root))
    symbols = np.array(["A", "B", "C"])
    history_dates = pd.bdate_range("2017-12-01", periods=20).to_numpy()
    target_dates = pd.bdate_range("2018-01-02", periods=2).to_numpy()
    all_dates = np.concatenate([history_dates, target_dates])
    shape_history = (len(history_dates), len(symbols))
    shape_target = (len(target_dates), len(symbols))
    path_dims = {path: 16 for path in post.PATHS}

    def dense(year):
        dates = history_dates if year == 2017 else target_dates
        shape = shape_history if year == 2017 else shape_target
        blocks = {
            path: np.broadcast_to(np.arange(16, dtype=np.float32), shape + (16,)).copy()
            for path in post.HUAYUAN_PATH_ORDER
        }
        eligibility = {path: np.ones(shape, dtype=bool) for path in post.HUAYUAN_PATH_ORDER}
        return post.DenseWeakYear(
            dates=dates,
            symbols=symbols,
            blocks=blocks,
            path_eligibility=eligibility,
            day_base_eligibility=np.ones(shape, dtype=bool),
            input_manifests=[{"kind": "long", "year": year}],
            path_dims=path_dims,
        )

    label_values = np.tile(np.array([-1.0, 0.0, 1.0], dtype=np.float32), (len(all_dates), 1))
    labels = post.LabelCache(
        dates=all_dates,
        symbols=symbols,
        server_y_neu=label_values,
        huayuan_y_neu=label_values,
        feature_union=np.ones(label_values.shape, dtype=bool),
        manifest={"kind": "fixture-labels", "round": "r4"},
    )
    monkeypatch.setattr(post, "_result_root", lambda _round: result_root)
    monkeypatch.setattr(post, "_cache_root", lambda _round: cache_root)
    monkeypatch.setattr(post, "load_label_cache", lambda _round: labels)
    monkeypatch.setattr(post, "_load_huayuan_year", lambda _round, _model_year, _seed, year: dense(year))
    monkeypatch.setattr(
        post,
        "_huayuan_input_manifest_ids",
        lambda **kwargs: post._manifest_input_ids(
            [{"kind": "long", "year": year} for year in kwargs["calendar_years"]]
        ),
    )

    manifests = post.fit_huayuan_short(
        round_name="r4", target_years=[2018], seeds=post.SEEDS, fit_factory=_square_factory
    )
    assert all(len(items) == len(post.SEEDS) for items in manifests.values())
    for items in manifests.values():
        assert {item["target_month"] for item in items} == {"2018-01"}
        assert {item["feature_dim"] for item in items}.issubset({16, 48})
        assert all(item["head_dims"]["weekly"]["weak_dim"] == 16 for item in items)

    summary = post.aggregate_huayuan_short(round_name="r4", target_years=[2018], seeds=post.SEEDS)
    for candidate, manifest in summary.items():
        assert manifest["months"] == ["2018-01"]
        assert "no LONG/SHORT mixing" in manifest["aggregation"]
        formal = pd.read_parquet(result_root / "huayuan_short_ensemble" / candidate / "formal_score.parquet")
        assert formal.shape == shape_target
        assert formal.index.to_period("M").unique().tolist() == [pd.Period("2018-01", freq="M")]


def test_strict_frame_mean_rejects_axis_or_finite_mask_union():
    index = pd.bdate_range("2020-01-01", periods=2)
    columns = ["A", "B"]
    first = pd.DataFrame([[1.0, np.nan], [2.0, 3.0]], index=index, columns=columns)
    second = pd.DataFrame([[3.0, np.nan], [4.0, 5.0]], index=index, columns=columns)
    expected = pd.DataFrame([[2.0, np.nan], [3.0, 4.0]], index=index, columns=columns)
    pd.testing.assert_frame_equal(post._strict_mean_frames([first, second], "test"), expected)

    with pytest.raises(ValueError, match="finite mask"):
        post._strict_mean_frames([first, second.fillna(0.0)], "test")
    with pytest.raises(ValueError, match="股票轴"):
        post._strict_mean_frames([first, second.iloc[:, ::-1]], "test")


def test_postprocess_remains_outside_training_fingerprint():
    fingerprint = trainer._code_sha256()
    assert set(fingerprint) == {"train_r2.py", "factor_r2.py"}
    assert "postprocess_r3.py" not in fingerprint


def test_serving_parity_rule_tiers_by_serving_device():
    strict = (1e-6, 1e-6, 0.0, None)
    relaxed = (1e-2, 5e-2, 1e-6, 0.25)
    # r4 daily/intraday: serving 在 RTX 的年份放宽, 在 H20 的年份严格
    for year in (2017, 2018, 2021, 2022, 2025, 2026):
        assert post._serving_parity_rule("r4", "daily", year) == relaxed
        assert post._serving_parity_rule("r4", "intraday", year) == relaxed
    for year in (2019, 2020, 2023, 2024):
        assert post._serving_parity_rule("r4", "daily", year) == strict
        assert post._serving_parity_rule("r4", "intraday", year) == strict
    # weekly 与 LONG 同在 H20, 全部严格
    for year in range(2017, 2027):
        assert post._serving_parity_rule("r4", "weekly", year) == strict
    # 其他 round 一律严格
    assert post._serving_parity_rule("r3", "daily", 2021) == strict


def test_assert_serving_parity_hybrid_rule():
    desired = np.linspace(-1.5, 1.5, 2_000_000)
    rule = (1e-2, 5e-2, 1e-6, 0.25)
    # 主体小扰动 + 2 点离群 ≤0.25: 通过 (实测形态 2/20M ≈ 1e-7)
    actual = desired + 1e-3
    actual[0] += 0.149
    actual[1] += 0.07
    post._assert_serving_parity(actual, desired, rule)
    # 离群超过 0.25: 拒绝
    actual_bad = desired + 1e-3
    actual_bad[0] += 0.3
    with pytest.raises(AssertionError, match="不一致"):
        post._assert_serving_parity(actual_bad, desired, rule)
    # 分布整体偏移 (实现 bug 形态): 违规比例远超 1e-6, 拒绝
    with pytest.raises(AssertionError, match="不一致"):
        post._assert_serving_parity(desired + 0.06, desired, rule)
    # 严格档不允许任何离群
    with pytest.raises(AssertionError, match="不一致"):
        post._assert_serving_parity(
            desired + 1e-5, desired, (1e-6, 1e-6, 0.0, None))


def _fake_long_chunk(dates, width=16, n_symbols=3):
    n_dates = len(dates)
    return post.LongChunk(
        directory=Path("."),
        weak=np.zeros((n_dates, n_symbols, width), dtype=np.float32),
        dates=np.asarray([str(d.date()) for d in dates]),
        symbols=np.array([f"S{i}" for i in range(n_symbols)]),
        path_eligibility=np.ones((n_dates, n_symbols), dtype=bool),
        day_base_eligibility=np.ones((n_dates, n_symbols), dtype=bool),
        manifest={},
    )


def test_load_huayuan_year_truncates_r4_2026_to_user_cutoff(monkeypatch):
    # 用户 2026-07-23 决策: 2026 推理/回测统一截止 2026-06-01;
    # 截断后 weekly/daily (到 06-29) 与 intraday (到 06-11) 轴重新一致。
    full = pd.bdate_range("2026-05-25", "2026-06-29")
    short = full[full <= "2026-06-11"]
    chunks = {
        "weekly": _fake_long_chunk(full),
        "daily": _fake_long_chunk(full),
        "intraday": _fake_long_chunk(short),
    }
    monkeypatch.setattr(
        post, "load_long_chunk",
        lambda _round, path, _my, _seed, _cy: chunks[path],
    )
    dense = post._load_huayuan_year("r4", 2026, 990203, 2026)
    dates = pd.DatetimeIndex(pd.to_datetime(dense.dates))
    assert dates.max() <= pd.Timestamp("2026-06-01")
    assert len(dates) == int((full <= "2026-06-01").sum())
    # 非 2026 年不截断
    symmetric = {path: _fake_long_chunk(full) for path in chunks}
    monkeypatch.setattr(
        post, "load_long_chunk",
        lambda _round, path, _my, _seed, _cy: symmetric[path],
    )
    dense_2025 = post._load_huayuan_year("r4", 2025, 990203, 2025)
    assert len(dense_2025.dates) == len(full)


def test_long_chunk_manifest_accepts_equivalent_legacy_postprocess_sha(tmp_path):
    directory, identity, weak, dates, symbols, path_mask, day_mask = _chunk_fixture(tmp_path)
    legacy = next(iter(post._LEGACY_LONG_POSTPROCESS_SHA256_EQUIVALENT))
    identity = {**identity, "postprocess_code_sha256": legacy}
    post.write_long_chunk(
        directory,
        identity=identity,
        weak=weak,
        dates=dates,
        symbols=symbols,
        path_eligibility=path_mask,
        day_base_eligibility=day_mask,
    )
    # 白名单内的历史 sha: 视为等价通过
    post._validate_chunk_manifest(
        directory, {**identity, "postprocess_code_sha256": "0" * 64})
    # 未知 sha: 仍 fail-closed
    directory2 = tmp_path / "calendar_year=2021"
    post.write_long_chunk(
        directory2,
        identity={**identity, "postprocess_code_sha256": "f" * 64},
        weak=weak,
        dates=dates,
        symbols=symbols,
        path_eligibility=path_mask,
        day_base_eligibility=day_mask,
    )
    with pytest.raises(ValueError, match="postprocess_code_sha256 漂移"):
        post._validate_chunk_manifest(
            directory2, {**identity, "postprocess_code_sha256": "0" * 64})

from __future__ import annotations

import importlib.util
import json
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
GATE_PATH = ROOT / "factor" / "panyue" / "abcm_research" / "rounds" / "r4" / "deployment" / "r4_stage2_gate.py"


def _load_gate():
    spec = importlib.util.spec_from_file_location("abcm_r4_stage2_gate", GATE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


gate = _load_gate()
COMPACT = gate.GateContract(
    internal_years=(2017, 2018),
    formal_years=(2018,),
    seeds=(42,),
    min_cross_section=1,
)
LAUNCH_ID = "r4-stage2-test-20260721"


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        ).encode("utf-8")
    )


def _write_npy(path: Path, value: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        np.save(handle, np.asarray(value), allow_pickle=False)


def _score(date: str, value: float) -> pd.DataFrame:
    return pd.DataFrame(
        [[np.float32(value), np.float32(value + 0.5)]],
        index=pd.DatetimeIndex([date]),
        columns=pd.Index(["000001.XSHE", "000002.XSHE"]),
        dtype=np.float32,
    )


def _write_score(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path)


def _serving_weak(path_index: int) -> np.ndarray:
    values = np.empty((1, 2, 16), dtype=np.float32)
    scores = np.asarray([path_index, path_index + 0.5], dtype=np.float32)
    values[:, :, :8] = scores[None, :, None]
    values[:, :, 8:] = (scores + np.float32(0.25))[None, :, None]
    return values


def _write_serving_weak(
    path: Path,
    *,
    recipe_path: str,
    variant: str,
    year: int,
    path_index: int,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        np.savez_compressed(
            handle,
            weak=_serving_weak(path_index),
            dates=np.asarray([f"{year}0103"]),
            symbols=np.asarray(["000001.XSHE", "000002.XSHE"]),
            alpha_dim=8,
            risk_dim=8,
            variant=variant,
            path=recipe_path,
            seed=42,
            year=year,
        )


@lru_cache(maxsize=2)
def _model_text(feature_dim: int) -> str:
    import lightgbm as lgb

    rng = np.random.default_rng(20260721 + feature_dim)
    features = rng.normal(size=(4096, feature_dim)).astype(np.float32)
    labels = features[:, 0] + 0.3 * features[:, min(1, feature_dim - 1)] + rng.normal(scale=0.1, size=len(features))
    booster = lgb.train(
        {
            **gate.HUAYUAN_TREE_PARAMS,
            "num_threads": 1,
            "seed": 42,
        },
        lgb.Dataset(features, label=labels),
        num_boost_round=200,
    )
    assert booster.num_feature() == feature_dim
    assert booster.num_trees() == 200
    return booster.model_to_string(num_iteration=-1)


def _score_from_tree_model(
    round_dir: Path,
    *,
    candidate: str,
    model_path: Path,
) -> pd.DataFrame:
    import lightgbm as lgb

    blocks = {}
    eligibility = {}
    dates = symbols = None
    for path in gate.HUAYUAN_PATH_ORDER:
        directory = (
            round_dir
            / "cache"
            / "postprocess_r4"
            / "long"
            / path
            / "model_year=2018"
            / "seed=42"
            / "calendar_year=2018"
        )
        current_dates = np.load(directory / "dates.npy", allow_pickle=False)
        current_symbols = np.load(directory / "symbols.npy", allow_pickle=False).astype(str)
        if dates is None:
            dates, symbols = current_dates, current_symbols
        else:
            np.testing.assert_array_equal(current_dates, dates)
            np.testing.assert_array_equal(current_symbols, symbols)
        blocks[path] = np.load(directory / "weak.npy", allow_pickle=False)
        eligibility[path] = np.load(
            directory / "path_eligibility.npy",
            allow_pickle=False,
        )
    assert dates is not None and symbols is not None
    domain = gate.TargetDomain(
        dates=dates,
        symbols=symbols,
        path_eligibility=eligibility,
        blocks=blocks,
    )
    mask = domain.candidate_mask(candidate)
    values = np.full(mask.shape, np.nan, dtype=np.float32)
    booster = lgb.Booster(model_file=str(model_path))
    for row in range(len(dates)):
        selected = mask[row]
        features = domain.candidate_features(
            candidate,
            row=row,
            selected=selected,
        )
        values[row, selected] = np.asarray(
            booster.predict(features, num_threads=1),
            dtype=np.float32,
        )
    return pd.DataFrame(
        values,
        index=pd.DatetimeIndex(pd.to_datetime(dates)),
        columns=pd.Index(symbols),
    )


def _stage1(round_dir: Path) -> None:
    checkpoint_root = round_dir / "checkpoints" / "stage1"
    serving_root = round_dir / "results" / "stage1_serving"
    for path_index, path in enumerate(gate.PATHS, start=1):
        variant = gate.VARIANTS[path]
        for year in COMPACT.internal_years:
            checkpoint = checkpoint_root / variant / str(year) / "seed_42.pt"
            checkpoint.parent.mkdir(parents=True, exist_ok=True)
            checkpoint.write_bytes(f"checkpoint-{path}-{year}".encode())
            score = serving_root / variant / str(year) / "seed_42_score.parquet"
            weak = serving_root / variant / str(year) / "seed_42_weak.npz"
            _write_score(
                score,
                _score(f"{year}-01-03", float(path_index)),
            )
            _write_serving_weak(
                weak,
                recipe_path=path,
                variant=variant,
                year=year,
                path_index=path_index,
            )

    formal_root = round_dir / "results" / "stage1_formal"
    formals = []
    for index, variant in enumerate(gate.VARIANTS.values(), start=1):
        path = formal_root / f"formal_{variant}_factor.parquet"
        frame = _score("2018-01-03", float(index))
        _write_score(path, frame)
        formals.append(
            {
                "path": str(path),
                "rows": len(frame),
                "columns": len(frame.columns),
                "sha256": gate._sha256_file(path),
            }
        )
    plan_hashes = {}
    for path in ("daily", "intraday"):
        plan_path = round_dir / "results" / "gpu_benchmark" / LAUNCH_ID / path / "plan.json"
        _write_json(
            plan_path,
            {
                "schema": "aqh.abcm.r4.four_gpu_plan.v2",
                "launch_id": LAUNCH_ID,
                "path": path,
            },
        )
        plan_hashes[path] = gate._sha256_file(plan_path)
    _write_json(
        round_dir / "results" / "stage1_gate.json",
        {
            "schema": "aqh.abcm.r4.stage1_gate.v2",
            "launch_id": LAUNCH_ID,
            "plans": plan_hashes,
            "status": "PASS",
            "checkpoint_count": COMPACT.stage1_checkpoint_count,
            "resume_count": 0,
            "serving_score_count": COMPACT.stage1_checkpoint_count,
            "serving_weak_count": COMPACT.stage1_checkpoint_count,
            "serving_total_count": COMPACT.stage1_serving_count,
            "formal_count": 3,
            "formals": formals,
        },
    )


def _payload_identity(path: str) -> dict:
    unsigned = {
        "identity_schema_version": 2,
        "declared_path": path,
        "declared_pack_variant": f"{path}_r3_pack",
        "arrays": {
            "dates": {
                "dtype": "datetime64[D]",
                "shape": [1],
                "sha256": "1" * 64,
            },
            "close_adj": {
                "dtype": "float32",
                "shape": [1, 1],
                "sha256": "2" * 64,
            },
        },
        "provenance": {"code_sha256": {"train_r2.py": "3" * 64}},
        "pack_file_sha256": "4" * 64,
        "pack_file_size": 1024,
    }
    return {**unsigned, "identity_sha256": gate._canonical_json_sha256(unsigned)}


def _pack_identity(path: str, *, target: bool) -> dict:
    hashes = {
        "dates_sha256": "5" * 64,
        "symbols_sha256": "6" * 64,
        "close_adj_sha256": "7" * 64,
        "feature_eligibility_sha256": "8" * 64,
        "feat_day_available_sha256": "9" * 64,
        "base_train_mask_sha256": "a" * 64,
    }
    return {
        "path": path,
        "runtime_variant": gate.VARIANTS[path] if target else f"{path}_r3_runtime",
        "pack_variant": f"{path}_r3_pack",
        "pack_path": f"/lakebase/panyue/aqh-data/cache/{path}_r3.pt",
        **hashes,
        "payload_identity": _payload_identity(path),
    }


def _labels(
    round_dir: Path,
    postprocess_sha: str,
    *,
    legacy_attestation: bool = False,
) -> str:
    research = round_dir.parents[1]
    source_root = research / "rounds" / "r3" / "cache" / "postprocess_r3" / "labels" / "knn240_fwd10"
    label_dates = [f"{year}-{month:02d}-03" for year in range(2007, 2018) for month in range(1, 13)] + ["2018-01-03"]
    server = np.asarray(
        [[1.0 + index * 0.001, 2.0 + index * 0.001] for index in range(len(label_dates))],
        dtype=np.float32,
    )
    arrays = {
        "dates": np.asarray(label_dates, dtype="datetime64[D]"),
        "symbols": np.asarray(["000001.XSHE", "000002.XSHE"]),
        "server_y_neu": server,
        "huayuan_y_neu": np.tile(
            np.asarray([[-0.70710677, 0.70710677]], dtype=np.float32),
            (len(label_dates), 1),
        ),
        "feature_union": np.ones((len(label_dates), 2), dtype=bool),
    }
    for key, value in arrays.items():
        _write_npy(source_root / f"{key}.npy", value)
    source_identity = {path: _pack_identity(path, target=False) for path in gate.PATHS}
    target_identity = {path: _pack_identity(path, target=True) for path in gate.PATHS}
    source_manifest = {
        "schema_version": 1,
        "kind": "knn240_fwd10_numeric_labels",
        "round": "r3",
        "backend": "numpy",
        "device": "cpu",
        "close_source": "pack",
        "corr_window": 240,
        "top_k": 30,
        "axes": {
            "shape": [len(label_dates), 2],
            "dates_sha256": gate._sha256_array(arrays["dates"]),
            "symbols_sha256": gate._sha256_array(arrays["symbols"]),
        },
        "arrays": {key: {"sha256": gate._sha256_file(source_root / f"{key}.npy")} for key in arrays},
        "sample_counts": {
            "server_finite": int(np.isfinite(server).sum()),
            "huayuan_finite": len(label_dates) * 2,
        },
        "semantics": {"prediction_mask": "feature-only"},
    }
    if not legacy_attestation:
        source_manifest["pack_identity"] = source_identity
    source_manifest_path = source_root / "manifest.json"
    _write_json(source_manifest_path, source_manifest)
    verification = None
    verification_sha = None
    identity_source = "source_manifest_inline"
    if legacy_attestation:
        identity_source = "r4_reference_deterministic_recompute"
        verification = {
            "schema_version": 1,
            "kind": "knn240_label_pack_identity_reference_attestation",
            "source_round": "r3",
            "source_manifest_sha256": gate._sha256_file(source_manifest_path),
            "source_arrays": source_manifest["arrays"],
            "pack_identity": source_identity,
            "verification": ("deterministic recompute; exact equality for all five arrays"),
            "verification_backend": "numpy",
            "verification_device": "cpu",
            "created_by_postprocess_code_sha256": postprocess_sha,
            "storage_policy": "R4 reference namespace only; R3 source read-only",
        }
        verification_sha = gate._canonical_json_sha256(verification)
    reference = {
        "schema_version": 1,
        "kind": "knn240_fwd10_numeric_labels_reference",
        "round": "r4",
        "source_round": "r3",
        "source_manifest_path": str(source_manifest_path),
        "source_manifest_sha256": gate._sha256_file(source_manifest_path),
        "source_arrays": source_manifest["arrays"],
        "reuse_policy": "read-only; exact R4/R3 pack identity",
        "source_label_pack_identity": source_identity,
        "source_label_pack_identity_source": identity_source,
        "source_label_pack_identity_verification": verification,
        "source_label_pack_identity_verification_sha256": verification_sha,
        "pack_identity": {
            "target": target_identity,
            "source": source_identity,
        },
        "axes": source_manifest["axes"],
        "sample_counts": source_manifest["sample_counts"],
        "semantics": source_manifest["semantics"],
        "corr_window": 240,
        "top_k": 30,
        "head_dims": gate.HEAD_DIMS,
        "postprocess_code_sha256": postprocess_sha,
    }
    reference_path = round_dir / "cache" / "postprocess_r4" / "labels" / "knn240_fwd10" / "manifest.json"
    _write_json(reference_path, reference)
    return gate._canonical_json_sha256(reference)


def _stage1_consolidation(round_dir: Path, postprocess_sha: str) -> None:
    root = round_dir / "results" / "stage2_huayuan" / "stage1"
    serving_root = round_dir / "results" / "stage1_serving"
    formal_root = round_dir / "results" / "stage1_formal"
    outputs = {}
    for path in gate.PATHS:
        variant = gate.VARIANTS[path]
        source_paths = {
            serving_root / variant / str(year) / f"seed_42_{suffix}"
            for year in COMPACT.internal_years
            for suffix in ("score.parquet", "weak.npz")
        }
        seed_score = pd.concat(
            [
                pd.read_parquet(serving_root / variant / str(year) / "seed_42_score.parquet")
                for year in COMPACT.formal_years
            ]
        ).sort_index()
        seed_path = root / path / "seed_42_score.parquet"
        ensemble_path = root / path / "path_ensemble_score.parquet"
        _write_score(seed_path, seed_score)
        _write_score(ensemble_path, seed_score)
        outputs[path] = {
            "seeds": {
                "42": {
                    "path": str(seed_path),
                    "sha256": gate._sha256_file(seed_path),
                    "shape": list(seed_score.shape),
                    "axis_sha256": gate._canonical_json_sha256(
                        {
                            "dates": gate._sha256_array(seed_score.index.to_numpy()),
                            "symbols": gate._sha256_array(seed_score.columns.to_numpy()),
                        }
                    ),
                    "finite": int(np.isfinite(seed_score.to_numpy()).sum()),
                }
            },
            "ensemble": {
                "path": str(ensemble_path),
                "sha256": gate._sha256_file(ensemble_path),
                "shape": list(seed_score.shape),
                "finite": int(np.isfinite(seed_score.to_numpy()).sum()),
            },
            "source_sha256": {str(source): gate._sha256_file(source) for source in source_paths},
            "variant": variant,
            "head_dims": gate.HEAD_DIMS[path],
            "pack_code_sha256": {
                "train_r2.py": "b" * 64,
                "factor_r2.py": "c" * 64,
            },
        }
        pd.testing.assert_frame_equal(
            seed_score,
            pd.read_parquet(formal_root / f"formal_{variant}_factor.parquet"),
            check_exact=True,
        )
    _write_json(
        root / "manifest.json",
        {
            "schema_version": 1,
            "round": "r4",
            "verified_years": list(COMPACT.internal_years),
            "formal_years": list(COMPACT.formal_years),
            "paths": list(gate.PATHS),
            "seeds": list(COMPACT.seeds),
            "outputs": outputs,
            "head_dims": gate.HEAD_DIMS,
            "postprocess_code_sha256": postprocess_sha,
            "semantic": {
                "input": ("150 masked serving pairs (3 paths x 5 seeds x 10 internal years)"),
                "output": ("15 formal full-period scores + 3 arithmetic path ensembles"),
                "formal_boundary": ("2018-01-01 onward; 2017 verified but never published"),
                "aggregation": "arithmetic mean; no zscore",
            },
        },
    )


def _long_chunks(
    round_dir: Path,
    postprocess_sha: str,
) -> dict[tuple[str, int, int, int], dict]:
    manifests = {}
    for path_index, path in enumerate(gate.PATHS, start=1):
        variant = gate.VARIANTS[path]
        for model_year in COMPACT.internal_years:
            checkpoint = round_dir / "checkpoints" / "stage1" / variant / str(model_year) / "seed_42.pt"
            for calendar_year in range(model_year - 11, model_year + 1):
                directory = (
                    round_dir
                    / "cache"
                    / "postprocess_r4"
                    / "long"
                    / path
                    / f"model_year={model_year}"
                    / "seed=42"
                    / f"calendar_year={calendar_year}"
                )
                date_values = [f"{calendar_year}-01-03"]
                if model_year == 2018 and calendar_year < 2018:
                    date_values = [f"{calendar_year}-{month:02d}-03" for month in range(1, 13)]
                dates = np.asarray(date_values, dtype="datetime64[D]")
                symbols = np.asarray(["000001.XSHE", "000002.XSHE"])
                weak = np.full(
                    (len(dates), len(symbols), 16),
                    0.25,
                    dtype=np.float32,
                )
                if calendar_year == model_year:
                    weak = _serving_weak(path_index)
                path_mask = np.ones((len(dates), len(symbols)), dtype=bool)
                day_mask = np.ones((len(dates), len(symbols)), dtype=bool)
                values = {
                    "weak": weak,
                    "dates": dates,
                    "symbols": symbols,
                    "path_eligibility": path_mask,
                    "day_base_eligibility": day_mask,
                }
                for key, value in values.items():
                    _write_npy(directory / gate.LONG_FILES[key], value)
                serving_reference = None
                if calendar_year == model_year:
                    serving_reference = gate._sha256_file(
                        round_dir / "results" / "stage1_serving" / variant / str(model_year) / "seed_42_weak.npz"
                    )
                manifest = {
                    "schema_version": 1,
                    "kind": "abcm_r4_long_raw_weak_calendar_chunk",
                    "tree_variants": [
                        "huayuan_short_ensemble",
                        "huayuan_long_ensemble",
                    ],
                    "round": "r4",
                    "path": path,
                    "variant": variant,
                    "model_year": model_year,
                    "seed": 42,
                    "calendar_year": calendar_year,
                    "infer_start": f"{model_year - 11}-01-01",
                    "infer_end": f"{model_year}-12-31",
                    "checkpoint_sha256": gate._sha256_file(checkpoint),
                    "serving_reference_sha256": serving_reference,
                    "code_sha256": {"train_r2.py": "d" * 64},
                    "postprocess_code_sha256": postprocess_sha,
                    "raw_unmasked": True,
                    "alpha_dim": 8,
                    "risk_dim": 8,
                    "weak_dim": 16,
                    "shape": [len(dates), len(symbols), 16],
                    "dates_sha256": gate._sha256_array(dates),
                    "symbols_sha256": gate._sha256_array(symbols),
                    "path_eligibility_sha256": gate._sha256_array(path_mask),
                    "day_base_eligibility_sha256": gate._sha256_array(day_mask),
                    "prediction_mask_policy": ("feature-only; numerical labels forbidden"),
                    "files": {
                        key: {
                            "name": name,
                            "sha256": gate._sha256_file(directory / name),
                        }
                        for key, name in gate.LONG_FILES.items()
                    },
                }
                _write_json(directory / "manifest.json", manifest)
                manifests[(path, model_year, 42, calendar_year)] = manifest
    return manifests


def _tree_semantics(mode: str, candidate: str) -> dict:
    common = {
        "path_order": list(gate.HUAYUAN_PATH_ORDER),
        "missing_paths": "outer union; ineligible path block filled with 0",
        "embargo": ("train date <= valid_dates[-12] inclusive; actual final 11 dates dropped"),
        "embargo_cutoff": "2017-01-03",
        "tree_params": {
            **gate.HUAYUAN_TREE_PARAMS,
            "seed": 42,
            "num_boost_round": 200,
        },
        "per_path_diagnostic": None if candidate == "combined" else candidate,
    }
    if mode == "huayuan_long_ensemble":
        return {
            **common,
            "seed_order": "one LONG tree per seed; aggregation deferred",
            "checkpoint_history": "checkpoint Y=2018 re-infers [Y-11,Y]",
            "label": ("KNN240 peer-neutral then daily cs-zscore ddof=1 on candidate feature rows"),
        }
    return {
        **common,
        "embargo": ("train date <= valid_dates[-12] inclusive; actual final 11 valid dates dropped"),
        "seed_order": ("one SHORT tree per seed and target month; five-seed aggregation deferred"),
        "checkpoint_history": ("checkpoint Y=2018 LONG chunks reused; no additional neural inference"),
        "training_window": "previous 12 calendar months; target month excluded",
        "window_start": "2017-01-01",
        "window_end_exclusive": "2018-01-01",
        "label": ("KNN240 peer-neutral then candidate-internal daily cs-zscore ddof=1"),
    }


def _write_tree(
    directory: Path,
    *,
    round_dir: Path,
    mode: str,
    candidate: str,
    input_ids: list[str],
    label_sha: str,
    postprocess_sha: str,
) -> tuple[dict, pd.DataFrame]:
    score_path = directory / "score.parquet"
    model_path = directory / "model.txt"
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_text(
        _model_text(gate._feature_dim(candidate)),
        encoding="utf-8",
    )
    frame = _score_from_tree_model(
        round_dir,
        candidate=candidate,
        model_path=model_path,
    )
    _write_score(score_path, frame)
    manifest = {
        "schema_version": 1,
        "mode": mode,
        "candidate": candidate,
        "target_year": 2018,
        "seed": 42,
        "feature_dim": gate._feature_dim(candidate),
        "sample_count": 242 if mode == "huayuan_long_ensemble" else 2,
        "score_shape": list(frame.shape),
        "input_manifest_sha256": sorted(input_ids),
        "label_manifest_sha256": label_sha,
        "prediction_mask": "feature-only; numerical label never joined",
        "semantics": _tree_semantics(mode, candidate),
        "postprocess_code_sha256": postprocess_sha,
        "round": "r4",
        "head_dims": gate.HEAD_DIMS,
        "score_sha256": gate._sha256_file(score_path),
        "model_sha256": gate._sha256_file(model_path),
    }
    if mode == "huayuan_short_ensemble":
        manifest["target_month"] = "2018-01"
    _write_json(directory / "manifest.json", manifest)
    return manifest, frame


def _long_results(
    round_dir: Path,
    long_manifests: dict,
    label_sha: str,
    postprocess_sha: str,
) -> None:
    root = round_dir / "results" / "stage2_huayuan" / "huayuan_long_ensemble"
    for candidate in gate.CANDIDATES:
        tree_dir = root / candidate / "per_seed" / "seed=42" / "year=2018"
        input_ids = gate._input_manifest_ids(
            long_manifests,
            model_year=2018,
            seed=42,
            calendar_years=range(2007, 2019),
        )
        tree_manifest, frame = _write_tree(
            tree_dir,
            round_dir=round_dir,
            mode="huayuan_long_ensemble",
            candidate=candidate,
            input_ids=input_ids,
            label_sha=label_sha,
            postprocess_sha=postprocess_sha,
        )
        year_dir = root / candidate / "year=2018"
        year_score = year_dir / "score.parquet"
        _write_score(year_score, frame)
        _write_json(
            year_dir / "manifest.json",
            {
                "schema_version": 1,
                "round": "r4",
                "mode": "huayuan_long_ensemble",
                "candidate": candidate,
                "target_year": 2018,
                "seeds": [42],
                "aggregation": "arithmetic mean of five per-seed trees; no zscore",
                "feature_dim": gate._feature_dim(candidate),
                "head_dims": gate.HEAD_DIMS,
                "label_manifest_sha256": label_sha,
                "tree_manifest_sha256": {
                    "42": gate._canonical_json_sha256(tree_manifest),
                },
                "score_sha256": gate._sha256_file(year_score),
                "shape": list(frame.shape),
                "postprocess_code_sha256": postprocess_sha,
            },
        )
        formal_path = root / candidate / "formal_score.parquet"
        _write_score(formal_path, frame)
        inputs = {
            str(path): gate._sha256_file(path) for path in (tree_dir / "score.parquet", tree_dir / "manifest.json")
        }
        _write_json(
            root / candidate / "manifest.json",
            {
                "schema_version": 1,
                "mode": "huayuan_long_ensemble",
                "round": "r4",
                "candidate": candidate,
                "years": [2018],
                "seeds": [42],
                "aggregation": ("arithmetic mean of five per-seed tree predictions; no zscore"),
                "path_order": list(gate.HUAYUAN_PATH_ORDER),
                "feature_dim": gate._feature_dim(candidate),
                "head_dims": gate.HEAD_DIMS,
                "label_manifest_sha256": label_sha,
                "formal_boundary": "2018 onward",
                "inputs_sha256": inputs,
                "formal_score_sha256": gate._sha256_file(formal_path),
                "shape": list(frame.shape),
                "postprocess_code_sha256": postprocess_sha,
            },
        )


def _short_results(
    round_dir: Path,
    long_manifests: dict,
    label_sha: str,
    postprocess_sha: str,
) -> None:
    root = round_dir / "results" / "stage2_huayuan" / "huayuan_short_ensemble"
    input_ids = gate._input_manifest_ids(
        long_manifests,
        model_year=2018,
        seed=42,
        calendar_years=(2017, 2018),
    )
    _write_json(
        root / "_schedules" / "seed=42" / "year=2018" / "manifest.json",
        {
            "schema_version": 1,
            "round": "r4",
            "mode": "huayuan_short_ensemble",
            "seed": 42,
            "target_year": 2018,
            "target_months": ["2018-01"],
            "long_input_manifest_sha256": input_ids,
            "head_dims": gate.HEAD_DIMS,
            "postprocess_code_sha256": postprocess_sha,
        },
    )
    for candidate in gate.CANDIDATES:
        tree_dir = root / candidate / "per_seed" / "seed=42" / "year=2018" / "month=2018-01"
        tree_manifest, frame = _write_tree(
            tree_dir,
            round_dir=round_dir,
            mode="huayuan_short_ensemble",
            candidate=candidate,
            input_ids=input_ids,
            label_sha=label_sha,
            postprocess_sha=postprocess_sha,
        )
        aggregate_dir = root / candidate / "year=2018" / "month=2018-01"
        score_path = aggregate_dir / "score.parquet"
        _write_score(score_path, frame)
        month_inputs = {
            str(path): gate._sha256_file(path) for path in (tree_dir / "score.parquet", tree_dir / "manifest.json")
        }
        _write_json(
            aggregate_dir / "manifest.json",
            {
                "schema_version": 1,
                "round": "r4",
                "mode": "huayuan_short_ensemble",
                "candidate": candidate,
                "target_month": "2018-01",
                "seeds": [42],
                "aggregation": "arithmetic mean of five seed trees; no zscore",
                "head_dims": gate.HEAD_DIMS,
                "feature_dim": gate._feature_dim(candidate),
                "label_manifest_sha256": label_sha,
                "tree_manifest_sha256": {
                    "42": gate._canonical_json_sha256(tree_manifest),
                },
                "inputs_sha256": month_inputs,
                "score_sha256": gate._sha256_file(score_path),
                "shape": list(frame.shape),
                "postprocess_code_sha256": postprocess_sha,
            },
        )
        formal_path = root / candidate / "formal_score.parquet"
        _write_score(formal_path, frame)
        _write_json(
            root / candidate / "manifest.json",
            {
                "schema_version": 1,
                "round": "r4",
                "mode": "huayuan_short_ensemble",
                "candidate": candidate,
                "years": [2018],
                "months": ["2018-01"],
                "seeds": [42],
                "aggregation": (
                    "independent monthly SHORT trees; arithmetic mean of five "
                    "seed predictions; no LONG/SHORT mixing; no zscore"
                ),
                "path_order": list(gate.HUAYUAN_PATH_ORDER),
                "head_dims": gate.HEAD_DIMS,
                "feature_dim": gate._feature_dim(candidate),
                "label_manifest_sha256": label_sha,
                "formal_boundary": "2018 onward",
                "inputs_sha256": month_inputs,
                "formal_score_sha256": gate._sha256_file(formal_path),
                "shape": list(frame.shape),
                "postprocess_code_sha256": postprocess_sha,
            },
        )


def _valid_fixture(
    tmp_path: Path,
    *,
    legacy_attestation: bool = False,
) -> Path:
    research = tmp_path / "abcm_research"
    round_dir = research / "rounds" / "r4"
    postprocess = research / "exploration" / "postprocess_r3.py"
    postprocess.parent.mkdir(parents=True)
    postprocess.write_text("# immutable synthetic postprocess\n", encoding="utf-8")
    postprocess_sha = gate._sha256_file(postprocess)
    _stage1(round_dir)
    for name, value in (
        ("run_r4_postprocess_h20.launch_id", LAUNCH_ID),
        ("run_r4_postprocess_ecs.launch_id", LAUNCH_ID),
        ("run_r4_postprocess_h20.exitcode", "0"),
    ):
        marker = round_dir / name
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(f"{value}\n", encoding="utf-8")
    _stage1_consolidation(round_dir, postprocess_sha)
    label_sha = _labels(
        round_dir,
        postprocess_sha,
        legacy_attestation=legacy_attestation,
    )
    long_manifests = _long_chunks(round_dir, postprocess_sha)
    _long_results(round_dir, long_manifests, label_sha, postprocess_sha)
    _short_results(round_dir, long_manifests, label_sha, postprocess_sha)
    return round_dir


def _refresh_serving_references(
    round_dir: Path,
    *,
    recipe_path: str,
    year: int,
    suffix: str,
) -> Path:
    variant = gate.VARIANTS[recipe_path]
    serving_path = round_dir / "results" / "stage1_serving" / variant / str(year) / f"seed_42_{suffix}"
    stage1_manifest_path = round_dir / "results" / "stage2_huayuan" / "stage1" / "manifest.json"
    stage1_manifest = json.loads(stage1_manifest_path.read_text(encoding="utf-8"))
    stage1_manifest["outputs"][recipe_path]["source_sha256"][str(serving_path)] = gate._sha256_file(serving_path)
    _write_json(stage1_manifest_path, stage1_manifest)
    if suffix == "weak.npz":
        target_manifest_path = (
            round_dir
            / "cache"
            / "postprocess_r4"
            / "long"
            / recipe_path
            / f"model_year={year}"
            / "seed=42"
            / f"calendar_year={year}"
            / "manifest.json"
        )
        target_manifest = json.loads(target_manifest_path.read_text(encoding="utf-8"))
        target_manifest["serving_reference_sha256"] = gate._sha256_file(serving_path)
        _write_json(target_manifest_path, target_manifest)
    return serving_path


def test_formal_contract_encodes_all_required_exact_counts():
    contract = gate.FORMAL_CONTRACT
    assert contract.stage1_checkpoint_count == 150
    assert contract.stage1_serving_count == 300
    assert contract.long_raw_count == 1800
    assert contract.long_target_count == 150
    assert contract.long_tree_count == 180
    assert contract.long_aggregate_count == 36
    assert contract.short_schedule_count == 45


@pytest.mark.parametrize("valid_count", [0, 1, 11])
def test_gate_long_embargo_rejects_fewer_than_12_valid_dates(valid_count):
    valid_dates = pd.bdate_range("2025-01-01", periods=valid_count)
    with pytest.raises(gate.GateError, match="有效截面不足12.*valid_dates\\[-12\\]"):
        gate._literal_minus_12_cutoff(valid_dates, context="LONG semantic replay test")


@pytest.mark.parametrize(
    ("valid_count", "expected_position"),
    [(12, 0), (20, 8)],
)
def test_gate_long_embargo_preserves_literal_minus12_boundary(
    valid_count,
    expected_position,
):
    valid_dates = pd.bdate_range("2025-01-01", periods=valid_count)
    assert gate._literal_minus_12_cutoff(
        valid_dates,
        context="LONG semantic replay test",
    ) == pd.Timestamp(valid_dates[expected_position])


def test_compact_gate_passes_and_only_combined_are_formal_candidates(tmp_path: Path):
    result = gate.validate_r4_stage2(_valid_fixture(tmp_path), contract=COMPACT)
    assert result["status"] == "PASS"
    assert result["counts"] == {
        "stage1_consolidated_seed_scores": 3,
        "stage1_path_ensembles": 3,
        "stage1_consolidation_manifests": 1,
        "stage1_serving_pairs_revalidated": 6,
        "long_raw_chunk_manifests": 72,
        "long_target_year_manifests": 6,
        "long_per_seed_tree_manifests": 4,
        "long_year_aggregate_manifests": 4,
        "long_formals": 4,
        "short_schedules": 1,
        "short_months": 1,
        "short_per_seed_tree_manifests": 4,
        "short_month_aggregate_manifests": 4,
        "short_formals": 4,
        "top_level_candidate_manifests": 8,
        "top_level_formal_scores": 8,
    }
    assert {(item["mode"], item["candidate"]) for item in result["formal_candidates"]} == {
        ("huayuan_short_ensemble", "combined"),
        ("huayuan_long_ensemble", "combined"),
    }
    assert len(result["diagnostic_formals"]) == 6


def test_gate_rejects_server_single_tree_mode(tmp_path: Path):
    round_dir = _valid_fixture(tmp_path)
    (round_dir / "results" / "stage2_huayuan" / "server_single_tree").mkdir()
    with pytest.raises(gate.GateError, match="mode exact-set"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_stage1_launch_identity_drift(tmp_path: Path):
    round_dir = _valid_fixture(tmp_path)
    gate_path = round_dir / "results" / "stage1_gate.json"
    payload = json.loads(gate_path.read_text(encoding="utf-8"))
    payload["launch_id"] = "other-launch-20260721"
    _write_json(gate_path, payload)
    with pytest.raises(gate.GateError, match="launch_id"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_stage1_plan_sha_drift(tmp_path: Path):
    round_dir = _valid_fixture(tmp_path)
    plan_path = round_dir / "results" / "gpu_benchmark" / LAUNCH_ID / "daily" / "plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["tampered"] = True
    _write_json(plan_path, plan)
    with pytest.raises(gate.GateError, match="plan SHA"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_tree_score_sha_drift(tmp_path: Path):
    round_dir = _valid_fixture(tmp_path)
    score = (
        round_dir
        / "results"
        / "stage2_huayuan"
        / "huayuan_long_ensemble"
        / "combined"
        / "per_seed"
        / "seed=42"
        / "year=2018"
        / "score.parquet"
    )
    score.write_bytes(score.read_bytes() + b"tamper")
    with pytest.raises(gate.GateError, match="tree score SHA"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


@pytest.mark.parametrize(
    ("mode", "replacement", "match"),
    [
        (
            "huayuan_long_ensemble",
            "arithmetic mean of five per-seed tree predictions; zscore",
            "aggregation",
        ),
        (
            "huayuan_short_ensemble",
            ("independent monthly SHORT trees; arithmetic mean of five seed predictions; mixed with LONG; no zscore"),
            "aggregation",
        ),
    ],
)
def test_gate_rejects_zscore_or_long_short_mixing(
    tmp_path: Path,
    mode: str,
    replacement: str,
    match: str,
):
    round_dir = _valid_fixture(tmp_path)
    manifest_path = round_dir / "results" / "stage2_huayuan" / mode / "combined" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["aggregation"] = replacement
    _write_json(manifest_path, manifest)
    with pytest.raises(gate.GateError, match=match):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_combined_feature_width_drift(tmp_path: Path):
    round_dir = _valid_fixture(tmp_path)
    manifest_path = round_dir / "results" / "stage2_huayuan" / "huayuan_long_ensemble" / "combined" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["feature_dim"] = 16
    _write_json(manifest_path, manifest)
    with pytest.raises(gate.GateError, match="feature_dim"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_missing_stage1_consolidation_file(tmp_path: Path):
    round_dir = _valid_fixture(tmp_path)
    (round_dir / "results" / "stage2_huayuan" / "stage1" / "weekly" / "seed_42_score.parquet").unlink()
    with pytest.raises(gate.GateError, match="Stage1 consolidation"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_tree_finite_mask_not_bound_to_target_chunk(
    tmp_path: Path,
):
    round_dir = _valid_fixture(tmp_path)
    directory = (
        round_dir
        / "results"
        / "stage2_huayuan"
        / "huayuan_long_ensemble"
        / "combined"
        / "per_seed"
        / "seed=42"
        / "year=2018"
    )
    score_path = directory / "score.parquet"
    _write_score(score_path, _score("2018-01-03", np.nan))
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["score_sha256"] = gate._sha256_file(score_path)
    _write_json(manifest_path, manifest)
    with pytest.raises(gate.GateError, match="finite mask"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_tree_model_feature_identity_drift(tmp_path: Path):
    round_dir = _valid_fixture(tmp_path)
    directory = (
        round_dir
        / "results"
        / "stage2_huayuan"
        / "huayuan_long_ensemble"
        / "combined"
        / "per_seed"
        / "seed=42"
        / "year=2018"
    )
    model_path = directory / "model.txt"
    model_path.write_text(_model_text(16), encoding="utf-8")
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["model_sha256"] = gate._sha256_file(model_path)
    _write_json(manifest_path, manifest)
    with pytest.raises(gate.GateError, match="feature/tree identity"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


@pytest.mark.parametrize(
    ("source", "replacement"),
    [
        ("[num_leaves: 200]", "[num_leaves: 7]"),
        ("[max_depth: -1]", "[max_depth: 2]"),
        ("[lambda_l2: 0]", "[lambda_l2: 123]"),
        ("[extra_trees: 0]", "[extra_trees: 1]"),
        ("[use_quantized_grad: 0]", "[use_quantized_grad: 1]"),
    ],
)
def test_gate_rejects_tree_model_parameter_identity_drift(
    tmp_path: Path,
    source: str,
    replacement: str,
):
    round_dir = _valid_fixture(tmp_path)
    directory = (
        round_dir
        / "results"
        / "stage2_huayuan"
        / "huayuan_long_ensemble"
        / "combined"
        / "per_seed"
        / "seed=42"
        / "year=2018"
    )
    model_path = directory / "model.txt"
    original = model_path.read_text(encoding="utf-8")
    tampered = original.replace(source, replacement)
    assert tampered != original
    model_path.write_text(tampered, encoding="utf-8")
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["model_sha256"] = gate._sha256_file(model_path)
    _write_json(manifest_path, manifest)
    with pytest.raises(gate.GateError, match="model parameter identity"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_tree_training_sample_replay_drift(tmp_path: Path):
    round_dir = _valid_fixture(tmp_path)
    manifest_path = (
        round_dir
        / "results"
        / "stage2_huayuan"
        / "huayuan_long_ensemble"
        / "combined"
        / "per_seed"
        / "seed=42"
        / "year=2018"
        / "manifest.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["sample_count"] += 1
    _write_json(manifest_path, manifest)
    with pytest.raises(gate.GateError, match="sample_count"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_nonfinite_raw_unmasked_weak(tmp_path: Path):
    round_dir = _valid_fixture(tmp_path)
    directory = (
        round_dir / "cache" / "postprocess_r4" / "long" / "daily" / "model_year=2018" / "seed=42" / "calendar_year=2018"
    )
    weak_path = directory / "weak.npy"
    weak = np.load(weak_path, allow_pickle=False).copy()
    weak[0, 0, 0] = np.nan
    _write_npy(weak_path, weak)
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["weak"]["sha256"] = gate._sha256_file(weak_path)
    _write_json(manifest_path, manifest)
    with pytest.raises(gate.GateError, match="raw-unmasked weak"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_serving_weak_numeric_drift_from_target_long(
    tmp_path: Path,
):
    round_dir = _valid_fixture(tmp_path)
    weak_path = round_dir / "results" / "stage1_serving" / gate.VARIANTS["daily"] / "2018" / "seed_42_weak.npz"
    with np.load(weak_path, allow_pickle=False) as archive:
        arrays = {key: np.asarray(archive[key]) for key in archive.files}
    arrays["weak"] = arrays["weak"].copy()
    arrays["weak"][0, 0, 15] += np.float32(1.0)
    with weak_path.open("wb") as handle:
        np.savez_compressed(handle, **arrays)
    _refresh_serving_references(
        round_dir,
        recipe_path="daily",
        year=2018,
        suffix="weak.npz",
    )
    with pytest.raises(gate.GateError, match="target LONG 数值对拍失败"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_serving_parity_rule_tiers_by_serving_device():
    relaxed = (1e-2, 5e-2, 1e-6, 0.25)
    strict = (1e-6, 1e-6, 0.0, None)
    # daily/intraday: serving 在 RTX 的年份放宽, 在 H20 的年份严格
    for year in (2017, 2018, 2021, 2022, 2025, 2026):
        assert gate._serving_parity_rule("daily", year) == relaxed
        assert gate._serving_parity_rule("intraday", year) == relaxed
    for year in (2019, 2020, 2023, 2024):
        assert gate._serving_parity_rule("daily", year) == strict
        assert gate._serving_parity_rule("intraday", year) == strict
    # weekly serving 与 LONG 同在 H20, 全部严格
    for year in range(2017, 2027):
        assert gate._serving_parity_rule("weekly", year) == strict


def test_assert_serving_parity_hybrid_rule():
    desired = np.linspace(-1.5, 1.5, 2_000_000)
    rule = (1e-2, 5e-2, 1e-6, 0.25)
    # 主体小扰动 + 2 点离群 ≤0.25: 通过 (实测形态 2/20M ≈ 1e-7)
    actual = desired + 1e-3
    actual[0] += 0.149
    actual[1] += 0.07
    gate._assert_serving_parity(actual, desired, rule)
    # 离群超过 0.25: 拒绝
    actual_bad = desired + 1e-3
    actual_bad[0] += 0.3
    with pytest.raises(AssertionError, match="不一致"):
        gate._assert_serving_parity(actual_bad, desired, rule)
    # 分布整体偏移 (实现 bug 形态): 违规比例远超 1e-6, 拒绝
    with pytest.raises(AssertionError, match="不一致"):
        gate._assert_serving_parity(desired + 0.06, desired, rule)
    # 严格档不允许任何离群
    with pytest.raises(AssertionError, match="不一致"):
        gate._assert_serving_parity(
            desired + 1e-5, desired, (1e-6, 1e-6, 0.0, None))


def _rewrite_serving_weak_risk_dims(
    round_dir: Path, recipe_path: str, year: int, delta: float,
) -> None:
    """对 serving weak 风险头 (dims 8..15) 整体加 delta; score 取 alpha 头均值, 不受影响。"""
    variant = gate.VARIANTS[recipe_path]
    weak_path = round_dir / "results" / "stage1_serving" / variant / str(year) / "seed_42_weak.npz"
    with np.load(weak_path, allow_pickle=False) as archive:
        arrays = {key: np.asarray(archive[key]) for key in archive.files}
    weak = arrays["weak"].copy()
    weak[..., 8:] += np.float32(delta)
    arrays["weak"] = weak
    with weak_path.open("wb") as handle:
        np.savez_compressed(handle, **arrays)
    _refresh_serving_references(
        round_dir,
        recipe_path=recipe_path,
        year=year,
        suffix="weak.npz",
    )
    # serving_reference_sha256 落在 target chunk manifest 内, 须沿哈希链重钉 stage2 派生引用
    _repin_stage2_after_chunk_mutation(round_dir, year)


def test_gate_v3_tolerates_cross_device_noise_for_rtx_served_year(tmp_path: Path):
    # 用户批准的跨设备分档: RTX serving 年份 (2018) 主体 1e-2/5e-2 内容忍硬件尾噪
    round_dir = _valid_fixture(tmp_path)
    _rewrite_serving_weak_risk_dims(round_dir, "daily", 2018, 1e-3)
    result = gate.validate_r4_stage2(round_dir, contract=COMPACT)
    assert result["schema"] == "aqh.abcm.r4.stage2_gate.v3"


def test_gate_v3_rejects_distribution_shift_for_rtx_served_year(tmp_path: Path):
    # 混合判据仍抓实现 bug 形态: 整体偏移 0.1 超主体容差 → 违规比例 0.5 ≫ 1e-6
    round_dir = _valid_fixture(tmp_path)
    _rewrite_serving_weak_risk_dims(round_dir, "daily", 2018, 0.1)
    with pytest.raises(gate.GateError, match="target LONG 数值对拍失败"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_serving_score_numeric_drift_from_weak(
    tmp_path: Path,
):
    round_dir = _valid_fixture(tmp_path)
    score_path = round_dir / "results" / "stage1_serving" / gate.VARIANTS["weekly"] / "2017" / "seed_42_score.parquet"
    score = pd.read_parquet(score_path) + np.float32(0.25)
    _write_score(score_path, score)
    _refresh_serving_references(
        round_dir,
        recipe_path="weekly",
        year=2017,
        suffix="score.parquet",
    )
    with pytest.raises(gate.GateError, match="target LONG 数值对拍失败"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_unreadable_serving_weak_even_with_refreshed_hashes(
    tmp_path: Path,
):
    round_dir = _valid_fixture(tmp_path)
    weak_path = round_dir / "results" / "stage1_serving" / gate.VARIANTS["intraday"] / "2017" / "seed_42_weak.npz"
    weak_path.write_bytes(b"not-a-numpy-archive")
    _refresh_serving_references(
        round_dir,
        recipe_path="intraday",
        year=2017,
        suffix="weak.npz",
    )
    with pytest.raises(gate.GateError, match="serving weak 不可读"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_unexpected_committed_tree_artifact(tmp_path: Path):
    round_dir = _valid_fixture(tmp_path)
    orphan = round_dir / "results" / "stage2_huayuan" / "huayuan_long_ensemble" / "combined" / "orphan_score.parquet"
    _write_score(orphan, _score("2018-01-03", 1.0))
    with pytest.raises(gate.GateError, match="LONG result"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_rejects_target_source_pack_payload_drift(tmp_path: Path):
    round_dir = _valid_fixture(tmp_path)
    reference_path = round_dir / "cache" / "postprocess_r4" / "labels" / "knn240_fwd10" / "manifest.json"
    reference = json.loads(reference_path.read_text(encoding="utf-8"))
    payload = reference["pack_identity"]["target"]["weekly"]["payload_identity"]
    payload["pack_file_sha256"] = "f" * 64
    unsigned = {key: value for key, value in payload.items() if key != "identity_sha256"}
    payload["identity_sha256"] = gate._canonical_json_sha256(unsigned)
    _write_json(reference_path, reference)
    with pytest.raises(gate.GateError, match="完整 payload identity"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_gate_accepts_legacy_identity_only_with_r4_attestation(tmp_path: Path):
    result = gate.validate_r4_stage2(
        _valid_fixture(tmp_path, legacy_attestation=True),
        contract=COMPACT,
    )
    assert result["status"] == "PASS"


def test_gate_rejects_legacy_attestation_from_other_postprocess(
    tmp_path: Path,
):
    round_dir = _valid_fixture(tmp_path, legacy_attestation=True)
    reference_path = round_dir / "cache" / "postprocess_r4" / "labels" / "knn240_fwd10" / "manifest.json"
    reference = json.loads(reference_path.read_text(encoding="utf-8"))
    verification = reference["source_label_pack_identity_verification"]
    verification["created_by_postprocess_code_sha256"] = "e" * 64
    reference["source_label_pack_identity_verification_sha256"] = gate._canonical_json_sha256(verification)
    _write_json(reference_path, reference)
    with pytest.raises(gate.GateError, match="attestation SHA/执行身份"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)


def test_begin_atomically_invalidates_stale_pass(tmp_path: Path):
    round_dir = tmp_path / "abcm_research" / "rounds" / "r4"
    round_dir.mkdir(parents=True)
    for name, value in (
        ("run_r4_postprocess_h20.launch_id", LAUNCH_ID),
        ("run_r4_postprocess_ecs.launch_id", LAUNCH_ID),
        ("run_r4_postprocess_h20.exitcode", "0"),
    ):
        (round_dir / name).write_text(f"{value}\n", encoding="utf-8")
    output = round_dir / "results" / "stage2_gate.json"
    _write_json(output, {"status": "PASS", "launch": {"launch_id": "old"}})
    assert (
        gate.main(
            [
                "begin",
                "--round-dir",
                str(round_dir),
                "--output",
                str(output),
                "--launch-id",
                LAUNCH_ID,
                "--h20-exitcode",
                str(round_dir / "run_r4_postprocess_h20.exitcode"),
            ]
        )
        == 0
    )
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["status"] == "RUNNING"
    assert payload["launch"]["launch_id"] == LAUNCH_ID


def test_horizon_keep_identity_without_declared_cutoff():
    within = np.asarray(["2026-06-01"], dtype="datetime64[D]")
    beyond = np.asarray(["2026-06-02"], dtype="datetime64[D]")
    assert bool(gate._horizon_keep(within, 2025).all())
    assert bool(gate._horizon_keep(within, 2026).all())
    assert not bool(gate._horizon_keep(beyond, 2026).any())


def _extend_intraday_2018_target_axis(round_dir: Path) -> None:
    """intraday 2018 target chunk + serving 扩到 3 日原始轴; weekly/daily 保持 1 日。"""
    recipe_path = "intraday"
    variant = gate.VARIANTS[recipe_path]
    year = 2018
    dates = np.asarray(
        ["2018-01-03", "2018-01-04", "2018-01-05"], dtype="datetime64[D]"
    )
    symbols = np.asarray(["000001.XSHE", "000002.XSHE"])
    base_scores = np.asarray([3.0, 3.5], dtype=np.float32)
    weak = np.empty((3, 2, 16), dtype=np.float32)
    score_values = np.empty((3, 2), dtype=np.float32)
    for offset in range(3):
        shifted = base_scores + np.float32(0.01 * offset)
        weak[offset, :, :8] = shifted[:, None]
        weak[offset, :, 8:] = (shifted + np.float32(0.25))[:, None]
        score_values[offset] = shifted
    mask = np.ones((3, 2), dtype=bool)
    directory = (
        round_dir
        / "cache"
        / "postprocess_r4"
        / "long"
        / recipe_path
        / f"model_year={year}"
        / "seed=42"
        / f"calendar_year={year}"
    )
    for key, value in {
        "weak": weak,
        "dates": dates,
        "symbols": symbols,
        "path_eligibility": mask,
        "day_base_eligibility": mask.copy(),
    }.items():
        _write_npy(directory / gate.LONG_FILES[key], value)
    serving_dir = round_dir / "results" / "stage1_serving" / variant / str(year)
    with (serving_dir / "seed_42_weak.npz").open("wb") as handle:
        np.savez_compressed(
            handle,
            weak=weak,
            dates=np.asarray(["20180103", "20180104", "20180105"]),
            symbols=symbols,
            alpha_dim=8,
            risk_dim=8,
            variant=variant,
            path=recipe_path,
            seed=42,
            year=year,
        )
    score_frame = pd.DataFrame(
        score_values,
        index=pd.DatetimeIndex(pd.to_datetime(dates)),
        columns=pd.Index(symbols.astype(str)),
        dtype=np.float32,
    )
    _write_score(serving_dir / "seed_42_score.parquet", score_frame)
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["shape"] = [3, 2, 16]
    manifest["dates_sha256"] = gate._sha256_array(dates)
    manifest["symbols_sha256"] = gate._sha256_array(symbols)
    manifest["path_eligibility_sha256"] = gate._sha256_array(mask)
    manifest["day_base_eligibility_sha256"] = gate._sha256_array(mask)
    manifest["serving_reference_sha256"] = gate._sha256_file(
        serving_dir / "seed_42_weak.npz"
    )
    for key, name in gate.LONG_FILES.items():
        manifest["files"][key]["sha256"] = gate._sha256_file(directory / name)
    _write_json(manifest_path, manifest)
    _refresh_serving_references(
        round_dir, recipe_path=recipe_path, year=year, suffix="weak.npz"
    )
    _refresh_serving_references(
        round_dir, recipe_path=recipe_path, year=year, suffix="score.parquet"
    )
    consolidation_root = round_dir / "results" / "stage2_huayuan" / "stage1"
    seed_path = consolidation_root / recipe_path / "seed_42_score.parquet"
    ensemble_path = consolidation_root / recipe_path / "path_ensemble_score.parquet"
    _write_score(seed_path, score_frame)
    _write_score(ensemble_path, score_frame)
    _write_score(
        round_dir / "results" / "stage1_formal" / f"formal_{variant}_factor.parquet",
        score_frame,
    )
    consolidation_manifest_path = consolidation_root / "manifest.json"
    consolidation = json.loads(consolidation_manifest_path.read_text(encoding="utf-8"))
    persisted = pd.read_parquet(seed_path)
    axis_sha256 = gate._canonical_json_sha256(
        {
            "dates": gate._sha256_array(persisted.index.to_numpy()),
            "symbols": gate._sha256_array(persisted.columns.to_numpy()),
        }
    )
    finite = int(np.isfinite(persisted.to_numpy()).sum())
    output = consolidation["outputs"][recipe_path]
    output["seeds"]["42"].update(
        {
            "sha256": gate._sha256_file(seed_path),
            "shape": list(score_frame.shape),
            "axis_sha256": axis_sha256,
            "finite": finite,
        }
    )
    output["ensemble"].update(
        {
            "sha256": gate._sha256_file(ensemble_path),
            "shape": list(score_frame.shape),
            "finite": finite,
        }
    )
    _write_json(consolidation_manifest_path, consolidation)
    formal_path = (
        round_dir / "results" / "stage1_formal" / f"formal_{variant}_factor.parquet"
    )
    stage1_gate_path = round_dir / "results" / "stage1_gate.json"
    stage1_gate = json.loads(stage1_gate_path.read_text(encoding="utf-8"))
    for item in stage1_gate["formals"]:
        if item["path"] == str(formal_path):
            item.update(
                {
                    "rows": len(score_frame),
                    "columns": len(score_frame.columns),
                    "sha256": gate._sha256_file(formal_path),
                }
            )
    _write_json(stage1_gate_path, stage1_gate)
    _repin_stage2_after_chunk_mutation(round_dir, year)


def _repin_stage2_after_chunk_mutation(round_dir: Path, year: int) -> None:
    """chunk manifest 内容变化后, 沿哈希链重钉 stage2 全部派生引用 (year 级树/manifest)。"""
    long_manifests = {}
    for path in gate.PATHS:
        for model_year in COMPACT.internal_years:
            for calendar_year in range(model_year - 11, model_year + 1):
                chunk_manifest_path = (
                    round_dir
                    / "cache"
                    / "postprocess_r4"
                    / "long"
                    / path
                    / f"model_year={model_year}"
                    / "seed=42"
                    / f"calendar_year={calendar_year}"
                    / "manifest.json"
                )
                long_manifests[(path, model_year, 42, calendar_year)] = json.loads(
                    chunk_manifest_path.read_text(encoding="utf-8")
                )
    input_ids_long = gate._input_manifest_ids(
        long_manifests,
        model_year=year,
        seed=42,
        calendar_years=range(year - 11, year + 1),
    )
    input_ids_short = gate._input_manifest_ids(
        long_manifests,
        model_year=year,
        seed=42,
        calendar_years=(year - 1, year),
    )
    stage2_root = round_dir / "results" / "stage2_huayuan"
    schedules_path = (
        stage2_root
        / "huayuan_short_ensemble"
        / "_schedules"
        / "seed=42"
        / f"year={year}"
        / "manifest.json"
    )
    schedules = json.loads(schedules_path.read_text(encoding="utf-8"))
    schedules["long_input_manifest_sha256"] = input_ids_short
    _write_json(schedules_path, schedules)
    for candidate in gate.CANDIDATES:
        long_root = stage2_root / "huayuan_long_ensemble" / candidate
        long_tree_path = (
            long_root / "per_seed" / "seed=42" / f"year={year}" / "manifest.json"
        )
        long_tree = json.loads(long_tree_path.read_text(encoding="utf-8"))
        long_tree["input_manifest_sha256"] = sorted(input_ids_long)
        _write_json(long_tree_path, long_tree)
        long_year_path = long_root / f"year={year}" / "manifest.json"
        long_year = json.loads(long_year_path.read_text(encoding="utf-8"))
        long_year["tree_manifest_sha256"] = {"42": gate._canonical_json_sha256(long_tree)}
        _write_json(long_year_path, long_year)
        long_top_path = long_root / "manifest.json"
        long_top = json.loads(long_top_path.read_text(encoding="utf-8"))
        long_top["inputs_sha256"] = {
            str(path): gate._sha256_file(path)
            for path in (long_tree_path.parent / "score.parquet", long_tree_path)
        }
        _write_json(long_top_path, long_top)
        short_root = stage2_root / "huayuan_short_ensemble" / candidate
        short_tree_path = (
            short_root
            / "per_seed"
            / "seed=42"
            / f"year={year}"
            / "month=2018-01"
            / "manifest.json"
        )
        short_tree = json.loads(short_tree_path.read_text(encoding="utf-8"))
        short_tree["input_manifest_sha256"] = sorted(input_ids_short)
        _write_json(short_tree_path, short_tree)
        short_inputs = {
            str(path): gate._sha256_file(path)
            for path in (short_tree_path.parent / "score.parquet", short_tree_path)
        }
        short_month_path = short_root / f"year={year}" / "month=2018-01" / "manifest.json"
        short_month = json.loads(short_month_path.read_text(encoding="utf-8"))
        short_month["tree_manifest_sha256"] = {
            "42": gate._canonical_json_sha256(short_tree)
        }
        short_month["inputs_sha256"] = short_inputs
        _write_json(short_month_path, short_month)
        short_top_path = short_root / "manifest.json"
        short_top = json.loads(short_top_path.read_text(encoding="utf-8"))
        short_top["inputs_sha256"] = short_inputs
        _write_json(short_top_path, short_top)


def test_gate_v3_accepts_divergent_raw_axes_within_declared_horizon(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    round_dir = _valid_fixture(tmp_path)
    _extend_intraday_2018_target_axis(round_dir)
    monkeypatch.setattr(
        gate,
        "R4_CALENDAR_HORIZON_CUTOFFS",
        {2018: np.datetime64("2018-01-03")},
    )
    result = gate.validate_r4_stage2(round_dir, contract=COMPACT)
    assert result["schema"] == "aqh.abcm.r4.stage2_gate.v3"
    assert result["counts"]["stage1_serving_pairs_revalidated"] == 6
    assert result["contract_v3"]["calendar_horizon_cutoffs"] == {
        "2018": "2018-01-03"
    }


def test_gate_v3_rejects_divergent_raw_axes_without_declared_horizon(
    tmp_path: Path,
):
    round_dir = _valid_fixture(tmp_path)
    _extend_intraday_2018_target_axis(round_dir)
    with pytest.raises(gate.GateError, match="声明水平公共轴/day mask 漂移"):
        gate.validate_r4_stage2(round_dir, contract=COMPACT)

import json
from pathlib import Path

from quant_core.runtime.model_update import plan_model_update


def _manifest(year: int, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "checkpoint_version": 2,
        "dataset": "day",
        "mode": "uni",
        "model_year": year,
        "train_asof": f"{year - 1}-12-29",
        "symbol_universe_asof": f"{year - 1}-12-29",
        "label_cutoff": f"{year - 1}-12-29",
        "serving_start": f"{year}-01-01",
        "serving_end": f"{year}-12-31",
        "symbol_count": 3200,
        "universe_policy": {
            "source": "ricequant_cn_eq_stock_universe_1d_index_000985_xshg_member",
            "dense_matrix": False,
        },
        "eligibility_policy": {"filter_tradeable": True},
    }
    payload.update(overrides)
    return payload


def _entry() -> dict:
    return {
        "factor_code": "RNN_DAY_UNI",
        "model_artifacts": {
            "type": "torch_checkpoints",
            "storage": "cache",
            "cache_relative_path": "artifacts/checkpoints",
            "registry": "artifacts/checkpoints/checkpoint_registry.json",
            "datasets": ["day"],
            "modes": ["uni"],
            "seeds": [0, 1, 2],
            "expected_seed_count": 3,
        },
        "model_update_policy": {
            "kind": "annual_checkpoint",
            "inference_policy": "latest_available_until_retrain_start",
            "retrain_start_year": 2025,
            "train_entrypoint": "train.py",
            "resource_profile": {"expected_seed_count": 3},
        },
    }


def _write_registry(
    cache_dir: Path,
    years: list[int],
    *,
    missing_seed: int | None = None,
    checkpoint_version: int | None = None,
    extra_metadata: dict | None = None,
) -> None:
    root = cache_dir / "artifacts" / "checkpoints"
    root.mkdir(parents=True)
    records = []
    for year in years:
        metadata = _manifest(
            year,
            **({"checkpoint_version": checkpoint_version} if checkpoint_version is not None else {}),
            **(extra_metadata or {}),
        )
        for seed in (0, 1, 2):
            if missing_seed is not None and year == years[-1] and seed == missing_seed:
                continue
            rel = f"artifacts/checkpoints/day/uni/year_{year}_seed_{seed}.pt"
            (cache_dir / rel).parent.mkdir(parents=True, exist_ok=True)
            (cache_dir / rel).write_bytes(b"x")
            records.append({
                "factor_code": "RNN_DAY_UNI",
                "dataset": "day",
                "mode": "uni",
                "year": year,
                "seed": seed,
                "path": rel,
                "manifest_path": f"artifacts/checkpoints/day/uni/year_{year}_manifest.json",
                "size_bytes": 1,
                "mtime_iso": "2026-01-01T00:00:00+00:00",
                "metadata": metadata,
            })
        (cache_dir / f"artifacts/checkpoints/day/uni/year_{year}_manifest.json").write_text(
            json.dumps(metadata, ensure_ascii=False),
            encoding="utf-8",
        )
    (root / "checkpoint_registry.json").write_text(
        json.dumps({
            "status": "PASS",
            "root": str(root),
            "expected_seed_count": 3,
            "records": records,
            "missing": [],
            "generated_at": "2026-01-01T00:00:00+00:00",
        }),
        encoding="utf-8",
    )


def test_latest_available_policy_requires_training_without_explicit_alias(tmp_path: Path) -> None:
    _write_registry(tmp_path, [2023])

    plan = plan_model_update(
        factor_code="RNN_DAY_UNI",
        entry=_entry(),
        cache_dir=tmp_path,
        start="2024-01-01",
        end="2024-12-31",
    )

    assert plan is not None
    assert plan.status == "requires_training"
    assert plan.training_tasks[0].year == 2024
    assert plan.training_tasks[0].missing_seeds == [0, 1, 2]
    assert plan.model_year_aliases == []
    assert "model year alias blocked" in plan.warnings[0]


def test_latest_available_policy_aliases_only_when_explicitly_allowed(tmp_path: Path) -> None:
    _write_registry(tmp_path, [2023])
    entry = _entry()
    entry["model_update_policy"]["allow_year_alias"] = True

    plan = plan_model_update(
        factor_code="RNN_DAY_UNI",
        entry=entry,
        cache_dir=tmp_path,
        start="2024-01-01",
        end="2024-12-31",
    )

    assert plan is not None
    assert plan.status == "ready_to_infer"
    assert plan.allow_year_alias is True
    assert plan.inferable_ranges[0].score_year == 2024
    assert plan.inferable_ranges[0].model_year == 2023
    assert plan.model_year_aliases[0].model_year == 2023


def test_retrain_year_requires_missing_checkpoint_task(tmp_path: Path) -> None:
    _write_registry(tmp_path, [2023])

    plan = plan_model_update(
        factor_code="RNN_DAY_UNI",
        entry=_entry(),
        cache_dir=tmp_path,
        start="2025-01-01",
        end="2026-05-22",
    )

    assert plan is not None
    assert plan.status == "requires_training"
    assert [(task.year, task.missing_seeds) for task in plan.training_tasks] == [
        (2025, [0, 1, 2]),
        (2026, [0, 1, 2]),
    ]


def test_partial_seed_coverage_requires_only_missing_seed(tmp_path: Path) -> None:
    _write_registry(tmp_path, [2025], missing_seed=1)

    plan = plan_model_update(
        factor_code="RNN_DAY_UNI",
        entry=_entry(),
        cache_dir=tmp_path,
        start="2025-01-01",
        end="2025-12-31",
    )

    assert plan is not None
    assert plan.status == "requires_training"
    assert plan.training_tasks[0].missing_seeds == [1]


def test_required_checkpoint_metadata_marks_old_artifacts_missing(tmp_path: Path) -> None:
    _write_registry(tmp_path, [2025], checkpoint_version=1)
    entry = _entry()
    entry["model_artifacts"]["required_checkpoint_version"] = 2
    entry["model_artifacts"]["required_metadata_keys"] = ["symbol_universe_asof", "eligibility_policy"]

    plan = plan_model_update(
        factor_code="RNN_DAY_UNI",
        entry=entry,
        cache_dir=tmp_path,
        start="2025-01-01",
        end="2025-12-31",
    )

    assert plan is not None
    assert plan.status == "requires_training"
    assert plan.training_tasks[0].missing_seeds == [0, 1, 2]
    assert "checkpoint ignored" in plan.warnings[0]

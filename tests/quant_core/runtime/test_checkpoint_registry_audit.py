from __future__ import annotations

import json
from pathlib import Path

from quant_core.runtime.checkpoint_registry import scan_checkpoint_dir
from quant_core.runtime.model_update import plan_model_update


def _write_checkpoint(root: Path, *, year: int = 2024, seed: int = 0) -> Path:
    path = root / "day" / "uni" / f"year_{year}_seed_{seed}.pt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"checkpoint")
    return path


def _manifest(year: int = 2024, **overrides: object) -> dict[str, object]:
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


def _write_manifest(root: Path, payload: dict[str, object], *, year: int = 2024) -> Path:
    path = root / "day" / "uni" / f"year_{year}_manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_checkpoint_registry_passes_pit_safe_manifest(tmp_path: Path) -> None:
    _write_checkpoint(tmp_path)
    _write_manifest(tmp_path, _manifest())

    report = scan_checkpoint_dir(tmp_path, expected_seed_count=1, factor_code="RNN_DAY_UNI")

    assert report.status == "PASS"
    assert report.findings == []
    assert report.records[0].metadata["symbol_universe_asof"] == "2023-12-29"


def test_checkpoint_registry_fails_missing_manifest_metadata(tmp_path: Path) -> None:
    _write_checkpoint(tmp_path)
    payload = _manifest()
    payload.pop("symbol_universe_asof")
    _write_manifest(tmp_path, payload)

    report = scan_checkpoint_dir(tmp_path, expected_seed_count=1, factor_code="RNN_DAY_UNI")

    assert report.status == "FAIL"
    assert any(item.code == "missing_manifest_metadata" for item in report.findings)


def test_checkpoint_registry_fails_future_universe_asof(tmp_path: Path) -> None:
    _write_checkpoint(tmp_path)
    _write_manifest(tmp_path, _manifest(symbol_universe_asof="2024-01-02"))

    report = scan_checkpoint_dir(tmp_path, expected_seed_count=1, factor_code="RNN_DAY_UNI")

    assert report.status == "FAIL"
    assert any(item.code == "universe_asof_after_score_start" for item in report.findings)


def test_model_update_ignores_audit_failed_checkpoint(tmp_path: Path) -> None:
    cache = tmp_path / "factor_cache"
    checkpoints = cache / "artifacts" / "checkpoints"
    _write_checkpoint(checkpoints)
    _write_manifest(checkpoints, _manifest(symbol_universe_asof="2024-01-02"))
    registry = scan_checkpoint_dir(checkpoints, expected_seed_count=1, factor_code="RNN_DAY_UNI")
    (checkpoints / "checkpoint_registry.json").write_text(registry.to_json(), encoding="utf-8")

    plan = plan_model_update(
        factor_code="RNN_DAY_UNI",
        entry={
            "model_artifacts": {
                "type": "torch_checkpoints",
                "cache_relative_path": "artifacts/checkpoints",
                "expected_seed_count": 1,
                "seeds": [0],
                "datasets": ["day"],
                "modes": ["uni"],
                "required_checkpoint_version": 2,
            },
            "model_update_policy": {
                "kind": "annual_checkpoint",
                "inference_policy": "exact_year",
            },
        },
        cache_dir=cache,
        start="2024-01-01",
        end="2024-12-31",
    )

    assert plan is not None
    assert plan.status == "requires_training"
    assert plan.training_tasks[0].missing_seeds == [0]
    assert "checkpoint metadata audit failed" in plan.warnings[0]

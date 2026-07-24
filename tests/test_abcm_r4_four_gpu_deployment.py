from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path

import pytest
import torch

ROOT = Path(__file__).resolve().parents[1]
DEPLOYMENT = ROOT / "factor" / "panyue" / "abcm_research" / "rounds" / "r4" / "deployment"
SCHEDULE_PATH = DEPLOYMENT / "r4_four_gpu_schedule.py"
COMMON_LAUNCHER = DEPLOYMENT / "run_daily_intraday_plane.sh"
H20_LAUNCHER = DEPLOYMENT / "run_daily_intraday_h20.sh"
RTX_LAUNCHER = DEPLOYMENT / "run_daily_intraday_rtx5000.sh"
HISTORICAL_WEEKLY_LAUNCHER = DEPLOYMENT / "run.sh"
TRAINER = ROOT / "factor" / "panyue" / "abcm_research" / "exploration" / "train_r2.py"
FACTOR = ROOT / "factor" / "panyue" / "abcm_research" / "exploration" / "factor_r2.py"
LAUNCH_ID = "r4-daily-intraday-test"


def _load_schedule():
    spec = importlib.util.spec_from_file_location(
        "abcm_r4_four_gpu_schedule",
        SCHEDULE_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


schedule = _load_schedule()


def _summary(
    *,
    path: str,
    plane: str,
    gpu: int,
    seed: int,
    uuid: str,
    epoch_seconds: float,
    total_mib: int = 96_000,
    peak_mib: float = 10_000.0,
    util: float = 65.0,
) -> dict:
    return {
        "schema": "aqh.abcm.r4.gpu_benchmark.v2",
        "launch_id": LAUNCH_ID,
        "path": path,
        "variant": schedule.PATH_VARIANTS[path],
        "year": 2017,
        "seed": seed,
        "plane": plane,
        "local_gpu": gpu,
        "device_name": "synthetic",
        "device_uuid": uuid,
        "memory_total_mib": total_mib,
        "driver_version": "test-driver",
        "checkpoint_sha256": f"checkpoint-{uuid}",
        "pack_identity_sha256": f"pack-{path}",
        "pack_verification_sha256": f"verify-{path}",
        "code_sha256": {"train_r2.py": "a", "factor_r2.py": "b"},
        "runtime": {"torch": "test"},
        "median_epoch_seconds": epoch_seconds,
        "gpu_utilization_median_pct": util,
        "nvidia_memory_peak_mib": peak_mib,
        "cuda_peak_memory_reserved_mib": peak_mib,
        "sample_count": 10,
        "steady_epoch_samples": 3,
    }


def _write_benchmarks(root: Path, path: str) -> None:
    rows = (
        _summary(path=path, plane="h20", gpu=0, seed=990203, uuid="GPU-H20-0", epoch_seconds=10.0),
        _summary(path=path, plane="h20", gpu=1, seed=3407, uuid="GPU-H20-1", epoch_seconds=11.0),
        # Fastest card is saturated, so it is deliberately single-slot.
        _summary(
            path=path,
            plane="rtx5000",
            gpu=0,
            seed=1729,
            uuid="GPU-RTX-0",
            epoch_seconds=5.0,
            util=95.0,
            total_mib=48_000,
        ),
        # Fastest telemetry-approved dual-slot card must receive seed 42.
        _summary(
            path=path,
            plane="rtx5000",
            gpu=1,
            seed=1447,
            uuid="GPU-RTX-1",
            epoch_seconds=6.0,
            util=55.0,
            total_mib=48_000,
            peak_mib=8_000,
        ),
    )
    target = root / path
    target.mkdir(parents=True)
    for row in rows:
        output = target / f"summary_{row['plane']}_gpu{row['local_gpu']}.json"
        output.write_text(json.dumps(row), encoding="utf-8")


def test_fixed_first_year_owner_mapping_is_cross_host_and_local_gpu_scoped():
    assert schedule.BENCHMARK_OWNER == {
        ("h20", 0): 990203,
        ("h20", 1): 3407,
        ("rtx5000", 0): 1729,
        ("rtx5000", 1): 1447,
    }
    assert schedule.SEEDS == (990203, 3407, 1729, 1447, 42)
    assert schedule.PATH_VARIANTS == {
        "daily": "daily_r4_alpha8_risk8",
        "intraday": "intraday30m_r4_alpha8_risk8",
    }


@pytest.mark.parametrize("path", ["daily", "intraday"])
def test_plan_preserves_original_owners_and_uses_telemetry_for_seed42(tmp_path: Path, path: str):
    _write_benchmarks(tmp_path, path)
    output = tmp_path / path / "plan.json"
    assert (
        schedule.cmd_plan(
            argparse.Namespace(
                path=path,
                benchmark_root=str(tmp_path),
                output=str(output),
                launch_id=LAUNCH_ID,
            )
        )
        == 0
    )
    plan = json.loads(output.read_text(encoding="utf-8"))
    assert plan["launch_id"] == LAUNCH_ID
    assert len(schedule._plan_checkpoint_owners(plan)) == 50

    by_seed = {int(item["seed"]): item for item in plan["training_assignments"]}
    assert {
        seed: (item["plane"], item["local_gpu"], item["years"]) for seed, item in by_seed.items() if seed != 42
    } == {
        990203: ("h20", 0, "2018-2026"),
        3407: ("h20", 1, "2018-2026"),
        1729: ("rtx5000", 0, "2018-2026"),
        1447: ("rtx5000", 1, "2018-2026"),
    }
    assert (
        by_seed[42]["plane"],
        by_seed[42]["local_gpu"],
        by_seed[42]["slot"],
        by_seed[42]["years"],
    ) == ("rtx5000", 1, 1, "2017-2026")

    inference = plan["inference_assignments"]
    assert len(inference) == 4
    assert all(item["years"] for item in inference)
    all_years = [year for item in inference for year in item["years"]]
    assert sorted(all_years) == list(range(2017, 2027))
    assert len(all_years) == len(set(all_years))


def test_plan_fails_closed_on_benchmark_seed_owner_drift(tmp_path: Path):
    _write_benchmarks(tmp_path, "daily")
    path = tmp_path / "daily" / "summary_h20_gpu0.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["seed"] = 42
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RuntimeError, match="benchmark owner 漂移"):
        schedule.cmd_plan(
            argparse.Namespace(
                path="daily",
                benchmark_root=str(tmp_path),
                output=str(tmp_path / "plan.json"),
                launch_id=LAUNCH_ID,
            )
        )


def test_benchmark_summary_accepts_plane_bound_checkpoint_telemetry(tmp_path: Path):
    inventory = tmp_path / "inventory.json"
    inventory.write_text(
        json.dumps(
            {
                "plane": "h20",
                "devices": [
                    {
                        "index": 0,
                        "name": "NVIDIA H20",
                        "uuid": "GPU-H20-0",
                        "memory_total_mib": 97_871,
                        "driver_version": "535.183.06",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    checkpoint = tmp_path / "seed_990203.pt"
    pack_identity = {"schema": "abcm-pack-runtime-v2", "content_sha256": "abc"}
    torch.save(
        {
            "manifest": {
                "path": "daily",
                "variant": "daily_r4_alpha8_risk8",
                "model_year": 2017,
                "seed": 990203,
                "alpha_count": 8,
                "risk_count": 8,
                "pack_identity": pack_identity,
                "telemetry": {
                    "physical_gpu_index": "0",
                    "execution_plane": "h20",
                    "launch_id": LAUNCH_ID,
                    "device_name": "NVIDIA H20",
                    "epoch_seconds": [12.0, 10.0, 8.0],
                    "cuda_peak_memory_allocated_bytes": 1024,
                    "cuda_peak_memory_reserved_bytes": 2048,
                },
            }
        },
        checkpoint,
    )
    pack_verification = tmp_path / "pack_verification.json"
    pack_verification.write_text(
        json.dumps(
            {
                "runtime_path": "daily",
                "runtime_variant": "daily_r4_alpha8_risk8",
                "source_variant": "daily_r3_faithful",
                "pack_identity_sha256": schedule._canonical_json_sha256(pack_identity),
            }
        ),
        encoding="utf-8",
    )
    nvidia_csv = tmp_path / "nvidia.csv"
    nvidia_csv.write_text(
        "2026/07/20 15:00:01.000, 0, NVIDIA H20, GPU-H20-0, 97871, 12000, 80\n",
        encoding="utf-8",
    )
    start = schedule._parse_nvidia_timestamp("2026/07/20 15:00:00")
    output = tmp_path / "summary.json"
    assert (
        schedule.cmd_summarize(
            argparse.Namespace(
                plane="h20",
                path="daily",
                gpu=0,
                seed=990203,
                start_ts=start,
                end_ts=start + 2,
                inventory=str(inventory),
                nvidia_csv=str(nvidia_csv),
                checkpoint=str(checkpoint),
                launch_id=LAUNCH_ID,
                pack_verification=str(pack_verification),
                trainer=str(TRAINER),
                factor=str(FACTOR),
                coordinator=str(SCHEDULE_PATH),
                output=str(output),
            )
        )
        == 0
    )
    summary = json.loads(output.read_text(encoding="utf-8"))
    assert summary["plane"] == "h20"
    assert summary["median_epoch_seconds"] == 9.0
    assert summary["launch_id"] == LAUNCH_ID
    assert summary["checkpoint_sha256"] == schedule._sha256(checkpoint)


def test_coordination_marker_is_bound_to_launch_and_plan(tmp_path: Path):
    plan = tmp_path / "plan.json"
    plan.write_text('{"plan": true}\n', encoding="utf-8")
    marker = tmp_path / "marker.json"
    args = argparse.Namespace(
        output=str(marker),
        stage="daily_training_done",
        plane="h20",
        launch_id=LAUNCH_ID,
        path="daily",
        plan=[str(plan)],
    )
    assert schedule.cmd_marker(args) == 0
    validate = argparse.Namespace(
        input=str(marker),
        stage=args.stage,
        plane=args.plane,
        launch_id=args.launch_id,
        path=args.path,
        plan=args.plan,
    )
    assert schedule.cmd_validate_marker(validate) == 0
    validate.launch_id = "different-launch-id"
    with pytest.raises(RuntimeError, match="marker 身份漂移"):
        schedule.cmd_validate_marker(validate)


def test_weekly_freeze_gate_detects_stat_identity_change(tmp_path: Path):
    variant = "weekly_r4_alpha8_risk8"
    checkpoints = tmp_path / "checkpoints" / "stage1" / variant
    serving = tmp_path / "results" / "stage1_serving" / variant
    for year in range(2017, 2027):
        for seed in schedule.SEEDS:
            checkpoint = checkpoints / str(year) / f"seed_{seed}.pt"
            checkpoint.parent.mkdir(parents=True, exist_ok=True)
            checkpoint.write_bytes(b"checkpoint")
            out = serving / str(year)
            out.mkdir(parents=True, exist_ok=True)
            (out / f"seed_{seed}_score.parquet").write_bytes(b"score")
            (out / f"seed_{seed}_weak.npz").write_bytes(b"weak")
    formal = tmp_path / "results" / "stage1_formal" / f"formal_{variant}_factor.parquet"
    formal.parent.mkdir(parents=True)
    formal.write_bytes(b"formal")
    frozen = tmp_path / "frozen.json"
    args = argparse.Namespace(round_dir=str(tmp_path), output=str(frozen))
    assert schedule.cmd_weekly_gate(args) == 0
    assert schedule.cmd_weekly_gate(args) == 0

    sentinel = checkpoints / "2017" / "seed_990203.pt"
    stat = sentinel.stat()
    os.utime(sentinel, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    with pytest.raises(RuntimeError, match="冻结身份发生变化"):
        schedule.cmd_weekly_gate(args)


def test_two_plane_launchers_are_host_local_and_leave_historical_weekly_untouched():
    common = COMMON_LAUNCHER.read_text(encoding="utf-8")
    h20 = H20_LAUNCHER.read_text(encoding="utf-8")
    rtx = RTX_LAUNCHER.read_text(encoding="utf-8")
    weekly = HISTORICAL_WEEKLY_LAUNCHER.read_text(encoding="utf-8")

    assert "AQH_R4_EXECUTION_PLANE=h20" in h20
    assert "AQH_R4_EXPECTED_GPU_PATTERN='H20'" in h20
    assert 'export PY_BIN="${PY_BIN:-/root/.venvs/aqh-h20/bin/python}"' in h20
    assert "AQH_R4_EXECUTION_PLANE=rtx5000" in rtx
    assert "RTX.*PRO.*5000" in rtx
    assert "/root/.venvs/aqh-rtx5000/bin/python" in rtx
    assert "Python runtime is not executable" in common
    assert "kubectl" not in common and "ssh " not in common
    assert "--path weekly" not in common
    assert "run_r4_daily_intraday_${PLANE}.exitcode" in common
    assert "run_r4.exitcode" not in common
    assert "only the exact-set artifact gate" in common
    assert 'export AQH_EXECUTION_PLANE="$PLANE"' in common
    assert "AQH_R4_LAUNCH_ID" in common
    assert "checkpoint-probe" in common
    assert "validate-marker" in common
    assert "EXPECTED_PROJECT_DATA_ROOT:-/lakebase/panyue/aqh-data" in common
    assert "EXPECTED_RAW_ROOT:-/lakebase/data/raw" in common
    assert "for path in daily intraday" in common
    assert "summary_h20_gpu0.json" in common
    assert "summary_rtx5000_gpu1.json" in common
    assert "stage1-gate" in common

    # The completed Weekly launcher remains its historical one-path program.
    assert "Stage-1 Weekly only" in weekly
    assert "--path daily" not in weekly
    assert "--path intraday" not in weekly

#!/usr/bin/env python3
"""R4 Daily/Intraday 双执行面遥测、计划与 Stage-1 门禁。

本文件只负责确定性协调，不启动远端连接：

* ``h20`` 执行面是 asset001 GPU Pod 的两张本地卡；
* ``rtx5000`` 执行面是 asset002 物理机的两张本地卡；
* 两边只通过共享 ``/lakebase`` 上的 JSON/marker 协调，绝不假设一个
  ``CUDA_VISIBLE_DEVICES`` 能同时看见四张卡。

训练进程仍由 ``train_r2.py dag`` 启动，本工具不改变算法、batch、FP32、
年度窗口或 seed 年链语义。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import re
import statistics
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

PLANES = ("h20", "rtx5000")
PATH_VARIANTS = {
    "daily": "daily_r4_alpha8_risk8",
    "intraday": "intraday30m_r4_alpha8_risk8",
}
R3_PACK_VARIANTS = {
    "daily": "daily_r3_faithful",
    "intraday": "intraday30m_r3_faithful",
}
SEEDS = (990203, 3407, 1729, 1447, 42)
BENCHMARK_OWNER = {
    ("h20", 0): 990203,
    ("h20", 1): 3407,
    ("rtx5000", 0): 1729,
    ("rtx5000", 1): 1447,
}
INTERNAL_YEARS = tuple(range(2017, 2027))
FORMAL_YEARS = tuple(range(2018, 2027))


def _atomic_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # PID is only host-local.  h20/rtx5000 may have the same PID while writing
    # the shared Lakebase directory, therefore include a global nonce.
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{uuid.uuid4().hex}")
    try:
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _read_json(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON 顶层必须是 object: {path}")
    return payload


def _canonical_json_sha256(payload: object) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _validate_launch_id(value: str) -> str:
    launch_id = str(value).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{7,79}", launch_id):
        raise ValueError(
            "launch_id 必须为 8–80 位安全字符 [A-Za-z0-9._-]"
        )
    return launch_id


def _runtime_fingerprint() -> dict[str, object]:
    import numpy as np  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415
    import torch  # noqa: PLC0415

    return {
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "pyarrow": importlib.metadata.version("pyarrow"),
        "torch": torch.__version__,
        "torch_cuda": torch.version.cuda,
        "torch_cudnn": torch.backends.cudnn.version(),
        "cudnn_deterministic": bool(torch.backends.cudnn.deterministic),
        "cudnn_benchmark": bool(torch.backends.cudnn.benchmark),
        "cuda_matmul_allow_tf32": bool(torch.backends.cuda.matmul.allow_tf32),
        "cudnn_allow_tf32": bool(torch.backends.cudnn.allow_tf32),
    }


def _code_sha256(paths: list[Path]) -> dict[str, str]:
    rows: dict[str, str] = {}
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(f"代码身份文件不存在: {path}")
        if path.name in rows:
            raise ValueError(f"代码身份文件名重复: {path.name}")
        rows[path.name] = _sha256(path)
    return rows


def _run_nvidia_inventory() -> list[dict]:
    cmd = [
        "nvidia-smi",
        "--query-gpu=index,name,uuid,pci.bus_id,memory.total,driver_version",
        "--format=csv,noheader,nounits",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"nvidia-smi inventory 失败: {result.stderr.strip()}")
    rows: list[dict] = []
    for raw in csv.reader(result.stdout.splitlines()):
        if len(raw) != 6:
            raise ValueError(f"无法解析 nvidia-smi inventory 行: {raw!r}")
        rows.append({
            "index": int(raw[0].strip()),
            "name": raw[1].strip(),
            "uuid": raw[2].strip(),
            "pci_bus_id": raw[3].strip(),
            "memory_total_mib": int(float(raw[4].strip())),
            "driver_version": raw[5].strip(),
        })
    return rows


def cmd_inventory(args: argparse.Namespace) -> int:
    rows = _run_nvidia_inventory()
    if len(rows) != 2 or {row["index"] for row in rows} != {0, 1}:
        raise RuntimeError(
            f"执行面 {args.plane} 必须恰好暴露本地 GPU 0/1，实际={rows}"
        )
    if len({row["uuid"] for row in rows}) != 2:
        raise RuntimeError(f"执行面 {args.plane} GPU UUID 不唯一: {rows}")
    pattern = re.compile(args.expected_pattern, flags=re.IGNORECASE)
    bad = [row for row in rows if not pattern.search(row["name"])]
    if bad:
        raise RuntimeError(
            f"执行面 {args.plane} 型号门禁失败，pattern={args.expected_pattern!r}: {bad}"
        )
    payload = {
        "schema": "aqh.abcm.r4.gpu_inventory.v1",
        "plane": args.plane,
        "observed_at": datetime.now().astimezone().isoformat(),
        "devices": sorted(rows, key=lambda row: row["index"]),
    }
    _atomic_json(Path(args.output), payload)
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    """在当前可见单卡上跑真实 Conv/GRU/ASTGNN forward+backward。"""
    root = Path(__file__).resolve().parents[6]
    exploration = root / "factor" / "panyue" / "abcm_research" / "exploration"
    sys.path.insert(0, str(exploration))
    import factor_r2 as fm  # noqa: PLC0415
    import torch  # noqa: PLC0415

    if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
        raise RuntimeError(
            "probe 必须由 CUDA_VISIBLE_DEVICES 绑定恰好一张本地 GPU"
        )
    device = torch.device("cuda:0")
    recipe = fm.get_recipe(args.path)
    model = fm.build_model(args.path, alpha_count=8, risk_count=8).to(device).float()
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-4)
    x = torch.randn(
        32,
        recipe.sequence_steps,
        recipe.in_channels,
        recipe.width,
        device=device,
        dtype=torch.float32,
    )
    out = model(x)
    loss = (
        out["alpha"].square().mean()
        + out["risk"].square().mean()
        + out["alpha_pred"].square().mean()
    )
    loss.backward()
    optimizer.step()
    torch.cuda.synchronize()
    payload = {
        "path": args.path,
        "device_name": torch.cuda.get_device_name(0),
        "capability": list(torch.cuda.get_device_capability(0)),
        "alpha_shape": list(out["alpha"].shape),
        "risk_shape": list(out["risk"].shape),
        "dtype": str(out["alpha"].dtype),
        "loss_finite": bool(torch.isfinite(loss).item()),
    }
    if payload["alpha_shape"] != [32, 8] or payload["risk_shape"] != [32, 8]:
        raise RuntimeError(f"8/8 probe 输出维度错误: {payload}")
    if payload["dtype"] != "torch.float32" or not payload["loss_finite"]:
        raise RuntimeError(f"FP32 probe 失败: {payload}")
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def _parse_nvidia_timestamp(raw: str) -> float:
    value = raw.strip()
    for fmt in (
        "%Y/%m/%d %H:%M:%S.%f",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            return datetime.strptime(value, fmt).timestamp()
        except ValueError:
            continue
    raise ValueError(f"未知 nvidia-smi timestamp: {raw!r}")


def _nvidia_window(
    path: Path, *, gpu: int, start_ts: float, end_ts: float
) -> tuple[list[float], list[float]]:
    if not path.exists():
        raise FileNotFoundError(f"缺 nvidia-smi 遥测: {path}")
    used: list[float] = []
    util: list[float] = []
    with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
        for row in csv.reader(handle):
            if len(row) < 7:
                continue
            try:
                stamp = _parse_nvidia_timestamp(row[0])
                row_gpu = int(row[1].strip())
                mem_used = float(row[5].strip())
                gpu_util = float(row[6].strip())
            except ValueError:
                continue
            if row_gpu == gpu and start_ts <= stamp <= end_ts:
                used.append(mem_used)
                util.append(gpu_util)
    return used, util


def cmd_summarize(args: argparse.Namespace) -> int:
    import torch  # noqa: PLC0415

    launch_id = _validate_launch_id(args.launch_id)
    inventory = _read_json(Path(args.inventory))
    devices = {int(row["index"]): row for row in inventory.get("devices", [])}
    if inventory.get("plane") != args.plane or args.gpu not in devices:
        raise RuntimeError("summary 的 plane/GPU 与 inventory 不一致")
    checkpoint = Path(args.checkpoint)
    payload = torch.load(checkpoint, map_location="cpu", weights_only=False)
    manifest = payload.get("manifest", {})
    expected_identity = (
        args.path, PATH_VARIANTS[args.path], 2017, args.seed, 8, 8,
    )
    actual_identity = (
        manifest.get("path"), manifest.get("variant"),
        int(manifest.get("model_year", -1)), int(manifest.get("seed", -1)),
        int(manifest.get("alpha_count", -1)), int(manifest.get("risk_count", -1)),
    )
    if actual_identity != expected_identity:
        raise RuntimeError(
            f"benchmark checkpoint identity 漂移: {actual_identity} != {expected_identity}"
        )
    telemetry = manifest.get("telemetry")
    if not isinstance(telemetry, dict):
        raise RuntimeError(f"benchmark checkpoint 缺 telemetry: {checkpoint}")
    epoch_seconds = [
        float(value) for value in telemetry.get("epoch_seconds", [])
        if float(value) > 0
    ]
    if not epoch_seconds:
        raise RuntimeError(
            f"benchmark checkpoint 缺可比较 epoch 时间: {checkpoint}"
        )
    used, util = _nvidia_window(
        Path(args.nvidia_csv),
        gpu=args.gpu,
        start_ts=args.start_ts,
        end_ts=args.end_ts,
    )
    if not used or not util:
        raise RuntimeError(
            f"训练窗内没有 GPU 遥测: plane={args.plane} gpu={args.gpu}"
        )
    steady_epoch_seconds = epoch_seconds[1:] if len(epoch_seconds) > 1 else epoch_seconds
    median_epoch = float(statistics.median(steady_epoch_seconds))
    device = devices[args.gpu]
    physical_gpu = telemetry.get("physical_gpu_index")
    if physical_gpu is not None and str(physical_gpu) != str(args.gpu):
        raise RuntimeError(
            f"checkpoint physical GPU 漂移: {physical_gpu!r} != {args.gpu}"
        )
    if telemetry.get("execution_plane") != args.plane:
        raise RuntimeError(
            "checkpoint execution plane 漂移: "
            f"{telemetry.get('execution_plane')!r} != {args.plane!r}"
        )
    if telemetry.get("launch_id") != launch_id:
        raise RuntimeError(
            "checkpoint launch identity 漂移: "
            f"{telemetry.get('launch_id')!r} != {launch_id!r}"
        )
    if telemetry.get("device_name") != device["name"]:
        raise RuntimeError(
            "checkpoint GPU 型号与 inventory 不一致: "
            f"{telemetry.get('device_name')!r} != {device['name']!r}"
        )
    resume = checkpoint.with_name(f"{checkpoint.stem}.resume.pt")
    if resume.exists():
        raise RuntimeError(f"benchmark 正式 checkpoint 旁残留 resume: {resume}")
    pack_verification = _read_json(Path(args.pack_verification))
    expected_pack = (
        args.path,
        PATH_VARIANTS[args.path],
        R3_PACK_VARIANTS[args.path],
    )
    actual_pack = (
        pack_verification.get("runtime_path"),
        pack_verification.get("runtime_variant"),
        pack_verification.get("source_variant"),
    )
    if actual_pack != expected_pack:
        raise RuntimeError(
            f"pack verification 身份漂移: {actual_pack} != {expected_pack}"
        )
    manifest_pack_identity = manifest.get("pack_identity")
    if not isinstance(manifest_pack_identity, dict):
        raise RuntimeError(f"benchmark checkpoint 缺 pack_identity: {checkpoint}")
    pack_identity_sha256 = _canonical_json_sha256(manifest_pack_identity)
    if pack_verification.get("pack_identity_sha256") != pack_identity_sha256:
        raise RuntimeError(
            "checkpoint 与当前 pack 内容身份不一致: "
            f"{pack_identity_sha256} != "
            f"{pack_verification.get('pack_identity_sha256')!r}"
        )
    code_sha256 = _code_sha256([
        Path(args.trainer), Path(args.factor), Path(args.coordinator),
    ])
    runtime = _runtime_fingerprint()
    payload = {
        "schema": "aqh.abcm.r4.gpu_benchmark.v2",
        "launch_id": launch_id,
        "path": args.path,
        "variant": PATH_VARIANTS[args.path],
        "year": 2017,
        "seed": args.seed,
        "plane": args.plane,
        "local_gpu": args.gpu,
        "device_name": device["name"],
        "device_uuid": device["uuid"],
        "driver_version": device.get("driver_version"),
        "memory_total_mib": int(device["memory_total_mib"]),
        "checkpoint_sha256": _sha256(checkpoint),
        "pack_identity_sha256": pack_identity_sha256,
        "pack_verification_sha256": _sha256(Path(args.pack_verification)),
        "code_sha256": code_sha256,
        "runtime": runtime,
        "wall_seconds": float(args.end_ts - args.start_ts),
        "completed_epoch_markers": len(epoch_seconds),
        "steady_epoch_samples": len(steady_epoch_seconds),
        "median_epoch_seconds": median_epoch,
        "epoch_per_hour": 3600.0 / median_epoch,
        "gpu_utilization_median_pct": float(statistics.median(util)),
        "gpu_utilization_peak_pct": float(max(util)),
        "nvidia_memory_peak_mib": float(max(used)),
        "cuda_peak_memory_allocated_mib": (
            float(telemetry.get("cuda_peak_memory_allocated_bytes", 0)) / (1024 ** 2)
        ),
        "cuda_peak_memory_reserved_mib": (
            float(telemetry.get("cuda_peak_memory_reserved_bytes", 0)) / (1024 ** 2)
        ),
        "sample_count": len(util),
        "started_at": datetime.fromtimestamp(args.start_ts).astimezone().isoformat(),
        "ended_at": datetime.fromtimestamp(args.end_ts).astimezone().isoformat(),
        "disclosure": "四卡 seed 不同；硬件比较使用同 path/同年/同几何的稳态 epoch，不以 early-stop 总 epoch 数作速度口径。",
    }
    _atomic_json(Path(args.output), payload)
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def cmd_validate_summary(args: argparse.Namespace) -> int:
    """复用 benchmark 前重算所有不可变身份，拒绝旧 summary/环境漂移。"""
    output = Path(args.output)
    if not output.is_file():
        raise FileNotFoundError(f"benchmark summary 不存在: {output}")
    existing = _read_json(output)
    current_output = output.with_name(
        f"{output.name}.validate.{os.getpid()}.{uuid.uuid4().hex}"
    )
    try:
        summarize_args = argparse.Namespace(**vars(args))
        summarize_args.output = str(current_output)
        summarize_args.start_ts = datetime.fromisoformat(
            str(existing["started_at"])
        ).timestamp()
        summarize_args.end_ts = datetime.fromisoformat(
            str(existing["ended_at"])
        ).timestamp()
        cmd_summarize(summarize_args)
        current = _read_json(current_output)
        immutable = {
            "schema", "launch_id", "path", "variant", "year", "seed",
            "plane", "local_gpu", "device_name", "device_uuid",
            "driver_version", "memory_total_mib", "checkpoint_sha256",
            "pack_identity_sha256", "pack_verification_sha256",
            "code_sha256", "runtime",
        }
        mismatch = {
            key: (existing.get(key), current.get(key))
            for key in sorted(immutable)
            if existing.get(key) != current.get(key)
        }
        if mismatch:
            raise RuntimeError(
                f"benchmark summary 不可变身份漂移: {output} {mismatch}"
            )
    finally:
        current_output.unlink(missing_ok=True)
    print(json.dumps(existing, ensure_ascii=False))
    return 0


def _summary_path(root: Path, path: str, plane: str, gpu: int) -> Path:
    return root / path / f"summary_{plane}_gpu{gpu}.json"


def _safe_slots(row: dict) -> tuple[int, str]:
    total = float(row["memory_total_mib"])
    peak = max(
        float(row["nvidia_memory_peak_mib"]),
        float(row.get("cuda_peak_memory_reserved_mib", 0)),
    )
    util = float(row["gpu_utilization_median_pct"])
    if int(row.get("sample_count", 0)) < 3:
        return 1, "nvidia-smi 有效采样少于3个，保守单槽"
    if int(row.get("steady_epoch_samples", 0)) < 2:
        return 1, "稳态 epoch 样本少于2个，保守单槽"
    if total <= 0 or peak <= 0:
        return 1, "缺有效显存峰值，保守单槽"
    memory_slots = math.floor((0.85 * total) / (1.20 * peak))
    memory_slots = max(1, min(2, memory_slots))
    if util >= 92.0:
        return 1, f"单进程 GPU util={util:.1f}% 已接近饱和"
    if memory_slots < 2:
        return 1, f"1.2x峰值并保留15%显存后仅容纳 {memory_slots} 槽"
    return 2, (
        f"单进程 util={util:.1f}% 且 2×1.2×peak={2 * 1.2 * peak:.0f}MiB "
        f"低于 85% total={0.85 * total:.0f}MiB"
    )


def _load_benchmark_rows(root: Path, path: str, launch_id: str) -> list[dict]:
    rows: list[dict] = []
    for plane in PLANES:
        for gpu in (0, 1):
            summary_path = _summary_path(root, path, plane, gpu)
            if not summary_path.exists():
                raise FileNotFoundError(f"四卡 barrier 缺 summary: {summary_path}")
            row = _read_json(summary_path)
            if row.get("schema") != "aqh.abcm.r4.gpu_benchmark.v2":
                raise RuntimeError(f"benchmark summary schema 过旧: {summary_path}")
            expected_seed = BENCHMARK_OWNER[(plane, gpu)]
            identity = (
                row.get("launch_id"), row.get("path"), row.get("year"), row.get("seed"),
                row.get("plane"), row.get("local_gpu"),
            )
            expected = (launch_id, path, 2017, expected_seed, plane, gpu)
            if identity != expected:
                raise RuntimeError(
                    f"benchmark owner 漂移: {summary_path} {identity} != {expected}"
                )
            if float(row.get("median_epoch_seconds", 0)) <= 0:
                raise RuntimeError(f"benchmark epoch 时间无效: {summary_path}")
            required_bindings = {
                "checkpoint_sha256", "pack_identity_sha256",
                "pack_verification_sha256", "code_sha256", "runtime",
                "driver_version",
            }
            missing = required_bindings - set(row)
            if missing:
                raise RuntimeError(
                    f"benchmark summary 缺不可变绑定 {sorted(missing)}: {summary_path}"
                )
            rows.append(row)
    uuids = [row["device_uuid"] for row in rows]
    if len(set(uuids)) != 4:
        raise RuntimeError(f"四执行设备 UUID 必须唯一: {uuids}")
    return rows


def _inference_assignments(rows: list[dict]) -> list[dict]:
    # 贪心最短预计完成时间；每卡至少拿到一个年份，之后按稳态 epoch 秒数加权。
    ranked = sorted(rows, key=lambda row: float(row["median_epoch_seconds"]))
    assignments = {
        (row["plane"], int(row["local_gpu"])): [] for row in ranked
    }
    load = {key: 0.0 for key in assignments}
    for year, row in zip(INTERNAL_YEARS[:4], ranked, strict=True):
        key = (row["plane"], int(row["local_gpu"]))
        assignments[key].append(year)
        load[key] += float(row["median_epoch_seconds"])
    by_key = {
        (row["plane"], int(row["local_gpu"])): row for row in ranked
    }
    for year in INTERNAL_YEARS[4:]:
        key = min(load, key=load.get)
        assignments[key].append(year)
        load[key] += float(by_key[key]["median_epoch_seconds"])
    return [
        {
            "plane": plane,
            "local_gpu": gpu,
            "years": years,
        }
        for (plane, gpu), years in sorted(assignments.items())
    ]


def cmd_plan(args: argparse.Namespace) -> int:
    benchmark_root = Path(args.benchmark_root)
    launch_id = _validate_launch_id(args.launch_id)
    rows = _load_benchmark_rows(benchmark_root, args.path, launch_id)
    rows_by_owner = {
        (row["plane"], int(row["local_gpu"])): row for row in rows
    }
    capacity: dict[tuple[str, int], int] = {}
    decisions: list[dict] = []
    for key, row in rows_by_owner.items():
        slots, reason = _safe_slots(row)
        capacity[key] = slots
        decisions.append({
            "plane": key[0],
            "local_gpu": key[1],
            "device_uuid": row["device_uuid"],
            "safe_slots": slots,
            "reason": reason,
        })

    assignments: list[dict] = []
    for (plane, gpu), seed in BENCHMARK_OWNER.items():
        assignments.append({
            "plane": plane,
            "local_gpu": gpu,
            "slot": 0,
            "order": 0,
            "path": args.path,
            "seed": seed,
            "years": "2018-2026",
            "reason": "2017 benchmark owner 原卡续接，保持单 seed 年链身份",
        })

    ranked = sorted(rows, key=lambda row: float(row["median_epoch_seconds"]))
    dual = [
        row for row in ranked
        if capacity[(row["plane"], int(row["local_gpu"]))] >= 2
    ]
    target = dual[0] if dual else ranked[0]
    target_key = (target["plane"], int(target["local_gpu"]))
    seed42_slot = 1 if capacity[target_key] >= 2 else 0
    assignments.append({
        "plane": target_key[0],
        "local_gpu": target_key[1],
        "slot": seed42_slot,
        "order": 0 if seed42_slot == 1 else 1,
        "path": args.path,
        "seed": 42,
        "years": "2017-2026",
        "reason": (
            "最快且遥测允许双槽，seed42 与原链并行"
            if seed42_slot == 1
            else "全部设备遥测仅允许单槽，seed42 在最快设备原链后排队"
        ),
    })

    owner_keys = [(item["path"], int(item["seed"])) for item in assignments]
    if len(owner_keys) != len(set(owner_keys)) or set(owner_keys) != {
        (args.path, seed) for seed in SEEDS
    }:
        raise RuntimeError(f"计划未形成五个互斥 seed owner: {owner_keys}")
    payload = {
        "schema": "aqh.abcm.r4.four_gpu_plan.v2",
        "launch_id": launch_id,
        "created_at": datetime.now().astimezone().isoformat(),
        "path": args.path,
        "variant": PATH_VARIANTS[args.path],
        "benchmark_year": 2017,
        "benchmark_owner": [
            {"plane": plane, "local_gpu": gpu, "seed": seed}
            for (plane, gpu), seed in BENCHMARK_OWNER.items()
        ],
        "capacity_decisions": sorted(
            decisions, key=lambda item: (item["plane"], item["local_gpu"])
        ),
        "training_assignments": sorted(
            assignments,
            key=lambda item: (
                item["plane"], item["local_gpu"], item["slot"], item["order"]
            ),
        ),
        "inference_assignments": _inference_assignments(rows),
        "telemetry": sorted(
            rows, key=lambda item: (item["plane"], item["local_gpu"])
        ),
        "constraints": {
            "max_slots_per_local_gpu": 2,
            "memory_target_fraction": 0.85,
            "peak_safety_multiplier": 1.20,
            "saturation_utilization_pct": 92.0,
            "same_seed_years_serial": True,
            "weekly_retrain_forbidden": True,
        },
    }
    _atomic_json(Path(args.output), payload)
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def _read_validated_plan(
    path: Path, *, launch_id: str, expected_path: str | None = None,
) -> dict:
    plan = _read_json(path)
    identity = (plan.get("schema"), plan.get("launch_id"), plan.get("path"))
    expected = (
        "aqh.abcm.r4.four_gpu_plan.v2",
        _validate_launch_id(launch_id),
        expected_path if expected_path is not None else plan.get("path"),
    )
    if identity != expected:
        raise RuntimeError(f"plan 身份漂移: {path} {identity} != {expected}")
    return plan


def cmd_validate_plan(args: argparse.Namespace) -> int:
    output = Path(args.output)
    existing = _read_validated_plan(
        output, launch_id=args.launch_id, expected_path=args.path,
    )
    candidate = output.with_name(
        f"{output.name}.validate.{os.getpid()}.{uuid.uuid4().hex}"
    )
    try:
        cmd_plan(argparse.Namespace(
            path=args.path,
            benchmark_root=args.benchmark_root,
            output=str(candidate),
            launch_id=args.launch_id,
        ))
        current = _read_json(candidate)
        existing_core = {key: value for key, value in existing.items() if key != "created_at"}
        current_core = {key: value for key, value in current.items() if key != "created_at"}
        if existing_core != current_core:
            raise RuntimeError(
                f"plan 与当前四卡 summary 的确定性结果不一致: {output}"
            )
    finally:
        candidate.unlink(missing_ok=True)
    result = {
        "path": str(output),
        "launch_id": args.launch_id,
        "plan_sha256": _sha256(output),
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0


def cmd_slots(args: argparse.Namespace) -> int:
    plan = _read_validated_plan(Path(args.plan), launch_id=args.launch_id)
    pairs = sorted({
        (int(item["local_gpu"]), int(item["slot"]))
        for item in plan.get("training_assignments", [])
        if item.get("plane") == args.plane
    })
    for gpu, slot in pairs:
        print(f"{gpu}\t{slot}")
    return 0


def cmd_tasks(args: argparse.Namespace) -> int:
    plan = _read_validated_plan(Path(args.plan), launch_id=args.launch_id)
    tasks = sorted(
        (
            item for item in plan.get("training_assignments", [])
            if item.get("plane") == args.plane
            and int(item.get("local_gpu")) == args.gpu
            and int(item.get("slot")) == args.slot
        ),
        key=lambda item: int(item["order"]),
    )
    for item in tasks:
        print(f"{item['path']}\t{item['seed']}\t{item['years']}")
    return 0


def cmd_inference(args: argparse.Namespace) -> int:
    plan = _read_validated_plan(Path(args.plan), launch_id=args.launch_id)
    rows = sorted(
        (
            item for item in plan.get("inference_assignments", [])
            if item.get("plane") == args.plane
        ),
        key=lambda item: int(item["local_gpu"]),
    )
    for item in rows:
        years = ",".join(str(year) for year in item["years"])
        print(f"{item['local_gpu']}\t{years}")
    return 0


def _plan_bindings(paths: list[str]) -> list[dict[str, str]]:
    bindings: list[dict[str, str]] = []
    for raw in paths:
        path = Path(raw)
        if not path.is_file():
            raise FileNotFoundError(f"marker 绑定的 plan 不存在: {path}")
        bindings.append({
            "path": str(path.resolve()),
            "sha256": _sha256(path),
        })
    return sorted(bindings, key=lambda row: row["path"])


def cmd_marker(args: argparse.Namespace) -> int:
    payload = {
        "schema": "aqh.abcm.r4.coordination_marker.v2",
        "launch_id": _validate_launch_id(args.launch_id),
        "stage": args.stage,
        "plane": args.plane,
        "path": args.path or None,
        "plans": _plan_bindings(args.plan),
        "created_at": datetime.now().astimezone().isoformat(),
        "pid": os.getpid(),
    }
    _atomic_json(Path(args.output), payload)
    return 0


def cmd_validate_marker(args: argparse.Namespace) -> int:
    marker = _read_json(Path(args.input))
    identity = {
        "schema": marker.get("schema"),
        "launch_id": marker.get("launch_id"),
        "stage": marker.get("stage"),
        "plane": marker.get("plane"),
        "path": marker.get("path"),
        "plans": marker.get("plans"),
    }
    expected = {
        "schema": "aqh.abcm.r4.coordination_marker.v2",
        "launch_id": _validate_launch_id(args.launch_id),
        "stage": args.stage,
        "plane": args.plane,
        "path": args.path or None,
        "plans": _plan_bindings(args.plan),
    }
    if identity != expected:
        raise RuntimeError(
            f"coordination marker 身份漂移: {args.input} {identity} != {expected}"
        )
    print(json.dumps(marker, ensure_ascii=False))
    return 0


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def cmd_weekly_gate(args: argparse.Namespace) -> int:
    round_dir = Path(args.round_dir)
    variant = "weekly_r4_alpha8_risk8"
    checkpoint_root = round_dir / "checkpoints" / "stage1" / variant
    serving_root = round_dir / "results" / "stage1_serving" / variant
    formal = (
        round_dir / "results" / "stage1_formal"
        / f"formal_{variant}_factor.parquet"
    )
    checkpoints = [
        path for path in checkpoint_root.glob("*/seed_*.pt")
        if not path.name.endswith(".resume.pt")
    ]
    resumes = list(checkpoint_root.glob("*/seed_*.resume.pt"))
    scores = list(serving_root.glob("*/seed_*_score.parquet"))
    weak = list(serving_root.glob("*/seed_*_weak.npz"))
    if (len(checkpoints), len(resumes), len(scores), len(weak)) != (50, 0, 50, 50):
        raise RuntimeError(
            "已完成 Weekly 冻结门禁失败: "
            f"ckpt={len(checkpoints)} resume={len(resumes)} "
            f"score={len(scores)} weak={len(weak)}"
        )
    if not formal.is_file() or formal.stat().st_size <= 0:
        raise RuntimeError(f"缺已完成 Weekly formal: {formal}")
    frozen_paths = sorted([*checkpoints, *scores, *weak, formal])
    artifact_stats = [
        {
            "path": str(path.relative_to(round_dir)),
            "size": path.stat().st_size,
            "mtime_ns": path.stat().st_mtime_ns,
        }
        for path in frozen_paths
    ]
    payload = {
        "schema": "aqh.abcm.r4.weekly_frozen_gate.v1",
        "checkpoint_count": 50,
        "serving_score_count": 50,
        "serving_weak_count": 50,
        "formal": str(formal),
        "formal_size": formal.stat().st_size,
        "formal_sha256": _sha256(formal),
        "artifact_stats": artifact_stats,
        "checked_at": datetime.now().astimezone().isoformat(),
    }
    if args.output:
        output = Path(args.output)
        if output.exists():
            frozen = _read_json(output)
            identity = (
                frozen.get("formal_size"), frozen.get("formal_sha256"),
                frozen.get("artifact_stats"),
            )
            current = (
                payload["formal_size"], payload["formal_sha256"],
                payload["artifact_stats"],
            )
            if identity != current:
                raise RuntimeError(
                    f"Weekly formal 冻结身份发生变化: {identity} != {current}"
                )
        else:
            _atomic_json(output, payload)
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def _expand_year_spec(value: str) -> list[int]:
    text = str(value).strip()
    if re.fullmatch(r"\d{4}-\d{4}", text):
        start, end = (int(part) for part in text.split("-", maxsplit=1))
        if end < start:
            raise ValueError(f"非法年份范围: {text}")
        return list(range(start, end + 1))
    if re.fullmatch(r"\d{4}", text):
        return [int(text)]
    raise ValueError(f"无法解析 plan 年份范围: {text!r}")


def _plan_checkpoint_owners(plan: dict) -> dict[tuple[int, int], tuple[str, int]]:
    path = str(plan["path"])
    owners: dict[tuple[int, int], tuple[str, int]] = {}
    for (plane, gpu), seed in BENCHMARK_OWNER.items():
        key = (2017, int(seed))
        owners[key] = (plane, gpu)
    for item in plan.get("training_assignments", []):
        if item.get("path") != path:
            raise RuntimeError(f"plan assignment path 漂移: {item}")
        owner = (str(item["plane"]), int(item["local_gpu"]))
        seed = int(item["seed"])
        for year in _expand_year_spec(str(item["years"])):
            key = (year, seed)
            previous = owners.get(key)
            if previous is not None and previous != owner:
                raise RuntimeError(
                    f"plan checkpoint owner 冲突: {path}/{key} {previous} != {owner}"
                )
            owners[key] = owner
    expected = {(year, seed) for year in INTERNAL_YEARS for seed in SEEDS}
    if set(owners) != expected:
        raise RuntimeError(
            f"plan owner 覆盖不完整: {path} actual={len(owners)} expected={len(expected)}"
        )
    return owners


def cmd_stage1_gate(args: argparse.Namespace) -> int:
    import numpy as np  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415
    import torch  # noqa: PLC0415

    launch_id = _validate_launch_id(args.launch_id)
    round_dir = Path(args.round_dir)
    variants = {
        "weekly": "weekly_r4_alpha8_risk8",
        **PATH_VARIANTS,
    }
    checkpoint_root = round_dir / "checkpoints" / "stage1"
    daily_plan_path = Path(args.daily_plan)
    intraday_plan_path = Path(args.intraday_plan)
    plans = {
        "daily": _read_validated_plan(
            daily_plan_path, launch_id=launch_id, expected_path="daily",
        ),
        "intraday": _read_validated_plan(
            intraday_plan_path, launch_id=launch_id, expected_path="intraday",
        ),
    }
    owners = {path: _plan_checkpoint_owners(plan) for path, plan in plans.items()}
    expected_checkpoints = {
        checkpoint_root / variant / str(year) / f"seed_{seed}.pt"
        for variant in variants.values()
        for year in INTERNAL_YEARS
        for seed in SEEDS
    }
    actual_checkpoints = {
        path for path in checkpoint_root.glob("*/*/seed_*.pt")
        if not path.name.endswith(".resume.pt")
    }
    resumes = list(checkpoint_root.glob("*/*/seed_*.resume.pt"))
    if actual_checkpoints != expected_checkpoints or resumes:
        raise RuntimeError(
            "R4 checkpoint exact-set 失败: "
            f"actual={len(actual_checkpoints)} expected={len(expected_checkpoints)} "
            f"missing={len(expected_checkpoints - actual_checkpoints)} "
            f"unexpected={len(actual_checkpoints - expected_checkpoints)} "
            f"resume={len(resumes)}"
        )
    variant_to_path = {variant: path for path, variant in variants.items()}
    for checkpoint in sorted(actual_checkpoints):
        payload = torch.load(checkpoint, map_location="cpu", weights_only=False)
        manifest = payload.get("manifest", {})
        variant = checkpoint.parents[1].name
        identity = (
            manifest.get("path"), manifest.get("variant"),
            int(manifest.get("model_year", -1)), int(manifest.get("seed", -1)),
            int(manifest.get("alpha_count", -1)), int(manifest.get("risk_count", -1)),
        )
        expected = (
            variant_to_path[variant], variant,
            int(checkpoint.parent.name), int(checkpoint.stem.removeprefix("seed_")),
            8, 8,
        )
        if identity != expected:
            raise RuntimeError(f"checkpoint identity 失败: {checkpoint} {identity} != {expected}")
        logical_path = variant_to_path[variant]
        if logical_path in owners:
            telemetry = manifest.get("telemetry")
            if not isinstance(telemetry, dict):
                raise RuntimeError(f"checkpoint 缺执行面 telemetry: {checkpoint}")
            expected_owner = owners[logical_path][
                (int(checkpoint.parent.name), int(checkpoint.stem.removeprefix("seed_")))
            ]
            try:
                actual_owner = (
                    str(telemetry.get("execution_plane")),
                    int(telemetry.get("physical_gpu_index")),
                )
            except (TypeError, ValueError) as exc:
                raise RuntimeError(
                    f"checkpoint GPU owner 不可解析: {checkpoint} {telemetry}"
                ) from exc
            if telemetry.get("launch_id") != launch_id or actual_owner != expected_owner:
                raise RuntimeError(
                    "checkpoint 实际 owner/launch 与 plan 不一致: "
                    f"{checkpoint} launch={telemetry.get('launch_id')!r} "
                    f"owner={actual_owner} expected=({launch_id!r}, {expected_owner})"
                )

    serving_root = round_dir / "results" / "stage1_serving"
    expected_scores = {
        serving_root / variant / str(year) / f"seed_{seed}_score.parquet"
        for variant in variants.values() for year in INTERNAL_YEARS for seed in SEEDS
    }
    expected_weak = {
        serving_root / variant / str(year) / f"seed_{seed}_weak.npz"
        for variant in variants.values() for year in INTERNAL_YEARS for seed in SEEDS
    }
    actual_scores = set(serving_root.glob("*/*/seed_*_score.parquet"))
    actual_weak = set(serving_root.glob("*/*/seed_*_weak.npz"))
    if actual_scores != expected_scores or actual_weak != expected_weak:
        raise RuntimeError(
            "R4 serving exact-set 失败: "
            f"scores={len(actual_scores)}/{len(expected_scores)} "
            f"weak={len(actual_weak)}/{len(expected_weak)}"
        )
    formal_sums: dict[tuple[str, int], pd.DataFrame] = {}
    formal_seed_counts: dict[tuple[str, int], int] = {}
    for score_path in sorted(actual_scores):
        variant = score_path.parents[1].name
        year = int(score_path.parent.name)
        match = re.fullmatch(r"seed_(\d+)_score\.parquet", score_path.name)
        if match is None:
            raise RuntimeError(f"score 文件名不可解析: {score_path}")
        seed = int(match.group(1))
        score = pd.read_parquet(score_path)
        if (
            score.empty
            or not isinstance(score.index, pd.DatetimeIndex)
            or score.index.has_duplicates
            or not score.index.is_monotonic_increasing
            or score.columns.has_duplicates
            or not bool((score.index.year == year).all())
        ):
            raise RuntimeError(
                f"score 轴/内容门禁失败: {score_path} shape={score.shape}"
            )
        score_values = score.to_numpy()
        if np.isinf(score_values).any():
            raise RuntimeError(f"score 含 ±inf: {score_path}")
        weak_path = score_path.with_name(f"seed_{seed}_weak.npz")
        with np.load(weak_path, allow_pickle=False) as payload:
            required = {
                "weak", "dates", "symbols", "alpha_dim", "risk_dim",
                "variant", "path", "seed", "year",
            }
            missing = required - set(payload.files)
            if missing:
                raise RuntimeError(
                    f"weak 缺字段 {sorted(missing)}: {weak_path}"
                )
            dims = (
                int(payload["alpha_dim"].item()),
                int(payload["risk_dim"].item()),
            )
            weak_values = np.asarray(payload["weak"])
            weak_identity = (
                str(payload["path"].item()),
                str(payload["variant"].item()),
                int(payload["year"].item()),
                int(payload["seed"].item()),
            )
            expected_weak_identity = (
                variant_to_path[variant], variant, year, seed,
            )
            if weak_identity != expected_weak_identity:
                raise RuntimeError(
                    f"weak 身份漂移: {weak_path} "
                    f"{weak_identity} != {expected_weak_identity}"
                )
            expected_shape = score.shape + (16,)
            if dims != (8, 8) or weak_values.shape != expected_shape:
                raise RuntimeError(
                    f"weak 8/8/16 shape 门禁失败: {weak_path} "
                    f"dims={dims} shape={weak_values.shape} expected={expected_shape}"
                )
            weak_dates = np.asarray(payload["dates"]).astype(str)
            weak_symbols = pd.Index(np.asarray(payload["symbols"]).astype(str))
            if not np.array_equal(
                weak_dates, score.index.strftime("%Y%m%d").to_numpy()
            ) or not weak_symbols.equals(pd.Index(score.columns.astype(str))):
                raise RuntimeError(f"weak 与 score 日期/股票轴不一致: {weak_path}")
        if np.isinf(weak_values).any():
            raise RuntimeError(f"weak 含 ±inf: {weak_path}")
        expected_finite = np.broadcast_to(
            np.isfinite(score_values)[:, :, None], weak_values.shape,
        )
        if not np.array_equal(np.isfinite(weak_values), expected_finite):
            raise RuntimeError(f"weak 与 score finite mask 不一致: {weak_path}")
        try:
            np.testing.assert_allclose(
                score_values,
                weak_values[:, :, :8].mean(axis=2),
                rtol=1e-5,
                atol=1e-6,
                equal_nan=True,
            )
        except AssertionError as exc:
            raise RuntimeError(
                f"score != weak alpha mean: {score_path}"
            ) from exc
        if year in FORMAL_YEARS:
            key = (variant, year)
            if key not in formal_sums:
                formal_sums[key] = score.copy()
                formal_seed_counts[key] = 1
            else:
                current = formal_sums[key]
                if not score.index.equals(current.index) or not score.columns.equals(current.columns):
                    raise RuntimeError(
                        f"同 variant/year 五 seed score 轴不一致: {variant}/{year}"
                    )
                formal_sums[key] = current + score
                formal_seed_counts[key] += 1

    formal_root = round_dir / "results" / "stage1_formal"
    expected_formals = {
        formal_root / f"formal_{variant}_factor.parquet"
        for variant in variants.values()
    }
    actual_formals = set(formal_root.glob("formal_*_factor.parquet"))
    if actual_formals != expected_formals:
        raise RuntimeError(
            f"R4 formal exact-set 失败: actual={actual_formals} expected={expected_formals}"
        )
    formal_meta = []
    for formal in sorted(actual_formals):
        frame = pd.read_parquet(formal)
        variant = formal.name.removeprefix("formal_").removesuffix("_factor.parquet")
        years = sorted(set(int(year) for year in frame.index.year))
        if frame.empty or years != list(FORMAL_YEARS):
            raise RuntimeError(f"R4 formal 年份/内容失败: {formal} shape={frame.shape} years={years}")
        expected_parts: list[pd.DataFrame] = []
        for year in FORMAL_YEARS:
            key = (variant, year)
            if formal_seed_counts.get(key) != len(SEEDS):
                raise RuntimeError(
                    f"formal seed 聚合数错误: {variant}/{year} "
                    f"{formal_seed_counts.get(key, 0)} != {len(SEEDS)}"
                )
            expected_parts.append(formal_sums[key] / len(SEEDS))
        expected_formal = pd.concat(expected_parts).sort_index()
        if not frame.index.equals(expected_formal.index) or not frame.columns.equals(
            expected_formal.columns
        ):
            raise RuntimeError(f"formal 与五 seed 均值轴不一致: {formal}")
        try:
            np.testing.assert_allclose(
                frame.to_numpy(), expected_formal.to_numpy(),
                rtol=1e-6, atol=1e-7, equal_nan=True,
            )
        except AssertionError as exc:
            raise RuntimeError(f"formal != 五 seed score 均值: {formal}") from exc
        formal_meta.append({
            "path": str(formal),
            "rows": len(frame),
            "columns": len(frame.columns),
            "first": str(frame.index.min()),
            "last": str(frame.index.max()),
            "sha256": _sha256(formal),
        })
    result = {
        "schema": "aqh.abcm.r4.stage1_gate.v2",
        "launch_id": launch_id,
        "plans": {
            "daily": _sha256(daily_plan_path),
            "intraday": _sha256(intraday_plan_path),
        },
        "checkpoint_count": 150,
        "resume_count": 0,
        "serving_score_count": 150,
        "serving_weak_count": 150,
        "serving_total_count": 300,
        "formal_count": 3,
        "formals": formal_meta,
        "checked_at": datetime.now().astimezone().isoformat(),
        "status": "PASS",
    }
    _atomic_json(Path(args.output), result)
    print(json.dumps(result, ensure_ascii=False))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("inventory")
    p.add_argument("--plane", choices=PLANES, required=True)
    p.add_argument("--expected-pattern", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(func=cmd_inventory)

    p = sub.add_parser("probe")
    p.add_argument("--path", choices=tuple(PATH_VARIANTS), required=True)
    p.set_defaults(func=cmd_probe)

    p = sub.add_parser("summarize")
    p.add_argument("--plane", choices=PLANES, required=True)
    p.add_argument("--path", choices=tuple(PATH_VARIANTS), required=True)
    p.add_argument("--gpu", type=int, choices=(0, 1), required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--start-ts", type=float, required=True)
    p.add_argument("--end-ts", type=float, required=True)
    p.add_argument("--inventory", required=True)
    p.add_argument("--nvidia-csv", required=True)
    p.add_argument("--checkpoint", required=True)
    p.add_argument("--launch-id", required=True)
    p.add_argument("--pack-verification", required=True)
    p.add_argument("--trainer", required=True)
    p.add_argument("--factor", required=True)
    p.add_argument("--coordinator", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(func=cmd_summarize)

    p = sub.add_parser("validate-summary")
    p.add_argument("--plane", choices=PLANES, required=True)
    p.add_argument("--path", choices=tuple(PATH_VARIANTS), required=True)
    p.add_argument("--gpu", type=int, choices=(0, 1), required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--inventory", required=True)
    p.add_argument("--nvidia-csv", required=True)
    p.add_argument("--checkpoint", required=True)
    p.add_argument("--launch-id", required=True)
    p.add_argument("--pack-verification", required=True)
    p.add_argument("--trainer", required=True)
    p.add_argument("--factor", required=True)
    p.add_argument("--coordinator", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(func=cmd_validate_summary)

    p = sub.add_parser("plan")
    p.add_argument("--path", choices=tuple(PATH_VARIANTS), required=True)
    p.add_argument("--benchmark-root", required=True)
    p.add_argument("--launch-id", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("validate-plan")
    p.add_argument("--path", choices=tuple(PATH_VARIANTS), required=True)
    p.add_argument("--benchmark-root", required=True)
    p.add_argument("--launch-id", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(func=cmd_validate_plan)

    p = sub.add_parser("slots")
    p.add_argument("--plan", required=True)
    p.add_argument("--plane", choices=PLANES, required=True)
    p.add_argument("--launch-id", required=True)
    p.set_defaults(func=cmd_slots)

    p = sub.add_parser("tasks")
    p.add_argument("--plan", required=True)
    p.add_argument("--plane", choices=PLANES, required=True)
    p.add_argument("--gpu", type=int, choices=(0, 1), required=True)
    p.add_argument("--slot", type=int, choices=(0, 1), required=True)
    p.add_argument("--launch-id", required=True)
    p.set_defaults(func=cmd_tasks)

    p = sub.add_parser("inference")
    p.add_argument("--plan", required=True)
    p.add_argument("--plane", choices=PLANES, required=True)
    p.add_argument("--launch-id", required=True)
    p.set_defaults(func=cmd_inference)

    p = sub.add_parser("marker")
    p.add_argument("--output", required=True)
    p.add_argument("--stage", required=True)
    p.add_argument("--plane", choices=PLANES, required=True)
    p.add_argument("--launch-id", required=True)
    p.add_argument("--path", choices=tuple(PATH_VARIANTS), default="")
    p.add_argument("--plan", action="append", default=[])
    p.set_defaults(func=cmd_marker)

    p = sub.add_parser("validate-marker")
    p.add_argument("--input", required=True)
    p.add_argument("--stage", required=True)
    p.add_argument("--plane", choices=PLANES, required=True)
    p.add_argument("--launch-id", required=True)
    p.add_argument("--path", choices=tuple(PATH_VARIANTS), default="")
    p.add_argument("--plan", action="append", default=[])
    p.set_defaults(func=cmd_validate_marker)

    p = sub.add_parser("weekly-gate")
    p.add_argument("--round-dir", required=True)
    p.add_argument("--output", default="")
    p.set_defaults(func=cmd_weekly_gate)

    p = sub.add_parser("stage1-gate")
    p.add_argument("--round-dir", required=True)
    p.add_argument("--launch-id", required=True)
    p.add_argument("--daily-plan", required=True)
    p.add_argument("--intraday-plan", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(func=cmd_stage1_gate)
    return parser


def main() -> int:
    args = _parser().parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

"""GPU parallel planning helpers.

This module is intentionally deterministic: it estimates how many independent
GPU worker processes can run at once and how to split a task queue into waves.
It does not launch processes or make business-level scheduling decisions.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
from dataclasses import asdict, dataclass, field
from typing import Sequence

BYTES_PER_MIB = 1024 * 1024


@dataclass(frozen=True)
class GPUDeviceSpec:
    """Observed GPU capacity snapshot."""

    index: int
    name: str = ""
    memory_total_mb: int = 0
    memory_used_mb: int = 0
    utilization_pct: float | None = None

    @property
    def memory_free_mb(self) -> int:
        return max(0, int(self.memory_total_mb) - int(self.memory_used_mb))


@dataclass(frozen=True)
class GPUWorkloadSpec:
    """Independent GPU process workload profile."""

    task_count: int
    memory_per_task_mb: int
    cpu_threads_per_task: int = 2
    reserve_memory_mb: int = 2048
    target_memory_utilization: float = 0.90
    max_parallel_tasks: int | None = None
    cpu_cores: int | None = None

    def validate(self) -> None:
        if self.task_count <= 0:
            raise ValueError("task_count must be positive")
        if self.memory_per_task_mb <= 0:
            raise ValueError("memory_per_task_mb must be positive")
        if self.cpu_threads_per_task <= 0:
            raise ValueError("cpu_threads_per_task must be positive")
        if self.reserve_memory_mb < 0:
            raise ValueError("reserve_memory_mb cannot be negative")
        if not 0 < self.target_memory_utilization <= 1:
            raise ValueError("target_memory_utilization must be within (0, 1]")
        if self.max_parallel_tasks is not None and self.max_parallel_tasks <= 0:
            raise ValueError("max_parallel_tasks must be positive when set")
        if self.cpu_cores is not None and self.cpu_cores <= 0:
            raise ValueError("cpu_cores must be positive when set")


@dataclass(frozen=True)
class GPUProcessSlot:
    """One worker slot bound to one visible GPU."""

    slot_id: int
    device_index: int
    env: dict[str, str]


@dataclass(frozen=True)
class GPUTaskAssignment:
    """Task assigned to a slot in one execution wave."""

    task_name: str
    slot_id: int
    device_index: int
    env: dict[str, str]


@dataclass(frozen=True)
class GPUParallelPlan:
    """Parallel execution plan for independent GPU tasks."""

    task_count: int
    parallel_tasks: int
    waves: int
    per_device_parallelism: dict[int, int]
    estimated_memory_per_device_mb: dict[int, int]
    estimated_memory_utilization: dict[int, float]
    slots: list[GPUProcessSlot]
    batches: list[list[GPUTaskAssignment]]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)


def detect_nvidia_smi() -> list[GPUDeviceSpec]:
    """Read local GPU state through nvidia-smi.

    Returns an empty list when nvidia-smi is unavailable.
    """

    cmd = [
        "nvidia-smi",
        "--query-gpu=index,name,memory.total,memory.used,utilization.gpu",
        "--format=csv,noheader,nounits",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return []
    if result.returncode != 0:
        return []

    devices: list[GPUDeviceSpec] = []
    for line in result.stdout.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 5:
            continue
        try:
            devices.append(
                GPUDeviceSpec(
                    index=int(parts[0]),
                    name=parts[1],
                    memory_total_mb=int(float(parts[2])),
                    memory_used_mb=int(float(parts[3])),
                    utilization_pct=float(parts[4]),
                )
            )
        except ValueError:
            continue
    return devices


def estimate_torch_sequence_vram_mb(
    *,
    batch_size: int,
    seq_len: int,
    input_dim: int,
    hidden_dim: int,
    num_layers: int,
    output_dim: int = 1,
    dtype_bytes: int = 4,
    optimizer_state_multiplier: float = 3.0,
    activation_multiplier: float = 6.0,
    dataloader_buffer_mb: int = 512,
    safety_factor: float = 2.0,
) -> int:
    """Rough per-process VRAM estimate for a GRU-like sequence model.

    The estimate is meant for capacity planning before the first full run. After
    one measured epoch, prefer the observed peak memory as memory_per_task_mb.
    """

    for name, value in {
        "batch_size": batch_size,
        "seq_len": seq_len,
        "input_dim": input_dim,
        "hidden_dim": hidden_dim,
        "num_layers": num_layers,
        "output_dim": output_dim,
        "dtype_bytes": dtype_bytes,
    }.items():
        if value <= 0:
            raise ValueError(f"{name} must be positive")
    if optimizer_state_multiplier < 1:
        raise ValueError("optimizer_state_multiplier must be >= 1")
    if activation_multiplier <= 0:
        raise ValueError("activation_multiplier must be positive")
    if safety_factor <= 0:
        raise ValueError("safety_factor must be positive")

    params = 0
    layer_input_dim = input_dim
    for _ in range(num_layers):
        params += 3 * (layer_input_dim * hidden_dim + hidden_dim * hidden_dim + 2 * hidden_dim)
        layer_input_dim = hidden_dim
    params += hidden_dim * output_dim + output_dim

    param_bytes = params * dtype_bytes * optimizer_state_multiplier
    input_bytes = batch_size * seq_len * input_dim * dtype_bytes
    activation_bytes = batch_size * seq_len * hidden_dim * num_layers * dtype_bytes * activation_multiplier
    total_bytes = (param_bytes + input_bytes + activation_bytes) * safety_factor
    total_mb = math.ceil(total_bytes / BYTES_PER_MIB) + int(dataloader_buffer_mb)
    return max(1, total_mb)


def _capacity_for_device(device: GPUDeviceSpec, workload: GPUWorkloadSpec) -> tuple[int, int, float]:
    target_budget = int(device.memory_total_mb * workload.target_memory_utilization)
    usable_mb = target_budget - device.memory_used_mb - workload.reserve_memory_mb
    capacity = max(0, usable_mb // workload.memory_per_task_mb)
    estimated_used = int(capacity * workload.memory_per_task_mb + device.memory_used_mb)
    util = estimated_used / device.memory_total_mb if device.memory_total_mb else 0.0
    return int(capacity), estimated_used, util


def _build_slots(per_device_parallelism: dict[int, int]) -> list[GPUProcessSlot]:
    slots: list[GPUProcessSlot] = []
    slot_id = 0
    for device_index, count in sorted(per_device_parallelism.items()):
        for local_rank in range(count):
            slots.append(
                GPUProcessSlot(
                    slot_id=slot_id,
                    device_index=device_index,
                    env={
                        "CUDA_VISIBLE_DEVICES": str(device_index),
                        "AQH_GPU_SLOT": str(slot_id),
                        "AQH_GPU_LOCAL_RANK": str(local_rank),
                    },
                )
            )
            slot_id += 1
    return slots


def _build_batches(task_names: Sequence[str], slots: Sequence[GPUProcessSlot]) -> list[list[GPUTaskAssignment]]:
    batches: list[list[GPUTaskAssignment]] = []
    if not slots:
        return batches
    for start in range(0, len(task_names), len(slots)):
        wave: list[GPUTaskAssignment] = []
        for task_name, slot in zip(task_names[start : start + len(slots)], slots, strict=False):
            wave.append(
                GPUTaskAssignment(
                    task_name=task_name,
                    slot_id=slot.slot_id,
                    device_index=slot.device_index,
                    env=slot.env,
                )
            )
        batches.append(wave)
    return batches


def plan_gpu_parallelism(
    devices: Sequence[GPUDeviceSpec],
    workload: GPUWorkloadSpec,
    *,
    task_names: Sequence[str] | None = None,
) -> GPUParallelPlan:
    """Plan process-level GPU parallelism for independent tasks."""

    workload.validate()
    if not devices:
        raise ValueError("at least one GPUDeviceSpec is required")

    warnings: list[str] = []
    per_device_parallelism: dict[int, int] = {}
    estimated_memory_per_device_mb: dict[int, int] = {}
    estimated_memory_utilization: dict[int, float] = {}

    for device in devices:
        capacity, estimated_used, util = _capacity_for_device(device, workload)
        per_device_parallelism[device.index] = capacity
        estimated_memory_per_device_mb[device.index] = estimated_used
        estimated_memory_utilization[device.index] = util
        if capacity == 0:
            warnings.append(
                f"GPU {device.index} has no safe slot under current per-process memory; "
                "plan falls back only if every device has zero capacity."
            )

    total_capacity = sum(per_device_parallelism.values())
    if workload.cpu_cores is not None:
        cpu_capacity = max(1, workload.cpu_cores // workload.cpu_threads_per_task)
        if cpu_capacity < total_capacity:
            warnings.append(f"CPU cap limits parallel tasks from {total_capacity} to {cpu_capacity}.")
        total_capacity = min(total_capacity, cpu_capacity)

    if workload.max_parallel_tasks is not None:
        if workload.max_parallel_tasks < total_capacity:
            warnings.append(
                f"max_parallel_tasks limits parallel tasks from {total_capacity} "
                f"to {workload.max_parallel_tasks}."
            )
        total_capacity = min(total_capacity, workload.max_parallel_tasks)

    if total_capacity <= 0:
        total_capacity = 1
        first = devices[0]
        per_device_parallelism = {d.index: 0 for d in devices}
        per_device_parallelism[first.index] = 1
        estimated_memory_per_device_mb[first.index] = first.memory_used_mb + workload.memory_per_task_mb
        estimated_memory_utilization[first.index] = (
            estimated_memory_per_device_mb[first.index] / first.memory_total_mb
            if first.memory_total_mb
            else 0.0
        )
        warnings.append("No safe GPU slot found; using one process as a measured smoke run.")

    parallel_tasks = min(workload.task_count, total_capacity)
    remaining = parallel_tasks
    normalized_parallelism: dict[int, int] = {}
    for device_index, count in sorted(per_device_parallelism.items()):
        if remaining <= 0:
            normalized_parallelism[device_index] = 0
            continue
        take = min(count, remaining)
        normalized_parallelism[device_index] = take
        remaining -= take
    per_device_parallelism = normalized_parallelism
    device_by_index = {device.index: device for device in devices}
    estimated_memory_per_device_mb = {}
    estimated_memory_utilization = {}
    for device_index, count in per_device_parallelism.items():
        device = device_by_index[device_index]
        estimated_used = int(device.memory_used_mb + count * workload.memory_per_task_mb)
        estimated_memory_per_device_mb[device_index] = estimated_used
        estimated_memory_utilization[device_index] = (
            estimated_used / device.memory_total_mb if device.memory_total_mb else 0.0
        )
    slots = _build_slots(per_device_parallelism)

    if task_names is None:
        task_names = [f"task_{i + 1}" for i in range(workload.task_count)]
    if len(task_names) != workload.task_count:
        raise ValueError("len(task_names) must equal workload.task_count")

    batches = _build_batches(task_names, slots)
    return GPUParallelPlan(
        task_count=workload.task_count,
        parallel_tasks=len(slots),
        waves=len(batches),
        per_device_parallelism=per_device_parallelism,
        estimated_memory_per_device_mb=estimated_memory_per_device_mb,
        estimated_memory_utilization=estimated_memory_utilization,
        slots=slots,
        batches=batches,
        warnings=warnings,
    )


def _parse_task_names(raw: str, task_count: int) -> list[str]:
    if not raw:
        return [f"task_{i + 1}" for i in range(task_count)]
    names = [x.strip() for x in raw.split(",") if x.strip()]
    if len(names) != task_count:
        raise ValueError("--task-names count must match --tasks")
    return names


def _print_plan(plan: GPUParallelPlan) -> None:
    print("GPU parallel plan")
    print(f"  tasks        : {plan.task_count}")
    print(f"  parallel     : {plan.parallel_tasks}")
    print(f"  waves        : {plan.waves}")
    print(f"  per device   : {plan.per_device_parallelism}")
    print(f"  est mem MB   : {plan.estimated_memory_per_device_mb}")
    print(
        "  est mem util : "
        + json.dumps({k: round(v, 3) for k, v in plan.estimated_memory_utilization.items()}, ensure_ascii=False)
    )
    if plan.warnings:
        print("  warnings:")
        for warning in plan.warnings:
            print(f"    - {warning}")
    print()
    for i, wave in enumerate(plan.batches, start=1):
        print(f"wave {i}:")
        for item in wave:
            env = " ".join(f"{k}={v}" for k, v in item.env.items())
            print(f"  slot {item.slot_id} gpu {item.device_index}: {item.task_name} | {env}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan GPU process-level parallelism.")
    parser.add_argument("--tasks", type=int, required=True, help="Number of independent tasks.")
    parser.add_argument("--task-names", default="", help="Comma-separated task names.")
    parser.add_argument("--gpu-total-mb", type=int, default=0, help="GPU total memory in MiB.")
    parser.add_argument("--gpu-used-mb", type=int, default=0, help="Currently used GPU memory in MiB.")
    parser.add_argument("--gpu-name", default="GPU", help="GPU name for display.")
    parser.add_argument("--detect", action="store_true", help="Use local nvidia-smi instead of --gpu-total-mb.")
    parser.add_argument("--per-process-mb", type=int, default=0, help="Measured/estimated memory per worker process.")
    parser.add_argument("--cpu-cores", type=int, default=None, help="Available CPU cores.")
    parser.add_argument("--cpu-threads-per-task", type=int, default=2)
    parser.add_argument("--reserve-mb", type=int, default=2048)
    parser.add_argument("--target-util", type=float, default=0.90)
    parser.add_argument("--max-parallel", type=int, default=None)
    parser.add_argument("--json", action="store_true", help="Print JSON.")
    parser.add_argument("--estimate-rnn", action="store_true", help="Estimate --per-process-mb from RNN shape.")
    parser.add_argument("--batch-size", type=int, default=0)
    parser.add_argument("--seq-len", type=int, default=30)
    parser.add_argument("--input-dim", type=int, default=0)
    parser.add_argument("--hidden-dim", type=int, default=64)
    parser.add_argument("--num-layers", type=int, default=2)
    parser.add_argument("--output-dim", type=int, default=1)
    args = parser.parse_args(argv)

    per_process_mb = args.per_process_mb
    if args.estimate_rnn:
        per_process_mb = estimate_torch_sequence_vram_mb(
            batch_size=args.batch_size,
            seq_len=args.seq_len,
            input_dim=args.input_dim,
            hidden_dim=args.hidden_dim,
            num_layers=args.num_layers,
            output_dim=args.output_dim,
        )
    if per_process_mb <= 0:
        parser.error("--per-process-mb is required unless --estimate-rnn is used")

    devices = detect_nvidia_smi() if args.detect else []
    if not devices:
        if args.gpu_total_mb <= 0:
            parser.error("--gpu-total-mb is required when --detect finds no GPU")
        devices = [
            GPUDeviceSpec(
                index=0,
                name=args.gpu_name,
                memory_total_mb=args.gpu_total_mb,
                memory_used_mb=args.gpu_used_mb,
            )
        ]

    workload = GPUWorkloadSpec(
        task_count=args.tasks,
        memory_per_task_mb=per_process_mb,
        cpu_threads_per_task=args.cpu_threads_per_task,
        reserve_memory_mb=args.reserve_mb,
        target_memory_utilization=args.target_util,
        max_parallel_tasks=args.max_parallel,
        cpu_cores=args.cpu_cores,
    )
    task_names = _parse_task_names(args.task_names, args.tasks)
    plan = plan_gpu_parallelism(devices, workload, task_names=task_names)
    if args.json:
        print(plan.to_json())
    else:
        _print_plan(plan)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

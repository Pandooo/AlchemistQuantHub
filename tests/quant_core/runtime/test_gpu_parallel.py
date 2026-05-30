from __future__ import annotations

from quant_core.runtime.gpu_parallel import (
    GPUDeviceSpec,
    GPUWorkloadSpec,
    estimate_torch_sequence_vram_mb,
    plan_gpu_parallelism,
)


def test_plan_gpu_parallelism_respects_memory_capacity() -> None:
    plan = plan_gpu_parallelism(
        [GPUDeviceSpec(index=0, name="RTX 4090", memory_total_mb=24564, memory_used_mb=0)],
        GPUWorkloadSpec(task_count=10, memory_per_task_mb=4096, reserve_memory_mb=2048),
    )

    assert plan.parallel_tasks == 4
    assert plan.waves == 3
    assert plan.per_device_parallelism == {0: 4}
    assert len(plan.batches[0]) == 4
    assert plan.batches[0][0].env["CUDA_VISIBLE_DEVICES"] == "0"


def test_plan_gpu_parallelism_respects_cpu_capacity() -> None:
    plan = plan_gpu_parallelism(
        [GPUDeviceSpec(index=0, memory_total_mb=24564, memory_used_mb=0)],
        GPUWorkloadSpec(
            task_count=6,
            memory_per_task_mb=2048,
            cpu_threads_per_task=4,
            cpu_cores=8,
        ),
    )

    assert plan.parallel_tasks == 2
    assert plan.waves == 3
    assert any("CPU cap" in warning for warning in plan.warnings)


def test_estimate_torch_sequence_vram_scales_with_batch_size() -> None:
    small = estimate_torch_sequence_vram_mb(
        batch_size=512,
        seq_len=30,
        input_dim=22,
        hidden_dim=64,
        num_layers=2,
        output_dim=64,
    )
    large = estimate_torch_sequence_vram_mb(
        batch_size=4096,
        seq_len=30,
        input_dim=22,
        hidden_dim=64,
        num_layers=2,
        output_dim=64,
    )

    assert small > 0
    assert large > small

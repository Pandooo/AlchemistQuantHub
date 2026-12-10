---
name: aliyun-gpu-queue
description: 阿里云 `aqh-gpu` 协作式整卡队列操作与只读显卡巡检（已合并原 aqh-gpu-queue 与 aliyunGPU 只读巡检，彻底移除 kubectl exec 训练入口）。覆盖队列状态、冒烟、训练提交、日志查看、取消、交互调试与中断续训验证，衔接 auto-compute:dl-train 本地门禁。触发词：/auto-aliyun:aliyun-gpu-queue、aqh-gpu、GPU 队列、GPU 冒烟、GPU 训练。
---

# aliyun-gpu-queue — 阿里云 `aqh-gpu` 协作式整卡队列

> 已合并原 `aqh-gpu-queue` 与 `aliyunGPU`（彻底废弃 `kubectl exec` 直连裸 Pod，仅保留队列与只读巡检）。完整字段与故障排查见 [reference.md](reference.md)，模板见 [examples/](examples/)。

## 一、上卡前两道硬门禁

1. **本地静态门禁与显存预算（`auto-compute:dl-train`）**：在上传代码并提交 `aqh-gpu` 前，须先在本地通过 [[agent/skills/compute/dl-train/SKILL.md|dl-train]] 的 `check_trainer.py`（强制检查 P14：ep 级 `.resume.pt` 断点续训 + GPU 全调度）与 `gpu_budget.py`。
2. **云上目录规范**：
   - `workspace` 统一指向 `/lakebase/panyue/workspace/aqh/{factor,strategy}/<name>`（与本地研究目录同构）；
   - 训练结果、预测分数、评估报告落云上 `rounds/rN/`；日志与临时文件落 `/lakebase/panyue/workspace/aqh/{logs,tmp}/`；
   - 公共底座 `/lakebase/envs/torch29-cu128-py310` 仅在 GPU Pod 容器内运行（ECS 宿主机上不可直调），个人增量依赖装在 `/lakebase/panyue/envs/`。

## 二、核心队列命令（在 `quant02` 执行，经 `aliyun-access` 调度）

```bash
# 1. 核查队列状态与实时空闲卡
aqh-gpu status
cat /lakebase/public/docs/GPU_QUEUE_GUIDE.md

# 2. 提交 5 分钟冒烟（>10 分钟训练强制绑定成功 smoke_id）
aqh-gpu smoke /lakebase/panyue/workspace/aqh/factor/<name>/exploration/job.yaml \
  --key <smoke_idempotent_key> --wait 600

# 3. 绑定 smoke_id 提交正式训练
aqh-gpu submit /lakebase/panyue/workspace/aqh/factor/<name>/exploration/job.yaml \
  --profile <smoke_id> --key <train_idempotent_key>

# 4. 监控、日志、取消、交互调试与续训验收
aqh-gpu list
aqh-gpu get <job_id>
aqh-gpu logs <job_id> --follow
aqh-gpu wait <job_id> --timeout 3600
aqh-gpu cancel <job_id>
aqh-gpu shell --gpus 1 --hours 1 --workspace /lakebase/panyue/workspace/aqh/factor/<name>
aqh-gpu verify-resume <job_id>
```

## 三、标准 `job.yaml` 骨架

```yaml
command: python exploration/train.py --round-dir rounds/r1
workspace: /lakebase/panyue/workspace/aqh/factor/<name>
environment: /lakebase/envs/torch29-cu128-py310
gpus: 1
hours: 4
```

## 四、硬约束与硬件边界

- **配额与隔离**：每人最多 2 个活跃作业、合计 8 卡、20 排队；单作业最多 8 卡且同 Pod；默认不自动重跑。
- **硬件红线**：Pod 根盘约 10 GiB 且临时，`/dev/shm` 仅 64 MiB —— DataLoader 设 `num_workers=0`，多卡通信设 `NCCL_SHM_DISABLE=1`，CPU 线程设 `OMP_NUM_THREADS=8`；checkpoint 与输出全部写 `/lakebase/panyue/`。
- **严禁绕过队列**：禁止 `kubectl exec`、切 `root`/`sudo`、自行 `nohup` 跑训练，或操作 `/lakebase/ops/gpu-queue/`。
- **与 `aliyun-cloud-run` 衔接**：端到端上云同步、冒烟、结果落盘与轻量回拉编排由 [[agent/skills/aliyun/aliyun-cloud-run/SKILL.md|aliyun-cloud-run]] 统筹调用本 skill。

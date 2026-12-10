---
name: aliyun-cloud-run
description: 阿里云研究任务上云执行编排入口。负责本地研究代码同步至 /lakebase/panyue/workspace/aqh/、云上 CPU 长跑作业与 GPU 冒烟/训练编排（调用 aliyun-access 与 aliyun-gpu-queue）、统一约束中间产物/日志/测试落 workspace/aqh/{tmp,logs,tests}/、计算结果落云上 workspace/aqh/{factor,strategy}/.../rounds/rN/ 以及轻量报告回拉本地。触发词：/auto-aliyun:aliyun-cloud-run、上云跑、上云冒烟、同步代码到阿里云、拉回云上结果。
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
---

# aliyun-cloud-run — 阿里云上云同步、冒烟与正式计算编排

> 上游：`auto-factor` / `auto-strategy` 的 `construct` 阶段完成；
> 下游：[[agent/skills/aliyun/aliyun-access/SKILL.md|aliyun-access]]（连机/传码/CPU 托管）、[[agent/skills/aliyun/aliyun-gpu-queue/SKILL.md|aliyun-gpu-queue]]（GPU 队列）、[[agent/skills/compute/dl-train/SKILL.md|dl-train]]（深度学习上云前本地门禁）。

---

## 一、云上工作区与产物落点契约（硬约束）

| 内容 | 云上唯一落点 | 本地同步策略 |
|---|---|---|
| 研究代码（事实源在本地） | `/lakebase/panyue/workspace/aqh/{factor,strategy}/<name>/` | 本地修改 → 单向推送到云上（小包 `upload` / 大包 SFTP + SHA-256 对账） |
| **计算结果（事实源在云上）** | `/lakebase/panyue/workspace/aqh/{factor,strategy}/<name>/rounds/rN/` | CPU 与 GPU 作业结果均写云上 `rounds/rN/`；**本地仅回拉轻量报告、指标 JSON 与图表**，不搬运大权重/大分数表 |
| 作业日志 | `/lakebase/panyue/workspace/aqh/logs/<module>_<name>_rN_<ts>.log` | 留在云上，按需 `tail` 或回拉摘要 |
| 中间产物 / 临时缓存 | `/lakebase/panyue/workspace/aqh/tmp/` | 留在云上，定期清理 |
| 云上临时测试脚本 | `/lakebase/panyue/workspace/aqh/tests/` | 与本地根目录 `tests/` 同名统一，不入 git |

## 二、标准上云 4 步流程

### Step 1：前置检查（本地）
1. 核对 `SPEC.md` 已与当前代码一致（`docs/harness/spec-and-data-discipline.md`），且 `EVOLUTION.jsonl` 已 `add` 本轮试验记录。
2. 若含深度模型训练（`train_*.py`），**强制**先通过 `auto-compute:dl-train` 两道本地硬门禁（`check_trainer.py` + `gpu_budget.py`），确认具 ep 级 `.resume.pt` 续训与 GPU 全调度（P14）。

### Step 2：代码同步至 `quant02`
经 [[agent/skills/aliyun/aliyun-access/SKILL.md|aliyun-access]] 确认已连接 `quant02`（`--line 2`）：
- 小包（≤ 4 MiB）：`aqh_bastion.py upload <paths...>`，自动落 `/lakebase/panyue/workspace/aqh/`；
- 大包（> 4 MiB）：`tar --exclude=__pycache__` 后经 SFTP 上传并两端核对 SHA-256。

### Step 3：冒烟测试与正式推进
- **CPU 任务**（数据准备、传统因子计算、轻回测、评估）：
  - 先跑小样本冒烟，日志写 `/lakebase/panyue/workspace/aqh/logs/`；
  - 预计 ≥ 5 分钟的长跑任务必须走 `aqh_bastion.py launch --job <id> '<cmd>'`，严禁 `run` 前台阻塞。
- **GPU 任务**（深度模型训练 / 推理）：
  - 严格转交 [[agent/skills/aliyun/aliyun-gpu-queue/SKILL.md|aliyun-gpu-queue]]：`job.yaml` 的 `workspace` 指向 `/lakebase/panyue/workspace/aqh/{factor,strategy}/<name>`，先 `aqh-gpu smoke` 验证显存与耗时，再 `aqh-gpu submit --profile <smoke_id>` 跑全量；
  - 训练 checkpoint、预测分数与评估产物全部落入云上 `rounds/rN/`（严禁写 Pod 根盘）。

### Step 4：轻量结果回拉与对齐交接
1. 作业终态 `done`（或 CPU exit=0）且业务产物校验通过后，仅将 `rounds/rN/` 下的轻量报告（`BACKTEST_REPORT.md`、`metrics.json`、关键图表等）回拉至本地对应 `rounds/rN/`。
2. 在本地更新 `EVOLUTION.jsonl`（`quant_core.evolution update`），交回 `auto-factor` / `auto-strategy` 的 `align` 阶段。

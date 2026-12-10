---
name: aliyun-cloud-run
description: 阿里云研究任务上云执行编排入口。负责本地研究代码同步至 /lakebase/<user>/workspace/<project>/、云上 CPU 长跑作业与 GPU 冒烟/训练编排（调用 aliyun-access 与 aliyun-gpu-queue）、统一约束中间产物/日志/测试落 workspace/<project>/{tmp,logs,tests}/、计算结果落云上 workspace/<project>/{factor,strategy}/.../rounds/rN/ 以及轻量报告回拉本地。触发词：/auto-aliyun:aliyun-cloud-run、上云跑、上云冒烟、同步代码到阿里云、拉回云上结果。
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
---

# aliyun-cloud-run — 阿里云上云同步、冒烟与正式计算编排

> 上游：本地研究代码与规约准备完成（如 `auto-factor` / `auto-strategy` 的 `construct` 阶段，或任意本地研究项目）；
> 下游：[[aliyun-access/SKILL.md|aliyun-access]]（连机/传码/CPU 托管）、[[aliyun-gpu-queue/SKILL.md|aliyun-gpu-queue]]（GPU 队列）、[[dl-train/SKILL.md|dl-train]]（深度学习上云前本地门禁）。
> SPEC 对齐、数据妥协禁令与消费纪律详见 [references/spec-and-data-discipline.md](references/spec-and-data-discipline.md)。

---

## 一、云上工作区与产物落点契约（硬约束）

| 内容 | 云上唯一落点 | 本地同步策略 |
|---|---|---|
| 研究代码（事实源在本地） | `/lakebase/<user>/workspace/<project>/{factor,strategy}/<name>/` | 本地修改 → 单向推送到云上（小包 `upload` / 大包 SFTP + SHA-256 对账） |
| **计算结果（事实源在云上）** | `/lakebase/<user>/workspace/<project>/{factor,strategy}/<name>/rounds/rN/` | CPU 与 GPU 作业结果均写云上 `rounds/rN/`；**本地仅回拉轻量报告、指标 JSON 与图表**，不搬运大权重/大分数表 |
| 作业日志 | `/lakebase/<user>/workspace/<project>/logs/<module>_<name>_rN_<ts>.log` | 留在云上，按需 `tail` 或回拉摘要 |
| 中间产物 / 临时缓存 | `/lakebase/<user>/workspace/<project>/tmp/` | 留在云上，定期清理 |
| 云上临时测试脚本 | `/lakebase/<user>/workspace/<project>/tests/` | 与本地根目录 `tests/` 同名统一，不入 git |

## 二、标准上云 4 步流程

### Step 1：前置检查（本地）
1. 核对 `SPEC.md` 已与当前代码一致（详见 [references/spec-and-data-discipline.md](references/spec-and-data-discipline.md)）；若项目维护 `EVOLUTION.jsonl` 试验台账，先登记本轮试验记录。
2. 若含深度模型训练（`train_*.py`），**强制**先通过 [[dl-train/SKILL.md|dl-train]] 本地门禁检查（`check_trainer.py` + `gpu_budget.py`），确认具备 ep 级 `.resume.pt` 断点续训与 GPU 全调度。

### Step 2：代码同步至 `quant02`
经 [[aliyun-access/SKILL.md|aliyun-access]] 确认已连接 `quant02`（`--line 2`）：
- 小包（≤ 4 MiB）：调用 [[aliyun-access/SKILL.md|aliyun-access]] 的 `upload <paths...>` 子命令，自动落 `/lakebase/<user>/workspace/<project>/`；
- 大包（> 4 MiB）：`tar --exclude=__pycache__` 后经 SFTP 上传至 `/lakebase/<user>/workspace/<project>/` 并两端核对 SHA-256。

### Step 3：冒烟测试与正式推进
- **CPU 任务**（数据准备、传统因子计算、轻回测、评估）：
  - 先跑小样本冒烟，日志写 `/lakebase/<user>/workspace/<project>/logs/`；
  - 预计 ≥ 5 分钟的长跑任务必须经 [[aliyun-access/SKILL.md|aliyun-access]] 的 `launch --job <id> '<cmd>'` 后台托管，严禁 `run` 前台阻塞。
- **GPU 任务**（深度模型训练 / 推理）：
  - 严格转交 [[aliyun-gpu-queue/SKILL.md|aliyun-gpu-queue]]：`job.yaml` 的 `workspace` 指向 `/lakebase/<user>/workspace/<project>/{factor,strategy}/<name>`，先执行整卡队列 `smoke` 冒烟验证显存与耗时，再绑定 `<smoke_id>` 执行 `submit` 提交全量训练；
  - 训练 checkpoint、预测分数与评估产物全部落入云上 `rounds/rN/`（严禁写 Pod 根盘）。

### Step 4：轻量结果回拉与对齐交接
1. 作业终态 `done`（或 CPU exit=0）且业务产物校验通过后，仅将 `rounds/rN/` 下的轻量报告（`BACKTEST_REPORT.md`、`metrics.json`、关键图表等）回拉至本地对应 `rounds/rN/`。
2. 若项目维护本地 `EVOLUTION.jsonl` 台账，同步更新本轮结果，交回上游研究流程的对齐（align）阶段。

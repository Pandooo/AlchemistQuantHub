---
name: aqh-gpu-queue
description: 通过本人阿里云堡垒机账号登录 quant01 或 quant02，在个人 CPU 账号下使用 aqh-gpu 协作式整卡队列进行 GPU 环境检查、冒烟、训练和推理提交、日志查询、取消、交互调试及中断续训验证。适用于用户要求使用阿里云 GPU、Blackwell、GPU 训练、aqh-gpu 或整卡排队；研究任务不使用 root、kubectl exec、旧 GPU HTTP 执行入口或自行 nohup。供研究员内部共享，不包含凭据或管理员工具。
---

# AQH GPU 队列使用（研究员共享版）

版本：1.0.0。依据已验收的队列版本 `v1-20261208-a` 整理。仅限团队内部分享，包含内部地址，不公开发布。

## 适用边界与安装

- 本 skill 指导使用已安装在 CPU 研究机上的 `aqh-gpu`，不部署服务、不申请权限、不修改研究代码的业务参数。
- 将整个 `aqh-gpu-queue` 文件夹复制到本人 `~/.qoder/skills/`，或工作项目的 `.qoder/skills/`。Windows 个人目录为 `%USERPROFILE%/.qoder/skills/aqh-gpu-queue/`。保留相对目录，不只复制 `SKILL.md`；已有同名目录时先确认是否替换。
- 新会话中可要求助手“使用 aqh-gpu-queue 查看我的 GPU 队列”。若 IDE 尚未发现，先让助手读取本文件；不将手动读取声称为已自动安装。
- 本包不附本地 SSH 自动化客户端；需要本人的 SSH 客户端、堡垒机权限和 CPU 系统账号。GPU CLI、PyYAML 和 PyTorch 在远端，不要求本地安装它们，也不依赖原项目仓库或作者个人技能。
- 已有个人 ECS 连接技能可用于连接和传文件，但必须核实登录的是本人 CPU 账号。旧 `aliyunGPU/gpu.py` 默认 Pod 执行及作者 root 会话不能作为研究执行入口。
- 详细字段、配额、续训和故障处理见 [reference.md](reference.md)；环境冒烟见 [demo.py](examples/demo.py)、[job.yaml](examples/job.yaml)，真实训练骨架见 [train.job.yaml](examples/train.job.yaml)。

## 1. 先确认身份与连接

先明确：本人 CPU 用户名、获授权的资产、workspace、入口、GPU 数和预计时长。不得默认使用作者账号、root 或他人目录。

连接优先复用已有本人会话。需要新建时，在本机交互终端执行：

```bash
ssh -p 60022 -o HostKeyAlias=cnlindvhpy-public.bastionhost.aliyuncs.com <本人堡垒机账号>@47.116.142.27
```

- 密码在本人终端输入，不通过聊天、命令参数、文件或工具日志传递。仅在出现当前 MFA 提示后输入验证码，不提前索要、不记录；约两分钟过期时重新确认连接状态。
- 首次 SSH 指纹应向管理员核对；指纹变更时停止，不禁用主机密钥校验。
- 在 koko 菜单选择本人可见的 `quant01-172.16.0.208` 或 `quant02-172.16.0.209`，再选本人系统账号。不要套用他人的菜单行号、账号 001 或 root 入口。
- quant02 覆盖全部 14 账号；quant01 只支持已有 6 账号，以实际授权为准。堡垒机用户名可能与 CPU 用户名不同。
- 无交互输入能力时请用户在本人终端完成登录或提供已授权连接；不能读取其他技能的凭据文件或借用管理员 hub。

以下所有 `aqh-gpu` / Linux 文件命令均在本人 CPU 机执行，不在 Windows 本机，也不在直接进入的 Pod 中执行。命令中的 `<user>`、`<job_id>`、`<成功smoke_id>` 和键等占位符必须先替换，不能原样执行。

```bash
hostname
id
command -v aqh-gpu
aqh-gpu status
cat /lakebase/public/docs/GPU_QUEUE_GUIDE.md
```

检查实际 UID/GID 是否对应本人。root、错账号、错主机、CLI 缺失或网关失败均停止并联系管理员；不得 `sudo`、`su`、部署服务或切换到旧执行入口。

## 2. 准备本人工作区和作业

唯一研究执行路径：本人 CPU 账号 → 本机身份网关 → 8444 机器 mTLS 队列 → Pod 普通 UID 监督器。研究员不持有机器证书、个人 Bearer token 或 Kubernetes 权限。

- workspace 必须在 `/lakebase/<本人CPU用户名>/workspace/` 下；公共底座为 `/lakebase/envs/torch29-cu128-py310`，个人环境仅在本人 `/lakebase/<user>/envs/` 下。
- 代码、日志、checkpoint、HF/torch 缓存持久化到本人 `/lakebase` 目录；不写公共环境、运维目录或他人目录。
- 先在本地准备入口，通过本人已授权的文件传输方式放到 CPU 机同一 workspace。不要假设堡垒机支持普通 `scp`/公网直连；已有团队 ECS 上传工具须先核实连接 UID 和目标归属。
- 初次可将包内 `examples/demo.py` 和 `examples/job.yaml` 放入本人 workspace 的新子目录 `gpu-demo`，将 YAML 的 `<user>` 替换为真实 CPU 用户名。demo 只是短时矩阵算子自检，不是业务训练或吞吐基准。
- 未有用户的训练授权时，仅说明模板；不能因安装 skill 就自动占卡。

真实训练参考：

```yaml
command: python train.py
workspace: /lakebase/<user>/workspace/my-experiment
entry_files: [train.py]
environment: /lakebase/envs/torch29-cu128-py310
gpus: 1
walltime: 3600
estimated_minutes: 60
resumable: false
allow_restart: false
shareable: false
```

字段必须与实际任务一致。`walltime` 为秒、`estimated_minutes` 为分钟；如实填写，不靠压低预计时长绕过门禁。`entry_files` 列出需要绑定的入口及关键配置，CLI 自动计算 SHA-256，不手工伪造摘要。

## 3. 先冒烟，再提交

```bash
aqh-gpu smoke /lakebase/<user>/workspace/my-experiment/job.yaml --key <本次固定冒烟键> --wait 600
```

1. 记录返回的 `id` 和幂等键；`queued` 只表示排队，`--wait 600` 不是资源到位承诺。
2. 用 `get` 确认 `state=done`，再读日志确认实际 CUDA 算子、入口、环境和卡数正常。只有 `cuda.is_available()` 或命令返回 0 不足以证明训练正确。
3. 用同一 YAML 及成功 smoke 的 `id` 提交正式任务：

```bash
aqh-gpu get <smoke_id>
aqh-gpu logs <smoke_id>
aqh-gpu submit /lakebase/<user>/workspace/my-experiment/job.yaml --profile <成功smoke_id> --key <本次固定训练键>
```

重要：smoke 执行同一个 `command`，最多 300 秒，**不会自动给业务入口添加 `--smoke`、减少 epoch 或 batch**。长训练入口应通过 `AQH_GPU_JOB_KIND=smoke` 识别已约定的短时自检分支（包内 demo 有示例）；增加此分支需遵守用户的研究规范。不能换一个不同的测试脚本冒充正式入口的成功 smoke。

预计超过 10 分钟的训练须绑定本人成功 smoke；命令、workspace、环境、卡数、入口摘要、续训声明须匹配，任一变化都重跑 smoke。环境依赖原地变动也应重测；入口哈希不等于整个依赖环境的快照。

网络超时或提交回执丢失时，先 `list/get`，用原 YAML、原 profile 和同一幂等键重试。不能换键重复提交；修改 spec 后再用旧键会冲突。smoke 和正式训练使用不同的键。

## 4. 观察、等待与取消

```bash
aqh-gpu list
aqh-gpu get <job_id>
aqh-gpu logs <job_id> --follow
aqh-gpu wait <job_id> --timeout 600
# 仅在用户要求取消该本人作业时执行
aqh-gpu cancel <job_id>
```

- 普通研究员仅操作本人作业，不使用 `list --all`、`pause`、`resume` 等管理员流程。
- 等待超时、停止日志跟随、CPU 端 Ctrl-C 或 SSH 断开不取消已提交作业；walltime 到期或明确取消才终止。
- `wait` 返回 JSON 后仍检查 `state/result`；`wait` 命令返回 0 不保证作业成功。训练成功需终态 `done` 及业务产物验收。
- `recovering`/状态未知时保留原作业，不自行清租约、kill 进程或重跑。联系管理员并提供本人 job_id、时间和脱敏错误。
- 用 CLI 读取权威日志，不尝试直接读取受保护的 `/lakebase/ops/gpu-queue/`；个人副本不是权威状态。不要把 hub 传输请求 ID 当成队列 job_id。

## 5. 交互调试也先排队

在有 TTY 的本人 CPU 终端执行：

```bash
aqh-gpu shell --gpus 1 --hours 1 --workspace /lakebase/<user>/workspace/my-experiment
# Ctrl-] 仅 detach，仍占卡；再次接入
aqh-gpu attach <shell_job_id>
```

无 TTY 的助手连接用 `shell --no-attach` 提交并记录 ID，让用户在交互终端 `attach`。shell 也受整卡配额和最长 2 小时限制；不再需要时用 `exit` 正常结束，或按用户要求取消，不让脱离的 shell 一直占卡。

仅在获分配的 shell 内做 GPU 运算；使用底座 Python，保持队列注入的 `CUDA_VISIBLE_DEVICES`。不指定物理卡号、不覆盖它、不在 CPU 机直接运行训练，也不自行后台 `nohup` 逃离监督。

## 6. 环境与失败边界

- 两 Pod 各 8× NVIDIA RTX PRO 5000 72GB Blackwell（sm_120），共 16 卡；单作业 1–8 整卡且同一 Pod，无同卡共享、MPS 或跨 Pod 训练。
- 每人最多 2 个运行作业、合计 8 卡、20 个排队；训练最长 24 小时。空闲和预计等待必须实时查 `status`，不得沿用验收时 16 卡空闲的历史状态。
- 底座 PyTorch 2.9.1+cu128；不要使用镜像 `/opt/ac2/bin/python` 的旧 torch。实际运算失败时报告错误，不自行升级公共底座。
- `/dev/shm` 约 64 MiB，默认 `NCCL_SHM_DISABLE=1`。DataLoader 优先 `num_workers=0`；业务参数或数据范围的变更需用户确认。
- Pod 无公网。装包仅限本人合规增量环境，使用内网镜像，详见 reference；不要临时创建不兼容 Blackwell 的环境或重复安装整套 torch。
- 默认 `allow_restart=false`。自动重排需用户明确授权并先通过实际中断续训验证；不因有 checkpoint 文件就宣称可恢复，具体流程见 reference。
- 整卡租约和 UID 降权是协作式隔离，不是设备级恶意用户安全沙盒。不可见卡不代表设备访问权限被硬隔离。
- 不删除、重建、重启 Pod，不读取机器私钥/token，不调用旧 8443 `/v1/run`，不执行 `kubectl exec`、`sudo`、全局进程清理或控制面重启。

## 交付口径

报告本人账号、CPU 机、job_id、幂等键、状态、卡数、smoke_id、产物位置及下一条安全命令。仍排队/运行就如实写明，禁止提前声称成功；不附密码、MFA、机器证书、他人信息或原始敏感日志。

本共享包只做离线结构/模板验证，不表示已在接收者机器安装或登录验收。上游上线记录为 37 项回归与 64 项现场检查；这些是队列的历史验收，不是每位接收者的权限或模型效果保证。实时规范优先阅读 `/lakebase/public/docs/GPU_QUEUE_GUIDE.md`、`/lakebase/public/docs/AGENT_GUIDE.md`。

## 与 AQH `dl-train` 门禁及 `aliyuncs` 的衔接

1. **上卡前两道本地硬门禁（`auto-compute:dl-train`）**：在上传代码并提交 `aqh-gpu smoke` / `submit` 前，先在本地执行 [dl-train](../../compute/dl-train/SKILL.md) 的两道门禁，确保不浪费共享整卡配额：
   ```bash
   # 1. 静态门禁：校验断点续训、原子替换、4 类 RNG 恢复、全 GPU 取样、关梯度推理
   .venv/bin/python3 agent/skills/compute/dl-train/scripts/check_trainer.py <train_script.py>
   # 2. 显存预算（RTX PRO 5000 72GB Blackwell = 73415 MiB）
   .venv/bin/python3 agent/skills/compute/dl-train/scripts/gpu_budget.py <pack_dir/meta.json> --gpu-mib 73415
   ```
2. **Smoke 分支与原子续训对齐**：训练入口按 `AQH_GPU_JOB_KIND=smoke` 走短时自检分支，同时按 `dl-train` 规范每轮原子落盘 `<ckpt>.resume.pt`（含 4 类 RNG 状态），以便在需要开启 `allow_restart=true` 时顺利通过中断续训验收。
3. **本机自动化远端提交**：本机已配置 [aliyuncs](../aliyuncs/SKILL.md) 钥匙串 TOTP 时，可通过 `aqh_bastion.py run 'aqh-gpu status|smoke|submit|list|get|logs ...'` 在本人 CPU 账号上直接操作队列，无需手动反复输入 MFA。

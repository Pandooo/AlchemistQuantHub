---
name: aliyuncs
description: >-
  阿里云堡垒机 (Bastion Host) 远端运维工具。`connect` 一条命令全自动完成「本地钥匙串 TOTP
  过 MFA → curses 资产菜单选跳板机 (quant01/quant02, panyue 直登)」, 维持跨多次工具调用的活会话,
  `gpu` 经 `sudo -n kubectl exec` 进 ACK GPU Pod (2×8 RTX PRO 5000),
  掉线自动重连 (keeper 守护可保持长期在线)。Lakebase 共享存储：代码、matrix/cache/产物写个人
  overlay，raw 整体链接团队公共 `/lakebase/data/raw`，远端计算。触发词：
  /auto-compute:aliyuncs、阿里云堡垒机、bastion、云子运维、aliyuncs、堡垒机连机、lakebase、
  GPU Pod。当需要连接阿里云堡垒机后面的团队资产机做远端运维 (跑命令 / 上传代码 / 查环境 /
  长跑调度), 或需要一个能跨工具调用保持交互式 SSH 会话的通道时, 使用本 skill;
  不要自写 ssh 一次性命令 (堡垒机是 MFA + 交互菜单, 一次性 ssh 无法表达)。
argument-hint: '[connect|keeper start|stop|status|run "<cmd>"|launch --job <id> "<cmd>"|jobs --job <id>|signal --job <id> --sig CONT|upload <small-paths...>|screen|status|logout|login|mfa --code-stdin] [--remote panyue] [--session default|<name>]'
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
# ── 流程编排 ──
phase: forward
depends-on:
  - "config/auto_compute.yaml#aliyuncs.remotes.<remote>.ssh 存在 (host/port/user/mfa_source/run_as/keepalive/session/machines)"
  - "config/auto_compute.yaml#aliyuncs.lakebase 存在 (cloud_host_mount/gpu_pod_mount/personal_ns)"
  - "macOS 登录钥匙串含 TOTP 密钥 (service com.alchemistquanthub.aliyuncs.totp / account aliyuncs; `mfa_totp.py status` 校验)"
produces:
  - "logs/bastion/<remote>[/<session>]/ (会话 IPC: in.fifo + out.log + daemon.pid; gitignore, 非持久)"
  - "远端命令的 stdout/stderr + 退出码 (回收到本地, 不落 matrix/cache)"
  - "远端 Lakebase 上的代码部署 (ECS / GPU Pod 统一个人目录 /lakebase/panyue/aqh/)"
skip-allowed: true
---

# /auto-compute:aliyuncs — 阿里云堡垒机远端运维 (4-hop + Lakebase)

> **适用场景**: 连接阿里云堡垒机后面的团队资产机做远端运维 —— 跑命令、上传代码、查环境、调度长跑。堡垒机是**交互式**的 (先 MFA, 再从 vim 式资产菜单选机), 一次性 `ssh host cmd` 无法表达, 必须维持一个**活会话**。
>
> **拓扑** (2026-11-27 管理员《GPU 访问指南》+ 真机实测): `[laptop] → [堡垒机 cnlindvhpy (TOTP MFA)] → 跳板机 ECS (001 quant01 / 002 quant02, panyue 直登) → sudo -n kubectl exec → GPU Pod (nffund-pod-0 / nffund-pod-1)`
> - **跳板机 ECS** (两台同为 ecs.r8i.8xlarge, 32 vCPU / 247 GiB, **本机无 GPU**): CPU/内存型重计算 (matrix 构建、DQ、打包) + 进 GPU Pod 的入口。001 是默认机 (`/lakebase` 挂载、个人目录可写、聚源同步客户端在此)
> - **GPU Pod**: ACK 集群 `nffund` 命名空间两个**裸 Pod**, 各 **8× RTX PRO 5000 72GB Blackwell** (sm_120) / 240 vCPU / 1.3 TB 内存, 训练容器 `openclip`; Python 必须用 `/lakebase/envs/torch29-cu128-py310` (见 §6)
> - **个人账户纪律**: 资产以 panyue 直接登录 (若某资产以 root 落地, `connect` 自动 `su - panyue` 并 whoami 校验); panyue 有 NOPASSWD sudo, **仅用于 `sudo -n kubectl`** (集群凭据只在 root 下), 不用 sudo 改文件属主/系统配置
> - **Lakebase 共享存储**: 001 与 GPU Pod 挂在 `/lakebase` (PolarFS 1.0 PB); 002 挂在 `/mnt/lakebase` 且账号 uid 与 001 不一致 (见 §6), 默认不在 002 上读写 Lakebase
>
> **与 [[agent/skills/compute/featurize/SKILL.md|featurize]] 的分工**: featurize 是「打包代码+数据 → 云 GPU 跑训练 → 回收」的独立批处理流水线; 本 skill 是**团队共享基础设施上的交互式远端运维层** —— SSH 连接、代码上传、指令交互、远端数据计算。
>
> **一句话**: SSH 链接服务、只做代码上传和指令交互、使用远端数据计算。

## §1 核心机制 —— 为什么要持久会话守护进程

标准 `Bash` 工具每次调用都是独立子进程, shell 状态不跨调用存活; 而堡垒机需要一个**跨调用存活的交互式 PTY**:

- **登录是交互式的**: `ssh` → `Please Input Mfa Code` → curses 资产菜单 → 资产 root shell → `su - panyue`, 全程需要一个真 TTY。
- **运维是多步的**: agent 要在**连接活跃期**分多次工具调用持续 send 命令、read 输出。

解法 ([[agent/skills/compute/aliyuncs/scripts/bastion_session.py|bastion_session.py]], 纯 stdlib, 符合 P11): 一个 **detach 的守护进程**把 `ssh` 会话持在本地 `pty` 里, 通过磁盘上的 **FIFO 喂键入 + 日志文件收输出**。守护进程与 ssh 子进程在多次独立工具调用间存活, 每个子命令只是与它通信; 写 PTY 的命令经 `io.lock` 串行。

```
┌─ Bash 调用 #1 ─┐   ┌─ Bash 调用 #2 ─┐   ┌─ keeper (后台) ─┐
│ connect        │   │ run "..."      │   │ 每 30s 体检/重连 │
└───────┬────────┘   └───────┬────────┘   └───────┬────────┘
        │   io.lock 串行 → send/read via FIFO+log │
        ▼                    ▼                     ▼
   ┌──────────────── 守护进程 (pty ⇄ ssh) 持续存活 ────────────────┐
   │  logs/bastion/<remote>/{in.fifo, out.log, daemon.pid, io.lock}  │
   │                                                                  │
   │  ssh → [堡垒机 TOTP] → [资产 001 root] → su - panyue (工作 shell) │
   └──────────────────────────────────────────────────────────────────┘
```

## §2 入口指令

统一入口 [[agent/skills/compute/aliyuncs/scripts/bastion.py|bastion.py]] (封装已验证的登录配方), 底层 [[agent/skills/compute/aliyuncs/scripts/bastion_session.py|bastion_session.py]] 为通用 PTY 驱动器。

```bash
B=agent/skills/compute/aliyuncs/scripts/bastion.py
PY=.venv/bin/python3

# ── 连接管理 (默认入口: connect, 全自动, 幂等) ──
$PY $B connect                    # 健康则复用; 否则 ssh → 钥匙串 TOTP → 选资产 001 → su - panyue → whoami 校验
$PY $B connect --force            # 强制重建 (旧 PTY 被替换)
$PY $B status                     # daemon / ready / 当前 shell 用户 / keeper 状态
$PY $B keeper start [--hours 12]  # 本地守护: 每 30s 体检, 掉线自动重连; 到期自退
$PY $B keeper status|stop
$PY $B logout                     # 先停 keeper, 再逐层 exit + 关守护进程

# ── TOTP 密钥 (只在 macOS 钥匙串; 正式账号已绑定, 2026-11-18 已登记) ──
$PY agent/skills/compute/aliyuncs/scripts/mfa_totp.py status    # 校验钥匙串项, 不显示 key/验证码
$PY agent/skills/compute/aliyuncs/scripts/mfa_totp.py enroll    # 换绑时无回显重新登记

# ── 手动兜底 (钥匙串不可用时) ──
$PY $B login                      # 拉起 ssh, 停在 MFA 提示符
$PY $B mfa --code-stdin           # 从 stdin 读验证码 → 选机 → su - panyue; 禁止把码放进 argv

# ── GPU Pod (跳板机上 sudo -n kubectl exec; 默认 config gpu_k8s.pod = nffund-pod-0) ──
$PY $B gpu                        # 进 nffund-pod-0 (容器 openclip), hostname 校验后 run 即在 Pod 内执行
$PY $B gpu --pod nffund-pod-1     # 进另一个 Pod; --discover 仅在 Pod 名未知时用 (两个 Running Pod 时会拒绝猜)
$PY $B send 'exit' --enter        # 退回跳板机 shell

# ── 代码部署 ──
$PY $B upload <path1> [path2...]  # 仅小包: tar.gz ≤4 MiB，经 PTY 传到个人目录
$PY $B upload quant_core factor matrix config  # 示例: 上传核心模块
$PY $B upload <large-path>        # 超限会 fail-closed，并提示改走 §4 的堡垒机 SFTP
$PY $B tunnel --target-host <host> # 实验性 SSH 转发；无显式目标时拒绝执行

# ── 指令交互 ──
$PY $B run '<shell 命令>'         # 在当前 shell (云主机或 GPU Pod) 跑命令, 回收 stdout + 退出码
$PY $B screen                     # 渲染当前终端屏 (curses 感知, 排障用)
$PY $B read [--tail N] [--raw]    # 读会话累计输出
$PY $B send '<text>' [--enter]    # 底层: 送任意文本 (+可选回车)
$PY $B key <name[,name...]>       # 底层: 送命名键 (enter/esc/up/down/ctrl-c/...)

# ── 长跑任务 (SSH 断连安全) ──
$PY $B launch --job <id> '<cmd>'  # nohup+setsid 起后台任务, PID/log/exitcode 落 Lakebase
$PY $B jobs --job <id> [--tail N] # 查任务状态 (RUNNING/EXITED=rc/DEAD) + tail 日志
$PY $B signal --job <id> --sig CONT   # 恢复被 STOP 的进程组 (默认 CONT)
$PY $B signal --job <id> --sig TERM   # 优雅结束; KILL/HUP/USR1/USR2 亦支持
$PY $B signal --job <id> --sig STOP --force  # STOP 需显式 --force (风险: 恢复需活会话)
# 所有命令支持 --remote <key>、--session <name>、--run <dir>、--no-reconnect、--lock-timeout <s>。
# default 会话落 logs/bastion/<remote>/；命名会话落 logs/bastion/<remote>/<session>/。
# run/launch/jobs/signal/upload/gpu 发现会话已断会先自动 connect 再执行 (--no-reconnect 关闭)。
# 所有写 PTY 的命令按会话串行 (io.lock): 多个 agent / keeper 同时用一个会话时排队而不是串台;
# 等待超过 --lock-timeout (默认 300s) 返回 75。
```

## §3 连接配方 (2026-11-18 正式账号建立, 2026-11-27 资产换代后复验)

**标准入口只有一条**: `connect`。它是幂等的 —— 会话健康 (daemon 活、ssh 未退出、已选资产、`whoami` 应答为 panyue) 就直接复用; 否则自动重建:

```bash
$PY $B connect
# 内部: ssh -p 60022 panyue@cnlindvhpy-public.bastionhost.aliyuncs.com
#   → 提示符 "Please Input Mfa Code (OTP,SMS,Email)" 出现后, 从钥匙串读密钥本地算 TOTP 经 FIFO 提交
#   → curses 资产菜单 (2026-11-27 为 2 行: 001 quant01-172.16.0.208 / 002 quant02-172.16.0.209, 用户均为 panyue)
#   → 分开发送 ":" / 行号 / Enter (必要时二次 Enter) → 资产 shell
#   → whoami 探针确认 = panyue (若以 root 落地则先 su - panyue) → 写 selected_asset.json
# 实测全程约 6 秒; 失败最多重试 3 次 (每次都换一个从未提交过的 TOTP 窗口)
$PY $B run 'whoami; hostname'      # → panyue / quant01-208
$PY $B connect --session gpu --line 2   # 需要 002 时另开命名会话, 不顶掉 default
```

> 菜单行号是**按账号看到的列表**定的: 管理员文档里的 4 行菜单 (每台 root + 普通账号各一行) 是管理员账号视角; panyue 账号只看到 2 行。资产换代后先 `connect --force` 再解析 `logs/bastion/<remote>/out.log` 里的菜单行核对, 再同步 `config/auto_compute.yaml#machines`。

### MFA 来源 (正式账号)

1. **唯一常规来源: 钥匙串 TOTP**。正式账号的 MFA 绑定了 OTP 令牌, 密钥已于 2026-11-18 登记在 macOS 登录钥匙串 (service `com.alchemistquanthub.aliyuncs.totp`, account `aliyuncs`)。[[agent/skills/compute/aliyuncs/scripts/mfa_totp.py|mfa_totp.py]] 只用标准库按 RFC 6238 (HMAC-SHA1 / 30 秒 / 6 位) 计算。
2. **防重放**: `mfa_totp.claim_code()` 在 `logs/bastion/.sessions/totp.last_counter` 记录**已提交的时间窗序号** (不是验证码) 并加 flock —— 并发的 agent、keeper 或重试永远不会提交同一个窗口的码; 背靠背登录最多等一个 30 秒周期。剩余不足 8 秒的窗口也会跳过。
3. 码只在内存中经 FIFO 送入 PTY, 不进 argv、不进文件、不在回复中复述。注意堡垒机 MFA 提示是回显模式, 码会出现在 gitignored 的 `out.log` 里 —— 30 秒后即失效, 不另做处理。
4. **兜底**: 钥匙串不可用 (换机器 / 换绑令牌未登记) 时 `connect` 返回 2; 用 `mfa_totp.py enroll` 重新登记, 或请用户提供当前 6 位码走 `login` + `mfa --code-stdin`。试用期的短信 / 「信息」App / Chrome GAuth 流程已不适用于正式账号, 相关脚本 (`mfa_sms_imsg.sh`) 仅作历史保留。

### 访问方式选择 (默认决策)

| 层 | 最佳入口 | 原因 |
|---|---|---|
| laptop → 堡垒机 → 资产 shell (panyue) | `connect` + 活会话内 `run` | MFA 与 curses 菜单必须有真 TTY; connect 自动 su 并校验身份 |
| 需要长期在线 (长任务轮询 / 多轮运维) | `keeper start` | 本地守护每 30 秒体检, 掉线后无人值守自动重连 |
| 多个 agent 同时运维同一资产 | 共用 default 会话 (`connect` 复用 + io.lock 排队) | 不再互相顶号; 需要真正并行时才另开 `--session <name>` |
| 长跑任务 | `launch` / `jobs` (nohup+setsid) | 不依赖 SSH 会话存活 |
| 小代码/配置 bundle（tar.gz ≤4 MiB） | `upload` (以 panyue 身份解包) | 保留 AQH 相对路径并逐 chunk 校验 |
| 中大型文件 | Bastionhost SFTP (见 §4, 以 **root** 落盘) | 经 60022 + 同一 TOTP; 落盘后需 panyue 侧复制/校验 |

**判障原则**: 已知 Pod 时，`kubectl get pods` 不是进入前置条件，也不能仅因列表查询超时就判断 K8s/Lakebase 故障。必须先原样执行精确 `kubectl exec`；若失败，看 `screen` 中该命令的原始错误，并核对当前云主机、kube context 与用户 Terminal 所在上下文。

**不要无条件改成本机 kubectl**: 只有本机 `kubectl config current-context` 非空且指向目标集群时，才允许跳过堡垒机直接 exec；没有 `~/.kube/config` / `KUBECONFIG` 时 kubectl 会回退 `localhost:8080`，这不是可用通道。当前团队标准路径仍是持久 PTY 到云主机后执行精确 exec。

## §4 Lakebase 共享存储架构与工作流

### 存储拓扑

```
┌─────────────────────────────────────────────────────────┐
│              Lakebase OSS (团队共享文件存储)               │
│                                                          │
│  /data/raw/      ← 团队公共 raw（唯一云端 raw 事实源）     │
│  /data/{matrix…} ← 团队共享标准数据                        │
│  /panyue/        ← 个人代码、matrix/cache/结果 overlay     │
│  /other-user/    ← 其他用户 (不可写)                      │
│  /shared/        ← 公共文件 (不可写)                      │
└────────────┬──────────────────────────┬──────────────────┘
             │                          │
     ┌───────┴───────┐          ┌───────┴───────┐
     │  资产001 ECS   │          │  资产001 Pod   │
     │ /lakebase     │          │ /lakebase     │
     └───────────────┘          └───────────────┘
                              ┌─────────────────┐
                              │ 资产002 GPU物理机 │
                              │ /lakebase       │
                              └─────────────────┘
```

### 目录纪律 (硬约束)

| 路径 | 权限 | 用途 |
|------|------|------|
| `/lakebase/panyue/*` | **读写** (仅本人) | 个人代码、matrix/cache、结果、临时文件；不再维护 raw 副本 |
| `/lakebase/panyue/aqh-data/raw` | **软链接** | 必须为 `../../data/raw`，解析到公共 raw；禁止改回个人实目录/COW raw |
| `/lakebase/data/raw/` | **默认只读；显式授权才单写** | 团队公共 raw 唯一事实源；只有用户明确批准且经对应 data skill/pipeline、备份与原子门禁时可维护 |
| `/lakebase/data/{matrix,cache,factor,strategy}/` | **只读** | 团队共享标准数据 |
| `/lakebase/<其他用户>/*` | **禁止写入** | 其他人的工作区 |
| `/lakebase/shared/*` | **禁止写入** | 公共文件 |

> **★ 属主 (2026-11-18 经用户批准修正)**: 正式账号初始时 `/lakebase/panyue` 下 37.2 万个条目属主为 root (夹杂 rsync 带来的 501 / wuhengfeng 等), panyue 不可写; 已以 root 执行 `chown -R -h panyue:panyue /lakebase/panyue` (约 9 分钟, `-h` 不跟随 `aqh-data/raw` 软链, 公共 raw 仍为 root 只读)。原属主清单备份在资产机 `/root/aqh_backup/lakebase_panyue_owner_before_chown_20261118.tsv.gz`。此后个人目录内新建文件一律以 panyue 身份写; 若发现 root 属主文件 (例如经 SFTP 落盘), 不要自行 chown, 先问用户。
>
> **违反目录纪律 = 破坏团队信任**。一般任务只在 `/lakebase/panyue/` 下写文件；公共 raw 写入不是 compute skill 的默认权限，必须有用户对具体数据集的显式授权，并路由对应 data skill/pipeline，以单写者、可回滚、校验后原子切换执行。

### 标准工作流: 代码上传 → 数据挂载 → 远端计算

```bash
# ── Step 1a: 上传小代码 bundle (connect 后, 以 panyue 身份解包) ──
# tar.gz 必须 ≤4 MiB；每条 PTY 命令保持在 canonical line 上限内，逐 chunk
# 验证 rc，末端校验 sha256；始终保留 AQH 根相对路径。
$PY $B upload quant_core factor matrix config

# ── Step 1b: 中大型文件走 Alibaba Bastionhost SFTP ──
# SFTP 使用独立 rundir；不要覆盖正在运维的 shell 会话。
D=agent/skills/compute/aliyuncs/scripts/bastion_session.py
S=logs/bastion/panyue-sftp
$PY $D --run $S start --cmd \
  "sftp -P 60022 panyue@cnlindvhpy-public.bastionhost.aliyuncs.com"
# 看到 MFA prompt 后, 用 mfa_totp.claim_code() 取一个未用过的窗口码, 写入 $S/in.fifo
# (Python 内存直写 FIFO, 不经 argv / send 参数), 再等 sftp>:
$PY $D --run $S wait 'sftp>' --timeout 30
# SFTP 根目录把堡垒机资产投影为目录, 目录名形如 ssh_<登录账户>@<资产名>_<ip>:22;
# 资产换代后名称会变 (2026-11-27 换代后未复验), 先 `ls` 看实际名称再 cd。
$PY $D --run $S send 'ls' --enter
$PY $D --run $S send \
  'cd <ls 列出的 001 资产目录>' --enter
$PY $D --run $S wait 'sftp>' --timeout 30
$PY $D --run $S send \
  'put /absolute/local/file /lakebase/panyue/aqh-data/path/file' --enter
$PY $D --run $S wait 'sftp>' --timeout 3600
# 传输后回到 panyue shell 校验本地/远端 SHA-256 一致; SFTP 只写本人目录。
# 注意: SFTP 写出的文件属主是 root —— 与「任务在个人账户下完成」冲突, 仅用于
# 下载或投递到 panyue 可读的中转位置, 再由 panyue 复制成自己的文件。
$PY $B run 'sha256sum /lakebase/panyue/aqh-data/path/file'

# tunnel 不是默认上传路径:
# 外层 SSH 的 -L ...:localhost:22 在堡垒机侧解析, 不是已选资产云主机。
# 只有管理员确认某个目标地址可从外层 transport 到达、且 SSH 认证可用时，才可显式:
$PY $B tunnel --target-host <verified-asset-address>

# ── Step 2: 建立跨 ECS/Pod 都有效的个人 overlay + 公共 raw 链接 ──
# aqh-data 承载个人 matrix/cache/研究产物；raw 必须整体解析公共事实源。
$PY $B run 'cd /lakebase/panyue/aqh && ln -sfn ../aqh-data .data'
$PY $B run 'cd /lakebase/panyue/aqh-data && ln -sfn ../../data/raw raw'
$PY $B run 'cd /lakebase/panyue/aqh && test "$(readlink .data/raw)" = ../../data/raw && test "$(realpath .data/raw)" = /lakebase/data/raw'
# ECS 与 Pod 的挂载根现均为 /lakebase；相对链接仍用于保持个人 overlay 与
# 共享数据布局可移植，不需要、也不应为任一执行层改写专属绝对路径。

# ── Step 3: CPU/内存任务在资产 001 上以 panyue 运行 ──
# venv 必须是 panyue 自己的 (root 的 /root/.venvs 对 panyue 不可读); 正式账号尚未建,
# 建议落 /home/panyue/.venvs/aqh-cpu (系统盘, 避免 PolarFS 元数据争用)。
$PY $B run 'cd /lakebase/panyue/aqh && ~/.venvs/aqh-cpu/bin/python -m quant_core.matrix build <name>'
```

> **数据默认不上传**: `/lakebase/data/raw` 是公共 raw 事实源，个人 `.data/raw` 只通过整体软链消费。云端不能访问权威 API 时，只有用户明确批准的**点状修复 bundle**可先上传到个人 staging；必须由对应数据源 skill 的离线 apply 流程，在校验 scope/schema/SHA-256、确认无活跃 writer、保留回滚锚后，原子维护公共 raw。没有该授权时公共 raw 仍严格只读。禁止上传整年 raw、完整 matrix 或把 staging 留成个人 COW raw。
>
> **代码路径**: `/lakebase/panyue/aqh/[quant_core|factor|matrix|config|...]` — ECS 与 Pod 完全一致, 与本地项目结构一致, 远端可直接 `python -m quant_core.xxx` 调用。

### 计算放置与并发纪律 (硬约束)

- **CPU/内存型工作在资产 001**: matrix build/update、DQ、CPU pack 和大表聚合在 `/lakebase` 工作区以 panyue 运行。
- **GPU 训练在 GPU Pod**: `gpu` 进 Pod 后再 `launch` (Pod 内也是 nohup+setsid, 日志落 `/lakebase/panyue/aqh/logs/jobs/`)。两个 Pod 等价且为团队共用, 动手前先 `nvidia-smi` 看占用; **严禁 `kubectl delete`/重建 Pod** (裸 Pod, 删了根盘数据就没了, 异常找管理员)。Pod 约束: 根盘 10G 临时、`/dev/shm` 仅 64M (`num_workers=0` 或 `file_system` 共享策略, NCCL 报 shm 错设 `NCCL_SHM_DISABLE=1`)、无公网 (装包只走 `http://mirrors.cloud.aliyuncs.com/pypi/simple/`)。
- **Pod 内身份是 root**: 写到 `/lakebase/panyue/` 的文件在 001 上显示为 root 属主。需要 panyue 属主时, 训练命令用 `setpriv --reuid=1002 --regid=1002 --clear-groups <cmd>` 以 001 侧的 panyue uid 运行 (Pod 内有 setpriv; uid 以 001 上 `id -u panyue` 为准)。
- **venv 不跨 ABI/挂载复用**: 资产 001 系统 Python 3.11.6; venv 优先放 panyue 家目录 (系统盘), 避免多进程 import/安装争用 PolarFS 元数据; 代码/日志/产物仍落 Lakebase。装包一律走 `mirrors.aliyun.com/pypi/simple` (pythonhosted 在阿里云内被限速, 历史实测)。
- **同名 matrix 单写者**: 一个多产出 class（例如一次扫描生成 48 个 matrix）只能启动一个 build owner；不得按 output 名开多个进程重复扫描 raw、竞争同名目录。
- **并行按独立分区发生**: 需要利用 ECS 多核时，优先在实现内部按年度/月份等互不重叠 raw 分区并行，汇总后由单写者校验并原子落盘。开始并行前确认每个分区无跨界状态依赖，并保留顺序实现 parity 测试。
- **不中途迁移活进程**: 已完成 raw 扫描并进入写盘的任务继续收尾；除非已失败，不为了换机器丢弃无法序列化的内存中间态。

## §5 会话内运维模式

- **`run '<cmd>'`** 是主力: 用 split-string 完成哨兵 (`echo "__AQH""_EOC__$?"`, 完整 token 不出现在命令回显里, 只出现在输出), 精确框定输出并捕获退出码。默认 `--timeout 60`, 长跑命令调大。**上限**: `run` 只用于**预计 ≤ 5 分钟**的同步命令；超过阈值一律走 `launch`。
- **长跑任务 (硬约束 — `launch` 是唯一正确入口)**: 训练 / 回测 / matrix build 等**任何** ≥5 分钟或对 SSH 断连敏感的任务, 必须走:

  ```bash
  # 起任务 (nohup + setsid, 双重脱离 SSH 会话与终端组)
  $PY $B launch --job r4-train 'cd /lakebase/panyue/aqh && bash factor/panyue/abcm_research/cloud_deploy/run_r4.sh'
  # 轮询状态 (RUNNING / EXITED=<rc> / DEAD; --tail 看最后 N 行日志)
  $PY $B jobs --job r4-train --tail 40
  # 恢复被误 STOP 的进程组
  $PY $B signal --job r4-train --sig CONT
  # 优雅结束长跑
  $PY $B signal --job r4-train --sig TERM
  ```

  产物固定落 `/lakebase/panyue/aqh/logs/jobs/<job>/{run.pid, run.log, run.exitcode}` (Lakebase 持久化, SSH 断连 / daemon 挂 / 堡垒机 idle 清退都不影响远端任务; `jobs` 遇到断线会先自动 `connect` 再续查)。**禁止**:
  - ❌ 用 `run '<训练/回测命令>' --timeout 99999` 前台阻塞 —— 堡垒机 idle 一断即被 SIGHUP (r4 训练一天零产出的直接原因)
  - ❌ 用 `run 'nohup ... &'` 裸起 —— 没有 PID/exitcode 文件, `jobs` 无从查询, 也无法精确 `signal`
  - ❌ 对活跃任务发 `signal --sig STOP` (`--force` 才允许) —— 恢复必须发 CONT, 若同时 MFA 失败会导致进程无限停滞 (us_abcm 回测事故直接原因)
- **交互式程序** (需要连续按键的 TUI): 用 `send` / `key` + `screen` 手动驱动 (与堡垒机菜单同理)。
- **当前所在层判断**: `run 'whoami; hostname'` — 跳板机上应为 `panyue` / `quant01-208` (或 `quant02-209`); GPU Pod 内为 `root` / `nffund-pod-N`; 跳板机上若是 `root` 说明 su 未生效, 执行 `connect --force`。
- **文件传输分流**: tar.gz ≤4 MiB 的小代码/配置 bundle 才用带 chunk rc + archive SHA-256 校验的 `upload`；上传器对超限、缺失路径、项目外路径、整个项目根与重复 member 一律 fail-closed。中大型单文件/产物走 §4 已验证的 Bastionhost SFTP，并在 ECS 复核 SHA-256。archive member 必须保留 AQH 根相对路径，禁止 basename 扁平化。未验证的 `tunnel` 不进入正式部署链。共享数据不从本地重复上传；只有用户明确批准且由数据源 skill 生成的点状修复 inventory+parquet+manifest 三件套可传到本人 staging，再按 §4 的单写/校验/原子流程应用到公共 raw。不要把大文件塞进 `run` 的 stdout。

## §6 资产盘点 (2026-11-27 资产换代后实测；仅稳定事实, 不记录瞬时健康态)

> 2026-11-18 的单机资产 `launch-advisor-20261021` (172.16.0.199) 已从菜单下线。

### 跳板机 ECS (两台)

| 项 | 001 quant01 (默认) | 002 quant02 |
|---|---|---|
| 资产菜单行 (panyue 视角) | `001: quant01-172.16.0.208  172.16.0.208:22  ssh  panyue` | `002: quant02-172.16.0.209  172.16.0.209:22  ssh  panyue` |
| 主机名 | `quant01-208` | `quant02-209` |
| 实例规格 | ecs.r8i.8xlarge (32 vCPU Xeon 8575C / 247 GiB, **无 GPU**) | 同左 |
| 账户 | panyue 直登, uid **1002**, NOPASSWD sudo | panyue 直登, uid **1011**, NOPASSWD sudo |
| 磁盘 | 系统盘 49G | 系统盘 50G + 一块未格式化的 500G 数据盘 |
| Lakebase | `/lakebase`, `/lakebase/panyue` 属主 panyue 可写 | `/mnt/lakebase`; uid 不一致致 `/mnt/lakebase/panyue` 显示属 xugonglei(1002) 且 panyue **不可写** —— 待管理员统一 uid, 不要自行 chown |
| OS / Python | Alibaba Cloud Linux 4 · `/usr/bin/python3` = 3.11.6 | 同左 |
| 工具链 | docker ✓ · kubectl ✓ (凭据仅 root, 用 `sudo -n kubectl`) · 无 git/tmux/uv/conda | kubectl ✓ (`/usr/local/bin`) · 无 docker |
| 常驻进程 | 聚源 datasync 同步客户端 (root) | — |

### GPU Pod (ACK 集群, `nffund` 命名空间)

| 项 | 值 |
|---|---|
| 入口 | 跳板机上 `sudo -n kubectl exec -it nffund-pod-N -c openclip -n nffund -- bash` (`gpu` 子命令封装) |
| Pod | `nffund-pod-0` / `nffund-pod-1`, 各在一个虚拟节点上, **裸 Pod (无 Deployment), 严禁 delete/重建** |
| GPU | 每 Pod **8× NVIDIA RTX PRO 5000 72GB Blackwell** (sm_120, 73415 MiB/卡), 驱动 580.126.09 / CUDA 13.0; 共 16 卡 |
| CPU / 内存 | 每 Pod 240 vCPU / 1.3 TB |
| 存储 | 根盘 10G (临时) · `/dev/shm` 64M · `/lakebase` PolarFS (与 001 同一个盘) |
| Python | **`/lakebase/envs/torch29-cu128-py310/bin/python`** (Python 3.10.13, torch 2.9.1+cu128, 含 numpy/pandas/pyarrow/scipy/scikit-learn, **无 PyYAML**); 禁用镜像自带 `/opt/ac2/bin/python` (torch 2.6 无 sm_120 内核, 一跑算子就报 `no kernel image is available`) |
| 自检 | `/lakebase/envs/torch29-cu128-py310/bin/python /lakebase/envs/tools/gpu_check.py` → `GPU_CHECK PASS` (2026-11-27 实测 8 卡 bf16 115~234 TFLOPS, NCCL all_reduce 通过) |
| 身份 | 容器内 root (uid 0); 公共 env 是团队共享, 不往里装包, 个人依赖另建 venv 到 `/lakebase/panyue/` |

> **AQH 代码上 Pod 的缺口**: 公共 env 是 Python 3.10 且无 PyYAML, 而 AQH 要求 Python ≥3.13 (`quant_core` 读配置依赖 yaml)。需要 import `quant_core` 的训练器在上 Pod 前先建个人 venv (Python 版本与 torch cu128 轮子是否可得需先在内网镜像上确认), 或训练脚本只依赖 torch/numpy/pandas。

## §7 会话生命周期、临时故障与持久化纪律

- **rundir 非持久**: `logs/bastion/<remote>/` 在 gitignore 内, 仅保存当前会话输出与临时故障证据, 不入版本、不走 OSS。任何代码不得假定旧 rundir 常在。
- **收尾**: 用完 `logout` 关闭 (先停 keeper, 再逐层 `exit` 退 panyue → root → 堡垒机, 最后杀守护进程)。长期在线只用 `keeper` (有寿命上限, 默认 12 小时), 不要无期限空挂; 远端 shell 是 panyue 而非 root, 空挂风险已显著低于试用期。
- **命名会话槽位**: 每个 `(remote,session)` 只允许一个由 `bastion.py` 管理的 shell。default 槽登记在 `logs/bastion/.sessions/<remote>.active`；命名槽登记在 `<remote>.<session>.active`。**`connect` 复用健康会话, 不会顶掉别人**; 只有 `login` / `connect --force` 会替换同槽旧 PTY。多个 agent 默认共用 default 槽, 由 `io.lock` 排队。独立 SFTP rundir 不登记为 shell 槽，传输结束后必须 `stop`。
- **受限沙箱存活探针**: 本地受限执行环境可能令 `kill(pid, 0)` 返回 `EPERM`；这表示 PID 存在但无探测权限，不等于 daemon 已退出。`bastion_session.alive()` 必须仅把 `ESRCH` 等真实查无进程视为死亡，并以 `child.exit`/当前 screen 共同判断远端会话状态。
- **保活与自愈 (三层)**:
  1. **ssh 层**: `ServerAliveInterval=30` × `ServerAliveCountMax=6` (config `keepalive`) + `TCPKeepAlive=yes`。堡垒机对 `keepalive@openssh.com` 每次都回 `REQUEST_FAILURE`(type 82, 2026-11-18 DEBUG3 实测), 心跳本身不会误杀; CountMax 从 3 放宽到 6 是为了扛住本机代理链路 ≤3 分钟的短暂停顿, 真断才判死。
  2. **命令层自愈**: `run/launch/jobs/signal/upload/gpu` 执行前若会话不就绪 (daemon 死 / ssh 已退出 / 未选资产 / 资产跳断开退回了堡垒机菜单 —— 后者外层 ssh 仍活, 靠日志尾部「菜单标记晚于最后一个 shell 提示符」识别), 自动 `connect` (钥匙串 TOTP, 约 6–8 秒) 后再执行; 已经发出的命令若中途断线**不会**自动重放 (非幂等), 返回超时由调用方判断。
  3. **keeper 守护**: `keeper start` 起一个本地后台进程, 每 `keeper_interval_sec` (30s) 拿一次 `io.lock` 体检, 不就绪即重连 (失败指数退避 1→30 分钟); `app_keepalive_sec>0` 时会在 shell 闲置超过该秒数且停在提示符时发一个空回车 (应用层心跳, 对抗堡垒机业务闲置断开; 无应答即回收会话重建)。到 `keeper_hours` 自动退出, `logout` 会先停 keeper。
- **掉线根因 (2026-11-18 验证, 「AI 总掉线、人不掉线」)**: 不是单一原因, 以下逐条有证据:
  - **重连要人工 MFA** —— 试用期 MFA 走短信, 每次掉线都要重新触发短信、等用户/读信息, 掉线代价被放大成「频繁重复登录」。正式账号 TOTP 本地可算 → 重连完全自动, 这是最大改善。
  - **同槽登录互相顶号 (会话管理缺陷)** —— 旧 `login` 无条件替换同槽 PTY; 多个 agent 会话共用 default 槽时, 后来者登录会杀掉先来者 (历史记录里出现过 `replacing existing panyue session`)。已改为 `connect` 复用健康会话 + `io.lock` 串行, 并发写同一 PTY 也不再串台 (实测两条并发 `run` 依次执行、输出各自正确)。
  - **链路停顿被 CountMax=3 判死** —— 本机到堡垒机经 FlClash TUN (fake-ip `198.18.x`); 历史掉线报文以 `Timeout, server … not responding` 为主 (09-02/09-09 集中出现, 即 90 秒内一个包都没回来)。人用的终端默认不开 ServerAlive, 短暂停顿后能恢复, 而 AI 会话 90 秒就自断。已放宽到 3 分钟; 若仍频繁出现, 建议在 FlClash 给 `*.bastionhost.aliyuncs.com` 加 DIRECT 规则 (由用户操作)。
  - **试用期堡垒机→资产跳转不稳** —— 历史有 `[USM] Connection closed by foreign host` 与选机后秒断 (09-02), 属试用实例问题, 正式账号未复现。
  - **已排除**: 本机休眠 (`pmset sleep 0`)、资产侧 `TMOUT` (未设置)、本地守护进程被工具调用回收 (daemon 已 setsid 并由 launchd 收养, 跨调用存活)、堡垒机不回心跳 (见上)。
  - **堡垒机业务闲置超时**: 堡垒机控制台「系统设置 > 资产配置 > 运维配置」有两项: 「运维空闲时长限制」0–480 分钟 (0=不限, 官方文档未写默认值, 空闲定义为「登录主机不进行任何操作」) 与「运维总时长限制」(默认 7 天)。本实例实测 (2026-11-18): 两条完全无输入的会话分别闲置 62 分钟 / 56 分钟后仍在线且可正常交互 → 闲置上限为「不限」或 >60 分钟, **不是掉线原因**, 故 `app_keepalive_sec` 默认 0 (关)。若日后管理员调低该限制 (表现为整点规律断开), 把 `app_keepalive_sec` 设为限制值的一半即可。
- **Lakebase 写入纪律**: 代码、matrix/cache、checkpoint 与结果只写 `/lakebase/panyue/`；个人 `aqh-data/raw` 必须保持指向 `/lakebase/data/raw` 的整体软链。公共 raw 默认只读，只有用户对具体数据集显式授权并经 data skill 单写/校验/原子切换时例外；其他公共目录与他人目录永不写入。
- **安全**: 验证码只在 MFA 提示符出现后临时计算，不进 argv、不写项目文件，也不在对用户的回复中复述 (堡垒机 MFA 提示为回显模式, 码会留在 gitignored 的会话 out.log 中, 30 秒后失效)。TOTP key 只存 macOS 登录钥匙串，项目文件仅保存 RFC 6238 计算逻辑和 Keychain service/account 标识。

### 临时故障的持久化边界 (硬约束)

| 信息类型 | 落点 | 生命周期 |
|---|---|---|
| 拓扑、资产名、挂载点、精确访问命令等稳定契约 | 本 SKILL / `config/auto_compute.yaml` | 经真机验证后持久维护 |
| 单次 timeout、网络策略波动、API 暂不可达、PolarFS 短时卡顿 | `logs/bastion/<remote>/out.log` + 当次对话状态 | **仅运行态**, logout/恢复后即关闭, 不写入资产盘点或配置 |
| checkpoint、训练日志与正式结果 | `/lakebase/panyue/` | 任务产物, 按训练/研究契约持久化 |

- **单次失败不升级为长期事实**: 不因一次 `i/o timeout`、D-state 或 `kubectl` 重试就把 GPU Pod / Lakebase 标成“不可用”, 也不据此永久改访问路径、Pod 配置或资产描述。
- **本地 daemon 退出也是运行态事件**: 远端 `nohup`/`setsid` 任务不会因本地持久 PTY 断开而停止。`connect` (或任一自愈命令) 重连后再读取远端 marker；不要把“会话死了”误报成“训练死了”。
- **重连不叠加同槽会话**: 并行轮询复用当前槽位的 `run` (io.lock 排队)，不要为每次轮询创建新连接或新槽位。
- **先按临时事件处置**: 保存当前屏幕证据 → 中断悬挂命令/必要时 logout → 等待网络策略恢复或重新登录 → 原样复验精确 `kubectl exec` 与 Lakebase 个人目录。
- **恢复即闭环**: 复验成功后只报告“临时事件已恢复”; 旧错误留在 gitignored 会话日志供当次排障, 不把事故时间线追加进 SKILL。
- **持久化升级门槛**: 只有基础设施管理员确认了长期策略/拓扑变更, 或稳定契约确实改变, 才更新 §3/§6/§9；更新内容必须描述新契约, 不能把某次错误输出当契约。

## §8 故障排查 (curses 资产菜单 + K8s Pod)

### 堡垒机资产菜单 (已踩过的坑)

| 现象 | 真相 / 对策 |
|---|---|
| 输入数字没连上机器 | 数字进的是 `[Search]` 搜索框, 且**只匹配 NAME 字段**。选机不要打数字。 |
| 在菜单按 Enter 进了 `[Search]$` | 光标停在搜索框行时 Enter 会开搜索命令 shell (`ls`/`reload`/`exit`)。`ls` 可回列表视图。 |
| 方向键无反应 | 不依赖方向键选资产；不同菜单版本会切换 normal/application cursor mode，统一走行号 Jump。 |
| 选机可靠方法 | **按终端事件分开发送 `:` → 行号 → Enter → 等高亮 → Enter**。第一下 Enter 常常只执行 Jump，第二下才连接；禁止把 `:1\r` 一次性批量写入 PTY。 |
| MFA 送了没进菜单 | 码错/过期, 或提示符已超时; `connect` 会自动换一个新窗口重试 3 次。仍失败先 `mfa_totp.py status` 查钥匙串, 再核对本机时间 (`sntp -t 3 time.apple.com`)。 |
| `connect` 返回 2 | 钥匙串没有 TOTP 项 / key 无效 / `mfa_source` 不是 `totp_keychain`。执行 `mfa_totp.py enroll` 重新登记 (无回显录入), 禁止把 key 写进 `config/`、SKILL、命令行或聊天记录。 |
| `connect` 成功但 `whoami` 仍是 root | su 失败 (`[su] switch to panyue failed`)。`screen` 看原始报错; 确认资产上 `id panyue` 存在。 |
| 日志出现 `[USM] Connection closed by foreign host` 后回到资产菜单 | 堡垒机→资产这一跳断了, 外层 ssh 仍活。`status` 会显示 `ready: no`, 下一条自愈命令或 keeper 会整条重建; 不要手工在菜单里打命令。 |
| 命令返回 75 | 另一个 agent 或 keeper 正持有该会话的 io.lock。等待、调大 `--lock-timeout`, 或另开 `--session <name>`。 |

### K8s GPU Pod

| 现象 | 真相 / 对策 |
|---|---|
| 已知 Pod 却在进入前卡住 | 使用 `gpu --pod <精确名称>`；该路径禁止先跑 `kubectl get`。列表权限/延迟与 exec 权限不是同一件事。 |
| 精确 `kubectl exec` 失败 | 先 `screen` 读该命令原始错误，再核对 `hostname` 与 `kubectl config current-context` 是否和用户 Terminal 一致；不要从先前的列表超时推断集群宕机。 |
| K8s API 与 Lakebase 同时超时 | 先判为**临时网络策略/存储事件候选**, 不是 Pod 名或代码问题, 更不是长期资产状态。停止当次上传/训练, 保存 `screen`, 对齐工作 Terminal 的 `hostname` + context；策略恢复后原样复验并关闭事件。 |
| `gpu --discover` 找不到 Pod | 这是 fallback 失败；可能没有 Running Pod、没有 list 权限或 API 慢。若已知名称，改用 `--pod` 直连。 |
| `kubectl exec` 后 `run` 超时 | Pod 内 shell prompt 格式不同; `screen` 看当前屏, 手动 `send 'command\r'` |
| Pod 重启后名称变了 | 先从可信来源取得新名称并用 `gpu --pod <new>`；或显式 `gpu --discover`，验证后把 config `gpu_k8s.pod` 更新为新名称。 |
| 进了 Pod 但 lakebase 没挂载 | 检查 `run 'ls /lakebase/'`; Pod 可能未配置 volume mount; 联系 K8s 管理员 |
| `nvidia-smi` 不存在 | Pod 可能未分配 GPU; 在跳板机上 `sudo -n kubectl describe pod <name> -n nffund` 看 GPU 资源请求 |
| `the server has asked for the client to provide credentials` | 用了 panyue 自己的 kubectl (没有集群凭据)。必须走 `sudo -n kubectl` (config `gpu_k8s.kubectl`); 不要去复制 root 的 kubeconfig |
| `pods "nffund-pod" not found` | 旧 Pod 名已废弃, 现为 `nffund-pod-0` / `nffund-pod-1` |
| `no kernel image is available` | 用了镜像自带 Python; 换 `/lakebase/envs/torch29-cu128-py310/bin/python` |
| DataLoader / NCCL 报共享内存错误 | `/dev/shm` 只有 64M, 见 §4 计算放置纪律 |

### 长跑任务 (launch/jobs/signal)

| 现象 | 真相 / 对策 |
|---|---|
| 训练/回测跑一晚零产出, master_exit=255 | 用 `run` 前台起的长跑被 SSH 断连 SIGHUP。**改用 `launch --job <id>`**, 走 nohup+setsid; 状态用 `jobs --job <id> --tail 40`, `run.exitcode` 出现即视为终止. |
| `jobs` 报 `DEAD` 但没有 `run.exitcode` | 进程被外部 SIGKILL / OOM / Pod 重建, 未走完 `echo $? > run.exitcode`。看 `run.log` 尾部 + `dmesg` / `journalctl` 判定, 别当训练脚本 bug. |
| 进程 `state=T` (STOP), 但无法发 CONT | agent 之前发过 `signal --sig STOP` (或错手 kill -STOP)。**恢复必须发 `signal --sig CONT`**, 且要求当前 rundir daemon ALIVE. 若 MFA 失败无法建 shell, 进程会无限停滞 —— 按 §3 固定四级顺序恢复 MFA 通道, 建立可用 shell 后立刻 `signal --sig CONT`. 之后**禁止**再对活任务发 STOP, 需要暂停用 SIGTSTP/`signal --sig STOP --force` 也要先确认恢复通道畅通. |
| `launch` 之后 `jobs` 立刻 `DEAD` | 命令本身启动失败 (路径错 / 环境变量缺失 / 依赖不满足)。看 `run.log` 首几行, 别怀疑 `launch` 机制. |
| 想同时看两个任务 | 用不同 `--job` id (如 `r4-train` / `us-abcm-bt`), 各自独立 log_dir, 互不干扰; 单个 remote 仍是一个主 shell 会话. |

### 通用

| 现象 | 真相 / 对策 |
|---|---|
| 看不懂当前在哪一屏 | `screen` 用内置最小 VT 渲染器重建屏幕并标出高亮行 [HL] + 光标, 专为 curses 菜单排障。 |
| `run` 超时 | 编排器会自动发 `Ctrl-C` 并恢复当前 shell，避免污染后续操作。预计超过 `--timeout` 的任务应使用 `launch` 起后台任务, 不要单纯调大 `--timeout`。 |
| `gpu` 因 API 超时一直重试 | 到达 `--timeout` 后自动 `Ctrl-C`，回到云主机 shell；`screen` 保留原始 API 错误。不要在挂起进程上继续发送命令。 |
| PolarFS 目录访问进入 D-state | 这是当次会话的故障处置条件, **不表示 Lakebase 长期不可用**。FUSE/内核不可中断 I/O 可能不响应 `timeout`/`Ctrl-C`; 不继续叠加命令, 用 `logout` 关闭会话。网络策略恢复后重新 MFA 登录并复验；事故只留运行态日志。 |
| `upload` 提示超限 | 这是小包保护，不是网络错误；改走 §4 Bastionhost SFTP，传后在 ECS 执行 `sha256sum`。 |
| `upload` 小包传输出错 | 停止当前上传并检查 `screen`；不得继续向可能悬挂的 PTY 堆 chunk。重新登录后重传，或直接改走独立 SFTP rundir。 |
| `tunnel` 不带目标被拒绝 | 这是安全保护：外层 `localhost:22` 指向堡垒机上下文，不等于已选云主机。当前使用 `upload`；仅在目标可达性与 SSH 认证都验证后传 `--target-host`。 |

## §9 配置文件

`config/auto_compute.yaml#aliyuncs` (gitignored, 由 [[agent/skills/compute/config.py|compute/config.py]] 统一加载):

```yaml
aliyuncs:
  remote_base: /lakebase/panyue/aqh        # 个人工作区
  lakebase:
    cloud_host_mount: /lakebase
    gpu_pod_mount: /lakebase
    personal_ns: panyue                     # 个人命名空间 (只写自己目录)
    shared_data_dir: data                   # 共享数据目录名 (只读, 结构同 .data/)
  gpu_k8s:
    pod: nffund-pod-0                       # gpu 子命令默认进入的 Pod (--pod 覆盖)
    pods: [nffund-pod-0, nffund-pod-1]      # 两个等价裸 Pod, 严禁 delete/重建
    namespace: nffund
    container: openclip
    kubectl: sudo -n kubectl                # 集群凭据只在 root 下; 只接受 kubectl / sudo -n kubectl
  remotes:
    panyue:
      ssh:
        host: cnlindvhpy-public.bastionhost.aliyuncs.com   # 正式账号堡垒机 (2026-11-18)
        port: 60022
        user: panyue
        mfa_code: true
        mfa_source: totp_keychain           # 钥匙串 TOTP, connect 全自动
        run_as: panyue                      # 已是 panyue 则跳过; 以 root 落地时自动 su - panyue
        keepalive:
          server_alive_interval: 30
          server_alive_count_max: 6         # 容忍 3 分钟链路停顿
        session:
          auto_reconnect: true              # 命令层自愈
          app_keepalive_sec: 0              # keeper 应用层空回车心跳 (0=关)
          keeper_hours: 12                  # keeper 寿命上限
          keeper_interval_sec: 30           # keeper 体检间隔
        default_machine_name: quant01-172.16.0.208
        machines:                           # 键 = panyue 视角的菜单行号 (2026-11-27)
          "001":
            name: quant01-172.16.0.208
            ip: 172.16.0.208
            port: 22
            login_user: panyue
            role: ecs_k8s_control           # gpu 子命令只在此角色的跳板机上执行
          "002":
            name: quant02-172.16.0.209
            ip: 172.16.0.209
            port: 22
            login_user: panyue
            role: ecs_k8s_control
```

## §10 深度学习训练工程标准 (P14)

> 对应 [[agents.md#P14\|P14 硬约束]]。部署到 GPU Pod 的深度模型训练器 (`train_*.py`) 必须满足以下两项, 否则不得上云。

### ep 级中继保护

- 每个 (model_unit, seed) 训练单元, epoch 末保存 `<ckpt>.resume.pt` (model + optimizer + epoch + best_state + best_r2 + best_epoch + patience)
- 原子写入: `tmp → os.replace`, 新 ep 覆盖旧文件
- 重启时: resume 存在 → 加载并从 `epoch+1` 续训 (优先于 warm-start); resume 不存在 → 走 warm-start
- 正式 checkpoint 保存后 `resume.unlink(missing_ok=True)`
- **lakebase 上的 checkpoint 是持久化的** — Pod 重启后数据不丢, resume 可用
- 参考实现: `factor/panyue/abcm_research/exploration/train_r2.py` (`_resume_path` / `_save_resume` / `train_one`)

### GPU 全调度

- `_GpuPack`: pack 常驻 GPU (fields/close/labels/scaler 一次性 `to(device)`)
- `_batch_gpu`: torch 版 sample 构建 (无 numpy), 全在 GPU 完成窗口切片/÷close/clip/normalize
- 训练循环: GPU tensor 累积 loss, epoch 末 `.cpu()` 一次同步
- CPU fallback: 仅 `device.type != "cuda"` 时走旧 numpy 路径 (selftest/云主机无 GPU 时)
- 参考实现: 同上 (`_GpuPack` / `_batch_gpu` / `train_one`)

### 部署前检查清单

- [ ] `_resume_path` + `_save_resume` 存在且被 `train_one` 调用
- [ ] resume 加载优先于 warm-start (start_epoch 从 resume 恢复)
- [ ] resume/checkpoint 路径在 lakebase 下 (`/lakebase/panyue/...`), 不在 Pod 临时盘
- [ ] `_GpuPack` 在 `device.type == "cuda"` 时创建
- [ ] `_batch_gpu` 返回全 GPU tensor (无 `torch.from_numpy`)
- [ ] CPU fallback 路径保留 (selftest 可跑)
- [ ] 训练数据路径用 lakebase (`/lakebase/data/...`), 不从本地上传

## §11 关联资源 / 反模式

- 用户上手指南: [[agent/skills/compute/aliyuncs/references/user_guide.md|user_guide.md]] (给其他同事: 前提条件、配置模板 (`<用户名>` 占位)、在 Claude / Codex / 其他 agent 中的用法、GPU 训练流程)
- 底层驱动器: [[agent/skills/compute/aliyuncs/scripts/bastion_session.py|bastion_session.py]] (通用持久 PTY: start/send/key/read/screen/wait/status/stop)
- 编排器: [[agent/skills/compute/aliyuncs/scripts/bastion.py|bastion.py]] (connect/keeper/run/launch/jobs/signal/upload/gpu/screen/status/logout; login/mfa 手动兜底)
- 本地 TOTP: [[agent/skills/compute/aliyuncs/scripts/mfa_totp.py|mfa_totp.py]] (macOS Keychain seed + Python 标准库 RFC 6238; `claim_code` 防同窗口重放)
- 短信 MFA (试用期遗留, 正式账号不用): [[agent/skills/compute/aliyuncs/scripts/mfa_sms_imsg.sh|mfa_sms_imsg.sh]]
- 同域: [[agent/skills/compute/featurize/SKILL.md|featurize (独立 GPU 批处理)]] · [[agent/README.md|agent 治理]]
- **反模式**:
  - ❌ 自写一次性 `ssh host cmd` (堡垒机交互式, 无法表达)
  - ❌ 把大文件塞 `run` 的 stdout 或 PTY base64 `upload`（小包用 upload；中大型文件用 Bastionhost SFTP；共享数据直接读 Lakebase）
  - ❌ 把 `tunnel -L ...:localhost:22` 当作已选资产的可靠通道 (目的端在外层堡垒机上下文解析)
  - ❌ 从本地上传整年 raw、完整 matrix 或其他大块数据到 lakebase（点状 bundle 只能暂存个人 staging，并须在显式授权下由 data skill 原子应用到公共 raw）
  - ❌ 把 `/lakebase/panyue/aqh-data/raw` 改回实目录或个人 COW raw（必须整体软链 `/lakebase/data/raw`）
  - ❌ 未经用户对具体数据集显式授权就写公共 raw，或写入其他公共目录/他人目录
  - ❌ 把 checkpoint / 训练结果写到 Pod 临时盘 (Pod 重启即丢, 必须写 lakebase)
  - ❌ 在跳板机上以 root 身份干活 (必须是 panyue; `connect` 自动校验); sudo 只用于 `sudo -n kubectl`
  - ❌ `kubectl delete` / 重建 GPU Pod (裸 Pod, 删了就没了; 异常找管理员)
  - ❌ 往公共 env `/lakebase/envs/torch29-cu128-py310` 里装包 (团队共享; 个人依赖另建 venv)
  - ❌ 自己在 `login` 后手工 `mfa` 取码 —— 正式账号一律 `connect`
  - ❌ 无寿命上限地空挂会话 (长期在线只用带 `keeper_hours` 的 keeper)
  - ❌ 把 rundir 当持久产物依赖
  - ❌ 把 TOTP key 写进 SKILL、config、logs、shell history、argv 或聊天记录（只允许 macOS 钥匙串）
  - ❌ 向用户要 MFA 码 (钥匙串 TOTP 可用时没有理由打扰用户)

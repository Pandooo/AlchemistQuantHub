---
name: aliyuncs
description: >-
  阿里云堡垒机 (Bastion Host) 远端运维工具。维持「MFA 登录堡垒机 → curses 资产菜单选机 →
  云主机 shell → kubectl exec 进 GPU K8s Pod」的 4-hop 活会话, 跨多次工具调用持续收发
  command/output。Lakebase 共享存储：代码、matrix/cache/产物写个人 overlay，raw 整体链接团队
  公共 `/lakebase/data/raw`，远端计算。触发词：
  /auto-compute:aliyuncs、阿里云堡垒机、bastion、云子运维、aliyuncs、堡垒机连机、lakebase、
  GPU Pod。当需要连接阿里云堡垒机后面的团队资产机做远端运维 (跑命令 / 上传代码 / 查环境 /
  长跑调度 / GPU 训练), 或需要一个能跨工具调用保持交互式 SSH 会话的通道时, 使用本 skill;
  不要自写 ssh 一次性命令 (堡垒机是 MFA + 交互菜单, 一次性 ssh 无法表达)。
argument-hint: '[login|mfa --code-stdin|gpu [--pod <name>|--discover]|upload <small-paths...>|run "<cmd>"|launch --job <id> "<cmd>"|jobs --job <id>|signal --job <id> --sig CONT|screen|status|logout] [--remote panyue] [--session default|ecs|rtx5000]'
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
# ── 流程编排 ──
phase: forward
depends-on:
  - "config/auto_compute.yaml#aliyuncs.remotes.<remote>.ssh 存在 (host/port/user/mfa_code/machines)"
  - "config/auto_compute.yaml#aliyuncs.lakebase 存在 (cloud_host_mount/gpu_pod_mount/personal_ns)"
  - "config/auto_compute.yaml#aliyuncs.gpu_k8s 存在 (pod/namespace/container; pod 可省略后 fallback 发现)"
  - "MFA 来源按固定优先级可用：imsg 短信 → macOS 钥匙串密钥本地计算 TOTP → Computer Use 查看“信息”App → Chrome GAuth aliyuncs 页面"
produces:
  - "logs/bastion/<remote>[/<session>]/ (会话 IPC: in.fifo + out.log + daemon.pid; gitignore, 非持久)"
  - "远端命令的 stdout/stderr + 退出码 (回收到本地, 不落 matrix/cache)"
  - "远端 Lakebase 上的代码部署 (ECS / GPU Pod 统一个人目录 /lakebase/panyue/aqh/)"
skip-allowed: true
---

# /auto-compute:aliyuncs — 阿里云堡垒机远端运维 (4-hop + Lakebase)

> **适用场景**: 连接阿里云堡垒机后面的团队资产机做远端运维 —— 跑命令、上传代码、查环境、调度长跑、GPU 训练。堡垒机是**交互式**的 (先 MFA, 再从 vim 式资产菜单选机), 一次性 `ssh host cmd` 无法表达, 必须维持一个**活会话**。
>
> **分支拓扑** (2026-07-20 更新): `[laptop] → [堡垒机 (MFA)] → {资产 001 ECS → K8s GPU Pod, 资产 002 GPU 物理机}`
> - **云主机 / ECS** (64 核 / 247 GiB CPU): matrix 构建、DQ、打包等 CPU/内存型重计算
> - **GPU Pod** (从资产 001 精确 kubectl exec 进入): 2×H20，承担既有 GPU 训练/推理
> - **GPU 物理机** (资产 002 直接进入，禁止再执行 kubectl exec): 2×RTX PRO 5000 72GB Blackwell
> - **Lakebase 共享存储**: ECS、GPU Pod 与 GPU 物理机的稳定根路径统一为 `/lakebase` — 同一物理存储, 代码和数据共享；历史 ECS 别名已退役，禁止继续生成其他挂载根
>
> **与 [[agent/skills/compute/featurize/SKILL.md|featurize]] 的分工**: featurize 是「打包代码+数据 → 云 GPU 跑训练 → 回收」的独立批处理流水线; 本 skill 是**团队共享基础设施上的交互式远端运维层** —— SSH 连接、代码上传、指令交互、远端数据计算。
>
> **一句话**: SSH 链接服务、只做代码上传和指令交互、使用远端数据计算。

## §1 核心机制 —— 为什么要持久会话守护进程

标准 `Bash` 工具每次调用都是独立子进程, shell 状态不跨调用存活; 而堡垒机需要一个**跨调用存活的交互式 PTY**:

- **登录是交互式的**: `ssh` → `Please Input Mfa Code` → curses 资产菜单 → 云主机 shell, 全程需要一个真 TTY。
- **GPU Pod 是嵌套交互**: 在云主机 shell 内 `kubectl exec -it` 进 K8s Pod, 又是一层交互式 shell。
- **运维是多步的**: agent 要在**连接活跃期**分多次工具调用持续 send 命令、read 输出。

解法 ([[agent/skills/compute/aliyuncs/scripts/bastion_session.py|bastion_session.py]], 纯 stdlib, 符合 P11): 一个 **detach 的守护进程**把 `ssh` 会话持在本地 `pty` 里, 通过磁盘上的 **FIFO 喂键入 + 日志文件收输出**。守护进程与 ssh 子进程在多次独立工具调用间存活, 每个子命令只是与它通信。

```
┌─ Bash 调用 #1 ─┐   ┌─ Bash 调用 #2 ─┐   ┌─ Bash 调用 #3 ─┐
│ login + mfa    │   │ gpu (进 Pod)   │   │ run "..."      │
└───────┬────────┘   └───────┬────────┘   └───────┬────────┘
        │ send/read via FIFO+log            │
        ▼                    ▼                     ▼
   ┌──────────────── 守护进程 (pty ⇄ ssh) 持续存活 ────────────────┐
   │  logs/bastion/<remote>/{in.fifo, out.log, daemon.pid}         │
   │                                                                │
   │  ssh → [堡垒机 MFA] → [云主机 shell] → [kubectl exec → GPU Pod] │
   └────────────────────────────────────────────────────────────────┘
```

## §2 入口指令

统一入口 [[agent/skills/compute/aliyuncs/scripts/bastion.py|bastion.py]] (封装已验证的登录配方), 底层 [[agent/skills/compute/aliyuncs/scripts/bastion_session.py|bastion_session.py]] 为通用 PTY 驱动器。

```bash
B=agent/skills/compute/aliyuncs/scripts/bastion.py
PY=.venv/bin/python3

# ── 连接管理 ──
$PY $B login                      # 拉起 ssh, 停在 MFA 提示符 (此后才刷新/获取本轮验证码)
$PY $B mfa --code-stdin           # 从 stdin 读验证码 → 选机；禁止把码放进 argv
agent/skills/compute/aliyuncs/scripts/mfa_sms_imsg.sh --run <fresh-rundir> --session <name>
                                  # imsg watch → 触发 SMS → 到达即提交
$PY agent/skills/compute/aliyuncs/scripts/mfa_totp.py enroll
                                  # 一次性：无回显录入 Base32/otpauth key 到 macOS 钥匙串
$PY agent/skills/compute/aliyuncs/scripts/mfa_totp.py status
                                  # 校验钥匙串项与 RFC 6238 参数，不显示 key/验证码
$PY agent/skills/compute/aliyuncs/scripts/mfa_totp.py submit --session <name> --line <1|2>
                                  # 本地计算当前 6 位 TOTP，经 stdin 直接提交
$PY $B gpu                        # 直连 config 中的已知 Pod (不先 kubectl get)
$PY $B gpu --pod <pod-name>       # CLI 指定 Pod, 优先级最高且跳过发现
$PY $B gpu --discover             # 仅 Pod 名未知/已轮换时发现一个 Running Pod
$PY $B status                     # 会话是否存活
$PY $B logout                     # 优雅登出 + 关守护进程

# ── 同时运维两个不同资产时，必须使用隔离的命名会话 ──
$PY $B login --session ecs
$PY $B mfa --code-stdin --line 1 --session ecs # 资产 001；随后可精确进入 H20 Pod
$PY $B login --session rtx5000
$PY $B mfa --code-stdin --line 2 --session rtx5000 # 资产 002；已是 5000 Pro 物理机
$PY $B run 'hostname; nvidia-smi -L' --session rtx5000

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
# 所有命令支持 --remote <key>、--session <name> 与 --run <dir>。
# default 会话仍落 logs/bastion/<remote>/；命名会话落 logs/bastion/<remote>/<session>/。
# 同一 (remote,session) 重连会替换旧 PTY，不同 session 互不停止。
```

## §3 连接配方 (已在真机验证)

**MFA 时序铁律**: 必须**先 `login` 拉到 MFA 提示符, 再按固定优先级获取本轮验证码**, 拿到后立刻 `mfa`。短信必须先在提示符输入 `SMS` 触发；本地 TOTP 必须临提交时计算，并保证当前 30 秒窗口至少剩余 20 秒；Chrome 码必须刷新页面后读取。提示符仍在且 daemon 存活时复用同一认证会话，只有连接已退出/`Permission denied` 时才新建 `login`。不要提前取码、不要复用旧短信或旧页面上的验证码。

```bash
# 1) 登录堡垒机 → 停在 MFA 提示符
$PY $B login --remote panyue
#    输出 "MFA prompt is up" 后才进入下面的验证码获取流程

# 2) 从 stdin 送入本轮新验证码 → 资产菜单选机 → 落到云主机 shell
$PY $B mfa --code-stdin --remote panyue
#    内部: 送码 → 等 [Search] 资产菜单 → 分开发送 ":"/"1"/Enter → 高亮后再 Enter → 等 shell

# 3) 进入 GPU K8s Pod (需要 GPU 训练时)
$PY $B gpu --pod sample-test-deploy-test-7b4cd7d77c-sk92v --remote panyue
#    内部严格发送且不预查 Pod:
#    kubectl exec -it sample-test-deploy-test-7b4cd7d77c-sk92v -c demo -n nffund -- bash

# 4) 会话内运维 (可跨任意多次工具调用)
$PY $B run 'hostname; nproc; nvidia-smi --query-gpu=name,memory.total --format=csv'
$PY $B run 'cd /lakebase/panyue/aqh && ls -la'

# 退出 GPU Pod 回到云主机 (不需要 GPU 时)
$PY $B send 'exit' --enter
```

> `mfa --line N`: 资产菜单有多台时指定连第 N 行 (默认 1)。选机原理见 §8。
> `gpu` 的 Pod 解析优先级: `--pod` > config `gpu_k8s.pod` > Running Pod fallback。`--discover` 会显式忽略 config Pod。namespace/container 从 config 读取 (默认 `nffund` / `demo`)。
> 当前稳定映射：`--line 1` 是资产 001 ECS，只有它允许执行 `gpu`；`--line 2` 是资产 002 5000 Pro 物理机，登录后已经在目标 CUDA 主机，禁止对它执行 `gpu`。

### MFA 获取顺序（用户已授权本机读取时）

1. **先 `login`，后取码**。只有 `screen` 显示当前会话停在 `Please Input Mfa Code` 时，才刷新验证码来源。
2. **第一优先级：Bash + `imsg` 短信通道**。在已到 MFA prompt 的全新 rundir 直接执行：

   ```bash
   agent/skills/compute/aliyuncs/scripts/mfa_sms_imsg.sh \
     --run logs/bastion/<fresh-rundir> --remote panyue \
     --session <default|ecs|rtx5000> --line <1|2>
   ```

   helper 先读取 fresh rundir 的 `daemon.pid` mtime 作为本轮登录起点，再取 Messages 全局 message-rowid 水位、启动 `imsg watch --json --debounce 100ms --since-rowid <watermark>`，随后向同一认证会话发送一次 `SMS`。针对“登录一进入 MFA prompt 就已自动下发短信”和“虚拟发送号码变化”的实际故障，监听采用三路互补：`imsg watch` 实时流、`imsg chats/history` 扫描、同一 `chat.db` 的只读全局 rowid 扫描；history 除 recent chats 外，还通过 `chat_message_join` 直接找到本轮登录后有新消息的 chat id，因此不依赖号码、chat id 或 recent-chat 排序，且可由 `imsg` 解码只存于 `attributedBody` 的正文。新鲜度规则为 `id > watermark` **或** `created_at >= 本轮登录起点`；随后仍必须满足非本人发送且正文同时含“阿里云 / 验证码 / 6 位数字”。watcher 单独退出只降级，不再提前结束整轮监听。

   监听持续到固定的 **60 秒 / 120 秒 / 180 秒**三个检查点：前两次未命中只记录 `MISS` 并继续，任一时刻捕获后立即经 stdin 调用 `mfa`；只有 180 秒仍未命中才返回 124。发送方号码和 chat id 都不写死。验证码只保存在 shell 内存变量，不落文件、不写 argv、不回显。旧 `--timeout` 参数仅为兼容保留，传入时会提示弃用并仍执行三个固定检查点。
3. `Two-Step Vertication failure` 可能只是短信下发后的提示，不足以判断会话已经失效。helper 会复核 daemon ALIVE 且屏幕仍在 MFA prompt 后才提交；若原认证 child 已退出，helper 会自动创建派生的新 rundir、重新 `login` 到提示符，并立即提交本轮刚由 rowid 门禁捕获的新码，最后打印实际 `MFA_RUN_DIR`。
4. **第二优先级：基于密钥本地计算 TOTP**。仅在短信 helper 返回 124，或 `imsg`/Messages DB 本身不可用时启用。计算器 [[agent/skills/compute/aliyuncs/scripts/mfa_totp.py|mfa_totp.py]] 只用 Python 标准库按 RFC 6238（HMAC-SHA1、30 秒、6 位）计算，不再访问 Chrome。密钥一次性写入 macOS 登录钥匙串，不进入仓库、`config/`、`logs/`、shell history 或进程参数：

   ```bash
   # 首次登记：终端无回显输入 Base32 key，也可直接粘贴 otpauth://totp URI
   $PY agent/skills/compute/aliyuncs/scripts/mfa_totp.py enroll
   # 登记后校验（只报告参数/剩余秒数，不显示 key 或验证码）
   $PY agent/skills/compute/aliyuncs/scripts/mfa_totp.py status

   # 每次使用：窗口不足 20 秒时自动等到下一周期，验证码经 stdin 直送 bastion.py
   $PY agent/skills/compute/aliyuncs/scripts/mfa_totp.py submit \
     --remote panyue --session <default|ecs|rtx5000> \
     --run <current-rundir> --line <1|2>
   ```

   `submit` 的 argv 不含 key 或验证码。若 Keychain 未登记、key 格式/参数不符，直接进入第三优先级；若一个剩余时间充足的新 TOTP 被堡垒机明确拒绝，只允许复核一次本机时间与 key 登记，不连续消耗认证次数。
5. **第三优先级：通过 Computer Use 查看“信息”App**。只有 `imsg` 三路短信读取失败且本地 TOTP 不可用/被确认拒绝时，才启动或聚焦“信息”，定位本轮输入 `SMS` 后到达的最新阿里云消息。发送方可能变化，以 rowid 水位之后的到达时间和正文语义为准；读取后仍通过 `$PY $B mfa --code-stdin ...` 提交，不把码放入 argv。若原会话已退出，按第 3 步派生 rundir 重新 `login` 后立即提交本轮短信。
6. **第四优先级：Chrome 页面验证码**。前三路均不可用时，才用 Computer Use 启动/聚焦 Chrome，打开收藏页 `http://gauth.apps.gbraad.nl/#main`，强制刷新后只读取标签恰为 **`aliyuncs`** 的当前 6 位码；不可复用刷新前的 DOM/截图。若剩余周期不足 20 秒，等待下一周期并重新读取，再经 `mfa --code-stdin` 提交。
7. 若命令报告“asset menu not detected”，先看 `screen`：已出现目标云主机 shell即成功，禁止重复提交；只有当前认证确实失败才重新触发新短信。
8. **固定优先级不可调换**：`imsg SMS → Keychain key 本地 TOTP → “信息”App → Chrome`。验证码不写入 skill/config，不放入远端 `run` 命令，也不在最终回复复述；TOTP key 只允许存放在 macOS 钥匙串。四路都不可用时才请用户手工提供当前 6 位码。

> 短信必须先取得全局 rowid 水位并启动 watcher、再输入 `SMS` 触发；watch / 无时间过滤 history / 只读 rowid 扫描互补，避免 UI 同步、多轮工具调用、chat 时间投影延迟或单一 filesystem event 漏报造成验证码过期。随后有的认证会话仍保留 MFA prompt、可原会话提交，有的会最终断开并要求新建 `login`；必须按 `screen`/`status` 的事实分流。

### 访问方式选择 (默认决策)

| 层 | 最佳入口 | 原因 |
|---|---|---|
| laptop → 堡垒机 → 云主机 | `login` + `mfa` 的持久 PTY | MFA 与 curses 菜单必须有真 TTY, 不能用一次性 SSH 命令替代 |
| 同时进入资产 001 与 002 | `--session ecs` / `--session rtx5000` 两个隔离 PTY | 一个资产的重连不得杀掉另一资产会话；每个命名槽位仍只允许一个活 PTY |
| 云主机命令 | 活会话内 `run` | 保留已选资产与 kubeconfig 上下文, 可回收退出码 |
| 云主机 → 已知 GPU Pod | **精确 `kubectl exec -it POD -c demo -n nffund -- bash`** | 不依赖 list 权限/API 延迟, 不会误选 `.items[0]` |
| Pod 已轮换且名称未知 | `gpu --discover` | 只作为显式 fallback, 仅从 Running Pod 中选择 |
| 小代码/配置 bundle（tar.gz ≤4 MiB） | 云主机 shell 下 `upload` 到 `/lakebase/panyue/aqh` | 保留 AQH 相对路径并逐 chunk 校验；完整命令低于 PTY canonical line 上限 |
| 中大型文件 / 已有单文件产物 | **Alibaba Bastionhost SFTP** | 经 60022 端口和同一 MFA 访问资产文件系统，避免 base64 放大与逐 chunk RTT；传后用 ECS `sha256sum` 复核 |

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

> **违反目录纪律 = 破坏团队信任**。一般任务只在 `/lakebase/panyue/` 下写文件；公共 raw 写入不是 compute skill 的默认权限，必须有用户对具体数据集的显式授权，并路由对应 data skill/pipeline，以单写者、可回滚、校验后原子切换执行。

### 标准工作流: 代码上传 → 数据挂载 → 远端计算

```bash
# ── Step 1a: 上传小代码 bundle (login + mfa 后) ──
# tar.gz 必须 ≤4 MiB；每条 PTY 命令保持在 canonical line 上限内，逐 chunk
# 验证 rc，末端校验 sha256；始终保留 AQH 根相对路径。
$PY $B upload quant_core factor matrix config

# ── Step 1b: 中大型文件走 Alibaba Bastionhost SFTP ──
# SFTP 使用独立 rundir；不要覆盖正在运维的 shell 会话。
D=agent/skills/compute/aliyuncs/scripts/bastion_session.py
S=logs/bastion/panyue-sftp
$PY $D --run $S start --cmd \
  "sftp -P 60022 panyue@nawgeosvtp-public.bastionhost.aliyuncs.com"
# 看到 MFA prompt 后，严格按 §3 的四级顺序取码，再把本轮码送入同一 SFTP PTY：
$PY $D --run $S send '<CURRENT_CODE>' --enter
$PY $D --run $S wait 'sftp>' --timeout 30
# SFTP 根目录把堡垒机资产投影为目录；进入已验证资产后才看到 ECS 文件系统。
$PY $D --run $S send \
  'cd ssh_root@launch-advisor-20260626_192.168.1.86:22' --enter
$PY $D --run $S wait 'sftp>' --timeout 30
$PY $D --run $S send \
  'put /absolute/local/file /lakebase/panyue/aqh-data/path/file' --enter
$PY $D --run $S wait 'sftp>' --timeout 3600
# 传输后回到 ECS shell 校验本地/远端 SHA-256 一致；SFTP 只写本人目录。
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

# ── Step 3a: CPU/内存任务优先留在 ECS ──
$PY $B run 'cd /lakebase/panyue/aqh && /root/.venvs/aqh-cpu/bin/python -m quant_core.matrix build <name>'
$PY $B run 'cd /lakebase/panyue/aqh && /root/.venvs/aqh-cpu/bin/python <dq-or-pack-command>'

# ── Step 3b: 只有 CUDA 任务才精确进入 GPU Pod ──
$PY $B gpu --pod sample-test-deploy-test-7b4cd7d77c-sk92v
$PY $B run 'cd /lakebase/panyue/aqh && .venv/bin/python3 <gpu-train-command>'
```

> **数据默认不上传**: `/lakebase/data/raw` 是公共 raw 事实源，个人 `.data/raw` 只通过整体软链消费。云端不能访问权威 API 时，只有用户明确批准的**点状修复 bundle**可先上传到个人 staging；必须由对应数据源 skill 的离线 apply 流程，在校验 scope/schema/SHA-256、确认无活跃 writer、保留回滚锚后，原子维护公共 raw。没有该授权时公共 raw 仍严格只读。禁止上传整年 raw、完整 matrix 或把 staging 留成个人 COW raw。
>
> **代码路径**: `/lakebase/panyue/aqh/[quant_core|factor|matrix|config|...]` — ECS 与 Pod 完全一致, 与本地项目结构一致, 远端可直接 `python -m quant_core.xxx` 调用。

### 计算放置与并发纪律 (硬约束)

- **CPU/内存型工作优先 ECS**: matrix build/update、DQ、CPU pack 和大表聚合默认在 ECS 的 `/lakebase` 工作区运行；GPU Pod 不为这些任务占卡或承担无谓 CPU 负载。
- **GPU 工作才进 Pod**: CUDA smoke、训练、GPU 推理使用精确 `kubectl exec -it ... -c demo -n nffund -- bash`，产物仍写个人 Lakebase。
- **venv 不跨 ABI/挂载复用**: ECS 当前 Python 3.11，GPU Pod 当前 Python 3.10 且复用 Alibaba torch；ECS venv 优先放本地系统盘（当前 `/root/.venvs/aqh-cpu`），避免多进程 import/安装争用 PolarFS 元数据；Pod 使用个人 Lakebase 下的 `.venv` 以保留其镜像 torch 绑定。禁止两边共用同一个 venv 或覆盖 Pod torch；ECS 被替换时按固定版本重建本地 venv，代码/日志/产物仍落 Lakebase。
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

  产物固定落 `/lakebase/panyue/aqh/logs/jobs/<job>/{run.pid, run.log, run.exitcode}` (Lakebase 持久化, SSH 断连 / daemon 挂 / 堡垒机 idle 清退都不影响远端任务; 后续任意一次 `login` 后 `jobs` 即可续查)。**禁止**:
  - ❌ 用 `run '<训练/回测命令>' --timeout 99999` 前台阻塞 —— 堡垒机 idle 一断即被 SIGHUP (r4 训练一天零产出的直接原因)
  - ❌ 用 `run 'nohup ... &'` 裸起 —— 没有 PID/exitcode 文件, `jobs` 无从查询, 也无法精确 `signal`
  - ❌ 对活跃任务发 `signal --sig STOP` (`--force` 才允许) —— 恢复必须发 CONT, 若同时 MFA 失败会导致进程无限停滞 (us_abcm 回测事故直接原因)
- **交互式程序** (需要连续按键的 TUI): 用 `send` / `key` + `screen` 手动驱动 (与堡垒机菜单同理)。
- **退出 GPU Pod**: `send 'exit' --enter` 或 `key ctrl-d` — 回到云主机 shell; `run` 命令随后在云主机执行。
- **当前所在层判断**: `run 'hostname; pwd'` — 云主机返回 `iZuf64b...`, GPU Pod 返回 K8s Pod hostname。
- **文件传输分流**: tar.gz ≤4 MiB 的小代码/配置 bundle 才用带 chunk rc + archive SHA-256 校验的 `upload`；上传器对超限、缺失路径、项目外路径、整个项目根与重复 member 一律 fail-closed。中大型单文件/产物走 §4 已验证的 Bastionhost SFTP，并在 ECS 复核 SHA-256。archive member 必须保留 AQH 根相对路径，禁止 basename 扁平化。未验证的 `tunnel` 不进入正式部署链。共享数据不从本地重复上传；只有用户明确批准且由数据源 skill 生成的点状修复 inventory+parquet+manifest 三件套可传到本人 staging，再按 §4 的单写/校验/原子流程应用到公共 raw。不要把大文件塞进 `run` 的 stdout。

## §6 资产盘点 (截至 2026-07-20；仅稳定事实, 不记录瞬时健康态)

### 资产 001：云主机 (launch-advisor-20260626)

| 项 | 值 |
|---|---|
| 资产名 / 内网 | `launch-advisor-20260626` · `192.168.1.86:22` · 登录用户 `root` |
| 主机名 | `iZuf64bfoodggg6wza44g2Z` |
| CPU / 内存 | **64 核 / 247 GiB** (重型 CPU 机) |
| GPU | **无** (matrix / DQ / 数据调度等 CPU、内存型重计算) |
| Lakebase 挂载 | `/lakebase` (个人: `/lakebase/panyue/`, 数据: `/lakebase/data/`; 与 GPU Pod 一致) |
| OS / Python | Linux 6.6 x86_64 (Alinux) · `/usr/bin/python3` = 3.11.6 |
| 工具链 | kubectl ✓ · 无 uv / conda / git / docker (需自备或用 lakebase 共享安装) |

### GPU K8s Pod (通过 kubectl exec 进入)

| 项 | 值 |
|---|---|
| K8s namespace | `nffund` |
| container | `demo` |
| 首选 Pod 名称 | `sample-test-deploy-test-7b4cd7d77c-sk92v` (config 固定直连；轮换后用 `--pod` 更新或显式 `--discover`) |
| Lakebase 挂载 | `/lakebase` (个人: `/lakebase/panyue/`, 数据: `/lakebase/data/`) |
| GPU | **2×NVIDIA H20 96GB**（Pod 内逻辑 GPU0/GPU1；物理 UUID 每次启动门禁记录） |
| 当前精确进入命令 | `kubectl exec -it sample-test-deploy-test-7b4cd7d77c-sk92v -c demo -n nffund -- bash` |

### 资产 002：GPU 物理机 (launch-advisor-20260720)

| 项 | 值 |
|---|---|
| 资产名 / 内网 | `launch-advisor-20260720` · `192.168.11.121:22` · 登录用户 `root` |
| 主机名 | `iZuf606k0wbvkunvwrh683Z` |
| CPU / 内存 | **64 逻辑核 / 371 GiB** |
| GPU | **2×NVIDIA RTX PRO 5000 72GB Blackwell**（逻辑 GPU0/GPU1；compute capability 12.0） |
| Lakebase 挂载契约 | `/lakebase`（与资产 001 ECS/Pod 同一共享存储；单次 FUSE stale 只按 §7 临时事件处理） |
| 访问方式 | 堡垒机 `mfa --line 2` 后已在目标 GPU 主机；**不得执行 `gpu`/kubectl exec** |

> **定位**: 资产 001 ECS 是 CPU/内存型重计算与 K8s 调度层，其 Pod 提供 2×H20；资产 002 是直连的 2×RTX PRO 5000 CUDA 执行面。三者通过根路径 `/lakebase` 共享代码和数据，无需搬运；两类 GPU 同时工作时分别使用 `--session ecs` 与 `--session rtx5000`，不能把四卡描述成同一主机上的 GPU0..GPU3。

## §7 会话生命周期、临时故障与持久化纪律

- **rundir 非持久**: `logs/bastion/<remote>/` 在 gitignore 内, 仅保存当前会话输出与临时故障证据, 不入版本、不走 OSS。任何代码不得假定旧 rundir 常在。
- **收尾**: 用完 `logout` 关闭 (它会 `exit` 退 Pod + 云主机 + 堡垒机再杀守护进程)。**不要**把会话长期空挂在团队共享机上 —— 长跑任务用 nohup 模式 (输出写 lakebase), 然后 `logout`。
- **命名会话槽位**: 每个 `(remote,session)` 只允许一个由 `bastion.py` 管理的 shell。default 槽登记在 `logs/bastion/.sessions/<remote>.active`；命名槽登记在 `<remote>.<session>.active`。同槽新 `login` 会先关闭旧 PTY，避免重试累积；只有确需同时运维不同资产时才使用少量稳定名称（当前 `ecs` / `rtx5000`），一个槽位重连不得关闭另一槽位。独立 SFTP rundir不登记为 shell 槽，传输结束后必须 `stop`。
- **受限沙箱存活探针**: 本地受限执行环境可能令 `kill(pid, 0)` 返回 `EPERM`；这表示 PID 存在但无探测权限，不等于 daemon 已退出。`bastion_session.alive()` 必须仅把 `ESRCH` 等真实查无进程视为死亡，并以 `child.exit`/当前 screen 共同判断远端会话状态。
- **保活**: ssh 显式使用 `ServerAliveInterval=30`、`ServerAliveCountMax=3`、`TCPKeepAlive=yes`; 这能检测网络黑洞，不能覆盖堡垒机业务闲置/安全策略，远端主动断开后仍需 `login` 重连。
- **Lakebase 写入纪律**: 代码、matrix/cache、checkpoint 与结果只写 `/lakebase/panyue/`；个人 `aqh-data/raw` 必须保持指向 `/lakebase/data/raw` 的整体软链。公共 raw 默认只读，只有用户对具体数据集显式授权并经 data skill 单写/校验/原子切换时例外；其他公共目录与他人目录永不写入。
- **安全**: 验证码仅在当前 MFA 提示符出现后按上节获取，不写入任何文件/日志，不在 `run` 里回显，也不在对用户的最终回复中复述。TOTP key 只存 macOS 登录钥匙串，项目文件仅保存 RFC 6238 计算逻辑和 Keychain service/account 标识。

### 临时故障的持久化边界 (硬约束)

| 信息类型 | 落点 | 生命周期 |
|---|---|---|
| 拓扑、资产名、挂载点、精确访问命令等稳定契约 | 本 SKILL / `config/auto_compute.yaml` | 经真机验证后持久维护 |
| 单次 timeout、网络策略波动、API 暂不可达、PolarFS 短时卡顿 | `logs/bastion/<remote>/out.log` + 当次对话状态 | **仅运行态**, logout/恢复后即关闭, 不写入资产盘点或配置 |
| checkpoint、训练日志与正式结果 | `/lakebase/panyue/` | 任务产物, 按训练/研究契约持久化 |

- **单次失败不升级为长期事实**: 不因一次 `i/o timeout`、D-state 或 `kubectl` 重试就把 GPU Pod / Lakebase 标成“不可用”, 也不据此永久改访问路径、Pod 配置或资产描述。
- **本地 daemon 退出也是运行态事件**: 远端 `nohup`/`setsid` 任务不会因本地持久 PTY 断开而停止。先用新的 rundir 重新 `login`，再读取远端 marker；不要把“会话死了”误报成“训练死了”。
- **重连不叠加同槽会话**: 新 rundir 只用于保留本轮故障证据；`login --session <name> --run <new>` 会接管该命名槽并关闭该槽原登记会话。并行轮询复用当前槽位的 `run`，不要为每次轮询创建新连接；不同资产并行只用预先约定的 `ecs` / `rtx5000` 两槽。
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
| MFA 送了没进菜单 | 码错/过期, 或提示符已超时; `screen` 看当前屏, 必要时 `logout` 重来。 |
| 输入 `SMS` 后显示 failure/permission denied | 用 `mfa_sms_imsg.sh` 保证 rowid 水位 + `imsg watch/history` + `chat.db` 只读补偿先于 SMS 触发；prompt 仍在且 daemon ALIVE 就原会话立即提交，child 已退出则 helper 自动派生新 rundir/login 并提交本轮新码。不得复用历史码或仅凭一行 failure 推断资源状态。 |
| “信息”里已有新短信但 helper 一直 MISS | 确认使用 fresh rundir，且当前脚本同时以 `daemon.pid` 登录起点补偿 rowid 水位竞态、通过 `chat_message_join` 发现更换虚拟号码后的候选 chat，并用 `imsg history` 解码 `attributedBody`；watcher 退出只应显示降级告警并继续到 180 秒。仍失败时按固定优先级转本地 TOTP，再用 Computer Use 查看“信息”。 |
| 本地 TOTP 报未登记或 key 无效 | 执行 `mfa_totp.py enroll`，在无回显提示中录入 Base32 key/`otpauth://totp` URI，再用 `status` 校验。禁止把 key 写进 `config/`、SKILL、命令行或聊天记录。 |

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
| `nvidia-smi` 不存在 | Pod 可能未分配 GPU; 检查 `run 'kubectl describe pod <name> -n nffund'` 看 GPU 资源请求 |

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

`config/auto_compute.yaml#aliyuncs` (由 [[agent/skills/compute/config.py|compute/config.py]] 统一加载):

```yaml
aliyuncs:
  remote_base: /lakebase/panyue/aqh        # ECS / GPU Pod 统一个人工作区
  lakebase:
    cloud_host_mount: /lakebase             # ECS Lakebase 挂载点（与 Pod 一致）
    gpu_pod_mount: /lakebase                # GPU Pod Lakebase 挂载点
    personal_ns: panyue                     # 个人命名空间 (只写自己目录)
    shared_data_dir: data                   # 共享数据目录名 (只读, 结构同 .data/)
  gpu_k8s:
    pod: sample-test-deploy-test-7b4cd7d77c-sk92v  # 首选 Pod: 直接 exec, 不预先 list
    namespace: nffund                       # K8s namespace
    container: demo                         # K8s container name
  remotes:
    panyue:
      ssh:
        host: nawgeosvtp-public.bastionhost.aliyuncs.com
        port: 60022
        user: panyue
        mfa_code: true                      # 登录需二次验证
        default_machine_name: launch-advisor-20260626
        machines:
          "001":
            name: launch-advisor-20260626
            ip: 192.168.1.86
            port: 22
            role: ecs_k8s_control
          "002":
            name: launch-advisor-20260720
            ip: 192.168.11.121
            port: 22
            role: rtx5000_physical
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

- 底层驱动器: [[agent/skills/compute/aliyuncs/scripts/bastion_session.py|bastion_session.py]] (通用持久 PTY: start/send/key/read/screen/wait/status/stop)
- 编排器: [[agent/skills/compute/aliyuncs/scripts/bastion.py|bastion.py]] (login/mfa/gpu/upload/tunnel/run/screen/logout)
- 短信 MFA: [[agent/skills/compute/aliyuncs/scripts/mfa_sms_imsg.sh|mfa_sms_imsg.sh]] (`imsg watch` + 无时间过滤 history + 全局 rowid 只读补偿，SMS 后触发、验证码到达即提交)
- 本地 TOTP: [[agent/skills/compute/aliyuncs/scripts/mfa_totp.py|mfa_totp.py]] (macOS Keychain seed + Python 标准库 RFC 6238，当前 6 位码经 stdin 直送)
- 同域: [[agent/skills/compute/featurize/SKILL.md|featurize (独立 GPU 批处理)]] · [[agent/README.md|agent 治理]]
- **反模式**:
  - ❌ 自写一次性 `ssh host cmd` (堡垒机交互式, 无法表达)
  - ❌ 把大文件塞 `run` 的 stdout 或 PTY base64 `upload`（小包用 upload；中大型文件用 Bastionhost SFTP；共享数据直接读 Lakebase）
  - ❌ 把 `tunnel -L ...:localhost:22` 当作已选资产的可靠通道 (目的端在外层堡垒机上下文解析)
  - ❌ 从本地上传整年 raw、完整 matrix 或其他大块数据到 lakebase（点状 bundle 只能暂存个人 staging，并须在显式授权下由 data skill 原子应用到公共 raw）
  - ❌ 把 `/lakebase/panyue/aqh-data/raw` 改回实目录或个人 COW raw（必须整体软链 `/lakebase/data/raw`）
  - ❌ 未经用户对具体数据集显式授权就写公共 raw，或写入其他公共目录/他人目录
  - ❌ 把 checkpoint / 训练结果写到 Pod 临时盘 (Pod 重启即丢, 必须写 lakebase)
  - ❌ root 会话长期空挂共享机
  - ❌ 把 rundir 当持久产物依赖
  - ❌ 把 TOTP key 写进 SKILL、config、logs、shell history、argv 或聊天记录（只允许 macOS 钥匙串）
  - ❌ 提前向用户要 MFA 码 (SMS/Email 到提示符才下发)

---
name: aliyuncs
description: 阿里云堡垒机 (Bastion Host) 远端运维工具。维持「MFA 登录堡垒机 → curses 资产菜单选机 → 云主机 shell → kubectl exec 进 GPU K8s Pod」的 4-hop 活会话, 跨多次工具调用持续收发 command/output。Lakebase 共享存储: 代码上传到个人目录, 数据只读挂载, 远端计算。触发词：/auto-compute:aliyuncs、阿里云堡垒机、bastion、云子运维、aliyuncs、堡垒机连机、lakebase、GPU Pod。当需要连接阿里云堡垒机后面的团队资产机做远端运维 (跑命令 / 上传代码 / 查环境 / 长跑调度 / GPU 训练), 或需要一个能跨工具调用保持交互式 SSH 会话的通道时, 使用本 skill; 不要自写 ssh 一次性命令 (堡垒机是 MFA + 交互菜单, 一次性 ssh 无法表达)。
argument-hint: '[login|mfa <code>|gpu|upload <paths...>|run "<cmd>"|tunnel|screen|status|logout] [--remote panyue]'
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
# ── 流程编排 ──
phase: forward
depends-on:
  - "config/auto_compute.yaml#aliyuncs.remotes.<remote>.ssh 存在 (host/port/user/mfa_code/machines)"
  - "config/auto_compute.yaml#aliyuncs.lakebase 存在 (cloud_host_mount/gpu_pod_mount/personal_ns)"
  - "config/auto_compute.yaml#aliyuncs.gpu_k8s 存在 (namespace/container)"
  - "用户可提供当前 MFA 验证码 (OTP/SMS/Email, 6 位)"
produces:
  - "logs/bastion/<remote>/ (会话 IPC: in.fifo + out.log + daemon.pid; gitignore, 非持久)"
  - "远端命令的 stdout/stderr + 退出码 (回收到本地, 不落 matrix/cache)"
  - "远端 lakebase 上的代码部署 (个人目录 /lakebase[data]/panyue/aqh/)"
skip-allowed: true
---

# /auto-compute:aliyuncs — 阿里云堡垒机远端运维 (4-hop + Lakebase)

> **适用场景**: 连接阿里云堡垒机后面的团队资产机做远端运维 —— 跑命令、上传代码、查环境、调度长跑、GPU 训练。堡垒机是**交互式**的 (先 MFA, 再从 vim 式资产菜单选机), 一次性 `ssh host cmd` 无法表达, 必须维持一个**活会话**。
>
> **4-hop 架构** (2026-07-10 更新): `[laptop] → [堡垒机 (MFA)] → [云主机] → [K8s GPU Pod]`
> - **云主机** (64 核 / 247 GiB CPU): CPU 运维 / 数据调度 / 轻计算
> - **GPU Pod** (K8s 容器, kubectl exec 进入): GPU 训练 / 重计算
> - **Lakebase 共享存储**: 云主机挂载 `/lakebasedata`, GPU Pod 挂载 `/lakebase` — 同一物理存储, 代码和数据共享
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
$PY $B login                      # 拉起 ssh, 停在 MFA 提示符 (然后向用户要码)
$PY $B mfa <CODE>                 # 送验证码 → 资产菜单选机 → 落到云主机 shell
$PY $B gpu                        # 从云主机 kubectl exec 进 GPU K8s Pod
$PY $B status                     # 会话是否存活
$PY $B logout                     # 优雅登出 + 关守护进程

# ── 代码部署 ──
$PY $B upload <path1> [path2...]  # 打包本地代码 → tar+base64 传到 lakebase 个人目录
$PY $B upload quant_core factor matrix config  # 示例: 上传核心模块
$PY $B tunnel [--local-port 2222] # SSH ~C 端口转发 (rsync 快速上传用)

# ── 指令交互 ──
$PY $B run '<shell 命令>'         # 在当前 shell (云主机或 GPU Pod) 跑命令, 回收 stdout + 退出码
$PY $B screen                     # 渲染当前终端屏 (curses 感知, 排障用)
$PY $B read [--tail N] [--raw]    # 读会话累计输出
$PY $B send '<text>' [--enter]    # 底层: 送任意文本 (+可选回车)
$PY $B key <name[,name...]>       # 底层: 送命名键 (enter/esc/up/down/ctrl-c/...)
# 所有命令支持 --remote <key> (默认 panyue) 与 --run <dir> (默认 logs/bastion/<remote>/)
```

## §3 连接配方 (已在真机验证)

**MFA 时序铁律**: OTP/SMS/Email 里, SMS/Email 验证码是**到达提示符时才下发**。所以必须**先 `login` 拉到 MFA 提示符, 再向用户要码**, 拿到立刻 `mfa`。不要提前要码。

```bash
# 1) 登录堡垒机 → 停在 MFA 提示符
$PY $B login --remote panyue
#    输出提示 "MFA prompt is up" 后, 用 AskUserQuestion / 直接询问用户当前验证码

# 2) 送验证码 (示例 156129) → 资产菜单选机 → 落到云主机 shell
$PY $B mfa 156129 --remote panyue
#    内部: 送码 → 等 [Search] 资产菜单 → 送 ":1"+Enter → 等 [root@...]# shell 提示符

# 3) 进入 GPU K8s Pod (需要 GPU 训练时)
$PY $B gpu --remote panyue
#    内部: kubectl get pod -n nffund → 找到 Pod → kubectl exec -it <pod> -c demo -n nffund -- bash

# 4) 会话内运维 (可跨任意多次工具调用)
$PY $B run 'hostname; nproc; nvidia-smi --query-gpu=name,memory.total --format=csv'
$PY $B run 'cd /lakebase/panyue/aqh && ls -la'

# 退出 GPU Pod 回到云主机 (不需要 GPU 时)
$PY $B send 'exit' --enter
```

> `mfa --line N`: 资产菜单有多台时指定连第 N 行 (默认 1)。选机原理见 §8。
> `gpu` 命令查询 K8s namespace 和 container 名称从 config 读取 (默认 `nffund` / `demo`)。

## §4 Lakebase 共享存储架构与工作流

### 存储拓扑

```
┌─────────────────────────────────────────────────────────┐
│              Lakebase OSS (团队共享文件存储)               │
│                                                          │
│  /data/          ← 团队共享数据 (只读, 结构同本地 .data)   │
│  /panyue/        ← 个人工作区 (读写, 只能操作自己目录)     │
│  /other-user/    ← 其他用户 (不可写)                      │
│  /shared/        ← 公共文件 (不可写)                      │
└────────────┬──────────────────────────┬──────────────────┘
             │                          │
     ┌───────┴───────┐          ┌───────┴───────┐
     │   云主机       │          │   GPU Pod     │
     │ /lakebasedata │          │ /lakebase     │
     └───────────────┘          └───────────────┘
```

### 目录纪律 (硬约束)

| 路径 | 权限 | 用途 |
|------|------|------|
| `/lakebase[data]/panyue/*` | **读写** (仅本人) | 个人代码、结果、临时文件 |
| `/lakebase[data]/data/` | **只读** | 团队共享数据 (结构同本地 `.data/`: raw/matrix/cache/factor/strategy) |
| `/lakebase[data]/<其他用户>/*` | **禁止写入** | 其他人的工作区 |
| `/lakebase[data]/shared/*` | **禁止写入** | 公共文件 |

> **违反目录纪律 = 破坏团队信任**。agent 只在 `/lakebase[data]/panyue/` 下写文件, 不动其他人的目录和公共文件。

### 标准工作流: 代码上传 → 数据挂载 → 远端计算

```bash
# ── Step 1: 上传代码 (login + mfa 后) ──
# 方法 A: upload 命令 (tar+base64 通过 PTY, 稳定但较慢, 适合小批量更新)
$PY $B upload quant_core factor matrix config

# 方法 B: tunnel + rsync (快速, 适合首次部署或大批量)
$PY $B tunnel                                    # 建立 SSH 端口转发
# 然后在另一个终端:
rsync -avz -e "ssh -p 2222 -o StrictHostKeyChecking=no root@localhost" \
  quant_core/ factor/ matrix/ config/ \
  root@localhost:/lakebasedata/panyue/aqh/

# ── Step 2: 在远端建立 .data 软链接 ──
# 云主机侧:
$PY $B run 'cd /lakebasedata/panyue/aqh && ln -sfn /lakebasedata/data .data'
# GPU Pod 侧 (进 Pod 后):
$PY $B run 'cd /lakebase/panyue/aqh && ln -sfn /lakebase/data .data'

# ── Step 3: 远端计算 (与本地调用方式一致) ──
$PY $B run 'cd /lakebase/panyue/aqh && python -m quant_core.factor.runner ...'
$PY $B run 'cd /lakebase/panyue/aqh && python -m quant_core.matrix build <name>'
```

> **数据不上传**: `/lakebase[data]/data/` 已有团队共享数据 (结构同本地 `.data/`), 只需挂载为 `.data` 软链接, 不需要从本地上传数据。
>
> **代码路径**: `/lakebase[data]/panyue/aqh/[quant_core|factor|matrix|config|...]` — 与本地项目结构一致, 远端可直接 `python -m quant_core.xxx` 调用。

## §5 会话内运维模式

- **`run '<cmd>'`** 是主力: 用 split-string 完成哨兵 (`echo "__AQH""_EOC__$?"`, 完整 token 不出现在命令回显里, 只出现在输出), 精确框定输出并捕获退出码。默认 `--timeout 60`, 长跑命令调大。
- **长跑任务**: 用 `run 'nohup <cmd> > /lakebase[data]/panyue/job.log 2>&1 &'` 后台起, 再周期性 `run 'tail -n 40 /lakebase[data]/panyue/job.log'` 轮询; 会话可断开, 任务在远端继续 (lakebase 持久化, 不丢)。
- **交互式程序** (需要连续按键的 TUI): 用 `send` / `key` + `screen` 手动驱动 (与堡垒机菜单同理)。
- **退出 GPU Pod**: `send 'exit' --enter` 或 `key ctrl-d` — 回到云主机 shell; `run` 命令随后在云主机执行。
- **当前所在层判断**: `run 'hostname; pwd'` — 云主机返回 `iZuf64b...`, GPU Pod 返回 K8s Pod hostname。
- **传数据**: 大文件用 `tunnel` + rsync (§4 方法 B); 小代码更新用 `upload` (§4 方法 A); 不要把大文件塞进 `run` 的 stdout。

## §6 资产盘点 (截至 2026-07-10)

### 云主机 (launch-advisor-20260626)

| 项 | 值 |
|---|---|
| 资产名 / 内网 | `launch-advisor-20260626` · `192.168.1.86:22` · 登录用户 `root` |
| 主机名 | `iZuf64bfoodggg6wza44g2Z` |
| CPU / 内存 | **64 核 / 247 GiB** (重型 CPU 机) |
| GPU | **无** (CPU 运维 / 数据调度 / 轻计算) |
| Lakebase 挂载 | `/lakebasedata` (个人: `/lakebasedata/panyue/`, 数据: `/lakebasedata/data/`) |
| OS / Python | Linux 6.6 x86_64 (Alinux) · `/usr/bin/python3` = 3.11.6 |
| 工具链 | kubectl ✓ · 无 uv / conda / git / docker (需自备或用 lakebase 共享安装) |

### GPU K8s Pod (通过 kubectl exec 进入)

| 项 | 值 |
|---|---|
| K8s namespace | `nffund` |
| container | `demo` |
| Pod 名称 | 动态 (示例 `sample-test-deploy-test-7b4cd7d77c-sk92v`), 用 `kubectl get pod -n nffund` 查询 |
| Lakebase 挂载 | `/lakebase` (个人: `/lakebase/panyue/`, 数据: `/lakebase/data/`) |
| GPU | 有 (具体型号待 `nvidia-smi` 确认) |
| 进入命令 | `kubectl exec -it <pod> -c demo -n nffund -- bash` |

> **定位**: 云主机是 CPU 运维 / 数据调度层; GPU Pod 是训练 / 重计算层。二者通过 Lakebase 共享代码和数据, 无需数据搬运。

## §7 会话生命周期与纪律

- **rundir 非持久**: `logs/bastion/<remote>/` 在 gitignore 内, 仅本地排障, 不入版本、不走 OSS。任何代码不得假定旧 rundir 常在。
- **收尾**: 用完 `logout` 关闭 (它会 `exit` 退 Pod + 云主机 + 堡垒机再杀守护进程)。**不要**把会话长期空挂在团队共享机上 —— 长跑任务用 nohup 模式 (输出写 lakebase), 然后 `logout`。
- **保活**: ssh 已加 `ServerAliveInterval=30`; 堡垒机侧仍可能有闲置超时, 断开后 `login` 重连即可。
- **Lakebase 写入纪律**: 只在 `/lakebase[data]/panyue/` 下写文件; 不动其他人目录和公共文件; 数据目录 `/lakebase[data]/data/` 只读。
- **安全**: 验证码只在需要时向用户要, 不写入任何文件/日志; 不在 `run` 里回显机密。

## §8 故障排查 (curses 资产菜单 + K8s Pod)

### 堡垒机资产菜单 (已踩过的坑)

| 现象 | 真相 / 对策 |
|---|---|
| 输入数字没连上机器 | 数字进的是 `[Search]` 搜索框, 且**只匹配 NAME 字段**。选机不要打数字。 |
| 在菜单按 Enter 进了 `[Search]$` | 光标停在搜索框行时 Enter 会开搜索命令 shell (`ls`/`reload`/`exit`)。`ls` 可回列表视图。 |
| 方向键无反应 | 菜单在应用光标键模式, 方向键是 `ESC O A/B` 而非 `ESC [ A/B`; `bastion_session.py key up/down` 已用前者。 |
| 选机可靠方法 | **`:{行号}<Enter>`** (文档的 Jump) 会跳到该主机行并登录 —— `bastion.py` 的 `_select_asset` 即用此法, 单机=`:1`。 |
| MFA 送了没进菜单 | 码错/过期, 或提示符已超时; `screen` 看当前屏, 必要时 `logout` 重来。 |

### K8s GPU Pod

| 现象 | 真相 / 对策 |
|---|---|
| `gpu` 命令找不到 Pod | Pod 可能未启动; `run 'kubectl get pod -n nffund'` 查看状态; 可能正在拉镜像或 CrashLoopBackOff |
| `kubectl exec` 后 `run` 超时 | Pod 内 shell prompt 格式不同; `screen` 看当前屏, 手动 `send 'command\r'` |
| Pod 重启后名称变了 | `gpu` 命令每次动态查询 Pod 名称, 不缓存; 重新 `gpu` 即可 |
| 进了 Pod 但 lakebase 没挂载 | 检查 `run 'ls /lakebase/'`; Pod 可能未配置 volume mount; 联系 K8s 管理员 |
| `nvidia-smi` 不存在 | Pod 可能未分配 GPU; 检查 `run 'kubectl describe pod <name> -n nffund'` 看 GPU 资源请求 |

### 通用

| 现象 | 真相 / 对策 |
|---|---|
| 看不懂当前在哪一屏 | `screen` 用内置最小 VT 渲染器重建屏幕并标出高亮行 [HL] + 光标, 专为 curses 菜单排障。 |
| `run` 超时但命令还在跑 | 命令执行时间超过 `--timeout` (默认 60s); 调大 `--timeout` 或用 nohup 后台模式 |
| `upload` 传输出错 | 网络波动导致 PTY 数据丢失; 检查 `run 'ls -la /lakebasedata/panyue/aqh/'` 看已传文件; 重新上传 |

## §9 配置文件

`config/auto_compute.yaml#aliyuncs` (由 [[agent/skills/compute/config.py|compute/config.py]] 统一加载):

```yaml
aliyuncs:
  remote_base: /lakebasedata/panyue/aqh    # lakebase 个人工作区 (云主机侧)
  lakebase:
    cloud_host_mount: /lakebasedata         # 云主机 lakebase 挂载点
    gpu_pod_mount: /lakebase                # GPU Pod lakebase 挂载点
    personal_ns: panyue                     # 个人命名空间 (只写自己目录)
    shared_data_dir: data                   # 共享数据目录名 (只读, 结构同 .data/)
  gpu_k8s:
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
          num: 001
          name: launch-advisor-20260626
          ip: 192.168.1.86
          port: 22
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
- 同域: [[agent/skills/compute/featurize/SKILL.md|featurize (独立 GPU 批处理)]] · [[agent/README.md|agent 治理]]
- **反模式**:
  - ❌ 自写一次性 `ssh host cmd` (堡垒机交互式, 无法表达)
  - ❌ 把大文件塞 `run` 的 stdout (用 upload/tunnel+rsync)
  - ❌ 从本地上传数据到 lakebase (数据已在 `/lakebase[data]/data/` 共享, 只读挂载即可)
  - ❌ 写入 `/lakebase[data]/` 下非本人目录 (团队共享存储, 只操作 `/panyue/`)
  - ❌ 把 checkpoint / 训练结果写到 Pod 临时盘 (Pod 重启即丢, 必须写 lakebase)
  - ❌ root 会话长期空挂共享机
  - ❌ 把 rundir 当持久产物依赖
  - ❌ 提前向用户要 MFA 码 (SMS/Email 到提示符才下发)

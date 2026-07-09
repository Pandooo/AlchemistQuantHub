---
name: aliyuncs
description: 阿里云堡垒机 (Bastion Host) 远端运维工具。用一个纯 stdlib 持久 PTY 会话驱动器维持「MFA 登录堡垒机 → curses 资产菜单选机 → 落到目标机 shell」的活会话, 在连接活跃期跨多次工具调用持续收发 command/output。触发词：/auto-compute:aliyuncs、阿里云堡垒机、bastion、云子运维、aliyuncs、堡垒机连机。当需要连接阿里云堡垒机后面的团队资产机做远端运维 (跑命令 / 传数据 / 查环境 / 长跑调度), 或需要一个能跨工具调用保持交互式 SSH 会话的通道时, 使用本 skill; 不要自写 ssh 一次性命令 (堡垒机是 MFA + 交互菜单, 一次性 ssh 无法表达)。
argument-hint: '[login|mfa <code>|run "<cmd>"|screen|status|logout] [--remote panyue]'
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
# ── 流程编排 ──
phase: forward
depends-on:
  - "config/auto_compute.yaml#aliyuncs.remotes.<remote>.ssh 存在 (host/port/user/mfa_code/machines)"
  - "用户可提供当前 MFA 验证码 (OTP/SMS/Email, 6 位)"
produces:
  - "logs/bastion/<remote>/ (会话 IPC: in.fifo + out.log + daemon.pid; gitignore, 非持久)"
  - "远端命令的 stdout/stderr + 退出码 (回收到本地, 不落 matrix/cache)"
skip-allowed: true
---

# /auto-compute:aliyuncs — 阿里云堡垒机远端运维

> **适用场景**: 需要连接阿里云堡垒机 (Bastion Host) 后面的团队资产机做远端运维 —— 跑命令、查环境、传数据、调度长跑。堡垒机是**交互式**的 (先 MFA, 再从 vim 式资产菜单选机), 一次性 `ssh host cmd` 无法表达, 必须维持一个**活会话**。
>
> **与 [[agent/skills/compute/featurize/SKILL.md|featurize]] 的分工**: featurize 是「打包代码+数据 → 云 GPU 跑训练 → 回收」的批处理流水线; 本 skill 是**连通性 / 交互式远端运维层** —— 提供一条能跨多次工具调用保持活跃的 SSH 通道。二者正交: 本 skill 建立通道, 通道之上可以做任意 ops (含未来把 featurize 那套 pack/deploy 搬到 aliyuncs)。
>
> **本资产无 GPU** (64 核 / 247 GiB CPU 机), GPU 训练仍走 featurize。详见 §5。

## §1 核心机制 —— 为什么要持久会话守护进程

标准 `Bash` 工具每次调用都是独立子进程, shell 状态不跨调用存活; 而堡垒机需要一个**跨调用存活的交互式 PTY**:

- **登录是交互式的**: `ssh` → `Please Input Mfa Code` → curses 资产菜单 → 目标机 shell, 全程需要一个真 TTY。
- **运维是多步的**: agent 要在**连接活跃期**分多次工具调用持续 send 命令、read 输出。

解法 ([[agent/skills/compute/aliyuncs/scripts/bastion_session.py|bastion_session.py]], 纯 stdlib, 符合 P11): 一个 **detach 的守护进程**把 `ssh` 会话持在本地 `pty` 里, 通过磁盘上的 **FIFO 喂键入 + 日志文件收输出**。守护进程与 ssh 子进程在多次独立工具调用间存活, 每个子命令只是与它通信。

```
┌─ Bash 调用 #1 ─┐   ┌─ Bash 调用 #2 ─┐   ┌─ Bash 调用 #3 ─┐
│ login          │   │ run "..."      │   │ run "..."      │
└───────┬────────┘   └───────┬────────┘   └───────┬────────┘
        │ send/read via FIFO+log            │
        ▼                    ▼                     ▼
   ┌──────────────── 守护进程 (pty ⇄ ssh) 持续存活 ────────────────┐
   │  logs/bastion/<remote>/{in.fifo, out.log, daemon.pid}         │
   └───────────────────────────────────────────────────────────────┘
```

## §2 入口指令

统一入口 [[agent/skills/compute/aliyuncs/scripts/bastion.py|bastion.py]] (封装已验证的登录配方), 底层 [[agent/skills/compute/aliyuncs/scripts/bastion_session.py|bastion_session.py]] 为通用 PTY 驱动器。

```bash
B=agent/skills/compute/aliyuncs/scripts/bastion.py
PY=.venv/bin/python3

$PY $B login                      # 拉起 ssh, 停在 MFA 提示符 (然后向用户要码)
$PY $B mfa <CODE>                 # 送验证码 → 驱动资产菜单 → 落到目标机 shell
$PY $B run '<shell 命令>'         # 在目标机跑一条命令, 回收干净 stdout + 退出码
$PY $B screen                     # 渲染当前终端屏 (curses 感知, 排障用)
$PY $B read [--tail N] [--raw]    # 读会话累计输出
$PY $B send '<text>' [--enter]    # 底层: 送任意文本 (+可选回车)
$PY $B key <name[,name...]>       # 底层: 送命名键 (enter/esc/up/down/ctrl-c/...)
$PY $B status                     # 会话是否存活
$PY $B logout                     # 优雅登出 + 关守护进程
# 所有命令支持 --remote <key> (默认 panyue) 与 --run <dir> (默认 logs/bastion/<remote>/)
```

## §3 连接配方 (已在真机验证)

**MFA 时序铁律**: OTP/SMS/Email 里, SMS/Email 验证码是**到达提示符时才下发**。所以必须**先 `login` 拉到 MFA 提示符, 再向用户要码**, 拿到立刻 `mfa`。不要提前要码。

```bash
# 1) 登录 → 停在 MFA 提示符
$PY $B login --remote panyue
#    输出提示 "MFA prompt is up" 后, 用 AskUserQuestion / 直接询问用户当前验证码

# 2) 送验证码 (示例 156129) → 自动选资产 → 落 shell
$PY $B mfa 156129 --remote panyue
#    内部: 送码 → 等 [Search] 资产菜单 → 送 ":1"+Enter (跳转到第1行即登录唯一资产)
#          → 等 [root@...]# shell 提示符

# 3) 会话内运维 (可跨任意多次工具调用)
$PY $B run 'hostname; nproc; free -h | head -2'
$PY $B run 'cd /root && ls -la'
```

> `mfa --line N`: 资产菜单有多台时指定连第 N 行 (默认 1)。选机原理见 §7。

## §4 会话内运维模式

- **`run '<cmd>'`** 是主力: 用 split-string 完成哨兵 (`echo "__AQH""_EOC__$?"`, 完整 token 不出现在命令回显里, 只出现在输出), 精确框定输出并捕获退出码。默认 `--timeout 60`, 长跑命令调大。
- **长跑任务**: 用 `run 'nohup <cmd> > /root/job.log 2>&1 &'` 后台起, 再周期性 `run 'tail -n 40 /root/job.log'` 轮询; 会话可断开, 任务在远端继续。
- **交互式程序** (需要连续按键的 TUI): 用 `send` / `key` + `screen` 手动驱动 (与堡垒机菜单同理)。
- **传数据**: 本机 `scp`/`rsync` 走堡垒机端口直传更稳妥 (堡垒机代理), 大文件不要塞进 `run` 的 stdout。

## §5 资产盘点 (launch-advisor-20260626, 截至 2026-07-02)

| 项 | 值 |
|---|---|
| 资产名 / 内网 | `launch-advisor-20260626` · `192.168.1.86:22` · 登录用户 `root` |
| 主机名 | `iZuf64bfoodggg6wza44g2Z` |
| CPU / 内存 | **64 核 / 247 GiB** (重型 CPU 机) |
| GPU | **无** (`nvidia-smi` 不存在) → CPU 运维/计算, 非训练机 |
| OS / Python | Linux 6.6 x86_64 (Alinux) · `/usr/bin/python3` = 3.11.6 |
| 系统盘 `/` | 40G (可用 ~34G, 偏小; 数据盘待接入时确认) |
| 工具链 | 裸机: **无 uv / conda / git / docker** (接入长流程前需自备) |

> **判断**: 这是「云子运维主力**计算/运维**平台」, 适合 CPU 并行 (`concurrent.futures.ProcessPoolExecutor`) 与数据/调度 ops; GPU 训练继续走 featurize。
> **config 校正待办**: `config/auto_compute.yaml#aliyuncs.remote_base=/home/panyue` 与实际 root 登录 (`~=/root`) 不一致, 接入数据同步前需对齐。

## §6 会话生命周期与纪律

- **rundir 非持久**: `logs/bastion/<remote>/` 在 gitignore 内, 仅本地排障, 不入版本、不走 OSS。任何代码不得假定旧 rundir 常在。
- **收尾**: 用完 `logout` 关闭 (它会 `exit` 退目标机+堡垒机再杀守护进程)。**不要**把 root 会话长期空挂在团队共享机上 —— 长跑任务用 §4 的 nohup 模式, 然后 `logout`。
- **保活**: ssh 已加 `ServerAliveInterval=30`; 堡垒机侧仍可能有闲置超时, 断开后 `login` 重连即可。
- **安全**: 验证码只在需要时向用户要, 不写入任何文件/日志; 不在 `run` 里回显机密。

## §7 故障排查 (curses 资产菜单的坑, 已踩过)

| 现象 | 真相 / 对策 |
|---|---|
| 输入数字没连上机器 | 数字进的是 `[Search]` 搜索框, 且**只匹配 NAME 字段**。选机不要打数字。 |
| 在菜单按 Enter 进了 `[Search]$` | 光标停在搜索框行时 Enter 会开搜索命令 shell (`ls`/`reload`/`exit`)。`ls` 可回列表视图。 |
| 方向键无反应 | 菜单在应用光标键模式, 方向键是 `ESC O A/B` 而非 `ESC [ A/B`; `bastion_session.py key up/down` 已用前者。 |
| 选机可靠方法 | **`:{行号}<Enter>`** (文档的 Jump) 会跳到该主机行并登录 —— `bastion.py` 的 `_select_asset` 即用此法, 单机=`:1`。 |
| MFA 送了没进菜单 | 码错/过期, 或提示符已超时; `screen` 看当前屏, 必要时 `logout` 重来。 |
| 看不懂当前在哪一屏 | `screen` 用内置最小 VT 渲染器重建屏幕并标出高亮行 [HL] + 光标, 专为 curses 菜单排障。 |

## §8 配置文件

`config/auto_compute.yaml#aliyuncs` (由 [[agent/skills/compute/config.py|compute/config.py]] 统一加载):

```yaml
aliyuncs:
  remote_base: /home/panyue          # 待校正 (实际 root 登录)
  remotes:
    panyue:
      ssh:
        host: nawgeosvtp-public.bastionhost.aliyuncs.com
        port: 60022
        user: panyue
        mfa_code: true               # 登录需二次验证
        default_machine_name: launch-advisor-20260626
        machines: { num: 001, name: launch-advisor-20260626, ip: 192.168.1.86, port: 22 }
```

## §9 深度学习训练工程标准 (P14)

> 对应 [[agents.md#P14\|P14 硬约束]]。部署到此平台的深度模型训练器 (`train_*.py`) 必须满足以下两项, 否则不得上云。

### ep 级中继保护

- 每个 (model_unit, seed) 训练单元, epoch 末保存 `<ckpt>.resume.pt` (model + optimizer + epoch + best_state + best_r2 + best_epoch + patience)
- 原子写入: `tmp → os.replace`, 新 ep 覆盖旧文件
- 重启时: resume 存在 → 加载并从 `epoch+1` 续训 (优先于 warm-start); resume 不存在 → 走 warm-start
- 正式 checkpoint 保存后 `resume.unlink(missing_ok=True)`
- 参考实现: `factor/panyue/abcm_research/exploration/train_r2.py` (`_resume_path` / `_save_resume` / `train_one`)

### GPU 全调度

- `_GpuPack`: pack 常驻 GPU (fields/close/labels/scaler 一次性 `to(device)`)
- `_batch_gpu`: torch 版 sample 构建 (无 numpy), 全在 GPU 完成窗口切片/÷close/clip/normalize
- 训练循环: GPU tensor 累积 loss, epoch 末 `.cpu()` 一次同步
- CPU fallback: 仅 `device.type != "cuda"` 时走旧 numpy 路径 (selftest/无 GPU)
- 参考实现: 同上 (`_GpuPack` / `_batch_gpu` / `train_one`)

### 部署前检查清单

- [ ] `_resume_path` + `_save_resume` 存在且被 `train_one` 调用
- [ ] resume 加载优先于 warm-start (start_epoch 从 resume 恢复)
- [ ] `_GpuPack` 在 `device.type == "cuda"` 时创建
- [ ] `_batch_gpu` 返回全 GPU tensor (无 `torch.from_numpy`)
- [ ] CPU fallback 路径保留 (selftest 可跑)

## §10 关联资源 / 反模式

- 底层驱动器: [[agent/skills/compute/aliyuncs/scripts/bastion_session.py|bastion_session.py]] (通用持久 PTY: start/send/key/read/screen/wait/status/stop)
- 编排器: [[agent/skills/compute/aliyuncs/scripts/bastion.py|bastion.py]] (login/mfa/select/run/screen/logout)
- 同域: [[agent/skills/compute/featurize/SKILL.md|featurize (GPU 批处理)]] · [[agent/README.md|agent 治理]]
- **反模式**: ❌ 自写一次性 `ssh host cmd` (堡垒机交互式, 无法表达) · ❌ 把大文件塞 `run` 的 stdout (用 scp/rsync) · ❌ root 会话长期空挂共享机 · ❌ 把 rundir 当持久产物依赖 · ❌ 提前向用户要 MFA 码 (SMS/Email 到提示符才下发)

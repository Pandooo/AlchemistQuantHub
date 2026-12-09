---
name: aliyuncs
description: >-
  阿里云堡垒机 (Bastion Host) 远端运维工具（双模式）。本机 macOS 默认走 `aqh_bastion.py connect`
  一条命令全自动完成「钥匙串 TOTP 过 MFA → curses 资产菜单选跳板机 (quant01/quant02)」，
  支持 `keeper` 后台保活、`io.lock` 并发串行、`launch/jobs/signal` 长跑托管与小包 `upload`/SFTP 分流；
  同时保留跨平台共享包 `access.py ecs/put`（Windows/WSL/Linux/macOS 通用）。
  触发词：/auto-aliyun:aliyuncs、阿里云堡垒机、bastion、云子运维、aliyuncs、堡垒机连机、quant01、quant02。
argument-hint: '[connect|keeper start|stop|status|run "<cmd>"|launch --job <id> "<cmd>"|jobs --job <id>|signal --job <id> --sig CONT|upload <paths...>|screen|status|logout]'
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
phase: forward
skip-allowed: true
---

# aliyuncs — 阿里云服务器访问（AQH 自动 TOTP + 跨平台共享双模式）

## 入口与模式选择

本 skill 提供两套互补入口（底层均为纯 Python stdlib 持久 PTY 守护进程，符合 P11）：

| 模式 | 适用场景 | 统一入口 | 配置来源 |
|---|---|---|---|
| **模式 A：AQH 本机自动模式（默认首选）** | 本机 macOS 已登记钥匙串 TOTP 与 `config/auto_compute.yaml` | `.venv/bin/python3 agent/skills/aliyun/aliyuncs/scripts/aqh_bastion.py` | `config/auto_compute.yaml#aliyuncs` + macOS Keychain TOTP |
| **模式 B：跨平台共享包模式** | Windows (WSL2) / 无钥匙串环境 / 与 `aliyunDB`·`aliyunGPU` 共享 | `python3 agent/skills/aliyun/access.py ecs` / `put` | `agent/skills/aliyun/config.json`（交互输入密码/MFA） |

- 完整共享包说明：[README.md](../README.md) · 共享入口：[access.py](../access.py) · 人工运维手册：[user_guide.md](references/user_guide.md)。
- GPU 训练/排队请走 [aqh-gpu-queue](../aqh-gpu-queue/SKILL.md)（`aqh-gpu` 整卡队列），不再以 `kubectl exec` 或自行 `nohup` 作为常规训练入口。

---

## 模式 A：AQH 本机全自动运维（macOS 钥匙串 TOTP，默认首选）

```bash
B=agent/skills/aliyun/aliyuncs/scripts/aqh_bastion.py
PY=.venv/bin/python3

# ── 连接与保活（幂等复用，健康会话不顶号，多 agent 通过 io.lock 自动排队） ──
$PY $B connect                    # ssh → 钥匙串 TOTP (防重放) → 选资产 → whoami 校验
$PY $B connect --force            # 强制重建
$PY $B status                     # daemon / ready / 当前 shell 用户 / keeper 状态
$PY $B keeper start [--hours 12]  # 本地守护：每 30s 体检，掉线自动重连；到期自退
$PY $B keeper status|stop
$PY $B logout                     # 先停 keeper，再逐层 exit + 关守护进程

# ── TOTP 钥匙串管理（service com.alchemistquanthub.aliyuncs.totp / account aliyuncs） ──
$PY agent/skills/aliyun/aliyuncs/scripts/mfa_totp.py status
$PY agent/skills/aliyun/aliyuncs/scripts/mfa_totp.py enroll

# ── 短命令交互（预计 ≤ 5 分钟） ──
$PY $B run 'whoami; hostname; pwd'
$PY $B screen                     # curses 感知屏幕渲染（排障用）

# ── 长跑任务托管（≥ 5 分钟或断连敏感任务必走，SSH 断连不 SIGHUP） ──
$PY $B launch --job <id> '<cmd>'        # nohup+setsid，日志/PID/exitcode 持久化到 Lakebase
$PY $B jobs --job <id> [--tail 40]      # 查状态 (RUNNING / EXITED=rc / DEAD) + tail 日志
$PY $B signal --job <id> --sig TERM     # 优雅结束；CONT 恢复；STOP 须显式 --force

# ── 文件传输分流 ──
$PY $B upload <path1> [path2...]        # 仅小包：tar.gz ≤ 4 MiB，保留 AQH 相对路径 + SHA256 校验
# 中大型文件：使用独立 rundir 走 Bastionhost SFTP（见下方说明），传后在远端 sha256sum 校验
```

### 模式 A 硬约束与故障纪律
- **用户标识与 `<user>` 补位**：个人目录与上传根目录支持 `<user>` 占位符，脚本按 `AQH__PROJECT__USER` > `AQH_USER` > `config/auto_compute.yaml#aliyuncs.lakebase.personal_ns` > `config/settings.yaml#project.user` 自动补位；严禁在公有 skill 或脚本中硬编码个人用户名。
- **防重放与安全**：`mfa_totp.claim_code()` 通过 `logs/bastion/.sessions/totp.last_counter` 加 flock 防止并发提交同一 TOTP 窗口，码只在内存中经 FIFO 写入，不进 argv/文件/回复。
- **三层保活自愈**：SSH 层（`ServerAliveInterval=30 × CountMax=6`，容忍 3 分钟链路停顿）→ 命令层（`run/launch/jobs/upload` 断线自动 `connect` 重连，已发出非幂等命令不重放）→ `keeper` 定时体检。
- **长跑禁令**：禁止用 `run '<长任务>' --timeout 99999` 前台阻塞（易被 SIGHUP），禁止 `run 'nohup ... &'` 裸起，禁止对活任务无故发 `STOP`。
- **临时故障不升级为长期事实**：单次 `i/o timeout`、PolarFS D-state 或 daemon 退出均为运行态事件，远端 `launch` 任务仍在跑；重连后查 marker 复验即可，不据此改写资产契约。
- **大文件 SFTP 分流**：独立 rundir `logs/bastion/<remote>-sftp` 运行 `aqh_bastion_session.py start --cmd "sftp -P 60022 <user>@cnlindvhpy-public.bastionhost.aliyuncs.com"`，投递后由本人账号校验 SHA-256，传输完毕即 `stop`。

---

## 模式 B：跨平台共享包访问（Windows/WSL/通用）

- Windows：Windows Python 3.10+、WSL2，WSL 内 Python 3.10+ 与 OpenSSH 客户端；Linux/macOS 可直接 Python 运行。
- 复制 `agent/skills/aliyun/config.example.json` 为 `config.json`（或设置 `AQH_ACCESS_CONFIG`），填写 `bastion.user` 为本人堡垒机账号；不添加密码。
- 本人须已经获得目标资产和目标登录账号授权；技能不会扩大权限。

下列命令示例在 `agent/skills/aliyun/` 目录执行（Linux/macOS 使用 `python3 access.py`，Windows 使用 `py access.py`）：

## 标准连接流程

```powershell
py access.py ecs status
py access.py ecs connect
```

按结果决定下一步：

| 状态 | 操作 |
|---|---|
| CONNECTED | 直接 run，不要求新密码或 MFA |
| MENU | screen 核对资产和账号，再 select --line N |
| RECONNECTABLE | connect 复用已认证 ControlMaster，无需新 MFA |
| NEED_PASSWORD | 本人在交互终端运行 ecs auth，输入密码，不回显 |
| NEED_MFA | 提示出现后才让本人运行 ecs auth 输入当前验证码 |
| BUSY | screen 查看，先确认前台任务；不强制重登或发 Ctrl-C |
| DOWN | connect 建立新连接，再按当前提示认证 |

```powershell
py access.py ecs auth
py access.py ecs screen
py access.py ecs select --line N
py access.py ecs run 'hostname; whoami; pwd'
py access.py ecs run 'nproc; free -h; df -h /lakebase'
```

`N` 须替换为本人菜单中的实际行号；先核对该行资产 IP 和目标登录账号。分享版不自动选首行。MFA 通过但停在菜单时，返回非零提示“等待选机”是预期行为，不应反复提交密码。

- MFA 必须先到提示符，再请求当前验证码，约 120 秒内提交；不能提前获取、持久化或写日志。
- 密码和验证码默认由本人终端 `getpass` 输入；自动化只能临时通过受控环境变量提供，不把值放进工具命令、聊天或源码。
- `--remote` / `--run` 写在 ecs 子命令之后。默认 remote 为 `team`，仅为本地会话名，不是远端用户名。
- `--line N` 可用于 connect/auth/run/select，但必须先核对资产行；不沿用他人的菜单顺序。

## 命令与文件上传

短单行命令使用 `ecs run`；嵌套引号用 `ecs run --file command.txt`，命令文件只包含待执行命令，不含密码。PTY 上限敏感，长脚本先上传再运行。

```powershell
py access.py put .\job.py --to /lakebase/my-workspace/job.py --dry-run
py access.py put .\job.py --to /lakebase/my-workspace/job.py
```

远端路径须换成本人授权工作区。正式上传会写文件，可能覆盖同名目标，执行前确认所有权与范围；上传后校验 SHA256。目标路径暂不支持中文、空格。多文件使用 `--dest`，相对当前工作目录保留路径，目录外文件仅保留文件名。

## 输出与生命周期

- ecs run 输出 stdout 及远端退出码；等待超时为 124，先查远端状态，不盲目重跑。
- 普通 ecs 会话在 `/tmp/aqh-team-access/team`；ControlMaster 在 `/tmp/aqh-team-cm/team.sock`。均为本人本机非持久状态，不分享这些文件。
- 登录后复用长连接；选机前暂停 keepalive，进入 shell 后恢复。手工菜单操作同样遵守。
- 需结束本人会话时才 `py access.py ecs logout`；`--keep-master` 可保留认证主连接，但仍可能因空闲回收失效。
- 不把普通 ecs 命令或 put 指向 GPU/数据库共用 hub 的终端；两类会话独立。

## 资产与权限边界

报告 2026-12-01 快照：quant01 为 172.16.0.208，quant02 为 172.16.0.209。实际菜单、本人授权和目标账号优先；quant02 规格及挂载仍待核实。此共享包制作时未重新连接远端。

GPU 访问参考 [aliyunGPU](../aliyunGPU/SKILL.md)，数据库参考 [aliyunDB](../aliyunDB/SKILL.md)。不能把阿里云控制台登录、堡垒机账号和数据库账号混为同一体系。

## 故障与反模式

- koko 不按数字选机，数字会进入搜索；使用 j/k、screen 高亮核对及 Enter。掉入 `[Search]$` 不代表目标机 shell；用 screen 排查。
- pid 存活不等于 SSH 认证仍有效；以屏幕状态和请求回执为准。网络/睡眠/WSL 停止后先 status。
- PowerShell 5.1 的双引号可能被吞；复杂命令用 --file，不用 `&&` 分隔 PowerShell 语句。
- 不读或复制个人 credentials.md、私钥、会话日志。不默认借管理员 root，不更改共享目录、生产数据、他人文件或系统权限。
- 不提前要 MFA，不逐次 logout，不在未确认其他任务时强制重登或中止前台程序。

## 配套实现

- 模式 A（AQH 自动 TOTP）：[自动编排器](scripts/aqh_bastion.py) · [自动 PTY 驱动](scripts/aqh_bastion_session.py) · [钥匙串 TOTP](scripts/mfa_totp.py) · [人工运维手册](references/user_guide.md)。
- 模式 B（跨平台共享包）：[编排器](scripts/bastion.py) · [共享 PTY 驱动](scripts/bastion_session.py) · [文件上传](scripts/bput.py) · [本地配置](scripts/share_config.py)。

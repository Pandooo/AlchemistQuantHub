---
name: aliyun-access
description: 阿里云堡垒机与 ECS 远端运维唯一连接入口。默认通过 `aqh_bastion.py connect --line 2` 全自动完成钥匙串 TOTP 过 MFA 并连接默认主机 `quant02`（172.16.0.209），支持 `keeper` 保活、`launch/jobs/signal` CPU 长跑托管、小包 `upload` 与 Bastionhost SFTP 大文件分流，同时提供跨平台 `access.py ecs/put` 入口。触发词：/auto-aliyun:aliyun-access、阿里云堡垒机、连机、quant02、上传代码。
argument-hint: '[connect --line 2|status|run "<cmd>"|launch --job <id> "<cmd>"|jobs --job <id>|upload <paths...>|keeper start|logout]'
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
---

# aliyun-access — 阿里云堡垒机连接、命令执行与安全传输

> 默认操作主机为 **`quant02`（`quant02-172.16.0.209`，资产序号 `002`，显式传 `--line 2`）**；若当前会话落在 `quant01`，先 `logout` 再连接 `--line 2`。

## 一、默认自动模式（macOS 钥匙串 TOTP，首选）

核心脚本位于本 skill 目录下 `scripts/aqh_bastion.py`（配置依次查找环境变量 `AQH_BASTION_CONFIG` → `<skill_dir>/config.yaml` → `<project_root>/config/auto_compute.yaml#aliyuncs`，钥匙串 service `com.alchemistquanthub.aliyuncs.totp`）。以下命令在 skill 目录或项目根均可执行（存在项目 `.venv` 时将 `PY` 设为 `.venv/bin/python3`）：

```bash
B=<skill_dir>/scripts/aqh_bastion.py   # 在本 skill 目录下直接用 scripts/aqh_bastion.py
PY=${PY:-python3}

# 连接与保活（显式指定 --line 2 连 quant02；幂等复用健康会话）
$PY $B status
$PY $B connect --line 2
$PY $B connect --line 2 --force
$PY $B keeper start --hours 12
$PY $B logout

# 短命令交互（≤ 5 分钟；传 --cwd 首次进入云上受管目录自动回显最近 AGENTS.md 路标摘要）
$PY $B run 'hostname; id; pwd'
$PY $B run --cwd /lakebase/<user>/workspace/<project> 'ls -la'
$PY $B sign /lakebase/<user>/private/features   # 读取远端目录最近一级 AGENTS.md 路标
$PY $B screen

# CPU 长跑任务托管（≥ 5 分钟或断连敏感必走，SSH 断连不 SIGHUP）
$PY $B launch --job <id> '<cmd>'
$PY $B jobs --job <id> --tail 40
$PY $B signal --job <id> --sig TERM

# 小代码包上传（tar.gz ≤ 4 MiB，自动落 /lakebase/<user>/workspace/<project>）
$PY $B upload <path1> [path2...]
```

- **TOTP 钥匙串管理**：`$PY <skill_dir>/scripts/mfa_totp.py status|enroll`。
- **大文件 SFTP 分流（> 4 MiB）**：独立 rundir `logs/bastion/<remote>-sftp` 运行 `scripts/aqh_bastion_session.py start --cmd "sftp -P 60022 <user>@cnlindvhpy-public.bastionhost.aliyuncs.com"`，打包先 `--exclude=__pycache__`，两端校验 SHA-256，完毕即 `stop`。
- **详细人工手册与排障**：[references/user_guide.md](references/user_guide.md) · [reference.md](reference.md) · [examples.md](examples.md)。

## 二、跨平台兜底模式（独立脚本 / `access.py`）

无钥匙串或 Windows/WSL2 环境可直接运行本 skill 内置脚本（配置支持 `AQH_ACCESS_CONFIG` 或同目录 `config.json`）：
```bash
python3 <skill_dir>/scripts/bastion.py status|connect|auth|screen|select|run
python3 <skill_dir>/scripts/bput.py <local> --to /lakebase/<user>/workspace/<project>/...
```
（如使用完整 `aliyun/` 多技能包，也可经上层 `access.py ecs ...` / `access.py put ...` 统一转发。）

## 三、硬约束与安全纪律

1. **普通研究员无 `sudo`**：严禁在远程命令中调用 `sudo`/`su`、严禁 `kubectl exec` 直连 GPU Pod、严禁在 `/lakebase/public/` 写入或修改权限。
2. **禁用 PTY heredoc 拼多行或中文脚本**：`aqh_bastion.py run` 末尾附哨兵会污染 heredoc；复杂或含中文脚本须先上传文件再执行。
3. **凭据不落文本**：密码、TOTP、私钥严禁进入代码、日志、聊天或命令参数。
4. **连接后首检与下游路由**：
   - 核对 `hostname`（`quant02-209`）与 `id`（确认本人账号 `<user>` 及对应 UID/GID），进入受管目录前先读对应 `AGENTS.md` 与 `/lakebase/public/docs/AGENT_GUIDE.md`。
   - 目录与环境初始化见 [[aliyun-environment/SKILL.md|aliyun-environment]]；
   - 云上数据盘点见 [[aliyun-data-ops/SKILL.md|aliyun-data-ops]]；
   - 作业编排见 [[aliyun-cloud-run/SKILL.md|aliyun-cloud-run]] 与 [[aliyun-gpu-queue/SKILL.md|aliyun-gpu-queue]]。

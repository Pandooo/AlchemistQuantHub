---
name: aliyunGPU
description: 阿里云 ACK GPU Pod 访问共享版。使用本人堡垒机账号和 MFA，经授权跳板机及 kubectl 在 nffund-pod-0 或 nffund-pod-1 的 openclip 容器执行命令、查看显卡、运行训练和查询任务。与 aliyunDB 共用本机长连接及并发 hub。用于用户明确要求访问阿里云 GPU、Blackwell、Pod、训练环境；不默认创建或重建资源，不含凭据。
---

# aliyunGPU — GPU Pod 访问（共享版 / 跳板机 hub 入口）

> **★ 与 `aqh-gpu-queue` 的分工（重要）**：正式研究训练、冒烟自检与交互式 GPU 调试须优先遵循 [aqh-gpu-queue](../aqh-gpu-queue/SKILL.md) 走本人 CPU 账号的 `aqh-gpu` 协作式整卡队列，不再以 `kubectl exec` 或自行 `nohup` 作为常规训练入口。本 skill 保留用于与 [aliyunDB](../aliyunDB/SKILL.md) 共用跳板机 hub 登录入口，或获明确授权的只读 Pod/显卡巡检。

## 入口、依赖与配置

[完整说明](../README.md) · [统一入口](../access.py) · [GPU 脚本](scripts/gpu.py)。由本 SKILL 目录向上一级定位 `agent/skills/aliyun/` 根目录；不能把 GPU 技能单独拷走，它依赖包内 `aliyunDB` 的 `pgq.py` 和 `aliyuncs` 的 PTY/配置模块。

- Windows 使用 Python 3.10+ 入口，自动转发到 WSL2 的 Python 3.10+；WSL/Linux/macOS 需 OpenSSH 客户端。
- 复制根目录 `config.example.json` 为 `config.json`，填写本人 `bastion.user`、已授权的 `asset` / `asset_account` 和实际 Pod 配置。禁止默认使用作者或管理员账号。
- 跳板机需有 `kubectl`、到 ACK 的连通性及本人获授的 Pod exec 权限。不要自动给账号授权或部署 kubectl。
- 以下示例从包根目录运行；Linux/macOS 使用 `python3 access.py`，安装到别处时用入口完整路径。

## 每次先检查状态

```powershell
py access.py gpu status
```

| 状态 | 下一步 |
|---|---|
| hub | 直接 run，多窗口可并发，不重登 |
| shell | run 自动启动 hub，首次约需十几秒 |
| down | login 到提示，再输入当前 MFA |
| mfa | 提示未过期时直接 mfa；不提前要码 |
| menu | screen 核对资产及账号，修正配置后 select，无需再次 MFA |
| busy / legacy | screen 排查，确认前台状态；不自动强制中止 |

```powershell
py access.py gpu login
py access.py gpu mfa
```

`login` 如需要密码会在本人终端提示，不回显；看到“已停在 MFA 提示”后才执行 `mfa`，在本人终端输入当前码。动态提示约 120 秒有效；过期先核对状态。不把密码、MFA 放进命令字符串、文档、日志或记忆。

资产匹配不唯一时脚本停止：`gpu screen` → 配置更精确的 `bastion.asset` / `asset_account` → `gpu select` 从已有菜单继续。不要复用他人的菜单顺序或未经授权的 root 行。

## 实时核对 GPU

```powershell
py access.py gpu run --host -- 'hostname; whoami; kubectl get pod -n nffund -o wide'
py access.py gpu run --pod nffund-pod-0 -- 'nvidia-smi'
py access.py gpu run --pod nffund-pod-1 -- 'nvidia-smi'
```

报告 2026-12-01 快照：两个 Pod，各 8 张 NVIDIA RTX PRO 5000 72GB Blackwell（sm_120），共 16 卡；容器 openclip，namespace nffund。默认 nffund-pod-0，另一 Pod 用 `--pod nffund-pod-1`。此包制作时未重新登录远端，实时输出与本人授权优先。

- Pod 报 NotFound：确认新 Pod/容器/namespace 后显式 `--pod` / `--container` / `--ns`，不得创建、删除或重建 Pod。
- 本地没有 PyTorch 不影响访问；计算在远端运行。
- 必须使用 `/lakebase/envs/torch29-cu128-py310/bin/python`，torch 2.9.1+cu128 支持 sm_120。镜像旧 Python 环境可能 is_available 为真但算子报 no kernel image，不能只用 is_available 验收。
- 根盘约 10 GiB，临时容器文件系统；/dev/shm 约 64 MiB。代码、数据、日志、checkpoint 和大包缓存放到 /lakebase 本人授权目录。
- 多卡显存不是自动合并的内存池；跨 Pod 16 卡训练未验收，不作可用承诺。

## 命令、输出和长任务

```powershell
py access.py gpu run -- '/lakebase/envs/torch29-cu128-py310/bin/python -V'
py access.py gpu run --file gpu-command.sh --timeout 600
py access.py gpu run --detach -- 'sleep 5'
py access.py gpu jobs
py access.py gpu wait TASK_ID --timeout 600
```

- 默认本地等 180 秒；退出码 5 为本地等待超时，远端任务可能仍在跑，使用 wait 接着收。不盲目重跑。
- 输出以 `skills/aliyunGPU/results/run-<id>.txt` 为准，头部含目标、命令、退出码。文件包含业务数据，不再次分享。
- 数分钟任务可 --detach + wait；更长任务用 nohup，stdout/stderr 重定向到 /lakebase 本人目录日志。nohup 任务不属于 hub 的 cancel 管理范围，停任务须先核实 PID 及归属。
- DataLoader 可优先 num_workers=0；shm 不足时核对 file_system sharing strategy 或 NCCL_SHM_DISABLE=1。更改共享环境或装大包前须单独获得授权。
- GPU 使用先预约、限制卡数；不占满他人正在使用的卡。

## 多窗口与安全纪律

- 与 [aliyunDB](../aliyunDB/SKILL.md) 共用 `/tmp/aqh-team-access/db`，每请求有随机 id；不同窗口只收自己的输出。仅查数据库也通过此入口建立跳板机会话，不需要运行 GPU 计算。
- 会话活着时不重登、不 stop、不 interrupt --force。中止任务先 jobs，确认是本人的任务后才 `gpu cancel TASK_ID`。
- 默认不断开以供本人后续窗口复用；明确结束且没有其他窗口任务时才 `gpu stop`。
- 选机暂停 Ctrl-L keepalive，进入目标 shell 恢复；pid 存活不等于 hub 可用，以 screen 和 hub 回执为准。
- PowerShell 5.1 嵌套双引号可能被吞，复杂命令写无凭据的本地文件，再用 --file。
- 不分享 credentials.md、私钥、会话、结果日志；不修改生产权限、共享环境或他人目录。
- 普通 [aliyuncs](../aliyuncs/SKILL.md) ECS 会话与此 hub 会话独立；不能把 ecs run / put 打到正运行 hub 的终端。

退出码：0 成功；1 远端失败；2 参数/配置有误；3 会话不可用；4 hub 错误；5 本地等待超时。完整排障和 Windows 配置见包根 README。

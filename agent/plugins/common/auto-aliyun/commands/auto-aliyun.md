---
name: auto-aliyun
description: 阿里云研究基础设施与云上运维总控入口。根据用户需求路由至堡垒机连接、环境与 Lakebase 目录、aqh-gpu 整卡队列、PolarDB 只读查询或云上标准因子更新。触发词：/auto-aliyun、阿里云运维、堡垒机、aqh-gpu、Lakebase、PolarDB
argument-hint: "[ecs|access|env|gpu|gpu-queue|db|db-readonly|factor-update]"
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
phase: forward
---

# /auto-aliyun — 阿里云云上运维总控

## §1 路由决策表

根据用户意图选择对应 skill（业务逻辑全部在各 skill 内，本 command 仅做路由）：

| 用户意图 | 路由 Skill | 说明 |
|---|---|---|
| 连接堡垒机 / 跑远端命令 / 后台长跑 / 传代码 | [[agent/skills/aliyun/aliyuncs/SKILL.md\|aliyuncs]] | 本机 macOS 优先 `aqh_bastion.py`（钥匙串 TOTP 自动登录）；跨平台/WSL 走 `access.py ecs/put` |
| 首次核对堡垒机账号、CPU 身份、安全登录规范 | [[agent/skills/aliyun/aqh-aliyun-access/SKILL.md\|aqh-aliyun-access]] | 交互登录、koko 选机、身份自检与安全传输规范 |
| 查看 `/lakebase` 目录权限、公共数据快照 (`DATA_RELEASE.json`)、环境拓扑 | [[agent/skills/aliyun/aqh-environment/SKILL.md\|aqh-environment]] | 拓扑、个人/公共目录边界、PolarFS 与 venv 实战纪律 |
| 提交阿里云 GPU 冒烟/训练/推理、查看队列、交互调试 | [[agent/skills/aliyun/aqh-gpu-queue/SKILL.md\|aqh-gpu-queue]] | **正式 GPU 唯一研究入口**（`aqh-gpu` 整卡队列）；上卡前先过 `auto-compute:dl-train` 本地门禁 |
| 建立跳板机共享 hub（供 `aliyunDB` 使用）或只读查 Pod/显卡 | [[agent/skills/aliyun/aliyunGPU/SKILL.md\|aliyunGPU]] | 共享 hub 入口，不作为常规训练入口 |
| 经并发 hub 只读查 PolarDB (`gild`/`gogoal`) | [[agent/skills/aliyun/aliyunDB/SKILL.md\|aliyunDB]] | `access.py db` 并发查询，结果落本地 UTF-8 文件 |
| 在 CPU shell 下用 `psql` 核验个人只读角色权限并小范围查库 | [[agent/skills/aliyun/aqh-db-readonly/SKILL.md\|aqh-db-readonly]] | 含 `safety-check.sql` 权限自检，严格只读事务 |
| 消费云上公共因子快照 / 在本人隔离环境更新标准因子 | [[agent/skills/aliyun/aqh-factor-update/SKILL.md\|aqh-factor-update]] | 云上 `DATA_RELEASE.json` 消费、隔离配置与增量水位门禁 |

## §2 通用安全底线

1. 不把密码、MFA 验证码、私钥或数据库口令写入源码、配置、聊天或日志。
2. 正式 GPU 训练走 `aqh-gpu` 队列，不直接 `kubectl exec`、不切 `root`、不自行 `nohup` 逃离监督。
3. 数据库只读查询不替代 AQH `matrix` 层正式消费（P3）；不修改公共环境、公共数据或他人目录。

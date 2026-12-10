---
name: auto-aliyun
description: 阿里云研究基础设施与云上执行总控入口。路由至 8 个统一 aliyun-* skill：连接传输、环境契约、PolarDB 只读查库、GPU 整卡队列、云上全域数据盘点、标准数据直连构建、上云执行编排与人工提交/增量更新。触发词：/auto-aliyun、阿里云运维、堡垒机、aqh-gpu、Lakebase、PolarDB、云上数据盘点、提交 submit
argument-hint: "[access|env|db|gpu-queue|data-ops|data-build|cloud-run|submit]"
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
phase: forward
---

# /auto-aliyun — 阿里云研究与云上执行总控

## §1 路由决策表（8 个 `aliyun-*` skill）

| 用户意图 | 路由 Skill | 核心职责 |
|---|---|---|
| 连接 `quant02` 堡垒机、跑远端命令、CPU 长跑托管、传代码 | [[agent/skills/aliyun/aliyun-access/SKILL.md\|aliyun-access]] | 默认 `aqh_bastion.py connect --line 2`（自动 TOTP）+ 跨平台 `access.py` |
| 查 `/lakebase` 目录与权限、公共文档、CPU/GPU 环境初始化、PolarFS 纪律 | [[agent/skills/aliyun/aliyun-environment/SKILL.md\|aliyun-environment]] | 拓扑与路径契约、公共快照锁定、CPU/GPU 环境分离 |
| 盘点云上可用数据（public / private / PolarDB / `public/data`） | [[agent/skills/aliyun/aliyun-data-ops/SKILL.md\|aliyun-data-ops]] | 云上全域只读盘点（替代原 `auto-data-ops` 子代理），输出 HIT/PARTIAL/MISS |
| 在云上新建/补齐标准数据到 `private/{matrix,pools,features}` | [[agent/skills/aliyun/aliyun-data-build/SKILL.md\|aliyun-data-build]] | 从 PolarDB / `public/data` 直连构建（无 `private/raw`）；构建规则互链 `auto-data` 的 `[[matrix]]`/`[[pool]]`/`[[feature]]` |
| 只读查询 PolarDB（`gild` / `gogoal` / `mkt`） | [[agent/skills/aliyun/aliyun-db-readonly/SKILL.md\|aliyun-db-readonly]] | `psql`/`psycopg` 只读事务查询与 `pgq.py` 并发 hub |
| 将本地研究代码同步上云、跑冒烟与正式计算、回拉轻量结果 | [[agent/skills/aliyun/aliyun-cloud-run/SKILL.md\|aliyun-cloud-run]] | 统一约束 `workspace/aqh/{logs,tmp,tests}` 与云上 `rounds/rN` 结果事实源 |
| 提交 GPU 冒烟/训练/调试、查队列与续训验收 | [[agent/skills/aliyun/aliyun-gpu-queue/SKILL.md\|aliyun-gpu-queue]] | `aqh-gpu` 协作式整卡队列，衔接 `auto-compute:dl-train` 本地门禁 |
| 将定版研究脚本/标准数据提交至 `submit/`，或做已提交产物增量更新 | [[agent/skills/aliyun/aliyun-submit/SKILL.md\|aliyun-submit]] | **仅响应用户显式调度**（不嵌入 `auto-factor`/`auto-strategy` 主线），含官方 `validate_submission.py` 校验 |

## §2 通用安全底线

1. 默认操作主机为 `quant02`（`--line 2`）；严禁将密码、TOTP、私钥或数据库口令写入代码、配置、聊天或日志。
2. 普通研究账号无 `sudo`；正式 GPU 训练只走 `aqh-gpu` 队列，严禁 `kubectl exec`、切 `root` 或自行 `nohup`。
3. 严禁写入 `/lakebase/public/`；云上废弃 `private/raw/`；更新共享目录必须写新版本路径（防 PolarFS stale dentry）。

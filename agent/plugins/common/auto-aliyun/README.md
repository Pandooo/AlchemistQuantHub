# auto-aliyun — 阿里云研究基础设施与云上运维插件

> **Tier**: `common` (`platform_ops`)
> **入口命令**: `/auto-aliyun`
> **Canonical Skills 目录**: `agent/skills/aliyun/`

## 包含 Skills（共 8 个）

| # | Skill | 分类 | 核心职责 |
|---|---|---|---|
| 1 | [aliyuncs](../../../skills/aliyun/aliyuncs/SKILL.md) | 自动化工具 | 堡垒机连接 ECS、执行命令、长跑托管与文件上传（双模式：本机 macOS 钥匙串 TOTP 自动模式 `aqh_bastion.py` + 跨平台共享包 `access.py ecs/put`） |
| 2 | [aliyunGPU](../../../skills/aliyun/aliyunGPU/SKILL.md) | 共享工具 | 跨平台跳板机 hub 登录入口与只读 Pod/显卡巡检（正式训练请走 `aqh-gpu-queue`） |
| 3 | [aliyunDB](../../../skills/aliyun/aliyunDB/SKILL.md) | 共享工具 | 经跳板机并发 hub 只读查询 PolarDB（`gild_normal_quant` / `gogoal_normal_quant`） |
| 4 | [aqh-aliyun-access](../../../skills/aliyun/aqh-aliyun-access/SKILL.md) | 访问规范 | 个人堡垒机账号登录 `quant01`/`quant02`、CPU 身份核对、会话复用与安全传输纪律 |
| 5 | [aqh-environment](../../../skills/aliyun/aqh-environment/SKILL.md) | 环境规范 | 阿里云 CPU/GPU 拓扑、`/lakebase` 权限边界、公共数据快照 (`DATA_RELEASE.json`) 与 PolarFS 实战纪律 |
| 6 | [aqh-gpu-queue](../../../skills/aliyun/aqh-gpu-queue/SKILL.md) | GPU 队列 | `aqh-gpu` 协作式整卡队列（`smoke`/`submit`/`logs`/`shell`/续训），衔接 `auto-compute:dl-train` 本地门禁 |
| 7 | [aqh-db-readonly](../../../skills/aliyun/aqh-db-readonly/SKILL.md) | 数据库规范 | 个人只读数据库角色 + `psql` 权限自检 (`safety-check.sql`) 与受限只读查询 |
| 8 | [aqh-factor-update](../../../skills/aliyun/aqh-factor-update/SKILL.md) | 因子运维 | 云上公共因子快照消费、个人隔离项目增量更新与获授权的生产回执门禁 |

## 与其他 Common Plugin 的边界

- **`auto-compute`**：负责第三方云 GPU 批处理（`featurize` / `autodl`）以及跨平台通用深度学习训练规范（`dl-train`）。阿里云堡垒机与云上 GPU 队列已统一收口至本插件 `auto-aliyun`。
- **`auto-data`**：负责本地/通用数据源接入、`matrix` 构建以及本地全生命周期 `factor-standard` 运维。本插件的 `aliyunDB` / `aqh-db-readonly` 仅做只读探索，不替代 `matrix` 层（P3）；`aqh-factor-update` 聚焦云上快照与隔离更新。

## 同步与校验

```bash
.venv/bin/python3 bin/sync_agent_context.py
.venv/bin/python3 agent/skills/scaffold/plugin-contract-audit/scripts/audit_contract.py --plugin auto-aliyun --strict
```

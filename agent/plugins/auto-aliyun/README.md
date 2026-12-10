# auto-aliyun — 阿里云研究基础设施与云上执行插件

> **入口命令**: `/auto-aliyun`
> **Canonical Skills 目录**: `agent/skills/aliyun/`

## 包含 Skills（共 8 个，统一 `aliyun-*` 命名）

| # | Skill | 核心职责 |
|---|---|---|
| 1 | [aliyun-access](../../skills/aliyun/aliyun-access/SKILL.md) | 堡垒机连机（默认 `--line 2` 连 `quant02`）、长跑托管与 SFTP/小包传输（已合并原 `aliyuncs` 与 `aqh-aliyun-access`） |
| 2 | [aliyun-environment](../../skills/aliyun/aliyun-environment/SKILL.md) | CPU/GPU 拓扑、`/lakebase` 路径契约、公共快照消费、环境初始化与 PolarFS 纪律 |
| 3 | [aliyun-db-readonly](../../skills/aliyun/aliyun-db-readonly/SKILL.md) | PolarDB 三库只读查询（已合并原 `aqh-db-readonly` 与 `aliyunDB`） |
| 4 | [aliyun-gpu-queue](../../skills/aliyun/aliyun-gpu-queue/SKILL.md) | `aqh-gpu` 整卡队列与只读巡检（已合并原 `aqh-gpu-queue` 与 `aliyunGPU`，禁用 `kubectl exec`） |
| 5 | [aliyun-data-ops](../../skills/aliyun/aliyun-data-ops/SKILL.md) | 云上全域数据盘点（public → private → PolarDB & `public/data`，替代原 `auto-data-ops` 子代理） |
| 6 | [aliyun-data-build](../../skills/aliyun/aliyun-data-build/SKILL.md) | 从 PolarDB / `public/data` 直连构建至 `private/{matrix,pools,features}`（无 `private/raw`）；与 `auto-data` 的 `matrix`/`pool`/`feature` 双向互链 |
| 7 | [aliyun-cloud-run](../../skills/aliyun/aliyun-cloud-run/SKILL.md) | 本地研究代码上云同步、CPU/GPU 作业编排、`{logs,tmp,tests}` 与云上 `rounds/rN` 落点管理 |
| 8 | [aliyun-submit](../../skills/aliyun/aliyun-submit/SKILL.md) | `/lakebase/panyue/submit/` 人工交付打包校验与增量更新（已合并原 `aqh-factor-update` 与 `factor-standard`，由用户显式调度） |

## 与其他插件的边界

- **`auto-data`**：负责「数据怎么查（字典/口径）」与「数据怎么标准化（`matrix` / `pool` / `feature` 规则与 `align` / `dq` 质检）」。本插件的 `aliyun-data-ops` / `aliyun-data-build` 负责云上全域盘点与落地执行。
- **`auto-factor` / `auto-strategy`**：研究主线到经验沉淀结束，不含提交或标准化；用户需提交至公共流水线维护时显式调用本插件的 `aliyun-submit`。
- **`auto-compute`**：负责深度学习标准构建规范与上云前本地门禁（`dl-train`），以及第三方云平台（`featurize`）。

## 同步与校验

```bash
.venv/bin/python3 bin/sync_agent_context.py
.venv/bin/python3 agent/skills/scaffold/plugin-contract-audit/scripts/audit_contract.py --plugin auto-aliyun --strict
```

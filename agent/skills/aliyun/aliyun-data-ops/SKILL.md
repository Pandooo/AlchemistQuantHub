---
name: aliyun-data-ops
description: 阿里云全域数据盘点总入口（涵盖 public 与 private 全层级、PolarDB 业务库与 public/data 原始区，替代原 auto-data-ops 子代理）。按「public 标准数据 → private 标准数据 → factors/strategies 产物 → PolarDB 与 public/data 原始资源」的固定顺序输出 HIT/PARTIAL/MISS 盘点表，并指引引用或路由至 aliyun-data-build 构建。触发词：/auto-aliyun:aliyun-data-ops、云上数据盘点、查云上有没有数据、盘点 Lakebase。
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
---

# aliyun-data-ops — 阿里云全域数据盘点

> 承接原 `auto-data-ops` 子代理的全部盘点职责，由主 agent 直接调用执行；**只做盘点与语义核验，不直接写盘构建**（缺失时交由 [[agent/skills/aliyun/aliyun-data-build/SKILL.md|aliyun-data-build]] 执行）。

## 一、固定盘点顺序（严禁跳过）

按「先公共标准 → 再个人标准 → 最后原始资源」逐层盘点，命中即核对时间范围、股票池覆盖与 PIT 口径：

| 顺序 | 盘点层 | 云上位置 | 盘点方式 |
|---|---|---|---|
| **1. Public 标准数据（优先）** | 公共 matrix / factors / ext_factor / features / strategies | `/lakebase/public/{DATA_RELEASE.json,matrix,factors,ext_factor,features,strategies}` | 先读 `DATA_RELEASE.json` 与 `/lakebase/public/docs/DATA_CATALOG.md`，锁定 `releases/<ver>`；消费前必读同名 `.md` |
| **2. Private 标准数据** | 个人 matrix / features / pools | `/lakebase/panyue/private/{matrix,features,pools}/` | 优先读各目录 `CATALOG.md` 与同名 `.md`，核对时间水位与列定义 |
| **3. 已有因子 / 策略产物（按需）** | 公共/个人因子分数与策略结果 | `/lakebase/public/{factors,ext_factor}/`、`/lakebase/panyue/workspace/aqh/{factor,strategy}/` | 核对业务日期、单位口径（如 `BARRA_RETURNS` 需 `÷ 100`）与 PIT 边界 |
| **4. 云上原始资源（仅当 1–3 缺失或范围不足）** | PolarDB 业务库 + `/lakebase/public/data/` + `/lakebase/public/raw/` | PolarDB（`gild_normal_quant` / `gogoal_normal_quant` / `mkt_normal_quant`）；`/lakebase/public/data/`（`minData` / `minDataHalfDay`） | PolarDB 先用 `auto-data` 的 [[agent/skills/data/gild/SKILL.md|gild]] / [[agent/skills/data/gogoal/SKILL.md|gogoal]] 查离线字典，再用 [[agent/skills/aliyun/aliyun-db-readonly/SKILL.md|aliyun-db-readonly]] 验表与水位；`public/data/` 按目录与文件命名检索 |

## 二、一键盘点与秒级检索脚本（首选）

使用本 skill 自带的全域盘点索引工具（经 `aliyun-access` 在 `quant02` 一次性只读扫描并缓存至 `.platform/lakebase_catalog.{json,md}`，后续检索 0.1 秒出结果，无需反复远程 `ls`）：

```bash
# 1. 刷新云上全域数据索引（扫描 public + private 全部层级）
.venv/bin/python3 agent/skills/aliyun/aliyun-data-ops/scripts/inventory_cloud.py refresh

# 2. 按固定优先级秒级盘点多个需求关键词（输出 HIT / PARTIAL_RAW / MISS 表）
.venv/bin/python3 agent/skills/aliyun/aliyun-data-ops/scripts/inventory_cloud.py search close totalmv ALL minData alpha158
```

如需临时手动核验单目录，可经 `aliyun-access` 执行：

```bash
B=agent/skills/aliyun/aliyun-access/scripts/aqh_bastion.py
PY=.venv/bin/python3
$PY $B run 'cat /lakebase/public/DATA_RELEASE.json | head -40; ls /lakebase/panyue/private/{matrix,pools,features}'
```

## 三、输出格式与下游路由

盘点完成后输出结构化清单（供 `SPEC §5` 数据合约登记）：

| 需求项 | 状态（HIT / PARTIAL / MISS） | 来源层级（public / private / PolarDB / public_data） | 资产名 / 表名 | 时间覆盖与 PIT 口径 | 下一步 |
|---|---|---|---|---|---|

- **HIT（满足要求）**：在 `SPEC §5` 登记完整资产名、来源层级（固定 `release` 或 `private` 路径）与消费约束。
- **PARTIAL / MISS（缺失或范围不足）**：**严禁擅自缩窗口或改研究超参**（见 `docs/harness/spec-and-data-discipline.md`）；先经 `AskUserQuestion` 确认方案，再路由至：
  - 云上原始资源充足 → [[agent/skills/aliyun/aliyun-data-build/SKILL.md|aliyun-data-build]] 新建或增量补齐至 `/lakebase/panyue/private/`；
  - 需第三方 API（如 `ricequant` / `ifind` / `fmp`）→ 走 `auto-data` 对应数据源 skill 落本地 `.data/raw` 后再构建同步。

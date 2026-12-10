---
name: aliyun-data-build
description: 阿里云个人标准数据构建与落地执行入口。云上已废弃 private/raw/ 目录：原始数据直接从 PolarDB 只读库或 /lakebase/public/data/（及 public/raw/）读取，直接构建落盘至 /lakebase/panyue/private/{matrix,pools,features}/。本 skill 负责云上落地路径、版本写盘与 PolarFS 纪律；具体构建规范双向互链 auto-data 的 matrix / pool / feature skill。触发词：/auto-aliyun:aliyun-data-build、云上建 matrix、云上建 pool、云上建 feature、PolarDB 构建标准数据。
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
---

# aliyun-data-build — 云上标准数据直连构建与落地

> **权责边界（双向 wiki-link）**：
> - **本 skill（`auto-aliyun`）**负责：云上**数据从哪取、落到哪、怎么安全写盘**（PolarDB / `public/data` 直连取数、`/lakebase/panyue/private/` 落点、PolarFS 新版本路径、单写者纪律）。
> - **标准数据的命名、Schema、PIT 口径与质量规则**一律以 `auto-data` 对应规则 skill 为准：
>   - Matrix 构建规则 → [[agent/skills/data/matrix/SKILL.md|matrix]]
>   - Pool（股票池/域）构建规则 → [[agent/skills/data/pool/SKILL.md|pool]]
>   - Feature（特征集/张量包）构建规则 → [[agent/skills/data/feature/SKILL.md|feature]]
>   - 原始字段字典查询 → [[agent/skills/data/gild/SKILL.md|gild]] · [[agent/skills/data/gogoal/SKILL.md|gogoal]]
>   - PolarDB 只读查询规范 → [[agent/skills/aliyun/aliyun-db-readonly/SKILL.md|aliyun-db-readonly]]

---

## 一、云上直连构建链路（废弃 `private/raw/`）

**云上严禁新建或写入 `/lakebase/panyue/private/raw/`**（本地 `.data/raw/` 仍保留承接 API 类数据源）。云上构建全部走直连路径：

```text
原始来源（只读）                                    云上个人标准数据（可写）
├─ PolarDB (gild / gogoal / mkt 只读账号)  ──┐
├─ /lakebase/public/data/ (minData 等)     ──┼──▶  /lakebase/panyue/private/matrix/    (遵循 [[matrix]])
└─ /lakebase/public/raw/  (公共快照原始区)  ──┘     /lakebase/panyue/private/pools/     (遵循 [[pool]])
                                                    /lakebase/panyue/private/features/  (遵循 [[feature]])
```

## 二、云上三层落盘契约（硬约束）

| 资产类型 | 云上落点 | 命名与元数据硬红线 |
|---|---|---|
| **Matrix** | `/lakebase/panyue/private/matrix/<name>/` + 同名 4 节 `<name>.md` + `CATALOG.md` | 遵循 `<src>_<region>_<asset>_<cat>_<dt>_<ind>`；**严禁带项目名或轮次号** |
| **Pool（域/股票池）** | `/lakebase/panyue/private/pools/<pool_code>.parquet` + 同名 `.md` | 全 A 统一使用 `ALL` 标签（如 `ALL.parquet`）；PIT 日期与成分可追溯 |
| **Feature（特征集/张量包）** | `/lakebase/panyue/private/features/<src>_<market>_<freq>_<feat>_v<N>/` | **不区分 pool**，统一按全 A 构建，训练/回测消费时再叠加 `pools/<pool_code>.parquet`；严禁进单项目 `cache/` |

## 三、执行流程与 PolarFS 写盘铁律

1. **前置确认**：先经 [[agent/skills/aliyun/aliyun-data-ops/SKILL.md|aliyun-data-ops]] 确认公共与个人区确实无可用资产；若改动/覆盖既有资产，先按 `docs/harness/change-accounting-and-gates.md` 算清四笔账并优先增量追加。
2. **字段与规则对齐**：
   - PolarDB 取数先查 `gild` / `gogoal` 字典，再按 `aliyun-db-readonly` 的只读会话参数（`default_transaction_read_only=on`、`statement_timeout`、`sslmode=disable`）分批抽数，查完即断连。
   - `/lakebase/public/data/` 取数前先校验文件命名、代码格式（如 `SH600000` → `code_style` 标准化）与时间范围。
   - 按 `[[matrix]]` / `[[pool]]` / `[[feature]]` 规范生成数据与完整 `.md` 说明，并将**可复现构建脚本**保留在仓库对应目录（`matrix/<source>/` 等），以便后续如用户决定通过 [[agent/skills/aliyun/aliyun-submit/SKILL.md|aliyun-submit]] 发布时可连同成品一并打包。
3. **PolarFS 写盘硬红线**：
   - **必须写新版本路径**：更新共享目录数据时写新版本路径（如 `v2/`），**严禁原地 `os.replace` 覆盖 GPU Pod 已缓存旧 inode 的目录**（防 stale dentry `FileNotFoundError`）。
   - **单写者原则**：同名 matrix / feature 仅启动一个 build owner，并行仅在单写者内部按不重叠时间分区展开。
   - **禁跨步大 `memmap`**：大张量先在主机内存拼装后一次性顺序落盘，防止 PolarFS D-state 挂死。
4. **质检收尾**：构建完成后跑 `auto-data` 的 [[agent/skills/data/dq/SKILL.md|dq]] / [[agent/skills/data/align/SKILL.md|align]] 校验，并刷新对应目录 `CATALOG.md`。

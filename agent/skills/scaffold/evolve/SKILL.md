---
name: evolve
description: 治理后处置工具 — 重建派生索引 (catalog/CATALOG/registry 投影) + 孤儿数据归档清理 + 经验沉淀到 .data/experience/auto-scaffold/{user}/. 触发词：/auto-scaffold:evolve、索引重建、孤儿清理、治理沉淀
argument-hint: [--action rebuild-index|archive-orphans|distill] [--target factor|strategy|matrix|cache|all]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 ──
phase: backward
depends-on: ["audit 完成 (有 FAIL 项需处置, 或周期治理)"]
produces:
  - "factor/standard/catalog.yaml (重建)"
  - "data/pipeline/sources/factor_standard/registry.yaml (由 catalog 派生)"
  - "strategy/standard/catalog.yaml (重建)"
  - ".data/matrix/CATALOG.md (重建)"
  - ".data/archive/orphans/<key>__YYYY-MM-DD/ (孤儿归档)"
  - ".data/experience/auto-scaffold/{user}/entries/<topic>__YYYY-MM-DD.md (治理经验)"
next: null  # 终态
skip-allowed: true  # 周期巡检无 FAIL 时可跳过
---

# /auto-scaffold:evolve — 治理后处置 (backward)

> **核心定位**: audit 暴露的问题 (派生索引漂移 / 孤儿数据 / 模式偏差) 走此 skill 处置闭环, 把治理动作沉淀为可追溯记录, 进入 backward 飞轮.
>
> **强约束**: 所有 evolve 动作必须**可重做** (索引重建是派生, 重跑结果一致) 或**可追溯** (孤儿归档而非删除). 不允许直接 `rm -rf`.

---

## §1 三个 action

| action | 用途 | 触发场景 |
|--------|------|---------|
| **rebuild-index** | 重建派生索引 (P2 — 索引是派生, 出错重建) | audit 暴露 pool/matrix/catalog 漂移 |
| **archive-orphans** | 孤儿数据归档 (不删除, 移到 `.data/archive/orphans/`) | audit cache/standard 孤儿清单 |
| **distill** | 把本轮治理动作沉淀为经验 (写 `.data/experience/auto-scaffold/{user}/entries/`) | 任意一次治理周期收尾 |

### 1.1 入口

```bash
# 重建所有派生索引
.venv/bin/python3 agent/skills/scaffold/evolve/scripts/evolve.py rebuild-index --target all

# 仅重建 factor 池索引
.venv/bin/python3 agent/skills/scaffold/evolve/scripts/evolve.py rebuild-index --target factor

# 归档 cache 孤儿
.venv/bin/python3 agent/skills/scaffold/evolve/scripts/evolve.py archive-orphans --target cache

# 沉淀本轮经验
.venv/bin/python3 agent/skills/scaffold/evolve/scripts/evolve.py distill --topic "matrix-md-4section-recovery"
```

---

## §2 rebuild-index 细节

### 2.1 派生索引清单

| 派生索引 | 事实源 | 重建逻辑 |
|---------|--------|---------|
| `factor/research/catalog.yaml` | `factor/research/<user>/<name>/manifest.json` + `SPEC.md` + `rounds/r*/_metadata.json` | `auto-factor-replicate/scripts/rebuild_catalog.py` |
| `strategy/research/catalog.yaml` | `strategy/research/<user>/<cat>/<name>/manifest.json` + `SPEC.md` + `rounds/r*/_metadata.json` | `auto-strategy-replicate/scripts/rebuild_catalog.py` |
| `factor/standard/catalog.yaml` | `factor/standard/<cat>/<name>/v{N}/MANIFEST.json` | walk + 抓 MANIFEST 字段 |
| `data/pipeline/sources/factor_standard/registry.yaml` | `factor/standard/catalog.yaml` | `rebuild_pipeline_registry.py` 派生管线投影 |
| `strategy/standard/catalog.yaml` | `strategy/standard/<cat>/<name>/v{N}/MANIFEST.json` | 同上 |
| `.data/matrix/CATALOG.md` | `.data/matrix/<name>.parquet + .md` | 调 `quant_core.data.adapter.MatrixCatalog.rebuild()` |

### 2.2 重建原则

- **幂等**: 重跑两次结果一致, 不依赖前置状态
- **不破坏事实源**: 只读事实源, 重建索引文件
- **失败回滚**: 写入采用临时文件 + 原子 rename, 失败保留旧索引

---

## §3 archive-orphans 细节

### 3.1 归档目标

| 类型 | 来源 | 归档路径 |
|------|------|---------|
| cache 孤儿 | `audit --check cache` 报告 | `.data/archive/orphans/cache_<key>__YYYY-MM-DD/` |
| standard 孤儿 (引用了已删除 research) | `audit --check standard` 报告 | `.data/archive/orphans/standard_<cat>_<name>_v{N}__YYYY-MM-DD/` |
| matrix 孤儿 (CATALOG 列出但文件缺) | `audit --check matrix` 报告 | 不归档, raise 反查事实源 |

### 3.2 归档流程

```
Step 1: 读 audit 报告获取孤儿清单
Step 2: 对每个孤儿 — AskUserQuestion: 归档 / 跳过 / 删除 (慎用)
Step 3: 归档 = mv <orphan_path> .data/archive/orphans/<type>_<name>__<date>/
Step 4: 写归档元数据 .data/archive/orphans/<>/META.json (来源路径 + 归档时间 + 触发的 audit 报告 ID)
Step 5: 更新 .data/archive/CATALOG.md (派生索引)
```

### 3.3 删除策略

**默认禁止 rm**. 只有以下两种例外:
1. 用户在 AskUserQuestion 中**显式选择"删除"** + 输入孤儿路径作为二次确认
2. `evolve --action archive-orphans --auto-delete-empty-cache` (空目录 cache 直接删, 但仍记录到 audit 报告)

---

## §4 distill 细节 — 治理经验沉淀

### 4.1 目标路径

```
.data/experience/auto-scaffold/{user}/entries/<topic>__<YYYY-MM-DD>.md
```

`<topic>` 由用户提供或从 audit 报告自动推断 (如 `p11-violation-fix` / `cache-orphan-cleanup`).

### 4.2 模板

```markdown
# 治理经验: {{topic}}

**日期**: {{date}}
**触发**: {{audit_report_id}}
**处置 action**: {{actions}}

## 现象
- {{发现的偏差/异常}}

## 根因
- {{为什么会出现}}

## 处置
- {{执行了什么 evolve 动作}}

## 教训
- {{未来如何避免 / 检查项是否需要加强}}

## 关联
- audit 报告: `.platform/scaffold_reports/audit__{{date}}.json`
- 影响范围: {{涉及的模块/文件清单}}
```

### 4.3 写入规则

- 不覆盖同 topic 已有文件 — 重名追加 `_2`, `_3`...
- 由 `quant_core.runtime.结果对象` 联动落记录 (M3+ gateway 接入后)

---

## §5 ASK 触发点

| 条件 | 行为 |
|------|------|
| rebuild-index 发现"幽灵条目" (派生索引有但事实源目录没) | AskUserQuestion: 删幽灵 / 保留 (异常) |
| archive-orphans 命中 | AskUserQuestion: 归档 / 跳过 / 删除 (慎用) |
| distill 没指定 topic | AskUserQuestion: 输入 topic / 自动推断 / 跳过 |
| 重建后与旧索引差异 > 30% | AskUserQuestion: 确认重建 / 取消 (可能是事实源被误清) |

---

## §6 禁忌

- ❌ **直接 `rm -rf` 孤儿** (必须归档到 `.data/archive/orphans/`)
- ❌ **手工编辑派生索引** (`catalog.yaml` / `registry.yaml` 管线投影 / `CATALOG.md`; 历史 `_path_index.yaml` 不再作为事实源)
- ❌ **跳过 audit 直接 evolve** (除非是周期巡检模式, 否则需要 audit 报告作为输入)
- ❌ **distill 写到非 `.data/experience/auto-scaffold/{user}/entries/`** (经验池路径强约束)
- ❌ **修改 `.data/archive/orphans/` 内容** (归档区不可变, 想恢复就 mv 出来)

---

## §7 配套脚本

| 脚本 | 入口 | 职责 |
|------|------|------|
| `scripts/evolve.py` | 主入口 | §1 三 action 总编排 |
| `scripts/rebuild_index.py` | evolve 内部 | §2 派生索引重建 |
| `scripts/archive_orphans.py` | evolve 内部 | §3 孤儿归档 |
| `scripts/distill_experience.py` | evolve 内部 | §4 经验沉淀 |

---

## §8 上下游

- **上游**: `/auto-scaffold:audit` (主要) / 用户主动巡检 / cron 周期触发 (M3+)
- **下游**: 终态. 沉淀的经验进入 `.data/experience/auto-scaffold/{user}/entries/`, 后续被 `/auto-factor-replicate:experience` 等同类经验沉淀 skill 跨 pipeline 引用 (P9 共读)

---
name: archive
description: quant_core 改动收尾 — bump version (current.yaml + compatibility.yaml) + emit RunRecord + 沉淀经验到 .data/experience/core/. 触发词：/auto-quant-core:archive、bump version、quant_core 归档
argument-hint: [--bump major|minor|patch] [--status alpha|beta|stable] [--topic <slug>]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 ──
phase: backward
depends-on: ["align 通过 (archive_allowed=true)"]
produces:
  - "quant_core/version/current.yaml (bump version)"
  - "quant_core/version/compatibility.yaml (新增条目 + breaking_changes 记录)"
  - ".data/experience/core/<topic>__YYYY-MM-DD.md (经验沉淀)"
  - ".platform/run_records/core_<version>__YYYY-MM-DD.json (RunRecord, M3+)"
next: null  # 终态
skip-allowed: false  # 不允许跳过 — 改完必须落版本
---

# /auto-quant-core:archive — 版本归档 (backward)

> **核心定位**: improve + align 通过后, 把改动**正式落地**为新版本 — 写 version 文件 + 沉淀经验. 这一步把 quant_core 改动**封口**, 上游模块 (factor/strategy MANIFEST) 的 `core_version` 字段才能跟着升.
>
> **强约束**: 没有 align 通过的报告, archive **拒绝执行**. 不允许跳过 archive 直接结束流程 (改完不归档 = 隐性破坏可追溯性).

---

## §1 三个动作

| 动作 | 用途 | 落点 |
|------|------|------|
| **bump-version** | 写 current.yaml + compatibility.yaml | `quant_core/version/` |
| **distill** | 沉淀本次改动经验 | `.data/experience/core/<topic>__YYYY-MM-DD.md` |
| **emit-record** | 联动落 RunRecord (M3+ gateway 接入后) | `.platform/run_records/core_<version>__YYYY-MM-DD.json` |

> 三动作可独立调用, 默认 archive 主入口顺序执行 (bump-version → distill → emit-record).

---

## §2 入口脚本

```bash
# 主入口 (顺序执行三动作, 推荐)
.venv/bin/python3 agent/skills/core/archive/scripts/archive.py \
    --bump <major|minor|patch> \
    [--status alpha|beta|stable] \
    [--topic "<slug>"] \
    [--align-report <path>]

# 仅 bump version
.venv/bin/python3 agent/skills/core/archive/scripts/archive.py bump-version \
    --bump <major|minor|patch> \
    [--status ...]

# 仅沉淀经验
.venv/bin/python3 agent/skills/core/archive/scripts/archive.py distill \
    --topic "<slug>" \
    [--align-report <path>]
```

---

## §3 bump-version 细节

### 3.1 当前版本读取

读 `quant_core/version/current.yaml`:

```yaml
core_version: "1.0.0a6"
released_at: "2026-05-09"
status: "alpha"
```

### 3.2 bump 规则

| 当前 | --bump | --status | 新版本 |
|------|--------|---------|--------|
| `1.0.0a6` | patch | alpha | `1.0.0a7` |
| `1.0.0a6` | minor | alpha | `1.1.0a0` |
| `1.0.0a6` | major | alpha | `2.0.0a0` |
| `1.0.0a6` | minor | beta | `1.1.0b0` (alpha → beta 转换) |
| `2.0.0b3` | patch | stable | `2.0.0` (beta → stable 转换) |

### 3.3 强制规则

- `align report.archive_allowed != true` → 拒绝 archive
- Public Interfaces 有 `removed` 但 `--bump != major` → 拒绝, AskUser
- breaking_changes 必须写到 `compatibility.yaml.breaking_changes` 列表

### 3.4 compatibility.yaml 维护

```yaml
core_version: "1.1.0a0"

compatible_with:
  factor_standard: ">=1.0.0a0"
  strategy_standard: ">=1.0.0a0"
  matrix_md_template: ">=1.0.0a0"

compatible:
  "1.0.0a6":
    factor: ["1.0.0a0"]
    strategy: ["1.0.0a0"]
  "1.1.0a0":             # ★ 新增
    factor: ["1.0.0a0", "1.1.0a0"]
    strategy: ["1.0.0a0"]

breaking_changes:
  - version: "1.1.0a0"
    description: "RunRecord 新增 lineage.upstream_factors 必填字段"
    migration: "旧 standard 包重跑 verify_standard.py 即可"
```

---

## §4 distill 细节

### 4.1 经验路径

```
.data/experience/core/<topic>__<YYYY-MM-DD>.md
```

### 4.2 模板

```markdown
# quant_core 改动经验: {topic}

**版本**: {old_version} → {new_version}
**日期**: {date}
**align 报告**: {align_report_path}

## 动机
- (待补 — 为什么要改 / 用户痛点 / 上游 bug 反馈)

## 改动
- (待补 — 改了哪些子模块 + 哪些 Public Interfaces + 哪些算法)

## 兼容性影响
- (待补 — 是否破坏向后兼容, 如何写兼容层)

## 验证
- 单测: {test_count} passed
- standard 契约: {standard_check_count} 个包通过
- cache 复算: 偏差 {max_diff}

## 教训
- (待补 — 未来如何避免 / 流程是否需要加强)

## 关联
- align 报告: {align_report_path}
- breaking_changes: {has_breaking_changes}
```

---

## §5 emit-record (M3+ gateway 接入后启用)

### 5.1 RunRecord 落点

`.platform/run_records/core_<new_version>__YYYY-MM-DD.json`

### 5.2 字段

```json
{
  "run_id": "core_1.1.0a0__2026-05-10T14:30:00",
  "kind": "core_archive",
  "core_version_before": "1.0.0a6",
  "core_version_after": "1.1.0a0",
  "lineage": {
    "improve_session": "...",
    "align_report": ".platform/scaffold_reports/core_align__2026-05-10.json",
    "experience_doc": ".data/experience/core/...md"
  },
  "metrics": {
    "tests_passed": 153,
    "standard_packages_verified": 5,
    "cache_max_diff": 3.2e-7
  },
  "git_sha": "abc1234"
}
```

### 5.3 当前态 (M2)

emit-record **暂仅写本地文件** (gateway 未接入), M3+ gateway 落地后接入异步队列 + Web 监控.

---

## §6 ASK 触发点

| 条件 | 行为 |
|------|------|
| 缺 align 报告 | AskUser: 强制先跑 align (推荐) / 跳过 (不推荐, 标记 audit_status) |
| `align report.archive_allowed=false` | 拒绝, 路由 improve 修 |
| `--bump` 与契约影响不匹配 (Public Interfaces 删除但 minor) | AskUser: 升 major / 改回不删 |
| status 跨级跳转 (alpha → stable 直接) | AskUser: 是否经过 beta 验证, 二次确认 |
| 缺 topic | AskUser: 输入 topic / 自动从 align 报告推断 |

---

## §7 禁忌

- ❌ **跳过 align 直接 archive** (必须有 align 报告且 archive_allowed=true)
- ❌ **手工编辑 current.yaml + compatibility.yaml** (走 archive.py)
- ❌ **删 breaking_changes 列表** (历史不可变)
- ❌ **省略 distill** (改了 quant_core 不沉淀 = 经验池断流)
- ❌ **改完不归档**, 留代码在 staged 状态 (隐性破坏可追溯性)

---

## §8 配套脚本

| 脚本 | 入口 | 职责 |
|------|------|------|
| `scripts/archive.py` | 主入口 | §1 三动作总编排 + bump/distill/emit |
| `scripts/bump_version.py` | archive 内部 | §3 版本 bump 规则 |
| `scripts/distill_experience.py` | archive 内部 | §4 经验沉淀 |

---

## §9 上下游

- **上游**: `/auto-quant-core:align` (必须通过, archive_allowed=true)
- **下游**: 终态. 沉淀的经验进入 `.data/experience/core/`, 后续被跨 domain 经验沉淀 skill 引用. 上游 standard 包 (factor/standard, strategy/standard) 的 MANIFEST.json 在下次标准化时同步 core_version.

---
name: audit
description: 全局健康治理审计工具 — 8 项检查 (P11 独立性 / SKILL.md 全覆盖 / marketplace.json + common/private plugin schema / 池索引↔目录 / matrix 三方对齐 (class↔md↔parquet) / standard 包完整性 / cache 孤儿 / factor quant_core 收敛). 触发词：/auto-scaffold:audit、全局审计、治理巡检
argument-hint: [--check all|p11|skills|marketplace|pool|matrix|standard|cache|factor_core] [--strict]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 ──
phase: align
depends-on: ["build / 任意 forward 完成 / 周期巡检触发"]
produces:
  - ".platform/scaffold_reports/audit__YYYY-MM-DD.json (八项检查结果)"
  - ".platform/scaffold_reports/audit__YYYY-MM-DD.md (人读报告)"
next: /auto-scaffold:evolve  # 有失败项时路由 evolve 处置
skip-allowed: false
---

# /auto-scaffold:audit — 全局治理审计 (align)

> **核心定位**: 跨模块的"健康巡检", 把散落在各 plugin 里的一致性约束 (P3 数据三层 / P4 模块闭环 / P9 文档体系 / P11 项目独立性) 汇总到一个统一审计入口.
>
> **强约束**: 任何 audit 失败必须落 `.platform/scaffold_reports/`, 且要么修复要么走 `evolve` 处置, **不允许静默忽略**.

---

## §1 八项检查

### 1.1 检查矩阵

| # | 检查项 | 校验目标 | 工具 |
|---|-------|---------|------|
| 1 | **P11 独立性** | 项目内零外部仓库 import / sys.path / symlink | grep `from anyalpha\|from XX_AAQ\|sys.path.append.*\.\.\./` |
| 2 | **SKILL.md 全覆盖** | 每个 `agent/skills/<domain>/<name>/` 都有 SKILL.md；frontmatter 必填字段齐；正文段落语义结构合规；引用脚本/文档用 wiki-link；页脚关联资源表完整 | yaml.safe_load + schema 校验 + 段落/wiki-link/footer 启发式扫描 |
| 3 | **marketplace / manifest schema** | Claude 顶层 + 每 plugin 的 marketplace.json; common/private 契约字段; Codex 顶层 + `.codex-plugin/plugin.json` 字段齐 | jsonschema |
| 4 | **research manifest ↔ 目录** | factor/strategy research per-project manifest 与实际目录一致; StateIndex 实体与文件系统对账 | os.scandir + StateIndex query |
| 5 | **matrix 三方对齐** | `matrix/<source>/*.py` class ↔ `.data/matrix/<name>.md` ↔ `.parquet` (目录式日文件) 三个事实层一致, 且 .md 4 节强制 | `check_matrix.py` → `quant_core.data.align.audit` (matrix error 级) |
| 6 | **standard 包完整性** | factor standard 必备 `factor.py`; strategy standard 必备 `strategy.py + SPEC.md + tags.yaml + metrics.json` | StateIndex drift 检测 |
| 7 | **cache 孤儿** | `.data/factor/result/<style>/<name>/`、`.data/strategy/result/<style>/<name>/` 与 legacy `<user>_<module>_<name>/` 必须能反查到对应 standard 包 / research 条目 | scan + match |
| 8 | **factor quant_core 收敛** | Web 沙盒/Factor 页/factor_standard CLI/construct 文档不得暴露旧 `horizons`/`Phase A` 入口, 必须使用 `rebalance_period` + `quant_core.factor` 标准产物 | `check_factor_core.py` |

### 1.2 严格模式 (`--strict`)

`--strict` 下任一项不通过即退出码 1; 默认仅记录, 退出码 0 (允许观测期).

---

## §2 入口脚本

```bash
# 全部检查
.venv/bin/python3 agent/skills/scaffold/audit/scripts/audit.py --check all

# 单项检查
.venv/bin/python3 agent/skills/scaffold/audit/scripts/audit.py --check p11
.venv/bin/python3 agent/skills/scaffold/audit/scripts/audit.py --check skills
.venv/bin/python3 agent/skills/scaffold/audit/scripts/audit.py --check marketplace
.venv/bin/python3 agent/skills/scaffold/audit/scripts/audit.py --check pool
.venv/bin/python3 agent/skills/scaffold/audit/scripts/audit.py --check matrix
.venv/bin/python3 agent/skills/scaffold/audit/scripts/audit.py --check standard
.venv/bin/python3 agent/skills/scaffold/audit/scripts/audit.py --check cache
.venv/bin/python3 agent/skills/scaffold/audit/scripts/audit.py --check factor_core

# 严格模式 (CI / pre-merge gate 用)
.venv/bin/python3 agent/skills/scaffold/audit/scripts/audit.py --check all --strict
```

---

## §3 检查细节

### 3.1 P11 独立性 (最高优先级)

**禁止规则** (来自 CLAUDE.md P11):
- `import` / `from` 不允许跨项目根目录
- `sys.path` 不允许添加项目外路径
- 所有 yaml/json/sh 配置中**绝对路径**不允许指向项目外
- symlink 不允许指向项目外

**实现**: `scripts/check_p11.py` walk 项目所有 `.py / .yaml / .yml / .json / .sh`, 用正则匹配:

```python
PATTERNS = [
    r'^from\s+(?!quant_core|agent|web|tests)[\w.]+\s+import',  # 候选, 需 whitelist
    r'sys\.path\.(insert|append)\(.*\.\..*\)',
    r'/Users/[^/]+/Projects/(?!AlchemistQuantHub)',
]
```

`from <pip 三方>` 走 whitelist (rqalpha / pandas / numpy / cvxpy / yaml / etc.).

### 3.2 SKILL.md 全覆盖

**A. 存在性 + frontmatter schema** (硬约束, FAIL 即失败):
- 每 `agent/skills/<domain>/<name>/` 必须有 `SKILL.md`
- frontmatter 必填: `name / description / argument-hint / allowed-tools / phase / depends-on / produces`
- `produces` 必须为 list (不允许字符串)

**B. 正文段落语义结构** (启发式, 失败标 `style_warning`):
- 顶部以 `# /<plugin>:<skill>` 或 `# <skill> — <一句话定位>` 单行 H1 开头
- 章节按 `## §N <名>` 顺序编号 (允许跳号但需单调递增), 子章节用 `### N.M`
- **禁止重复段落**: 同义"用途 / 概述 / 介绍"出现 ≥ 2 次, 或同一脚本调用方式被列举 ≥ 2 次 → 提示合并
- **禁止孤立指令段**: 凡出现 `bash` / `python` 代码块, 必须有所在章节归属 (不可裸贴在文末)

**C. wiki-link 引用格式** (启发式, 失败标 `link_warning`):
- 正文中任何对**项目内**脚本 / SKILL.md / reference 文档的引用, 必须用 `[[相对路径|显示文本]]` wiki-link, 不允许 markdown `[text](url)` 或裸路径
- 检测正则: 若出现 `agent/skills/.*/SKILL\.md` / `agent/plugins/.*/scripts/.*\.py` / `agent/.*/references/.*\.md` 等路径**未被 `[[ ]]` 包裹** → 标 `missing_wiki_link`
- 例外: 代码块 (```)、frontmatter、纯命令行示例中的路径不强制 wiki-link

**D. 页脚关联资源表** (启发式, 失败标 `missing_footer_table`):
- 最后一节须为 `## §N 关联资源` (或 `关联脚本 / 依赖物 / 上下游`), 内含 markdown table
- 表头至少包含 `类型 | 资源 | 用途` (或同义列)
- 表格条目须**覆盖正文中所有 wiki-link 引用**: 检测策略 — collect 正文所有 `[[path|label]]` 的 path, 与页脚 table 行做集合差; **缺失项 → 标 `footer_missing_ref`**, 反向多余项 → `footer_orphan_ref`
- 派生产物 / 经验落点 等运行时路径也建议列入 (不强制)

### 3.3 marketplace / manifest schema

```json
{
  "type": "object",
  "required": ["name", "version", "tier", "research_domain", "workflow_kind", "description", "commands_dir", "input_contracts", "output_contracts", "required_skills", "web_monitor"],
  "properties": {
    "name": {"type": "string", "pattern": "^auto-[a-z-]+$"},
    "version": {"type": "string", "pattern": "^\\d+\\.\\d+\\.\\d+$"},
    "description": {"type": "string"},
    "commands_dir": {"type": "string"},
    "tier": {"enum": ["common", "private"]},
    "research_domain": {"type": ["string", "null"]},
    "workflow_kind": {"type": "string"},
    "input_contracts": {"type": "array"},
    "output_contracts": {"type": "array"},
    "required_skills": {"type": "array"},
    "web_monitor": {"type": "object"},
    "skills": {"type": "array"}
  }
}
```

`alias_for` 兼容别名允许跳过 private 强契约, 但 `alias_for` 指向的目标 plugin 必须存在.

顶层 `.claude-plugin/marketplace.json` 额外校验 `plugins[].source` 路径存在.
Codex 侧额外校验:
- 顶层 `.agents/plugins/marketplace.json` 存在
- `plugins[].source.source == "local"` 且 `plugins[].source.path` 指向 `agent/plugins/common/<name>` 或 `agent/plugins/private/<name>`
- `plugins[].policy.installation` / `plugins[].policy.authentication` / `category` 字段齐
- 每个 plugin 有 `.codex-plugin/plugin.json`, 且 `name/version/description/interface` 字段齐
- Codex manifest 的 `skills` 必须指向真实目录 `./codex-skills/`, 且 wrapper 数量覆盖 plugin `marketplace.json#skills`

### 3.4 research catalog / manifest ↔ 目录

factor / strategy research 均以 per-project `manifest.json` 为流程路由事实源, StateIndex 为统一状态索引。历史 `_path_index.yaml` 如存在仅作 legacy 参考, 不再作为事实源。

校验:
- StateIndex 中 research 实体路径对应目录存在
- 反向: 每个 `factor/<user>/<name>/SPEC.md` / `strategy/<user>/<cat>/<name>/SPEC.md` 均在 StateIndex 中
- 每个 research 目录有 `manifest.json`, 且 `pipeline_method.plugin / method / workflow_kind / entry_command` 齐
- StateIndex 聚合 `manifest_path` 与 `pipeline_method`
- 没有"幽灵条目" (StateIndex 有但目录没有) 也没有"野生条目" (目录有但 StateIndex 无)

### 3.5 matrix 三方对齐 (class ↔ .md ↔ .parquet)

matrix 已改为独立 class-base 硬注册 (`matrix/<source>/*.py` BaseMatrix 子类 = 事实源,
`.data/matrix/<name>/` 目录式单日存储). 校验三个事实层一致:
- **class → 数据**: class 声明 matrix_name 都有 `.data/matrix/<name>/` 落地 (否则 `matrix_not_built`)
- **数据 → class**: 每个落地 matrix 都有 class 声明 (否则 `matrix_no_class` 孤儿/legacy 残留)
- **数据 ↔ .md**: 落地产物有同名 `.md` (否则 `missing_md`, error), .md 有落地 (否则 `missing_parquet`)
- **.md 4 节强制** (`## 1.` / `## 2.` / `## 3.` / `## 4.`) + class 属性无漂移 (`md_class_drift`)

调 `check_matrix.py` → `quant_core.data.align.audit()`; scaffold 全局审计只取 **matrix error 级**
(missing_md / md_section_missing) 为 FAIL, warning (drift/not_built/no_class) 归软提示;
raw README↔parquet 对齐由 `/auto-data:align` 负责, 不纳入全局审计.

### 3.6 standard 包完整性

`.data/factor/code/<cat>/<name>/v{N}/` 必备:
- `factor.py` (Python 文件, 代码事实源, 类属性包含 factor_code / origin / category 等元信息)

`.data/strategy/code/<cat>/<name>/v{N}/` 仍按 strategy-standard 契约检查:
- `strategy.py`
- `SPEC.md`
- `tags.yaml`
- `metrics.json`

### 3.7 cache 孤儿

cache 反查:
- standard factor: `.data/factor/result/<style>/<name>/` → `.data/factor/code/<style>/<name>/v{N}/`
- standard strategy: `.data/strategy/result/<style>/<name>/` → `.data/strategy/code/<style>/<name>/v{N}/`
- legacy/research: `.data/cache/<user>_<module>_<name>/` → FactorClassRegistry 或 strategy research 目录

否则标记为 **孤儿**, 进入 evolve 处置候选清单.

### 3.8 factor quant_core 收敛

`check_factor_core.py` 是因子 rollout 的硬闸门, 检查当前公开执行面是否仍暴露旧口径:

- Web chart sandbox 的 `run_factor()` 只接受 `rebalance_period`, 只读取 `factor_standard` 标准产物, 不实时计算因子/回测
- Web factor router 与前端返回字段使用 `rebalance_period` / `available_rebalance_periods`
- `factor_standard` CLI 使用 `--backtest-period` / `--backtest-groups`
- construct / 文献初始化等当前工作流文档不再使用 `Phase A` 作为阶段称呼

任一命中标 **FAIL**, 进入 evolve 或直接修复.

---

## §4 报告格式

### 4.1 JSON (机读)

```json
{
  "audit_at": "2026-05-10T12:00:00",
  "checks": {
    "p11": {"status": "PASS|FAIL", "violations": [...]},
    "skills": {
      "status": "...",
      "missing_skill_md": [...],
      "frontmatter_errors": [...],
      "style_warnings": [...],          // §3.2 B 段落结构 (重复段 / 孤立代码块 / 段号断裂)
      "link_warnings": [...],           // §3.2 C 未 wiki-link 化的项目内路径
      "footer_table": {
        "missing": [...],               // 正文有 wiki-link 但页脚表缺
        "orphan": [...],                // 页脚表列了但正文未引用
        "table_absent": [...]           // 整段页脚关联资源表缺失的 SKILL.md
      }
    },
    "marketplace": {...},
    "pool": {"factor": {...}, "strategy": {...}},
    "matrix": {...},
    "standard": {"factor": {...}, "strategy": {...}},
    "cache": {"orphans": [...]},
    "factor_core": {"status": "PASS|FAIL", "violations": [...]}
  },
  "overall": "PASS|FAIL",
  "fail_count": 0
}
```

### 4.2 Markdown (人读)

按八节展开, 每节列出失败条目 + 修复建议. 路径: `.platform/scaffold_reports/audit__YYYY-MM-DD.md`.

---

## §5 ASK 触发点

| 条件 | 行为 |
|------|------|
| 任一检查 FAIL 且 `--strict` | 拒绝退出, 引导走 evolve |
| P11 违规 | AskUserQuestion: 立即修复 (推荐) / 加 whitelist 例外 / 暂记 evolve 候选 |
| 池索引漂移 | AskUserQuestion: 重建 index (推荐) / 删野生条目 / 暂记 |
| cache 孤儿 | AskUserQuestion: 归档 / 删除 / 暂记 evolve 候选 |
| matrix .md 4 节缺失 | AskUserQuestion: 调 `regenerate_md_alternatives` / 手工补 / 暂记 |
| SKILL.md style/link/footer warnings (§3.2 B/C/D) | AskUserQuestion: 一键修复 (按规则重排段落 + wiki-link 化路径 + 重建页脚表) / 标 `style_debt` 留待后续 / 写白名单豁免 |

---

## §6 禁忌

- ❌ **静默忽略 audit FAIL** (必须修复或归档到 evolve 候选)
- ❌ **手工修 .platform/scaffold_reports/** (派生产物, 重跑 audit 即可)
- ❌ **绕过 P11 检查** (项目独立性是最高优先级, 例外必须显式白名单)
- ❌ **缺漏检查项** (八项必须都跑, 部分模式只允许在调试时使用)

---

## §7 配套脚本

| 脚本 | 入口 | 职责 |
|------|------|------|
| `scripts/audit.py` | 主入口 | §1 + §2 八项检查总编排 |
| `scripts/check_p11.py` | audit 内部 | §3.1 独立性扫描 |
| `scripts/check_skills.py` | audit 内部 | §3.2 A frontmatter schema + B 段落结构 + C wiki-link 引用 + D 页脚关联资源表 |
| `scripts/check_marketplace.py` | audit 内部 | §3.3 marketplace.json schema |
| `scripts/check_pool.py` | audit 内部 | §3.4 池索引 ↔ 目录 |
| `scripts/check_matrix.py` | audit 内部 | §3.5 matrix 三方对齐 (调 quant_core.data.align) |
| `scripts/check_standard.py` | audit 内部 | §3.6 standard 包完整性 |
| `scripts/check_cache.py` | audit 内部 | §3.7 cache 孤儿 |
| `scripts/check_factor_core.py` | audit 内部 | §3.8 factor quant_core 收敛 |

---

## §8 上下游

- **上游**: build 完成 / spec/construct/standard 完成时回调 / 周期巡检 (gateway cron, M3+) / pre-merge git hook
- **下游**: `/auto-scaffold:evolve` (有 FAIL 时路由处置)

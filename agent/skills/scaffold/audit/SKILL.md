---
name: audit
description: 全局健康治理审计工具 — 7 项检查 (P11 独立性 / SKILL.md 全覆盖 / marketplace.json schema / 池索引↔目录 / matrix CATALOG↔文件 / standard 包完整性 / cache 孤儿). 触发词：/auto-scaffold:audit、全局审计、治理巡检
argument-hint: [--check all|p11|skills|marketplace|pool|matrix|standard|cache] [--strict]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 ──
phase: align
depends-on: ["build / 任意 forward 完成 / 周期巡检触发"]
produces:
  - ".platform/scaffold_reports/audit__YYYY-MM-DD.json (七项检查结果)"
  - ".platform/scaffold_reports/audit__YYYY-MM-DD.md (人读报告)"
next: /auto-scaffold:evolve  # 有失败项时路由 evolve 处置
skip-allowed: false
---

# /auto-scaffold:audit — 全局治理审计 (align)

> **核心定位**: 跨模块的"健康巡检", 把散落在各 plugin 里的一致性约束 (P3 数据三层 / P4 模块闭环 / P9 文档体系 / P11 项目独立性) 汇总到一个统一审计入口.
>
> **强约束**: 任何 audit 失败必须落 `.platform/scaffold_reports/`, 且要么修复要么走 `evolve` 处置, **不允许静默忽略**.

---

## §1 七项检查

### 1.1 检查矩阵

| # | 检查项 | 校验目标 | 工具 |
|---|-------|---------|------|
| 1 | **P11 独立性** | 项目内零外部仓库 import / sys.path / symlink | grep `from anyalpha\|from XX_AAQ\|sys.path.append.*\.\.\./` |
| 2 | **SKILL.md 全覆盖** | 每个 `agent/skills/<domain>/<name>/` 都有 SKILL.md + frontmatter 必填字段齐 | yaml.safe_load + schema 校验 |
| 3 | **marketplace / manifest schema** | Claude 顶层 + 每 plugin 的 marketplace.json; Codex 顶层 + `.codex-plugin/plugin.json` 字段齐 | jsonschema |
| 4 | **factor/strategy 发现索引 ↔ 目录** | factor 走 `FactorRegistry().discover()`, strategy 走目录扫盘, 与实际 research/standard 目录一致 | os.scandir + registry API |
| 5 | **matrix CATALOG ↔ 文件** | `.data/matrix/CATALOG.md` 列出的 matrix 与实际 `.parquet + .md` 一一对应, 且 .md 4 节强制 | shared/lineage 校验 |
| 6 | **standard 包完整性** | factor standard 必备 `factor.py + MANIFEST.json`; strategy standard 必备 `strategy.py + SPEC.md + tags.yaml + metrics.json + MANIFEST.json`; 如 MANIFEST 声明 sha256 则校验一致 | hashlib |
| 7 | **cache 孤儿** | `.data/cache/factor/<style>/<name>/`、`.data/cache/strategy/<style>/<name>/` 与 legacy `<user>_<module>_<name>/` 必须能反查到对应 standard 包 / research 条目 | scan + match |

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

**校验**:
- 每 `agent/skills/<domain>/<name>/` 必须有 `SKILL.md`
- frontmatter 必填: `name / description / argument-hint / allowed-tools / phase / depends-on / produces`
- `produces` 必须为 list (不允许字符串)

### 3.3 marketplace / manifest schema

```json
{
  "type": "object",
  "required": ["name", "version", "description", "commands_dir"],
  "properties": {
    "name": {"type": "string", "pattern": "^auto-[a-z-]+$"},
    "version": {"type": "string", "pattern": "^\\d+\\.\\d+\\.\\d+$"},
    "description": {"type": "string"},
    "commands_dir": {"type": "string"},
    "skills": {"type": "array"}
  }
}
```

顶层 `.claude-plugin/marketplace.json` 额外校验 `plugins[].source` 路径存在.
Codex 侧额外校验:
- 顶层 `.agents/plugins/marketplace.json` 存在
- `plugins[].source.source == "local"` 且 `plugins[].source.path` 指向 `agent/plugins/<name>`
- `plugins[].policy.installation` / `plugins[].policy.authentication` / `category` 字段齐
- 每个 plugin 有 `.codex-plugin/plugin.json`, 且 `name/version/description/interface` 字段齐
- Codex manifest 的 `skills` 必须指向真实目录 `./codex-skills/`, 且 wrapper 数量覆盖 plugin `marketplace.json#skills`

### 3.4 池索引 ↔ 目录

factor 侧以 `FactorRegistry().discover()` 为准; strategy 侧以目录扫盘为准。历史 `_path_index.yaml` 如存在仅作 legacy 参考, 不再作为事实源。

校验:
- FactorRegistry 条目路径对应目录存在
- 反向: 每个 `factor/research/<user>/<name>/SPEC.md` / standard `v{N}/factor.py` 均可被发现
- 没有"幽灵条目" (registry 发现但目录没有) 也没有"野生因子" (目录有但发现不到)

strategy 同.

### 3.5 matrix CATALOG ↔ 文件

`.data/matrix/CATALOG.md` 是派生索引. 校验:
- 列出的每个 matrix 对应 `.parquet + .md` 都存在
- 反向: 每个 matrix 文件在 CATALOG 都有条目
- 每个 `.md` 含 4 节 (`## 来源` / `## 字段` / `## 时间口径` / `## 局限`)

调用 `quant_core.data.align.audit()`.

### 3.6 standard 包完整性

`factor/standard/<cat>/<name>/v{N}/` 必备:
- `factor.py` (Python 文件)
- `MANIFEST.json` (当前结构: factor_code / origin / category / matrix_inputs / audit_status; `files` sha256 可选)

`strategy/standard/<cat>/<name>/v{N}/` 仍按 strategy-standard 契约检查:
- `strategy.py`
- `SPEC.md`
- `tags.yaml`
- `metrics.json`
- `MANIFEST.json`

### 3.7 cache 孤儿

cache 反查:
- standard factor: `.data/cache/factor/<style>/<name>/` → `factor/standard/<style>/<name>/v{N}/`
- standard strategy: `.data/cache/strategy/<style>/<name>/` → `strategy/standard/<style>/<name>/v{N}/`
- legacy/research: `.data/cache/<user>_<module>_<name>/` → FactorRegistry 或 strategy research 目录

否则标记为 **孤儿**, 进入 evolve 处置候选清单.

---

## §4 报告格式

### 4.1 JSON (机读)

```json
{
  "audit_at": "2026-05-10T12:00:00",
  "checks": {
    "p11": {"status": "PASS|FAIL", "violations": [...]},
    "skills": {"status": "...", "missing_skill_md": [...], "frontmatter_errors": [...]},
    "marketplace": {...},
    "pool": {"factor": {...}, "strategy": {...}},
    "matrix": {...},
    "standard": {"factor": {...}, "strategy": {...}},
    "cache": {"orphans": [...]}
  },
  "overall": "PASS|FAIL",
  "fail_count": 0
}
```

### 4.2 Markdown (人读)

按七节展开, 每节列出失败条目 + 修复建议. 路径: `.platform/scaffold_reports/audit__YYYY-MM-DD.md`.

---

## §5 ASK 触发点

| 条件 | 行为 |
|------|------|
| 任一检查 FAIL 且 `--strict` | 拒绝退出, 引导走 evolve |
| P11 违规 | AskUserQuestion: 立即修复 (推荐) / 加 whitelist 例外 / 暂记 evolve 候选 |
| 池索引漂移 | AskUserQuestion: 重建 index (推荐) / 删野生条目 / 暂记 |
| cache 孤儿 | AskUserQuestion: 归档 / 删除 / 暂记 evolve 候选 |
| matrix .md 4 节缺失 | AskUserQuestion: 调 `regenerate_md_alternatives` / 手工补 / 暂记 |

---

## §6 禁忌

- ❌ **静默忽略 audit FAIL** (必须修复或归档到 evolve 候选)
- ❌ **手工修 .platform/scaffold_reports/** (派生产物, 重跑 audit 即可)
- ❌ **绕过 P11 检查** (项目独立性是最高优先级, 例外必须显式白名单)
- ❌ **缺漏检查项** (七项必须都跑, 部分模式只允许在调试时使用)

---

## §7 配套脚本

| 脚本 | 入口 | 职责 |
|------|------|------|
| `scripts/audit.py` | 主入口 | §1 + §2 七项检查总编排 |
| `scripts/check_p11.py` | audit 内部 | §3.1 独立性扫描 |
| `scripts/check_skills.py` | audit 内部 | §3.2 SKILL.md schema |
| `scripts/check_marketplace.py` | audit 内部 | §3.3 marketplace.json schema |
| `scripts/check_pool.py` | audit 内部 | §3.4 池索引 ↔ 目录 |
| `scripts/check_matrix.py` | audit 内部 | §3.5 调 quant_core.data.align |
| `scripts/check_standard.py` | audit 内部 | §3.6 standard 包完整性 |
| `scripts/check_cache.py` | audit 内部 | §3.7 cache 孤儿 |

---

## §8 上下游

- **上游**: build 完成 / spec/construct/standard 完成时回调 / 周期巡检 (gateway cron, M3+) / pre-merge git hook
- **下游**: `/auto-scaffold:evolve` (有 FAIL 时路由处置)

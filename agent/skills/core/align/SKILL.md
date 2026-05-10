---
name: align
description: quant_core 改动后回归验证 — 跑 quant_core 全单测 + 现有 factor/strategy standard 包契约测试 + cache 复算对比 + Public Interfaces 不变性检查. 触发词：/auto-quant-core:align、quant_core 验证、回归测试
argument-hint: [--scope all|tests|standard|cache|interfaces] [--baseline-cache <path>]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 ──
phase: align
depends-on: ["improve 完成 (有改动) 或 周期巡检"]
produces:
  - ".platform/scaffold_reports/core_align__YYYY-MM-DD.json (机读)"
  - ".platform/scaffold_reports/core_align__YYYY-MM-DD.md (人读)"
next: /auto-quant-core:archive  # 通过则 archive bump version
skip-allowed: false
---

# /auto-quant-core:align — 改动回归验证 (align)

> **核心定位**: quant_core 是横向标准化模块, 任何改动都可能**沉默破坏上层 standard 包**. align 是 hard gate — 不通过禁止 archive (禁止 bump version), 强制走 improve 修复.

---

## §1 四大检查

### 1.1 检查矩阵

| # | 检查项 | 校验目标 | 工具 |
|---|-------|---------|------|
| 1 | **quant_core 全单测** | `.venv/bin/pytest quant_core/` 全绿 | pytest |
| 2 | **factor/strategy standard 契约测试** | 现有 standard 包的 `tests/test_contract.py` 全过 | pytest 遍历 |
| 3 | **cache 复算对比** | 抽样 (random N=5) 重跑因子/策略, 与历史 cache 比, |Δ| < 1e-6 | quant_core.factor.execute_factor + numpy.allclose |
| 4 | **Public Interfaces 不变性** | quant_core/__init__.py + 子模块 __init__.py 暴露符号集合不变 (新增 OK, 删/改 → 必 major bump) | ast.parse |

### 1.2 严格模式 (`--strict`)

`--strict` 下任一项 FAIL 立即退出 1 + 拒绝 archive. 默认仅记录, 退出 0 (但有 FAIL 时不允许 archive).

---

## §2 入口脚本

```bash
# 全部检查
.venv/bin/python3 agent/skills/core/align/scripts/align.py --scope all

# 仅跑 quant_core 单测
.venv/bin/python3 agent/skills/core/align/scripts/align.py --scope tests

# 仅跑 standard 契约测试
.venv/bin/python3 agent/skills/core/align/scripts/align.py --scope standard

# 仅跑 cache 复算对比
.venv/bin/python3 agent/skills/core/align/scripts/align.py --scope cache --baseline-cache .data/cache/

# 仅跑 Public Interfaces 不变性
.venv/bin/python3 agent/skills/core/align/scripts/align.py --scope interfaces

# 严格模式 (CI / pre-merge gate 用)
.venv/bin/python3 agent/skills/core/align/scripts/align.py --scope all --strict
```

---

## §3 检查细节

### 3.1 quant_core 全单测

```bash
.venv/bin/pytest quant_core/ -q --tb=short
```

期望: exit 0 + N passed.

### 3.2 standard 契约测试

```python
# 遍历 factor/standard/<cat>/<name>/v{N}/tests/test_contract.py
# 每个跑: pytest <test_path> -q
# 失败 → 记录 standard 包路径 + 错误摘要
```

契约测试已在标准化时由 `verify_standard.py` 模板生成, 校验:
- `factor.py` 类签名不变
- `dependencies` 元组不变
- `cache_outputs` 不变
- 与历史 metrics 对比 (核心 IC / IR 偏差 < 5%)

### 3.3 cache 复算对比

抽样 N=5 个 cache (优先 standard 化的 + research 高频访问的), 重跑:

```python
# 1. 读 .data/cache/<key>/score.parquet 历史值
# 2. 调 quant_core.factor.execute_factor 重新算 (随机 sample 50 stocks × 30 days)
# 3. numpy.allclose(rtol=1e-6, atol=1e-6) 比对
# 4. 偏差 → 记录差异点 + 触发 improve 修复
```

容忍度参数化: 默认 1e-6, 浮点累积场景可放宽到 1e-4 (用户 AskUser 决定).

### 3.4 Public Interfaces 不变性

```python
import ast

def public_symbols(init_path: Path) -> set[str]:
    """parse __init__.py, 抽 __all__ 或顶级 import 符号."""
    tree = ast.parse(init_path.read_text())
    syms = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "__all__":
                    if isinstance(node.value, (ast.List, ast.Tuple)):
                        for el in node.value.elts:
                            if isinstance(el, ast.Constant):
                                syms.add(el.value)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                syms.add(alias.asname or alias.name)
    return syms

# 跟 git HEAD~1 对比, 集合 diff:
#   added: 新暴露 → minor 即可
#   removed: 删暴露 → 必须 major + deprecation
#   unchanged: 不影响 contract
```

---

## §4 报告格式

### 4.1 JSON (机读)

```json
{
  "align_at": "2026-05-10T14:00:00",
  "core_version_before": "1.0.0a6",
  "core_version_proposed": "1.0.0a7",
  "checks": {
    "tests": {"status": "PASS", "passed": 153, "failed": 0},
    "standard": {"status": "FAIL", "broken_packages": ["factor/standard/value/bp_mrq/v1"], "errors": [...]},
    "cache": {"status": "PASS", "compared": 5, "max_abs_diff": 3.2e-7},
    "interfaces": {"status": "PASS", "added": ["NNScorer.fit_partial"], "removed": [], "changed": []}
  },
  "overall": "FAIL",
  "fail_count": 1,
  "archive_allowed": false
}
```

### 4.2 Markdown (人读)

按四节展开 + archive_allowed flag. 路径: `.platform/scaffold_reports/core_align__YYYY-MM-DD.md`.

---

## §5 ASK 触发点

| 条件 | 行为 |
|------|------|
| quant_core 单测 FAIL | AskUser: 路由 improve 修复 (推荐) / 跳过标记 audit_status |
| standard 契约测试 FAIL | AskUser: 路由 improve 修兼容 (推荐) / 写 deprecation 强制 major |
| cache 复算偏差 > 容忍度 | AskUser: 偏差是否可接受 (浮点 vs 算法变化) / 重设容忍度 / 路由 improve |
| Public Interfaces 删除符号但 improve 未声明 major | AskUser: 是否升 major / 加回兼容层 |
| 缺 baseline cache (新装环境) | AskUser: 跳过 cache 复算 / 等用户提供 baseline |

---

## §6 禁忌

- ❌ **跳过任一检查项直接 archive** (archive 必读 align 报告 + archive_allowed=true 才允许)
- ❌ **Public Interfaces 删除符号不 bump major** (拒绝 archive, 强制 improve 修)
- ❌ **cache 复算对比手工调容忍度到 1e-2** (变成噪声掩盖真问题)
- ❌ **手工修 .platform/scaffold_reports/core_align__*.md** (派生产物, 重跑即可)

---

## §7 配套脚本

| 脚本 | 入口 | 职责 |
|------|------|------|
| `scripts/align.py` | 主入口 | §1 + §2 四项检查总编排 |
| `scripts/check_tests.py` | align 内部 | §3.1 quant_core 单测 |
| `scripts/check_standard_contracts.py` | align 内部 | §3.2 standard 契约测试 |
| `scripts/check_cache_replay.py` | align 内部 | §3.3 cache 复算对比 |
| `scripts/check_interfaces.py` | align 内部 | §3.4 Public Interfaces ast diff |

---

## §8 上下游

- **上游**: `/auto-quant-core:improve` (主要) / `/auto-scaffold:audit --check standard` 暴露问题 / 周期巡检 (M3+ gateway)
- **下游**: `/auto-quant-core:archive` (通过时) / `/auto-quant-core:improve` (失败时回滚)

<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# 综合回测与项目治理核心区路标 (`quant_core/`)

## 1. 用途
<project> 综合回测、研究评测与 Matrix 项目级治理底座（`factor` / `strategy` / `lightbacktest` / `rqalpha_bridge` / `scorer` / `optimizer` / `state_index` / `evolution` + `quant_core/matrix/` 管理 `data/matrix/` 声明类与云数据源）。通用源无关的 Matrix/Pool/Feature 原子读写引擎分别独立位于 `agent/skills/data/{matrix,pool,feature}/scripts/`（暂不在 `quant_core` 中增设 `pool`/`feature` 治理）。

## 2. 允许写入与命名规范
- 沉淀跨研究复用的综合回测、因子评测、策略撮合、组合优化、归因、试验台账与 <project> 项目级矩阵治理能力
- 在 `quant_core/matrix/` 复用 `agent.skills.data.matrix.scripts` 原子原语（`symbols`/`pit`/`store`/`manifest`），所有改动配套根目录 `tests/` 单测

## 3. 禁止事项
- [硬] 禁止把通用矩阵化原语重复实现到 `quant_core/matrix/`，或把 <project> 项目治理逻辑塞进 `agent/skills/data/{matrix,pool,feature}/scripts/`
- [硬] 严禁反向 `import agent.plugins` / 其他 `agent.skills` 或引入项目外业务依赖（P11）
- [硬] 禁止在 `quant_core/**/tests/` 子目录新建测试文件（测试统一落根目录 `tests/`）
- [硬] 禁止将单个研究项目的业务假设塞进 `quant_core`

## 4. 必用 Skill
- 框架迭代总控：`/auto-quant-core`（`improve` → `align` → `archive`）

## 5. 校验命令
```bash
.venv/bin/pytest tests/
.venv/bin/python3 agent/skills/scaffold/plugin-contract-audit/scripts/audit_contract.py --all --strict
```

## 6. 下一路口
改动通过单测与插件契约回归后，经 `auto-quant-core:archive` 沉淀经验。

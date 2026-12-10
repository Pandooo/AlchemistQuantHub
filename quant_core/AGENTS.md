<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# 核心引擎区路标 (`quant_core/`)

## 1. 用途
AQH 确定性计算与基础设施底座（P1 计算落点：factor / strategy / matrix / scorer / optimizer / runtime / state_index / evolution）。

## 2. 允许写入与命名规范
- 沉淀跨研究复用的确定性计算、多根 `MatrixAdapter`、云上直连数据源适配器与状态索引能力
- 所有改动须配套根目录 `tests/` 单测与模块文档更新

## 3. 禁止事项
- [硬] 严禁反向 `import agent.plugins` / `agent.skills` 或引入项目外业务依赖（P11）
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

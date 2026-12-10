<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# Agent 插件与 Harness 治理区路标 (`agent/`)

## 1. 用途
扁平化插件（`agent/plugins/<name>/`）、Canonical Skills（`agent/skills/<domain>/<skill>/`）、Harness 闸门（`agent/harness/`）与个人知识库（`agent/knowledge/`）。

## 2. 允许写入与命名规范
- 业务逻辑写在 `agent/skills/` 或 `agent/harness/`；`agent/plugins/<name>/` 只做命令编排与声明
- 增删或修改插件/路标后，必须运行 `bin/sync_agent_context.py` 刷新三端投影

## 3. 禁止事项
- [硬] 禁止恢复 `agent/plugins/{common,public,private}` 三层目录
- [硬] 禁止在 `auto-factor` / `auto-strategy` 中重新耦合 `standard` 或自动提交逻辑
- [硬] 禁止在任何 skill / 知识库文档中写入明文密码、TOTP 密钥或私钥

## 4. 必用 Skill
- 治理与审计：`/auto-scaffold`（`audit` / `plugin-contract-audit` / `workflow-audit` / `evolve`）

## 5. 校验命令
```bash
.venv/bin/python3 bin/sync_agent_context.py
.venv/bin/python3 agent/skills/scaffold/plugin-contract-audit/scripts/audit_contract.py --all --strict
.venv/bin/python3 agent/harness/sync_signposts.py --check
```

## 6. 下一路口
全部契约审计与路标漂移检查全绿后交付使用。

---
name: {{SKILL_NAME}}
description: {{DESCRIPTION}}
argument-hint: []
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 ──
phase: {{PHASE}}
depends-on: []
produces: []
next: null
skip-allowed: true
---

# /auto-{{PLUGIN}}:{{SKILL_NAME}} — TODO 一句话用途

> M2 骨架. 由 `/auto-scaffold:build` 生成于 {{DATE}}. 完善 SKILL.md 后跑 `/auto-scaffold:audit --check skills` 校验.

---

## §1 用途与适用

(待补)

## §2 入口脚本

```bash
.venv/bin/python3 agent/skills/{{DOMAIN}}/{{SKILL_NAME}}/scripts/{{SKILL_NAME}}.py [args]
```

## §3 ASK 触发点

(待补)

## §4 禁忌

(待补)

## §5 上下游

- **上游**: (待补)
- **下游**: (待补)

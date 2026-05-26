---
name: plugin-build
description: Plugin 构建脚手架指导 — 为 common/private plugin 生成决策完整的目录、marketplace 契约、commands 与 SKILL.md 模板清单. 触发词：/auto-scaffold:plugin-build、构建plugin、private plugin脚手架
argument-hint: --name <auto-name> --tier common|private [--domain factor|strategy|model] [--workflow-kind replication|custom|platform_ops]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on: ["plugin 名称与 tier 已确认"]
produces:
  - "agent/plugins/<common|private>/<name>/README.md + marketplace.json + commands/<cmd>.md"
  - "agent/skills/<domain>/<skill>/SKILL.md 模板清单"
  - "后续 sync 所需的 Codex/Claude 派生面"
next: /auto-scaffold:plugin-contract-audit
skip-allowed: false
---

# /auto-scaffold:plugin-build — Plugin 构建脚手架

## §0 定位

本 skill 只服务 plugin 层, 用来指导研究员搭建 common/private plugin。它不生成 factor/strategy 研究产物, 也不向 `quant_core/` 写入任何 plugin 依赖。

## §1 输入决策

| 参数 | 含义 | 规则 |
|---|---|---|
| `--name` | plugin 名 | 必须形如 `auto-<stem>` |
| `--tier` | 分层 | `common` 提供公共能力; `private` 提供研究范式 |
| `--domain` | private 研究域 | private 必填: `factor` / `strategy` / `model` |
| `--workflow-kind` | 工作流类型 | common 默认 `platform_ops`; private 默认 `replication` |

## §2 生成契约

### 2.1 common plugin

必须生成:

```json
{
  "tier": "common",
  "research_domain": null,
  "workflow_kind": "platform_ops",
  "input_contracts": [],
  "output_contracts": [],
  "research_catalog": null
}
```

### 2.2 private plugin

必须生成:

```json
{
  "tier": "private",
  "research_domain": "factor",
  "workflow_kind": "replication",
  "required_skills": ["standard"],
  "input_contracts": ["data.matrix", "data.cache"],
  "output_contracts": ["factor.standard"],
  "research_catalog": "factor/research/catalog.yaml"
}
```

private plugin 可自由组织中间步骤, 但必须满足:

| 约束 | 说明 |
|---|---|
| 标准输出 | 最终只能落 `factor.standard` / `strategy.standard` / `model.standard` 中一种或多种 |
| 标准输入 | 输入只能来自 `.data/matrix`, `.data/cache`, 或已有 standard 产物 |
| 可插拔 | plugin 只单向依赖 `quant_core`; `quant_core` 禁止 import plugin |
| standard skill | 必须有 `standard` skill, 负责注册 standard、pipeline、cache |
| 流水线方法 | 每个 research 项目必须写 `manifest.json#pipeline_method`, 并由对应 `research_catalog` 聚合 |

private plugin 的 `pipeline_method` 建议最小结构:

```json
{
  "plugin": "auto-factor-replicate",
  "method": "research_replication",
  "workflow_kind": "replication",
  "entry_command": "/auto-factor-replicate:factor",
  "skills": ["spec", "construct", "backtest", "align", "standard", "experience"]
}
```

## §3 目录模板

```
agent/plugins/<common|private>/<name>/
├── README.md
├── marketplace.json
├── commands/<cmd>.md
└── .codex-plugin/plugin.json   # 由 sync 生成, 不手写

agent/skills/<domain>/<skill>/
├── SKILL.md
├── scripts/
└── templates/
```

## §4 后续动作

1. 将 skill 名加入 `agent/plugins/<common|private>/<name>/marketplace.json#skills`
2. 运行 `.venv/bin/python3 bin/sync_agent_context.py`
3. 运行 `/auto-scaffold:plugin-contract-audit --plugin <name> --strict`
4. 私域研究插件进入里程碑前, 再运行 `/auto-scaffold:workflow-audit --plugin <name>`

## §5 关联资源

| 类型 | 资源 | 用途 |
|---|---|---|
| skill | [[agent/skills/scaffold/plugin-contract-audit/SKILL.md|plugin-contract-audit]] | 构建后契约审计 |
| skill | [[agent/skills/scaffold/workflow-audit/SKILL.md|workflow-audit]] | 工作流语义审计 |
| 脚本 | [[bin/sync_agent_context.py|sync_agent_context.py]] | 重建 Claude/Codex plugin 发现面 |

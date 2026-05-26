# Agent plugins

## 用途

本目录只承载 plugin 编排层。plugin 按物理目录分成两类:

| 目录 | 含义 | 规则 |
|---|---|---|
| `common/` | 公共平台能力 | 数据、文献、脚手架、Web、云计算等平台能力 |
| `private/` | 私域研究范式 | 因子 / 策略 / model 的具体研究流程插件 |

## 约束

- 每个 plugin 必须有 `marketplace.json`, 且 `tier` 与所在目录一致
- common plugin 不绑定具体研究域, `research_domain` 必须为 `null`
- private plugin 必须声明 `research_domain`, 且最终输出收敛到 standard 产物
- plugin 只编排, 业务流程落在 `agent/skills/<domain>/`
- plugin 可以依赖 `quant_core`, 禁止 `quant_core` 反向依赖 plugin

## 派生面

运行 `.venv/bin/python3 bin/sync_agent_context.py` 后生成:

- `.claude-plugin/marketplace.json`
- `.agents/plugins/marketplace.json`
- 各 plugin 的 `.codex-plugin/plugin.json`
- 各 plugin 的 `skills/` 软链与 `codex-skills/` wrapper

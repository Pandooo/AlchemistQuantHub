# Plugin: {{PLUGIN_NAME}}

## 用途

{{DESCRIPTION}}

## 结构

```
{{PLUGIN_NAME}}/
├── README.md             本文档
├── commands/{{PLUGIN_STEM}}.md   主入口指令
├── skills/               (软链到 agent/skills/<domain>/)
├── codex-skills/         Codex wrapper (由 sync_agent_context.py 生成)
├── .codex-plugin/plugin.json  Codex manifest (由 sync_agent_context.py 生成)
└── marketplace.json      Claude/Codex 自动发现
```

## 三步飞轮 (P7) skill 矩阵

详见 agent/README.md 总矩阵, 本插件只编排, 实现在 agent/skills/.

## 状态

骨架 — 由 `/auto-scaffold:build plugin` 生成于 {{DATE}}.

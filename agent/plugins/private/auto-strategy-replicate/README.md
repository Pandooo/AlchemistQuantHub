# Plugin: auto-strategy-replicate

## 用途

auto-strategy-replicate 插件 — 详见 `commands/` 下的入口指令。

## 迁移

```
auto-strategy-replicate/
├── README.md          本文档
├── commands/<cmd>.md  入口指令路由
├── agents/            (可选) 专属 subagent
└── marketplace.json   Claude/Codex 自动发现
```

## 三步飞轮 (forward / align / backward) skill 矩阵

详见 agent/README.md 总矩阵, 本插件只是入口编排, 实现在 agent/skills/。

## 状态

兼容期 alias。新增能力、审计和 Web 发现都应指向 `auto-factor-replicate`。

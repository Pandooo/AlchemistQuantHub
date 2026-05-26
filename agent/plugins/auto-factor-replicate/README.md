# Plugin: auto-factor-replicate

## 用途

因子复现私域插件 — 详见 `commands/` 下的入口指令。研究过程可开放演化, 但最终只允许落地为标准 factor 产物及其派生 cache/pipeline。

## 结构

```
auto-factor-replicate/
├── README.md          本文档
├── commands/<cmd>.md  入口指令路由
├── agents/            (可选) 专属 subagent
└── marketplace.json   Claude/Codex 自动发现
```

## 三步飞轮 (forward / align / backward) skill 矩阵

详见 agent/README.md 总矩阵, 本插件只是入口编排, 实现在 agent/skills/。

## 状态

M2 完整实现。2026-05-25 从公共 `auto-factor` 迁移为 private `auto-factor-replicate`。

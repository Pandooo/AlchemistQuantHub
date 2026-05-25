# Plugin: auto-factor (compat alias)

## 用途

`auto-factor` 是旧入口兼容别名。新的因子复现私域插件事实源为 `agent/plugins/private/auto-factor-replicate/`。

## 迁移

- 新入口: `/auto-factor-replicate:factor`
- 旧入口: `/auto-factor:factor` 仅用于提醒迁移, 不继续维护研究流程事实源

## 状态

兼容期 alias。新增能力、审计和 Web 发现都应指向 `auto-factor-replicate`。

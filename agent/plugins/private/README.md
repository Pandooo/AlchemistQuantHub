# agent/plugins/private — 个人自留研究范式

> 三层语义见 [public/README.md](../public/README.md)。本目录由各作者自治, **不入注册表**;
> 范式被团队稳定使用后由管理员收编升格 public。


## 用途

私域研究范式 plugin。这里的 plugin 可以由研究员定义具体流程, 但必须遵守平台输入输出契约。

## 当前插件

- `auto-factor-replicate` — 因子复现流程
- `auto-factor-physics` — 物理因子研究流程
- `auto-strategy-ai-committee` — AI 委员会制策略研究流程
- `auto-strategy-replicate` — 策略复现流程

## 约束

- `marketplace.json#tier` 必须为 `private`
- 必须声明 `research_domain` (`factor` / `strategy`)
- 输入只能来自 `.data/matrix`, `.data/cache`, 或 standard 产物
- 最终输出必须收敛到 standard factor / strategy
- 必须有 `standard` skill

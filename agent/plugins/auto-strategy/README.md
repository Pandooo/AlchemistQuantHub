# Plugin: auto-strategy

> 策略研究流程总控插件（原 `auto-strategy-replicate`）。
> **入口命令**：`/auto-strategy`
> **研究终点**：`experience`（经验沉淀）；本插件不包含标准化或提交动作（需提交公共流水线维护时由用户显式调用 `/auto-aliyun:aliyun-submit`）。

## Skills 清单（5 个）

| # | Skill | 阶段 | 职责 |
|---|---|---|---|
| 1 | [spec](../../skills/strategy/spec/SKILL.md) | Phase 1 | 读报告/思路 + 经验/知识库检索 + 生成 `SPEC.md` |
| 2 | [construct](../../skills/strategy/construct/SKILL.md) | Phase 2 | 生成 `exploration/strategy.py` 并通过构建检查点 |
| 3 | [backtest](../../skills/strategy/backtest/SKILL.md) | Phase 3 | 衔接云上执行与策略回测（遵循 P13 口径），产出 `rounds/rN/` 报告 |
| 4 | [align](../../skills/strategy/align/SKILL.md) | 条件审计 | `spec-only` / `full` 偏差归因 |
| 5 | [experience](../../skills/strategy/experience/SKILL.md) | Phase 4（终点） | 沉淀成功/失败/理论经验至经验池与个人知识库 |

## 跨插件衔接

- **云上数据盘点与构建**：`auto-aliyun:aliyun-data-ops` / `auto-aliyun:aliyun-data-build`（构建规则见 `auto-data` 的 `matrix`/`pool`/`feature`）。
- **上云冒烟与正式回测**：`auto-aliyun:aliyun-cloud-run` / `auto-aliyun:aliyun-gpu-queue` + `auto-compute:dl-train`。
- **定版提交（主线外）**：由用户显式调度 `auto-aliyun:aliyun-submit`。

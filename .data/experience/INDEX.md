# 经验池 总索引 (跨 pipeline / 跨 user)

> 导航: [[MOC|← 数据总览]]

## Pipeline × User 概要

| Pipeline | User | Total | Success | Failure | Theory | Method | Last Updated |
|---|---|---|---|---|---|---|---|
| auto-factor-replicate | [[auto-factor-replicate/panyue/SUMMARY]] | 17 | 0 | 8 | 1 | 8 | 2026-06-06 |
| auto-strategy-replicate | [[auto-strategy-replicate/panyue/SUMMARY]] | 12 | 0 | 8 | 3 | 1 (方法论) | 2026-06-04 |
| auto-quant-core | [[auto-quant-core/panyue/SUMMARY]] | 1 | 0 | 0 | 0 | 0 | 2026-05-25 |
| auto-factor-physics | [[auto-factor-physics/panyue/SUMMARY]] | 3 | 1 | 1 | 1 | 0 | 2026-05-27 |

## 管线约定

| 类型 | 一级目录 | 说明 |
|---|---|---|
| 因子复现 | `auto-factor-replicate/` | 当前默认因子复现管线 |
| 因子研究扩展 | `auto-factor-*/` | 未来研究员自建因子研究范式 |
| 策略研究 | `auto-strategy*/` | 当前策略与未来策略研究管线 |
| quant_core 自迭代 | `auto-quant-core/` | 平台核心工具包改动经验 |

> **结构约定** (见 [[../../agent/skills/factor/experience/SKILL|experience SKILL]] §2.2 / §3):
> - 用户经验存放在 `{pipeline}/{user}/entries/` 与 `{pipeline}/{user}/{artifact_dir}/` 下, 由 `SUMMARY.md` 索引
> - `domain` 仅作为旧兼容别名; 事实源是 `pipeline`
> - 任意层级 .md 必须保持 wiki-link 双向连通 (INDEX ↔ SUMMARY ↔ entries/factors)

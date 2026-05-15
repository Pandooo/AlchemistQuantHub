# Plugin: auto-model (M2 D5 起步切片, beta)

> **beta 试验产品**, 接口未稳定不承诺向回兼容. 详见 `model/README.md` 与 `CLAUDE.md` "beta 试验产品" 段.
> beta 模块的任何 P0/P1 改动需额外加问号询问用户, 不自动推 forward.

## 用途

auto-model 插件 — model (因子组合层) 端到端流程编排. 详见 `commands/model.md` 流程总控.

## 结构

```
auto-model/
├── README.md          本文档
├── commands/model.md  入口指令 (流程总控)
└── marketplace.json   Claude / Codex 自动发现
```

## skill 矩阵 (实现在 agent/skills/model/)

| Phase | skill | 说明 |
|---|---|---|
| 1 | spec | SPEC.md ↔ BaseModel 字段 + D1 4 字段强对齐 |
| 2 | construct | render_default_template + validate_model FAIL/WARN |
| 3 | train | quant_core.scorer + quant_core.search SearchRunner 估超参 |
| 4 | evaluate | ModelRunner.run + peer_delta_ic_top3 (核心硬指标) |
| 5 | align | 5 类对齐 hard gate (字段 / 因子集 / 公式 / 锚点 / source factor 版本) |
| 6 | standard | research → standard + tags/metrics/MANIFEST + catalog rebuild |
| backward | experience | .data/experience/model/{theme}/ 沉淀 + 3 派生索引 |

## 与 factor / strategy 的差异

| 维度 | factor | strategy | model |
|---|---|---|---|
| 输出 | T×N 单因子值 | T×N 持仓权重 + nav | T×N 资产打分 |
| 依赖 | matrix 字段 | factor + matrix | factor (≥1) + 可选 matrix |
| 训练 | 无 | 无 | **有** (model-train skill) |
| 主评估 | IC + IR | nav + sharpe + drawdown | **peer_delta_ic_top3** |
| ops skill | 有 | 无 | 无 (用 quant_core.scorer) |

## 三步飞轮

```
spec → construct → train → evaluate ─┐
                                      ├──→ align ─→ standard ─┐
                                      ↓                        ↓
                                  experience ←─── pool 增量反馈
```

## 状态

M2 D5 起步切片:
- ✅ quant_core/model 核心骨架
- ✅ agent/skills/model 7 skill 文档
- ✅ 1 个端到端示例 (model/research/panyue/example_linear_combo)
- ⏳ ModelRunner 4 stage 中 3 stage placeholder, 待 D6 接入 FactorRunner / scorer.ic_score

## D1 业务语义边界 (已 review, 2026-05-15)

D1 4 字段 (theme / sub_logic / variable_classes / factor_structure) 已划定为
**model 域独有强约束** (`validate_model` FAIL 级 hard gate). factor 域不引入 —
factor SPEC header 仅保留一行"风格预分类" 自由填写元信息. 详见 `model/README.md`
"D1 业务语义边界" 段.

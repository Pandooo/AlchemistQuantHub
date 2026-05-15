# agent/skills/model — model 域 skill 集合 (M2 D5 起步切片, beta)

> **beta 试验产品**, 接口未稳定不承诺向回兼容. 详见 `model/README.md` 与 `CLAUDE.md` "beta 试验产品" 段.

## skill 矩阵 (与 factor / strategy 同构)

| Phase | skill | 落点 | 与 quant_core.model 对齐 |
|---|---|---|---|
| 1 | spec | `model/research/{user}/{name}/SPEC.md` | BaseModel 8 metadata + factor_dependencies + D1 4 字段 |
| 2 | construct | `model/research/{user}/{name}/exploration/model.py` | render_default_template + validate_model |
| 3 | train | `model/research/{user}/{name}/rounds/r{N}/TRAIN_REPORT.md` + 回写 hyperparameters | quant_core.search.SearchRunner + quant_core.scorer.{Linear,Tree,NN}Scorer |
| 4 | evaluate | `rounds/r{N}/EVAL_REPORT.md` | ModelRunner.run() + peer_delta_ic_top3 计算 |
| 5 | align | `ALIGN_REPORT.md` (全局 + r{N} ALIGN 双层) | SPEC ↔ model.py 字段 + 锚点对账 + source factor 版本固定 |
| 6 | standard | `model/standard/{cat}/{name}/v{N}/` | research → standard 收束; tags + metrics + MANIFEST + catalog rebuild |
| backward | experience | `.data/experience/model/{theme}/...` | peer 增量 IC 排行 / 失败案例 / 数据飞轮反馈 |

> model 域**没有** `ops` skill — 算法 catalog 由 `quant_core.scorer` 直接提供 (LinearScorer / TreeScorer / NNScorer / CombineScorer), 训练 skill 直接消费, 不再独立维护 markdown 公式库.

## 三步飞轮 (forward / align / backward)

```
spec → construct → train → evaluate ─┐
                                      ├──→ align ─→ standard ─┐
                                      ↓                        ↓
                                  experience ←─── pool 增量反馈
```

## 与 factor / strategy 域的差异

| 维度 | factor | strategy | model |
|---|---|---|---|
| 输出 | T×N 单因子值 | T×N 持仓权重 + nav | T×N 资产打分 (score) |
| 依赖 | matrix 字段 | factor + matrix | **factor (≥1)** + 可选 matrix |
| 训练 | 无 (公式参数固定) | 无 (handle_bar 函数式) | **有** (model-train skill 估计 hyperparameters) |
| 主评估 | IC + IR | nav + sharpe + drawdown | **peer_delta_ic_top3** (相对 source factors top-3 增量) |
| ops skill | 有 (公式库) | 无 | 无 (用 scorer) |

## 反模式

- ❌ 把 model 当 strategy 写选股 / 加权 / 换手控制 — model 只输出 score, weight allocation 留给 strategy
- ❌ 在 model.py 内做训练 — 训练放 model-train skill, 训完回写 hyperparameters 类属性
- ❌ 跳过 evaluate 直接 standard — peer_delta_ic_top3 是 model 入库的核心评估维度
- ❌ 在 model.py 内 import MatrixAdapter / FactorRunner 直接绕过 ModelDependency — 破坏 P0

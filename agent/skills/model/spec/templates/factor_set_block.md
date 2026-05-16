# SPEC §3 因子集 + 算法模板

> **使用**: SPEC.md §3 章节模板. 因子集表 + scorer 描述 + (可选) 组合规则公式.

```markdown
## §3 因子集 + 算法

| factor_code | version | normalize | weight (init) | rationale |
|---|---|---|---|---|
| MOM_20 | "" | rank | +0.5 | 短期动量 (21 日 ret rank) |
| VOL_60 | "" | zscore | -0.5 | 反向波动率 (60 日 std zscore) |

> **注**: `version` 字段在 research 阶段可填空字符串 (""), 入 standard 前必须锁定到 standard 库
> 具体版本号 (e.g. `v1`). scaffold_model.py 仅接受 SemVer (`vX.Y.Z` / `X.Y` / `X.Y.Z`) 或空.

- **scorer_hint**: `linear`                  ← 决定 model-train 用 LinearScorer
- **组合规则**:
  - linear: 由 LinearScorer.fit 估计每日横截面 OLS 系数, 取最新系数加权
  - manual: SPEC §3 weight 列即为最终权重 (不走 fit)
  - tree / nn: 由对应 scorer 拟合 (SPEC §3 weight 列仅作初始参考)
- **训练后回写**: `hyperparameters['weights']` 由 model-train 走 `quant_core.model.write_hyperparameters`
  AST 改写; weight 列 init 值仅用于 fit 失败 fallback / 手工 manual 模式

### §3.1 因子集组合 rationale (强制写)

> 说明为什么选这 N 个因子组合, 它们各自贡献什么维度信息, 是否有相关性预期, 是否有同源风险.

例:
- MOM_20 与 VOL_60 协方差预期为负 (高波动股票常处趋势末端)
- 期望 linear 等权能捕捉"高动量 + 低波动" 的双重溢价, 不需要 nonlinear

### §3.2 不引入的因子 (反面声明, 可选)

> 列考虑过但**不**纳入的因子 + 原因. 防止 align 阶段反复纠结.

例:
- 不引入 PB_RATIO — 与 VOL_60 高度相关 (低波股偏高估值)
```

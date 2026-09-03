### Layer 4.0a — 终态指标锚点对账

| 锚点 | 原文/SPEC 区间 | 实际 (标准产物) | 偏差 | 判定 |
|---|---|---|---|---|

### Layer 4.0b — 中间产物锚点对账 (★ 需 agent 手工填实际值)

| 锚点 | 原文值 (来源) | 实际值 | 偏差 | 判定 |
|---|---|---|---|---|
| 锚点 ID | 锚点 (验证方式) | [TODO 手工] | — | ⚠️ unmatched |
| **A1** | DTLC_RL 多头逐年超额 (vs 万得全A) (逐年 G9 vs 万得全A 超额) | [TODO 手工] | — | ⚠️ unmatched |
| **A2** | beta_TCN 与 Barra 因子相关 (corr 矩阵) | [TODO 手工] | — | ⚠️ unmatched |
| **A3** | Alpha_Transformer 与 Barra/beta_TCN 相关 (corr 矩阵) | [TODO 手工] | — | ⚠️ unmatched |
| **A4** | Theta_ResMLP 与 Barra/子空间相关 (corr 矩阵) | [TODO 手工] | — | ⚠️ unmatched |
| **A5** | 三空间互补性 (融合增益) (融合 vs 子空间 IC) | [TODO 手工] | — | ⚠️ unmatched |
| **A6** | PPO 增益方向 (RL vs Linear) | [TODO 手工] | — | ⚠️ unmatched |

> ⚠️ unmatched 锚点 = SPEC.8.3 列出但无标准 metric 对应. agent 需从 factor.py 内部中间产物或单跑 debug 脚本补全实际值, 再回填本表.
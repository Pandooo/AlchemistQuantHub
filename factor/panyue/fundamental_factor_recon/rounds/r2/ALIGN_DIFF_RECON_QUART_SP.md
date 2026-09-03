### Layer 4.0a — 终态指标锚点对账

| 锚点 | 原文/SPEC 区间 | 实际 (标准产物) | 偏差 | 判定 |
|---|---|---|---|---|

### Layer 4.0b — 中间产物锚点对账 (★ 需 agent 手工填实际值)

| 锚点 | 原文值 (来源) | 实际值 | 偏差 | 判定 |
|---|---|---|---|---|
| **A1** | 回归重构 EPTTM IC 均值 (方法论验证) (0.058) | [TODO 手工] | — | ⚠️ unmatched |
| **A2** | 回归重构 EPTTM ICIR (2.18) | [TODO 手工] | — | ⚠️ unmatched |
| **A3** | 回归重构 EPTTM IC 胜率 (73.81%) | [TODO 手工] | — | ⚠️ unmatched |
| **A4** | 传统 EPTTM IC 均值 (基线对照) (0.035) | [TODO 手工] | — | ⚠️ unmatched |
| **A5** | 单季EP ↔ PB-ROE 截面相关系数 (0.87) | [TODO 手工] | — | ⚠️ unmatched |
| **A6** | 单季EP ↔ 单季ROE 截面相关系数 (0.85) | [TODO 手工] | — | ⚠️ unmatched |
| **A7** | 回归版复合因子 ICIR (4.32) | [TODO 手工] | — | ⚠️ unmatched |
| **A8** | 回归版复合因子 IC 胜率 (91.07%) | [TODO 手工] | — | ⚠️ unmatched |
| **A9** | 回归版复合因子月均多头超额 (1.10%) | [TODO 手工] | — | ⚠️ unmatched |
| 经验文件 | 标签 (注入位置) | [TODO 手工] | — | ⚠️ unmatched |
| `cumulative_np_single_quarter_diff.md` | failure, factor_spec, financial_data, ricequant (§4.6 + §9 #8) | [TODO 手工] | — | ⚠️ unmatched |

> ⚠️ unmatched 锚点 = SPEC.8.3 列出但无标准 metric 对应. agent 需从 factor.py 内部中间产物或单跑 debug 脚本补全实际值, 再回填本表.
# R11 因子动量跟踪策略 — 三动量算子对比

> 本文档记录 r11 轮次: 在 **r10 最优口径 (MKTZ = 全市场 zscore 共识)** 下, 固定其余
> 全部参数, 只变**因子动量打分算子**, 对比三种算子对策略的影响。复用 r9 panel ·
> universe 沪深300 · 月度调仓 + W20周度/D1日度微调 · 回测 2020-01 ~ 2026-06 ·
> 费率千1.5 · T+1 close · 固定 K15 + N30 + LB12 + IC加权 + SW得分加权 + BM月缓冲。
>
> **一句话结论**: **ICSHARP (原 BLEND) 是最优算子** (W20 夏普 1.923 最高, 逐年 4/7 最优),
> 且 **ICIRSHARP (原 COMP) 显著更差** (Memmel z=-2.33, 是本研究线第一个统计显著结果)。
> 新增 **ICCALMAR (回撤感知) 在近年 2024/2025 双频最优、D1 全期夏普最高**, 是值得保留
> 的替代算子, 但 W20 上未超越 ICSHARP。

## §1 研究问题 (动量算子改名 + 新增 calmar 算子)

因子动量打分 = 每月末对每个因子算过去 LB 月的预测力, 排序选 top-K 因子。r11 对比三种打分:

| 算子 | 原名 | 语义更名缘由 |
|---|---|---|
| **ICIRSHARP** | COMP / composite | 0.4·ICIR + 0.3·EWM夏普 + 0.3·IC均值 — ICIR 与 EWM-Sharpe 复合 |
| **ICSHARP** | BLEND / blend(α=0.3) | 0.3·ICIR + 0.7·因子多空Sharpe — IC 与收益Sharpe 融合 |
| **ICCALMAR** | 新增 blend_calmar(α=0.3) | 0.3·ICIR + 0.7·因子多空**Calmar** — 把 ICSHARP 的 Sharpe 换成 Calmar |

## §2 算子定义 (精确公式)

逐因子在过去 LB=12 月窗口内:
- **ICIR** = mean(IC) / std(IC), IC = 全市场月度 rank IC (防前视 IC[t]=corr(score[t], ret[t→t+1]))。
- **因子多空收益** fret[t] = mean(top20%股 ret) − mean(bot20%股 ret), 全市场分位。
- **ICSHARP** = 0.3·ICIR + 0.7·(mean(fret)/std(fret))。
- **ICCALMAR** = 0.3·ICIR + 0.7·(mean(fret)/|MDD|), MDD = cumsum(fret) 的最大回撤。

> ⚠ 口径说明: ret_sharpe (mean/std) 与 ret_calmar (mean/|MDD|) 量级不同 (MDD≥std → calmar
> 项偏小)。但用户指定**混合比例对齐 BLEND (0.3/0.7)**, 故按字面实现。诊断确认 ICCALMAR
> 选因子与 ICSHARP/ICIRSHARP 都有实质差异 (2023-06 仅 7/15 重叠), 未退化成纯 ICIR。

## §3 网格 (3 算子 × 2 微调档, MKTZ 口径固定)

| 算子 | W20 周度 | D1 日度 |
|---|---|---|
| ICIRSHARP | R11_ICIRSHARP_SW_K15_BM_W20 | _D1 |
| ICSHARP | R11_ICSHARP_SW_K15_BM_W20 | _D1 |
| ICCALMAR | R11_ICCALMAR_SW_K15_BM_W20 | _D1 |

> R11_ICSHARP_* 配置上等同 r10 冠军 R10_MKTZ_BLEND30_* (一致性校验, 见 §6)。
> **全部 6 个策略各自独立进程跑** (消除批次上下文漂移, 见 §6 框架发现)。

## §4 对比结果 (隔离回测, 干净数据)

![三动量算子散点 (超额年化 vs 超额回撤)](results/r11_scatter.png)

**W20 周度** (超额口径):

| 动量算子 | 超额年化 | 超额回撤 | 绝对夏普 | 超额卡玛 | 换手 |
|---|---|---|---|---|---|
| ICIRSHARP (原COMP) | 30.89% | -9.13% | 1.632 | 3.38 | 85.7 |
| **ICSHARP (原BLEND)** | **38.59%** | -9.98% | **1.923** | **3.87** | 87.7 |
| ICCALMAR (新) | 35.37% | -10.64% | 1.799 | 3.33 | 85.0 |

**D1 日度**:

| 动量算子 | 超额年化 | 超额回撤 | 绝对夏普 | 超额卡玛 |
|---|---|---|---|---|
| ICIRSHARP | 29.47% | -7.91% | 1.587 | 3.72 |
| ICSHARP | 33.66% | -8.48% | 1.705 | 3.97 |
| **ICCALMAR** | **34.35%** | -9.88% | **1.784** | 3.48 |

**Memmel 日度超额夏普差检验 (W20, |z|>1.96 显著)**:
- **ICIRSHARP vs ICSHARP: z=-2.33 → 显著** (ICIRSHARP 真的更差)
- ICCALMAR vs ICSHARP: z=-1.03 (不显著)
- ICCALMAR vs ICIRSHARP: z=+0.65 (不显著)

## §5 逐年稳健性 (逐年夏普最优次数)

**W20**: ICSHARP 4/7 (2020/2021/2022/2026) · ICCALMAR 2/7 (**2024/2025**) · ICIRSHARP 1/7 (2023)。
**D1**: ICCALMAR 3/7 (**2020/2023/2025**) · ICSHARP 3/7 (2021/2024/2026) · ICIRSHARP 1/7 (2022)。

| 算子 | 稳健性读数 |
|---|---|
| **ICSHARP** | W20 最稳 (4/7), 全周期/早期主导, 是 r9/r10 冠军算子的来源 |
| **ICCALMAR** | **近年 2024/2025 双频最优** + D1 全期夏普最高 — 回撤感知算子在近期 (更样本外) regime 适应更好 |
| **ICIRSHARP** | 双频均 1/7, 一致最弱, 与 ICSHARP 差异显著 |

## §6 关键发现: 算子有效 + 框架批次 artifact

**① 这是本研究线 (r10+r11) 第一个统计显著结果** — 此前 r10 所有 universe 口径变体两两
夏普差都在噪声带内 (|z|<1.96); r11 的 **ICIRSHARP vs ICSHARP (z=-2.33) 终于显著**。说明
**动量算子的选择比 universe 口径更重要** — composite 复合打分确实劣于 blend 的 IC+收益夏普融合。

**② 框架批次上下文漂移 (重要工程发现)**: 一致性校验时发现, R11_ICSHARP 与配置完全相同的
R10_MKTZ 在不同批次跑出 1.9018 vs 1.9086 (差 ~0.5%)。逐项核证策略逻辑**字节级一致**
(选因子 0/78 月不同、月度/周度共识 top30 完全相同), 漂移纯来自 `run_backtest --jobs 1`
**同进程多策略共享 rqalpha 全局状态 + 模块级缓存未重置**。同一次调用内两配置则字节级全等。
→ **r11 全部 6 策略改为各自独立进程跑** (canonical 值), 消除该 artifact。本轮显著结论
(z=-2.33) 量级远大于 0.5% 漂移, 不受影响。

## §7 结论 + 后续

| 算子 | 定位 | 建议 |
|---|---|---|
| **ICSHARP** (blend) | **主力算子** | W20 最优且显著优于 ICIRSHARP; 保持为 96 网格默认动量算子 |
| **ICCALMAR** (新) | **样本外/低回撤候选** | 近年 2024/2025 + D1 最优; 值得纳入 96 网格作对照, 尤其回撤敏感场景 |
| **ICIRSHARP** (composite) | **淘汰候选** | 显著最弱, 96 网格可降权或剔除, 节省算力 |

**对 96 网格的算子建议**: 以 **ICSHARP 为主**, **ICCALMAR 为对照** (检验其近年优势是否在多 K/
多 universe 下持续), **ICIRSHARP 降权**。结合 r10 结论, 96 网格口径用 **全市场IC + 全市场zscore
(MKTZ) + ICSHARP/ICCALMAR 双算子**。

> r10 (universe 口径) + r11 (动量算子) 两轮澄清研究共同收敛出 96 网格的口径与算子基线:
> **全市场IC · 全市场zscore共识 · ICSHARP主/ICCALMAR对照**。

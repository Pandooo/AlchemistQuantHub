# BACKTEST_REPORT — fundamental_factor_recon r1

## §1 概览

- **因子研究**: 基本面因子的重构 (东方证券, 杨怡玲)
- **Phase A 因子数**: 13 (research_replication × 13)
- **回测区间**: 2010-01-01 ~ 2023-12-31
- **主 horizon**: 21d (辅 63d, 126d)
- **universe**: all_market
- **n_groups**: 10
- **Phase B**: skipped (无 strategy.py)

### 因子横向总览

| factor_code | origin | IC_21d | ICIR_21d | LS 年化 | Sharpe | MaxDD |
|---|---|---:|---:|---:|---:|---:|
| [RECON_QUART_EP](factors/RECON_QUART_EP/FACTOR_REPORT.md) | research_replication | +0.0918 | +3.34 | +0.387 | +1.84 | -0.315 |
| [RECON_PB_ROE](factors/RECON_PB_ROE/FACTOR_REPORT.md) | research_replication | +0.0700 | +1.99 | +0.231 | +1.50 | -0.116 |
| [RECON_DELTA_ROE](factors/RECON_DELTA_ROE/FACTOR_REPORT.md) | research_replication | +0.0598 | +2.74 | +0.184 | +1.38 | -0.263 |
| [RECON_EPTTM_ZSCORE](factors/RECON_EPTTM_ZSCORE/FACTOR_REPORT.md) | research_replication | +0.0595 | +2.48 | +0.304 | +2.32 | -0.146 |
| [RECON_EPTTM](factors/RECON_EPTTM/FACTOR_REPORT.md) | research_replication | +0.0575 | +2.10 | +0.174 | +1.02 | -0.448 |
| [RECON_QUART_NP_YOY](factors/RECON_QUART_NP_YOY/FACTOR_REPORT.md) | research_replication | +0.0572 | +2.06 | +0.150 | +0.87 | -0.331 |
| [RECON_BP](factors/RECON_BP/FACTOR_REPORT.md) | research_replication | +0.0570 | +1.51 | +0.238 | +1.38 | -0.235 |
| [RECON_QUART_SP](factors/RECON_QUART_SP/FACTOR_REPORT.md) | research_replication | +0.0503 | +1.44 | +0.332 | +2.08 | -0.148 |
| [RECON_QUART_CFP](factors/RECON_QUART_CFP/FACTOR_REPORT.md) | research_replication | +0.0384 | +1.95 | +0.181 | +1.47 | -0.129 |
| [RECON_CASH_VAL](factors/RECON_CASH_VAL/FACTOR_REPORT.md) | research_replication | +0.0385 | +1.34 | +0.234 | +1.57 | -0.187 |
| [RECON_QUART_ROE](factors/RECON_QUART_ROE/FACTOR_REPORT.md) | research_replication | +0.0377 | +1.19 | +0.168 | +0.91 | -0.396 |
| [RECON_CON_EP](factors/RECON_CON_EP/FACTOR_REPORT.md) | research_replication | +0.0344 | +1.44 | +0.111 | +0.73 | -0.188 |
| [RECON_DIV_YIELD_TTM](factors/RECON_DIV_YIELD_TTM/FACTOR_REPORT.md) | research_replication | +0.0311 | +1.23 | +0.195 | +1.64 | -0.121 |

---

## §2 因子核心结果

### §2.1 IC 方向检查

13/13 因子 IC 方向与 SPEC 预期一致 (全部正值)。

**修复记录**: RECON_PB_ROE 初次回测 IC=-0.070 (方向反转), 诊断为 SPEC §4.4 公式方向错误 (`rank(-BP) - rank(ROE)` 应为 `rank(ROE) - rank(-BP)`), 修复后 IC=+0.070, 与 SPEC 预期 +0.076 偏差仅 8%.

### §2.2 IC 量级对照 (SPEC §8.2 锚点)

| factor_code | IC 实测 | IC 预期 | 偏差 | ICIR 实测 | ICIR 预期 | 偏差 | 判定 |
|---|---:|---:|---:|---:|---:|---:|---|
| RECON_QUART_EP | +0.092 | 0.069 | +33% | +3.34 | 4.39 | -24% | ⬆️ IC above |
| RECON_QUART_NP_YOY | +0.057 | 0.055 | +4% | +2.06 | 3.21 | -36% | ✅ within |
| RECON_EPTTM | +0.057 | 0.055 | +5% | +2.10 | 2.81 | -25% | ✅ within |
| RECON_QUART_SP | +0.050 | 0.041 | +23% | +1.44 | 1.45 | -1% | ⬆️ IC above |
| RECON_QUART_CFP | +0.038 | 0.027 | +42% | +1.95 | 2.98 | -35% | ⬆️ IC above |
| RECON_BP | +0.057 | 0.045 | +27% | +1.51 | 1.40 | +8% | ⬆️ IC above |
| RECON_CASH_VAL | +0.039 | 0.036 | +7% | +1.34 | 1.77 | -24% | ✅ within |
| RECON_DIV_YIELD_TTM | +0.031 | 0.042 | -26% | +1.23 | 2.71 | -55% | ⬇️ IC below |
| RECON_CON_EP | +0.034 | 0.051 | -33% | +1.44 | 2.67 | -46% | ⬇️ IC below |
| RECON_QUART_ROE | +0.038 | 0.046 | -18% | +1.19 | 2.16 | -45% | ✅ within |
| RECON_DELTA_ROE | +0.060 | 0.049 | +22% | +2.74 | 3.61 | -24% | ⬆️ IC above |
| RECON_EPTTM_ZSCORE | +0.059 | 0.070 | -15% | +2.48 | 3.63 | -32% | ✅ within |
| RECON_PB_ROE | +0.070 | 0.076 | -8% | +1.99 | 3.70 | -46% | ✅ within |

**IC 偏差分布**: ✅ within (±20%) = 6/13, ⬆️ above = 5/13, ⬇️ below = 2/13, ❌ flag = 0/13

**模式观察**:
- IC 实测普遍高于或接近原文, 5 个因子 IC 偏高 (主要是估值类)
- ICIR 实测**系统性偏低** — 13 个因子中 11 个 ICIR 低于原文, 偏差中位数约 -30%
- 原因初判: 数据源差异 (gild/gogoal vs Wind) + 回测区间完全一致但样本池 (全市场 vs 原文可能有流动性筛选) 差异导致 IC 波动率偏大

### §2.3 LS 收益检查

13/13 因子多空年化收益均为正值, LS 门控全通过。

### §2.4 覆盖率检查

13/13 因子覆盖率 100%, 远高于 30% 阈值。

---

## §3 原文锚点对比 (research_replication)

### 终态锚点 (§2.2 已列)

- IC 方向: 13/13 ✅
- IC 量级 within: 6/13 (46%), 无方向反转
- ICIR 系统性偏低, 待 align(full) 归因

### 中间锚点 (SPEC §8.3, A1-A9)

中间锚点含截面相关系数、复合因子指标等, 无法直接从单因子 factor_quick_check.json 提取, 需在 align(full) 阶段手工对账。

---

## §4 下一步

- **IC 方向全通, 覆盖率充足, LS 全正** — 具备进入 align(full) 条件
- **ICIR 系统性偏低 + 部分 IC 偏差超 20%** — 需 align(full) 做四类归因 (DATA_CONSUME / FACTOR_SPEC / CALC_LOGIC / EXEC_CONSTRAINT)
- **关注重点**: RECON_CON_EP (IC -33%) 和 RECON_DIV_YIELD_TTM (IC -26%) 偏低, 可能与数据源口径差异有关 (一致预期数据 gogoal vs Wind, TTM 分红手工构建 vs 原生数据)
- **推荐路由**: `/auto-factor:align --mode full`

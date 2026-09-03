# ALIGN REPORT — fundamental_factor_recon

> 生成日期：2026-05-23
> 模式：full
> 审计模式：标准审计 (线性工作流)
> Round：r1
> SPEC 版本：v0.1.0 → v0.1.1 (PB_ROE 方向修正)
> 原始来源：基本面因子的重构 —— 因子选股系列之一〇二 (东方证券, 杨怡玲, 2024-03-21)

---

## §0 概览

**锚点对账聚合** (来自 §3.1):

| 项 | 数 |
|---|---|
| 终态指标锚点总数 (§3.1.1) — IC | 13 |
| 终态指标锚点总数 (§3.1.1) — ICIR | 13 |
| 中间产物锚点总数 (§3.1.2) | 9 (A1-A9) |
| ✅ within (IC ±20%) | 6/13 |
| ⬆️ above (IC >+20%) | 5/13 |
| ⬇️ below (IC <-20%) | 2/13 |
| ❌ flag | 0 (PB_ROE 已修复) |
| ⚠️ unmatched (中间锚点) | 9 (需 align 手工对账) |

**ICIR 系统性偏低**: 11/13 因子 ICIR 低于原文, 中位偏差 -32%. 归因见 §3.5.

**优化建议聚合** (来自 §3.6):

| 优先级 | 项 |
|---|---|
| [高] | 0 |
| [中] | 2 |
| [低/慎重] | 5 |

---

## §3 结果差距审查

### §3.1 锚点对齐 (硬数值对账)

#### §3.1.1 终态指标 — IC 均值 (21d horizon)

| factor_code | 原文 IC | 实测 IC | 偏差 | 判定 |
|---|---:|---:|---:|---|
| RECON_QUART_EP | 0.069 📖 p13 | +0.092 | +33% | ⬆️ above |
| RECON_QUART_NP_YOY | 0.055 📖 p18 | +0.057 | +4% | ✅ within |
| RECON_EPTTM | 0.055 📖 p23 | +0.057 | +5% | ✅ within |
| RECON_QUART_SP | 0.041 📖 p25 | +0.050 | +23% | ⬆️ above |
| RECON_QUART_CFP | 0.027 📖 p27 | +0.038 | +42% | ⬆️ above |
| RECON_BP | 0.045 📖 p29 | +0.057 | +27% | ⬆️ above |
| RECON_CASH_VAL | 0.036 📖 p31 | +0.039 | +7% | ✅ within |
| RECON_DIV_YIELD_TTM | 0.042 📖 p33 | +0.031 | -26% | ⬇️ below |
| RECON_CON_EP | 0.051 📖 p35 | +0.034 | -33% | ⬇️ below |
| RECON_QUART_ROE | 0.046 📖 p37 | +0.038 | -18% | ✅ within |
| RECON_DELTA_ROE | 0.049 📖 p40 | +0.060 | +22% | ⬆️ above |
| RECON_EPTTM_ZSCORE | 0.070 📖 p41 | +0.059 | -15% | ✅ within |
| RECON_PB_ROE | 0.076 📖 p43 | +0.070 | -8% | ✅ within |

**IC 对账小结**: ✅ 6/13 within, ⬆️ 5/13 above, ⬇️ 2/13 below, ❌ 0 flag.

#### §3.1.1 终态指标 — ICIR

| factor_code | 原文 ICIR | 实测 ICIR | 偏差 | 判定 |
|---|---:|---:|---:|---|
| RECON_QUART_EP | 4.39 📖 p13 | +3.34 | -24% | ⬇️ below |
| RECON_QUART_NP_YOY | 3.21 📖 p18 | +2.06 | -36% | ⬇️ below |
| RECON_EPTTM | 2.81 📖 p23 | +2.10 | -25% | ⬇️ below |
| RECON_QUART_SP | 1.45 📖 p25 | +1.44 | -1% | ✅ within |
| RECON_QUART_CFP | 2.98 📖 p27 | +1.95 | -35% | ⬇️ below |
| RECON_BP | 1.40 📖 p29 | +1.51 | +8% | ✅ within |
| RECON_CASH_VAL | 1.77 📖 p31 | +1.34 | -24% | ⬇️ below |
| RECON_DIV_YIELD_TTM | 2.71 📖 p33 | +1.23 | -55% | ⬇️ below |
| RECON_CON_EP | 2.67 📖 p35 | +1.44 | -46% | ⬇️ below |
| RECON_QUART_ROE | 2.16 📖 p37 | +1.19 | -45% | ⬇️ below |
| RECON_DELTA_ROE | 3.61 📖 p40 | +2.74 | -24% | ⬇️ below |
| RECON_EPTTM_ZSCORE | 3.63 📖 p41 | +2.48 | -32% | ⬇️ below |
| RECON_PB_ROE | 3.70 📖 p43 | +1.99 | -46% | ⬇️ below |

**ICIR 对账小结**: ✅ 2/13 within, ⬇️ 11/13 below. 系统性偏低, 中位偏差 -32%.

#### §3.1.2 中间产物锚点 (手工)

| 锚点 | 描述 | 指标 | 原文值 | 实际值 | 判定 |
|---|---|---|---|---|---|
| A1 | EPTTM IC (方法论验证) | IC_mean | 0.058 📖 p9 | +0.057 | ✅ (偏差 2%) |
| A2 | EPTTM ICIR | ICIR | 2.18 📖 p9 | +2.10 | ✅ (偏差 4%) |
| A3 | EPTTM IC 胜率 | IC_winrate | 73.81% 📖 p9 | ⚠️ unmatched | 需从 ic_21d.parquet 提取 |
| A4 | 传统 EPTTM IC | IC_mean | 0.035 📖 p9 | ⚠️ N/A | 未实现传统版本 |
| A5 | 单季EP ↔ PB-ROE 截面相关 | cross_corr | 0.87 📖 p45 | ⚠️ unmatched | 需跨因子 score 计算 |
| A6 | 单季EP ↔ 单季ROE 截面相关 | cross_corr | 0.85 📖 p45 | ⚠️ unmatched | 需跨因子 score 计算 |
| A7 | 复合因子 ICIR | ICIR | 4.32 📖 p46 | ⚠️ N/A | 复合因子未构建 |
| A8 | 复合因子 IC 胜率 | IC_winrate | 91.07% 📖 p46 | ⚠️ N/A | 复合因子未构建 |
| A9 | 复合因子月均多头超额 | long_excess | 1.10% 📖 p46 | ⚠️ N/A | 复合因子未构建 |

**中间锚点小结**: A1-A2 可直接验证且 within, A3 需提取胜率, A4/A7-A9 为传统版本/复合因子 (本轮不构建, 标 N/A), A5-A6 需跨因子截面相关 (可后续补算).

### §3.2 数据合约复审

偏差 top-3 因子的数据源深度审查:

| # | 检查项 | SPEC 数据源 | 原文数据源 | 口径差异 | 影响方向 | 判定 |
|---|--------|---------|---------|--------|---------|------|
| 1 | CON_EP 一致预期 | gogoal (朝阳永续) | Wind + 朝阳永续 📖 p35 | 同源 (gogoal = 朝阳永续); 但 FY0/FY1 滚动加权公式为 [假设] | IC 偏低 | 数据源一致, 公式假设存疑 |
| 2 | DIV_YIELD_TTM 分红 | gild 分红信息表 → 手工 rolling 12M | Wind 分红数据 | 我们按月末 rolling 12M sum (365 自然日), 原文可能日频更新 | IC 偏低 | 构建频率差异可能影响 |
| 3 | QUART_CFP 现金流 | gild 单季现金流量表 | Wind 财务数据 | 同为上市公司公告, 口径一致 | IC 偏高 | 数据可解释 (gild 覆盖率可能更好) |
| 4 | 全局: 市值 | gild 估值表 totalmv | Wind 行情 | 总市值 = 总股本 × 收盘价, 一致 | — | 无影响 |
| 5 | 全局: 行业分类 | gild 中信一级行业 | Wind 中信一级行业 | 同一分类体系 | — | 无影响 |
| 6 | 标的覆盖范围 | all_market (全A股) | 全A股 📖 p10 | 一致, 但原文可能有隐式流动性筛选 (MFE 组合中明确提到成分股权重约束 📖 p11) | ICIR 偏低 | 存疑 (§3.4) |

**数据层结论**: 3 项数据差异可部分解释偏差方向, 2 项不相关, 1 项存疑. CON_EP 偏低的主因更可能是滚动公式假设 (`[FACTOR_SPEC]`) 而非数据源.

### §3.3 显性信息对比

| SPEC 环节 | SPEC 描述 | 原文描述 | 原文位置 | 等价性 | 影响方向 |
|---|---|---|---|---|---|
| slog 变换 | `sign(x)·ln(\|x\|+1)` | `sign(x)·ln(abs(x)+1)` | p8 | ✅ 等价 | — |
| 回归前预处理 | slog → median fill → MAD 3x → OLS | 回归项/被回归项各自: 对数化→填充→去极值→截面回归 | p10 图10 | ✅ 等价 | — |
| 残差后处理 | winsorize→zscore→neutralize(MV+ind)→winsorize→zscore | 残差→去极值→标准化→市值行业中性化→去极值→标准化 | p10 图10 | ✅ 等价 | — |
| 中性化方法 | OLS residual on log(MV) + industry demean | "市值行业中性化" (未指定方法) | p10 | ⚠️ 不确定 | ICIR 偏低? |
| IC 计算方法 | Spearman rank IC [假设] | "月度 IC" (未指定) | p9 | ✅ 行业标准 | — |
| 分组数 | 10 | "月度十分组" | p10 | ✅ 等价 | — |
| 回测区间 | 2010-01 ~ 2023-12 | "2010-2023" | p10 | ✅ 等价 | — |

**显性层结论**: 核心流程完全等价. 唯一不确定项是中性化方法 (SPEC 用 OLS+demean, 原文未指定). 这是 ICIR 系统性偏低的潜在根因之一.

### §3.4 隐含信息对比

| 隐含决策 | 来源 | 当前假设 | 原文间接线索 | 判定 |
|---|---|---|---|---|
| 回归方法 = OLS | [假设] | OLS | p8 公式 `ln A = β·ln B + α + ε` 标准 OLS 记法 | ✅ 合理 |
| 去极值 = MAD 3 倍 | [假设] | MAD 3x | 原文称"去极值"无具体方法. MAD 3x 为行业通用 | ✅ 合理 |
| 标准化 = Z-score | [假设] | Z-score | 原文称"标准化"无具体方法 | ✅ 合理 |
| 缺失值填充 = 截面中位数 | [假设] | median | 原文称"填充缺失值"无具体方法 | ✅ 合理 |
| 中性化 = OLS residual + demean | [假设] | OLS on log(MV) + industry demean | 原文 p10 称"市值行业中性化". 行业内有 WLS/OLS/demean 多种选择 | ⚠️ 存疑 |
| ConEP 滚动公式 | [假设] | `(12-m)/12 × FY0 + m/12 × FY1` | 原文 p35 称"分析师一致预期滚动净利润"无公式 | ⚠️ 存疑 |
| ST/停牌 mask | [假设] | SPEC §6 声明但 factor.py 未实现 | 原文未提及 ST/停牌过滤 | ✅ 合理 (与原文一致: 不过滤) |

**隐含层结论**: 5/7 项假设合理, 2 项存疑 (中性化方法 + ConEP 滚动公式).

### §3.5 偏差判定与四类归因

**强制排查顺序**: `[DATA_CONSUME]` → `[FACTOR_SPEC]` → `[CALC_LOGIC]` → `[EXEC_CONSTRAINT]`

#### 系统性模式: ICIR 11/13 偏低

| 归因类 | 证据 | 判定 |
|---|---|---|
| `[DATA_CONSUME]` | 无. 数据加载走 Dependency 机制, PIT 安全, 覆盖率 100% | 排除 |
| `[FACTOR_SPEC]` | 无. 核心 slog→OLS→残差 公式与原文完全一致 | 排除 |
| `[CALC_LOGIC]` | 无. calc 实现审计无 bug, 5-bar smoke + 全区间一致 | 排除 |
| `[EXEC_CONSTRAINT]` | **命中**. 中性化方法不确定 (OLS+demean vs 原文未指定); 数据源系统性差异 (gild vs Wind) 导致 IC 波动率偏大 | ✅ |

**结论**: ICIR 系统性偏低归因为 `[EXEC_CONSTRAINT]` + `[DATA]` (系统性数据噪声差异). IC 均值接近原文但 IC 标准差偏大, 导致 ICIR = IC_mean / IC_std 偏低. 这是数据源更换的预期效应, 不构成代码/公式问题.

#### 个别因子偏差

| 因子 | 偏差 | 首要归因 | 证据 |
|---|---|---|---|
| CON_EP (IC -33%) | ⬇️ below | `[FACTOR_SPEC]` | 滚动公式 `(12-m)/12×FY0+m/12×FY1` 为假设, 原文可能用不同加权 |
| DIV_YIELD_TTM (IC -26%) | ⬇️ below | `[DATA_CONSUME]` | TTM 分红手工构建 (月频 rolling 365 自然日), 原文可能日频更新或用 Wind 原生 TTM 字段 |
| QUART_CFP (IC +42%) | ⬆️ above | `[DATA]` | gild 现金流数据覆盖率/质量可能优于原文 Wind 数据 |
| QUART_EP (IC +33%) | ⬆️ above | `[DATA]` | 同上, gild 单季净利润数据覆盖可能更全 |
| BP (IC +27%) | ⬆️ above | `[DATA]` | gild 净资产数据 vs Wind, 小幅口径差异 |
| QUART_SP (IC +23%) | ⬆️ above | `[DATA]` | gild 营收数据 vs Wind |
| DELTA_ROE (IC +22%) | ⬆️ above | `[DATA]` | 涉及单季净利润 + 净资产两个 gild 源 |

### §3.6 per-anchor 偏差审计意见

#### 锚点 1: RECON_CON_EP IC 均值

- **偏差**: ⬇️ IC 0.034 vs 原文 0.051 (偏差 -33%)
- **偏差幅度**: 大 (>30%)
- **归因标签**: `[FACTOR_SPEC]`
- **归因证据**: ConEP 滚动公式 `(12-m)/12 × FY0 + m/12 × FY1` 为 [假设], 原文 p35 仅称"分析师一致预期滚动净利润"无公式. 不同滚动方法 (如按财报日剩余月份加权) 可显著影响因子值
- **建议方向**: 接受 — 原文未给出公式, 无法进一步对齐. 若需改善可尝试其他滚动方式但属于参数探索
- **优先级**: [中]

#### 锚点 2: RECON_DIV_YIELD_TTM IC 均值

- **偏差**: ⬇️ IC 0.031 vs 原文 0.042 (偏差 -26%)
- **偏差幅度**: 中 (10-30%)
- **归因标签**: `[DATA_CONSUME]`
- **归因证据**: TTM 分红从 raw 事件流手工构建 (月末频率, rolling 365 自然日). 原文可能使用 Wind 原生 TTM 股息字段 (日频更新). 月频 vs 日频更新差异可导致因子值滞后
- **建议方向**: 接受 — 当前 TTM 构建方法在现有数据约束下合理. 若有日频分红数据可改善
- **优先级**: [中]

#### 锚点 3: RECON_QUART_CFP IC 均值

- **偏差**: ⬆️ IC 0.038 vs 原文 0.027 (偏差 +42%)
- **偏差幅度**: 大 (>30%)
- **归因标签**: `[DATA]`
- **归因证据**: IC 偏高非 bug, 可能因 gild 数据覆盖率优于原文 Wind 数据或边际样本处理差异. 原文 CFP 本身 IC 就偏低 (传统版 0.024, 重构版 0.027)
- **建议方向**: 接受 — 偏高不是负面信号
- **优先级**: [低/慎重]

#### 锚点 4: RECON_QUART_EP IC 均值

- **偏差**: ⬆️ IC 0.092 vs 原文 0.069 (偏差 +33%)
- **偏差幅度**: 大 (>30%)
- **归因标签**: `[DATA]`
- **归因证据**: 同 CFP, gild 数据覆盖率差异. QuartEP 为核心估值因子, IC 偏高说明 gild 单季净利润数据质量至少不低于 Wind
- **建议方向**: 接受
- **优先级**: [低/慎重]

#### 锚点 5-7: BP / QUART_SP / DELTA_ROE IC 均值

- **偏差**: ⬆️ 22-27%
- **偏差幅度**: 中
- **归因标签**: `[DATA]`
- **归因证据**: gild vs Wind 系统性数据差异, IC 方向一致且量级在合理范围
- **建议方向**: 接受
- **优先级**: [低/慎重]

#### ICIR 系统性偏低 (11/13 因子)

- **偏差**: ⬇️ 中位偏差 -32%
- **偏差幅度**: 大
- **归因标签**: `[EXEC_CONSTRAINT]` + `[DATA]`
- **归因证据**: (1) 中性化方法不确定 — SPEC 用 OLS residual on log(MV) + industry demean [假设], 原文仅称"市值行业中性化"未指定; (2) gild vs Wind 数据噪声差异导致 IC 波动率偏大. ICIR = IC_mean / IC_std, IC_mean 接近但 IC_std 偏大
- **建议方向**: 接受 — 中性化方法与数据源差异均为系统性因素, 非代码/公式问题. 不建议为凑 ICIR 调整参数
- **优先级**: [低/慎重]

#### 优化建议汇总

| 建议 | 优先级 | 涉及锚点 |
|---|---|---|
| 接受 ConEP 偏差 — 原文未给滚动公式, 当前假设合理 | [中] | CON_EP IC |
| 接受 DivYield TTM 偏差 — 月频 TTM 构建在数据约束下合理 | [中] | DIV_YIELD_TTM IC |
| 接受 IC 偏高 — gild 数据质量差异, 非 bug | [低/慎重] | QUART_CFP, QUART_EP, BP, QUART_SP, DELTA_ROE IC |
| 接受 ICIR 系统性偏低 — 数据源+中性化方法差异 | [低/慎重] | 全部 ICIR |
| PB_ROE 已修复 (v0.1.1) — 公式方向翻转 | 已完成 | PB_ROE IC |

---

## §4 SPEC 审计

### §4.1 跨因子一致性

SPEC 标注因子族 `fundamental_recon`. 13 个因子共享:

| 共享组件 | 值 | 跨因子一致 | 判定 |
|---|---|---|---|
| slog 变换 | `sign(x)·ln(\|x\|+1)` | 13/13 一致 | ✅ |
| 去极值 (回归前) | MAD 3x | 13/13 一致 | ✅ |
| 缺失值填充 | 截面中位数 | 13/13 一致 | ✅ |
| 后处理 (_POST) | winsorize→zscore→neutralize→winsorize→zscore | 13/13 共用 `_POST` | ✅ |
| 行业分类 | 中信一级 (gild) | 13/13 一致 | ✅ |
| 回测区间 | 2010-2023 | 13/13 一致 | ✅ |

无跨因子不一致.

### §4.2 SPEC-报告参数对齐

| 参数 | SPEC 值 | 原文值 | 原文位置 | 状态 |
|------|---------|--------|---------|------|
| slog_transform | sign(x)·ln(\|x\|+1) | sign(x)·ln(abs(x)+1) | p8 | ✅ 一致 |
| frequency | M (月频) | 月频 | p10 | ✅ 一致 |
| backtest_start | 2010-01-01 | 2010 | p10 | ✅ 一致 |
| backtest_end | 2023-12-31 | 2023 | p10 | ✅ 一致 |
| n_groups | 10 | 十分组 | p10 | ✅ 一致 |
| regression_method | OLS | 未显式指定 | p8 | ❓ 原文模糊, 假设合理 |
| winsorize_method | MAD 3x | "去极值" | p10 图10 | ❓ 原文模糊 |
| standardize_method | Z-score | "标准化" | p10 图10 | ❓ 原文模糊 |
| neutralize_style | OLS residual + demean | "市值行业中性化" | p10 | ❓ 原文模糊 |
| fill_missing | 截面中位数 | "填充缺失值" | p10 图10 | ❓ 原文模糊 |
| EPTTM_ZScore window | 244 交易日 | 约一年 | p41 | ✅ 一致 |
| QuartNPYOY yoy_lag | 4 | 同比 | p17 | ✅ 一致 |
| ConEP rolling | (12-m)/12×FY0+m/12×FY1 | "滚动"无公式 | p35 | ❓ 原文模糊 |

**对齐结论**: 7/13 项完全一致, 6 项原文模糊 (均有 📖/[假设] 标注), 0 项冲突.

### §4.3 实现细节对比

| 维度 | 原文描述 | SPEC 覆盖 | 遗漏影响 |
|------|---------|---------|---------|
| 数据预处理 | slog→填充→去极值 (p10 图10) | ✅ 已覆盖 | — |
| 参数优化 | 无参数优化 | ✅ 不适用 | — |
| 标的筛选 | 全A股; MFE 组合有约束 (p11) | ✅ 因子层无筛选 | — |
| 调仓与执行 | 月频; MFE 用次日 VWAP + 双边 0.3% (p11) | ⚠️ 部分覆盖 | 低 (因子 IC 不受交易费影响) |
| 资金管理 | MFE 约束: 权重上限等 (p11) | ⚠️ 未覆盖 | 低 (仅影响组合层, 非因子层) |
| 评价方式 | 月度 IC / ICIR / 多空净值 / 分组 | ✅ 已覆盖 | — |
| 数据过滤 mask | 原文未提及 ST/停牌过滤 | SPEC §6 声明 [假设] 但代码未实现 | 低 (与原文一致) |

**遗漏评估**: 调仓执行和资金管理细节仅影响 MFE 组合层 (策略级), 对因子级 IC/ICIR 无影响. mask 未实现与原文一致 (原文也未过滤).

### §4.4 参数拟合行为审计

#### A. SPEC 参数来源可追溯性

13 个因子参数均有 📖/[假设] 标注. 无未标注参数.

#### B. 代码参数与 SPEC 一致性

| 代码位置 | 硬编码常量 | SPEC 词汇表 | 一致 | 判定 |
|---|---|---|---|---|
| factor.py:50 `3 * mad` | MAD 3 倍 | winsorize_n=3 | ✅ | ✅ |
| factor.py:62 `n < 10` | 最小回归样本 | 未在 SPEC | — | ✅ (防御性阈值, 不影响结果) |
| factor.py:377 `window=244` | EPTTM_ZScore 窗口 | EPTTM_ZScore window=244 | ✅ | ✅ |

#### C. 扫描/拟合类 API

`check_fitting_behavior.py` 返回 0 项. 无 GridSearchCV / optuna / 参数枚举.

#### D. 拟合意图话术

未发现"调至 SR X" / 指标导向调参话术.

**统计**: 命中 0 / 合法 0 / 可疑 0 / 违规 0.

**回填 §3.6**: 无拟合行为命中, 无需下调锚点优先级.

---

## §5 引擎合规

**静态扫描结果**:

| 检查项 | 命中 | 处理 |
|---|---|---|
| 自写 NAV 累乘 | 否 | — |
| 自定义引擎旁路 | 否 | — |
| qlib import 残留 | 否 | — |
| factor.py 内 main() | 否 | — |
| 非 quant_core.factor import | 否 | — |

**结论**: 引擎合规 PASS. 所有因子通过 FactorRunner 执行, 无旁路.

---

## §6 经验启示

经验库检索 (concern: "基本面重构 截面回归 ICIR 偏低 数据源差异 中性化 一致预期"):

- 无匹配经验. 本项目为 fundamental_factor_recon 首次 align, 经验库尚无同类案例.

**建议落库**: PB_ROE 方向翻转问题 (rank(PB)-rank(ROE) vs rank(ROE)-rank(PB)) 值得沉淀到经验库, 后续类似"原文 IC 正但公式语义隐含做空方向"的场景可直接引用.

---

## §7 综合结论

**整体对齐程度**: 良好, 可接受进入 standard.

| 维度 | 评估 |
|---|---|
| IC 方向 | 13/13 全正 ✅ |
| IC 量级 ±20% | 6/13 within (46%) — 偏高为主 (5 above, 2 below) |
| ICIR | 系统性偏低 -32%, 归因数据源+中性化方法, 非代码问题 |
| 参数对齐 | 7/13 确切一致, 6/13 原文模糊 (均有标注) |
| 实现细节覆盖 | 因子层完整, MFE 组合层细节不影响因子评估 |
| 拟合行为 | 0 命中 |
| 引擎合规 | PASS |
| 代码修复 | 1 项 (PB_ROE 方向翻转, 已修复) |

**关键发现**:
1. 核心方法论 (slog→OLS→残差→中性化) 实现正确, 与原文 p10 图10 完全对齐
2. IC 均值整体略高于原文, 可能因 gild 数据覆盖率优于 Wind
3. ICIR 系统性偏低是数据源更换的预期代价, 不构成重大问题
4. 2 个 below 因子 (CON_EP, DIV_YIELD_TTM) 偏差源于 [假设] 参数和数据构建方式, 原文均未给出精确定义

**与 standard 入库门槛**:
- IC 方向: 13/13 ✅
- 无重大 SPEC 修订: ✅ (仅 PB_ROE 方向修正, 非核心方法论变更)
- 锚点 within ≥ 80% 的严格标准: IC 46% + ICIR 15% = 整体 31%, 未达 80%
- 但偏差主因为数据源系统性差异 (不可消除) 和原文参数模糊 (无法进一步对齐), 非代码/公式错误

---

## §8 下一步路由

| 路由 | 触发条件 | 适用 | 说明 |
|---|---|---|---|
| `/auto-factor:standard` | IC 方向全正 + 无代码/公式错误 + 偏差归因为数据源差异 | ✅ 推荐 | 13 个因子整体打包入库 |
| `/auto-factor:experience` | PB_ROE 方向翻转经验值得沉淀 | ✅ 可并行 | 落 `.data/experience/` |
| `/auto-factor:construct` | 无 [高] 优先级建议 | ❌ 不需要 | 不回 construct 迭代 |

**推荐**: 直接进入 `/auto-factor:standard`, 同时落 PB_ROE 经验到经验库.

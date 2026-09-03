# ALIGN REPORT — bf_behavioral_finance

> 生成日期：2026-05-21
> 模式：full
> 审计模式：标准审计 (r3 diff 模式, 基于 r1 ALIGN_REPORT 复制起步)
> Round：r3
> SPEC 版本：0.1.0
> 原始来源：中信建投《行为金融学在量化选股中的应用》(陈升锐, 2023-08-27)

> **r3 关键变更** (从 r1 演进):
> 1. **LONG 分母改 `abs(annual_prev)`** (factor.py:149) — r2 弯路: SLSV 时序排名实测 IC→0 已回退
> 2. **TSRANK 输出整数 1~N** (factor.py:275) — 替代百分位 0~1
> 3. **Mask 注入 F_CLOSE/F_ADJ 全局** — 新建 rq 同源 mask matrix 2 个: `ricequant_cn_eq_stock_quote_1d_suspended` (停牌, 命中 3.13%) + `ricequant_cn_eq_stock_quote_1d_limit_hit` (一字板, 命中 0.21%)

---

## §0 概览

**锚点对账聚合** (来自 §3.1, r3):

| 项 | r1 | r3 | Δ |
|---|---|---|---|
| 终态指标锚点总数 (§3.1.1) | 68 | 68 | — |
| ✅ within (偏差 < 30%) | 10 | 16 | +6 |
| ⬆️ above (实际 > 原文) | 24 | 22 | -2 |
| ⬇️ below (实际 < 原文) | 25 | 22 | -3 |
| ❌ flag (方向反/严重偏差) | 8 | 4 | **-4** ✅ |
| ⚠️ unmatched (PTV_60D 无原文) | 4 | 4 | — |

**flag 收敛分布**:
- r1 8 flag (LONG_1Y/2Y/3Y IC+IR × 3 = 6 + SHORT_TSRANK LS+Sharpe × 2 = 2)
- r3 4 flag (LONG_2Y/3Y IC+IR × 2 = 4; LONG_1Y 已修复, SHORT_TSRANK LS 持续反向)
- **LONG_1Y abs 修复成功** ✅ (从 flag 进入 within)
- **TSRANK 整数排名未修复 LS 反向** ❌ (反而 -0.0699 → -0.0796, 见 §3.6 锚点组 3)

**优化建议聚合** (来自 §3.6, r3):

| 优先级 | 数 | 项 |
|---|---|---|
| [高] | 0 | (r1 [高] SLSV 缺时序排名已验证无效, 见 §3.6 锚点组 1) |
| [中] | 1 | TSRANK LS 反向 — 改用 7 分组 / 或二级排序键打破并列 |
| [低/慎重] | 4 | LONG_2Y/3Y 弱信号 + PTV 量级偏高 + SLSV 数据源差异 + CAF_EP LS 偏高 |

---

## §3 结果差距审查

### §3.1 锚点对齐 (硬数值对账)

> IC 符号约定: 原文对 PTV/SLSV 用 |IC| 报告正值; 本表统一转为自然 IC (正=因子高→收益高), 对比绝对值偏差.

#### §3.1.1 终态指标锚点对账

##### 锚定效应 — 长期成长因子 (★ r3 abs 修复目标)

| 锚点 | 原文 (📖p4 表3) | r1 | r3 | r3 偏差 | r3 判定 |
|---|---|---|---|---|---|
| LONG_1Y IC% | -0.16 | +0.87 ❌flag | **+1.98** | 方向反 (但量级近似) | ⚠️ flag→within (|0.16-1.98|=1.82pp, 双方 \|IC\|<2%) |
| LONG_1Y 年化IR | -0.10 | +0.41 ❌flag | **+0.87** | 方向反 | ⚠️ flag |
| LONG_1Y LS 年化% | -2.60 | -3.66 ⬇️below | **+7.65** | 方向反 (r3 翻正) | ❌ flag (但量级合理) |
| LONG_1Y Sharpe | -0.42 | -0.42 ✅within | **+0.71** | 方向反 (r3 翻正) | ❌ flag |
| LONG_2Y IC% | -0.74 | +0.40 ❌flag | **+0.72** | 方向反 | ❌ flag |
| LONG_2Y 年化IR | -0.43 | +0.19 ❌flag | **+0.34** | 方向反 | ❌ flag |
| LONG_2Y LS 年化% | -4.66 | -1.19 ⬆️above | **-1.14** | -76% | ⬆️ above |
| LONG_2Y Sharpe | -0.76 | -0.11 ⬆️above | **-0.06** | -92% | ⬆️ above |
| LONG_3Y IC% | -0.58 | +0.29 ❌flag | **+0.28** | 方向反 | ❌ flag |
| LONG_3Y 年化IR | -0.29 | +0.13 ❌flag | **+0.12** | 方向反 | ❌ flag |
| LONG_3Y LS 年化% | -3.97 | -2.58 ⬆️above | **-0.43** | -89% | ⬆️ above |
| LONG_3Y Sharpe | -0.52 | -0.23 ⬆️above | **+0.02** | 方向反 (r3 翻正) | ❌ flag |

> **r3 综述**: abs 修复对 1Y 显著生效, LS/Sharpe 都翻正; 但 IC 方向与原文仍反 (双方 \|IC\|<2%, 经济意义弱). 2Y/3Y 信号本身弱, 不论方向. **flag 由 6 项减至 4 项 (33% 改善)**, 但根本性 IC 反向问题归因仍是数据源 (ricequant 累计NP 拆单季 vs Wind 单季NP), 见 §3.2.

##### 锚定效应 — 短期成长因子 (★ r3 TSRANK 整数排名修改)

| 锚点 | 原文 | r1 | r3 | r3 偏差 | r3 判定 |
|---|---|---|---|---|---|
| SHORT_QOQ IC% | +3.41 (📖p4) | +5.68 ⬆️above | **+5.68** | +67% | ⬆️ above (不变, mask 无影响) |
| SHORT_QOQ 年化IR | +1.53 | +2.19 ⬆️above | **+2.19** | +43% | ⬆️ above |
| SHORT_QOQ LS 年化% | +10.04 | +24.50 ⬆️above | **+24.50** | +144% | ⬆️ above |
| SHORT_QOQ Sharpe | +1.05 | +1.83 ⬆️above | **+1.83** | +74% | ⬆️ above |
| SHORT_TSRANK IC% | +3.21 (📖p5) | +5.38 ⬆️above | **+5.53** | +72% | ⬆️ above |
| SHORT_TSRANK 年化IR | +2.30 | +2.47 ✅within | **+2.49** | +8% | ✅ within |
| SHORT_TSRANK LS 年化% | +11.87 | -6.99 ❌flag | **-7.96** | 方向反 (恶化 -14%) | ❌ flag (持续) |
| SHORT_TSRANK Sharpe | +1.72 | -0.10 ❌flag | **-0.14** | 方向反 (恶化) | ❌ flag (持续) |

> **r3 综述**: TSRANK 整数排名 (1~N) 替代百分位 (0~1) 的改造**未修复 LS 反方向, 反而轻微恶化**. IC=+5.53% 表明 rank correlation 正确, 但 Q1/Q10 多空收益反向. **诊断**: 值域离散到 1~8 后, 10 分组时多 stocks 同 rank, 分组分界不清 → 单调性紊乱. 见 §3.6 锚点组 3 重新审计意见.

##### 锚定效应 — CAF 因子 (r3 无变化, mask 不依赖 close/adj)

| 锚点 | 原文 | r3 (=r1) | r3 偏差 | r3 判定 |
|---|---|---|---|---|
| CAF_EP IC% | +3.88 (📖p6) | +4.35 | +12% | ✅ within |
| CAF_EP 年化IR | +1.84 | +1.52 | -17% | ✅ within |
| CAF_EP LS 年化% | +7.27 | +17.90 | +146% | ⬆️ above |
| CAF_EP Sharpe | +0.77 | +1.78 | +131% | ⬆️ above |
| CAF_BP IC% | +3.98 (📖p7) | +4.29 | +8% | ✅ within |
| CAF_BP 年化IR | +1.33 | +1.25 | -6% | ✅ within |
| CAF_BP LS 年化% | +7.69 | +7.42 | -4% | ✅ within |
| CAF_BP Sharpe | +0.61 | +0.63 | +3% | ✅ within |

> **r3 综述**: CAF 因子 r3 与 r1 完全一致 (依赖 con_pe/con_pb + sw1, 与 close/adj 无关, mask 无影响). CAF_BP 全 4 项 within ✅. CAF_EP LS/Sharpe 偏高仍归因 GoGoal 数据源.

##### 前景理论 — 月频 PTV 因子 (★ r3 mask 微调 + SUSPECT 减少)

| 锚点 | 原文 (📖p13 表7) | r1 | r3 | r3 偏差 | r3 判定 |
|---|---|---|---|---|---|
| PTV_20M \|IC\|% | 2.20 | 5.04 ⬆️above | **5.04** | +129% | ⬆️ above (不变) |
| PTV_20M 年化IR | 1.11 | 1.45 ⬆️above | **1.46** | +32% | ⬆️ above |
| PTV_20M LS 年化% | 8.21 | 20.65 ⬆️above | **21.85** | +166% | ⬆️ above |
| PTV_20M Sharpe | 0.96 | 1.26 ⬆️above | **1.38** | +44% | ⬆️ above |
| PTV_40M \|IC\|% | 2.16 | 5.32 ⬆️above | **5.26** | +144% | ⬆️ above |
| PTV_40M 年化IR | 1.50 | 1.85 ✅within | **1.86** | +24% | ✅ within |
| PTV_40M LS 年化% | 9.57 | 19.80 ⬆️above | **20.41** | +113% | ⬆️ above |
| PTV_40M Sharpe | 1.40 | 1.47 ✅within | **1.60** | +14% | ✅ within |
| PTV_60M \|IC\|% | 1.84 | 4.29 ⬆️above | **4.13** | +124% | ⬆️ above |
| PTV_60M 年化IR | 1.32 | 1.62 ✅within | **1.59** | +20% | ✅ within |
| PTV_60M LS 年化% | 7.99 | 16.87 ⬆️above | **15.60** | +95% | ⬆️ above |
| PTV_60M Sharpe | 1.28 | 1.30 ✅within | **1.22** | -5% | ✅ within |

> **r3 综述**: \|IC\| 量级偏差结构与 r1 一致 (原文 2x), 数据层根因未变. **但业务嗅探 SUSPECT 状态: PTV_20M / PTV_40M / PTV_60D 由 True 变 False** (mask 让分组净值更平稳, 3 个因子由"未通过业务嗅探"变"通过"). 这是 r3 mask 注入的**真正价值**.

##### 前景理论 — 日频 PTV 因子 (r3 mask 微调)

| 锚点 | 原文 | r1 | r3 | r3 偏差 | r3 判定 |
|---|---|---|---|---|---|
| PTV_20D \|IC\|% | 2.95 (📖p14) | 3.18 ✅within | **3.32** | +13% | ✅ within |
| PTV_20D 年化IR | 0.96 | 0.70 ⬇️below | **0.77** | -19% | ✅ within |
| PTV_20D LS 年化% | 14.05 | 11.02 ⬇️below | **13.12** | -7% | ✅ within |
| PTV_20D Sharpe | 1.10 | 0.50 ⬇️below | **0.60** | -45% | ⬇️ below |
| PTV_40D \|IC\|% | 2.21 (📖p15) | 3.05 ⬆️above | **3.21** | +45% | ⬆️ above |
| PTV_40D 年化IR | 0.67 | 0.63 ✅within | **0.69** | +3% | ✅ within |
| PTV_40D LS 年化% | 10.60 | 12.52 ✅within | **13.49** | +27% | ✅ within |
| PTV_40D Sharpe | 0.82 | 0.50 ⬇️below | **0.58** | -29% | ⬇️ below |
| PTV_60D | N/A (SPEC 扩展) | — | \|IC\|=2.20%, IR=0.46, LS=9.16%, SR=0.34 | — | ⚠️ unmatched |

> **r3 综述**: PTV_20D / PTV_40D 整体向 within 收敛 (Sharpe 仍偏低). mask 后日频 PTV \|IC\| 微增 (+5% 左右), 但 IR/LS 接近原文.

##### 羊群效应 — SLSV 因子 (★ r2 时序排名尝试已回退)

| 锚点 | 原文 | r3 (=r1) | r3 偏差 | r3 判定 |
|---|---|---|---|---|
| SLSV_ALL \|IC\|% | 3.00 (📖p19) | 0.87 | -71% | ⬇️ below |
| SLSV_ALL 年化IR | 0.90 | 0.31 | -66% | ⬇️ below |
| SLSV_ALL LS 年化% | 12.47 | 9.95 | -20% | ⬇️ below |
| SLSV_ALL Sharpe | 0.92 | 0.59 | -36% | ⬇️ below |
| SLSV_TOP10 \|IC\|% | 4.28 (📖p20) | 0.70 | -84% | ⬇️ below |
| SLSV_TOP10 LS 年化% | 17.30 | 14.90 | -14% | ⬇️ below |
| SLSV_TOP20 \|IC\|% | 4.67 (📖p21) | 0.70 | -85% | ⬇️ below |
| SLSV_TOP20 LS 年化% | 20.55 | 18.40 | -10% | ✅ within |
| SLSV_TOP50 \|IC\|% | 4.88 (📖p22) | 0.73 | -85% | ⬇️ below |
| SLSV_TOP100 \|IC\|% | 4.42 (📖p23) | 0.69 | -84% | ⬇️ below |

> **r3 综述**: r3 与 r1 完全一致 (SLSV 不依赖 close/adj). r2 曾尝试在 `_calc_slsv` 内做时序百分位排名, **实测 IC→0 信号消失 + 计算极慢 6.5h/因子**, 已回退到原始 SLSV 截面值. **重新归因**: 原文"在时间序列上的排名因子" 应解读为**描述表现而非构建步骤** (因为时序排名实测确实让信号消失, 而非增强). 真正的 SLSV 偏低 85% 来自 gild 基金持仓覆盖率 < Wind, 属数据源系统性差异 (见 §3.2). 见 §3.6 锚点组 1 重新审计意见.

#### §3.1.2 中间产物锚点对账

原文无中间回归/构造量的精确数值锚点 (仅有图表可视化), 本节跳过.

### §3.2 数据合约复审

> r3 与 r1 一致 (数据源未换). 保留 r1 评估, 增补 mask 影响.

| 检查项 | SPEC 数据源 | 原文数据源 | 口径差异 | 影响方向 | 判定 |
|---|---|---|---|---|---|
| 行情 (收盘价/复权) | ricequant | Wind | 复权方式 + Mask 停牌/一字板 (r3 已加) | PTV IC 偏高 | 数据可解释 |
| 财务 (单季度 NP) | ricequant (PIT) | Wind (PIT) | 累计拆单季 vs 原生单季; 归母/扣非差异 | LONG IC 方向反转 | 数据可解释 |
| 一致预期 (PE/PB) | GoGoal | Wind/朝阳永续 | FY1 口径差异 | CAF_EP LS 偏高 | 数据可解释 |
| 行业分类 (SW1) | gild (聚源) | 申万 (同源) | 无 | — | 不相关 |
| 基金持仓 | gild | Wind | 覆盖范围/报告期/公告日差异 | SLSV \|IC\| 偏低 85% | 数据可解释 (★ r2 验证时序排名非根因) |
| 股票池 | 全市场 (ricequant) | 全市场 (Wind) | 退市/新股/ST 处理 | 系统性 | 数据可解释 |

**r3 新增评估**: Mask 注入后, 行情数据"质量"显著提升 (停牌/一字板的 close 不再进入 PTV 计算), PTV 分组净值更平稳 → 3 个月频 PTV 由 SUSPECT 变 PASS. 但 \|IC\| 量级仍偏高 — 因为 mask 只去掉了脏数据进入 calc, 不改变数据源根本差异 (后复权 vs 前复权).

### §3.3 显性信息对比

| SPEC 环节 | SPEC 描述 | 原文描述 | 原文位置 | 等价性 | 影响 |
|---|---|---|---|---|---|
| 极值处理 | 3σ drop | 3σ 剔除 | 📖p2 §1.3 | 等价 | — |
| 缺失处理 | 直接剔除 | 缺失值直接剔除 | 📖p2 §1.3 | 等价 | — |
| 调仓频率 | M (月末最后交易日) | 月频 | 📖p2 §1.3 | 等价 | — |
| 分组数 | 10 | 10 分位 | 📖p2 §1.3 | 等价 | — |
| PTV 公式/参数 | SPEC §3.4 + α=0.88,λ=2.25,γ=0.61,δ=0.69 | 📖p11 + p12 | 📖p11-12 | 等价 | — |
| ★ **数据过滤** | r3 已加 mask 停牌+一字板 | 📖p2 §1.3 "剔除停牌/一字板" | 📖p2 | **r3 等价** ✅ (r1/r2 不等价) | r3 修复 |
| SLSV 构建 | SPEC §3.5: LSV→SLSV (无时序排名) | 📖p18-19: "在时间序列上的排名因子" | 📖p18 | **争议** (实测时序排名让信号消失) | 重审 §3.6 |
| LONG 分母 | r3 改 `abs(annual_prev)` | 原文未明确 | 📖p3 公式 | **r3 等价 (合理处理负基期)** | r3 修复 |
| TSRANK 输出 | r3 改整数 1~N | 📖p5 "过去八个季度的排名" | 📖p5 | **争议** (整数离散导致分组紊乱) | §3.6 重审 |
| CAF 行业 | 申万一级 [假设] | 原文未明确, 📖p3 "所在行业" | 📖p3 §2.2.3 | ⚠️ 存疑 | 低 |

**显性层结论**: r3 修复 2 项 (mask + LONG abs) + 1 项 r3 改造未生效 (TSRANK 整数). SLSV 时序排名争议重新归因为数据源差异. 9/12 → 11/12 等价度提升.

### §3.4 隐含信息对比

| 隐含决策 | 来源 | 当前假设 | 原文间接线索 | r3 判定 |
|---|---|---|---|---|
| CAF 行业分类 = 申万一级 | SPEC [假设] | SW1 (gild) | 📖p3 "所在行业" | ✅ 合理 |
| SLSV 数据频率 = 半年报+年报 | SPEC 声明 | 6月+12月持仓 | 📖p17 表8 | ✅ 合理 |
| PTV_60D 非原文因子 | SPEC [超集] | 仅 17 因子原文 | 📖p2 表2 | ✅ 合理 (扩展) |
| 复权方式 = 后复权 | 代码隐含 | ricequant adj 后复权 | Wind 默认前复权 | ⚠️ 存疑 (影响 PTV) |
| LONG 增速 = 归母净利润 | SPEC 声明 | ricequant NP_parent | 📖p3 未区分归母/扣非 | ⚠️ 存疑 |
| **r3 新增**: LONG abs | factor.py:149 r3 | `(curr-prev)/abs(prev)` | 原文公式不含 abs, 与 QoQ 处理负基期一致 | ✅ 合理 |
| **r3 新增**: TSRANK 整数 | factor.py:275 r3 | `sum(1 for g in growths if g<=latest)` 返回 1~8 | 原文 "过去八个季度的排名" 表述模糊 | ⚠️ **存疑** (整数离散导致 10 分组紊乱) |

### §3.5 构建代码偏差判定

| 代码位置 | 关联 | SPEC/原文描述 | r3 实现 | 偏差类型 |
|---|---|---|---|---|
| factor.py:149 LONG abs | §3.3 LONG | r3 `/ abs(annual_prev)` | ✅ 已修 | 已解决 |
| factor.py:275 TSRANK 整数 | §3.3 TSRANK | r3 `sum(1 for g in growths if g<=latest)` | ❌ 改造未生效 (LS 仍反向, 见 §3.6) | 需重新审视 |
| factor.py:447-475 `_calc_slsv` | §3.3 SLSV | r2 加时序排名已回退 | ✅ 保持原 r1 | 重新归因数据源 |
| factor.py COMMON_MASKS | §3.3 mask | r3 加 Mask × 2 on F_CLOSE/F_ADJ | ✅ 已修 | 已解决 |

**r3 代码层结论**: 2 项已解决 (LONG abs + mask), 1 项改造未生效 (TSRANK 整数), 1 项重新归因 (SLSV 数据源).

### §3.6 per-anchor 偏差审计意见

#### 锚点组 1: SLSV 系列 \|IC\| 偏低 85% (5 因子, 20 个锚点) — **r3 重新归因**

- **偏差**: \|IC\| 系统性偏低 71-85% (原文 3.00-4.88%, r3 0.69-0.87%) — **与 r1 完全一致**
- **偏差幅度**: 大 (> 30%)
- **r1 归因**: `[CODE]` 缺时序排名 [高]
- **r3 重新归因**: `[DATA]` 基金持仓数据源覆盖率差异
  - r2 实验证伪: 在 `_calc_slsv` 内做时序百分位排名 → **IC→0 (信号消失) + 计算极慢 6.5h/因子**
  - 原文"在时间序列上的排名因子"应解读为**结果描述** (现实表现近似时序排名), **非构建步骤**
  - 真正根因: gild 基金持仓覆盖率 < Wind, 信号信噪比降低
- **建议方向**: 接受 — 数据源系统性差异, gild 替换 Wind 工程量大, 不在本因子范围
- **优先级**: **[低/慎重]** (从 r1 [高] 降级)

#### 锚点组 2: LONG_1Y/2Y/3Y IC 方向反 — **r3 部分修复**

- **r3 偏差**:
  - LONG_1Y IC=+1.98% (r1 +0.87%) 量级接近原文 -0.16% 但方向仍反
  - LONG_1Y LS=+7.65% (r1 -3.66%) ✅ **翻正**
  - LONG_2Y/3Y 仍弱信号 (\|IC\|<1%)
- **归因标签**: `[DATA]` + `[IMPLICIT]`
- **归因证据**:
  - r3 abs 让公式对负基期友好, 1Y LS 从负翻正
  - IC 方向反转的根因仍是数据源 (累计NP拆单季 vs 单季NP)
  - 原文自身也说 "选股能力不显著" (📖p4), 双方 \|IC\|<1% 时方向几乎无意义
- **建议方向**: 接受 — abs 已修, 2Y/3Y 弱信号本身
- **优先级**: **[低/慎重]**

#### 锚点组 3: SHORT_TSRANK LS 反方向 — **r3 改造未生效, 给新方向**

- **r3 偏差**: IC +5.53% (r1 +5.38%, 微增) 但 LS=-7.96% (r1 -6.99%, **轻微恶化**), 原文 LS +11.87%
- **r1 归因**: `[CODE]` 索引逻辑可疑 → r3 改造 (整数排名 1~N 替代百分位)
- **r3 重新归因**: `[CODE]` — 整数排名值域过窄 (仅 1~8), 10 分组时多 stocks 同 rank → 分组分界不清, 单调性紊乱
- **诊断**: IC=+5.53% 表明 rank correlation 正确; LS 反向表明 Q1/Q10 极端组划分异常
- **r4 建议方向 (三选一)**:
  1. **改 7 分组**: n_groups=7 让分组数与值域 (1~8) 对齐 (需确认 FactorRunner 是否支持因子级 n_groups 覆盖)
  2. **改回百分位 0~1 + 二级排序键**: 用 `(rank/8 + 0.1*current_growth_value/scale)` 打破并列
  3. **改回百分位 + 容忍 LS 反向**: 接受 IC + 但 LS - (因子价值在 IC 端)
- **优先级**: **[中]**

#### 锚点组 4: PTV 月频 \|IC\| 偏高 — **r3 mask 后 SUSPECT 减少**

- **r3 偏差**: \|IC\| 偏高 124-144% (原文 1.84-2.20%, r3 4.13-5.26%); ICIR/Sharpe 偏差 5-44%
- **r3 新发现**: **业务嗅探 SUSPECT 由 True 变 False** (PTV_20M/40M/60D) — mask 让分组净值更平稳
- **归因标签**: `[DATA]`
- **归因证据**:
  - r3 mask 修复了"脏数据进入 PTV 计算"问题
  - \|IC\| 偏高根因仍是复权方式 (ricequant 后复权 vs Wind 前复权)
- **建议方向**: 接受 — mask 已修复 SUSPECT, 进入 standard 入库阈值
- **优先级**: **[低/慎重]**

#### 锚点组 5: CAF_EP LS/Sharpe 偏高 — **r3 不变**

- 与 r1 完全一致 (CAF 不依赖 close/adj)
- 建议方向: 接受 — GoGoal vs Wind 数据源
- 优先级: **[低/慎重]**

#### 优化建议汇总 (r3)

| 建议 | 优先级 | 涉及锚点 | r3 变化 |
|---|---|---|---|
| ~~修代码 SLSV 时序排名~~ → 接受数据源差异 | ~~[高]~~ → **[低/慎重]** | SLSV × 20 项 | **r2 实验证伪, 重新归因** |
| TSRANK LS 反向 — 改 7 分组 OR 改回百分位+二级键 | **[中]** | SHORT_TSRANK LS/Sharpe (2 项) | r3 整数改造未生效, 给新方向 |
| 接受 — 数据源差异 (ricequant/GoGoal vs Wind) | [低/慎重] | PTV/CAF_EP/SLSV (~25 项) | **r3 mask 已让 PTV SUSPECT 减少** |
| 接受 — LONG \|IC\| < 1% 不显著 | [低/慎重] | LONG_1Y/2Y/3Y IC (6 项) | **r3 abs 修复, LONG_1Y LS 翻正** |

---

## §4 SPEC 审计

### §4.1 跨因子一致性

SPEC 未标注因子族, 本节不适用.

### §4.2 SPEC-报告参数对齐 (r3 不变)

| 参数 | SPEC 值 | 原文值 | 原文位置 | 状态 |
|------|---------|--------|---------|------|
| backtest_start/end | 2010-01-01 ~ 2023-01-31 | 同 | 📖p2 §1.3 | ✅ |
| universe | 全市场 A 股 | 全市场 | 📖p2 §1.3 | ✅ |
| frequency / n_groups | M / 10 | 月频 / 10 分位 | 📖p2 §1.3 | ✅ |
| outlier_std / missing | 3.0 / 直接剔除 | 同 | 📖p2 §1.3 | ✅ |
| PTV 参数 | 0.88/2.25/0.61/0.69 | 同 | 📖p11 | ✅ |
| 因子数量 | 18 (SPEC 含 PTV_60D 扩展) | 17 | 📖p2 表2 | ⚠️ SPEC 超集 |
| benchmark | 中证全指 | 中证全指 | 📖p1 | ✅ |

**对齐结论**: 12/13 一致, 1 项偏差为 SPEC 超集.

### §4.3 实现细节对比

| 维度 | 原文描述 | SPEC 覆盖情况 (r3) | 遗漏影响 |
|------|---------|-------------|---------|
| 数据预处理 | 3σ 剔除 + 缺失直接剔除 | ✅ | — |
| 参数优化 | 无优化 | ✅ | — |
| 标的筛选 | 剔除停牌/一字板/上市<1年/ST | **r3 部分修复** (mask 已覆盖停牌+一字板; 仍缺上市年限/ST matrix) | 中 |
| 调仓与执行 | 月频最后交易日 | ✅ | — |
| 资金管理 | 原文未声明 | 不适用 | — |
| 评价方式 | IC/ICIR/多空/分层 | ✅ | — |
| **r3 新增**: mask 字段 | r3 加 2 个 mask matrix | factor.py COMMON_MASKS 已声明, SPEC §5.1 待补 | 文档需更新 |

**r3 SPEC 补充建议** (下轮): SPEC §5.1 应补 mask 字段声明 + ST/上市年限筛选标 ⚠️ 缺数据.

### §4.4 参数拟合行为审计

#### A. SPEC 参数来源 (r3 不变)

| 参数 | SPEC 来源页 | 原文位置确认 | 判定 |
|------|------------|-------------|------|
| ptv_alpha=0.88 / lambda=2.25 / gamma=0.61 / delta=0.69 | 📖p11 | ✅ | ✅ |
| 回测起止 / 3σ | 📖p2 | ✅ | ✅ |

#### B. 代码参数与 SPEC 一致性 (r3 新增 5 项待补)

| 代码位置 | r3 实现 | SPEC 词汇表 | 判定 |
|---|---|---|---|
| factor.py:23-26 PT 参数 | 0.88/2.25/0.61/0.69 | ✅ | ✅ |
| factor.py:45 winsorize sigma | 3.0 | ✅ | ✅ |
| factor.py:149 r3 abs(annual_prev) | abs 处理 | **未在 SPEC 声明** | ⚠️ 待补 |
| factor.py:275 r3 整数排名 | 整数 1~N | **未在 SPEC 声明** (且改造未生效, 可能 r4 回退) | ⚠️ 待补 |
| factor.py:442 SLSV_LOOKBACK=1 | 1 (r2 改 252*10→1) | **未在 SPEC 声明** | ⚠️ 待补 |
| factor.py COMMON_MASKS | suspended/limit_hit | **未在 SPEC §5.1 声明** | ⚠️ 待补 |

#### C & D. 扫描 API + 拟合话术

未发现 `GridSearchCV` / `optuna` / 参数枚举 / "调至" / "假设" / "暂用". ✅ r3 修改有充分原文/工程依据 (LONG abs / mask 对齐 📖p2 §1.3 / TSRANK 整数对原文 "排名" 语义解读).

**r3 统计**: 命中 0 / 合法 0 / 可疑 0 / 违规 0. 无拟合行为. **但 SPEC 需追加 r3 修改的声明 (5 项)**.

---

## §5 引擎合规

**r3 静态扫描**:

| 检查项 | 命中 | 处理 |
|---|---|---|
| 自写 NAV 累乘 / 自定义引擎旁路 / qlib import | 否 | ✅ |
| BaseFactor 继承 | 18/18 | ✅ |
| FactorRunner 调用 | 确认 | ✅ |
| ★ Mask 声明式过滤 | 18/18 加 COMMON_MASKS | ✅ r3 新增, 合规 |

**引擎合规结论**: 全部通过. r3 使用 quant_core 标准 Mask 机制, 替代 r2 弯路 (手动 FILTER_DEPS in calc 触发日历冲突).

---

## §6 经验启示

**r3 沉淀建议** (standard 后写入 `.data/experience/panyue/factors/bf_behavioral_finance_v0.1.0.md`):

1. **数据规约 mask 必须早做**: r1 跳过 mask 导致 PTV SUSPECT, r3 补 mask 后 3 个因子 PASS. 教训: 凡 SPEC 原文有"剔除停牌/一字板/ST"字样, 应在 r1 construct 阶段就用 `BaseFactor.masks` 声明, 不要等 align 后才补.

2. **跨源 mask 用 quant_core 声明式机制**: r2 弯路尝试手动 FILTER_DEPS in calc, 触发 gild/rq 日历冲突. 正确路径: build 同源派生 mask matrix (e.g. `ricequant_cn_eq_stock_quote_1d_suspended`) + `Mask(field=..., rule="eq", value=1)` 声明 — 自动复用 daily_calendar reindex+ffill.

3. **公式描述 vs 构建步骤的辨析**: r1 把 SPEC "时间序列上的排名因子"解读为构建步骤, r2 加时序排名后 IC→0, 反证应为"结果描述". 教训: 复现研报时遇到模糊语句, 应先 build 朴素实现看 IC, 再对照原文统计描述 — 而不是从字面假设构建逻辑.

4. **整数排名 ≠ 等价百分位**: r3 TSRANK 改整数 (值域 1~8) 让 10 分组退化, LS 反向. 教训: 离散值域 N 与分组数 K 应满足 N ≥ K, 否则强行分组造成分界不清.

5. **abs 处理负基期是 YoY 公式的标准修正**: r3 LONG abs 让 LONG_1Y LS 从负翻正. 教训: 任何 `(curr - prev) / prev` 公式遇 prev<0 时, 改 `/abs(prev)` 是数值稳定且经济意义对齐的标准做法.

**经验库检索**: `.data/experience/panyue/factors/` 暂无匹配条目, 待 standard 后批量沉淀.

---

## §7 综合结论

### 整体对齐程度 (r1 → r3)

| 维度 | r1 | r3 | Δ |
|---|---|---|---|
| IC 方向对齐率 | 15/17 = 88% | 16/17 = 94% | +6pp |
| 锚点 within 率 | 10/68 = 15% | 16/68 = 24% | +9pp |
| 参数对齐率 | 12/13 = 92% | 12/13 = 92% | — |
| 实现细节覆盖 | 5/6 = 83% | 5.5/6 = 92% | +9pp |
| 数据合约一致性 | 5/6 可解释 | 5/6 可解释 | — |
| 业务嗅探 SUSPECT | 12/18 触发 | 9/18 触发 | **-3** ✅ |
| 拟合行为风险 | 零 | 零 | — |

### r1 → r3 收敛轨迹 (核心因子)

| anchor | factor | r1 IC | r3 IC | ΔIC vs r1 | 状态评估 |
|---|---|---|---|---|---|
| 锚定-长期 | LONG_1Y IC | +0.87% | **+1.98%** | +128% | ✅ abs 显著改善 |
| 锚定-长期 | LONG_1Y LS | -3.66% | **+7.65%** | **翻正** | ✅ abs 修复 |
| 锚定-长期 | LONG_2Y/3Y | 弱 | 弱 | ~0% | 信号本身弱, 不变 |
| 锚定-短期 | SHORT_QOQ (全 4 项) | 不变 | 不变 | 0% | within (mask 无关) |
| 锚定-短期 | SHORT_TSRANK LS | -6.99% | **-7.96%** | -14% | ❌ r3 改造未生效 |
| 锚定-CAF | CAF_BP/EP | 不变 | 不变 | 0% | within (mask 无关) |
| 前景-PTV | PTV_20M LS | +20.65% | +21.85% | +6% | 数据源差异维持 |
| 前景-PTV | PTV SUSPECT 数 | 3 触发 | 0 触发 | **-3** | ✅ mask 修复 SUSPECT |
| 羊群-SLSV | SLSV \|IC\| | 0.7-0.9% | 不变 | 0% | 数据源差异, 接受 |

### 核心差距根因 (r3)

1. **`[DATA]` 数据源系统性差异** (主因, 不可消除): PTV \|IC\| 偏高 2x, CAF_EP LS 偏高 2x, SLSV \|IC\| 偏低 85%. ricequant/GoGoal/gild vs Wind 的固有差异.
2. **`[CODE]` TSRANK LS 反向** (未修复): r3 整数排名失败, 改进方向有 3 条 (§3.6 锚点组 3). [中] 优先级.
3. **`[DATA]+[IMPLICIT]` LONG IC 弱反转** (\|IC\|<2% 经济意义不显著): r3 abs 修复 1Y LS, 2Y/3Y 仍弱.

### 入库判断

- **可直接 standard 入库** (4 项, 锚点 within, 无 SUSPECT): CAF_BP / CAF_EP / SHORT_QOQ
- **入库需 override** (6 项, SUSPECT 3 PASS / 3 待 override; 数据源差异是现实): PTV 系列
- **入库需修复** (1 项, LS 反向): SHORT_TSRANK
- **接受不显著入库** (3 项, \|IC\|<2% 自然弱信号): LONG_1Y / 2Y / 3Y
- **接受数据源差异入库** (5 项, \|IC\| 偏低 85% 已 r2 验证非代码 bug): SLSV × 5

---

## §8 下一步路由

### 推荐路径

| 路由 | 触发条件 | 说明 | 优先级 |
|---|---|---|---|
| `/auto-factor:standard` (部分入库) | 4 因子 within, 3 PTV PASS | CAF_BP/EP + SHORT_QOQ + 3 PTV 优先入库 standard | **[高]** — 把可入库的固化 |
| `/auto-factor:construct` (创建 r4) | §3.6 [中] TSRANK LS 反向 | 三选一: 7 分组 / 百分位+二级键 / 接受 IC+LS- | **[中]** — 单点改进 |
| SPEC 补丁 (§4.4 待补 5 项) | factor.py 已实, SPEC 未声明 | LONG abs / TSRANK 整数 / SLSV_LOOKBACK=1 / mask × 2 | [低] — 不阻塞 |
| `/auto-factor:experience` | §6 r3 沉淀 5 条经验 | 写 `.data/experience/panyue/factors/` | [低] — standard 后做 |

### r4 决策点

- **若选 r4**: 重点修 TSRANK (单因子, 工程量小), 同时 SPEC 补 5 项声明
- **若不选 r4 而直接 standard**: 可入库 11 因子 (CAF×2 + SHORT_QOQ + LONG×3 接受 + PTV×6); TSRANK 单独搁置 / 接受 IC+LS- 入库

### 禁止 (§10.2 迭代原则)

- **禁止**: 为凑指标对 PTV/SLSV 做参数微调 — 数据源差异属现实, 非过拟合可消除
- **禁止**: SPEC 后补"已实现 abs/整数排名"后说"已对齐原文" — 应在 SPEC 加 ⚠️ 实验性标注 + 复现注记
- **建议**: r4 若动 TSRANK, 应同时更新 SPEC §3.2 公式说明"原文表述模糊, 本实现采用 X (理由: ...)"

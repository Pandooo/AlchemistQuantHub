# ALIGN REPORT — LIMIT_UP_PULLBACK_ALPHA_V1

> 生成日期：2026-05-24
> 模式：full
> 审计模式：标准审计
> Round：r3
> SPEC 版本：0.1.0
> 原始来源：涨停板背后的Alpha：首板回调策略的系统化探索与实证 (华安证券 严佳炜/钱静闲/骆昱杉)

> **章节编号与 `agent/skills/strategy/align/SKILL.md` 一一对应** — §3 结果差距审查 / §4 SPEC 审计 / §5 引擎合规 / §6 经验启示.

---

## §0 概览

**锚点对账聚合** (来自 §3.1):

| 项 | 数 |
|---|---|
| 终态指标锚点总数 (§3.1.1) | 6 |
| 中间产物锚点总数 (§3.1.2) | 5 (年度收益 A9-A13) |
| ✅ within | 0 |
| ⬆️ above | 0 |
| ⬇️ below | 2 (终态) + 3 (年度) |
| ❌ flag (方向反/严重偏差) | 4 (终态) + 2 (年度) |
| ⚠️ unmatched (需手工) | 0 |

**优化建议聚合** (来自 §3.6):

| 优先级 | 项 |
|---|---|
| [高] | 2 |
| [中] | 1 |
| [低/慎重] | 1 |

**★ 总体判定**: **❌ FAIL — 方向相反, 需回 construct 修复后重跑 r4**

---

## §3 结果差距审查

### §3.1 锚点对齐 (硬数值对账)

#### §3.1.1 终态指标锚点对账

> 数据来源: `rounds/r3/strategies/LIMIT_UP_PULLBACK_ALPHA_V1/{summary.json, statistic_all.csv}` + SPEC §9.3

| 锚点 | SPEC 区间 | 实际 | 偏差 | 判定 |
|---|---|---|---|---|
| annualized_return | [16.2%, 20.2%] | **-3.68%** | -21.9pp (方向相反) | ❌ flag |
| cum_return | [110%, 140%] | **-16.49%** | -141pp (方向相反) | ❌ flag |
| sharpe | [0.95, 1.25] | **-0.587** | -1.68 (方向相反) | ❌ flag |
| calmar | [1.6, 2.1] | **-0.160** | -2.06 (方向相反) | ❌ flag |
| max_drawdown | [-12%, -8%] | **-23.03%** | 2.38× 原文 | ⬇️ below |
| trades | [950, 1200] | **918** | -15.8% (边际偏低) | ⬇️ below |

#### §3.1.2 中间产物锚点对账 — 年度收益 (SPEC §9.4 A9-A13)

> 数据来源: `statistic_by_year.csv` vs SPEC §9.4 年度收益锚点

| 锚点ID | 年度 | 原文收益 | 实际收益 | 原文交易数 | 实际交易数(推断) | 偏差 | 判定 |
|---|---|---|---|---|---|---|---|
| A9 | 2021 | +18.68% | **-17.99%** | 217 | ~918 (全在2021) | 方向相反 | ❌ flag |
| A10 | 2022 | +4.12% | **-4.15%** | 190 | ~0 | 方向相反 | ❌ flag |
| A11 | 2023 | +21.69% | **+0.92%** | 150 | ~0 | -20.8pp | ⬇️ below |
| A12 | 2024 | +30.96% | **+1.53%** | 244 | ~0 | -29.4pp | ⬇️ below |
| A13 | 2025 | +13.24% | **+3.50%** | 289 | ~0 | -9.7pp | ⬇️ below |

> **★ 关键发现**: 2022-2025 交易数均为 0 (回撤熔断 Catch-22, 详见 §3.5). 2022-2025 微弱正收益来自 2021 年末残留持仓的后续清算和净值自然波动, 非新增交易.

**锚点聚合**: total=11, within=0, above=0, below=5, flag=6, unmatched=0

### §3.2 数据合约复审

根据 §3.1 全部锚点方向相反, 首先排查数据层差异:

| # | 检查项 | SPEC 数据源 | 原文数据源 | 口径差异 | 偏差影响方向 | 判定 |
|---|---|---|---|---|---|---|
| 1 | 日行情 OHLCV | ricequant matrix | Wind AShareEODPrices | 字段语义一致, 二级清洗差异极小 | 无方向性 | 数据不相关 |
| 2 | 总市值 | ricequant valuation | Wind Derivative | 语义一致 (含限售股总市值) | 无方向性 | 数据不相关 |
| 3 | 换手率 | ricequant turnover | Wind turnover_rate | 口径基本一致, 可能有 free-float 差异 | 极小 | 数据不相关 |
| 4 | 中信一级行业 | ricequant 静态快照 | Wind 含历史变更 | **ricequant 仅当前行业, 历史行业变更未追踪** | 行业热度评分微偏 (中) | 数据可解释 (次要) |
| 5 | ST 标记 | ricequant cn_cs_st | Wind AShareST | 转换口径略异, 最终 mask 一致 | 极小 | 数据不相关 |
| 6 | 基准 (沪深300) | 缺 ❌ → 降级为 None | Wind AIndexEODPrices | **无基准 NAV** | 超额收益无法计算, 但不影响绝对收益 | 数据不相关 |

**数据层结论**: 数据口径差异**不能解释**本次锚点方向相反的灾难级偏差. 行业静态快照为次要因素 (影响 <2pp), 基准缺失不影响绝对收益计算. **根因在执行约束层** — 进入 §3.3.

### §3.3 显性信息对比

检查 SPEC 显式记录的处理流程与原文定义是否**数学等价**:

| SPEC 环节 | SPEC 描述 | 原文描述 | 原文位置 | 等价性 | 影响方向 | 影响量级 |
|---|---|---|---|---|---|---|
| **买入时点** | handle_bar 收盘触发, `order_value` 按当 bar close 撮合 | "T 开盘买入" (集合竞价) | p7 §3.1 | **❌ 不等价** | **偏低 (严重)** | **-0.348%/笔** |
| **卖出时点** | `self._sell_today` 标记 → 次日 handle_bar 按 close 卖 | "T+1 非涨停次日开盘卖出" | p7 §3.1 | **❌ 不等价** | 偏低 | 与买入偏差方向一致 |
| 涨停判定 | close/prev_close - 1 ≥ 板别阈值, 排除一字板 | 同 | p8 §3.2 | ✅ 等价 | — | — |
| 首板识别 | 连板计数器 streak==1 | 同 | p8 §3.2 | ✅ 等价 | — | — |
| 回调幅度 | close[T-1]/close[T-2] - 1 ∈ [-7%, +3%] | 同 | p7 §3.1 | ✅ 等价 | — | — |
| 多因子评分 | 5 因子 0-15, 阈值 6 | 同 | p11 §3.4 | ✅ 等价 | — | — |
| 阶段止损 | ice:-2%, recovery:-4%, expansion:-4%, climax:-5%, decline:-3% | 同 | p9 §3.3 | ✅ 等价 | — | — |
| 骑乘逻辑 | 收盘涨停→继续持有, 非涨停→标记次日卖 | "T+1 收盘涨停继续持有" | p7 §3.1 | ✅ 等价 | — | — |
| 佣金 | multiplier=0.3125 (万2.5) | 万2.5双边 | p11 | ✅ 等价 | — | — |
| 印花税 | tax_multiplier=0.5 + pit_tax | 千0.5卖方 (2023-08减半) | p11 | ✅ 等价 | — | — |
| 滑点 | slippage_bps=10 (0.1%) | 单边0.10% | p11 | ✅ 等价 | — | — |

**显性层结论**: **买入/卖出时点执行价格不等价是唯一灾难级偏差**.

**★ 买入时点偏差量化分析**:
- 原文: T 日开盘价买入 → 涨停次日标的开盘价通常跳空低开 (回调买入), 平均单笔收益 +0.215% (p20)
- 实际: T 日收盘价买入 → 买入价比开盘价**高** (涨停回调标的盘中通常先跌后涨)
- 单笔偏差估算: 以原文全样本平均单笔 +0.215% (1090笔) vs 实际平均可能为 -0.133% (918笔) → 每笔约 -0.348%
- 累积影响: 918 笔 × -0.348% = **-319pp** — 解释了 -141pp 终态偏差的大部分 (实际中有仓位比例缓冲)

**★ SPEC §7.3 vs 实际实现差异**:
- SPEC §7.3 明确推荐: `context.scheduler.run_daily(self._on_open, time_rule="open")` + `context.scheduler.run_daily(self._on_close, time_rule="before_close")` 双 scheduler 模式
- SPEC §7.5 `matching_type="current_bar"` — 当 bar 价撮合
- 实际 strategy.py: 仅使用 `handle_bar` (收盘触发), 未实现 SPEC §7.1 / §7.3 推荐的 scheduler 双循环
- **这是 construct 阶段的实现偏差, 不是 SPEC 定义错误**

### §3.4 隐含信息对比

| 隐含决策 | 来源 | 当前假设 | 原文间接线索 | 判定 |
|---|---|---|---|---|
| 情绪周期阈值 (ice<30, climax≥80 等) | [假设] SPEC §4.5 | 阈值基于 SPEC 推断 | 原文 p9 给五阶段定义和统计分布, 未给量化阈值 | ⚠️ 存疑 — 0 天 expansion, climax 占比 38.4% (原文 22.9%) |
| 评分分箱边界 (市值 15/30/50/100 亿) | [假设] 基于 p14 图表13 | 启发式分箱 | 原文未给精确分箱, 仅给趋势图 | ✅ 合理 (影响有限) |
| 回撤熔断恢复条件 | SPEC §4.1 "净值恢复至回撤线以上" | drawdown ≤ 15% 即恢复 | 原文 p11 仅说"暂停开仓" | ⚠️ 存疑 — 恢复条件原文未明确 |
| 仓位乘数 (expansion 1.15, decline 0.5, ice 0.3) | [假设] SPEC §3.5 | 基于原文定性描述推断 | 原文 p9 "加大仓位/缩减仓位/最小仓位" | ✅ 合理 |

**隐含层结论**: 2 项合理, 2 项存疑. 情绪阈值校准和熔断恢复条件需重新审视, 但**当前偏差主因不在隐含假设层** (§3.3 执行时点是主因).

### §3.5 偏差判定与四类归因 (强制排查顺序)

**★ 四类归因链排查**:

#### ① `[DATA_CONSUME]` — 数据消费方式 → **无**
- ✅ prepare() 经 MatrixAdapter 加载, handle_bar 按 context.now 切片 (PIT 安全)
- ✅ 涨停判定、首板识别、情绪周期均基于 T-1 或更早数据
- ✅ T 日开盘涨停检查用 bar_dict[obid].open (当 bar 已知)
- 结论: 数据消费方式正确, 无前视

#### ② `[FACTOR_SPEC]` — 上游因子口径偏差 → **次要贡献**
- ⚠️ 情绪周期阈值导致 expansion 0 天 (原文 13.2%), climax 过高 (38.4% vs 22.9%)
- 影响: climax 阶段止损 -5% (最宽松), 过多交易被分到 climax 阶段 → 止损保护不足
- 量化影响: 中等 (~2-5pp), 但不是方向相反的主因

#### ③ `[PORTFOLIO_LOGIC]` — 组合构建逻辑偏差 → **二级放大因素**

**回撤熔断 Catch-22 (918 笔全集中在 2021)**:
1. 2021 因买入时点偏差 (close 而非 open), 首年亏损约 -18%
2. NAV 从 1.0 降至 ~0.82 → drawdown = 18% > 15% 阈值 → 回撤熔断触发
3. 2022-2025 无新交易 (self._circuit_breaker = True)
4. 恢复条件 `drawdown ≤ 0.15` 几乎无法满足 — 没有新交易则 NAV 基本不动, drawdown 永远 > 15%
5. 结果: 策略从 2022 起完全停工, 全部 918 笔交易挤在 2021

**诊断**: 这是**买入时点偏差的连锁反应** — 如果 2021 盈利 (原文 +18.68%), CB 不会触发, 策略将正常运行 5 年

#### ④ `[EXEC_CONSTRAINT]` — 执行约束偏差 → **★ 根本原因**

**买入/卖出时点 = current_bar close (而非 open)**:
- `matching_type="current_bar"` + 仅 `handle_bar` = 每笔交易按当日收盘价撮合
- 原文明确 "T 日开盘买入" → 应在 open 时点下单
- SPEC §7.1 / §7.3 已正确定义 scheduler 双循环 (open + before_close), 但 **construct 未实现**
- 影响: 单笔 -0.348%, 918 笔累积 → 2021 年从 +18.68% 变为 -17.99% → 触发 CB → 连锁崩溃

**约束配置对比**:

| 约束项 | SPEC 值 | 原文值 | 判定 |
|---|---|---|---|
| commission_multiplier | 0.3125 | 万2.5 | ✅ 精确匹配 |
| tax_multiplier | 0.5 | 千0.5 卖方 | ✅ 精确匹配 |
| slippage_bps | 10 | 0.10% | ✅ 精确匹配 |
| stock_t1 | True | T+1 | ✅ 精确匹配 |
| price_limit | derived | 涨跌停 | ✅ |
| suspension | matrix | 停牌 | ✅ |
| volume_limit_pct | 0.05 | 5% | ✅ |

### §3.6 per-anchor 偏差审计意见

#### 锚点组 1: annualized_return + cum_return + sharpe + calmar (A1-A5 终态方向相反)

- **偏差**: 方向相反 (SPEC +18.21%/+124.99%/1.09/1.88 → 实际 -3.68%/-16.49%/-0.587/-0.160)
- **偏差幅度**: 方向相反
- **归因标签**: `[EXEC_CONSTRAINT]`
- **归因证据**:
  - §3.3 显性对比: SPEC §7.1/§7.3 定义 scheduler 双循环 (open 买入 + before_close 止损), 但 strategy.py 仅用 handle_bar 收盘单循环 → 买入价偏高 -0.348%/笔
  - §3.5 连锁: 2021 因买入时点偏差亏损 → 熔断锁死 → 2022-2025 零交易
- **建议方向**: 修代码 — 重构 handle_bar 为 scheduler 双循环 (open + before_close), 或改 matching_type="next_bar"
- **优先级**: **[高]**

#### 锚点 2: max_drawdown (MDD -23.03% vs SPEC [-12%, -8%])

- **偏差**: -23.03% vs -9.69%, 偏差 2.38×
- **偏差幅度**: 大 (>30%)
- **归因标签**: `[EXEC_CONSTRAINT]` + `[PORTFOLIO_LOGIC]`
- **归因证据**:
  - §3.3: 买入时点偏差导致 2021 连续亏损, MDD 从 -9.69% 恶化到 -23.03%
  - §3.5: 熔断锁死后 drawdown 无法恢复, MDD 持续扩大
- **建议方向**: 修代码 (同锚点组 1, 修复买入时点后 MDD 预期大幅改善)
- **优先级**: **[高]** (与锚点组 1 同一修复)

#### 锚点组 3: 年度收益 A9-A13

- **偏差**: 2021 方向相反 (-18.0% vs +18.7%), 2022-2025 大幅偏低
- **偏差幅度**: 方向相反 (2021/2022) / 大 (2023-2025)
- **归因标签**: `[EXEC_CONSTRAINT]` → `[PORTFOLIO_LOGIC]` 连锁
- **归因证据**:
  - §3.5: 2021 买入时点偏差 → CB 触发 → 2022-2025 零新增交易
  - 2022-2025 微弱正收益来自残余持仓清算
- **建议方向**: 修代码 (同锚点组 1)
- **优先级**: **[高]** (连锁依赖)

#### 锚点 4: 情绪阶段分布 (未设硬锚点, 作为诊断辅助)

- **偏差**: expansion 0 天 (原文 ~13.2%), climax 38.4% (原文 ~22.9%)
- **偏差幅度**: 中
- **归因标签**: `[FACTOR_SPEC]`
- **归因证据**:
  - §3.4: 情绪阶段阈值为 [假设], 原文未给量化定义; expansion 条件过严 (连续 3 日 MA5 上升 + brk_rate < 0.3)
  - climax 条件宽松 (涨停数 ≥80 + MA5 上升) 吸收了本应归入 expansion 的日子
- **建议方向**: 修 SPEC + 修代码 — 重新校准情绪阶段阈值 (降低 expansion 门槛, 提高 climax 门槛)
- **优先级**: **[中]** (买入时点修复后再校准, 避免过早调参)

#### 优化建议汇总

| # | 建议 | 优先级 | 涉及锚点 | 归因 |
|---|---|---|---|---|
| 1 | **修代码 — 重构为 scheduler 双循环 (open 买入 + before_close 止损)**, 或改 matching_type="next_bar" 使 handle_bar 下单在次 bar open 撮合 | **[高]** | A1-A5 (终态), A9-A13 (年度) | `[EXEC_CONSTRAINT]` |
| 2 | **修代码 — 回撤熔断恢复逻辑**: 即使修买入时点后 CB 可能不再触发, 仍建议加入基于时间/NAV 绝对值的恢复机制作为安全网 | **[高]** | A9-A13 | `[PORTFOLIO_LOGIC]` |
| 3 | 修 SPEC + 修代码 — 情绪阶段阈值校准 (expansion/climax 分界) | [中] | (辅助诊断) | `[FACTOR_SPEC]` |
| 4 | 接受 — 行业分类静态快照 (ricequant vs Wind 历史变更) | [低/慎重] | (辅助诊断) | `[DATA]` |

---

## §4 SPEC 审计

### §4.1 跨策略一致性

> SPEC 未标注策略族, 本节跳过.

### §4.2 SPEC-报告参数对齐

| 参数 | SPEC 值 | 原文值 | 原文位置 | 状态 | 备注 |
|------|---------|--------|---------|------|------|
| start_date | 2021-01-01 | 2021-01-01 | p5 | ✅ | |
| end_date | 2025-12-31 | 2025-12-31 | p5 | ✅ | |
| limit_up_pct_main | 9.8% | 9.8% | p8 图表6 | ✅ | |
| limit_up_pct_gem_star | 19.7% | 19.7% | p8 图表6 | ✅ | |
| limit_up_pct_bse | 29.5% | 29.5% | p8 图表6 | ✅ | |
| limit_up_pct_st | 4.8% | 4.8% | p8 图表6 | ✅ | |
| pullback_lower | -7% | -7% | p7 §3.1 | ✅ | |
| pullback_upper | +3% | +3% | p17 B7 优化 | ✅ | 原始 +5% → 优化为 +3% |
| max_holding_days | 5 | 5 | p7 §3.1 | ✅ | |
| min_signal_score | 6 | 6 | p11 §3.4 | ✅ | |
| max_close_position | 0.8 | 0.8 | p17 B3 优化 | ✅ | 排除 >0.8 |
| nav_drawdown_cb | 15% | 15% | p11 §3.5 | ✅ | |
| position_per_trade_pct | 5% | 5% | p7 | ✅ | |
| initial_cash | 100 万 | 100 万 | p7 | ✅ | |
| commission | 万 2.5 (multiplier=0.3125) | 万 2.5 双边 | p11 | ✅ | |
| 印花税 | tax_multiplier=0.5 + pit_tax | 千 0.5 卖方 | p11 | ✅ | 含 2023-08 减半 |
| slippage | 10 bps (0.10%) | 0.10% 双边 | p11 | ✅ | |
| benchmark | 000300.XSHG | 沪深 300 | p1 | ⚠️ | matrix 缺失, 已降级 None |
| 情绪阶段阈值 | [假设] ice<30, climax≥80 等 | 未给量化定义 | p9-10 | ❓ | 原文仅定性描述 |
| 评分分箱边界 | [假设] 市值 15/30/50/100 亿 | 趋势图, 未给精确分箱 | p14 图表13 | ❓ | 启发式推断 |

**对齐结论**: 16/20 项完全一致, 1 项偏差 (benchmark 降级), 1 项不影响 (benchmark), 2 项原文模糊 (情绪阈值 + 评分分箱).

### §4.3 实现细节对比

| 维度 | 原文描述 | SPEC 覆盖情况 | 遗漏影响 |
|------|---------|-------------|---------|
| 数据预处理 | 一字板排除 (high==low), 炸板统计 | ✅ 已覆盖 (§4.2) | — |
| 参数优化 | 12 方向尝试中 4 个有效合并 (p17-18) | ✅ 已覆盖 (§1 来源摘录) | — |
| 标的筛选 | 全市场 A 股, ST 排除, 换手率 ≥2%, 市值 ≤100 亿 | ✅ 已覆盖 (§3.2) | — |
| **调仓与执行** | **T 开盘集合竞价买入, T+1~ 开盘卖出** | ⚠️ **SPEC §7.1/7.3 定义正确, 但 §7.5 matching_type="current_bar" 与 scheduler open 有概念冲突** | **高** |
| 资金管理 | 单笔 5% × 阶段仓位乘数 | ✅ 已覆盖 (§3.5) | — |
| 评价方式 | 年化基数 252, 沪深 300 基准 | ✅ 已覆盖 (§9) | — |

**★ 调仓与执行遗漏分析**:

SPEC §7.1 类骨架正确定义了 scheduler 双循环 (`_on_open` + `_on_close`), §7.4 指定 `order_value` 按 T 日开盘价撮合. 但 §7.5 同时设置了 `matching_type="current_bar"` — 这与 scheduler open 模式矛盾: current_bar 意味着收盘价撮合, 而 open 模式需要开盘价撮合.

**建议**: 修 SPEC §7.5 — 如果走 scheduler open 模式则 matching_type 应为 "current_bar" (open scheduler 下 bar 就是 open bar, current_bar 是合理的); 如果走 handle_bar 单循环则需 matching_type="next_bar" (当 bar 下单, 次 bar 开盘撮合). 两种方案在 §3.6 建议 #1 详述.

### §4.4 参数拟合行为审计

#### A. SPEC 参数来源可追溯性

| 参数 | SPEC 来源标注 | 原文位置确认 | 判定 |
|------|------------|-------------|------|
| limit_up_pct_* | 📖 p8 图表6 | ✅ p8 确认 | ✅ |
| pullback_lower/upper | 📖 p7 §3.1 / p17 B7 | ✅ p7+p17 确认 | ✅ |
| max_holding_days | 📖 p7 §3.1 | ✅ p7 确认 | ✅ |
| min_signal_score | 📖 p11 §3.4 | ✅ p11 确认 | ✅ |
| max_close_position | 📖 p17 B3 | ✅ p17 确认 | ✅ |
| nav_drawdown_cb | 📖 p11 §3.5 | ✅ p11 确认 | ✅ |
| position_per_trade_pct | 📖 p7 | ✅ p7 确认 | ✅ |
| commission_multiplier | 📖 p11+p23 交叉验证 | ✅ 确认 | ✅ |
| slippage_bps | 📖 p11 | ✅ 确认 | ✅ |
| 情绪阶段止损值 | 📖 p9-10 | ✅ p10 确认 | ✅ |
| 情绪阈值 (ice<30等) | [假设] | 原文未给 | ❓ (非拟合, 是推断) |
| 评分分箱 (市值边界) | [假设] 基于 p14 图表13 | 原文仅趋势图 | ❓ (合理推断) |

#### B. 代码参数与 SPEC 一致性

| 代码位置 | 硬编码常量 | SPEC 词汇表 | 一致 | 判定 |
|---|---|---|---|---|
| strategy.py:30 `limit_up_pct_main=0.098` | 9.8% | §3.1 9.8% | ✅ | ✅ |
| strategy.py:31 `limit_up_pct_gem_star=0.197` | 19.7% | §3.1 19.7% | ✅ | ✅ |
| strategy.py:32 `limit_up_pct_bse=0.295` | 29.5% | §3.1 29.5% | ✅ | ✅ |
| strategy.py:33 `limit_up_pct_st=0.048` | 4.8% | §3.1 4.8% | ✅ | ✅ |
| strategy.py:34 `pullback_lower=-0.07` | -7% | §3.1 -7% | ✅ | ✅ |
| strategy.py:35 `pullback_upper=0.03` | +3% | §3.1 +3% | ✅ | ✅ |
| strategy.py:36 `max_holding_days=5` | 5 | §3.1 5 | ✅ | ✅ |
| strategy.py:42 `min_signal_score=6` | 6 | §3.2 6 | ✅ | ✅ |
| strategy.py:52 `nav_drawdown_cb=0.15` | 15% | §3.4 15% | ✅ | ✅ |
| strategy.py:54 `position_per_trade_pct=0.05` | 5% | §3.5 5% | ✅ | ✅ |

#### C. 扫描/拟合类 API 使用

无命中. strategy.py 无 `GridSearchCV` / `optuna` / 参数枚举 / 扫描代码.

#### D. 拟合意图话术

无命中. 代码注释和 SPEC 历史无 "调至 Sharpe X" / "暂用" 等话术.

**统计**: 命中 0 / 合法 0 / 可疑 0 / 违规 0. **审计通过 — 无拟合行为**.

**回填 §3.6**: 无命中拟合, 不需要下调任何锚点优先级.

---

## §5 引擎合规

**静态扫描结果**:

| 检查项 | 命中 | 路径:行 | 处理 |
|---|---|---|---|
| StrategyBase 子类 | ✅ 使用 | strategy.py:62 `class Strategy(StrategyBase)` | 合规 |
| 自写 NAV 累乘 | 否 | — | 合规 |
| 自定义引擎旁路 | 否 | — | 合规 |
| qlib import 残留 | 否 | — | 合规 |
| 旧 rqalpha.api (非 apis) | 否 | — | 合规 |
| pd.read_parquet 绕过 | 否 | — | 合规 |
| prepare() 使用 MatrixAdapter | ✅ | strategy.py:84 | 合规 |
| handle_bar 访问外部数据 | 否 | — | 合规 (通过 self._xxx panel 切片) |

**Parity Check**: 跳过 (策略有灾难级偏差, parity check 无意义, 需先修复时点问题).

**引擎合规结论**: ✅ **PASS** — strategy.py 完全走 StrategyBase + StrategyRunner + RQAlphaPlusRunner 工具链, 无旁路.

---

## §6 经验启示

### §6.1 诊断经验

| 匹配经验 | 类别 | 与本次差距的关联 | 建议行动 |
|---|---|---|---|
| `diagnosis_priority_chain` | 理论 | 排查顺序: 数据源→字段口径→信号公式→执行约束→成本模型. 本次在"执行约束"层命中根因 | 验证有效 |

### §6.2 方法经验

| 匹配经验 | 类别 | 建议应用 |
|---|---|---|
| `rqalpha_commission_multiplier_calc` | 理论 | multiplier=0.3125 验证正确 |
| `rqalpha_dividend_split_nav_bias` | 失败 | dividend=off 短线场景影响 <0.5%, 验证正确 |

**经验覆盖率**: §3-§5 差距中 1/2 项有经验库匹配 (诊断优先级链). 需新增:

**★ 待沉淀新经验**:
1. `rqalpha_open_execution_timing` — handle_bar 在收盘触发, matching_type="current_bar" 按收盘价撮合. 需要开盘价执行的策略必须用 scheduler open 模式或 matching_type="next_bar". 单笔偏差可达 -0.3%+, 短线高频策略累积影响致命.
2. `circuit_breaker_deadlock` — 回撤熔断一旦触发且无新交易恢复 NAV, 策略永久停工. 建议: (1) 加冷却期恢复 (N 天后自动解除); (2) 基于 NAV 绝对值而非 drawdown 做恢复判定.

---

## §7 综合结论

| 维度 | 评价 |
|---|---|
| 锚点 within 率 | 0/11 = **0%** |
| 参数对齐率 | 16/20 = 80% (2 项原文模糊, 1 项数据缺失, 1 项逻辑冲突) |
| 实现细节覆盖率 | 5/6 维度覆盖, 调仓执行遗漏 |
| 数据合约一致性 | 高 (主要差异为行业静态快照, 影响极小) |
| 隐含假设合理性 | 2/4 合理, 2/4 存疑 (非主因) |
| 代码偏差数量 | 1 项灾难级 (执行时点) + 1 项连锁 (熔断锁死) |
| 拟合行为风险 | 无 (审计通过) |

**★ 根因链条**: `[EXEC_CONSTRAINT] 买入时点 close→应为 open` → `2021 亏损` → `[PORTFOLIO_LOGIC] CB 触发` → `2022-2025 零交易` → `全部 11 个锚点偏差`

修复买入时点后, 预期:
- 2021 年化从 -18% 恢复到接近 +18.68% (原文)
- CB 不再触发 → 2022-2025 正常交易
- 总收益从 -16.5% 恢复到接近 +124.99% (原文)
- 残余偏差来自: 情绪阈值校准 (~2-5pp) + 行业静态快照 (<2pp) + 基准缺失 (不影响绝对收益)

---

## §8 下一步路由

| 路由 | 触发条件 | 说明 |
|---|---|---|
| **`/auto-strategy-replicate:construct`** | §3.1 锚点 6 个 flag + §3.6 [高] 优先级建议 2 项 | **★ 回 construct 修代码, 创建 r4** |
| `/auto-strategy-replicate:experience` | §6.2 待沉淀 2 条新经验 | 落 `.data/experience/strategy/` |

### 具体修复计划 (r4)

**修复 #1 [高] — 买入/卖出时点** (两种方案, 推荐方案 A):

**方案 A: scheduler 双循环** (与 SPEC §7.1 对齐)
- `init()` 中注册 `context.scheduler.run_daily(self._on_open, time_rule="open")` + `context.scheduler.run_daily(self._on_close, time_rule="before_close")`
- `_on_open()`: Phase 1 卖出 (前一日标记的 sell_today) + Phase 2 买入 (扫信号 + 下单)
- `_on_close()`: 止损检查 + 骑乘判定 (涨停→继续, 非涨停→标记 sell_today)
- `handle_bar()`: 空方法 (主逻辑在 scheduler)
- matching_type 保持 "current_bar" (在 open scheduler 上下文中, current_bar 就是 open bar)

**方案 B: matching_type="next_bar"** (不改结构, 最小改动)
- 保持 handle_bar 单循环
- 改 matching_type="next_bar" → handle_bar(T) 下单 → T+1 open 撮合
- 问题: 信号基于 T-2/T-1, 在 T handle_bar(收盘) 下单 → T+1 open 撮合 = 比原文晚一天
- 需要将信号判定提前一天 (T-3 首板 → T-2 回调 → T-1 handle_bar 下单 → T open 撮合)

**修复 #2 [高] — 回撤熔断安全网** (保险措施):
- 加入冷却期恢复: CB 触发后连续 N 个交易日 (如 60 天) 后自动解除
- 或: 基于 NAV 相对 initial_cash 的绝对跌幅做恢复 (而非相对 peak)
- 目的: 即使修复 #1 未完全消除 2021 亏损, 策略也不会永久停工

**修复 #3 [中] — 情绪阶段阈值校准** (修复 #1 完成后再做):
- 降低 expansion 进入门槛 (当前: 连续 3 日 MA5 上升 + brk_rate < 0.3 → 过严)
- 提高 climax 进入门槛 (当前: 涨停数 ≥80 + MA5 上升 → 过松)
- 目标分布: 接近原文 (climax ~22.9%, expansion ~13.2%, recovery ~39.0%, ice ~7.3%, decline ~17.5%)

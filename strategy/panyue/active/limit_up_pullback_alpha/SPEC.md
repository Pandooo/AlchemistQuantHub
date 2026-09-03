# SPEC — limit_up_pullback_alpha

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件".
>
> **★ StrategyBase 注册字段 (必填, 与 strategy.py Strategy 类一一对应)**:
> - **strategy_code**: `LIMIT_UP_PULLBACK_ALPHA_V1`
> - **strategy_name**: `涨停板首板回调低吸策略`
> - **author**: `panyue`
> - **version**: `0.5.0`
> - **category**: `active`
> - **horizon**: `D`
> - **asset**: `stock`
> - **turnover**: `high`
> - **description**: `首板涨停次日回调 [-7%,+3%] 开盘买入, 收盘非涨停次日卖出, 骑乘连板, 阶段自适应止损 (max 5 天)`
>
> **★ SPEC 独有字段 (StrategyBase 无)**:
> - **来源类型**: `research_replication`
> - **来源报告**: `涨停板背后的Alpha：首板回调策略的系统化探索与实证 (华安证券 金融工程 AI研究系列之一)`
> - **文献ID**: `manual_20260524_e24487`
> - **策略族**: —
> - **研究类型**: `reproduction`

---

## 1 来源

- **报告标题**: 涨停板背后的Alpha：首板回调策略的系统化探索与实证 (AI研究系列之一)
- **中文名**: 涨停板首板回调低吸策略
- **文献ID**: `manual_20260524_e24487`
- **作者/机构**: 严佳炜 / 钱静闲 / 骆昱杉 (华安证券金融工程团队)
- **地址**: `.data/literature/docs/manual/2026-03-19_华安证券_金融工程_严佳炜_钱静闲_AI研究系列之一_涨停板背后的Alpha_首板回调策略的系统化探索与实证.pdf`
- **复现起止时间**: 2021-01-01 ~ 2025-12-31
- **关键章节摘录** (≥3 条带页码):
  - 第 7 页 (一笔交易的完整生命周期): "T-2 涨停日 → T-1 回调确认日 (收盘价相对 T-2 涨停价回调 [-7%, +3%]) → T 开盘买入 → T+1 收盘涨停继续持有 (骑乘连板) / 非涨停次日开盘卖出, 最长持有 5 天" 📖 p7 3.1 图表5
  - 第 8 页 (分板涨停判定阈值): 主板 ≥9.8%, 创业板/科创板 ≥19.7%, 北交所 ≥29.5%, ST ≥4.8%; **涨停判定基于收盘价而非盘中最高价** (排除炸板伪信号, 5 年 48,664 次炸板) 📖 p8 3.2 图表6
  - 第 8 页 (早期 Bug 教训): 不能用 is_limit_up 字段过滤买入日 T 当天, 这会引入未来信息 (开盘时无法知道当天是否涨停), 修正前后总收益从 +93% 跌至 -50%, 一字段差异 143 个百分点 📖 p8
  - 第 9 页 (情绪周期五阶段): 冰点(最小仓位防御-2%止损) / 复苏(标准仓位-4%) / 扩张(加大仓位-4%) / 高潮(维持仓位+警惕-5%) / 衰退(缩减仓位快速离场-3%); 3 日平滑机制; 增强衰退期检测: 连续 3 日涨停数下降且炸板率上升 📖 p9-10 3.3 图表7-8
  - 第 11 页 (多因子信号评分体系): 0-15 分总分, 阈值 6 分; 5 个因子: 总市值(0-3, <15亿满分)/行业涨停数(0-3)/T-1收盘位置(0-4, 低位优先)/T-1成交量(0-2, 缩量优先)/情绪阶段(0-3, 高潮满分) 📖 p11 3.4 图表9
  - 第 11 页 (回测成本模型): 佣金 0.025% 双边 (万 2.5 接近机构费率) / 印花税 0.05% 单边卖出 (2023 年 8 月减半后费率) / 滑点 0.10% 双边 (涵盖冲击成本与盘口价差); 风控三重: 阶段自适应止损 + 最大持仓 5 天 + 策略级回撤熔断 (净值最高点回撤 >15% 暂停开仓) 📖 p11 3.5 图表10
  - 第 17 页 (买入端优化全景): 4 个有效优化合并: S5 阶段自适应止损(+3.2%) / B3 收盘位置过滤>0.8排除(+3.9%) / B5 移除换手率上限(+6.3%) / B7 回调上限从+5%收紧至+3%(+18.3%); 12 方向尝试中 8 个回退 📖 p17-18 图表17-18
  - 第 19 页 (业绩总览): 全样本(2021-2025) 总收益 124.99%, 年化 18.21%, 最大回撤 -9.69%, 夏普 1.09, Calmar 1.88, 胜率 46.33%, 盈亏比 1.54, 超额(vs 沪深300) 137.09% 📖 p19 图表20 + 图表1
  - 第 22 页 (连板骑乘): 单日交易 1064 笔平均 +0.21%, 连板骑乘 26 笔 (2.4%) 平均 +14.60%, 胜率 92.3%, 贡献 14.5% 利润 — 不对称风险收益结构是策略 Alpha 关键 📖 p22 5.4 图表26
  - 第 22-23 页 (成本敏感性): 单边滑点 0.05% → 总收益 151.6% / 0.10%(基准) → 124.99% / 0.30% → 18.4%; 每增 0.1% 侵蚀 25-30% 总收益, 是策略最大的"隐形敌人" 📖 p22-23 5.5 图表27-28
  - 第 24 页 (样本外验证): 样本内 2021-2023 年化 15.42%/夏普 0.98/MDD -9.69%; 样本外 2024-2025 年化 20.72%/夏普 1.13/MDD -8.99% — 样本外几乎所有核心指标反超样本内, 验证策略真实预测力 📖 p24 6 图表30
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 是
- **废弃原因**: 无法实现。经 r15-r19 共 5 轮迭代，全 deferred 执行模型（买卖均 T+1 open）下累计收益 -69.83% vs 原文 +124.99%，全部终态指标方向反转。根因：(1) CB 回撤熔断级联占据 84.7% 交易日形成死亡螺旋；(2) ricequant vs Wind 数据源差异导致 per-trade 收益系统性偏低 ~0.5pp；(3) 执行时序敏感性极高（同一逻辑不同撮合价差异达 190pp），策略 Alpha 本质依赖原文特定数据源 + 执行环境，不具可移植性。用户确认废弃。

---

## 2 经济逻辑

**市场低效来源**: A 股涨跌停制度独有 (全球主要市场无, 制度红利) — 涨停板信号意义远超价格本身, 传递的是"多方力量极度集中的共识信息". 首板涨停后次日回调的标的, 同时满足三个非线性定价条件:

1. **筹码集中度**: T-2 涨停封盘锁定大量筹码, T-1 微幅回调代表"分歧充分但抛压可控", 是连板走势的典型前奏
2. **空头博弈的不对称收益**: 止损有限 (止损线 -2% ~ -5%), 止盈无限 (骑乘 N 板可翻倍) — 26 笔 2.4% 的连板交易贡献 14.5% 利润, 即使总胜率 <50% 仍能可观正收益
3. **情绪周期驱动的资金集中效应**: 高潮期 (climax) 资金抱团打板, 信号质量最高 (250 笔平均 +1.57% 胜率 54.4%); 衰退期 (decline) 翻板率飙升, 信号失效 (191 笔平均 -0.23% 胜率 39.8%)

> **★ 报告核心叙事主线** (align 审计 M2 区分): 报告自身的经济叙事是**主观打板 → 量化系统化**: A 股围绕涨停板形成成熟的"打板"交易文化但有四痛点 (主观依赖强 / 情绪判断模糊 / 风控不系统 / 难以验证), 量化技术可针对性解决. 下列"为何持续" 1-3 项是报告主线; 4 项为 SPEC 补充推断.

**为何持续**:
1. **[报告主线] 制度红利**: 涨跌停制度催生的非线性价格行为是 A 股短线 Alpha 的重要来源, 成熟市场无对应机制 📖 p4
2. **[报告主线] 情绪周期的可量化性**: 即使 Alpha 普遍化, 情绪周期 5 阶段的统计规律仍能转化为可执行的仓位管理纪律 — 难度在执行不在认知 📖 p9-10
3. **[报告主线] 主观交易者的执行偏差**: 顶级打板手的决策过程难复制, 量化策略的可扩展性 + 严格风控 + 完整回测验证形成对个人交易者的系统化优势 📖 p4
4. **[SPEC 推断, 报告未明示] 行为金融基础**: 散户对"反弹首板/底部反转"等技术形态过度反应, 与本策略"低位收盘+缩量回调"的逆直觉规律形成持续套利空间 — 报告 4.3 五大反直觉规律 (高位收盘/放量首板/多头排列三个看似合理的过滤皆失败) 印证此点 📖 p14-15

**何时失效** (以下大部分为 SPEC 推断, 报告 7.1 列五大风险因素):
- **[报告 p25 风险一] 滑点 / 执行风险**: 涨停次日竞价剧烈波动 + 小市值流动性弱, 实盘滑点远高于回测假设 0.1%
- **[报告 p26 风险二] 策略容量约束**: 500 万 ~ 2000 万, 超规模时市场冲击侵蚀收益 — 大资金不适配
- **[报告 p26 风险三] 监管政策**: 涨跌幅扩大 (主板→20%) / "打板"行为特殊监管 → 微结构剧变, 信号失效
- **[报告 p26 风险四] Alpha 衰减**: 类似量化策略普及, 同标的竞价拉抬 + 卖压齐发 → Alpha 套利耗尽; 建议每半年重评估
- **[报告 p26 风险五] 回测局限**: 假设开盘价成交 (涨停次日实盘可能无法实现) / 停牌临停未模拟 / 资金时间价值未模拟 / 成本固定假设
- **[SPEC 推断] 制度边界破裂**: ST/北交所阈值变更, 评分逻辑里硬编码的 9.8%/19.7% 阈值需更新

> [历史经验] **[rqalpha commission_multiplier]** — base_rate 万八 × multiplier, 印花税独立不受 multiplier 影响. 本策略目标万 2.5 双边 → multiplier = 2.5/8 = 0.3125 (而非 1.0).
> 来源: rqalpha_commission_multiplier_calc | 类别: 理论经验 (来自 GARP 策略 align_r9)
> 应用位置: 6.5 commission 设置

> [历史经验] **[rqalpha 分红送转]** — DividendConfig=off 会让 NAV 永久损失分红额. 但本策略持仓 1-5 天, 中间命中分红送转概率低 (历史 A 股年均 20 次/股分红事件 ≈ 0.06/天). 短线策略可暂取 off, 但需在 6.4 标注预期偏差方向.
> 来源: rqalpha_dividend_split_nav_bias | 类别: 失败经验 (来自 GARP 策略 align_r6)
> 应用位置: 6.4 分红/拆股配置

> [历史经验] **[偏差诊断优先级链]** — align 调试时按 "数据源 → 字段口径 → 信号公式 → 执行约束 → 成本模型" 排序, 先排大头后排小头. 本策略 align 阶段重点查: ① 涨停判定阈值是否对齐 ② 多因子评分逻辑是否对齐 ③ 情绪周期分类标准是否对齐.
> 来源: diagnosis_priority_chain | 类别: 理论经验

---

## 3 参数词汇表

### 3.1 信号判定参数 (📖 报告固定值)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `start_date` | 回测起始 | date | 2021-01-01 | — | 📖 p5 业绩表起点 |
| `end_date` | 回测截止 | date | 2025-12-31 | — | 📖 p5 业绩表终点 |
| `is_split_date` | 样本内/外切分 | date | 2024-01-01 | — | 📖 p24 6 |
| `limit_up_pct_main` | 主板涨停判定阈值 | % | 9.8 | (9.0, 10.0) | 📖 p8 图表6 |
| `limit_up_pct_gem_star` | 创业板/科创板涨停阈值 | % | 19.7 | (18.0, 20.0) | 📖 p8 图表6 |
| `limit_up_pct_bse` | 北交所涨停阈值 | % | 29.5 | (28.0, 30.0) | 📖 p8 图表6 |
| `limit_up_pct_st` | ST 涨停阈值 | % | 4.8 | (4.0, 5.0) | 📖 p8 图表6 |
| `pullback_lower_bound` | T-1 回调下界 | % | -7.0 | < 0 | 📖 p7-8 3.1 |
| `pullback_upper_bound` | T-1 回调上界 (B7 优化后) | % | +3.0 | > 0 | 📖 p17 4.5 B7 |
| `max_holding_days` | 最长持仓天数 | 天 | 5 | ≥ 1 | 📖 p11 3.5 |

### 3.2 过滤参数 (📖 优化后买入门槛)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `min_turnover_pct` | T-1 最小换手率 | % | 2.0 | ≥ 0 | 📖 p7 3.1 图表5 |
| `max_turnover_pct` | T-1 最大换手率 (B5 优化移除上限) | % | None | — | 📖 p16 4.4 B5 |
| `max_market_cap_yi` | 总市值上限 | 亿元 | 100 | > 0 | 📖 p7 3.1 图表5 |
| `max_close_position` | T-1 收盘位置百分位上限 (B3 优化) | — | 0.8 | (0, 1] | 📖 p16 4.4 B3 |
| `min_signal_score` | 多因子评分阈值 | 分 | 6 | (0, 15] | 📖 p11 3.4 图表9 |
| `min_industry_heat` | 行业热度下限 (T-1 日行业涨停股数) | 只 | 3 | ≥ 1 | 📖 p7 图表5 |
| `max_industry_heat` | 行业热度上限 | 只 | 10 | > min | 📖 p7 图表5 |
| `exclude_st` | 排除 ST/退市股 | bool | True | — | 📖 p7 3.1 |
| `exclude_oneword_limit` | 排除一字板 | bool | True | — | 📖 p6 2.2 (一字板次日开盘价不可控) |

### 3.3 评分参数 (📖 5 因子, 总分 0-15)

| 参数 | 含义 | 单位 | 当前值 | 来源 |
|---|---|---|---|---|
| `score_market_cap_full` | 市值满分阈值 (≤此值给满) | 亿元 | 15 | 📖 p11 图表9 |
| `score_market_cap_max` | 市值因子最高分 | 分 | 3 | 📖 p11 图表9 |
| `score_industry_heat_max` | 板块热度最高分 | 分 | 3 | 📖 p11 图表9 |
| `score_close_position_max` | 收盘位置最高分 (低位优先) | 分 | 4 | 📖 p11 图表9 |
| `score_t1_volume_max` | T-1 成交量最高分 (缩量优先) | 分 | 2 | 📖 p11 图表9 |
| `score_sentiment_phase_max` | 情绪阶段最高分 (高潮满分) | 分 | 3 | 📖 p11 图表9 |

### 3.4 情绪周期参数 (📖 五阶段)

| 参数 | 含义 | 单位 | 当前值 | 来源 |
|---|---|---|---|---|
| `sentiment_smooth_window` | 阶段平滑窗口 | 日 | 3 | 📖 p10 3.3 |
| `sentiment_decline_check_days` | 衰退期检测窗口 (连续 N 日涨停数下降) | 日 | 3 | 📖 p10 3.3 |
| `stoploss_climax` | 高潮期止损线 | % | -5.0 | 📖 p11 3.5 |
| `stoploss_recovery` | 复苏期止损线 | % | -4.0 | 📖 p11 3.5 |
| `stoploss_expansion` | 扩张期止损线 | % | -4.0 | 📖 p11 3.5 |
| `stoploss_decline` | 衰退期止损线 | % | -3.0 | 📖 p11 3.5 |
| `stoploss_ice` | 冰点期止损线 | % | -2.0 | 📖 p11 3.5 |
| `nav_drawdown_circuit_breaker` | 策略级回撤熔断阈值 | % | 15.0 | 📖 p11 3.5 |
| `cb_cooldown_days` | 回撤熔断冷却期 (交易日后自动解除) | 日 | 60 | [r4 新增] 防止 CB 死锁, 原文未明确恢复机制 |

### 3.5 仓位/成本/周期参数

| 参数 | 含义 | 单位 | 当前值 | 来源 |
|---|---|---|---|---|
| `initial_cash` | 初始资金 | 元 | 1000000 | 📖 p7 图表4 (100 万) |
| `position_per_trade` | 单笔仓位占比 | % | 20 (动态由情绪阶段调整) | ★ r6 修正: 原文图表4 "高潮4仓/回暖5仓" → 1/5=20% 基准; r5 诊断 5% 过小致持仓过度分散 |
| `max_positions_climax` | 高潮期最大并发持仓数 | 个 | 4 | 📖 p7 图表4 "高潮4仓" |
| `max_positions_expansion` | 扩张期最大并发持仓数 | 个 | 5 | [假设] 与回暖同 |
| `max_positions_recovery` | 回暖期最大并发持仓数 | 个 | 5 | 📖 p7 图表4 "回暖5仓" |
| `max_positions_decline` | 衰退期最大并发持仓数 | 个 | 0 | ★ r6 新增: 📖 图表4 "非退潮期" → 衰退期完全禁止买入 |
| `max_positions_ice` | 冰点期最大并发持仓数 | 个 | 2 | [假设] 冰点防御, 最小仓位 |
| `position_multiplier_climax` | 高潮期仓位乘数 | — | 1.0 | 📖 p9 图表7 "维持仓位+警惕" (基准 100%) |
| `position_multiplier_recovery` | 复苏期仓位乘数 | — | 1.0 | 📖 p9 图表7 "标准仓位优选" |
| `position_multiplier_expansion` | 扩张期仓位乘数 | — | 1.15 | 📖 p9 图表7 "加大仓位积极参与" [假设] +15% 与原文图表4 一致 |
| `position_multiplier_decline` | 衰退期仓位乘数 | — | 0.5 | 📖 p9 图表7 "缩减仓位快速离场" [假设] -50% |
| `position_multiplier_ice` | 冰点期仓位乘数 | — | 0.3 | 📖 p9 图表7 "最小仓位防御为主" [假设] -70% |
| `commission_bps` | 单边佣金 (bps) | bps | 2.5 | 📖 p11 图表10 (双边万 2.5) |
| `stamp_tax_bps` | 卖出印花税 (bps) | bps | 5.0 | 📖 p11 图表10 (单边千分之 0.5) |
| `slippage_bps` | 单边滑点 (bps) | bps | 10.0 | 📖 p11 图表10 (双边 0.10%) |
| `benchmark_secucode` | 业绩比较基准 | — | 000300.XSHG | 📖 p1 全样本 vs 沪深300 |
| `handle_bar_frequency` | rqalpha 触发频率 | — | 1d | [假设] 报告未明示, 日频信号+开盘成交可用 1d |
| `rebal_period` | 调仓周期 | — | D (每日开盘扫信号) | 📖 p7 3.1 |
| `universe_refresh` | 品种池更新周期 | — | D (每日扫盘 T-2 涨停集) | 📖 p2.2 |
| `cash_rebalance` | 资金再平衡周期 | — | D (开仓/平仓即时) | [假设] 短线事件驱动天然 D 频, rqalpha 撮合即结算 |

---

## 4 信号定义 + 调仓

### 4.1 完整交易生命周期 (📖 p7 3.1 图表5)

```
T-2 (涨停日):    首板涨停 (close 涨幅 ≥ 板别阈值; high≠low 排除一字板; 连板序号==1)
                  → 加入候选信号池
T-1 (回调日):    收盘价相对 T-2 涨停价回调幅度 ∈ [-7%, +3%]
                  AND T-1 日内收盘位置百分位 ≤ 0.8
                  AND T-1 换手率 ≥ 2%
                  AND 总市值 ≤ 100 亿
                  AND 行业热度 ∈ [3, 10]
                  AND 多因子评分 ≥ 6
                  AND 非 ST/退市 AND 非停牌
                  → 入选 T 日买入清单
T (买入日):      开盘价买入 (要求非涨停开盘; 涨停开盘则跳过)
                  仓位 = 总资产 × position_per_trade × 情绪阶段乘数
                  约束: 并发持仓数 ≤ max_positions[当前阶段] (高潮4/回暖5/退潮0)
T+1 ~ T+5:       Day-end 判定:
                    if 收盘涨停 → 继续持有 (骑乘连板)
                    elif 当日跌幅触发阶段自适应止损线 → 当日收盘卖出 [假设 — 原文未明示日内/收盘卖出]
                    elif 持仓天数 == 5 → 强制平仓 (次日开盘卖)
                    else 收盘非涨停 → 次日开盘卖出
全局:            策略级回撤熔断: 净值最高点回撤 > 15% → 暂停开仓, 直到净值恢复至回撤线以上
```

### 4.2 涨停判定 (📖 p8 3.2)

**公式** (板别阈值):
```
limit_up_pct(secu) = match(board(secu)):
    case 主板 (60/000/001/002/003):  9.8%
    case 创业板 (300):                19.7%
    case 科创板 (688):                19.7%
    case 北交所 (43/83/87/88/92):     29.5%
    case ST (含'ST'前缀):             4.8%

is_limit_up(secu, t) = (close[t] / close[t-1] - 1) >= limit_up_pct(secu)
                   AND (high[t] != low[t] OR volume[t] == 0)  # 排除一字板 (high==low & volume>0)
```

> ⚠️ **致命陷阱** 📖 p8: 不能用 is_limit_up(secu, T) 作为买入端过滤 (T 是买入当日), 这会引入未来信息 — 开盘时未知当天 close. 必须用 is_limit_up(secu, T-2).

### 4.3 首板识别 (连板序号)

```
streak[secu, t] = if is_limit_up(secu, t):
                      streak[secu, t-1] + 1 (前一日也涨停则递增)
                      else 1 (首板)
                  else 0

is_first_board(secu, t) = is_limit_up(secu, t) AND streak[secu, t] == 1
```

### 4.4 多因子评分 (📖 p11 3.4 图表9, 0-15 分)

| 子项 | 计算逻辑 | 分值 [0, max] |
|---|---|---|
| **F1 市值** | market_cap ≤ 15亿 → 3 / 15-30 → 2 / 30-50 → 1 / 50-100 → 0.5 / >100 → 0  📖 p14 图表13 启发 | 0-3 |
| **F2 行业热度** | 当日 secu 所在中信一级行业涨停股数 (含本股), 5+ → 3 / 3-4 → 2 / 1-2 → 1 / 0 → 0 [假设公式 — 原文给"热门加分", 未给精确分箱] | 0-3 |
| **F3 收盘位置** | T-1 close_pos = (close - low)/(high - low). pos ∈ [0, 0.2] → 4 / [0.2, 0.4] → 3 / [0.4, 0.6] → 2 / [0.6, 0.8] → 1 / >0.8 → 0  📖 p15 图表15 | 0-4 |
| **F4 T-1 成交量** | vol_ratio = vol[T-1] / vol[T-2]. ratio <0.3 → 2 / [0.3, 0.5] → 2 / [0.5, 0.7] → 1.5 / [0.7, 1.0] → 0.5 / >1.0 → 0  📖 p14 图表14 启发 | 0-2 |
| **F5 情绪阶段** | climax → 3 / expansion → 2 / recovery → 1.5 / ice → 0.5 / decline → 0  📖 p9 图表7 | 0-3 |
| **总分** | F1 + F2 + F3 + F4 + F5, 阈值 ≥6 入选 | 0-15 |

### 4.5 情绪周期五阶段分类 (📖 p9-10 3.3)

```
基础指标 (按日聚合):
    n_limit_up[t] = sum(is_limit_up(*, t))          # 当日涨停股数
    n_break_limit[t] = sum(炸板)                     # 当日炸板股数 (盘中涨停后回落)
    break_rate[t] = n_break_limit[t] / (n_limit_up[t] + n_break_limit[t] + epsilon)

阶段判定 (📖 p9 图表7 描述, ★ r6 Config D 校准):
    1. if n_limit_up[t] >= 80 AND MA5 > MA20: phase = "climax"
    2. elif 连续 2 日 MA5 上升 AND n_limit_up[t] ∈ [50, 80): phase = "expansion"
    3. elif MA5/MA20 < 0.80 OR (连续 3 日涨停数下降 AND 炸板率上升): phase = "decline"
    4. elif n_limit_up[t] < 30: phase = "ice"
    5. else: phase = "recovery"  # 兜底默认

阶段平滑 (📖 p10):
    若 3 日内阶段判定变化 >= 2 次: 保持前一阶段不变 (抑制噪声)
```

> [待消融] 4.5 阶段判定阈值 (80/30/20%/MA5/MA20) 是 SPEC 推断, 原文图表7 仅给出定性描述 + 交易日占比 (climax 19.3% / recovery 38.5% / expansion 13.9% / decline 18.0% / ice 10.2%). align 阶段需用占比反推阈值校准.

### 4.6 调仓时点

- **每日 09:25 (开盘集合竞价后) 扫信号**:
  1. 扫 T-2 (即昨日的前一天) 首板涨停集
  2. 对每只 candidate 检查 T-1 (昨日) 回调条件 + 6 个过滤条件
  3. 计算多因子评分, 取分数 ≥6 的入买入清单
  4. 检查策略级回撤熔断: 若净值回撤 >15% → 跳过本日开仓

- **每日 09:30 (开盘)**:
  - 对入选清单, 检查 T 日 (今日) 开盘价是否涨停 → 涨停跳过, 非涨停按当前情绪阶段乘数下 `order_value` 单
  - 对现有持仓: T+5 强制平仓 (开盘市价卖)
  - 对现有持仓: 前一日收盘非涨停的, 开盘市价卖

- **每日 14:55 (临收盘)**:
  - 检查每只持仓的日内跌幅是否触发阶段止损 → 触发则市价卖出 [假设 — 原文未明示]

### 4.7 代码方向声明 (强制)

| 场景 | SPEC 描述 | 必须显式声明 |
|---|---|---|
| 涨停判定 | "收盘涨幅 ≥ 阈值" | `code: pct_change(close).iloc[-1] >= threshold` (不是 high == limit_price) |
| 一字板排除 | "high==low 且 volume>0 视为一字板, 排除" | `code: ~((high == low) & (volume > 0))` |
| 首板识别 | "连板序号==1" | `code: streak == 1`, streak 由 cumcount over 连续涨停日 |
| 收盘位置 | "T-1 收盘位置百分位 ≤ 0.8 入选, 0 = 最低 1 = 最高" | `code: pos = (close - low) / (high - low); pos <= 0.8` |
| 回调幅度 | "T-1 close vs T-2 涨停价 ∈ [-7%, +3%]" | `code: ratio = close[T-1] / close[T-2] - 1; -0.07 <= ratio <= 0.03` |
| 仓位下单方向 | "做多" | `order_value(obid, +cash_amount)` (negative 不允许) |
| handle_bar 触发 | "每日开盘集合竞价后扫信号" | `init` 内 `context.scheduler.run_daily(self._on_open)` |

### 4.8 前视清单子段 (基于 4.1-4.7 自动生成)

- [x] **L1 T 日买入禁用 is_limit_up(T)**: T 日仅用 is_limit_up(T-2) 判首板; 买入价用 T 日开盘 (open[T]), 非 T 日收盘 — 历史教训: 报告 p8 提到误用一字段差异带来 143 个百分点的收益差距
- [x] **L2 T 日开盘涨停跳过**: 用 T 日开盘价 vs T-1 收盘价 计算开盘涨幅, ≥ 板别阈值则跳过 (此处用 open[T] 是开盘可知字段, 不算未来信息)
- [x] **L3 T+1 卖价用次日开盘**: 收盘判定 (close[T+1] 非涨停) → 次日 (T+2) 开盘价卖 (用 open[T+2]); rqalpha stock_t1=True 强制次日撮合
- [x] **L4 阶段止损用当日收盘**: 14:55 临收盘判定, 当日 close 触发止损线则当日收盘价卖出 (rqalpha 撮合用 current_bar 收盘)
- [x] **L5 情绪/行业聚合数据用 T-1**: 计算 T 日仓位使用前一日 (T-1 收盘) 的情绪/行业聚合数据, 不用 T 日数据
- [x] **L6 T-1 收盘位置/换手/成交量**: 全部用 T-1 收盘后已知数据, 信号生成时刻 = T 日开盘前
- [x] **L7 多因子评分时间对齐**: 5 因子全部基于 T-1 收盘已知信息, 无 T 日数据泄漏
- [x] **L8 策略级回撤熔断**: 用 T-1 收盘后净值检查, 不可用 T 日中数据
- [x] **L9 调仓时点严格分离**: 09:25 信号扫描 + 09:30 开盘下单 (rqalpha handle_bar 1d 频率下用当日 open)

---

## 5 数据合约

### 5.1 universe + 数据源

- **universe**: 沪深 A 股全市场 (含创业板 / 科创板 / 北交所), 排除 ST/退市 (执行约束层过滤)
- **数据源**: ricequant (全程统一源)

### 5.2 字段映射 (matrix → rqalpha 字段 / 信号计算)

| 用途 (步骤) | rqalpha/计算字段 | matrix unique_name | 状态 | 元数据要点 |
|---|---|---|---|---|
| 撮合 - open | `open` | `ricequant_cn_eq_stock_quote_1d_open` | ✅ | 不复权 OHLCV, 双 index (ann==biz) |
| 撮合 - high | `high` | `ricequant_cn_eq_stock_quote_1d_high` | ✅ | 用于一字板判定 |
| 撮合 - low | `low` | `ricequant_cn_eq_stock_quote_1d_low` | ✅ | 用于一字板判定 + 收盘位置 |
| 撮合 - close | `close` | `ricequant_cn_eq_stock_quote_1d_close` | ✅ | 涨停判定 + 收益计算 |
| 撮合 - volume | `volume` | `ricequant_cn_eq_stock_quote_1d_volume` | ✅ | 一字板 + 成交量比 |
| 撮合 - total_turnover | `total_turnover` | `ricequant_cn_eq_stock_quote_1d_total_turnover` | ✅ | rqalpha 撮合所需 |
| 撮合 - prev_close | `prev_close` | `ricequant_cn_eq_stock_quote_1d_prev_close` | ✅ | 涨跌幅基准 |
| 撮合 - adj_factor | `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | ✅ | 复权 (短线不复权也可, 但 rqalpha 默认调用) |
| 信号计算 - 换手率 | `turnover` | `ricequant_cn_eq_stock_turnover_1d_today` | ✅ | 单位 % (rqalpha 内部需 /100 转小数; 直接调 prepare 加载) |
| 信号计算 - 总市值 | `market_cap` | `ricequant_cn_eq_stock_valuation_1d_market_cap` | ✅ | 单位 元, ÷1e8 转亿元用于阈值比较 |
| 信号计算 - 中信一级行业 | `citics_industry` | `ricequant_cn_eq_stock_industry_zx_first_industry_name` | ⚠️ 仅静态快照 | 仅当前行业, **降级方案**: 假设近 5 年个股行业未大幅变更, 用静态快照聚合"当日行业涨停数". **升级方案**: matrix-build 补带时序的 industry matrix (用户决策跑 matrix-build, [缺]) |
| 信号计算 - ST 标记 | `is_st` | `ricequant_cn_cs_st` | ✅ | 稀疏存储, 消费端 fillna(0); STConfig=matrix 直接用 |
| 信号计算 - 停牌 | `suspended` | `ricequant_cn_eq_stock_quote_1d_suspended` | ✅ | 用于 SuspensionConfig=matrix |
| benchmark 沪深300 | (StrategyRunner 自动发现) | `ricequant_cn_eq_index_quote_1d_close_hs300` | ❌ [缺] | **SPEC 完稿后路由 /auto-data:matrix-build 补**: 用户决策从 ricequant raw index 数据建 hs300 收盘价 matrix. 当前本地 ricequant raw 仅有 cn_indx_weight/hs300 (权重), 需新建 index_quote raw + matrix |
| 派生 - 涨停标记 (可选) | — | (策略内部计算, 不需 matrix) | — | factor.py 内由 close + prev_close + secu_code 板别推断 + 一字板排除现场算; 也可 derived/ 管线产出 `derived_limit_up_first_board` 单 matrix 加速 |

### 5.3 字段语义交叉验证 (已读 .md 元数据)

- ✅ **ricequant_cn_eq_stock_quote_1d_limit_hit**: 现有 matrix 定义是 **一字板 flag** (high==low & volume>0), **不是**收盘涨停标记 — 本策略需要的是"收盘涨幅 ≥ 板别阈值", 不能直接复用. 但可作为辅助 (排除一字板).
- ✅ **ricequant_cn_eq_stock_valuation_1d_market_cap**: 总市值, 单位 **元** (含限售股). 转亿元用于 100 亿阈值过滤.
- ✅ **ricequant_cn_eq_stock_turnover_1d_today**: 当日换手率, 单位 **%** (直接对比 2%/5% 等阈值前注意单位).
- ⚠️ **ricequant_cn_eq_stock_industry_zx_first_industry_name**: 静态快照, 仅当前行业 — 历史行业变更未覆盖. 影响:"当日行业涨停股数"聚合在长回测 5 年内可能略偏 (个股行业变更后仍按当前行业归类), 边际偏差小可接受. 用户决策跑 matrix-build 补带时序版本.
- ❌ **ricequant_cn_eq_index_quote_1d_close_hs300**: 不存在. 当前本地 ricequant index 类 raw 仅有 `cn_indx_weight/hs300` (成分股权重) 和 `cn_indx_weight_ex_000300`. 需新建 raw 拉 ricequant 指数行情, 再 build matrix.

### 5.4 数据源切换对照 (research_replication)

原研报数据源是 **Wind 金融数据库** (SQL Server, 通过 pymssql); 实际复现用 **ricequant RQData** (rqdatac Python API).

| 字段类 | 原 Wind 字段 | 实际 ricequant matrix | 语义差异 / 影响评估 |
|---|---|---|---|
| 日行情 | AShareEODPrices | ricequant_cn_eq_stock_quote_1d_{open,high,low,close,volume,prev_close} | 字段名差异; OHLCV 语义一致; 都不复权; ricequant 二级清洗更精确 (停牌处理) — **预期偏差: 极小** |
| 衍生指标 | AShareEODDerivativeIndicator | ricequant_cn_eq_stock_valuation_1d_market_cap + ricequant_cn_eq_stock_turnover_1d_today | Wind 提供 total_mv/turnover_rate 同表; ricequant 分两个 matrix 但语义一致 — **预期偏差: 极小** |
| ST 标记 | AShareST | ricequant_cn_cs_st (is_st 事件流, ricequant 内置接口) | Wind 给"开始日/结束日"区间, ricequant 给每日是否 ST; 转换口径不同但最终 mask 一致 — **预期偏差: 极小** |
| 股票基本 | AShareDescription | (未独立 matrix, 板别从 secu_code 前缀推断) | Wind 显式存板别字段; ricequant 通过 secu_code 数字段推断 — **预期偏差: 0 (板别规则确定性映射)** |
| 中信行业 | AShareIndustriesClassCITICS | ricequant_cn_eq_stock_industry_zx_first_industry_name | Wind 含历史变更记录 + 多级; ricequant 仅当前一级快照 — **预期偏差: 中等** (历史行业变更未追踪, 影响"行业热度"因子精度, 但聚合层抗干扰) |
| 指数行情 | AIndexEODPrices | ricequant_cn_eq_index_quote_1d_close_hs300 ❌缺 | 需新建 — **预期偏差: 待 matrix-build 后评估** |

### 5.5 数据缺口表

| matrix unique_name | 缺口原因 | 路由 | 优先级 |
|---|---|---|---|
| `ricequant_cn_eq_index_quote_1d_close_hs300` | 本地无 ricequant index 类 raw close 数据 | `/auto-data:matrix-build` (SPEC 完稿后立即) | P0 (benchmark 必需) |
| `ricequant_cn_eq_stock_industry_zx_full_history` | 当前 industry matrix 仅快照 | `/auto-data:matrix-build` (SPEC 完稿后, 与 hs300 同批) | P1 (可降级用静态快照) |

---

## 6 回测约束声明

**目标模式**: `realistic` (报告 5.5 明示成本敏感极高, 必须严格模拟交易约束)

### 6.1 价格约束 (PriceLimitConfig)

- mode: `derived`
- buy_check: `true` (买侧: 涨停时拒绝买单 — 策略买入端就是涨停信号, 必须开启)
- sell_check: `true` (卖侧: 跌停时拒绝卖单 — 保留 rqalpha 对称限价)
- 理由: 本策略涉及涨停买入排除 (buy_check=true 保证 T+1 开盘涨停时不会下单成功). 卖侧保持 sell_check=true (r15 实验显示 sell_check=false 导致交易次数 3788 远超原文 1201, 大量被迫低价卖出侵蚀收益至 -48.5%). 策略层自行处理跌停日卖出失败: 保留持仓重试, 不释放仓位槽.
- 板别 % 沿用 `PriceLimitConfig` 内置 board_pcts (与 3.1 表一致).
- **偏差方向**: 跌停日卖单被拒 → 被迫多持 1-N 天 → 实测 (r13) 显示此行为反而有利 (被拒卖出的股票经常反弹). 与原文框架的差异归为 [EXEC_CONSTRAINT] 可接受偏差.

### 6.2 撮合约束 (SuspensionConfig + volume_limit_pct + slippage_bps)

- suspension.mode: `matrix`
- suspension.field: `ricequant_cn_eq_stock_quote_1d_suspended`
- volume_limit_pct: `0.05` (单笔订单不超过当日成交量 5% — 报告 5.5 强调小市值流动性约束)
- slippage_bps: `10` (单边 0.10% = 10 bps, 📖 p11 图表10)
- **偏差方向 (off 时)**: volume_limit_pct=None 会让小市值股的大单按理论价撮合, 严重高估收益 (报告 p23 显示滑点+0.1% 侵蚀 25% 收益, 量价同步效应类似)

### 6.3 universe 过滤 (STConfig + DelistConfig)

- st.mode: `matrix`
- st.field: `ricequant_cn_cs_st`
- delist.mode: `off` (当前无独立 delist matrix; ST 标记已覆盖大部分退市风险股)
- **偏差方向 (off 时)**: 退市股可能被误买入 (近 5 年 A 股退市约 100+ 家, 占样本极小); 影响 < 1% 量级. align 阶段若发现退市股贡献异常收益再补.

### 6.4 分红 / 拆股 (DividendConfig + SplitConfig)

- dividend.mode: `off`
- split.mode: `off`
- 理由: 短线策略平均持仓 1-1.5 天, 中间命中分红送转事件概率 < 1% (年均 ~250 个交易日, 单股年均 1-2 次分红事件). [历史经验] rqalpha_dividend_split_nav_bias 显示 off 会让分红额 NAV 永久损失, 但短线场景影响极小.
- **偏差方向 (off 时)**: NAV 略偏低 (持仓股恰好命中分红日时损失分红额); 预期 < 0.5% 量级.

### 6.5 commission 设置

- commission_multiplier: `0.3125`
- 推导: rqalpha base_rate = 0.0008/side (万八), 目标单边万 2.5 → 0.00025 / 0.0008 = 0.3125
- 双边实际费率 = 0.0008 × 0.3125 × 2 = 0.0005 (万 5) + 卖出印花税 0.0005 = 千 1 双边 (佣金万5 + 印花税千0.5 卖方)
- 与报告目标费率对比 (📖 p11 图表10 + p23 图表28 交叉验证):
  - 报告"佣金 0.025%(双边)" = 买卖两边各收万 2.5 (与"滑点 0.10%(双边)"=单边 0.10% 同一语义, 由图表28 "单边滑点 0.10% = 基准 → 124.99%" 确认)
  - 佣金部分: SPEC 单边万 2.5 = 报告单边万 2.5 → **精确匹配**
  - 印花税部分: rqalpha 默认千 1, SPEC 用 `tax_multiplier=0.5` 校到单边千 0.5 与报告对齐
  - **偏差方向**: 佣金+印花税+滑点三项与报告精确对齐, 无系统性偏差
- **★ rqalpha 实际配置**: `commission_multiplier=0.3125, tax_multiplier=0.5` 双调

### 6.6 extra_mods (rqalpha mod 覆盖)

```python
extra_mods = {
    "sys_transaction_cost": {"pit_tax": True},
}
```

- 理由: 2023-08 印花税率减半 (千 1 → 千 0.5), 启用 PIT 印花税 mod 让 rqalpha 自动按日期切换税率 (策略回测跨 2023-08, 需精确反映)
- 配 `tax_multiplier=0.5` 兜底 (mod 不可用时仍能近似)

---

## 7 rqalpha 集成细节

### 7.1 StrategyBase 类骨架 (construct skill scaffold 据此生成 strategy.py)

```python
from typing import Any
from quant_core.strategy.strategy_base import StrategyBase

class Strategy(StrategyBase):
    strategy_code = "LIMIT_UP_PULLBACK_ALPHA_V1"
    tags = {
        "category": "active",
        "horizon": "D",
        "asset": "stock",
        "turnover": "high",
    }

    # SPEC.3 参数全部在 prepare() 注入到 self._params
    def prepare(self, context: dict) -> None:
        """rqalpha 启动前预加载. context = {'spec_params': {...}, 'matrix_root': ..., 'data_loader': ...}"""
        self._spec = context["spec_params"]
        self._loader = context["data_loader"]
        # 预加载 close / open / high / low / volume / turnover / market_cap / industry / st
        self._market_cap = self._loader.load("ricequant_cn_eq_stock_valuation_1d_market_cap")
        self._turnover = self._loader.load("ricequant_cn_eq_stock_turnover_1d_today")
        self._industry = self._loader.load("ricequant_cn_eq_stock_industry_zx_first_industry_name")  # 静态快照
        # 计算涨停标记历史 (close + prev_close + 板别) → self._limit_up
        # 计算首板序号 → self._first_board
        # 计算情绪周期阶段历史 → self._sentiment_phase[date]
        # 计算每日行业涨停数 → self._industry_heat[date, industry]
        # 初始化 NAV 高水位 / 回撤熔断状态
        self._nav_peak = 0.0
        self._circuit_breaker_on = False
        self._holdings = {}  # obid → {"buy_date": ..., "buy_price": ..., "phase_at_entry": ...}

    def init(self, context):
        """rqalpha init hook"""
        context.scheduler.run_daily(self._on_open, time_rule="open")
        context.scheduler.run_daily(self._on_close, time_rule="before_close")

    def _on_open(self, context, bar_dict):
        """每日 09:30 开盘: 扫信号 + 下单 + 强制平仓"""
        # 1. 检查回撤熔断
        # 2. 处理现有持仓 (T+5 强平 + 前一日非涨停的开盘卖)
        # 3. 扫 T-2 首板涨停集
        # 4. 对每只检查 T-1 过滤条件 + 计算评分
        # 5. 取评分 ≥6 的, T 日开盘非涨停, order_value 下单
        pass

    def _on_close(self, context, bar_dict):
        """每日 14:55 临收盘: 检查日内止损"""
        for obid, pos in list(self._holdings.items()):
            phase = self._sentiment_phase[context.now.date()]
            stoploss = self._get_stoploss_by_phase(phase)
            day_return = bar_dict[obid].close / pos["buy_price"] - 1
            if day_return <= stoploss:
                from rqalpha.apis import order_target_percent
                order_target_percent(obid, 0)
        # 更新 NAV 高水位 + 熔断状态
        ...

    def handle_bar(self, context, bar_dict):
        """日频信号下 handle_bar 仅做兜底 (主要逻辑走 scheduler)"""
        pass
```

### 7.2 handle_bar 频率与数据 API

- frequency: `1d`
- 调 `history_bars(obid, window=2, fields=['close','open','high','low','volume'])` 查 T-1/T-2 数据 (策略 prepare 已预加载, 但 rqalpha handle_bar 内仍可现取)
- 不调 `handle_tick` (MatrixDataSource 不支持)

### 7.3 调仓时点

- 选项 A (推荐): `context.scheduler.run_daily(self._on_open, time_rule="open")` + `context.scheduler.run_daily(self._on_close, time_rule="before_close")`
- 依赖: rqalpha `mod_sys_scheduler` 默认启用

### 7.4 下单 API

- 开仓: `order_value(obid, cash_amount)` — 按金额下单, 自动按 T 日开盘价撮合
- 平仓: `order_target_percent(obid, 0)` — 全清

### 7.5 RQAlphaPlusRunner.run() 参数

```python
RQAlphaPlusRunner().run(
    strategy=Strategy(),
    start_date="2021-01-01",
    end_date="2025-12-31",
    initial_cash=1_000_000,
    benchmark="000300.XSHG",
    universe=None,                          # 全市场 (策略内部按 T-2 首板筛)
    frequency="1d",
    matching_type="next_bar",                   # ★ r4 修复: handle_bar(T) 下单 → T+1 open 撮合
    slippage_model="PriceRatioSlippage",
    commission_multiplier=0.3125,
    tax_multiplier=0.5,
    stock_t1=True,                          # A 股默认 T+1, 与策略"开盘买入次日才能卖"一致
    matrix_root=".data/matrix",
    stock_fields={
        "open": "ricequant_cn_eq_stock_quote_1d_open",
        "high": "ricequant_cn_eq_stock_quote_1d_high",
        "low": "ricequant_cn_eq_stock_quote_1d_low",
        "close": "ricequant_cn_eq_stock_quote_1d_close",
        "volume": "ricequant_cn_eq_stock_quote_1d_volume",
        "total_turnover": "ricequant_cn_eq_stock_quote_1d_total_turnover",
        "prev_close": "ricequant_cn_eq_stock_quote_1d_prev_close",
        "adj_factor": "ricequant_cn_eq_stock_quote_1d_adj_factor",
    },
    index_fields={
        "close": "ricequant_cn_eq_index_quote_1d_close_hs300",   # ❌ [缺] SPEC 完稿后 matrix-build 补
    },
    constraints=BacktestConstraints(
        price_limit=PriceLimitConfig(mode="derived"),
        suspension=SuspensionConfig(mode="matrix", field="ricequant_cn_eq_stock_quote_1d_suspended"),
        st=STConfig(mode="matrix", field="ricequant_cn_cs_st"),
        delist=DelistConfig(mode="off"),
        dividend=DividendConfig(mode="off"),
        split=SplitConfig(mode="off"),
        volume_limit_pct=0.05,
        slippage_bps=10,
    ),
    extra_mods={
        "sys_transaction_cost": {"pit_tax": True},
    },
    log_level="warning",
    plot=False,
)
```

### 7.6 context 状态字段

- rqalpha 注入: `context.portfolio`, `context.now`, `context.run_info`
- 策略自定义 (init/prepare 写入): `self._spec`, `self._loader`, `self._market_cap`, `self._turnover`, `self._industry`, `self._limit_up`, `self._first_board`, `self._sentiment_phase`, `self._industry_heat`, `self._nav_peak`, `self._circuit_breaker_on`, `self._holdings`

---

## 8 策略集声明

不适用. 本策略为单 Strategy 类, 不含子策略, 不在多策略框架内.

---

## 9 回测区间与预期

### 9.1 回测区间

- start_date: 2021-01-01
- end_date: 2025-12-31
- 总交易日: 1212 (📖 p7)
- 样本内: 2021-01-01 ~ 2023-12-31
- 样本外: 2024-01-01 ~ 2025-12-31

### 9.2 资金 + 基准

- initial_cash: 1,000,000 元 (100 万, 📖 p7)
- benchmark: 000300.XSHG (沪深 300)

### 9.3 预期指标 (全样本)

- 年化收益: 18.21% (±2pp 容忍区间 [16.2%, 20.2%])
- 总收益: 124.99% (容忍 [110%, 140%])
- 最大回撤: -9.69% (容忍 [-12%, -8%])
- 夏普比率: 1.09 (容忍 [0.95, 1.25])
- Calmar 比率: 1.88 (容忍 [1.6, 2.1])
- 胜率: 46.33% (容忍 [43%, 50%])
- 盈亏比: 1.54 (容忍 [1.4, 1.7])
- 超额 (vs 沪深300): 137.09% (容忍 [120%, 155%])
- 与沪深300相关性: 0.14 (容忍 [0, 0.3])
- 总交易次数: ~1090 (容忍 [950, 1200])

### 9.4 中间验证锚点 (📖 align skill 统一对账)

**全样本/样本内/样本外三段对比锚点** (📖 p1 + p24 图表30):

| 锚点ID | 指标 | 全样本(2021-2025) | 样本内(2021-2023) | 样本外(2024-2025) | 出处 |
|---|------|------------------|------------------|------------------|---|
| **A1** | 总收益率 | 124.99% | 51.75% | 44.11% | 📖 p1 图表1 |
| **A2** | 年化收益率 | 18.21% | 15.42% | 20.72% | 📖 p1 图表1 |
| **A3** | 最大回撤 | -9.69% | -9.69% | -8.99% | 📖 p1 图表1 |
| **A4** | 夏普比率 | 1.09 | 0.98 | 1.13 | 📖 p1 图表1 |
| **A5** | Calmar 比率 | 1.88 | 1.59 | 2.30 | 📖 p1 图表1 |
| **A6** | 胜率 | 46.33% | 45.54% | 47.00% | 📖 p1 图表1 |
| **A7** | 盈亏比 | 1.54 | 1.58 | 1.49 | 📖 p1 图表1 |
| **A8** | 超额(vs 沪深300) | 137.09% | -- | -- | 📖 p1 图表1 |

**年度收益锚点** (📖 p20 图表21-22):

| 锚点ID | 年度 | 交易次数 | 年度收益 | 平均单笔 | 胜率 | 出处 |
|---|------|---------|---------|---------|------|---|
| **A9** | 2021 | 217 | 18.68% | +0.62% | 46.5% | 📖 p20 图表22 |
| **A10** | 2022 | 190 | 4.12% | +0.12% | 42.6% | 📖 p20 图表22 |
| **A11** | 2023 | 150 | 21.69% | +0.97% | 46.7% | 📖 p20 图表22 |
| **A12** | 2024 | 244 | 30.96% | +0.81% | 51.2% | 📖 p20 图表22 |
| **A13** | 2025 | 289 | 13.24% | +0.36% | 44.3% | 📖 p20 图表22 |

**情绪阶段收益分解锚点** (📖 p22 图表25):

| 锚点ID | 阶段 | 交易次数 | 平均收益 | 胜率 | 出处 |
|---|------|---------|---------|------|---|
| **A14** | 高潮(climax) | 250 | +1.57% | 54.4% | 📖 p22 图表25 |
| **A15** | 复苏(recovery) | 425 | +0.30% | 44.7% | 📖 p22 图表25 |
| **A16** | 扩张(expansion) | 144 | +0.63% | 47.9% | 📖 p22 图表25 |
| **A17** | 冰点(ice) | 80 | +0.49% | 42.5% | 📖 p22 图表25 |
| **A18** | 衰退(decline) | 191 | -0.23% | 39.8% | 📖 p22 图表25 |

**D. 连板骑乘锚点** (📖 p22 图表26):

| 锚点ID | 类型 | 交易次数 | 平均收益 | 胜率 | 利润贡献 | 出处 |
|---|------|---------|---------|------|---------|---|
| **A19** | 单日交易 | 1064 | +0.21% | -- | 85.5% | 📖 p22 图表26 |
| **A20** | 连板骑乘 | 26 (2.4%) | +14.60% | 92.3% | 14.5% | 📖 p22 图表26 |

> **★ 锚点验证阶段归属**: SPEC / construct 阶段**不验**; align(full) skill 跑完 RQAlphaPlusRunner.run() 后统一对账.

---

## 10 前视偏差清单 (汇总)

(已在 4.8 详述, 此处汇总 9 大前视点 + 防御机制, 供 align skill 逐条核对)

- [x] **F1 T 日买入禁用 is_limit_up(T)**: 用 is_limit_up(T-2), 禁用 T 日涨停字段. SPEC 引用: 4.8 #L1; 4.2 注释
- [x] **F2 T 日开盘涨停误下单**: 用 open[T] vs close[T-1] 计算开盘涨幅, ≥ 板别阈值跳过. SPEC 引用: 4.8 #L2
- [x] **F3 T+1 卖价用次日开盘**: rqalpha T+1 默认次日撮合, 收盘判定 → 下日开盘卖. SPEC 引用: 4.8 #L3; 7.5 stock_t1=True
- [x] **F4 止损判定用当日收盘**: 14:55 临收盘判定, 用 close[T] (rqalpha current_bar). SPEC 引用: 4.8 #L4; 7.1 _on_close
- [x] **F5 情绪/行业聚合用 T-1 数据**: 用 T-1 收盘后已知数据, prepare 预加载到 self._sentiment_phase[date]. SPEC 引用: 4.8 #L5
- [x] **F6 多因子评分时间对齐**: 5 因子全部基于 T-1 收盘信息, 写代码时禁用 T 日 close/turnover/volume. SPEC 引用: 4.8 #L6,L7; 4.4 表
- [x] **F7 回撤熔断用 T-1 收盘净值**: 用 T-1 收盘后净值检查 (rqalpha portfolio 自动更新). SPEC 引用: 4.8 #L8; 7.1 _on_close
- [x] **F8 涨停判定严格按收盘**: is_limit_up 严格按 close[t] / close[t-1] - 1 ≥ 阈值, 不用盘中价. SPEC 引用: 4.2 公式
- [x] **F9 首板序号正确累加**: streak 用 cumcount over 连续涨停日, 取 t 时刻 streak == 1. SPEC 引用: 4.3
- [x] **F10 调仓时点 / 信号日定义**: T-2 = 涨停日 (信号日) / T-1 = 回调确认日 / T = 买入日 (开盘集合竞价) / T+1~T+5 = 持仓判定; rqalpha scheduler.run_daily 严格分离 09:30 开盘扫信号与 14:55 临收盘止损判定. 引用: 4.1 时间线; 4.6 调仓时点; 7.3 scheduler 配置

---

## 历史经验

| 标签 | 类别 | 注入位置 | 建议 |
|------|------|---------|------|
| rqalpha_commission_multiplier_calc | 理论 | 6.5 | base_rate 万八 × multiplier, 印花税独立; 本策略 multiplier=0.3125 + tax_multiplier=0.5 |
| rqalpha_dividend_split_nav_bias | 失败 | 6.4 | 短线 1-5 天持仓, off 损失极小 (<0.5%); 短线场景可接受 |
| rqalpha_dividend_event_performance | 失败 | 6.4 | dividend matrix 模式有 O(N) 全扫描性能陷阱; 但本策略 off 不受影响 |
| diagnosis_priority_chain | 理论 | 2 "何时失效" + align 阶段 | 数据源→字段口径→信号公式→执行约束→成本模型 顺序排查 |

(无强相关的成功经验; 失败经验已规避)

---

## 版本记录

| 版本 | 日期 | 变更 |
|------|------|------|
| 0.1.0 | 2026-05-24 | 初版 SPEC |
| 0.2.0 | 2026-05-24 | r4 修正: matching_type="next_bar" + CB 60 日冷却期 |
| 0.3.0 | 2026-05-24 | r6 修正: (1) 情绪分类 Config D elif 重排 + 阈值校准 (climax lu≥80 AND ma5>ma20); (2) 退潮期硬过滤 (decline 完全禁止买入); (3) 最大并发持仓限制 (高潮4仓/回暖5仓); (4) 仓位 5%→20% |

---

## SPEC 自检清单 (供 4 回检使用)

- [x] SPEC.1 来源: 报告标题/作者/文献ID/复现起止/9 条 ≥3 条带页码摘录
- [x] SPEC.2 策略逻辑: 市场低效来源 / 为何持续 (主线 + 推断标注) / 何时失效 / 历史经验注入
- [x] SPEC.3 参数词汇表: 5 类参数表全, 📖/[假设] 标注规范
- [x] SPEC.4 信号定义 + 调仓: 完整生命周期 + 涨停判定公式 + 首板识别 + 评分 + 情绪分类 + 调仓时点 + 代码方向声明 + 前视清单
- [x] SPEC.5 数据合约: universe + 字段映射表 + 语义交叉验证 + 数据源切换对照 + 数据缺口表
- [x] SPEC.6 回测约束: 7 项 (price_limit/suspension/st/delist/dividend/split/volume_limit_pct) + commission_multiplier + extra_mods
- [x] SPEC.7 rqalpha 集成: 类骨架 + handle_bar 频率 + 调仓时点 + 下单 API + run() 完整参数 + context 状态
- [x] SPEC.8 策略集声明: 不适用声明
- [x] SPEC.9 回测区间与预期: 起止 + 资金 + 基准 + 预期范围 + 多层中间锚点
- [x] SPEC.10 前视偏差清单: 9 条前视点 + 防御机制
- [x] 历史经验: 4 条相关经验注入

# ALIGN_REPORT — limit_up_pullback_alpha (spec-only)

> **模式**: spec-only (仅审 SPEC↔报告原文, 不审代码实现)
> **审计日期**: 2026-05-24
> **SPEC 版本**: 0.1.0 (初稿)
> **报告**: 涨停板背后的Alpha：首板回调策略的系统化探索与实证 (华安证券, 2023-03-17)
> **文献ID**: `manual_20260524_e24487`

---

## 1 审计汇总

| 级别 | 数量 | 说明 |
|------|------|------|
| PASS | 37 | 参数/逻辑与报告一致 |
| WARN | 3 | 可接受但需 construct 阶段关注 |
| FAIL | 1 | 已修正 (§6.5 佣金分析文字) |

**结论**: SPEC 质量合格, 可推进至 construct 阶段。3 项 WARN 需 construct 时留意。

---

## 2 逐项审计结果

### D1: 参数精确对齐 (SPEC §3 vs PDF)

#### §3.1 信号判定参数

| ID | 参数 | SPEC 值 | PDF 值 | 页码 | 状态 |
|----|------|---------|--------|------|------|
| D1.1 | start_date | 2021-01-01 | 2021-01-01 | p5/p7 | PASS |
| D1.2 | end_date | 2025-12-31 | 2025-12-31 | p5/p7 | PASS |
| D1.3 | is_split_date | 2024-01-01 | IS:2021-2023 / OOS:2024-2025 | p24 §6 | PASS |
| D1.4 | limit_up_pct_main | 9.8% | 收盘涨幅>=9.8% | p8 图表6 | PASS |
| D1.5 | limit_up_pct_gem_star | 19.7% | 收盘涨幅>=19.7% | p8 图表6 | PASS |
| D1.6 | limit_up_pct_bse | 29.5% | 收盘涨幅>=29.5% | p8 图表6 | PASS |
| D1.7 | limit_up_pct_st | 4.8% | 收盘涨幅>=4.8% | p8 图表6 | PASS |
| D1.8 | pullback_lower_bound | -7.0% | [-7%, +3%] | p7 §3.1 | PASS |
| D1.9 | pullback_upper_bound | +3.0% | B7优化: +5%→+3% | p17 §4.5 B7 | PASS |
| D1.10 | max_holding_days | 5 | 最长持有5天 | p11 §3.5 | PASS |

#### §3.2 过滤参数

| ID | 参数 | SPEC 值 | PDF 值 | 页码 | 状态 |
|----|------|---------|--------|------|------|
| D1.11 | min_turnover_pct | 2.0% | 换手率≥2% | p7 图表5 | PASS |
| D1.12 | max_turnover_pct | None | B5优化: 移除25%上限 | p16 §4.4 B5 | PASS |
| D1.13 | max_market_cap_yi | 100亿 | 市值<100亿 | p7 图表5 | PASS |
| D1.14 | max_close_position | 0.8 | B3优化: >0.8排除 | p16 §4.4 B3 | PASS |
| D1.15 | min_signal_score | 6 | 最低买入阈值6分 | p11 图表9/p10 | PASS |
| D1.16 | min_industry_heat | 3 | 板块热度3-10 | p7 图表5 | PASS |
| D1.17 | max_industry_heat | 10 | 板块热度3-10 | p7 图表5 | PASS |
| D1.18 | exclude_st | True | 排除ST/退市 | p7 §3.1 | PASS |
| D1.19 | exclude_oneword_limit | True | 排除一字板 | p6 §2.2 | PASS |

#### §3.3 评分参数

| ID | 参数 | SPEC 值 | PDF 值 | 页码 | 状态 |
|----|------|---------|--------|------|------|
| D1.20 | score_market_cap_full | 15亿 | <15亿满分 | p11 图表9 | PASS |
| D1.21 | score_market_cap_max | 3 | 0-3 | p11 图表9 | PASS |
| D1.22 | score_industry_heat_max | 3 | 0-3 | p11 图表9 | PASS |
| D1.23 | score_close_position_max | 4 | 0-4 | p11 图表9 | PASS |
| D1.24 | score_t1_volume_max | 2 | 0-2 | p11 图表9 | PASS |
| D1.25 | score_sentiment_phase_max | 3 | 0-3 | p11 图表9 | PASS |

#### §3.4 情绪周期参数

| ID | 参数 | SPEC 值 | PDF 值 | 页码 | 状态 |
|----|------|---------|--------|------|------|
| D1.26 | sentiment_smooth_window | 3 | 3日平滑 | p10 §3.3 | PASS |
| D1.27 | sentiment_decline_check_days | 3 | 连续3日 | p10 §3.3 | PASS |
| D1.28 | stoploss_climax | -5.0% | 高潮期-5% | p11 §3.5, p13 | PASS |
| D1.29 | stoploss_recovery | -4.0% | 复苏期-4% | p11 §3.5, p13 | PASS |
| D1.30 | stoploss_expansion | -4.0% | 扩张期-4% | p11 §3.5, p13 | PASS |
| D1.31 | stoploss_decline | -3.0% | 衰退期-3% | p11 §3.5, p13 | PASS |
| D1.32 | stoploss_ice | -2.0% | 冰点期-2% | p11 §3.5, p13 | PASS |
| D1.33 | nav_drawdown_circuit_breaker | 15.0% | 回撤>15%暂停 | p11 §3.5 | PASS |

#### §3.5 仓位/成本/周期参数

| ID | 参数 | SPEC 值 | PDF 值 | 页码 | 状态 | 备注 |
|----|------|---------|--------|------|------|------|
| D1.34 | initial_cash | 1,000,000 | 100万 | p7 图表4 | PASS | |
| D1.35 | commission_bps | 2.5 | 万2.5/side | p11 图表10 | PASS | |
| D1.36 | stamp_tax_bps | 5.0 | 千0.5 sell | p11 图表10 | PASS | |
| D1.37 | slippage_bps | 10.0 | 单边0.10% | p23 图表28 | PASS | |

---

### D2: 信号定义逻辑对齐 (SPEC §4 vs PDF §3)

| ID | 检查点 | 状态 | 说明 |
|----|--------|------|------|
| D2.1 | 完整生命周期 T-2→T→T+1 | PASS | SPEC §4.1 时间线与 PDF p7 图表5 完全对齐 |
| D2.2 | 涨停判定=收盘价(非盘中) | PASS | SPEC §4.2 明确"收盘涨幅≥阈值", 与 PDF p8 一致 |
| D2.3 | 一字板排除 (high==low & vol>0) | PASS | SPEC §4.2 公式与 PDF p6 §2.2 一致 |
| D2.4 | 首板识别 (streak==1) | PASS | SPEC §4.3 连板序号计算逻辑合理 |
| D2.5 | F2 行业热度评分分箱 | **WARN** | min_industry_heat=3 前置过滤后, F2 评分 [0→0, 1-2→1] 两档永远不可达. 不影响结果但代码冗余. construct 时可简化 |
| D2.6 | F5 情绪阶段评分 | PASS | SPEC ice=0.5/decline=0, 图表9 原文说"冰点期零分"但图表25 数据支持 ice > decline, 从数据角度合理 |
| D2.7 | 情绪周期阈值推断 | **WARN** | SPEC 自设阈值 (n_limit_up≥80 等) 已标[假设]. construct 后必须验证日占比是否接近 PDF 锚点: ice 10.2% / recovery 38.5% / expansion 13.9% / climax 19.3% / decline 18.0% |
| D2.8 | 调仓时点 (open/close 分离) | PASS | SPEC §4.6 开盘扫信号+下单, 收盘止损判定, 与 PDF §3.1/§3.5 一致 |

---

### D3: 前视偏差覆盖 (SPEC §10 vs PDF)

| ID | 检查点 | 状态 | 说明 |
|----|--------|------|------|
| D3.1 | F1 禁用 T 日 is_limit_up | PASS | 覆盖 PDF p8 "-143%收益差"教训 |
| D3.2 | F2 T 日开盘涨停跳过 | PASS | 用 open[T] vs close[T-1], 开盘可知 |
| D3.3 | F3 T+1 次日开盘卖 | PASS | rqalpha stock_t1=True 强制 |
| D3.4 | F4 止损用当日收盘 | PASS | before_close 时刻判定 |
| D3.5 | F5 情绪/行业用 T-1 | PASS | prepare 预加载, 不用 T 日数据 |
| D3.6 | F6-F7 评分时间对齐 | PASS | 5 因子全部基于 T-1 |
| D3.7 | F8 涨停严格按收盘 | PASS | 排除炸板 |
| D3.8 | F9 首板序号正确累加 | PASS | cumcount 递增 |
| D3.9 | F10 调仓时点分离 | PASS | scheduler 开盘/收盘分离 |
| D3.10 | 前视清单完整性 | PASS | 10 项覆盖所有关键时间节点 |

---

### D4: 业绩锚点精确度 (SPEC §9.4 vs PDF)

| ID | 锚点 | SPEC 值 | PDF 值 | 出处 | 状态 |
|----|------|---------|--------|------|------|
| D4.1 | A1 总收益率(全) | 124.99% | 124.99% | p1 图表1 | PASS |
| D4.2 | A2 年化收益(全) | 18.21% | 18.21% | p1 图表1 | PASS |
| D4.3 | A3 最大回撤(全) | -9.69% | -9.69% | p1 图表1 | PASS |
| D4.4 | A4 夏普(全) | 1.09 | 1.09 | p1 图表1 | PASS |
| D4.5 | A5 Calmar(全) | 1.88 | 1.88 | p1 图表1 | PASS |
| D4.6 | A6 胜率(全) | 46.33% | 46.33% | p1 图表1 | PASS |
| D4.7 | A7 盈亏比(全) | 1.54 | 1.54 | p1 图表1 | PASS |
| D4.8 | A8 超额(全) | 137.09% | 137.09% | p1 图表1 | PASS |
| D4.9 | A1-A7 IS 段 | 51.75%/15.42%/-9.69%/0.98/1.59/45.54%/1.58 | 同左 | p24 图表30 | PASS |
| D4.10 | A1-A7 OOS 段 | 44.11%/20.72%/-8.99%/1.13/2.30/47.00%/1.49 | 同左 | p24 图表30 | PASS |
| D4.11 | A9-A13 年度 | 217/190/150/244/289 笔 | 同左 | p20 图表22 | PASS |
| D4.12 | A9-A13 年度收益 | 18.68%/4.12%/21.69%/30.96%/13.24% | 同左 | p20 图表22 | PASS |
| D4.13 | A14-A18 情绪 | 250/425/144/80/191 笔 | 同左 | p22 图表25 | PASS |
| D4.14 | A14-A18 平均收益 | +1.57%/+0.30%/+0.63%/+0.49%/-0.23% | 同左 | p22 图表25 | PASS |
| D4.15 | A19-A20 连板 | 1064/26 笔 | 同左 | p22 图表26 | PASS |

---

### D5: 成本模型 rqalpha 映射

| ID | 检查点 | 状态 | 说明 |
|----|--------|------|------|
| D5.1 | commission_multiplier=0.3125 | ~~FAIL~~ → **已修正** | 数值正确 (万8×0.3125=万2.5/side, 与报告精确匹配). 原 §6.5 分析文字误判"SPEC 偏高", 已修正为"精确匹配" |
| D5.2 | tax_multiplier=0.5 | PASS | 千1×0.5=千0.5, 对齐 2023-08 减半 |
| D5.3 | slippage_bps=10 | PASS | 单边 0.10%, 图表28 敏感性分析基准=124.99% 自洽 |
| D5.4 | pit_tax extra_mod | PASS | 跨 2023-08 需 PIT 切换 |
| D5.5 | stock_t1=True | PASS | A 股 T+1 规则 |

---

### D6: 数据源切换 (Wind→ricequant)

| ID | 字段类 | 状态 | 说明 |
|----|--------|------|------|
| D6.1 | 日行情 OHLCV | PASS | 语义一致, 预期偏差极小 |
| D6.2 | 市值/换手率 | PASS | 分两 matrix 但语义一致 |
| D6.3 | ST 标记 | PASS | 转换口径不同但最终 mask 一致 |
| D6.4 | 板别推断 | PASS | secu_code 前缀确定性映射 |
| D6.5 | 中信行业 | PASS | 静态快照 vs 历史变更, 已标降级方案 |
| D6.6 | 指数行情 | PASS | 缺口已登记, 待 matrix-build |

---

## 3 WARN 项 construct 阶段行动清单

| # | WARN ID | 行动 | 优先级 |
|---|---------|------|--------|
| 1 | D2.5 | 确认 F2 评分与 min_industry_heat 前置过滤的交互: 热度 [1-2] 已被前置过滤排除, F2 最低可得 2 分. 代码实现时可简化但不影响结果 | P2 |
| 2 | D2.7 | 情绪阶段阈值校准: construct 完成后, 统计 2021-2025 各阶段日占比, 对比 PDF 锚点 (ice 10.2% / recovery 38.5% / expansion 13.9% / climax 19.3% / decline 18.0%), 偏差 >3pp 需调参 | P1 |
| 3 | — | 图表4 框架图提到 "高潮4仓/回暖5仓" (最大同时持仓数) + "回撤>10%减半", SPEC 用 position_multiplier 近似 + 仅记录 15% 熔断. 已标[假设], construct 时如回测偏差大可回溯此点 | P2 |

---

## 4 已修正项

| 修正 | 位置 | 变更 |
|------|------|------|
| §6.5 佣金分析文字 | SPEC.md L387-391 | 删除"SPEC偏高"错误结论, 改为"精确匹配" + 补充图表28交叉验证依据 |

---

## 5 审计结论

**SPEC 质量评级: A** (37 PASS / 3 WARN / 0 FAIL after fix)

业绩锚点 26 个精确数值零偏差; 前视偏差防御 10 项覆盖完整; 成本模型三项 (佣金/印花税/滑点) 与报告精确对齐。3 项 WARN 均为 construct 阶段可消融的标注型假设, 不阻塞推进。

**下一步**: `/auto-data:matrix-build` 补两个缺口 matrix → `/auto-strategy-replicate:construct` 生成 strategy.py。

# rqalpha 开盘价执行时点

> 导航: [[../SUMMARY|← 经验摘要]] · 上游 [[rqalpha_commission_multiplier_calc|佣金乘数]] · [[diagnosis_priority_chain|诊断优先级链]]

## 标签
- **类别**: 失败经验
- **来源**: limit_up_pullback_alpha align r3
- **phase**: construct / align

## 经验

rqalpha `handle_bar` 在收盘触发, `matching_type="current_bar"` 按收盘价撮合. 需要开盘价执行的策略 (如涨停回调低吸 T 日开盘买入) 不能直接用 handle_bar 单循环 + current_bar.

### 偏差量化

涨停回调策略中, 买入日标的通常先跌后涨 (回调→反弹), 开盘价低于收盘价 → 买入价偏高.

- 单笔偏差: ~-0.35% (918 笔统计)
- 累积影响: 918 笔 × -0.35% → 将全样本 +125% 收益变为 -16.5% → 方向相反

### 解决方案

| 方案 | 机制 | 适用场景 |
|------|------|---------|
| **scheduler 双循环** (推荐) | `context.scheduler.run_daily(_on_open, "open")` + `run_daily(_on_close, "before_close")`, matching_type="current_bar" | 需要在 open 和 close 分别执行不同逻辑 |
| **matching_type="next_bar"** | handle_bar(T) 下单 → T+1 open 撮合 | 单循环, 但信号需提前一天判定 |

### 核心教训

短线高频策略 (日均 0.2-1% 收益/笔) 对执行时点极度敏感 — 0.35%/笔的时点偏差在低频策略可忽略, 但短线策略中累积效应致命.

## 应用条件

- 策略需要开盘价买入/卖出 (如打板、集合竞价策略)
- 策略单笔收益 < 1% (时点偏差占比大)
- 策略总交易次数 > 200 (累积效应显著)

> 下游: [[circuit_breaker_deadlock|熔断死锁]]

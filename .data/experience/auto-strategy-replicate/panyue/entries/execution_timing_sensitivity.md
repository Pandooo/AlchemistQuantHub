# 执行时序敏感性 (Execution Timing Sensitivity)

> 导航: [[../SUMMARY|← 经验摘要]] · 上游 [[circuit_breaker_deadlock|回撤熔断死锁]] · [[rqalpha_open_execution_timing|开盘执行时点]]

## 标签
- **类别**: 失败经验
- **来源**: limit_up_pullback_alpha r15-r19 (废弃)
- **phase**: align

## 经验

同一策略逻辑在不同撮合模型下收益差异可达 **190pp**, 远超数据源差异 / 参数微调的影响量级. 短线高换手策略 (持仓 1-5 天, 年 200+ 笔) 的 Alpha 高度依赖执行价格选择, 不具可移植性.

### 典型案例 (limit_up_pullback_alpha)

| Round | 撮合模型 | 累计收益 | 说明 |
|-------|---------|---------|------|
| r15 | current_bar (handle_bar 即时, close 撮合) | +14.25% | 买卖均 close 价 |
| r17 | 混合 (买=T+1 open, 卖=T close) | -18.73% | open_auction 买, handle_bar 即时卖 |
| r18 | 混合 (买=T+1 open, 卖=T close + T+1 guard) | +59.59% | r17 基础加 T+1 防卖 |
| r19 | 全 deferred (买=T+1 open, 卖=T+1 open) | -69.83% | 原文正确模型, 但结果方向反转 |

**同一逻辑, 4 种撮合模型, 收益从 -69.83% 到 +59.59% 跨越 129pp.**

### 根因分析

1. **per-trade 利润极薄**: 原文单日交易平均 +0.21%, 一个撮合价位差 0.3-0.5% 就足以反转盈亏
2. **复利放大**: 年 200+ 笔交易, 0.5pp/笔 的差异经 5 年复利 = 灾难性偏差
3. **CB 耦合**: 执行时序导致初期微亏 → 触发 CB → 死亡螺旋 (见 [[circuit_breaker_deadlock]])
4. **不对称性**: 卖出延迟 1 日对亏损交易的打击远大于对盈利交易的提升 (隔夜 gap down 风险)

### 核心教训

1. **短线策略 Alpha ≈ 执行细节**: 当 per-trade alpha < 1% 时, 撮合价格选择 (open vs close vs VWAP) 本身就是策略的核心假设, 不是"实现细节"
2. **不可移植性判定**: 若策略在 open/close/VWAP 三种撮合下收益方向不一致, 该策略的 Alpha 可能只存在于特定执行环境中, 不具可复现性
3. **复现类策略的数据源 + 执行环境必须匹配**: 原文用 Wind + 特定撮合假设得到的收益, 换成 ricequant + rqalpha 后可能完全不成立. 差异不在逻辑而在微结构
4. **废弃信号**: 连续 3 轮迭代在正确执行模型下方向反转 → 应果断废弃, 不继续调参

## 应用条件

- 短线策略 (持仓 < 5 天)
- per-trade alpha < 1%
- 高换手 (年 200+ 笔)
- 复现类策略 (数据源 ≠ 原文)

## 检测方法

在 construct 阶段, 对同一策略跑 3 种撮合模型 (current_bar close / open_auction T+1 open / 混合) 做敏感性测试:
- 若三者方向一致 → 策略 Alpha 鲁棒
- 若方向不一致 → 高度依赖执行细节, 标记 SUSPECT 或考虑废弃

> 下游: (待积累)

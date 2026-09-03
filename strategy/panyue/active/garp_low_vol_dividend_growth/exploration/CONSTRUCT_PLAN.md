# CONSTRUCT_PLAN — garp_low_vol_dividend_growth

> 本会话 (2026-05-21 ~ 22) 已完成: spec / align(spec-only) / scaffold. 后续 construct + backtest + align(full) 需在独立会话内推进.

## 当前状态

| 阶段 | 状态 | 产物 |
|---|---|---|
| Phase 1 spec | ✅ 完成 | SPEC.md (678 行, 含 25 参数 + 7 步漏斗信号 + 11 项数据缺口) |
| spec validate | ✅ PASS_WITH_WARN | validate_spec + post_spec_check 双脚本 0 FAIL |
| Phase 1.5 align spec-only | ✅ 完成 | ALIGN_REPORT.md (270 行, 8 subagent + 综合复审) |
| spec 局部修订 | ✅ 完成 | H1 commission 路径 + H2/H3 §3.5 决策表 + M1-M8 文档 |
| Phase 2 scaffold | ✅ 完成 | exploration/strategy.py 骨架 (StrategyBase 子类 + prepare/init/handle_bar 占位) |
| Phase 2 matrix-build | ⏳ 待做 | 11 项 matrix (见下) |
| Phase 2 strategy.py 完整实现 | ⏳ 待做 | 7 步漏斗 _step1-_step7 + set_commission_rate |
| Phase 2 CP1-3 | ⏳ 待做 | run_checkpoints.py 三阶段 |
| Phase 3 backtest | ⏳ 待做 | rounds/r1/strategies/{CODE}/ 产物 |
| Phase 4 align full | ⏳ 待做 | 13 年 × 7 指标锚点对账 |

## 下一步推进 (3 阶段)

### Stage A: 11 项 matrix-build (独立会话 1, 预估 30-90 分钟)

```bash
cd /Users/panyue/Projects/AlchemistQuantHub
# 小批量先验证 (避免一次性失败)
.venv/bin/python3 strategy/research/panyue/active/garp_low_vol_dividend_growth/exploration/build_dependencies.py --only basicinfo
.venv/bin/python3 strategy/research/panyue/active/garp_low_vol_dividend_growth/exploration/build_dependencies.py --only quote_total_turnover,quote_high,quote_low
.venv/bin/python3 strategy/research/panyue/active/garp_low_vol_dividend_growth/exploration/build_dependencies.py --only dividend_y_sum
.venv/bin/python3 strategy/research/panyue/active/garp_low_vol_dividend_growth/exploration/build_dependencies.py --only fin_is_ttm_np,fin_is_y_np,fin_bs_se,fin_bs_undistr
.venv/bin/python3 strategy/research/panyue/active/garp_low_vol_dividend_growth/exploration/build_dependencies.py --only index_csi_dividend
# consensus 最重 (6.3GB), 单独跑
.venv/bin/python3 strategy/research/panyue/active/garp_low_vol_dividend_growth/exploration/build_dependencies.py --only consensus_np_t
```

**已知风险**:
- `cn_cs_consensus_indicator` 6.3GB, 内存峰值 10-15GB. 若 OOM, 改用按年分批加载 + iterative concat
- `cn_cs_fin/{bs,is}/ALL` 财务字段名需实测 (脚本中 ann/biz 候选列名可能需调整)
- `cn_indx_quote_1d` 中证红利 secu_code 实际值 (000922.SH / 000922.XSHG / 000922) 需实测

### Stage B: 完整实现 strategy.py 7 步漏斗 (独立会话 2)

按 SPEC §3.1 step1-step7 实现 `_rebalance` 内的 7 个子方法:
- `_step1_universe(signal_date)` — 上市满 6 个月 + 非 ST + 3 月内未 ST
- `_step2_liquidity(u, signal_date)` — 剔除日均总市值/成交金额排名后 20%
- `_step3_dividend_continuous(u, signal_date)` — 过去 3 完整自然年度连续现金分红
- `_step4_profit(u, signal_date)` — 净利润 TTM > 0
- `_step5_low_vol(u, signal_date)` — 过去 252 日日收益率标准差升序取 50%
- `_step6_dividend_yield_predicted(u, signal_date)` — 预期股息率 (预期 NP × 历史 3 年支付率均值, 含未分配利润分支)
- `_step7_roe_growth_top(u, signal_date, n=50)` — 单季 ROE YoY 增速降序取前 50

**关键工程点**:
- 所有 PIT 数据消费走 `MatrixAdapter.get_matrix(name, T=signal_date)` (禁手写 groupby + resample)
- `init(context)` 内显式 `set_commission_rate(...)` 实现双边 0.30% (报告"双边千三", 见 SPEC §6.5 H1 修订)
- 单季归母净利润若 raw 是累计需消费端按 biz_date.quarter 拆 (Q1原值 / Q2-Q4 = 本期累计 - 上期累计)
- 涨跌停约束已通过 BacktestConstraints.price_limit=matrix 在 T+1 撮合时自动屏蔽, strategy.py 不需重复判
- universe=None 行为验证: construct 第一步先用 5 个交易日小区间跑 CP1, 确认 RQAlphaPlusRunner 在 universe=None 时能正确加载全 A 股动态 obid 列表

### Stage C: CP1-3 + backtest + align(full) (独立会话 3)

```bash
cd /Users/panyue/Projects/AlchemistQuantHub
.venv/bin/python3 agent/skills/strategy/construct/scripts/run_checkpoints.py strategy/research/panyue/active/garp_low_vol_dividend_growth
# CP1 短 5 日 → CP2 完整区间 lookup_universe + optimistic 约束 → CP3 realistic 约束
# 全部 PASS 后路由 /auto-strategy-replicate:backtest 跑完整回测
# 然后 /auto-strategy-replicate:align --mode full 跟 SPEC.9 §4.3 锚点 A1-A14 对账
```

## ALIGN_REPORT [高] 优先级修复执行状态

| # | 项 | 状态 |
|---|---|---|
| H1 | commission 路径 (§6.5 + §7.1 + §7.5 统一为 set_commission_rate) | ✅ 已在 SPEC 修订 |
| H2 | Step6 预期支付率近似明示 (§3.5 加 align 审计标号) | ✅ 已在 SPEC 修订 |
| H3 | Step6 亏损分支简化明示 (§3.5 加 align 审计标号) | ✅ 已在 SPEC 修订 |
| H4 | universe=None 行为验证 | ⏳ Stage C CP1 第一步实施 |

## 文件清单

```
strategy/research/panyue/active/garp_low_vol_dividend_growth/
├── SPEC.md                    (678 行) 完整规约 + 含 align 修订
├── ALIGN_REPORT.md            (270 行) spec-only 增强审计报告
└── exploration/
    ├── strategy.py            (48 行) scaffold 骨架, 待 Stage B 实现
    ├── build_dependencies.py  (新增) 11 项 matrix-build 任务脚本
    └── CONSTRUCT_PLAN.md      (本文件) 后续推进指南
```

# bf_behavioral_finance — 研究笔记

## 当前状态 (2026-05-18, 会话结束时)

r1 backtest 完成, align(full) 进行中。IC 方向对齐是核心问题。

### 已对齐因子 (IC 方向正确)
- CAF_EP: IC +2.55% (报告 +3.88%) ✅
- CAF_BP: IC +5.01% (报告 +3.98%) ✅
- 长期成长 1Y/2Y/3Y: IC 负 ✅ (报告也负)

### IC 方向有问题的因子
- **短期成长 QoQ**: IC -1.33% (报告 +3.41%) — 可能原因: gild PIT_QIncomeState 的单季度 NP 与 Wind 口径差异; `_quarterly_unique_values` 从 PIT 日频数据提取季度快照的逻辑可能不精确
- **短期成长 TSRank**: 同上
- **PTV 月频/日频**: IC 符号不稳定 — 取负/不取负都对不上研报; 可能 PTV 公式实现细节有误 (负收益/正收益的分离排序 + 权重函数参数映射)
- **SLSV**: IC +0.18% (报告 -4.88%) — calc 内时序排名逻辑可能有问题; 变化点提取方式影响排名准确性

### 架构修正 (本轮完成)
1. ✅ 从 strategy 流水线迁移到 factor 流水线 (正确路由)
2. ✅ 删除 bf_slsv_* 因子值 matrix, 改为合法的基金买卖统计 matrix (10 个)
3. ✅ SLSV LSV→SLSV→排名全部在 calc() 内完成
4. ✅ 修复 PIT 重采样后的日频→季度值提取 (`_quarterly_unique_values`)
5. ✅ 修复 PTV resample 需要 DatetimeIndex

### 下一步 (r2 迭代方向)
1. 排查短期成长: 直接对比 gild PIT_QIncomeState vs Wind 同股票同季度的单季度 NP, 确认是否数据口径差异
2. 排查 PTV: 用小样本手算 PTV 公式验证实现正确性 (负收益侧累加 + 正收益侧累加)
3. 排查 SLSV: 输出 calc 内部中间变量 (p_t, AF, LSV, SLSV, rank) 验证每一步
4. 考虑: 是否需要回到原始 SLSV (非排名), 研报表2的列名只是 "SLSV因子" 并非 "SLSV排名因子"

### 数据源切换 (用户决定)
- **ricequant**: 行情 (close/open/volume/prev_close/adj_factor) + 财务 (NP parent)
- **gogoal**: 一致预期 (con_pe/con_pb FY1)
- **gild**: 行业分类 (SW1) + 基金持仓买卖统计 (herding)

### Matrix 清单
- `ricequant_cn_eq_stock_quote_1d_{close/open/volume/prev_close/adj_factor}`: 5 个 ricequant 行情
- `ricequant_cn_eq_stock_fin_is_q_np_parent`: ricequant 单季度 NP (PIT by info_date, ffill daily)
- `gogoal_cn_eq_stock_consensus_1d_con_{pe/pb}_fy1`: 2 个 GoGoal 一致预期
- `gild_cn_eq_stock_industry_sw1_firstindustrycode`: 行业分类
- `gild_cn_fund_herding_{all/top10/top20/top50/top100}_{buy_ratio/n_count}`: 10 个基金买卖统计
- gild 旧 matrix (quote/fininfo) 仍存在但因子不再依赖

### 双 index 架构重构状态 (2026-05-20)

**Phase 1-4 全部完成**: OTV handler + get_matrix(T) + raw header 408/408 + 旧 matrix 125 删除

**CQ-style resample 修复完成**: execute_factor 加载后非日频 field ffill 到日频日历, _build_window_data 不再 KeyError

**修复 ReplayCache + close_field 后重跑结果 (2026-05-20 final)**:

| 因子 | 报告IC% | 实际IC% | 方向 |
|------|---------|---------|------|
| CAF_EP | +3.88 | +4.35 | ✅ |
| CAF_BP | +3.98 | +4.29 | ✅ |
| SHORT_QOQ | +3.41 | +5.68 | ✅ |
| SHORT_TSRANK | +1.38 | +5.38 | ✅ |
| LONG_1Y | -0.16 | +0.87 | ❌~0 |
| LONG_2Y | -0.45 | +0.40 | ❌~0 |
| LONG_3Y | -0.74 | +0.29 | ❌~0 |
| PTV_20M | -2.20 | -5.04 | ✅ |
| PTV_40M | -2.16 | -5.32 | ✅ |
| PTV_60M | -1.84 | -4.29 | ✅ |
| PTV_20D | -2.95 | -3.18 | ✅ |
| PTV_40D | N/A | -3.05 | ✅ |
| PTV_60D | N/A | -2.06 | ✅ |
| SLSV_ALL | -4.88 | -0.87 | ✅ |
| SLSV_TOP10 | N/A | -0.70 | ✅ |
| SLSV_TOP20 | N/A | -0.70 | ✅ |
| SLSV_TOP50 | N/A | -0.73 | ✅ |
| SLSV_TOP100 | N/A | -0.69 | ✅ |

方向对齐率: 15/18 (83%), 3 个不一致 IC 绝对值 <1%

**PTV 符号约定**: 研报用 -PTV 报告正 IC (表示低 PTV→高收益), 我们用 PTV 报告负 IC, 方向一致

**修复清单**:
1. ✅ execute_factor CQ-style resample (非日频 ffill 到日频日历)
2. ✅ runner._load_close 双 index 扁平化
3. ✅ run_pipeline.py close_field 默认改为 ricequant_cn_eq_stock_quote_1d_close
4. ✅ run_pipeline.py 增加 --force 参数绕过 ReplayCache
5. ✅ run_pipeline.py force 透传到 run_many

### 短期成长因子诊断结论 (2026-05-19)

**诊断过程**:
1. 发现 ricequant MRQ 是累计值 (非单季度) → 修复为拆单季 → IC 从 -1.36% 微改善到 -1.24%
2. NP matrix 不应 ffill → 改为 enddate 索引 + pit_anchor → 正确
3. 对照 ricequant 自带增长因子 + 简单年度 NP YOY → IC 也是负的 (-0.44%)
4. **结论: A 股 2010-2023 区间, 净利润增速因子 IC 本身为负 (高增速 ≠ 高收益)**
5. 研报 IC +3.41% 可能来自 Wind 数据的特定口径/预处理 (行业中性化? 超预期? consensus-adjusted?)
6. 标记为 `[DATA]+[IMPLICIT]` 差异, 不阻塞其他因子推进

- strategy/ 旧产物待用户确认后删除

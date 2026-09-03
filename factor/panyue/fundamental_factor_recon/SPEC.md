# SPEC — fundamental_factor_recon

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `RECON_QUART_EP`
> - **factor_name**: `回归重构单季EP`
> - **author**: `panyue`
> - **version**: `0.3.0`
> - **category**: `value`
> - **market**: `CN_STOCK`
> - **frequency**: `M`
> - **description**: `截面回归去除比值效应后的单季盈利收益率因子`
>
> **★ SPEC 独有字段 (BaseFactor 无)**:
> - **来源类型**: `research_replication`
> - **来源报告**: `基本面因子的重构（东方证券）`
> - **文献ID**: manual_20260331_0e9874
> - **因子族**: `fundamental_recon`
> - **风格预分类**: `估值 / 盈利 / 成长 / 截面回归 / 基本面重构`
> - **架构路径**: `single_stage`
> - **架构依据**: `13 个因子各自独立完成 slog→回归→残差→中性化, 无需中间产物独立追溯. Factor 12/13 虽依赖 Factor 3/6/10 的中间结果, 但在各自 calc() 内重复计算, 不拆为 matrix_derived.`
> - **当前状态**: `single_factor_reproduction`
> - **活跃轮次**: `r15`
> - **当前复现范围**: `single_factor_only`
> - **范围裁决**: `2026-06-01 用户确认: 下一步复现 13 个单因子, 不做 strategy`
> - **旧 standard 状态**: `2026-06-01 已撤回 13 个 RECON_* v1, v1 与 cache 仅保留为审计证据`
> - **重启门控**: `r1/r2 结果不得继续作为 standard 入库证据; r4+ 仅以 13 个单因子的 construct/backtest/align 作为本轮验收对象; MFE/复合因子/指数增强属于研报背景或后续 strategy 子项目, 不阻塞本轮单因子复现; r15 起 RECON_CON_EP 使用 GoGoal consensus_roll raw-state matrix, RECON_DIV_YIELD_TTM 使用 GILD 分红事件 raw-state matrix 并在 factor consumer 内聚合 TTM`

---

## 1 来源

- **报告标题**: 基本面因子的重构 —— 因子选股系列之一〇二
- **中文名**: 基本面因子重构
- **文献ID**: manual_20260331_0e9874
- **作者/机构**: 杨怡玲 / 东方证券
- **地址**: `.data/literature/docs/manual/20240321-基本面因子的重构.pdf`
- **复现起止时间**: 2026-05-23 ~ 2026-06-01 (r1/r2 已撤回); 2026-06-01 ~ (r3 source-first 重启, r4 单因子施工)
- **依赖报告**:
  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | — | 无直接依赖报告 | 本 SPEC 中的“参考/参见”均指经验或章节交叉引用, 非跨报告参数依赖 | — | 不适用 |
- **关键章节摘录**:
  - 第 7-8 页 (§1.1-1.2): 比值效应问题分析 + 截面回归重构方法论: `ln(A) = β·ln(B) + α + ε`, 残差 ε 为重构因子值 📖
  - 第 8 页 (§1.2 图4): 对数化方法 `sign(x)·ln(|x|+1)` 处理负值 📖
  - 第 10 页 (图9): 基本面因子集合 — 估值 (EP/SP/CFP/BP 等) + 盈利 (ROE/ROA) + 成长 (净利同比) + 衍生 (相对估值/盈利/成长) 📖
  - 第 10 页 (图10): 回归版因子统一计算流程 — 回归项/被回归项分别 slog→填缺→去极值→截面回归→残差去极值→标准化→市值行业中性化→去极值→标准化→因子值 📖
  - 第 10 页: 调仓频率月频, 回测区间 2010-2023 📖
  - 第 11 页: MFE 组合约束 — 中信一级行业 0 暴露, 市值风格因子 ±0.3, 成分股内权重占比≥80%, 个股偏离≤0.2%, 第二天 VWAP, 双边 0.3% 费用 📖。该内容保留为研报背景; 本轮按用户裁决不复现 strategy。
- **暂停推进**: 否 (旧 standard 继续冻结; r4 单因子复现恢复推进)
- **暂停原因**: 旧 v0.1.x standard 入库证据作废; 2026-06-01 用户确认本轮先复现 13 个单因子, 不做 strategy, 因此本 SPEC 仅恢复单因子 construct/backtest/align。
- **是否废弃**: 否
- **废弃原因**: 不废弃研究主题; 仅撤回 r1/r2 standard 结论。旧 v1 与 cache 只作为审计和对比证据, 不作为可消费标准因子。

### r3 重启记录

| 日期 | 动作 | 影响 | 后续门控 |
|---|---|---|---|
| 2026-06-01 | 撤回 `RECON_*` 13 个 standard v1 活跃入口 | `latest` 指向 `withdrawn/`, 旧包和 cache 保留审计 | 先做 source-first SPEC 复核, 明确复现目标是否包含原文 MFE/复合因子策略, 再进入 construct/backtest |
| 2026-06-01 | 用户裁决 r3 只复现 13 个单因子, 不做 strategy | MFE、复合因子、中证 500 指数增强不进入 r3 gate | 进入 construct/backtest, 以 13 个 `RECON_*` 单因子的 IC/ICIR/IC 胜率和辅助锚点验收 |
| 2026-06-01 | construct skill 按 round_manager 约定新建 `r4` | `rounds/latest -> r4`, r3 保留为 source-first 边界记录 | r4 承接 13 单因子 score/backtest/full align |
| 2026-06-01 | 用户裁决 backtest 层不再重复去极值/标准化, 新建 `r5` | `rounds/latest -> r5`; r5 使用 `winsorize_sigma=None`, `standardize=none` 重跑 13 单因子 | duplicate preprocess gate 已关闭; `RECON_CON_EP` 仍等待原生 `con_np_roll` 历史数据修复 |
| 2026-06-01 | 用户要求检查唯一失败因子并使用万得一致预期试复现, 新建 `r6` | 新增 Wind 90D FY1/FY2 滚动净利润 matrix, 仅切换 `RECON_CON_EP` 输入重跑 | r6 是 Wind substitute trial; 是否替代 GoGoal 原生 `con_np_roll` 仍需 align 后裁决 |
| 2026-06-02 | 用户提供 GoGoal `consensus_roll` 全量历史包, 新建 `r7` | 导入 `.data/raw/gogoal/consensus_roll/2006-2026.parquet`, 构建 `gogoal_cn_eq_stock_consensus_roll_1d_con_np_roll` | r7 将 `RECON_CON_EP` 从 Wind substitute 切回 GoGoal 原生 `con_np_roll`, 仅重跑该单因子 |
| 2026-06-02 | 按 r7 align 报告进入评价域优化, 新建 `r8+` | 不改 `RECON_CON_EP` 公式, 只对 score 固定后的 backtest 评价域做消融 | 合法目标是解释 IC/ICIR/IC 胜率差距, 禁止为贴指标调整 MAD/WLS/公式 |
| 2026-06-02 | 完成 `r8-r12` 评价域消融 | `adj_factor_on` 是最主要差异来源; r11 ICIR=2.637 与原文 2.67 基本贴近, IC=0.04647 仍低于原文 0.051 | 当前最佳候选为 r11; standard 前仍需基于 r11 重跑 full align 并由用户裁决复权收益口径 |
| 2026-06-02 | 用户裁决因子回测默认使用复权收益, 新建 `r13` | 将 SPEC.7 score/backtest `adj_factor_field` 改为 `ricequant_cn_eq_stock_quote_1d_adj_factor`, 13 个单因子全部重跑复权回测 | r13 是全因子正式评价域重跑轮; 非特殊设置不再使用原始收盘价收益 |
| 2026-06-02 | 用户裁决 GILD 财务参考退出, 新建 `r14` | 补齐 RiceQuant `cn_cs_factor_financial_1d` 6 个字段 raw, 构建 6 个 matrix, 并将 `factor.py` 的财务/估值/行业中性化依赖切到 RiceQuant | r14 是数据源全面替换轮; GoGoal `con_np_roll` 保持为一致预期主口径; RiceQuant 行业标准未声明, align 时需单列风险 |
| 2026-06-03 | 用户指出已标准化因子依赖的聚合/FY 切片 matrix 不合规, 新建 `r15` | `RECON_CON_EP` 切到 `gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll`; `RECON_DIV_YIELD_TTM` 切到 GILD 分红事件 raw-state 四矩阵, 在 `calc()` 内按已实施分红事件和除权日滚动 12 个月求和 | r15 只重跑受影响的 `RECON_CON_EP` 与 `RECON_DIV_YIELD_TTM`; 旧 r14 结果不得作为这两个因子的 standard 入库证据 |

### 当前复现范围裁决

本轮 r4 的目标是复现研报中的 13 个回归重构单因子, 不复现 strategy:

- **纳入本轮 gate**: §4.2 的 13 个 `RECON_*` 因子、§8.2 单因子 IC/ICIR/IC 胜率、§8.3 A1-A6 单因子/相关性辅助锚点。
- **不纳入本轮 gate**: 单因子 MFE 组合、对称正交等权复合因子、中证 500 指数增强组合、§8.3 A7-A9 复合因子锚点。
- **standard 口径**: r4 单因子 full align 通过后, 仅允许讨论 13 个单因子的 standard; strategy 或复合因子若以后启动, 必须另开 strategy/factor 子项目并重走 SPEC。

---

## 2 经济逻辑

### 市场低效来源

传统基本面因子 (EP, BP, ROE 等) 以比值 A/B 构建, 分母 B 接近 0 时产生除数效应 — 因子取值异常高/低, 截面去极值仅压缩距离但**不改变排序**, 因此噪声样本仍占据多头/空头位置。📖 p7-8

截面回归重构将 "个体除法" 转化为 "截面整体回归":
- 所有股票的 A 与 B 在截面上进行整体比较, 得到比值的中枢
- 每只股票的取值离该中枢的距离构成相对因子值
- 残差自然剥离了市值/行业的截面行情影响, 时序可比性更纯粹 📖 p8

### 为何持续

- 回归残差保留了原始因子的经济含义 (传统 vs 回归版截面相关系数约 0.89 📖 p8), 但抗噪能力更强; 回归版月度自相关系数从 0.97 降至 0.95, 时序可比性更纯粹 📖 p9 表1
- 尤其在中小市值 (中证 1000/国证 2000) 等噪声含量高的宽基上, 改善效果最显著 📖 p16-17

### 何时失效

- 市场极端一致预期时 (如牛市末期所有股票估值同步偏离), 截面回归 R² 极高, 残差趋近 0, 因子失去区分度
- 行业/市值风格剧烈切换期, 中性化可能过度剥离有效信号

---

## 3 参数词汇表

### 3.1 统一方法论参数

| 参数 | 含义 | 当前值 | 单位 | 约束 | 来源 |
|------|------|--------|------|------|------|
| `slog_transform` | 对数化方法 | `sign(x)·ln(\|x\|+1)` | — | 处理负值/零值 | 📖 p8 |
| `regression_method` | 截面回归类型 | OLS | — | 每个截面日独立回归 | [假设] 原文 p8 给出回归公式但未显式指定 OLS, 从标准记法推断 |
| `winsorize_method` | 去极值方法 | MAD | — | 中位数绝对偏差法 | [假设] 原文未明确, 采用行业通用 MAD 3 倍 |
| `winsorize_n` | 去极值倍数 | 3 | 倍 | MAD 的 3 倍 | [假设] |
| `standardize_method` | 标准化方法 | Z-score | — | (x - μ) / σ | [假设] 原文称"标准化", 默认 Z-score |
| `neutralize_style` | 市值行业中性化 | WLS on 市值 + 行业哑变量 | — | 中信一级行业 | [假设] 原文 p10 图10 仅写"市值行业中性化", 未指定 WLS/OLS, WLS 为行业通用选择 |
| `fill_missing` | 缺失值填充 | 截面中位数 | — | slog 后截面中位数填充 | [假设] 原文称"填充缺失值"未指定方法 |
| `frequency` | 因子值刷新频率 | M (月频) | — | 月末最后一个交易日 | 📖 p10 |
| `rebal_period` | 调仓周期 | M | — | 与因子值刷新一致 | 📖 p10 |

### 3.2 回测参数

| 参数 | 含义 | 当前值 | 来源 |
|------|------|--------|------|
| `backtest_start` | 回测起始 | 2010-01-01 | 📖 p10 |
| `backtest_end` | 回测结束 | 2023-12-31 | 📖 p10 |
| `n_groups` | 分组数 | 10 | 📖 p10 "十分组" |
| `ic_method` | IC 计算 | rank IC (Spearman) | [假设] 原文说"月度IC"未指定方法, 行业标准为 rank IC |

### 3.3 因子特有参数

| 因子 | 特有参数 | 说明 | 来源 |
|------|---------|------|------|
| QuartNPYOY | `yoy_lag = 4` | 同比滞后 4 个季度 | 📖 p17 |
| EPTTM | TTM = 最近 4 个单季累加 | — | 📖 p23 |
| DivYieldTTM | TTM = 过去一年分红预案总额 | 滚动 12 个月窗口 | 📖 p33 |
| ConEP | GoGoal 原生滚动一致预期净利润 | `con_np_roll` | 📖 p35; r7 已补齐朝阳永续 `consensus_roll.con_np_roll` 2006-2026 全量历史 |
| DeltaROE | `Δ净利润 = Quart_E_t - Quart_E_{t-4}` | 近似 DeltaROE | 📖 p39 |
| EPTTM_ZScore | `window = 244` 交易日 | 约一年 | 📖 p41 |
| PB_ROE | `rank(ROE_recon) - rank(-BP_recon)` | 翻转方向使高值=盈利优于估值=做多信号, 与原文 IC=+0.076 一致 | 📖 p43 |

---

## 4 因子定义

### 4.1 统一截面回归重构框架

所有因子共享以下计算流程 📖 p10 图10:

**Step 1 — signed-log 变换**:
```
slog(x) = sign(x) · ln(|x| + 1)
```
对回归项 A 和被回归项 B 分别做 slog 变换。

**Step 2 — 缺失值填充**:
slog 变换后, 对截面缺失值用截面中位数填充 [假设]。

**Step 3 — 截面去极值**:
对 slog(A) 和 slog(B) 分别做 MAD 3 倍去极值 [假设]。

**Step 4 — 截面 OLS 回归**:
```
slog(A_i) = β · slog(B_i) + α + ε_i
```
在每个截面日, 对所有股票做 OLS 回归, 取残差 ε_i 作为原始因子值。

**Step 5 — 残差后处理**:
```
ε → MAD 去极值 → Z-score 标准化
→ 市值 + 中信一级行业中性化 (WLS)
→ MAD 去极值 → Z-score 标准化
→ 最终因子值
```

**环节裁决**: 原文 p10 图10 明确把两次“标准化”和一次“市值行业中性化”都放在因子值构造内部, 且顺序为 `残差去极值 → 标准化 → 中性化 → 去极值 → 标准化`。因此 `SPEC.7 neutralize_industry=false`, backtest 层不得再做行业中性化; `SPEC.7 winsorize_sigma=None`、`SPEC.7 standardize=none`, backtest 层仅按因子值原始顺序做 IC / 分组 / NAV 评价, 不再做二次去极值、rank_pct 或其他截面标准化。

### 4.2 各因子回归规格

| # | factor_code | 回归项 A (被解释变量) | 被回归项 B (解释变量) | 回归公式 | 来源 |
|---|-------------|---------------------|---------------------|---------|------|
| 1 | `RECON_QUART_EP` | 单季净利润 `Quart_E` | 总市值 `MV` | `slog(Quart_E) = β·ln(MV) + α + ε` | 📖 p12 |
| 2 | `RECON_QUART_NP_YOY` | 本期单季净利润 `Quart_E_t` | 去年同期单季净利润绝对值 `abs(Quart_E_{t-4})` | `slog(Quart_E_t) = β·slog(abs(Quart_E_{t-4})) + α + ε` | 📖 p17 |
| 3 | `RECON_EPTTM` | TTM 净利润 `TTM_E` | 总市值 `MV` | `slog(TTM_E) = β·ln(MV) + α + ε` | 📖 p23 |
| 4 | `RECON_QUART_SP` | 单季营收 `Quart_S` | 总市值 `MV` | `slog(Quart_S) = β·ln(MV) + α + ε` | 📖 p25 |
| 5 | `RECON_QUART_CFP` | 单季经营现金流净额 `Quart_CFOA` | 总市值 `MV` | `slog(Quart_CFOA) = β·ln(MV) + α + ε` | 📖 p27 |
| 6 | `RECON_BP` | 净资产 `Book` | 总市值 `MV` | `slog(Book) = β·ln(MV) + α + ε` | 📖 p29 |
| 7 | `RECON_CASH_VAL` | 现金及等价物 `Cash_equal` | 总市值 `MV` | `slog(Cash_equal) = β·ln(MV) + α + ε` | 📖 p31 |
| 8 | `RECON_DIV_YIELD_TTM` | TTM 分红总额 `TTM_div` | 总市值 `MV` | `slog(TTM_div) = β·ln(MV) + α + ε` | 📖 p33 |
| 9 | `RECON_CON_EP` | 一致预期滚动净利润 `Con_np_roll` | 总市值 `MV` | `slog(Con_np_roll) = β·ln(MV) + α + ε` | 📖 p35 |
| 10 | `RECON_QUART_ROE` | 单季净利润 `Quart_E` | 净资产 `Book` | `slog(Quart_E) = β·slog(Book) + α + ε` | 📖 p37 |
| 11 | `RECON_DELTA_ROE` | 单季净利润变化 `Delta_Quart_E` | 净资产 `Book` | `slog(Delta_Quart_E) = β·slog(Book) + α + ε` | 📖 p39 |
| 12 | `RECON_EPTTM_ZSCORE` | — (衍生) | — | 见 §4.3 | 📖 p41 |
| 13 | `RECON_PB_ROE` | — (衍生) | — | 见 §4.4 | 📖 p43 |

**注意**: 当 B 为总市值 MV (恒正) 时, `slog(MV) = ln(MV + 1) ≈ ln(MV)`, 原文直接写 `ln(MV)` 📖。当 B 可能为负 (如净资产、去年同期净利润) 时, 使用完整 slog 变换。

### 4.3 EPTTM 滚动 ZScore (衍生因子)

📖 p41: 对每只股票每个截面日, 用回归重构版 EPTTM 因子值做滚动标准化:

```
RECON_EPTTM_ZSCORE = (EPTTM_recon_t - ts_wmean(EPTTM_recon, 244)) / ts_std(EPTTM_recon, 244)
```

- `EPTTM_recon_t`: 当日回归重构版 EPTTM 值 (先按 §4.1 计算因子 #3 的中间结果, 即截面回归残差, 不经市值行业中性化)
- `ts_wmean`: 过去 244 个交易日的加权均值 [假设: 原文写 `ts_wmean`, 假设等权均值]
- `ts_std`: 过去 244 个交易日的标准差
- 输出再经 §4.1 Step 5 的后处理 (去极值→标准化→中性化→去极值→标准化)

**口径歧义消融**: 📖 p41 原文写 `(EPTTM - ts_wmean(EPTTM, 244)) / ts_std(EPTTM, 244)`, 并称"将回归版本的 EPTTM 替换其中的 EPTTM"。此处"回归版本的 EPTTM"是截面回归残差 (Step 4 输出), 还是完整后处理后的因子值 (Step 5 输出)? [待消融] 选定方案: 使用 Step 4 截面回归残差先做时序 ZScore, 再统一进入 Step 5。理由不是“避免二次标准化”, 而是原文图10要求所有最终因子都经过 Step 5 的 `标准化 → 中性化 → 再标准化` 流程; p41 的滚动 ZScore是衍生因子自身公式, 不能替代最终后处理。

### 4.4 PB-ROE (衍生因子)

📖 p43: 原文公式 `rank(PB) - rank(ROE)`, "将回归版本的 PB 和 ROE 替换其中的 PB 和 ROE":

```
RECON_PB_ROE = rank(ROE_recon) - rank(-BP_recon)
```

- `BP_recon`: 回归重构版 BP 因子值 (因子 #6, Step 4 截面回归残差, BP 方向: 正值=便宜)
- `-BP_recon`: 取负号转为 PB 方向 (正值=贵), 匹配原文 rank(PB) 语义 📖 p43
- `ROE_recon`: 回归重构版单季 ROE 因子值 (因子 #10, Step 4 截面回归残差)
- `rank`: 截面升序排名, 值域 [0, 1] (rank percentile)
- 输出再经 §4.1 Step 5 后处理

**代码方向声明** (v0.1.1 修正):
- 原文 §2.6 回归 slog(Book)=β·ln(MV)+α+ε, 残差正值=净资产高于市值预期=便宜 (BP 方向)
- 原文 p43 公式 `rank(PB) - rank(ROE)` 报告 IC=+0.076, 说明原文因子方向为"高值=好" 📖
- 原文 PB-ROE 经济逻辑: 低 PB (便宜) + 高 ROE (盈利好) → 高因子值 → 好收益 → IC 正
- 原文 `rank(PB) - rank(ROE)` 实际隐含翻转: 高 PB-ROE = 盈利高于估值预期 = 好信号
- `code: rank(ROE_recon, ascending=True) - rank(-BP_recon, ascending=True)`
- 因子值高 = ROE排名高(盈利好) - PB排名低(便宜) = 盈利相对估值偏优 → 做多信号
- IC 正值 = 高 PB-ROE 表现好, 符合表34截面相关系数 EP↔PB-ROE=0.87 📖 p45

### 4.5 一致预期滚动净利润计算

📖 p35 原文仅称"分析师一致预期滚动净利润", 未给出滚动加权公式。

[r7 修复] 使用朝阳永续原生 `con_forecast_roll_stk.con_np_roll`:
```python
Con_np_roll = gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll
```
- `con_np_roll`: TTM 滚动一致预期净利润, 单位万元。
- matrix 血缘: `.data/raw/gogoal/consensus_roll/{year}.parquet` → `gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll`。
- 时间语义: `ann_date=biz_date=con_date`, T 日仅使用统计日不晚于 T 的供应商一致预期。
- [r15 修复] 旧 `gogoal_cn_eq_stock_consensus_roll_1d_con_np_roll` 属于 legacy derived matrix; 当前实现使用 raw-state matrix, 不在 matrix 层做 smoothing/blending。

**审计边界**: r6 的 Wind FY1/FY2 90D 滚动加权仅作为 substitute trial 保留对照, 不再作为当前 `RECON_CON_EP` 主口径。

### 4.5.1 TTM 分红事件聚合

📖 p33 原文使用过去一年分红总额 `TTM_div`。r15 起不再消费预聚合 TTM 分红 matrix, 改为在 factor consumer 内从 GILD 分红事件 raw-state matrix 聚合:

```python
valid_event = (
    totalcashdivicomrmb > 0
    and ifdividend == 1
    and eventprocedure == 3131
    and T - 365d < exdividate <= T
)
TTM_div = sum(totalcashdivicomrmb for valid_event)
```

- 输入 matrix: `gild_cn_eq_stock_dividinfo_event_totalcashdivicomrmb`, `gild_cn_eq_stock_dividinfo_event_ifdividend`, `gild_cn_eq_stock_dividinfo_event_eventprocedure`, `gild_cn_eq_stock_dividinfo_event_exdividate_days`。
- 时间语义: 所有事件 matrix 使用 `preserve_pit_history=True`; runner 先按 `ann_date <= T` 物理切片, `calc()` 再按 `exdividate_days` 过滤过去 365 日已实施分红。
- 状态口径: `eventprocedure=3131` 来自 GILD `LC_Dividend.EventProcedure` 的"方案实施"; `ifdividend=1` 来自 GILD `LC_Dividend.IfDividend` 的"分红"。
- 单位风险: GILD raw README 与 FIELD_INDEX 对 `TotalCashDiviComRMB` 单位存在"元/万元"文档不一致。r15 先保留 matrix 原始值, 与 `MV` 做 slog 回归时单位缩放主要进入截距; align 若出现异常再单独归因。

### 4.6 TTM 净利润 / 单季净利润计算

**TTM 净利润**: r14 起直接使用 RiceQuant 日频财务衍生因子 `net_profit_parent_company_ttm_0` (`ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0`)。

**单季净利润**: r14 起使用 RiceQuant 日频财务衍生因子 `net_profit_parent_company_mrq_0` (`ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_mrq_0`), 不再从累计利润表手工差分。

[历史经验] cumulative_np_single_quarter_diff: RiceQuant 利润表 `net_profit_parent_company` 为年度累计值, 非单季值。单季 = 本期累计 - 上期累计 (Q1 除外)。本轮使用 RiceQuant `cn_cs_factor_financial_1d` 的 MRQ 预计算字段规避累计差分, 但 PIT 口径以米筐 `get_factor` 实现为准。

### 4.7 DeltaROE 近似

📖 p39:
```
DeltaROE = Quart_ROE_t - Quart_ROE_{t-4}
         = Quart_E_t / Book_t - Quart_E_{t-4} / Book_{t-4}
```
考虑到 ROE 分母 (净资产) 时序变化较小, 近似为:
```
DeltaROE ≈ (Quart_E_t - Quart_E_{t-4}) / Book_t = Delta_Quart_E / Book
```
因此回归形式为:
```
slog(Delta_Quart_E) = β · slog(Book) + α + ε
```

---

## 5 数据合约

### 5.1 输入数据 (matrix 层)

| # | SPEC 变量 | matrix 名 | 字段 | 频率 | 单位 | 覆盖 | 状态 |
|---|---------|-----------|------|------|------|------|------|
| 1 | `Quart_E` (单季归母净利润) | `ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_mrq_0` | `net_profit_parent_company_mrq_0` | D (RQ factor) | RQ 原始金额单位 | 2005-01-04~2026-06-01 | ✅ HIT; r14 |
| 2 | `TTM_E` (TTM 归母净利润) | `ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0` | `net_profit_parent_company_ttm_0` | D (RQ factor) | RQ 原始金额单位 | 2005-01-04~2026-06-01 | ✅ HIT; r14 |
| 3 | `Quart_S` (单季营业收入) | `ricequant_cn_eq_stock_financial_1d_operating_revenue_mrq_0` | `operating_revenue_mrq_0` | D (RQ factor) | RQ 原始金额单位 | 2005-01-04~2026-06-01 | ✅ HIT; r14 |
| 4 | `Quart_CFOA` (单季经营现金流净额) | `ricequant_cn_eq_stock_financial_1d_cash_flow_from_operating_activities_mrq_0` | `cash_flow_from_operating_activities_mrq_0` | D (RQ factor) | RQ 原始金额单位 | 2005-01-04~2026-06-01 | ✅ HIT; r14 |
| 5 | `Book` (净资产/归母所有者权益) | `ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi` | `equity_parent_company` | Q (PIT) | 元 | 2005-04-06~2026-05-12 | ✅ HIT; existing matrix wired in r14 |
| 6 | `Cash_equal` (现金及等价物) | `ricequant_cn_eq_stock_financial_1d_cash_equivalent_mrq_0` | `cash_equivalent_mrq_0` | D (RQ factor) | RQ 原始金额单位 | 2005-01-04~2026-06-01 | ✅ HIT; r14 |
| 7 | `TTM_div` (TTM 分红总额) | `gild_cn_eq_stock_dividinfo_event_totalcashdivicomrmb` + `gild_cn_eq_stock_dividinfo_event_ifdividend` + `gild_cn_eq_stock_dividinfo_event_eventprocedure` + `gild_cn_eq_stock_dividinfo_event_exdividate_days` | 分红事件原始字段 | event/PIT | GILD 原始金额单位 | 1990-12-31~2026-03-31 | ✅ HIT; r15; consumer 内 rolling 365d 聚合 |
| 8 | `MV` (总市值) | `ricequant_cn_eq_stock_valuation_1d_market_cap` | `market_cap` | D | 元 | 2000-01-04~2026-06-02 | ✅ HIT; r14 |
| 9 | `Con_np_roll` (一致预期滚动净利润) | `gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll` | `con_np_roll` | D | 万元 | 2006-01-04~2026-06-02 | ✅ HIT; r15 GoGoal raw-state |
| 10 | `industry` (行业中性化) | `ricequant_cn_eq_stock_industry_change_industry_code` | `industry_code` | event_state_snapshot | code | 1990-12-01~2026-05-27 | ✅ HIT; r14; RQ 未声明中信/申万标准 |
| 11 | `close` (收盘价) | `ricequant_cn_eq_stock_quote_1d_close` | `close` | D | 元 | 2005~ | ✅ HIT |
| 12 | `adj_factor` (复权因子) | `ricequant_cn_eq_stock_quote_1d_adj_factor` | `ex_cum_factor` | D (event as-of fill) | 倍 | 2000-01-04~2026-05-28 | ✅ HIT; r13 起用于后复权收益评价 |
| 13 | `listed_date` (上市日期) | `ricequant_cn_cs_basicinfo_listed_date` | `listed_date` | static | 日期 | 2010~; 不含北交所 | ✅ HIT; backtest 预处理字段 |

### 5.2 数据缺口表

历史构建缺口与当前 r15 数据门:

| 缺口 | 解决方案 | 产物 |
|------|---------|------|
| [历史 r4] 单季营业收入 matrix | `raw_to_matrix.convert()` OTV form | `gild_cn_eq_stock_fininfo_is_q_totaloperatingrevenue`; r14 起不再作为当前依赖 |
| [历史 r4] TTM 分红滚动 matrix | 从 raw 分红事件流重建 rolling 12M sum | `gild_cn_eq_stock_dividinfo_ttm_totalcashdivicomrmb`; r15 起确认为不合规 legacy derived matrix, 不再作为当前依赖 |
| 一致预期 FY1 净利润 matrix | `raw_to_matrix.convert()` OTV form, FY1 切片 | `gogoal_cn_eq_stock_consensus_1d_con_np_fy1` |
| RECON_CON_EP r5 低于原文 | r5 发现 GoGoal FY0/FY1 只有 21 个 `biz_date` 行, 非日频 `Con_np_roll` | r15 使用 `gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll`; 不再消费 legacy derived roll matrix |
| GILD 财务/估值退出 | r14 补齐 RiceQuant `cn_cs_factor_financial_1d` 未落地字段并构建 6 个 matrix | `ricequant_cn_eq_stock_financial_1d_*` 6 个 matrix + `ricequant_cn_eq_stock_valuation_1d_market_cap` |

**r14 上游 matrix 构建入口 (standard gate)**:

- `data/pipeline/sources/ricequant/cn_cs_factor_financial_1d/build_financial_factor_matrices.py`
- `data/pipeline/sources/ricequant/cn_cs_industry_change/build_industry_matrix.py`
- 已有 RiceQuant matrix 未接入: r14 将已有 `ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi`、`ricequant_cn_eq_stock_industry_change_industry_code` 接入 `factor.py`; `Book` 与行业中性化不再依赖 GILD。

**r15 raw-state matrix 构建契约 (data-pipeline-update registry)**:

- `gogoal_consensus_roll_raw_direct_fields`: `gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll`
- `gild_dividinfo_event_direct_fields`: `gild_cn_eq_stock_dividinfo_event_totalcashdivicomrmb`, `gild_cn_eq_stock_dividinfo_event_ifdividend`, `gild_cn_eq_stock_dividinfo_event_eventprocedure`
- `gild_dividinfo_event_exdividate_days`: `gild_cn_eq_stock_dividinfo_event_exdividate_days`

### 5.3 数据源切换对照

原文数据源: Wind + 朝阳永续 📖 p7 "数据来源: Wind, 东方证券研究所" / p35 "Wind, 朝阳永续"

| 原文字段 | 原文数据源 | 实际 matrix 数据源 | 语义差异 | 影响评估 |
|--------|---------|----------------|--------|---------|
| 净利润 / 营收 / 现金流 / 现金 | Wind 财务数据 | RiceQuant `cn_cs_factor_financial_1d` | RQ 日频预计算字段, PIT 口径以米筐 `get_factor` 实现为准; 与 Wind/GILD 自建公式可能存在供应商差异 | 中 |
| 净资产 | Wind 财务数据 | RiceQuant `cn_cs_fin/bs/ALL` PIT matrix | 取 `equity_parent_company`, PIT 多版本保留 | 低~中 |
| 总市值 | Wind 行情 | RiceQuant 估值因子 `market_cap` | 总市值 = 总股本 × 收盘价, RQ README 标注单位为元 | 低 |
| 一致预期净利润 | Wind / 朝阳永续 | GoGoal `consensus_roll.con_np_roll` 原生滚动净利润 | 与原文"滚动一致预期净利润"语义最贴合; 不含预测类型字段 | 低~中; 仍需 r7 回测验证 IC/ICIR 是否贴近原文 |
| 中信一级行业 | Wind | RiceQuant `industry_change` 稳定编码 | RQ raw 未声明中信/申万标准, 行业名称与申万一级基本吻合但不可证明等同中信一级 | 中 |
| 分红数据 | Wind | GILD `LC_Dividend` 事件 raw-state | 按公告可见日 PIT 切片后, consumer 用 `ifdividend=1`、`eventprocedure=3131`、除权日滚动 365 日聚合; 与 Wind 分红字段及单位口径可能仍有差异 | 中 |

### 5.4 单位对齐

**r14 口径**: 保留供应商原始单位, 不做单位换算。

- RiceQuant `market_cap`: README 标注为元。
- RiceQuant `cn_cs_factor_financial_1d` 字段: 以米筐因子库原始金额单位为准。
- RiceQuant `cn_cs_fin/bs/ALL.equity_parent_company`: 元。
- GoGoal `con_np_roll`: 万元。
- GILD `TotalCashDiviComRMB`: 保留 matrix 原始值; raw README 与 FIELD_INDEX 单位描述不完全一致, align 单独观察。

**影响**: slog 后 OLS 中, 金额单位缩放主要影响截距和斜率; 大额金额下对残差排序影响有限, 但 `log(|x|+1)` 对小额/零值不是严格比例不变。r14 为忠实切源轮, 先不做跨源单位拟合, align 中若出现单字段异常再单独审计单位。

---

### 5.5 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 来源 |
|--------|------|-----------|------|-------|-----------|------|
| `ST_mask` | 排除 ST 股票 | `ricequant_cn_cs_st` / `is_st` | `eq` | `0` | `()` 全局 | [假设] 原文未提及 ST 过滤, 但行业惯例排除 |
| `suspend_mask` | 排除停牌股票 | `ricequant_cn_eq_stock_quote_1d_suspended` / `suspended` | `isna` | — | `()` 全局 | [假设] |

---

## 6 因子集声明

### 7.1 多因子声明 (13 个独立 Factor 类)

| 类名 (factor.py) | factor_code | factor_name | category | frequency | description |
|---|---|---|---|---|---|
| `Factor` (主) | `RECON_QUART_EP` | 回归重构单季EP | value | M | 单季净利润对总市值截面回归残差 |
| `ReconQuartNPYOYFactor` | `RECON_QUART_NP_YOY` | 回归重构单季净利同比增速 | growth | M | 单季净利润对去年同期绝对值截面回归残差 |
| `ReconEPTTMFactor` | `RECON_EPTTM` | 回归重构EPTTM | value | M | TTM净利润对总市值截面回归残差 |
| `ReconQuartSPFactor` | `RECON_QUART_SP` | 回归重构单季SP | value | M | 单季营收对总市值截面回归残差 |
| `ReconQuartCFPFactor` | `RECON_QUART_CFP` | 回归重构单季CFP | value | M | 单季经营现金流净额对总市值截面回归残差 |
| `ReconBPFactor` | `RECON_BP` | 回归重构BP | value | M | 净资产对总市值截面回归残差 |
| `ReconCashValFactor` | `RECON_CASH_VAL` | 回归重构现金估值 | value | M | 现金及等价物对总市值截面回归残差 |
| `ReconDivYieldTTMFactor` | `RECON_DIV_YIELD_TTM` | 回归重构股息率TTM | value | M | TTM分红对总市值截面回归残差 |
| `ReconConEPFactor` | `RECON_CON_EP` | 回归重构一致预期EP | value | M | 一致预期滚动净利润对总市值截面回归残差 |
| `ReconQuartROEFactor` | `RECON_QUART_ROE` | 回归重构单季ROE | profit | M | 单季净利润对净资产截面回归残差 |
| `ReconDeltaROEFactor` | `RECON_DELTA_ROE` | 回归重构DeltaROE | growth | M | 单季净利润同比变化对净资产截面回归残差 |
| `ReconEPTTMZScoreFactor` | `RECON_EPTTM_ZSCORE` | 回归重构EPTTM滚动ZScore | value | M | 回归重构EPTTM的滚动244日Z标准化 |
| `ReconPBROEFactor` | `RECON_PB_ROE` | 回归重构PB-ROE | value | M | 回归重构BP排名减ROE排名 |

---

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2010-01-01` | 必填 | 📖 p10 | score 计算起点 | 与原文回测起始一致 |
| `end` | `2023-12-31` | 必填 | 📖 p10 | score 计算终点 | 与原文回测截止一致 |
| `universe` | `all_market` | 必填 | 📖 p10 | 全市场股票池 | 与 `ids` 二选一 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | SPEC.5 | runner 日期/价格对齐 | 用于回测收益评价 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 默认 | 2026-06-02 用户裁决 | score 阶段价格对齐默认复权口径 | score 值本身不依赖收益, 该字段用于 runner 价格口径一致性 |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_period` | `20` | 无 | 必填 | 📖 p10; [假设] | 月频收益评价窗口 | 原文为月度 IC / 月频调仓, 以约 20 个交易日表达 |
| `entry_lag` | `1` | `1` | 建议显式 | [假设] | T 日信号次日建仓 | 原文未写建仓延迟 |
| `n_groups` | `10` | `10` | 建议显式 | 📖 p10 | 十分组测试 | 原文十分组 |
| `direction` | `high` | `high` | 建议显式 | SPEC.4 | 高分做多 | PB-ROE 等方向已在 calc 内调整为高值看多 |
| `universe` | `all_market` | `None` | 非默认时必填 | 📖 p10 | 回测股票池 | 全市场 |
| `start` | `2010-01-01` | `None` | 非默认时必填 | 📖 p10 | Backtest 起点 | 与 score 起点一致 |
| `end` | `2023-12-31` | `None` | 非默认时必填 | 📖 p10 | Backtest 终点 | 与 score 终点一致 |
| `fuzzy_rebalance_start` | `false` | `true` | 非默认时必填 | [假设] | 固定月末调仓起点 | 原文月频调仓, 不做多起点平均 |
| `winsorize_sigma` | `None` | `3.0` | 非默认时必填 | 2026-06-01 用户裁决 | 截面极值处理 | 因子定义内已按原文做 MAD 去极值, backtest 层显式 no-op |
| `standardize` | `none` | `rank_pct` | 非默认时必填 | 2026-06-01 用户裁决 | 截面标准化 | 因子定义内已按原文做 Z-score, backtest 层不再 rank_pct / zscore / minmax |
| `neutralize_industry` | `false` | `false` | 建议显式 | SPEC.4 | 不在 backtest 层重复中性化 | 因子 calc 已做市值行业中性化 |
| `exclude_untradeable` | `false` | `true` | 非默认时必填 | [假设] | 不额外剔除可交易池 | 原文未披露交易性过滤 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | SPEC.5 | 收益计算价格 | 与数据合约一致 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 默认 | 2026-06-02 用户裁决 | 后复权收益评价 | 因子回测不涉及初始资金, 后复权只修正分红送转导致的收益连续性 |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| 月频调仓 / 月度 IC | `rebalance_period=20`, `entry_lag=1` | 📖 p10; [假设] 次日建仓 | 不再写 legacy `horizons` |

### 7.4 r8+ 评价域消融计划

本节只登记临时 backtest override, 不改变 §4 因子公式、不改变 `RECON_CON_EP` score。所有变体均只重跑 `RECON_CON_EP`, 用于解释 r7 align 中 IC / ICIR / IC 胜率仍低于原文的评价域差距。若任一变体接近原文, 仍需重新 align 后由用户裁决是否纳入正式 SPEC.7。

| 变体 | override | 原文依据 / 审计动机 | 风险标注 |
|---|---|---|---|
| `period_21d` | `rebalance_period=21` | 原文写月度 IC, 21 个交易日更接近自然月收益窗口 | [评价域消融] |
| `fuzzy_start` | `fuzzy_rebalance_start=true` | 检查固定月末起点是否压低 IC 稳定性 | [评价域消融] |
| `loose_pool` | `exclude_st=false`, `exclude_suspended=false`, `min_listing_days=0` | 原文未披露 ST/停牌/上市天数过滤, 检查 AQH 默认过滤影响 | [评价域消融] |
| `adj_factor_on` | `adj_factor_field=ricequant_cn_eq_stock_quote_1d_adj_factor` | 原文未披露收益复权口径, 检查不复权收益评价假设 | [评价域消融] |
| `adj_factor_on_period_21d` | `adj_factor_field=ricequant_cn_eq_stock_quote_1d_adj_factor`, `rebalance_period=21` | 检查复权收益与 21D 月度窗口组合是否进一步贴近原文 | [评价域组合对照] |

### 7.5 r8-r12 评价域消融结果

目标锚点: `RECON_CON_EP` 原文 IC=0.051, ICIR=2.67, IC 胜率=80.36%。以下结果均固定 r7 GoGoal 原生 `con_np_roll` score, 只改 backtest 评价域。

| round | 变体 | IC | IC gap | ICIR | ICIR gap | IC胜率 | 胜率 gap | long_ann | rel_ann | max_dd | 结论 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `r7` | baseline GoGoal native | 0.04258 | -16.51% | 2.393 | -10.37% | 74.25% | -7.60% | 5.90% | 10.45% | -49.79% | 原生数据修复后仍低于原文 |
| `r8` | `period_21d` | 0.04295 | -15.79% | 2.356 | -11.78% | 72.89% | -9.29% | 5.90% | 10.45% | -49.79% | 21D 仅小幅改善 IC, 不改善稳定性 |
| `r9` | `fuzzy_start` | 0.04258 | -16.51% | 2.393 | -10.37% | 74.25% | -7.60% | 5.96% | 10.52% | -49.80% | 起点平均不解释 IC 差距 |
| `r10` | `loose_pool` | 0.04093 | -19.74% | 2.362 | -11.52% | 73.65% | -8.35% | 9.30% | 12.76% | -44.26% | 放宽股票池改善 NAV, 但压低 IC 锚点 |
| `r11` | `adj_factor_on` | 0.04647 | -8.88% | 2.637 | -1.23% | 75.45% | -6.11% | 11.23% | 7.36% | -44.41% | 当前最佳候选; 收益复权口径是主差异来源 |
| `r12` | `adj_factor_on_period_21d` | 0.04695 | -7.94% | 2.585 | -3.17% | 74.70% | -7.04% | 11.23% | 7.36% | -44.41% | IC 最高, 但 ICIR/胜率弱于 r11 |

**当前裁决建议**: 将 `adj_factor_field=ricequant_cn_eq_stock_quote_1d_adj_factor` 作为 `RECON_CON_EP` 的正式评价域候选进入下一轮 full align。`rebalance_period=21` 和 `loose_pool` 不建议纳入正式 SPEC.7。即便 r11 已使 ICIR 接近原文, IC 和 IC 胜率仍超过 5% 偏差阈值, 因此 standard gate 继续阻塞, 等待 r11 full align 与用户口径裁决。

### 7.6 r13 全因子复权回测

r13 将 `adj_factor_field=ricequant_cn_eq_stock_quote_1d_adj_factor` 纳入正式 SPEC.7, 固定 §4 因子公式和 §7.2 其他评价参数, 对 13 个单因子全部重跑 score + backtest。该轮用于替代 r5/r7/r8-r12 的原始收盘价或单因子消融评价域, 作为后续 full align 的主输入。

| factor_code | IC | ICIR | long_ann | rel_ann | max_dd | suspect | duplicate |
|---|---:|---:|---:|---:|---:|---|---|
| `RECON_BP` | 0.0516 | 1.7096 | 8.77% | 4.77% | -45.92% | false | PASS |
| `RECON_CASH_VAL` | 0.0393 | 1.9713 | 10.49% | 6.57% | -47.54% | false | PASS |
| `RECON_CON_EP` | 0.0465 | 2.6372 | 11.23% | 7.36% | -44.41% | false | PASS |
| `RECON_DELTA_ROE` | 0.0613 | 3.9132 | 12.69% | 8.75% | -46.41% | false | PASS |
| `RECON_DIV_YIELD_TTM` | 0.0345 | 1.7569 | 9.63% | 5.60% | -48.42% | false | PASS |
| `RECON_EPTTM` | 0.0610 | 2.9698 | 16.64% | 12.46% | -43.49% | false | PASS |
| `RECON_EPTTM_ZSCORE` | 0.0876 | 4.2624 | 18.68% | 15.20% | -41.53% | false | PASS |
| `RECON_PB_ROE` | 0.0923 | 3.9785 | 22.31% | 17.85% | -43.15% | false | PASS |
| `RECON_QUART_CFP` | 0.0329 | 2.8720 | 8.02% | 4.12% | -47.81% | false | PASS |
| `RECON_QUART_EP` | 0.0877 | 4.0957 | 24.41% | 19.97% | -44.94% | false | PASS |
| `RECON_QUART_NP_YOY` | 0.0719 | 3.3655 | 18.96% | 14.92% | -46.34% | false | PASS |
| `RECON_QUART_ROE` | 0.0609 | 2.5130 | 19.26% | 15.17% | -46.13% | false | PASS |
| `RECON_QUART_SP` | 0.0478 | 1.7171 | 11.44% | 7.40% | -45.57% | false | PASS |

**r13 校验**: `validate_artifacts --rebalance-period 20` PASS; 13/13 因子 `params.json` 均记录 `adj_factor_field=ricequant_cn_eq_stock_quote_1d_adj_factor`; duplicate preprocess 全部 PASS; `RECON_EPTTM_ZSCORE` leakage 为 WARN, 原因为 2010-01-29 单个首期截面全空, 首个有效截面 2010-02-26, 属于 244 日衍生窗口起步期。

### 7.7 r14 RiceQuant 全面替换轮

r14 固定 r13 的正式评价域 (`adj_factor_field=ricequant_cn_eq_stock_quote_1d_adj_factor`, `winsorize_sigma=None`, `standardize=none`), 仅替换 §5.1 数据依赖: GILD 财务/估值/行业不再进入 `factor.py`; RiceQuant `cn_cs_factor_financial_1d`、`cn_cs_fin/bs/ALL`、`cn_cs_factor_valuation_1d` 与 `cn_cs_industry_change` 成为当前实现主口径。

| factor_code | IC | ICIR | long_ann | rel_ann | max_dd | suspect | duplicate |
|---|---:|---:|---:|---:|---:|---|---|
| `RECON_BP` | 0.0532 | 1.7576 | 8.55% | 4.82% | -46.24% | false | PASS |
| `RECON_CASH_VAL` | 0.0383 | 1.9517 | 9.42% | 5.81% | -47.02% | false | PASS |
| `RECON_CON_EP` | 0.0476 | 2.6652 | 10.67% | 7.07% | -45.22% | false | PASS |
| `RECON_DELTA_ROE` | 0.0268 | 1.8826 | 9.13% | 5.63% | -47.61% | false | PASS |
| `RECON_DIV_YIELD_TTM` | 0.0316 | 2.0004 | 10.96% | 7.20% | -45.65% | false | PASS |
| `RECON_EPTTM` | 0.0423 | 2.2049 | 10.21% | 6.58% | -45.15% | false | PASS |
| `RECON_EPTTM_ZSCORE` | 0.0516 | 2.6336 | 9.14% | 6.27% | -41.65% | false | PASS |
| `RECON_PB_ROE` | 0.0630 | 3.0653 | 14.74% | 10.91% | -43.68% | false | PASS |
| `RECON_QUART_CFP` | 0.0274 | 2.7544 | 8.68% | 5.10% | -48.43% | false | PASS |
| `RECON_QUART_EP` | 0.0548 | 3.1820 | 14.51% | 10.79% | -43.46% | false | PASS |
| `RECON_QUART_NP_YOY` | 0.0367 | 2.4460 | 8.21% | 4.88% | -46.24% | false | PASS |
| `RECON_QUART_ROE` | 0.0253 | 1.1726 | 9.50% | 6.13% | -44.44% | false | PASS |
| `RECON_QUART_SP` | 0.0396 | 1.4156 | 8.64% | 4.95% | -45.31% | false | PASS |

**r14 校验**: construct CP0-2 为 `26 PASS / 0 FAIL / 0 WARN`; `validate_artifacts --rebalance-period 20` PASS; 13/13 因子 `params.json` 均记录 `adj_factor_field=ricequant_cn_eq_stock_quote_1d_adj_factor`, `winsorize_sigma=None`, `standardize=none`; duplicate preprocess 全部 PASS。唯一通用 warning 为 benchmark 未提供 `benchmark_field`, 标准回测退化到 universe equal-weight benchmark, 不影响 IC/ICIR 和十分组排序。

### 7.8 r15 raw-state matrix 迁移轮

r15 仅重跑用户指出的两个已标准化因子: `RECON_CON_EP` 与 `RECON_DIV_YIELD_TTM`。本轮不改变 §4 公式和 §7.2 评价域, 只把不合规 matrix 依赖替换为 raw-state matrix, 并把 FY/TTM 聚合逻辑留在 factor consumer 内。

| factor_code | IC | ICIR | IC胜率 | long_ann | rel_ann | max_dd | suspect | duplicate |
|---|---:|---:|---:|---:|---:|---:|---|---|
| `RECON_CON_EP` | 0.0476 | 2.6652 | 73.65% | 10.67% | 7.07% | -45.22% | false | PASS |
| `RECON_DIV_YIELD_TTM` | 0.0273 | 1.6739 | 65.87% | 7.94% | 4.19% | -48.43% | false | PASS |

**r15 校验**: `validate_artifacts --rebalance-period 20` PASS; 两个因子 `factor_quick_check.json` 均为 `ok=true`, `standard_low_frequency=PASS`; `ALIGN_REPORT.md` 判定为 `accepted_with_residual`。通用 warning 为 RiceQuant 行业 matrix 水位提示, 不影响本轮 raw-state matrix 主输入。

---

## 8 Backtest预期 (本轮单因子 gate)

### 8.1 回测设置

- **回测起始**: 2010-01-01 📖 p10
- **回测截止**: 2023-12-31 📖 p10
- **频率**: 月频 (M) 📖 p10
- **分组数**: 10 📖 p10
- **IC 方法**: rank IC (Spearman) [假设]
- **本轮验收边界**: 仅验收 13 个单因子的 score/backtest 产物; 不做 MFE、复合因子或指数增强 strategy。

### 8.2 预期 IC/IR 范围 (回归版因子)

| factor_code | 预期 IC 均值 | 预期 ICIR | 预期 IC 胜率 | 来源 |
|---|---|---|---|---|
| `RECON_QUART_EP` | 0.069 | 4.39 | 92.26% | 📖 p13 表2 |
| `RECON_QUART_NP_YOY` | 0.055 | 3.21 | 82.74% | 📖 p18 表7 |
| `RECON_EPTTM` | 0.055 | 2.81 | 79.76% | 📖 p23 表12 |
| `RECON_QUART_SP` | 0.041 | 1.45 | 63.69% | 📖 p25 表14 |
| `RECON_QUART_CFP` | 0.027 | 2.98 | 80.95% | 📖 p27 表16 |
| `RECON_BP` | 0.045 | 1.40 | 60.71% | 📖 p29 表18 |
| `RECON_CASH_VAL` | 0.036 | 1.77 | 64.88% | 📖 p31 表20 |
| `RECON_DIV_YIELD_TTM` | 0.042 | 2.71 | 79.76% | 📖 p33 表22 |
| `RECON_CON_EP` | 0.051 | 2.67 | 80.36% | 📖 p35 表24 |
| `RECON_QUART_ROE` | 0.046 | 2.16 | 75.00% | 📖 p37 表26 |
| `RECON_DELTA_ROE` | 0.049 | 3.61 | 85.71% | 📖 p40 表28 |
| `RECON_EPTTM_ZSCORE` | 0.070 | 3.63 | 88.10% | 📖 p41 表30 |
| `RECON_PB_ROE` | 0.076 | 3.70 | 86.90% | 📖 p43 表32 |

### 8.3 中间验证锚点

| 锚点 | 描述 | 指标 | 预期值 | 本轮用途 | 来源 |
|------|------|------|--------|--------|------|
| **A1** | 回归重构 EPTTM IC 均值 (方法论验证) | IC_mean | 0.058 | 单因子辅助 gate | 📖 p9 表1 |
| **A2** | 回归重构 EPTTM ICIR | ICIR | 2.18 | 单因子辅助 gate | 📖 p9 表1 |
| **A3** | 回归重构 EPTTM IC 胜率 | IC_winrate | 73.81% | 单因子辅助 gate | 📖 p9 表1 |
| **A4** | 传统 EPTTM IC 均值 (基线对照) | IC_mean | 0.035 | 背景对照, 不阻塞 | 📖 p9 表1 |
| **A5** | 单季EP ↔ PB-ROE 截面相关系数 | cross_corr | 0.87 | 单因子相关性辅助 gate | 📖 p45 表34 |
| **A6** | 单季EP ↔ 单季ROE 截面相关系数 | cross_corr | 0.85 | 单因子相关性辅助 gate | 📖 p45 表34 |
| **A7** | 回归版复合因子 ICIR | ICIR | 4.32 | out-of-scope: strategy/复合因子后续子项目 | 📖 p46 表35 |
| **A8** | 回归版复合因子 IC 胜率 | IC_winrate | 91.07% | out-of-scope: strategy/复合因子后续子项目 | 📖 p46 表35 |
| **A9** | 回归版复合因子月均多头超额 | long_excess | 1.10% | out-of-scope: strategy/复合因子后续子项目 | 📖 p46 表35 |

**本轮判定规则**: §8.2 的 13 个单因子终态指标是主 gate; A1-A6 是辅助锚点; A7-A9 只保留为研报背景, 不作为本轮阻塞项。

---

## 9 前视偏差清单

- [高] 财报发布延迟: `cn_cs_factor_financial_1d` 为 RiceQuant 日频预计算字段, ann_date=biz_date=date, PIT 口径以米筐 `get_factor` 实现为准; 这与自建公告日 PIT 财务 matrix 不完全等价, r14 align 必须单独观察财务因子锚点偏差
- [中] 分红事件可见日: r15 使用 GILD 分红事件 raw-state matrix, runner 按 `ann_date <= T` 切片; factor consumer 再按除权日滚动 365 日聚合。若 `TotalCashDiviComRMB` 单位口径与市值不一致, slog 回归中主要影响截距但仍需在 align 中观察排序影响
- [中] 行业分类生效日: r14 使用 RiceQuant `industry_change` event_state matrix; RQ 未声明中信/申万标准, MatrixAdapter.load_state_panel 按事件状态 as-of 到回测日期
- [中] 一致预期数据时点: 分析师预期使用 T 日可见的最新预期。检查: r7 GoGoal `con_np_roll` matrix 以 `con_date` 为 `ann_date=biz_date`, MatrixAdapter/PIT 仅取统计日不晚于 T 的数据; r6 Wind substitute 仅作历史对照
- [中] 累计值→单季差分: r14 使用 RiceQuant MRQ 预计算字段, 不从累计利润表差分; 若改回三表字段必须重新执行累计→单季差分审计
- [低] 市值使用 T 日收盘值, 回归在 T 日盘后计算, 无前视。检查: MV matrix 日期 = 因子计算日期
- [低] 截面回归使用当期截面全部股票: 不存在前视, 但需确认不包含次日才公告财报的股票。PIT 切片保证
- [低] EPTTM ZScore 滚动窗口: 过去 244 日回看, 不含 T+1 及之后。标准 rolling 窗口, 无前视

---

## 历史经验

| 经验文件 | 标签 | 类别 | 注入位置 | 建议 |
|---------|------|------|---------|------|
| `cumulative_np_single_quarter_diff.md` | failure, factor_spec, financial_data, ricequant | 数据口径 | §4.6 + §9 #8 | r14 使用 RiceQuant MRQ 预计算字段; 若回到累计利润表字段仍需差分 |

# SPEC — bf_behavioral_finance

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件".
>
> **★ BaseFactor 注册字段 (必填)**:
> - **factor_code**: `BF_BEHAVIORAL_FINANCE`
> - **factor_name**: `行为金融选股因子`
> - **author**: `panyue`
> - **version**: `0.1.0`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `M`
> - **description**: `复现中信建投行为金融学三大类18个因子的选股能力 (锚定效应+前景理论+羊群效应)`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `行为金融学在量化选股中的应用（中信建投）`
> - **文献ID**: manual_20260328_c7912a
> - **因子族**: —
> - **风格预分类**: `行为金融 / 锚定效应 / 前景理论 / 羊群效应`
> - **架构路径**: `single_stage`
> - **架构依据**: `18 个子因子均为研报终端评估对象, 各自在 calc() 内独立完成信号计算; 无需拆出可复用的 matrix_derived 中间因子。`

---

## 1. 来源

- **报告标题**: 行为金融学在量化选股中的应用
- **中文名**: 行为金融选股
- **文献ID**: manual_20260328_c7912a
- **作者/机构**: 陈升锐 / 中信建投证券
- **地址**: `.data/literature/docs/manual/20230827-中信建投金融产品-行为金融学在量化选股中的应用.pdf`
- **复现起止时间**: 2010-01-01 ~ 2023-01-31
- **关键章节摘录**:
  - 第1页 (核心观点): 三类因子中羊群效应因子最优, SLSV_top_50 年化多空 21.19%, 夏普 1.23, IC_IR 1.14
  - 第2页 (表2): 行为金融因子分类体系 — 锚定效应 7 + 前景理论 5 + 羊群效应 5, 共 17 个因子
  - 第2页 (§1.3 测试框架): 回测 2010/01-2023/01, 全市场, 月频调仓, 极值 3σ 剔除, 10 分位
  - 第11页: 前景理论参数 α=0.88, λ=2.25, γ=0.61, δ=0.69 (Tversky & Kahneman 1992)
  - 第12页 (§3.2): 累积前景理论因子 PTV 公式
  - 第16-17页 (§4.1.2): LSV/SLSV 羊群效应模型定义
  - 第24页 (表11): 行为金融因子与其他大类因子的相关系数
- **暂停推进**: 是 (2026-06-03: 当前 `factor.py` 依赖已删除的非法派生 matrix `ricequant_cn_eq_stock_quote_1d_limit_hit`, 需重写后恢复)
- **是否废弃**: 否 (研究主题保留; 当前实现与既有结果撤回)
- **本轮撤回决议 (2026-06-03)**: 撤回当前 `factor.py` 实现及其历史 round 结论作为 standard gate 依据。旧实现把 `(high==low) & (volume>0)` 一字板判断隐藏进 matrix `ricequant_cn_eq_stock_quote_1d_limit_hit`, 违反 matrix 只能沉淀 raw-derived state 的数据边界。后续修复必须直接依赖原始字段 matrix (`close/open/high/low/limit_up/limit_down/volume`) 并在 factor 消费端显式实现涨跌停/一字板/可交易性逻辑, 不得再新建业务判断 matrix。

---

## 2. 经济逻辑

行为金融学认为市场参与者是非完全理性的, 认知偏差和情感偏差导致股票价格偏离内在价值。本因子族利用三类效应构建选股因子:

1. **锚定效应 (Anchoring)**: 投资者以过去业绩/分析师预测为锚点, 产生系统性偏差 📖 p2-3
2. **前景理论 (Prospect Theory)**: 损失厌恶 + 概率扭曲 → 累积前景价值高的股票被高估 📖 p8-12
3. **羊群效应 (Herding)**: 基金跟风买卖 → SLSV 高的股票被过度交易, 未来收益低 📖 p15-17

**为何持续**: A股散户占比高, 行为偏差更显著; 分析师预测存在系统性偏差; 前景理论是人类认知底层特征。

**何时失效**: 极端事件 (流动性危机、政策突变) 时行为因子可能失效。

---

## 3. 参数词汇表

### 3.1 共享参数 (测试框架)

| 参数名 | 单位 | 含义 | 当前值 | 约束 | 出处 |
|-------|------|------|-------|------|------|
| `backtest_start` | date | 回测起始 | 2010-01-01 | — | 📖 p2 §1.3 |
| `backtest_end` | date | 回测结束 | 2023-01-31 | — | 📖 p2 §1.3 |
| `universe` | — | 样本池 | 全市场 A 股 | — | 📖 p2 §1.3 |
| `frequency` | — | 调仓频率 | M (月频, 每月最后交易日) | — | 📖 p2 §1.3 |
| `n_groups` | — | 多空分层组数 | 10 | >0 | 📖 p2 §1.3 |
| `outlier_std` | σ | 极值处理 (剔除) | 3.0 | >0 | 📖 p2 §1.3 |
| `missing_action` | — | 缺失值处理 | 直接剔除 | — | 📖 p2 §1.3 |
| `benchmark` | — | 基准 | 中证全指 (000985.XSHG) | — | 📖 p1 |

### 3.2 前景理论参数

| 参数名 | 值 | 出处 |
|-------|-----|------|
| `ptv_alpha` | 0.88 | 📖 p11 |
| `ptv_lambda` | 2.25 | 📖 p11 |
| `ptv_gamma` | 0.61 | 📖 p11 |
| `ptv_delta` | 0.69 | 📖 p11 |

### 3.3 子因子清单 (18 个 Factor 类)

| 标识符 | 中文名 | 分类 | 因子方向 | 说明 | 来源 |
|--------|--------|------|---------|------|------|
| `BF_ANCHOR_LONG_1Y` | 长期成长因子1 | 锚定效应 | 正向 | 过去一年年报归母净利润同比增速 | 📖 p3-p4 |
| `BF_ANCHOR_LONG_2Y` | 长期成长因子2 | 锚定效应 | 正向 | 过去两年 | 📖 p3-p4 |
| `BF_ANCHOR_LONG_3Y` | 长期成长因子3 | 锚定效应 | 正向 | 过去三年 | 📖 p3-p4 |
| `BF_ANCHOR_SHORT_QOQ` | 短期成长因子1 | 锚定效应 | 正向 | 单季度净利润同比增速 | 📖 p4 |
| `BF_ANCHOR_SHORT_TSRANK` | 短期成长因子2 | 锚定效应 | 正向 | 上述增速在过去8季度的时序排名 | 📖 p5 |
| `BF_ANCHOR_CAF_EP` | CAF_EP | 锚定效应 | 正向 | 分析师锚定偏差 (EP 维度) | 📖 p6 |
| `BF_ANCHOR_CAF_BP` | CAF_BP | 锚定效应 | 正向 | 分析师锚定偏差 (BP 维度) | 📖 p7 |
| `BF_PROSPECT_PTV_20M` | 月频PTV_20M | 前景理论 | 反向 | 20 个月收益率构建 PTV | 📖 p13 |
| `BF_PROSPECT_PTV_40M` | 月频PTV_40M | 前景理论 | 反向 | 40 个月 | 📖 p13 |
| `BF_PROSPECT_PTV_60M` | 月频PTV_60M | 前景理论 | 反向 | 60 个月 | 📖 p13 |
| `BF_PROSPECT_PTV_20D` | 日频PTV_20D | 前景理论 | 反向 | 20 天收益率构建 PTV | 📖 p14 |
| `BF_PROSPECT_PTV_40D` | 日频PTV_40D | 前景理论 | 反向 | 40 天 | 📖 p15 |
| `BF_PROSPECT_PTV_60D` | 日频PTV_60D | 前景理论 | 反向 | 60 天 (报告矛盾项, 超集覆盖) | [假设] 超集覆盖 |
| `BF_HERDING_SLSV_ALL` | SLSV_all | 羊群效应 | 反向 | 全持仓 SLSV 时序排名 | 📖 p19 |
| `BF_HERDING_SLSV_TOP10` | SLSV_top10 | 羊群效应 | 反向 | 前10大重仓 | 📖 p20 |
| `BF_HERDING_SLSV_TOP20` | SLSV_top20 | 羊群效应 | 反向 | 前20大重仓 | 📖 p21 |
| `BF_HERDING_SLSV_TOP50` | SLSV_top50 | 羊群效应 | 反向 | 前50大重仓 | 📖 p22 |
| `BF_HERDING_SLSV_TOP100` | SLSV_top100 | 羊群效应 | 反向 | 前100大重仓 | 📖 p23 |

> **因子方向**: 正向 = 因子值越高, 期望未来收益越高 (IC > 0); 反向 = 因子值越高, 未来收益越低 (IC < 0), FactorRunner 评估时取负号使 Q1=多头。

---

## 4 因子定义

### 4.1 锚定效应 — 长期成长因子

$$Profit\_yoy = \frac{Net\_profit_{t_2} - Net\_profit_{t_1}}{Net\_profit_{t_1}}$$

📖 p3 §2.2.1。使用年报归母净利润, PIT 口径 (以财报公告日为准)。

### 4.2 锚定效应 — 短期成长因子

- **短期成长1**: 单季度归母净利润同比增速 📖 p4

$$ShortGrowth1 = \frac{NP_{q} - NP_{q-4}}{NP_{q-4}}$$

- **短期成长2**: 上述增速在过去 8 季度的时间序列排名 📖 p5

### 4.3 锚定效应 — CAF 因子

📖 p3 §2.2.3

$$CAF\_EP_{i,t} = \frac{FEP_{i,t} - IFEP_t}{IFEP_t}, \quad FEP_{i,t} = \frac{1}{con\_pe_{i,t}}$$

$$CAF\_BP_{i,t} = \frac{FBP_{i,t} - IFBP_t}{IFBP_t}, \quad FBP_{i,t} = \frac{1}{con\_pb_{i,t}}$$

$IFEP_t / IFBP_t$ 为同行业所有股票 $FEP/FBP$ 的中位数 (行业分类: 申万一级 [假设])。

### 4.4 前景理论 — PTV 因子

累积前景理论 (Tversky & Kahneman 1992) 📖 p8-12

价值函数: $v(x) = x^{\alpha}$ (x≥0), $v(x) = -\lambda(-x)^{\alpha}$ (x<0)

权重函数: $w^+(P) = \frac{P^{\gamma}}{(P^{\gamma} + (1-P)^{\gamma})^{1/\gamma}}$, $w^-(P) = \frac{P^{\delta}}{(P^{\delta} + (1-P)^{\delta})^{1/\delta}}$

$$PTV_i = \sum_{i=-m}^{-1} v(r_i) \cdot \left[ w^-\left(\frac{i+m+1}{N}\right) - w^-\left(\frac{i+m}{N}\right) \right] + \sum_{i=1}^{n} v(r_i) \cdot \left[ w^+\left(\frac{n-i+1}{N}\right) - w^+\left(\frac{n-i}{N}\right) \right]$$

### 4.5 羊群效应 — SLSV 因子

📖 p16-17

$$LSV_{i,t} = |p_{i,t} - p_t| - AF(i,t)$$

$$SLSV_{i,t} = \begin{cases} LSV_{i,t} & p_{i,t} > p_t \\ -LSV_{i,t} & p_{i,t} < p_t \end{cases}$$

因子值为 SLSV 在时间序列上的百分位排名, 使用基金半年报+年报持仓数据。已预计算为 matrix (`bf_slsv_*`)。

### 4.6 方向声明

- **正向因子** (锚定 7 个): IC > 0, 值越大期望收益越高, FactorRunner 自然正排
- **反向因子** (前景 6 + 羊群 5): IC < 0, 值越大期望收益越低, calc 输出取负号

---

## 5 数据合约

### 5.1 Dependency 声明

| 用途 | matrix unique_name | Dependency 配置 | 状态 |
|------|-------------------|----------------|------|
| 收盘价 | `gild_cn_eq_stock_quote_1d_close_price` | `Dependency("close", window=60*22)` | ✅ |
| 复权因子 | `gild_cn_eq_stock_quote_1d_adj_factor` | `Dependency("adj_factor", window=60*22)` | ✅ |
| 单季度归母NP | `gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners` | `Dependency(..., pit_anchor="..._infopubldate_days")` | ✅ |
| NP 公告日 | `gild_cn_eq_stock_fininfo_is_q_infopubldate_days` | (pit_anchor 配套) | ✅ |
| 年报公告日 | 随财务 matrix 的 ann_date/PIT 索引对齐 | (非独立 matrix; 不进入 calc) | ✅ |
| 一致预期 PE | `gogoal_cn_eq_stock_consensus_1d_con_pe_fy1` | `Dependency("con_pe_fy1", window=1)` | ✅ |
| 一致预期 PB | `gogoal_cn_eq_stock_consensus_1d_con_pb_fy1` | `Dependency("con_pb_fy1", window=1)` | ✅ |
| 行业分类 | `gild_cn_eq_stock_industry_sw1_firstindustrycode` | `Dependency(..., as_industry_dummy=False, ffill=True)` | ✅ |
| SLSV_all | `bf_slsv_all` | `Dependency("slsv_all", window=1)` | ✅ |
| SLSV_top10 | `bf_slsv_top10` | `Dependency("slsv_top10", window=1)` | ✅ |
| SLSV_top20 | `bf_slsv_top20` | `Dependency("slsv_top20", window=1)` | ✅ |
| SLSV_top50 | `bf_slsv_top50` | `Dependency("slsv_top50", window=1)` | ✅ |
| SLSV_top100 | `bf_slsv_top100` | `Dependency("slsv_top100", window=1)` | ✅ |

### 5.2 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | 原文测试框架未要求 calc 前过滤 ST / 停牌 / 涨跌停 |

### 5.3 数据源切换对照

| 原研报数据 | 原字段 | 实际数据源 | 实际字段 | 语义差异 | 影响评估 |
|---|---|---|---|---|---|
| Wind / 财报公告 | 归母净利润、公告日 | gild matrix | 财务 PIT + infopubldate | 同为公告数据, 字段命名不同 | 低 |
| 分析师一致预期 | PE/PB | gogoal matrix | FY1 一致预期 PE/PB | 同源朝阳永续口径 | 低 |
| 基金持仓 | LSV/SLSV | 预计算 matrix | `bf_slsv_*` | 已由基金报告公告日对齐 | 中, 需 align 复核 |

### 5.4 字段语义验证记录

| matrix | sample | raw 对照 | 判定 | 备注 |
|---|---|---|---|---|
| `gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners` | — | — | ✅ | 单季归母净利润, PIT 公告日对齐 |
| `gogoal_cn_eq_stock_consensus_1d_con_pe_fy1` | — | — | ✅ | FY1 一致预期 PE |
| `bf_slsv_top50` | — | — | ✅ | 预计算羊群效应矩阵, align 阶段复核公告日 |

### 5.5 数据缺口

当前实现已撤回 — `ricequant_cn_eq_stock_quote_1d_limit_hit` 属于非法业务派生 matrix, 已从 `.data/matrix` 删除。修复前本研究不得进入 standard gate。后续应基于 `ricequant_cn_eq_stock_quote_1d_limit_up`、`ricequant_cn_eq_stock_quote_1d_limit_down`、`ricequant_cn_eq_stock_quote_1d_volume` 以及对应 OHLC 原始字段在 factor 消费端重写交易状态逻辑。

---

## 6 因子集声明

### 6.1 Factor 类清单

单 `factor.py` 含 18 个 `BaseFactor` 子类。每个 Factor 类的 `calc(self, data)` 接收 `data: dict[str, pd.DataFrame]` (key=Dependency.field), 返回 `pd.Series` (index=secucode, values=因子值)。

| 类名 | factor_code | factor_name | category | frequency | origin | 上游依赖 | 下游消费方 | 备注 |
|---|---|---|---|---|---|---|---|---|
| `Factor_AnchorLong1Y` | `BF_ANCHOR_LONG_1Y` | 长期成长因子1 | other | M | research_replication | — | — | 锚定效应 |
| `Factor_AnchorLong2Y` | `BF_ANCHOR_LONG_2Y` | 长期成长因子2 | other | M | research_replication | — | — | 锚定效应 |
| `Factor_AnchorLong3Y` | `BF_ANCHOR_LONG_3Y` | 长期成长因子3 | other | M | research_replication | — | — | 锚定效应 |
| `Factor_AnchorShortQoQ` | `BF_ANCHOR_SHORT_QOQ` | 短期成长因子1 | other | M | research_replication | — | — | 锚定效应 |
| `Factor_AnchorShortTSRank` | `BF_ANCHOR_SHORT_TSRANK` | 短期成长因子2 | other | M | research_replication | — | — | 锚定效应 |
| `Factor_CAF_EP` | `BF_ANCHOR_CAF_EP` | CAF_EP | other | M | research_replication | — | — | 锚定效应 |
| `Factor_CAF_BP` | `BF_ANCHOR_CAF_BP` | CAF_BP | other | M | research_replication | — | — | 锚定效应 |
| `Factor_PTV_20M` | `BF_PROSPECT_PTV_20M` | 月频PTV_20M | other | M | research_replication | — | — | 前景理论, calc 内取反 |
| `Factor_PTV_40M` | `BF_PROSPECT_PTV_40M` | 月频PTV_40M | other | M | research_replication | — | — | 前景理论, calc 内取反 |
| `Factor_PTV_60M` | `BF_PROSPECT_PTV_60M` | 月频PTV_60M | other | M | research_replication | — | — | 前景理论, calc 内取反 |
| `Factor_PTV_20D` | `BF_PROSPECT_PTV_20D` | 日频PTV_20D | other | M | research_replication | — | — | 前景理论, calc 内取反 |
| `Factor_PTV_40D` | `BF_PROSPECT_PTV_40D` | 日频PTV_40D | other | M | research_replication | — | — | 前景理论, calc 内取反 |
| `Factor_PTV_60D` | `BF_PROSPECT_PTV_60D` | 日频PTV_60D | other | M | research_replication | — | — | 前景理论, 报告矛盾项超集覆盖 |
| `Factor_SLSV_All` | `BF_HERDING_SLSV_ALL` | SLSV_all | other | M | research_replication | — | — | 羊群效应, calc 内取反 |
| `Factor_SLSV_Top10` | `BF_HERDING_SLSV_TOP10` | SLSV_top10 | other | M | research_replication | — | — | 羊群效应, calc 内取反 |
| `Factor_SLSV_Top20` | `BF_HERDING_SLSV_TOP20` | SLSV_top20 | other | M | research_replication | — | — | 羊群效应, calc 内取反 |
| `Factor_SLSV_Top50` | `BF_HERDING_SLSV_TOP50` | SLSV_top50 | other | M | research_replication | — | — | 羊群效应, calc 内取反 |
| `Factor_SLSV_Top100` | `BF_HERDING_SLSV_TOP100` | SLSV_top100 | other | M | research_replication | — | — | 羊群效应, calc 内取反 |

`FactorRunner.run_many(...)` 逐个跑每个 Factor 类, 输出独立的 `FactorResult` → `rounds/r{N}/factors/{FACTOR_CODE}/`。

### 6.2 后处理

**环节裁决**: 原文 p2 §1.3 把“极值 3σ 剔除、10 分位、月频调仓”写在测试框架里, 不是任一行为金融子因子的原始公式。因此 3σ 属于 `SPEC.7` backtest 评价层的 `winsorize_sigma`, 不属于 `calc()` 公式层。若历史 `factor.py` 仍保留 `PostProcess("winsorize", sigma=3.0)`, construct/backtest 前必须二选一: 要么移除 factor.py 的 post_processing, 要么把 `SPEC.7 winsorize_sigma` 改为 `None`; 不允许双重 winsorize。

推荐实现:
```python
post_processing = ()
```

反向因子在 `calc()` 内取负号, 使 FactorRunner 自然正排 (Q1=多头)。

---

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2010-01-01` | 必填 | 📖 p2 §1.3 | score 计算起点 | 与原文测试框架一致 |
| `end` | `2023-01-31` | 必填 | 📖 p2 §1.3 | score 计算终点 | 与原文测试框架一致 |
| `universe` | `all_market` | 必填 | 📖 p2 §1.3 | 全市场 A 股 | 与 `ids` 二选一 |
| `close_field` | `gild_cn_eq_stock_quote_1d_close_price` | 非默认 | SPEC.5 | runner 日期/价格对齐 | 与收盘价数据合约一致 |
| `adj_factor_field` | `gild_cn_eq_stock_quote_1d_adj_factor` | 非默认 | SPEC.5 | 复权收益评价 | 与复权因子数据合约一致 |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_period` | `20` | 无 | 必填 | 📖 p2 §1.3; [换算] | 月频收益评价主窗口 | 原 legacy `horizons=[1,5,20]` 中以 20 日为主评价窗口 |
| `entry_lag` | `1` | `1` | 建议显式 | [假设] | T 日信号次日建仓 | 原文未写建仓延迟 |
| `n_groups` | `10` | `10` | 建议显式 | 📖 p2 §1.3 | 十分位分组 | 原文 10 分位 |
| `direction` | `high` | `high` | 建议显式 | SPEC.4 / SPEC.6 | 高分做多 | 反向因子已在 calc 内取负号 |
| `universe` | `all_market` | `None` | 非默认时必填 | 📖 p2 §1.3 | 回测股票池 | 全市场 A 股 |
| `start` | `2010-01-01` | `None` | 非默认时必填 | 📖 p2 §1.3 | Backtest 起点 | 与 score 起点一致 |
| `end` | `2023-01-31` | `None` | 非默认时必填 | 📖 p2 §1.3 | Backtest 终点 | 与 score 终点一致 |
| `fuzzy_rebalance_start` | `false` | `true` | 非默认时必填 | [假设] | 固定月末调仓起点 | 原文月频调仓 |
| `winsorize_sigma` | `3.0` | `3.0` | 建议显式 | 📖 p2 §1.3 | 极值处理 | 原文 3σ 剔除 |
| `standardize` | `rank_pct` | `rank_pct` | 建议显式 | [默认] | 截面标准化 | 用于分组排序 |
| `neutralize_industry` | `false` | `false` | 建议显式 | SPEC.4 | 不在 backtest 层中性化 | 各因子定义自行处理方向与口径 |
| `exclude_untradeable` | `false` | `true` | 非默认时必填 | [假设] | 不额外剔除可交易池 | 原文测试框架未披露交易性过滤 |
| `close_field` | `gild_cn_eq_stock_quote_1d_close_price` | `ricequant_cn_eq_stock_quote_1d_close` | 非默认时必填 | SPEC.5 | 收益计算价格 | 聚源 close |
| `adj_factor_field` | `gild_cn_eq_stock_quote_1d_adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 非默认时必填 | SPEC.5 | 复权收益 | 聚源复权因子 |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| `horizons=[1,5,20]` | 主合约 `rebalance_period=20`; 1/5 日作为 align 辅助锚点 override | 📖 p2 §1.3 | 不再把 `horizons` 写成主参数 |

---

## 8 Backtest预期

### 8.1 终态预期

| 指标 | 预期范围 | 来源 | 备注 |
|---|---:|---|---|
| 预期 IC | `2% ~ 5%` | 📖 p4-p23 | 有效子因子主区间; 长期成长类可为负向对照 |
| 预期 IC_IR | `0.8 ~ 2.3` | 📖 p4-p23 | SLSV / PTV / 短期成长等核心因子 |
| 多空 年化 | `7% ~ 22%` | 📖 p4-p23 | 核心有效因子多空年化 |
| Sharpe | `0.6 ~ 1.8` | 📖 p4-p23 | 核心有效因子夏普 |

### 8.2 中间验证锚点 (align 用)

| 锚点 | 原文值 | 来源 | 对应产物/metric | 备注 |
|---|---:|---|---|---|
| A1 SLSV_top50 | IC=-4.88%, 年化IR=1.14, 多空年化=21.19% | 📖 p22 | `BF_HERDING_SLSV_TOP50` summary | calc 内取负后 RankIC 方向应转正 |
| A2 短期成长2 | IC=3.21%, 年化IR=2.30, 多空年化=11.87% | 📖 p5 | `BF_ANCHOR_SHORT_TSRANK` summary | 锚定效应核心有效因子 |
| A3 PTV_20D | IC=2.95%, 年化IR=0.96, 多空年化=14.05% | 📖 p14 | `BF_PROSPECT_PTV_20D` summary | 前景理论日频代表 |
| A4 CAF_EP | IC=3.88%, 年化IR=1.84, 多空年化=7.27% | 📖 p6 | `BF_ANCHOR_CAF_EP` summary | 分析师锚定偏差 |

### 8.3 详细锚点

#### 锚定效应因子

| 因子 | IC% | 年化IR | 多空年化% | 夏普 | 出处 |
|------|-----|--------|---------|------|------|
| 长期成长1Y | -0.16 | -0.10 | -2.60 | -0.42 | 📖 p4 |
| 长期成长2Y | -0.74 | -0.43 | -4.66 | -0.76 | 📖 p4 |
| 长期成长3Y | -0.58 | -0.29 | -3.97 | -0.52 | 📖 p4 |
| 短期成长1 | 3.41 | 1.53 | 10.04 | 1.05 | 📖 p4 |
| 短期成长2 | 3.21 | 2.30 | 11.87 | 1.72 | 📖 p5 |
| CAF_EP | 3.88 | 1.84 | 7.27 | 0.77 | 📖 p6 |
| CAF_BP | 3.98 | 1.33 | 7.69 | 0.61 | 📖 p7 |

#### 前景理论因子

| 因子 | IC% | 年化IR | 多空年化% | 夏普 | 出处 |
|------|-----|--------|---------|------|------|
| PTV_20M | 2.20 | 1.11 | 8.21 | 0.96 | 📖 p13 |
| PTV_40M | 2.16 | 1.50 | 9.57 | 1.40 | 📖 p13 |
| PTV_60M | 1.84 | 1.32 | 7.99 | 1.28 | 📖 p13 |
| PTV_20D | 2.95 | 0.96 | 14.05 | 1.10 | 📖 p14 |
| PTV_40D | 2.21 | 0.67 | 10.60 | 0.82 | 📖 p15 |

#### 羊群效应因子

| 因子 | IC% | 年化IR | 多空年化% | 夏普 | Q1超额% | 出处 |
|------|-----|--------|---------|------|---------|------|
| SLSV_all | -3.00 | 0.90 | 12.47 | 0.92 | 14.02 | 📖 p19 |
| SLSV_top10 | -4.28 | 0.83 | 17.30 | 0.74 | 16.13 | 📖 p20 |
| SLSV_top20 | -4.67 | 0.96 | 20.55 | 1.00 | 16.78 | 📖 p21 |
| SLSV_top50 | -4.88 | 1.14 | 21.19 | 1.23 | 17.78 | 📖 p22 |
| SLSV_top100 | -4.42 | 1.10 | 17.68 | 1.08 | 16.65 | 📖 p23 |

---

## 9 前视偏差清单

- [ ] **财务数据 PIT**: 归母净利润使用 infopubldate 公告日对齐, 非报告期
- [ ] **基金持仓 PIT**: SLSV 因子使用基金报告最晚公告日, 非报告期
- [ ] **一致预期 PIT**: CAF 因子使用调仓日已公开的一致预期
- [ ] **调仓日数据切片**: 月末调仓日只用截至当日的数据, 不含未来
- [ ] **未来收益隔离**: `rebalance_period=20` 只在 backtest 评价层使用, 不进入任何 `calc()`
- [ ] **横截面处理**: 因子方向翻转和 winsorize 只使用 T 日截面, 不跨未来日期

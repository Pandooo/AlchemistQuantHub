# SPEC — bf_stock_selection

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件".
>
> **★ StrategyBase 注册字段 (必填)**:
> - **strategy_code**: `BF_STOCK_SELECTION_V1`
> - **strategy_name**: `行为金融选股因子复现`
> - **author**: `panyue`
> - **version**: `0.1.0`
> - **category**: `active`
> - **horizon**: `M`
> - **asset**: `stock`
> - **turnover**: `mid`
> - **description**: `复现中信建投行为金融学三大类18个因子的选股能力测试 (锚定效应+前景理论+羊群效应)`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `行为金融学在量化选股中的应用（中信建投）`
> - **文献ID**: `manual_20260328_c7912a`
> - **策略族**: —
> - **研究类型 (research_type)**: `reproduction`

---

## §0 来源

- **报告标题**: 行为金融学在量化选股中的应用
- **中文名**: 行为金融选股
- **文献ID**: `manual_20260328_c7912a`
- **作者/机构**: 陈升锐 / 中信建投证券
- **地址**: `.data/literature/docs/manual/20230827-中信建投金融产品-行为金融学在量化选股中的应用.pdf`
- **复现起止时间**: 2010-01-01 ~ 2023-01-31
- **关键章节摘录**:
  - 第1页 (核心观点): 三类因子中羊群效应因子最优, SLSV_top_50 年化多空收益 21.19%, 夏普 1.23, IC_IR 1.14
  - 第2页 (表2): 行为金融因子分类体系 — 锚定效应 7 个 + 前景理论 5 个 + 羊群效应 5 个, 共 17 个因子
  - 第2页 (§1.3 测试框架): 回测 2010/01-2023/01, 全市场, 月频调仓, 极值 3σ, 10 分位
  - 第11页 (前景理论参数): α=0.88, λ=2.25, γ=0.61, δ=0.69 (Tversky & Kahneman 1992)
  - 第12页 (§3.2 PTV 构建): 累积前景理论因子公式 📖
  - 第16-17页 (§4.1.2 LSV/SLSV): 羊群效应模型定义 📖
  - 第24页 (表11): 行为金融因子与其他大类因子的相关系数
  - 第24页 (§6 结论): SLSV_top_20 和 SLSV_top_50 是重点推荐因子, 与其他大类因子相关性低
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

---

## §1 经济逻辑

行为金融学认为市场参与者是非完全理性的, 认知偏差和情感偏差导致股票价格偏离内在价值。本策略利用三类行为金融学效应构建选股因子:

1. **锚定效应 (Anchoring)**: 投资者以过去业绩/分析师预测为锚点, 产生系统性偏差 📖 p2-3
   - 长期成长锚定: 过去的长期业绩增长"锚定"未来预期 → 净利润同比增速因子
   - 短期成长锚定: 最近单季度业绩增速"锚定"短期预期 → 单季增速 + 时间序列排名因子
   - 分析师锚定: 分析师以行业中位数为锚, 偏悲观/乐观 → CAF (Cross-sectional Anchoring Forecasts) 因子

2. **前景理论 (Prospect Theory)**: Kahneman & Tversky (1979/1992), 用价值函数和权重函数替代期望效用 📖 p8-12
   - 损失厌恶: 损失带来的痛苦 > 等额收益的快乐 (λ=2.25)
   - 边际效用递减: 收益/损失越大, 边际感受越弱 (α=0.88)
   - 概率扭曲: 高估小概率事件, 低估大概率事件 (γ=0.61, δ=0.69)
   - 累积前景价值 (PTV) 高 → 股票历史表现符合投资者偏好 → 被高估 → 未来收益低 (反向因子)

3. **羊群效应 (Herding)**: 投资者跟随大多数人行为而非独立判断 📖 p15-17
   - LSV 模型 (Lakonishok 1992): 用基金买卖方向衡量个股的羊群行为
   - SLSV 模型 (Wermers 1999): 区分买入/卖出方向, SLSV > 0 存在买入羊群效应
   - 基金重仓股的羊群效应更显著 → top_N 持仓版本选股能力更强

**为何持续**: A股散户占比高, 锚定效应和羊群效应更显著; 分析师预测存在系统性偏差; 前景理论的价值感知扭曲是人类认知的底层特征。

**何时失效**: 市场极端事件 (流动性危机、政策突变) 时行为因子可能失效; 随机构化加深锚定效应可能减弱。

---

## §2 参数词汇表

### §2.1 共享参数 (测试框架)

| 参数名 | 单位 | 含义 | 当前值 | 约束 | 出处 |
|-------|------|------|-------|------|------|
| `backtest_start` | date | 回测起始 | 2010-01-01 | — | 📖 p2 §1.3 |
| `backtest_end` | date | 回测结束 | 2023-01-31 | — | 📖 p2 §1.3 |
| `universe` | — | 样本池 | 全市场 A 股 | — | 📖 p2 §1.3 |
| `rebal_freq` | — | 调仓频率 | 月频 (每月最后一个交易日) | — | 📖 p2 §1.3 |
| `n_groups` | — | 多空分层组数 | 10 | >0 | 📖 p2 §1.3 |
| `outlier_std` | σ | 极值处理阈值 (剔除, 非缩尾) | 3.0 | >0 | 📖 p2 §1.3 |
| `missing_action` | — | 缺失值处理 | 直接剔除 | — | 📖 p2 §1.3 |
| `exclude_suspended` | bool | 剔除调仓日停牌 | True | — | 📖 p2 §1.3 |
| `exclude_limit` | bool | 剔除一字板 | True | — | 📖 p2 §1.3 |
| `exclude_new_stock_days` | 天 | 上市未满 N 天剔除 | 252 (约一年) | >0 | 📖 p2 §1.3 |
| `exclude_st` | bool | 剔除 ST 股 | True | — | 📖 p2 §1.3 |
| `benchmark` | — | 基准 | 中证全指 (000985.XSHG) | — | 📖 p1 核心观点 + p4-23 "相对中证全指" |

### §2.2 锚定效应因子参数

| 参数名 | 单位 | 含义 | 当前值 | 约束 | 出处 |
|-------|------|------|-------|------|------|
| `long_growth_windows` | 年 | 长期成长因子窗口 | [1, 2, 3] | >0 | 📖 p3 §2.2.1 |
| `short_growth_rank_window` | 季度 | 短期成长因子2排名窗口 | 8 | >0 | 📖 p5 §2.3.2.2 |
| `caf_industry_class` | — | CAF 因子行业分类 | 申万一级 | — | [假设] 原文未明确指定 |

### §2.3 前景理论因子参数

| 参数名 | 单位 | 含义 | 当前值 | 约束 | 出处 |
|-------|------|------|-------|------|------|
| `ptv_alpha` | — | 价值函数曲率 | 0.88 | (0,1) | 📖 p11 Tversky & Kahneman 1992 |
| `ptv_lambda` | — | 损失厌恶系数 | 2.25 | >1 | 📖 p11 |
| `ptv_gamma` | — | 收益权重函数参数 | 0.61 | (0,1) | 📖 p11 |
| `ptv_delta` | — | 损失权重函数参数 | 0.69 | (0,1) | 📖 p11 |
| `ptv_monthly_windows` | 月 | 月频 PTV 窗口 | [20, 40, 60] | >0 | 📖 p12 §3.2 |
| `ptv_daily_windows` | 天 | 日频 PTV 窗口 | [20, 40, 60] | >0 | 📖 p2 表2 + p12 §3.2 [注: 报告内部矛盾, 表2+图标题为 20D/40D, p12 文字为 40D/60D, 用户决定三个都测] |

### §2.4 羊群效应因子参数

| 参数名 | 单位 | 含义 | 当前值 | 约束 | 出处 |
|-------|------|------|-------|------|------|
| `slsv_top_n_list` | — | 基金重仓股 top-N 筛选 | [all, 10, 20, 50, 100] | >0 | 📖 p18 §4.2.2 |
| `slsv_report_types` | — | 使用基金报告类型 | 半年报 + 年报 | — | 📖 p18 §4.2.2 |
| `slsv_freq` | — | 因子更新频率 | 月频调仓 (按最近可用报告期) | — | 📖 p2 §1.3 |

### §2.5 子策略清单

| 标识符 | 中文名 | 分类 | 因子方向 | 说明 |
|--------|--------|------|---------|------|
| `anchor_long_growth_1y` | 长期成长因子1 | 锚定效应 | 正向 | 过去一年归母净利润同比增速 |
| `anchor_long_growth_2y` | 长期成长因子2 | 锚定效应 | 正向 | 过去两年归母净利润同比增速 |
| `anchor_long_growth_3y` | 长期成长因子3 | 锚定效应 | 正向 | 过去三年归母净利润同比增速 |
| `anchor_short_growth_qoq` | 短期成长因子1 | 锚定效应 | 正向 | 单季度净利润同比增速 |
| `anchor_short_growth_tsrank` | 短期成长因子2 | 锚定效应 | 正向 | 最新单季度同比增速在过去8季度的时间序列排名 |
| `anchor_caf_ep` | CAF_EP | 锚定效应 | 正向 | 分析师锚定效应偏差 (EP 维度) |
| `anchor_caf_bp` | CAF_BP | 锚定效应 | 正向 | 分析师锚定效应偏差 (BP 维度) |
| `prospect_ptv_20m` | 月频PTV因子1 | 前景理论 | 反向 | 20 个月收益率构建 PTV |
| `prospect_ptv_40m` | 月频PTV因子2 | 前景理论 | 反向 | 40 个月收益率构建 PTV |
| `prospect_ptv_60m` | 月频PTV因子3 | 前景理论 | 反向 | 60 个月收益率构建 PTV |
| `prospect_ptv_20d` | 日频PTV因子1 | 前景理论 | 反向 | 20 天收益率构建 PTV |
| `prospect_ptv_40d` | 日频PTV因子2 | 前景理论 | 反向 | 40 天收益率构建 PTV |
| `prospect_ptv_60d` | 日频PTV因子3 | 前景理论 | 反向 | 60 天收益率构建 PTV |
| `herding_slsv_all` | SLSV因子1 | 羊群效应 | 反向 | 全部持仓股 SLSV 时间序列排名 |
| `herding_slsv_top10` | SLSV因子2 | 羊群效应 | 反向 | 前10大重仓股 SLSV 时间序列排名 |
| `herding_slsv_top20` | SLSV因子3 | 羊群效应 | 反向 | 前20大重仓股 SLSV 时间序列排名 |
| `herding_slsv_top50` | SLSV因子4 | 羊群效应 | 反向 | 前50大重仓股 SLSV 时间序列排名 |
| `herding_slsv_top100` | SLSV因子5 | 羊群效应 | 反向 | 前100大重仓股 SLSV 时间序列排名 |

> **因子方向说明**:
> - 正向: 因子值越高越买入 (Q1 = 因子最大组 = 多头)
> - 反向: 因子值越高越卖出 (Q1 = 因子最小组 = 多头; 或等价取负号后正排)
> - PTV 反向: PTV 高 → 历史表现符合投资者偏好 → 被高估 → 未来收益低 📖 p12
> - SLSV 反向: 时间序列排名因子, Q1 组在报告中对应超额最高的组 📖 p18-22

---

## §3 信号定义

### §3.1 共享测试框架 (所有 17 个子策略共用)

每月最后一个交易日执行:

```
1. universe_filter(t):
   - 全市场 A 股
   - 剔除: 停牌 / 一字涨跌停 / 上市 < 252 天 / ST

2. factor_compute(t, factor_config):
   - 按对应因子定义计算截面因子值 (详见 §3.2-§3.4)

3. factor_preprocess(factor_values):
   - 缺失值: 直接剔除
   - 极值处理: 剔除 |z| > 3σ 的样本 (MAD or std winsorize)

4. quantile_portfolio(factor_values, n_groups=10):
   - 按因子值排序, 等分为 10 组 (Q1 = 多头, Q10 = 空头)
   - 注意方向: 正向因子 Q1=最大值组; 反向因子 Q1=最小值组
   - 组内等权

5. rebalance(target_weights):
   - Q1 组全部等权买入
   - 非 Q1 组全部清仓
   - 用 order_target_percent 逐只调仓
```

📖 p2 §1.3

### §3.2 锚定效应因子 (7 个)

#### §3.2.1 长期成长因子 (3 个)

使用归母净利润同比增速刻画锚定效应。构建公式: 📖 p3 §2.2.1

$$Profit\_yoy = \frac{Net\_profit_{t_2} - Net\_profit_{t_1}}{Net\_profit_{t_1}}$$

📖 p3 §2.2.1。注意: 当 $Net\_profit_{t_1} < 0$ 时增速符号会翻转, 此为原文公式设定, 不额外处理。

- **长期成长因子1** (`anchor_long_growth_1y`): $t_2$ = 最新年报, $t_1$ = 上一年年报 (窗口 = 1 年)
- **长期成长因子2** (`anchor_long_growth_2y`): $t_2$ = 最新年报, $t_1$ = 两年前年报 (窗口 = 2 年)
- **长期成长因子3** (`anchor_long_growth_3y`): $t_2$ = 最新年报, $t_1$ = 三年前年报 (窗口 = 3 年)

> 使用年度归母净利润 (年报口径, PIT 以财报公告日为准)。📖 p3 原文: "分别使用过去一年、过去两年和过去三年的净利润同比增速", 指年报间对比。$t_2$ 取最新已公告年报, $t_1$ 取对应历史年报。

#### §3.2.2 短期成长因子 (2 个)

📖 p4-5 §2.3.2

- **短期成长因子1** (`anchor_short_growth_qoq`): 单季度归母净利润同比增速

$$ShortGrowth1 = \frac{NP_{q} - NP_{q-4}}{NP_{q-4}}$$

其中 $NP_q$ 为最新单季度归母净利润, $NP_{q-4}$ 为去年同期单季度。使用 PIT 口径。

- **短期成长因子2** (`anchor_short_growth_tsrank`): 最新单季度同比增速在过去 8 个季度的时间序列排名

$$ShortGrowth2 = TSRank(ShortGrowth1, 8)$$

值域 [1, 8], 排名越高 → 近期增速相对历史更好 → 因子值越大。

#### §3.2.3 CAF 因子 (2 个)

Cross-sectional Anchoring in Analysts' Earnings Forecasts (Ashoura et al. 2019). 📖 p3 §2.2.3

分析师以公司所在行业作为锚, 预测偏向行业中位数。

- **CAF_EP** (`anchor_caf_ep`):

$$CAF\_EP_{i,t} = \frac{FEP_{i,t} - IFEP_t}{IFEP_t}$$

📖 p3 §2.2.3

其中 $FEP_{i,t} = \frac{1}{FPE_{i,t}}$ 为分析师对股票 $i$ 的 EP (1/PE) 预测值, $IFEP_t$ 为同行业所有股票 $FEP_{i,t}$ 的中位数。

实现: $FEP_{i,t} = \frac{1}{con\_pe_{i,t}}$, 其中 $con\_pe$ 为朝阳永续一致预期市盈率。📖 p3: "分析师对 EP (1/PE) 的预测值"

- **CAF_BP** (`anchor_caf_bp`):

$$CAF\_BP_{i,t} = \frac{FBP_{i,t} - IFBP_t}{IFBP_t}$$

📖 p3 §2.2.3

其中 $FBP_{i,t} = \frac{1}{FPB_{i,t}}$ 为分析师对股票 $i$ 的 BP (1/PB) 预测值, $IFBP_t$ 为同行业所有股票 $FBP_{i,t}$ 的中位数。

实现: $FBP_{i,t} = \frac{1}{con\_pb_{i,t}}$, 其中 $con\_pb$ 为朝阳永续一致预期市净率。📖 p3: "使用 BP 指标 (1/BP) 可以构建 CAF_BP 因子"

### §3.3 前景理论因子 (5 个)

累积前景理论 (Tversky & Kahneman 1992) 📖 p8-12

#### §3.3.1 价值函数

$$v(x) = \begin{cases} x^{\alpha} & x \geq 0 \\ -\lambda(-x)^{\alpha} & x < 0 \end{cases}$$

参数: $\alpha = 0.88$, $\lambda = 2.25$ 📖 p11

#### §3.3.2 权重函数

收益侧:

$$w^+(P) = \frac{P^{\gamma}}{(P^{\gamma} + (1-P)^{\gamma})^{1/\gamma}}$$

损失侧:

$$w^-(P) = \frac{P^{\delta}}{(P^{\delta} + (1-P)^{\delta})^{1/\delta}}$$

参数: $\gamma = 0.61$, $\delta = 0.69$ 📖 p11

#### §3.3.3 PTV 因子构建

收集股票最近 N 个收益率 (日或月), 负收益率从小到大排列为 $r_{-m}, \ldots, r_{-1}$, 正收益率从小到大排列为 $r_1, \ldots, r_n$ (N = m + n), 每个收益率出现概率为 $\frac{1}{N}$. 📖 p12 §3.2

$$PTV_i = \sum_{i=-m}^{-1} v(r_i) \cdot \left[ w^-\left(\frac{i+m+1}{N}\right) - w^-\left(\frac{i+m}{N}\right) \right] + \sum_{i=1}^{n} v(r_i) \cdot \left[ w^+\left(\frac{n-i+1}{N}\right) - w^+\left(\frac{n-i}{N}\right) \right]$$

**月频 PTV**: 使用月度收益率序列
- `prospect_ptv_20m`: N=20 个月收益率
- `prospect_ptv_40m`: N=40 个月收益率
- `prospect_ptv_60m`: N=60 个月收益率

**日频 PTV**: 使用日度收益率序列
- `prospect_ptv_20d`: N=20 个交易日收益率 📖 p2 表2 + p14 图12
- `prospect_ptv_40d`: N=40 个交易日收益率 📖 p2 表2 + p15 图14
- `prospect_ptv_60d`: N=60 个交易日收益率 📖 p12 §3.2 文字定义 [注: 报告矛盾项, 无独立锚点]

> **因子方向**: PTV 为反向因子。PTV 高 → 历史表现更符合投资者心理偏好 → 被高估 → 未来预期收益低。排序时取负号或升序排列。📖 p12-14

### §3.4 羊群效应因子 (5 个)

#### §3.4.1 LSV 模型 📖 p16-17 §4.1.2.3

$$LSV_{i,t} = |p_{i,t} - p_t| - E|p_{i,t} - p_t|$$

其中:
- $B(i,t)$: 区间 $t$ 内净买入股票 $i$ 的基金数
- $S(i,t)$: 区间 $t$ 内净卖出股票 $i$ 的基金数
- $N_{i,t} = B(i,t) + S(i,t)$: 持仓变动的基金总数
- $p_{i,t} = \frac{B(i,t)}{B(i,t) + S(i,t)}$: 净买入基金占比
- $p_t = \frac{\sum_{i=1}^{N} p_{i,t}}{N}$: 全市场所有股票 $p_{i,t}$ 的均值
- $AF(i,t) = E|p_{i,t} - p_t| = \sum_{k=1}^{N_{i,t}} C_{N_{i,t}}^{k} p_t^k (1-p_t)^{N_{i,t}-k} \left|\frac{k}{N_{i,t}} - p_t\right|$: 调整项 (零假设下 $|p_{i,t}-p_t|$ 的期望值)

**基金买卖判断**: 比较相邻两个报告期 (半年报/年报) 的持仓量。当期持仓 > 上期持仓 → 加仓 (买入); 当期持仓 < 上期持仓 → 减仓 (卖出); 上期无、当期有 → 新买入; 上期有、当期无 → 清仓卖出。

**PIT 约束**: 使用基金报告的最晚公告日期 (而非报告期), 避免前视偏差。

#### §3.4.2 SLSV 模型 📖 p17 §4.1.2.4

$$SLSV_{i,t} = \begin{cases} LSV_{i,t} & p_{i,t} > p_t \\ -LSV_{i,t} & p_{i,t} < p_t \end{cases}$$

SLSV 将 LSV 分为买入羊群效应 (正) 和卖出羊群效应 (负)。

#### §3.4.3 SLSV 因子变体

使用基金半年报和年报持仓数据, 按 top-N 重仓股筛选后计算 SLSV。"时间序列上的排名"因子, 即对每只股票的 SLSV 值在时间序列上做排名。📖 p18

- `herding_slsv_all`: 选取基金全部持仓股计算
- `herding_slsv_top10`: 仅选取基金前 10 大重仓股计算
- `herding_slsv_top20`: 仅选取基金前 20 大重仓股计算
- `herding_slsv_top50`: 仅选取基金前 50 大重仓股计算
- `herding_slsv_top100`: 仅选取基金前 100 大重仓股计算

> **因子方向**: SLSV 排名因子为反向因子。Q1 组 (排名最低/SLSV 最小) 在报告中对应超额最高的组。📖 p18-22 各图表均显示 Q1 多头超额最高。
> 实现: 取负号后正排, 或升序排列取前 10%。

### §3.5 代码方向声明 (实现时必须显式)

- **正向因子** (锚定效应 7 个): 因子值越大越买入, pandas rank ascending=False → Q1=最大值组
- **反向因子** (前景理论 5 个 + 羊群效应 5 个): 因子值越小越买入, 实现时取负号后 rank ascending=False, 或直接 rank ascending=True → Q1=最小值组
- **调仓时点**: handle_bar 内用 `context.now` 判断是否月末最后交易日, 不依赖 scheduler mod
- **下单**: 目标持仓比例 `order_target_percent(obid, 1/len(q1_stocks))` 对 Q1 组等权; 非 Q1 组 `order_target_percent(obid, 0)` 清仓

### §3.X 前视清单 (≥3 条)

- [ ] **T+1 持仓时序**: 月末收盘后计算因子信号, 次月第一个交易日开盘调仓 (rqalpha 自然 T+1)
- [ ] **调仓边界**: 因子计算使用截至 T 日收盘的数据, 不含 T+1 任何信息
- [ ] **未来收益**: history_bars 物理切片到 t, 不含 t+1
- [ ] **财务数据 PIT**: 归母净利润使用公告日 (infopubldate) 对齐, 非报告期日期
- [ ] **基金持仓 PIT**: SLSV 因子使用基金报告最晚公告日期, 非报告期截止日
- [ ] **分析师预期 PIT**: CAF 因子使用调仓日已公开的一致预期数据, 不含未来预测

---

## §4 回测区间与预期

### §4.1 区间

| 项目 | 值 |
|------|-----|
| 起始日期 | 2010-01-01 |
| 结束日期 | 2023-01-31 |
| 初始资金 | 10,000,000 |
| 基准 | 中证全指 (000985.XSHG) |

📖 p2 §1.3

### §4.2 预期

> 以下为各类因子的预期范围 (基于原文报告数值), 用于异常检测基线。

| 因子类别 | 年化多空收益 | 夏普比率 | IC 均值 | 年化 IC_IR |
|---------|----------|--------|--------|----------|
| 锚定-长期成长 | -5%~0% | <0 | <0 | <0 |
| 锚定-短期成长 | 10%~12% | 1.0~1.7 | 3.0~3.5% | 1.5~2.3 |
| 锚定-CAF | 7%~8% | 0.6~0.8 | 3.5~4.0% | 1.3~1.8 |
| 前景-月频 PTV | 8%~10% | 0.9~1.4 | 1.8~2.2% | 1.1~1.5 |
| 前景-日频 PTV | 10%~14% | 0.8~1.1 | 2.2~3.0% | 0.7~1.0 |
| 羊群-SLSV | 12%~21% | 0.7~1.2 | -3.0~-4.9% | 0.8~1.1 |

### §4.3 中间锚点

> ★ 仅供 align(full) 对齐使用, spec/construct 不验数值。

#### 锚定效应因子锚点 📖 p4-7

| 因子 | IC 均值% | 年化 IR | 年化多空收益% | 夏普比率 | 出处 |
|------|---------|--------|-----------|--------|------|
| 长期成长1Y | -0.16 | -0.10 | -2.60 | -0.42 | 📖 p4 表3 |
| 长期成长2Y | -0.74 | -0.43 | -4.66 | -0.76 | 📖 p4 表3 |
| 长期成长3Y | -0.58 | -0.29 | -3.97 | -0.52 | 📖 p4 表3 |
| 短期成长1 (单季YoY) | 3.41 | 1.53 | 10.04 | 1.05 | 📖 p4 图1 |
| 短期成长2 (TSRank) | 3.21 | 2.30 | 11.87 | 1.72 | 📖 p5 图3 |
| CAF_EP | 3.88 | 1.84 | 7.27 | 0.77 | 📖 p6 图5 |
| CAF_BP | 3.98 | 1.33 | 7.69 | 0.61 | 📖 p7 图7 |

#### 前景理论因子锚点 📖 p13-15

| 因子 | IC 均值% | 年化 IR | 年化多空收益% | 夏普比率 | 出处 |
|------|---------|--------|-----------|--------|------|
| PTV_20M | 2.20 | 1.11 | 8.21 | 0.96 | 📖 p13 表7 |
| PTV_40M | 2.16 | 1.50 | 9.57 | 1.40 | 📖 p13 表7 |
| PTV_60M | 1.84 | 1.32 | 7.99 | 1.28 | 📖 p13 表7 |
| PTV_20D | 2.95 | 0.96 | 14.05 | 1.10 | 📖 p14 图12 |
| PTV_40D | 2.21 | 0.67 | 10.60 | 0.82 | 📖 p15 图14 |

#### 羊群效应因子锚点 📖 p18-23

| 因子 | IC 均值% | 年化 IR | 年化多空收益% | 夏普比率 | Q1 多头超额% | 出处 |
|------|---------|--------|-----------|--------|-----------|------|
| SLSV_all | -3.00 | 0.90 | 12.47 | 0.92 | 14.02 | 📖 p19 图16 |
| SLSV_top_10 | -4.28 | 0.83 | 17.30 | 0.74 | 16.13 | 📖 p20 图18 |
| SLSV_top_20 | -4.67 | 0.96 | 20.55 | 1.00 | 16.78 | 📖 p21 图20 |
| SLSV_top_50 | -4.88 | 1.14 | 21.19 | 1.23 | 17.78 | 📖 p22 图22 |
| SLSV_top_100 | -4.42 | 1.10 | 17.68 | 1.08 | 16.65 | 📖 p23 图24 |

---

## §5 数据合约

### §5.1 rqalpha 原生字段 (MatrixDataSource 默认映射)

| 用途 | rqalpha 字段 | matrix unique_name | 状态 |
|------|-------------|-------------------|------|
| 收盘价 | close | `gild_cn_eq_stock_quote_1d_close_price` | ✅ HIT |
| 开盘价 | open | `gild_cn_eq_stock_quote_1d_open_price` | ✅ HIT |
| 最高价 | high | `gild_cn_eq_stock_quote_1d_high_price` | ✅ HIT |
| 最低价 | low | `gild_cn_eq_stock_quote_1d_low_price` | ✅ HIT |
| 成交量 | volume | `gild_cn_eq_stock_quote_1d_turnover_volume` | ✅ HIT |
| 成交额 | total_turnover | `gild_cn_eq_stock_quote_1d_turnover_value` | ✅ HIT |
| 前收盘价 | prev_close | `gild_cn_eq_stock_quote_1d_prev_close` (如有) | 需确认 |
| 复权因子 | adj_factor | `gild_cn_eq_stock_quote_1d_adj_factor` | ✅ HIT |

### §5.2 因子计算所需额外数据

| 用途 | 因子分类 | 数据需求 | matrix unique_name | 状态 |
|------|---------|---------|-------------------|------|
| 单季度归母净利润 | 锚定-成长 | 单季度 NP (PIT) | `gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners` | ✅ HIT |
| NP 公告日天数 | 锚定-成长 | 公告日偏移 (PIT) | `gild_cn_eq_stock_fininfo_is_q_infopubldate_days` | ✅ HIT |
| 单季度归母净利润 (年度累加) | 锚定-成长 | 季度 NP → 累加4Q得年报 NP (PIT) | `gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners` | ✅ HIT (复用) |
| 年报公告日 | 锚定-成长 | 年报公告日偏移 | `gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual` | ✅ HIT |
| 一致预期 PE (FY1) | 锚定-CAF_EP | 分析师一致预期市盈率 | `gogoal_cn_eq_stock_consensus_1d_con_pe_fy1` | ✅ HIT |
| 一致预期 PB (FY1) | 锚定-CAF_BP | 分析师一致预期市净率 | `gogoal_cn_eq_stock_consensus_1d_con_pb_fy1` | ✅ HIT |
| 行业分类 (申万一级) | 锚定-CAF | 行业归属 | `gild_cn_eq_stock_industry_sw1_firstindustrycode` | ✅ HIT |
| 上市日期 | 过滤 | 上市不足一年 | `gild_cn_eq_stock_basicinfo_listeddate` | ✅ HIT |
| ST 状态 | 过滤 | ST 股剔除 | `gild_cn_eq_stock_st_specialtradetype` | ✅ HIT |
| 日度收益率 | 前景-PTV_D | 日收益率序列 | close 自行计算 | ✅ 可派生 |
| 月度收益率 | 前景-PTV_M | 月收益率序列 | 月频 close 自行计算 | ✅ 可派生 |
| SLSV 预计算因子 (all) | 羊群-SLSV | 预计算 SLSV (PIT 前填充日频) | `bf_slsv_all` | ✅ HIT |
| SLSV 预计算因子 (top10) | 羊群-SLSV | 预计算 SLSV top-10 | `bf_slsv_top10` | ✅ HIT |
| SLSV 预计算因子 (top20) | 羊群-SLSV | 预计算 SLSV top-20 | `bf_slsv_top20` | ✅ HIT |
| SLSV 预计算因子 (top50) | 羊群-SLSV | 预计算 SLSV top-50 | `bf_slsv_top50` | ✅ HIT |
| SLSV 预计算因子 (top100) | 羊群-SLSV | 预计算 SLSV top-100 | `bf_slsv_top100` | ✅ HIT |
| 总股本 / 流通股本 | 锚定-CAF_BP | BPS 派生 | 需确认 | 需确认 |

### §5.3 数据缺口

无 — 全部数据已就绪。

> 构建记录: con_pe_fy1 / con_pb_fy1 从 GoGoal raw 构建; bf_slsv_* 从 gild fund_portfolio_detail 预计算 (LSV→SLSV, PIT 前填充日频)。

### §5.4 universe

全市场 A 股, 通过 rqalpha + MatrixDataSource 自动加载所有 matrix 中存在的 secucode。不单独维护 universe 文件。

---

## §6 回测约束声明

**目标模式**: `realistic`

### §6.1 价格约束 (PriceLimitConfig)

- mode: `derived` (用 prev_close × 板别 % 推算)
- board_pcts: 默认 (主板 ±10% / 创业板 ±20% / 科创板 ±20% / 北交所 ±30%)
- **偏差方向 (off 时)**: 不约束 → 高估策略流动性, 偏乐观 ~1-3%

### §6.2 撮合约束 (SuspensionConfig + volume_limit_pct + slippage_bps)

- suspension.mode: `derived_zero_volume` (volume=0/NaN 推断停牌)
- volume_limit_pct: `0.05` (单笔成交 ≤ 当日总量 5%)
- slippage_bps: `2.0` (0.02% 价格滑点)

### §6.3 universe 过滤 (STConfig + DelistConfig)

- st.mode: `matrix`
  - field: `gild_cn_eq_stock_st_specialtradetype`
- delist.mode: `off` (暂无 delist matrix)
- **偏差方向 (delist off)**: 可能持有已退市股票, 偏乐观, 但影响有限 (退市前通常已 ST 被过滤)

### §6.4 分红 / 拆股 (DividendConfig + SplitConfig)

- dividend.mode: `off` (matrix 使用后复权 close, NAV 隐含分红)
- split.mode: `off`

---

## §7 rqalpha 集成细节

### §7.1 策略类方法骨架 (StrategyBase 子类)

```python
class Strategy(StrategyBase):
    """主入口策略 — 由 run.py 指定 factor_config 参数选择运行哪个子因子."""
    strategy_code = "BF_STOCK_SELECTION_V1"
    tags = {"category": "active", "horizon": "M", "asset": "stock", "turnover": "mid"}

    def __init__(self, factor_config: dict):
        """factor_config: {'name': 'anchor_short_growth_qoq', 'direction': 1, ...}"""
        super().__init__()
        self.factor_config = factor_config

    def init(self, context):
        context.last_rebal_month = None
        context.factor_config = self.factor_config

    def before_trading(self, context):
        pass

    def handle_bar(self, context, bar_dict):
        if self._is_month_end(context):
            self._rebalance(context, bar_dict)
            context.last_rebal_month = context.now.month

    def _is_month_end(self, context):
        """判断是否月末最后交易日."""
        if context.now.month == context.last_rebal_month:
            return False
        # 下一交易日月份不同 → 今天是月末最后交易日
        return True

    def _rebalance(self, context, bar_dict):
        from rqalpha.apis import order_target_percent, history_bars
        # 1. 计算因子值
        # 2. 过滤 universe
        # 3. 极值处理 + 缺失处理
        # 4. 排序选出 Q1 组
        # 5. 等权调仓
        ...
```

### §7.2 handle_bar 频率

- **frequency**: `1d`
- **handle_bar 中是否需要调 history_bars?** 是
  - PTV 日频因子: `history_bars(obid, 40, '1d', 'close')` (最大窗口 40 天)
  - PTV 月频因子: 需要 60 个月收益率, 从 monthly close 派生
  - 其他因子: 读 matrix 截面数据 (财务/一致预期/基金持仓), 不需 history_bars

### §7.3 调仓时点

- 选项 B: handle_bar 内用 `context.now` 自判 (月末最后交易日)
- 判断方式: 对比当前日期月份与上次调仓月份, 或检查下一交易日是否跨月

### §7.4 下单方式

| 用途 | API | SPEC 选择 |
|---|---|---|
| 目标持仓比例 (推荐) | `order_target_percent(obid, pct)` | ☒ |

### §7.5 RQAlphaPlusRunner.run() 参数清单

```python
from quant_core.strategy import RQAlphaPlusRunner
from quant_core.data.rqalpha_bridge.constraints import BacktestConstraints

# 对每个 factor_config 分别运行
for factor_config in ALL_FACTOR_CONFIGS:
    strategy = Strategy(factor_config=factor_config)
    result = strategy.run(
        start_date="2010-01-01",
        end_date="2023-01-31",
        initial_cash=10_000_000,
        benchmark="000985.XSHG",  # 中证全指
        universe=None,             # 全市场
        frequency="1d",
        commission_multiplier=1.0,
        log_level="error",
        constraints=BacktestConstraints.realistic(),
        plot=False,
    )
```

### §7.6 context 状态字段

| 字段 | 来源 | 用途 |
|---|---|---|
| `context.portfolio.cash` | rqalpha 注入 | 当前现金 |
| `context.portfolio.positions` | rqalpha 注入 | 当前持仓 |
| `context.now` | rqalpha 注入 | 当前时间 |
| `context.last_rebal_month` | 策略 init | 上次调仓月份 |
| `context.factor_config` | 策略 init | 当前因子配置 |

---

## 历史经验

无匹配经验 (策略经验池 `.data/experience/strategy/` 尚未建立). 检索范围: 策略类型=active, 资产=stock, 调仓=月频, 关键词=行为金融/因子测试/quantile. 扫描 0 条记录.

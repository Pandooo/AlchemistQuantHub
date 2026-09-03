# SPEC — timepoint_momentum_rotation

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件".
>
> **★ StrategyBase 注册字段 (必填, 与 strategy.py Strategy 类一一对应)**:
> - **strategy_code**: `TPM_300_TPWT`
> - **strategy_name**: `时点动量因子轮动策略`
> - **author**: `panyue`
> - **version**: `0.3.0`
> - **category**: `rotation`
> - **horizon**: `M`
> - **asset**: `stock`
> - **turnover**: `mid`
> - **description**: `市场特殊时点信号触发日计算AI因子池时点动量,加权共识选hs300 top30,事件驱动持有20交易日`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `因子选股系列之九十二：基于时点动量的因子轮动（东方证券）`
> - **文献ID**: `manual_20260331_9d9416`
> - **策略族**: `standard_factor_pool` (与 factor_momentum_tracking / standard_factor_calmar_composite_long 同族, 共享因子池消费口径 / 数据映射 / 成本口径)
> - **研究类型 (research_type)**: `reproduction`

---

## 1. 来源

- **报告标题**: 因子选股系列之九十二：基于时点动量的因子轮动
- **机构 / 作者**: 东方证券 / 杨怡玲 (S0860523040002), 联系人 栾张心怡
- **发布日期**: 2023-06-28
- **文献 ID**: `manual_20260331_9d9416`
- **PDF 路径**: `.data/literature/docs/manual/20230628-基于时点动量的因子轮动.pdf` (26 页)
- **复现起止**: 2026-07-07 起
- **暂停推进**: 否
- **是否废弃**: 否

### 1.1 关键摘录 (带页码)

- p4（图3）📖 五类动量效应特殊时点 — 下跌反弹、顶部切换、横盘突破 (市场自身状态) + 北向异常流入、宏观指标披露 (外部事件催化); 研究三步骤: ① 确定信号触发日 ② 计算信号触发后各资产的动量因子 ③ 将信号日的动量因子应用于资产轮动。
- p5-6（§2.1 图4-6）📖 下跌反弹信号三条件 (跌幅超阈值 D / 下跌过程回弹低于 U / 触底后反弹超 U); 阈值以 ATR60 动态调整 — ATR>2% 时 U、D 同乘 sqrt(ATR/2%) 放大, ATR<1% 时同乘 sqrt(ATR/1%) 缩小; D、U 初值 -5% 与 0.5%; 2013-2023.5 共触发 48 次。
- p7-8（§2.2-2.3 图7-8）📖 顶部切换 — T-1 日至少 3 个中信一级行业创 52 周新高且 T 日新高行业数较 T-1 至少减少 3 个; T 日中证全指下跌且跌幅超过 ATR60 (共 24 次); 原文从"跑输延续"角度定义该信号 ("出现较大跌幅的板块…未来可能持续跑输")。横盘突破 — T-1 通道宽度 < T-2 通道宽度 (通道宽度 = 滚动 5 日最高价的最大值 - 最低价的最小值); [T-5,T-1] 全指日涨跌幅均在 ±1%; T 日涨幅 > 1% (共 20 次, 图8 在 p8)。
- p8-9（§2.4-2.5 图9-10）📖 北向异常流入 — T 日净流入超 (120 日均值 + 2 倍标准差) 且全指涨幅 > 1% (2017 起, 30 次); 北向信号在信号日**次日**按收盘价买入 (披露滞后, p9 — 因 B3 剔除该信号, 本复现不适用)。宏观指标披露 — CPI 与 PPI 同时低于 Wind 一致预期的发布日 (48 次, 图10 在 p9)。
- p13（§4.1 图15-16）📖 因子分组 — 按信号触发后的因子多头超额收益把 33 因子分为五组、组内因子等权, Group5 = 多头超额收益最强组; 各组打分用于股票池 10 分组, 第 10 组对应股票多头 (p14), 股票多头超额随因子组由弱变强逐步递增。复合口径完整原句: "若过去10日内存在其他信号，则对10日内所有信号的多头超额收益做半衰加权，加权方式同行业轮动" (D4 论证见 4.6)。
- p12（§四 图14）📖 因子的时点动量 — 下跌反弹信号: 时点动量 = 反弹区间的多头超额收益, 多头按最低日的因子值分组; 其他信号: 时点动量 = 信号日当天的多头超额收益, 多头按信号前一日因子值分组; 评价用全市场分 10 组下的因子多头超额收益。
- p11（§3.2 图12）📖 复合信号 — 信号日 T 过去 10 日无其他信号则直接取该信号时点动量; 若有, 各信号时点动量取截面 RANK 后半衰加权, w = 2^(-n/10), n 为信号触发日距 T 的交易日天数 (行业轮动口径; 因子轮动 p13 表述为对多头超额收益做半衰加权, 见 4.6 语义决策表 D4)。
- p16（§4.2 图19-20）📖 因子加权三方式 — 等权 / ICIR (过去 12 个月, 逻辑反向权重归零) / 时点动量 (按多头超额收益加权, 负值权重归零); 复合信号下三者股票多头 (第 10 组) 次均超额收益: 时点动量 1.52% > ICIR 1.19% ≈ 等权 1.18%。
- p17-18（§4.3 图23-24）📖 TOP 组合 — 复合时点动量加权综合打分选 top50 等权; 不定期调仓 (信号触发持有 20 交易日, 期间新信号则切换); 空仓日报告层面补中证 500 收益; 交易成本买 0.1% 卖 0.2%, 按信号当日收盘价交易, 不交易停牌/涨跌停股; 全市场 TOP50 相对中证 500 年化超额 26.17% (2013.1-2023.5), 不补空仓口径 40.33%, 次均换手 71.62%; TOP30 敏感性最优 (26.54%)。

### 1.2 复现范围与口径声明 (方法移植, 非逐数复现)

本复现是**方法移植**: 复现原文第四章「时点动量因子轮动」的信号构建与因子加权/分组逻辑, 但按用户指令将因子池与 universe 替换为 factor_momentum_tracking 基线口径, 以便与 `R12_300_ICCALMAR_SW_K15_BM_W10` 直接比较。原文回测数值不构成对账目标 (见 SPEC.9 锚点归类)。

**与原文的显式偏差清单**:

| # | 维度 | 原文 📖 | 本复现 | 原因 |
|---|---|---|---|---|
| B1 | 因子池 | 33 个传统基本面+量价因子 📖 p12 图14 | 43 个 AI 因子槽位 (有效约 40) | 用户指令: 对齐 factor_momentum_tracking 因子池 |
| B2 | universe / 基准 | 全市场 (剔上市<3月新股与ST) / 中证500 📖 p18 | 沪深300 成分 / 000300.SH | 用户指令: 与 R12_300 可比 |
| B3 | 信号集 | 5 类信号 | 4 类 (剔除北向异常流入) | 北向官方净买入序列 MISS; ricequant 持仓代理 2024-08-16 后由日度降为季度快照, 实盘不可持续 (用户确认剔除) |
| B4 | 宏观披露信号 | CPI/PPI 同低于 Wind 一致预期 📖 p8 | CPI/PPI 同比均低于各自前值; 值取 **mkt.EDB** (Wind EDB 镜像, 项目宏观第一优先级源 2026-07-07), 发布日混合锚定 (gild infopubldate 真实发布日 + 规则近似回退) | 宏观一致预期数据三层均 MISS (用户确认降级); 语义差异见 4.6 D6; EDB 无发布日列为结构性限制 (v0.3.0 用户确认混合锚定) |
| B5 | 执行时点 | 信号日当日收盘价成交 📖 p18 | T+1 收盘成交 | 平台 P13 铁律 (杜绝未来信息), 不可协商 |
| B6 | 费率 | 买 0.1% / 卖 0.2% 📖 p18 | 单边千 1.5 对称 (P13) | 平台铁律; 偏差方向: 本侧 round-trip 0.30% = 原文 0.30%, 总量一致仅买卖分布不同 |
| B7 | 持股数 | TOP50 (主) 📖 p18 | top30 | 对齐 R12 口径; 原文敏感性测试中 TOP30 年化超额最高 📖 p18 图24 |
| B8 | 回测区间 | 2013-01-01 ~ 2023-05-31 | 2020-01-01 ~ 2026-06-12 | AI 因子池 2020 年起才齐备 (~38→43 槽位); 对齐 R12 区间 |

---

## 2. 策略逻辑

**市场低效来源**: 市场在趋势突变 (下跌反弹 / 顶部切换 / 横盘突破) 或外部事件催化 (宏观数据披露) 的"引爆点"时刻, 注意力与资金流向高度聚焦, 领涨资产承载了增量资金的一致性押注。此时**领涨的因子风格**代表了新阶段被市场选中的定价逻辑, 其超额收益在未来约一个月内具有持续性 (动量效应; 原文引言案例观察到 1-3 个月持续性 📖 p4, 正式研究设计统一取 20 交易日 ≈1 个月持有, 本复现沿用后者)。该动量效应对涨跌**双向对称** — 赢家延续领先、输家延续落后; 顶部切换信号原文即从"跑输延续"角度定义 (📖 p7), 时点动量为负的因子在加权中被归零即体现空头侧。这与 R12 基线的"因子近期表现动量赛马"共享同一经济假设 (因子动量), 差别在于**采样时刻**: R12 在日历时点 (月末) 均匀采样因子动量, 本策略只在信息含量最高的特殊时点采样。

**为何持续** [复现方推断, 原文未阐述持续机制, 仅给出信号定义与回测证据]: ① 引爆点后的行情演绎需要时间 (资金接力、逻辑扩散、踏空者回补), 领先者优势不会瞬间被套利; ② 特殊时点的因子强弱由全市场交易行为揭示, 属于难以被单一机构快速抹平的群体行为信息。

**何时失效**: ① 因子池整体 alpha 衰减或高度同质化 (AI 池 GRU/RNN 变体相关性高, 时点动量区分度可能弱于原文 33 个异质传统因子) [复现侧推断]; ② 信号定义所依赖的市场微观结构变化 (如披露制度变化 — 北向即为实例) [复现侧补充, 由 B3 经验总结]; ③ 极端市场环境对模型效果的剧烈冲击 (原文风险提示 📖 p24; "引爆点领涨者反而是拥挤顶点"为复现方引申解读)。

---

## 3. 参数词汇表

### 3.1 信号参数 (全部作用于中证全指 000985, 除注明外)

| 参数 | 值 | 含义 | 标注 |
|---|---|---|---|
| `atr_window` | 60 | ATR 滚动窗口 (交易日), TR_t = max((H_t-L_t)/C_{t-1}, abs(H_t-C_{t-1})/C_{t-1}, abs(C_{t-1}-L_t)/C_{t-1}), ATR60 = 60 日均值 | 📖 p5-6 |
| `atr_adj_rule` | >2% 放大 / <1% 缩小 | ATR>2%: U、D 同乘 sqrt(ATR/2%); ATR<1%: 同乘 sqrt(ATR/1%); 1%-2% 不变 | 📖 p6 |
| `rebound_D` | -5% | 下跌反弹: 下跌阈值初值 (累计跌幅须超过) | 📖 p6 |
| `rebound_U` | 0.5% | 下跌反弹: 反弹阈值初值 (下跌过程回弹须低于 U; 触底反弹须超过 U) | 📖 p6 |
| `top_switch_high_n` | 3 | 顶部切换: T-1 日创 52 周新高的中信一级行业数下限 | 📖 p7 |
| `top_switch_drop_n` | 3 | 顶部切换: T 日新高行业数较 T-1 日的最小减少量 | 📖 p7 |
| `top_switch_idx_drop` | ATR60 | 顶部切换: T 日中证全指下跌且跌幅超过 ATR60 | 📖 p7 |
| `industry_high_window` | 52 周 (250 交易日) | 行业 52 周新高滚动窗口; 新高按行业指数 close 判定 | 📖 p7 "52 周" + [假设-换算] 250 交易日为复现侧换算 (A 股年均约 242-245 交易日, 原文未给交易日数) + [假设] close/high 口径原文未指明, 取 close (见 4.6 D5) |
| `box_channel_window` | 5 | 横盘突破: 通道宽度 = 滚动 5 日最高价的最大值 - 最低价的最小值; 要求 T-1 宽度 < T-2 宽度 | 📖 p7 |
| `box_flat_band` | ±1% | 横盘突破: [T-5,T-1] 全指每日涨跌幅界 | 📖 p7 |
| `box_break_ret` | +1% | 横盘突破: T 日全指涨幅下限 | 📖 p7 |
| `macro_rule` | CPI 同比 < 前值 且 PPI 同比 < 前值 | 宏观披露信号 (降级口径): 两者同比均低于各自上月值的发布日触发; 信号日 = 发布日 (非交易日顺延至下一交易日); 值取 mkt.EDB, 发布日 PIT = 混合锚定 (gild 真实发布日质检采用 + 次月第10日规则回退) | [假设-降级] 原文为低于 Wind 一致预期 📖 p8 (B4); 发布日混合锚定 [用户确认 v0.3.0] |
| `signal_merge_window` | 10 交易日 | 复合信号回看窗: 过去 10 日内多信号并存时做半衰复合 | 📖 p11 (行业) + p13 (因子章节显式复用) |
| `signal_halflife` | 10 交易日 | 半衰权重 w = 2^(-n/10), n = 信号触发日距 T 的交易日数; 复合取加权平均 (除以 Σw_s) | 📖 p11 + p13; [假设-补充] 归一化 (÷Σw_s) 为标准半衰加权惯例, 原文未显式写出该步 |

### 3.2 因子时点动量与组合参数

| 参数 | 值 | 含义 | 标注 |
|---|---|---|---|
| `factor_pool` | 43 AI 槽位 | 因子池, 显式清单见 5.1 (有效赛马约 40) | [假设] 原文未涉及此池; 用户指令对齐 R12 (B1) |
| `momentum_long_n` | 30 | 因子多头组合 = 截面日 hs300 成分内 score 降序前 30 等权 | [对齐 R12] 原文为全市场 10 分组第 10 组 📖 p12 ("第 10 组=股票多头"显式表述在 p14) (见 4.6 D2) |
| `excess_benchmark` | hs300 成分等权 | 时点动量的超额基准 = 同区间 universe 成分股等权收益 | [假设-类比推断] 原文仅在**行业轮动**章节定义"基准取所有行业的平均收益" 📖 p9, 因子章节未显式重述个股层基准 — 本行由 p9 类比外推 (见 4.6 D3) |
| `neg_weight_rule` | 归零 | 复合时点动量为负的因子权重归零 | 📖 p16 |
| `n_groups` | 5 | 分组版: 43 因子按复合动量降序分 5 组, Group5 = 最强组 | 📖 p13 |
| `top_i` | 30 | 每期持股数 (共识分降序 hs300 内前 30, 等权 1/30) | [对齐 R12] (B7) — **唯一驱动是与 R12 口径对齐**; 原文主线组合为 TOP50 (📖 p18/§六总结), 图24 敏感性 TOP10/30/50 三档超额 26.10%/26.54%/26.17% 差距 ≤0.44pct 在噪声范围内, 原文数据仅说明 top30 不劣于主线、非"原文实证支持降至 30" |
| `holding_days` | 20 交易日 | 事件驱动持有期, 自建仓日 (T+1) 起算; 期间新信号则切换并重置 | 📖 p9/p17 + [假设] 起算日 T+1 化 (见 4.6 D7) |
| `consensus_zscore` | 全市场 zscore | 共识打分前对各因子 score 做全市场截面 zscore (MKTZ) | [沿用系列值] R12 v0.7.0 口径; 原文未指明标准化方式 [假设] |
| `stale_threshold_days` | 22 交易日 | 信号日 T 距因子 ≤T 最新 score 日滞后 > 22 交易日 → 该因子 stale 剔除 | [沿用系列值] factor_momentum_tracking r15 确认记录 (v0.8.0) → 对齐 standalone 实盘脚本 `STALE_THRESHOLD_DAYS=22` (有真实生产出处, 非猜测; 22 本身非消融最优值, 为实盘对齐口径; 原文无此概念) |
| `min_coverage` | 0.5 | 信号日截面 hs300 内因子非空覆盖率下限 | [假设] 原文未指定; 沿用系列值 |
| `execution_lag` | 1 交易日 | 信号日 T 收盘后算信号, T+1 收盘执行 | P13 铁律 (B5), 偏离原文 📖 p18 |
| `execution_price` | close | 撮合口径 matching_type=current_bar | [假设] 原文当日收盘已被 P13 替代; 沿用系列值 |
| `initial_cash` | 100000000 | 初始资金 | [假设] 原文未指定; 沿用系列值 |
| `benchmark` | `000300.SH` | 回测基准 | [假设] 原文为中证500 📖 p18; 用户指令对齐 R12 (B2) |
| `start_date` | 2020-01-01 | 回测起始 (信号预计算自 2019-01-01 起留 buffer) | [假设] 原文 2013 起 📖 p18; 用户指令对齐 R12 (B8) |
| `end_date` | 2026-06-12 | 回测截止 | [假设] 对齐 R12 (B8) |

---

## 4. 信号定义 + 调仓

### 4.1 四类时点信号 (T 日收盘后判定, 只用 ≤T 数据)

所有市场状态信号基于中证全指 (000985) 日频 OHLC; 行业新高基于中信一级行业指数 (CI005001~CI005030.WI) 日频 close。

**S1 下跌反弹** (状态机, 📖 p5-6; [算法化补充] 原文仅给三条件文字 + 图4 示意图、无伪代码, 以下状态机为复现侧必要的工程操作化):

```
阈值: D_t = -5% × adj_t, U_t = 0.5% × adj_t
      adj_t = sqrt(ATR60_t/2%) if ATR60_t > 2%; sqrt(ATR60_t/1%) if ATR60_t < 1%; else 1
状态机 (逐日, 收盘价 C):
  下跌段: 自局部高点 P_high 回撤; 期间任何回弹幅度 (自局部低点) < U_t 则下跌段延续
  条件①: 累计跌幅 (P_low/P_high - 1) < D_t
  条件②: 下跌过程中的回弹幅度均 < U_t (否则重置下跌段)
  条件③: 触底 (P_low, 日期 T_low) 后反弹幅度 (C_T/P_low - 1) 首次 > U_t → T 为信号日
反弹区间 := [T_low, T] (最低点日至信号日)
```

**S2 顶部切换** (📖 p7; [推断] 新高计数用全 30 个中信一级行业 — 原文信号定义未限定剔除"综合/综合金融", 该剔除仅出现在 p9 行业轮动组合构建环节, 不适用于信号生成):

```
newhigh_cnt(t) = #{i ∈ 中信一级30行业: close_i(t) >= max(close_i, 过去250交易日)}
触发: newhigh_cnt(T-1) >= 3
   且 newhigh_cnt(T-1) - newhigh_cnt(T) >= 3
   且 ret_000985(T) < 0 且 |ret_000985(T)| > ATR60_T
```

**S3 横盘突破** (📖 p7):

```
width(t) = max(high_000985, [t-4,t]) - min(low_000985, [t-4,t])
触发: width(T-1) < width(T-2)
   且 ∀t ∈ [T-5, T-1]: ret_000985(t) ∈ [-1%, +1%]
   且 ret_000985(T) > 1%
```

**S4 宏观指标披露** (降级口径, B4):

```
触发: CPI 同比(最新期) < CPI 同比(上期) 且 PPI 同比(最新期) < PPI 同比(上期)
信号日 = max(CPI 发布日, PPI 发布日) 对应交易日 (非交易日顺延至下一交易日)
PIT: 值与发布日取 `mkt_cn_macro_edb_cpi_yoy` / `mkt_cn_macro_edb_ppi_yoy` (待 G2' EDB 搬运)
     的双 index ann_date 层 (混合锚定: gild infopubldate 真实发布日 + 规则近似回退),
     禁止用 biz_date (报告期) 当作可见日; 值口径 % 同比 (与 gild 指数形态不同, 单调一致)
```

### 4.2 因子时点动量 M_f (📖 p12)

对因子池内每个通过资格门 (staleness 22 日 + min_coverage 0.5) 的因子 f:

- **多头组合** `L_f(t)` = t 日截面 hs300 成分内 score_f 降序前 `momentum_long_n`=30 只等权 (AI 因子天然正向, 不做方向调整 — 沿 R12 快验结论);
- **S1 下跌反弹**: `M_f = mean_{s∈L_f(T_low)}[C_adj_s(T)/C_adj_s(T_low) - 1] - mean_{hs300成分}[同区间收益]` — 组合按**最低点日 T_low** 截面因子值构建, 度量反弹区间超额;
- **S2/S3/S4 其他信号**: `M_f = mean_{s∈L_f(T-1)}[T日收益_s] - mean_{hs300成分}[T日收益]` — 组合按**信号前一日 T-1** 截面因子值构建, 度量信号日当天超额。

### 4.3 复合时点动量 (📖 p11/p13)

信号日 T:

- 过去 10 交易日 (不含 T) 无其他信号 → `M_f_comp(T) = M_f(T)`;
- 有其他信号 → 对窗口内全部信号 (含 T) 的 M_f 做半衰加权: `M_f_comp(T) = Σ_s w_s·M_f(s) / Σ_s w_s`, `w_s = 2^(-n_s/10)` — 直接对多头超额收益加权 (保留符号), 不做截面 RANK (语义决策 D4)。

### 4.4 组合构建 (两个子策略, 见 SPEC.8)

**主策略 `TPM_300_TPWT` (时点动量加权, 📖 p16/p17)**:

```
w_f = max(M_f_comp, 0);  w_f = w_f / Σw_f        # 负值归零后归一 📖 p16
若全部 M_f_comp <= 0 → 本信号日不建仓 (维持原状态: 有仓继续持有至到期, 无仓保持空仓)
共识分(s) = Σ_f w_f · zscore_mkt(score_f)(s)      # 全市场 zscore 后 hs300 内取用 [沿用 R12 MKTZ]
持仓 = hs300 内共识分降序 top 30, 等权 1/30
```

**子策略 `TPM_300_GRP5` (Group5 分组, 📖 p13)**:

```
按 M_f_comp 降序把有效因子分 5 组 (向上取整), Group5 = 最强组 (~8-9 因子)
共识分(s) = mean_{f∈Group5} zscore_mkt(score_f)(s)   # 组内因子等权
持仓 = hs300 内共识分降序 top 30, 等权 1/30
```

### 4.5 调仓时点与执行 (不定期, 事件驱动)

1. 信号日 T 收盘后完成信号判定 + 时点动量 + 共识打分 (全部 ≤T 数据);
2. **T+1 收盘调仓** (P13; 偏离原文当日收盘 B5): 先清退非目标持仓 `order_target_percent(obid, 0.0)`, 再逐只设 1/30 目标权重;
3. 持有至建仓日后第 `holding_days`=20 个交易日收盘**清仓持现金** (用户确认空仓持现金);
4. 持有期内出现新信号日 T' → T'+1 收盘切换至新目标组合, 持有期重置;
5. 涨跌停 / 停牌股由 BacktestConstraints 拒单, 对应份额留现金 (不顺延补买) [沿用系列];
6. 空仓期无恢复死锁问题: 任何新信号即重新建仓 (天然恢复路径, 对照 circuit_breaker_deadlock 经验)。

### 4.6 语义决策表 (research_replication 必填)

| # | 决策点 | 原文口径 | 备选 | 选定 + 理由 |
|---|---|---|---|---|
| D1 | 因子池 | 33 传统因子 📖 p12 | 43 AI 槽位 | 43 AI 槽位 — 用户指令, 与 R12 同池可比 (B1) |
| D2 | 因子多头组合 | 全市场 10 分组第 10 组 📖 p12 | (a) hs300 内 decile (~30 只) (b) hs300 内 top30 | (b) — 与 R12 的 top30 多头口径一致, hs300 内 decile 与 top30 数量几乎相同, 差异仅在边界 |
| D3 | 时点动量超额基准 | [类比 p9 行业轮动章节 "基准取所有行业的平均收益", 因子章节未显式重述个股层基准] | (a) hs300 指数收益 (b) hs300 成分等权 | (b) — 多头组合为等权, 基准同为成分等权才是纯截面选股超额; universe 从全市场缩到 hs300 后基准同步收缩 |
| D4 | 复合方式 | 行业: 截面 RANK 后半衰加权 📖 p11; 因子: **完整原句** "若过去10日内存在其他信号，则对10日内所有信号的多头超额收益做半衰加权，**加权方式同行业轮动**" 📖 p13 — 原文自身存在内部张力 (前半句暗示直接作用于原始值 vs 末句从句暗示复用行业的 RANK 流程) | (a) RANK 后加权 (b) 原始超额收益直接加权 | (b) — 论证链: ① p16 时点动量加权明确要求"多头超额收益**为负**的因子权重归零", 带符号原始值才有自然负号, 截面 RANK 值 ∈[0,1] 无负号, 与归零规则矛盾 → "加权方式同行业轮动"应理解为仅复用**半衰衰减系数公式** w=2^(-n/10), 非复用 RANK 步骤; ② 与 R12 r10 结论 (保留幅度信息的 MKTZ 优于 rank pct) 方向一致 (类比佐证, 非同一实验)。[待消融] 若 align(full) 时 A2 定性锚点反转 (TPWT 弱于 GRP5) 则回测 (a) 一次, 采纳标准 = A2 锚点方向恢复, 不往返调整 |
| D5 | 行业 52 周新高判定 | 未指明 📖 p7 | (a) close 创新高 (b) high 创新高 | (a) close — 技术分析惯例以收盘价新高为准, 且免建行业 high matrix; [待消融·闭环] 触发条件 = align 阶段 **S2 顶部切换单类信号**年化频率相对原文 2.3 次/年 (24 次/10.4 年) 偏差 > ±50% 时切换 (b) 复测一次, 采纳标准 = S2 频率更接近原文量级, 切换后不再往返调整 |
| D6 | 宏观信号降级 | CPI/PPI 同低于 Wind 一致预期 📖 p8 | (a) 剔除该信号 (b) 低于前值 | (b) — 用户确认; 语义差异: "低于预期" = 超预期通缩 (surprise), "低于前值" = 趋势下行 (trend), 触发集合有交集但不重合, align 阶段核对信号频率 (原文 48 次/10.4 年 ≈ 4.6/年) |
| D7 | 持有期起算 | 信号日买入起 20 交易日 [类比 p9 行业轮动测试细则原句, 因子/TOP 组合章节 (p17) 仅重复"持有 20 个交易日"未重申起算点] | (a) 信号日起算 (等效持有 19 日) (b) 建仓日 T+1 起算 20 日 | (b) — T+1 化后保持"持有 20 个交易日"字面语义 |
| D8 | 共识打分标准化 | 未指明 | (a) rank pct (b) 全市场 zscore | (b) MKTZ — 沿用 R12 v0.7.0 结论口径 |
| D9 | 空仓期处理 | 组合层面空仓 (报告展示补中证500) 📖 p18 | (a) 持现金 (b) 持基准成分 (c) 维持上期持仓 | (a) — 用户确认; BACKTEST 报告同时给全区间与"仅信号覆盖日"两套口径 |
| D10 | 涨跌停/停牌处理 | 不交易停牌、涨跌停的股票 📖 p18 | — | 与原文一致, 走 BacktestConstraints matrix 模式 |

### 4.7 代码方向声明 (强制)

| 场景 | 声明 |
|---|---|
| score 排序 | `score.rank(ascending=False)`, 排名 1 = 分数最大 = 多头; top30 取最大 30 只 |
| 时点动量排序 (分组版) | `M_f_comp` 降序, Group5 = 最大组 — 注意与原文 Group1-5 编号方向对齐 (原文 Group5 = 多头超额最强 📖 p13) |
| 负权归零 | `w_f = np.maximum(M_f_comp, 0)`; 全零向量 → 跳过建仓, 不做 fallback 等权 |
| 收益对齐 | 时点动量用后复权 close_adj; T_low→T 区间收益 = `C_adj(T)/C_adj(T_low) - 1`, 无 shift |
| 信号状态机 | 逐日推进, 任何状态更新仅依赖 ≤ 当日数据; T_low 只在条件③成立日 (信号日 T) 被回溯确认, 组合构建用 T_low 截面 (≤T, PIT 安全 — 该截面数据在 T 日均已可见) |
| handle_bar 触发 | rqalpha 每日触发; `init` 记录 `context.target_schedule` (预计算表), `handle_bar` 内按 `context.now` 查表执行 |

### 4.8 前视清单子段 (衍生检查, 详表见 SPEC.10)

信号侧: 全部滚动量 (ATR60 / 52 周新高 / 通道宽度) 仅用 ≤T; 宏观用发布日 PIT。因子侧: 时点动量的组合构建截面为 T_low / T-1 (不用 T 日 score); score 禁止全局 ffill。执行侧: T+1 close, 无当日成交。

---

## 5. 数据合约

### 5.1 因子分数输入 (standard result 域, 43 槽位)

因子池与 factor_momentum_tracking r9/r12 完全一致 (slot key 保留 internal 名, 12 个槽位数据源替换为 remote 版; 含 2 对塌缩重复 V4/V4_HY、V4_STYLE/V4_STYLE_HY; 详表见 `strategy/panyue/rotation/factor_momentum_tracking/SPEC.md` §5.1a, 本 SPEC 为消费口径事实源之引用, construct 时以下清单为准):

**12 个 remote 替换槽位** (slot key → 实际读取):
`internal_ai_scores_v0_hy_public→remote_hy_scores_v0`, `v2_hy_public→remote_hy_scores_v2`, `v3_hy_public→remote_hy_scores_v3`, `v4_public→remote_hy_scores_v4`, `v4_hy_public→remote_hy_scores_v4`, `v4_style_public→remote_hy_scores_v4_style`, `v4_style_hy_public→remote_hy_scores_v4_style`, `factorgcl_public→remote_df_factorgcl`, `factorvae_public→remote_df_factorvae`, `factorvae_new_public→remote_df_factorvae_new`, `hist_public→remote_df_hist`, `tra_public→remote_df_tra` (均在 `other/` 类目)。

**31 个本名槽位** (`other/internal_ai_*`): agru_dailyquote / attn / deep_gru / deep_gru_10d / deep_gru_20d / deep_gru_only_day / dl_1 / fimage / ftrans9 / gru_beta / gru_beta_20d / gru_growth / gru_highdiv_20d / gru_pb / gru_roe / gru_roe_20d / mamba_10 / mdd_gru / rnncombbeta / rnncombhs300sz50 / rnncombzz500zz1000 / rnnfund_beta / rnnfund_momentum / rnnfund / rnnfund_t20 / rnnfundbeta / scores_citic1_hy / scores_v0 / scores_v1 / scores_v2 / scores_v3。

**自然失效槽位** (如实声明, 不剔除): deep_gru_10d/20d (2024-12 起, 短历史) 由 staleness/coverage 门自然过滤; scores_citic1_hy (中信一级行业列, 非个股) hs300 截面无重叠自然失效。**有效赛马池约 40 槽位**。

路径: `.data/factor/result/other/<name>/score.parquet` (standard result 域自由读, P3)。**消费纪律**: 按各因子 score.parquet 实际 index [min, max] 裁剪参与区间, **禁止前向填充越过因子自身最后有效日** (ml_remote_ops_traps 经验, 防 stale 分数假收益)。

### 5.2 信号构建输入 (指数 / 宏观)

| 用途 | matrix unique_name | 字段/切片 | 状态 |
|---|---|---|---|
| 中证全指 close (ATR/反弹/横盘/顶切) | `wind_cn_eq_index_1d_s_dq_close` | 列 `000985.CSI` | 已读 .md; 矩阵整体 1990-01-04 ~ 2026-07-02, `000985.CSI` 列实际非空自 2004-12-31 起 (中证全指基点), 远早于 2019 buffer, HIT |
| 中证全指 low | `wind_cn_eq_index_mktinfo_1d_s_dq_low` | 列 `000985.CSI` | 已读 .md; HIT |
| 中证全指 high | `wind_cn_eq_index_mktinfo_1d_s_dq_high` | 列 `000985.CSI` | ✅ 已补建 (2026-07-07, `matrix/wind/cn_eq_index_mktinfo_1d.py` IndexMktInfoHighMatrix, G1 完成) |
| 中信一级行业 close (52 周新高) | `wind_cn_eq_index_1d_s_dq_close` | 列 `CI005001.WI`~`CI005030.WI` (30 个) | 已验证代码存在, HIT (新高用 close 判定, D5) |
| CPI 同比 + 发布日 | `mkt_cn_macro_edb_cpi_yoy` | 双 index: ann=混合锚定发布日 / biz=报告期月末, 列 `CN` (值 % 同比) | **[缺→G2']** matrix 类已写 (`matrix/mkt/edb_macro_price.py`, 含选码断言 + 发布日质检回退), 待 EDB raw 搬运后 build |
| PPI 同比 + 发布日 | `mkt_cn_macro_edb_ppi_yoy` | 同上 (发布日历用 gild CPI infopubldate — 统计局 CPI/PPI 同日发布) | **[缺→G2']** 同上 |
| (退役) gild CPI matrix | `gild_cn_macro_price_cpi_yoy` | v0.2.0 已建, v0.3.0 起降级为发布日历源 (matrix 保留, S4 不再直接消费其值) | 保留 |
| 基准 | `ricequant_cn_eq_index_quote_1d_close` | 列 `000300.SH` | 已读 .md (系列沿用); HIT |

**数据缺口表** (construct 前置任务, 全部路由既有管线):

| # | 缺口 | 补齐路径 | 状态 (2026-07-07) |
|---|---|---|---|
| G1 | `wind_cn_eq_index_mktinfo_1d_s_dq_high` | `matrix/wind/` 内镜像 low 的 BaseMatrix 类 + `-m quant_core.matrix build` | ✅ 完成 |
| ~~G2~~ | ~~gild PPI raw~~ | ~~gild_export.py 修 SQL 搬运~~ | 🚫 **v0.3.0 废弃** — 用户指令宏观源切换 mkt.EDB (第一优先级); gild SQL 修复保留但不再是本策略依赖 |
| **G2'** | EDB raw (`edbinfo` 字典 + `edbdata` **全量**) | `/auto-data:mkt` — `mkt_export.py --only edbinfo edbdata` (edbdata 全量 by_year, 2026-07-07 用户决策: 全量拉取替代按需超集, 选择性下沉 matrix 阶段) → `mkt_import.py` 导入 | ✅ 首批 (字典+CPI/PPI 超集) 已导入并建成 matrix; edbdata 全量待下次搬运 (matrix 类已支持全量目录主路径 + 超集 fallback, 北向 22 码水位验证随全量一并解决) |
| **G3'** | CPI / PPI matrix ×2 | `matrix/mkt/edb_macro_price.py` (已写: 选码断言 + 混合发布日锚定 + 质检回退) → `-m quant_core.matrix build` ×2 | ⏳ 类已写, 待 G2' 后 build; **依赖顺序 G2' → G3' → 重跑 precompute (启用 S4)** |

### 5.3 时点动量与共识计算输入 [沿用系列值]

| 用途 | matrix unique_name | 状态 |
|---|---|---|
| 因子多头组合收益 / 成分等权基准 | `ricequant_cn_eq_stock_quote_1d_close_adj` | 已读 .md; 后复权, 2000-01-04 ~ 2026-06-12 |
| universe: 沪深300 成分 | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | 已读 .md; date×symbol 0/1, 交易日历 as-of |

### 5.4 rqalpha 股票字段映射 [沿用系列值, 与 R12 一致]

| rqalpha field | matrix unique_name |
|---|---|
| `open`/`high`/`low`/`close`/`volume`/`total_turnover`/`prev_close`/`adj_factor` | `ricequant_cn_eq_stock_quote_1d_open` / `..._high` / `..._low` / `..._close` / `..._volume` / `..._total_turnover` / `..._prev_close` / `..._adj_factor` |
| 上市日 (生命周期) | `ricequant_cn_cs_basicinfo_listed_date` (extra_mods 注入) |

### 5.5 数据源切换对照 (research_replication + 源切换必填)

| 原文数据 (Wind 终端) | 实际源 | 语义差异 / 影响 |
|---|---|---|
| 中证全指/行业指数行情 | wind 落地库 matrix | 同源同口径, 无差异 |
| 全市场个股行情 | ricequant matrix | 复权因子口径可能有微小差异; universe 已缩至 hs300, 影响并入 B2 |
| 北向净流入 | (剔除) | B3; 信号集少 1 类, 信号频率约降 4.3 次/年 |
| CPI/PPI 一致预期 | mkt.EDB 值 (前值比较) + gild 发布日历 | B4/D6; surprise → trend 语义漂移; EDB 无发布日列 → 混合锚定 (质检: gild 发布日 135 月 100% 落窗, 非脏) |
| 因子库 33 因子 | `.data/factor/result` 43 AI 槽位 | B1; 因子相关性结构完全不同, 时点动量区分度待验 |

> **⚠ 池构成事后性偏差** (沿 factor_momentum_tracking SPEC §10 如实声明): 43 AI 池 score 多为事后回填, NN 训练样本可能与 2020-2026 回测区间重叠, 全区间收益存在系统性高估风险, 结果解读必须计入 — 与 R12 比较时二者共享该偏差, **相对比较**仍有效。

---

## 6. 回测约束 (BacktestConstraints)

顶层目标模式: `realistic`。

| 子项 | mode | matrix / 参数 | 不开启偏差 |
|---|---|---|---|
| price_limit | mode: `matrix` | limit_up_field: `ricequant_cn_eq_stock_quote_1d_limit_up`; limit_down_field: `ricequant_cn_eq_stock_quote_1d_limit_down` | — (开启; 原文亦不交易涨跌停 📖 p18) |
| suspension | mode: `matrix` | field: `ricequant_cn_eq_stock_quote_1d_suspended` (稀疏 flag, 缺失=未停牌) | — (开启; 原文亦不交易停牌 📖 p18) |
| st | mode: `matrix` | field: `ricequant_cn_cs_st` (稀疏 flag) | — (开启; hs300 内 ST 极少, 保险) |
| delist | mode: `off` | — | hs300 成分退市前先调出成分, 影响可忽略 (方向: 忽略退市损失, 微幅高估) |
| dividend | mode: `matrix` | matrix_name: `ricequant_cn_eq_stock_dividend_event` | — (开启; rqalpha_dividend_split_nav_bias 经验 high 级: off 时 NAV 永久损失, 月度级持有必开) |
| split | mode: `matrix` | matrix_name: `ricequant_cn_eq_stock_split_event` | — (开启, 同上) |
| volume_limit_pct | None | 不限成交体量 | hs300 大盘股 + top30 分散, 冲击可忽略 (方向: 微幅高估) |
| slippage_bps | 5.0 | 单边滑点 5bp | [沿用系列值] factor_momentum_tracking §6.2 `slippage_bps=5.0` — 与 R12 真正同口径 (v0.2.0 审计修正: 原误写 0 并错误断言"与 R12 同口径", §DEP 审计发现 R12 实际为 5.0) |

**6.5 commission**: 平台铁律 P13 — 单边千 1.5 (0.0015) 对称、含税、纯比例, `RQAlphaPlusRunner(use_flat_rate_cost=True)` 注入, SPEC 不声明 commission_multiplier。原文费率买 0.1%/卖 0.2% (round-trip 0.30% 📖 p18) vs 平台 round-trip 0.30% — **总量一致**, 仅买卖侧分布不同, 偏差可忽略。

**6.6 extra_mods**: 无 (不启用 pit_tax; 上市日映射走系列默认注入)。

---

## 7. rqalpha 集成

**架构 (P1 预计算-消费两段, 沿系列)**:

- **预计算** `exploration/precompute.py`: ① 信号时间线 (4 类信号日, 2019-01 起 buffer, 中证全指 + 行业 close + CPI/PPI); ② 每信号日: 资格门 → 各因子 M_f → 复合 M_f_comp → 两套共识打分 (TPWT / GRP5) → hs300 内 top30 目标名单; ③ 落 `rounds/r1/results/panel/targets_{tpwt,grp5}.parquet` (index=执行日 T+1, columns=[obid, weight]) + `signals_timeline.parquet`; 全程 PIT。
- **消费** `exploration/strategy.py`: 两个 StrategyBase 子类查表执行, 零数据耦合。

**策略类骨架**:

```python
class Strategy(StrategyBase):                      # 主类 = TPM_300_TPWT
    strategy_code = "TPM_300_TPWT"
    tags = {"category": "rotation", "horizon": "M", "asset": "stock", "turnover": "mid"}

    def prepare(self):        # 读 targets_tpwt.parquet + 到期清仓日程 → self._schedule
    def init(self, context):  # context.schedule = self._schedule; context.holding_until = None
    def handle_bar(self, context, bar_dict):
        # 1. 当日在 schedule → 清退非目标 order_target_percent(obid, 0) → 逐只 order_target_percent(obid, 1/30)
        # 2. 当日 = 持有到期日且无新信号接续 → 全部清仓持现金
```

`TPM_300_GRP5` 同骨架, 读 `targets_grp5.parquet`。

| 项 | 值 |
|---|---|
| handle_bar 频率 | frequency: `1d` (不用 history_bars, 全部预计算) |
| 调仓时点 | 方案 B — `handle_bar` 内 `context.now` 查表自判 (不依赖 mod_scheduler) |
| 下单 API | `order_target_percent` (目标权重制, 先清退后建仓) |
| run() 参数 | `RQAlphaPlusRunner(use_flat_rate_cost=True).run(strategy, start_date="2020-01-01", end_date="2026-06-12", initial_cash=100000000, benchmark="000300.SH", universe=hs300 成员 matrix, frequency="1d", matrix_root=默认, stock_fields=§5.4, constraints=§6, log_level="ERROR", plot=False)` |
| context 自定义字段 | `schedule` (执行日→目标名单), `holding_until` (到期日), `last_entry_date` |

---

## 8. 策略集声明 (多策略触发: 单 strategy.py 含 2 个 Strategy 类)

| 标识符 | strategy_code | 中文名 | category | 用途 |
|---|---|---|---|---|
| `tpm_300_tpwt` (主, 类名 `Strategy`) | `TPM_300_TPWT` | 时点动量加权因子轮动 | rotation | 原文 4.2+4.3 主线形态: 复合时点动量加权共识 → top30 |
| `tpm_300_grp5` | `TPM_300_GRP5` | 时点动量 Group5 分组轮动 | rotation | 原文 4.1 分组形态: 最强组等权共识 → top30 |

共享: author=panyue, universe/费率/约束/持有期/信号时间线完全一致, 仅因子→共识的聚合方式不同。

---

## 9. 回测区间与预期

- **起止时间**: 2020-01-01 ~ 2026-06-12
- **回测起始**: `start_date`: 2020-01-01 (信号预计算 buffer 自 2019-01-01)
- **回测截止**: `end_date`: 2026-06-12
- **initial_cash**: 100000000; **benchmark**: `000300.XSHG` (rqalpha obid; matrix 列名口径 000300.SH)

**预期范围** (异常检测基线; 事件驱动 + 空仓持现金, 全区间口径与满仓策略不可直接比年化):

| 指标 | 合理范围 | 说明 |
|---|---|---|
| 信号日数量 | 55 ~ 110 个 (2020-01 ~ 2026-06, ≈8.5-17/年) | 原文 4 信号 (扣北向) 分项年均加总 4.4+2.2+1.8+4.4 ≈ **12.8/年** 📖 p6-9; 显著偏离 → 信号实现有 bug |
| 仓位覆盖率 | 40% ~ 80% 交易日持仓 | 信号密度 × 20 日持有的自然结果 |
| 全区间年化收益 | 5% ~ 30% | 空仓现金期拉低; 高于 R12 (38%) 反而可疑 |
| 全区间夏普 | 0.5 ~ 1.8 | — |
| 最大回撤 | -8% ~ -30% | 空仓期天然减撤; 原文侧参照: TOP50 补全空仓口径 maxdd -12.36% / 跟踪误差 10.35% 📖 p18 图23 (universe/区间已换, 仅量级参考) |
| 年化换手 (rqalpha 双边总额口径) | 40 ~ 110 倍 | [v0.3.1 align 修正] 10.7 调仓/年 × 双边 × (1-重叠率27%) + 到期清仓; 原 [5,25] 为单边+高重叠误估 (r1 实测 87.9, R12 同口径 68.1) |
| 仅信号覆盖日年化超额 (vs hs300) | 0% ~ 30% | 核心有效性口径 (对应原文"不补空仓" 📖 p18) |

**中间验证锚点** (align full 统一对账; A1-A4 为方法有效性定性/量级锚点 — 因子池、universe、区间、信号集均已替换 (B1-B8), 原文数值**不构成数值对账目标**; A5 为比较基线):

| # | 锚点 | 数值 📖 | 对账方式 |
|---|---|---|---|
| A1 | 原文全市场 TOP50 年化超额 (vs 中证500, 2013.1-2023.5, 补全空仓) | 26.17% (不补空仓 40.33%, 次均换手 71.62%) 📖 p18 图23 | 定性: 本侧"仅信号覆盖日超额"应显著为正 |
| A2 | 原文时点动量加权 vs 等权/ICIR (复合信号, 不定期, 股票第10组次均超额) | 1.52% vs 1.18% / 1.19% 📖 p16 图20 | 定性: TPWT 版应不弱于 GRP5 版 (加权>粗分组); 若反转需归因 |
| A3 | 原文信号频率 (5 信号, 2013.1-2023.5) | 合计 160 信号日 ≈15.4/年; 分项 48/24/20/30/48 📖 p6-11 | 量级: 本侧 4 信号 2020-2026 分项频率与原文年均可比 (±50%) |
| A4 | 原文 TOP 组合参数敏感性 | TOP30 全样本超额 26.54% 为各档最高 📖 p18 图24 | 定性: 支持 top_i=30 选择, 无对账动作 |
| A5 | **R12_300_ICCALMAR_SW_K15_BM_W10 比较基线** (同池同 universe 同区间同费率) | 年化 37.998% / 超额年化 34.90% / 夏普 1.776 / maxdd -17.80% / calmar 2.135 / 换手 68.08 (2020-01-01~2026-06-12) | **本研究核心命题**: 时点采样 vs 日历采样的因子动量, 全区间 + 仅覆盖日两套口径对比 + 收益重叠期归因 |

**锚点验证阶段归属**: spec / construct 不验数值; align(full) 统一对账。

---

## 10. 前视偏差清单

> v0.2.0 按 spec-only 增强审计 §6 subagent 发现扩充: 原 8 项细化措辞 + 新增 F1-F6 六项 (状态机因果性 / 宏观修正值 / 复合冻结语义 / score 回填台账 / 停牌测量 / 行业指数时效)。

- [ ] **信号滚动量 PIT**: ATR60 / 52 周新高 / 通道宽度 / 前 5 日涨跌幅全部仅用 ≤T 收盘数据; 无 center 窗、无未来泄漏
- [ ] **[F1] 状态机极值识别因果性** (状态机型信号最高发前视陷阱): S1 的局部高点 P_high / 局部低点 P_low 必须用"运行中 max/min + 状态翻转即重置"的**单调前向扫描**实现, 禁止 `scipy.signal.find_peaks` / `argrelextrema` 等需要右侧窗口确认极值的算法; construct 验证方式 = **扩展窗口不变性测试**: 用截至 T 与截至 T+k 的数据分别重跑状态机, T 及之前的触发结果必须逐日一致
- [ ] **宏观发布日 PIT**: 信号日锚定 `infopubldate` (公告可见日), 禁止用 `reportperiod`/`enddate` (报告期月份); 发布日非交易日顺延至下一交易日 (mrq_vs_all_ann_date / event_table_snapshot_foresight_trap 经验)
- [ ] **[F2] 宏观修正值风险**: EDB 库存值为当前最新值而非首发值, CPI/PPI 发布后修正 (含换基) 会污染"上期同比"比较基准 — 已在 `mkt_cn_macro_edb_*_yoy` matrix known_limitations 声明; CPI 同比历史修正极少, 接受为 [数据限制], 不静默
- [ ] **[F2b] 发布日混合锚定漂移**: EDB 无发布日列, ann_date = gild 真实发布日 (质检窗口内) + 规则近似回退 (次月第10日); 回退月份的信号日可能与真实发布日差 1-3 天 → matrix 构建日志必须报告回退比例, 回退占比 >10% 时在 align 阶段复核信号日敏感性
- [ ] **时点动量截面 PIT**: 多头组合按 T_low (下跌反弹) / T-1 (其他) 截面 score 构建, 不用 T 日 score; T_low 回溯确认发生在 T 日, 但 T_low 截面数据在 T 日全部可见, 无泄漏
- [ ] **[F3] 复合窗口历史信号冻结语义**: M_f(s) 是信号日 s 当日计算并**缓存的只读值** (S1 用 [T_low(s), s] 区间, 其他用 s 日收益); 合成日 T 的复合只做半衰加权聚合, **禁止**把 M_f(s) 重算为 [T_low(s), T] 等延展窗口 (虽仍 ≤T 无传统前视, 但静默改写原文"信号 s 当日已实现动量"定义); 单测断言 = 改变合成日 T 不改变已缓存的历史 M_f(s) 数值
- [ ] **T+1 执行**: 信号日 T 不成交, T+1 close 撮合 (P13); matching_type=current_bar 下 handle_bar(T+1) 内下单成交于 T+1 close (rqalpha_open_execution_timing 经验)
- [ ] **score 停更防假收益**: 各因子按自身 score index [min,max] 裁剪, 禁止全局 ffill (ml_remote_ops_traps); staleness 22 交易日门在信号日动态剔除掉队因子 (r15 经验)
- [ ] **[F4] 因子池 score 回填偏差 (已知且暂不可修)**: 43 AI 池 score 多为事后训练回填, NN 训练样本可能与 2020-2026 回测区间重叠 (详见 §5.5) — 影响绝对收益解读, 与 R12 共享该偏差、**相对比较仍有效**; 正式入册台账, 防止 align 阶段被当作"已处理"
- [ ] **[F5] 停牌股动量测量口径**: §4.2 的 M_f 是纯测量 (非交易), 多头组合成分股在 [T_low,T] 或 [T-1,T] 区间停牌时, close_adj 停牌期间无新价 → 收益自然按停牌前最后收盘价截止, 复牌补涨不会提前计入 ≤T 的测量; construct 时确认 close_adj 停牌日为 NaN/前值而非回填复牌价
- [ ] **持有到期清仓边界**: 到期日与新信号执行日重合时, 新信号优先 (先建新仓, 不发生同日清仓+建仓的重复交易)
- [ ] **universe PIT**: hs300 成员矩阵按**组合构建截面日** (S1=T_low, 其他=T-1; 非信号日 T 本身) as-of 取当日成分, 与 §4.2 定义严格一致, 无 survivorship、无口径漂移
- [ ] **[F6] 行业指数发布时效**: construct 阶段一次性核实 `wind_cn_eq_index_1d_s_dq_close` 30 个中信一级行业列与全指同步落库、无 T+1 才可得的滞后; 核实后在此项打勾注记, 不保持沉默假设
- [ ] **回测起点 buffer**: 2020-01-01 前的信号状态机 warm-up (2019 全年) 仅用于初始化状态, 不产生 2020 前交易; 验证 = `targets_{tpwt,grp5}.parquet` 在 2020-01-01 前无记录

---

## 历史经验汇总

| 标签 | 类别 | 注入位置 | 处置 |
|---|---|---|---|
| rqalpha_open_execution_timing | 失败 | §4.5 / §10 | T+1 close 撮合模型显式声明 |

## 版本记录

- 2026-07-07 (v0.1.0) — 初稿: 方法移植型 SPEC (B1-B8 偏差 + D1-D10 语义决策), 用户确认四项决策 (两形态都做 / 仅不定期调仓 / 空仓持现金 / 4 信号版)。
- 2026-07-07 (v0.2.0, spec-only 增强审计修正) — 9 subagent 审计 (0 数值错误 / 0 拟合违规) 后修正: ① `slippage_bps` 0→**5.0** (§DEP 发现原"与 R12 同口径"断言错误, R12 实际 5.0, 已亲验 factor_momentum_tracking §6.2); ② D4 补全 p13 完整原句 ("加权方式同行业轮动") + 排除 RANK 解读的论证链 + [待消融] 闭环条件; ③ §10 前视清单 8→14 项 (新增 F1 状态机极值因果性 / F2 宏观修正值 / F3 复合冻结语义 / F4 score 回填台账 / F5 停牌测量 / F6 行业指数时效, 细化 universe PIT 截面日); ④ `stale_threshold_days` 标注 [假设]→[沿用系列值] (standalone 实盘出处); ⑤ D3/D7 显式标 [类比 p9]; ⑥ top_i=30 补披露原文主线 TOP50、三档敏感性差距在噪声内; ⑦ D5 [待消融] 闭环 (S2 频率 ±50% 触发); ⑧ 图8/图10 页码、12.8/年、close/close_adj 覆盖日期等转录订正; ⑨ §2 补动量双向对称性 + "为何持续"标 [复现方推断]; ⑩ G1/G3-CPI 数据缺口已补齐落账。数值参数除 slippage 外零改动。
- 2026-07-07 (v0.3.1, align full 后预期修正) — §9 换手预期行 [5,25]→[40,110] (口径修正: rqalpha 双边总额 × 低重叠全换血结构, r1 实测 87.9 归因 IMPLICIT 估算误差非 bug, 见 rounds/r1/ALIGN_REPORT.md §3.4-①); benchmark 改 rqalpha obid 格式 000300.XSHG + 策略类补 benchmark_code/field 声明。
- 2026-07-07 (v0.3.0, 宏观源切换 mkt.EDB) — 用户指令: ① S4 宏观数据值源从 gild 切换 **mkt.EDB** (MKT.EDBINFO/EDBDATA, Wind EDB 镜像; 确立为项目宏观与产业数据**第一优先级源**); ② EDB 结构性限制 (EDBDATA.DT=报告期, 无发布日列) → 发布日 **混合锚定** [用户确认]: gild infopubldate 真实发布日为主 (质检窗口 次月5-20日; 2026-07-07 实测 135 月 100% 落窗非脏数据) + 规则近似回退 (次月第10日, 防 gild 脏/缺); ③ G2 (gild PPI 搬运) 废弃 → G2' (EDB edbinfo 字典全量 + macro_price 超集搬运, mkt_export.py snapshot 数据集已注册) + G3' (`matrix/mkt/edb_macro_price.py` 已写, 含 EDBINFO 选码断言); ④ §10 新增 F2b 发布日混合锚定漂移项; ⑤ gild_cn_macro_price_cpi_yoy 降级为发布日历源。construct 产物不受影响 (S4 本就待数据启用), backtest 前重跑 precompute。
| rqalpha_commission_multiplier_calc | 理论 | §6.5 | 走 P13 平价费率, 原文费率总量一致 |
| ml_remote_ops_traps | 方法 | §5.1 / §10 | score 按因子自身水位裁剪, 禁全局 ffill |
| execution_timing_sensitivity | 失败 | §9 预期 | backtest 阶段跑 close/open 撮合敏感性 (业务嗅探项) |
| circuit_breaker_deadlock | 失败 | §4.5-6 | 空仓有天然恢复路径 (新信号即建仓), 无死锁 |
| event_table_snapshot_foresight_trap | 失败 | §10 | 宏观发布日逐字段核对可见时点 |
| mrq_vs_all_ann_date | 失败 | §4.1 S4 / §10 | infopubldate 锚定 |
| stock_hot_market_denominator | 失败 | §4.2 D3 | 超额基准分母口径显式声明 (hs300 成分等权) |
| structural_model_coverage_trap | 失败 | §3.2 min_coverage | 覆盖率门保留 0.5 |
| factor_standard_incremental_overhaul | 方法 | §1.2 B3 | 北向停更事实确认, 支持剔除决策 |
| diagnosis_priority_chain | 方法论 | (留待 align) | 偏差归因顺序: 数据源 > 字段映射 > 单位 > 算法 |
| adaptive_trend_timing_a_share_defensive_only | 失败 | §9 | 评估以超额为准, 同报策略/基准/超额三条曲线 |

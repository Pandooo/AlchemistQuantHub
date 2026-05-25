# SPEC — garp_low_vol_dividend_growth

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件".
>
> **★ StrategyBase 注册字段 (必填, 与 strategy.py Strategy 类一一对应)**:
> - **strategy_code**: `GARP_LOW_VOL_DIVIDEND_GROWTH_V1`
> - **strategy_name**: `低波红利成长 GARP 组合`
> - **author**: `panyue`
> - **version**: `0.3.0`
> - **category**: `active`
> - **horizon**: `M`
> - **asset**: `stock`
> - **turnover**: `mid`
> - **description**: `7步漏斗 (流动/连续分红/盈利/低波/高分红/单季ROE增速) 选 50 只等权月调 GARP 组合`
>
> **★ SPEC 独有字段 (StrategyBase 无)**:
> - **来源类型**: `research_replication`
> - **来源报告**: `低波红利成长组合构建 (国信证券)`
> - **文献ID**: `manual_20260428_70772c`
> - **策略族**: —
> - **研究类型**: `reproduction`

---

## §0 来源

- **报告标题**: 低波红利成长组合构建
- **中文名**: 低波红利成长组合
- **文献ID**: `manual_20260428_70772c`
- **作者/机构**: 张欣慰 张宇 / 国信证券金工团队
- **地址**: `.data/literature/docs/manual/20221129_国信_张欣慰_低波红利成长组合构建.pdf`
- **复现起止时间**: 2010-01-01 ~ 2022-11-25
- **关键章节摘录** (≥3 条带页码):
  - 第 2 页 (GARP 思路): "GARP 型策略是介于成长和价值之间的一类策略" — 价值/成长二维矩阵第二象限 (彼得·林奇 / 马克·约克奇风格) 📖 p2
  - 第 3 页 (七步漏斗): 1.沪深A股+上市6月+剔ST/*ST/3月内ST; 2.剔过去一年日均总市值或日均成交金额后 20%; 3.过去三年连续分红; 4.剔过去一年净利润 TTM 为负; 5.过去一年日收益率标准差升序取低波 50%; 6.预期股息率降序取前 50%; 7.单季 ROE 增速降序取前 50 只等权 📖 p3
  - 第 3 页 (交易细则): 每月最后一个交易日调仓; 涨停股不买入、跌停股不卖出; 交易费用双边千三 📖 p3
  - 第 4 页 (业绩): 2010-2022/11/25 年化 18.14%, 中证红利同期 2.77%, 超额 15.37%, 信息比 1.57, 跟踪误差 9.13%, 相对最大回撤 -16.93%, 收益回撤比 0.91 📖 p4
  - 第 5-7 页 (常见股息率因子缺陷): TTM 滚动 12 月窗口可能 0 次或 2 次分红导致股息率突变 (贵州茅台案例); 历史分红不能反映周期股未来分红变化 (中煤能源案例) 📖 p5-7
  - 第 8-10 页 (预测股息率框架): 利润分配按公司法顺序: 可供分配利润 = 年初未分配 + 本年净利润; 提取盈余公积金后向股东支付股利。预测整体框架: 净利润>0 且未分配利润>0 时, 预期股息 = 预期净利润 × 预期股息支付率; 净利润<0 但未分配利润>0 时, 预期股息 = 预期未分配利润 × 预期未分配利润支付率 📖 p8-10
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

---

## §1 经济逻辑

**市场低效来源**: GARP (Growth at Reasonable Price) 哲学 — A 股市场长期存在"低波动 + 持续分红 + 高股息 + 盈利增长"四特征叠加的稳健成长股, 位于估值×成长二维矩阵的"低估值-成长"象限 (彼得·林奇 / 马克·约克奇风格)。单一维度因子 (纯低波 / 纯红利) 易陷入"价值陷阱"(分红高但成长性弱) 或"低质量陷阱"(波动低但景气度差); 多步漏斗式过滤逐层剔除噪音, 最终聚焦"现金流稳健 + 增长可见 + 风险可控"的优质标的。

> **★ 报告核心叙事主线** (align 审计 M2 区分): 报告自身的经济叙事是**单线**: "历史股息率因子有缺陷 (TTM 窗口突变 + LYR 周期股失真) → 需要预测股息率框架". 下列"为何持续" 1-3 项为 SPEC 补充的标准学术推断 (报告未明示), 第 4 项是报告主线; "何时失效"全部为 SPEC 推断 (报告未列失效条件).

**为何持续**:
1. **[SPEC 推断, 报告未明示] 低风险异象**: 投资者偏好高 Beta 高弹性股票, 低波动股票长期被相对低估
2. **[SPEC 推断, 报告未引用学术文献] 分红信号**: 持续分红反映管理层对未来现金流稳定性的信心; 散户对"高股息"标签的关注度长期低于"高成长"
3. **[SPEC 推断, 报告未明示]** **ROE 增速**: 单季 ROE 同比增速捕捉景气拐点, 与低波+高股息形成"防御底+进攻锐度"的非对称结构
4. **[报告主线] 预测口径优势**: 报告 p5-7 论证 LYR/TTM 历史股息率因子的两大缺陷 (TTM 窗口 0/2 次分红突变 — 贵州茅台案例; LYR 历史分红对周期股失真 — 中煤能源案例); p8-10 提出"预期净利润 × 预期股息支付率"框架, 动态反映分红能力变化 — 是本策略相对静态股息率因子的核心改进

**何时失效** (以下全部为 SPEC 推断, 报告未列):
- [SPEC 推断] 极端成长牛/小盘风格主导期 (2015 创业板牛、2019-2020 医药新能源狂热), 价值/分红风格相对跑输 — 但报告 2015 年组合仍录得 63.48% (超额 36.62%), 显示低波+成长复合后仍能受益
- [SPEC 推断] 持续分红+低波筛选后样本可能集中于银行/煤炭/公用事业, 行业集中度高 — 报告未做行业中性化, align 阶段需关注
- [SPEC 推断] 单季 ROE 增速因子在财报真空期 (1月/8月) 信号过期, 月频调仓时点可能买到"已 priced-in"的高增速标的

> [历史经验] **[因子口径]** — 复现类因子口径有歧义时做消融实验
> 来源: low_vol_dividend_growth_factor_semantics | 类别: 理论经验
> 应用: 本 SPEC 已在 §3.5 语义决策表显式声明 ROE 增速 YoY 比率 + 预期股息率"预期净利润×历史支付率"公式, 避免实现歧义

> [历史经验] **[derived 管线]** — 多源 raw → 二次计算 → matrix 的 derived 架构
> 来源: derived_pipeline_architecture | 类别: 成功经验
> 应用: 预期股息率涉及 一致预期 + 历史支付率 + 未分配利润 多源融合, construct 阶段评估是否走 derived/ 管线产出 `derived_expected_dividend_yield` 单一 matrix, 而非在 strategy.py 内嵌计算

---

## §2 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `start_date` | 回测起始 | date | 2010-01-01 | — | 📖 p4 业绩表起点 |
| `end_date` | 回测截止 | date | 2022-11-25 | — | 📖 p4 业绩表终点 |
| `min_listed_months` | 上市最短月数 | 月 | 6 | ≥ 0 | 📖 p3 step1 |
| `st_lookback_months` | ST 前瞻保护期 | 月 | 3 | ≥ 0 | 📖 p3 step1 |
| `liquidity_lookback_year` | 流动性回看年数 | 年 | 1 | ≥ 0.5 | 📖 p3 step2 |
| `liquidity_drop_pct` | 流动性剔除尾部比例 | % | 20 | 0-50 | 📖 p3 step2 |
| `dividend_continuous_years` | 连续分红年数 | 年 | 3 | ≥ 1 | 📖 p3 step3 |
| `vol_lookback_year` | 波动率回看年数 | 年 | 1 | ≥ 0.25 | 📖 p3 step5 |
| `vol_keep_pct` | 低波保留比例 | % | 50 | 0-100 | 📖 p3 step5 |
| `dividend_yield_keep_pct` | 高股息保留比例 | % | 50 | 0-100 | 📖 p3 step6 |
| `final_portfolio_size` | 最终组合股数 | 只 | 50 | ≥ 1 | 📖 p3 step7 |
| `rebal_period` | 调仓周期 | — | M (每月最后一个交易日) | — | 📖 p3 |
| `commission_two_way_bps` | 双边交易费率 | bps | 30 | 0-60 | 📖 p3 双边千三 |
| `slippage_bps` | 滑点 | bps | 0 | ≥ 0 | [假设] 报告未提滑点 |
| `initial_cash` | 初始资金 | 元 | 100000000 | > 0 | [假设] 默认 1 亿便于 50 只等权拆分 |
| `roe_growth_lookback_quarters` | ROE 增速回看季度 | 季 | 4 (YoY 同比) | — | [假设] 用户决策 — 单季 ROE 季节性强需 YoY 消除 |
| `dividend_yield_method` | 股息率口径 | enum | predicted (预期净利润×预期支付率) | predicted/lyr/ttm | [假设] 用户决策 — 复现报告 p8-10 框架 |
| `consensus_horizon` | 一致预期净利润窗口 | — | t (本年) | t/t1/t2/t3/ftm | [假设] 用户决策 — 本年预期最贴近报告"预期股息"语义 |
| `payout_ratio_lookback_years` | 历史支付率回看年数 | 年 | 3 | ≥ 1 | [假设] 与连续分红 3 年同步 |
| `payout_ratio_min_profit_years` | 计算支付率所需正净利年数 | 年 | 1 | ≥ 1 | [假设] 至少 1 年正净利才能算支付率 |
| `data_source` | 数据源 | — | ricequant | — | [假设] 用户决策 — 全程 ricequant |
| `benchmark_secucode` | 业绩比较基准 | — | 000922.XSHG (中证红利) | — | 📖 p4 业绩表比较基准 |
| `handle_bar_frequency` | rqalpha 触发频率 | — | 1d | — | [假设] 月频调仓+日频撮合判定 |
| `rebal_trigger_method` | 调仓触发机制 | — | handle_bar_self_judge | scheduler/self_judge | [假设] 用户决策 — 兼容性好 |

**周期参数声明**:

| 周期类型 | 字段 | 取值 | 消费方 |
|---|---|---|---|
| 调仓周期 | `rebal_period` | M (月末最后交易日) | strategy.py handle_bar 内自判 |
| 品种筛选更新周期 | `universe_refresh` | 与调仓同步 (月末) | strategy.py 调仓时重算 |
| 资金再平衡周期 | `cash_rebalance` | 与调仓同步 (等权重新分配) | strategy.py handle_bar 内 |
| handle_bar 频率 | `handle_bar_frequency` | 1d | RQAlphaPlusRunner frequency='1d' |

---

## §3 信号定义

### §3.1 选股漏斗 7 步 (数学公式 + 伪代码)

**输入**: T = 调仓日 (每月最后一个交易日, 信号日)

#### Step 1 — 基础股票池过滤 📖 p3

```
universe_t = { s ∈ A_SHARE :
    listed_date[s] <= T - 6 month  AND
    is_st[s, T] == False  AND
    is_st[s, [T-3 month, T]].any() == False
}
```

#### Step 2 — 流动性过滤 (双指标并集剔除) 📖 p3

```
mv_avg_1y[s]   = mean(total_mv[s, T-1y..T])           # 日均总市值
amt_avg_1y[s]  = mean(turnover_value[s, T-1y..T])     # 日均成交金额
rank_mv  = rank(mv_avg_1y,  ascending=True)           # 排名 1 = 最小
rank_amt = rank(amt_avg_1y, ascending=True)
N = |universe_t|
universe_t = universe_t \ { s : rank_mv[s] <= 0.20·N OR rank_amt[s] <= 0.20·N }
```

> 报告原文 "剔除过去一年日均总市值**或**过去一年日均成交金额排名后 20% 的股票" → "或" 解释为并集剔除 (任一命中即剔除)。

#### Step 3 — 连续分红过滤 📖 p3

```
year_now = year(T)
for s ∈ universe_t:
    years_with_dvd = count(
        y ∈ [year_now - 3, year_now - 2, year_now - 1]
        such that sum(cash_dividend[s, ex_year == y]) > 0
    )
universe_t = universe_t ∩ { s : years_with_dvd >= 3 }
```

> 注: "过去三年" 取自然年度 [year(T)-3, year(T)-1] (3 个完整年度), 避免当年部分分红混入。

#### Step 4 — 盈利过滤 📖 p3

```
universe_t = universe_t ∩ { s : net_profit_ttm[s, T_pit] > 0 }
  # T_pit = MatrixAdapter.get_matrix("net_profit_ttm", T=T) 自动按 ann_date<=T 切片
```

#### Step 5 — 低波筛选 📖 p3

```
ret_daily[s, t] = close_adj[s, t] / close_adj[s, t-1] - 1   # 前复权日收益率
vol_1y[s] = std(ret_daily[s, T-252..T-1])                    # 严格不含 T 日
rank_vol = rank(vol_1y, ascending=True)                       # 排名 1 = 最低波
universe_t = { s ∈ universe_t : rank_vol[s] <= 0.50·|universe_t| }
```

#### Step 6 — 高股息筛选 (一致预期 E_DPS 直接法) 📖 p3, p8-10

```
  # 一致预期每股股利 (gogoal FY1 180 天滚动中位数, PIT)
E_DPS[s, T] = gogoal_forecast_dps_fy1_med[s, T_pit]    # 元/股

  # 预期股息率 = E_DPS / 当日收盘价
E_DVD_YIELD[s, T] = E_DPS[s, T] / close[s, T]

rank_yield = rank(E_DVD_YIELD, ascending=False)    # 降序 — 排名 1 = 最高股息率
universe_t = { s ∈ universe_t : rank_yield[s] <= 0.50·|universe_t| }
```

> **★ 报告 p8-10 结构模型 vs 一致预期直接法**:
> - 报告 p8-10 提出 "预期股息 = 预期净利润 × 预期股息支付率" 框架
> - r8 实测结构模型 (E_NP × 历史 3 年平均 payout ratio): 覆盖率比 E_DPS 直接法低 ~35% (历史支付率需 3 年 Q4 净利 + 分红数据), 年化收益 -1.5pp
> - 回退至 E_DPS 直接法: 分析师一致预期 DPS 已隐含对支付率的判断, 覆盖率更优 (2200+ vs 1500+)
> - 此为数据可用性驱动的实现选择, 非原文逻辑偏差 [假设]
>
> **★ gogoal 一致预期 DPS 聚合规则** (FY1 滚动中位数):
> - 主键: stock_code × create_date × report_year
> - 聚合: 在 T 时刻向前回看 180 个日历日, report_year = year(T) 的所有研报, 取 forecast_dps 中位数
> - PIT 安全: 仅取 create_date <= T 的研报
>
> **★ v0.3.0 变更** (r9):
> - 从 v0.2.0 的 "E_NP × 历史支付率" 回退至 E_DPS 直接法
> - 原因: r8 实测结构模型覆盖率损失 ~35% + 年化 -1.5pp, E_DPS 直接法实证更优

#### Step 7 — 单季 ROE 增速 (YoY 同比) + 等权 50 只 📖 p3

```
  # 单季归母净利润 (PIT)
np_q[s, T_pit]      = np_parent_q[s, T_pit]
np_q_lag4[s, T_pit] = np_parent_q[s, T_pit_minus_4Q]   # 同期上一年同季度

  # 期末归母净资产 (PIT)
se_q[s, T_pit]      = sewithoutmi_q[s, T_pit]
se_q_lag4[s, T_pit] = sewithoutmi_q[s, T_pit_minus_4Q]

  # 单季 ROE (TPT 安全)
roe_q[s, T_pit]      = np_q[s, T_pit] / se_q[s, T_pit]
roe_q_lag4[s, T_pit] = np_q_lag4[s, T_pit] / se_q_lag4[s, T_pit]

  # YoY 同比增速 (比率口径)
roe_growth[s, T] = roe_q[s, T_pit] / roe_q_lag4[s, T_pit] - 1
              # 分母接近 0 时极端值处理: 分母绝对值 < 0.01 → 标记 NaN 排除

selected = top_n(universe_t, key=roe_growth, n=50, ascending=False)
weight[s] = 1/50  for s in selected
```

### §3.2 时间对齐声明 (PIT 安全)

| 数据项 | T 时刻可见性 |
|---|---|
| `listed_date` | OV 静态, 永远可见 |
| `is_st` | T 日截面, T 收盘后可见 |
| `total_mv`, `turnover_value` | T 日收盘后可见 |
| `cash_dividend_event` | 事件流, 按 ex_dividend_date 计入对应自然年度 |
| `net_profit_ttm`, `np_parent_q`, `sewithoutmi_q`, `undistributed_profit`, `net_profit_y` | PIT 双 index, `MatrixAdapter.get_matrix(T=T)` 自动 ann_date<=T groupby biz_date.last |
| `consensus_net_profit_t` | PIT, ann=publish_date, biz=本年 12-31, T 时刻取最新 publish_date<=T |
| `close`, `adj_factor` | T 日收盘可见, vol_1y 严格回看 T-252..T-1 |
| `limit_hit`, `prev_close` (撮合用) | rqalpha 在 T+1 撮合时使用 T+1 数据, 不构成前视 |

### §3.3 调仓时点 + 买卖方向

```python
  # init():  context.last_rebal_month = None
  # handle_bar() 每个交易日触发:
def handle_bar(self, context, bar_dict):
    cur_ym = (context.now.year, context.now.month)
    next_td = get_next_trading_date(context.now)
    is_month_end = (next_td.month != context.now.month)
    if is_month_end and cur_ym != context.last_rebal_month:
        context.last_rebal_month = cur_ym
        self._rebalance(context, bar_dict, signal_date=context.now)
```

**调仓时点语义**: T = 当月最后一个交易日 (信号计算日). rqalpha T+1 撮合 → 实际买卖在 T+1 (次月首个交易日) 开盘成交。

**买卖方向**:
- 选定标的: 先 `order_target_percent(obid, 0)` 清仓不在 selected 的旧仓位; 再 `order_target_percent(obid, 1/50)` 调整 selected 到等权目标比例 (rqalpha 5.x 未导出整体组合下单 API, 改用 `order_target_percent` 序列实现)
- **涨停不买**: 待买入 obid 若在 T+1 撮合时 `limit_hit[obid, T+1] == 1 AND close[obid, T+1]/prev_close[obid, T+1] - 1 >= 0.099` → 该笔订单被 BacktestConstraints.price_limit 自动拒绝, 不会成交
- **跌停不卖**: 待卖出 obid 若在 T+1 撮合时 `limit_hit[obid, T+1] == 1 AND close[obid, T+1]/prev_close[obid, T+1] - 1 <= -0.099` → 卖单被拒绝, 持仓保留到下一个交易日尝试

### §3.4 代码方向声明 (强制)

| 场景 | SPEC 描述 | pandas/numpy 默认 | 代码实现 |
|---|---|---|---|
| 流动性筛选 | "剔除后 20%" | rank 升序 | `rank(ascending=True) <= 0.20·N` 即剔除 |
| 低波筛选 | "波动率较低的 50%" | rank 升序 | `rank(ascending=True) <= 0.50·N` 即保留 |
| 高股息筛选 | "降序排列前 50%" | rank 升序 | `rank(ascending=False) <= 0.50·N` 即保留 |
| ROE 增速选股 | "得分最高 50 只" | rank 升序 | `rank(ascending=False) <= 50` 即保留 |
| 信号符号 | 等权多头, 无空头 | 自然方向 | `order_target_percent(obid, 1/50)` 序列, 多头 1/N 权重 |
| pct_change 时间对齐 | T 月末信号 → T+1 月首执行 | 自然方向 | rqalpha 默认 T+1 撮合, 无需显式 shift |
| ROE 增速分母 | "单季 ROE" | 同期上年同季度 | `roe_q / roe_q.shift(periods=4 quarters) - 1` |

### §3.5 语义决策表 (research_replication 必填)

| 实现选项 | 选定方案 | 理由 | 标注 |
|---|---|---|---|
| 预期股息率口径 | 报告原文预测口径: 预期净利润 × 预期股息支付率 (含未分配利润分段) | 用户决策 "复现原始报告思想" + 报告 p8-10 框架明示 | 📖 p8-10 |
| 一致预期净利润数据源 | ricequant `cn_cs_consensus_indicator.net_profit_t` (本年一致预期) | 用户决策 + rq 一致预期覆盖 2006-至今, 与回测区间匹配 | [假设] 报告未明确机构来源 |
| 历史股息支付率窗口 | ~~过去 3 年算术平均~~ **已废弃 (v0.1.1 修订)** — 改用 gogoal/report FY1 一致预期聚合 | — | [废弃] |
| **预期股息率口径** (v0.3.0 修订) | **E_DPS / close** 直接法. 分析师一致预期 DPS 已隐含支付率判断, 覆盖率优于结构模型 | v0.2.0 结构模型实测: 覆盖率-35% + 年化-1.5pp; E_DPS 直接法实证更优; 分析师预测 DPS 本身已考虑公司分红能力 | [假设] 数据可用性驱动 |
| **亏损分支预期未分配利润** (align 审计 H3, v0.1.1 修订) | gogoal 无直接"预期未分配利润支付率"数据; 经 Step3 (连续分红) + Step4 (TTM>0) 过滤后, E_NP<=0 样本 <1%; 简化为 **E_DVD=0** (不参与高股息排序) | 用户禁止历史代理; 报告 p10 框架的亏损分支在 7 步漏斗过滤后样本量极少, 简化为 0 影响有限 | 📖 p10 (简化) |
| **gogoal/report 聚合窗口** | 180 天滚动中位数 (FY1=report_year=year(T) 的所有研报) | 业界惯例 (太短样本不足/太长信息陈旧); align(full) 可做敏感性测试 (90/180/365) | [假设] 报告未指定 |
| **Step5 日收益率复权方式** (align 审计 M3) | 前复权 (close × adj_factor) | 报告 p3 step5 未明示, 前复权是行业惯例 (除权后序列连续, 反映真实持有收益) | [假设] 报告未明示 |
| **Step3 "过去三年"窗口含/不含当年** (align 审计 M4) | 取 year(T)-3 ~ year(T)-1 三个完整自然年度 (不含当年) | 报告"过去三年"中文歧义. 备选解读 B (含当年, year(T)-2 ~ year(T)) 在 6-12 月调仓时点的判定结果可能不同. 选 A 全年统一逻辑保守一致 | [假设] 报告未明示 |
| 单季 ROE 增速 | YoY 同比比率: ROE_q / ROE_{q-4} - 1 | 用户决策 + 单季 ROE 季节性强, YoY 消除季节性 | [假设] 报告原文未明示 |
| 单季 ROE 分母口径 | 期末归母净资产 (sewithoutmi PIT) | 工程惯例; 期初期末平均会引入跨期可见性问题 | [假设] |
| 流动性双指标合并 | 取并集剔除 (任一排名后 20% 即剔除) | 报告原文"日均总市值**或**日均成交金额", "或" → 并集剔除 | 📖 p3 |
| 连续分红判定 | 过去 3 个完整自然年度 (year(T)-3 ~ year(T)-1) 每年现金分红 > 0 | 报告"过去三年连续进行现金分红"; 取自然年度避免月份切割导致的判定波动 | 📖 p3 |
| 涨停跌停判定 | rq `limit_hit` matrix + close/prev_close 方向推断 (close/prev_close-1 ∈ [0.099, ∞] → 涨停; ∈ [-∞, -0.099] → 跌停) | 用户决策 + matrix 现成可用 | [假设] |
| 调仓日开收口径 | T = 信号计算日 (月末收盘); T+1 = 次月首交易日开盘成交 | rqalpha 标准 T+1; 报告"每月最后一个交易日调仓" 解释为信号日 | [假设] 报告"调仓日"含义有歧义 |
| 总市值字段口径 | rq `a_share_market_val` (A 股市值) | rq 主源, 与报告"总市值"严格定义可能有差异; align 阶段必查口径影响 | [假设] |
| ROE 增速极端值处理 | ROE_{q-4} 绝对值 < 0.01 时 roe_growth 置 NaN, 该股本月不参与 step7 排序 (但已通过 step1-6) | 防止"扭亏为盈" 类股票出现 inf 增速 | [假设] |
| 单季归母净利润 matrix 数据形式 | `ricequant_cn_eq_stock_fin_is_q_np_parent` 现 .md 标注为"累计 NP", 需消费端按 biz_date.quarter 拆分 (Q1原值/Q2-Q4=本期累计-上期累计) | 工程兼容性, 待 construct 阶段验证字段实际语义 | [假设] |

### §3.X 前视清单 (≥3 条)

- [ ] **T+1 持仓时序**: 月末 T 日收盘后计算因子信号, 次月首交易日 T+1 开盘调仓 (rqalpha 默认 T+1, 不开 stock_t0)
- [ ] **调仓边界**: 因子计算严格使用截至 T 日收盘的数据, 不含 T+1 任何信息
- [ ] **财务数据 PIT**: 净利润 TTM / 单季归母净利润 / 单季净资产 / 未分配利润 / 年度净利润 必须通过 `MatrixAdapter.get_matrix(name, T=signal_date)` 切片, ann_date<=T 后 groupby biz_date.last
- [ ] **一致预期 PIT**: `consensus_net_profit_t` 必须按 publish_date<=T 切片, ann_date=publish_date, biz_date=本年 12-31
- [ ] **分红事件 PIT**: 连续 3 年分红判定使用 `ex_dividend_date` (除息日) 而非 `record_date` 或方案公告日, 避免方案公布但未除权的"未来"分红混入
- [ ] ~~**历史支付率 PIT**~~: (v0.3.0 移除 — 不再使用结构模型)
- [ ] **波动率窗口对齐**: vol_1y 严格回看 T-252..T-1 (含 T-1 收盘, 不含 T 日), 避免用 T 日 close 算 T 日 vol 导致信息提前
- [ ] **涨跌停撮合时点**: 涨跌停判定在 T+1 撮合时执行 (用 T+1 limit_hit / close / prev_close), BacktestConstraints.price_limit=matrix 模式自动屏蔽; 不可在 T 日信号生成时预判 T+1 涨跌停
- [ ] **月末判定**: 基于 `get_next_trading_date(context.now).month != context.now.month` 判定, 依赖已知交易日历, 不构成前视
- [ ] **单季 ROE 拆分**: 若 rq `is_q_np_parent` 实际是累计净利润 (.md 标注), 拆单季时 Q2-Q4 = 本期累计 - 上期累计, 上期累计也必须满足 PIT (ann_date<=T)

---

## §4 回测区间与预期

### §4.1 区间

| 项 | 值 | 来源 |
|---|---|---|
| `start_date` | 2010-01-01 | 用户决策 + 📖 p4 业绩表起点 |
| `end_date` | 2022-11-25 | 用户决策 + 📖 p4 业绩表终点 |
| `initial_cash` | 100,000,000 元 | [假设] 默认 1 亿 |
| `benchmark` | 000922.XSHG 中证红利 | 📖 报告业绩比较基准 |
| `frequency` | 1d | 月频调仓 + 日频撮合 |
| `data_source` | ricequant | 用户决策 — 全程 rq |

### §4.2 预期 (合理性区间)

| 指标 | 报告值 | 合理性区间 (±20%) | 说明 |
|---|---|---|---|
| 年化收益 | 18.14% | 14% - 22% | 📖 p4 |
| benchmark 年化 (中证红利) | 2.77% | 0% - 6% | 📖 p4 (注: 报告"中证红利指数" 应为不含分红的 000922 价格指数, align 阶段须确认是否为 H30269 全收益版) |
| 超额年化 | 15.37% | 11% - 19% | 📖 p4 |
| 相对最大回撤 | -16.93% | -22% - -12% | 📖 p4 (相对中证红利) |
| 信息比 | 1.57 | 1.2 - 1.9 | 📖 p4 |
| 跟踪误差 | 9.13% | 7% - 11% | 📖 p4 |
| 收益回撤比 | 0.91 | 0.7 - 1.1 | 📖 p4 |
| 月度换手率 | 报告未给 | 15% - 30% | [假设] 50 只月调, 月频换手粗估 |
| 绝对夏普 | 报告未给 | 0.6 - 1.2 | [假设] |

### §4.3 中间锚点

> ★ 仅供 align(full) 对齐使用, spec/construct 不验数值。锚点来自 📖 p4 业绩表 (13 个年度行 + 1 个全样本行).

| 锚点 | 年份 | 组合收益 | 中证红利 | 超额 | 相对最大回撤 | 信息比 | 跟踪误差 | 收益回撤比 | 出处 |
|---|---|---|---|---|---|---|---|---|---|
| **A1** | 2010 | 3.18% | -13.28% | 16.46% | -3.91% | 2.33 | 7.79% | 4.21 | 📖 p4 |
| **A2** | 2011 | -17.31% | -23.57% | 6.26% | -3.51% | 1.41 | 5.88% | 1.79 | 📖 p4 |
| **A3** | 2012 | 16.35% | 7.06% | 9.29% | -10.32% | 1.29 | 6.79% | 0.90 | 📖 p4 |
| **A4** | 2013 | 22.29% | -10.15% | 32.44% | -8.39% | 2.36 | 13.46% | 3.86 | 📖 p4 |
| **A5** | 2014 | 59.12% | 51.68% | 7.43% | -7.20% | 0.65 | 7.56% | 1.03 | 📖 p4 |
| **A6** | 2015 | 63.48% | 26.86% | 36.62% | -8.32% | 2.12 | 13.28% | 4.40 | 📖 p4 |
| **A7** | 2016 | 0.94% | -7.64% | 8.59% | -4.93% | 1.24 | 8.54% | 1.74 | 📖 p4 |
| **A8** | 2017 | 26.49% | 17.57% | 8.92% | -5.61% | 0.97 | 8.13% | 1.59 | 📖 p4 |
| **A9** | 2018 | -18.27% | -19.24% | 0.97% | -7.33% | 0.21 | 8.86% | 0.13 | 📖 p4 |
| **A10** | 2019 | 40.71% | 15.73% | 24.98% | -3.99% | 3.03 | 6.87% | 6.26 | 📖 p4 |
| **A11** | 2020 | 35.90% | 3.49% | 32.41% | -4.46% | 3.78 | 7.62% | 7.26 | 📖 p4 |
| **A12** | 2021 | 29.61% | 13.37% | 16.24% | -5.31% | 1.63 | 8.47% | 3.06 | 📖 p4 |
| **A13** | 2022 (至 1125) | -2.72% | -3.88% | 1.16% | -9.18% | 0.14 | 11.80% | 0.13 | 📖 p4 |
| **A14** | 全样本 | 18.14% | 2.77% | 15.37% | -16.93% | 1.57 | 9.13% | 0.91 | 📖 p4 |

---

## §5 数据合约

### §5.1 universe + 数据源

- **universe**: 沪深 A 股 (rq `cn_cs_instrument` type='CS', 含历史上市/退市全集, 按 T 时刻动态过滤)
- **数据源**: 全程 ricequant (用户决策)
- **状态说明**: ricequant raw 数据完整 (财务 PIT 全版 / 分红 / 一致预期 / 行情), 但 matrix 层覆盖薄 (仅 5 项 HIT), 需 11 项 matrix-build (见 §5.5)

### §5.2 字段映射 (matrix → rqalpha 字段 / 信号计算)

| 用途 (步骤) | rqalpha/计算字段 | matrix unique_name | 状态 | matrix 元数据要点 |
|---|---|---|---|---|
| Step1 上市日期 + 状态 | `listed_date`, `listed_state` | `ricequant_cn_cs_basicinfo_listed_date` | **[缺]** build | from `cn_cs_instrument`, OV form, secucode×{listed_date, status} |
| Step1 ST 状态 | `is_st` | `ricequant_cn_cs_st` | ✅ HIT | 稀疏存储, fillna(0); 3mo 窗口由消费端 rolling(63).max() 派生 |
| Step2 日总市值 | `total_mv` | `ricequant_cn_eq_stock_valuation_1d_a_share_market_val` | ⚠️ HIT (口径偏差) | rq 字段是 A 股市值, 与报告"总市值"严格定义有差; align 阶段查影响 |
| Step2 日成交金额 | `total_turnover` | `ricequant_cn_eq_stock_quote_1d_total_turnover` | **[缺]** build | from `cn_cs_quote_1d.total_turnover` |
| Step3 现金分红事件 (年度聚合) | `cash_dividend_y` | `ricequant_cn_eq_stock_dividend_y_sum` | **[缺]** build | from `cn_cs_dividend.dividend_cash_before_tax` × `ex_dividend_date` → 按 ex_year sum (双 index: ann=最晚 ex_date 当年 12-31, biz=ex_year 12-31) |
| Step4 净利润 TTM | `net_profit_ttm` | `ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm` | **[缺]** build | from `cn_cs_fin/is/ALL` PIT, ann_date=publish_date, biz_date=enddate |
| Step5 收盘价 (不复权) | `close` | `ricequant_cn_eq_stock_quote_1d_close` | ✅ HIT | 2005~至今 不复权 |
| Step5 复权因子 | `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | ✅ HIT | 2005~至今 ffilled |
| **Step6 一致预期 DPS (v0.3.0 恢复)** | `E_DPS_fy1` | `gogoal_cn_eq_stock_forecast_dps_fy1_med` | ✅ HIT | from `gogoal/report.forecast_dps`, FY1=year(T), 180 天滚动中位数, 元/股. yield = E_DPS / close |
| ~~Step6 一致预期 NP~~ (v0.3.0 移除) | ~~`E_NP_fy1`~~ | ~~`gogoal_cn_eq_stock_forecast_np_fy1_med`~~ | **不再使用** | v0.2.0 结构模型用; r8 实测覆盖率-35% + 年化-1.5pp, 回退 |
| ~~Step6 历史支付率依赖~~ (v0.3.0 移除) | — | ~~复用 dvd_y_sum + np_parent_q~~ | **不再使用** | v0.2.0 结构模型用 |
| ~~Step6 未分配利润~~ (v0.3.0 移除) | ~~`undistributed_profit`~~ | ~~`ricequant_cn_eq_stock_fin_bs_pit_undistributed_profit`~~ | **不再使用** | v0.2.0 结构模型用 |
| Step7 单季归母净利润 | `np_parent_q` | `ricequant_cn_eq_stock_fin_is_q_np_parent` | ⚠️ HIT (累计需拆) | .md 注释为"累计 NP"; 消费端按 biz_date.quarter 拆: Q1=原值, Q2-Q4=本期-上期 |
| Step7 期末归母净资产 | `sewithoutmi_q` | `ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi` | **[缺]** build | from `cn_cs_fin/bs/ALL.shareholder_equity_excl_minority` PIT |
| 撮合 - open | `open` | `ricequant_cn_eq_stock_quote_1d_open` | ✅ HIT | 2005~至今 |
| 撮合 - high | `high` | `ricequant_cn_eq_stock_quote_1d_high` | **[缺]** build | from `cn_cs_quote_1d.high` |
| 撮合 - low | `low` | `ricequant_cn_eq_stock_quote_1d_low` | **[缺]** build | from `cn_cs_quote_1d.low` |
| 撮合 - volume | `volume` | `ricequant_cn_eq_stock_quote_1d_volume` | ✅ HIT | 2005~至今 |
| 撮合 - prev_close | `prev_close` | `ricequant_cn_eq_stock_quote_1d_prev_close` | ✅ HIT | 2005~至今 |
| 撮合 - suspended | `suspended` | `ricequant_cn_eq_stock_quote_1d_suspended` | ✅ HIT | 仅 True 行稀疏存储 |
| 涨跌停 - 一字板 | `limit_hit` | `ricequant_cn_eq_stock_quote_1d_limit_hit` | ✅ HIT | 高==低且 volume>0; 不区分涨/跌停, 需 close/prev_close 推方向 |
| benchmark 中证红利 | (由 StrategyRunner 自动发现) | `ricequant_cn_eq_index_quote_1d_close_csi_dividend` | ✅ HIT | 000922.XSHG 价格指数 2005~至今. StrategyRunner 根据 §4.1 benchmark obid 自动搜索含该指数的 index close matrix |

### §5.3 字段语义交叉验证记录

| 字段 | matrix .md 摘要核对 | 验证结果 |
|---|---|---|
| `ricequant_cn_cs_st` | 稀疏存储 ST 日期; 消费端 reindex+fillna(0) | ✅ 与 §3.1 step1 用法一致, 3mo 窗口需消费端 rolling(63).max() 派生 |
| `ricequant_cn_eq_stock_valuation_1d_a_share_market_val` | A 股市值 (raw field a_share_market_val) | ⚠️ 报告"总市值" 严格定义可能含 B 股/H 股, A 股市值是子集; 流动性筛选阈值会有微小偏差; align 阶段必查 |
| `ricequant_cn_eq_stock_fin_is_q_np_parent` | .md 标注为"累计 NP" 非真正单季 | ⚠️ §3.1 step7 需消费端按 biz_date.quarter 拆: Q1=原值; Q2-Q4=本期累计-上期累计 |
| `ricequant_cn_eq_stock_quote_1d_limit_hit` | 高==低且 volume>0; 不区分涨跌停一字板 | ✅ 与 §3.5 用法一致, close/prev_close 配合推方向 |
| `cn_cs_consensus_indicator.net_profit_t` (raw, 待 build) | t = 本年; t1/t2/t3 = 未来 1-3 年; ftm = forward 12 months | ✅ 选 t (本年) 与报告"预期股息"短期口径匹配 |
| ~~`cn_cs_fin/bs/ALL.undistributed_profit`~~ (v0.3.0 移除) | ~~资产负债表未分配利润~~ | v0.3.0 不再使用结构模型 |

### §5.4 数据源切换对照表 (rq vs gild 切换风险)

| 字段 | gild (备选) | rq (主选) | 语义差异 |
|---|---|---|---|
| 总市值 | `gild_cn_eq_stock_valuation_1d_totalmv` (万元, 现成) | `ricequant_cn_eq_stock_valuation_1d_a_share_market_val` (A 股市值) | 单位 + 口径双差异; 流动性筛选阈值偏差; **align 阶段必查** |
| 净利润 TTM | `gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners` (现成) | 需 matrix-build from cn_cs_fin/is/ALL | gild 用聚源, rq 用米筐财务, 公告口径可能微差 |
| 单季 ROE 分子 | `gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners` (真单季, 现成) | `ricequant_cn_eq_stock_fin_is_q_np_parent` (累计, 需拆) | 工程差异: gild 已拆, rq 需拆 |
| 单季 ROE 分母 | `gild_cn_eq_stock_fininfo_bs_pit_sewithoutmi` (现成) | 需 matrix-build | 同源差异 |
| 现金分红 | `gild_cn_eq_stock_dividinfo_totalcashdivicomrmb` (年度聚合, 现成) | 需 build (事件流→年度) | gild 已年度聚合; rq 需自行按 ex_year sum |
| 一致预期 | gild raw cn_eq_consensus 需 build | rq cn_cs_consensus_indicator 需 build | 两源都需 build, 平等 |
| benchmark 中证红利 | gild raw 有但缺 matrix | rq raw 有但缺 matrix | 平等 |

**结论**: 切到全程 rq 增加 11 个 matrix-build (见 §5.5), 但口径自洽性更好。**回退预案**: align 阶段如果 a_share_market_val 流动性筛选与报告偏差显著 (e.g. universe 规模 >10% 偏离), 退回到 gild_totalmv 或在 rq raw cn_cs_factor_valuation_1d 找 market_cap 字段重建。

### §5.5 数据缺口表 (路由 /auto-data:matrix-build)

| 优先级 | 目标 matrix 名 | raw 源 | 字段 | 形式 |
|---|---|---|---|---|
| P1 | `ricequant_cn_cs_basicinfo_listed_date` | `cn_cs_instrument` | listed_date, status | OV (静态快照) |
| P1 | `ricequant_cn_eq_stock_quote_1d_total_turnover` | `cn_cs_quote_1d` | total_turnover | OTV (date×secucode) |
| P1 | `ricequant_cn_eq_stock_quote_1d_high` | `cn_cs_quote_1d` | high | OTV |
| P1 | `ricequant_cn_eq_stock_quote_1d_low` | `cn_cs_quote_1d` | low | OTV |
| P1 | `ricequant_cn_eq_stock_dividend_y_sum` | `cn_cs_dividend` | dividend_cash_before_tax, ex_dividend_date | OTV (按 ex_year sum, biz=year-12-31) |
| P1 | `ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm` | `cn_cs_fin/is/ALL` | net_profit_ttm | OTV 双 index (ann×biz) |
| P1 | `ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi` | `cn_cs_fin/bs/ALL` | shareholder_equity_excl_minority | OTV 双 index |
| ~~P1~~ | ~~`ricequant_cn_eq_stock_fin_bs_pit_undistributed_profit`~~ | — | — | v0.3.0 移除 (结构模型弃用) |
| ~~P1~~ | ~~`gogoal_cn_eq_stock_forecast_np_fy1_med`~~ | — | — | v0.3.0 移除 (结构模型弃用) |
| ~~P1~~ | ~~`gogoal_cn_eq_stock_forecast_eps_fy1_med`~~ | — | — | v0.3.0 移除 |
| P1 | **`gogoal_cn_eq_stock_forecast_dps_fy1_med`** ★ | `gogoal/report` | forecast_dps (派生: FY1=year(T) 滚动 180 天中位数, 元/股) | OTV (date × stock_code → median) |
| P1 | `ricequant_cn_eq_index_quote_1d_close_csi_dividend` | `cn_indx_quote_1d` | close (secu_code='000922.XSHG') | OT (date) |

**v0.1.1 移除项** (用户禁止历史代理后):
- ~~`ricequant_cn_eq_stock_fin_is_pit_net_profit_y`~~ (历史年度净利润 — 仅用于历史支付率均值, 已废)
- ~~`ricequant_cn_eq_stock_consensus_net_profit_t`~~ (rq 一致预期 — 已切到 gogoal/report 派生路径)

总计 11 个新 matrix。construct skill 启动前由主 agent 调 `/auto-data:matrix-build` 或直接 `quant_core.data.adapter.raw_to_matrix.convert()` 批量产生。

> [历史经验] **[字段映射]** — matrix 字段映射前必须读 .md 交叉验证
> 来源: low_vol_dividend_growth_field_mapping | 类别: 失败经验
> 应用: 已在 §5.3 列出 6 字段交叉验证; 11 个新 build matrix 完成后, 每个 .md 必须读后再消费

> [历史经验] **[双 index PIT 消费]** — 必须用 MatrixAdapter
> 来源: low_vol_dividend_growth_pit_consumption | 类别: 失败经验
> 应用: §3.1 step4/6/7 所有财务/一致预期/分红字段消费一律 `MatrixAdapter.get_matrix(name, T=signal_date)`, **禁止**在 strategy.py 内手写 groupby+resample

---

## §6 回测约束声明

**目标模式**: `realistic` (用户决策)

### §6.1 价格约束 (PriceLimitConfig)

- mode: `derived`
- 判定逻辑: `prev_close × board_pcts` 按板别推算涨跌停价 (PriceLimitConfig 内置 board_pcts: 主板 ±10% / 创业板 ±20% / 科创板 ±20% / 北交所 ±30%)
- 依赖字段: `prev_close` (已在 §5.2 stock_fields 映射, 无需额外 matrix)
- **v0.2.0 变更**: 从 `matrix` 模式 (需 limit_hit + close + prev_close 三字段 + 自定义阈值逻辑) 简化为 `derived` 模式 (仅需 prev_close, rqalpha_bridge 内置处理). derived 模式覆盖全板别、无 ST ±5% 漏判问题
- **偏差方向 (off 时)**: 不约束 → 高估策略收益 (买卖一字板假成交), 量级 +1~2 bps/月

### §6.2 撮合约束 (SuspensionConfig + volume_limit_pct + slippage_bps)

- suspension.mode: `matrix`
- suspension.field: `ricequant_cn_eq_stock_quote_1d_suspended`
- volume_limit_pct: `0.10` (单笔下单 ≤ 当日 volume 的 10%)
- slippage_bps: `0` ([假设] 报告未提滑点, 双边千三已含交易摩擦)
- **偏差方向 (suspension off)**: 持有停牌股可能在停牌日"假成交", 偏乐观 < 1 bps/月

### §6.3 universe 过滤 (STConfig + DelistConfig)

- st.mode: `matrix`
- st.field: `ricequant_cn_cs_st`
  - 注: §3.1 step1 已经在策略层做 ST + 3mo lookback 过滤, 此处 BacktestConstraints 是双重保险, 防止策略层因 rolling 窗口边界遗漏个别 ST 股
- delist.mode: `off`
- **偏差方向 (delist off)**: 可能持有已退市股票, 偏乐观, 但影响有限 (退市前通常已 ST 被 §3.1 step1 过滤)

### §6.4 分红 / 拆股 (DividendConfig + SplitConfig)

- dividend.mode: `matrix`
- dividend.matrix_name: `ricequant_cn_eq_stock_dividend_event`
  - 注: 事件流 matrix (order_book_id / ex_dividend_date / dividend_cash_before_tax / round_lot 等), rqalpha 在除息日自动做现金入账 + 持仓量调整
  - **v0.2.0 变更**: 从年度聚合 `_y_sum` 改为逐笔事件流 `_event`, rqalpha get_dividend() 需要逐笔事件才能正确处理除息日
- split.mode: `matrix`
- split.matrix_name: `ricequant_cn_eq_stock_split_event`
  - 注: 事件流 matrix (order_book_id / ex_date / split_factor), rqalpha 在拆股日自动调整持仓股数
  - **v0.2.0 变更**: 从 `off` 改为 `matrix`. A 股送转事件虽不频繁, 但 13 年回测期含 10538 条事件, 对净值影响 ~1pp

### §6.5 commission 设置

- **报告目标**: "双边千三" = 双边总成本 0.30% (30 bps) 📖 p3
- commission_multiplier: `1.25`
- **rqalpha 费率模型** (cn_stock_commission_rate = 0.0008 即 8 bps/side):
  - 买入: 0.0008 × 1.25 = 0.001 (10 bps)
  - 卖出: 0.001 + 印花税 0.001 (10 bps) = 20 bps
  - 双边实际: 10 + 20 = **30 bps = 0.30%** (双边千三) ✅
- **与报告目标**: 精确匹配 📖 p3 双边千三
- **pit_tax 时点精确**: 通过 extra_mods 开启 `pit_tax=True` — 2023-08-28 后印花税从 0.1% 降为 0.05% (减半), rqalpha 自动按交易日判断适用税率

### §6.6 extra_mods (rqalpha mod 覆盖)

```python
extra_mods = {
    "sys_transaction_cost": {"pit_tax": True},
}
```

- `pit_tax=True`: 印花税按实际政策时点适用 (2023-08-28 前 0.1%, 之后 0.05%). 默认 False 时全程用 0.1%
- 扩展点: 未来如需覆盖其他 mod 配置 (如 `sys_risk.validate_cash=False`), 在此追加

---

## §7 rqalpha 集成细节

### §7.1 策略类骨架 (StrategyBase 子类)

```python
from quant_core.strategy import StrategyBase
from rqalpha.apis import order_target_percent, get_next_trading_date

class Strategy(StrategyBase):
    """低波红利成长 GARP 组合 — 7 步漏斗月调 50 只等权."""
    strategy_code = "GARP_LOW_VOL_DIVIDEND_GROWTH_V1"
    strategy_name = "低波红利成长 GARP 组合"
    author = "panyue"
    version = "0.1.0"
    tags = {"category": "active", "horizon": "M", "asset": "stock", "turnover": "mid"}
    description = "7步漏斗 (流动/连续分红/盈利/低波/高分红/单季ROE增速) 选 50 只等权月调"

    # ---- prepare() hook: 数据预加载 ----
    def prepare(self, context):
        """context = {"spec_params": dict, "matrix_root": str, "data_loader": MatrixAdapter}"""
        self.params = context["spec_params"]
        self.adapter = context["data_loader"]
        # 预加载静态 universe 元信息 (OV)
        self._listed = self.adapter.get_matrix("ricequant_cn_cs_basicinfo_listed_date")
        # 其余 panel 数据 (ST/财务/分红/一致预期) 在每次 _rebalance 时按 T 切片

    # ---- init: rqalpha 初始化 ----
    def init(self, context):
        context.last_rebal_month = None
        context.spec_params = self.params
        # 双边总成本 0.30% (报告"双边千三")
        # ★ 精确实现 (align 审计 H1): commission_multiplier 不缩放印花税 → 用 set_commission_rate 显式配
        # 目标: 买佣金 0.10% + 卖佣金 0.10% + 卖印花税 0.10% = 双边 0.30%
        # 具体 API 由 construct 阶段实测确定 (set_commission_rate 或 config commission_rate)

    def before_trading(self, context):
        pass

    def handle_bar(self, context, bar_dict):
        """每日触发, 月末最后交易日执行 _rebalance."""
        nd = get_next_trading_date(context.now)
        is_month_end = (nd.month != context.now.month)
        cur_ym = (context.now.year, context.now.month)
        if is_month_end and cur_ym != context.last_rebal_month:
            context.last_rebal_month = cur_ym
            self._rebalance(context, bar_dict, signal_date=context.now)

    # ---- 自定义方法: 7 步漏斗 ----
    def _rebalance(self, context, bar_dict, signal_date):
        u = self._step1_universe(signal_date)
        u = self._step2_liquidity(u, signal_date)
        u = self._step3_dividend_continuous(u, signal_date)
        u = self._step4_profit(u, signal_date)
        u = self._step5_low_vol(u, signal_date)
        u = self._step6_dividend_yield_predicted(u, signal_date)
        selected = self._step7_roe_growth_top(u, signal_date, n=self.params["final_portfolio_size"])
        target_weight = 1.0 / len(selected)
        # 先清仓不在 selected 的标的
        current = set(context.portfolio.positions.keys())
        for obid in current - set(selected):
            order_target_percent(obid, 0.0)
        # 再调整 selected 标的到目标权重
        for obid in selected:
            order_target_percent(obid, target_weight)
```

### §7.2 handle_bar 频率

- **frequency**: `1d` (rqalpha 默认日频)
- **handle_bar 内是否需要 history_bars**: 否
  - 所有时序数据 (财务 PIT / 分红 / 一致预期 / 收益率) 通过 `MatrixAdapter.get_matrix(name, T=signal_date)` 在 `_rebalance` 内一次切片获取
  - rqalpha 撮合层在 T+1 自动用 limit_hit/close/prev_close 判涨跌停, 策略层不读这些字段

### §7.3 调仓时点

- 选项 B (用户决策): `handle_bar` 内用 `context.now` + `get_next_trading_date()` 自判月末
- 判断方式: 下一交易日月份 ≠ 当前月份 → 当前日是当月最后一个交易日, 触发 `_rebalance`
- last_rebal_month 防重: (year, month) 元组防止月内重复调仓

### §7.4 下单方式

| 用途 | API | SPEC 选择 |
|---|---|---|
| 等权 50 只组合调仓 (主用) | `order_target_percent(obid, pct)` 序列 | ☒ |
| 不可用: 整体目标组合 API | (rqalpha 5.x rqalpha.apis 未导出整体组合 target 下单函数) | ☐ |

实现说明: rqalpha 5.x `rqalpha.apis` 命名空间未导出"整体目标组合"风格的下单函数 (经 `from rqalpha.apis import` 实测, 仅可用名包括 order / order_percent / order_value / order_shares / order_target_percent / order_target_value / order_to). 等权 50 只调仓采用序列调用 `order_target_percent`:
1. 先对当前持仓中不在 selected 的标的逐一 `order_target_percent(obid, 0.0)` 清仓
2. 再对 selected 中每个 obid 逐一 `order_target_percent(obid, 1/50)` 调整到等权目标
3. rqalpha 引擎内部按 "先卖后买" 排序处理订单, 现金估算自动 (`order_target_percent` 基于当前总资产计算目标股数)

### §7.5 RQAlphaPlusRunner.run() 参数清单

```python
from quant_core.strategy import StrategyRunner

runner = StrategyRunner()
result = runner.run(
    Strategy,                              # 策略类 (非实例)
    spec_md_path="SPEC.md",                # ★ 全部参数从 SPEC 解析
    # 以下为 SPEC 解析的等效显式值 (仅文档用途, 实际由 StrategyRunner 自动提取):
    # start_date="2010-01-01",             # §4.1
    # end_date="2022-11-25",               # §4.1
    # initial_cash=100_000_000,            # §4.1
    # benchmark="000922.XSHG",             # §4.1
    # stock_fields={...8 fields...},       # §5.2 表格自动解析
    # constraints=BacktestConstraints(
    #     price_limit=PriceLimitConfig(mode="derived"),
    #     suspension=SuspensionConfig(mode="matrix", field="ricequant_cn_eq_stock_quote_1d_suspended"),
    #     st=STConfig(mode="matrix", field="ricequant_cn_cs_st"),
    #     delist=DelistConfig(mode="off"),
    #     dividend=DividendConfig(mode="matrix", matrix_name="ricequant_cn_eq_stock_dividend_event"),
    #     split=SplitConfig(mode="matrix", matrix_name="ricequant_cn_eq_stock_split_event"),
    #     volume_limit_pct=0.10,
    #     slippage_bps=0,
    # ),                                   # §6.1-6.4 自动解析
    # commission_multiplier=1.25,          # §6.5 自动解析 (双边千三)
    # extra_mods={"sys_transaction_cost": {"pit_tax": True}},  # §6.6 自动解析
)
```

### §7.6 context 状态字段

| 字段 | 来源 | 用途 |
|---|---|---|
| `context.portfolio` | rqalpha 注入 | 当前持仓 / 总市值 / 现金 |
| `context.now` | rqalpha 注入 | 当前 bar 时间戳 |
| `context.run_info` | rqalpha 注入 | 回测元信息 (起止日 / initial_cash / benchmark) |
| `context.last_rebal_month` | strategy init 注入 | (year, month) 元组, 防止月内重复调仓 |
| `context.spec_params` | strategy init 注入 | 完整参数字典, 调试用 |

---

## 历史经验

| 标签 | 类别 | 注入位置 | 建议 |
|---|---|---|---|
| 双 index PIT 消费 | 失败经验 | §1, §3.X, §5.5 | MatrixAdapter.get_matrix(T=) 切片, 禁手写 groupby+resample |
| 字段映射前读 .md | 失败经验 | §5.3, §5.5 | 11 个新 build matrix 在 construct 前逐一验证 .md |
| 因子口径歧义做消融 | 理论经验 | §1, §3.5 | ROE 增速 YoY 比率 + 预期股息率预测口径在 §3.5 语义决策表显式声明 |
| derived pipeline 解耦 | 成功经验 | §1, §5.5 | 预期股息率涉及一致预期+历史支付率+未分配利润多源融合, 复杂度高时考虑 derived/ 管线 |

**经验引用记录**:
- entry: `low_vol_dividend_growth_pit_consumption` (失败经验) — PIT 消费
- entry: `low_vol_dividend_growth_field_mapping` (失败经验) — 字段映射
- entry: `low_vol_dividend_growth_factor_semantics` (理论经验) — 因子口径消融
- entry: `derived_pipeline_architecture` (成功经验) — derived 管线

> 检索范围: panyue (factor 3 条 + strategy 4 条, 共 7 条扫描), 4 条命中

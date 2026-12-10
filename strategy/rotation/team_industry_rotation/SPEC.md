# SPEC - team_industry_rotation

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件".
>
> **★ StrategyBase 注册字段 (必填, 与 strategy.py Strategy 类一一对应)**:
> - **strategy_code**: `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1`
> - **strategy_name**: `TEAM行业轮动三策略复现`
> - **author**: `panyue`
> - **version**: `0.1.0`
> - **category**: `rotation`
> - **horizon**: `M`
> - **asset**: `sector`
> - **turnover**: `mid`
> - **description**: `复现天风TEAM行业轮动报告中的三条行业轮动策略`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
>
> **★ SPEC 独有字段 (StrategyBase 无)**:
> - **来源类型**: `research_replication`
> - **来源报告**: `TEAM行业轮动策略：四主体行为解构与信号合成 (天风证券)`
> - **文献ID**: manual_20260602_c8a3bf
> - **策略族**: `team_industry_rotation`
> - **研究类型**: `reproduction`

## 1 来源

- **报告标题**: TEAM行业轮动策略：四主体行为解构与信号合成
- **中文名**: TEAM行业轮动三策略复现
- **文献ID**: manual_20260602_c8a3bf
- **作者/机构**: 天风证券金融工程, 林志朋, 张国安
- **地址**: `.data/literature/docs/manual/TEAM行业轮动策略_四主体行为解构与信号合成_【天风金工_张国安】.pdf`
- **复现范围**: 本研究同时复现报告中三条可交易规则明确的策略, 见 SPEC.8.
- **暂停推进**: 否
- **暂停原因**: -
- **是否废弃**: 否
- **废弃原因**: -

### 1.1 关键摘录与页码

- 4 页（§趋势指标）: 趋势定义为行业过去 12 个月相对行业等权基准的 52 周线性加权信息比率. 📖 p4
- 6 页（§拥挤度指标）: 拥挤度由行业换手率比率、波动率比率、beta 比率三项滚动 Z-score 等权合成. 📖 p6
- 10 页（§财报景气度）: 财报景气度由单季度 ROE、净利润增速、营收增速的环比边际变化等权合成. 📖 p10
- 11 页（§策略一）: "强趋势+低拥挤-低财报景气"月末调仓, 先取趋势与拥挤综合前 5, 再剔除财报景气最差 5 个行业. 📖 p11
- 14 页（§分析师景气扩散）: 分析师扩散指数为覆盖该行业前 80% 研究机构中, 认为行业相对 ROE 增速环比上调的机构占比; 加权公式为 `pros_index_weight = Σ(signal_i * weight_i) / Σ(weight_i)`, `weight_i` 由机构覆盖比例和预测准确性构成; 分析师预测先按 FY1/FY2 与已披露季报比例计算 FTTM, 再用整体法计算板块 ROE/净利增速并相对大盘比较. 📖 p14
- 15 页（§综合景气度）: 综合景气度 = 20% 分析师景气指数 + 20% 分析师景气指数 Z-score + 30% 分析师预期 ROE_FTTM Z-score + 30% 财报景气度. 📖 p15
- 16 页（§策略二）: "高景气+强趋势-高拥挤"月末先留综合景气度前 60%, 再取趋势前 10, 剔除拥挤度最高 30%, 不足 6 个从非拥挤行业按趋势补齐. 📖 p16
- 20 页（§策略三映射）: 基金因子到行业因子路径为基金得分、基金调仓方向和行业聚合的 `mean(delta_w * fund_score)`. 📖 p20-p22
- 25 页（§策略三组合）: T(跨期领先效应)行业因子按季度调仓, 每期持有 3 个行业. 📖 p25

## 2 策略逻辑

TEAM 框架把行业轮动信号拆为四类主体行为: Trading(市场交易), Enterprise(企业财报), Analyst(分析师预期), Manager(机构资金). 三条策略不是互斥策略, 而是报告从基础指标到增量信息的递进验证:

1. `TEAM_TREND_CROWD_FUNDAMENTAL_V1`: 用趋势进攻、拥挤度防御、财报景气排雷, 检验量价 + 基本面组合是否能降低单因子失效风险. 📖 p11
2. `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1`: 用分析师 + 财报合成的综合景气度定方向, 趋势抓时机, 拥挤度控风险, 是报告中交易规则最完整的主策略. 📖 p16
3. `TEAM_FUND_LEADING_INDUSTRY_V1`: 把基金因子映射成行业资金面景气度, 检验优秀基金经理调仓共识是否能转化为行业轮动 alpha. 📖 p20-p25

经济低效来源:
- 行业趋势来自市场共识扩散和机构调仓的惯性; 失效条件是急速反转或趋势拥挤化. 📖 p4-p8
- 财报和分析师景气度来自基本面与盈利预期的边际变化; 失效条件是预期过度一致或财报披露滞后. 📖 p10-p16
- 基金因子映射来自优秀基金经理调仓行为的信息含量; 失效条件是披露延迟、基金因子失效或资金行为被市场提前定价. 📖 p20-p26

## 3 参数词汇表

| 参数 | 单位 | 含义 | 值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `trend_lookback_weeks` | 周 | 趋势 Weighted IR 回看窗口 | 52 | >0 | 📖 p4 |
| `trend_weight_scheme` | - | 趋势收益时间权重 | 线性递增 1..52 | 近期权重更高 | 📖 p4 |
| `crowd_lookback_months` | 月 | 换手率/波动率/beta 原始指标回看 | 3 | >0 | 📖 p6 |
| `crowd_zscore_years` | 年 | 拥挤度比率时序标准化窗口 | 6 | >0 | 📖 p6 |
| `financial_components` | 个 | 财报景气度组成 | ROE, 净利润增速, 营收增速 | 等权 | 📖 p10 |
| `financial_marginal_window_weeks` | 周 | 财报景气边际变化窗口 | 4 | >0 | 📖 p10 |
| `financial_ema_span` | 期 | 财报三项基础指标 EMA 平滑 span | 15 | construct 阶段用 p36 最新中间指标截面排名锚点搜索确定; 不用策略终态绩效拟合 | 📖 p10 原文只写 EMA + 用户授权 |
| `analyst_prosperity_weight` | 权重 | 分析师景气指数权重 | 0.20 | 0-1 | 📖 p15 |
| `analyst_prosperity_z_weight` | 权重 | 分析师景气指数 Z-score 权重 | 0.20 | 0-1 | 📖 p15 |
| `analyst_roe_fttm_z_weight` | 权重 | 分析师预期 ROE_FTTM Z-score 权重 | 0.30 | 0-1 | 📖 p15 |
| `financial_prosperity_weight` | 权重 | 财报景气度权重 | 0.30 | 0-1 | 📖 p15 |
| `analyst_diffusion_weight_method` | - | 分析师扩散指数机构加权方法 | `pros_index_weight = Σ(signal_i * weight_i) / Σ(weight_i)`; `weight_i` 由覆盖比例与预测准确性构成 | GoGoal p14 base 已补齐 FTTM/相对变化/weight_i 映射; MA 窗口在 construct 搜索 | 📖 p14 |
| `signal_i` | 0/1 | 单机构是否上调行业相对盈利预测的扩散信号 | `excess_roe_w` 月环比上调为 1, 否则 0 | 需按 p14 相对大盘 ROE 变化构造 | 📖 p14 |
| `weight_i` | 权重 | 单机构扩散信号权重 | 机构覆盖比例 × 预测准确性映射 | 原文只说明两类来源, 未披露组合细节 | 📖 p14 |
| `analyst_ma_window` | 期 | 分析师上调信号去噪 MA 窗口 | 7 | construct 阶段用 p36 最新中间指标截面排名锚点搜索确定; 不用策略终态绩效拟合 | 📖 p14 原文只写 MA + 用户授权 |
| `analyst_roe_fttm_method` | - | 分析师 ROE_FTTM 预测构造 | `roe_w = Σ(fttm_last6_weight) / Σ(equity)`; `excess_roe_w = roe_w / roe_w_market`; 月环比变化生成信号 | 需用 RiceQuant actual equity/TTM + GoGoal FY1/FY2 底层预测修管线 | 📖 p14-p15 |
| `analyst_roe_w` | 百分比 | 分析师整体法 ROE_FTTM 中间项 | `roe_w = Σ(FTTM预测净利润) / Σ(equity)` | 已按 p14 修复为 GoGoal FY1/FY2 预测净利润 + RiceQuant PIT 权益口径 | 📖 p14 + GoGoal/RiceQuant 字典 |
| `smoothing_search_objective` | - | 未披露 MA/EMA 参数搜索目标 | p36 最新中间指标截面排名(0-28)的平均绝对误差 | 禁止用年化收益、Sharpe、回撤等终态绩效定参; 当前最优组合为 EMA15 + MA7 | [假设][用户授权] 2026-06-03 |
| `strategy1_initial_top_n` | 行业数 | 策略一先取强趋势低拥挤行业数量 | 5 | >0 | 📖 p11 |
| `strategy1_financial_drop_n` | 行业数 | 策略一剔除财报景气度最差行业数量 | 5 | >0 | 📖 p11 |
| `strategy2_prosperity_pct` | 百分比 | 策略二保留综合景气度前百分比 | 60% | 0-100% | 📖 p16 |
| `strategy2_trend_top_n` | 行业数 | 策略二景气池内取趋势最强行业数 | 10 | >0 | 📖 p16 |
| `strategy2_crowd_drop_pct` | 百分比 | 策略二剔除拥挤度最高百分比 | 30% | 0-100% | 📖 p16 |
| `strategy2_min_hold_n` | 行业数 | 策略二最低持仓行业数 | 6 | >0 | 📖 p16 |
| `strategy3_hold_n` | 行业数 | 策略三持有行业数 | 3 | >0 | 📖 p25 |
| `fund_change_threshold` | 百分比 | 基金调仓记录过滤阈值 | abs(边际变化) >= 5% | >0 | 📖 p20 |
| `fund_factor_smoothing` | 期 | 跨期领先效应 MA 平滑 | MA3 | >0 | 📖 p21 |
| `active_equity_fund_pool` | - | 公募主动权益基金池 | Wind A 方案: `f_info_type=契约型开放式`, `is_indexfund!=1`, `f_info_isinitial=1`, 且满足 `f_info_firstinvesttype=股票型` 或 `f_info_firstinveststyle=灵活配置型` 或基金文本字段包含“偏股”; 文本字段含全称/简称/业绩基准/投资范围/投资目标/投资策略/风险收益等 | 以 Wind 初始份额标记剔除重复份额; 不自行扩展到 Wind `混合型` 大类; Gild `maincode` 口径仅作历史参考 | 用户确认 A 方案 2026-06-04 + 📖 p21 “公募主动权益基金” |
| `rebal_period_monthly` | - | 策略一/二调仓周期 | 月末, 次月初生效 | 低频 | 📖 p11, p16 |
| `rebal_period_quarterly` | - | 策略三调仓周期 | 基金季报更新后季度调仓 | 披露日后 | 📖 p21, p25 |
| `start_date` | 日期 | 策略一/二回测起点 | 2012-03-01 | 报告锚点 | 📖 p11, p16 |
| `fund_start_date` | 日期 | 策略三回测起点 | 2013-01-01 | 报告锚点 | 📖 p26 |
| `end_date` | 日期 | 回测终点 | 2026-05-22 | 报告锚点 | 📖 p11, p16 |
| `benchmark` | - | 行业等权基准 / 报告基准 | 行业等权基准 | 需构建 | 📖 p4-p16 |
| `industry_universe` | - | 行业范围 | 中信一级行业 | standard=37 | 📖 p5-p16 |
| `execution_proxy` | - | 行业交易载体 | Gild 中信一级行业指数虚拟资产 `CI005001`-`CI005030` | 用行业指数收益复现报告, 不用 ETF / 成分股篮子替代 | 📖 p11, p16 + 用户确认 |
| `commission_multiplier` | 倍 | rqalpha 佣金乘数 | 1.0 | 原文未声明成本 | [假设] 报告未给交易成本 |
| `slippage_bps` | bps | 滑点 | 0 | 原文未声明成本 | [假设] 报告未给交易成本 |
| `trend_score` | 分数 | 行业趋势信号 | weighted IR | 越高越看多 | 📖 p4 |
| `crowd_score` | 分数 | 行业拥挤度信号 | 三项 Z-score 等权 | 越高风险越高 | 📖 p6 |
| `two_dim_score` | 分数 | 趋势 + 拥挤二维组合 | 1.01 * trend_rank + 1.00 * (-crowd_rank) | 越高越看多 | 📖 p8 |
| `financial_prosperity` | 分数 | 财报景气度 | ROE/净利润/营收三项边际变化等权 | 越高越看多 | 📖 p10 |
| `analyst_prosperity_index` | 分数 | 分析师景气扩散指数 | 机构上调占比加权 | 越高越看多 | 📖 p14-p15 |
| `analyst_prosperity_z` | 分数 | 分析师景气扩散指数 Z-score | 过去一年滚动 Z-score | 越高越看多 | 📖 p15 |
| `analyst_roe_fttm_z` | 分数 | 分析师预期 ROE_FTTM Z-score | 过去一年滚动 Z-score | 越高越看多 | 📖 p15 |
| `composite_prosperity` | 分数 | 综合景气度 | 0.20/0.20/0.30/0.30 加权 | 越高越看多 | 📖 p15 |
| `fund_factor` | 分数 | 基金经理 / 基金跨期领先效应因子 | T 因子 | 越高越优秀 | 📖 p21 |
| `delta_weight` | 百分比 | 基金重仓股持仓权重边际变化 | 本期 - 上期 | abs >= 5% 才参与 | 📖 p20 |
| `delta_w` | 方向 | 基金调仓方向 | 加仓 +1, 减仓 -1 | 只保留显著调仓 | 📖 p20 |
| `fund_leading_industry_score` | 分数 | 基金因子映射后的行业信号 | mean(delta_w * fund_factor) | 越高越看多 | 📖 p20-p25 |

### 3.7 数据矩阵标识

本节仅用于 SPEC.4/SPEC.5 机器校验, 不代表新增策略参数.


> ⚠ **上游 matrix 已删除 (2026-09-18)**: `wind_cn_eq_stock_valinfo_1d_s_dq_mv`, `wind_cn_fund_portfolio_quarterly_t_leading_score`, `wind_cn_fund_stock_portfolio_ootv_long`
> 这些 matrix 原本建自上一代 wind raw (`wind_legacy`), 那份 raw 已退役删除, matrix 类与产物
> 一并移除。**需要这些数据就基于新的 wind 原表镜像 (`.data/raw/wind/`, 90 张表) 重建 matrix**
> —— 不要直接复用旧名字, 旧口径的列轴本身是错的 (旧 raw 在导出时做过 WHERE 裁剪)。
> 重建方法见 `matrix/README.md` 与 `agent/skills/data/wind/SKILL.md`。
| matrix unique_name | 角色 | 当前状态 |
|---|---|---|
| `ricequant_cn_eq_stock_turnover_1d_month` | 股票近月换手率 | HIT |
| `ricequant_cn_eq_stock_quote_1d_close` | 股票日收盘价, 用于个股 3 个月波动率与 beta | HIT |
| `gild_cn_eq_stock_industry_zx1_firstindustrycode` | 中信一级行业归属 | HIT |
| `gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode` | 中信行业指数代码 ↔ 行业归属编号映射 | HIT |
| `gild_cn_eq_index_quote_1d_open_price` | Gild 指数 open | HIT |
| `gild_cn_eq_index_quote_1d_high_price` | Gild 指数 high | HIT |
| `gild_cn_eq_index_quote_1d_low_price` | Gild 指数 low | HIT |
| `gild_cn_eq_index_quote_1d_close_price` | Gild 指数 close | HIT |
| `gild_cn_eq_index_quote_1d_prev_close` | Gild 指数 prev_close | HIT |
| `gild_cn_eq_index_quote_1d_turnover_volume` | Gild 指数成交量 | HIT |
| `gild_cn_eq_index_quote_1d_turnover_value` | Gild 指数成交额 | HIT |
| `gild_cn_eq_index_quote_1d_change_pct` | Gild 指数涨跌幅 | HIT |
| `ricequant_cn_eq_industry_financial_monthly_roe_single_q` | 行业单季度 ROE 基础指标 | HIT/PARTIAL |
| `ricequant_cn_eq_industry_financial_monthly_net_profit_yoy_single_q` | 行业单季度净利润同比基础指标 | HIT/PARTIAL |
| `ricequant_cn_eq_industry_financial_monthly_revenue_yoy_single_q` | 行业单季度营收同比基础指标 | HIT/PARTIAL |
| `ricequant_cn_eq_industry_financial_monthly_n_count` | 行业财报样本数 | HIT |
| `gogoal_cn_eq_industry_analyst_monthly_diffusion_equal` | p14 分析师行业景气扩散 equal 基础指标 | HIT/P14_BASE |
| `gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted` | p14 分析师行业景气扩散 weighted base 候选指标 | HIT/P14_BASE |
| `gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted` | p14 分析师预期 ROE_FTTM weighted base 候选指标 | HIT/P14_BASE |
| `gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted_ma7` | p14 分析师行业景气扩散 weighted MA7 主指标 | HIT/P14_MA7 |
| `gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted_ma7` | p14 分析师预期 ROE_FTTM weighted MA7 同批次指标 | HIT/P14_MA7 |
| `gogoal_cn_eq_industry_analyst_monthly_np_change_fttm_weighted` | p14 分析师预期净利 FTTM 增速 weighted 中间指标 | HIT/P14_BASE |
| `gogoal_cn_eq_industry_analyst_monthly_excess_roe_change_weighted` | p14 分析师相对 ROE 月环比 weighted 中间指标 | HIT/P14_BASE |
| `gogoal_cn_eq_industry_analyst_monthly_excess_np_change_weighted` | p14 分析师相对净利增速月环比 weighted 中间指标 | HIT/P14_BASE |
| `gogoal_cn_eq_industry_analyst_monthly_organ_n_count` | 分析师扩散机构样本数 | HIT |
| `wind_cn_eq_stock_valinfo_1d_s_dq_mv` | Wind 股票估值市值字段, 用于 TEAM stock hotness 市值占比 | HIT/WIND |
| `wind_cn_fund_stock_portfolio_ootv_long` | Wind 公募基金股票持仓 OOTV 长表 | HIT/WIND |
| `wind_cn_fund_portfolio_quarterly_t_leading_score` | Wind 口径 T(跨期领先效应)基金分数 | HIT/WIND_A |
| `wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score` | Wind 口径 T 因子映射行业分数, 策略三主输入 | HIT/WIND_A |
| `gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio` | 主动权益基金显著调仓行业买入比例 | HIT/PARTIAL |
| `gild_cn_eq_industry_fund_portfolio_quarterly_n_count` | 主动权益基金显著调仓行业样本数 | HIT/PARTIAL |
| `gild_cn_fund_portfolio_quarterly_t_leading_score` | Gild 口径 T(跨期领先效应)基金分数 | LEGACY/REFERENCE |
| `gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score` | Gild 口径 T 因子映射行业分数 | LEGACY/REFERENCE |
| `gild_cn_fund_herding_all_buy_ratio` | 基金买入比例历史产物 | PARTIAL/SUSPECT |
| `gild_cn_fund_nav_1d_accumulatedunitnv` | 基金单位累计净值 | HIT |

## 4 信号定义+调仓

### 4.1 共同指标定义

#### 4.1.1 行业趋势 `trend_score`

1. 用 Gild 中信一级行业指数 `CI005001`-`CI005030` 的日收益构建周收益.
2. 对每个行业计算相对行业等权基准的周度超额收益.
3. 过去 52 周做线性加权均值, 权重从旧到新为 1..52.
4. 同一 52 周窗口计算超额收益标准差.
5. `trend_score = weighted_mean_excess_return / std_excess_return`.

代码方向声明:
- 趋势越高越看多; 排名 1 = `trend_score` 最大, pandas 实现用 `rank(ascending=False)`. 📖 p4
- 周度收益只用当周最后一个已发生交易日, 月末 T 计算不能包含 T+1 周收益.

#### 4.1.2 行业拥挤度 `crowd_score`

1. 提取中信一级行业成分股, 等权平均所有成分股过去 3 个月换手率、波动率、beta; 股票换手率用 `ricequant_cn_eq_stock_turnover_1d_month` 的月末截面, 股票波动率和 beta 用 `ricequant_cn_eq_stock_quote_1d_close` 计算 63 个交易日个股收益波动率与个股相对全 A 等权收益 beta, 三项均按 `gild_cn_eq_stock_industry_zx1_firstindustrycode` 的 PIT 行业归属聚合到行业.
2. 分别计算行业值 / 全行业平均值的比率.
3. 对每个行业的比率序列用过去 6 年滚动 Z-score 标准化.
4. `crowd_score = mean(turnover_ratio_z, volatility_ratio_z, beta_ratio_z)`.

代码方向声明:
- 拥挤度越高越偏风险; 多头筛选中使用 `-crowd_rank` 或剔除高拥挤行业. 📖 p6-p8
- beta 当前由 RiceQuant 个股收盘价估算个股相对全 A 等权收益的 63 日滚动 beta, 再按 PIT 行业归属等权聚合; Barra/Wind beta 仅作为 align 诊断候选, 不进入主策略.

#### 4.1.3 财报景气度 `financial_prosperity`

1. 对成分股最新可见单季度 ROE、净利润增速、营收增速做行业内 MAD 去极值.
2. 进行 EMA 时序平滑.
3. 计算 4 周边际变化.
4. 对行业截面标准化排名后, 三项等权合成为财报景气度.

代码方向声明:
- 财报景气度越高越看多; 策略一只将低财报景气作为排雷条件. 📖 p10-p11
- 当前已用 RiceQuant 财报 ALL、财务快报和业绩预告构建行业月末基础矩阵: `ricequant_cn_eq_industry_financial_monthly_roe_single_q`, `ricequant_cn_eq_industry_financial_monthly_net_profit_yoy_single_q`, `ricequant_cn_eq_industry_financial_monthly_revenue_yoy_single_q`, `ricequant_cn_eq_industry_financial_monthly_n_count`. 这些矩阵已完成单季度 + 快报/预告优先的股票层 PIT 事件聚合; 原文未披露的 EMA span 已在 construct 阶段按 p36 中间排名搜索确定为 15.

#### 4.1.4 综合景气度 `composite_prosperity`

`composite_prosperity = 0.20 * analyst_prosperity_index + 0.20 * analyst_prosperity_z + 0.30 * analyst_roe_fttm_z + 0.30 * financial_prosperity`

代码方向声明:
- 综合景气度越高越看多; 策略二保留 top 60%. 📖 p15-p16
- p14 原文公式: `pros_index_weight = Σ(signal_i * weight_i) / Σ(weight_i)`. `signal_i` 来自机构对行业相对盈利预测的月环比上调判断; `weight_i` 由机构重要性和预测准确性构成.
- p14 原文细节: 机构重要性为机构对板块覆盖比例; 预测准确性为分析师历史打败一致预期的程度; ROE 预测为 `roe_w = Σ(fttm_last6_weight) / Σ(equity)`, 相对大盘为 `excess_roe_w = roe_w / roe_w_market`, 再取 `excess_roe_w_t - excess_roe_w_{t-1}`.
- GoGoal 月末基础矩阵已按 p14 base 重构, 策略二主输入切到 MA7 后缀矩阵: `gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted_ma7` 使用 `pros_index_weight = Σ(signal_i * weight_i)/Σ(weight_i)`, `weight_i=coverage_ratio * star_rating_1ym/5`, ROE_FTTM 使用同批次 `gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted_ma7`; 原文未披露的 MA window 已在 construct 阶段按 p36 中间排名搜索确定为 7.

#### 4.1.5 基金映射行业因子 `fund_leading_industry_score`

1. 在基金季报更新时点计算基金因子 `fund_factor`, 分数越高代表基金越优秀.
2. 提取本期和上期基金重仓股持仓权重, 过滤 `abs(delta_weight) < fund_change_threshold`.
3. 将股票调仓记录映射到中信一级行业.
4. 加仓记 `delta_w = +1`, 减仓记 `delta_w = -1`.
5. 行业因子为该行业调仓记录的 `mean(delta_w * fund_factor)`.

代码方向声明:
- 行业因子越高越看多; 策略三季度调仓选 top 3 行业等权. 📖 p20-p25
- 基金季报数据必须用披露日后第一个交易日生效; 例如报告举例 2026Q1 采样时点为 2026-04-23. 📖 p21

#### 4.1.6 数据落点与当前缺口

行业指数行情与执行字段来自 `gild_cn_eq_index_quote_1d_open_price`, `gild_cn_eq_index_quote_1d_high_price`, `gild_cn_eq_index_quote_1d_low_price`, `gild_cn_eq_index_quote_1d_close_price`, `gild_cn_eq_index_quote_1d_prev_close`, `gild_cn_eq_index_quote_1d_turnover_volume`, `gild_cn_eq_index_quote_1d_turnover_value`, `gild_cn_eq_index_quote_1d_change_pct`.

行业指数代码与 Gild 股票行业编号的静态映射来自 `gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode`. 股票到行业归属来自 `gild_cn_eq_stock_industry_zx1_firstindustrycode`, 用于股票层财报景气、拥挤度三组件和基金持仓映射. 报告行业等权基准由 30 个 Gild 中信一级行业指数收益等权合成, 不再使用旧的中证全指替代基准.

财报景气的主输入已切换为 RiceQuant 原始 PIT 财报 / 快报 / 预告派生的行业月末基础矩阵: `ricequant_cn_eq_industry_financial_monthly_roe_single_q`, `ricequant_cn_eq_industry_financial_monthly_net_profit_yoy_single_q`, `ricequant_cn_eq_industry_financial_monthly_revenue_yoy_single_q`. 旧 `ricequant_cn_eq_stock_profitability_1d_*_ttm` 仅保留为替代参考, 不作为主复现口径.

分析师景气的主输入已切换为 GoGoal 底层卖方预测明细 + RiceQuant PIT 财务实际值派生的 p14 行业月末矩阵: 策略二使用 MA7 主输入 `gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted_ma7` 与 `gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted_ma7`; base 候选矩阵包括 `gogoal_cn_eq_industry_analyst_monthly_diffusion_equal`, `gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted`, `gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted`, `gogoal_cn_eq_industry_analyst_monthly_np_change_fttm_weighted`, `gogoal_cn_eq_industry_analyst_monthly_excess_roe_change_weighted`, `gogoal_cn_eq_industry_analyst_monthly_excess_np_change_weighted`, `gogoal_cn_eq_industry_analyst_monthly_organ_n_count`. 机构-行业中间面板已通过 CacheWriter 落到 `.data/cache/panyue_strategy_team_industry_rotation/analyst_organ_industry_panel_p14_base.parquet`, 供 construct 阶段 MA 参数搜索与中间结果对账使用.

基金相关主输入切换为 Wind 严格复现口径: `wind_cn_fund_stock_portfolio_ootv_long` 作为基金持仓事实源, `wind_cn_eq_stock_valinfo_1d_s_dq_mv` 作为 stock hotness 市值占比输入, 构建 `wind_cn_fund_portfolio_quarterly_t_leading_score` 与 `wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score`; 策略三只消费 Wind 行业 T 主输入. Gild 口径 `gild_cn_fund_portfolio_quarterly_t_leading_score` 与 `gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score` 保留为历史参考, 不再作为策略三主输入.

基金池口径按用户确认 A 方案修正为股票型、灵活配置型、偏股混合型三类主动权益公募。Wind 原始字段映射为 `f_info_type=契约型开放式`, `is_indexfund!=1`, `f_info_isinitial=1`, 且满足 `f_info_firstinvesttype=股票型` 或 `f_info_firstinveststyle=灵活配置型` 或基金文本字段包含“偏股”; 文本字段包括 `f_info_fullname`, `f_info_name`, `f_info_benchmark`, `f_info_investscope`, `f_info_investobject`, `investstrategy`, `risk_return`, `management_risk`, `redemption_risk`. Wind 未提供 Gild `maincode` 口径, 重复份额治理使用 Wind 初始份额标记, 不扩展到 `混合型` 大类.

### 4.2 策略一 TEAM_TREND_CROWD_FUNDAMENTAL_V1

月末 T:
1. 计算所有中信一级行业 `trend_score` 和 `crowd_score`.
2. 构造 `two_dim_score = 1.01 * trend_rank + 1.00 * (-crowd_rank)`. 📖 p8
3. 取 `two_dim_score` 最高 `strategy1_initial_top_n=5` 个行业.
4. 在全行业财报景气度排名中识别最低 `strategy1_financial_drop_n=5` 个行业.
5. 若候选行业与低财报景气行业重叠, 从候选中剔除.
6. 剩余行业等权, T+1 月首交易日执行.

### 4.3 策略二 TEAM_HIGH_PROSPERITY_TREND_CROWD_V1

月末 T:
1. 计算所有中信一级行业 `composite_prosperity`, 保留前 `strategy2_prosperity_pct=60%`.
2. 在景气池中按 `trend_score` 取前 `strategy2_trend_top_n=10`.
3. 在这 10 个行业中剔除 `crowd_score` 最高的 `strategy2_crowd_drop_pct=30%`.
4. 若剩余行业数 < `strategy2_min_hold_n=6`, 从全市场非高拥挤行业中按趋势补齐到 6 个.
5. 最终行业等权, T+1 月首交易日执行.

### 4.4 策略三 TEAM_FUND_LEADING_INDUSTRY_V1

季报披露后首个交易日 T:
1. 计算 T(跨期领先效应)基金因子.
2. 映射得到中信一级行业 `fund_leading_industry_score`.
3. 取 top `strategy3_hold_n=3` 行业等权.
4. 持有至下一次基金季报更新后调仓.

## 5 数据合约

### 5.1 universe + 交易载体

- **行业 universe**: 中信一级行业, 以 `gild_cn_eq_stock_industry_zx1_firstindustrycode` (standard=37) 作为股票到行业映射.
- **交易载体**: Gild 中信一级行业指数虚拟资产 `CI005001`-`CI005030`. 该口径用于复现报告展示的行业指数收益, 不用 ETF 或成分股篮子替代.
- **行业键对齐**: `gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode` 把行业指数代码映射到 Gild 股票行业归属编号; 行业归属历史仍以 `gild_cn_eq_stock_industry_zx1_firstindustrycode` 的 event_state_snapshot 为准.
- **动态可交易 universe**: `CI005030` 中信综合金融行情起点为 2017-01-03; 2017 年前该行业在股票行业归属中可存在, 但不纳入行业指数交易 universe.

### 5.2 已有 matrix 字段映射

| 用途 | rqalpha/计算字段 | matrix unique_name | 状态 | 元数据要点 |
|---|---|---|---|---|
| 股票近月换手率 | `turnover_month` | `ricequant_cn_eq_stock_turnover_1d_month` | HIT | A 股全市场, 2000-01-04 至 2026-06-01; 月末截面用于行业聚合后做 3 个月滚动 |
| 股票收盘价 | `stock_close` | `ricequant_cn_eq_stock_quote_1d_close` | HIT | A 股全市场, 2000-01-04 至 2026-06-01; 用于个股 63 日波动率和个股相对全 A 等权收益 beta, 再按 PIT 行业归属聚合 |
| 中信一级行业归属 | `citic_industry_code` | `gild_cn_eq_stock_industry_zx1_firstindustrycode` | HIT | 中信 standard=37 一级行业; 事件日状态, 消费端不得列级 ffill |
| 行业指数/行业编号映射 | `citic_index_to_industry_code` | `gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode` | HIT | 30 个中信一级行业指数代码映射到 Gild `firstindustrycode`; 当前静态字典 |
| 行业 open | `index_open` | `gild_cn_eq_index_quote_1d_open_price` | HIT | Gild 指数行情全量; 中信一级行业指数覆盖至 2026-05-29 |
| 行业 high | `index_high` | `gild_cn_eq_index_quote_1d_high_price` | HIT | Gild 指数行情全量; OHL 覆盖率低于 close, 构造回测前需按载体检查 |
| 行业 low | `index_low` | `gild_cn_eq_index_quote_1d_low_price` | HIT | Gild 指数行情全量; OHL 覆盖率低于 close, 构造回测前需按载体检查 |
| 行业 close | `index_close` | `gild_cn_eq_index_quote_1d_close_price` | HIT | 30 个中信一级行业指数均有列; `CI005030` 从 2017-01-03 起有行情 |
| 行业 prev_close | `index_prev_close` | `gild_cn_eq_index_quote_1d_prev_close` | HIT | Gild 指数行情全量 |
| 行业成交量 | `index_turnover_volume` | `gild_cn_eq_index_quote_1d_turnover_volume` | HIT | Gild 源单位口径异质, 用于诊断时需优先读 md |
| 行业成交额 | `index_turnover_value` | `gild_cn_eq_index_quote_1d_turnover_value` | HIT | 可辅助构造拥挤度换手代理 |
| 行业涨跌幅 | `index_change_pct` | `gild_cn_eq_index_quote_1d_change_pct` | HIT | Gild 指数涨跌幅字段 |
| 财报单季度 ROE 基础 | `financial_roe_single_q_base` | `ricequant_cn_eq_industry_financial_monthly_roe_single_q` | HIT/PARTIAL | RiceQuant PIT 财报 + 快报; 行业内股票 MAD 去极值后等权均值; 最终 EMA/4周边际/截面排名未在 matrix 内固化 |
| 财报单季度净利润同比基础 | `financial_net_profit_yoy_single_q_base` | `ricequant_cn_eq_industry_financial_monthly_net_profit_yoy_single_q` | HIT/PARTIAL | RiceQuant PIT 财报 + 快报 + 预告; 预告只更新净利润同比, 不补 ROE/营收 |
| 财报单季度营收同比基础 | `financial_revenue_yoy_single_q_base` | `ricequant_cn_eq_industry_financial_monthly_revenue_yoy_single_q` | HIT/PARTIAL | RiceQuant PIT 财报 + 快报; 覆盖 2005-01-31 至 2026-05-29 |
| 财报样本数 | `financial_n_count` | `ricequant_cn_eq_industry_financial_monthly_n_count` | HIT | 30 个中信一级行业, 用于过滤低覆盖截面 |
| 分析师扩散 equal 基础 | `analyst_prosperity_equal_base` | `gogoal_cn_eq_industry_analyst_monthly_diffusion_equal` | HIT/P14_BASE | p14 FTTM 净利 + actual TTM/权益 + 相对大盘 + top 80% 机构; base `ma_window=1` |
| 分析师扩散 weighted 主指标 | `analyst_prosperity_index` | `gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted_ma7` | HIT/P14_MA7 | p14 `Σ(signal_i*weight_i)/Σweight_i`; `weight_i=coverage_ratio*star_rating_1ym/5`; construct 搜索后使用 `ma_window=7` |
| 分析师 ROE_FTTM weighted 主指标 | `analyst_roe_fttm` | `gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted_ma7` | HIT/P14_MA7 | p14 `roe_w=Σ(fttm_forecast_np)/Σ(equity)` 后按机构权重聚合; 与 MA7 扩散矩阵同批次 |
| 分析师净利 FTTM 增速 weighted 中间项 | `analyst_np_change_fttm` | `gogoal_cn_eq_industry_analyst_monthly_np_change_fttm_weighted` | HIT/P14_BASE | p14 `np_change_w=Σfttm/Σnetprofit_ttm-1` 后按机构权重聚合 |
| 分析师相对 ROE 月环比 weighted 中间项 | `analyst_excess_roe_change` | `gogoal_cn_eq_industry_analyst_monthly_excess_roe_change_weighted` | HIT/P14_BASE | p14 `excess_roe_w_t - excess_roe_w_{t-1}`; base `ma_window=1` |
| 分析师相对净利增速月环比 weighted 中间项 | `analyst_excess_np_change` | `gogoal_cn_eq_industry_analyst_monthly_excess_np_change_weighted` | HIT/P14_BASE | p14 `excess_np_change_w_t - excess_np_change_w_{t-1}`; base `ma_window=1` |
| 分析师机构样本数 | `analyst_organ_n_count` | `gogoal_cn_eq_industry_analyst_monthly_organ_n_count` | HIT | 2006-01-25 至 2026-05-29; 30 个中信一级行业 |
| 基金调仓行业买入比例 | `fund_industry_buy_ratio` | `gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio` | HIT/PARTIAL | 主动权益基金样本; `ratioinnv` 本期-上期, `abs(delta)>=0.05`, 按 `infopubldate` PIT 映射中信一级行业; 仅调仓方向统计, 不含基金 T 因子 |
| 基金调仓行业样本数 | `fund_industry_n_count` | `gild_cn_eq_industry_fund_portfolio_quarterly_n_count` | HIT/PARTIAL | 同上, 用于过滤低样本行业; 525 个披露事件行, 30 个行业列 |
| Wind 股票估值市值 | `stock_market_value` | `wind_cn_eq_stock_valinfo_1d_s_dq_mv` | HIT/WIND | Wind `s_dq_mv` 供应商估值字段, 用于 `stock_hot` 市值占比; 与原文“Wind 流通市值”口径需在 align 审查 |
| Wind 基金持仓长表 | `fund_stock_portfolio` | `wind_cn_fund_stock_portfolio_ootv_long` | HIT/WIND | Wind 公募基金股票持仓 OOTV 长表; `ann_date` PIT 可见日, `f_prt_enddate` 报告期 |
| 基金 T 分数 | `fund_t_leading_score` | `wind_cn_fund_portfolio_quarterly_t_leading_score` | HIT/WIND_A | `stock_hot = 重仓基金数量占比 - 市值占比`, `IFL = W(t-1) * delta(stock_hot)`, MA3; 基金池为 Wind A 方案, 初始份额去重 |
| T 因子行业映射 | `fund_leading_industry_score` | `wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score` | HIT/WIND_A | 行业 `mean(delta_w * fund_t_leading_score)`, 30 个中信一级行业; 用于策略三主输入 |
| Gild 基金 T 分数 | `fund_t_leading_score_gild_legacy` | `gild_cn_fund_portfolio_quarterly_t_leading_score` | LEGACY/REFERENCE | 历史构建口径, 不再作为策略三主输入 |
| Gild T 因子行业映射 | `fund_leading_industry_score_gild_legacy` | `gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score` | LEGACY/REFERENCE | 历史构建口径, 仅用于对比 Wind 修复前后偏差 |
| 旧基金买入比例 | `fund_buy_ratio_all_legacy` | `gild_cn_fund_herding_all_buy_ratio` | PARTIAL/SUSPECT | 半年频 ffill, 且元数据标记 SUSPECT, 不作为本复现首选 |
| 基金净值 | `fund_nav` | `gild_cn_fund_nav_1d_accumulatedunitnv` | HIT | 公募基金单位累计净值, 可用于基金因子部分输入 |

### 5.3 缺口表

已修复:
- Gild 中信一级行业指数行情: `gild_cn_eq_index_quote_1d_*` 8 个字段已转入 matrix.
- 行业指数代码 ↔ Gild 股票行业编号映射: `gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode` 已转入 matrix.
- 行业成分/股票行业映射: 复用 `gild_cn_eq_stock_industry_zx1_firstindustrycode` event_state_snapshot, 不再要求 `cn_eq_index_members` 必须包含 `CI005xxx`.
- 拥挤度波动率/beta 股票层口径: 使用 `ricequant_cn_eq_stock_quote_1d_close` 计算个股 63 日波动率和相对全 A 等权收益 beta, 再按 PIT 行业归属等权聚合.
- 基金调仓方向行业映射: `gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio` 与 `gild_cn_eq_industry_fund_portfolio_quarterly_n_count` 已转入 matrix.
- Wind 基金持仓与市值基础输入: `wind_cn_fund_stock_portfolio_ootv_long` 与 `wind_cn_eq_stock_valinfo_1d_s_dq_mv` 已转入 matrix; 基金池按用户确认 A 方案使用 Wind 基金基础信息筛选.
- RiceQuant 财报景气基础矩阵: `ricequant_cn_eq_industry_financial_monthly_roe_single_q`, `ricequant_cn_eq_industry_financial_monthly_net_profit_yoy_single_q`, `ricequant_cn_eq_industry_financial_monthly_revenue_yoy_single_q`, `ricequant_cn_eq_industry_financial_monthly_n_count` 已转入 matrix.
- GoGoal p14 底层分析师扩散基础矩阵: base 7 个矩阵和 MA7 7 个后缀矩阵已转入 matrix; 策略二主输入使用 `gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted_ma7` 与 `gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted_ma7`; 机构-行业中间面板已落 cache.

| 缺口 | 影响策略 | 原文需求 | 当前状态 | 推荐路由 |
|---|---|---|---|---|
| 财报景气最终 EMA 参数 | 策略一/二 | EMA 时序平滑 | 已按 p36 最新中间指标截面排名搜索确定为 15; 财报排名 MAE 仍偏高, align 需复核供应商/公式口径 | construct 已执行搜索 |
| 分析师 weighted 权重公式 | 策略二 | `pros_index_weight = Σ(signal_i * weight_i)/Σweight_i`; `weight_i` 由覆盖比例与预测准确性构成 | 已按 p14 顶层公式修复; `weight_i` 两维组合原文未披露, 当前按乘法映射 | construct/align 中审查敏感性 |
| 分析师 FTTM/ROE 预测公式 | 策略二 | `np_change_w`, `roe_w`, `excess_*`, 月环比变化 | 已用 GoGoal FY1/FY2 预测净利润 + RiceQuant `netprofit_ttm/equity` 修复为 p14 base | construct/align 中继续审查敏感性 |
| 分析师 MA 去噪窗口 | 策略二 | 移动平均 MA 平滑 | 已按 p36 最新中间指标截面排名搜索确定为 7 | construct 已执行搜索 |
| Wind 基金 T 派生矩阵构建 | 策略三 | Wind 持仓 + Wind 市值 + 公募主动权益基金 | 已按 A 方案构建 `wind_cn_fund_portfolio_quarterly_t_leading_score` 与 `wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score`, 且策略三主输入已切换到 Wind 行业 T | align 审查 p25-p26 锚点和因子 IC |

### 5.4 字段语义验证记录

- 已读 `gild_cn_eq_stock_industry_zx1_firstindustrycode.md`: 确认是中信 standard=37 一级行业归属, 但 index 是行业事件发生日, 不能列级 ffill.
- 已读 `gild_cn_eq_index_quote_1d_close_price.md` 及同源指数 OHLCV 元数据: 确认中信一级行业指数代码 `CI005001`-`CI005030` 均在 matrix 列中; `CI005030` 行情从 2017-01-03 起.
- 已读 `gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode.md`: 确认 30 个中信一级行业指数代码与 Gild `firstindustrycode` 的静态映射已入 matrix.
- 已读 `ricequant_cn_eq_stock_quote_1d_close.md` 及同源 OHLCV 元数据: 确认 A 股全市场日频, 未复权, 起点覆盖报告回测期.
- 已读 `ricequant_cn_eq_stock_turnover_1d_month.md`: 确认可用于三个月行业换手率成分, 但为个股层数据, 需按月末 PIT 行业归属聚合.
- 已读 `mkt_cn_eq_stock_barra_cne5_1d_beta.md`: 确认为 Barra CNE5 beta 暴露, 是原文 Wind beta 的替代口径.
- 已读 `gogoal_cn_eq_stock_consensus_roll_1d_con_np_roll.md` 和 `gogoal_cn_eq_stock_consensus_1d_con_np_fy1.md`: 确认是个股层一致预期数值, 不能直接替代机构扩散指数.
- 已读 `gild_cn_fund_herding_all_buy_ratio.md`: 元数据已有 SUSPECT 标记, 策略三 construct 前不得作为首选输入.
- 已重拉 `.data/raw/gild/cn_fund_portfolio/`: 2,277,301 行, 2001-12 至 2026-06, `infopubldate` 全量非空, `changeofsharesholding` 早期覆盖不完整但 2003 年后可用于策略三 PIT 季报调仓 matrix.
- 已按用户确认的主动权益基金池重建基金持仓矩阵: 候选基金份额 10,146 个, `maincode` 合并后基金 5,704 只, 实际进入持仓计算 5,401 只; 基金池包含股票型、灵活配置型、偏股混合型, 剔除 FOF、养老目标、非普通公募和生命周期不匹配披露, 不默认剔除发起式基金.
- 已构建 `gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio` 与 `gild_cn_eq_industry_fund_portfolio_quarterly_n_count`: 使用修正后的主动权益基金池, `ratioinnv` 边际变化阈值 5%, 披露日 2003-01-21 至 2026-04-22, 30 个行业; 该产物不含基金 T 因子, 不能单独作为策略三最终行业因子.
- 已构建 `gild_cn_fund_portfolio_quarterly_t_leading_score` 与 `gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score`: 基金 T 分数基于修正后的主动权益基金池, 行业 T 映射覆盖 30 个行业; 使用 Gild `negotiablemv` 作为流通市值占比, 属供应商口径近似, 需在 align 中对 p25-p26 锚点重点审查.
- 已导入并验证 Wind `cn_fund_basicinfo`, `cn_fund_stock_portfolio`, `cn_eq_stock_valinfo`: 三个数据集导入 MD5 完整, 单数据集 validate 均 PASS; 全量 Wind validate 的旧数据集失败不影响本研究三张表.
- 已构建 `wind_cn_fund_stock_portfolio_ootv_long`: 18,018,071 行, `f_prt_enddate` 1998-06-30 至 2026-06-01, `ann_date` 1998-07-07 至 2026-06-03; 基础 matrix 不含基金池筛选和业务阈值.
- 已构建 `wind_cn_eq_stock_valinfo_1d_s_dq_mv`: 12,969 个交易日 x 5,855 只股票, 1990-12-01 至 2026-06-03; 作为 Wind 供应商估值市值字段输入.
- 已确认 Wind A 基金池映射: 契约型开放式、非指数基金、初始份额, 且股票型/灵活配置型/文本含“偏股”; 不扩展到 Wind `混合型` 大类.
- 已构建 `wind_cn_fund_portfolio_quarterly_t_leading_score` 与 `wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score`: A 方案主动权益基金 2,711 只, 实际进入持仓计算 2,463 只, 基金 T 69,675 行, 行业 T 2,071 行, 覆盖 30 个行业, 披露日 2003-08-29 至 2026-04-22.
- 已修复 Wind T 构建中的 stock_hot 市值占比分母: 分母必须使用 Wind A 股全市场 `s_dq_mv` 总和, 不得只在被基金持有过的股票集合内求和; 修复后已重建矩阵并重跑 r10, 策略三方向仍与原文相反.
- 已构建 `ricequant_cn_eq_industry_financial_monthly_*`: 财报基础矩阵覆盖 2005-01-31 至 2026-05-29, 30 个中信一级行业; 直接 parquet 验证双索引 `(ann_date,biz_date)` 与非空覆盖, 未把最终 EMA/4周边际/截面排名固化入 matrix.
- 已重构 `gogoal_cn_eq_industry_analyst_monthly_*` 为 p14 base 并生成 MA7 后缀矩阵: GoGoal report 可用行 3,669,210, RiceQuant actual rows 828,427, 月末 245 期, 机构 175 家, 30 个行业; base/MA7 输出矩阵非空各 7,151; cache 中间面板 `analyst_organ_industry_panel_p14_base` 335,885 行, top80 selected 面板 161,081 行.

## 6 回测约束声明

**目标模式**: `report_reproduction_index_return`; 用 Gild 中信一级行业指数虚拟资产复现报告行业指数收益, 不把 ETF 或成分股篮子交易约束混入主回测.

### 6.1 价格约束 (PriceLimitConfig / price_limit)

- mode: `off`
- 依据: 交易载体为行业指数虚拟资产, 价格约束不适用.
- 偏差方向: 若未来改为成分股篮子或 ETF, 必须重新开启对应约束并更新 SPEC.

### 6.2 撮合约束 (SuspensionConfig / suspension + volume_limit_pct + slippage_bps)

- suspension.mode: `off`
- suspension.field: -
- volume_limit_pct: `None`
- slippage_bps: `0`
- 偏差方向: 行业指数虚拟资产无真实容量约束; 改为成分股篮子时必须补股票停牌/容量约束.

### 6.3 universe 过滤 (STConfig / st + DelistConfig / delist)

- st.mode: `off`
- st.field: -
- delist.mode: `off`
- delist.field: -
- 偏差方向: 行业指数虚拟资产不做逐股 ST/退市过滤; 股票层财报/基金映射仍需使用 PIT 行业归属.

### 6.4 分红 / 拆股 (DividendConfig / dividend + SplitConfig / split)

- dividend.mode: `off`
- dividend.matrix_name: -
- split.mode: `off`
- split.matrix_name: -
- 偏差方向: Gild 行业指数自身收益口径由指数行情决定; 若改为股票篮子才需要逐股分红/拆股事件.

### 6.5 commission 设置

- commission_multiplier: `1.0`
- rqalpha 基础佣金率 = 0.0008/side, multiplier 仅缩放佣金不缩放印花税.
- 与报告目标费率的偏差: 原文未披露成本, 暂按 rqalpha 默认; construct 前若使用 ETF 或成分股篮子, 需确认交易成本.

### 6.6 extra_mods (rqalpha mod 覆盖)

```python
extra_mods = {
    "sys_transaction_cost": {"pit_tax": True},
}
```

## 7 rqalpha 集成

### 7.1 Strategy 类骨架

```python
class Strategy(StrategyBase):
    strategy_code = "TEAM_HIGH_PROSPERITY_TREND_CROWD_V1"
    tags = {"category": "rotation", "horizon": "M", "asset": "sector", "turnover": "mid"}

    def prepare(self, context):
        # MatrixAdapter.load_panel / load_state_panel 预加载行业指标和交易载体
        ...

    def init(self, context):
        context.last_rebal_month = None

    def handle_bar(self, context, bar_dict):
        # 月末信号, T+1 执行; 下单 API: order_target_percent
        ...
```

### 7.2 handle_bar 频率

- frequency: `1d`
- 策略一/二: 每日触发, 仅月末调仓分支执行.
- 策略三: 每日触发, 仅基金季报披露后首个交易日或季度再平衡日执行.
- 数据访问: handle_bar 不调用 MatrixAdapter, 只用 prepare 预加载 panel 的 `loc[:context.now]` 截面和 rqalpha `bar_dict`.

### 7.3 调仓时点

- 策略一/二: 月末 T 生成信号, 次月首个交易日开盘执行.
- 策略三: 基金季报披露后首个交易日生成信号, 下一根 bar 执行.
- 不使用 scheduler, 由 `context.now` 与预计算 rebalance calendar 自判.

### 7.4 下单 API

- `order_target_percent` — 对行业交易载体或成分股篮子权重做目标仓位重置.
- 若采用成分股篮子, 子行业权重拆分为股票权重后逐股 `order_target_percent`.

### 7.5 RQAlphaPlusRunner.run() 参数

```python
result = runner.run(
    Strategy,
    spec_md_path="strategy/research/panyue/rotation/team_industry_rotation/SPEC.md",
    start_date="2012-03-01",
    end_date="2026-05-22",
    initial_cash=10_000_000,
    benchmark=None,
    frequency="1d",
    commission_multiplier=1.0,
    index_fields={
        "open": "gild_cn_eq_index_quote_1d_open_price",
        "high": "gild_cn_eq_index_quote_1d_high_price",
        "low": "gild_cn_eq_index_quote_1d_low_price",
        "close": "gild_cn_eq_index_quote_1d_close_price",
        "volume": "gild_cn_eq_index_quote_1d_turnover_volume",
        "total_turnover": "gild_cn_eq_index_quote_1d_turnover_value",
        "prev_close": "gild_cn_eq_index_quote_1d_prev_close",
    },
)
```

## 8 策略集声明

本研究为多策略复现, 单个 `exploration/strategy.py` 内含 3 个 StrategyBase 子类.

| 类名 | strategy_code | 中文名 | 规则来源 | 调仓 | 持仓 |
|---|---|---|---|---|---|
| `TeamTrendCrowdFundamentalStrategy` | `TEAM_TREND_CROWD_FUNDAMENTAL_V1` | 强趋势低拥挤财报排雷 | p11 | 月频 | 候选行业剩余等权 |
| `Strategy` | `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1` | 高景气强趋势低拥挤 | p16 | 月频 | 最少 6 个行业等权 |
| `TeamFundLeadingIndustryStrategy` | `TEAM_FUND_LEADING_INDUSTRY_V1` | 基金领先效应行业轮动 | p25 | 季频 | 3 个行业等权 |

主类命名为 `Strategy`, 对应 header 主策略 `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1`. 另外两类为同研究内子 Strategy, 回测产物落同一 round 的 `strategies/{STRATEGY_CODE}/`.

## 9 回测区间与预期

### 9.1 run 参数

| 参数 | 值 | 说明 |
|---|---|---|
| 样本内起始 | 2012-03-01 | 策略一/二报告口径 |
| 样本内结束 | 2026-05-22 | 报告口径 |
| 初始资金 | 10,000,000 | [假设] 原文未声明 |
| 报告超额基准 | 中信一级行业等权基准 | 由 30 个 Gild 行业指数收益等权合成; `CI005030` 行情缺失前不纳入动态 universe |
| 策略三起始 | 2013-01-01 | 策略三分区间锚点 |

### 9.2 终态预期区间

| strategy_code | annualized_return | sharpe | maxdd | turnover | 来源 |
|---|---:|---:|---:|---:|---|
| `TEAM_TREND_CROWD_FUNDAMENTAL_V1` | 15% ~ 19% | 0.55 ~ 0.85 | 45% ~ 60% | 2 ~ 6 | 📖 p11 |
| `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1` | 16% ~ 20% | 0.60 ~ 0.90 | 45% ~ 60% | 2 ~ 6 | 📖 p16 |
| `TEAM_FUND_LEADING_INDUSTRY_V1` | 10% ~ 15% | 0.40 ~ 0.75 | 30% ~ 45% | 1 ~ 4 | 📖 p25-p26 |

### 9.3 中间验证锚点

| 锚点 | 策略 | 原文值 | 对账字段 | 页码 |
|---|---|---:|---|---|
| A1 | 趋势单因子多空年化超额 | 9.43% | diagnostic_trend_long_short_excess | 📖 p5 |
| A2 | 拥挤度单因子多空年化超额 | 4.11% | diagnostic_crowd_long_short_excess | 📖 p7 |
| A3 | 趋势+拥挤二因子多空年化超额 | 11.82% | diagnostic_2d_long_short_excess | 📖 p8 |
| A4 | `TEAM_TREND_CROWD_FUNDAMENTAL_V1` 年化收益 | 17.03% | annualized_return | 📖 p11 |
| A5 | `TEAM_TREND_CROWD_FUNDAMENTAL_V1` 年化超额 | 8.75% | annualized_excess_return | 📖 p11 |
| A6 | `TEAM_TREND_CROWD_FUNDAMENTAL_V1` 超额最大回撤 | -20.72% | excess_max_drawdown | 📖 p11 |
| A7 | `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1` 年化收益 | 18.05% | annualized_return | 📖 p16 |
| A8 | `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1` 年化超额 | 9.77% | annualized_excess_return | 📖 p16 |
| A9 | `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1` 信息比率 | 1.19 | information_ratio | 📖 p16 |
| A10 | `TEAM_FUND_LEADING_INDUSTRY_V1` 持有 3 行业多头年化超额 | 9.81% | long_excess_return | 📖 p25 |
| A11 | `TEAM_FUND_LEADING_INDUSTRY_V1` 持有 3 行业多空年化收益 | 13.75% | long_short_return | 📖 p25 |
| A12 | `TEAM_FUND_LEADING_INDUSTRY_V1` 2023 以来多空年化收益 | 16.34% | long_short_return_2023 | 📖 p26 |
| A13 | p36 最新中间指标截面排名 | 0~28 排名表 | latest_indicator_rank_mae | 📖 p36 |
| A14 | 核心因子与拥挤度组件 next-month Rank IC | 原文未披露数值 | factor_ic_summary / crowd_component_ic_summary | [用户补充] 2026-06-03 |

## 10 前视偏差清单

- [ ] **T+1 执行**: 月末 T 生成信号后, 不得用 T 日开盘或 T 日未来收益撮合; 策略一/二必须次月首个交易日执行.
- [ ] **基金披露日**: 策略三不得在季报披露前使用基金持仓; 2026Q1 示例应从 2026-04-23 才可采样.
- [ ] **行业归属 PIT**: `gild_cn_eq_stock_industry_zx1_firstindustrycode` 是事件日状态, 必须通过 MatrixAdapter PIT 查询或预加载 state panel, 不得用当前行业归属覆盖历史.
- [ ] **财报/一致预期 PIT**: 财报景气和分析师景气只能使用 T 日已可见数据, 不得用未来季报或未来预测调整值.
- [ ] **滚动窗口边界**: 52 周趋势、3 月拥挤度、6 年 Z-score、12 月分析师 Z-score 只包含 `<= T` 的历史数据.
- [ ] **调仓日历**: 判断月末 / 季报披露后首个交易日必须基于已知交易日历, 不得读取未来完整收益序列后回填.
- [ ] **交易载体一致性**: 若使用 ETF 或成分股篮子代理行业, 信号计算仍不得使用该代理未来持仓/价格信息.

## 11 历史经验

| 经验 | 类别 | 注入位置 | 本 SPEC 处理 |
|---|---|---|---|
| `low_vol_dividend_growth_field_mapping` | 字段映射 | 5 数据合约 | 每个 matrix 写入前读同名 .md, 不凭字段名猜语义 |
| `low_vol_dividend_growth_pit_consumption` | PIT 消费 | 4/10 | 双 index / 事件状态必须用 MatrixAdapter, 不手写 ffill |
| `agent_data_compromise_violation` | 数据问题 | 1/5 | 数据缺口不改策略参数, 进入用户 checkpoint |
| `rqalpha_commission_multiplier_calc` | 执行约束 | 6 | commission_multiplier 明确标 [假设], 不伪装为原文参数 |
| `diagnosis_priority_chain` | align 方法 | 9 | 后续偏差按数据源 -> 字段口径 -> 信号公式 -> 执行约束 -> 参数微调排查 |

## 12 SPEC 回检报告

- 已覆盖: 三策略规则、核心参数、原文锚点、数据合约、回测约束、rqalpha 集成、前视清单.
- 暂停项: 无数据修复阻塞; MA/EMA 平滑窗口已在 construct 阶段用 p36 中间结果参数搜索确定为 EMA15 + MA7.
- 下一步: 进入 construct; construct 中 MA/EMA 搜索不得使用终态绩效定参.

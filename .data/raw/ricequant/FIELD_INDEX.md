# 米筐 RQData 字段索引 — A股与通用数据集

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/cn_cs_factor/FIELD_INDEX|米筐因子库字段全集]] · [[raw/ricequant/cn_cs_fin/FIELD_INDEX|财务三表专属字段索引 →]]

> 自动生成，扫描时间: 2026-06-04（字段说明手工补全；财务因子经 live API 复核；指数成分事件字段已同步）
> 覆盖所有 cn_cs_* 数据集；米筐 get_factor 因子名全集详见 [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor 因子库字段全集]]；cn_cs_fin 3 子表（bs/is/cf × ALL）详见 [[raw/ricequant/cn_cs_fin/FIELD_INDEX|cn_cs_fin 财务三表字段索引]]

共 59 个 cn_cs_* 数据集 + cn_cs_fin 3 子表（另见专属字段索引）+ 通用交易日历 + 指数成分事件快照

## [[raw/ricequant/trading_calendar/README|trading_calendar]] — 米筐全市场交易日历

| 字段 | 类型 | 说明 |
|------|------|------|
| market | string | 交易市场, 当前为 `cn` / `hk` |
| trading_date | string | 交易日期, `YYYY-MM-DD` |

## [[raw/ricequant/cn_indx_component/README|cn_indx_component]] — 指数成分事件快照

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 成分股证券代码，项目标准格式，如 `000001.SZ` |
| index_id | string | 指数代码，项目标准格式，如 `000300.SH` |
| date | string | 事件生效日期；该日快照为完整成分集合 |
| event_type | string | 事件类型：`snapshot` 表示成分集合变化快照；`watermark` 表示区间末日完整水位快照 |
| create_tm | datetime | 米筐侧快照创建时间；旧分区或本地转换分区可能为空 |

## [[raw/ricequant/cn_cs_abnormal/README|cn_cs_abnormal]] — A股龙虎榜汇总

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (000001.SZ 格式) |
| date | datetime | 上榜日期 |
| type | string | 异常类型代码，如 U01(日涨幅偏离值≥7%)、D01(日跌幅偏离值≥7%)、U02(连续3日涨幅偏离)等 |
| abnormal_s_date | datetime | 异常区间起始日期 |
| abnormal_e_date | datetime | 异常区间结束日期 |
| volume | float64 | 当日成交量 (股) |
| total_turnover | float64 | 当日成交额 (元) |
| change_rate | float64 | 当日涨跌幅 (小数形式，如 0.07 = 7%) |
| turnover_rate | float64 | 当日换手率 (小数形式) |
| amplitude | float64 | 当日振幅 (小数形式) |
| deviation | float64 | 偏离值，正值为涨幅偏离，负值为跌幅偏离 (小数形式) |
| reason | string | 上榜原因中文描述，如"日涨幅偏离值达7%" |

## [[raw/ricequant/cn_cs_abnormal_detail/README|cn_cs_abnormal_detail]] — A股龙虎榜席位明细

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (000001.SZ 格式) |
| date | datetime | 上榜日期 |
| side | string | 买卖方向，"buy" 为买入席位，"sell" 为卖出席位 |
| rank | int64 | 席位排名 (1~5，按买入/卖出金额从大到小) |
| agency | string | 营业部或机构全称（如"东方财富证券股份有限公司拉萨团结路第二证券营业部"） |
| type | string | 异常类型代码，与 cn_cs_abnormal 中 type 字段含义一致 |
| reason | string | 上榜原因中文描述 |
| buy_value | float64 | 当日该席位买入金额 (元) |
| sell_value | float64 | 当日该席位卖出金额 (元) |

## [[raw/ricequant/cn_cs_adj_factor/README|cn_cs_adj_factor]] — A股复权因子

| 字段 | 类型 | 说明 |
|------|------|------|
| date | datetime | ex_date |
| secu_code | string | order_book_id |
| announcement_date | datetime | announcement_date |
| ex_cum_factor | float64 | ex_cum_factor |
| ex_end_date | datetime | ex_end_date |
| ex_factor | float64 | ex_factor |

## [[raw/ricequant/cn_cs_allotment/README|cn_cs_allotment]] — A股配股

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（米筐格式，如 "000001.XSHE"） |
| date | datetime | 配股公告日期 |
| proportion | float64 | 配股比例（每10股可配新股数） |
| allotted_proportion | float64 | 实际配售比例（字符串，含百分比） |
| allotted_shares | float64 | 实际配售股数（字符串） |
| allotment_price | float64 | 配股价格（字符串，元/股） |
| book_closure_date | datetime | 股权登记日（字符串日期） |
| ex_right_date | datetime | 除权日（字符串日期） |

## [[raw/ricequant/cn_cs_announcement/README|cn_cs_announcement]] — A股公告

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| info_date | datetime | 公告日期 |
| media | string | 披露媒体（如上交所、深交所官网） |
| category | int64 | 公告分类编码（米筐内部分类体系） |
| title | string | 公告标题 |
| language | string | 语言（如 `cn`、`en`） |
| file_type | string | 文件类型（如 `pdf`、`html`） |
| info_type | string | 信息类型（细分的公告子类） |
| announcement_link | string | 公告原文链接 |
| create_tm | datetime | 公告创建时间（原始时间戳） |
| rice_create_tm | datetime | 米筐入库时间 |

## [[raw/ricequant/cn_cs_auction_1d/README|cn_cs_auction_1d]] — A股盘后固定价格交易

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (000001.SZ 格式) |
| date | datetime | 交易日期 |
| close | float64 | 盘后固定价格交易成交价，等于当日收盘价 (元) |
| volume | float64 | 盘后固定价格交易成交量 (股)；当日无盘后成交时为 0 |
| total_turnover | float64 | 盘后固定价格交易成交额 (元)；当日无盘后成交时为 0 |

## [[raw/ricequant/cn_cs_audit_opinion/README|cn_cs_audit_opinion]] — A股审计意见

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (000001.SZ 格式) |
| quarter | string | 报告期，格式为 "{year}q{n}"，如 "2024q4" 表示 2024 年年报，"2024q1" 表示一季报 |
| info_date | datetime | 报告披露日期（公告日） |
| type | string | 报告类型，"financial_statements" 表示财务报表 |
| audit_agency | string | 审计机构名称（如"安永华明会计师事务所(特殊普通合伙)"）；季报/半年报通常为 None |
| opinion_type | string | 审计意见类型（详见下方说明） |

## [[raw/ricequant/cn_cs_basic_info/README|cn_cs_basic_info]] — A股基础信息快照

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (000001.SZ 格式，已转换自米筐 order_book_id) |
| symbol | string | 证券中文简称（如"平安银行"、"万科A"） |

## [[raw/ricequant/cn_cs_block_trade/README|cn_cs_block_trade]] — A股大宗交易

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| trade_date | datetime | 成交日期 |
| price | float64 | 成交价（元） |
| volume | float64 | 成交量（股） |
| total_turnover | float64 | 成交额（元） |
| buyer | string | 买方营业部名称 |
| seller | string | 卖方营业部名称 |

## [[raw/ricequant/cn_cs_buy_back/README|cn_cs_buy_back]] — A股股份回购

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（米筐格式，如 "000001.XSHE"） |
| date | datetime | 公告日期 |
| seller | string | 卖出方（出售方股东名称） |
| procedure | string | 回购进程（预案/实施/完成/注销等阶段） |
| share_type | string | 回购股票类型（A股/B股等） |
| announcement_dt | datetime | 公告日期（与 date 可能存在细微差异） |
| buy_back_start_date | datetime | 回购开始日期 |
| buy_back_end_date | datetime | 回购截止日期 |
| write_off_date | datetime | 注销日期 |
| maturity_desc | string | 到期说明（文字描述） |
| buy_back_volume | float64 | 实际回购股数（股） |
| volume_ceiling | float64 | 计划回购股数上限（股） |
| volume_floor | float64 | 计划回购股数下限（股） |
| buy_back_value | float64 | 实际回购总金额（元） |
| buy_back_price | float64 | 实际回购均价（元/股） |
| price_ceiling | float64 | 回购价格上限（元/股） |
| price_floor | float64 | 回购价格下限（元/股） |
| currency | float64 | 货币代码（数值编码） |
| purpose | string | 回购目的（股权激励/注销减资/市值管理等） |
| buy_back_percent | float64 | 回购股份占总股本比例（%） |
| value_floor | float64 | 计划回购金额下限（元） |
| value_ceiling | float64 | 计划回购金额上限（元） |
| buy_back_mode | string | 回购方式（集中竞价/要约等） |
| rice_create_tm | datetime | 米筐数据入库时间 |

## [[raw/ricequant/cn_cs_capital_flow_1d/README|cn_cs_capital_flow_1d]] — A股资金流向

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| date | datetime | 交易日期 |
| buy_volume | float64 | 主动买入量（股） |
| buy_value | float64 | 主动买入额（元） |
| sell_volume | float64 | 主动卖出量（股） |
| sell_value | float64 | 主动卖出额（元） |

## [[raw/ricequant/cn_cs_close_auction/README|cn_cs_close_auction]] — A股收盘集合竞价行情（试用限制，暂无数据）

*无数据 (试用限制)*

## [[raw/ricequant/cn_cs_concept/README|cn_cs_concept]] — A股概念板块归属

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (000001.SZ 格式) |
| inclusion_date | datetime | 该股票被纳入该概念板块的日期 |
| concept | string | 概念板块中文名称（如"深港通"、"广东自贸区"、"新能源车"等） |

## [[raw/ricequant/cn_cs_connect_1d/README|cn_cs_connect_1d]] — A股陆股通持股汇总

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| trading_date | datetime | 日期 |
| shares_holding | float64 | 持股数量（股） |
| holding_ratio | float64 | 持股占总股本比例 |
| adjusted_holding_ratio | float64 | 持股占自由流通股比例 |

## [[raw/ricequant/cn_cs_connect_holding/README|cn_cs_connect_holding]] — A股陆股通持仓明细

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| date | datetime | 持仓日期 |
| participant_number | string | CCASS 参与者编号（唯一标识机构） |
| ccass_name | string | CCASS 参与者名称（机构名称） |
| shares_holding | int64 | 持股数量（股） |
| holding_ratio | float64 | 持股比例（占总股本，小数形式） |

## [[raw/ricequant/cn_cs_connect_quota_hk_to_sh/README|cn_cs_connect_quota_hk_to_sh]] — 沪深港通额度（港股通→沪市）

| 字段 | 类型 | 说明 |
|------|------|------|
| datetime | datetime | 交易日期 |
| connect | string | 通道标识，固定值 `hk_to_sh`（港股通→上交所 A 股） |
| quota_balance_ratio | float64 | 额度余量比例（= quota_balance / 单日额度上限，无量纲） |
| quota_balance | float64 | 当日额度余量（元），正值表示额度有剩余 |
| buy_turnover | float64 | 当日买入成交额（元） |
| sell_turnover | float64 | 当日卖出成交额（元） |

## [[raw/ricequant/cn_cs_connect_quota_hk_to_sz/README|cn_cs_connect_quota_hk_to_sz]] — 沪深港通额度（港股通→深市）

| 字段 | 类型 | 说明 |
|------|------|------|
| datetime | datetime | 交易日期 |
| connect | string | 通道标识，固定值 `hk_to_sz`（港股通→深交所 A 股） |
| quota_balance_ratio | float64 | 额度余量比例（= quota_balance / 单日额度上限，无量纲），偶尔超 1.0 属正常 |
| quota_balance | float64 | 当日额度余量（元），正值表示额度有剩余 |
| buy_turnover | float64 | 当日买入成交额（元） |
| sell_turnover | float64 | 当日卖出成交额（元） |

## [[raw/ricequant/cn_cs_connect_quota_sh_to_hk/README|cn_cs_connect_quota_sh_to_hk]] — 沪深港通额度（沪市→港股通）

| 字段 | 类型 | 说明 |
|------|------|------|
| datetime | datetime | 交易日期 |
| connect | string | 通道标识，固定值 `sh_to_hk`（上交所→港股通） |
| quota_balance_ratio | float64 | 额度余量比例（= quota_balance / 单日额度上限，无量纲） |
| quota_balance | float64 | 当日额度余量（元），正值表示额度有剩余 |
| buy_turnover | float64 | 当日买入成交额（元） |
| sell_turnover | float64 | 当日卖出成交额（元） |

## [[raw/ricequant/cn_cs_connect_quota_sz_to_hk/README|cn_cs_connect_quota_sz_to_hk]] — 沪深港通额度（深市→港股通）

| 字段 | 类型 | 说明 |
|------|------|------|
| datetime | datetime | 交易日期 |
| connect | string | 通道标识，固定值 `sz_to_hk`（深交所→港股通） |
| quota_balance_ratio | float64 | 额度余量比例（= quota_balance / 单日额度上限，无量纲） |
| quota_balance | float64 | 当日额度余量（元），正值表示额度有剩余 |
| buy_turnover | float64 | 当日买入成交额（元） |
| sell_turnover | float64 | 当日卖出成交额（元） |

## [[raw/ricequant/cn_cs_consensus_change/README|cn_cs_consensus_change]] — 一致预期评级调整

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (项目标准格式) |
| date | datetime | 评级调整日期 |
| stat_period | string | 统计周期 (Year1/Mon1/Mon3 等) |
| institute | string | 研究机构名称 |
| adjust_classification | int64 | 调整分类代码 |

## [[raw/ricequant/cn_cs_consensus_comp/README|cn_cs_consensus_comp]] — A股一致预期综合指标

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (000001.SZ 格式) |
| date | datetime | 数据日期（每个交易日更新） |
| report_year_t | int64 | 当期财年（T 年），如 2021 表示 2021 年年报数据 |
| rice_create_tm | datetime | 米筐数据入库时间 |
| create_tm | datetime | 数据源原始创建时间 |
| comp_operating_revenue_t | float64 | T 年营业收入实际值 (元) |
| comp_con_operating_revenue_t1 | float64 |  |
| comp_con_operating_revenue_t2 | float64 |  |
| comp_con_operating_revenue_t3 | float64 |  |
| comp_con_operating_revenue_ftm | float64 |  |
| comp_net_profit_t | float64 | T 年归母净利润实际值 (元) |
| comp_con_net_profit_t1 | float64 |  |
| comp_con_net_profit_t2 | float64 |  |
| comp_con_net_profit_t3 | float64 |  |
| comp_con_net_profit_ftm | float64 |  |
| comp_eps_t | float64 | T 年每股收益实际值 (元/股) |
| comp_con_eps_t1 | float64 |  |
| comp_con_eps_t2 | float64 |  |
| comp_con_eps_t3 | float64 |  |
| comp_net_asset_t | float64 | T 年净资产实际值 (元) |
| comp_con_net_asset_t1 | float64 |  |
| comp_con_net_asset_t2 | float64 |  |
| comp_con_net_asset_t3 | float64 |  |
| comp_con_net_asset_ftm | float64 |  |
| comp_cash_flow_t | float64 | T 年经营现金流实际值 (元) |
| comp_con_cash_flow_t1 | float64 |  |
| comp_con_cash_flow_t2 | float64 |  |
| comp_con_cash_flow_t3 | float64 |  |
| comp_con_cash_flow_ftm | float64 |  |
| comp_roe_t | float64 | T 年 ROE 实际值 (小数形式) |
| comp_con_roe_t1 | float64 |  |
| comp_con_roe_t2 | float64 |  |
| comp_con_roe_t3 | float64 |  |
| comp_con_roe_ftm | float64 |  |
| comp_pe_t | float64 | T 年市盈率 (基于实际值，倍) |
| comp_con_pe_t1 | float64 |  |
| comp_con_pe_t2 | float64 |  |
| comp_con_pe_t3 | float64 |  |
| comp_con_pe_ftm | float64 |  |
| comp_ps_t | float64 | T 年市销率 (基于实际值，倍) |
| comp_con_ps_t1 | float64 |  |
| comp_con_ps_t2 | float64 |  |
| comp_con_ps_t3 | float64 |  |
| comp_con_ps_ftm | float64 |  |
| comp_pb_t | float64 | T 年市净率 (基于实际值，倍) |
| comp_con_pb_t1 | float64 |  |
| comp_con_pb_t2 | float64 |  |
| comp_con_pb_t3 | float64 |  |
| comp_con_pb_ftm | float64 |  |
| comp_peg | float64 | T 年 PEG 比率 |
| comp_operating_revenue_growth_ratio_t | float64 | T 年营收同比增速 (小数形式) |
| comp_con_operating_revenue_growth_ratio_t1 | float64 |  |
| comp_con_operating_revenue_growth_ratio_t2 | float64 |  |
| comp_con_operating_revenue_growth_ratio_t3 | float64 |  |
| comp_con_operating_revenue_growth_ratio_ftm | float64 |  |
| comp_net_profit_growth_ratio_t | float64 | T 年归母净利润同比增速 (小数形式) |
| comp_con_net_profit_growth_ratio_t1 | float64 |  |
| comp_con_net_profit_growth_ratio_t2 | float64 |  |
| comp_con_net_profit_growth_ratio_t3 | float64 |  |
| comp_con_net_profit_growth_ratio_ftm | float64 |  |
| con_grd_coef | float64 | 一致评级系数（分析师买入/增持/中性/减持/卖出的加权均值，5=买入，1=卖出） |
| con_targ_price | float64 | 一致目标价 (元) |
| comp_con_eps_ftm | float64 |  |
| ty_profit_t1 | float64 |  |
| ty_profit_t2 | float64 |  |
| ty_profit_t3 | float64 |  |
| ty_profit_ftm | float64 |  |
| ty_eps_t1 | float64 |  |
| ty_eps_t2 | float64 |  |
| ty_eps_t3 | float64 |  |
| ty_eps_ftm | float64 |  |

## [[raw/ricequant/cn_cs_consensus_indicator/README|cn_cs_consensus_indicator]] — A股盈利预测（分析师逐条）

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (000001.SZ 格式) |
| date | datetime | 报告发布日期（该研报进入米筐库的日期，用于 point-in-time 使用） |
| institute | string | 发布机构名称（券商全称，如"中泰证券"、"浙商证券"） |
| fiscal_year | int64 | 预测财年（如 2025 表示对 2025 年的预测） |
| report_title | string | 研报标题 |
| author | string | 分析师姓名（多人逗号分隔） |
| data_source | float64 | 数据来源标识（0=原始研报，1=数据服务商补录） |
| rice_create_tm | datetime | 米筐数据入库时间 |
| create_tm | datetime | 数据源原始创建时间 |
| net_profit_t | float64 |  |
| net_profit_t1 | float64 |  |
| net_profit_t2 | float64 |  |
| revenue_t | float64 |  |
| revenue_t1 | float64 |  |
| revenue_t2 | float64 |  |
| net_asset_t | float64 |  |
| net_asset_t1 | float64 |  |
| net_asset_t2 | float64 |  |
| cash_from_operating_activities_t | float64 |  |
| cash_from_operating_activities_t1 | float64 |  |
| cash_from_operating_activities_t2 | float64 |  |
| profit_from_operation_t | float64 |  |
| profit_from_operation_t1 | float64 |  |
| profit_from_operation_t2 | float64 |  |
| cost_of_goods_sold_t | float64 |  |
| cost_of_goods_sold_t1 | float64 |  |
| cost_of_goods_sold_t2 | float64 |  |
| profit_before_tax_t | float64 |  |
| profit_before_tax_t1 | float64 |  |
| profit_before_tax_t2 | float64 |  |
| ebit_t | float64 |  |
| ebit_t1 | float64 |  |
| ebit_t2 | float64 |  |
| operating_revenue_per_share_t | float64 |  |
| operating_revenue_per_share_t1 | float64 |  |
| operating_revenue_per_share_t2 | float64 |  |
| eps_t | float64 |  |
| eps_t1 | float64 |  |
| eps_t2 | float64 |  |
| bps_t | float64 |  |
| bps_t1 | float64 |  |
| bps_t2 | float64 |  |
| share_cap_chg_date | datetime | 每股指标对应的股本变动日期（用于还原 EPS 等每股指标） |
| report_main_id | string | 研报主 ID（用于关联同一研报的多条预测记录） |
| grade_coef | float64 | 评级系数（5=买入/强烈推荐，4=增持/推荐，3=中性，2=减持，1=卖出） |
| targ_price | float64 | 目标价 (元)，为分析师对该股未来 6-12 个月的价格预测 |
| ebitda_t | float64 |  |
| ebitda_t1 | float64 |  |
| ebitda_t2 | float64 |  |
| profit_res_t | float64 |  |
| profit_res_t1 | float64 |  |
| profit_res_t2 | float64 |  |
| operate_cash_flow_per_share_t | float64 |  |
| operate_cash_flow_per_share_t1 | float64 |  |
| operate_cash_flow_per_share_t2 | float64 |  |
| profit_chg_t | float64 |  |
| profit_chg_t1 | float64 |  |
| profit_chg_t2 | float64 |  |
| grade_chg_t | float64 |  |
| grade_chg_t1 | float64 |  |
| grade_chg_t2 | float64 |  |
| targ_price_chg_t | float64 |  |
| targ_price_chg_t1 | float64 |  |
| targ_price_chg_t2 | float64 |  |
| chg_reason_t | string |  |
| chg_reason_t1 | string |  |
| chg_reason_t2 | string |  |
| create_time | datetime | 研报实际撰写时间 |
| summary | string | 研报核心观点摘要（全文，较长） |

## [[raw/ricequant/cn_cs_consensus_price/README|cn_cs_consensus_price]] — A股分析师目标价

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (000001.SZ 格式) |
| date | datetime | 报告日期（米筐收录日，用于 point-in-time 使用） |
| institute | string | 发布机构名称（券商全称，如"广发证券"） |
| price_raw | decimal128(7, 4) | 原始目标价字符串（如"17.9100"，含原始格式） |
| price_prd | string | 目标价预测期限描述（如"未来6个月"，部分为空） |
| grd_coef | int64 | 评级系数（5=买入/强烈推荐，4=增持/推荐，3=中性，2=减持，1=卖出） |
| grd_prd | string | 评级期限描述（如"1"，部分为空） |
| rice_create_tm | datetime | 米筐数据入库时间 |
| create_tm | datetime | 数据源原始创建时间 |
| half_year_target_price | float64 | 半年目标价 (元)；多数为 NaN |
| quarter_recommendation | float64 | 季度评级（5=强烈推荐，依次递减）；多数为 NaN |
| one_year_recommendation | float64 | 一年期评级；多数为 NaN |
| one_year_target_price | float64 | 一年目标价 (元)；多数为 NaN |
| half_year_recommendation | float64 | 半年期评级；多数为 NaN |

## [[raw/ricequant/cn_cs_consensus_prob/README|cn_cs_consensus_prob]] — A股一致预期超预期概率

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码，项目标准格式 |
| date | datetime | 米筐记录日期 / 可见日 |
| report_year | int64 | 预测报告年份 |
| report_period | string | 预测报告期，如 q4 |
| info_classification | int64 | 信息分类代码 |
| institute | string | 发布机构 |
| info_summary | string | 米筐识别的信息摘要 |
| report_date | datetime | 研报发布日期 |
| title | string | 研报标题 |
| author | string | 研报作者 |
| est_profit | string | 本期预测利润 |
| report_date_last | datetime | 上次研报发布日期 |
| title_last | string | 上次研报标题 |
| est_profit_last | string | 上次预测利润 |
| info_date | datetime | 信息日期 |
| report_type | string | 报告类型 |
| forecast_profit_max | string | 业绩预告利润上限 |
| forecast_profit_min | string | 业绩预告利润下限 |
| profit | string | 利润 |
| profit_q | string | 单季度利润 |
| forecast_profit_growth_limit | string | 业绩预告增速区间 |
| profit_growth | string | 利润增速 |
| forcast_profit_growth_limit_q | string | 单季度业绩预告增速区间，保留米筐原字段拼写 |
| profit_growth_q | string | 单季度利润增速 |
| fin_report_date_last | datetime | 最近一次财报日期 |
| fin_report_type_last | float64 | 最近一次财报类型 |
| forecast_profit_max_last | string | 上次业绩预告利润上限 |
| forecast_profit_min_last | string | 上次业绩预告利润下限 |
| profit_last | string | 上次利润 |
| con_calc_date | datetime | 一致预期计算日期 |
| con_profit | string | 当前一致预期利润 |
| con_calc_date_last | datetime | 上次一致预期计算日期 |
| con_profit_last | string | 上次一致预期利润 |
| con_profit_q_last | string | 上次单季度一致预期利润 |
| con_profit_gr_last | string | 上次一致预期利润增速 |
| con_profit_gr_q_last | string | 上次单季度一致预期利润增速 |
| expect_rate | string | 预期差比例 |
| rice_create_tm | datetime | 米筐数据入库时间 |
| create_tm | datetime | 数据源原始创建时间 |

## [[raw/ricequant/cn_cs_dividend/README|cn_cs_dividend]] — A股分红记录

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| declaration_announcement_date | datetime | 公告日 |
| dividend_cash_before_tax | float64 | 每股税前现金红利（元） |
| book_closure_date | datetime | 股权登记日 |
| ex_dividend_date | datetime | 除权除息日 |
| payable_date | datetime | 红利发放日 |
| round_lot | float64 | 送转股比例（每 10 股） |
| advance_date | datetime | 预案公告日 |
| quarter | string | 分红所属季度 |

## [[raw/ricequant/cn_cs_dividend_amount/README|cn_cs_dividend_amount]] — A股分红金额

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（000001.SZ 格式） |
| quarter | string | 报告期，格式 `{year}q{n}`，如 `2024q2` 表示 2024 年中报 |
| event_procedure | string | 分红进程，枚举值：`预案`（董事会方案）/ `决案`（股东大会通过）/ `方案实施`（实际派息） |
| info_date | datetime | 公告日期（本条记录对应的信息披露日） |
| amount | float64 | 分红总金额（元，含税） |
| rice_create_tm | datetime | 米筐数据入库时间（数据管道参考字段，非业务字段） |

## [[raw/ricequant/cn_cs_dividend_info/README|cn_cs_dividend_info]] — A股分红信息详情

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| effective_date | datetime | 分红方案生效日 |
| info_date | datetime | 信息日期（数据记录的参考日） |
| ex_dividend_date | datetime | 除权除息日 |
| dividend_bonus_share | float64 | 每 10 股送股数（股） |
| dividend_transferred_share | float64 | 每 10 股转增股数（股） |
| dividend_cash_before_tax | float64 | 每 10 股税前派现（元） |
| dividend_type | string | 分红类型（如 "年度分红"、"中期分红"、"季度分红"） |
| sequence_num | int64 | 分红序号（同一公司当年第 N 次分红） |
| special_dividend | bool | 是否特别分红 |
| rice_create_tm | datetime | 米筐入库时间 |

## [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor_financial_1d]] — A股财务衍生因子（日度）

> 当前已落地字段说明: [[raw/ricequant/cn_cs_factor_financial_1d/README|cn_cs_factor_financial_1d README]]；米筐因子库全集: [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor FIELD_INDEX]]

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (000001.SZ 格式) |
| date | datetime | 交易日期 |
| ebit | float64 | EBIT，息税前利润 |
| ebitda | float64 | EBITDA，息税折旧摊销前利润 |
| fcff | float64 | 企业自由现金流 |
| fcfe | float64 | 股权自由现金流 |
| return_on_invested_capital | float64 | 投入资本回报率 |
| return_on_invested_capital_lyr | float64 | 投入资本回报率 LYR 口径 |
| return_on_invested_capital_ttm | float64 | 投入资本回报率 TTM 口径 |
| ocf_to_debt | float64 | 经营现金流与债务比 |
| operating_cash_flow_per_share | float64 | 每股经营活动现金流 |
| debt_to_asset_ratio | float64 | 资产负债率 |
| current_ratio | float64 | 流动比率 |
| quick_ratio | float64 | 速动比率 |
| debt_to_equity_ratio | float64 | 产权比率 / 债务权益比 |
| pe_ratio_lyr | float64 | 市盈率 LYR |
| pb_ratio_ttm | float64 | 市净率 TTM |
| pcf_ratio_lyr | float64 | 市现率 LYR |
| pcf_ratio_ttm | float64 | 市现率 TTM |
| ev_to_ebitda | float64 | 企业价值 / EBITDA |
| inc_revenue | float64 | 营业收入增长率 |
| operating_profit_growth_ratio_ttm | float64 | 营业利润 TTM 同比增速 |
| net_profit_growth_ratio_ttm | float64 | 净利润 TTM 同比增速 |
| net_asset_growth_ratio_lyr | float64 | 净资产 LYR 同比增速 |
| net_profit_parent_company_mrq_0 | float64 | 归母净利润 MRQ 口径 |
| net_profit_parent_company_ttm_0 | float64 | 归母净利润 TTM 口径 |
| operating_revenue_mrq_0 | float64 | 营业收入 MRQ 口径 |
| cash_flow_from_operating_activities_mrq_0 | float64 | 经营活动现金流净额 MRQ 口径 |
| cash_equivalent_mrq_0 | float64 | 现金及现金等价物 MRQ 口径 |
| dividend_amount_ttm0 | float64 | 分红金额 TTM0 口径 |
| adjusted_earnings_per_share | float64 | 扣非每股收益候选口径 |
| adjusted_fully_diluted_earnings_per_share | float64 | 扣非全面摊薄每股收益候选口径 |

## [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor_profitability_1d]] — A股经营因子（日度）

> 当前已落地字段说明: [[raw/ricequant/cn_cs_factor_profitability_1d/README|cn_cs_factor_profitability_1d README]]；米筐因子库全集: [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor FIELD_INDEX]]

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (000001.SZ 格式) |
| date | datetime | 交易日期 |
| return_on_equity_ttm | float64 | 净资产收益率 TTM，即过去 12 个月累计净利润 / 期末净资产 (%) |
| return_on_asset_net_profit_ttm | float64 | 总资产净利率 TTM，即过去 12 个月净利润 / 平均总资产 (%) |
| net_profit_margin_ttm | float64 | 销售净利率 TTM，即过去 12 个月净利润 / 营业总收入 (%) |
| gross_profit_margin_ttm | float64 | 销售毛利率 TTM，即过去 12 个月毛利润 / 营业总收入 (%) |
| inc_revenue_ttm | float64 | 营业收入 TTM 同比增速，即近 12 个月收入较上一年同期变化率 (%) |
| net_profit_growth_ratio_ttm | float64 | 净利润 TTM 同比增速，即近 12 个月净利润较上一年同期变化率 (%) |
| operating_revenue_growth_ratio_lyr | float64 | 营业收入 LYR 同比增速，以最近年报口径为基准 (%) |
| net_profit_growth_ratio_lyr | float64 | 净利润 LYR 同比增速，以最近年报口径为基准 (%) |

## [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor_technical_1d]] — A股技术因子

> 当前已落地字段说明: [[raw/ricequant/cn_cs_factor_technical_1d/README|cn_cs_factor_technical_1d README]]；米筐因子库全集: [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor FIELD_INDEX]]

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| date | datetime | 交易日期 |
| REVS5 | float64 | 5 日收益率 |
| REVS10 | float64 | 10 日收益率 |
| REVS20 | float64 | 20 日收益率 |
| REVS60 | float64 | 60 日收益率 |
| REVS120 | float64 | 120 日收益率 |
| REVS250 | float64 | 250 日收益率 |
| VOL5 | float64 | 5 日收益率波动率 |
| VOL10 | float64 | 10 日收益率波动率 |
| VOL20 | float64 | 20 日收益率波动率 |
| VOL60 | float64 | 60 日收益率波动率 |
| VOL120 | float64 | 120 日收益率波动率 |
| VOL240 | float64 | 240 日收益率波动率 |
| DAVOL5 | float64 | 5 日日均换手率 |
| DAVOL10 | float64 | 10 日日均换手率 |
| DAVOL20 | float64 | 20 日日均换手率 |

## [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor_valuation_1d]] — A股每日估值因子

> 当前已落地字段说明: [[raw/ricequant/cn_cs_factor_valuation_1d/README|cn_cs_factor_valuation_1d README]]；米筐因子库全集: [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor FIELD_INDEX]]

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | order_book_id |
| date | datetime | date |
| pe_ratio_ttm | float64 | pe_ratio_ttm |
| pb_ratio_lyr | float64 | pb_ratio_lyr |
| ps_ratio_ttm | float64 | ps_ratio_ttm |
| market_cap | float64 | market_cap |
| a_share_market_val | float64 | a_share_market_val |
| dividend_yield_ttm | float64 | dividend_yield_ttm |

## cn_cs_fin — 财务三表（共 3 子表，409 字段）

> 详细字段索引见 [[raw/ricequant/cn_cs_fin/FIELD_INDEX|cn_cs_fin 财务三表字段索引]]

| 子表 | 口径 | 主键 | 字段数 | 说明 |
|------|------|------|--------|------|
| [[raw/ricequant/cn_cs_fin/bs/ALL/README\|bs/ALL]] | 严格 PIT 全版本 | `(secu_code, quarter, info_date)` | 198 | 资产负债表，含修正前，历史回测防前视 |
| [[raw/ricequant/cn_cs_fin/is/ALL/README\|is/ALL]] | 严格 PIT 全版本 | `(secu_code, quarter, info_date)` | 132 | 利润表（含 TTM 衍生字段），含修正前 |
| [[raw/ricequant/cn_cs_fin/cf/ALL/README\|cf/ALL]] | 严格 PIT 全版本 | `(secu_code, quarter, info_date)` | 79 | 现金流量表（含 FCFF/FCFE），含修正前 |

> ⚠️ `cn_cs_fin_pit` 已于 2026-05-12 删除，MRQ 口径已于 2026-05-22 删除（ALL 可通过取最后一行 info_date 得到最终值）。详见 `data/pipeline/sources/ricequant/FINANCIAL_DESIGN.md`
## [[raw/ricequant/cn_cs_forecast/README|cn_cs_forecast]] — A股业绩预告

| 字段 | 类型 | 说明 |
|------|------|------|
| info_date | datetime | 业绩预告披露日期 (信息可用日期) |
| end_date | datetime | 预告所属报告期截止日期 |
| forecast_type | string | 预告类型 (如: 预增、预减、扭亏、首亏、续亏、略增、略减等) |
| forecast_description | string | 预告原文描述 |
| forecast_growth_rate_floor | float64 | 预告净利润增速下限 (%) |
| forecast_growth_rate_ceiling | float64 | 预告净利润增速上限 (%) |
| forecast_earning_floor | float64 | 预告归母净利润下限 (元) |
| forecast_earning_ceiling | float64 | 预告归母净利润上限 (元) |
| forecast_np_floor | float64 | 预告净利润下限 (元) |
| forecast_np_ceiling | float64 | 预告净利润上限 (元) |
| forecast_eps_floor | float64 | 预告每股收益下限 (元/股) |
| forecast_eps_ceiling | float64 | 预告每股收益上限 (元/股) |
| net_profit_yoy_const_forecast | float64 | 同比增速 (定量一致预测，%) |
| forecast_ne_floor | float64 | 预告扣非净利润下限 (元) |
| forecast_ne_ceiling | float64 | 预告扣非净利润上限 (元) |
| rice_create_tm | datetime | 米筐数据入库时间戳 |
| secu_code | string | 证券代码 (000001.SZ 格式) |

## [[raw/ricequant/cn_cs_forecast_date/README|cn_cs_forecast_date]] — A股定期报告预约披露日

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（000001.SZ 格式） |
| quarter | string | 报告期，格式 `{year}q{n}`，如 `2024q1` 表示 2024 年一季报 |
| info_date | datetime | 报告期截止日（如 2024q1 对应 2024-03-31） |
| first_forecast_date | datetime | 第一次预约披露日（交易所公示的初始预计日） |
| first_change_date | datetime | 第一次变更后的预约披露日（若有变更，否则为 NaT） |
| second_change_date | datetime | 第二次变更后的预约披露日（若有第二次变更，否则为 NaT） |
| third_change_date | datetime | 第三次变更后的预约披露日（若有第三次变更，否则为 NaT） |
| actual_info_date | datetime | 实际披露日（公司最终公告的日期） |
| rice_create_tm | datetime | 米筐数据入库时间（数据管道参考字段，非业务字段） |

## [[raw/ricequant/cn_cs_holder_number/README|cn_cs_holder_number]] — A股股东户数

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（米筐格式，如 000001.XSHE） |
| info_date | datetime | 公告日期 |
| end_date | datetime | 截止日期（报告期末） |
| share_holders | float64 | 总股东户数（全口径） |
| a_share_holders | float64 | A 股股东户数 |
| avg_circulation_share_holders | float64 | 户均流通股数（股） |
| avg_share_holders | float64 | 户均持股数（股，全口径） |
| avg_a_share_holders | float64 | 户均 A 股持股数（股） |

## [[raw/ricequant/cn_cs_incentive_plan/README|cn_cs_incentive_plan]] — A股股权激励计划

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（米筐格式，如 "000001.XSHE"） |
| info_date | datetime | 公告/披露日期 |
| first_info_date | datetime | 首次信息披露日期 |
| effective_date | datetime | 激励计划生效日期 |
| shares_num | float64 | 激励股票数量（股） |
| incentive_price | float64 | 激励价格（元/股，行权价或授予价） |
| incentive_mode | string | 激励方式（股票期权、限制性股票等） |
| info_type | string | 信息类型（公告类别，如草案、修订、实施等） |
| rice_create_tm | datetime | 米筐数据入库时间 |

## [[raw/ricequant/cn_cs_industry_change/README|cn_cs_industry_change]] — A股行业分类变更历史

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（000001.SZ 格式） |
| start_date | datetime | 本条行业分类的生效起始日 |
| cancel_date | datetime | 本条行业分类的失效日（即下一条的起始日）；`2200-12-31` 表示当前仍在使用 |
| industry | string | 行业名称（中文，如 `银行`、`房地产`、`计算机`） |

## [[raw/ricequant/cn_cs_instrument/README|cn_cs_instrument]] — A股合约基础信息（快照型）

| 字段 | 类型 | 说明 |
|------|------|------|
| order_book_id | string | order_book_id |
| industry_code | string | industry_code |
| market_tplus | int64 | market_tplus |
| symbol | string | symbol |
| special_type | string | special_type |
| exchange | string | exchange |
| status | string | status |
| type | string | type |
| de_listed_date | string | de_listed_date |
| listed_date | string | listed_date |
| sector_code_name | string | sector_code_name |
| abbrev_symbol | string | abbrev_symbol |
| sector_code | string | sector_code |
| round_lot | float64 | round_lot |
| trading_hours | string | trading_hours |
| board_type | string | board_type |
| industry_name | string | industry_name |
| issue_price | float64 | issue_price |
| trading_code | string | trading_code |
| office_address | string | office_address |
| province | string | province |
| purchasedate | string | purchasedate |
| secu_code | string | — |

## [[raw/ricequant/cn_cs_investor_ra/README|cn_cs_investor_ra]] — A股投资者关系活动

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（米筐格式） |
| info_date | datetime | 活动日期（调研发生日） |
| participant | string | 参与人（调研者姓名或机构代表） |
| institute | string | 参与机构名称 |
| detail | string | 活动详情（含主要问答摘要） |
| rice_create_tm | string | 米筐数据入库时间戳 |

## [[raw/ricequant/cn_cs_leader_shares/README|cn_cs_leader_shares]] — A股高管持股变动

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（米筐格式） |
| change_date | datetime | 变动日期 |
| leader_name | string | 高管姓名 |
| position | string | 职务（董事长、总经理、CFO 等） |
| shares_change | float64 | 变动股数（股）；正数为买入，负数为卖出 |
| current_shares | float64 | 变动后持股数（股） |
| ratio_change | float64 | 变动比例（相对总股本） |
| price_change | float64 | 成交均价（元/股） |
| change_reason | string | 变动原因（如"二级市场买入"、"股权激励归属"） |
| rice_create_tm | datetime | 米筐数据入库时间戳 |

## [[raw/ricequant/cn_cs_main_shareholder/README|cn_cs_main_shareholder]] — A股十大股东

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（米筐格式） |
| info_date | datetime | 公告日期 |
| end_date | datetime | 报告期末日期 |
| rank | float64 | 持股排名（1 = 第一大股东，最多到 10） |
| shareholder_name | string | 股东名称 |
| shareholder_attr | string | 股东性质（国有法人、境外机构、自然人等） |
| shareholder_kind | string | 股东类别（A股、H股、B股等） |
| shareholder_type | string | 持股类型（流通股、限售股等） |
| hold_percent_total | float64 | 占总股本比例（%） |
| hold_percent_float | float64 | 占流通股比例（%） |
| share_pledge | float64 | 质押股数（股）；0 表示无质押 |
| share_freeze | float64 | 冻结股数（股）；0 表示无冻结 |

## [[raw/ricequant/cn_cs_margin_1d/README|cn_cs_margin_1d]] — A股融资融券

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| date | datetime | 日期 |
| margin_balance | int64 | 融资余额（元） |
| buy_on_margin_value | int64 | 融资买入额（元） |
| short_sell_quantity | int64 | 融券卖出量（股） |
| margin_repayment | float64 | 融资偿还额（元） |
| short_balance_quantity | int64 | 融券余量（股） |
| short_repayment_quantity | float64 | 融券偿还量（股） |
| short_balance | float64 | 融券余额（元） |
| total_balance | float64 | 融资融券余额合计（元） |

## [[raw/ricequant/cn_cs_margin_eligible/README|cn_cs_margin_eligible]] — 融资融券可充抵保证金证券清单

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（000001.SZ 格式，米筐 order_book_id 转换后） |

## [[raw/ricequant/cn_cs_margin_stocks/README|cn_cs_margin_stocks]] — 两融标的列表

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（000001.SZ 格式，米筐 order_book_id 转换后） |

## [[raw/ricequant/cn_cs_open_auction/README|cn_cs_open_auction]] — A股盘前集合竞价行情

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（000001.SZ 格式） |
| date | datetime | 集合竞价快照时间戳（通常为 09:25:05 左右） |
| datetime | datetime | RQData 原始集合竞价快照时间戳；历史分区已与 date 补齐对齐 |
| open | float64 | 集合竞价形成的参考开盘价（元） |
| last | float64 | 最新成交价（元） |
| high | float64 | 竞价阶段最高成交价（元） |
| low | float64 | 竞价阶段最低成交价（元） |
| limit_up | float64 | 当日涨停价（元） |
| limit_down | float64 | 当日跌停价（元） |
| prev_close | float64 | 前收盘价（元） |
| volume | float64 | 竞价阶段成交量（股） |
| total_turnover | float64 | 竞价阶段成交额（元） |
| prev_settlement | float64 | 前结算价（衍生品字段，股票通常为 0） |
| open_interest | float64 | 持仓量（衍生品字段，股票通常为 0） |
| a1 | float64 | 卖一价（元） |
| a2 | float64 | 卖二价（元） |
| a3 | float64 | 卖三价（元） |
| a4 | float64 | 卖四价（元） |
| a5 | float64 | 卖五价（元） |
| b1 | float64 | 买一价（元） |
| b2 | float64 | 买二价（元） |
| b3 | float64 | 买三价（元） |
| b4 | float64 | 买四价（元） |
| b5 | float64 | 买五价（元） |
| a1_v | float64 | 卖一挂单量（股） |
| a2_v | float64 | 卖二挂单量（股） |
| a3_v | float64 | 卖三挂单量（股） |
| a4_v | float64 | 卖四挂单量（股） |
| a5_v | float64 | 卖五挂单量（股） |
| b1_v | float64 | 买一挂单量（股） |
| b2_v | float64 | 买二挂单量（股） |
| b3_v | float64 | 买三挂单量（股） |
| b4_v | float64 | 买四挂单量（股） |
| b5_v | float64 | 买五挂单量（股） |

## [[raw/ricequant/cn_cs_performance/README|cn_cs_performance]] — A股财务快报

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (000001.SZ 格式) |
| end_date | datetime | 报告期结束日期 |
| info_date | datetime | 快报披露日期 (信息可用日期) |
| rice_create_tm | datetime | 米筐数据入库时间戳 |
| operating_revenue | float64 | 营业收入 (元) |
| gross_profit | float64 | 毛利润 (元) |
| operating_profit | float64 | 营业利润 (元) |
| total_profit | float64 | 利润总额 (元) |
| np_parent_owners | float64 | 归属于母公司净利润 (元) |
| net_profit_cut | float64 | 扣非净利润 (元) |
| net_operate_cashflow | float64 | 经营活动现金流量净额 (元) |
| total_assets | float64 | 资产总计 (元) |
| se_parent_owners | float64 | 归属于母公司股东权益 (元) |
| se_without_minority | float64 | 归属于母公司所有者权益 (不含少数股东权益，元) |
| total_shares | float64 | 总股本 (股) |
| basic_eps | float64 | 基本每股收益 (元/股) |
| eps_weighted | float64 | 加权基本每股收益 (元/股) |
| eps_cut_epscut | float64 | 扣非基本每股收益 (元/股) |
| eps_cut_weighted | float64 | 扣非加权每股收益 (元/股) |
| roe | float64 | 净资产收益率 (%) |
| roe_weighted | float64 | 加权净资产收益率 (%) |
| roe_cut | float64 | 扣非净资产收益率 (%) |
| roe_cut_weighted | float64 | 扣非加权净资产收益率 (%) |
| net_operate_cashflow_per_share | float64 | 每股经营现金流 (元/股) |
| equity_per_share | float64 | 每股净资产 (元/股) |
| operating_revenue_yoy | float64 | 营业收入同比增速 (%) |
| gross_profit_yoy | float64 | 毛利润同比增速 (%) |
| operating_profit_yoy | float64 | 营业利润同比增速 (%) |
| total_profit_yoy | float64 | 利润总额同比增速 (%) |
| np_parent_minority_pany_yoy | float64 | 归属于母公司净利润同比增速 (%) |
| ne_t_minority_ty_yoy | float64 | 扣非净利润同比增速 (%) |
| net_operate_cash_flow_yoy | float64 | 经营活动现金流量净额同比增速 (%) |
| total_assets_to_opening | float64 | 总资产较期初增幅 (%) |
| se_without_minority_to_opening | float64 | 归属于母公司所有者权益较期初增幅 (%) |
| basic_eps_yoy | float64 | 基本每股收益同比增速 (%) |
| eps_weighted_yoy | float64 | 加权基本每股收益同比增速 (%) |
| eps_cut_yoy | float64 | 扣非基本每股收益同比增速 (%) |
| eps_cut_weighted_yoy | float64 | 扣非加权每股收益同比增速 (%) |
| roe_yoy | float64 | ROE 同比增速 (%) |
| roe_weighted_yoy | float64 | 加权 ROE 同比增速 (%) |
| roe_cut_yoy | float64 | 扣非 ROE 同比增速 (%) |
| roe_cut_weighted_yoy | float64 | 扣非加权 ROE 同比增速 (%) |
| net_operate_cash_flow_per_share_yoy | float64 | 每股经营现金流同比增速 (%) |
| net_asset_psto_opening | float64 | 每股净资产较期初增幅 (%) |

## [[raw/ricequant/cn_cs_private_placement/README|cn_cs_private_placement]] — A股定向增发

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（米筐格式，如 "000001.XSHE"） |
| date | datetime | 公告日期 |
| issue_type | string | 发行类型（非公开发行/定向增发等） |
| progress | string | 发行进度（预案/董事会通过/股东大会通过/证监会核准/发行完成等） |
| listed_date | string | 增发股份上市日期（字符串日期） |
| issued_shares | float64 | 实际发行股数（股） |
| issue_price | float64 | 发行价格（元/股） |
| csrc_approval_date | string | 证监会核准日期（字符串日期） |

## [[raw/ricequant/cn_cs_quote_1d/README|cn_cs_quote_1d]] — A股日线行情（未复权）

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | order_book_id (转换后) |
| date | datetime | date (index) |
| limit_up | float64 | limit_up |
| volume | float64 | volume |
| num_trades | float64 | num_trades |
| total_turnover | float64 | total_turnover |
| limit_down | float64 | limit_down |
| high | float64 | high |
| open | float64 | open |
| close | float64 | close |
| low | float64 | low |
| prev_close | float64 | prev_close |

## [[raw/ricequant/cn_cs_restricted_shares/README|cn_cs_restricted_shares]] — A股限售股解禁

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（米筐格式，如 "000001.XSHE"） |
| info_date | datetime | 公告日期（信息披露日） |
| reason | string | 解禁原因（IPO满一年/定增锁定期届满等） |
| relieve_date | datetime | 解禁日期（限售股可上市流通日） |
| shareholder_name | string | 股东名称 |
| auctual_relieve_shares | null | 实际解禁股数（股，注：字段名含原始拼写错误） |
| relieve_shares | float64 | 计划解禁股数（股） |
| shareholder_attr | string | 股东属性（国有/民营/外资/机构等） |

## [[raw/ricequant/cn_cs_shares_1d/README|cn_cs_shares_1d]] — A股股本数据

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| date | datetime | 日期 |
| total | float64 | 总股本（股） |
| circulation_a | float64 | 流通 A 股（股） |
| non_circulation_a | float64 | 非流通 A 股（股） |
| total_a | float64 | A 股总股本（股） |
| preferred_shares | float64 | 优先股股本（股） |
| free_circulation | float64 | 自由流通股（股） |

## [[raw/ricequant/cn_cs_special_treatment/README|cn_cs_special_treatment]] — A股特殊处理信息

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（000001.SZ 格式） |
| change_date | datetime | 特殊处理生效日期（实际执行变更的交易日） |
| info_date | datetime | 信息披露日期（公告日，通常早于 change_date） |
| symbol | string | 变更后的证券简称（含 ST/*ST 前缀） |
| type | string | 特殊处理类型（见下方枚举说明） |
| description | string | 特殊处理原因说明（文本） |

## [[raw/ricequant/cn_cs_split/README|cn_cs_split]] — A股拆合股/送转信息

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（000001.SZ 格式） |
| ex_dividend_date | datetime | 拆合股除权除息日（即生效交易日） |
| book_closure_date | datetime | 股权登记日（最后一个可享受权益的交易日） |
| split_coefficient_to | float64 | 拆合后数量（如 15.0 表示"变为 15 股"，即 1.5:1 比例） |
| payable_date | datetime | 实际派发日（通常与 ex_dividend_date 相同） |
| split_coefficient_from | int64 | 拆合前基数（通常为 10，表示"每 10 股"） |
| cum_factor | float64 | 累积复权因子（= split_coefficient_to / split_coefficient_from） |

## [[raw/ricequant/cn_cs_st/README|cn_cs_st]] — A股ST状态

| 字段 | 类型 | 说明 |
|------|------|------|
| date | datetime | 日期 |
| secu_code | string | 证券代码 |

## [[raw/ricequant/cn_cs_st_warning/README|cn_cs_st_warning]] — ST风险警示详情（试用限制，暂无数据）

*无数据 (试用限制)*

## [[raw/ricequant/cn_cs_staff_count/README|cn_cs_staff_count]] — A股员工人数

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（米筐格式） |
| date | datetime | 公告日期 |
| end_date | datetime | 截止日期（报告期末） |
| staff_count | int64 | 员工总数（人） |

## [[raw/ricequant/cn_cs_suspended_1d/README|cn_cs_suspended_1d]] — A股停牌状态

| 字段 | 类型 | 说明 |
|------|------|------|
| date | datetime | 日期 |
| secu_code | string | 证券代码 |

## [[raw/ricequant/cn_cs_symbol_change/README|cn_cs_symbol_change]] — A股证券简称变更历史

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（000001.SZ 格式，代码本身不随简称变更而变化） |
| change_date | datetime | 简称变更生效日期（实际使用新简称的首个交易日） |
| info_date | datetime | 信息披露日期（公告日，通常早于或等于 change_date） |
| symbol | string | 变更后的证券简称（中文名称，含 ST/*ST 前缀等） |

## [[raw/ricequant/cn_cs_turnover_1d/README|cn_cs_turnover_1d]] — A股换手率

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| tradedate | datetime | 交易日期 |
| today | float64 | 当日换手率 |
| week | float64 | 周换手率 |
| month | float64 | 月换手率 |
| year | float64 | 年换手率 |
| current_year | float64 | 年初至今换手率 |

## [[raw/ricequant/cn_cs_vwap_1d/README|cn_cs_vwap_1d]] — A股成交量加权平均价

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码（如 `000001.XSHE`） |
| date | datetime | 交易日期 |
| vwap | float64 | 成交量加权平均价（元） |

## [[raw/ricequant/cn_indx_quote_1d/README|cn_indx_quote_1d]] — 指数日线行情

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 指数代码（米筐格式） |
| date | datetime | 交易日期 |
| prev_close | float64 | 前收盘价（点） |
| open | float64 | 开盘价（点） |
| high | float64 | 最高价（点） |
| low | float64 | 最低价（点） |
| close | float64 | 收盘价（点） |
| volume | float64 | 成交量（手） |
| total_turnover | float64 | 成交额（元） |

## [[raw/ricequant/cn_cs_fin/bs/ALL/README|cn_cs_fin/bs/ALL]] — 资产负债表（全版本 PIT，198 字段）

> 完整字段索引见 [[raw/ricequant/cn_cs_fin/FIELD_INDEX|cn_cs_fin 财务三表字段索引]]

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| quarter | string | 报告期（如 2024q1） |
| info_date | timestamp[ns] | 信息披露日（PIT 锚点） |
| if_adjusted | int64 | 是否调整版本（0=未调整，1=已调整） |
| rice_create_tm | timestamp[ns] | 米筐入库时间 |
| current_assets | double | 流动资产合计 |
| non_current_assets | double | 非流动资产合计 |
| total_assets | double | 资产总计 |
| current_liabilities | double | 流动负债合计 |
| non_current_liabilities | double | 非流动负债合计 |
| total_liabilities | double | 负债合计 |
| total_equity | double | 所有者权益合计 |
| equity_parent_company | double | 归属于母公司所有者权益 |
| minority_interest | double | 少数股东权益 |
| cash_equivalent | double | 货币资金 |
| net_accts_receivable | double | 应收账款净额 |
| inventory | double | 存货 |
| net_fixed_assets | double | 固定资产净值 |
| goodwill | double | 商誉 |
| intangible_assets | double | 无形资产 |
| short_term_loans | double | 短期借款 |
| long_term_loans | double | 长期借款 |
| undistributed_profit | double | 未分配利润 |
| paid_in_capital | double | 实收资本（股本） |
| capital_reserve | double | 资本公积 |

> 其余 173 个稀疏字段（金融/保险/地产专用行）见 [[raw/ricequant/cn_cs_fin/FIELD_INDEX|cn_cs_fin 财务三表字段索引]]

## [[raw/ricequant/cn_cs_fin/is/ALL/README|cn_cs_fin/is/ALL]] — 利润表（全版本 PIT，132 字段）

> 完整字段索引见 [[raw/ricequant/cn_cs_fin/FIELD_INDEX|cn_cs_fin 财务三表字段索引]]

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| quarter | string | 报告期 |
| info_date | timestamp[ns] | 信息披露日（PIT 锚点） |
| if_adjusted | int64 | 是否调整版本 |
| rice_create_tm | timestamp[ns] | 米筐入库时间 |
| revenue | double | 营业总收入 |
| operating_revenue | double | 营业收入 |
| cost_of_goods_sold | double | 营业成本 |
| gross_profit | double | 毛利润 |
| selling_expense | double | 销售费用 |
| ga_expense | double | 管理费用 |
| financing_expense | double | 财务费用（净额） |
| r_n_d | double | 研发费用 |
| profit_from_operation | double | 营业利润 |
| profit_before_tax | double | 利润总额 |
| net_profit | double | 净利润 |
| net_profit_parent_company | double | 归属于母公司净利润 |
| basic_earnings_per_share | double | 基本每股收益（元/股） |
| adjusted_net_profit | double | 扣非净利润 |
| ebit | double | EBIT（息税前利润） |
| ebitda | double | EBITDA |
| operating_revenueTTM | double | 营业收入 TTM |
| net_profitTTM | double | 净利润 TTM |
| np_parent_company_ownersTTM | double | 归母净利润 TTM |
| ebitTTM | double | EBIT TTM |

> 其余 107 个字段（其他综合收益、金融/保险/信托专用、TTM 衍生等）见 [[raw/ricequant/cn_cs_fin/FIELD_INDEX|cn_cs_fin 财务三表字段索引]]

## [[raw/ricequant/cn_cs_fin/cf/ALL/README|cn_cs_fin/cf/ALL]] — 现金流量表（全版本 PIT，79 字段）

> 完整字段索引见 [[raw/ricequant/cn_cs_fin/FIELD_INDEX|cn_cs_fin 财务三表字段索引]]

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| quarter | string | 报告期 |
| info_date | timestamp[ns] | 信息披露日（PIT 锚点） |
| if_adjusted | int64 | 是否调整版本 |
| rice_create_tm | timestamp[ns] | 米筐入库时间 |
| cash_received_from_sales_of_goods | double | 销售商品、提供劳务收到的现金 |
| cash_flow_from_operating_activities | double | 经营活动产生的现金流量净额 |
| cash_flow_from_investing_activities | double | 投资活动产生的现金流量净额 |
| cash_flow_from_financing_activities | double | 筹资活动产生的现金流量净额 |
| net_inc_cash_and_equivalents | double | 现金净增加额 |
| cash_equivalent_increase | double | 期末现金及现金等价物余额 |
| fcff | double | FCFF（企业自由现金流，注意口径差异） |
| fcfe | double | FCFE（股权自由现金流） |
| depreciation_and_amortization | double | 折旧与摊销合计 |

> 其余 65 个稀疏字段（金融/保险/信托专用等）见 [[raw/ricequant/cn_cs_fin/FIELD_INDEX|cn_cs_fin 财务三表字段索引]]

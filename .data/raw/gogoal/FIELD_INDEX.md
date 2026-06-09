# GoGoal FIELD_INDEX — 全量字段索引

> 导航: [[raw/gogoal/README|← 朝阳永续]]


## [[raw/gogoal/author_acc_eval/README|author_acc_eval]](研究员准确度评价)
- author_id: int — 研究员ID
- author: varchar — 研究员
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- stock_code: varchar — 组合代码
- stock_name : varchar — 组合简称
- stock_type: int — 组合类型
- report_year: int — 评价年度
- error_rate_3m: float — 3月内净利误差率
- error_rate_6m: float — 4-6月内净利误差率
- error_rate_12m: float — 7-12月内净利误差率
- report_num_3m: int — 3月内有效报告数量
- report_num_6m: int — 4-6月内有效报告数量
- report_num_12m: int — 7-12月内有效报告数量
- relative_er_3m: float — 3月内相对误差率系数
- relative_er_6m: float — 4-6月内相对误差率系数
- relative_er_12m: float — 7-12月内相对误差率系数
- star_rating_3m: int — 3月内准确度星级
- star_rating_6m: int — 4-6月内准确度星级
- star_rating_12m: int — 7-12月内准确度星级
- star_rating_1ym: int — 年度准确度综合星级
- star_rating_3y_3m: int — 三年3月内综合星级
- star_rating_3y_6m: int — 三年4-6月内综合星级
- star_rating_3y_12m: int — 三年7-12月内综合星级

## [[raw/gogoal/author_honor/README|author_honor]](研究员荣誉明细表)
- author_id: int — 研究员ID
- author: varchar — 研究员
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- stock_code: varchar — 组合代码
- stock_name : varchar — 组合简称
- stock_type: int — 组合类型
- honor_type: int — 荣誉类型
- begin_date: date — 开始日期
- end_date: date — 结束日期

## [[raw/gogoal/author_info/README|author_info]](研究员信息表)
- author_id: int — 研究员ID
- author_name: varchar — 研究员姓名
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- is_incumbent: int — 是否在职
- y1: int — 入职年份
- m1: int — 入职月份
- y2: int — 离职年份
- m2: int — 离职月份

## [[raw/gogoal/author_rating_eval/README|author_rating_eval]](研究员评级回报评价)
- author_id: int — 研究员ID
- author: varchar — 研究员
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- stock_code: varchar — 组合代码
- stock_name : varchar — 组合简称
- stock_type: int — 组合类型
- report_year: int — 评价年度
- excess_return_30d: float — 30天平均超额回报
- excess_return_90d: float — 90天平均超额回报
- excess_return_180d: float — 180天平均超额回报
- report_num_30d: int — 30天有效报告数量
- report_num_90d: int — 90天有效报告数量
- report_num_180d: int — 180天有效报告数量
- positive_er_30d: float — 30天样本股中超额涨幅为正数的所占比例
- positive_er_90d: float — 90天样本股中超额涨幅为正数的所占比例
- positive_er_180d: float — 180天样本股中超额涨幅为正数的所占比例
- relative_er_30d: float — 30天相对回报系数
- relative_er_90d: float — 90天相对回报系数
- relative_er_180d: float — 180天相对回报系数
- star_rating_30d: int — 30天评级回报评价星级
- star_rating_90d: int — 90天评级回报评价星级
- star_rating_180d: int — 180天评级回报评价星级
- star_rating_1y: int — 年度回报评价综合星级
- star_rating_3y_30d: int — 三年的30天回报评价综合星级
- star_rating_3y_90d: int — 三年的90天回报评价综合星级
- star_rating_3y_180d: int — 三年的180天回报评价综合星级
- star_rating_3y: int — 三年的回报评价综合星级

## [[raw/gogoal/cap_structure/README|cap_structure]](公司股本结构表)
- company_code: varchar — 公司代码  
- stock_code: varchar — 股票代码  
- stock_name: varchar — 股票简称  
- declare_date: date — 变动公告日  
- chg_startdate: date — 变动起始日  
- chg_enddate: date — 变动截止日  
- tot_cap: numeric — 总股本
- trad_share: numeric — 流通股
- trad_a_share: numeric — 流通A股
- trad_b_share: numeric — 流通B股
- trad_h_share: numeric — 流通H股
- restr_trad_share: numeric — 限售流通股
- restr_trad_a_share: numeric — 限售流通A股
- restr_trad_b_share: numeric — 限售流通B股
- restr_trad_h_share: numeric — 限售流通H股
- non_trad_share: numeric — 非流通股
- chg_reason: varchar — 股份变动原因
- chg_type: varchar — 股份变动类型
- allot_cap: numeric — 配股增加股本
- transdiv_cap: numeric — 转增送股增加股本
- secdebt_cap: numeric — 增发或债转股增加股本
- buydraw_cap: numeric — 回购或缩股减少股份
- xr_xd_date: date — 除权除息日
- is_valid: int — 是否有效
- restr_trad_cdr_share: numeric — 限售流通CDR  
- trad_cdr_share: numeric — 流通CDR  
- stock_cdr_ratio: numeric — 股票与CDR的转换比例  

## [[raw/gogoal/consensus/README|consensus]](个股一致预期数据表)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 一致预期日期
- con_year: int — 一致预期年度
- con_or: float — 一致预期营业收入
- con_or_type: int — 一致预期营业收入预测类型
- con_or_hisdate: date — 一致预期营业收入沿用日期
- con_np: float — 一致预期净利润
- con_np_type: int — 一致预期净利润预测类型
- con_np_hisdate: date — 一致预期净利润沿用日期
- con_eps: float — 一致预期每股收益
- con_eps_type: int — 一致预期每股收益预测类型
- con_eps_hisdate: date — 一致预期每股收益沿用日期
- con_na: float — 一致预期净资产
- con_pb: float — 一致预期市净率
- con_ps: float — 一致预期市销率
- con_pe: float — 一致预期市盈率
- con_peg: float — 一致预期PEG
- con_roe: float — 一致预期净资产收益率
- con_or_yoy: float — 一致预期营业收入同比
- con_np_yoy: float — 一致预期净利润同比
- con_npcgrate_2y: float — 一致预期净利润两年复合增长率
- con_npgrate_1w: float — 1周一致预期净利润变化率
- con_npgrate_4w: float — 4周一致预期净利润变化率
- con_npgrate_13w: float — 13周一致预期净利润变化率
- con_npgrate_26w: float — 26周一致预期净利润变化率
- con_npgrate_52w: float — 52周一致预期净利润变化率

## [[raw/gogoal/consensus_roll/README|consensus_roll]](个股一致预期滚动数据表)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 一致预期日期
- con_or_roll: float — TTM 滚动一致预期营业收入
- con_np_roll: float — TTM 滚动一致预期净利润
- con_eps_roll: float — TTM 滚动一致预期 EPS
- con_na_roll: float — TTM 滚动一致预期净资产
- con_pb_roll: float — TTM 滚动一致预期 PB
- con_ps_roll: float — TTM 滚动一致预期 PS
- con_pe_roll: float — TTM 滚动一致预期 PE
- con_peg_roll: float — TTM 滚动一致预期 PEG
- con_roe_roll: float — TTM 滚动一致预期 ROE
- con_npcgrate_2y_roll: float — TTM 滚动一致预期两年净利润复合增速
- con_or_yoy_roll: float — TTM 滚动一致预期营业收入同比
- con_np_yoy_roll: float — TTM 滚动一致预期净利润同比

## [[raw/gogoal/consensus_rating/README|consensus_rating]](个股一致预期评级表)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 一致预期日期
- con_rating_strength: float — 一致预期评级强度
- con_rating_type: int — 一致预期评级分类

## [[raw/gogoal/consensus_target_price/README|consensus_target_price]](个股一致预期目标价表)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 一致预期日期
- con_target_price: float — 一致预期目标价
- con_target_price_type: int — 一致预期目标价数据分类

## [[raw/gogoal/core_author/README|core_author]](核心研究员表)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- author_id: int — 研究员ID
- author: varchar — 研究员
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- report_year: int — 评选年度
- character_type: int — 研究员特征
- character_description: varchar — 研究员特征描述
- incumbent_status: int — 在职状态

## [[raw/gogoal/crystalball_author/README|crystalball_author]](水晶球奖研究员表)
- author_id: int — 研究员ID
- author: varchar — 研究员
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- report_year: int — 获奖年度
- list_type: int — 榜单类型
- industry_code: int — 水晶球奖行业代码
- industry_name: varchar — 水晶球奖行业名称
- prize_awarded: varchar — 获奖名次
- is_in_team: int — 是否为研究团队

## [[raw/gogoal/distribution/README|distribution]](股票分配历史表)
- company_code: varchar — 公司代码
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- declare_date: date — 公告日期
- distri_year: int — 年度
- distridate_type: varchar — 权益日期类型
- distri_type: varchar — 权益类型
- object_type: varchar — 发放对象类型
- object_desc: varchar — 发放对象
- scheme_type: varchar — 方案类型
- spedistri_number: int — 分配编号
- capbase_date: date — 股本基准日
- cap_base: numeric — 股本基数
- right_recorddate: date — 股权登记日
- xr_xd_date: date — 除权除息日
- last_tradedate: date — 最后交易日
- beftax_maxcashdiv: numeric — 税前红利上限
- beftax_mincashdiv: numeric — 税前红利下限
- aftax_cashdiv: numeric — 税后红利
- aftax_cashdiv_QFII: numeric — QFII税后红利
- cashdiv_startdate: date — 现金红利发放起始日
- cashdiv_enddate: date — 现金红利发放截止日
- allot_ratio: numeric — 配股比例
- allot_price: numeric — 配股价
- stockdiv_ratio: numeric — 送股比例
- trans_ratio: numeric — 转增比例
- suprsv_transratio: numeric — 盈余公积金转增比例
- caprsv_transratio: numeric — 资本公积金转增比例
- bonus_ratio: numeric — 赠股比例
- stock_arrdate: date — 股份到帐日
- list_date: date — 上市日期
- change_ratio: numeric — 拆合缩比例
- buyback_startdate: date — 回购起始日
- buyback_enddate: date — 回购截止日
- ass_replacedate: date — 股改资产置换日
- bdresol_declaredate: date — 股东大会决议公告日
- is_newest: int — 是否最新方案
- rd_desc: varchar(max) — 权息说明
- is_valid: int — 是否有效

## [[raw/gogoal/earnings_adjust/README|earnings_adjust]](报告盈利预测调整表)
- report_id: int — 报告ID 
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- title: varchar — 标题
- report_type: int — 报告类型
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- author: varchar — 研究员姓名
- report_year: int — 预测年度
- current_create_date: date — 本次预测日期
- previous_create_date: date — 上次预测日期
- current_forecast_np: float — 本次预测净利润
- previous_forecast_np: float — 上次预测净利润
- np_adjust_rate: float — 预期净利润调整比率
- np_adjust_mark: int — 预期净利润调整调整标记
- current_forecast_eps: float — 本次预测EPS
- previous_forecast_eps: float — 上次预测EPS
- eps_adjust_rate: float — EPS调整比率
- is_capital_different: int — 本次和上次预测股本是否有差异
- eps_adjust_mark: int — EPS 调整标记
- id: int — GoGoal 系统流水号
- entrytime: datetime — GoGoal 入库时间
- updatetime: datetime — GoGoal 最后更新时间
- tmstamp: int — GoGoal 增量标识

## [[raw/gogoal/fin_main/README|fin_main]](主要财务数据表)
- company_code: varchar — 公司代码 
- stock_code: varchar — 股票代码 
- stock_name: varchar — 股票简称 
- report_type: int — 报表类型
- report_year: int — 报表年度 
- report_quarter: int — 报表期类型
- declare_date: date — 报表发布日期 
- tor: numeric — 营业总收入 
- or: numeric — 营业收入 
- toc: numeric — 营业总成本 
- oc: numeric — 营业成本 
- tp: numeric — 利润总额 
- np: numeric — 净利润 
- np_shareholder: numeric — 归属于母公司所有者的净利润
- np_exeal: numeric — 扣除非经常性损益的净利润
- bas_eps: numeric — 基本每股收益
- dil_eps: numeric — 稀释每股收益
- ta: numeric — 总资产
- tl: numeric — 总负债
- tse_parent: numeric — 归属于母公司所有者权益（或股东权益）合计
- tse: numeric — 所有者权益（或股东权益）合计
- tlse: numeric — 负债和所有者（或股东权益）合计
- ncfoa: numeric — 经营活动产生的现金流量净额 
- ncfia: numeric — 投资活动产生的现金流量净额 
- ncffa: numeric — 筹资活动产生的现金流量净额 

## [[raw/gogoal/gogoal_rating/README|gogoal_rating]](Go-Goal评级表)
- gg_rating_code: varchar — Go-Goal评级代码
- gg_rating_content: varchar — Go-Goal评级内容
- gg_rating_strength: varchar — Go-Goal评级强度

## [[raw/gogoal/idx_constituents/README|idx_constituents]](指数成分股表)
- index_code: varchar — 指数代码
- index_name: varchar — 指数简称
- stock_code: varchar — 入选股票代码
- stock_name : varchar — 股票简称
- into_date: date — 入选日期
- out_date: date — 剔除日期
- use_status: int — 使用状态
- first_entrydate: date — 首次入库日期
- out_declaredate: date — 剔除公告日
- is_valid: int — 是否有效

## [[raw/gogoal/indus_categories/README|indus_categories]](行业分类标准表)
- standard_code: varchar — 行业分类标准代码
- standard_name: varchar — 行业分类标准名称
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- industry_price_code: varchar — 行业行情代码
- use_status: int — 使用状态

## [[raw/gogoal/indus_constituents/README|indus_constituents]](行业成分股表)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- standard_code: varchar — 分类标准代码
- standard_name: varchar — 分类标准名称
- into_date: date — 入选日期
- out_date: date — 剔除日期
- use_status: int — 是否最新成分股

## [[raw/gogoal/new_fortune_author/README|new_fortune_author]](新财富研究员表)
- author_id: int — 研究员ID
- author: varchar — 研究员
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- report_year: int — 获奖年度
- industry_code: varchar — 新财富行业代码
- industry_name: varchar — 新财富行业名称
- prize_awarded: int — 获奖名次
- is_in_team: int  — 是否为研究团队

## [[raw/gogoal/organ_forecast/README|organ_forecast]](核心机构指数/行业预期表)
- group_code: varchar — 组合代码
- group_name : varchar — 组合简称
- group_type: int — 组合类型
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- con_date: date — 一致预期日期
- con_year: int — 一致预期年度
- pei: float — 组合预期变动指数
- con_np: float — 一致预期净利润
- con_pe: float — 一致预期市盈率

## [[raw/gogoal/organ_info/README|organ_info]](机构信息表)
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- py_organ_name: varchar — 机构拼音
- organ_type: int — 机构分类
- is_con_forecast_organ: int — 是否一致预期选用机构
- is_over_50_reports: int — 是否一年内撰写报告50篇以上
- is_hk_reports_organ: int — 是否港股报告撰写机构
- organ_full_name: varchar — 机构全称
- is_foreign_organ: int — 是否外资机构
- uscc: varchar — 统一社会信用代码

## [[raw/gogoal/perf_express/README|perf_express]](业绩快报表)
- company_code: varchar — 公司代码 
- stock_code: varchar — 股票代码 
- stock_name: varchar — 股票简称 
- report_period: int — 快报类型
- report_year: int — 年度 
- declare_date: datetime — 公告日期 
- content: varchar — 快报描述 
- tor: float — 营业收入
- tor_grate_yoy: float — 营业收入同比 
- op: float — 营业利润
- op_grate_yoy: float — 营业利润同比 
- tp: float — 利润总额
- tp_grate_yoy: float — 利润总额同比 
- np: float — 净利润
- np_grate_yoy: float — 净利润同比 
- eps: float — 每股收益
- eps_grate_yoy: float — 每股收益同比 
- roe: float — 加权平均净资产收益率 
- roe_grate_yoy: float — 加权平均净资产收益率同比 
- ta: float — 总资产
- ta_grate_yoy: float — 总资产同比 
- na: float — 净资产
- na_grate_yoy: float — 净资产同比 
- na_ps: float — 每股净资产
- na_ps_grate_yoy: float — 每股净资产同比 
- tc: float — 总股本
- tc_grate_yoy: float — 总股本同比 
- chg_reason: varchar — 业绩变动原因 
- sequence: varchar — 序列
- is_valid: int — 是否是有效数据 
- kfnp: float — 扣除非经常性损益后的净利润

## [[raw/gogoal/perf_forecast/README|perf_forecast]](业绩预告表)
- company_code: varchar — 公司代码 
- stock_code: varchar — 股票代码 
- stock_name: varchar — 股票简称 
- announce_type: int — 公告类型
- report_year: int — 预测年度 
- report_period: int — 预测周期
- declare_date: datetime — 公告日期 
- tor_ceiling: float — 营业收入上限
- tor_floor: float — 营业收入下限
- tor_rate_ceiling: float — 营业收入增长幅度上限 
- tor_rate_floor: float — 营业收入增长幅度下限 
- tor_description: varchar — 营业收入简述 
- op_ceiling: float — 主营业务利润上限
- op_floor: float — 主营业务利润下限
- op_rate_ceiling: float — 主营业务利润增长幅度上限 
- op_rate_floor: float — 主营业务利润增长幅度下限 
- op_description: varchar — 主营业务利润简述 
- np_ceiling: float — 净利润上限
- np_floor: float — 净利润下限
- np_rate_ceiling: float — 净利润增长幅度上限 
- np_rate_floor: float — 净利润增长幅度下限 
- np_type: int — 净利润类型
- np_description: varchar — 净利润简述 
- eps_ceiling: float — EPS上限
- eps_floor: float — EPS下限
- eps_rate_ceiling: float — EPS增长幅度上限 
- eps_rate_floor: float — EPS增长幅度下限 
- eps_type: int — EPS类型
- eps_description: varchar — EPS简述 
- chg_reason: varchar — 业绩变动原因 
- sequence: varchar — 序列
- is_valid: int — 是否有效
- kcnp_ceiling: numeric — 扣非净利润预测(上限)
- kcnp_rate_ceiling: numeric — 扣非净利润预测增长预测(上限)
- kcnp_mark_ceiling: varchar — 扣非净利润预测标记(上限)
- kcnp_floor: numeric — 扣非净利润预测(下限)
- kcnp_rate_floor: numeric — 扣非净利润预测增长比例(下限)
- kcnp_mark_floor: varchar — 扣非净利润预测标记(下限)

## [[raw/gogoal/prob_below/README|prob_below]](可能低预期信息提示表)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- report_year: int — 报表年度
- report_quarter: int — 报表季度
- declare_date: date — 公告日期
- information_code: varchar — 信息类别代码
- information_type: varchar — 信息类别描述
- information_description: varchar — 信息描述

## [[raw/gogoal/prob_excess/README|prob_excess]](可能超预期信息提示表)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- report_year: int — 报告年度
- report_quarter: int — 报表季度
- declare_date: date — 公告日期
- information_code: int — 信息类别代码
- information_type: varchar — 信息类别描述
- information_description: varchar — 信息描述

## [[raw/gogoal/rating_adjust/README|rating_adjust]](报告评级调整表)
- report_id: int — 报告ID 
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- title: varchar — 标题
- report_type: int — 报告类型
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- author: varchar — 研究员姓名
- current_create_date: date — 本次评级日期
- previous_create_date: date — 上次评级日期
- current_gg_rating: varchar — 本次GO-GOAL评级
- previous_gg_rating: varchar — 上次GO-GOAL评级
- rating_adjust_mark : int — GO-GOAL评级调整标记

## [[raw/gogoal/rating_compare/README|rating_compare]](卖方评级对照表)
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- organ_rating_code: varchar — 卖方评级代码
- organ_rating_content: varchar — 卖方评级内容
- gg_rating_code: varchar — Go-Goal评级代码
- gg_rating_content: varchar — Go-Goal评级内容

## [[raw/gogoal/report/README|report]](卖方预测数据表)
- report_id: int — 报告ID
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- title: varchar — 标题
- report_type: int — 报告类型
- reliability: int — 非个股报告可信度
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- author_name: varchar — 作者姓名
- create_date: date — 撰写日期
- report_year: int — 预测年度
- report_quarter: int — 预测报表期
- forecast_or: float — 预测营业收入
- forecast_op: float — 预测营业利润
- forecast_tp: float — 预测利润总额
- forecast_np: float — 预测净利润
- forecast_eps: float — 预测每股收益
- forecast_dps: float — 预测每股股息
- forecast_rd: float — 预测股息率
- forecast_pe: float — 预测市盈率
- forecast_roe: float — 预测净资产收益率
- forecast_ev_ebitda: float — EV/EBITDA
- organ_rating_code: varchar — 卖方评级代码
- organ_rating_content: varchar — 卖方评级内容
- gg_rating_code: varchar — Go-Goal评级代码
- gg_rating_content: varchar — Go-Goal评级内容
- target_price_ceiling: float — 最高目标价
- target_price_floor: float — 最低目标价
- current_price: float — 当前价格
- refered_capital: float — 报告参考股本
- is_capital_change: int — 是否预测有股本变动
- currency: varchar — 币种
- settlement_date: varchar — 港股结算日
- language: int — 研报用语
- attention: varchar — 机构关注度
- id: int — GoGoal 系统流水号
- entrytime: datetime — GoGoal 入库时间
- updatetime: datetime — GoGoal 最后更新时间
- tmstamp: int — GoGoal 增量标识

## [[raw/gogoal/report_author/README|report_author]](研报与研究员对应表)
- report_id: int — 报告ID
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- author_id: int — 研究员ID
- author: varchar — 研究员姓名
- is_main: int — 是否主撰写人
- rank: int — 作者位序
- author_number: int — 作者数量

## [[raw/gogoal/report_capital/README|report_capital]](报告股本表)
- report_id: int — 报告ID
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- title: varchar — 标题
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- author: varchar — 研究员姓名
- create_date: date — 撰写日期
- report_year: int — 预测年度
- report_capital: float — 报告股本
- real_capital: float — 财报股本
- is_capital_change: int — 是否预测有股本变动

## [[raw/gogoal/report_event/README|report_event]](报告事件提示表)
- report_id: int — 报告ID
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- title: varchar — 标题
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- author_name: varchar — 研究员姓名
- create_date: date — 撰写日期
- event_type: int — 事件类型
- event_name: varchar — 事件名称
- is_capital_change: int — 是否预测有股本变动
- id: int — GoGoal 系统流水号
- entrytime: datetime — GoGoal 入库时间
- updatetime: datetime — GoGoal 最后更新时间
- tmstamp: int — GoGoal 增量标识

## [[raw/gogoal/report_reliability/README|report_reliability]](非个股报告数据可信度)
- report_id: int — 报告ID
- reliability: int — 可信度级别

## [[raw/gogoal/report_type/README|report_type]](报告分类表)
- report_type: int — 报告类型代码
- report_type_content: varchar — 报告类型内容
- is_provide_data: int — 是否提供预测数据

## [[raw/gogoal/risk_ann/README|risk_ann]](公告风险标签)
- label_item: varchar — 标签项
- label_name: varchar — 标签项名称
- label_code: varchar — 标签代码
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- trade_date: datetime — 统计日
- report_date: date — 报表期
- title: varchar — 标题
- ann_type: varchar — 监管问询类型（公告类型）
- event_type: varchar — 事件类型
- holding_amount: numeric — 持股数量
- pledge_ratio: numeric — 大股东累计质押占所持有比例
- pledge_amount: numeric — 质押或冻结的股份数量
- reduce_times: numeric — 减持次数
- reduce_amount: numeric — 累计减持股数
- rank: int — 排序
- is_valid: int — 是否有效

## [[raw/gogoal/risk_delisting/README|risk_delisting]](退市风险标签)
- label_item: varchar — 标签项
- label_name: varchar — 标签项名称
- label_code: varchar — 标签代码
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- trade_date: datetime — 统计日
- report_date: date — 报表期
- change_reason: varchar — 变更原因
- notice_type: varchar — 交易提示类型
- audit_opinions: varchar — 审计意见
- is_valid: int — 是否有效

## [[raw/gogoal/risk_dflt/README|risk_dflt]](违约风险标签)
- label_item: varchar — 标签项
- label_name: varchar — 标签项名称
- label_code: varchar — 标签代码
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- trade_date: datetime — 统计日
- report_date: date — 报表期
- title: varchar — 标题
- is_valid: int — 是否有效

## [[raw/gogoal/risk_mgmt/README|risk_mgmt]](经营风险标签)
- label_item: varchar — 标签项
- label_name: varchar — 标签项名称
- label_code: varchar — 标签代码
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- trade_date: datetime — 统计日
- report_date: date — 报表期
- inv_na: numeric — 存货/净资产
- goodwill_na: numeric — 商誉/净资产
- other_rec_na: numeric — 其他应收款（合计）/净资产
- score: numeric — 确定性总评分
- debt_asset_ratio: numeric — 最新财报资产负债率
- int_multiplier: numeric — 已获利息倍数
- quick_ratio: numeric — 速动比率
- profit_score: numeric — 业绩评分
- is_valid: int — 是否有效

## [[raw/gogoal/risk_perf/README|risk_perf]](业绩风险标签)
- label_item: varchar — 标签项
- label_name: varchar — 标签项名称
- label_code: varchar — 标签代码
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- trade_date: datetime — 统计日
- report_date: date — 报表期
- np_ceiling_rate: numeric — 净利润上限增速
- np_floor_rate: numeric — 净利润下限增速
- np_rate_ceiling_rate: numeric — 本次净利润增速上限较上次净利润增速上限的增长幅度
- np_rate_floor_rate: numeric — 本次净利润增速下限较上次净利润增速下限的增长幅度
- con_np_d3: numeric — 发布日前3个交易日一致预期净利润
- np_ceiling: numeric — 净利润上限
- np_floor: numeric — 净利润下限
- np_express: numeric — 快报净利润
- radar_code: varchar — 雷达信息代码
- radar_name: varchar — 雷达信息代码名称
- is_valid: int — 是否有效

## [[raw/gogoal/sentiment_adjust_speed_citic/README|sentiment_adjust_speed_citic]](中信行业调整速度和广度)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- con_date: date — 预测日期
- con_year: int — 预测年度
- adjust_speed_10d_1: numeric — 行业10日综合调整速度(算法1)
- adjust_speed_10d_2: numeric — 行业10日综合调整速度(算法2)
- adjust_speed_25d_1: numeric — 行业25日综合调整速度(算法1)
- adjust_speed_25d_2: numeric — 行业25日综合调整速度(算法2)
- up_speed_10d_1: numeric — 行业10日上调速度(算法1)
- up_speed_10d_2: numeric — 行业10日上调速度(算法2)
- up_speed_25d_1: numeric — 行业25日上调速度(算法1)
- up_speed_25d_2: numeric — 行业25日上调速度(算法2)
- down_speed_10d_1: numeric — 行业10日下调速度(算法1)
- down_speed_10d_2: numeric — 行业10日下调速度(算法2)
- down_speed_25d_1: numeric — 行业25日下调速度(算法1)
- down_speed_25d_2: numeric — 行业25日下调速度(算法2)
- speed_dev_10d_1: numeric — 行业10日调整速度偏差(算法1)
- speed_dev_10d_2: numeric — 行业10日调整速度偏差(算法2)
- speed_dev_25d_1: numeric — 行业25日调整速度偏差(算法1)
- speed_dev_25d_2: numeric — 行业25日调整速度偏差(算法2)
- adjust_width_10d: numeric — 行业10日综合调整广度
- adjust_width_25d: numeric — 行业25日综合调整广度
- up_width_10d: numeric — 行业10日上调广度
- up_width_25d: numeric — 行业25日上调广度
- down_width_10d: numeric — 行业10日下调广度
- down_width_25d: numeric — 行业25日下调广度
- width_dev_10d: numeric — 行业10日调整广度偏差
- width_dev_25d: numeric — 行业25日调整广度偏差

## [[raw/gogoal/sentiment_adjust_speed_idx/README|sentiment_adjust_speed_idx]](指数调整速度和广度)
- index_code: varchar — 指数代码
- index_name: varchar — 指数简称
- con_date: date — 预测日期
- con_year: int — 预测年度
- adjust_speed_10d_1: numeric — 指数10日综合调整速度(算法1)
- adjust_speed_10d_2: numeric — 指数10日综合调整速度(算法2)
- adjust_speed_25d_1: numeric — 指数25日综合调整速度(算法1)
- adjust_speed_25d_2: numeric — 指数25日综合调整速度(算法2)
- up_speed_10d_1: numeric — 指数10日上调速度(算法1)
- up_speed_10d_2: numeric — 指数10日上调速度(算法2)
- up_speed_25d_1: numeric — 指数25日上调速度(算法1)
- up_speed_25d_2: numeric — 指数25日上调速度(算法2)
- down_speed_10d_1: numeric — 指数10日下调速度(算法1)
- down_speed_10d_2: numeric — 指数10日下调速度(算法2)
- down_speed_25d_1: numeric — 指数25日下调速度(算法1)
- down_speed_25d_2: numeric — 指数25日下调速度(算法2)
- speed_dev_10d_1: numeric — 指数10日调整速度偏差(算法1)
- speed_dev_10d_2: numeric — 指数10日调整速度偏差(算法2)
- speed_dev_25d_1: numeric — 指数25日调整速度偏差(算法1)
- speed_dev_25d_2: numeric — 指数25日调整速度偏差(算法2)
- adjust_width_10d: numeric — 指数10日综合调整广度
- adjust_width_25d: numeric — 指数25日综合调整广度
- up_width_10d: numeric — 指数10日上调广度
- up_width_25d: numeric — 指数25日上调广度
- down_width_10d: numeric — 指数10日下调广度
- down_width_25d: numeric — 指数25日下调广度
- width_dev_10d: numeric — 指数10日调整广度偏差
- width_dev_25d: numeric — 指数25日调整广度偏差

## [[raw/gogoal/sentiment_adjust_speed_sw/README|sentiment_adjust_speed_sw]](申万行业调整速度和广度)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- con_date: date — 预测日期
- con_year: int — 预测年度
- adjust_speed_10d_1: numeric — 行业10日综合调整速度(算法1)
- adjust_speed_10d_2: numeric — 行业10日综合调整速度(算法2)
- adjust_speed_25d_1: numeric — 行业25日综合调整速度(算法1)
- adjust_speed_25d_2: numeric — 行业25日综合调整速度(算法2)
- up_speed_10d_1: numeric — 行业10日上调速度(算法1)
- up_speed_10d_2: numeric — 行业10日上调速度(算法2)
- up_speed_25d_1: numeric — 行业25日上调速度(算法1)
- up_speed_25d_2: numeric — 行业25日上调速度(算法2)
- down_speed_10d_1: numeric — 行业10日下调速度(算法1)
- down_speed_10d_2: numeric — 行业10日下调速度(算法2)
- down_speed_25d_1: numeric — 行业25日下调速度(算法1)
- down_speed_25d_2: numeric — 行业25日下调速度(算法2)
- speed_dev_10d_1: numeric — 行业10日调整速度偏差(算法1)
- speed_dev_10d_2: numeric — 行业10日调整速度偏差(算法2)
- speed_dev_25d_1: numeric — 行业25日调整速度偏差(算法1)
- speed_dev_25d_2: numeric — 行业25日调整速度偏差(算法2)
- adjust_width_10d: numeric — 行业10日综合调整广度
- adjust_width_25d: numeric — 行业25日综合调整广度
- up_width_10d: numeric — 行业10日上调广度
- up_width_25d: numeric — 行业25日上调广度
- down_width_10d: numeric — 行业10日下调广度
- down_width_25d: numeric — 行业25日下调广度
- width_dev_10d: numeric — 行业10日调整广度偏差
- width_dev_25d: numeric — 行业25日调整广度偏差

## [[raw/gogoal/sentiment_con_dev/README|sentiment_con_dev]](个股一致预期标准差和偏离度)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 预测日期
- con_year: int — 预测年度
- eps_std_5d: numeric — 个股5日一致预期每股收益标准差
- eps_std_25d: numeric — 个股25日一致预期每股收益标准差
- eps_std_75d: numeric — 个股75日一致预期每股收益标准差
- np_std_5d: numeric — 个股5日一致预期净利润标准差
- np_std_25d: numeric — 个股25日一致预期净利润标准差
- np_std_75d: numeric — 个股75日一致预期净利润标准差
- pb_std_5d: numeric — 个股5日一致预期市净率标准差
- pb_std_25d: numeric — 个股25日一致预期市净率标准差
- pb_std_75d: numeric — 个股75日一致预期市净率标准差
- pe_std_5d: numeric — 个股5日一致预期市盈率标准差
- pe_std_25d: numeric — 个股25日一致预期市盈率标准差
- pe_std_75d: numeric — 个股75日一致预期市盈率标准差
- eps_dev_5d: numeric — 个股5日一致预期每股收益偏离度
- eps_dev_25d: numeric — 个股25日一致预期每股收益偏离度
- eps_dev_75d: numeric — 个股75日一致预期每股收益偏离度
- np_dev_5d: numeric — 个股5日一致预期净利润偏离度
- np_dev_25d: numeric — 个股25日一致预期净利润偏离度
- np_dev_75d: numeric — 个股75日一致预期净利润偏离度
- pb_dev_5d: numeric — 个股5日一致预期市净率偏离度
- pb_dev_25d: numeric — 个股25日一致预期市净率偏离度
- pb_dev_75d: numeric — 个股75日一致预期市净率偏离度
- pe_dev_5d: numeric — 个股5日一致预期市盈率偏离度
- pe_dev_25d: numeric — 个股25日一致预期市盈率偏离度
- pe_dev_75d: numeric — 个股75日一致预期市盈率偏离度

## [[raw/gogoal/sentiment_con_dev_citic/README|sentiment_con_dev_citic]](中信行业一致预期标准差和偏离度)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- index_code: varchar — 指数代码
- con_date: date — 预测日期
- con_year: int — 预测年度
- pei_std_5d: numeric — 行业5日PEI标准差
- pei_std_25d: numeric — 行业25日PEI标准差
- pei_std_75d: numeric — 行业75日PEI标准差
- pb_std_5d: numeric — 行业5日一致预期市净率标准差
- pb_std_25d: numeric — 行业25日一致预期市净率标准差
- pb_std_75d: numeric — 行业75日一致预期市净率标准差
- pe_std_5d: numeric — 行业5日一致预期市盈率标准差
- pe_std_25d: numeric — 行业25日一致预期市盈率标准差
- pe_std_75d: numeric — 行业75日一致预期市盈率标准差
- pei_dev_5d: numeric — 行业5日PEI偏离度
- pei_dev_25d: numeric — 行业25日PEI偏离度
- pei_dev_75d: numeric — 行业75日PEI偏离度
- pb_dev_5d: numeric — 行业5日一致预期市净率偏离度
- pb_dev_25d: numeric — 行业25日一致预期市净率偏离度
- pb_dev_75d: numeric — 行业75日一致预期市净率偏离度
- pe_dev_5d: numeric — 行业5日一致预期市盈率偏离度
- pe_dev_25d: numeric — 行业25日一致预期市盈率偏离度
- pe_dev_75d: numeric — 行业75日一致预期市盈率偏离度

## [[raw/gogoal/sentiment_con_dev_idx/README|sentiment_con_dev_idx]](指数一致预期标准差和偏离度)
- index_code: varchar — 指数代码
- index_name: varchar — 指数简称
- con_date: date — 预测日期
- con_year: int — 预测年度
- pei_std_5d: numeric — 指数5日PEI标准差
- pei_std_25d: numeric — 指数25日PEI标准差
- pei_std_75d: numeric — 指数75日PEI标准差
- pb_std_5d: numeric — 指数5日一致预期市净率标准差
- pb_std_25d: numeric — 指数25日一致预期市净率标准差
- pb_std_75d: numeric — 指数75日一致预期市净率标准差
- pe_std_5d: numeric — 指数5日一致预期市盈率标准差
- pe_std_25d: numeric — 指数25日一致预期市盈率标准差
- pe_std_75d: numeric — 指数75日一致预期市盈率标准差
- pei_dev_5d: numeric — 指数5日PEI偏离度
- pei_dev_25d: numeric — 指数25日PEI偏离度
- pei_dev_75d: numeric — 指数75日PEI偏离度
- pb_dev_5d: numeric — 指数5日一致预期市净率偏离度
- pb_dev_25d: numeric — 指数25日一致预期市净率偏离度
- pb_dev_75d: numeric — 指数75日一致预期市净率偏离度
- pe_dev_5d: numeric — 指数5日一致预期市盈率偏离度
- pe_dev_25d: numeric — 指数25日一致预期市盈率偏离度
- pe_dev_75d: numeric — 指数75日一致预期市盈率偏离度

## [[raw/gogoal/sentiment_con_dev_roll/README|sentiment_con_dev_roll]](个股一致预期标准差和偏离度（滚动）)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 预测日期
- eps_std_roll_5d: numeric — 个股5日一致预期滚动每股收益标准差
- eps_std_roll_25d: numeric — 个股25日一致预期滚动每股收益标准差
- eps_std_roll_75d: numeric — 个股75日一致预期滚动每股收益标准差
- np_std_roll_5d: numeric — 个股5日一致预期滚动净利润标准差
- np_std_roll_25d: numeric — 个股25日一致预期滚动净利润标准差
- np_std_roll_75d: numeric — 个股75日一致预期滚动净利润标准差
- pb_std_roll_5d: numeric — 个股5日一致预期滚动市净率标准差
- pb_std_roll_25d: numeric — 个股25日一致预期滚动市净率标准差
- pb_std_roll_75d: numeric — 个股75日一致预期滚动市净率标准差
- pe_std_roll_5d: numeric — 个股5日一致预期滚动市盈率标准差
- pe_std_roll_25d: numeric — 个股25日一致预期滚动市盈率标准差
- pe_std_roll_75d: numeric — 个股75日一致预期滚动市盈率标准差
- eps_dev_roll_5d: numeric — 个股5日一致预期滚动每股收益偏离度
- eps_dev_roll_25d: numeric — 个股25日一致预期滚动每股收益偏离度
- eps_dev_roll_75d: numeric — 个股75日一致预期滚动每股收益偏离度
- np_dev_roll_5d: numeric — 个股5日一致预期滚动净利润偏离度
- np_dev_roll_25d: numeric — 个股25日一致预期滚动净利润偏离度
- np_dev_roll_75d: numeric — 个股75日一致预期滚动净利润偏离度
- pb_dev_roll_5d: numeric — 个股5日一致预期滚动市净率偏离度
- pb_dev_roll_25d: numeric — 个股25日一致预期滚动市净率偏离度
- pb_dev_roll_75d: numeric — 个股75日一致预期滚动市净率偏离度
- pe_dev_roll_5d: numeric — 个股5日一致预期滚动市盈率偏离度
- pe_dev_roll_25d: numeric — 个股25日一致预期滚动市盈率偏离度
- pe_dev_roll_75d: numeric — 个股75日一致预期滚动市盈率偏离度

## [[raw/gogoal/sentiment_con_dev_roll_citic/README|sentiment_con_dev_roll_citic]](中信行业一致预期标准差和偏离度（滚动）)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- index_code: varchar — 指数代码
- con_date: date — 预测日期
- eps_std_roll_5d: int — 行业5日一致预期滚动每股收益标准差
- eps_std_roll_25d: numeric — 行业25日一致预期滚动每股收益标准差
- eps_std_roll_75d: numeric — 行业75日一致预期滚动每股收益标准差
- np_std_roll_5d: numeric — 行业5日一致预期滚动净利润标准差
- np_std_roll_25d: numeric — 行业25日一致预期滚动净利润标准差
- np_std_roll_75d: numeric — 行业75日一致预期滚动净利润标准差
- pb_std_roll_5d: numeric — 行业5日一致预期滚动市净率标准差
- pb_std_roll_25d: numeric — 行业25日一致预期滚动市净率标准差
- pb_std_roll_75d: numeric — 行业75日一致预期滚动市净率标准差
- pe_std_roll_5d: numeric — 行业5日一致预期滚动市盈率标准差
- pe_std_roll_25d: numeric — 行业25日一致预期滚动市盈率标准差
- pe_std_roll_75d: numeric — 行业75日一致预期滚动市盈率标准差
- eps_dev_roll_5d: numeric — 行业5日一致预期滚动每股收益偏离度
- eps_dev_roll_25d: numeric — 行业25日一致预期滚动每股收益偏离度
- eps_dev_roll_75d: numeric — 行业75日一致预期滚动每股收益偏离度
- np_dev_roll_5d: numeric — 行业5日一致预期滚动净利润偏离度
- np_dev_roll_25d: numeric — 行业25日一致预期滚动净利润偏离度
- np_dev_roll_75d: numeric — 行业75日一致预期滚动净利润偏离度
- pb_dev_roll_5d: numeric — 行业5日一致预期滚动市净率偏离度
- pb_dev_roll_25d: numeric — 行业25日一致预期滚动市净率偏离度
- pb_dev_roll_75d: numeric — 行业75日一致预期滚动市净率偏离度
- pe_dev_roll_5d: numeric — 行业5日一致预期滚动市盈率偏离度
- pe_dev_roll_25d: numeric — 行业25日一致预期滚动市盈率偏离度
- pe_dev_roll_75d: numeric — 行业75日一致预期滚动市盈率偏离度

## [[raw/gogoal/sentiment_con_dev_roll_idx/README|sentiment_con_dev_roll_idx]](指数一致预期标准差和偏离度（滚动）)
- index_code: varchar — 指数代码
- index_name: varchar — 指数简称
- con_date: date — 预测日期
- eps_std_roll_5d: numeric — 指数5日一致预期滚动每股收益标准差
- eps_std_roll_25d: numeric — 指数25日一致预期滚动每股收益标准差
- eps_std_roll_75d: numeric — 指数75日一致预期滚动每股收益标准差
- np_std_roll_5d: numeric — 指数5日一致预期滚动净利润标准差
- np_std_roll_25d: numeric — 指数25日一致预期滚动净利润标准差
- np_std_roll_75d: numeric — 指数75日一致预期滚动净利润标准差
- pb_std_roll_5d: numeric — 指数5日一致预期滚动市净率标准差
- pb_std_roll_25d: numeric — 指数25日一致预期滚动市净率标准差
- pb_std_roll_75d: numeric — 指数75日一致预期滚动市净率标准差
- pe_std_roll_5d: numeric — 指数5日一致预期滚动市盈率标准差
- pe_std_roll_25d: numeric — 指数25日一致预期滚动市盈率标准差
- pe_std_roll_75d: numeric — 指数75日一致预期滚动市盈率标准差
- eps_dev_roll_5d: numeric — 指数5日一致预期滚动每股收益偏离度
- eps_dev_roll_25d: numeric — 指数25日一致预期滚动每股收益偏离度
- eps_dev_roll_75d: numeric — 指数75日一致预期滚动每股收益偏离度
- np_dev_roll_5d: numeric — 指数5日一致预期滚动净利润偏离度
- np_dev_roll_25d: numeric — 指数25日一致预期滚动净利润偏离度
- np_dev_roll_75d: numeric — 指数75日一致预期滚动净利润偏离度
- pb_dev_roll_5d: numeric — 指数5日一致预期滚动市净率偏离度
- pb_dev_roll_25d: numeric — 指数25日一致预期滚动市净率偏离度
- pb_dev_roll_75d: numeric — 指数75日一致预期滚动市净率偏离度
- pe_dev_roll_5d: numeric — 指数5日一致预期滚动市盈率偏离度
- pe_dev_roll_25d: numeric — 指数25日一致预期滚动市盈率偏离度
- pe_dev_roll_75d: numeric — 指数75日一致预期滚动市盈率偏离度

## [[raw/gogoal/sentiment_con_dev_roll_sw/README|sentiment_con_dev_roll_sw]](申万行业一致预期标准差和偏离度（滚动）)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- index_code: varchar — 指数代码
- con_date: date — 预测日期
- eps_std_roll_5d: int — 行业5日一致预期滚动每股收益标准差
- eps_std_roll_25d: numeric — 行业25日一致预期滚动每股收益标准差
- eps_std_roll_75d: numeric — 行业75日一致预期滚动每股收益标准差
- np_std_roll_5d: numeric — 行业5日一致预期滚动净利润标准差
- np_std_roll_25d: numeric — 行业25日一致预期滚动净利润标准差
- np_std_roll_75d: numeric — 行业75日一致预期滚动净利润标准差
- pb_std_roll_5d: numeric — 行业5日一致预期滚动市净率标准差
- pb_std_roll_25d: numeric — 行业25日一致预期滚动市净率标准差
- pb_std_roll_75d: numeric — 行业75日一致预期滚动市净率标准差
- pe_std_roll_5d: numeric — 行业5日一致预期滚动市盈率标准差
- pe_std_roll_25d: numeric — 行业25日一致预期滚动市盈率标准差
- pe_std_roll_75d: numeric — 行业75日一致预期滚动市盈率标准差
- eps_dev_roll_5d: numeric — 行业5日一致预期滚动每股收益偏离度
- eps_dev_roll_25d: numeric — 行业25日一致预期滚动每股收益偏离度
- eps_dev_roll_75d: numeric — 行业75日一致预期滚动每股收益偏离度
- np_dev_roll_5d: numeric — 行业5日一致预期滚动净利润偏离度
- np_dev_roll_25d: numeric — 行业25日一致预期滚动净利润偏离度
- np_dev_roll_75d: numeric — 行业75日一致预期滚动净利润偏离度
- pb_dev_roll_5d: numeric — 行业5日一致预期滚动市净率偏离度
- pb_dev_roll_25d: numeric — 行业25日一致预期滚动市净率偏离度
- pb_dev_roll_75d: numeric — 行业75日一致预期滚动市净率偏离度
- pe_dev_roll_5d: numeric — 行业5日一致预期滚动市盈率偏离度
- pe_dev_roll_25d: numeric — 行业25日一致预期滚动市盈率偏离度
- pe_dev_roll_75d: numeric — 行业75日一致预期滚动市盈率偏离度

## [[raw/gogoal/sentiment_con_dev_sw/README|sentiment_con_dev_sw]](申万行业一致预期标准差和偏离度)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- index_code: varchar — 指数代码
- con_date: date — 预测日期
- con_year: int — 预测年度
- pei_std_5d: numeric — 行业5日PEI标准差
- pei_std_25d: numeric — 行业25日PEI标准差
- pei_std_75d: numeric — 行业75日PEI标准差
- pb_std_5d: numeric — 行业5日一致预期市净率标准差
- pb_std_25d: numeric — 行业25日一致预期市净率标准差
- pb_std_75d: numeric — 行业75日一致预期市净率标准差
- pe_std_5d: numeric — 行业5日一致预期市盈率标准差
- pe_std_25d: numeric — 行业25日一致预期市盈率标准差
- pe_std_75d: numeric — 行业75日一致预期市盈率标准差
- pei_dev_5d: numeric — 行业5日PEI偏离度
- pei_dev_25d: numeric — 行业25日PEI偏离度
- pei_dev_75d: numeric — 行业75日PEI偏离度
- pb_dev_5d: numeric — 行业5日一致预期市净率偏离度
- pb_dev_25d: numeric — 行业25日一致预期市净率偏离度
- pb_dev_75d: numeric — 行业75日一致预期市净率偏离度
- pe_dev_5d: numeric — 行业5日一致预期市盈率偏离度
- pe_dev_25d: numeric — 行业25日一致预期市盈率偏离度
- pe_dev_75d: numeric — 行业75日一致预期市盈率偏离度

## [[raw/gogoal/sentiment_conf/README|sentiment_conf]](个股市场信心)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 预测日期
- con_year: int — 预测年度
- market_conf_5d: numeric — 个股5日市场信心
- market_conf_10d: numeric — 个股10日市场信心
- market_conf_15d: numeric — 个股15日市场信心
- market_conf_25d: numeric — 个股25日市场信心
- market_conf_75d: numeric — 个股75日市场信心
- optimism_conf_5d: numeric — 个股5日乐观者信心
- optimism_conf_10d: numeric — 个股10日乐观者信心
- optimism_conf_15d: numeric — 个股15日乐观者信心
- optimism_conf_25d: numeric — 个股25日乐观者信心
- optimism_conf_75d: numeric — 个股75日乐观者信心
- pessimism_conf_5d: numeric — 个股5日悲观者信心
- pessimism_conf_10d: numeric — 个股10日悲观者信心
- pessimism_conf_15d: numeric — 个股15日悲观者信心
- pessimism_conf_25d: numeric — 个股25日悲观者信心
- pessimism_conf_75d: numeric — 个股75日悲观者信心

## [[raw/gogoal/sentiment_conf_citic/README|sentiment_conf_citic]](中信行业市场信心)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- index_code: varchar — 指数代码
- con_date: date — 预测日期
- con_year: int — 预测年度
- market_conf_5d: numeric — 行业5日市场信心
- market_conf_10d: numeric — 行业10日市场信心
- market_conf_15d: numeric — 行业15日市场信心
- market_conf_25d: numeric — 行业25日市场信心
- market_conf_75d: numeric — 行业75日市场信心

## [[raw/gogoal/sentiment_conf_idx/README|sentiment_conf_idx]](指数市场信心)
- index_code: varchar — 指数代码
- index_name: varchar — 指数简称
- con_date: date — 预测日期
- con_year: int — 预测年度
- market_conf_5d: numeric — 指数5日市场信心
- market_conf_10d: numeric — 指数10日市场信心
- market_conf_15d: numeric — 指数15日市场信心
- market_conf_25d: numeric — 指数25日市场信心
- market_conf_75d: numeric — 指数75日市场信心

## [[raw/gogoal/sentiment_conf_sw/README|sentiment_conf_sw]](申万行业市场信心)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- index_code: varchar — 指数代码
- con_date: date — 预测日期
- con_year: int — 预测年度
- market_conf_5d: numeric — 行业5日市场信心
- market_conf_10d: numeric — 行业10日市场信心
- market_conf_15d: numeric — 行业15日市场信心
- market_conf_25d: numeric — 行业25日市场信心
- market_conf_75d: numeric — 行业75日市场信心

## [[raw/gogoal/sentiment_const_adjust_citic/README|sentiment_const_adjust_citic]](中信行业成分股盈利预测调整)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- index_code: varchar — 指数代码
- con_date: date — 预测日期
- con_year: int — 预测年度
- revise_up_ratio_10d: numeric — 行业10日成分股上调比例
- revise_up_ratio_25d: numeric — 行业25日成分股上调比例
- revise_up_ratio_75d: numeric — 行业75日成分股上调比例
- revise_down_ratio_10d: numeric — 行业10日成分股下调比例
- revise_down_ratio_25d: numeric — 行业25日成分股下调比例
- revise_down_ratio_75d: numeric — 行业75日成分股下调比例
- revise_ratio_10d: numeric — 行业10日成分股预测修订比率
- revise_ratio_25d: numeric — 行业25日成分股预测修订比率
- revise_ratio_75d: numeric — 行业75日成分股预测修订比率

## [[raw/gogoal/sentiment_const_adjust_idx/README|sentiment_const_adjust_idx]](指数成分股盈利预测调整)
- index_code: varchar — 指数代码
- index_name: varchar — 指数简称
- con_date: date — 预测日期
- con_year: int — 预测年度
- revise_up_ratio_10d: numeric — 指数10日成分股上调比例
- revise_up_ratio_25d: numeric — 指数25日成分股上调比例
- revise_up_ratio_75d: numeric — 指数75日成分股上调比例
- revise_down_ratio_10d: numeric — 指数10日成分股下调比例
- revise_down_ratio_25d: numeric — 指数25日成分股下调比例
- revise_down_ratio_75d: numeric — 指数75日成分股下调比例
- revise_ratio_10d: numeric — 指数10日成分股预测修订比率
- revise_ratio_25d: numeric — 指数25日成分股预测修订比率
- revise_ratio_75d: numeric — 指数75日成分股预测修订比率

## [[raw/gogoal/sentiment_const_adjust_sw/README|sentiment_const_adjust_sw]](申万行业成分股盈利预测调整)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- index_code: varchar — 指数代码
- con_date: date — 预测日期
- con_year: int — 预测年度
- revise_up_ratio_10d: numeric — 行业10日成分股上调比例
- revise_up_ratio_25d: numeric — 行业25日成分股上调比例
- revise_up_ratio_75d: numeric — 行业75日成分股上调比例
- revise_down_ratio_10d: numeric — 行业10日成分股下调比例
- revise_down_ratio_25d: numeric — 行业25日成分股下调比例
- revise_down_ratio_75d: numeric — 行业75日成分股下调比例
- revise_ratio_10d: numeric — 行业10日成分股预测修订比率
- revise_ratio_25d: numeric — 行业25日成分股预测修订比率
- revise_ratio_75d: numeric — 行业75日成分股预测修订比率

## [[raw/gogoal/sentiment_diver/README|sentiment_diver]](个股市场分歧度)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 预测日期
- con_year: int — 预测年度
- eps_std: float — 每股收益标准差
- np_std: float — 净利润标准差
- eps_diver: float — 每股收益分歧度
- np_diver: float — 净利润分歧度

## [[raw/gogoal/sentiment_diver_citic/README|sentiment_diver_citic]](中信行业市场分歧度)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- con_date: date — 预测日期
- con_year: int — 预测年度
- eps_diver: numeric — 行业每股收益分岐度
- np_diver: numeric — 行业净利润分岐度

## [[raw/gogoal/sentiment_diver_idx/README|sentiment_diver_idx]](指数市场分歧度)
- index_code: varchar — 指数代码
- index_name: varchar — 指数简称
- con_date: date — 预测日期
- con_year: int — 预测年度
- eps_diver: numeric — 指数每股收益分岐度
- np_diver: numeric — 指数净利润分岐度

## [[raw/gogoal/sentiment_diver_sw/README|sentiment_diver_sw]](申万行业市场分歧度)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- con_date: date — 预测日期
- con_year: int — 预测年度
- eps_diver: numeric — 行业每股收益分岐度
- np_diver: numeric — 行业净利润分岐度

## [[raw/gogoal/sentiment_focus/README|sentiment_focus]](个股市场关注度)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 预测日期
- relative_report_num_10d: numeric — 个股10日相对报告数
- relative_report_num_25d: numeric — 个股25日相对报告数
- relative_report_num_75d: numeric — 个股75日相对报告数
- organ_num_10d: int — 个股10日机构覆盖数
- organ_num_25d: int — 个股25日机构覆盖数
- organ_num_75d: int — 个股75日机构覆盖数

## [[raw/gogoal/sentiment_focus_citic/README|sentiment_focus_citic]](中信行业市场关注度)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- con_date: date — 预测日期
- relative_report_num_10d: numeric — 行业10日相对报告量
- relative_report_num_25d: numeric — 行业25日相对报告量
- relative_report_num_75d: numeric — 行业75日相对报告量

## [[raw/gogoal/sentiment_focus_idx/README|sentiment_focus_idx]](指数市场关注度)
- index_code: varchar — 指数代码
- index_name: varchar — 指数简称
- con_date: date — 预测日期
- relative_report_num_10d: numeric — 指数10日相对报告量
- relative_report_num_25d: numeric — 指数25日相对报告量
- relative_report_num_75d: numeric — 指数75日相对报告量

## [[raw/gogoal/sentiment_focus_sw/README|sentiment_focus_sw]](申万行业市场关注度)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- con_date: date — 预测日期
- relative_report_num_10d: numeric — 行业10日相对报告量
- relative_report_num_25d: numeric — 行业25日相对报告量
- relative_report_num_75d: numeric — 行业75日相对报告量

## [[raw/gogoal/sentiment_organ_focus_citic/README|sentiment_organ_focus_citic]](中信行业分机构关注度)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- con_date: date — 预测日期
- relative_report_num_10d: numeric — 行业10日相对报告量
- relative_report_num_25d: numeric — 行业25日相对报告量
- relative_report_num_75d: numeric — 行业75日相对报告量

## [[raw/gogoal/sentiment_organ_focus_idx/README|sentiment_organ_focus_idx]](指数分机构关注度)
- index_code: varchar — 指数代码
- index_name: varchar — 指数简称
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- con_date: date — 预测日期
- relative_report_num_10d: numeric — 指数10日相对报告量
- relative_report_num_25d: numeric — 指数25日相对报告量
- relative_report_num_75d: numeric — 指数75日相对报告量

## [[raw/gogoal/sentiment_organ_focus_sw/README|sentiment_organ_focus_sw]](申万行业分机构关注度)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- con_date: date — 预测日期
- relative_report_num_10d: numeric — 行业10日相对报告量
- relative_report_num_25d: numeric — 行业25日相对报告量
- relative_report_num_75d: numeric — 行业75日相对报告量

## [[raw/gogoal/sentiment_rating_strength_citic/README|sentiment_rating_strength_citic]](中信行业一致预期评级强度)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- con_date: date — 预测日期
- con_rating_strength: numeric — 行业一致预期评级强度

## [[raw/gogoal/sentiment_rating_strength_idx/README|sentiment_rating_strength_idx]](指数一致预期评级强度)
- index_code: varchar — 指数代码
- index_name: varchar — 指数简称
- con_date: date — 预测日期
- con_rating_strength: numeric — 指数一致预期评级强度

## [[raw/gogoal/sentiment_rating_strength_sw/README|sentiment_rating_strength_sw]](申万行业一致预期评级强度)
- industry_code: varchar — 行业代码
- industry_name: varchar — 行业名称
- industry_level: int — 行业级别
- con_date: date — 预测日期
- con_rating_strength: numeric — 行业一致预期评级强度

## [[raw/gogoal/stat_forecast_adjust_num/README|stat_forecast_adjust_num]](个股一致预期数据调整报告数)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 一致预期日期
- con_year: int — 一致预期年度
- up_num_w: int — 个股周业绩上调报告数
- up_num_m: int — 个股月业绩上调报告数
- up_num_q: int — 个股季业绩上调报告数
- down_num_w: int — 个股周业绩下调报告数
- down_num_m: int — 个股月业绩下调报告数
- down_num_q: int — 个股季业绩下调报告数

## [[raw/gogoal/stat_forecast_rank/README|stat_forecast_rank]](个股一致预期数据同业位序  )
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 一致预期日期
- con_year: int — 一致预期年度
- con_or_rank: numeric — 一致预期营业收入同业位序
- con_np_rank: numeric — 一致预期净利润同业位序
- con_eps_rank: numeric — 一致预期每股收益同业位序
- con_na_rank: numeric — 一致预期净资产同业位序
- con_pb_rank: numeric — 一致预期市净率同业位序
- con_ps_rank: numeric — 一致预期市销率同业位序
- con_pe_rank: numeric — 一致预期市盈率同业位序
- con_peg_rank: numeric — 一致预期PEG同业位序
- con_roe_rank: numeric — 个股一致预期净资产收益率同业位序
- con_or_yoy_rank: numeric — 一致预期营业收入同比同业位序
- con_np_yoy_rank: numeric — 一致预期净利润同比同业位序
- con_npcgrate_2y_rank: numeric — 一致预期净利润两年复合增长率同业位序
- con_npgrate_1w_rank: numeric — 1周一致预期净利调整幅度同业位序
- con_npgrate_4w_rank: numeric — 4周一致预期净利调整幅度同业位序
- con_npgrate_13w_rank: numeric — 13周一致预期净利调整幅度同业位序
- con_npgrate_26w_rank: numeric — 个股26周一致预期净利调整幅度同业位序
- con_npgrate_52w_rank: numeric — 52周一致预期净利调整幅度同业位序

## [[raw/gogoal/stat_forecast_roll_rank/README|stat_forecast_roll_rank]](个股一致预期数据同业位序（滚动）)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 一致预期日期
- con_or_roll_rank: numeric — 滚动一致预期营业收入同业位序
- con_np_roll_rank: numeric — 滚动一致预期净利润同业位序
- con_eps_roll_rank: numeric — 滚动一致预期每股收益同业位序
- con_na_roll_rank: numeric — 滚动一致预期净资产同业位序
- con_pb_roll_rank: numeric — 滚动一致预期市净率同业位序
- con_ps_roll_rank: numeric — 滚动一致预期市销率同业位序
- con_pe_roll_rank: numeric — 滚动一致预期市盈率同业位序
- con_peg_roll_rank: numeric — 滚动一致预期PEG同业位序
- con_roe_roll_rank: numeric — 滚动一致预期净资产收益率同业位序
- con_or_yoy_roll_rank: numeric — 滚动一致预期营业收入同比同业位序
- con_np_yoy_roll_rank: numeric — 滚动一致预期净利润同比同业位序
- con_npcgrate_2y_roll_rank: numeric — 滚动一致预期净利润两年复合增长率同业位序

## [[raw/gogoal/stat_rating_adjust_num/README|stat_rating_adjust_num]](个股一致预期评级调整报告数)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 一致预期日期
- up_num_w: int — 个股周评级上调报告数
- up_num_m: int — 个股月评级上调报告数
- up_num_q: int — 个股季评级上调报告数
- down_num_w: int — 个股周评级下调报告数
- down_num_m: int — 个股月评级下调报告数
- down_num_q: int — 个股季评级下调报告数

## [[raw/gogoal/stat_rating_strength_rank/README|stat_rating_strength_rank]](个股一致预期评级强度同业位序  )
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 一致预期日期
- con_rating_strength_rank: numeric — 个股一致评级强度同业位序
- tcap_rank: numeric — 个股总市值同业位序

## [[raw/gogoal/stat_report_extre/README|stat_report_extre]](个股报告预测数据极值  )
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 一致预期日期
- con_year: int — 一致预期年度
- report_mean_eps_w: numeric — 个股周报告每股收益均值
- report_mean_eps_m: numeric — 个股月报告每股收益均值
- report_mean_eps_q: numeric — 个股季报告每股收益均值
- report_max_eps_w: numeric — 个股周报告每股收益最大值
- report_max_eps_m: numeric — 个股月报告每股收益最大值
- report_max_eps_q: numeric — 个股季报告每股收益最大值
- report_min_eps_w: numeric — 个股周报告每股收益最小值
- report_min_eps_m: numeric — 个股月报告每股收益最小值
- report_min_eps_q: numeric — 个股季报告每股收益最小值
- report_mean_np_w: numeric — 个股周报告净利润均值
- report_mean_np_m: numeric — 个股月报告净利润均值
- report_mean_np_q: numeric — 个股季报告净利润均值
- report_max_np_w: numeric — 个股周报告净利润最大值
- report_max_np_m: numeric — 个股月报告净利润最大值
- report_max_np_q: numeric — 个股季报告净利润最大值
- report_min_np_w: numeric — 个股周报告净利润最小值
- report_min_np_m: numeric — 个股月报告净利润最小值
- report_min_np_q: numeric — 个股季报告净利润最小值

## [[raw/gogoal/stat_report_num/README|stat_report_num]](个股报告数量统计)
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- con_date: date — 一致预期日期
- report_num_w: int — 个股周报告数
- report_num_m: int — 个股月报告数
- report_num_q: int — 个股季报告数
- author_num_w: int — 个股周关注研究员数
- author_num_m: int — 个股月关注研究员数
- author_num_q: int — 个股季关注研究员数
- organ_num_w: int — 个股周机构覆盖数
- organ_num_m: int — 个股月机构覆盖数
- organ_num_q: int — 个股季机构覆盖数
- buy_num_w: int — 个股周买入评级报告数
- buy_num_m: int — 个股月买入评级报告数
- buy_num_q: int — 个股季买入评级报告数
- overweight_num_w: int — 个股周收集评级报告数
- overweight_num_m: int — 个股月收集评级报告数
- overweight_num_q: int — 个股季收集评级报告数
- neutral_num_w: int — 个股周中性评级报告数
- neutral_num_m: int — 个股月中性评级报告数
- neutral_num_q: int — 个股季中性评级报告数
- underweight_num_w: int — 个股周派发评级报告数
- underweight_num_m: int — 个股月派发评级报告数
- underweight_num_q: int — 个股季派发评级报告数
- sell_num_w: int — 个股周卖出评级报告数
- sell_num_m: int — 个股月卖出评级报告数
- sell_num_q: int — 个股季卖出评级报告数

## [[raw/gogoal/stk_daily/README|stk_daily]](股票历史行情（日频）)
- trade_date: date — 交易日期
- exchange: varchar — 市场代码
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- tcap: numeric — 总市值
- mcap: numeric — 流通市值
- volume: numeric — 成交量
- amount: numeric — 成交金额
- deals: numeric — 成交笔数
- turnover_rate: numeric — 换手率
- change_rate: numeric — 涨跌幅
- amplitude: numeric — 振幅
- high: numeric — 最高价
- low: numeric — 最低价
- topen: numeric — 开盘价
- tclose: numeric — 收盘价
- lclose: numeric — 前收盘价
- average: numeric — 均价
- matiply_ratio: numeric — 后复权系数
- backward_adjratio: numeric — 连乘系数
- is_valid: int — 是否有效

## [[raw/gogoal/stk_info/README|stk_info]](股票基础信息表)
- stock_code: varchar — 股票代码  
- company_code: varchar — 公司代码  
- stock_fullname: varchar — 股票全称
- stock_name: varchar — 股票简称
- spell_name: varchar — 股票拼音  
- declare_date: date — 首次公告日期  
- list_date: date — 上市日期  
- delist_date: date — 退市日期  
- list_status: int — 上市状态
- exchange: varchar — 上市市场
- issue_type: varchar — 发行方式
- issue_object: varchar — 发行对象  
- online_offline: int — 机构投资者可否同时参与网上网下申购
- org_regulation: varchar — 机构投资者申购规则
- pattern : varchar — 承销方式
- lead_underwriter: varchar — 主承销商  
- deputy_underwriter: varchar — 副主承销商  
- distributor: varchar — 分销商  
- list_sponsor: varchar — 上市保荐机构
- sponsor: varchar — 保荐机构  
- pbv: numeric — 每股面值
- issue_price: numeric — 发行价格
- ex_tot_capital: numeric — 发行前股本
- issue_capital : numeric — 发行数量
- circ_capital: numeric — 首发上市流通股本
- tot_placement: numeric — 首发募集资金总额
- net_placement : numeric — 首发募集资金净额
- issue_cost: numeric — 发行费用
- issue_status: varchar — 发行状态
- befissu_eps: numeric — 发行前每股收益
- afissu_eps: numeric — 发行后每股收益
- issu_pb: numeric — 发行市净率
- befissu_naps: numeric — 发行前每股净资产
- afissu_naps: numeric — 发行后每股净资产
- issue_text: varchar — 发行文字  
- is_valid: int — 是否有效
- secu_type: varchar — 证券类型
- stock_cdr_ratio: numeric — 股票与CDR的转换比例  

## [[raw/gogoal/target_price_adjust/README|target_price_adjust]](报告目标价调整表)
- report_id: int — 报告ID 
- stock_code: varchar — 股票代码
- stock_name: varchar — 股票简称
- title: varchar — 标题
- report_type: int — 研报类型
- organ_id: int — 机构ID
- organ_name: varchar — 机构简称
- author: varchar — 研究员姓名
- current_create_date: date — 本次预测日期
- previous_create_date: date — 上次预测日期
- current_target_price: float — 本次目标价
- previous_target_price: float — 上次目标价
- current_price: float — 当前价格
- price_adjust_mark : int — 目标价调整标记

## [[raw/gogoal/trade_date/README|trade_date]](交易日期表)
- exchange: varchar — 市场代码
- trade_date: datetime — 交易日期
- is_trade_date: int — 是否交易日
- vtrade_date: datetime — 最后有效交易日
- ltrade_date: datetime — 上一个交易日
- ntrade_date: datetime — 下一个交易日

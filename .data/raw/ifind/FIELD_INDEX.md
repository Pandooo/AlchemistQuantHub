# 同花顺 iFinD 字段索引

> 导航: [[raw/ifind/README|← 同花顺]]

> 由 `/auto-data:ifind` skill 在数据管线变更时维护。

## [[raw/ifind/cn_fund_basicinfo/README|cn_fund_basicinfo]]— 公募基金基本信息

缓存: `.cache/ifind/cn_fund_basicinfo/all.parquet`
主键: `thscode`
行数: ~24,631 (全量快照)

| 列名 | iFinD 指标 | 类型 | 说明 |
|------|-----------|------|------|
| thscode | (主键) | string | 基金代码 (如 000001.OF) |
| fund_short_name | ths_fund_short_name_fund | string | 基金简称 |
| fund_full_name | ths_fund_full_name_fund | string | 基金全称 |
| fund_code | ths_fund_code_fund | string | 基金代码 (数字部分) |
| establishment_date | ths_fund_establishment_date_fund | string | 基金成立日 (YYYYMMDD) |
| expiry_date | ths_fund_expiry_date_fund | string | 基金到期日 (多数为空) |
| supervisor | ths_fund_supervisor_fund | string | 基金管理人 |
| mandator | ths_fund_mandator_fund | string | 基金托管人 |
| invest_type_first | ths_invest_type_first_classi_fund | string | 投资类型(一级) |
| invest_type_second | ths_invest_type_second_classi_fund | string | 投资类型(二级) |
| invest_type_third | ths_tzlxsjfl_fund | string | 投资类型(三级) |
| is_original | ths_is_original_fund_fund | string | 是否初始基金 (是/否) |
| is_index | ths_isindexfund_fund | string | 是否指数基金 (是/否) |
| is_grylj | ths_is_grylj_fund | string | 是否个人养老金基金 (是/否) |
| invest_area | ths_invest_area_fund | string | 投资区域 (仅QDII) |
| original_code | ths_fund_original_code_fund | string | 基金初始代码 |
| perf_benchmark | ths_perf_comparative_benchmark_fund | string | 业绩比较基准 |

## [[raw/ifind/cn_eq_stock_basicinfo/README|cn_eq_stock_basicinfo]]— A股基本信息

缓存: `.cache/ifind/cn_eq_stock_basicinfo/all.parquet`
主键: `thscode`
行数: ~5,194 (沪深A股，不含北交所)

| 列名 | iFinD 指标 | 类型 | 说明 |
|------|-----------|------|------|
| thscode | (主键) | string | 股票代码 (如 600519.SH) |
| stock_name | ths_stock_short_name_stock | string | 股票简称 |
| stock_code | ths_stock_code_stock | string | 股票代码 (纯数字) |
| ipo_date | ths_ipo_date_stock | string | 上市日期 (YYYYMMDD) |
| delist_date | ths_delist_date_stock | string | 摘牌日期 |
| exchange | ths_listing_exchange_stock | string | 上市交易所 |
| listed_sector | ths_listedsector_stock | string | 上市板块 |
| list_status | ths_listed_status_stock | string | 上市状态 |
| stock_varieties | ths_stock_varieties_stock | string | 股票种类 |
| province | ths_province_stock | string | 省份 |
| fullname | ths_corp_cn_name_stock | string | 公司中文全称 |
| enname | ths_en_short_name_stock | string | 英文简称 |
| corp_nature | ths_corp_nature_stock | string | 公司性质 |
| actual_controller | ths_actual_controller_stock | string | 实际控制人 |
| setup_date | ths_established_date_stock | string | 成立日期 (YYYYMMDD) |
| is_risk_warning | ths_is_risk_warning_board_stock | string | 是否风险警示板 |
| is_margin_trading | ths_is_mt_ss_underlying_stock | string | 是否融资融券标的 |

## cn_eq_index_basicinfo — 指数基本信息

缓存: `.cache/ifind/cn_eq_index_basicinfo/all.parquet`
主键: `thscode`
行数: ~5,920 (待额度刷新后运行)

| 列名 | iFinD 指标 | 类型 | 说明 |
|------|-----------|------|------|
| thscode | (主键) | string | 指数代码 (如 000300.SH) |
| index_name | ths_index_short_name_index | string | 指数简称 |
| index_code | ths_index_code_index | string | 指数代码 (纯数字) |
| fullname | ths_index_full_name_index | string | 指数全称 |
| base_period | ths_index_base_period_index | string | 基期 (YYYYMMDD) |
| base_point | ths_index_base_point_index | float | 基点 |
| category | ths_index_category_index | string | 指数类别 |
| publisher | ths_publish_org_index | string | 发布机构 |

## [[raw/ifind/hk_eq_index_quote_1d/README|hk_eq_index_quote_1d]]— 港股指数日频行情

缓存: `.cache/ifind/hk_eq_index_quote_1d/{thscode}.parquet`
主键: `(thscode, tradingday)`
来源: iFinD THS_HQ，`.HK` 后缀（非 `.HI`）

| 列名 | iFinD 指标 | 类型 | 说明 |
|------|-----------|------|------|
| thscode | (代码) | string | 指数代码，如 HSTECHT.HK |
| tradingday | (时间) | datetime64 | 交易日 |
| preClose | preClose | float64 | 前收盘价 |
| open | open | float64 | 开盘价 |
| high | high | float64 | 最高价 |
| low | low | float64 | 最低价 |
| close | close | float64 | 收盘价（全收益指数已含累计分红） |
| avgPrice | avgPrice | float64 | 均价 |
| change | change | float64 | 涨跌额 |
| changeRatio | changeRatio | float64 | 涨跌幅（%） |
| volume | volume | float64 | 成交量（港股指数通常为 NaN） |
| amount | amount | float64 | 成交额（港股指数通常为 NaN） |

已覆盖指数: `HSTECHT.HK`（恒生科技全收益，2020-07-27 ~ 今）

## [[raw/ifind/edb_data/README|edb_data]]— EDB 宏观经济数据

缓存: `.cache/ifind/edb_data/{root_category}.parquet` (如 interest_rate.parquet)
主键: `(code, date)`
模式: 按需查询，按根分类组织

| 列名 | 类型 | 说明 |
|------|------|------|
| code | string | EDB 指标代码 (M/L + 9位数字) |
| name | string | 指标中文名 |
| date | string | 日期 (YYYY-MM-DD) |
| value | string | 值 (需 pd.to_numeric 转换) |
| rtime | string | 发布时间 |

> 指标发现: `python -m data_pipeline.sources.ifind.edb_tree.cli search "关键词"`

## edb_data/margin_account_daily — 融资融券账户数据

缓存: `.cache/ifind/edb_data/margin_account_daily.parquet`
主键: `(code, date)`
行数: 8,348（5指标合计）
用途: multidim_timing 策略 dim1 情绪维度

| code | name | 频率 | 起始 | 最新 |
|------|------|------|------|------|
| S003587838 | 融资融券业务:账户数:期末账户数 | M | 2012-01-31 | 2026-03-31 |
| S003587839 | 融资融券业务:账户数:本期新开账户数 | M | 2012-01-31 | 2026-03-31 |
| S004071038 | 融资融券业务:投资者数量:个人(万户) | D | 2015-04-23 | 2026-04-23 |
| S004071042 | 融资融券业务:投资者数量:参与交易(万户) | D | 2015-04-23 | 2026-04-23 |
| S004071043 | 融资融券业务:投资者数量:融资融券负债(万户) | D | 2015-05-18 | 2026-04-23 |

> **注意**: S003587838/S003587839 为月频（月末时间戳），S004071038/S004071042/S004071043 为日频（交易日）。混频存储，使用时需按频率筛选 code 后分别处理。S004071043 语义为"有融资融券负债的投资者数量"，即原报告口径"融资持仓账户数"，与 S004071042"参与交易"（当日实际买卖的账户数）语义不同。

## edb_data/cn_fx_usdcny_mid_1d — 在岸人民币兑美元中间价

缓存: `.cache/ifind/edb_data/cn_fx_usdcny_mid_1d.parquet`
主键: `(code, date)`
行数: 3,721（2011-01-04 ~ 2026-04-29）
来源: iFinD EDB M002842089，数据源: 中国外汇交易中心
用途: global_pricing_power_v2 策略汇率波动率因子（60 日滚动标准差）

| 列名 | 类型 | 说明 |
|------|------|------|
| date | datetime64 | 交易日 (仅工作日, 中国节假日无数据) |
| value | float64 | 美元兑人民币中间价 (e.g. 7.09) |
| code | string | M002842089 |
| name | string | 中间价:美元兑人民币 |
| source | string | ifind_edb |

> 注意: 缺失日期均为中国法定节假日 (春节/清明/劳动节/端午/国庆等), 正常。2011~ 工作日覆盖率 = 3721 / 3998 = 93.1%。原始数据 (2002-) 位于 china_macro.parquet (code=M002842089)。

## edb_data/interbank_market — 银行间市场流动性

缓存: `.cache/ifind/edb_data/interbank_market.parquet`
主键: `(code, date)`
行数: 11,158（2 指标合计）
用途: style_timing_rotation 策略 §3.1 第 3 个择时打分指标（替代 Wind M0041739）

| code | name | 频率 | 起始 | 最新 | 量级 |
|------|------|------|------|------|------|
| M004369945 | 成交量:银行间质押式回购 | D | 2004-05-24 | 2026-04-24 | ~2.4 万亿元 (主体, 占比 ~98%) |
| M012344300 | 成交量:银行间买断式回购 | D | 2004-05-27 | 2026-04-24 | ~340 亿元 (补充) |

> **使用方式**: 两指标按日累加得到银行间回购总成交量，作为银行间市场日频流动性代理。语义为"放量利好价值/红利, 缩量利好成长"。

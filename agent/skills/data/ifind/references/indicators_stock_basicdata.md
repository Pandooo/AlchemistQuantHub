# 股票基础数据指标映射 (THS_BD / basic_data_service)

> 来源: 超级命令终端 → 数据函数 → 基础函数 → 指标选择
> 发现日期: 2026-03-31

## API 端点

- POST `https://quantapi.51ifind.com/api/v1/basic_data_service`
- 请求格式:
  ```json
  {
    "codes": "300033.SZ,600030.SH",
    "indipara": [
      {"indicator": "ths_total_shares_stock", "indiparams": ["2024-12-31"]},
      {"indicator": "ths_pe_ttm_stock", "indiparams": ["2024-12-31", "100"]},
      {"indicator": "ths_total_shares_before_listed_stock", "indiparams": []}
    ]
  }
  ```
- **重要**: `indiparams` 是**数组**（非逗号分隔字符串），每个参数为独立元素
- 特点: 每个指标独立配置参数 (`indipara` 数组)，不同于 history_data 的扁平 indicators 字符串
- 5194 只沪深A股作为标的时，codes 为逗号分隔的长字符串

## 指标分类树（完整，25 个一级分类）

```
股票全部指标
├── 基本资料
│   ├── 证券资料          ✅ 40 个指标 (代码/名称/上市日期/板块/概念等)
│   ├── 公司资料          ✅ 87 个指标 (13种行业分类/注册地/法人/控制人等)
│   ├── 公司高管          (待探索)
│   ├── 管理层资料         (待探索)
│   ├── 人员构成          (待探索)
│   ├── 诉讼指标          (待探索)
│   └── 违规指标          (待探索)
├── 股本结构              ✅ 19 个指标
├── 股东结构              (待探索)
├── 财务报表(新准则)
│   ├── 一般企业
│   │   ├── 资产负债表        (待探索, 百余项)
│   │   ├── 利润表            (待探索)
│   │   ├── 现金流量表         (待探索)
│   │   ├── 利润表(单季度)     (待探索)
│   │   └── 现金流量表(单季度)  (待探索)
│   ├── 商业银行           (银行专用格式)
│   ├── 证券公司           (券商专用格式)
│   ├── 保险公司           (保险专用格式)
│   ├── 定期报告实际披露日期
│   ├── 定期报告预计披露日期
│   ├── 定期报告预计披露日期(未披露)
│   ├── 定期报告最新报告期
│   └── 报表格式
├── 财务报表(旧报表,截至2006年)
├── 报表附注
├── 财务分析
├── 盈利预测
├── 估值指标              ✅ 33 个指标 (PE/PB/PS/PCF/股息率/分位数/区间统计)
├── 风险分析
├── 分红指标
├── 行情指标
├── 技术形态
├── 技术指标
├── ESG
├── 首发指标(IPO)
├── 增发指标
├── 配股指标
├── 并购重组
├── 三板特有指标
├── 特色指标
├── 可转债发行
├── 股权分置改革
├── 基金公司指标
└── 发债主体
```

> **注**: 分类树通过滚动 vxe-table 虚拟列表发现，共 25 个一级分类。
> ✅ 标记的分类已完成指标代码采集；其余分类结构已确认但具体指标待后续探索。

---

## 股本结构 (19 指标)

| 中文名称 | API 代码 | 参数格式 | 说明 |
|---------|---------|---------|------|
| 总股本 | `ths_total_shares_stock` | 日期 | |
| 上市前总股本 | `ths_total_shares_before_listed_stock` | 无参数 | 静态 |
| A股合计 | `ths_total_ashare_stock` | 日期 | |
| 流通A股 | `ths_float_ashare_stock` | 日期 | |
| 流通A股（除权） | `ths_float_ashare_exright_stock` | 日期 | |
| 限售A股 | `ths_limited_ashare_stock` | 日期 | |
| B股合计 | `ths_total_bshare_stock` | 日期 | |
| 流通B股 | `ths_float_bshare_stock` | 日期 | |
| 限售B股 | `ths_limited_bshare_stock` | 日期 | |
| 流通股合计 | `ths_total_float_shares_stock` | 日期 | |
| 限售股合计 | `ths_total_limited_shares_stock` | 日期 | |
| 自由流通股 | `ths_free_float_shares_stock` | 日期 | |
| 香港上市股 | `ths_hk_listed_stock_stock` | 日期 | |
| 海外上市股 | `ths_overseas_listed_shares_stock` | 日期 | |
| 股转系统A股 | `ths_neeq_ashare_stock` | 日期 | 新三板 |
| 股转系统B股 | `ths_neeq_bshare_stock` | 日期 | 新三板 |
| 股转系统合计 | `ths_neeq_sum_stock` | 日期 | 新三板 |
| 预托证券对应标的股票的比例 | `ths_depository_receipt_ratio_stock` | 日期 | CDR |
| 股改前非流通股 | `ths_unfloat_shares_before_reform_stock` | 日期 | |

> **参数格式**: "日期" = `YYYY-MM-DD` (如 `2024-12-31`)

---

## 估值指标 (33 指标)

### 市盈率 (PE)

| 中文名称 | API 代码 | 参数格式 |
|---------|---------|---------|
| 市盈率(PE,TTM) | `ths_pe_ttm_stock` | 日期,精度 |
| 市盈率（PE，LYR） | `ths_pe_lyr_stock` | 日期 |
| 市盈率（PE，MRQ） | `ths_pe_mrq_stock` | 日期 |
| 市盈率(PE，扣非TTM) | `ths_pe_deduct_nrgal_ttm_stock` | 日期,精度 |
| 滚动市盈率(中证发布) | `ths_auto_pe_csi_stock` | 日期 |
| 静态市盈率(中证发布) | `ths_static_pe_csi_stock` | 日期 |
| 市盈率(PE,TTM)分位数 | `ths_pe_ttm_quantile_fast_stock` | 日期,起始日,结束日 |
| PEG值（LYR） | `ths_peg_lyr_stock` | 日期 |
| PER(LYR) | `ths_per_lyr_stock` | 日期 |

### 市净率 (PB)

| 中文名称 | API 代码 | 参数格式 |
|---------|---------|---------|
| 市净率(PB,最新) | `ths_pb_latest_stock` | 日期,精度 |
| 市净率（PB，MRQ） | `ths_pb_mrq_stock` | 日期 |
| 市净率(中证发布) | `ths_pb_csi_release_stock` | 日期 |
| 市净率(PB,MRQ)分位数 | `ths_pb_mrq_quantile_fast_stock` | 日期,起始日,结束日 |

### 市销率 (PS)

| 中文名称 | API 代码 | 参数格式 |
|---------|---------|---------|
| 市销率(PS,TTM) | `ths_ps_ttm_stock` | 日期,精度 |
| 市销率（PS，LYR） | `ths_ps_lyr_stock` | 日期 |
| 市销率（PS，MRQ） | `ths_ps_mrq_stock` | 日期 |
| 市销率(PS,TTM)分位数 | `ths_ps_ttm_quantile_fast_stock` | 日期,起始日,结束日 |

### 市现率 (PCF)

| 中文名称 | API 代码 | 参数格式 |
|---------|---------|---------|
| 市现率(PCF,现金净流量TTM) | `ths_pcf_cash_net_flow_ttm_stock` | 日期,精度 |
| 市现率（现金净流量，LYR） | `ths_pcf_cash_net_flow_lyr_stock` | 日期 |
| 市现率(PCF,经营现金流TTM) | `ths_pcf_operating_cash_flow_ttm_stock` | 日期,精度 |
| 市现率（经营现金流，LYR） | `ths_pcf_operate_cash_flow_lyr_stock` | 日期 |
| 市现率(PCF,TTM)分位数 | `ths_pcf_ttm_quantile_fast_stock` | 日期,起始日,结束日 |

### 市研率 / 股息率

| 中文名称 | API 代码 | 参数格式 |
|---------|---------|---------|
| 市研率（PRR，LYR） | `ths_prr_lyr_stock` | 日期 |
| 股息率(股票获利率) | `ths_dividend_rate_stock_stock` | 日期,年份 |
| 股息率_近12个月 | `ths_dividend_rate_12m_stock` | 日期 |
| 股息率(TTM) | `ths_dividend_yield_ttm_ex_sd_stock` | 日期 |
| 股息率(TTM,包含特别分红) | `ths_dividend_yield_ttm_stock` | 日期 |

### 区间统计类

| 中文名称 | API 代码 | 参数格式 |
|---------|---------|---------|
| 区间平均PE（TTM） | `ths_avg_pe_ttm_int_stock` | 起始日,结束日,精度 |
| 区间平均PB（最新） | `ths_avg_pb_latest_int_stock` | 起始日,结束日,精度 |
| 区间平均PS（LYR） | `ths_avg_ps_lyr_int_stock` | 起始日,结束日 |
| 区间平均PS（TTM） | `ths_avg_ps_ttm_int_stock` | 起始日,结束日,精度 |
| 区间最高PE(TTM) | `ths_high_pe_ttm_int_stock` | 起始日,结束日,精度 |
| 区间最高PB(最新) | `ths_high_pb_latest_int_stock` | 起始日,结束日,精度 |
| 区间最高PS（TTM） | `ths_high_ps_ttm_int_stock` | 起始日,结束日,精度 |
| 区间最低PE(TTM) | `ths_low_pe_ttm_int_stock` | 起始日,结束日,精度 |
| 区间最低PB(最新) | `ths_low_pb_latest_int_stock` | 起始日,结束日,精度 |
| 区间最低PS（TTM） | `ths_low_ps_ttm_int_stock` | 起始日,结束日,精度 |

---

## 参数格式说明

| 参数类型 | indiparams 数组 | 示例 | 说明 |
|---------|----------------|------|------|
| 日期 | `["YYYY-MM-DD"]` | `["2024-12-31"]` | 报告期/截止日 |
| 日期+精度 | `["YYYY-MM-DD", "100"]` | `["2024-12-31", "100"]` | 精度通常100 |
| 起始日+结束日+精度 | `["start", "end", "100"]` | `["2024-01-01", "2024-12-31", "100"]` | 区间类指标 |
| 日期+年份 | `["YYYY-MM-DD", "YYYY"]` | `["2024-12-31", "2024"]` | 股息率特殊格式 |
| 三日期(分位数) | `["date", "start", "end"]` | `["2024-12-31", "2020-01-01", "2024-12-31"]` | 分位数类指标 |
| 无参数 | `[]` | `[]` | 静态数据无需参数 |

> **重要**: `indiparams` 是 JSON **数组**，每个参数为独立字符串元素，不是逗号分隔的单一字符串

---

## 证券资料 (40 指标)

核心字段：股票代码/名称、上市日期、板块、概念、港股通标的等。

| 中文名称 | API 代码 | 参数 |
|---------|---------|------|
| 股票简称 | `ths_stock_short_name_stock` | 无 |
| 股票代码 | `ths_stock_code_stock` | 无 |
| 同花顺代码 | `ths_thscode_stock` | 无 |
| 英文简称 | `ths_en_short_name_stock` | 无 |
| ISIN代码 | `ths_isin_code_stock` | 无 |
| 首发上市日期 | `ths_ipo_date_stock` | 无 |
| 借壳上市日期 | `ths_backdoor_listing_date_stock` | 无 |
| 摘牌日期 | `ths_delist_date_stock` | 无 |
| 上市板块 | `ths_listedsector_stock` | 无 |
| 上市交易所 | `ths_listing_exchange_stock` | 无 |
| 上市状态 | `ths_listed_status_stock` | 日期 |
| 股票种类 | `ths_stock_varieties_stock` | 无 |
| 发行制度 | `ths_issue_system_stock` | 无 |
| 交易币种 | `ths_trade_currency_stock` | 无 |
| 证券曾用名 | `ths_sec_name_used_before_stock` | 无 |
| 戴帽摘帽时间 | `ths_special_treatment_time_stock` | 无 |
| 退市整理日期 | `ths_delisting_strart_date_stock` | 无 |
| 所属概念 | `ths_the_concept_stock` | 日期 |
| 是否属于风险警示板 | `ths_is_risk_warning_board_stock` | 日期 |
| 是否属于重要指数成分 | `ths_is_important_index_constituent_stock` | 日期,参数 |
| 所属指数权重 | `ths_index_weight_stock` | 日期,参数 |
| 是否融资融券标的 | `ths_is_mt_ss_underlying_stock` | 日期 |
| 是否沪港通买入标的 | `ths_is_shhk_buy_underlying_stock` | 日期 |
| 是否深港通买入标的 | `ths_is_szhk_buy_underlying_stock` | 日期 |
| 是否为次新股 | `ths_is_subnew_stock_stock` | 无 |
| 同公司B股简称/代码 | `ths_corp_bshare_short_name_stock` / `ths_corp_bshare_code_stock` | 无 |
| 同公司H股简称/代码 | `ths_corp_hshare_short_name_stock` / `ths_corp_hshare_code_stock` | 无 |
| 同公司美股简称/代码 | `ths_us_ticker_stock` / `ths_us_stock_code_stock` | 无 |
| 同公司可转债简称 | `ths_corp_cb_stock` | 无 |
| A股做市商数量/明细 | `ths_ashare_mm_num_stock` / `ths_ashare_mm_detail_stock` | 日期 |

---

## 公司资料 (87 指标)

### 行业分类（核心）

| 分类体系 | 行业名称指标 | 行业代码指标 |
|---------|------------|------------|
| 申万行业 | `ths_the_sw_industry_stock` | `ths_the_sw_industry_code_stock` |
| 申万行业(2014) | `ths_the_sw_industry_2014_stock` | `ths_the_sw_industry_code_2014_stock` |
| 中信行业 | `ths_the_citic_industry_stock` | `ths_the_citic_industry_code_stock` |
| 证监会行业 | `ths_the_csrc_industry_stock` | `ths_the_csrc_industry_code_stock` |
| 新证监会行业 | `ths_the_new_csrc_industry_stock` | `ths_the_new_csrc_industry_code_stock` |
| 中证行业(2021) | `ths_china_securities_industry_stock` | `ths_china_securities_indus_code_stock` |
| 同花顺行业 | `ths_the_ths_industry_stock` | `ths_the_ths_industry_code_stock` |
| 同花顺全球行业 | `ths_the_hrfg_industry_stock` | `ths_the_hrfg_industry_code_stock` |
| 国民经济行业 | `ths_the_national_eco_industry_stock` | `ths_the_national_eco_industry_code_stock` |
| 长江行业 | `ths_yangtze_industry_stock` | `ths_yangtze_industry_code_stock` |
| 战略新兴产业 | `ths_strategy_emerg_ind_clas_stock` | `ths_strategy_emerg_ind_clas_code_stock` |
| 上市公司协会 | `ths_the_alc_industry_stock` | `ths_the_alc_industry_code_stock` |
| AMAC指数 | `ths_the_amac_index_stock` | `ths_the_amac_code_stock` |

> 行业指数代码（另有）：`ths_the_sw_industry_index_code_stock`, `ths_sw_industry_index_code_2014_stock`, `ths_the_citic_industry_index_code_stock`, `ths_royalflush_industry_index_code_stock`, `ths_cj_industry_index_code_stock`, `ths_the_ths_concept_index_code_stock`

### 公司基本信息

| 中文名称 | API 代码 | 参数 |
|---------|---------|------|
| 公司中文名称 | `ths_corp_cn_name_stock` | 无 |
| 公司英文名称 | `ths_corp_name_en_stock` | 无 |
| 成立日期 | `ths_established_date_stock` | 无 |
| 注册资本 | `ths_reg_capital_stock` | 无 |
| 注册地址 | `ths_reg_address_stock` | 无 |
| 省份 | `ths_province_stock` | 无 |
| 地级市 | `ths_prefecture_level_city_stock` | 无 |
| 县级市 | `ths_county_level_city_stock` | 无 |
| 法人代表 | `ths_legal_representative_stock` | 无 |
| 公司性质（同花顺） | `ths_corp_nature_stock` | 无 |
| 企业类型 | `ths_company_saclle_type_stock` | 无 |
| 员工总数 | `ths_ygzs_new_stock` | 无 |
| 主营业务 | `ths_main_businuess_stock` | 无 |
| 经营范围 | `ths_operating_scope_stock` | 无 |
| 公司简介 | `ths_corp_profile_stock` | 无 |
| 是否上市 | `ths_is_listing_stock` | 无 |
| 是否专精特新企业 | `ths_is_srdi_stock` | 无 |

### 股东/控制人

| 中文名称 | API 代码 |
|---------|---------|
| 控股股东 | `ths_controlling_holder_stock` |
| 控股股东持股比例 | `ths_controlling_holder_held_ratio_stock` |
| 实际控制人 | `ths_actual_controller_stock` |
| 实际控制人持股比例 | `ths_actual_controller_held_ratio_stock` |
| 实际控制人类型 | `ths_actual_controller_type_stock` |

### 评级/中介

| 中文名称 | API 代码 |
|---------|---------|
| 最新主体评级 | `ths_latest_subject_rating_stock` |
| 历史主体评级 | `ths_his_subject_rating_stock` |
| 审计机构 | `ths_audit_office_stock` |
| 法律顾问 | `ths_legal_counsel_stock` |
| 信用评级机构 | `ths_credit_rating_org_stock` |
| 所属证监会辖区分类 | `ths_csrc_district_stock` |

---

## 分红指标 (17 子项，具体代码待采集)

| 中文名称 | 说明 |
|---------|------|
| 分红基准股本 | |
| 每股分红送转 | |
| 每股股利(税前) | |
| 每股股利（税前，包含特别分红） | |
| 每股股利(税后) | |
| 区间每股股利（税前） | |
| 区间每股股利（税后） | |
| 区间现金分红总额 | |
| 股利收益率 | |
| 每股红股 | |
| 每股转增股本 | |
| 年度现金分红次数 | |
| 年度累计单位分红 | |
| 年度累计分红总额 | |
| 年度累计分红总额（包含特别分红） | |
| 年度累计分红总额（多市场合并） | |
| 年度累计分红总额（多市场合并，包含特别分红） | |

> **注**: 分红指标的具体 API 代码命名模式预计为 `ths_xxx_stock`，需通过"生成命令"采集。

---

## 财务报表(新准则) 子分类

```
财务报表(新准则)
├── 一般企业
│   ├── 资产负债表         (百余项资产/负债/权益科目)
│   ├── 利润表             (收入/成本/利润各科目)
│   ├── 现金流量表          (经营/投资/筹资活动)
│   ├── 利润表(单季度)      (同利润表，仅含单季度数据)
│   └── 现金流量表(单季度)   (同现金流量表，仅含单季度数据)
├── 商业银行              (银行专用报表格式)
├── 证券公司              (券商专用报表格式)
├── 保险公司              (保险专用报表格式)
├── 定期报告实际披露日期
├── 定期报告预计披露日期
├── 定期报告预计披露日期(未披露)
├── 定期报告最新报告期
└── 报表格式
```

> **注**: 财务报表指标数量极多（每张表百余项），需按需探索。一般企业三张表覆盖绝大多数A股上市公司。

---

## 标的代码格式

- 沪市: `600000.SH`
- 深市: `000001.SZ`
- 创业板: `300033.SZ`
- 科创板: `688001.SH`
- 北交所: `830799.BJ`

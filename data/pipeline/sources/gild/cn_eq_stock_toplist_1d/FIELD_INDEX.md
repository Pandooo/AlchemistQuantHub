# FIELD_INDEX — cn_eq_stock_toplist_1d

数据集: `gild/cn_eq_stock_toplist_1d`  
版本: v2.3  
主键: `(board, secu_code, trading_day, serial_num, stat_type)`

---

## 主键 & 维度字段

| 列名 | 类型 | 来源 | 说明 |
|------|------|------|------|
| `board` | str | structurer 注入 | `'main'`=主板/创业板/北交所, `'stib'`=科创板 |
| `secu_code` | str | 主板+科创共有 | 证券代码 (如 600519 / 688001) |
| `secu_abbr` | str | 主板+科创共有 | 证券简称 |
| `exchange` | str | 主板+科创共有 | 交易所 (SH/SZ/BJ) |
| `trading_day` | date | 主板+科创共有 | 交易(截止)日期 |
| `trading_start_date` | date | 主板+科创共有 | 交易起始日期 (连续异动场景) |
| `serial_num` | Int64 | 主板 SerialNum / 科创 SerialNumber | 席位序号 (0=汇总, 1-5=各营业部; stib 附表 NULL 表示无明细) |
| `abnormal_type` | Int64 | 主板 AbnormalType / 科创 AbnormalType | 异动类型代码 (跨 board 不可比较, 见 board 列路由) |
| `stat_type` | Int64 | 主板 StatType / 科创 ReportArea→stat_type | 统计方式 (10=买卖金额 11=买入 13=卖出) |

## 营业部明细字段

| 列名 | 类型 | 来源 | 说明 |
|------|------|------|------|
| `sales_dept_name` | str | 主板+科创共有 | 营业部名称 |
| `bo_code` | Int64 | 主板+科创共有 | 营业部编号 (关联 LC_InstiArchive.CompanyCode) |
| `broker_code` | Int64 | 主板+科创共有 | 所属券商编号 |
| `broker_name` | str | 主板+科创共有 | 所属券商名称 |
| `buy_sum` | float | 主板+科创共有 | 营业部买入金额 (元) |
| `sale_sum` | float | 主板+科创共有 | 营业部卖出金额 (元) |
| `turnover_value` | float | 主板+科创共有 | 成交金额 (元) |
| `turnover_volume` | float | 主板+科创共有 | 成交量 (股) |
| `stat_type_name` | str | 主板 stat_type_name / 科创 report_area_name→stat_type_name | 统计方式名称 |

## main 独有字段 (stib 行为 null)

| 列名 | 类型 | 原始列 | 说明 |
|------|------|--------|------|
| `type_code` | str | TypeCode | 完整异动类型码 (CT_SystemConst LB=1346等) |
| `accu_buy_sum` | float | AccuBuySum | 累计买入金额 (元) |
| `accu_sale_sum` | float | AccuSaleSum | 累计卖出金额 (元) |
| `turnover_prop` | float | TurnoverProp | 成交占比 (%) |
| `total_buy_sale_sum` | float | TotalBuySaleSum | 买卖合计金额 (元) |
| `change_pct` | float | ChangePCT | 涨跌幅 |
| `change_pct_offset` | float | ChangePCTOffset | 涨跌幅偏离值 |
| `fluctuating_amplitude` | float | FluctuatingAmptitude | 振幅 |
| `turnover_rate` | float | TurnoverRate | 换手率 |
| `buying_ratio` | float | BuyingRatio | 买入占比 (%) |
| `selling_ratio` | float | SellingRatio | 卖出占比 (%) |
| `investor_type` | Int64 | InvestorType | 投资者类型 (1=自然人 4=机构 100=中小投资者) |
| `investor_type_name` | str | CT_SystemConst LB=2127 | 投资者类型名称 |

## stib 独有字段 (main 行为 null)

| 列名 | 类型 | 原始列 | 说明 |
|------|------|--------|------|
| `abnormal_type_des` | str | AbnormalTypeDes | 异动类型文字描述 (科创板主表直接包含, 主板无) |
| `abnormal_value` | float | AbnormalValue | 异动触发值 (如涨跌幅百分比, 换手率等) |
| `net_buy_sum` | float | NetBuySum | 净买入金额 = TotalBuySum - TotalSaleSum (科创主表级) |
| `total_buy_sum` | float | TotalBuySum | 期间合计买入金额 (科创主表级, 注意与 main.accu_buy_sum 口径不同) |
| `total_sale_sum` | float | TotalSaleSum | 期间合计卖出金额 (科创主表级) |

---

## 上游字段归一化映射

| 科创原始列名 | 统一列名 | 说明 |
|-------------|---------|------|
| `serial_number` | `serial_num` | 席位序号 |
| `report_area` | `stat_type` | 统计方式代码 |
| `report_area_name` | `stat_type_name` | 统计方式名称 |

## AbnormalType 常量空间

| board | LB | 典型 DM | 触发条件 |
|-------|----|---------|---------|
| main | 1346 | 316-319 | 7%偏离/15%振幅/20%换手/连续3日偏离/12%ST类等 |
| stib | 1099 | 216-229 | 15%涨跌幅/30%振幅/30%换手/连续3日30%/成交量超均3倍等 |

**警告**: 两者 DM 值域完全不同，不能跨 board 直接 filter `abnormal_type`。

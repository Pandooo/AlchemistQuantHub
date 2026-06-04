# cn_cs_fin 财务三表字段索引

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|← 总字段索引]] · [[raw/ricequant/cn_cs_fin/README|↑ cn_cs_fin]]

> 覆盖 cn_cs_fin 下 3 个子表 (bs / is / cf × ALL)，合计 409 字段。
> ALL = 含全部披露版本（严格 PIT，含修正前，用于历史回测）。截面分析可取每 (secu_code, quarter) 最后一行 info_date 得到最终值。

---

## [[raw/ricequant/cn_cs_fin/bs/ALL/README|bs/ALL]] — 资产负债表（全版本 PIT）

来源: `rqdatac.get_pit_financials_ex(statements="all")`
主键: `(secu_code, quarter, info_date)`
列数: 198 (元数据 5 + 业务 193)
分区: 按年 `{YYYY}.parquet`
特点: 同一报告期含 2-6 行（包含修正前各版本），严格 PIT

关键业务列:

| 字段 | 说明 |
|------|------|
| current_assets | 流动资产合计 |
| non_current_assets | 非流动资产合计 |
| total_assets | 资产总计 |
| current_liabilities | 流动负债合计 |
| non_current_liabilities | 非流动负债合计 |
| total_liabilities | 负债合计 |
| total_equity | 所有者权益合计 |
| equity_parent_company | 归属于母公司所有者权益 |
| minority_interest | 少数股东权益 |
| cash_equivalent | 货币资金 |
| net_accts_receivable | 应收账款净额 |
| inventory | 存货 |
| goodwill | 商誉 |
| net_fixed_assets | 固定资产净值 |
| intangible_assets | 无形资产 |
| short_term_loans | 短期借款 |
| long_term_loans | 长期借款 |
| undistributed_profit | 未分配利润 |
| paid_in_capital | 实收资本（股本） |
| capital_reserve | 资本公积 |

> 完整 198 字段见 [[raw/ricequant/cn_cs_fin/bs/ALL/README|`bs/ALL/README.md`]]

---

## [[raw/ricequant/cn_cs_fin/is/ALL/README|is/ALL]] — 利润表（全版本 PIT）

来源: `rqdatac.get_pit_financials_ex(statements="all")`
主键: `(secu_code, quarter, info_date)`
列数: 132 (元数据 5 + 业务 127，含 TTM 衍生字段)
分区: 按年 `{YYYY}.parquet`
特点: 同一报告期含多披露版本，严格 PIT

关键业务列:

| 字段 | 说明 |
|------|------|
| revenue | 营业总收入 |
| operating_revenue | 营业收入 |
| cost_of_goods_sold | 营业成本 |
| gross_profit | 毛利润 |
| selling_expense | 销售费用 |
| ga_expense | 管理费用 |
| financing_expense | 财务费用（净额） |
| r_n_d | 研发费用 |
| profit_from_operation | 营业利润 |
| profit_before_tax | 利润总额 |
| net_profit | 净利润 |
| net_profit_parent_company | 归属于母公司净利润 |
| minority_profit | 少数股东损益 |
| basic_earnings_per_share | 基本每股收益（元/股） |
| adjusted_net_profit | 扣非净利润 |
| non_recurring_pnl | 非经常性损益 |
| ebit | EBIT（息税前利润，= 利润总额 + 财务费用净额） |
| ebitda | EBITDA |
| return_on_equity_weighted_average | 加权平均 ROE |
| operating_revenueTTM | 营业收入 TTM |
| net_profitTTM | 净利润 TTM |
| np_parent_company_ownersTTM | 归母净利润 TTM |
| ebitTTM | EBIT TTM |

> 完整 132 字段见 [[raw/ricequant/cn_cs_fin/is/ALL/README|`is/ALL/README.md`]]

---

## [[raw/ricequant/cn_cs_fin/cf/ALL/README|cf/ALL]] — 现金流量表（全版本 PIT）

来源: `rqdatac.get_pit_financials_ex(statements="all")`
主键: `(secu_code, quarter, info_date)`
列数: 79 (元数据 5 + 业务 74)
分区: 按年 `{YYYY}.parquet`
特点: 同一报告期含多披露版本，严格 PIT

关键业务列:

| 字段 | 说明 |
|------|------|
| cash_received_from_sales_of_goods | 销售商品、提供劳务收到的现金 |
| cash_flow_from_operating_activities | 经营活动产生的现金流量净额 |
| cash_flow_from_investing_activities | 投资活动产生的现金流量净额 |
| cash_flow_from_financing_activities | 筹资活动产生的现金流量净额 |
| net_inc_cash_and_equivalents | 现金净增加额 |
| cash_equivalent_increase | 期末现金及现金等价物余额 |
| fcff | FCFF（企业自由现金流，= OCF - CapEx，注意口径差异） |
| fcfe | FCFE（股权自由现金流） |
| depreciation_and_amortization | 折旧与摊销合计 |
| fixed_asset_depreciation | 固定资产折旧 |
| intangible_asset_amortization | 无形资产摊销 |

> 完整 79 字段见 [[raw/ricequant/cn_cs_fin/cf/ALL/README|`cf/ALL/README.md`]]

---

## ⚠️ 注意事项

### FCFF 口径差异
- **RQ 公式**: `FCFF = OCF - CapEx - 其他投资支出`（不加回利息，实质接近 FCFE）
- **Wind 标准**: `FCFF = OCF - CapEx + 利息支出×(1-税率)`（加回税后利息）
- 差异影响：高负债企业（石油/银行）差距可达 10% 以上；如做 DCF 估值应使用 Wind 口径或自行计算

### EBIT 口径差异
- **RQ 公式**: `EBIT = 利润总额 + 财务费用净额`（扣除利息收入）
- **Wind 标准**: `EBIT = 利润总额 + 利息支出毛额`（不扣利息收入）
- 与聚源 `gild cn_eq_stock_fininfo derived` 的 ebit **完全一致**

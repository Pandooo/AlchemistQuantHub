# ricequant_cn_eq_stock_dividend_event_cash_before_tax_per_share

> 上游: [[raw/ricequant/cn_cs_dividend/README|cn_cs_dividend]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_dividend — dividend_cash_before_tax / 10
- matrix 类型: source_normalized
- 数据变形描述: OTV dividend event matrix; ann_date=declaration announcement date, biz_date=ex-dividend date, value=tax-before cash dividend per share in yuan
- 派生公式: cash_before_tax_per_share = dividend_cash_before_tax / 10. ann_date = declaration_announcement_date if present else ex_dividend_date; biz_date = ex_dividend_date; retain positive cash-dividend events only.
- 初始化时间: 2026-06-06
- 更新时间: 2026-06-06
- 初始化用户: agent
- 当前版本: v1 (更新原因: F2 DP_TTM replication requires ex-dividend rolling event cash dividend instead of precomputed daily dividend_amount_ttm0)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_dividend/README|cn_cs_dividend]]
- raw 字段: secu_code, declaration_announcement_date, ex_dividend_date, dividend_cash_before_tax
- 提取片段: concat yearly cn_cs_dividend partitions; cash_before_tax_per_share = dividend_cash_before_tax / 10; pivot ann=declaration_announcement_date, biz=ex_dividend_date

## 3. 使用限制 + 数据局限
- 适用范围: A stock full market
- 时间范围: 1991-05-02 - 2026-07-09
- 复权方式: not adjusted; cash dividend is tax-before yuan per share
- 频率: event
- 已知局限: Local cn_cs_dividend raw field magnitude aligns with per-10-share cash dividend, so this matrix normalizes by /10 to yuan per share.; Only cash dividend events with non-null ex_dividend_date and positive cash amount are retained.; PIT visibility uses declaration_announcement_date; rows missing that field fall back to ex_dividend_date.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

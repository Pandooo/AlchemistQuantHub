# ricequant_cn_eq_stock_dividend_event

> 上游: [[ricequant-README|ricequant]] · [[cn_cs_dividend-README|cn_cs_dividend]]

## 1. 来源信息

- **matrix_source**: ricequant cn_cs_dividend (rqdatac.get_dividend)
- 来源 raw: [[raw/ricequant/cn_cs_dividend/README|cn_cs_dividend]]
- **raw_fields**: secu_code, declaration_announcement_date, dividend_cash_before_tax, book_closure_date, ex_dividend_date, payable_date, round_lot

## 2. raw 使用描述

- **transform_desc**: 事件流 (长格式, 非 OTV 透视), secu_code → order_book_id, 日期保持原始 Timestamp
- **extract_snippet**: 过滤 ex_dividend_date 非空 + dividend_cash_before_tax > 0, 直接列重命名
- **form**: 事件流 (每行一个分红事件)

## 3. 使用限制 + 数据局限

- **scope**: A 股全市场 (沪深)
- **frequency**: 事件驱动 (非固定频率)
- **time_range**: 1991-05-02 ~ 2026-07-09
- **assets**: 5354 只股票, 50498 条分红事件
- **known_limitations**:
  - dividend_cash_before_tax 单位: 每 10 股 (round_lot=10)
  - 用于 rqalpha BacktestConstraints DividendConfig(mode="matrix")

## 4. 数据替代方向

### 4.1 同类型 (不同源)


### 4.2 同源其他可替代

- [[ricequant_cn_eq_stock_dividend_y_sum]] — 同源年度聚合版, OTV 形态, 用于 Step3 分红连续性判断

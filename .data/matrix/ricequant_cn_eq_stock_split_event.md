# ricequant_cn_eq_stock_split_event

> 上游: [[raw/ricequant/README|ricequant]] · [[raw/ricequant/cn_cs_split/README|cn_cs_split]] · 下游: [[matrix/CATALOG|Matrix CATALOG]]

## 1. 来源信息

- matrix 来源: ricequant.cn_cs_split (rqdatac.get_split)
- 数据变形描述: 事件流 (长格式), secu_code -> order_book_id, ex_date 取 ex_dividend_date, split_factor = cum_factor
- 初始化时间: 2026-05-26
- 更新时间: 2026-05-26
- 初始化用户: codex
- 当前版本: v3 (更新原因: ricequant raw schema refresh + historical split-event backfill)

## 2. raw 使用描述

- 来源 raw: [[raw/ricequant/cn_cs_split/README|cn_cs_split]]
- raw 字段: secu_code, ex_dividend_date, split_coefficient_from, split_coefficient_to, cum_factor
- 提取片段: 过滤 split_factor > 1.0, 列重命名为 order_book_id / ex_date / split_factor
- 形态: 事件流 (每行一个送转事件)

## 3. 使用限制 + 数据局限

- 适用范围: A 股全市场 (沪深)
- 时间范围: 2005-03-21 - 2026-05-27
- 复权方式: 不复权
- 频率: 事件驱动 (非固定频率)
- 覆盖资产: 4132 只股票, 10603 条送转事件
- 已知局限:
  - split_factor = split_coefficient_to / split_coefficient_from (e.g. 10送5 -> factor=1.5)
  - 2005 年前无送转数据 (cn_cs_split raw 起始于 2005)
  - 用于 rqalpha BacktestConstraints SplitConfig(mode="matrix")

## 4. 数据替代方向

### 4.1 同类型 (不同源)

- 暂无其他源的送转事件流 matrix

### 4.2 同源其他可替代

- adj_factor matrix 隐含了送转信息, 但不适用 rqalpha 事件流格式

# ricequant_cn_eq_stock_dividend_y_sum

> 上游: [[raw/ricequant/cn_cs_dividend/README|cn_cs_dividend]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_dividend - 按 ex_year 聚合现金分红
- 数据变形描述: 事件流 → 年度 sum (ex_dividend_date 所在自然年). 双 index ann==biz=YYYY-12-31
- 初始化时间: 2026-05-22
- 更新时间: 2026-05-22
- 初始化用户: panyue
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: .data/raw/ricequant/cn_cs_dividend/
- raw 字段: secu_code, ex_dividend_date, dividend_cash_before_tax
- 提取片段: groupby(secu_code, year(ex_dividend_date))['dividend_cash_before_tax'].sum()

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1991-12-31 - 2026-12-31
- 复权方式: 不复权
- 频率: 1y
- 已知局限: 按 ex_dividend_date (除息日) 计入对应年度, 非公告日; 未含特别分红 special_dividend 标记; ann_date = biz_date 简化版 (PIT 等价于次年初); 严格 PIT 需用方案公告日

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

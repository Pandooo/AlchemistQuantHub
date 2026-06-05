# ricequant_cn_cs_st

> 上游: [[raw/ricequant/cn_cs_st/README|cn_cs_st]]

## 1. 来源信息
- matrix 来源: ricequant.is_st_stock - ST flag
- matrix 类型: raw_direct
- 数据变形描述: Sparse OTV flag; row existence is encoded as 1.0
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_st/README|cn_cs_st]]
- raw 字段: date, secu_code
- 提取片段: raw rows -> is_st=1.0 -> pivot(date,secu_code)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2005-01-04 - 2026-06-05
- 复权方式: 不复权
- 频率: 1d
- 已知局限: Raw contains only ST rows; absence means non-ST and consumer should fill missing values as 0 when needed.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

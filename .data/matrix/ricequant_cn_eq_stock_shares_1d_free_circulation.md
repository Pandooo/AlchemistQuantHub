# ricequant_cn_eq_stock_shares_1d_free_circulation

> 上游: [[raw/ricequant/cn_cs_shares_1d/README|cn_cs_shares_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_shares_1d.free_circulation
- matrix 类型: raw_direct
- 数据变形描述: OTV pivot: date/secu_code/free_circulation -> MultiIndex(ann_date,biz_date) wide stock matrix; ann_date==biz_date for daily share capital data.
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: codex
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_shares_1d/README|cn_cs_shares_1d]]
- raw 字段: date, secu_code, free_circulation
- 提取片段: pd.concat(yearly parquet)[['date','secu_code','free_circulation']] -> MatrixBuilder.build_from_raw(form='OTV')

## 3. 使用限制 + 数据局限
- 适用范围: A股
- 时间范围: 1990-12-19 - 2026-06-04
- 复权方式: 不复权
- 频率: 1d
- 已知局限: (; 暂; 无; )

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_shares_1d_total|ricequant_cn_eq_stock_shares_1d_total]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_shares_1d_total
- [[matrix/ricequant_cn_eq_stock_shares_1d_circulation_a|ricequant_cn_eq_stock_shares_1d_circulation_a]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_shares_1d_circulation_a

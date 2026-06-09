# wind_cn_eq_stock_fininfo_is_adjusted_pit_net_profit

> 上游: [[raw/wind/cn_eq_stock_fininfo/is/README|cn_eq_stock_fininfo IS]]

## 1. 来源信息
- matrix 来源: wind.AShareIncomeStatement (MRQ)
- matrix 类型: **raw_direct** (statement_type 过滤)
- source_type: raw_direct
- 数据变形描述: statement_type in (408004000, 408050000) → Adjusted 合并; 同 (ann_date, biz_date, stock) 内 408050000 优先
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_stock_fininfo/is/README|cn_eq_stock_fininfo IS MRQ]]
- raw 字段: wind_code, actual_ann_dt, report_period, statement_type, net_profit_excl_min_int_inc
- 提取片段: WHERE statement_type IN ('408004000','408050000')

## 3. 使用限制 + 数据局限
- 适用范围: WHF get_data() 中的 Adjusted 侧 (name+'Adjusted')
- 时间范围: 1990-06-30 - 2026-03-31
- 单位: **元**
- statement_type: 408004000 (调整合并) + 408050000 (调整前)
- 已知局限: Adjusted 报表可能含后验修正, 非严格 PIT

## 4. 数据替代方向
### 4.1 同类型
- [[matrix/wind_cn_eq_stock_fininfo_is_original_pit_net_profit|Original]]
### 4.2 OA 合并版
- [[matrix/wind_cn_eq_stock_fininfo_is_oa_pit_net_profit|OA merged]]

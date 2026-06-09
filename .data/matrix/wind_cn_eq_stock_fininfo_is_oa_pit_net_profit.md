# wind_cn_eq_stock_fininfo_is_oa_pit_net_profit

> 上游: [[matrix/wind_cn_eq_stock_fininfo_is_original_pit_net_profit|Original]] · [[matrix/wind_cn_eq_stock_fininfo_is_adjusted_pit_net_profit|Adjusted]]

## 1. 来源信息
- matrix 来源: Original + Adjusted PIT 合并
- matrix 类型: **factor** (OA 合并)
- source_type: factor
- 数据变形描述: WHF financial_statement.py get_data() 的 matrix 层复现 — Original (408001000+408005000) + Adjusted (408004000+408050000) 按 4 规则合并: 同 (ann_date, biz_date, stock) 时 Adjusted 优先 (NaN 除外); 不同 ann_date 时 PIT slice 天然取最晚公告; 不同 biz_date 时 Q0 选最大 biz_date
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 合并逻辑 (对齐 WHF get_data()):
  - Original: statement_type in (408001000, 408005000), 内部 408005000 > 408001000
  - Adjusted: statement_type in (408004000, 408050000), 内部 408050000 > 408004000
  - OA 合并: concat(Original pri=0, Adjusted pri=1) → sort → dedup(ann,biz,stock, keep=last)
  - Flag1 (report_period mismatch): PIT Q0 取 max biz_date, 天然由更及时的源胜出
  - Flag2 (Adjusted NaN): NaN 行已在 build_group 时 dropna, Original 自动补位
  - Flag3 (Original ann_date 更晚): PIT slice 取 latest ann_date, 自动选 Original
  - Flag4 (statement_type 比较): 仅 Notice/Express, formal 不适用

## 3. 使用限制 + 数据局限
- 适用范围: WHF 所有使用 get_data() 的正式财报因子 (EP/ROA/SALE/NP 等)
- 时间范围: 1990-06-30 - 2026-03-31
- 单位: **元**
- 已知局限: Adjusted 含后验修正, 非严格 PIT; 与 RQ PIT 全版本存在差异

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company|RQ formal]]: RQ PIT 全版本 (优先源)
### 4.2 下游合并
- [[matrix/wind_cn_eq_stock_finnoticeexpress_oa_pit_net_profit|finnoticeexpress OA]] (notice+express+formal_OA)
- [[matrix/wind_cn_eq_stock_finexpress_oa_pit_net_profit|finexpress OA]] (express+formal_OA)

# gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode

> 上游: [[raw/gild/cn_eq_index_basicinfo/README|cn_eq_index_basicinfo]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_index_basicinfo + gild.cn_eq_stock_industry standard=37
- matrix 类型: raw_direct
- 数据变形描述: OV static mapping: CITIC 2019 level-1 industry index code -> Gild stock-industry firstindustrycode, joined by current industry Chinese name.
- 初始化时间: 2026-06-08
- 更新时间: 2026-06-08
- 初始化用户: agent
- 当前版本: v4 (更新原因: data-pipeline-update external refresh)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_index_basicinfo/README|cn_eq_index_basicinfo]]
- raw 字段: secucode, secuabbr, industrystandard, industrytype, indextype, componenttype, indexdesigntype, relationship, firstindustrycode, firstindustryname
- 提取片段: filter industrystandard=37, indextype=30, componenttype=1001, indexdesigntype=1, relationship=5, active CI005*** first-level indexes; join current standard=37 firstindustryname after removing prefix.

## 3. 使用限制 + 数据局限
- 适用范围: CITIC 2019 level-1 A-share industry indexes, 30 industries
- 时间范围: 1970-01-01 - 1970-01-01
- 复权方式: not applicable
- 频率: static
- 已知局限: Static dictionary mapping; historical stock membership still comes from gild_cn_eq_stock_industry_zx1_firstindustrycode event_state_snapshot.; Index quote CI005030 starts in 2017; before that date the industry can be present in stock industry mapping but has no tradable index quote.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

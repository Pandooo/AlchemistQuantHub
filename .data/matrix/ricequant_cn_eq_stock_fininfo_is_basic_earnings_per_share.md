# ricequant_cn_eq_stock_fininfo_is_basic_earnings_per_share

> 上游: [[raw/ricequant/cn_cs_fin/README|cn_cs_fin]]

## 1. 来源信息
- matrix 来源: RiceQuant rqdatac.get_pit_financials_ex(statements='all')
- 数据变形描述: OTV PIT actual EPS: ann_date=info_date, biz_date=quarter converted to quarter-end, value=basic_earnings_per_share
- 初始化时间: 2026-06-02
- 更新时间: 2026-06-02
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_fin/is/ALL/README|ALL]]
- raw 字段: secu_code, quarter, info_date, basic_earnings_per_share
- 提取片段: RawCatalog rq_cn_cs_fin_is_all; select secu_code, quarter, info_date, basic_earnings_per_share

## 3. 使用限制 + 数据局限
- 适用范围: A-share all market, RiceQuant PIT income statement
- 时间范围: 2005-03-31 - 2026-03-31
- 复权方式: N/A
- 频率: 1q PIT
- 已知局限: Uses RiceQuant actual basic EPS, not forecast EPS.; Multiple disclosure versions are preserved by ann_date.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[raw/gild/cn_eq_stock_fininfo/is/pit/README|gild is pit]]: GILD income statement PIT basiceps candidate; not used for primary build.
- [[raw/wind/cn_eq_stock_fininfo/is/Q/README|wind is Q]]: Wind quarterly income statement s_fa_eps_basic candidate; not used for primary build.

### 4.2 同源其他可替代
- (待 agent 补充)

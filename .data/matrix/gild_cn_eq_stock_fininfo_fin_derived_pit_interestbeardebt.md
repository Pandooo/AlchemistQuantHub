# gild_cn_eq_stock_fininfo_fin_derived_pit_interestbeardebt

> 上游: [[raw/gild/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_stock_fininfo/fin_derived — interestbeardebt
- matrix 类型: raw_direct
- 数据变形描述: OTV dual index: pivot(ann=infopubldate, biz=enddate x symbol) -> interestbeardebt
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: legacy_single_factors_daily IDOA strict interest-bearing debt input)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_stock_fininfo/fin_derived/README|fin_derived]]
- raw 字段: secucode, secumarket, infopubldate, enddate, interestbeardebt
- 提取片段: read all yearly partitions; map secucode+secumarket to Wind symbol; pivot ann=infopubldate,biz=enddate,value=interestbeardebt

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1990-06-30 - 2026-03-31
- 复权方式: 不复权
- 频率: 1q
- 已知局限: 保留 Gild LC_FSDerivedData PIT 多版本披露; 消费端按 ann_date <= T 做 PIT 切片; 该字段为供应商衍生带息债务原始值, 不做跨源融合或业务筛选

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gild_cn_eq_stock_fininfo_cf_q_netoperatecashflow|gild_cn_eq_stock_fininfo_cf_q_netoperatecashflow]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_cf_q_netoperatecashflow
- [[matrix/gild_cn_eq_stock_fininfo_is_ttm_totalprofit|gild_cn_eq_stock_fininfo_is_ttm_totalprofit]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_is_ttm_totalprofit
- [[matrix/gild_cn_eq_stock_fininfo_bs_pit_bondspayable|gild_cn_eq_stock_fininfo_bs_pit_bondspayable]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_bs_pit_bondspayable
- [[matrix/gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners|gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_is_ttm_npparentcompanyowners
- [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners
- [[matrix/gild_cn_eq_stock_fininfo_is_y_npparentcompanyowners|gild_cn_eq_stock_fininfo_is_y_npparentcompanyowners]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_is_y_npparentcompanyowners
- [[matrix/gild_cn_eq_stock_fininfo_is_q_totaloperatingrevenue|gild_cn_eq_stock_fininfo_is_q_totaloperatingrevenue]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_is_q_totaloperatingrevenue
- [[matrix/gild_cn_eq_stock_fininfo_is_ttm_totaloperatingrevenue|gild_cn_eq_stock_fininfo_is_ttm_totaloperatingrevenue]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_is_ttm_totaloperatingrevenue
- [[matrix/gild_cn_eq_stock_fininfo_derived_ttm_netprofitcut|gild_cn_eq_stock_fininfo_derived_ttm_netprofitcut]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_derived_ttm_netprofitcut
- [[matrix/gild_cn_eq_stock_fininfo_bs_pit_goodwill|gild_cn_eq_stock_fininfo_bs_pit_goodwill]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_bs_pit_goodwill
- [[matrix/gild_cn_eq_stock_fininfo_bs_pit_inventories|gild_cn_eq_stock_fininfo_bs_pit_inventories]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_bs_pit_inventories
- [[matrix/gild_cn_eq_stock_fininfo_bs_pit_cashequivalents|gild_cn_eq_stock_fininfo_bs_pit_cashequivalents]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_bs_pit_cashequivalents
- [[matrix/gild_cn_eq_stock_fininfo_bs_pit_totalassets|gild_cn_eq_stock_fininfo_bs_pit_totalassets]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_bs_pit_totalassets
- [[matrix/gild_cn_eq_stock_fininfo_bs_pit_fixedassets|gild_cn_eq_stock_fininfo_bs_pit_fixedassets]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_bs_pit_fixedassets
- [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|gild_cn_eq_stock_fininfo_is_q_infopubldate_days]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_is_q_infopubldate_days
- [[matrix/gild_cn_eq_stock_fininfo_bs_pit_totalliability|gild_cn_eq_stock_fininfo_bs_pit_totalliability]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_bs_pit_totalliability
- [[matrix/gild_cn_eq_stock_fininfo_derived_pit_npdeductnonrecurringpl|gild_cn_eq_stock_fininfo_derived_pit_npdeductnonrecurringpl]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_stock_fininfo_derived_pit_npdeductnonrecurringpl

# gild_cn_fund_nav_1d_nvdailygrowthrate

> 上游: [[raw/gild/cn_fund_nav/README|cn_fund_nav]]

## 1. 来源信息
- matrix 来源: gild.MF_NetValue + MF_AdjustingFactor (JYDB)
- 数据变形描述: OTV: 日频基金净值, 指标 nvdailygrowthrate (单位净值日增长率 (ratio, 非%)); pivot(enddate × fundcode → nvdailygrowthrate)
- 初始化时间: 2026-05-21
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v3 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: .data/raw/gild/cn_fund_nav/
- raw 字段: fundcode, enddate, nvdailygrowthrate
- 提取片段: pivot(index=enddate, columns=fundcode, values=nvdailygrowthrate)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场公募基金
- 时间范围: 2001-09-21 - 2026-06-03
- 复权方式: 不复权
- 频率: 1d
- 已知局限: nvdailygrowthrate 是 ratio 非百分比 (-0.0077 = -0.77%); growthratefactor / reinvestratefactor 仅除权日有值 (~0.12%), 其余 NaN; nv (净资产值) ~98% 缺失, 仅定期报告日有值; dailyprofit / latestweeklyyield 仅货币基金有值; 货币单位混合: QDII 美元份额为美元, 其他为人民币

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- .data/matrix/gild_cn_fund_nav_1d_accumulatedunitnv.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_fund_nav_1d_accumulatedunitnv
- .data/matrix/gild_cn_fund_nav_1d_reinvestratefactor.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_fund_nav_1d_reinvestratefactor
- .data/matrix/gild_cn_fund_nav_1d_latestweeklyyield.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_fund_nav_1d_latestweeklyyield
- .data/matrix/gild_cn_fund_nav_1d_nv.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_fund_nav_1d_nv
- .data/matrix/gild_cn_fund_nav_1d_unitnv.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_fund_nav_1d_unitnv
- .data/matrix/gild_cn_fund_nav_1d_growthratefactor.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_fund_nav_1d_growthratefactor
- .data/matrix/gild_cn_fund_nav_1d_dailyprofit.parquet: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_fund_nav_1d_dailyprofit

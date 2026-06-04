# ricequant_cn_eq_index_quote_1d_close

> 上游: [[raw/ricequant/cn_indx_quote_1d/README|cn_indx_quote_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_indx_quote_1d close
- 数据变形描述: OTV: pivot date x secu_code -> close for all locally cached RiceQuant indexes
- 初始化时间: 2026-05-30
- 更新时间: 2026-06-01
- 初始化用户: codex
- 当前版本: v2 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_indx_quote_1d/README|cn_indx_quote_1d]]
- raw 字段: secu_code, date, close
- 提取片段: load all yearly parquet partitions; pivot(index=date, columns=secu_code, values=close)

## 3. 使用限制 + 数据局限
- 适用范围: China equity/index market: all indexes present in local RiceQuant cn_indx_quote_1d raw cache
- 时间范围: 2005-01-03 - 2026-05-29
- 复权方式: 不复权
- 频率: 1d
- 已知局限: Index point close; no adjustment factor is applied.; Coverage follows the locally cached RiceQuant index universe.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_index_quote_1d_close_csi_dividend|ricequant_cn_eq_index_quote_1d_close_csi_dividend]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_index_quote_1d_close_csi_dividend

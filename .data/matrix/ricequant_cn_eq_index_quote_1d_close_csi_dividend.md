# ricequant_cn_eq_index_quote_1d_close_csi_dividend

> 上游: [[raw/ricequant/cn_indx_quote_1d/README|cn_indx_quote_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_indx_quote_1d - CSI Dividend 000922 close
- 数据变形描述: Filter secu_code contains 000922 then OTV rebuild after raw sync 2026-05-26
- 初始化时间: 2026-05-26
- 更新时间: 2026-06-01
- 初始化用户: codex
- 当前版本: v4 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_indx_quote_1d/README|cn_indx_quote_1d]]
- raw 字段: secu_code, date, close
- 提取片段: filter secu_code contains '000922' -> pivot close

## 3. 使用限制 + 数据局限
- 适用范围: CSI Dividend index 000922
- 时间范围: 2005-01-04 - 2026-05-29
- 复权方式: 不复权
- 频率: 1d
- 已知局限: Price index close; not total-return dividend reinvested index.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

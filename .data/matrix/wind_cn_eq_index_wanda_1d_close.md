# wind_cn_eq_index_wanda_1d_close

> 上游: [[raw/wind/cn_eq_index_wanda/README|cn_eq_index_wanda]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_index_wanda 881001.WI close
- 数据变形描述: OTV: pivot trade_dt x wind_code -> s_dq_close
- 初始化时间: 2026-05-30
- 更新时间: 2026-06-04
- 初始化用户: codex
- 当前版本: v3 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_index_wanda/README|cn_eq_index_wanda]]
- raw 字段: wind_code, trade_dt, s_dq_close
- 提取片段: filter local raw rows; pivot(index=trade_dt, columns=wind_code, values=s_dq_close)

## 3. 使用限制 + 数据局限
- 适用范围: Wind All-A index 881001.WI
- 时间范围: 1990-12-19 - 2026-06-03
- 复权方式: 不复权
- 频率: 1d
- 已知局限: Single-index close matrix for Wind All-A benchmark.; Index point close; no adjustment factor is applied.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

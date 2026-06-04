# gild_cn_eq_index_quote_zz_all_close

> 上游: [[raw/gild/cn_eq_index_quote/README|gild 指数日行情]] · 下游: [[matrix/CATALOG|Matrix CATALOG]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_index_quote — 000985 中证全指 close_price
- 数据变形描述: OTV: filter secu_code=000985, pivot(trading_day x secu_code) -> close_price
- 初始化时间: 2026-05-20
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v3 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: .data/raw/gild/cn_eq_index_quote/
- raw 字段: secu_code, trading_day, close_price
- 提取片段: filter secu_code == '000985'; pivot(index=trading_day, columns=secu_code, values='close_price')

## 3. 使用限制 + 数据局限
- 适用范围: 中证全指 000985
- 时间范围: 2004-12-31 - 2026-06-03
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 为兼容 UMR standard 常量命名保留 zz_all 旧名; 实际为中证全指 000985; 行情类 ann_date=biz_date=trading_day

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

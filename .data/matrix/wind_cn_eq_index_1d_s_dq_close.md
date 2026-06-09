# wind_cn_eq_index_1d_s_dq_close

> 上游: [[raw/wind/cn_eq_index_mktinfo_1d/README|cn_eq_index_mktinfo_1d]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_index_mktinfo_1d + wind.cn_eq_index_wind_industries_mktinfo_1d — s_dq_close
- matrix 类型: source_normalized
- 数据变形描述: OTV source-normalized union of Wind ordinary and Wind self/industry index closes
- 派生公式: 同一 Wind 数据源内将普通指数 AIndexEODPrices 与 Wind 行业/自编指数 AIndexWindIndustriesEOD 的同结构字段 (trade_dt, wind_code, s_dq_close) 合并为统一指数收盘价矩阵；不做收益、筛选、滚动或因子层业务处理。重复 (trade_dt, wind_code) 按源顺序保留最后一条。
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v1 (更新原因: generic Wind index close matrix replacing legacy 881001-only close input)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_index_mktinfo_1d/README|cn_eq_index_mktinfo_1d]]
- raw 字段: wind_code, trade_dt, s_dq_close
- 提取片段: read cn_eq_index_mktinfo_1d and cn_eq_index_wind_industries_mktinfo_1d yearly partitions; concat same-schema close rows; drop duplicate (trade_dt, wind_code); pivot field=s_dq_close

## 3. 使用限制 + 数据局限
- 适用范围: Wind 普通指数 + Wind 行业/自编指数全量
- 时间范围: 1990-01-04 - 2026-06-04
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 该矩阵合并同一 Wind 源内两张指数行情表的收盘价字段；raw 原始表结构仍分别保留。; 第二个上游 raw 为 [[raw/wind/cn_eq_index_wind_industries_mktinfo_1d/README|cn_eq_index_wind_industries_mktinfo_1d]]。; 需要特定指数时由消费侧按 wind_code 切列，例如 UMR 因子使用 881001.WI。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

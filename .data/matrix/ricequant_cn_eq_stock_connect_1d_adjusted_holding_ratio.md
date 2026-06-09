# ricequant_cn_eq_stock_connect_1d_adjusted_holding_ratio

> 上游: [[raw/ricequant/cn_cs_connect_1d/README|cn_cs_connect_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_connect_1d raw-direct - adjusted_holding_ratio
- matrix 类型: raw_direct
- 数据变形描述: OTV dual index (ann==biz=trading_date); direct RiceQuant stock connect field
- 初始化时间: 2026-06-06
- 更新时间: 2026-06-06
- 初始化用户: agent
- 当前版本: v1 (更新原因: enable legacy_whf_factors_daily northbound factor replication)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_connect_1d/README|cn_cs_connect_1d]]
- raw 字段: secu_code, trading_date, adjusted_holding_ratio
- 提取片段: read all yearly partitions; pivot field=adjusted_holding_ratio, ann_date=trading_date, biz_date=trading_date

## 3. 使用限制 + 数据局限
- 适用范围: A 股陆股通持股汇总
- 时间范围: 2017-03-17 - 2026-03-31
- 复权方式: not adjusted
- 频率: 1d
- 已知局限: RiceQuant get_stock_connect starts after stock-connect launch dates; early dates may only cover Shanghai connect names.; holding_ratio fields keep RiceQuant source units and denominator definitions.; This builder only creates raw-direct matrices; rolling northbound factors are computed in factor layer.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_connect_1d_holding_ratio|ricequant_cn_eq_stock_connect_1d_holding_ratio]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_connect_1d_holding_ratio
- [[matrix/ricequant_cn_eq_stock_connect_1d_shares_holding|ricequant_cn_eq_stock_connect_1d_shares_holding]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_connect_1d_shares_holding

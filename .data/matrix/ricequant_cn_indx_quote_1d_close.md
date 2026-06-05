# ricequant_cn_indx_quote_1d_close

> 上游: [[raw/ricequant/cn_indx_quote_1d/README|cn_indx_quote_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_indx_quote_1d — close
- matrix 类型: raw_direct
- 数据变形描述: OTV dual-index pivot date x secu_code -> close
- 初始化时间: 2026-06-04
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v1 (更新原因: legacy_single_factors_daily industry_combo uses SW1 801xxx industry index returns)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_indx_quote_1d/README|cn_indx_quote_1d]]
- raw 字段: secu_code, date, close
- 提取片段: read all yearly partitions <= current year; pivot field=close

## 3. 使用限制 + 数据局限
- 适用范围: RiceQuant index daily close, including SW1 801xxx.INDX industry indexes
- 时间范围: 2005-01-03 - 2026-06-03
- 复权方式: 指数无复权
- 频率: 1d
- 已知局限: 指数行情按 ann_date == biz_date == date 存储；行业组合消费侧自行选择 801xxx.INDX 行业指数列。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

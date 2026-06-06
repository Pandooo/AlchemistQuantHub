# ricequant_cn_indx_quote_1d_close

> 上游: [[raw/ricequant/cn_indx_quote_1d/README|cn_indx_quote_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_indx_quote_1d - close
- matrix 类型: raw_direct
- 数据变形描述: OTV direct index close pivot (ann==biz=date)
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v2 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_indx_quote_1d/README|cn_indx_quote_1d]]
- raw 字段: secu_code, date, close
- 提取片段: load all yearly parquet partitions; pivot(index=date, columns=secu_code, values=close)

## 3. 使用限制 + 数据局限
- 适用范围: 中国指数市场：本地 RiceQuant cn_indx_quote_1d 缓存内全部指数，保留 legacy cn_indx matrix 命名
- 时间范围: 2005-01-03 - 2026-06-05
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 指数点位无复权概念；覆盖范围跟随本地 cn_indx_quote_1d raw 缓存。; 该 matrix 保留历史 cn_indx 命名；新建指数行情 matrix 优先使用 cn_eq_index 命名。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

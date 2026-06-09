# wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_close

> 上游: [[raw/wind/cn_eq_index_wind_industries_mktinfo_1d/README|cn_eq_index_wind_industries_mktinfo_1d]]

## 1. 来源信息
- matrix 来源: wind.cn_eq_index_wind_industries_mktinfo_1d - s_dq_close
- matrix 类型: raw_direct
- 数据变形描述: OTV direct Wind industry index market field (ann=biz=trade_dt)
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v2 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_eq_index_wind_industries_mktinfo_1d/README|cn_eq_index_wind_industries_mktinfo_1d]]
- raw 字段: trade_dt, wind_code, s_dq_close
- 提取片段: raw[['trade_dt','wind_code','s_dq_close']].dropna(...) -> pivot(ann=biz=trade_dt)

## 3. 使用限制 + 数据局限
- 适用范围: Wind 行业/主题指数日行情
- 时间范围: 1990-01-04 - 2026-06-08
- 复权方式: 不复权
- 频率: 1d
- 已知局限: (暂无)

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

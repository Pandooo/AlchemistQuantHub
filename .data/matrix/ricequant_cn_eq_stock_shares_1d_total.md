# ricequant_cn_eq_stock_shares_1d_total

> 上游: [[raw/ricequant/cn_cs_shares_1d/README|cn_cs_shares_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_shares_1d
- 数据变形描述: OTV: pivot(ann=date, biz=date × secu_code) → total
- 初始化时间: 2026-06-02
- 更新时间: 2026-06-02
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_shares_1d/README|cn_cs_shares_1d]]
- raw 字段: secu_code, date, total
- 提取片段: raw[['secu_code','date','total']].dropna(subset=['secu_code','date']) -> OTV daily total shares pivot

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 1990-12-19 - 2026-06-02
- 复权方式: 不复权
- 频率: 1d
- 已知局限: ann_date=biz_date=date; legacy EPS_TTM_ACCELERATION uses quarter-end rows where date suffix is 0331/0630/0930/1231; RiceQuant total shares replaces legacy Wind AShareEODDerivativeIndicator.TOT_SHR_TODAY; source difference must remain in align notes

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

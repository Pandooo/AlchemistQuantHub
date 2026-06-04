# ricequant_cn_eq_stock_vwap_1d_vwap

> 上游: [[raw/ricequant/cn_cs_vwap_1d/README|cn_cs_vwap_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_vwap_1d - vwap
- 数据变形描述: OTV rebuild after VWAP 2026 raw repair on 2026-05-26
- 初始化时间: 2026-05-26
- 更新时间: 2026-06-02
- 初始化用户: codex
- 当前版本: v6 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_vwap_1d/README|cn_cs_vwap_1d]]
- raw 字段: secu_code, date, vwap
- 提取片段: raw[['secu_code', 'date', 'vwap']] -> pivot ann=biz=date, columns=secu_code, values=vwap

## 3. 使用限制 + 数据局限
- 适用范围: A stock full market
- 时间范围: 2000-01-04 - 2026-06-01
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 停牌日无记录; 未做交易日补齐; VWAP 为 RQData 日频成交量加权均价

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- (待 agent 补充)

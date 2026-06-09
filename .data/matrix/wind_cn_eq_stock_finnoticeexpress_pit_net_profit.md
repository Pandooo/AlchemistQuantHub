# wind_cn_eq_stock_finnoticeexpress_pit_net_profit

> 上游: [[matrix/wind_cn_eq_stock_profitnotice_pit_netprofitmin|notice NP]] · [[matrix/wind_cn_eq_stock_profitexpress_pit_net_profit|express NP]] · [[matrix/wind_cn_eq_stock_fininfo_is_pit_net_profit|formal NP]]

## 1. 来源信息
- matrix 来源: 三个 raw_direct PIT matrix 的组合
- matrix 类型: **factor** (多源合并)
- source_type: factor
- 数据变形描述: WHF get_notice_data('S_PROFITNOTICE_NETPROFITMIN') 的 matrix 层复现 — concat(预告NP×10000, 快报NP, 正式NP), 按 statement_type 优先级去重 (同 ann_date+biz_date+stock: formal>express>notice)
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 matrix:
  - [[matrix/wind_cn_eq_stock_profitnotice_pit_netprofitmin|notice NP]] (priority=-1)
  - [[matrix/wind_cn_eq_stock_profitexpress_pit_net_profit|express NP]] (priority=0)
  - [[matrix/wind_cn_eq_stock_fininfo_is_pit_net_profit|formal NP 408001000]] (priority=2)
- 合并逻辑: stack→concat→sort(stock,biz,ann,priority)→dedup(ann,biz,stock,keep=last)→unstack
- WHF 参考: dumper_FileSync_AShare.py get_notice_data() + get_express_data()

## 3. 使用限制 + 数据局限
- 适用范围: WHF NoticeNPMin 因子的归母净利数据源 (Original 口径)
- 时间范围: 1990-06-30 - 2026-06-30
- 单位: **元**
- 已知局限:
  1. 当前仅 Original (408001000), 未含 WHF 的 Adjusted (408004000) + get_data() 4 规则合并
  2. formal 仅含 408001000, 缺 408005000 (极少量, <1% 行)
  3. Wind formal 可能含后验修正, 严格 PIT 应优先 RQ

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company|RQ formal NP]] + [[matrix/ricequant_cn_eq_stock_forecast_event_forecast_np_floor|RQ forecast NP]]: RQ 等价组合
### 4.2 同源其他可替代
- (后续可构建 Adjusted 版本 + get_data() 合并)

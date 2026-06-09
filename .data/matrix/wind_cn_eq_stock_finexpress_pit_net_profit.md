# wind_cn_eq_stock_finexpress_pit_net_profit

> 上游: [[matrix/wind_cn_eq_stock_profitexpress_pit_net_profit|express NP]] · [[matrix/wind_cn_eq_stock_fininfo_is_pit_net_profit|formal NP]]

## 1. 来源信息
- matrix 来源: 两个 raw_direct PIT matrix 的组合
- matrix 类型: **factor** (多源合并)
- source_type: factor
- 数据变形描述: WHF get_express_data('NET_PROFIT_EXCL_MIN_INT_INC') 的 matrix 层复现 — concat(快报NP, 正式NP), 按 statement_type 优先级去重
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1

## 2. raw 使用描述
- 来源 matrix:
  - [[matrix/wind_cn_eq_stock_profitexpress_pit_net_profit|express NP]] (priority=0)
  - [[matrix/wind_cn_eq_stock_fininfo_is_pit_net_profit|formal NP 408001000]] (priority=2)
- 合并逻辑: stack→concat→sort→dedup→unstack

## 3. 使用限制 + 数据局限
- 适用范围: WHF ExpressNP 因子的归母净利数据源 (Original)
- 时间范围: 1990-06-30 - 2026-03-31
- 单位: **元**

## 4. 数据替代方向
### 4.1 同类型
- RQ formal NP (不含快报层)
### 4.2 同源
- [[matrix/wind_whf_notice_np_min_pit|notice_np_min]]: 含预告的三合一版本

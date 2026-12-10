# ALIGN DIFF — PERSISTENT_BUYBACK_CANCEL_V1

## §3.1.1 终态指标锚点 (SPEC.9 vs 实际)

| 锚点 | 区间 | 实际 | 偏差 | 判定 |
|---|---|---|---|---|

## §3.1.2 中间产物锚点 (SPEC.9.3 vs 实际)

| 锚点 | 原文值 | 实际 | 偏差 | 判定 | 来源 |
|---|---|---|---|---|---|
| 信号用途 | (未解析) | — | — | ⚠️ unmatched | 状态 |
| 回购事件 (procedure/purpose/value/percent/date) | (未解析) | — | — | ⚠️ unmatched | **[缺]** → 缺口表 5.5 |
| PE (TTM) | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 (1991~2026) |
| PB | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 (1991~2026) |
| CFO TTM (F3 三时点) | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 (2005~2026) |
| 总负债 / 总资产 | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 (2005~2026) |
| FCF 代理 (F4, 0.3.2 起) | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 |
| 总市值 | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 |
| 全A成员 | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 |
| 沪深300成员 | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 |
| 中证500成员 | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 |
| ST | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 (2005~) |
| 停牌 | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 (2000~) |
| 上市日期 | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 |
| rqalpha 行情 (open/close/high/low/volume/...) | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 (2000~) |
| 基准指数行情 | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 (watermark 滞后 1 日, 回测前 update) |
| 涨跌停价 | (未解析) | — | — | ⚠️ unmatched | ✓ 在位 |
| 分红事件流 | (未解析) | — | — | ⚠️ unmatched | **[缺]** → 缺口表 5.5 (registry 已有契约, 回放重建) |
| 送转事件流 | (未解析) | — | — | ⚠️ unmatched | **[缺]** → 缺口表 5.5 (registry 已有契约, 回放重建) |
| 信号 | (未解析) | — | — | ⚠️ unmatched | 语义差异 |
| 全A基准 | (未解析) | — | — | ⚠️ unmatched | 881001 含 ST/次新全样本, 000985 剔除 ST 且新股满 3 个月入样 |
| FCF | (未解析) | — | — | ⚠️ unmatched | 含投资+筹资现金流净额 (借款增加现金也计入) |
| 完成率>80% | (未解析) | — | — | ⚠️ unmatched | 预案-完成无法关联 |
| matrix | (未解析) | — | — | ⚠️ unmatched | 阻塞 |
| `ricequant_cn_eq_stock_buy_back_event` | (未解析) | — | — | ⚠️ unmatched | construct 前必须完成 |
| `ricequant_cn_eq_stock_dividend_event` | (未解析) | — | — | ⚠️ unmatched | backtest 前必须完成 |
| `ricequant_cn_eq_stock_split_event` | (未解析) | — | — | ⚠️ unmatched | backtest 前必须完成 |
| `ricequant_cn_eq_index_quote_1d_close` | (未解析) | — | — | ⚠️ unmatched | backtest 前刷新 |
| 参数 | (未解析) | — | — | ⚠️ unmatched |  |
| strategy | (未解析) | — | — | ⚠️ unmatched |  |
| start_date | (未解析) | — | — | ⚠️ unmatched |  |
| end_date | (未解析) | — | — | ⚠️ unmatched |  |
| initial_cash | (未解析) | — | — | ⚠️ unmatched |  |
| benchmark | (未解析) | — | — | ⚠️ unmatched |  |
| frequency | (未解析) | — | — | ⚠️ unmatched |  |
| universe | (未解析) | — | — | ⚠️ unmatched |  |
| stock_fields | (未解析) | — | — | ⚠️ unmatched |  |
| index_fields | (未解析) | — | — | ⚠️ unmatched |  |
| constraints | (未解析) | — | — | ⚠️ unmatched |  |
| commission_multiplier | (未解析) | — | — | ⚠️ unmatched |  |
| extra_mods | (未解析) | — | — | ⚠️ unmatched |  |
| log_level | (未解析) | — | — | ⚠️ unmatched |  |
| plot | (未解析) | — | — | ⚠️ unmatched |  |
| 标识符 | (未解析) | — | — | ⚠️ unmatched | window |
| w24n2_alla | (未解析) | — | — | ⚠️ unmatched | 24 |
| w12n1_alla | (未解析) | — | — | ⚠️ unmatched | 12 |
| w36y3_alla | (未解析) | — | — | ⚠️ unmatched | 36 |
| w24n2_csi800 | (未解析) | — | — | ⚠️ unmatched | 24 |
| w12n1_csi800 | (未解析) | — | — | ⚠️ unmatched | 12 |
| w36y3_csi800 | (未解析) | — | — | ⚠️ unmatched | 36 |
| w24n2_csi300 | (未解析) | — | — | ⚠️ unmatched | 24 |
| w12n1_csi300 | (未解析) | — | — | ⚠️ unmatched | 12 |
| w36y3_csi300 | (未解析) | — | — | ⚠️ unmatched | 36 |

## 聚合
- total: 53
- ✅ within: 0
- ⬆️ above: 0
- ⬇️ below: 0
- ❌ flag: 0
- ⚠️ unmatched: 53
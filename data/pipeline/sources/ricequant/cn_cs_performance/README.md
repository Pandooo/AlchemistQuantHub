# cn_cs_performance — 财务快报 matrix 管线

## 用途

从 `.data/raw/ricequant/cn_cs_performance/` 的 RiceQuant 财务快报 raw 构建股票级 PIT 事件 matrix。

## 产物

| matrix | 说明 |
|---|---|
| `ricequant_cn_eq_stock_performance_event_np_parent_owners` | 快报归属于母公司净利润 |
| `ricequant_cn_eq_stock_performance_event_operating_revenue` | 快报营业收入 |
| `ricequant_cn_eq_stock_performance_event_operating_profit` | 快报营业利润 |

## 构建

```bash
.venv/bin/python3 data/pipeline/sources/ricequant/cn_cs_performance/build_performance_matrices.py --dry-run
.venv/bin/python3 data/pipeline/sources/ricequant/cn_cs_performance/build_performance_matrices.py
```

## 口径说明

- raw 来源为 RiceQuant `current_performance` 落地结果。
- `ann_date=info_date`，`biz_date=end_date`，保留快报披露事件 PIT 语义。
- 本管线只做 raw-direct matrix，不与正式财报或业绩预告合并；FAST 因子的覆盖顺序在因子层实现。


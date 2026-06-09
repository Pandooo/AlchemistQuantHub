# cn_cs_forecast — 业绩预告 matrix 管线

## 用途

从 `.data/raw/ricequant/cn_cs_forecast/` 的 RiceQuant 业绩预告 raw 构建股票级 PIT 事件 matrix。

## 产物

| matrix | 说明 |
|---|---|
| `ricequant_cn_eq_stock_forecast_event_forecast_earning_floor` | 预告归母净利润下限 |
| `ricequant_cn_eq_stock_forecast_event_forecast_np_floor` | 预告净利润下限 |

## 构建

```bash
.venv/bin/python3 data/pipeline/sources/ricequant/cn_cs_forecast/build_forecast_matrices.py --dry-run
.venv/bin/python3 data/pipeline/sources/ricequant/cn_cs_forecast/build_forecast_matrices.py
```

## 口径说明

- raw 来源为 RiceQuant `performance_forecast` 落地结果。
- `ann_date=info_date`，`biz_date=end_date`，保留业绩预告披露事件 PIT 语义。
- 当前同时落 `forecast_earning_floor` 和 `forecast_np_floor`，用于 WHF FAST 因子 smoke 中确认旧 `NoticeNPMin` 的等价字段。


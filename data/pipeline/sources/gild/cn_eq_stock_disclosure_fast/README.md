# cn_eq_stock_disclosure_fast

用于 WHF 旧版基础因子池 `*_FAST` / `SUE` / `SUR` 族复现的聚源披露事件 matrix 构建脚本。

## 数据来源

- `.data/raw/gild/cn_eq_stock_express/`: A 股业绩快报事件。
- `.data/raw/gild/cn_eq_stock_forecast/`: A 股业绩预告事件。

## 构建内容

| matrix | raw 字段 | 说明 |
|---|---|---|
| `gild_cn_eq_stock_express_event_npparentcompanyowners` | `npparentcompanyowners` | 快报归母净利润 |
| `gild_cn_eq_stock_express_event_operatingrevenue` | `operatingrevenue` | 快报营业收入 |
| `gild_cn_eq_stock_express_event_operatingprofit` | `operatingprofit` | 快报营业利润 |
| `gild_cn_eq_stock_forecast_object10_eprofitfloor` | `eprofitfloor` | 预告 `forecastobject=10` 累计利润下限 |

## 使用方式

```bash
.venv/bin/python3 data/pipeline/sources/gild/cn_eq_stock_disclosure_fast/build_disclosure_fast_matrices.py --dry-run
.venv/bin/python3 data/pipeline/sources/gild/cn_eq_stock_disclosure_fast/build_disclosure_fast_matrices.py
```

`--fields` 可指定逗号分隔字段；`--force` 覆盖已有 matrix。

## 注意事项

- 本脚本只做 raw 事件字段到 matrix 的标准化，不在 matrix 层合并正式财报。
- 业绩预告只保留 `forecastobject=10`，避免收入、EPS、季度利润和扣非对象混入 WHF `NoticeNPMin` 口径。
- Gild 原始股票代码为 6 位代码，脚本按交易所字段或代码前缀转换为 `000001.SZ` / `600000.SH` 格式。

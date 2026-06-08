# GoGoal Stock Forecast Adjust Num Matrix Builder

本目录维护 GoGoal `stat_forecast_adjust_num` 已落地 raw 到股票级 PIT by-year matrix 的转换脚本。

## 输入

- raw: `.data/raw/gogoal/stat_forecast_adjust_num/*.parquet`
- 主键: `stock_code`, `con_date`, `con_year`
- 字段发现: 先参考 `.data/raw/gogoal/stat_forecast_adjust_num/README.md` 与 `.data/raw/gogoal/FIELD_INDEX.md`

## 输出

- matrix: `.data/matrix/gogoal_cn_eq_stock_forecast_adjust_num_<field>.parquet`
- metadata: 同名 `.md`

## 用法

```bash
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_stock_forecast_adjust_num/build_forecast_adjust_num_matrices.py --fields up_num_q down_num_q
```

脚本只做 raw-direct PIT pivot，不在 matrix 层实现具体因子公式。

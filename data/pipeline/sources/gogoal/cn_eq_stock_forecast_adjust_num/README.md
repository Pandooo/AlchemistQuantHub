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
# 旧 matrix 构建线路已退役 (2026-07-03: 产物未入 base 池, 脚本已删,
# 逻辑可从 git 历史 build_forecast_adjust_num_matrices.py 找回)。本目录只负责 raw。
# 如需 matrix 化: 在 matrix/gogoal/ 写 BaseMatrix 类 (读 matrix/README.md harness)
```

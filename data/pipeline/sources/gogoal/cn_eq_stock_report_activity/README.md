# GoGoal 个股研报活动度 temp matrix

本目录从已落地 `.data/raw/gogoal/report_event/` 构建 owner 可重建的 `temp_*` 矩阵，用于复刻旧 WHF 因子中的 `RELATIVE_REPORT_NUM_N` 与 `ORGAN_NUM_N`。

## 输入

- raw: `.data/raw/gogoal/report_event/*.parquet`
- 日历/股票列: `ricequant_cn_eq_stock_quote_1d_close`

## 输出

- `.data/temp_matrix/temp_gogoal_cn_eq_stock_report_activity_1d_relative_report_num_{N}d`
- `.data/temp_matrix/temp_gogoal_cn_eq_stock_report_activity_1d_organ_num_{N}d`

窗口 `N` 当前为 `10, 20, 25, 60, 75`。写入必须通过 `MatrixBuilder.build_temp_frame()`，不得直接写 `.data/temp_matrix`。

## 口径

对每个交易日 `T`，取最近 `N` 个交易日窗口 `[start, T]`，筛选 `report_event.create_date` 落在窗口内且不晚于 `T` 的记录：

- `relative_report_num`: 按 `(report_id, stock_code)` 去重后统计个股报告数，再除以当日有效股票池报告总数。
- `organ_num`: 按 `(organ_id, stock_code)` 去重后统计个股机构数。

有效股票池当前用 RQ close 当日非空列近似旧 zipline `ALLSHARE` mask。

## 运行

```bash
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_stock_report_activity/build_report_activity_temp_matrices.py --dry-run
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_stock_report_activity/build_report_activity_temp_matrices.py
```

> ★ 边界 (2026-07-03): 本脚本产出 **temp_matrix** (`.data/temp_matrix/temp_gogoal_..._organ_num_*`),
> 是 temp 域唯一构建路径, 暂保留脚本形态 — temp 域 class 化是后续独立工作。
> **base matrix 一律不走本目录脚本**, 统一 `matrix/<source>/*.py` BaseMatrix 类 + `-m quant_core.matrix build`。

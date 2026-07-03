# GoGoal 个股 EPS 预测调整 temp matrix

本目录从已落地 `.data/raw/gogoal/earnings_adjust/` 构建 owner 可重建的 `temp_*` 矩阵，用于复刻旧 WHF 因子中的 `PEPS_UP_RATIO_3M`。

## 输入

- raw: `.data/raw/gogoal/earnings_adjust/*.parquet`
- 交易日/股票列: `ricequant_cn_eq_stock_quote_1d_close`
- PIT 最新财报期: `ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company`

## 输出

- `.data/temp_matrix/temp_gogoal_cn_eq_stock_eps_adjust_1d_up_ratio_3m`

写入必须通过 `MatrixBuilder.build_temp_frame()`，不得直接写 `.data/temp_matrix`。

## 口径

对每个交易日 `T`，取最近 63 个 SHSZ 交易日窗口 `[start, T]` 内的 `earnings_adjust.current_create_date` 记录。严格 WHF PIT 口径还需要 `earnings_adjust.entrytime <= next_session(T) + 09:00`；当前历史 raw 尚未包含该列，因此现有矩阵是按 `current_create_date` 的近似版本。

- 保留 `current_forecast_eps` 与 `previous_forecast_eps` 均非空的记录。
- 使用 RQ PIT 财报矩阵得到截至 `T` 每只股票最新可见财报期，只保留 `report_year * 10000 + 1231 > latest_report_period` 的预测年度。
- 按旧 WHF 逻辑先对 `report_id` 去重，再选择每只股票报告数最多的预测年度。
- 对每只股票每家机构保留最近一次 EPS 调整，计算 `(UP - DOWN) / (UP + DOWN) + (UP - DOWN) / 10000`。

已知差异：当前落地 raw 没有旧 SQL 的 `ENTRYTIME` 字段，因此无法复刻 `ENTRYTIME <= next_session(T) + 09:00` 过滤；该差异已在 F2 smoke 中验证，`PEPS_UP_RATIO_3M` 20 日最低截面相关性仍高于 0.90，但 `PEPS_ADJUST_RETURN_3M` 对机构集合更敏感，不能继续靠筛选参数拟合。后续重拉 [[raw/gogoal/earnings_adjust/README|earnings_adjust]] 后应把 `entrytime` 过滤补进构建脚本。

## 运行

```bash
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_stock_eps_adjust/build_eps_adjust_temp_matrices.py --dry-run
.venv/bin/python3 data/pipeline/sources/gogoal/cn_eq_stock_eps_adjust/build_eps_adjust_temp_matrices.py
```

> ★ 边界 (2026-07-03): 本脚本产出 **temp_matrix** (`.data/temp_matrix/temp_gogoal_..._up_ratio_3m` 等),
> 是 temp 域唯一构建路径, 暂保留脚本形态 — temp 域 class 化是后续独立工作。
> **base matrix 一律不走本目录脚本**, 统一 `matrix/<source>/*.py` BaseMatrix 类 + `-m quant_core.matrix build`。

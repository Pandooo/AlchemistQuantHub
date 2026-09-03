# legacy_single_factors_daily 覆盖报告

## 结论

- 旧脚本入口: `logs/code/SINGLE_FACTORS_DAILY.py`
- 旧方法数: 151
- AQH 注册类数: 265
- 当前可复现输出: 80
- 当前不可复现占位: 185
- 结论: 类注册已做到无遗漏；严格公式覆盖仍处于 construct 阶段，缺字段或缺语义的项目均以 NaN 占位保留。

## 已对齐项

- 五口径后处理已对齐旧口径: `n_raw`, `n_close_nn`, `n_close`, `pct_nn`, `pct`。
- 旧版 MAD 尾部压缩已按 `base_functions.mad_based_outlier(delete=False)` 实现。
- `MKT_CAP` 已保留旧特例: 非中性后直接行业组内 zscore，再全截面 zscore，不做自身市值回归。
- 行情、波动率、基础反转/动量、换手、成交额、市值、股东户数、部分 GoGoal 一致预期已实现。
- `pct_change` 类因子依赖窗口已修正为旧定义所需的 `window + 1`。
- `WINRATE_*` 已按旧脚本 `pct_change(-hold).rolling(window-hold).mean().shift(hold)` 对齐。

## 不可复现占位原则

以下情况不做近似替代:

- 旧代码依赖 Wind 指数行情/成分或行业指数行情，用户要求先询问。
- 旧代码依赖基金、QFII、机构持仓等非当前明确 matrix 字段。
- 旧代码要求扣非归母口径，但当前 RiceQuant matrix 不能严格证明同义。
- 旧代码使用 `mkt.cn_eq_stock_finindic` 的 `i_*` 私有指标，当前 matrix 未提供同名字段或可证明等价公式。

## 验证记录

- `load_factor_classes('factor/research/panyue/legacy_single_factors_daily/exploration/factor.py')`: 265 classes。
- `tests/test_factor_runner_postprocess.py`: 7 passed。
- `run_factor.py` smoke (`2024-01-05` 至 `2024-01-12`): `REVERSE_1M`, `EP_TTM`, `FORECAST_OP_YOY_FY1`, `FORECAST_NP_YOY_FY2` 均完成。
- smoke public 输出: `score_original`, `score_n_raw`, `score_non_neutralized`, `score_n_close_nn`, `score_market_industry_neutralized`, `score_n_close`, `score_pct_nn`, `score_pct` 均已生成。
- 占位验证: `FORECAST_NP_YOY_FY2/score.parquet` 全 NaN，确认不可复现因子不阻塞 runner。

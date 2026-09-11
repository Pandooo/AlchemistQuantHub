# SPEC.7 Backtest 参数集模板

> **使用**: 复制到 SPEC.md `## 7 Backtest参数表` 章节。这里只写传给 `FactorRunner.run_many(...)`、`FactorScoreBacktestParams(...)` 以及 runtime artifact 的参数，不写预期结果；IC/IR/收益/锚点进入 SPEC.8。

## 复制到 SPEC.md 7 Backtest参数表段

```markdown
## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `YYYY-MM-DD` | 必填 | 📖 pX / [假设] | score 计算起点 | 与 SPEC.1 复现起止一致或说明差异 |
| `end` | `YYYY-MM-DD` | 必填 | 📖 pX / [假设] | score 计算终点 | 与 SPEC.1 复现起止一致或说明差异 |
| `universe` | `all_market` / `hs300` / ... | 非默认时必填 | 📖 pX / [假设] | 股票池裁剪 | 与 `ids` 二选一 |
| `ids` | — | 非默认时必填 | [假设] | 指定 symbol 列表 | 与 `universe` 二选一 |
| `skip_post` | — | 非默认时必填 | [消融] | 跳过指定后处理步骤 | 仅后处理消融使用 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | 📖 pX / [假设] | score 日期/标的对齐价格 | 数据合约见 SPEC.5 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` / `不复权` | 非默认时必填 | 📖 pX / [假设] | score 阶段复权口径 | 默认米筐复权因子; 原文不复权写 `不复权` / `raw` |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_mode` | `month_end` / `week_end` / `fixed_interval` | `month_end` | 非默认时必填 | 📖 pX / [假设] | 信号日调度 | 严格周调仓用 `week_end`; `fixed_interval=5` 不等价 |
| `rebalance_period` | `10` | calendar: `21` / `5`; fixed: 无 | 必填 | 📖 pX / [假设] | 收益评价 horizon | fixed 时同时是调仓间隔; calendar 时不改变官方期末日 |
| `entry_lag` | `1` | `1` | 建议显式 | 📖 pX / [假设] | T 日 score 到建仓日延迟 | T+1 建仓=1 |
| `n_groups` | `10` | `10` | 建议显式 | 📖 pX / [假设] | 分组数量 | 十分组=10, 二十分组=20 |
| `direction` | `high` | `high` | 非默认时必填 | 📖 pX / [假设] | 高分/低分做多方向 | `low`/`ascending` 表示低分做多 |
| `benchmark` | `偏股混合基金指数` / `equal_weight` | `偏股混合基金指数` | 非默认时必填 | 📖 pX / [假设] | 基准名称 | `equal_weight`/`ew` 独立跑同日程同池 RQAlpha NET 基准; 非 group NAV 均值 |
| `benchmark_field` | — | `None` | 非默认时必填 | 📖 pX / [假设] | 基准收盘价 matrix | 指数/基金指数收盘价 |
| `universe` | `all_market` / ... | `None` | 非默认时必填 | 📖 pX / [假设] | 回测股票池裁剪 | 可与 score universe 一致 |
| `start` | `YYYY-MM-DD` | `None` | 非默认时必填 | 📖 pX / [假设] | Backtest 起点 | 空则用 score 起点 |
| `end` | `YYYY-MM-DD` | `None` | 非默认时必填 | 📖 pX / [假设] | Backtest 终点 | 空则用 score 终点 |
| `fuzzy_rebalance_start` | `true` | `true` | 非默认时必填 | [假设] | 多起点 staggered 组合 | 关闭时只用首个起点 |
| `winsorize_sigma` | `3.0` / `None` | `3.0` | 必填 | 📖 pX / [假设] | 评价层截面极值处理 | `None` 表示 backtest 端显式不做 |
| `standardize` | `rank_pct` / `none` | `rank_pct` | 必填 | 📖 pX / [假设] | 评价层截面标准化 | `none` 表示 backtest 端显式不做 |
| `neutralize_industry` | `false` | `false` | 非默认时必填 | 📖 pX / [假设] | 行业中性化 | true 时必须给 `industry_scheme` 或 `industry_field` |
| `industry_scheme` | — | `None` | 非默认时必填 | 📖 pX / [假设] | 行业体系别名 | `sw`/`citic`/`csrc`/`gics` |
| `industry_field` | — | `None` | 非默认时必填 | 📖 pX / [假设] | 行业 matrix | 显式 matrix 优先于 scheme |
| `min_listing_days` | — | `None` | 非默认时必填 | 📖 pX / [假设] | IPO 剔除 | 需 `listed_date_field` |
| `exclude_st` | `false` | `false` | 非默认时必填 | 📖 pX / [假设] | ST 剔除 | 需 `st_field` matrix |
| `exclude_suspended` | `false` | `false` | 非默认时必填 | 📖 pX / [假设] | 停牌剔除 | 需 `suspended_field` matrix |
| `exclude_untradeable` | `true` | `true` | 非默认时必填 | 📖 pX / [假设] | 不可交易剔除 | 需 `tradeable_field` |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 同左 | 非默认时必填 | 📖 pX / [假设] | 收益计算价格 | 默认米筐 close |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` / `不复权` | 同左 | 非默认时必填 | 📖 pX / [假设] | 回测收益复权口径 | 默认米筐复权因子; 原文不复权写 `不复权` / `raw` |
| `tradeable_field` | `ricequant_cn_eq_stock_universe_1d_all_market_member` | 同左 | 非默认时必填 | [默认] | 可交易 mask | 数据缺口写 SPEC.5 |
| `st_field` | `ricequant_cn_cs_st` | 同左 | 非默认时必填 | [默认] | ST mask | 数据缺口写 SPEC.5 |
| `suspended_field` | `ricequant_cn_eq_stock_quote_1d_suspended` | 同左 | 非默认时必填 | [默认] | 停牌 mask | 数据缺口写 SPEC.5 |
| `listed_date_field` | `ricequant_cn_cs_basicinfo_listed_date` | 同左 | 非默认时必填 | [默认] | 上市天数 | 数据缺口写 SPEC.5 |
| `autocorr_lags` | `(1, 5, 20)` | `(1, 5, 20)` | 非默认时必填 | [默认] | 自相关诊断 | 单位为 score 行频 |
| `engine` | `rqalpha` / `lightbacktest` | `rqalpha` | 非默认时必填 | [假设] | 执行引擎 | `lightbacktest` = `quant_core.lightbacktest` 向量化轻量引擎 (秒级, 复权连续, 约束可选); `rqalpha` = 逐单撮合 |
| `constraints` | `optimistic` / `realistic` / `strict` / JSON | `optimistic` | 非默认时必填 | [假设] | 交易约束 (两引擎共用) | `realistic` = 派生涨跌停 + 零量停牌 + 5% 成交量 + 2bps 滑点 |
| `barra_fields` | `mkt_cn_eq_stock_barra_cne5_1d_{beta,...}` | `None` | 需风格归因时必填 | [假设] | Barra CNE5 归因 | 逗号分隔 matrix 名; 不写则 barra_* 产物为空表 |
| `require_universe_preprocess` | `true` | `true` | 非默认时必填 | [默认] | universe 回测预处理门控 | true 时 universe 需显式声明 winsorize/standardize, 可为 no-op |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | `是/否: {step_name}` | `winsorize_sigma={值或None}` | `全市场 / hs300 / backtest universe` | `否/是但域不同/风险重复` | `{定义因子 / 仅评价排序 / 显式不做}` |
| standardize | `是/否: {step_name}` | `standardize={rank_pct/zscore/minmax/none}` | `全市场 / hs300 / backtest universe` | `否/是但域不同/风险重复` | `{定义因子 / 仅评价排序 / 显式不做}` |
| neutralize | `是/否: {step_name}` | `neutralize_industry={true/false}` | `全市场 / hs300 / backtest universe` | `否/是但域不同/风险重复` | `{定义因子 / 仅评价排序 / 显式不做}` |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| `T+1` 建仓, `T+1 -> T+11` 收益 | `entry_lag=1`, `rebalance_period=10` | 📖 pX | 不再把 `horizons=10` 作为主参数 |

### 7.4 runtime / artifact inputs (模型类因子必填)

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `none` / `inference_only` / `train_and_infer` / `train_only` | 必填 | 📖 pX / [假设] | 是否训练/只推理 | RNN/checkpoint 类因子通常为 `inference_only` |
| `runtime_env` | `local` / `featurize` / ... | 非默认时必填 | [假设] | 运行环境 | GPU/云端需写清 |
| `artifact_inputs` | — | `inference_only` 时必填 | 📖 pX / [假设] | checkpoint/权重/词表等输入 | 用逗号分隔路径或 registry key |
| `required_env` | — | 非默认时必填 | [假设] | 必需环境变量 | 不把权重路径藏在环境变量里 |
| `notes` | — | 可选 | [记录] | 运行说明 | 写 inference-only 的来源和限制 |
```

## 规则

- `rebalance_mode` 必须准确表达 calendar 期末或 fixed interval；严格周调仓只用 `week_end`。
- `rebalance_period` 是 `run_score_backtest()` 唯一收益评价 horizon；旧 `horizons` 只能作为来源或兼容说明。`fixed_interval` 中它还是调仓间隔，calendar mode 中不改变官方期末日。
- score 与 backtest 的 `adj_factor_field` 默认使用米筐复权因子；原文明确不复权时写 `不复权` / `raw`，或运行时用 `--disable-adj-factor`。
- `winsorize_sigma` / `standardize` 必须显式写当前值；若因子值已在 `BaseFactor.post_processing` 完成处理，backtest 端写 `None` / `none` 作为显式 no-op。
- 同一类截面处理不得在 factor post_process 和 backtest preprocess 中无说明重复执行；若处理域不同，必须在 `7.2.1` 写清楚。
- 模型/checkpoint 因子必须在 `7.4` 声明 `training_mode` 与 `artifact_inputs`；不得只靠环境变量或人工复制权重。
- 只要偏离默认值，必须在表里写出当前值、来源和影响。
- 即使采用默认值，`entry_lag` / `n_groups` / `direction` 也建议显式写出，避免回测口径被默认值静默决定。

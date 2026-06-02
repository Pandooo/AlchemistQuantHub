# 完整 SPEC.md 模板 (SPEC.1-9)

> **使用**: 新建 `factor/research/{user}/{factor_name}/SPEC.md` 时优先复制本模板。分块模板仍可作为局部参考。

````markdown
# SPEC — {factor_name_snake}

> **用途**: 人与助理在动代码之前对齐逻辑的合约文件。
>
> **BaseFactor 注册字段 (必填)**:
> - **factor_code**: `{FACTOR_CODE}`
> - **factor_name**: `{中文名}`
> - **author**: `{user}`
> - **version**: `0.1.0`
> - **category**: `{value/profit/momentum/liquidity/growth/other}`
> - **market**: `{CN_STOCK/CN_FUT/CN_OPT/CN_BOND/CN_CB/CN_FUND/MULTI}`
> - **frequency**: `{D/W/M/Q/Y}`
> - **description**: `{一句话经济逻辑}`
>
> **SPEC 独有字段**:
> - **来源类型**: `{research_replication/matrix_derived/self_built}`
> - **来源报告**: `{报告简称/自研/矩阵衍生}`
> - **文献ID**: `{doc_id_or_—}`
> - **因子族**: `{family_id_or_—}`
> - **风格预分类**: `{自由填写}`
> - **架构路径**: `{single_stage/multi_stage}`
> - **架构依据**: `{计算拓扑描述 + 判定理由}`

## 1 来源

- **报告标题**: {title}
- **中文名**: {中文简称}
- **文献ID**: {doc_id_or_—}
- **作者/机构**: {author}
- **地址**: {PDF/URL/—}
- **复现起止时间**: {YYYY-MM-DD} ~ {YYYY-MM-DD}
- **依赖报告**:
  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | — | — | — | — | — |
- **关键章节摘录**:
  - 第X页 (§N): {摘录}
  - 第Y页 (表M): {摘录}
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

## 2 经济逻辑

- **市场低效来源**: {为什么会有 alpha}
- **为何持续**: {为什么不会立刻被套利}
- **失效条件**: {什么环境下失效}

## 3 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `lookback_window` | {因子计算窗口} | 交易日 | `{N}` | `>0` | 📖 pX / [假设] |

## 4 因子定义

### 4.1 数学公式

{公式}

### 4.2 伪代码

```python
def calc(data, *, data_meta=None):
    ...
```

### 4.3 时间对齐

- T 时刻可见数据: {ann_date <= T / biz_date <= T / 其他}
- 输出截面: `pd.Series(index=symbol, value=score_T)`

### 4.4 口径歧义消融

| 歧义点 | 备选方案 | 选定方案 | 影响 | 来源 |
|---|---|---|---|---|
| {歧义} | {A/B} | {A} | {影响} | 📖 pX / [假设] |

### 4.5 代码方向声明

| 场景 | SPEC 方向 | pandas/numpy 默认 | 代码声明 |
|---|---|---|---|
| 排名 | {高值好/低值好} | 升序 | `rank(ascending=...)` |

## 5 数据合约

### 5.1 Dependency 声明

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|---|---|---:|---|---|---|---|---|
| `close` | `ricequant_cn_eq_stock_quote_1d_close` | 1 | D | ann_date<=T | 交给 runner | — | [默认] |

### 5.2 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | 未触发 |

### 5.3 数据源切换对照

| 原研报数据 | 原字段 | 实际数据源 | 实际字段 | 语义差异 | 影响评估 |
|---|---|---|---|---|---|
| — | — | — | — | — | — |

### 5.4 字段语义验证记录

| matrix | sample | raw 对照 | 判定 | 备注 |
|---|---|---|---|---|
| — | — | — | — | — |

## 6 因子集声明

> 单因子且非 matrix_derived 时可写: `未触发`。

| 类名 | factor_code | factor_name | category | frequency | origin | 上游依赖 | 下游消费方 | 备注 |
|---|---|---|---|---|---|---|---|---|
| `Factor` | `{FACTOR_CODE}` | `{中文名}` | `{category}` | `{frequency}` | `{origin}` | — | — | 主因子 |

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `YYYY-MM-DD` | 必填 | 📖 pX / [假设] | score 计算起点 | 与 SPEC.1 复现起止一致 |
| `end` | `YYYY-MM-DD` | 必填 | 📖 pX / [假设] | score 计算终点 | 与 SPEC.1 复现起止一致 |
| `universe` | `all_market` | 非默认时必填 | 📖 pX / [假设] | 股票池裁剪 | 与 `ids` 二选一 |
| `ids` | — | 非默认时必填 | [假设] | 指定 symbol 列表 | 与 `universe` 二选一 |
| `skip_post` | — | 非默认时必填 | [消融] | 跳过指定后处理步骤 | 仅后处理消融使用 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | 📖 pX / [假设] | score 日期/标的对齐价格 | 数据合约见 SPEC.5 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` / `不复权` | 非默认时必填 | 📖 pX / [假设] | score 阶段复权口径 | 默认米筐复权因子; 原文不复权写 `不复权` / `raw` |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_period` | `10` | 无 | 必填 | 📖 pX / [假设] | 收益评价窗口/持有期 | legacy `horizons` 换算到此参数 |
| `entry_lag` | `1` | `1` | 建议显式 | 📖 pX / [假设] | 建仓延迟 | T+1 建仓=1 |
| `n_groups` | `10` | `10` | 建议显式 | 📖 pX / [假设] | 分组数量 | 十分组=10 |
| `direction` | `high` | `high` | 建议显式 | 📖 pX / [假设] | 多头方向 | 高分做多 |
| `winsorize_sigma` | `3.0` / `None` | `3.0` | 必填 | [默认] / [显式不做] | 评价层截面极值处理 | `None` 表示 backtest 端显式不做 |
| `standardize` | `rank_pct` / `none` | `rank_pct` | 必填 | [默认] / [显式不做] | 评价层截面标准化 | `none` 表示 backtest 端显式不做 |
| `exclude_untradeable` | `true` | `true` | 建议显式 | [默认] | 不可交易剔除 | 数据合约见 SPEC.5 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 同左 | 建议显式 | [默认] | 收益计算价格 | 数据合约见 SPEC.5 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` / `不复权` | 同左 | 非默认时必填 | 📖 pX / [假设] | 回测收益复权口径 | 默认米筐复权因子; 原文不复权写 `不复权` / `raw` |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | `是/否: {step_name}` | `winsorize_sigma={值或None}` | `{domain}` | `否/是但域不同/风险重复` | `{定义因子 / 仅评价排序 / 显式不做}` |
| standardize | `是/否: {step_name}` | `standardize={rank_pct/zscore/minmax/none}` | `{domain}` | `否/是但域不同/风险重复` | `{定义因子 / 仅评价排序 / 显式不做}` |
| neutralize | `是/否: {step_name}` | `neutralize_industry={true/false}` | `{domain}` | `否/是但域不同/风险重复` | `{定义因子 / 仅评价排序 / 显式不做}` |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| — | — | — | — |

### 7.4 runtime / artifact inputs (模型类因子必填)

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `none` / `inference_only` / `train_and_infer` / `train_only` | 必填 | 📖 pX / [假设] | 是否训练/只推理 | checkpoint 类因子通常为 `inference_only` |
| `runtime_env` | `local` / `featurize` / ... | 非默认时必填 | [假设] | 运行环境 | GPU/云端需写清 |
| `artifact_inputs` | — | `inference_only` 时必填 | 📖 pX / [假设] | checkpoint/权重/词表等输入 | 用逗号分隔路径或 registry key |
| `required_env` | — | 非默认时必填 | [假设] | 必需环境变量 | 不把权重路径藏在环境变量里 |
| `notes` | — | 可选 | [记录] | 运行说明 | 写 inference-only 的来源和限制 |

## 8 Backtest预期

### 8.1 终态预期

| 指标 | 预期范围 | 来源 | 备注 |
|---|---:|---|---|
| 预期 IC | `3% ~ 8%` | 📖 pX / [假设] | — |
| 预期 IC_IR | `0.5 ~ 1.5` | 📖 pX / [假设] | — |
| 多空 年化 | `10% ~ 25%` | 📖 pX / [假设] | — |
| Sharpe | `0.8 ~ 2.0` | 📖 pX / [假设] | — |

### 8.2 中间验证锚点

| 锚点 | 原文值 | 来源 | 对应产物/metric | 备注 |
|---|---:|---|---|---|
| A1 | `{value}` | 📖 pX 表Y | `{metric_or_unmatched}` | — |

## 9 前视偏差清单

- [ ] 公告日 / 可见日: {ann_date <= T}
- [ ] 未来收益: 只在 backtest 评价层使用, 不进入 calc
- [ ] 横截面处理: 只用 T 日截面, 不跨未来日期
````

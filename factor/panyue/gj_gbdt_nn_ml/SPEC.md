# SPEC — gj_gbdt_nn_ml

> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `GJ_GBDT_NN_ML`
> - **factor_name**: `国金GBDT+NN机器学习选股因子`
> - **author**: `panyue`
> - **version**: `0.2.1`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `GBDT+NN多模型多标签等权集成机器学习选股因子, 捕捉因子与收益间的非线性关系`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `Alpha掘金系列之九: 基于多目标、多模型的机器学习指数增强策略 (2023-12-13, 国金证券, 高智威/王晓康)`
> - **文献ID**: `manual-2023-12-13-gj-gbdt-nn`
> - backtest_start: 2015-01-01
> - backtest_end: 2023-09-30
> - **因子族**: `gj_ml_idx_enhance`
> - **风格预分类**: `机器学习综合因子`
> - **架构路径**: `multi_stage`
> - **架构依据**: `3 阶段流水线 — ① 特征工程 (3 套特征集) → ② 多模型训练 (GBDT 4 模型 + NN 4 模型, 各 2 标签) → ③ 等权集成 (GBDT 集成 + NN 集成 → GBDT+NN)。模型间低相关性 (0.41-0.52) 是集成有效的核心依据。📖 p.14 图表26`

---

## 1 来源

### 1.1 基本信息

| 字段 | 值 |
|------|-----|
| 报告标题 | Alpha掘金系列之九: 基于多目标、多模型的机器学习指数增强策略 |
| 发布日期 | 2023-12-13 |
| 作者 | 高智威 (S1130522110003), 王晓康 (S1130523110004) |
| 机构 | 国金证券股份有限公司 |
| 报告类型 | 金融工程专题报告 |
| PDF 路径 | `.data/literature/docs/manual/2023-12-13_国金证券_金融工程_计算机_Alpha掘金系列之九：基于多目标、多模型的机器学习指数增强策略.pdf` |

### 1.2 依赖报告

| doc_id | 标题 | 依赖内容 | 影响章节 | 已读 |
|--------|------|---------|---------|------|
| `gangtise-465392051841421312` | 国金证券金融工程月报 (2026-07-07) | MBGRU+LGBM 演进路径, Mamba-2 集成方案 | §4.6 演进规划, §8.2 样本外预期 | ✅ |

### 1.3 关键章节摘录

**§1 机器学习与量化投资的应用 (📖 p.4-5)**

> GBDT 类模型: CatBoost, DEnsemble (Double Ensemble), LightGBM, XGBoost。其中 LightGBM 在验证集上 MSE 最低 (0.9791)。📖 p.10 图表8

> NN 类模型: GRU, LSTM, TCN, Transformer。GRU 在多数情况下优于 LSTM; TCN 和 Transformer 表现相对优于 RNN 类。📖 p.10 图表9

**§2 模型数据准备及预处理 (📖 p.7-9)**

> 三套特征集: Alpha158 (158 特征, 42 个独立因子, 源自 Qlib), GJQuantFactors (113 特征, 国金金工团队前期有效因子), Ta-Lib (174 特征, 含 MACD/KDJ 等技术指标)。📖 p.7 图表4

> 最佳特征组合: Alpha158 + GJQuantFactors。📖 p.10 图表9

> 三个预测标签: 未来20日超额收益率 (ExcRet_20), 未来20日信息比率 (IR = ExcRet_20 / σ(ExcRet_20)), 未来20日 Calmar 比率 (Calmar = ExcRet_20 / MaxDD(ExcRet_20))。📖 p.8 §2.2

> 数据集划分: 训练集 2005.01-2012.12.31, 验证集 2013.01-2014.12.31, 测试集 2015.01-2023.09.30。不使用滚动训练。📖 p.9 图表6

> 数据预处理: GBDT 使用 Z-Score 填充缺失值; NN 使用 Z-Score + step_len=3 构建时序序列。📖 p.9 §2.3

> GRU 超参数重要性: batch_size (0.69) > lr (0.21) > num_layers (0.05) > dropout (0.04) > hidden_size (0.02)。📖 p.9 图表7

**§3 各类模型测试 (📖 p.9-13)**

> CSI 300: LightGBM IC 均值 10.30%, GBDT+NN IC 均值 10.40%。📖 p.10-11 图表9-10

> GBDT 与 NN 模型相关系数: CSI 300 = 0.4079, CSI 500 = 0.4583, CSI 1000 = 0.5162。📖 p.14 图表26

**§4 GBDT+NN 指数增强策略 (📖 p.14-19)**

> 组合优化: max w^T f s.t. sqrt((w - w_bench) * Σ * (w - w_bench)') ≤ target_TE。📖 p.14

> CSI 300: 年化超额 15.85%, IR 4.02, 超额最大回撤 3.12%。📖 p.15 图表27
> CSI 500: 年化超额 20.74%, IR 4.08, 超额最大回撤 6.36%。📖 p.16 图表31
> CSI 1000: 年化超额 32.82%, IR 5.55, 超额最大回撤 3.97%。📖 p.18 图表35

**月报补充 (MBGRU+LGBM 演进, 📖 gangtise 月报 p.2)**

> 创新性将 Mamba-2 模型加入架构, 通过 SSD 把 SSM 计算重写为矩阵乘+少量结构化算子。
> 通过 LightGBM 集成 MBGRU 隐向量与传统量化因子, 构建改进的机器学习选股模型。
> 样本外 (2018 年起): CSI 300 IC 8.49%, CSI 500 IC 8.39%, CSI 1000 IC 11.65%。

### 1.4 暂停推进

- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

---

## 2 经济逻辑

### 2.1 市场低效来源

A股市场中因子与未来收益间存在非线性关系, 传统线性因子模型 (如 IC 加权、回归加权) 无法有效捕捉这些非线性模式。GBDT 类模型通过决策树集成自动发现特征交互, NN 类模型通过序列建模捕捉时序依赖, 二者从不同角度挖掘同一低效来源。📖 p.4 §1

### 2.2 为何持续

- 量化机构普遍使用线性因子模型, 非线性 alpha 仍有空间
- GBDT 与 NN 结构差异大 (树模型 vs 序列模型), 相关性仅 0.41-0.52, 集成后信息增量显著
- 多标签 (Excess Return + IR) 从收益和风险调整两个维度刻画选股逻辑, 降低单一标签过拟合

### 2.3 失效条件

- 市场风格剧烈切换 (如 2024 年微盘股崩塌), 训练集分布与测试集严重偏离
- 因子拥挤度上升, 非线性模式被套利消除
- 政策环境变化导致因子与收益关系断裂

---

## 3 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|------|------|------|--------|------|------|
| `LABEL_HORIZON` | 预测标签回溯窗口 | 交易日 | 20 | >0 | 📖 p.8 §2.2 |
| `LABEL_EXCRET` | 超额收益率标签 | — | ExcRet_20 | vs 指数基准 | 📖 p.8 §2.2 |
| `LABEL_IR` | 信息比率标签 | — | ExcRet_20 / σ(ExcRet_20) | — | 📖 p.8 §2.2 |
| `LABEL_CALMAR` | Calmar 比率标签 | — | ExcRet_20 / MaxDD(ExcRet_20) | 旧版使用, 最终排除 | 📖 p.8 §2.2 |
| `LABELS_USED` | 实际使用的标签集 | — | [ExcRet, IR] | Calmar 不稳定排除 | 📖 p.11 §3.1 |
| `FEATURE_SET_ALPHA158` | Alpha158 特征集 | 个 | 158 | 42 个独立因子 | 📖 p.7 图表4 |
| `FEATURE_SET_GJQUANT` | GJQuantFactors 特征集 | 个 | 113 | 基本面+量价 | 📖 p.7-8 图表4-5 |
| `FEATURE_SET_TALIB` | Ta-Lib 特征集 | 个 | 174 | 技术指标 | 📖 p.7 图表4 |
| `FEATURE_COMBINATION` | 最佳特征组合 | — | Alpha158+GJQuant | — | 📖 p.10 图表9 |
| `TRAIN_START` | 训练集起点 | 日期 | 2005-01-01 | — | 📖 p.9 图表6 |
| `TRAIN_END` | 训练集终点 | 日期 | 2012-12-31 | — | 📖 p.9 图表6 |
| `VAL_START` | 验证集起点 | 日期 | 2013-01-01 | — | 📖 p.9 图表6 |
| `VAL_END` | 验证集终点 | 日期 | 2014-12-31 | — | 📖 p.9 图表6 |
| `TEST_START` | 测试集起点 | 日期 | 2015-01-01 | — | 📖 p.9 图表6 |
| `TEST_END` | 测试集终点 | 日期 | 2023-09-30 | — | 📖 p.9 图表6 |
| `ROLLING_TRAIN` | 是否滚动训练 | bool | False | 一次性训练 | 📖 p.8 §2.3 |
| `GBDT_MODELS` | GBDT 类模型列表 | — | [CatBoost, DEnsemble, LightGBM, XGBoost] | 4 个模型 | 📖 p.4-5 §1.1 |
| `NN_MODELS` | NN 类模型列表 | — | [GRU, LSTM, TCN, Transformer] | 4 个模型 | 📖 p.5-7 §1.2 |
| `ENSEMBLE_METHOD` | 集成方式 | — | equal_weight | 等权平均 | 📖 p.11 §3.1 |
| `GBDT_NN_WEIGHT` | GBDT 与 NN 集成权重 | — | 0.5 / 0.5 | 等权 | 📖 p.14 §4 |
| `RANDOM_SEEDS` | 随机种子集 (多种子取均值) | — | [借鉴] 5 个固定种子 | 降低单次训练随机性 | [借鉴] 📖 Alpha掘金系列之十 |
| `GBDT_PREPROCESS` | GBDT 缺失值处理 | — | Z-Score imputation | — | 📖 p.9 §2.3 |
| `NN_PREPROCESS` | NN 缺失值处理 | — | Z-Score + step_len=3 | 时序序列构建 | 📖 p.9 §2.3 |
| `NN_STEP_LEN` | NN 时序序列长度 | 天 | 3 | — | 📖 p.9 §2.3 |
| `GRU_BATCH_SIZE` | GRU 批量大小 | — | [假设] 512 | 重要性 0.69 | 📖 p.9 图表7 |
| `GRU_LR` | GRU 学习率 | — | [假设] 0.001 | 重要性 0.21 | 📖 p.9 图表7 |
| `GRU_NUM_LAYERS` | GRU 层数 | — | [假设] 2 | 重要性 0.05 | 📖 p.9 图表7 |
| `GRU_DROPOUT` | GRU dropout | — | [假设] 0.1 | 重要性 0.04 | 📖 p.9 图表7 |
| `GRU_HIDDEN_SIZE` | GRU 隐藏层维度 | — | [假设] 64 | 重要性 0.02 | 📖 p.9 图表7 |
| `LSTM_BATCH_SIZE` | LSTM 批量大小 | — | [假设] 512 | 同 GRU (未报告) | 📖 p.5-6 |
| `LSTM_LR` | LSTM 学习率 | — | [假设] 0.001 | 同 GRU | 📖 p.5-6 |
| `LSTM_NUM_LAYERS` | LSTM 层数 | — | [假设] 2 | 同 GRU | 📖 p.5-6 |
| `LSTM_DROPOUT` | LSTM dropout | — | [假设] 0.1 | 同 GRU | 📖 p.5-6 |
| `LSTM_HIDDEN_SIZE` | LSTM 隐藏层维度 | — | [假设] 64 | 同 GRU | 📖 p.5-6 |
| `TCN_HIDDEN_SIZE` | TCN 隐藏层维度 | — | [假设] 64 | 同 GRU (未报告) | 📖 p.6 |
| `TCN_KERNEL_SIZE` | TCN 卷积核大小 | — | [假设] 3 | — | 📖 p.6 |
| `TCN_NUM_CHANNELS` | TCN 通道数 | — | [假设] [64, 64] | — | 📖 p.6 |
| `TCN_DROPOUT` | TCN dropout | — | [假设] 0.1 | 同 GRU | 📖 p.6 |
| `TRANSFORMER_D_MODEL` | Transformer 模型维度 | — | [假设] 64 | 同 GRU (未报告) | 📖 p.7 |
| `TRANSFORMER_N_HEADS` | Transformer 注意力头数 | — | [假设] 4 | — | 📖 p.7 |
| `TRANSFORMER_NUM_LAYERS` | Transformer 层数 | — | [假设] 2 | 同 GRU | 📖 p.7 |
| `TRANSFORMER_DROPOUT` | Transformer dropout | — | [假设] 0.1 | 同 GRU | 📖 p.7 |
| `TARGET_TE_300` | CSI 300 目标跟踪误差 | — | 0.0394 | 报告实际值 | 📖 p.15 图表27 |
| `TARGET_TE_500` | CSI 500 目标跟踪误差 | — | 0.0509 | 报告实际值 | 📖 p.16 图表31 |
| `TARGET_TE_1000` | CSI 1000 目标跟踪误差 | — | 0.0592 | 报告实际值 | 📖 p.18 图表35 |
| `BENCHMARK_300` | CSI 300 基准 | — | 沪深300 | — | 📖 p.15 |
| `BENCHMARK_500` | CSI 500 基准 | — | 中证500 | — | 📖 p.16 |
| `BENCHMARK_1000` | CSI 1000 基准 | — | 中证1000 | — | 📖 p.18 |

---

## 4 因子定义

### 4.1 数学公式

**特征矩阵**:
对于股票 i 在截面日期 T, 特征向量 x_i(T) ∈ R^N, N = |Alpha158| + |GJQuantFactors| = 271 (最佳组合)。

**预测标签**:
- ExcRet_i(T) = ∏_{t=T+1}^{T+20} (1 + r_i(t)) / ∏_{t=T+1}^{T+20} (1 + r_bench(t)) - 1  📖 p.8 §2.2
  - r_i(t) = close_i(t) / close_i(t-1) - 1 (简单收益率, 非对数收益率)
  - r_bench(t) = 对应指数基准收益率 (CSI 300 股票池用沪深300指数, CSI 500 用中证500, 依此类推)
- IR_i(T) = ExcRet_i(T) / σ(ExcRet_i(T))  📖 p.8 §2.2
- Calmar_i(T) = ExcRet_i(T) / MaxDD(ExcRet_i(T))  📖 p.8 §2.2 (最终排除)

**GBDT 集成**:
$$GBDT\_ens_i(T) = \frac{1}{|M_{GBDT}| \cdot |L|} \sum_{m \in M_{GBDT}} \sum_{l \in L} \hat{y}_{m,l,i}(T)$$

其中 M_GBDT = {CatBoost, DEnsemble, LightGBM, XGBoost}, L = {ExcRet, IR}

**NN 集成**:
$$NN\_ens_i(T) = \frac{1}{|M_{NN}| \cdot |L|} \sum_{m \in M_{NN}} \sum_{l \in L} \hat{y}_{m,l,i}(T)$$

其中 M_NN = {GRU, LSTM, TCN, Transformer}, L = {ExcRet, IR}

**GBDT+NN 因子值**:
$$f_i(T) = \frac{1}{2} \left( GBDT\_ens_i(T) + NN\_ens_i(T) \right)$$

📖 p.11 §3.1 (等权合成)

**AdjCI 变体 (可选)**:

[原文模糊] 报告在图表14/19/23 (p.12-14) 中将 GBDT_AdjCI / NN_AdjCI / GBDT+NN AdjCI 作为与非 AdjCI 版本并列的独立变体, 但**全文 19 页均未定义 AdjCI 的计算方法**。SPEC 原 [假设] 为"截面均值减法"是**错误的** — 截面均值减法不改变 rank IC, 而报告显示 AdjCI 与非 AdjCI 的 IC 值不同。

**最可能推断**: AdjCI = 行业/风格中性化后的预测值 (A 股量化常见做法), 但无法从报告原文确认。construct 阶段如使用 AdjCI, 需在 ALIGN_REPORT 中记录此推断依据并标 [原文模糊]。

### 4.2 伪代码

```python
def calc(data, *, data_meta=None):
    # Stage 1: Feature Engineering
    # Alpha158 equivalents (from OHLCV)
    alpha158 = build_alpha158_features(
        open=data.open, high=data.high, low=data.low,
        close=data.close, volume=data.volume, vwap=data.vwap
    )
    # GJQuantFactors equivalents (from fundamentals + valuation)
    gjquant = build_gjquant_features(
        pe=data.pe_ttm, pb=data.pb, mv=data.market_cap,
        roe=data.roe_q, roa=data.roa_q, np_growth=data.np_growth_ttm,
        rev_growth=data.rev_growth_ttm, cfo=data.cfo_ttm,
        dividend_yield=data.dividend_yield
    )
    features = concat([alpha158, gjquant])  # 271 features

    # Stage 2: Model Training (offline, not per-cross-section)
    # Train on [2005-01, 2012-12], validate on [2013-01, 2014-12]
    labels = {
        'ExcRet': compute_excess_return(close=data.close, benchmark=data.bench_close, horizon=20),
        'IR': compute_information_ratio(close=data.close, benchmark=data.bench_close, horizon=20),
    }

    gbdt_models = {}
    for model_name in ['CatBoost', 'DEnsemble', 'LightGBM', 'XGBoost']:
        for label_name in ['ExcRet', 'IR']:
            gbdt_models[(model_name, label_name)] = train_gbdt(
                features=features, label=labels[label_name],
                train_range=('2005-01-01', '2012-12-31'),
                val_range=('2013-01-01', '2014-12-31'),
                preprocess='zscore_impute'
            )

    nn_models = {}
    for model_name in ['GRU', 'LSTM', 'TCN', 'Transformer']:
        for label_name in ['ExcRet', 'IR']:
            nn_models[(model_name, label_name)] = train_nn(
                features=features, label=labels[label_name],
                train_range=('2005-01-01', '2012-12-31'),
                val_range=('2013-01-01', '2014-12-31'),
                preprocess='zscore_step3',
                step_len=3
            )

    # Stage 3: Ensemble (inference on test set [2015-01, ...])
    gbdt_preds = [model.predict(features_test) for model in gbdt_models.values()]
    nn_preds = [model.predict(features_test) for model in nn_models.values()]

    gbdt_ensemble = mean(gbdt_preds)  # 8 predictions averaged
    nn_ensemble = mean(nn_preds)      # 8 predictions averaged

    factor_value = 0.5 * gbdt_ensemble + 0.5 * nn_ensemble
    # Optional: IC adjustment (AdjCI)
    factor_value_adj = factor_value - cross_section_mean(factor_value)

    return factor_value_adj  # or factor_value
```

### 4.3 时间对齐

- **T 时刻可见数据**: T 日收盘后所有 matrix (行情: T 日; 基本面: ann_date <= T 的最新报告期)
- **输出截面**: T 日因子值, 覆盖 T 日成分股池内所有股票
- **标签计算**: T+1 至 T+20 交易日未来收益 (仅训练时使用, 推理时不涉及)
- **调仓时点**: T0 出信号 (月末最后交易日), T+1 收盘调仓 (次月首个交易日) — 遵循 P13 铁律

### 4.4 口径歧义消融

| 歧义点 | 备选方案 | 选定方案 | 影响 | 来源 |
|--------|---------|---------|------|------|
| Calmar 标签是否使用 | 使用 / 不使用 | 不使用 (不稳定) | 减少模型数量 4 个 | 📖 p.11 §3.1 |
| AdjCI 是否使用 | 使用 / 不使用 | [原文模糊] 未定义 | 报告显示 AdjCI 变体 IC 不同, 非简单均值减法 | 📖 p.12-14 图表14/19/23 |
| 滚动训练 | 使用 / 不使用 | 不使用 (一次性训练) | 简化但可能过拟合 | 📖 p.8 §2.3 |
| 特征集组合 | 7 种组合 | Alpha158+GJQuant (最佳) | IC 最优 | 📖 p.10 图表9 |
| Ta-Lib 是否使用 | 使用 / 不使用 | 不使用 (单独 IC 差, 组合边际提升小) | 减少特征 174 个 | 📖 p.10 图表9 |
| NN 序列输入方式 | 按特征序列 / 按时间序列 | 按时间序列 (step_len=3) | — | 📖 p.9 §2.3 |
| GRU 超参数 | 报告未给出具体值 | [假设] 常用值, construct 阶段调优 | 影响训练效果 | [假设] |

### 4.5 代码方向声明

| 场景 | SPEC 方向 | pandas 默认 | 代码声明 |
|------|----------|-------------|---------|
| 截面标准化 | Z-Score (截面内) | — | `cross_section_zscore` |
| 缺失值处理 (GBDT) | Z-Score imputation (列均值填充后标准化) | — | `impute_then_zscore` |
| 缺失值处理 (NN) | Z-Score + step_len=3 时序滑窗 | — | `zscore_then_sequence` |
| 截面中性化 (AdjCI) | [原文模糊] 未定义 | — | `industry_neutralize` (推断, 待确认) |
| 标签收益计算 | 简单收益率 (simple return) | — | `close_t / close_{t-1} - 1` |
| 超额收益 | vs 指数简单收益率 | — | `stock_simple_ret - bench_simple_ret` |

---

## 5 数据合约

### 5.1 Dependency 声明

> **窗口说明**: 下表 `window=全量` 指训练脚本 (train_gbdt.py / train_nn.py) 独立加载全量数据; factor.py Dependency 推理窗口设为 130 (覆盖 Alpha158 最长 lookback 120 + NN step_len=3 + buffer 7), 仅用于 calc() 推理.

#### 5.1.1 行情数据 (Alpha158 + Ta-Lib 特征构建基础)

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|-------|-------------|--------|------|---------|---------|---------|------|
| open | `ricequant_cn_eq_stock_quote_1d_open` | 全量 | D | ann==biz | 前值填充 | — | 📖 p.7 图表4 |
| high | `ricequant_cn_eq_stock_quote_1d_high` | 全量 | D | ann==biz | 前值填充 | — | 📖 p.7 |
| low | `ricequant_cn_eq_stock_quote_1d_low` | 全量 | D | ann==biz | 前值填充 | — | 📖 p.7 |
| close | `ricequant_cn_eq_stock_quote_1d_close` | 全量 | D | ann==biz | 前值填充 | — | 📖 p.7 |
| close_adj | `ricequant_cn_eq_stock_quote_1d_close_adj` | 全量 | D | ann==biz | 前值填充 | 复权价 | 📖 p.7 |
| volume | `ricequant_cn_eq_stock_quote_1d_volume` | 全量 | D | ann==biz | 0 填充 | — | 📖 p.7 |
| turnover | `ricequant_cn_eq_stock_quote_1d_total_turnover` | 全量 | D | ann==biz | 0 填充 | — | 📖 p.7 |
| vwap | `ricequant_cn_eq_stock_vwap_1d_vwap` | 全量 | D | ann==biz | 前值填充 | — | 📖 p.7 |
| prev_close | `ricequant_cn_eq_stock_quote_1d_prev_close` | 全量 | D | ann==biz | — | — | 📖 p.7 |
| adj_factor | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 全量 | D | ann==biz | — | — | 📖 p.7 |
| suspended | `ricequant_cn_eq_stock_quote_1d_suspended` | 全量 | D | ann==biz | — | 停牌过滤 | 📖 p.7 |
| limit_up | `ricequant_cn_eq_stock_quote_1d_limit_up` | 全量 | D | ann==biz | — | 涨停过滤 | 📖 p.7 |
| limit_down | `ricequant_cn_eq_stock_quote_1d_limit_down` | 全量 | D | ann==biz | — | 跌停过滤 | 📖 p.7 |

#### 5.1.2 估值数据 (GJQuantFactors 价值因子)

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|-------|-------------|--------|------|---------|---------|---------|------|
| pe_ttm | `ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm` | 全量 | D | ann==biz | 中位数填充 | — | 📖 p.8 图表5 |
| pb | `ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr` | 全量 | D | ann==biz | 中位数填充 | — | 📖 p.8 |
| market_cap | `ricequant_cn_eq_stock_valuation_1d_market_cap` | 全量 | D | ann==biz | — | — | 📖 p.8 |
| dividend_yield | `ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm` | 全量 | D | ann==biz | 0 填充 | — | 📖 p.8 |
| a_share_market_val | `ricequant_cn_eq_stock_valuation_1d_a_share_market_val` | 全量 | D | ann==biz | — | — | 📖 p.8 |

#### 5.1.3 基本面数据 (GJQuantFactors 成长/质量因子)

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|-------|-------------|--------|------|---------|---------|---------|------|
| roe_q | `ricequant_cn_eq_stock_profit_1d_roe_q` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 图表5 |
| roa_q | `ricequant_cn_eq_stock_profit_1d_roa_q` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| roic_q | `ricequant_cn_eq_stock_profit_1d_roic_q` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| np_growth_ttm | `ricequant_cn_eq_stock_profitability_1d_net_profit_growth_ratio_ttm` | 全量 | D | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| rev_growth_ttm | `ricequant_cn_eq_stock_profitability_1d_inc_revenue_ttm` | 全量 | D | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| cfo_ttm | `whf_cn_eq_stock_profit_1d_cfo_ttm` | 全量 | D | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| np_deduct_ttm | `whf_cn_eq_stock_profit_1d_np_deduct_ttm` | 全量 | D | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| oper_profit_ttm | `whf_cn_eq_stock_profit_1d_oper_profit_ttm` | 全量 | D | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| oper_revenue_ttm | `whf_cn_eq_stock_profit_1d_oper_revenue_ttm` | 全量 | D | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| np_parent_g_yoy | `whf_cn_eq_stock_growth_1d_np_parent_g_yoy` | 全量 | D | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| oper_revenue_g_yoy | `whf_cn_eq_stock_growth_1d_oper_revenue_g_yoy` | 全量 | D | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| oper_profit_g_yoy | `whf_cn_eq_stock_growth_1d_oper_profit_g_yoy` | 全量 | D | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| cfo_g_yoy | `whf_cn_eq_stock_growth_1d_cfo_g_yoy` | 全量 | D | ann<=T PIT | 前值填充 | — | 📖 p.8 |

#### 5.1.4 财务报表数据 (GJQuantFactors 扩展因子)

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|-------|-------------|--------|------|---------|---------|---------|------|
| total_assets | `ricequant_cn_eq_stock_fin_bs_all_total_assets` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 图表5 |
| total_equity | `ricequant_cn_eq_stock_fin_bs_all_total_equity` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| total_liabilities | `ricequant_cn_eq_stock_fin_bs_all_total_liabilities` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| inventory | `ricequant_cn_eq_stock_fin_bs_all_inventory` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| net_fixed_assets | `ricequant_cn_eq_stock_fin_bs_all_net_fixed_assets` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| net_accts_receivable | `ricequant_cn_eq_stock_fin_bs_all_net_accts_receivable` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| operating_revenue | `ricequant_cn_eq_stock_fin_is_all_operating_revenue` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| net_profit | `ricequant_cn_eq_stock_fin_is_all_net_profit` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| net_profit_parent | `ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| operating_profit | `ricequant_cn_eq_stock_fin_is_all_profit_from_operation` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| cfo | `ricequant_cn_eq_stock_fin_cf_all_cash_flow_from_operating_activities` | 全量 | Q | ann<=T PIT | 前值填充 | — | 📖 p.8 |
| gross_profit_margin | `ricequant_cn_eq_stock_financial_1d_return_on_invested_capital_ttm` | 全量 | D | ann<=T PIT | 前值填充 | — | 📖 p.8 |

#### 5.1.5 股本/成分股/基准数据

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|-------|-------------|--------|------|---------|---------|---------|------|
| shares_total | `ricequant_cn_eq_stock_shares_1d_total` | 全量 | D | ann==biz | — | — | 📖 p.8 |
| shares_circulation | `ricequant_cn_eq_stock_shares_1d_circulation_a` | 全量 | D | ann==biz | — | — | 📖 p.8 |
| csi300_member | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | 全量 | D | ann==biz | — | 成分股过滤 | 📖 p.9 §3.1 |
| csi500_member | `ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member` | 全量 | D | ann==biz | — | 成分股过滤 | 📖 p.12 §3.2 |
| csi1000_member | `ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member` | 全量 | D | ann==biz | — | 成分股过滤 | 📖 p.13 §3.3 |
| all_market_member | `ricequant_cn_eq_stock_universe_1d_all_market_member` | 全量 | D | ann==biz | — | 全市场过滤 | — |
| industry_sw1 | `ricequant_cn_eq_stock_industry_sw1_firstindustrycode` | 全量 | D | ann==biz | — | 行业中性化 | — |
| st_status | `ricequant_cn_cs_st` | 全量 | D | ann==biz | — | ST 过滤 | — |
| listed_date | `ricequant_cn_cs_basicinfo_listed_date` | 全量 | D | ann==biz | — | 上市时间过滤 | — |
| trading_calendar | `ricequant_cn_all_market_trading_calendar_1d_is_open` | 全量 | D | ann==biz | — | 交易日历 | — |

#### 5.1.6 指数基准数据 (标签计算 + 回测基准)

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|-------|-------------|--------|------|---------|---------|---------|------|
| bench_close_300 | `ricequant_cn_eq_index_quote_1d_close` | 全量 | D | ann==biz | — | CSI 300 收盘 | 📖 p.15 |
| bench_close_500 | `ricequant_cn_indx_quote_1d_close` | 全量 | D | ann==biz | — | CSI 500 收盘 | 📖 p.16 |
| bench_close_1000 | `ricequant_cn_indx_quote_1d_close` | 全量 | D | ann==biz | — | CSI 1000 收盘 | 📖 p.18 |

### 5.2 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---------|------|-----------|------|-------|-----------|------|
| `mask_suspended` | 停牌过滤 | `suspended` | == 1 → False | True | 全部 | 停牌不可交易 |
| `mask_st` | ST 过滤 | `st_status` | is ST → False | True | 全部 | ST 股不参与 |
| `mask_limit` | 涨跌停过滤 | `limit_up` / `limit_down` | == 1 → False | True | 全部 | 涨跌停不可买入/卖出 |
| `mask_listed` | 次新股过滤 | `listed_date` | 上市 < 252 交易日 → False | True | 全部 | 排除次新股 |
| `mask_member` | 成分股过滤 | `csi300_member` 等 | == 0 → False | True | 按指数 | 仅回测该指数成分股 |

### 5.3 数据源切换对照

| 原研报数据 | 原字段 | 实际数据源 | 实际字段 | 语义差异 | 影响评估 |
|-----------|--------|-----------|---------|---------|---------|
| Alpha158 (Qlib) | 158 标准化因子 | 自行从 ricequant OHLCV 构建 | open/high/low/close/volume/vwap | Qlib 因子定义公开, 可 1:1 复现 | 低 |
| GJQuantFactors | 113 国金团队因子 | ricequant 估值 + whf 基本面 + ricequant 财务报表 | pe_ttm/pb/roe_q/np_growth 等 | 部分因子定义未公开, 用近似替代 | 中 |
| Ta-Lib | 174 技术指标 | 自行从 ricequant OHLCV 构建 | close/high/low/volume | Ta-Lib 开源, 可 1:1 复现 | 低 |
| Wind 行情 | OHLCV | ricequant | OHLCV + adj | ricequant 复权因子与 Wind 口径一致 | 低 |
| Wind 估值 | PE/PB/MV | ricequant + wind | pe_ttm/pb/market_cap | 口径一致 | 低 |
| 一致预期 (GJQuantFactors) | EP_FYO 等 | **未接入** | — | 报告 p.8 图表5 含一致预期因子, SPEC §5.1 缺对应 matrix | **高** |
| 技术因子 (GJQuantFactors) | ILLIQ_20D, Volatility_60D | 自行从 OHLCV 计算 | close/volume | 可从行情数据计算, 无需额外 matrix | 低 |

### 5.4 字段语义验证记录

| matrix | sample | raw 对照 | 判定 | 备注 |
|--------|--------|---------|------|------|
| `ricequant_cn_eq_stock_quote_1d_close` | 收盘价 | 与 Wind 一致 | ✅ | 行情数据, ann==biz |
| `ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm` | TTM 市盈率 | 与 Wind 一致 | ✅ | 日频更新, ann==biz |
| `whf_cn_eq_stock_growth_1d_np_parent_g_yoy` | 归母净利同比 | 与 Wind 一致 | ✅ | PIT, ann<=T |
| `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | CSI 300 成分 | 0/1 布尔 | ✅ | 日频更新 |

---

## 6 因子集声明

| 类名 | factor_code | factor_name | category | frequency | origin | 上游依赖 | 下游消费方 | 备注 |
|------|------------|-------------|----------|-----------|--------|---------|-----------|------|
| `GjGbdtNnMlFactor` | `GJ_GBDT_NN_ML` | 国金GBDT+NN机器学习选股因子 | other | D | research_replication | Alpha158+GJQuant 特征 → GBDT+NN 集成 | 分层回测 / 组合优化 | multi_stage: 特征→训练→集成 |

子因子声明 (multi_stage 内部):

| 子因子 | 类型 | 说明 |
|--------|------|------|
| Alpha158 features | 特征工程 | 158 个量价衍生特征, 从 OHLCV 计算 |
| GJQuantFactors features | 特征工程 | ~113 个基本面+量价因子, 从估值+财务数据计算 |
| GBDT ensemble | 模型集成 | 4 GBDT × 2 标签 = 8 预测, 等权平均 |
| NN ensemble | 模型集成 | 4 NN × 2 标签 = 8 预测, 等权平均 |
| GBDT+NN | 最终因子 | GBDT ensemble + NN ensemble 等权平均, 可选 AdjCI |

---

## 7 Backtest 参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 备注 |
|------|--------|---------------|------|------|
| `universe` | `csi300_member` | 必填 | 📖 p.9 §3.1 | 主测试为 CSI 300; CSI 500/1000 为替代测试 (需分别跑 backtest) |
| `start` | `2015-01-01` | 必填 | 📖 p.9 图表6 | 测试集起点 |
| `end` | `2023-09-30` | 必填 | 📖 p.9 图表6 | 测试集终点 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 必填 | — | 收盘价 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | — | 复权因子 |
| `tradeable_field` | `ricequant_cn_eq_stock_quote_1d_suspended` | 建议显式 | — | 停牌过滤 |
| `st_field` | `ricequant_cn_cs_st` | 建议显式 | — | ST 过滤 |
| `listed_date_field` | `ricequant_cn_cs_basicinfo_listed_date` | 建议显式 | — | 上市时间 |
| `suspended_field` | `ricequant_cn_eq_stock_quote_1d_suspended` | 建议显式 | — | 停牌 |
| `benchmark` | `ricequant_cn_eq_index_quote_1d_close` | 必填 | 📖 p.15 | 基准收盘价 |
| `benchmark_field` | `close` | 建议显式 | — | 基准字段名 |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 备注 |
|------|--------|--------|---------------|------|------|
| `rebalance_period` | `21` | — | 必填 | 📖 p.15 §4 | 月度调仓 ≈ 21 交易日, 月末 T0 → 次月首日 T+1 close (P13) |
| `entry_lag` | `1` | `1` | 建议显式 | P13 铁律 | T0 出信号 T+1 收盘调仓 |
| `n_groups` | `5` | `5` | 建议显式 | 📖 p.12 图表16 | 分位数组合 |
| `direction` | `long` | `long` | 建议显式 | — | 多头 |
| `winsorize_sigma` | `none` | `3.0` | 非默认 | — | factor post_process 已处理 Z-Score, backtest 端 no-op |
| `standardize` | `none` | `rank_pct` | 非默认 | — | factor post_process 已处理 Z-Score, backtest 端 no-op |
| `start` | `2015-01-01` | — | 必填 | 📖 p.9 图表6 | 测试集起点 |
| `end` | `2023-09-30` | — | 必填 | 📖 p.9 图表6 | 测试集终点 |
| `fuzzy_rebalance_start` | `true` | `true` | 建议显式 | — | 首次调仓模糊处理 |
| `neutralize_industry` | `false` | `false` | 建议显式 | — | 报告未明确行业中性化, [假设] 不做 |
| `min_listing_days` | `252` | — | 建议显式 | — | 排除次新股 (1 年) |
| `exclude_st` | `true` | `true` | 建议显式 | — | ST 过滤 |
| `exclude_suspended` | `true` | `true` | 建议显式 | — | 停牌过滤 |
| `exclude_untradeable` | `true` | `true` | 建议显式 | — | 涨跌停过滤 |
| `cost_rate` | `0.0015` | — | 非默认 | P13 铁律 | 单边千1.5 含印花税 |
| `use_flat_rate_cost` | `true` | — | 非默认 | P13 铁律 | 统一比例费率 |

### 7.2.1 截面处理阶段声明

1. 成分股过滤 (mask_member)
2. ST/停牌/涨跌停过滤 (mask_suspended/st/limit)
3. 次新股过滤 (mask_listed, 上市 < 252 交易日)
4. 特征计算 (Alpha158 + GJQuantFactors)
5. 截面 Z-Score 标准化
6. 模型推理 → 因子值
7. (可选) AdjCI 变体 — [原文模糊] 计算方法未定义, construct 阶段如使用需记录推断

### 7.3 legacy 参数换算记录

| 原报告参数 | 原值 | AQH 参数 | AQH 值 | 备注 |
|-----------|------|---------|--------|------|
| 手续费率 (单边) | 千二 (0.002) | cost_rate | 0.0015 (千1.5) | P13 铁律统一, 与原报告不同 |
| 调仓时点 | 月初 | rebalance_date | 月末 T0 → 次月首日 T+1 close | P13 铁律, 原报告为月初 |

### 7.4 runtime/artifact inputs

| 输入 | 路径 | 说明 |
|------|------|------|
| 模型 checkpoint | `factor/panyue/gj_gbdt_nn_ml/exploration/checkpoints/` | 16 个模型 (8 GBDT + 8 NN) |
| 特征工程配置 | `factor/panyue/gj_gbdt_nn_ml/exploration/feature_config.yaml` | Alpha158 + GJQuantFactors 定义 |
| 训练配置 | `factor/panyue/gj_gbdt_nn_ml/exploration/train_config.yaml` | 超参数 + 数据集划分 |

---

## 8 Backtest 预期

### 8.1 终态预期

#### 8.1.1 因子分层指标 (原始报告口径, 2015-2023.09)

| 指标 | CSI 300 预期 | CSI 500 预期 | CSI 1000 预期 | 来源 | 备注 |
|------|------------|------------|-------------|------|------|
| IC 均值 | 10.40% | 10.34% | 14.62% | 📖 p.12-14 图表14/19/23 | GBDT+NN (AdjCI 变体值, 计算方法 [原文模糊]) |
| 多头年化超额 | 15.85% | 20.74% | 32.82% | 📖 p.15-18 | 组合优化后 |
| 信息比率 | 4.02 | 4.08 | 5.55 | 📖 p.15-18 | |
| 超额最大回撤 | 3.12% | 6.36% | 3.97% | 📖 p.15-18 | |
| 多空年化收益 | — | — | — | 📖 p.14 图表23 | 见报告图表 |
| GBDT-NN 相关系数 | 0.4079 | 0.4583 | 0.5162 | 📖 p.14 图表26 | |

#### 8.1.2 因子分层指标 (样本外, 2018 起, 月报口径)

| 指标 | CSI 300 预期 | CSI 500 预期 | CSI 1000 预期 | 来源 | 备注 |
|------|------------|------------|-------------|------|------|
| IC 均值 | 8.49% | 8.39% | 11.65% | 📖 月报 p.7-9 | MBGRU+LGBM 版本 |
| 多头年化超额 | 9.87% | 10.01% | 16.02% | 📖 月报 p.7-9 | |
| 多空年化 | 19.67% | 26.63% | 48.12% | 📖 月报 p.7-9 | |
| 年化超额 (策略) | 8.30% | 9.39% | 13.55% | 📖 月报 p.7-10 | 组合优化后 |
| 信息比率 | 1.65 | 1.87 | 2.37 | 📖 月报 p.7-10 | |
| 超额最大回撤 | 7.26% | 8.48% | 6.81% | 📖 月报 p.7-10 | |

#### 8.1.3 AQH 回测预期 (费率调整后)

> 原报告费率单边千二 (0.002), AQH 统一单边千1.5 (0.0015), 单边差 5bp, round-trip 差 ~10bp。月度调仓 (~12次/年) × 换手率 ~95% → 年化费率差异 ~110bp, 预期超额收益略高

| 指标 | CSI 300 预期 | CSI 500 预期 | CSI 1000 预期 | 备注 |
|------|------------|------------|-------------|------|
| IC 均值 | 8-11% | 8-11% | 11-15% | 原报告口径 |
| 年化超额 | 8-16% | 9-21% | 14-33% | 费率差异微调 |
| 信息比率 | 1.6-4.0 | 1.8-4.1 | 2.3-5.6 | 宽区间 |

### 8.2 中间验证锚点

| 锚点 ID | 锚点 | 原文值 | 来源 | 对应产物 | 备注 |
|---------|------|--------|------|---------|------|
| **A1** | LightGBM 验证集 MSE | 0.9791 | 📖 p.10 图表8 | GBDT 训练日志 | 最低 MSE |
| **A2** | Alpha158 IC (CSI 300, LightGBM) | 8.49% | 📖 p.10 图表9 | 单模型 IC 报告 | |
| **A3** | Alpha158+GJQuant IC (CSI 300, LightGBM) | 10.30% | 📖 p.10 图表9 | 单模型 IC 报告 | 最佳特征组合 |
| **A4** | GBDT IC (CSI 300, XGBoost) | 9.74% | 📖 p.10 图表10 | GBDT 集成 IC | |
| **A5** | NN IC (CSI 300) | ~8-9% | 📖 p.10 图表10 | NN 集成 IC | |
| **A6** | GBDT+NN IC (CSI 300) | 10.40% | 📖 p.12 图表14 | 最终因子 IC | |
| **A7** | GBDT-NN 相关 (CSI 300) | 0.4079 | 📖 p.14 图表26 | 模型预测相关 | |
| **A8** | GRU batch_size 重要性 | 0.69 | 📖 p.9 图表7 | 超参数调优 | |

---

## 9 前视偏差清单

### 9.1 公告日 / 可见日

- [x] 基本面数据 (whf/ricequant fin_*): 通过 MatrixAdapter PIT 切片 (ann_date <= T), 不使用未公告数据
- [x] 估值数据 (ricequant valuation_*): 日频 ann==biz, T 日收盘后可见
- [x] 行情数据 (ricequant quote_*): T 日收盘价在 T 日收盘后可见
- [x] 成分股数据 (universe_*): T 日成分股在 T 日收盘后可见, 用于 T+1 调仓

### 9.2 未来收益

- [x] 标签计算 (ExcRet_20, IR_20): 仅在训练阶段使用, 推理时不涉及未来收益
- [x] 训练集标签: 2005-2012 训练标签使用 2005-2012 区间未来收益, 不越界
- [x] 测试集推理: 不使用任何未来信息, 仅用 T 时刻可见特征

### 9.3 横截面处理

- [x] Z-Score 标准化: 截面内计算, 不跨截面
- [x] AdjCI: [原文模糊] 计算方法未定义, construct 阶段如使用需记录推断依据
- [x] 缺失值填充: 列均值 (GBDT) 或时序滑窗 (NN), 不使用截面信息填充

### 9.4 模型训练

- [x] 不使用滚动训练, 训练集 2005-2012 不包含测试集信息
- [x] 验证集 2013-2014 仅用于超参数选择, 不用于最终推理
- [x] 模型训练仅使用 train + val 数据, test 数据不参与训练

### 9.5 调仓时点

- [x] T0 (月末最后交易日) 出信号: 使用 T0 收盘后全部可见数据
- [x] T+1 (次月首个交易日) 收盘调仓: 不使用 T0 当日成交价
- [x] 信号生成与执行分离: 不存在信号日当日成交

### 9.6 标签跨期边界处理

- [x] 训练集尾部 20 日标签 (2012-12-01 ~ 2012-12-31): ExcRet_20 / IR_20 标签的未来收益窗口 (T+1 ~ T+20) 部分延伸至验证集 (2013-01-01 ~ 2013-01-20)
- [x] 验证集尾部 20 日标签 (2014-12-01 ~ 2014-12-31): 同理延伸至测试集前 20 日 (2015-01-01 ~ 2015-01-20)
- [x] 处理方式: 接受此边界效应 — 标签使用未来收益是监督学习标准范式, 标签计算窗口 ≠ 特征信息泄漏; 训练/验证集的特征仅使用 T 时刻可见数据, 不包含未来信息
- [x] 测试集推理不使用任何未来信息, 仅用 T 时刻可见特征

---

## 10 迭代记录

### v0.2.1 — construct 前置修复 (2026-07-09)

- P0-4: 新增 §9.6 标签跨期边界处理声明 (训练集尾部 20 日标签延伸至验证集, 接受标准边界效应)
- P1-2: 新增 LSTM/TCN/Transformer 超参数 [假设] 占位 (12 项, 均同 GRU 基线, 报告未报告具体值)
- 更新 SPEC header version → 0.2.1

### v0.2.0 — align spec-only 审计修正 (2026-07-09)

- AdjCI: 全文 19 页 PDF 深度搜索, 报告未定义计算方法。原 [假设] 截面均值减法是错误的 (不改变 rank IC), 标注为 [原文模糊], 最可能推断为行业中性化
- 收益率: 改为简单收益率 (忠于原文 p.8 §2.2 公式 ∏(1+r)), 原对数收益率错误
- 费率: 确认原报告单边千二 (0.002), §8.1.3 幅度修正为 ~10bp/round-trip, 年化 ~110bp
- universe: §7.1 改为单一值 csi300_member (原多值导致 run_params_from_spec.py 失败)
- ExcRet 基准: 明确标签基准指数与测试股票池匹配 (CSI 300 股票 → 沪深300 指数)

### v0.1.0 — SPEC 初版 (2026-07-09)

- 基于《Alpha掘金系列之九》原始报告生成 SPEC
- 文献ID: `manual-2023-12-13-gj-gbdt-nn`
- 架构: multi_stage (特征工程 → GBDT 4模型 + NN 4模型 × 2标签 → 等权集成)
- 月报补充: MBGRU+LGBM 演进路径 (后续 round 探索)
- 待验证项:
  - GRU 具体超参数 (报告仅给重要性, 未给值) — construct 阶段调优
  - GJQuantFactors 113 因子的精确定义 — 部分从报告图表5 推断, 部分需近似替代
  - AdjCI 计算方法 — 全文未定义, [原文模糊], 最可能为行业中性化
  - 组合优化中 target_TE 的精确值 — 从报告回测指标反推 (CSI 300: 3.94%, CSI 500: 5.09%, CSI 1000: 5.92%)

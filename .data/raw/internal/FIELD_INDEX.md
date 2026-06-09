# internal 字段索引

> 导航: [[raw/internal/README|← 内部计算]] · [[raw/internal/cn_eq_barra_cne6/README|国君 CNE6]] · [[raw/internal/cn_eq_barra_cne6_jianghai/README|江海 CNE6]]

> 由内部计算管线维护（`data_pipeline/sources/internal/`），非外部数据源搬运。

---

## [[raw/internal/cn_eq_barra_cne6/README|cn_eq_barra_cne6]] — BARRA CNE6 国君复现版

来源: `data_pipeline/sources/internal/cn_eq_barra_cne6/`（基于国君《Barra 模型实操手册》v1.7）
频率: 日频 | 覆盖: 2005–2026 | 行业: 中信一级 33 行业 (standard=37)

**⚠️ 使用优先级**: 标准 Barra 风险调整请优先用 `.cache/mkt/cn_eq_barra_cne5/rsk/`；特质风险绝对量级偏大，仅推荐排序/中性化场景。

### cn_eq_barra_cne6 / factor_exposure

路径: `factor_exposure/{Factor}/{year}.parquet`
20 个风格因子: Size, Beta, Residual Volatility, Liquidity, Momentum, Short-Term Reversal, Industry Momentum, Seasonality, Long-Term Reversal, Mid Capitalization, Book-to-Price, Earnings Yield, Dividend Yield, Earnings Quality, Earnings Variability, Growth, Leverage, Profitability, Investment Quality, Analyst Sentiment

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日（需 set_index 后使用，行=日期，列=股票） |
| {stock_code} | float64 | 个股对应因子暴露值（标准化，如 000001.SZ） |

- **Shape**: (交易日数, 1+股票数)，2024 年约 242 × 5,491
- **注意**: trade_date 是普通列，`df.set_index("trade_date")` 后得到宽表（日期 × 股票）

### cn_eq_barra_cne6 / factor_returns

路径: `factor_returns/{year}.parquet`
54 列因子收益率 = Country(1) + 中信一级行业(33) + 风格因子(20)

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| Country | float64 | 国家因子日收益率 |
| Ind_{行业} | float64 | 33 个中信一级行业收益率（含 Ind_综合金融、Ind_电力设备及新能源 等 2019 新增） |
| {风格因子} | float64 | 20 个风格因子日收益率（名称同 factor_exposure 目录名） |

行业列完整列表（33 个）: `Ind_交通运输`, `Ind_传媒`, `Ind_农林牧渔`, `Ind_医药`, `Ind_商贸零售`, `Ind_国防军工`, `Ind_基础化工`, `Ind_家电`, `Ind_建材`, `Ind_建筑`, `Ind_房地产`, `Ind_有色金属`, `Ind_机械`, `Ind_汽车`, `Ind_消费者服务`, `Ind_煤炭`, `Ind_电力及公用事业`, `Ind_电力设备`, `Ind_电力设备及新能源`, `Ind_电子元器件`, `Ind_石油石化`, `Ind_纺织服装`, `Ind_综合`, `Ind_计算机`, `Ind_轻工制造`, `Ind_通信`, `Ind_钢铁`, `Ind_银行`, `Ind_非银行金融`, `Ind_食品饮料`, `Ind_餐饮旅游`, `Ind_电子`, `Ind_综合金融`

### cn_eq_barra_cne6 / residuals

路径: `residuals/{year}.parquet`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| {stock_code} | float64 | 个股 WLS 回归残差（宽表，同 factor_exposure 结构） |

### cn_eq_barra_cne6 / regression_stats/r2_uc

路径: `regression_stats/r2_uc/{year}.parquet`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| R2_UC | float64 | 截面 WLS 回归的未中心化 R²（横截面解释度，全期均值约 0.34） |

### cn_eq_barra_cne6 / factor_covariance/cov_matrices

路径: `factor_covariance/cov_matrices/{year}.npz`（NumPy 压缩格式，2006-2026，2005 预热跳过）

| 键 | 类型 | 说明 |
|----|------|------|
| dates | ndarray[str] | 交易日字符串列表，如 `['2024-01-02', ...]` |
| factor_names | ndarray[str] | 54 个因子名称（Country + 33 Ind_* + 20 风格） |
| cov | ndarray[float64] | 形状 `(T, 54, 54)`，每日因子协方差矩阵（VRA 调整后，年化） |

### cn_eq_barra_cne6 / factor_covariance/factor_vol

路径: `factor_covariance/factor_vol/{year}.parquet`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| Country / Ind_{行业} / {风格} | float64 | 各因子 VRA 调整后年化波动率（共 54 列） |

### cn_eq_barra_cne6 / factor_covariance/vra_lambda

路径: `factor_covariance/vra_lambda/{year}.parquet`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| VRA_lambda | float64 | 因子协方差 VRA 调整系数 λ_F（时序） |

### cn_eq_barra_cne6 / specific_risk/specific_vol

路径: `specific_risk/specific_vol/{year}.parquet`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| {stock_code} | float64 | 个股特质年化波动率（宽表，⚠️ max 约 262%，绝对量级偏大，仅推荐排序） |

### cn_eq_barra_cne6 / specific_risk/vra_lambda_s

路径: `specific_risk/vra_lambda_s/{year}.parquet`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| VRA_lambda_S | float64 | 特质风险 VRA 调整系数 λ_S（时序，当前偏高约 2.12，预期后续优化） |

---

## [[raw/internal/cn_eq_barra_cne6_jianghai/README|cn_eq_barra_cne6_jianghai]] — BARRA CNE6 江海复现版

来源: `data_pipeline/sources/internal/cn_eq_barra_cne6_jianghai/`（基于江海《多因子系列之二·CNE6 构建》v3）
频率: 日频 | 覆盖: 2005–2026 | 行业: 中信一级 33 行业 (standard=37)

与国君版主要差异: 19 个二级风格因子（无 Analyst Sentiment）+ 8 个一级大类因子；Beta 使用沪深 300 基准；universe 更广（含更多 IPO 新股，~5,490 vs 5,121）；R²_UC 略高。

**⚠️ 使用优先级**: 同国君版，标准风险调整请优先用 CNE5 官方；特质风险绝对量级偏大。

### cn_eq_barra_cne6_jianghai / factor_exposure

路径: `factor_exposure/{Factor}/{year}.parquet`
19 个二级风格因子: Size, Beta, Residual Volatility, Liquidity, Short-Term Reversal, Seasonality, Industry Momentum, Momentum, Leverage, Earnings Variability, Earnings Quality, Profitability, Investment Quality, Book-to-Price, Earnings Yield, Long-Term Reversal, Growth, Dividend Yield, Mid Capitalization
（⚠️ Analyst Sentiment 因数据覆盖不足当前未产出）

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| {stock_code} | float64 | 个股因子暴露值（标准化，宽表，同国君版结构） |

- **Shape**: 2024 年约 242 × 5,491（universe 略大于国君版）

### cn_eq_barra_cne6_jianghai / factor_exposure_l1

路径: `factor_exposure_l1/{L1Factor}_L1/{year}.parquet`
8 个一级大类因子: Size_L1, Volatility_L1, Liquidity_L1, Momentum_L1, Quality_L1, Value_L1, Growth_L1, DividendYield_L1

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| {stock_code} | float64 | 个股一级大类因子暴露值（宽表，同 factor_exposure 结构） |

### cn_eq_barra_cne6_jianghai / factor_returns

路径: `factor_returns/{year}.parquet`
53 列因子收益率 = Country(1) + 中信一级行业(33) + 风格因子(19，无 Analyst Sentiment)

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| Country | float64 | 国家因子日收益率 |
| Ind_{行业} | float64 | 33 个中信一级行业收益率（列名同国君版） |
| {风格因子} | float64 | 19 个二级风格因子日收益率 |

### cn_eq_barra_cne6_jianghai / residuals

路径: `residuals/{year}.parquet`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| {stock_code} | float64 | 个股 WLS 回归残差（宽表，同 factor_exposure 结构） |

### cn_eq_barra_cne6_jianghai / regression_stats/r2_uc

路径: `regression_stats/r2_uc/{year}.parquet`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| R2_UC | float64 | 截面 WLS 未中心化 R²（全期均值约 0.363，略高于国君版） |

### cn_eq_barra_cne6_jianghai / factor_covariance/cov_matrices

路径: `factor_covariance/cov_matrices/{year}.npz`（2006-2026，2005 预热跳过）

| 键 | 类型 | 说明 |
|----|------|------|
| dates | ndarray[str] | 交易日字符串列表 |
| factor_names | ndarray[str] | 53 个因子名称（Country + 33 Ind_* + 19 风格，无 Analyst Sentiment） |
| cov | ndarray[float64] | 形状 `(T, 53, 53)`，每日因子协方差矩阵（VRA 调整后，年化） |

### cn_eq_barra_cne6_jianghai / factor_covariance/factor_vol

路径: `factor_covariance/factor_vol/{year}.parquet`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| Country / Ind_{行业} / {风格} | float64 | 各因子 VRA 调整后年化波动率（共 53 列） |

### cn_eq_barra_cne6_jianghai / factor_covariance/vra_lambda

路径: `factor_covariance/vra_lambda/{year}.parquet`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| VRA_lambda | float64 | 因子协方差 VRA 调整系数 λ_F（时序） |

### cn_eq_barra_cne6_jianghai / specific_risk/specific_vol

路径: `specific_risk/specific_vol/{year}.parquet`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| {stock_code} | float64 | 个股特质年化波动率（宽表，⚠️ max 约 243%，绝对量级偏大，仅推荐排序） |

### cn_eq_barra_cne6_jianghai / specific_risk/vra_lambda_s

路径: `specific_risk/vra_lambda_s/{year}.parquet`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64[us] | 交易日 |
| VRA_lambda_S | float64 | 特质风险 VRA 调整系数 λ_S（时序） |

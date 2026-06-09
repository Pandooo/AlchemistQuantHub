---
matrix_schema:
  form: INDEX
  raw_structure: bundle_index_or_wide_vendor_factor
  matrix_conversion: not_direct_dataset
  conversion_note: Barra CNE6 多文件/多指标包索引; 转 matrix 前需按具体 factor/date/code schema 拆分契约。
---
# cn_eq_barra_cne6 — BARRA CNE6 国君复现版 (日频独立计算)

> 导航: [[raw/internal/README|← 内部计算]]

由 `data_pipeline/sources/internal/cn_eq_barra_cne6/` 计算产出 — **基于国君证券《多因子模型系列报告之三十九:Barra 模型实操手册》研报复现**，非 Barra 官方产品。

---

## Matrix 转换状态

- raw 结构标签: `bundle_index_or_wide_vendor_factor`
- 转换状态: `not_direct_dataset`
- 说明: Barra CNE6 多文件/多指标包索引; 转 matrix 前需按具体 factor/date/code schema 拆分契约。

## ⚠️ 使用指引 — 其他 agent 优先使用官方 CNE5

本目录为**内部复现**的 CNE6 风险模型。与官方 Barra CNE5 在 universe 细节、特质风险量纲、部分因子定义上均存在差异。

- 若仅需"标准 Barra 风险调整 / 风格因子中性化"，**请优先使用** `.cache/mkt/cn_eq_barra_cne5/rsk/`（Barra 官方 CNE5 落地表，2000-2027，Spearman 排序基准）
- 本目录仅推荐用于：
  1. 需要 CNE6 新增的**细粒度因子**（Sentiment、Earnings Quality、Investment Quality 等）
  2. 需要 **2019 新中信一级 33 行业** factor_returns 分解（含"综合金融"，CNE5 未覆盖）
  3. CNE5 dret 表缺失（仅 2000-2001）时，需自己 WLS 回归得到 factor_returns

历史三方对比报告见 `scripts/CNE5_GJ_JH_THREE_WAY.md`（2026-04-22，对比国君 v1.7 / 江海 v2 / CNE5 官方）。

---

## 算法版本与数据源

- **算法 SPEC**: 同步自 `.archive/strategies/barra_cne6_guojun/v3_20260414_193138/SPEC.md` (v1.7, 2026-04-22, 官方对齐版)
- **历史构建来源 (财务, 非当前选源)**: 旧本地财务包 + Wind 字段命名；新研究需优先重建为 RiceQuant 依赖
- **历史行业体系 (非当前选源)**: 中信一级 2019 新版 (`standard=37`), **33 行业含"综合金融"**；新研究需优先检查 RiceQuant 行业 matrix
- **频率**: 因子暴露日频, WLS 日频回归
- **对齐基准**: CNE5 官方 (`.cache/mkt/cn_eq_barra_cne5/rsk`), IPO 首日 100% 因子覆盖, universe 100% 对齐

## 目录结构

```
cn_eq_barra_cne6/
├── factor_exposure/{Factor}/{year}.parquet  20 因子 × 22 年 (2005-2026), 日频
│                                            (Size, Beta, Residual Volatility,
│                                            Liquidity, Momentum, Short-Term Reversal,
│                                            Industry Momentum, Seasonality,
│                                            Long-Term Reversal, Mid Capitalization,
│                                            Book-to-Price, Earnings Yield,
│                                            Dividend Yield, Earnings Quality,
│                                            Earnings Variability, Growth, Leverage,
│                                            Profitability, Investment Quality,
│                                            Analyst Sentiment)
├── factor_returns/{year}.parquet            日频, Country + 33 中信行业 + 20 风格 = 54 列
├── residuals/{year}.parquet                 日频, date × stock 残差
├── regression_stats/r2_uc/{year}.parquet    日频 R²_UC
├── factor_covariance/                       P3 因子协方差 (2006-2026, 2005 预热跳过)
│   ├── cov_matrices/{year}.npz              54×54 cov 矩阵 + dates + factor_names
│   ├── factor_vol/{year}.parquet            VRA 调整后波动率 (date × factor)
│   └── vra_lambda/{year}.parquet            VRA λ_F 时序 (date,)
└── specific_risk/                           P4 特质风险 (2005-2026)
    ├── specific_vol/{year}.parquet          (date × stock) 个股特质波动率
    └── vra_lambda_s/{year}.parquet          VRA λ_S 时序 (date,)
```

## 字段定义

### factor_exposure (20 个子目录, 每个含 22 年文件)

| 字段 | 类型 | 说明 |
|------|------|------|
| trade_date (列, 读后 set_index) | datetime64 | 交易日 (日频) |
| columns (000001.SZ, ...) | str | 股票代码 (TS 格式) |
| values | float64 | 因子暴露值 (标准化后) |

- **Shape per year (2024)**: ~242 × 5,121 (100% 对齐 CNE5 官方 universe)
- **Shape per year (2015)**: ~244 × 2,726
- **Shape per year (2005)**: ~242 × 1,359

### factor_returns / residuals / r2_uc

| 字段 | 类型 | 说明 |
|------|------|------|
| trade_date | datetime64 | 交易日 |
| Country | float64 | 国家因子收益率 |
| Ind_{行业} | float64 | 33 个中信一级行业收益率 (含"综合金融"/"消费者服务"/"电力设备及新能源"等 2019 新增) |
| {风格因子} | float64 | 20 个风格因子收益率 |

## 使用示例

```python
import pandas as pd

# 单因子单年 (注意 trade_date 是列, 需 set_index)
df = pd.read_parquet(".cache/internal/cn_eq_barra_cne6/factor_exposure/Size/2024.parquet")
size_2024 = df.set_index("trade_date")
# → (242, 5121), index=trade_date, columns=stock_code

# 跨年合并
years = [2022, 2023, 2024]
size_3y = pd.concat([
    pd.read_parquet(f".cache/internal/cn_eq_barra_cne6/factor_exposure/Size/{y}.parquet")
    .set_index("trade_date") for y in years
])

# 因子收益率
fr_2024 = pd.read_parquet(".cache/internal/cn_eq_barra_cne6/factor_returns/2024.parquet")
# → (242, 54), columns: Country + 33 Ind_* + 20 Style
```

## CNE5 对齐状态 (v1.7)

| 维度 | CNE5 官方 | CNE6 v1.7 | 对齐度 |
|------|----------|----------|-------|
| 日均股票数 (2024) | 5,109 | **5,109** | ✅ 100% |
| 2024-12-31 股票 | 5,121 | **5,121** (交集 5,120) | ✅ 99.98% |
| IPO 新股 10 因子首日覆盖 | 100% Day-0 | **100% Day-0** (2010/2015/2020/2024 新股验证) | ✅ 完全对齐 |
| Spearman (Size) | — | **0.999** | ✅ |
| Spearman (BTOP) | — | **0.943** | ✅ |
| Spearman (Beta) | — | **0.895** | ✅ |
| 特质风险 Spearman | — | **0.863** | ✅ 排序一致 |
| R²_UC 全期均值 | — | **0.3425** | 接近原文月频 0.39 |

## 已知模型定义差异 (非 bug)

- **MidCap vs CNE5 sizenl**: CNE6 严格对 Size 加权正交 (原文附录p40), CNE5 sizenl 是纯 LNCAP³ 标准化, 两种模型定义不同导致 Spearman 负相关 (-0.04 ~ -0.35)
- **Growth 2015/2020 相关性 0.03-0.05**: 前期 Wind 一致预期覆盖不足, CNE5 可能用 IBES/招股书前瞻, 我们只有历史 EPS OLS; 2024 能到 0.50 是因为 ETOPF 生效

## ⚠️ 使用局限（重要）

1. **特质风险绝对量级偏大** — 2024 max 262% vs CNE5 官方 72.7%，winsorize + VRA 一致化不到位。
   - **可用于**: 风险排序 / 特质风险中性化（Spearman 0.863 排序稳健）
   - **不建议**: 组合风险预算 / VaR / 绝对特质波动率计算 → 改用 `.cache/mkt/cn_eq_barra_cne5/rsk/{year}.parquet` 的 `srisk` 列
2. **Growth 前期相关性低** — 2015/2020 仅 0.03-0.05，Wind 一致预期覆盖不足 → 历史 OLS 斜率 fallback 与 CNE5 前瞻口径有系统性偏差。
3. **MidCap ≠ sizenl** — 两家模型定义不同，**请勿直接替换使用**。
4. **Sentiment 因子受数据覆盖限制** — 部分年份的分析师预测数据稀疏。
5. **特质风险 λ_S=2.12 偏离 1.0**: winsorize 压缩 σ^TS 但 B^S_t 用原始残差, VRA 放大；下一轮可让 `compute_specific_bias_stat` 也用 winsorized 残差保持一致 (预期 max 从 262% 回到 ~120%, λ_S 回到 ~1.0)。

> **后续研究方向**: 特质风险的差异大概率是券商 CNE6 因子体系（相对 CNE5 的 10 因子）解释度还不够强造成的 — 新增的 Sentiment / 细分 Quality 因子未能充分吸收特质部分。待后续研究具体因子的增强方案。

## 选用建议（速查）

| 需求 | 建议路径 |
|---|---|
| 标准 Barra 中性化 / 风险调整 | ✅ **`.cache/mkt/cn_eq_barra_cne5/rsk/`**（官方 CNE5）|
| 组合特质风险 / VaR / 绝对波动率 | ✅ **`.cache/mkt/cn_eq_barra_cne5/rsk/` 的 `srisk`** |
| 日频 factor_returns（CNE5 dret 缺失回退）| ✅ 本目录 `factor_returns/` |
| 2019 新中信 33 行业因子分解 | ✅ 本目录（CNE5 无此体系）|
| Sentiment / 细分 Quality 研究 | ✅ 本目录 |
| CNE6 vs CNE5 方法论对比研究 | ✅ 本目录 + CNE5 对比 |

## 与归档的关系

| 维度 | 归档 (barra_cne6_guojun v3) | 本目录 |
|------|----|------|
| 数据源 | gild raw 字段名 | gild_wind (wind 字段名) |
| 频率 | 月频 (月末快照) | 日频 |
| 文件粒度 | 单文件全期 (`Size.parquet`) | 按因子+按年分文件 (`Size/{year}.parquet`) |
| IPO 处理 | 5 年硬窗口 (国君报告简化) | 动态窗口对齐 CNE5 官方 |
| 行业 | standard=3 (29 行业, 缺综合金融) | standard=37 (33 行业含综合金融) |
| 用途 | 研究、回测验证 | 生产数据集 |

详见 `data_pipeline/sources/internal/cn_eq_barra_cne6/README.md`.

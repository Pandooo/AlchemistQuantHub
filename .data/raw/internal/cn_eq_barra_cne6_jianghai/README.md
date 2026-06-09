---
matrix_schema:
  form: INDEX
  raw_structure: bundle_index_or_wide_vendor_factor
  matrix_conversion: not_direct_dataset
  conversion_note: Barra CNE6 江海口径多文件/多指标包索引; 转 matrix 前需按具体 factor/date/code schema
    拆分契约。
---
# cn_eq_barra_cne6_jianghai — BARRA CNE6 江海复现版 (日频独立计算)

> 导航: [[raw/internal/README|← 内部计算]]

由 `data_pipeline/sources/internal/cn_eq_barra_cne6_jianghai/` 计算产出 — **基于江海证券《多因子选股系列之二:Barra CNE6 风险模型构建》研报复现**，非 Barra 官方产品。

---

## Matrix 转换状态

- raw 结构标签: `bundle_index_or_wide_vendor_factor`
- 转换状态: `not_direct_dataset`
- 说明: Barra CNE6 江海口径多文件/多指标包索引; 转 matrix 前需按具体 factor/date/code schema 拆分契约。

## ⚠️ 使用指引 — 其他 agent 优先使用官方 CNE5

本目录为**内部复现**的 CNE6 风险模型，与官方 Barra CNE5 在 universe 覆盖、因子定义、特质风险量纲等维度均存在**已知差异**。

- 若只需"标准 Barra 风险调整 / 风格因子中性化",**请优先使用** `.cache/mkt/cn_eq_barra_cne5/rsk/`（Barra 官方 CNE5 落地表，2000-2027）
- 本目录仅推荐用于以下场景：
  1. 需要 **CNE6 特有的细粒度因子**（Sentiment / Investment Quality / Earnings Quality 三级分解）
  2. **CNE5 dret 表缺失**（仅 2000-2001 有日收益）时，需要自己计算 `factor_returns` / `residuals`
  3. 研究 **CNE6 vs CNE5 口径差异**本身
  4. 需要 **2019 新中信一级 33 行业**（standard=37，含"综合金融"）的因子收益分解

历史对比详细报告见 `scripts/CNE5_GJ_JH_THREE_WAY.md` （2026-04-22 三方对比，数据源江海 v2 版本；当前本目录是 v3 版本，与 v2 的主要差异是 IPO Day-0 覆盖、新中信行业、朝阳永续 TTM 一致预期）。

---

## 算法版本与数据源

- **算法 SPEC**: 同步自 `.archive/strategies/barra_cne6_guojun/v3_20260414_193138/SPEC.md` (v1.7, 2026-04-22, 官方对齐版)
- **当前代码版本**: v3 (朝阳永续 TTM 滚动一致预期 — EGRLF/SGRLF 改用 `con_np_yoy_roll` / `con_or_yoy_roll`)
- **历史构建来源 (财务, 非当前选源)**: 旧本地财务包 + Wind 字段命名；新研究需优先重建为 RiceQuant 依赖
- **数据源 (一致预期)**: GoGoal TTM 滚动一致预期
- **历史行业体系 (非当前选源)**: 中信一级 2019 新版 (`standard=37`), **33 行业含"综合金融"**；新研究需优先检查 RiceQuant 行业 matrix
- **频率**: 因子暴露日频, WLS 日频回归

---

## 与官方 CNE5 的已知差异（关键局限）

以下差异来自 2026-04-22 三方对比（scripts/CNE5_GJ_JH_THREE_WAY.md）。

### 1. Universe (2024-12-31)

| 模型 | 股票数 | vs CNE5 交集 | 说明 |
|---|---|---|---|
| CNE5 官方 | 5,121 | — | 基准 |
| **江海 v3 (本目录)** | ~5,490 | 5,120 / 99.98% | +369 IPO 新股（MIN_LIST_DAYS=21 放宽 + Day-0 覆盖）|

### 2. R²_UC 横截面解释度（月均）

| 年份 | CNE5 官方 | 江海 v3 | 差距 |
|---|---|---|---|
| 2015 (牛) | — | ~0.46 | — |
| 2024 | — | ~0.39 | — |
| 2005-2026 平均 | — | **0.363**（v3 最新重算）| — |

（江海 R²_UC 略高于国君 v1.7 ~0.3-1.2pp，牛市优势明显；具体数字参见对比报告）

### 3. 共同因子截面 Spearman 相关性（vs CNE5 官方，2024 抽 3 天均值）

| CNE5 因子 | 江海对应 / Spearman |
|---|---|
| size | Size / **0.901** |
| btop | BTOP / **0.933** |
| beta | Beta / **0.828** |
| leverage | Leverage / **0.874** |
| resvol | Residual Volatility / **0.756** |
| liquidty | Liquidity / **0.790** |
| earnyild | Earnings Yield / **0.800** |
| momentum | Momentum / **0.703** |
| growth | Growth / **0.453** (数据源差异，朝阳永续 vs 官方未知源) |
| sizenl | Mid Capitalization / **0.072** (模型定义差异，非 bug — CNE5 sizenl=LNCAP³ 标准化，江海=Size 加权正交) |

**重点解读**:
- 流动性/盈利/杠杆/动量相关性 **0.70+ 到 0.88**，可接受
- **Size 相关性仅 0.901**（vs 国君 0.999）：江海 LNCAP=流通市值，CNE5 实际=总市值
- **Growth 相关性仅 0.453**：朝阳永续 TTM 一致预期 vs CNE5 未知口径，存在系统性差异
- **Mid Capitalization ≠ CNE5 sizenl**：不是 bug，是两家模型定义本质不同

### 4. 特质风险（2024 年化%，⚠️ 差异最大项）

| 来源 | mean | median | p95 | max | vs CNE5 Spearman |
|---|---|---|---|---|---|
| CNE5 官方 | 32.3 | 30.5 | 52.2 | **72.7** | — |
| 江海 v2（参考）| 35.7 | 34.0 | 54.5 | **243.0** | 0.865 |

- **分布尾部仍远超 CNE5**（max 243% vs 72.7%）：复现版 winsorize + VRA 调整不完全一致
- **排序一致性 0.865**（Spearman）：做风险排序/中性化够用，但**绝对量级不建议直接使用**
- 若需要准确的绝对特质波动率（e.g. 组合风险预算、VaR），**请改用 `.cache/mkt/cn_eq_barra_cne5/rsk/{year}.parquet` 的 `srisk` 列**

> **后续研究方向**: 特质风险的差异大概率是券商 CNE6 因子体系（相对 CNE5）解释度还不够强造成的 — 新增的 Sentiment / 细分 Quality 因子未能充分吸收特质部分。待后续研究具体因子的增强。

### 5. 与 Barra CNE6 官方的差异

Barra 并未公开 CNE6 官方落地产品，本目录与真实 CNE6 官方无法直接对比。**"CNE6"在本项目中指的是复现江海 / 国君研报算法框架**，非官方认证。

---

## 与国君版（`cn_eq_barra_cne6/`）的差异

| 维度 | 国君 v1.7 | **江海 v3 (本目录)** |
|---|---|---|
| 风格因子数 | 20 (Long-Term + Trading 分开) | 19 (二级) + 8 (一级) |
| Sentiment 因子 | 完整（与 CNE5 部分匹配）| 混合源（朝阳 ETOPF/ETOPF_C/EPSF_C + Wind ETOPF_STD/DTOPF/RR）|
| Beta 基准 | 中证全指 000985 | **沪深 300 000300** |
| Beta 窗口 / 半衰期 | 504 / 252 | 252 / 63 |
| STREV 窗口 | 63 / 半衰期 10 / 滞后 1 | **21 / 5 / 无滞后** |
| MAD 倍数 | 5 | **3** |
| 正交化 | RV→[B,S] + LTR→M + Trading→16LT + MidCap→Size | **仅 MidCap→Size**（依赖 WLS 处理共线性）|
| 缺失值填充 | 行业中位数 + 全市场兜底 | 截面中位数（活跃股 only）|
| IPO 处理 | 动态窗口 Day-0 | **动态窗口 Day-0**（v3 升级后一致）|
| 2024 universe | 5,121 | **~5,490** |
| R²_UC 2024 | 0.3907 | **0.3937** |

**选用建议**:
- 更贴近 CNE5 单年截面值 → 选国君（Size 相关性 0.999）
- 更关心 R²_UC / 解释度 + 更广 IPO 新股 → 选江海（本目录）
- 想要最稳妥的"官方基准" → **直接用 CNE5**（`.cache/mkt/cn_eq_barra_cne5/rsk/`）

---

## 目录结构

```
cn_eq_barra_cne6_jianghai/
├── factor_exposure/{Factor}/{year}.parquet   19 个二级风格因子 × 22 年 (2005-2026)
│                                             因子名: Size, Beta, Residual Volatility, Liquidity,
│                                             Short-Term Reversal, Seasonality, Industry Momentum,
│                                             Momentum, Leverage, Earnings Variability,
│                                             Earnings Quality, Profitability, Investment Quality,
│                                             Book-to-Price, Earnings Yield, Long-Term Reversal,
│                                             Growth, Dividend Yield, Mid Capitalization
│                                             ⚠️ Analyst Sentiment 因数据覆盖不足当前未产出
├── factor_exposure_l1/{L1}_L1/{year}.parquet  8 个一级大类因子 (Size/Volatility/Liquidity/
│                                              Momentum/Quality/Value/Growth/DividendYield)
├── factor_returns/{year}.parquet              日频, Country + 33 中信行业 + 19 风格 = 53 列
├── residuals/{year}.parquet                   日频, date × stock 残差
├── regression_stats/r2_uc/{year}.parquet      日频 R²_UC
├── factor_covariance/                         P3 因子协方差 (2006-2026, 2005 预热跳过)
│   ├── cov_matrices/{year}.npz                53×53 cov 矩阵 + dates + factor_names
│   ├── factor_vol/{year}.parquet              VRA 调整后波动率 (date × factor)
│   └── vra_lambda/{year}.parquet              VRA λ_F 时序
└── specific_risk/                             P4 特质风险 (2005-2026)
    ├── specific_vol/{year}.parquet            (date × stock) 个股特质波动率
    └── vra_lambda_s/{year}.parquet            VRA λ_S 时序
```

## 使用示例

```python
import pandas as pd

# 单因子单年
df = pd.read_parquet(
    ".cache/internal/cn_eq_barra_cne6_jianghai/factor_exposure/Growth/2024.parquet"
)
growth_2024 = df.set_index("trade_date")  # (242, ~5490)

# 一级大类 (8 个)
growth_l1 = pd.read_parquet(
    ".cache/internal/cn_eq_barra_cne6_jianghai/factor_exposure_l1/Growth_L1/2024.parquet"
)

# 因子收益率 (WLS 产出)
fr = pd.read_parquet(
    ".cache/internal/cn_eq_barra_cne6_jianghai/factor_returns/2024.parquet"
)
# columns: Country + 33 Ind_* + 19 Style

# 特质风险 (⚠️ 绝对量级偏大, 仅推荐排序用;
#  绝对值请走 .cache/mkt/cn_eq_barra_cne5/rsk/ 的 srisk 列)
sigma = pd.read_parquet(
    ".cache/internal/cn_eq_barra_cne6_jianghai/specific_risk/specific_vol/2024.parquet"
)
```

## 运维命令

```bash
# 全量计算 (首次或全重算)
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6_jianghai.cli run

# 单因子粒度重算 (v3 改动单一因子时使用, 例如 Growth)
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6_jianghai.cli run -f Growth --force

# 单年单数据集
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6_jianghai.cli run -y 2024 -d factor_exposure

# 缓存状态
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6_jianghai.cli status
```

详见 `data_pipeline/sources/internal/cn_eq_barra_cne6_jianghai/README.md`。

---

## 变更记录

- **2026-04-23**: 回退 v3.4 中断的修改至 v3 (EGRLF/SGRLF 回到纯朝阳永续 TTM 滚动), 单因子粒度全期重算 (Growth only), 59 min 完成
- **2026-04-22**: 三方对比报告生成 (scripts/CNE5_GJ_JH_THREE_WAY.md), 江海 v2 在 R²_UC/universe/特质风险三方面均略优国君 v1.7
- **2026-04-14 ~ 2026-04-22**: v3 升级 (IPO Day-0, standard=37 新中信, 朝阳永续 TTM, Sentiment 混合源, 5 Major 修复)

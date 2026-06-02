# cn_eq_barra_cne6_jianghai — BARRA CNE6 风险模型 (独立计算型)

BARRA CNE6 多因子风险模型, **应用层独立实现** (非搬运型)。

## 与归档策略的关系

| 维度 | research/归档 (`barra_cne6_guojun/v3_20260414_193138`) | 本 pipeline |
|------|------|------|
| 算法 SPEC | `.archive/strategies/barra_cne6_guojun/v3_*/SPEC.md` v1.7 | 同步自归档 v1.7 官方对齐版 (`_algos/` 子包) |
| 数据源 (财务) | gild raw 字段 (`totalassets`, `netprofit`, ...) | gild_wind 视图 (`tot_assets`, `net_profit_incl_min_int_inc`, ...) |
| 因子暴露频率 | 月频 (月末快照, 12 行/年) | 日频 (~242 行/年) |
| 输出形态 | 单文件全期 (`factor_exposure/Size.parquet`) | 按因子+按年分文件 (`factor_exposure/Size/{year}.parquet`) |
| 用途 | 研究、回测验证、SPEC 演化 | 生产数据集, 供下游策略加载 |

**SPEC 变更同步规则** (强制):
1. 任何算法变更必须先在 `research/tool/barra_cne6_guojun/` 落地
2. 重新归档 → 同步更新 `_algos/` 内的算法实现 (复制源文件 + 改 `from config import` 为 `from .algo_config import`)
3. 在本 README 顶部记录已同步至的归档版本号

**当前算法版本**: 同步自 `v3_20260414_193138` (SPEC v1.7, 2026-04-22, 官方对齐版: 动态窗口 + IPO Day-0 覆盖 + 中信新版行业 standard=37)

---

## 使用

```bash
# 单年单数据集
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6_jianghai.cli run -y 2024 -d factor_exposure

# 全量重算 (默认: factor_exposure + factor_returns + residuals + regression_stats)
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6_jianghai.cli run

# 强制重算
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6_jianghai.cli run -y 2024 --force

# 查看缓存状态
.venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6_jianghai.cli status
```

## 输出结构

```
.cache/internal/cn_eq_barra_cne6_jianghai/
├── factor_exposure/
│   ├── Size/{year}.parquet              20 个风格因子 × N 年
│   ├── Beta/{year}.parquet
│   └── ...
├── factor_returns/{year}.parquet         日频, 含 Country/30 行业/20 风格
├── residuals/{year}.parquet              日频, date × stock
├── regression_stats/r2_uc/{year}.parquet 日频 R²_UC
├── factor_covariance/                    P3 因子协方差 (cov 矩阵 + vol + VRA λ)
│   ├── cov_matrices/{year}.npz           50×50 因子协方差 (NW + 特征值 + VRA)
│   ├── factor_vol/{year}.parquet         VRA 调整后因子波动率
│   └── vra_lambda/{year}.parquet         VRA λ_F 时序
└── specific_risk/                        P4 特质风险 (结构化 + 收缩 + VRA)
    ├── specific_vol/{year}.parquet       个股特质波动率 (date × stock)
    └── vra_lambda_s/{year}.parquet       VRA λ_S 时序
```

## 模块结构

```
cn_eq_barra_cne6_jianghai/
├── README.md          本文件
├── config.yaml        数据集声明 + 上游依赖
├── cli.py             CLI 入口 (run/status/clear)
├── pipeline.py        BasePipeline 编排 (4 阶段)
├── fetcher.py         扫描上游可用性 → UpstreamSpec
├── recognizer.py      生成按年待算计划 → ComputePlan
├── structurer.py      编排 P1+P2 计算 (descriptors → preprocessing → WLS)
├── storage.py         按年 parquet 写入 + 写前去重
└── _algos/            算法核心 (从 research 复刻, 私有)
    ├── algo_config.py     模型超参常量
    ├── data_loader.py     行情/估值/行业/分红 加载 (gild raw)
    ├── fundamental_loader.py 财务三表加载 (gild_wind)
    ├── descriptors.py     19 类描述变量计算
    ├── preprocessing.py   预处理流水线 (去极值/标准化/正交化)
    ├── regression.py      WLS 带约束求解
    ├── factor_covariance.py P3 因子协方差 (NW + 特征值 + VRA)
    └── specific_risk.py   P4 特质风险 (结构化 + 收缩 + VRA)
```

## 上游依赖

| 用途 | 数据源 | 路径 |
|------|--------|------|
| 日行情 | gild raw | `.cache/gild/cn_eq_stock_quote_1d/` |
| 估值 | gild raw | `.cache/gild/cn_eq_stock_valuation_1d/` |
| 指数 (中证全指) | gild raw | `.cache/gild/cn_eq_index_quote/` |
| 行业 (中信一级新版 standard=37, 33 行业含综合金融) | gild raw | `.cache/gild/cn_eq_stock_industry/` |
| 分红 | gild raw | `.cache/gild/cn_eq_stock_dividinfo/` |
| 基础信息 | gild raw | `.cache/gild/cn_eq_stock_basicinfo/` |
| 财务 BS/IS/CF | **gild_wind** | `.cache/gild/cn_eq_stock_fininfo_wind/` |
| Wind 一致预期 | wind | `.cache/wind/cn_eq_stock_consensus/` |

**关键**: 财务三表走 gild_wind (wind schema 视图), 字段命名为小写 wind 风格 (`tot_assets`, `oper_rev` 等), 数据同源 gild MRQ (一致率 >99.9%)。

## 算力评估

- 单年 P1+P2: ~5 分钟 (descriptors + WLS, 单核)
- 全量 2010-2025 (16 年): ~80 分钟 (单核串行) → 可按年并行加速

## CNE5 官方对齐状态 (v1.7, 2026-04-22 全量重算)

| 维度 | CNE5 官方 | CNE6 v1.7 | 对齐度 |
|------|----------|----------|-------|
| 日均股票数 (2024) | 5,109 | **5,109** | ✅ 100% |
| 2024-12-31 股票 | 5,121 | **5,121** | ✅ 99.98% (仅 1 只差异) |
| IPO 10 因子首日覆盖 | 100% Day-0 | **100% Day-0** | ✅ 完全对齐 |
| Size Spearman | — | 0.999 | ✅ |
| BTOP Spearman | — | 0.943 | ✅ |
| Beta Spearman | — | 0.895 | ✅ |
| 特质 Spearman | — | 0.863 | ✅ |

详见 `scripts/CNE5_VS_CNE6_REPORT_V2.md` 完整对比。

## VRA 验证 (2005-2026 全期, v1.7)

| 指标 | v1.7 值 | SPEC §4.3 预期 | 状态 |
|------|---------|---------------|------|
| P3 λ_F mean (全期) | 1.037 | ~1.0 (0.9-1.1) | ✅ 符合 |
| P4 λ_S mean (全期) | 2.12 | ~1.0 (0.9-1.1) | ⚠️ 偏高 (winsorize 副作用, 待优化) |
| R²_UC 全期均值 | 0.3425 | 月频 ~0.39 | ✅ 日频合理 |
| R²_UC 2015 峰值 | 0.4476 | — | ✅ 最高年份 |

## 已知限制

- **P3/P4 起始年**: 2005 因 H_F+VRA_WINDOW=460 天预热不足跳过, P3 实际从 2006 年起 (P4 从 2005 全覆盖)
- **特质风险 λ_S=2.12 偏离 1.0**: winsorize 压缩 σ^TS 但截面偏差统计量用原始残差, VRA 放大补偿; 下一轮可让 `compute_specific_bias_stat` 也用 winsorized 残差修复
- **Growth 2015/2020 vs CNE5 相关性 0.03-0.05**: MKT forecast 源已退役，EGRLF/SGRLF 暂回到历史 OLS fallback；ETOPF/ETOPF_C/EPSF_C 在替代 matrix 接入前不再生成。
- **MidCap vs CNE5 sizenl 负相关**: 模型定义差异 (CNE6 对 Size 加权正交 vs CNE5 纯 LNCAP³ 标准化), 非 bug

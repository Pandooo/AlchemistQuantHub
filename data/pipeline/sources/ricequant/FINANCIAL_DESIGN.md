# 米筐财务数据设计

## 存储结构

```
.cache/ricequant/
├── cn_cs_fin_pit/                  # 旧版精简 (31字段, deprecated, 向后兼容)
│   └── {year}.parquet
│
├── cn_cs_fin/                      # 新版全量财务数据集群
│   ├── bs/                         # 资产负债表
│   │   ├── MRQ/                    # 最终合并报表 (statements=latest)
│   │   │   └── {year}.parquet      # 每期1行, 修正后最终值
│   │   └── ALL/                    # 全版本 (statements=all, 含修正前)
│   │       └── {year}.parquet      # 每期可能多行 (原始+修正)
│   ├── is/                         # 利润表
│   │   ├── MRQ/                    # 累计值 (Q1=Q1, Q2=H1, Q3=三季, Q4=全年)
│   │   ├── ALL/
│   │   ├── Q/                      # [待建] 单季 = MRQ差分 (transform管线派生)
│   │   └── TTM/                    # [待建] 滚动12月 (transform管线派生)
│   └── cf/                         # 现金流量表
│       ├── MRQ/
│       ├── ALL/
│       ├── Q/                      # [待建]
│       └── TTM/                    # [待建]
│
├── cn_cs_factor_financial_1d/      # 衍生财务因子 (日频, get_factor)
│   └── {year}.parquet              # EBIT/FCFF/偿债/成长 20因子
│
├── cn_cs_factor_valuation_1d/      # 估值因子 (已有)
├── cn_cs_factor_profitability_1d/  # 盈利因子 (已有)
├── cn_cs_performance/              # 业绩快报
└── cn_cs_forecast/                 # 业绩预告
```

## 口径说明

| 口径 | 路径 | 数据来源 | 说明 |
|------|------|---------|------|
| MRQ | `cn_cs_fin/{bs,is,cf}/MRQ/` | API statements=latest | 每期1行, 修正后最终值, 累计口径 |
| ALL | `cn_cs_fin/{bs,is,cf}/ALL/` | API statements=all | 含修正前版本, 同一报告期可能多行 |
| Q | `cn_cs_fin/{is,cf}/Q/` | transform 管线派生 | 单季 = 当期MRQ - 上期MRQ |
| TTM | `cn_cs_fin/{is,cf}/TTM/` | transform 管线派生 | 滚动12月 = 最近4季Q求和 |

注: BS (资产负债表) 是时点数据, 无需 Q/TTM 口径。

## 修正数据 (ALL 口径)

- `statements="latest"`: 每个(股票, 季度)仅保留最终修正值 (1行)
- `statements="all"`: 保留所有历史披露版本 (可能有 2-4 行/期)
- `if_adjusted` 字段: 1=已被修正(不是原始值), 0=原始即最终
- ALL 口径数据量约为 MRQ 的 1.5-3 倍

对比 gild/wind:
- gild: `infopubldate` + `bulletintype` (10预报/20正式/30其他/70修正) — 最精确
- wind: `statement_type` (408001000合并/408003000调整后/408006000更正前) — 版本分类
- ricequant: `statements=all` 返回多行, 通过 `info_date` 区分先后 — 无分类标签

## 字段覆盖

| 报表 | 字段数 | 覆盖范围 |
|------|--------|---------|
| BS | 61 | 资产(26) + 负债(19) + 权益(11) + 银行特有(5) |
| IS | 35 | 收入(5) + 成本费用(11) + 其他收益(5) + 利润(12) + 综合收益(2) |
| CF | 35 | 经营(8) + 投资(7) + 筹资(7) + 汇率(4) + 间接法(9) |
| 衍生因子 | 20 | 盈利(6) + 偿债(5) + 估值(5) + 成长(4) |
| **合计** | **151** | |

## 与 gild/wind 对照

| ricequant | gild | wind |
|-----------|------|------|
| `cn_cs_fin/bs/MRQ` | `cn_eq_stock_fininfo/bs/MRQ` | `cn_eq_stock_fininfo/bs/MRQ` |
| `cn_cs_fin/is/MRQ` | `cn_eq_stock_fininfo/is/MRQ` | `cn_eq_stock_fininfo/is/MRQ` |
| `cn_cs_fin/cf/MRQ` | `cn_eq_stock_fininfo/cf/MRQ` | `cn_eq_stock_fininfo/cf/MRQ` |
| `cn_cs_fin/bs/ALL` | (通过 bulletintype 多版本) | (通过 statement_type 多版本) |
| `cn_cs_fin/is/Q` [待建] | `cn_eq_stock_fininfo/is/Q` | `cn_eq_stock_fininfo/is/Q` |
| `cn_cs_fin/is/TTM` [待建] | `cn_eq_stock_fininfo/is/TTM` | `cn_eq_stock_fininfo/is/TTM` |
| `cn_cs_factor_financial_1d` | `cn_eq_stock_fininfo/fin_derived` | `cn_eq_stock_finderiv` |
| (无, API不提供) | `cn_eq_stock_fininfo/notes_bs` | (无) |
| (无, API不提供) | `cn_eq_stock_fininfo/notes_is` | (无) |

## API 限制 (无法从米筐获取)

1. **财务附注** — 科目级明细 (账龄/资产分类/费用拆解), 必须依赖 gild
2. **bulletintype 修订分类** — 米筐 ALL 口径有多版本但无法区分预报/正式/修正
3. **母公司单体报表** — 待实测确认 API 是否支持

## 字段验证机制

fetcher mode E 内置二分法字段容错:
- 首批数据遇到 "field not found" 错误时, 自动定位并移除无效字段
- 继续拉取有效字段, 不中断整个数据集
- 运行结束输出已排除字段清单, 需人工更新 config.yaml

## 已排除字段 (实测不可用)

> 首次运行后根据错误日志更新此章节

(暂无, 待首次运行)

## 衍生指标口径差异 (2026-05-06 实测确认)

### EBIT

| 数据源 | 公式 | 中国石油 2024 | 说明 |
|--------|------|-------------|------|
| RQ (ebit 字段) | 利润总额 + 财务费用净额 | 2534 亿 | 扣除利息收入 |
| Gild (fin_derived.ebit) | 同 RQ | 2534 亿 | 与 RQ 完全一致 |
| Wind (IS.ebit / finderiv) | 利润总额 + 利息支出毛额 | 2625 亿 | 不扣利息收入, +资本化利息 |

### FCFF

| 数据源 | 公式 | 中国石油 2024 | 说明 |
|--------|------|-------------|------|
| RQ (fcff 字段) | OCF - CapEx | 960 亿 | 不加回利息, 接近 FCFE |
| Gild (fin_derived.fcff) | 同 RQ | 960 亿 | 与 RQ 完全一致 |
| Wind (free_cash_flow) | OCF - CapEx + Interest×(1-t) | 1096 亿 | 加回税后利息 (教科书标准) |

### 自行计算标准 FCFF (从 RQ 原始数据)

```python
t = income_tax / profit_before_tax
fcff_standard = cash_flow_from_operating_activities - cash_paid_for_asset + financing_interest_expense * (1 - t)
```

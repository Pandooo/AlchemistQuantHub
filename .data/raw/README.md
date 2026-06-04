---
matrix_schema:
  form: INDEX
  raw_structure: source_index
  matrix_conversion: not_direct_dataset
  conversion_note: 源级/总览 README 仅用于导航和字段索引；ann/biz 角色以 leaf raw dataset README 为准。
---

# 数据缓存目录

> 导航: [[MOC|← 数据总览]]

本目录存放所有预处理好的本地数据缓存 (parquet)，供策略研究和分析直接使用。

## 多源架构

缓存按数据源组织为二级目录：`.cache/{数据源}/{数据集}/{文件}.parquet`

```
.cache/
├── gild/          聚源 JYDB 落地库 — 指数成分/权重全量历史主源; 其他历史数据不作为选源参考
├── ricequant/     米筐 RQData API — A 股行情/估值/财务/财务因子/行业/指数权重/利率曲线主源
├── ifind/         同花顺 iFinD — 基础信息/财务/EDB宏观
├── wind/          Wind 金融终端 — 卖方一致预测
├── mysteel/       钢联 Mysteel — 大宗商品现货/基差/利润/库存
├── mkt/           内部自建库 — 朝阳永续一致预期
├── internal/      内部计算 — BARRA模型
├── manual/        三方手动下载 (无源) — 无 pipeline 代码, 不可程序化刷新
├── strat/         策略分析缓存 — 归档策略的结果数据 (factor/timing)
└── dq_reports/    数据质量报告
```

每个数据源目录下包含 `README.md` (概览) 和 `FIELD_INDEX.md` (字段索引)。
各数据集目录包含 `README.md` (字段定义、使用示例、已知限制)。

---

## 数据源速查

### [[raw/gild/README|gild]] (聚源 JYDB) — 指数成分与历史结构数据 (32 数据集, 667 parquet)

> **当前定位**: GILD 不再作为 A 股财务/估值/行业的新研究默认源，也不作为财务数据参考入口。新因子/策略的财务、估值与行情依赖优先走 [[raw/ricequant/README|RiceQuant]]；GILD 仅作为指数成分/权重全量历史事实源。

**擅长**: 指数成分/权重全量历史
**不擅长**: 无高频数据；人工搬运模式更新较慢

### [[raw/ricequant/README|ricequant]] (米筐 RQData) — API 直连全品类主源

**擅长**: API 直连实时拉取, 增量简单, A 股行情/估值/财务三表/财务衍生因子/行业/指数权重, 以及期货/期权/可转债/风险因子/一致预期等全品类覆盖
**不擅长**: 试用账号每日 1GB 配额限制; 部分日频预计算财务因子的 PIT 语义以米筐实现为准, 需读 matrix 文档确认

**定位**: 新研究默认数据主源。A 股行情、估值、财务和大部分基础结构数据优先从 RiceQuant raw→matrix 接入；缺口再按需查 iFinD/Wind/人工包。

> 米筐 130+ API 函数可按需扩展: 期货主力连续行情 / BARRA 风险因子 / 期权 Greeks / 一致预期 / 基金全量 / 可转债衍生指标等。
> 完整 API 目录: `skills/ricequant/references/api_catalog.md`
> 每日配额追踪: `.cache/ricequant/.quota/`

### [[raw/ifind/README|ifind]] (同花顺 iFinD) — 基础信息与 EDB 宏观 (5 数据集)

**擅长**: EDB 宏观经济指标体系 (49万+指标)
**不擅长**: 月额度限制；EDB 需 Chrome CDP 辅助探索

### [[raw/wind/README|wind]] (Wind 金融终端) — 卖方一致预测 + Wind 指数补充 + 财务对齐基准

**擅长**: 卖方一致预测全量字段；Wind 普通指数/行业自编指数补充；财务报表 wind 字段 schema 标准 (业内通用)
**不擅长**: 人工搬运模式；无增量 API；**wind 财务清洗过度** (修正报告被合入历史，丢失 PIT 留痕)

> **⚠️ wind 财务数据用途限定**: wind 的 BS/IS/CF **仅用于字段映射对齐验证**，
> **禁止直接在策略中使用**——wind 清洗逻辑将修正财报合入历史版本，已失去 PIT 留痕。
> 策略复现的财务数据源优先使用 [[raw/ricequant/README|RiceQuant]] raw→matrix。
> Wind 字段 schema 仅作为字段映射/口径验证参考，不作为默认生产消费源。

### [[raw/mysteel/README|mysteel]] (钢联 Mysteel) — 大宗商品现货/基差 (11 子目录, 7 品种)

**擅长**: 大宗商品主流现货价格、基差、生产利润、库存、运费
**不擅长**: 股票/债券/宏观；无高频；**代码不入 git**（仅本地）；需维护 L3 加密 token

**目录规范** (4 级): `mysteel/cn_{spot|fut}_{variety}/{indicator}/data.parquet`
- variety: `i/rb/ma/l/pg/sa/ta` (期货合约代码)
- indicator: `price / freight / basis / inventory / margin`

> 统一 schema: `index_code | date | value | publish_time`, 主键 `(index_code, date)`.
> 详见 `.cache/mysteel/README.md` 与 `skills/mysteel/SKILL.md`.
> (2026-04-20 重构: 原 8 个扁平目录已改为 4 级结构, 消除 FU00024313 重复.)

### [[raw/mkt/README|mkt]] (内部自建库) — 一致预期 (1 数据集)

### strat — 策略分析缓存 (归档策略结果数据)

**擅长**: 归档策略的标准化结果数据 (分组净值/IC/统计/持仓), 供 Web 平台展示和横向对比
**数据源**: `.archive/strategies/` 中的 factor.parquet 信号 + gild 行情, 由 `data_pipeline/sources/strat/` 管线计算和维护

**目录结构**:
```
strat/
├── _registry.json              全局策略索引
├── factor/{strategy_name}/     因子策略结果
│   ├── _meta.json              缓存元数据 (版本/日期/pools)
│   ├── factor.parquet          截面因子信号 (date × code)
│   ├── nav.csv                 多头/空头/多空净值
│   ├── groups_5/10/20.csv      分组累计净值
│   ├── ic_series.csv           IC/RankIC 时序
│   ├── daily_returns.csv       日度收益率
│   ├── statistic_all.csv       全区间统计
│   ├── statistic_by_year.csv   分年统计
│   ├── factor_ic_stats.json    IC 汇总
│   ├── benchmark_nav.csv       基准净值
│   ├── period_returns.csv      每期收益
│   ├── position_weights.parquet 持仓权重
│   └── pools/                  指数池扩展
│       ├── 000300/{groups_*.csv, ic_series.csv}
│       └── ...
└── timing/{strategy_name}/     择时策略结果
    ├── _meta.json
    ├── nav.csv
    ├── daily_returns.csv
    ├── statistic_*.csv
    └── benchmark_nav.csv
```

**管线运维** (由 `data_pipeline/sources/strat/` 驱动):
- 全量计算: `python -m data_pipeline.sources.strat.cli run -s {name} --mode full`
- 增量延展: `python -m data_pipeline.sources.strat.cli run-all --mode incremental`
- cron 定时: 每日 22:30 自动增量延展所有已注册策略
- 策略注册: 归档时 freeze.py 自动注册到 `data_pipeline/sources/strat/config.yaml`

### internal — 内部计算产出 (1 数据集)

### manual — 三方手动下载 / 无源 (1 数据集)

**擅长**: 暂存无 API/SDK 来源、用户从授权三方一次性下载的快照型数据
**不擅长**: 不可程序化刷新；不应作为 matrix 长期来源 (一旦被持续消费需计划替换为有源等价数据)

> 详见 `.data/raw/manual/README.md` 与 `.data/raw/manual/FIELD_INDEX.md`。
> 无对应 skill 入口；新增数据集流程见 manual/README.md "维护约束"段。

---

## 资产/指标代码隔离

不同数据源的代码体系完全独立，不可跨源 JOIN：

| 数据源 | 代码体系 | A股示例 | 宏观示例 (中债10Y) |
|--------|---------|--------|-----------------|
| gild (聚源) | `secu_code` (6 位纯数字) + IndicatorCode (宏观) | `600519` | `50004537` |
| **ricequant** | `secu_code` (6 位 + .SH/.SZ, 已转换) | `600519.SH` | — (期限列名: 10Y) |
| wind | `wind_code` (6 位 + .SH/.SZ) | `600519.SH` | — |
| ifind | `thscode` (同 wind 格式) + EDB Code (宏观) | `600519.SH` | `M002839975` |
| tushare (存量, 待迁移) | `ts_code` (同 wind 格式) | `600519.SH` | — |
| mysteel | `index_code` (ID/RE/FU/BS + 8 位数字) | — | `ID00104214` |

跨源对比应以指标名称语义匹配，不以代码映射。

---

## 命名规则

```
{区域}_{一级分类}_{二级细分}_{数据类别}_{频率}
```

| 段 | 枚举 |
|----|------|
| 区域 | `cn`, `hk`, `global` |
| 一级分类 | `eq`(权益), `fi`(固收), `fund`(基金), `fut`(期货), `opt`(期权), `cm`(商品), `fx`(外汇), `macro`(宏观) |
| 二级细分 | `stock`, `index`, `contract` 等 |
| 数据类别 | `basicinfo`, `mktinfo`, `valinfo`, `fininfo`, `members`, `weight` 等 |
| 频率 | `1d`(日), `1min`(分钟), 省略=快照/事件 |

---

## 常用 Join 模式

| 场景 | Join Key | 说明 |
|------|----------|------|
| RiceQuant 行情+估值+财务因子 | `secu_code` + `date` | 同源同格式, 新研究默认 |
| RiceQuant 财务三表 PIT | `secu_code` + (`info_date`, `biz_date`) | matrix 双 index 保留公告/可见日与报告期 |
| GILD 指数成分/权重 | 指数代码 + `secu_code` + 日期 | 指数成分全量历史主事实源 |
| Wind 一致预期 + RiceQuant 行情 | wind_code ↔ secu_code | 需统一到 `600519.SH` 格式 |
| iFinD EDB + 其他宏观源 | 无法 JOIN | 只能按语义名称并列分析 |
| tushare 存量 1min + RiceQuant 日线 | ts_code ↔ secu_code | 600519.SH ↔ 600519.SH (待迁移后移除) |
| RiceQuant + GILD 指数成分 | 股票代码需转格式 | RiceQuant 为 `.SH/.SZ`, GILD 多为纯数字 |
| ricequant 行情+估值 | `secu_code` + `date` | 同源同格式, 直接 merge |

---

## 使用方式

```python
import pandas as pd

# 直接加载 (RiceQuant 主力)
rq_mkt = pd.read_parquet(".data/raw/ricequant/cn_cs_quote_1d/2025.parquet")
rq_val = pd.read_parquet(".data/raw/ricequant/cn_cs_factor_valuation_1d/2025.parquet")
rq_fin = pd.read_parquet(".data/raw/ricequant/cn_cs_factor_financial_1d/2025.parquet")
yc = pd.read_parquet(".data/raw/ricequant/cn_macro_yield_curve/2025.parquet")  # 国债曲线

# GILD 仅在需要指数成分/权重历史事实源时使用
idx_member = pd.read_parquet(".data/raw/gild/cn_eq_index_members/all.parquet")

# 统一加载器 (qlib 核心库, 内置后复权 + 行情/估值 merge)
from qlib.io.stock_panel import load_stock_daily_panel
panels = load_stock_daily_panel(2020, 2024)  # → dict[str, DataFrame(date × code)]
```

---

## "已知限制"文档机制

每个数据集 `README.md` 末尾均包含 **"已知限制"** 章节。

- **写入**: 策略研究中发现数据缺失时，更新对应数据集 README
- **检视**: 数据更新后，检查是否有限制已因本次更新而过期，用删除线标注
- 格式: `- 限制描述（原因）— 发现于 {策略名}, {日期}`

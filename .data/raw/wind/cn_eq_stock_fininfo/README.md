---
matrix_schema:
  ann_date_col: ann_dt
  biz_date_col: report_period
  symbol_col: wind_code
  form: OTV
  field_roles:
    ann_date: ann_dt
    biz_date: report_period
    symbol: wind_code
---

# cn_eq_stock_fininfo — A 股财务报表 (Wind)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]

来源: Wind 金融终端落地数据库 (`AShareIncomeStatement` / `AShareCashFlow` / `AShareBalanceSheet`)
导出方式: 人工搬运 (`scripts/wind_export.py`)

## 数据说明

A 股上市公司财务三张表（利润表/现金流量表/资产负债表）。
仅使用 `statement_type=408001000`（合并本期）报表类型。
IS 99 数值列，CF 110 数值列，BS 约 180 数值列。

### 使用约束

Wind 财务报表清洗会将修正报告合入历史版本，不能作为策略 / 因子回测的财务数据入口。A 股财务主线默认使用 [[raw/ricequant/README|RiceQuant]] raw→matrix；本目录仅用于 Wind 字段 schema、旧版公式和 legacy 样本口径验证。

`ann_dt` 可能保留原始年报/季报日期，而 `actual_ann_dt` 才暴露修正实际发生日；但本 raw 已经没有修正前历史版本，不能只把 `ann_dt` 当严格 PIT 可见日。若仅用于公式排查，可用 `max(ann_dt, actual_ann_dt)` 做保守可见日探针；若用于正式财务因子，应回到 [[raw/ricequant/cn_cs_fin/README|RQ cn_cs_fin]] PIT 全版本。

### 口径说明

| 口径 | 含义 | 适用报表 | 说明 |
|------|------|---------|------|
| MRQ | 原始报表值 | IS, CF, BS | IS/CF 为年初累计，BS 为时点余额 |
| Q | 单季度 | IS, CF | 差分得到单季流量 |
| TTM | 滚动12月 | IS, CF | 最近4季求和 |
| H | 半年度 | IS, CF | 仅含 H1(0630)/Annual(1231) |
| Q_YOY | Q 同比增长率 | IS, CF | `(Q_curr - Q_prev) / |Q_prev|` |
| MRQ_YOY | MRQ 同比增长率 | IS, CF, BS | `(MRQ_curr - MRQ_prev) / |MRQ_prev|` |
| TTM_YOY | TTM 同比增长率 | IS, CF | `(TTM_curr - TTM_prev) / |TTM_prev|` |
| H_YOY | H 同比增长率 | IS, CF | `(H_curr - H_prev) / |H_prev|` |

### 字段累计类型

| 类型 | 含义 | 参与衍生 | 示例 |
|------|------|---------|------|
| flow_ytd | 年初至今累计 | Q, TTM | 营业收入、净利润 |
| flow_semi | 仅 H1/Annual 有值 | H | 固定资产折旧、存货减少 |
| balance | 时点余额 (每季) | 透传到 Q/TTM | 期末现金余额 |
| balance_semi | 仅 H1/Annual 余额 | 透传到 H | 补充资料-期初/期末现金 |
| exclude | 不参与计算 | — | 元数据、调整项目 |

完整字段分类详见 `data_pipeline/sources/wind/cn_eq_stock_fininfo_x/field_types.yaml`。

## 目录结构

```
cn_eq_stock_fininfo/
├── README.md                    ← 本文件
├── is/                          利润表
│   ├── README.md
│   ├── MRQ/                     原始报表 (年初累计)
│   ├── Q/                       单季度差分 (衍生)
│   ├── TTM/                     滚动12月 (衍生)
│   ├── H/                       半年度 (衍生)
│   ├── Q_YOY/                   Q 同比 (衍生)
│   ├── MRQ_YOY/                 MRQ 同比 (衍生)
│   ├── TTM_YOY/                 TTM 同比 (衍生)
│   └── H_YOY/                   H 同比 (衍生)
├── cf/                          现金流量表
│   ├── README.md
│   ├── MRQ/                     原始报表 (年初累计)
│   ├── Q/                       单季度差分 (衍生)
│   ├── TTM/                     滚动12月 (衍生)
│   ├── H/                       半年度 (衍生)
│   ├── Q_YOY/                   Q 同比 (衍生)
│   ├── MRQ_YOY/                 MRQ 同比 (衍生)
│   ├── TTM_YOY/                 TTM 同比 (衍生)
│   └── H_YOY/                   H 同比 (衍生)
└── bs/                          资产负债表
    ├── README.md
    ├── MRQ/                     原始报表 (时点余额)
    └── MRQ_YOY/                 MRQ 同比 (衍生)
```

## 主键

**`(wind_code, report_period)`** — Wind证券代码 + 报告期

- 无 PIT 版本管理: `statement_type=408001000` 过滤后，每个 `(wind_code, report_period)` 仅一条记录
- 代码格式: `000001.SZ`（含交易所后缀）

> **前视偏差警告 (Look-Ahead Bias)**
>
> 本数据集按 `statement_type=408001000` 过滤后无重复记录，这意味着修正历史已被压成当前快照。`ann_dt` / `actual_ann_dt` 字段只能帮助识别披露日期和修正日期，不能恢复修正前版本。
>
> **正式因子/信号不得把本目录当严格 PIT 财务入口**。仅做公式或旧样本排查时，至少要同时检查 `actual_ann_dt`；需要可回测的 PIT 财务值时使用 [[raw/ricequant/cn_cs_fin/README|RQ cn_cs_fin]]。

## 公共元数据字段

| 列名 | 类型 | 说明 |
|------|------|------|
| wind_code | string | Wind证券代码 (如 000001.SZ) |
| ann_dt | string | 公告日期 (YYYYMMDD) |
| report_period | string | 报告期末日 (YYYYMMDD，3/6/9/12月末) |
| statement_type | string | 报表类型 (408001000=合并本期) |
| crncy_code | string | 币种代码 |
| actual_ann_dt | string | 实际公告日 |
| comp_type_code | string | 公司类型代码 |
| s_info_compcode | string | 公司内部编码 |

## 使用示例

```python
import pandas as pd

# 加载单季度利润表
df = pd.read_parquet('.cache/wind/cn_eq_stock_fininfo/is/Q/2024.parquet')

# 仅用于公式排查的保守过滤；正式因子请使用 RQ cn_cs_fin PIT matrix
signal_date = '20240630'
visible_date = df[['ann_dt', 'actual_ann_dt']].max(axis=1)
df_at_D = df[visible_date <= signal_date]
```

## 衍生数据管线

衍生数据由 `data_pipeline/sources/wind/cn_eq_stock_fininfo_x/` 管线计算:

```
MRQ ─┬─→ Q ──→ Q_YOY
     ├─→ TTM ─→ TTM_YOY
     ├─→ H ──→ H_YOY
     └─→ MRQ_YOY
```

计算引擎: 向量化计算（无 PIT 引擎，详见 `transformer.py` 文档）
字段分类: `field_types.yaml`
数据集配置: `config.yaml`

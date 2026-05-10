# 同花顺 iFinD API Catalog

> **用途**: 供 AI (Claude) 在执行数据运维 skill 时作为离线知识库快速查阅。
>
> **数据源**: [iFinD](https://quantapi.51ifind.com) — 同花顺旗下量化数据接口平台。
>
> **认证方式**: 双层令牌 — refresh_token (长期) → access_token (7天有效, 最多20个IP)
>
> **QPS 限制**: 单函数 10 QPS, 账户总计 20 QPS
>
> **单次行数限制**: THS_HQ/THS_HF 50,000 行, THS_BD 10,000 行
>
> **数据类型说明**:
> - **snapshot** — 快照型，反映某一时点的状态
> - **timeseries** — 时序型，按日期连续记录
> - **meta** — 元数据，辅助查询

---

## 目录

1. [核心数据接口](#1-核心数据接口)
2. [辅助工具接口](#2-辅助工具接口)
3. [额度体系](#3-额度体系)
4. [交易所代码](#4-交易所代码)
5. [常用指标速查](#5-常用指标速查)

---

## 1. 核心数据接口

### 1.1 THS_HQ — 历史行情

| 字段 | 说明 |
|------|------|
| 函数名 | THS_HQ |
| 端点 | POST `/cmd_history_quotation` |
| 用途 | 获取证券历史行情数据（OHLCV + 涨跌幅等） |
| 数据类型 | timeseries |
| 单次限制 | 50,000 行 |

**参数**:

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| codes | string | 是 | 证券代码，逗号分隔，如 "300033.SZ,600030.SH" |
| indicators | string | 是 | 指标，逗号分隔，如 "open,high,low,close,volume" |
| startdate | string | 是 | 开始日期 YYYY-MM-DD |
| enddate | string | 是 | 结束日期 YYYY-MM-DD |
| functionpara | object | 否 | 函数参数 |

**functionpara 可选项**:

| 参数 | 可选值 | 默认 | 说明 |
|------|--------|------|------|
| Interval | D / W / M / Y | D | 数据频率: 日/周/月/年 |
| CPS | 1 / 2 / 3 | 1 | 复权方式: 不复权/前复权/后复权 |
| Fill | Blank / Previous / Actural | Blank | 缺失值填充: 空白/前值填充/实际值 |
| Currency | RMB / USD / HKD | RMB | 币种 |

**常用指标**: open, high, low, close, avgPrice, changeRatio, change, turnoverRatio, volume, amount, preClose, amplitude

---

### 1.2 THS_DS — 日期序列

| 字段 | 说明 |
|------|------|
| 函数名 | THS_DS |
| 端点 | POST `/date_sequence` |
| 用途 | 按日期序列获取各类指标数据（估值、资金流、技术指标等） |
| 数据类型 | timeseries |
| 单次限制 | 50,000 行 |

**参数**:

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| codes | string | 是 | 证券代码，逗号分隔 |
| indipara | array | 是 | 指标数组，格式见下方说明（**不可用** `indicators` 字符串替代） |
| startdate | string | 是 | 开始日期 YYYY-MM-DD |
| enddate | string | 是 | 结束日期 YYYY-MM-DD |
| functionpara | object | 否 | 函数参数，如 `{"Fill": "Blank", "Interval": "D"}` |

**indipara 格式**:
```json
[
  {"indicator": "ths_pe_ttm_stock", "indiparams": []},
  {"indicator": "ths_pb_stock",     "indiparams": ["100"]}
]
```
`indiparams` 数组内容由指标的参数位决定，无参数时传空列表 `[]`。

**Python 调用**:
```python
client.ths_ds(
    codes="600519.SH,000858.SZ",
    indipara=[{"indicator": "ths_pe_ttm_stock", "indiparams": []}],
    startdate="2024-01-01",
    enddate="2024-12-31",
    functionpara={"Fill": "Blank"},
)
```

**适用场景**: PE/PB/PS 等估值数据、资金流向、融资融券、财务报表时序、技术指标序列

---

### 1.3 THS_BD — 基础数据

| 字段 | 说明 |
|------|------|
| 函数名 | THS_BD |
| 端点 | POST `/basic_data_service` |
| 用途 | 获取基础数据（快照型，通常取某日截面） |
| 数据类型 | snapshot |
| 单次限制 | 10,000 行 |

**参数**:

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| codes | string | 是 | 证券代码，逗号分隔 |
| indipara | array | 是 | 指标数组，格式见下方说明（**不可用** `indicators` 字符串替代，否则 -4210） |
| functionpara | object | 否 | 函数参数，如 `{"Fill": "Blank"}` |

**indipara 格式**:
```json
[
  {"indicator": "ths_name_stock",        "indiparams": []},
  {"indicator": "ths_listed_date_stock", "indiparams": ["2025-01-01"]}
]
```
`indiparams` 中的日期参数格式为 `YYYY-MM-DD`，无参数时传空列表 `[]`。

**Python 调用**:
```python
client.ths_bd(
    codes="600519.SH,000858.SZ",
    indipara=[
        {"indicator": "ths_name_stock",        "indiparams": []},
        {"indicator": "ths_listed_date_stock", "indiparams": ["2025-04-16"]},
    ],
)
```

**适用场景**: 股票/基金/指数基本信息、行业分类、股本结构（快照数据）

---

### 1.4 THS_HF — 高频序列

| 字段 | 说明 |
|------|------|
| 函数名 | THS_HF |
| 端点 | POST `/high_frequency` |
| 用途 | 获取分钟级K线数据 |
| 数据类型 | timeseries |
| 单次限制 | 50,000 行 |

**参数**:

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| codes | string | 是 | 证券代码 |
| indicators | string | 是 | 指标名 |
| startdate | string | 是 | 开始日期 |
| enddate | string | 是 | 结束日期 |
| functionpara | object | 否 | 函数参数 |

**functionpara 可选项**:

| 参数 | 可选值 | 说明 |
|------|--------|------|
| Interval | 1 / 3 / 5 / 10 / 15 / 30 / 60 | 分钟周期 |
| CPS | 1 / 2 / 3 | 复权方式 |
| Fill | Blank / Previous | 缺失值填充 |

---

### 1.5 THS_RT — 实时行情

| 字段 | 说明 |
|------|------|
| 函数名 | THS_RT |
| 端点 | POST `/real_time_quotation` |
| 用途 | 获取最新实时行情快照 |
| 数据类型 | snapshot |
| 单次限制 | - |

**参数**:

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| codes | string | 是 | 证券代码 |
| indicators | string | 是 | 指标名 |
| functionpara | object | 否 | 函数参数 |

---

### 1.6 THS_EDB — 宏观经济数据库

| 字段 | 说明 |
|------|------|
| 函数名 | THS_EDB |
| 端点 | POST `/edb_service` |
| 用途 | 获取宏观经济指标时序数据 (CPI/PPI/GDP/PMI 等) |
| 数据类型 | timeseries |
| 单次限制 | - |
| 额度池 | BasicDataStat (与 THS_DS/THS_BD 共用) |

**参数**:

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| indicators | string | 是 | EDB 指标代码，逗号分隔。格式: `M`/`L`/`S`/`G` + 9位数字 (如 `M002826730`) |
| startdate | string | 是 | 开始日期 YYYY-MM-DD |
| enddate | string | 是 | 结束日期 YYYY-MM-DD |

> **注意**: EDB 不需要 `codes` 参数，指标代码本身即为查询主键，通过 `indicators` 传递。
> 返回列: `id`(代码), `time`(日期), `value`(值,字符串), `index_name`(中文名), `rtime`(发布时间)。
> 详见 [indicators_edb.md](indicators_edb.md)。

**Python 调用**:
```python
client.ths_edb(
    indicators="M002826730,L001618123",
    startdate="2024-01-01",
    enddate="2024-12-31",
)
```

**指标发现**: 通过 `scripts/search_edb.py <关键词>` 搜索（需 Chrome 已登录）。

---

### 1.7 data_pool — 专题报表

| 字段 | 说明 |
|------|------|
| 函数名 | data_pool |
| 端点 | POST `/data_pool` |
| 用途 | 板块/指数成分、进出记录、行业分类等结构性数据查询 |
| 数据类型 | snapshot |
| 单次限制 | (待确认) |

**参数**:

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| reportname | string | 是 | 报表ID (如 "p03291", "p03473") |
| functionpara | object | 是 | 报表特定参数 |
| outputpara | string | 是 | 输出字段，逗号分隔 |

**与其他 API 的关键差异**:
- 不使用 `codes` 字段，标的由 `functionpara` 中的 blockname/iv_zsdm 指定
- **日期格式**: `YYYYMMDD`（无连字符，其他 API 用 `YYYY-MM-DD`）

> 已知报表 (p03291/p03374/p03321/p03473/p03563/p03316/p03317) 及板块ID映射详见 [indicators_topic_report.md](indicators_topic_report.md)

---

## 2. 辅助工具接口

| 接口名 | 端点 | 用途 | 关键参数 |
|--------|------|------|---------|
| get_trade_dates | POST `/get_trade_dates` | 交易日历查询 | marketcode, startdate, enddate, functionpara |
| get_data_volume | POST `/get_data_volume` | 账户额度查询 | (仅需 access_token) |
| get_error_message | POST `/get_error_message` | 错误码查询 | errorcode |
| get_thscode | POST `/get_thscode` | 代码转换/查询 | seccode / secname, mode, sectype |
| report_query | POST `/report_query` | 公告查询 | codes, functionpara |
| smart_stock_picking | POST `/smart_stock_picking` | 智能选股(自然语言→资产列表) | searchstring, searchtype |

> smart_stock_picking **可信度不透明**，结果必须交叉验证或经用户确认。详见 [smart_stock_picking.md](smart_stock_picking.md)

---

## 3. 额度体系

### 3.1 额度类型

| 类型 | 免费版 | 试用版 | 正式版 |
|------|--------|--------|--------|
| 高频数据 (THS_HF) / 月 | 1,500,000 行 | 150,000,000 行/周 | 150,000,000 行/周 |
| 历史行情 (THS_HQ) / 月 | 1,000,000 行 | 150,000,000 行/周 | 150,000,000 行/周 |
| 基础数据 (THS_BD) / 月 | 60,000 行 | 5,000,000 行/周 | 5,000,000 行/周 |
| QPS (单函数) | 10 | 10 | 10 |
| QPS (账户总计) | 20 | 20 | 20 |

### 3.2 额度消耗计算

- 每次 API 调用消耗的行数 = 返回数据的总行数
- 响应中 `dataVol` 字段记录本次调用消耗的行数
- 使用 `get_data_volume` 接口查询当前剩余额度

### 3.3 额度优化建议

1. **精选指标**: 只请求需要的指标，避免 `*` 通配
2. **控制日期范围**: 分批请求长时间范围数据
3. **微批量验证**: 先小量试取确认数据格式，再全量拉取
4. **缓存复用**: 已有数据不重复请求，依赖增量更新

---

## 4. 交易所代码

| 代码 | 交易所 |
|------|--------|
| 212001 | 上海证券交易所 (SSE) |
| 212100 | 深圳证券交易所 (SZSE) |
| 220001 | 香港交易所 (HKEX) |
| 310001 | 纽约证券交易所 (NYSE) |
| 340001 | 纳斯达克 (NASDAQ) |

**证券代码格式**: `{代码}.{交易所后缀}`
- 上交所: `.SH` (如 600030.SH)
- 深交所: `.SZ` (如 300033.SZ)
- 港交所: `.HK` (如 00700.HK)



> 各接口的详细指标映射见 `indicators_*.md` 系列文件。

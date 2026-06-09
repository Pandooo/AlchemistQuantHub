---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: quarter
  symbol_col: secu_code
  form: OTV
  biz_date_is_quarter: true
  field_roles:
    ann_date: info_date
    biz_date: quarter
    symbol: secu_code
---

# cn_cs_fin — A 股财务三表 (米筐 RQData)

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

米筐 `get_pit_financials_ex` 接口拉取的 A 股三大财务报表, ALL 口径 (PIT 全版本, 含修正前后)。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据源 | 米筐 RQData |
| API | `rqdatac.get_pit_financials_ex()` |
| 拉取脚本 | auto-data:ricequant skill |

## 2. 目录结构

| 子目录 | API 参数 | 口径 | 列数 | PIT |
|---|---|---|---|---|
| `bs/ALL/` | `statements="all"` | 全版本 (含修正前后) | 198 | 严格 PIT — `info_date` 多版本 |
| `is/ALL/` | `statements="all"` | 全版本 | 132 | 严格 PIT |
| `cf/ALL/` | `statements="all"` | 全版本 | 79 | 严格 PIT |

按 `enddate` (报告期) 年份分区为 `{YYYY}.parquet`, 各子目录 2005-2026 共 22 个文件。

## 3. 口径说明

### ALL — 全版本 (PIT 回测用)

`statements="all"` 返回每家公司每个报告期的**所有历史披露版本**。同一 `(secu_code, quarter)` 可出现多行, 由 `info_date` (信息披露日) 区分版本。

回测用法: `info_date <= signal_date` 取最新行, 即为信号日可见的最准数据。

rq 在年报披露时会自动回补前三季度的修正版, 因此版本数高于预期 (2024 BS 平均 2.73 版/季) — 这不是脏数据, 而是确保 PIT 时点看到的始终是最新有效版本。

截面分析需求可从 ALL 口径取每 (secu_code, quarter) 最后一行 info_date 得到最终值。

### 因子消费纪律

RQ cn_cs_fin 是当前 A 股财务因子的正式 PIT 输入源。消费侧必须通过 matrix 层和 `MatrixAdapter` 做可见日截断，不直接读 raw。

标准 PIT 顺序:

1. `ann_date/info_date <= T` 做可见性截断。
2. 按 `biz_date/quarter` 优先排序，同一报告期内按 `ann_date/info_date` 排序。
3. 同一报告期内先按公告版本做字段内前向填充，再保留最后可见版本。
4. 多字段指标必须在同一 `biz_date` 上成组对齐；若当前报告期字段组不完整，应回退到上一完整报告期，不能把新报告期的分子和旧报告期的分母混拼。

旧版基础因子对齐中，若公式经旧脚本和 RQ/Gild/Wind 三源审计确认正确，但 RQ PIT 与 legacy 样本因供应商历史版本差异导致相关性低于阈值，只能在 align 验收层登记 `manual_accept_exceptions` / `manual_accept_overrides`，不改公式和 score 产物。

## 4. 主键与唯一性

- **ALL**: `(secu_code, quarter, info_date)` — PIT 三键

## 5. 注意事项

1. 代码格式为 `000001.SZ` (含交易所后缀), 与 gild 的 `000001` (纯数字) 不同。
2. 四种企业格式 (一般工商/银行/证券/保险) 合并为稀疏列, 跨格式字段大量 NULL 属正常。
3. IS 含 TTM 后缀字段 (`operating_revenueTTM` 等) 和研发相关字段, 为米筐预计算。
4. CF 含 FCFF/FCFE 衍生字段, FCFF 口径 = OCF-CapEx (不加回利息, 同聚源口径)。
5. EBIT 口径: 利润总额 + 财务费用(净额), 与 Wind 的 利润总额 + 利息支出(毛额) 不同。
6. 试用账号部分字段全 NULL (正式账号可用)。

## 6. 数据量速览

| 指标 | BS | IS | CF |
|---|---|---|---|
| ALL 总行数 | ~910K | ~910K | ~910K |
| 列数 | 198 | 132 | 79 |
| 年文件数 | 22 | 22 | 22 |

## 7. 跨源对比: rq ALL vs gild pit (2026-05-18 验证)

### 资产覆盖

| 年份 | gild | rq | 交集 | gild 独有 | rq 独有 | 说明 |
|---|---|---|---|---|---|---|
| 2015 | 4,160 | 4,367 | 4,160 | 0 | 207 | rq 多出退市/暂停上市标的 |
| 2020 | 5,379 | 5,395 | 5,379 | 0 | 16 | 同上 |
| 2024 | 5,284 | 5,339 | 5,283 | 1 | 56 | rq 独有 84% 为退市股 |

gild 几乎是 rq 的子集。rq 多出的标的主要是退市后仍保留最后一期财报的 ST/*ST 股。

### PIT 语义差异

| 维度 | rq ALL | gild pit |
|---|---|---|
| 多版本标识 | `info_date` (仅时间) | `(infopubldate, bulletintype)` (时间+公告类型) |
| 每 (code, quarter) 平均版本数 | 2.73 (2024 BS) | 1.13 |
| 年报回填 | 年报发布时自动回补前三季度修正版 | 仅公司主动更正时新增版本 |
| 业绩预告/快报 | 不含 | 不含 (独立在 forecast/express 表) |
| 回测用法 | `info_date <= signal_date` 取最新行 | `infopubldate <= signal_date` 取最新行 |

rq 版本更多不是脏数据, 而是年报披露时回填修正值, 使 PIT 更精确。需要区分公告类型 (如 SUE 盈余惊喜只看首次定期报告) 时用 gild `bulletintype=20`。

### 字段命名

两源字段命名完全不同, 几乎零直接同名:

| 报表 | gild 业务列 | rq 业务列 | 直接同名 |
|---|---|---|---|
| BS | 197 | 195 | 1 (goodwill) |
| IS | 94 | 129 | 1 (reinsurance) |
| CF | 151 | 76 | 0 |

- gild: 聚源 CamelCase 转 lowercase (`cashequivalents`, `totalassets`)
- rq: snake_case 英文 (`cash_equivalent`, `total_assets`)
- rq IS 比 gild 多: 包含 TTM 后缀字段 + 研发字段 (gild 在 `is/ttm/` 和 `derived/` 中)
- gild CF 比 rq 多 75 列: 含完整补充资料段 (净利润调节法)

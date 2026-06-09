---
matrix_schema:
  form: INDEX
  raw_structure: high_cost_intraday_bundle
  matrix_conversion: not_direct_dataset
  conversion_note: 1 分钟行情冻结快照体量高, 不直接作为基础 matrix 全量宽表; 如需落地应先定义 OTTV 原始协议或由 owner
    管线生成 temp/cache 聚合产物。
---
# A 股 1 分钟行情 (manual / 无源)

> 导航: [[raw/manual/README|← 手动数据]] · [[raw/manual/FIELD_INDEX|字段索引]]

A 股分钟级行情数据，按 `年/日` 两级目录存储。

## Matrix 转换状态

- raw 结构标签: `high_cost_intraday_bundle`
- 转换状态: `not_direct_dataset`
- 说明: 1 分钟行情冻结快照体量高, 不直接作为基础 matrix 全量宽表; 如需落地应先定义 OTTV 原始协议或由 owner 管线生成 temp/cache 聚合产物。

## 数据来源

- **类别**: 三方手动下载，**无源数据** — 不通过任何 API/SDK 获取，也不可程序化刷新
- **接入方式**: 由用户在授权环境下载后人工搬入 `.data/raw/manual/cn_eq_stock_mktinfo_1min/`
- **状态**: 🔒 **冻结快照** — 当前数据范围 2010-01-04 ~ 2026 年初；后续如需更新需用户重新手动下载并合并

> 因属"无源"，本目录在 `.data/raw/manual/` 下而非 `internal/` (内部计算) 或 `gild/wind/ricequant/...` (有源)。manual 类数据没有 pipeline 代码，也不会出现在 `data/pipeline/sources/` 下。

## 目录结构

```
manual/cn_eq_stock_mktinfo_1min/
├── 2010/
│   ├── 20100104.parquet    # 每个交易日一个文件，包含全市场所有股票
│   ├── 20100105.parquet
│   └── ...
├── 2011/
│   └── ...
└── 2026/
    └── ...
```

数据范围: 2010 ~ 2026，每年约 240~245 个交易日文件，共约 3930 个文件，总计 ~38 GB。

## 字段定义

**主键**: `ts_code` + `trade_time`

| 字段 | 类型 | 说明 |
|------|------|------|
| ts_code | str | 证券代码 (XXXXXX.SH/SZ/BJ) |
| trade_time | str | 交易时间 (`YYYY-MM-DD HH:MM:SS`) |
| open | float32 | 开盘价 |
| close | float32 | 收盘价 |
| high | float32 | 最高价 |
| low | float32 | 最低价 |
| vol | float32 | 成交量 (手) |
| amount | float32 | 成交额 (千元) |

> 数值列使用 float32 以节省存储空间。

## 使用示例

```python
import pandas as pd

# 加载某日全市场分钟行情
df = pd.read_parquet(".data/raw/manual/cn_eq_stock_mktinfo_1min/2024/20240315.parquet")

# 筛选单只股票
stock = df[df["ts_code"] == "000001.SZ"]
```

> 提醒: raw 不可直接消费 (P3)。研究/策略侧应走 matrix 投影 (`/auto-data:matrix-build` 转换为 OTV/OTIV 形态后) 或在 `.data/cache/<user>_*/` 内自行落 cache。

### 已知限制
<!-- AI 在策略研究中发现数据缺失时更新；数据更新后检视清理 -->
<!-- 格式：- 限制描述（原因）— 发现于 {策略名}, {日期} -->
<!-- 已解决的限制用删除线标注：~~限制描述~~ — 已补充, {日期} -->

- 不含成交笔数 (来源数据本身不提供)— 发现于 异动雷达事件簇, 2026-03-27
- 无可重复执行的 fetcher，更新只能由用户手动覆盖文件 — 见"数据来源"段

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。

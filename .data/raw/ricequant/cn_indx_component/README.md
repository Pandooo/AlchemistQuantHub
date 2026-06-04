---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: secu_code
  form: OOTV
  object1_col: index_id
  object2_col: secu_code
  snapshot_date_col: date
  value_col: event_type
  state_semantics: event_state_snapshot
  missing_semantics: explicit_non_member_in_complete_snapshot
  field_roles:
    ann_date: date
    biz_date: date
    symbol: secu_code
    object1: index_id
    object2: secu_code
    value: event_type
    snapshot_date: date
---

# cn_indx_component — 指数成分股

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源（API）

```python
rqdatac.index_components(
    index_code,
    start_date="2026-01-01",
    end_date="2026-06-04",
    return_create_tm=True,
)
```

参数说明：
- `index_code`：指数代码，如 `"000300.XSHG"`（沪深300）
- `start_date` / `end_date`：查询区间；API 返回区间内每个交易日有效的完整成分股列表
- `return_create_tm`：返回米筐侧成分快照创建时间，用于事件去重和审计

本数据集采用**事件快照**方式落盘：管线先区间拉取每日完整快照，再仅保留首个快照、后续成分集合发生变化的日期，以及区间末个有效交易日的水位快照。每个保留日期仍保存该指数的完整成分集合，不保存 add/remove 差分。

## 用途

- 构建策略回测的股票池（点时成分股过滤）
- 指数增强/行业轮动策略的基准股票池
- 计算指数成分股的历史纳入/剔除事件
- 做分层回测时划分大中小盘宇宙

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 成分股证券代码（项目标准格式，如 `000001.SZ`） |
| index_id | object | 指数代码（项目标准格式，如 `000300.SH`） |
| date | object | 事件生效日期；该日快照为完整成分集合 |
| event_type | object | 事件类型：`snapshot` 表示成分集合变化快照；`watermark` 表示为推进增量水位而重复的区间末日完整快照 |
| create_tm | datetime | 米筐侧快照创建时间；旧分区或旧 API 返回可能为空 |

## 主键

`(secu_code, index_id, date)`

## 当前缓存状态

- 2026-06-04 已将旧每日快照分区转换为事件快照分区；旧文件备份在 `_daily_legacy_20260604/`
- 当前 22 个年度 parquet 文件，合计约 57,468,140 行 / 46.5 MB
- 2026 分区覆盖到 2026-06-04；后续增量使用 `event_mode: true` + `watermark_snapshot: true`

## 覆盖指数

当前管线配置为 `indices: all`，指数全集来自 `rqdatac.all_instruments(type="INDX")`。

历史早期分区曾使用 7 大指数月末采样；如需严格全历史事件覆盖，应按当前事件模式分年度重建。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是指数成分快照，不是普通观测值。转 matrix 时每个事件日必须视作该指数的完整成分集合；非成员要显式落 0/NaN，禁止旧成员跨快照延续。
- 事件快照可通过向前填充还原任意交易日成分；禁止把事件日之间缺失的日期解释为无成员。
- `watermark` 行不是成分变更事件，只是最新完整状态的重复快照，用于让 raw `max(date)` 随增量窗口推进。
- `date` 字段类型为 object（字符串），使用前建议转换为 `datetime64`
- 不含各成分股权重，权重数据见 [[raw/ricequant/cn_indx_weight/README|cn_indx_weight]] 数据集

## 使用示例

```python
import rqdatac
import pandas as pd
rqdatac.init()

# 查询沪深300区间成分股快照
snapshots = rqdatac.index_components(
    "000300.XSHG",
    start_date="2026-01-01",
    end_date="2026-06-04",
    return_create_tm=True,
)
print(f"沪深300区间快照天数: {len(snapshots)}")

# 从本地缓存加载
import pyarrow.parquet as pq
df = pq.read_table(
    "/path/to/.cache/ricequant/cn_indx_component"
).to_pandas()
df["date"] = pd.to_datetime(df["date"])
# 过滤沪深300事件快照
hs300 = df[df["index_id"] == "000300.XSHG"]
print(hs300.tail())
```

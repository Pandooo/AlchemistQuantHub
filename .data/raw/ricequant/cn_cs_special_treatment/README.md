---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: info_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: info_date
    biz_date: info_date
    symbol: secu_code
---

# cn_cs_special_treatment — A 股特殊处理信息

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_special_treatment_info()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录 A 股证券被实施特殊处理（ST、*ST、PT 等）及撤销的完整历史变更记录。适用于回测中剔除 ST 股票（需用历史数据而非快照）、ST 风险因子构建、退市风险研究、以及合规风控中的问题股过滤。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 落盘为快照 parquet（含完整历史）

## 数据概况

- **覆盖范围**: 1998-04 ~ 2026-05（含历史完整变更记录）
- **总行数**: 3,793
- **总大小**: 0.5 MB
- **分区**: 单文件快照（含历史）

## 目录结构

单文件快照，含全量历史变更记录，无分区：

```
cn_cs_special_treatment/
├── snapshot.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式） |
| change_date | datetime64[ns] | 特殊处理生效日期（实际执行变更的交易日） |
| info_date | datetime64[ns] | 信息披露日期（公告日，通常早于 change_date） |
| symbol | object | 变更后的证券简称（含 ST/*ST 前缀） |
| type | object | 特殊处理类型（见下方枚举说明） |
| description | object | 特殊处理原因说明（文本） |

### type 字段枚举值

| 取值 | 含义 | 出现次数 |
|------|------|----------|
| *ST | 被实施退市风险警示 | 951 |
| ST | 被实施特别处理 | 546 |
| 撤销*ST | 撤销退市风险警示 | 544 |
| 撤销ST | 撤销特别处理 | 454 |
| 撤消*ST并实行ST | 从退市风险警示降级为特别处理 | 453 |
| 从ST变为*ST | 从特别处理升级为退市风险警示 | 415 |
| 叠加ST | 在现有 ST 基础上叠加 | 142 |
| 退市整理期 | 进入退市整理交易期 | 139 |
| 叠加*ST | 在现有状态基础上叠加退市风险警示 | 64 |
| 撤销叠加*ST | 撤销叠加的退市风险警示 | 39 |
| PT | 被暂停上市（历史早期制度） | 21 |
| 撤销PT | 撤销暂停上市 | 16 |
| 高风险警示 | 高风险警示 | 2 |
| 撤销高风险警示 | 撤销高风险警示 | 2 |

## 主键

`(secu_code, change_date)` — 每只股票每次特殊处理变更唯一一行。同一股票可有多条记录，对应不同时间点的状态变更。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
- **变更记录而非快照**: 此数据集记录的是每次状态变更，不是日度状态快照。回测时判断某股票在某日是否为 ST，需对 `change_date` 进行时序过滤（取截止当日最新的 type 记录判断当前状态）
- **可配合 cn_cs_st 使用**: `.cache/ricequant/cn_cs_st/` 提供日度 ST 状态快照，适合直接用于回测过滤；本数据集更适合需要追溯变更原因和公告时间的研究场景
- **description 文本质量参差**: 早期历史记录（2000 年前后）description 较简短，部分为空

## 使用示例

```python
import pandas as pd

# 读取特殊处理历史
df = pd.read_parquet('.cache/ricequant/cn_cs_special_treatment/snapshot.parquet')

# 查看某只股票的特殊处理历史
stock_hist = df[df['secu_code'] == '000004.SZ'].sort_values('change_date')
print(stock_hist[['change_date', 'info_date', 'symbol', 'type', 'description']].to_string())

# 判断某日某股票是否处于 ST 状态（时序过滤）
def is_st_on_date(df, secu_code, query_date):
    hist = df[
        (df['secu_code'] == secu_code) &
        (df['change_date'] <= query_date)
    ].sort_values('change_date')
    if hist.empty:
        return False
    latest_type = hist.iloc[-1]['type']
    # 若最近一条是"撤销"类型，则当前不是ST
    return not latest_type.startswith('撤销')

# 统计每年新增 *ST 股票数
st_new = df[df['type'] == '*ST'].copy()
st_new['year'] = st_new['change_date'].dt.year
print(st_new.groupby('year').size())
```

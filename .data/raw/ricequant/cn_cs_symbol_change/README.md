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

# cn_cs_symbol_change — A 股证券简称变更历史

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_symbol_change_info()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录 A 股所有证券历史上的简称（名称）变更记录，从上市首日简称至最新简称的完整变更链。适用于按历史简称检索股票（如追溯"深发展A"对应现在的"平安银行"）、简称事件驱动研究（ST 摘帽后改名效应）、以及数据拼接时的股票身份核验。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 落盘为快照 parquet（含完整历史）

## 数据概况

- **覆盖范围**: 1990-12 ~ 2026-05（含沪深两市上市以来完整记录）
- **覆盖股票数量**: 5,526 只（含已退市股票）
- **总行数**: 13,572
- **总大小**: 0.3 MB
- **分区**: 单文件快照（含历史）

## 目录结构

单文件快照，含全量历史变更记录，无分区：

```
cn_cs_symbol_change/
├── snapshot.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式，代码本身不随简称变更而变化） |
| change_date | datetime64[ns] | 简称变更生效日期（实际使用新简称的首个交易日） |
| info_date | datetime64[ns] | 信息披露日期（公告日，通常早于或等于 change_date） |
| symbol | object | 变更后的证券简称（中文名称，含 ST/*ST 前缀等） |

## 主键

`(secu_code, change_date)` — 每只股票每次简称变更唯一一行。同一股票可有多条记录，对应不同时间点的简称变更。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
- **变更记录而非快照**: 记录的是每次变更事件，若需获取某特定日期的证券简称，需对 `change_date <= query_date` 过滤后取最新一条
- **不含代码变更**: 仅记录简称（symbol）变更，股票代码（secu_code）本身的变更（如 B 股转 A 股）不在此数据集
- **历史早期记录**: 1990 年代早期记录的 info_date 部分与 change_date 相同（公告日信息不全），以 change_date 为准
- **覆盖已退市股票**: 数据集包含已退市股票的历史简称，共 5,526 只（超出当前在市股票数量）

## 使用示例

```python
import pandas as pd

# 读取简称变更历史
df = pd.read_parquet('.cache/ricequant/cn_cs_symbol_change/snapshot.parquet')

# 查询某只股票的历史简称列表
stock_hist = df[df['secu_code'] == '000001.SZ'].sort_values('change_date')
print(stock_hist[['change_date', 'symbol']].to_string())
# 输出: 深发展A → S深发展A → 深发展A → 平安银行

# 获取某日期某股票的有效简称
def get_symbol_on_date(df, secu_code, query_date):
    hist = df[
        (df['secu_code'] == secu_code) &
        (df['change_date'] <= pd.Timestamp(query_date))
    ].sort_values('change_date')
    return hist.iloc[-1]['symbol'] if not hist.empty else None

print(get_symbol_on_date(df, '000001.SZ', '2010-01-01'))  # 深发展A

# 统计各年简称变更次数（含 ST 相关改名）
df['year'] = df['change_date'].dt.year
yearly = df.groupby('year').size()
print(yearly.tail(10))

# 筛选涉及 ST 的简称变更（可配合 cn_cs_special_treatment 使用）
st_changes = df[df['symbol'].str.contains('ST', na=False)]
print(f'含 ST 的简称变更记录: {len(st_changes)} 条')
```

---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_cs_industry_change — A 股行业分类变更历史

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_industry_change()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod#行业分类变更
- **接入方式**: `skills/ricequant/` skill 自动取数 → 全量 snapshot 落盘 parquet
- **用途**: 记录 A 股上市公司的行业分类历史变更记录（区间形式），适用于历史截面构建时使用"当时有效"的行业分类（Point-in-Time 行业归属），避免行业回看偏差。

## 目录结构

全量快照，单文件存储：

```
cn_cs_industry_change/
├── snapshot.parquet
└── README.md
```

- **总行数**: 11,819
- **标的数量**: ~5,508 只（含退市股票）
- **分区方式**: 不分区，全量 snapshot（行业变更为低频事件，全量可单文件管理）

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式） |
| start_date | datetime64[ns] | 本条行业分类的生效起始日 |
| cancel_date | datetime64[ns] | 本条行业分类的失效日（即下一条的起始日）；`2200-12-31` 表示当前仍在使用 |
| industry | object | 行业名称（中文，如 `银行`、`房地产`、`计算机`） |

## 主键

`(secu_code, start_date)` — 每家公司每次行业变更记录唯一一行。

> 查询某日有效行业：`start_date <= target_date < cancel_date`（注意 cancel_date = 2200-12-31 代表现任行业）。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是行业变更区间记录。转历史行业 matrix 时必须按 start_date <= T < cancel_date 还原 PIT 状态；禁止只保留变更起点后让消费端 ffill。
- **行业标准未标注**: 本数据集字段未注明使用申万/中信/其他标准，行业名与申万行业一级（SWS）基本吻合，但不保证完全一致；精确的申万/中信历史分类应优先使用已重建的聚源历史行业 matrix；本数据集可作为米筐历史变更候选源单独审计后再建 matrix
- **早期数据可能不完整**: 部分 2000 年前上市的老股票，早期行业变更历史可能存在缺失
- **快照时效**: snapshot.parquet 为拉取时刻的全量快照，需定期刷新以获取最新变更（建议季度更新）
- **cancel_date 哨兵值**: `2200-12-31` 为米筐约定的"永远有效"哨兵日期，过滤当前有效记录时可用 `cancel_date >= pd.Timestamp.today()` 代替

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/ricequant/cn_cs_industry_change/snapshot.parquet')

# 查询某日有效行业分类（Point-in-Time）
target_date = pd.Timestamp('2023-06-30')
pit = df[(df['start_date'] <= target_date) & (df['cancel_date'] > target_date)]
print(pit[['secu_code', 'industry']].head(10))

# 查询当前有效的行业分类
current = df[df['cancel_date'] > pd.Timestamp.today()]
print(current['industry'].value_counts().head(10))

# 找出历史上发生过行业迁移的公司
changed = df.groupby('secu_code').filter(lambda x: len(x) > 1)
print(f'发生过行业变更的公司数: {changed["secu_code"].nunique()}')
```

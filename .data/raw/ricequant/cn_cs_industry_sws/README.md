---
matrix_schema:
  form: PENDING
  raw_structure: no_local_parquet_snapshot_schema_documented
  matrix_conversion: blocked_until_raw_landed
  conversion_note: README 保留 API 与字段口径, 但当前本地无 snapshot.parquet; 待 raw 文件落地后按 OV 快照契约恢复 raw_to_matrix。
---

# cn_cs_industry_sws — A 股申万行业分类（当前快照）

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `no_local_parquet_snapshot_schema_documented`
- 转换状态: `blocked_until_raw_landed`
- 说明: README 保留 API 与字段口径, 但当前本地无 `snapshot.parquet`; 待 raw 文件落地后按 `OV` 快照契约恢复 raw_to_matrix。

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.shenwan_instrument_industry()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod#申万行业分类
- **接入方式**: `skills/ricequant/` skill 自动取数 → 全量 snapshot 落盘 parquet
- **用途**: 记录全市场 A 股当前有效的申万行业一级分类，适用于行业中性化处理、行业轮动策略、行业风险因子构建等场景。

## 目录结构

全量快照，单文件存储：

```
cn_cs_industry_sws/
├── snapshot.parquet
└── README.md
```

- **总行数**: 4,578（每只股票一行）
- **标的数量**: 4,578 只（当前在市 A 股）
- **行业数量**: 31 个申万一级行业
- **分区方式**: 不分区，全量 snapshot

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式） |
| index_code | object | 申万行业指数代码（6 位数字，如 `480000` 对应银行） |
| index_name | object | 申万行业名称（中文，如 `银行`、`计算机`、`机械设备`） |

## 主键

`secu_code` — 每只股票唯一一行（当前时点最新分类）。

## 已知限制

- **仅一级行业**: 本数据集只包含申万行业一级分类（31 个），不含二级（134 个）和三级分类；如需二/三级，需另行调用米筐对应 API
- **非历史 Point-in-Time**: 本 snapshot 为拉取时刻的当前分类，不含历史变更记录；如需 PIT 行业，请使用 `cn_cs_industry_change` 数据集
- **快照时效**: snapshot.parquet 为拉取时刻全量快照，需定期刷新（建议季度更新，上市/退市/行业调整后刷新）
- **不含退市股票**: 只记录拉取时在市股票，已退市标的不在列
- **仅覆盖 A 股**: 不含 B 股、ETF、可转债等

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/ricequant/cn_cs_industry_sws/snapshot.parquet')

# 查看各行业股票数量分布
print(df['index_name'].value_counts())

# 获取某行业全部股票列表
bank_stocks = df[df['index_name'] == '银行']['secu_code'].tolist()
print(f'银行板块股票数: {len(bank_stocks)}')

# 与行情数据合并，按行业聚合
quote = pd.read_parquet('.cache/ricequant/cn_cs_quote_1d/2024.parquet')
quote_last = quote.groupby('secu_code')['close'].last().reset_index()
merged = quote_last.merge(df[['secu_code', 'index_name']], on='secu_code', how='left')
print(merged.groupby('index_name')['close'].mean().sort_values(ascending=False))
```

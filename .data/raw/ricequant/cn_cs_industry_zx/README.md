---
matrix_schema:
  form: PENDING
  raw_structure: no_local_parquet_snapshot_schema_documented
  matrix_conversion: blocked_until_raw_landed
  conversion_note: README 保留 API 与字段口径, 但当前本地无 snapshot.parquet; 待 raw 文件落地后按 OV 快照契约恢复 raw_to_matrix。
---

# cn_cs_industry_zx — A 股中信行业分类（当前快照）

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `no_local_parquet_snapshot_schema_documented`
- 转换状态: `blocked_until_raw_landed`
- 说明: README 保留 API 与字段口径, 但当前本地无 `snapshot.parquet`; 待 raw 文件落地后按 `OV` 快照契约恢复 raw_to_matrix。

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.zx_instrument_industry()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod#中信行业分类
- **接入方式**: `skills/ricequant/` skill 自动取数 → 全量 snapshot 落盘 parquet
- **用途**: 记录全市场 A 股当前有效的中信证券行业一级分类，适用于行业中性化处理、行业轮动策略、与卖方分析师覆盖对齐（中信体系）等场景。中信行业分类与申万体系并列，是机构量化中常用的两大标准之一。

## 目录结构

全量快照，单文件存储：

```
cn_cs_industry_zx/
├── snapshot.parquet
└── README.md
```

- **总行数**: 4,192（每只股票一行）
- **标的数量**: 4,192 只（当前在市 A 股）
- **行业数量**: 29 个中信一级行业
- **分区方式**: 不分区，全量 snapshot

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式） |
| first_industry_name | object | 中信行业一级名称（中文，如 `银行`、`医药`、`电力及公用事业`） |

## 主键

`secu_code` — 每只股票唯一一行（当前时点最新分类）。

## 中信 29 个一级行业

`交通运输、传媒、农林牧渔、医药、商贸零售、国防军工、基础化工、家电、建材、建筑、房地产、有色金属、机械、汽车、煤炭、电力及公用事业、电力设备、电子元器件、石油石化、纺织服装、综合、计算机、轻工制造、通信、钢铁、银行、非银行金融、食品饮料、餐饮旅游`

## 已知限制

- **仅一级行业**: 本数据集只包含中信行业一级分类（29 个），不含二级（106 个）分类；如需二级，需另行调用米筐对应 API
- **非历史 Point-in-Time**: 本 snapshot 为拉取时刻的当前分类，不含历史变更记录；如需 PIT 行业，请参考 `cn_cs_industry_change`（与申万体系）
- **快照时效**: snapshot.parquet 为拉取时刻全量快照，需定期刷新（建议季度更新）
- **覆盖范围较申万少**: 中信体系收录 4,192 只，略少于申万体系（4,578 只），可能部分新上市或小市值标的暂未纳入
- **仅覆盖 A 股**: 不含 B 股、ETF、可转债等
- **无行业代码字段**: 与申万分类（含 `index_code`）不同，中信分类仅提供行业名称，无标准数字代码

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/ricequant/cn_cs_industry_zx/snapshot.parquet')

# 查看各行业股票数量分布
print(df['first_industry_name'].value_counts())

# 获取某行业全部股票列表
pharma = df[df['first_industry_name'] == '医药']['secu_code'].tolist()
print(f'医药板块股票数: {len(pharma)}')

# 对比申万与中信分类差异（以平安银行为例）
sws = pd.read_parquet('.cache/ricequant/cn_cs_industry_sws/snapshot.parquet')
zx = pd.read_parquet('.cache/ricequant/cn_cs_industry_zx/snapshot.parquet')
merged = sws.merge(zx, on='secu_code', suffixes=('_sws', '_zx'))
# 找出两大体系行业归属不同的股票
diff = merged[merged['index_name'] != merged['first_industry_name']]
print(f'申万/中信一级行业归属不一致的股票数: {len(diff)}')
```

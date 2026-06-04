---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
    symbol: secu_code
---

# cn_cs_factor_valuation_1d — A股每日估值因子

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]] · [[raw/ricequant/cn_cs_factor/FIELD_INDEX|因子库字段全集]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_factor(order_book_ids, factor_list, start_date, end_date)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **因子库规模**: 米筐因子库包含 1800+ 因子，当前仅取 6 个核心估值因子
- **因子处理逻辑**: 因子有三种口径 — LF (最新报告)、LYR (年报)、TTM (滚动 12 个月)

## 用途

为量化策略研究提供 A 股全市场日频估值因子数据，典型应用场景：

- **价值因子构建**: PE/PB/PS 等估值因子是多因子模型的基础输入
- **市值加权/分层**: 总市值和流通市值用于组合加权、大小盘分层、行业中性化
- **股息策略**: 股息率 TTM 用于高分红选股、红利因子合成
- **估值筛选**: 全市场估值分位数计算，辅助择时与风格轮动

## 动态因子补齐流程

米筐 `get_factor` 因子库的 live 全量字段名见 [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor FIELD_INDEX]]。本 raw 只是当前已落地的 curated subset；如果业务需要任何尚未出现在本 raw 的字段对应全量 matrix，必须先通过 `auto-data:ricequant` 在 raw 配置中补齐并落地该字段，再通过 matrix-build 转为 matrix，最后才能在因子/策略中消费。字段进入 `data/pipeline/sources/ricequant/config.yaml` 并完成 raw 落地后，会自动跟随 RiceQuant 增量更新机制持续维护。

## 数据概况

| 指标 | 值 |
|------|-----|
| 覆盖范围 | 2000-01-04 ~ 2026-05-25 |
| 标的数量 | 5,531 只 A 股 |
| 总行数 | 17,235,110 |
| 总大小 | 599.5 MB |
| 分区方式 | 按年 (`{year}.parquet`) |
| 文件数 | 27 个年度 parquet 文件 |
| 字段可用性 | 2000-2004 仅有 `market_cap` 历史；2005 起为完整 6 个估值因子 |

## 目录结构

```
cn_cs_factor_valuation_1d/
├── README.md
├── 2000.parquet
├── ...
└── 2026.parquet
```

## 字段定义

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| secu_code | object | order_book_id | 证券代码 (000001.SZ 格式，已从米筐 XSHE/XSHG 转换) |
| date | datetime64[ns] | date | 交易日期 |
| pe_ratio_ttm | float64 | pe_ratio_ttm | 市盈率 TTM (滚动 12 个月净利润)。亏损股为负值，全年亏损股 PE 无意义 |
| pb_ratio_lyr | float64 | pb_ratio_lyr | 市净率 LYR (基于最新年报净资产)。年报未出前使用上年数据 |
| ps_ratio_ttm | float64 | ps_ratio_ttm | 市销率 TTM (滚动 12 个月营业收入) |
| market_cap | float64 | market_cap | 总市值 (元)。总股本 x 收盘价 |
| a_share_market_val | float64 | a_share_market_val | A 股流通市值 (元)。仅 A 股流通股对应市值，不含 H 股/B 股 |
| dividend_yield_ttm | float64 | dividend_yield_ttm | 股息率 TTM (%)。滚动 12 个月现金分红 / 市值 |

## 主键

`(secu_code, date)`

## 已知限制

- 仅包含 6 个核心估值因子，米筐因子库有 1800+ 因子可按需扩展
- 2000-2004 为早期 `market_cap` 补齐段；为保持 raw 表 schema 一致，其他估值字段列已保留但为空
- 当日 RQData 估值因子未就绪且指标全空时，不推进 raw 水位；当前最新有效日为 2026-05-25
- 亏损股的 `pe_ratio_ttm` 为负值，全年亏损股 PE 无实际意义
- 新股上市首日可能无估值数据
- `pb_ratio_lyr` 基于最新年报净资产，年报发布前沿用上年数据，存在滞后

## 使用示例

```python
import pandas as pd

# 读取单年数据
df = pd.read_parquet('.cache/ricequant/cn_cs_factor_valuation_1d/2025.parquet')

# 取最新一天全市场 PE 分布
latest = df[df['date'] == df['date'].max()]
print(latest['pe_ratio_ttm'].describe())

# 多年合并读取
import glob
files = glob.glob('.cache/ricequant/cn_cs_factor_valuation_1d/*.parquet')
df_all = pd.concat([pd.read_parquet(f) for f in sorted(files)])

# 按市值分组统计平均 PB
df_all['cap_group'] = pd.qcut(df_all['market_cap'], 5, labels=['S1','S2','S3','S4','S5'])
print(df_all.groupby('cap_group')['pb_ratio_lyr'].mean())
```

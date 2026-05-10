# cn_eq_fut_member_rank — 股指期货席位持仓排名 (管线)

## 概述

从聚源 `Fut_MemberRankByContract` (tid=959) 搬运股指期货会员 (期货公司) 日频持仓排名, 仅 CFFEX 前 20 席, 仅持买/持卖两种指标。

- **缓存路径**: `.cache/gild/cn_eq_fut_member_rank/{year}.parquet`
- **主键**: `(contract_code, trade_date, member_name, indicator_code)`
- **分区**: 按年
- **数据起点**: 2010-04-16 (IF 上市)

## 搬运流程

```bash
# 远程 (聚源环境)
python3 gild_export.py --only eq_fut_member_rank --year-start 2010

# 本地导入
.venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/

# 状态 / SQL 查看 / 校验
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_member_rank.cli status
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_member_rank.cli sql --year 2024
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_member_rank.cli validate
```

## 过滤条件 (Oracle 端)

```sql
WHERE r.ExchangeCode = 20           -- CFFEX
  AND r.IndicatorCode IN (3, 4)     -- 3=持买仓量, 4=持卖仓量 (不含 1=成交量)
  AND r.ReportPeriod = 5            -- 日频
  AND r.RankNumber <= 20            -- 前 20 席
```

## IndicatorCode 常量 (CT_SystemConst LB=1580)

| code | 含义 |
|------|------|
| 1 | 成交量统计 (本管线不拉) |
| 3 | 持买仓量统计 |
| 4 | 持卖仓量统计 |

## 衍生聚合 (Python 层计算, 因子使用)

```python
# 多空 top20 聚合 (按合约/按品种)
long_top20  = df[df.indicator_code == 3].groupby(['trade_date','contract_code'])['volume'].sum()
short_top20 = df[df.indicator_code == 4].groupby(['trade_date','contract_code'])['volume'].sum()

long_short_ratio = long_top20 / short_top20   # multidim_timing dim5 因子
```

## 用途 (multidim_timing dim5)

| 因子 | 公式 | 参数 |
|------|------|------|
| `long_short_ratio` | 多头 top20 / 空头 top20 (主力合约或品种聚合) | MA=5, zscore z_win=120, dir=+1 |
| `Long_top_20_sum` | 多头 top20 总量 | MA=20, trend shift_n=20, dir=+1 |

## 字段详情

见 `.cache/gild/cn_eq_fut_member_rank/README.md` (数据层字段表)

## 已知限制

- 仅前 20 名, 第 21 名起的会员持仓不在表中, 总量估算有截断偏差
- `member_name` 跨年可能因券商合并更名 (如 "海际大和" → "海际证券" → "国泰海际"), 严格口径应用 `member_code`
- `volume_change` 为同合约环比, 主力换月时需按合约粒度独立看
- IndicatorCode 不含 1 (成交量), 如需成交量排名需重建 SQL

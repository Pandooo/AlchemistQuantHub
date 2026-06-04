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

# cn_cs_factor_profitability_1d — A股经营因子 (日度)

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]] · [[raw/ricequant/cn_cs_factor/FIELD_INDEX|因子库字段全集]]
> 下游: [[matrix/catalog|matrix catalog]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_factor(codes, factors, start_date, end_date)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/factor-api
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet
- **字段审计**: 2026-06-02 通过 `rqdatac.get_all_factor_names()` 与 live `get_factor` 样本校验；旧字段 `inc_net_profit_ttm`、`inc_total_revenue_annual`、`inc_net_profit_annual` 已确认失效并替换

## 用途

A 股全市场日度经营盈利因子数据，由米筐基于 PIT 财务数据预计算的标准化因子。涵盖 ROE、ROA、净利润率、毛利率、营收增速、净利润增速等核心盈利质量指标。适用于多因子模型中的盈利因子模块构建，免去自行滚动计算 TTM 和同比的工程量。

## 动态因子补齐流程

米筐 `get_factor` 因子库的 live 全量字段名见 [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor FIELD_INDEX]]。本 raw 只是当前已落地的 curated subset；如果业务需要任何尚未出现在本 raw 的字段对应全量 matrix，必须先通过 `auto-data:ricequant` 在 raw 配置中补齐并落地该字段，再通过 matrix-build 转为 matrix，最后才能在因子/策略中消费。字段进入 `data/pipeline/sources/ricequant/config.yaml` 并完成 raw 落地后，会自动跟随 RiceQuant 增量更新机制持续维护。

## 数据概况

- **覆盖范围**: 2000 ~ 2026
- **分区**: 按年 ({year}.parquet)，共 27 个文件
- **总行数**: 17,268,835
- **总大小**: 26.15 MB
- **主键**: `(secu_code, date)`

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_factor_profitability_1d/
├── 2000.parquet
├── 2001.parquet
├── ...
├── 2025.parquet
├── 2026.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 (000001.SZ 格式) |
| date | datetime64[ns] | 交易日期 |
| return_on_equity_ttm | float64 | 净资产收益率 TTM，即过去 12 个月累计净利润 / 期末净资产 (%) |
| return_on_asset_net_profit_ttm | float64 | 总资产净利率 TTM，即过去 12 个月净利润 / 平均总资产 (%) |
| net_profit_margin_ttm | float64 | 销售净利率 TTM，即过去 12 个月净利润 / 营业总收入 (%) |
| gross_profit_margin_ttm | float64 | 销售毛利率 TTM，即过去 12 个月毛利润 / 营业总收入 (%) |
| inc_revenue_ttm | float64 | 营业收入 TTM 同比增速，即近 12 个月收入较上一年同期变化率 (%) |
| net_profit_growth_ratio_ttm | float64 | 净利润 TTM 同比增速，即近 12 个月净利润较上一年同期变化率 (%) |
| operating_revenue_growth_ratio_lyr | float64 | 营业收入 LYR 同比增速，以最近年报口径为基准 (%) |
| net_profit_growth_ratio_lyr | float64 | 净利润 LYR 同比增速，以最近年报口径为基准 (%) |

## 主键

`(secu_code, date)` — 每只股票每个交易日唯一一行。

## 已知限制

- **因子值基于 PIT 财务数据计算**: 米筐在每个交易日使用截至当日已公告的最新财报滚动计算，已内置 PIT 逻辑，可直接使用
- **季报更新频率**: 因子值在财报披露日发生跳变，非披露日保持不变，序列非连续
- **空值**: 上市不足 12 个月的次新股、金融类股票的部分指标可能为 NaN
- **TTM 与 LYR 差异**: TTM 字段滚动更新，LYR 字段以最近年报口径为基准，数值可能不一致
- **失效字段**: `inc_net_profit_ttm`、`inc_total_revenue_annual`、`inc_net_profit_annual` 不在 2026-06-02 米筐 live 因子名中，历史请求返回全空列，已从当前 raw 配置移除

## 使用示例

```python
import pandas as pd

# 运维检查: 读取经营因子 raw 年度分区
df = pd.read_parquet('.data/raw/ricequant/cn_cs_factor_profitability_1d/2024.parquet')

# 截面因子分析：取某日所有股票的 ROE_TTM
snapshot = df[df['date'] == '2024-06-28'].copy()
snapshot = snapshot.dropna(subset=['return_on_equity_ttm'])

# 按 ROE_TTM 分十组
snapshot['roe_decile'] = pd.qcut(
    snapshot['return_on_equity_ttm'], q=10, labels=False
)

# 多因子合成：盈利质量综合打分 (等权)
factor_cols = ['return_on_equity_ttm', 'gross_profit_margin_ttm',
               'net_profit_growth_ratio_ttm', 'net_profit_margin_ttm']
for col in factor_cols:
    snapshot[f'{col}_rank'] = snapshot[col].rank(pct=True)
snapshot['quality_score'] = snapshot[[f'{c}_rank' for c in factor_cols]].mean(axis=1)

print(snapshot.nlargest(10, 'quality_score')[
    ['secu_code', 'return_on_equity_ttm', 'gross_profit_margin_ttm', 'quality_score']
])
```

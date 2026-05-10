# 本地数据结构命名约定

> iFinD 数据源遵循统一命名约定，确保跨数据源一致性。

## 一级目录（强制）

格式: `{地区}_{大类}_{具体资产}_{数据类型}_{可选周期}`

| 字段 | 可选值 | 说明 |
|------|--------|------|
| 地区 | `cn`, `hk`, `us`, `global` | 数据覆盖地区 |
| 大类资产 | `eq`(股票), `cm`(商品), `fi`(固收), `fx`(外汇), `macro`(宏观), `fund`(基金), `opt`(期权) | 资产大类简写 |
| 具体资产 | `stock`, `index`, `etf`, `contract`, `bond`, `rate`, `exchange` 等 | 具体资产类型 |
| 数据类型 | `basicinfo`, `mktinfo`, `fininfo`, `dividinfo`, `valinfo`, `moneyflow`, `members`, `structure`, `factors` 等 | 数据内容分类 |
| 可选周期 | `1min`, `5min`, `15min`, `30min`, `60min`, `1d`, `1w`, `1m`, `tick` | 行情数据频率 |

**已有示例**:
- `cn_eq_index_basicinfo` — 指数基础信息
- `cn_eq_index_market_1d` — 指数日线行情
- `cn_eq_index_members` — 指数成分
- `cn_eq_index_structure` — 行业分类结构

## 二级目录（可选）

用于区分数据源内的硬分类：
- 指数: `basic_index/`, `sw_industry/`, `ci_industry/`
- 期货: 按交易所 `shfe/`, `dce/`, `czce/` 等
- 股票: 按市场 `sh/`, `sz/` 等

**必须 ASK**: 如果数据存在多个自然分类，必须向用户展示分类方案并确认。

## 三级目录（可选）

按资产代码或日期分区存储：
- 时序型大数据: `{资产代码}/{年份}.parquet`（推荐）
- 时序型小数据: `{年份}.parquet`
- 快照型: 直接 `{类型名}.parquet`

**决策依据**: 数据体量。单指数/单股票多年数据按年切分；品种列表等小数据无需分区。

## iFinD 存储路径

iFinD 数据统一存储在 `.data/raw/ifind/` 下，防止与 gild / ricequant 数据源混淆：

```
.data/raw/
├── ifind/                           # iFinD 数据 (行情/基础/高频/经济)
│   ├── cn_eq_stock_mktinfo_1d/
│   └── cn_eq_stock_valinfo/
├── gild/                            # 聚源 JYDB 数据 (仅非高频: 基本面/财务全字段/持仓/宏观)
│   ├── cn_eq_stock_fininfo/
│   └── cn_fund_portfolio/
├── ricequant/                       # 米筐 RQData 数据 (全品类)
│   └── cn_trading_calendar/
└── internal/                        # 内部计算
    └── cn_eq_barra_cne6/
```

> **数据源互补**: ifind 覆盖行情类高频数据；gild 覆盖非高频数据（财务报表全字段 239/175/182 列、基金重仓股、指数成分进出记录、CPI/PPI、国债收益率等）；ricequant 覆盖全品类基础数据。同名数据集跨源可交叉校验。

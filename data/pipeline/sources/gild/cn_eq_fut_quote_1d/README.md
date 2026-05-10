# cn_eq_fut_quote_1d — 股指期货日行情 (管线)

## 概述

从聚源 `Fut_TradingQuote` (tid=957) + `Fut_ContractMain` + `SecuMain` JOIN 搬运股指期货日行情, 覆盖 CFFEX 的 IF/IH/IC/IM 四品种全合约。

- **缓存路径**: `.cache/gild/cn_eq_fut_quote_1d/{year}.parquet`
- **主键**: `(contract_code, trade_date)`
- **分区**: 按年
- **数据起点**: 2010-04-16 (IF 上市)

## 搬运流程

```bash
# 远程 (聚源环境)
python3 gild_export.py --only eq_fut_quote_1d --year-start 2010

# 本地导入
.venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/

# 状态 / SQL 查看 / 校验
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_quote_1d.cli status
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_quote_1d.cli sql --year 2024
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_quote_1d.cli validate
```

## 过滤条件 (Oracle 端)

```sql
WHERE q.ExchangeCode = 20                           -- CFFEX
  AND q.OptionCode IN (46, 3145, 4978, 39144)       -- 上证50 / 沪深300 / 中证500 / 中证1000
```

## 品种映射

| 合约前缀 | inner_code | 标的指数 | 上市日 |
|---------|-----------|---------|--------|
| IF | 3145 | 000300.SH 沪深300 | 2010-04-16 |
| IH | 46 | 000016.SH 上证50 | 2015-04-16 |
| IC | 4978 | 000905.SH 中证500 | 2015-04-16 |
| IM | 39144 | 000852.SH 中证1000 | 2022-07-22 |

## 衍生字段 (Structurer 层生成, 不在 Oracle SQL)

- `contract_root`: 从 `contract_code` 提取前缀 (IF/IH/IC/IM)
- `remaining_term`: `(last_trading_date - trade_date).days`

## 用途

- multidim_timing dim5 基差: `intercept_future` / `slope_future` (截面 OLS 基差率对剩余期限)
- multidim_timing dim5 持仓: 主力合约筛选 (`main_contract_mark=1`) 配合 `cn_eq_fut_member_rank`

## 字段详情

见 `.cache/gild/cn_eq_fut_quote_1d/README.md` (数据层字段表)

## 已知限制

- IF 2010-04+, IH/IC 2015-04+, IM 2022-07+; 早于上市日不会有行
- `basis` / `basis_annual_yield` 用聚源字段, 与 `(期货 close − 现货 close)` 自行计算可能有小差 (聚源可能用结算价或不同现货取值, 回测 SPEC 要求时需以 `cn_eq_index_quote` 现货 close 自算)
- `main_contract_mark` 定义以聚源为准 (当日持仓量最大合约)

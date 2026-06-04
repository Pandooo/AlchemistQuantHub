---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_fund_instrument — 场内基金合约汇总

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.all_instruments(type='FUND')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/generic-api
- **快照时间**: 2026-04-30

## 用途

场内基金 (交易所上市基金) 的合约汇总视图，覆盖 ETF、LOF、封闭式基金 (FUND) 和 REITs 四种子类型。适用于:

- 筛选特定类型的场内基金 (如全量 ETF 列表)
- 通过 order_book_id 后缀判断交易所归属 (XSHG/XSHE)
- 关联其他行情/净值数据集的代码映射

注意: 本表为精简汇总 (仅 7 列)，各子类型的详细信息请参见独立数据集 (cn_etf_instrument、cn_lof_instrument、cn_reits_instrument)。场外基金 (OTC Fund) 需额外安装 `rqdatac_fund` 扩展包，通过 `fund.all_instruments()` 获取。

## 数据概况

| 维度 | 值 |
|------|-----|
| 合约数量 | 2,744 只 |
| 类型分布 | ETF 1,682 / LOF 533 / FUND 447 / REITs 82 |
| 上市日期范围 | 1998-04-07 ~ 2026-05-08 |
| 数据形态 | 快照型 (全量截面) |

## 目录结构

```
cn_fund_instrument/
├── README.md              本文件
└── snapshot.parquet        全量合约快照 (2,744 行 × 7 列)
```

## 字段定义

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| order_book_id | string | order_book_id | 米筐合约代码 (如 510050.XSHG) |
| secu_code | string | — | 标准证券代码 (如 510050) |
| symbol | string | symbol | 基金简称 (如 "上证50ETF") |
| abbrev_symbol | string | abbrev_symbol | 拼音缩写简称 |
| type | string | type | 基金子类型: ETF / LOF / FUND / REITs |
| listed_date | string | listed_date | 上市日期 (YYYY-MM-DD) |
| de_listed_date | string | de_listed_date | 退市日期 (YYYY-MM-DD，在市为空) |

## 主键

`order_book_id` — 唯一标识一只场内基金合约。

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
1. **缺少 exchange 列** — 需通过 order_book_id 后缀判断交易所 (`.XSHG` = 上交所, `.XSHE` = 深交所)
2. **字段精简** — 仅 7 列，不含基金经理、管理人、跟踪指数等详细信息；需关联各子类型独立数据集补充
3. **FUND 子类型含义** — type='FUND' 中的 447 只为封闭式基金等不属于 ETF/LOF/REITs 的场内交易基金，非场外基金
4. **不含场外基金** — 场外基金需安装 `rqdatac_fund` 扩展包，通过独立 API 获取

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/ricequant/cn_fund_instrument/snapshot.parquet')

# 筛选全部 ETF
etf = df[df['type'] == 'ETF']

# 筛选上交所场内基金
sh_funds = df[df['order_book_id'].str.endswith('.XSHG')]

# 在市基金 (未退市)
active = df[df['de_listed_date'].isna()]
```

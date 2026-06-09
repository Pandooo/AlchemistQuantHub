---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_cs_instrument — A股合约基础信息（快照型）

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **API**: `rqdatac.all_instruments(type='CS')`
- **提供商**: 米筐 RQData
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/generic-api#rqdata-API-contract
- **接入方式**: Python SDK (`rqdatac`)，通过 `auto-data:ricequant` skill 落库
- **快照时间**: 2026-04-30
- **type='CS'**: Common Stock，A股普通股

## 用途

- **回测股票池构建**: 根据 `listed_date` / `de_listed_date` / `status` 筛选特定日期的可交易股票列表
- **板块分域回测**: 按 `board_type` 区分主板 / 创业板 / 科创板，构建分板块投资域
- **ST/退市过滤**: 通过 `special_type` 剔除 ST/PT 股票，避免非正常交易标的进入策略
- **行业分类映射**: 利用 `industry_code` / `industry_name` 做行业中性化或行业轮动
- **代码映射桥接**: `order_book_id`（米筐格式）↔ `secu_code`（标准格式）互转，对接不同数据源

## 数据概况

- **合约数量**: 5546 只
- **交易所**: 上交所 (XSHG) 2459, 深交所 (XSHE) 3087
- **状态**: Active 5200, Delisted 325, Unknown 21
- **板块**: MainBoard（主板）, GEM（创业板）, KSH（科创板）
- **上市日期范围**: 1990-12-01 ~ 2026-04-30

## 目录结构

```
cn_cs_instrument/
├── README.md              本文件
└── cn_cs_instrument.parquet   全量合约快照 (5546 行 × 23 列)
```

## 字段定义

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| order_book_id | string | order_book_id | 米筐代码 (000001.XSHE) |
| secu_code | string | — | 标准代码 (000001.SZ)，由 skill 转换生成 |
| symbol | string | symbol | 证券简称 |
| abbrev_symbol | string | abbrev_symbol | 拼音缩写简称 |
| exchange | string | exchange | 交易所 (XSHG / XSHE) |
| status | string | status | 状态 (Active / Delisted / Unknown) |
| type | string | type | 类型，固定为 CS |
| listed_date | string | listed_date | 上市日期 (YYYY-MM-DD) |
| de_listed_date | string | de_listed_date | 退市日期 (0000-00-00 = 在市) |
| board_type | string | board_type | 板块 (MainBoard / GEM / KSH) |
| industry_code | string | industry_code | 行业代码（申万一级） |
| industry_name | string | industry_name | 行业名称 |
| sector_code | string | sector_code | 板块代码 |
| sector_code_name | string | sector_code_name | 板块名称 |
| special_type | string | special_type | 特殊类型 (Normal / ST / PT) |
| issue_price | float64 | issue_price | 发行价格 |
| round_lot | float64 | round_lot | 最小交易单位（手） |
| market_tplus | int64 | market_tplus | T+N 交易制度 |
| trading_hours | string | trading_hours | 交易时段 |
| trading_code | string | trading_code | 交易代码 |
| office_address | string | office_address | 办公地址 |
| province | string | province | 注册省份 |
| purchasedate | string | purchasedate | 新股申购日 |

## 主键

`secu_code`

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
1. **快照型，无历史追溯**: 数据为调用时刻的最新状态，无法获取历史某日的合约信息（如更名记录、行业变更历史）。如需特定日期的合约列表，需调用 `all_instruments(type='CS', date='YYYY-MM-DD')` 重新拉取。
2. **不含北交所**: 仅覆盖沪市 (XSHG) 和深市 (XSHE)，北交所 (BJSE) 股票不在本数据集中。
3. **de_listed_date 特殊值**: 在市股票的 `de_listed_date` 为 `0000-00-00` 而非 null，使用时需特殊处理（不能直接 `pd.to_datetime`）。
4. **行业分类时点性**: `industry_code` / `industry_name` 反映最新申万分类，历史行业归属变更不可追溯。
5. **special_type 无历史**: 无法回溯某只股票何时被 ST / 摘帽，仅反映当前状态。

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/ricequant/cn_cs_instrument/cn_cs_instrument.parquet')

# 当前在市股票
active = df[df['status'] == 'Active']

# 剔除 ST/PT
normal = active[active['special_type'] == 'Normal']

# 按板块筛选科创板
ksh = df[df['board_type'] == 'KSH']

# 退市日期处理
df['de_listed_date'] = df['de_listed_date'].replace('0000-00-00', pd.NaT)
df['de_listed_date'] = pd.to_datetime(df['de_listed_date'])

# 米筐代码 → 标准代码 映射
code_map = df.set_index('order_book_id')['secu_code'].to_dict()
```

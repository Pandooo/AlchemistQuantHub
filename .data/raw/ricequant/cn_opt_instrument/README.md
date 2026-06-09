---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_opt_instrument — 中国市场期权合约基础信息（全品种历史快照）

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.all_instruments(type='Option')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/options-mod
- **快照时间**: 2026-04-30

## 用途

- 构建期权策略回测时的合约宇宙（按标的/交易所/行权方式/到期日筛选）
- 期权定价模型中获取行权价、合约乘数、到期日等合约参数
- 波动率曲面构建：按 strike_price + maturity_date 构造期限-行权价网格
- 期现联动研究：通过 underlying_order_book_id 关联标的现货/期货行情
- 市场微观结构分析：上市/退市节奏、合约数量演变趋势
- 期权品种覆盖度盘点：判断某标的在某时间段是否有对应期权合约

## 数据概况

- **合约数量**: 208,366 只（含大量已到期合约，活跃合约需通过 de_listed_date 过滤）
- **上市日期范围**: 2015-02-09（50ETF 期权首批上市）~ 2026-04-30

### 交易所分布

| 交易所 | 代码 | 合约数 | 品种说明 |
|--------|------|--------|----------|
| 大连商品交易所 | DCE | 62,746 | 商品期权（豆粕、铁矿石等） |
| 上海期货交易所 | SHFE | 49,860 | 商品期权（铜、铝、锌等） |
| 郑州商品交易所 | CZCE | 48,448 | 商品期权（白糖、棉花等） |
| 广州期货交易所 | GFEX | 13,704 | 商品期权（工业硅、碳酸锂等） |
| 上海证券交易所 | XSHG | 11,528 | ETF 期权（50ETF、300ETF 等），欧式行权 |
| 中国金融期货交易所 | CFFEX | 9,578 | 股指期权（沪深300、中证1000），欧式行权 |
| 深圳证券交易所 | XSHE | 7,486 | ETF 期权（300ETF、创业板ETF 等），欧式行权 |
| 上海国际能源交易中心 | INE | 5,016 | 商品期权（原油等） |

### 期权类型分布

- **C (Call)**: 看涨期权 — 持有人有权在约定价格买入标的
- **P (Put)**: 看跌期权 — 持有人有权在约定价格卖出标的

### 行权方式分布

- **European (欧式)**: 仅到期日可行权。ETF 期权、股指期权采用此方式
- **American (美式)**: 到期日前任意时间可行权。商品期权以此为主

## 目录结构

```
cn_opt_instrument/
├── README.md              本文件
└── instruments.parquet    合约基础信息（208,366 行 x 19 列）
```

## 字段定义

字段名即米筐 `all_instruments(type='Option')` 返回的原始名，`secu_code` 由 `order_book_id` 转换派生。

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| order_book_id | string | 同名 | 米筐合约代码（主键） |
| secu_code | string | (派生) | 标准证券代码 |
| symbol | string | 同名 | 合约简称（中文） |
| underlying_symbol | string | 同名 | 标的品种代码（如 510050, IF） |
| underlying_order_book_id | string | 同名 | 标的米筐代码（可关联标的行情） |
| exchange | string | 同名 | 交易所代码 |
| type | string | 同名 | 固定为 `Option` |
| option_type | string | 同名 | `C`=看涨(Call), `P`=看跌(Put) |
| exercise_type | string | 同名 | `European`=欧式, `American`=美式 |
| strike_price | float64 | 同名 | 行权价格 |
| contract_multiplier | float64 | 同名 | 合约乘数 |
| listed_date | string | 同名 | 上市日期 |
| de_listed_date | string | 同名 | 退市日期（过滤已到期合约） |
| maturity_date | string | 同名 | 到期日（最后行权日） |
| product_name | string | 同名 | 产品名称 |
| round_lot | float64 | 同名 | 最小交易单位（手） |
| market_tplus | float64 | 同名 | T+N 交易制度 |
| trading_hours | string | 同名 | 交易时段描述 |
| trading_code | string | 同名 | 交易代码（格式因交易所而异） |

## 主键

`order_book_id`

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
1. **快照型数据，无历史变更**: 仅反映拉取时刻的全量合约列表，不含合约条款的历史变更记录（如行权价调整）
2. **已到期合约占绝大多数**: 208,366 只合约中大部分已过 de_listed_date，研究时务必按日期过滤活跃合约
3. **合约代码格式不统一**: 各交易所的 order_book_id / trading_code 编码规则不同，跨交易所对比时需注意
4. **缺少希腊字母与行情数据**: 仅含合约基础属性，不含 Delta/Gamma/Vega/隐含波动率等衍生指标，需结合行情数据另行计算
5. **缺少保证金与手续费信息**: 合约乘数和最小交易单位可得，但保证金比例和手续费率需另行获取
6. **maturity_date 与 de_listed_date 可能不同**: 期权最后交易日和到期日可能存在差异，使用时注意区分

## 使用示例

```python
import pandas as pd

# 读取全量合约
df = pd.read_parquet('.cache/ricequant/cn_opt_instrument/instruments.parquet')

# 筛选当前活跃合约（未到期）
active = df[df['de_listed_date'] >= '2026-04-30']

# 筛选 50ETF 看涨期权
etf50_call = df[
    (df['underlying_symbol'] == '510050') &
    (df['option_type'] == 'C')
]

# 按交易所统计合约数量
print(df['exchange'].value_counts())

# 筛选欧式期权（ETF + 股指）
european = df[df['exercise_type'] == 'European']

# 构建某标的的行权价-到期日网格
target = df[df['underlying_symbol'] == '510050']
grid = target.pivot_table(index='strike_price', columns='maturity_date', values='order_book_id', aggfunc='count')
```

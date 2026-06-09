---
matrix_schema:
  ann_date_col: change_date
  biz_date_col: change_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: change_date
    biz_date: change_date
    symbol: secu_code
    value: shares_change
  value_col: shares_change
  state_semantics: insider_share_change_event
---

# cn_cs_leader_shares — A股高管持股变动

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源（API）

```python
rqdatac.get_leader_shares_change(codes, start_date, end_date)
```

参数说明：
- `codes`：股票代码列表，如 `["000001.XSHE", "600000.XSHG"]`
- `start_date`：变动日期起始，如 `"2020-01-01"`
- `end_date`：变动日期截止，如 `"2024-12-31"`

## 用途

- 构建"内部人交易"因子：高管净增持信号通常与正向预期相关
- 监测高管减持压力，辅助判断股价下行风险
- 结合锁定期、窗口期规则，过滤非主动交易噪声
- 事件驱动策略：大额增持/减持公告的短期价格反应研究

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_leader_shares/
├── 2005.parquet
├── 2006.parquet
├── ...
└── 2026.parquet
```

共 22 个文件，总计约 3.7 MB。

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 证券代码（米筐格式） |
| date | datetime64 | 变动日期 |
| leader_name | object | 高管姓名 |
| position | object | 职务（董事长、总经理、CFO 等） |
| shares_change | float64 | 变动股数（股）；正数为买入，负数为卖出 |
| current_shares | float64 | 变动后持股数（股） |
| ratio_change | float64 | 变动比例（相对总股本） |
| price_change | float64 | 成交均价（元/股） |
| change_reason | object | 变动原因（如"二级市场买入"、"股权激励归属"） |
| rice_create_tm | datetime64 | 米筐数据入库时间戳 |

## 主键

`(secu_code, date, leader_name)`

## 已知限制

- 22 个 parquet 文件按年份分片存储
- 同一高管同一天多笔交易时，主键可能存在重复，建议以 `(secu_code, date, leader_name, shares_change)` 作为实际去重键
- `change_reason` 包含股权激励归属、继承等非主动交易类别，构建因子时需过滤
- `ratio_change` 相对总股本计算，若需相对流通股比例需自行换算
- 披露存在滞后（通常 T+2 至 T+5 个工作日内公告），回测时注意使用公告日而非变动日

## 使用示例

```python
import rqdatac
rqdatac.init()

df = rqdatac.get_leader_shares_change(
    codes=["000001.XSHE", "600000.XSHG"],
    start_date="2022-01-01",
    end_date="2024-12-31"
)
# 只保留主动二级市场交易，排除股权激励归属
active = df[df["change_reason"].str.contains("二级市场", na=False)]
# 按季度统计净增持股数
quarterly_net = (
    active.assign(q=active["date"].dt.to_period("Q"))
    .groupby(["secu_code", "q"])["shares_change"]
    .sum()
    .rename("net_shares_change")
)
print(quarterly_net)
```

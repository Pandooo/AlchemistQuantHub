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

# cn_cs_buy_back — A股股份回购

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_buy_back(codes, start_date, end_date)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod

## 用途
记录A股上市公司股份回购计划及执行情况，包括回购目的、价格区间、数量区间、回购进度等，可用于分析回购事件对股价的影响及管理层对公司价值的判断信号。

## 数据概况
- **覆盖范围**: 全A股，22个年份文件
- **分区**: 按年 ({year}.parquet)
- **主键**: `(secu_code, date, procedure)`

## 目录结构
```
cn_cs_buy_back/
├── README.md
├── 200x.parquet
├── ...
└── 2026.parquet
```

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（米筐格式，如 "000001.XSHE"） |
| date | datetime64 | 公告日期 |
| seller | object | 卖出方（出售方股东名称） |
| procedure | object | 回购进程（预案/实施/完成/注销等阶段） |
| share_type | object | 回购股票类型（A股/B股等） |
| announcement_dt | datetime64 | 公告日期（与 date 可能存在细微差异） |
| buy_back_start_date | datetime64 | 回购开始日期 |
| buy_back_end_date | datetime64 | 回购截止日期 |
| write_off_date | datetime64 | 注销日期 |
| maturity_desc | object | 到期说明（文字描述） |
| buy_back_volume | float64 | 实际回购股数（股） |
| volume_ceiling | float64 | 计划回购股数上限（股） |
| volume_floor | float64 | 计划回购股数下限（股） |
| buy_back_value | float64 | 实际回购总金额（元） |
| buy_back_price | float64 | 实际回购均价（元/股） |
| price_ceiling | float64 | 回购价格上限（元/股） |
| price_floor | float64 | 回购价格下限（元/股） |
| currency | float64 | 货币代码（数值编码） |
| purpose | object | 回购目的（股权激励/注销减资/市值管理等） |
| buy_back_percent | float64 | 回购股份占总股本比例（%） |
| value_floor | float64 | 计划回购金额下限（元） |
| value_ceiling | float64 | 计划回购金额上限（元） |
| buy_back_mode | object | 回购方式（集中竞价/要约等） |
| rice_create_tm | datetime64 | 米筐数据入库时间 |

## 主键
`(secu_code, date, procedure)` — 同一回购计划在不同阶段（预案→实施→完成→注销）会分别产生记录。

## 已知限制
- `buy_back_volume`、`buy_back_value`、`buy_back_price` 在预案阶段通常为 NaN，仅在实施完成后填充
- `currency` 字段为数值编码，1 代表人民币

## 使用示例
```python
import rqdatac
import pandas as pd

rqdatac.init()

# 获取回购数据
df = rqdatac.get_buy_back(
    codes=["000001.XSHE", "600036.XSHG"],
    start_date="2019-01-01",
    end_date="2023-12-31"
)

# 读取本地缓存
df = pd.read_parquet(".cache/ricequant/cn_cs_buy_back/2023.parquet")
```

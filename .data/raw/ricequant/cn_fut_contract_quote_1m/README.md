---
matrix_schema:
  symbol_col: contract_code
  form: OV
  field_roles:
    symbol: contract_code
---

# cn_fut_contract_quote_1m — 期货合约1分钟行情

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **API**: `rqdatac.get_price(order_book_ids, frequency='1m', adjust_type='none')`
- **提供商**: 米筐 RQData
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/futures-mod
- **接入方式**: 米筐 API 批量拉取 → 按品种/年度落盘 parquet
- **迁移记录**: 2026-04-30 从 `.cache/tushare/cn_cm_contract_mktinfo_1min/` 迁入，列名对齐米筐原始字段名

## 用途

全品种期货合约（含股指/国债/商品）的1分钟 K 线行情。每根 K 线包含该分钟内所有合约的独立报价，适用于：
- 合约级分钟策略回测
- 主力连续合约合成 (见 `cn_fut_index_quote_1m`)
- 高频因子计算 (如 9am-RWPD、日内动量)
- 换月价差分析

## 数据概况

- **覆盖范围**: 2005 ~ 2025
- **品种数量**: 84 个 (6 大交易所全覆盖)
- **总文件数**: 958 个 parquet
- **总大小**: 12 GB
- **更新频率**: 手动批量拉取

## 目录结构

按品种代码.交易所 / 年度分区：

```
cn_fut_contract_quote_1m/
├── A.XDCE/            # 豆一 (大商所)
│   ├── 2005.parquet
│   └── ...2025.parquet
├── CU.XSGE/           # 铜 (上期所)
├── IF.CCFX/            # 沪深300股指期货 (中金所)
├── SC.XINE/            # 原油 (上能源)
└── ...                 # 共 84 品种
```

## 字段定义

字段名与米筐 `get_price` Bar 数据对齐 (https://www.ricequant.com/doc/rqdata/python/generic-api#bar-数据)。

**主键**: `(contract_code, dt)`

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| dt | datetime64 | (index) | 分钟时间戳，如 2024-01-02 09:01:00 |
| trading_date | string | trading_date | 交易日期。期货夜盘的 trading_date 为下一交易日 |
| contract_code | string | order_book_id | 合约代码，如 CU2401.XSGE |
| trade_code | string | — | 品种代码，如 CU.XSGE (非米筐标准字段，便于品种级聚合) |
| open | float | open | 开盘价 |
| high | float | high | 最高价 |
| low | float | low | 最低价 |
| close | float | close | 收盘价 |
| volume | float | volume | 成交量 |
| total_turnover | float | total_turnover | 成交额 (元) |
| avg | float | — | 均价 VWAP (非米筐标准字段) |
| open_interest | float | open_interest | 累计持仓量 |
| prev_close | float | prev_close | 昨收盘价 (交易所披露原始昨收，复权方法对该字段无效) |
| settlement | float | settlement | 结算价 (日线专属，分钟线中为当日结算价) |
| limit_up | float | limit_up | 涨停价 |
| limit_down | float | limit_down | 跌停价 |
| paused | float | — | 停牌标记 (0=正常，非米筐标准字段) |
| factor | float | — | 复权因子 (非米筐标准字段) |

## 品种覆盖 (84)

| 交易所 | 代码 | 品种 |
|--------|------|------|
| SHFE (上期所) | AG, AL, AU, BR, BU, CU, FU, HC, NI, PB, RB, RU, SN, SP, SS, WR | 贵金属/有色/黑色/能化 |
| DCE (大商所) | A, B, BB, C, CS, EB, EG, FB, I, J, JD, JM, L, LG, LH, M, P, PG, PP, RR, V, Y | 农产品/化工/黑色 |
| CZCE (郑商所) | AP, CF, CJ, CY, FG, GN, JR, LR, MA, OI, PF, PK, PM, PR, PX, RI, RM, RS, SA, SF, SH, SM, SR, TA, UR, WH, WT, ZC | 农产品/化工/建材 |
| CFFEX (中金所) | IC, IF, IH, IM, T, TF, TL, TS | 股指/国债 |
| INE (上能源) | BC, EC, LU, NR, SC | 原油/LPG/国际铜 |
| GFEX (广期所) | LC, PS, SI | 碳酸锂/烧碱/工业硅 |

## 已知限制

- 五档买卖盘数据仅上期所提供 (2020-05-12 起)，其余交易所只提供一档。本数据集不含五档
- 郑商所历史 tick 数据存在成交额异常 (累积量随时间递减)，分钟成交额出现负数时已置为 0
- 郑商所合约代码已统一补齐处理 (如 CF701 → CF1701)，以区分不同年份合约
- 部分郑商所品种因合约乘数变化，前后合约作为两种品种处理 (如强麦 WS→WH, 1305 分界)
- 日线由当日 tick 合成，不含盘后交易数据
- `settlement` 在分钟线中为该交易日的结算价 (非逐分钟变化)

## 使用示例

```python
import pandas as pd

cu = pd.read_parquet('.cache/ricequant/cn_fut_contract_quote_1m/CU.XSGE/2024.parquet')
main = cu[cu['contract_code'] == 'CU2401.XSGE'].sort_values('dt')
print(main[['dt', 'open', 'close', 'volume', 'total_turnover']].head())
```

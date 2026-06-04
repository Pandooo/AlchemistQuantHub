---
matrix_schema:
  ann_date_col: tradingday
  biz_date_col: tradingday
  symbol_col: thscode
  form: OTV
  field_roles:
    ann_date: tradingday
    biz_date: tradingday
    symbol: thscode
---

# hk_eq_index_quote_1d — 港股指数日频行情

> 导航: [[raw/ifind/README|← 同花顺]] · [[raw/ifind/FIELD_INDEX|字段索引]]

来源: iFinD THS_HQ (`/cmd_history_quotation`)
导出方式: ad-hoc 小量拉取（策略基准专用）
首次导入: 2026-04-22

## 数据说明

港股主要指数的日频行情数据。作为项目中港股策略业绩对标基准使用。

本目录**不走完整 pipeline**（数据量极小，额度消耗 < 1 万单元/指数），采用一次性拉取模式。每个指数一个 parquet 文件。

## 目录结构

```
hk_eq_index_quote_1d/
├── README.md
├── HSTECHT.parquet                  # 恒生科技全收益指数 (Hang Seng TECH Total Return Index)
└── 931722HKD210.parquet             # 国新港股通央企红利全收益指数 (中证指数公司发布, 港币计价)
```

## 已覆盖指数

| thscode | 中文名 | 英文名 | 类型 | 覆盖日期 | 行数 |
|---------|--------|--------|------|----------|------|
| HSTECHT.HK | 恒生科技R / 恒生科技全收益 | Hang Seng TECH Total Return Index | 股票指数（全收益版） | 2020-07-27 ~ 2026-04-22 | 1,410 |
| 931722HKD210.CSI | 国新港股通央企红利(全) | National HK Stock Connect Central SOEs Dividend (Total Return) HKD | 港股通指数（全收益版, 中证指数公司发布, 港币计价, 基日 2016-12-30 基点 1000） | 2016-12-30 ~ 2026-02-27 | 2,352 |

## 代码后缀约定

港股指数在 iFinD 后缀**视发布机构而异**:

**港交所/恒生指数公司发布的恒生系列**: 用 `.HK` 后缀
- `HSI.HK` = 恒生指数（价格版）
- `HSTECH.HK` = 恒生科技指数（价格版）
- `HSTECHT.HK` = 恒生科技指数（全收益/Total Return 版）
- `HSCI.HK` = 恒生综合指数（价格版）

**中证指数公司发布的国证港股通系列**: 用 `.CSI` 后缀
- `931722.CSI` = 国新港股通央企红利（价格版）
- `931722HKD210.CSI` = 国新港股通央企红利全收益港币 **← 本数据集**
- `.HK` / `.SH` / `.CNI` 后缀在该系列均返回 `-4210`

**通用规则**:
- 带 R/TR/I/IR 后缀（如 `HSTECHR.HK`, `HSCIR.HK`）在 iFinD 不可用（返回 `-4210`），全收益用 T 后缀（如 `HSTECHT`）
- 国证系列的 HKD 后缀编码方式: 4xx-人民币 / 5xx 不同币种 / `HKD210`/`HKD220` 标识港币全收益/净收益版

## 字段定义

主键: `(thscode, tradingday)`

| 列名 | iFinD 指标 | 类型 | 说明 |
|------|-----------|------|------|
| thscode | (代码) | string | 指数代码 |
| tradingday | (时间) | datetime64 | 交易日 |
| preClose | preClose | float64 | 前收盘价 |
| open | open | float64 | 开盘价 |
| high | high | float64 | 最高价 |
| low | low | float64 | 最低价 |
| close | close | float64 | 收盘价（全收益） |
| avgPrice | avgPrice | float64 | 均价 |
| change | change | float64 | 涨跌额 |
| changeRatio | changeRatio | float64 | 涨跌幅（%） |
| volume | volume | float64 | 成交量（可能为 NaN，指数非实物交易） |
| amount | amount | float64 | 成交额（可能为 NaN） |

## 选 HSTECHT.HK（全收益）而非 HSTECH.HK（价格版）的理由

原始研报【兴证金工】港股价值成长指数编制第3页图表3 明确使用"**恒生科技R**"作为基准，R 代表 Return（全收益），是**累积分红再投资**的版本。

实地验证（2026-04-22）:
- `HSTECH.HK` 2020-07-27 close = 6774.78 → 价格版
- `HSTECHT.HK` 2020-07-27 close = 7280.19 → 全收益版（含累计分红）

HSTECHT.HK 2020 年 (7-27~12-31) 涨幅 **24.48%**，精确匹配研报图表5 "恒生科技R 2020 年 24.48%"。

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/ifind/hk_eq_index_quote_1d/HSTECHT.parquet')
# 归一化到 1.0 (原文图表1/4 的展示方式)
df = df.sort_values('tradingday').reset_index(drop=True)
base_close = df.iloc[0]['close']  # 2020-07-27 起点
df['nav'] = df['close'] / base_close
```

## 已知限制

1. **volume / amount 可能为 NaN**: iFinD 对港股指数可能不返回成交量/成交额字段，字段保留但为空
2. **无行情异常检测**: 未做节假日、停盘等异常过滤（港股指数极少停盘）
3. **不走 pipeline**: 本数据集以 ad-hoc 方式维护，新增指数需重新运行拉取脚本（见下）
4. **非 pipeline 注册**: 未进入 `data_pipeline/registry.yaml`，因非循环更新对象

## 增量更新

重新运行拉取命令即可全量覆盖（1410 行 ≈ 109KB，无需增量）:

```python
from data_pipeline.clients.ths_client import create_ths_client
import pandas as pd

client = create_ths_client()
resp = client.ths_hq(
    codes='HSTECHT.HK',
    indicators='preClose,open,high,low,close,avgPrice,change,changeRatio,volume,amount',
    startdate='2020-07-27',
    enddate='今日',
    functionpara={'CPS':'1','Fill':'Blank'}
)
tbl0 = resp['tables'][0]
df = pd.DataFrame(tbl0['table'])
df['tradingday'] = pd.to_datetime(tbl0['time'])
df['thscode'] = tbl0['thscode']
df.to_parquet('.cache/ifind/hk_eq_index_quote_1d/HSTECHT.parquet', compression='snappy', index=False)
```

## 关联策略

- `research/factor/hk_value_growth` — 作为港股价值成长因子策略的基准 (HSTECHT.HK)
- `research/factor/hk_central_dividend` — 作为港股通央企红利增强策略的基准 (931722HKD210.CSI)

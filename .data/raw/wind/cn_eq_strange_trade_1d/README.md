---
matrix_schema:
  symbol_col: wind_code
  form: OV
  field_roles:
    symbol: wind_code
---

# cn_eq_strange_trade_1d — A 股异动股票上榜 (Wind)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]

## 数据来源

Wind `ASHARESTRANGETRADE` (A 股异动股票上榜, 含主板/创业板/科创板/北交所)
**接入方式**: 半自动搬运
- 远端 `scripts/wind_export.py --only strange_trade` 导出
- 邮件搬运 → `skills/wind/scripts/wind_import.py` 入库 → `cn_eq_strange_trade_1d_raw/all.parquet`
- 本地 `data_pipeline/sources/wind/cn_eq_strange_trade_1d/cli.py run --src <raw_path>` 执行 structurer 后处理 (日期转换、年度分区)

**用途**: 作为 gild `LC_7PercentChange` 的独立交叉校验源 (SPEC v2.0.3 §5.1 第 5b 行), 复现异动定义差异。

## 目录结构

```
cn_eq_strange_trade_1d/
├── README.md
├── FIELD_INDEX.md
├── known_limits.md
├── cn_eq_strange_trade_1d_raw/    # 直导入快照 (单文件)
│   └── all.parquet                # 2,007,184 行, 11 列
└── {year}.parquet                 # structurer 分区归档 (待生成, 按 s_strange_enddate 年度)
```

## 字段定义 (11 列)

| 字段 | 类型 | 说明 |
|------|------|------|
| `wind_code` | str | 证券代码 (Wind 格式) |
| `s_strange_bgdate` | date | 异动起始日 |
| `s_strange_enddate` | date | 异动截止日 (**分区键**) |
| `s_strange_range` | str | 异动区间长度 |
| `s_strange_volume` | float | 异动区间总成交量 (**万股**, 非手) |
| `s_strange_amount` | float | 异动区间总成交金额 (元) |
| `s_strange_tradername` | str | 营业部/交易员名称 |
| `s_strange_traderamount` | int | 涉及交易方数量 |
| `s_strange_buyamount` | float | 买方金额 |
| `s_strange_sellamount` | float | 卖方金额 |
| `s_variant_type` | str | 异动类型代码 (枚举待整理, 见 `known_limits.md`) |

## 主键

`(wind_code, s_strange_enddate, s_strange_tradername, s_variant_type)`

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
- `BGDATE`+`ENDDATE` 为**区间型事件** (多日异动区间), 非单日记录
- `s_strange_volume` 单位为**万股** (非手)，与其他 wind 数据集常用"股"口径不同
- `s_variant_type` 枚举值未整理, 见 `known_limits.md` 待补
- 当前 raw 已导入, **尚未执行 structurer 年度分区**，下游用 `cn_eq_strange_trade_1d_raw/all.parquet` 为准

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/wind/cn_eq_strange_trade_1d/cn_eq_strange_trade_1d_raw/all.parquet')

# 2024 年主板异动
df_2024 = df[df.s_strange_enddate.dt.year == 2024]
```

## 参考

- 交叉校验源: `.cache/gild/cn_eq_toplist_1d/` (LC_7PercentChange main + LC_STIBOpTradInfo stib 合并)
- SPEC: `research/.../SPEC.md` v2.0.3 §5.1 第 5b 行 (异动源交叉校验方法)

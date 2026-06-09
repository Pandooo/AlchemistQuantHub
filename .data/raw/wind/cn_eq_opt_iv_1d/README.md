---
matrix_schema:
  form: PENDING
  raw_structure: no_local_parquet_or_enum_unconfirmed
  matrix_conversion: blocked_until_contract_ready
  conversion_note: Wind 期权 IV 文档已建, 但当前本地无 parquet 且枚举口径未确认; 待数据落地和字段枚举确认后补 OOTV/OTTV
    契约。
---
# cn_eq_opt_iv_1d — Wind 中国期权隐含波动率

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `no_local_parquet_or_enum_unconfirmed`
- 转换状态: `blocked_until_contract_ready`
- 说明: Wind 期权 IV 文档已建, 但当前本地无 parquet 且枚举口径未确认; 待数据落地和字段枚举确认后补 OOTV/OTTV 契约。

## 数据来源

- **Oracle 表**: `WIND.COPTIONIMPLIEDVOLATILITY`
- **注释**: 中国期权隐含波动率
- **搬运工具**: `scripts/wind_export.py --only opt_iv_1d`
- **内网 export 命令**:
  ```bash
  python3 wind_export.py --only opt_iv_1d
  ```
- **本地 ingest 命令** (export 产物回到开发机后):
  ```bash
  .venv/bin/python3 -m data_pipeline.sources.wind.cn_eq_opt_iv_1d.cli run-all \
      --src-dir /path/to/wind_staging/cn_eq_opt_iv_1d/
  ```

## 字段说明

| 列名 | Oracle 源字段 | 类型 | 说明 |
|------|--------------|------|------|
| `trade_date` | TRADE_DT | `datetime64[ns]` | 交易日 (YYYYMMDD → datetime) |
| `contract_id` | CONTRACT_ID | `string` | 期权合约内部ID |
| `scode` | S_INFO_SCCODE | `string` | 标准合约代码 (如 `10000001.SH`) |
| `vol_type` | VOLATILITY_TYPE | `Int64` | 波动率类型 (枚举见下) |
| `term` | TERM | `string` | 期限字符串 (如 `'30D'`), 下游自行解析 |
| `iv` | W_ANAL_UNDERLYINGIMPLIEDVOL | `float64` | 隐含波动率 (4位小数, 单位见下) |
| `apply_model` | APPLY_MODEL | `string` | 定价模型 (枚举见下) |
| `source1` | SOURCE1 | `string` | 数据来源 (枚举见下) |

## 主键

```
(trade_date, contract_id, vol_type, term)
```

同一合约同一交易日可存在多行 (`VOLATILITY_TYPE × TERM` 组合)。

## 分区结构

```
.cache/wind/cn_eq_opt_iv_1d/
├── 2015.parquet   (2015-02-09 ~ 2015-12-31, 50ETF 期权上市首日起)
├── 2016.parquet
├── ...
├── 2025.parquet
├── 2026.parquet   (持续更新)
└── README.md      (本文件)
```

## 覆盖范围

- **起始**: 2015-02-09 (50ETF 期权 `510050.SH` 上市首日)
- **品种**: ETF 期权 (50ETF / 300ETF / 500ETF / 1000ETF) + 股指期权 (IO)
- **分区**: 按 TRADE_DT 年度 (by_year, year_range 方案)

## 枚举值 (待内网补完)

以下枚举值需在内网执行后补填。补填方法见 `structurer` CLI 输出：

```bash
# ingest 后在本地 parquet 查枚举:
.venv/bin/python3 -m data_pipeline.sources.wind.cn_eq_opt_iv_1d.cli recognize \
    .cache/wind/cn_eq_opt_iv_1d/2024.parquet
```

### VOLATILITY_TYPE 枚举

| 值 | 含义 | 确认状态 |
|----|------|---------|
| 待确认 | 待确认 | ❌ 内网 `SELECT DISTINCT VOLATILITY_TYPE FROM WIND.COPTIONIMPLIEDVOLATILITY ORDER BY 1` |

### TERM 枚举

| 值 | 含义 | 确认状态 |
|----|------|---------|
| 候选: '7D', '30D', '60D', '90D', '180D' | 期限天数 | ❌ 内网确认 |

### APPLY_MODEL 枚举

| 值 | 含义 | 确认状态 |
|----|------|---------|
| 候选: 'BlackScholes', 'Heston', 'SABR' | 定价模型 | ❌ 内网确认 |

### SOURCE1 枚举

| 值 | 含义 | 确认状态 |
|----|------|---------|
| 候选: 'Wind', 'Exchange' | 数据来源 | ❌ 内网确认 |

## iv 字段单位说明

**重要**: `W_ANAL_UNDERLYINGIMPLIEDVOL` 字段单位尚未内网确认：

- 若 `iv.mean() < 1.0` → 已是小数形式 (0.2534 = 25.34% IV)，下游直接使用
- 若 `iv.mean() > 1.0` → 百分比形式 (25.34 = 25.34% IV)，下游消费需 `÷100`

`structurer` 不自动转换，保留原始数值，以便下游灵活处理。

## JOIN 样例 — 与 gild opt_quote 对接

```python
import pandas as pd

# 加载 wind IV 数据 (dim4 主源)
iv = pd.read_parquet(".cache/wind/cn_eq_opt_iv_1d/2024.parquet")

# 加载 gild 期权日行情 (S/K/T 基础量来源)
opt = pd.read_parquet(".cache/gild/cn_eq_opt_quote_1d/2024.parquet")

# JOIN 键: wind.scode (S_INFO_SCCODE) == gild.trading_code
# 注意: 两者格式需比对确认 (Wind: '10000001.SH', gild: 可能为 '10000001')
merged = iv.merge(
    opt[["trade_date", "trading_code", "close", "strike_price",
         "option_type", "expiration_date"]],
    left_on=["trade_date", "scode"],
    right_on=["trade_date", "trading_code"],
    how="left",
)

# 筛选特定 TERM 和 VOLATILITY_TYPE (枚举确认后填具体值)
iv_30d = iv[iv["term"] == "30D"]
```

## 策略消费方

- `multidim_timing` r7 dim4 期权 IV 曲面因子 (22 个期权指标):
  - VIX_diff_abs (扩充版 §2.3.1)
  - xzz 行权价偏斜系列 (扩充版 §2.3.2 表 2, 80%/90%/95% vs ATM)
  - skew_surface delta微笑 (扩充版 §2.3.3 表 3)

## 数据质量注意事项

1. `vol_type=1` 可能对应 Black-Scholes 模型，`vol_type=2` 可能对应 SABR/Heston — 待内网确认
2. 早期年份 (2015-2016) 可能只有部分 TERM 组合
3. 不同 APPLY_MODEL 的同 TERM 数据可能存在差异，dim4 实现需明确筛选哪一组合
4. `term` 字段为字符串，解析时用 `term.str.replace('D', '').astype(int)` 获取天数

## 变更记录

| 日期 | 变更 | 操作者 |
|------|------|--------|
| 2026-04-24 | 初建管线代码 + README (数据待内网搬运) | auto-data-ops |

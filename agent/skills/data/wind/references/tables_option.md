# Wind 期权相关表字典

> 本文件由 `auto-data:wind` skill 在 r7 dim4 阶段 (2026-04-24) 创建。
> Wind 为 Oracle 11.x 落地库，字段枚举项标注 "待内网确认" 的需在内网执行
> `SELECT DISTINCT <col> FROM WIND.COPTIONIMPLIEDVOLATILITY ORDER BY 1;` 后补填。

---

## COPTIONIMPLIEDVOLATILITY — 中国期权隐含波动率

### 表定义

```sql
CREATE TABLE "WIND"."COPTIONIMPLIEDVOLATILITY" 
   ( "OBJECT_ID"                     VARCHAR2(38) PRIMARY KEY,  -- 对象ID (本地可丢弃)
     "CONTRACT_ID"                   VARCHAR2(10),              -- 合约ID
     "S_INFO_SCCODE"                 VARCHAR2(20),              -- 标准合约代码 (如 10000001.SH / 510050.SH 等)
     "VOLATILITY_TYPE"               NUMBER(9,0),               -- 波动率类型 (枚举待内网 SELECT DISTINCT)
     "TERM"                          VARCHAR2(20),              -- 期限 (字符串, 如 '30D' / '60D' / '90D', 枚举待内网)
     "W_ANAL_UNDERLYINGIMPLIEDVOL"   NUMBER(20,4),              -- 隐含波动率 (主字段, 4 位小数)
     "APPLY_MODEL"                   VARCHAR2(100),             -- 使用模型 (枚举待内网)
     "SOURCE1"                       VARCHAR2(100),             -- 来源 (枚举待内网)
     "TRADE_DT"                      VARCHAR2(8),               -- 日期 YYYYMMDD
     "OPDATE"                        DATE,                      -- 运维日期 (本地可丢弃)
     "OPMODE"                        VARCHAR2(1)                -- 运维模式 (本地可丢弃)
   );
COMMENT ON TABLE WIND.COPTIONIMPLIEDVOLATILITY IS '中国期权隐含波动率';
```

### 本地落地字段映射

| 本地列名 | 源字段 | 类型 | 说明 |
|---------|--------|------|------|
| `trade_date` | TRADE_DT | `datetime64[ns]` | 交易日 (YYYYMMDD → datetime) |
| `contract_id` | CONTRACT_ID | `string` | 合约内部ID |
| `scode` | S_INFO_SCCODE | `string` | 标准合约代码 (JOIN gild opt_quote 的 trading_code 键) |
| `vol_type` | VOLATILITY_TYPE | `int` | 波动率类型 (枚举待内网确认) |
| `term` | TERM | `string` | 期限字符串, 保留原值 (如 '30D') |
| `iv` | W_ANAL_UNDERLYINGIMPLIEDVOL | `float64` | 隐含波动率 (4 位小数, 单位待确认: 0.25 或 25.0) |
| `apply_model` | APPLY_MODEL | `string` | 定价模型 (枚举待内网确认) |
| `source1` | SOURCE1 | `string` | 数据来源 (枚举待内网确认) |

**丢弃字段**: OBJECT_ID (本地 PK), OPDATE (运维日期), OPMODE (运维模式)
— 与其他 Wind 表一致，由 `wind_export.py` 的 `_post_process()` 自动剔除。

### 主键

**语义主键**: `(trade_date, contract_id, vol_type, term)`

同一合约同一交易日可能存在多个 `VOLATILITY_TYPE × TERM` 组合行，例如：
- `vol_type=1, term='30D'`
- `vol_type=1, term='60D'`
- `vol_type=2, term='30D'`

### 覆盖范围

- 起始日期: **2015-02-09** (50ETF 期权上市首日)
- 终止日期: 持续更新 (至今)
- 期权品种: ETF 期权 (50/300/500/1000) + 股指期权 (IO)

### JOIN 样例 — 与 gild opt_quote 对接

```python
import pandas as pd

# 加载 wind IV 表
iv = pd.read_parquet(".data/raw/wind/cn_eq_opt_iv_1d/2024.parquet")

# 加载 gild 期权日行情
opt = pd.read_parquet(".data/raw/gild/cn_eq_opt_quote_1d/2024.parquet")

# JOIN 键: wind.scode == gild.trading_code
merged = iv.merge(
    opt[["trade_date", "trading_code", "close", "strike_price", "option_type"]],
    left_on=["trade_date", "scode"],
    right_on=["trade_date", "trading_code"],
    how="left",
)
```

注意：`S_INFO_SCCODE` 格式为 `10000001.SH`（期权合约Wind代码），
与 gild 的 `trading_code` 需比对后确认是否完全对齐（gild 格式可能是 `10000001`）。

### 枚举值 (待内网补完)

以下四个字段枚举值需在数据 ingest 完成后执行 value_counts() 确认：

#### VOLATILITY_TYPE 枚举

```python
# 内网确认命令:
# SELECT DISTINCT VOLATILITY_TYPE FROM WIND.COPTIONIMPLIEDVOLATILITY ORDER BY 1;
# 本地确认命令 (ingest 后):
# import pandas as pd; pd.read_parquet(".data/raw/wind/cn_eq_opt_iv_1d/2024.parquet")["vol_type"].value_counts()
```

| 值 | 含义 | 确认状态 |
|----|------|---------|
| ? | ? | ❌ 待内网 SELECT DISTINCT 确认 |

#### TERM 枚举

```python
# SELECT DISTINCT TERM FROM WIND.COPTIONIMPLIEDVOLATILITY ORDER BY 1;
```

| 值 | 含义 | 确认状态 |
|----|------|---------|
| 候选: '7D', '30D', '60D', '90D', '180D' | 期限天数 | ❌ 待内网确认 |

#### APPLY_MODEL 枚举

```python
# SELECT DISTINCT APPLY_MODEL FROM WIND.COPTIONIMPLIEDVOLATILITY ORDER BY 1;
```

| 值 | 含义 | 确认状态 |
|----|------|---------|
| 候选: 'BlackScholes', 'Heston', 'SABR', ... | 定价模型 | ❌ 待内网确认 |

#### SOURCE1 枚举

```python
# SELECT DISTINCT SOURCE1 FROM WIND.COPTIONIMPLIEDVOLATILITY ORDER BY 1;
```

| 值 | 含义 | 确认状态 |
|----|------|---------|
| 候选: 'Wind', 'Exchange', ... | 数据来源 | ❌ 待内网确认 |

### iv 字段单位说明

`W_ANAL_UNDERLYINGIMPLIEDVOL` 4 位小数，实际单位**待内网确认**：
- 若为 `0.2534` → 已是小数形式 (25.34% IV)，下游直接使用
- 若为 `25.34` → 百分比形式，下游需 `÷100` 转换

确认方法：取已知合约某日 IV 与市场报价对比。

### 本地缓存路径

```
.data/raw/wind/cn_eq_opt_iv_1d/
├── 2015.parquet   (2015-02-09 ~ 2015-12-31)
├── 2016.parquet
├── ...
├── 2025.parquet
├── 2026.parquet   (持续更新)
└── README.md
```

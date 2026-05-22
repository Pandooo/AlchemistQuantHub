# 米筐 RQData 资产代码查询指南

> 米筐使用 `order_book_id` 作为统一合约标识. 任何 API 涉及标的代码时, **强制**先用本指南确认真实代码, 禁止凭直觉拼接.

## 总原则

| 输入 | 输出 |
|------|------|
| 中文名 (贵州茅台) | 米筐 `order_book_id` (`600519.XSHG`) |
| 项目标准代码 (`600519.SH`) | 米筐 `order_book_id` (`600519.XSHG`) |
| 期货品种 (`IF`) | 主力合约 / 可交易合约列表 |
| 期权品种 (ETF / 期货) | 期权合约列表 |

---

## 1. 股票 / ETF / LOF / 指数 / 可转债 / 基金 (有 `all_instruments` 支持的资产)

**入口**: `scripts/browse_rqdata.py instruments` (内部包装 `rqdatac.all_instruments`)

```bash
# 列出全 A股 (首 50 只)
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py instruments \
  --type CS --date 2024-12-31 --limit 50

# 列出全部 ETF
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py instruments \
  --type ETF --date 2024-12-31 --limit 30

# 列出指数
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py instruments \
  --type INDX --date 2024-12-31
```

`--type` 支持: `CS` (股票) / `ETF` / `LOF` / `INDX` (指数) / `Future` (期货) / `Spot` (现货) / `Option` (期权) / `Convertible` (可转债) / `Repo` (回购) / `REITs` / `FUND` (场内基金汇总).

### 名称 → 代码 (按中文名搜索)

如果只知道中文名 (例如 "贵州茅台"), 不知道代码:

```bash
# 一次拉全市场然后 grep — 推荐, 速度快
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py instruments \
  --type CS --limit 5546 | grep "贵州茅台"
```

或者用本地已落地的 instrument parquet (更快, 不耗配额):

```bash
.venv/bin/python3 -c "
import pandas as pd, glob
files = glob.glob('.data/raw/ricequant/cn_cs_instrument/*.parquet')
df = pd.concat([pd.read_parquet(f) for f in files])
print(df[df['symbol'].str.contains('贵州茅台', na=False)][['order_book_id', 'symbol', 'abbrev_symbol']])
"
```

---

## 2. 期货合约 (Futures)

**三步执行**:

### 步骤 1 — 推断期货品种 (underlying)

常用品种:

| 品种 | 标的 |
|------|------|
| `IF` | 沪深300 股指期货 |
| `IC` | 中证500 股指期货 |
| `IH` | 上证50 股指期货 |
| `IM` | 中证1000 股指期货 |
| `T` | 10 年期国债期货 |
| `TF` | 5 年期国债期货 |
| `CU` | 沪铜 |
| `AL` | 沪铝 |
| `RB` | 螺纹钢 |
| `AU` | 黄金 |

### 步骤 2 — 拉主力合约 / 全合约

```bash
# 当前主力合约
.venv/bin/python3 -c "
import rqdatac; rqdatac.init()
print(rqdatac.futures.get_dominant('IF', start_date='2024-01-01', end_date='2024-12-31'))
"

# 某日可交易的全部合约
.venv/bin/python3 -c "
import rqdatac; rqdatac.init()
print(rqdatac.futures.get_contracts('IF', date='2024-12-31'))
"
```

### 步骤 3 — 主力连续行情拉数

```python
rqdatac.futures.get_dominant_price(['IF'], start_date='2024-01-01', end_date='2024-12-31',
                                    frequency='1d', adjust_type='pre_volume')
```

---

## 3. 期权合约 (Options)

**三步执行**:

### 步骤 1 — 推断期权类型

| 类型 | 标的来源 |
|------|---------|
| 期货期权 | 期货品种, 如 `CU` (铜期权) |
| ETF 期权 | ETF 代码, 如 `510050.XSHG` (50ETF) |
| 个股期权 | 个股代码, 如 `600519.XSHG` |
| 指数期权 | 指数代码, 如 `000300.XSHG` (沪深300) |

### 步骤 2 — 获取 underlying

**期货期权** → underlying 就是期货品种字符串 (如 `'CU'`)

**ETF 期权 / 个股期权** → 用 `browse_rqdata.py instruments` 找标的:
```bash
# 50ETF
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py instruments \
  --type ETF | grep "50ETF\|上证50"
# → 510050.XSHG
```

### 步骤 3 — 筛选期权合约

```python
import rqdatac; rqdatac.init()
rqdatac.options.get_contracts(
    underlying='510050.XSHG',     # ETF 期权用 order_book_id
    option_type='C',               # 'C' (Call) / 'P' (Put)
    maturity='2025-01',            # 到期月
    strike=2.5,                    # 行权价 (可选)
    trading_date='2024-12-31'
)
```

---

## 4. 项目标准代码 ↔ 米筐 order_book_id

**正式 API (回测 / 策略 / quant_core 业务代码用)** — 在 `quant_core.data.rqalpha_bridge`:

```python
from quant_core.data.rqalpha_bridge import to_obid, to_std_code, to_obids

to_obid('600519.SH')          # → '600519.XSHG'
to_obid('000001.SZ')          # → '000001.XSHE'
to_obid('000001')             # → '000001.XSHE' (纯数字 secucode 也能识别)
to_obid('IF2401')             # → 'IF2401' (期货不变)
to_std_code('600519.XSHG')    # → '600519.SH'
to_obids(['000001.SZ', '600519.SH'])  # → ['000001.XSHE', '600519.XSHG']
```

优先调 `rqdatac.id_convert` (官方 SDK, 含 instrument cache); rqdatac 未 init 时降级到本地纯字符串规则.

> `RQAlphaPlusRunner.run()` 已在前置位自动转换 `universe / benchmark / init_positions`, 策略代码无需手工调 `to_obid`.

**skill 局部 API (取数管线 normalize secucode 列用)** — 在 `scripts/rq_fetcher.py`:

```python
from rq_fetcher import normalize_code, to_rq_code  # 仅 skill 内部使用

to_rq_code('600519.SH')        # → '600519.XSHG'
normalize_code('600519.XSHG')  # → '600519.SH'
```

映射表:

| 米筐 | 项目 |
|------|------|
| `.XSHG` | `.SH` |
| `.XSHE` | `.SZ` |
| `.OF` | `.OF` |
| 期货合约 (无后缀) | 不变 |

> 完整映射 + 数据集命名规范见 [naming_conventions.md](naming_conventions.md).

---

## 5. 反向验证 (代码 → 详情)

不确定代码是否存在 / 是否还在挂牌:

```bash
# 调样本拉一行确认能取到
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py sample \
  --api get_price --symbol 600519.XSHG --days 1
```

返回为空 → 代码错或已退市. 用 `all_instruments(type=..., date=<更早日期>)` 查历史代码.

---

## 6. 字段映射查询 (米筐字段 ↔ 项目落地字段)

`.data/raw/ricequant/` 内已落地数据集字段 与 米筐原始返回字段的映射:

```bash
# 查某数据集字段
grep -A 30 "^## cn_cs_quote_1d" .data/raw/ricequant/FIELD_INDEX.md

# 查原始 API 返回字段
.venv/bin/python3 agent/skills/data/ricequant/scripts/browse_rqdata.py fields \
  --api get_price --symbol 000001.XSHE
```

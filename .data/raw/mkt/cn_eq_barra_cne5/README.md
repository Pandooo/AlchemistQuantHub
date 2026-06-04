---
matrix_schema:
  form: INDEX
  raw_structure: bundle_index_or_wide_vendor_factor
  matrix_conversion: not_direct_dataset
  conversion_note: Barra CNE5 多文件/多指标包索引; 转 matrix 前需按具体 factor/date/code schema 拆分契约。
---
# A股 Barra CNE5 官方因子

> 导航: [[raw/mkt/README|← MKT]] · [[raw/mkt/FIELD_INDEX|字段索引]]

Barra CNE5 模型的官方因子数据（10 大风格因子 + 国家因子 + 行业因子 + Beta/特质风险 + 每日因子收益）。
内部自建 Oracle 库 `MKT` schema 中有 Barra 原版 CNE5 落地表，通过 `scripts/mkt_barra_cne5_export.py` 搬运到本地。

## Matrix 转换状态

- raw 结构标签: `bundle_index_or_wide_vendor_factor`
- 转换状态: `not_direct_dataset`
- 说明: Barra CNE5 多文件/多指标包索引; 转 matrix 前需按具体 factor/date/code schema 拆分契约。

## 数据来源

- **远端**: MKT Oracle (10.70.13.71:1521/rsdb)
  - 风险因子表: `MKT.T_BARRA_CNE5S_LOCALID_RSK` (28 列, 主键 V_ZQDM+V_DATE+ESTU)
  - 日收益表: `MKT.T_BARRA_CNE5_LOCALID_DRET` (7 列) ⚠️ **源端数据不全** — 2026-04-21 搬运时发现表仅覆盖 2000~2001 两年, 2002+ 无数据, 本地 dret/ 残余已删除
- **导出脚本**: `scripts/mkt_barra_cne5_export.py` (自包含单文件, 复制到远端执行)
- **导入脚本**: `scripts/mkt_import.py` (本地执行, 通用 MKT 包解包)
- **搬运方式**: Oracle → parquet (zstd) → tar.gz → ≤48MB 分片 → 邮件 → 本地导入

## 目录结构

```
cn_eq_barra_cne5/
└── rsk/                            # 风险因子暴露 + 风险项 (2000~2027, 28 文件)
    ├── 2000.parquet
    ├── ...
    └── {year}.parquet              # 主键 (trade_code, trade_date, estu)
```

> ⚠️ **dret 当前不可用**: 源端 MKT.T_BARRA_CNE5_LOCALID_DRET 仅 2000~2001 有数据, 已确认无法用于日收益归因。如需做 Barra 归因, 请用 `rsk` 表的 `srisk` + factor_exposure 配合策略自身收益回归推导, 或走 `.cache/internal/cn_eq_barra_cne6/` 的内部 CNE6 日收益。

## 字段定义

完整字段说明见 [[raw/mkt/FIELD_INDEX|FIELD_INDEX]] 的 `cn_eq_barra_cne5/*` 章节。

### 风格因子 (rsk 表 10 大列)

| 内部列名 | Barra 名 | 含义 |
|---------|---------|------|
| beta | Beta | 市场 Beta |
| momentum | Momentum | 动量 |
| size | Size | 规模 (对数市值) |
| earnyild | Earnings Yield | 盈利 |
| resvol | Residual Volatility | 残差波动率 |
| growth | Growth | 成长 |
| btop | Book-to-Price | 账面市值比 |
| leverage | Leverage | 杠杆 |
| liquidty | Liquidity | 流动性 |
| sizenl | Non-Linear Size | 非线性规模 |

## 使用示例

```python
import pandas as pd

# 加载 2024 年风险因子暴露
rsk = pd.read_parquet(".cache/mkt/cn_eq_barra_cne5/rsk/2024.parquet")

# 某只股票的风格因子时间序列
stock = rsk[rsk["trade_code"] == "600519.SH"].sort_values("trade_date")
print(stock[["trade_date", "beta", "momentum", "size", "btop", "srisk"]].tail())

# 某日全市场的 Size 因子暴露
cs = rsk[rsk["trade_date"] == "2024-06-28"]
print(cs[["trade_code", "size", "btop", "country", "ind"]].describe())

# dret 已不可用, 日收益归因改用 internal cne6:
# dret = pd.read_parquet(".cache/internal/cn_eq_barra_cne6/factor_return/2024.parquet")
```

## 搬运步骤

```bash
# 1. 远端执行 (MKT Oracle 可达环境)
python3 scripts/mkt_barra_cne5_export.py --list                          # 列出数据集
python3 scripts/mkt_barra_cne5_export.py --only rsk dret                 # 默认 2007~当年+1
python3 scripts/mkt_barra_cne5_export.py --only rsk --year-start 2024    # 增量年
python3 scripts/mkt_barra_cne5_export.py --dry-run --only rsk            # 仅看 SQL

# v2 (2026-04-23): 紧急重搬 + 覆盖完整性校验
python3 scripts/mkt_barra_cne5_export.py --only rsk --force-years 2017 2021  # 强制重搬不完整年
python3 scripts/mkt_barra_cne5_export.py --only rsk --skip-existing          # 增量跳过已存在且通过校验的年
python3 scripts/mkt_barra_cne5_export.py --only rsk --no-quarterly           # 禁用季度分块回退单次查询

# 产物: ./mkt_barra_cne5_packages/mkt_barra_cne5_export.part{001,002,...}.bin
# 邮件逐个发送

# 2. 本地执行
.venv/bin/python3 scripts/mkt_import.py /path/to/received/               # 校验+归档
.venv/bin/python3 scripts/mkt_import.py /path/to/received/ --verify-only # 仅校验
```

### 数据完整性 (更新 2026-04-23)

**当前所有年份 ≥ 200 天**, 全量覆盖 2000-2025。

历史缺口已修复:
- ~~2017 (63 天 2017-04-10 截断)~~ → **244 天 (2017-01-03 ~ 2017-12-29) ✅**
- ~~2021 (224 天 2021-12-06 截断)~~ → **243 天 (2021-01-04 ~ 2021-12-31) ✅**

修复方法 (已于 2026-04-23 完成): 远端执行 `--force-years 2016-2022` 批量重搬 + 季度分块 + 完整性校验, 分片 7 个共 316MB, 本地 `mkt_import.py` 归档 9.7M 行。

v2 脚本改进:
- **季度分块查询** (默认): 单次 Oracle session 失败仅影响 1 季度, 不再导致整年丢失
- **完整性校验** (自动): 年天数 < 200 或起止跨度 < 10 月 → 移至 `.FAILED_coverage` 保留现有版本
- **原子性写入**: 先写 `.parquet.tmp` 校验通过后 `rename` 到最终路径

## 与 cn_eq_barra_cne6 的关系

- `cn_eq_barra_cne5/` (本目录) — Barra **官方** CNE5 原版落地
- `.cache/internal/cn_eq_barra_cne6/` — **内部计算** CNE6 风险模型 (基于 gild_wind 数据本地计算)

CNE5 是更早期的 Barra 版本 (2012 年后被 CNE6 取代)，但作为"官方基准"常被用于交叉验证内部 CNE6 的实现正确性。

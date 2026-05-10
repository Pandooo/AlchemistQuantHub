# cn_eq_opt_greeks_1d — ETF/股指期权每日希腊字母 (管线)

## 概述

从聚源 `Opt_DailyGreeks` (tid=893) JOIN `Opt_OptionContract` (tid=887) 搬运 ETF / 股指期权的盘后 Greeks (Delta/Gamma/Vega/Theta/Rho)。

**为何独立建集**（不并入 `cn_eq_opt_quote_1d`）:
- `cn_eq_opt_quote_1d` 已 33 列宽表, 再加 5 列 Greeks 会继续膨胀
- Greeks 发布节奏可能与行情不同步 (盘后数据), 独立管理便于增量
- 使用方稀疏 (dim4 F20-F24 只有 5 个因子用 Delta), 按需 JOIN 比每次读 quote 全表更经济

- **缓存路径**: `.cache/gild/cn_eq_opt_greeks_1d/{year}.parquet`
- **主键**: `(contract_code, trade_date)`
- **分区**: 按 trade_date 年度
- **有效起点**: 2015-02-09 (50ETF 期权上市)

## 搬运流程

```bash
# 远程 (聚源授权内网)
python3 gild_export.py --only eq_opt_greeks_1d --year-start 2015

# 本地导入
.venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/

# 状态 / SQL 查看 / 校验
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_opt_greeks_1d.cli status
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_opt_greeks_1d.cli sql --year 2024
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_opt_greeks_1d.cli validate
```

## 过滤条件 (Oracle 端)

```sql
WHERE c.ULAType IN (2, 4)    -- 2=ETF 期权 / 4=股指期权
  AND c.IfReal = 1            -- 过滤测试合约
```

商品期权 (ULAType=3) 源表只发布 Delta 不发布其他希腊字母，本数据集不覆盖。

## 品种覆盖

| ULAType | 分类 | 希腊字母覆盖 | 上市起点 |
|--------|------|-------------|---------|
| 2 | ETF 期权 | Delta/Gamma/Vega/Theta/Rho 全 5 项 | 2015-02-09 (50ETF) 起陆续上市 |
| 4 | 股指期权 | Delta/Gamma/Vega/Theta/Rho 全 5 项 | 2019-12-23 (IO) / 2022-07-22 (MO) |

## 与 cn_eq_opt_quote_1d 的关联

```python
import pandas as pd
quote = pd.read_parquet('.cache/gild/cn_eq_opt_quote_1d/2024.parquet')
greeks = pd.read_parquet('.cache/gild/cn_eq_opt_greeks_1d/2024.parquet')
# 主键 JOIN
merged = quote.merge(
    greeks[['contract_code', 'trade_date', 'delta', 'gamma', 'vega', 'theta', 'rho']],
    on=['contract_code', 'trade_date'], how='left'
)
```

## 用途

- dim4 F20-F24 (IV_skew_surface / Variance_asymmetry / IV_slope_delta) 使用原生 Delta 筛选 `Δ≈0.25` / `Δ≈0.5` / `Δ≈0.10` 合约, 避免 BSM 反算 Delta 的误差复合
- 期权对冲/做市策略端的风险度量
- 期权 Greeks 截面统计分析

## 字段详情

见 `.cache/gild/cn_eq_opt_greeks_1d/README.md` (数据层字段表)

## 已知限制

- **无 ImpliedVolatility 字段**: 聚源 `Opt_DailyGreeks` 原表不落 IV, dim4 IV 因子仍依赖 `dim4_bsm.compute_iv_batch` 本地反算;
- **商品期权不覆盖**: ULAType=3 源表只有 Delta, 本数据集过滤仅 ETF(2)/股指(4);
- **合约信息最小化**: 仅保留 JOIN 必需字段 (strike_price / expiration_date / ula_code), 避免与 quote 表重复; 需要 OHLC/IV/成交量请 JOIN `cn_eq_opt_quote_1d`;
- **摘牌合约**: 存续期内的每日 Greeks 保留, 不做过滤 (与 quote 表一致);

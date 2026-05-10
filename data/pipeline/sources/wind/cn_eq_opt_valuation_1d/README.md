# cn_eq_opt_valuation_1d — Wind 中国期权每日估值 (管线)

## 概述

从 Wind `WINDCHINAOPTIONVALUATION` (中国期权衍生指标) **JOIN** `CHINAOPTIONDESCRIPTION` (期权合约静态) 一次性拉取**每个期权合约每日的 IV + 5 希腊字母 + 理论价 + 合约静态**。

- **缓存路径**: `.cache/wind/cn_eq_opt_valuation_1d/{year}.parquet`
- **主键**: `(wind_code, trade_date)`
- **分区**: 按 trade_date 年度
- **起始**: 2015-02-09 (50ETF 期权上市首日)
- **用途**: multidim_timing r7 dim4 期权 IV 因子的**主 IV 源 + 精准 Delta 源**, 取代 BSM 反算路径

## 与其他数据集的关系

| 数据集 | 功能 | 关系 |
|--------|------|------|
| `wind_cn_eq_opt_valuation_1d` (本集) | 单合约级 IV + 5 Greeks + 理论价 + 合约静态 | dim4 主源 |
| `wind_cn_eq_opt_iv_1d` | 指数级 ATM IV 曲线 (TERM 30D/60D/90D × VOL_TYPE) | 备用/交叉验证 |
| `gild_cn_eq_opt_quote_1d` | 单合约级 OHLC + 成交量 + 合约静态 | 价格源 (IV 字段为 NULL) |
| `gild_cn_eq_opt_greeks_1d` | 单合约级 5 Greeks (交易所发布) | 备用 Greeks, 无 IV |

**为何选 Wind 而不是聚源**: 聚源 `Opt_DailyQuote.ImpliedVolatility` 对 ETF / 股指期权源库为全 NULL, 仅商品期权填充; Wind `WINDCHINAOPTIONVALUATION` 对 ETF/股指期权 IV 填充完整 (数据应该是全的, 用户已验证).

## 搬运流程

```bash
# 远程 (Wind 授权内网)
python3 wind_export.py --only opt_valuation_1d --year-start 2015

# 本地导入 (wind_import.py 统一处理所有 Wind 年度 parquet)
.venv/bin/python3 skills/wind/scripts/wind_import.py /path/to/received/

# structurer 归档
.venv/bin/python3 -m data_pipeline.sources.wind.cn_eq_opt_valuation_1d.cli run-all \
    --src-dir .cache/wind/_raw/cn_eq_opt_valuation_1d/

# 状态 / 校验
.venv/bin/python3 -m data_pipeline.sources.wind.cn_eq_opt_valuation_1d.cli status
.venv/bin/python3 -m data_pipeline.sources.wind.cn_eq_opt_valuation_1d.cli recognize \
    .cache/wind/cn_eq_opt_valuation_1d/2024.parquet
```

## SQL 设计要点

```sql
SELECT
    v.TRADE_DT, v.S_INFO_WINDCODE, d.S_INFO_SCCODE, d.S_INFO_NAME,
    d.S_INFO_CALLPUT, d.S_INFO_STRIKEPRICE, d.S_INFO_MATURITYDATE,
    d.S_INFO_MONTH, d.S_INFO_FTDATE, d.S_INFO_LASTTRADINGDATE,
    d.S_INFO_EXERCISINGEND, d.S_INFO_EXCODE, d.S_INFO_EXNAME,
    d.S_INFO_COUNIT, d.ADJ_SIGN,
    v.W_ANAL_UNDERLYINGIMPLIEDVOL AS iv,
    v.THEORE_PRICE,
    v.W_ANAL_DELTA  AS delta,
    v.W_ANAL_GAMMA  AS gamma,
    v.W_ANAL_VEGA   AS vega,
    v.W_ANAL_THETA  AS theta,
    v.W_ANAL_RHO    AS rho
FROM WIND.WINDCHINAOPTIONVALUATION v
LEFT JOIN WIND.CHINAOPTIONDESCRIPTION d
    ON v.S_INFO_WINDCODE = d.S_INFO_WINDCODE
WHERE v.TRADE_DT >= :year_start AND v.TRADE_DT <= :year_end
```

## 字段详情

| 列名 | Wind 原字段 | 类型 | 说明 |
|------|------------|------|------|
| trade_date | TRADE_DT | datetime | 交易日 |
| wind_code | S_INFO_WINDCODE | str | 月合约 Wind 代码 (如 510050C2508M02950.SH) |
| sccode | S_INFO_SCCODE | str | 期权系列 Wind 代码 (标的识别, 如 510050.SH 对应 50ETF 期权系列) |
| name | S_INFO_NAME | str | 月合约全称 |
| callput | S_INFO_CALLPUT | Int64 | 1=认购 Call / 2=认沽 Put (待内网首次 recognize 确认枚举) |
| strike_price | S_INFO_STRIKEPRICE | float | 行权价 |
| maturity_date | S_INFO_MATURITYDATE | datetime | 到期日 |
| maturity_month | S_INFO_MONTH | str | 交割月份 YYYYMM |
| first_trade_date | S_INFO_FTDATE | datetime | 开始交易日 |
| last_trading_date | S_INFO_LASTTRADINGDATE | datetime | 最后交易日 |
| exercising_end | S_INFO_EXERCISINGEND | datetime | 最后行权日 |
| excode | S_INFO_EXCODE | str | 交易所代码 (SSE/SZSE/CFFEX) |
| exname | S_INFO_EXNAME | str | 交易所简称 |
| contract_unit | S_INFO_COUNIT | float | 合约单位 (标的数量) |
| adj_sign | ADJ_SIGN | str | 合约调整标志 (A=已调整) |
| iv | W_ANAL_UNDERLYINGIMPLIEDVOL | float | **隐含波动率** (dim4 核心字段) |
| theore_price | THEORE_PRICE | float | Wind 理论价格 |
| delta | W_ANAL_DELTA | float | Delta |
| gamma | W_ANAL_GAMMA | float | Gamma |
| vega | W_ANAL_VEGA | float | Vega |
| theta | W_ANAL_THETA | float | Theta |
| rho | W_ANAL_RHO | float | Rho |

## 已知不确定性 (待首次 recognize 时确认)

1. **IV 字段单位**: 小数 (0.25 = 25%) 还是百分比 (25.0 = 25%); structurer 输出 warning 但不自动转换, 下游消费前判断 `iv.mean() > 1.0` 即需 ÷100;
2. **callput 枚举**: 假设 1=Call / 2=Put, 待 recognize 后补注;
3. **ADJ_SIGN 枚举值**: 'A' 或空, recognize 后补注;
4. **覆盖完备性**: Wind 声称 2015-02-09 起全期货/股指期权期权全覆盖; 若发现缺漏由 recognize 阶段反馈.

## 用途

- **dim4 IV_slope_term (F01)**: 按 wind_code 筛选 ATM 合约 (strike 最接近 underlying) 直接取 IV, 无需 BSM 反算
- **dim4 xzz 系列 (F12-F19)**: 按 strike_price/underlying 比例筛选 moneyness = 0.80/0.90/0.95/1.05/1.10/1.20 的合约, 直接取对应 IV
- **dim4 IV_skew_surface / Variance_asymmetry / IV_slope_delta (F20-F24)**: 按 Wind 原生 Delta 筛选 Δ=0.25 / 0.50 / 0.10 的合约, 对应 IV 直接参与计算
- **dim4 IV_6030 / Iv_30day (F02-F03)**: 按 maturity_date 筛选 30 天/60 天期合约, 插值得到 ATM IV 曲线值

## 注意事项

- **与 gild_cn_eq_opt_quote_1d 的关联**: 通过 `wind_code` ↔ gild `trading_code` 可能需对齐 (需要 recognize 后映射, 一般是 `trading_code = wind_code 去 .SH/.SZ 后缀` 或 `wind_code 小写化`)
- **存储估算**: ETF+股指期权 ~500-1000 合约/日 × 2606 交易日 × 22 列 ≈ 500MB 总量 (zstd 压缩)

# ADJUSTED_RETURN_REPORT — r13 全因子后复权回测

- **生成时间**: 2026-06-02 11:45:06 CST
- **轮次**: `r13`
- **范围**: 13 个 `RECON_*` 单因子全部重跑 score + backtest。
- **核心变更**: backtest 收益评价使用 `ricequant_cn_eq_stock_quote_1d_close` × `ricequant_cn_eq_stock_quote_1d_adj_factor`。
- **公式边界**: 未修改 `factor.py`; 未修改 MAD / Z-score / 市值行业中性化顺序。
- **校验**: `validate_artifacts --rebalance-period 20` PASS; parser/tests PASS。

## 1. 用户问题答复

`adj_factor_field` 是回测收益评价参数, 不是因子值公式参数。此前 `FactorScoreBacktestParams` 的 API 默认是米筐复权字段, 但本项目 SPEC.7 明确写了 `adj_factor_field=None`, backtest skill 解析器也按该显式值传入, 因此 r5/r7 以及未覆盖该参数的多因子回测实际使用了原始收盘价收益。

r13 起, `adj_factor_field=ricequant_cn_eq_stock_quote_1d_adj_factor` 已纳入正式 SPEC.7; 同时 skill 解析器改为默认后复权收益评价, 只有 `--disable-adj-factor` 或 SPEC 写 `不复权` / `raw` 才关闭。

## 2. r13 横向结果

| factor_code | IC | ICIR | long_ann | rel_ann | max_dd | suspect | duplicate |
|---|---:|---:|---:|---:|---:|---|---|
| `RECON_BP` | 0.0516 | 1.7096 | 8.77% | 4.77% | -45.92% | false | PASS |
| `RECON_CASH_VAL` | 0.0393 | 1.9713 | 10.49% | 6.57% | -47.54% | false | PASS |
| `RECON_CON_EP` | 0.0465 | 2.6372 | 11.23% | 7.36% | -44.41% | false | PASS |
| `RECON_DELTA_ROE` | 0.0613 | 3.9132 | 12.69% | 8.75% | -46.41% | false | PASS |
| `RECON_DIV_YIELD_TTM` | 0.0345 | 1.7569 | 9.63% | 5.60% | -48.42% | false | PASS |
| `RECON_EPTTM` | 0.0610 | 2.9698 | 16.64% | 12.46% | -43.49% | false | PASS |
| `RECON_EPTTM_ZSCORE` | 0.0876 | 4.2624 | 18.68% | 15.20% | -41.53% | false | PASS |
| `RECON_PB_ROE` | 0.0923 | 3.9785 | 22.31% | 17.85% | -43.15% | false | PASS |
| `RECON_QUART_CFP` | 0.0329 | 2.8720 | 8.02% | 4.12% | -47.81% | false | PASS |
| `RECON_QUART_EP` | 0.0877 | 4.0957 | 24.41% | 19.97% | -44.94% | false | PASS |
| `RECON_QUART_NP_YOY` | 0.0719 | 3.3655 | 18.96% | 14.92% | -46.34% | false | PASS |
| `RECON_QUART_ROE` | 0.0609 | 2.5130 | 19.26% | 15.17% | -46.13% | false | PASS |
| `RECON_QUART_SP` | 0.0478 | 1.7171 | 11.44% | 7.40% | -45.57% | false | PASS |

## 3. 注意项

- `RECON_EPTTM_ZSCORE` leakage audit 为 WARN: 2010-01-29 单个首期截面全空, 首个有效截面为 2010-02-26。该现象来自 244 日衍生窗口起步期, 不是前视 FAIL。
- `RECON_DIV_YIELD_TTM` score 阶段提示分红 raw mtime 晚于 matrix mtime, 后续数据飞轮应更新 `gild_cn_eq_stock_dividinfo_ttm_totalcashdivicomrmb` 后再做最终 standard 裁决。

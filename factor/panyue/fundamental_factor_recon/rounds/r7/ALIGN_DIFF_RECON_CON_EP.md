# ALIGN_DIFF_RECON_CON_EP — r7

> 生成日期: 2026-06-02T10:56:43
> 说明: `spec_diff.py` 当前无 factor filter, r7 只含 `RECON_CON_EP` 局部产物, 故本文件按新版 align §3.1 手工读取 r7 标准产物生成。

| 锚点 | 原文/SPEC 值 | r7 实际 | 偏差 | 判定 |
|---|---:|---:|---:|---|
| IC mean (20d) | 0.0510 | 0.0426 | -16.5% | below |
| ICIR (20d) | 2.6700 | 2.3932 | -10.4% | below |
| IC 胜率 | 80.36% | 74.25% | -7.6% | below |

## 数据来源

- `backtest_row.json`: IC / ICIR / suspect / duplicate preprocess。
- `ic_series.parquet`: IC 胜率, 计算为 `ic_20d > 0` 的比例。
- 原文: PDF p35 表24, 回归版一致预期滚动 EP。

## 判定

r7 使用 GoGoal 原生 `con_np_roll` 后较 r6 继续改善, 但 3 个主锚点仍低于原文。当前不建议 standard, 下一步应审计评价域。

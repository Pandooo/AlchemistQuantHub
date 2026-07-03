# cn_eq_stock_ms_1d — A 股分钟线日度微观结构特征

本目录是内部计算型 matrix 派生管线。它读取 `.data/raw/ricequant/cn_cs_quote_1m/` 的 1 分钟行情，压缩为 22 个日频 microstructure 特征，并通过 `quant_core.data.matrix.MatrixBuilder` 写入 `.data/matrix/manual_cn_eq_stock_ms_1d_*.parquet`。

注意：上游 raw 由 RiceQuant 管线维护；matrix 前缀暂保留 `manual_` 只为兼容既有 `Dependency`，不再表示 raw 来源。

## 使用

```bash
# 全量构建 year_parts 并转换 22 个 matrix
.venv/bin/python3 -m data.pipeline.sources.internal.cn_eq_stock_ms_1d.cli --years 2005-2026

# 只重建临时年分片
.venv/bin/python3 -m data.pipeline.sources.internal.cn_eq_stock_ms_1d.cli --years 2005-2026 --parts-only

# 已有临时年分片时只转换 matrix
.venv/bin/python3 -m data.pipeline.sources.internal.cn_eq_stock_ms_1d.cli --years 2005-2026 --convert-only

# 覆盖已有 matrix
.venv/bin/python3 -m data.pipeline.sources.internal.cn_eq_stock_ms_1d.cli --years 2005-2026 --force
```

临时年分片默认写入 `/private/tmp/aqh_rq_ms_features/year_parts/`，可用 `AQH_RNN_MS_TMP` 覆盖。

## 输出

输出 matrix 命名为：

```text
manual_cn_eq_stock_ms_1d_{feature}
```

其中 feature 包含 `ret_mean`、`ret_std`、`ret_skew`、`ret_kurt`、`intraday_ret`、`overnight_ret`、`high_low_range`、`upper_shadow`、`lower_shadow`、`body_pct`、`volume_mean`、`volume_std`、`volume_morning_pct`、`volume_close_pct`、`vwap_close_ratio`、`corr_ret_vol`、`corr_ret_dvol`、`up_vol_ratio`、`extreme_ret_sum`、`jump_count`、`sdvhhi`、`sdvvol`。

## 上下游

| 方向 | 内容 |
|---|---|
| 上游 raw | `.data/raw/ricequant/cn_cs_quote_1m/{year}.parquet` |
| 转换入口 | class-base 线路: `matrix/derived/rnn_multifreq_ms_1d.py` → `.venv/bin/python3 -m quant_core.matrix build manual_cn_eq_stock_ms_1d_ret_mean` |
| 下游 matrix | `.data/matrix/manual_cn_eq_stock_ms_1d_*.parquet` |
| 主要消费方 | `factor/panyue/rnn_multifreq_factor` 及后续 standard 因子 |

## 限制

- `cn_cs_quote_1m` 是混源结构；使用前必须阅读 `.data/raw/ricequant/cn_cs_quote_1m/README.md` 的分段口径和限制。
- 22 特征是基于东方证券 RNN 多频率报告和上游报告的 r1 复原清单，报告没有披露完整逐字段删减规则。

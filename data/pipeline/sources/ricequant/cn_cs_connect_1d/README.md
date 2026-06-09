# cn_cs_connect_1d — 陆股通持股汇总 matrix 管线

## 用途

从 `.data/raw/ricequant/cn_cs_connect_1d/` 的 RiceQuant 陆股通日频汇总 raw 构建 A 股北向持股基础 matrix。

## 产物

| matrix | 说明 |
|---|---|
| `ricequant_cn_eq_stock_connect_1d_shares_holding` | 陆股通持股数量 |
| `ricequant_cn_eq_stock_connect_1d_holding_ratio` | 陆股通持股占总股本比例 |
| `ricequant_cn_eq_stock_connect_1d_adjusted_holding_ratio` | 陆股通持股占自由流通股比例 |

## 构建

```bash
.venv/bin/python3 data/pipeline/sources/ricequant/cn_cs_connect_1d/build_connect_matrices.py --dry-run
.venv/bin/python3 data/pipeline/sources/ricequant/cn_cs_connect_1d/build_connect_matrices.py
```

## 口径说明

- raw 来源为 RiceQuant `get_stock_connect()`，按 `secu_code, trading_date` 透传成 OTV matrix。
- `ann_date == biz_date == trading_date`，不做滚动统计或跨源派生。
- `holding_ratio` 与 `adjusted_holding_ratio` 保留 RiceQuant 原单位；旧 Wind `SHSCChannelholdings.S_RATIO` 的分母口径需用下游 smoke 验证后选择。


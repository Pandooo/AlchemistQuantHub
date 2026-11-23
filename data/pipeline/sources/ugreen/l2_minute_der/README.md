# l2_minute_der — 通联 H2L 分钟派生指标 (DER) 加工管线

> 产出数据集: `cn_eq_stock_l2_minute_der` (字段与已知限制见 `.data/raw/derived/cn_eq_stock_l2_minute_der/README.md`)

把 AlchemistLevel2 在 NAS 上的分钟线 (`al2_store/derived/minute_bar`, 由逐笔成交聚合, px = 分钟成交均价) 逐日算成
**逐股逐日的通联 H2L 分钟派生指标**: 23 个 DER 直接产出 + 6 个分钟侧原料 (供 matrix 层结合米筐流通股本 / 日成交量合成 TRVOL / TR_1H..4H / BCVP)。
公式逐行移植内部 FAA 包 `h2l_der_engine.compute_der_day` (2026-11-21 提供), 2025-06-05 全市场与原版逐列一致 (相对差 ≤ 3e-15)。
研究项目 `factor/panyue/tonglian_factors` (SPEC §11) 的第一层; 第二层 matrix 是 `matrix/ugreen/tonglian_h2l_der.py`。

```
NAS al2_store/derived/minute_bar/minute_bar_<日>.parquet (约 25 MB/日)
        │  SMB 挂载 /Volumes/market 上 DuckDB 按列读, numpy 向量化 (约 1.4 秒/日)
        ▼
.data/raw/derived/cn_eq_stock_l2_minute_der/<日>.parquet + <日>.qc.json   (约 1.2 MB/日, 全区间 1.9 GB)
```

## 命令

```bash
M=data.pipeline.sources.ugreen.l2_minute_der.cli
.venv/bin/python3 -m $M status
.venv/bin/python3 -m $M build 20250605
.venv/bin/python3 -m $M range 20200102 20261022 --workers 2      # 本地已有跳过
```

## 已知限制

- 只从 2020-01-02 起 (al2_store 分钟线覆盖); 只保留当日恰好 240 根的标的 (同引擎)
- 上游成交配对缺时段的日子照原样产出; matrix 层按 分钟成交量 ÷ 米筐日成交量 识别并置空

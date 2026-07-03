# cn_eq_universe_membership — A 股 universe 成分矩阵

本目录是内部计算型 matrix 派生管线。它把历史股票池成分关系拆成“每个 universe 一个 matrix”的日频 0/1 面板，避免把稀疏 `index × symbol × snapshot` 关系转成 OOTV 后形成超宽 MultiIndex 列。

指数池仍以 RiceQuant `order_book_id` 作为全局 key，例如 `000300.XSHG`。旧别名如 `hs300` / `csi500` 仅作为 CLI 兼容输入，构建和消费都会先归一化成米筐代码；当前默认成分事实源回切到 GILD `cn_eq_index_members`，RiceQuant 成分仅作为补充/校验源。

## 使用

```bash
# 构建默认 universe: GILD 指数成分优先
.venv/bin/python3 -m data.pipeline.sources.internal.cn_eq_universe_membership.cli

# 只构建指定指数池
.venv/bin/python3 -m data.pipeline.sources.internal.cn_eq_universe_membership.cli --pools 000985.XSHG 000300.XSHG

# 显式构建 RiceQuant 补充源
.venv/bin/python3 -m data.pipeline.sources.internal.cn_eq_universe_membership.cli --source ricequant

# 覆盖已有 matrix
.venv/bin/python3 -m data.pipeline.sources.internal.cn_eq_universe_membership.cli --force
```

## 输出

```text
gild_cn_eq_stock_universe_1d_csi_all_member
gild_cn_eq_stock_universe_1d_csi2000_member
gild_cn_eq_stock_universe_1d_csi1000_member
gild_cn_eq_stock_universe_1d_csi800_member
gild_cn_eq_stock_universe_1d_csi500_member
gild_cn_eq_stock_universe_1d_hs300_member
gild_cn_eq_stock_universe_1d_sse50_member
gild_cn_eq_stock_universe_1d_csi_a500_member
```

每个 matrix 形态为 OTV dual-index，构建时把进入/退出事件按交易日历 as-of 为 `date × symbol` 日频 0/1 面板，消费端经 `MatrixAdapter.load_panel()` 得到日频状态。

## 上下游

| 方向 | 内容 |
|---|---|
| 上游 raw | 默认 `.data/raw/gild/cn_eq_index_members/`；补充 `.data/raw/ricequant/cn_indx_component/`、`.data/raw/ricequant/cn_indx_instrument/`、`.data/raw/ricequant/cn_cs_instrument/` |
| 转换入口 | class-base 线路: `matrix/ricequant/cn_eq_stock_universe_membership.py` → `.venv/bin/python3 -m quant_core.matrix build ricequant_cn_eq_stock_universe_1d_all_market_member` |
| 共享转换 | `quant_core.data.universe_membership` |
| 日历锚 | `.data/matrix/ricequant_cn_eq_stock_quote_1d_close.parquet` |
| 下游消费 | `quant_core.data.Universe.members_for_dates()`、`quant_core.factor.execute_factor()` |

## 限制

- 默认指数池矩阵来源于 GILD 区间事件表，按 `indate <= T < outdate` 解释成分。
- RiceQuant `index_components` 暂仅作为补充/校验源；切回主源前需补齐 2025 全指数覆盖并稳定采样频率。
- `all_market` 矩阵仍需独立建设 GILD 口径；当前标准分析的 `all_market` 不依赖 target universe matrix。
- matrix 必须全量构建；短区间验证应在消费端用 `MatrixAdapter` 切片。

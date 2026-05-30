# cn_eq_universe_membership — A 股 universe 成分矩阵

本目录是内部计算型 matrix 派生管线。它把历史股票池成分关系拆成“每个 universe 一个 matrix”的日频 0/1 面板，避免把稀疏 `index × symbol × snapshot` 关系转成 OOTV 后形成超宽 MultiIndex 列。

指数池以 RiceQuant `order_book_id` 作为全局 key，例如 `000300.XSHG`。旧别名如 `hs300` / `csi500` 仅作为 CLI 兼容输入，构建和消费都会先归一化成米筐代码。

## 使用

```bash
# 构建默认 universe: all_market + rq_cn_indx_component raw 中已有全部 index_id
.venv/bin/python3 -m data.pipeline.sources.internal.cn_eq_universe_membership.cli

# 只构建指定指数池
.venv/bin/python3 -m data.pipeline.sources.internal.cn_eq_universe_membership.cli --pools 000985.XSHG 000300.XSHG

# 覆盖已有 matrix
.venv/bin/python3 -m data.pipeline.sources.internal.cn_eq_universe_membership.cli --force
```

## 输出

```text
ricequant_cn_eq_stock_universe_1d_all_market_member
ricequant_cn_eq_stock_universe_1d_index_000985_xshg_member
ricequant_cn_eq_stock_universe_1d_index_932000_indx_member
ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member
ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member
ricequant_cn_eq_stock_universe_1d_index_000016_xshg_member
ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member
ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member
ricequant_cn_eq_stock_universe_1d_index_000510_xshg_member
```

每个 matrix 形态为 OTV dual-index，构建时把进入/退出事件按交易日历 as-of 为 `date × symbol` 日频 0/1 面板，消费端经 `MatrixAdapter.load_panel()` 得到日频状态。

## 上下游

| 方向 | 内容 |
|---|---|
| 上游 raw | `.data/raw/ricequant/cn_indx_component/`、`.data/raw/ricequant/cn_indx_instrument/`、`.data/raw/ricequant/cn_cs_instrument/` |
| 转换入口 | `build_universe_matrices.py` / `cli.py` |
| 共享转换 | `quant_core.data.universe_membership` |
| 日历锚 | `.data/matrix/ricequant_cn_eq_stock_quote_1d_close.parquet` |
| 下游消费 | `quant_core.data.Universe.members_for_dates()`、`quant_core.factor.execute_factor()` |

## 限制

- 指数池矩阵来源于米筐 `index_components` 快照；每个采样日按完整成分截面解释，再差分成进入/退出事件。
- `all_market` 矩阵来源于米筐 A 股合约快照的 `listed_date` / `de_listed_date`，仍受该 raw 不含北交所的限制。
- matrix 必须全量构建；短区间验证应在消费端用 `MatrixAdapter` 切片。

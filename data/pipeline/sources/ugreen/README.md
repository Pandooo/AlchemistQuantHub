# ugreen — 绿联 NAS level2 加工管线

NAS 上的 level2 逐笔归档 (`.data/raw/ugreen_level2`, 7z) 不可直接消费; 本目录的管线
把它加工成 parquet 落到 `.data/raw/ugreen/` (即 NAS 的 `derived/`), 那里才是正式 raw 源。

| 管线 | 产出数据集 | 说明 |
|---|---|---|
| [`l2_cancel_pair/`](l2_cancel_pair/README.md) | `cn_eq_stock_l2_unknow_cancel_pair`<br>`cn_eq_stock_l2_unknow_order_daily` | 逐笔撤单对 (事件级) + 按标的日频委托汇总 (撤单率分母) |

上游数据池运维走 `/auto-data:ugreen` (skill 源 `agent/skills/data/ugreen/`), 本目录只负责加工。

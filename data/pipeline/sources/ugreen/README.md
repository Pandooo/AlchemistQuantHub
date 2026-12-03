# ugreen — 绿联 NAS level2 加工管线

NAS 上的 level2 逐笔归档 (`.data/raw/level2_xianyu`, 7z) 不可直接消费; 本目录的管线
把它加工成 parquet 落到 `.data/raw/ugreen/` (即 NAS 的 `derived/`), 那里才是正式 raw 源。

| 管线 | 产出数据集 | 说明 |
|---|---|---|
| [`l2_cancel_pair/`](l2_cancel_pair/README.md) | `cn_eq_stock_l2_unknow_cancel_pair`<br>`cn_eq_stock_l2_unknow_order_daily` | 逐笔撤单对 (事件级) + 按标的日频委托汇总 (撤单率分母) |
| [`l2_minute_flow/`](l2_minute_flow/README.md) | `cn_eq_stock_l2_minute_flow` | 股票 × 分钟的主动买卖成交 / 新增委托 / 撤单; 上游是 AlchemistLevel2 的 al2_store 成交配对 + 撤单对 (不读 7z); **只存 NAS** |
| [`l2_tail_small_order/`](l2_tail_small_order/README.md) | `cn_eq_stock_l2_tail_taker` (现行)<br>`cn_eq_stock_l2_tail_small_order` (旧口径, 停更) | 尾盘 (14:30–15:01) 成交按 方向 × 相对收盘价 × 委托金额档 计数; 上游是 al2_store 成交配对 (SMB 按列读) |
| [`l2_minute_der/`](l2_minute_der/README.md) | `cn_eq_stock_l2_minute_der` | 通联 H2L 分钟派生指标 (逐股逐日 23 个 DER + 换手率原料); 上游是 al2_store 分钟线 (SMB 按列读) |
| [`l2_cagg/`](l2_cagg/README.md) | 快照类 `cn_eq_stock_l2c_snap_{min,auc,day,seg,px,fft}`<br>逐笔类 `cn_eq_stock_l2c_{flow_min,ord_size,trd_pair,trd_big,flow_day}`<br>第二层 `cn_eq_stock_tonglian_der_l2c` | level2 第一层细颗粒度聚合 (c 聚合): 7z 十档快照 + 全量逐笔委托 / 成交 → 股票 × 分钟 / 粗时段 / 分档的计数与求和表; **放本地** (用户 2026-11-22 裁定), 高频因子只读这一层不再反复解压 7z; 第二层 `der.py` 由它算通联 DER 逐笔 / 快照 / 竞价类日值 |

上游数据池运维走 `/auto-data:ugreen` (skill 源 `agent/skills/data/ugreen/`), 本目录只负责加工。

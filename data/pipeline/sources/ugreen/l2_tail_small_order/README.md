# l2_tail_small_order — L2 尾盘成交格子表加工管线

> **2026-11-21 SPEC 0.3.0 起现行产出是 `cn_eq_stock_l2_tail_taker`** (内部便携包口径: 单笔 < 2 万 + 主动方 + 末笔成交价作收盘; 命令 `taker-build` / `taker-monthend` / `taker-range`,
> 每日读 6 列约 20–35 秒, 约 3 MB/日)。下文描述的旧产出 `cn_eq_stock_l2_tail_small_order` (0.1.0 口径) 保留 838 天, 已停更。

> 产出数据集: `cn_eq_stock_l2_tail_small_order` (字段与已知限制见 `.data/raw/derived/cn_eq_stock_l2_tail_small_order/README.md`)

把 AlchemistLevel2 在 NAS 上的成交配对 (trade_pair) 逐日加工成**尾盘 (14:30–15:01, 含收盘集合竞价) 成交的格子计数表**:
每笔成交拆成买方 / 卖方两条记录, 按 方向 × 相对当日收盘价 × 本方委托当日累计成交金额档 × 单笔是否 < 2 万 归格,
记 成交笔数 / 去重委托数 / 股数 / 金额 / Σ股数×偏离 / Σ金额×偏离。研究项目 `factor/panyue/tonglian_factors`
(通联 LCVOLES1 / HCVOLES2 / LCPES 复现) 的第一层; 第二层 matrix 是 `matrix/ugreen/l2_tail_small_order.py`。

```
NAS al2_store/derived/trade_pair/trade_pair_<日>.parquet (1.5–1.8 GB/日)
        │  SMB 挂载 /Volumes/market 上 DuckDB 只取 6 列 (约 20 秒/日, Wi-Fi 限速)
        ▼  落 .data/tmp/<数据集>_stream/ 本地临时文件 (约 0.4 GB, 用完即删), 本地多遍扫描 (约 2 秒)
.data/raw/derived/cn_eq_stock_l2_tail_small_order/<日>.parquet + <日>.qc.json   (约 4–6 MB/日)
```

## 命令

```bash
M=data.pipeline.sources.ugreen.l2_tail_small_order.cli
.venv/bin/python3 -m $M status                              # 水位: al2_store 可加工日 / 本地已有
.venv/bin/python3 -m $M build 20250605 [--aggr]             # 单日
.venv/bin/python3 -m $M monthend 20200101 20261022 --aggr   # 只做每月最后一个交易日 (快速验证 / 月度调仓)
.venv/bin/python3 -m $M range 20200102 20261022             # 区间 (本地已有跳过)
.venv/bin/python3 -m $M push                                # 本地 → NAS derived/<数据集>/
```

`--aggr` 另写研究用表 `.data/tmp/l2tail_aggr/<日>.parquet` (多一维 主动 / 被动方, 多读两列委托时刻, 单日慢约 40%), 正式表不变。

## 性能与资源

- 瓶颈是 NAS → 本机的网络; 单进程即可 (加并发不提速, 见 l2_minute_flow)
- DuckDB 内存上限 6 GB; 内存水位 (`kern.memorystatus_level`) < 25 时暂停; 本地剩余空间 < 60 GB 时停
- 全区间 1,647 天估计约 10–14 小时

## 已知限制

- 上游成交配对有若干天部分时段缺失 (见数据集 README), 本表照原样保留, 质检文件记 尾盘成交额 / 全天成交额, matrix 层按市场把尾盘缺失日置空
- 2021-07-23 前沪市无逐笔委托流: 委托金额由成交还原 (不受影响), 但 `--aggr` 的主动方在这段沪市不可判 (记 3)

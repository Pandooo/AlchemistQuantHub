# l2_minute_flow — L2 分钟流量表加工管线

> 产出数据集: `cn_eq_stock_l2_minute_flow` (字段与已知限制见 `.data/raw/derived/cn_eq_stock_l2_minute_flow/README.md`)

把 AlchemistLevel2 在 NAS 上的成交配对与撤单对, 逐日加工成**股票 × 分钟**的主动买卖成交、新增委托、撤单 (买卖两侧) 表。

```
NAS al2_store/derived/trade_pair/trade_pair_<日>.parquet   (1.5–3 GB/日)  ┐ ssh 原样 cat 整个文件
NAS al2_store/derived/cancel_pair/cancel_pair_<日>.parquet (0.3–0.6 GB/日) ┘ 到 .data/tmp/<数据集>_stream/ (用完即删)
        │  本地 DuckDB 按列读 + 汇总 (单日约 10–45 秒, 内存上限 3 GB)
        ▼
.data/raw/derived/cn_eq_stock_l2_minute_flow/<日>.parquet + <日>.qc.json   (约 50 MB/日, 本地临时)
        │  push (rsync daemon) + 逐文件大小核对 + 抽样 md5
        ▼
NAS /volume2/market/derived/cn_eq_stock_l2_minute_flow/                    (★ 唯一存放处)
```

来源: 研究项目 `factor/panyue/xy_hf10_anomaly_dispersion` 的第一层分钟流量表 (SPEC §10.1), 2026-11-20 迁入本管线;
迁移时单日重建与研究期产出逐值一致 (2025-06-12, 123 万行 × 24 列)。研究目录的 `exploration/l2min.py` 已改为调用本管线的薄壳。

## 命令

```bash
M=data.pipeline.sources.ugreen.l2_minute_flow.cli
.venv/bin/python3 -m $M status                     # 水位: al2_store 可加工日 / NAS 已有 / 本地已有
.venv/bin/python3 -m $M update                     # ★ 日常: 补到最新 (加工 → push → 核对), 本地副本留给下游
.venv/bin/python3 -m $M build 20260316             # 单日 (只写本地)
.venv/bin/python3 -m $M range 20210723 20261022 --shard 0/2   # 区间 (多进程: 再起 --shard 1/2)
.venv/bin/python3 -m $M push                       # 本地 → NAS + 核对
.venv/bin/python3 -m $M pull 20260101 20261022     # 按日期从 NAS 下载
.venv/bin/python3 -m $M prune --dry-run            # 看哪些本地副本可删 (已在 NAS 且大小一致, 抽样 md5 全过)
.venv/bin/python3 -m $M prune
```

## 日常顺序 (数据只存 NAS)

1. `update` —— 加工 al2_store 有而 NAS 没有的日期, 推 NAS 并核对; 新日期的本地副本**保留**
2. 下游更新 —— 现行唯一消费者是 xyhf10 L2 matrix: `.venv/bin/python3 matrix/derived/xyhf10_l2_anomaly.py stage --workers 4`
   后 `.venv/bin/python3 -m quant_core.matrix update xyhf10_cn_eq_stock_l2anomaly_1d_takerbuy_onset` (它只读本地副本)
3. `prune` —— 删本地副本

下游要整段重算 (如逐日缓存口径升级) 时先 `pull` 对应区间, 算完再 `prune`。

## 性能与资源

- 瓶颈是 NAS → 本机的网络 (本机走 Wi-Fi, 总带宽 55–95 MB/s 随时段波动); 加分片不会更快 (实测 2 → 3 分片总吞吐反降)
- 单进程 DuckDB 内存上限 3 GB; 内存水位 (`kern.memorystatus_level`) < 25 时暂停; 本地剩余空间 < 60 GB 时停
- 全区间 1270 天研究期实测约 13 小时 (2–3 分片)

## 已知限制

- 上游 al2_store 有 6 天部分时段缺失 (2021-08-04 / 2021-10-25 / 2022-01-06 / 2025-09-30 / 2025-12-15 / 2026-08-26), 本表照原样保留; 详见数据集 README
- 挂到收盘既未成交也未撤的委托不在上游两表里, 新增委托覆盖约 94%
- 沪市委托流只含进簿委托, 两市新增委托 / 撤单率口径不同

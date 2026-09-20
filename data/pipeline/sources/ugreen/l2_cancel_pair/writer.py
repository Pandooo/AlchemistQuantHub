"""撤单对与日频汇总的落盘。

遵守 `.data/raw/ugreen/README.md` 的衍生产物落地契约:
一日一文件、原子写 (先 `.tmp` 再 `os.replace`)、同名伴生 `qc.json`。

## 不落纯派生列

`latency_ms` / `amount` / `filled_before_cancel` 三列可由留存列精确还原, 只占空间不带信息,
故不入库 (实测占单日 604 MB 中的 172 MB, 去掉后 384 MB, 省 36.4%):

```sql
latency_ms           = cancel_time_ms - order_time_ms
amount               = order_price * quantity / 10000        -- 元
filled_before_cancel = order_quantity - quantity
```

`date` / `exchange` 也是冗余的 (文件名即日期; 交易所可由 symbol 后缀推出), 但字典编码后
实测成本不到 0.5 MB, 删了只损可用性 (多日 glob 读取会丢日期), 故保留。

行序按 `(symbol, order_id)` 排 —— 委托号随时间自增, 这样时间列近乎有序, 压缩率明显优于
按撤单时刻排 (实测 384 MB vs 419 MB)。

两个数据集:

- ``cn_eq_stock_l2_unknow_cancel_pair``  事件级撤单对 (一行 = 一笔被撤委托)
- ``cn_eq_stock_l2_unknow_order_daily``  按标的日频汇总 —— **撤单率的分母**

分母单独成表, 是因为旧版 `wind_l2_cancel_pair` 只落了「已撤销」的委托,
分标的的委托总数不在数据里, 撤单率算不出来 (qc.json 里的 orders 是全市场日总数)。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

DATASET_PAIR = "cn_eq_stock_l2_unknow_cancel_pair"
DATASET_DAILY = "cn_eq_stock_l2_unknow_order_daily"

PAIR_SCHEMA = pa.schema([
    ("date", pa.string()),
    ("symbol", pa.string()),
    ("exchange", pa.string()),
    ("order_id", pa.int64()),
    ("direction", pa.int8()),
    ("order_type", pa.string()),
    ("order_time_ms", pa.int64()),
    ("cancel_time_ms", pa.int64()),
    ("order_price", pa.int64()),
    ("order_quantity", pa.int64()),
    ("quantity", pa.int64()),
    ("orderbook_distance_at_order", pa.int32()),
    ("orderbook_distance_at_cancel", pa.int32()),
])

# 订单对: 每笔委托一行, 是 PAIR_SCHEMA 的超集 (筛 cancel_quantity>0 即还原撤单对)。
# 设计与实测依据见 ORDER_PAIR_DESIGN.md。
DATASET_ORDER = "cn_eq_stock_l2_unknow_order_pair"

ORDER_SCHEMA = pa.schema([
    ("date", pa.string()),
    ("symbol", pa.string()),
    ("exchange", pa.string()),
    ("order_id", pa.int64()),
    ("direction", pa.int8()),
    ("order_type", pa.string()),
    ("order_time_ms", pa.int64()),
    ("order_price", pa.int64()),
    ("order_quantity", pa.int64()),         # 深=原单量 · 沪=进簿量
    ("filled_quantity", pa.int64()),
    ("filled_amount", pa.int64()),          # 价*量 累计, 0.0001 元; 不可派生
    ("fill_count", pa.int32()),
    ("first_fill_time_ms", pa.int64()),     # 无成交 -1
    ("last_fill_time_ms", pa.int64()),      # 无成交 -1
    ("immediate_filled_quantity", pa.int64()),   # 主动方在进簿毫秒内的成交量
    ("cancel_time_ms", pa.int64()),         # 未撤 -1
    ("cancel_quantity", pa.int64()),        # 未撤 0
    ("orderbook_distance_at_order", pa.int32()),
    ("orderbook_distance_at_cancel", pa.int32()),
    ("ref_price_at_order", pa.int64()),     # 下单时刻最新成交价, 开盘前 0
])

DAILY_SCHEMA = pa.schema([
    ("date", pa.string()),
    ("symbol", pa.string()),
    ("exchange", pa.string()),
    ("order_coverage", pa.string()),
    ("orders", pa.int64()),
    ("order_quantity", pa.int64()),
    ("cancels", pa.int64()),
    ("cancel_quantity", pa.int64()),
    ("cancel_buy", pa.int64()),
    ("cancel_sell", pa.int64()),
    ("trades", pa.int64()),
    ("trade_quantity", pa.int64()),
    ("trade_amount", pa.int64()),
    ("market_orders", pa.int64()),
    ("best_own_orders", pa.int64()),
    ("cancel_unmatched", pa.int64()),
    ("level_underflow", pa.int64()),
    ("max_order_price", pa.int64()),
])


def dataset_dir(raw_ugreen: Path, dataset: str) -> Path:
    d = raw_ugreen / dataset
    d.mkdir(parents=True, exist_ok=True)
    return d


def _atomic_write_parquet(table: pa.Table, dst: Path) -> None:
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    try:
        pq.write_table(table, tmp, compression="zstd", compression_level=9)
        os.replace(tmp, dst)
    except BaseException:
        tmp.unlink(missing_ok=True)     # 失败/中断不留半截 .tmp 占 NAS 空间
        raise


def _atomic_write_json(payload: dict, dst: Path) -> None:
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    try:
        tmp.write_bytes(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
        os.replace(tmp, dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def open_order_writer(raw_ugreen: Path, date: str):
    """打开订单对表的增量写入器 (写 .tmp, 收尾时才 rename)。"""
    d = dataset_dir(raw_ugreen, DATASET_ORDER)
    dst = d / f"{date}.parquet"
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    w = pq.ParquetWriter(tmp, ORDER_SCHEMA, compression="zstd", compression_level=9)
    return (dst, tmp), w


def open_pair_writer(raw_ugreen: Path, date: str):
    """打开撤单对表的增量写入器 (写 .tmp, 收尾时才 rename)。

    单日 3500 万-8000 万行不可能一次性建表 —— 改为每批写一个 row group,
    主进程内存只需容纳「当前这批」。
    """
    pair_dir = dataset_dir(raw_ugreen, DATASET_PAIR)
    dst = pair_dir / f"{date}.parquet"
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    w = pq.ParquetWriter(tmp, PAIR_SCHEMA, compression="zstd", compression_level=9)
    return (dst, tmp), w


def finish_day(raw_ugreen: Path, date: str, pair_path, daily_table: pa.Table,
               qc: dict, full_orders: bool = False) -> dict:
    """收尾: 把逐笔表 .tmp 就位, 再写日频表与质检。

    ``full_orders=True`` 时逐笔表落订单对数据集; 日频表不重写 —— 它的内容与模式无关,
    且已由撤单对管线产出, 重写只会把 ``matched`` 的语义从"撤单数"悄悄换成"委托数"。
    """
    ds = DATASET_ORDER if full_orders else DATASET_PAIR
    out: dict = {}
    if pair_path is not None:
        dst, tmp = pair_path
        os.replace(tmp, dst)
        out["pair"] = str(dst)
        out["pair_bytes"] = dst.stat().st_size
    if not full_orders:
        daily_dir = dataset_dir(raw_ugreen, DATASET_DAILY)
        p_daily = daily_dir / f"{date}.parquet"
        _atomic_write_parquet(daily_table, p_daily)
        out["daily"] = str(p_daily)
        out["daily_bytes"] = p_daily.stat().st_size
    _atomic_write_json(qc, dataset_dir(raw_ugreen, ds) / f"{date}.qc.json")
    return out


def sweep_tmp(raw_ugreen: Path) -> int:
    """清掉上次被中断留下的 .tmp (长跑前调用, 防止 NAS 被残留吃空间)。"""
    n = 0
    for ds in (DATASET_PAIR, DATASET_DAILY):
        d = raw_ugreen / ds
        if not d.is_dir():
            continue
        for f in list(d.glob("*.tmp")):
            f.unlink(missing_ok=True)
            n += 1
    return n

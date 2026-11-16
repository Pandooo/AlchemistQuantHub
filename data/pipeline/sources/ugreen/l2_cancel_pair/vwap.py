"""日内累计 VWAP 分钟线 —— 标的级 (cn_eq_stock_vwap_1m)。

★ 价格来源不是 level2, 是**米筐分钟行情** `.data/raw/ricequant/cn_cs_quote_1m/<年>.parquet`
(含 volume 成交量与 total_turnover 成交额)。日内累计 VWAP = 当日累计成交额 ÷ 当日累计成交量,
在每根分钟 bar 收盘时取值。落在 derived/ 是因为唯一消费者是 level2 撤单研究线 (用户 2026-09-17 指定)。

为什么不从 level2 逐笔成交重建 (用户问过): 归档在 NAS, 2242 天 × 4.1 GB, 实测读速 49 MB/s ——
仅 I/O 就约 35 小时, 且本机只剩 233 GB。而日内 VWAP 是**累计量**, 分钟与逐笔分辨率的差别在 0.01%
量级, 对「撤单价离 VWAP 多远」的分档没有影响。逐笔版留作可选长跑。

★ 防未来函数: 每根 bar 的 vwap_run 只用**该 bar 收盘及之前**的成交, 消费端按「撤单时刻所在分钟
已收盘的最后一根 bar」取值; 9:31 之前发生的撤单没有可用 VWAP, 由消费端单列一档, 不回填。

一行 = 一个标的一根分钟 bar:
  symbol        标的代码 (`000001.SZ` 形式)
  end_ms        该 bar 结束时刻的当日毫秒 (09:31:00 的 bar → 9*3600+31*60 秒对应的毫秒)
  vwap_run      当日累计 VWAP (元) = 累计成交额 ÷ 累计成交量
  vol_cum       当日累计成交量 (股)
  amt_cum       当日累计成交额 (元)
"""
from __future__ import annotations

import time
from pathlib import Path

import duckdb
import pyarrow as pa

from data.pipeline.sources.ugreen.l2_cancel_pair.intsec import _write_atomic

DATASET = "cn_eq_stock_vwap_1m"
MINUTE_SRC = ".data/raw/ricequant/cn_cs_quote_1m"


def build_year(year: int, *, out_root: Path, src_root: str = MINUTE_SRC,
               skip_existing: bool = True, log=print) -> int:
    """按年读分钟行情, 算日内累计 VWAP, 逐日写 parquet。返回写出的天数。"""
    src = Path(src_root) / f"{year}.parquet"
    if not src.exists():
        log(f"[vwap] {year}: 源文件不存在, 跳过")
        return 0
    out_dir = out_root / DATASET
    out_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("PRAGMA threads=3")
    t0 = time.time()
    days = [r[0] for r in con.execute(
        f"SELECT DISTINCT strftime(datetime, '%Y%m%d') d FROM read_parquet('{src}') ORDER BY d").fetchall()]
    if skip_existing:
        days = [d for d in days if not (out_dir / f"{d}.parquet").exists()]
    if not days:
        log(f"[vwap] {year}: 无待建日期")
        return 0
    log(f"[vwap] {year}: 待建 {len(days)} 天")
    n = 0
    for k, d in enumerate(days, 1):
        q = f"""
        SELECT secu_code AS symbol,
               CAST(date_part('hour', datetime) * 3600000 + date_part('minute', datetime) * 60000 AS INTEGER) AS end_ms,
               CAST(SUM(total_turnover) OVER w / NULLIF(SUM(volume) OVER w, 0) AS DOUBLE) AS vwap_run,
               CAST(SUM(volume) OVER w AS DOUBLE) AS vol_cum,
               CAST(SUM(total_turnover) OVER w AS DOUBLE) AS amt_cum
        FROM read_parquet('{src}')
        WHERE strftime(datetime, '%Y%m%d') = '{d}'
        WINDOW w AS (PARTITION BY secu_code ORDER BY datetime ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
        ORDER BY symbol, end_ms
        """
        tbl = pa.Table.from_batches(list(con.execute(q).fetch_record_batch()))
        _write_atomic(tbl, out_dir / f"{d}.parquet")
        n += 1
        if k % 40 == 0 or k == len(days):
            el = time.time() - t0
            log(f"[vwap] {year} {k}/{len(days)} {d} 行 {tbl.num_rows:,} 用时 {el:.0f}s ({el/k:.2f}s/天)")
    return n

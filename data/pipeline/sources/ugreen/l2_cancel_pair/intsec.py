"""撤单整数秒间隔日频计数 (cn_eq_stock_l2_unknow_cancel_intsec) — 从撤单配对明细聚合。

一行 = 一个标的一个交易日:
- 全部方向: `cancels_total` / `cancels_le10s` / `sec_01..sec_30` (间隔恰好 = N×1000 ms 的撤单笔数)
- 按方向拆分 (2026-09-11 补): `*_buy` / `*_sell` 同名列, `direction=+1` 为买单撤单, `-1` 为卖单撤单
- 分母: `order_count` (日频委托汇总表的 `orders`), 两市口径不同 (沪市只含进簿委托), 见数据集 README
- 已成交笔数 (2026-09-13 补): `fillcnt_*` = 撤单前**已有成交**的订单笔数 (order_quantity > quantity),
  与 `sec_*` 笔数列同量纲, 供「已成交笔数强度 / 买卖失衡 / 净成交」三个统计量使用
- 群体特征 (2026-09-14 补): `coh_*` —— 按「委托金额档 × 该档的特征撤单时刻」交叉计数。
  时刻集合由全市场直方图的抬升倍数实测确定 (见 COHORT 定义), 不是先验假设。
- 金额 (2026-09-12 补): `amt_*` = 被撤订单的委托金额, `fill_*` = 这些订单**撤单前已成交**的金额
  (= 委托价 × (order_quantity − quantity))。两者都有 全部 / `_buy` / `_sell` 三套, 与笔数列同构;
  档位只做 10 秒内各秒 + `le10s` + `total`, 单位元。
  ★ 委托价对市价/本方最优委托是交易所填的占位价 (深市为涨跌停价), 故金额是量级参考而非精确成交额

时间戳分辨率 10 ms, 整数秒尖峰是单格 delta, 不设容差。标的聚合用 pyarrow 字典编码 (C 层哈希),
不用 np.unique (8000 万条 Python 字符串排序单日数十秒)。读盘 (NAS SMB 单流 ~70 MB/s, 约 9 s/天)
与计算 (~1 s/天) 用一条预读线程重叠; NAS 端并发读是负收益, 不开多流。
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

__all__ = ["INTSEC_DATASET", "SECS", "aggregate_day", "build_intsec_range", "intsec_columns"]

INTSEC_DATASET = "cn_eq_stock_l2_unknow_cancel_intsec"
PAIR_DATASET = "cn_eq_stock_l2_unknow_cancel_pair"
DAILY_DATASET = "cn_eq_stock_l2_unknow_order_daily"
SECS = list(range(1, 31))
PAIR_COLS = ["symbol", "direction", "order_time_ms", "cancel_time_ms",
             "order_price", "order_quantity", "quantity"]
AMT_SECS = list(range(1, 11))          # 金额只做 10 秒内, 再往后量级可忽略
BUY, SELL = 1, -1


def intsec_columns() -> list[str]:
    """落表列序 (旧 37 列在前保持不变, 方向拆分列追加在后)。"""
    base = ["date", "symbol", "cancels_total", "cancels_le10s", *[f"sec_{s:02d}" for s in SECS],
            "order_count", "exchange", "order_coverage"]
    extra = []
    for side in ("buy", "sell"):
        extra += [f"cancels_total_{side}", f"cancels_le10s_{side}", *[f"sec_{s:02d}_{side}" for s in SECS]]
    money = list(COHORT_COLS) + list(SESSION_COLS)
    for pre in ("amt", "fill", "fillcnt"):
        for suf in ("", "_buy", "_sell"):
            money += [f"{pre}_total{suf}", f"{pre}_le10s{suf}",
                      *[f"{pre}_{s:02d}{suf}" for s in AMT_SECS]]
    return base + extra + money


def _counts(inv: np.ndarray, lat: np.ndarray, mask: np.ndarray, ns: int, suffix: str) -> dict[str, pa.Array]:
    m_inv = inv[mask]
    m_lat = lat[mask]
    out = {
        f"cancels_total{suffix}": pa.array(np.bincount(m_inv, minlength=ns)),
        f"cancels_le10s{suffix}": pa.array(np.bincount(m_inv[m_lat <= 10_000], minlength=ns)),
    }
    for s in SECS:
        out[f"sec_{s:02d}{suffix}"] = pa.array(np.bincount(m_inv[m_lat == s * 1000], minlength=ns))
    return out


# 群体特征 (2026-09-14): 委托金额档 × 该档的特征撤单时刻。时刻集合由 1509 天全市场直方图的
# 实测抬升倍数选出, 并经用户 2026-09-14 两轮判读定稿:
#   tiny_m369     小单 <4 万      3/6/9 秒精确格        抬升 5.03x, 特异性 2.37 五档最高
#   tiny_quarter  小单 <4 万      1/4 秒 (不含半秒)     抬升仅 1.7x 但**只有小单有** (2023 年起特异性 1.21-1.61)
#   small_int     中小单 4-20 万  1-9 整数秒精确格      5/10 秒前五年比其它整数秒弱一半, 故用整数秒整体
#   midbig_half   中+大单 20-500万 半秒非整秒          半秒节拍抬升 2.4-2.9x
#   huge_m369w    超大单 >=500 万  3/6/9 秒起 500ms 窗口 单子厚故撤单动作滞后; 窗口比精确格多 12-28 倍笔数
#   minute        全部            5/10/15/20/30 分钟    30 分钟格 2025 年抬升 41x、2026 年 59x
#   subhalf       全部            前半秒 (<500 ms)      各档占比 1.4%-19.4%, 快撤总量
COHORT_EDGES = (4e4, 2e5, 1e6, 5e6)          # 小 | 中小 | 中 | 大 | 超大
COHORT_EXACT = {                              # 精确落格 (10 ms 分辨率, 无容差)
    "tiny_m369":   (3000, 6000, 9000),
    "tiny_quarter": tuple(t for t in range(250, 10_000, 250) if t % 500),
    "small_int":   tuple(range(1000, 10_000, 1000)),
    "midbig_half": tuple(t for t in range(500, 10_000, 500) if t % 1000),
    "minute":      tuple(m * 60_000 for m in (5, 10, 15, 20, 30)),
}
COHORT_WINDOW = {                             # 半开区间 [lo, hi) 毫秒
    "huge_m369w": tuple((t, t + 500) for t in (3000, 6000, 9000)),
    "subhalf":    ((0, 500),),
    # 前半秒按体量拆开 (2026-09-15): 前半秒快撤是高频私募的指纹, 但不同体量的参与者不是一拨人,
    # 拆开才能看出哪一档在贡献信息
    "subhalf_tiny":  ((0, 500),),
    "subhalf_small": ((0, 500),),
    "subhalf_mid":   ((0, 500),),
    "subhalf_big":   ((0, 500),),
    "subhalf_huge":  ((0, 500),),
    # 大单+特大单 (≥100 万) 的 3/6/9 秒, 含前后各 0.5 秒容差 —— 单子厚, 撤单动作可能提前挂起
    # 也可能滞后发出, 单向窗口会漏掉一半
    "bighuge_m369pm": tuple((t - 500, t + 500) for t in (3000, 6000, 9000)),
}
COHORT_BAND = {"tiny_m369": 0, "tiny_quarter": 0, "small_int": 1, "midbig_half": (2, 3),
               "huge_m369w": 4, "minute": None, "subhalf": None,
               "subhalf_tiny": 0, "subhalf_small": 1, "subhalf_mid": 2,
               "subhalf_big": 3, "subhalf_huge": 4, "bighuge_m369pm": (3, 4)}
COHORT_KEYS = (*COHORT_EXACT, *COHORT_WINDOW)
COHORT_COLS = [*[f"coh_{k}" for k in COHORT_KEYS], "coh_tiny_all", "coh_small_all",
               "coh_midbig_all", "coh_huge_all"]

# 时段拆分 (2026-09-15): 按**下单时刻**分段, 问的是"这批单什么时候挂的"。
# 机构受合规与冲击成本约束通常压缩尾盘下单, 高频策略相反 —— 尾盘薄流动性正是其活跃区。
# 广发唯一在四个域都稳的因子就是「尾盘减开盘笔数占比」, 时段结构本身是区分参与者的维度,
# 单纯的撤单密度不是。这里落到标的级, 使同类构造可以在本地复算并追溯逻辑。
_HMS = lambda h, m: (h * 3600 + m * 60) * 1000
SESSIONS = (("auc", _HMS(9, 15), _HMS(9, 30)),      # 开盘集合竞价
            ("open", _HMS(9, 30), _HMS(10, 0)),     # 开盘 30 分钟
            ("mid", _HMS(10, 0), _HMS(14, 30)),     # 盘中
            ("close", _HMS(14, 30), _HMS(15, 0) + 1))  # 尾盘 30 分钟
SESSION_COLS = ([f"sess_{k}_cnt" for k, _, _ in SESSIONS]
                + [f"sess_{k}_amt" for k, _, _ in SESSIONS]
                + [f"sess_{k}_sub500" for k in ("open", "mid", "close")])


def _sessions(inv: np.ndarray, ot: np.ndarray, lat: np.ndarray, amt: np.ndarray,
              ns: int) -> dict[str, pa.Array]:
    """按下单时刻分段统计: 笔数 / 委托额 / 其中前半秒快撤笔数。"""
    out: dict[str, pa.Array] = {}
    sub = (lat >= 0) & (lat < 500)
    for key, lo, hi in SESSIONS:
        m = (ot >= lo) & (ot < hi)
        out[f"sess_{key}_cnt"] = pa.array(np.bincount(inv[m], minlength=ns))
        out[f"sess_{key}_amt"] = pa.array(np.bincount(inv[m], weights=amt[m], minlength=ns))
        if key != "auc":
            k = m & sub
            out[f"sess_{key}_sub500"] = pa.array(np.bincount(inv[k], minlength=ns))
    return out


def _band_mask(band: np.ndarray, b) -> np.ndarray:
    if b is None:
        return np.ones(len(band), bool)
    return np.isin(band, b) if isinstance(b, tuple) else band == b


def _cohorts(inv: np.ndarray, lat: np.ndarray, band: np.ndarray, ns: int) -> dict[str, pa.Array]:
    """按金额档 × 特征时刻/窗口计数 + 各档总撤单数 (做分母用)。"""
    out: dict[str, pa.Array] = {}
    for key, ms_set in COHORT_EXACT.items():
        m = _band_mask(band, COHORT_BAND[key]) & np.isin(lat, np.asarray(ms_set, dtype=lat.dtype))
        out[f"coh_{key}"] = pa.array(np.bincount(inv[m], minlength=ns))
    for key, wins in COHORT_WINDOW.items():
        m = _band_mask(band, COHORT_BAND[key])
        hit = np.zeros(len(lat), bool)
        for lo, hi in wins:
            hit |= (lat >= lo) & (lat < hi)
        out[f"coh_{key}"] = pa.array(np.bincount(inv[m & hit], minlength=ns))
    for name, b in (("tiny", 0), ("small", 1), ("midbig", (2, 3)), ("huge", 4)):
        out[f"coh_{name}_all"] = pa.array(np.bincount(inv[_band_mask(band, b)], minlength=ns))
    return out



def _amounts(inv: np.ndarray, lat: np.ndarray, w: np.ndarray, mask: np.ndarray,
             ns: int, prefix: str, suffix: str) -> dict[str, pa.Array]:
    """按撤单档汇总金额 (元)。w 为逐笔金额权重, mask 选方向; bincount 的 weights 走 C 层累加。"""
    m_inv, m_lat, m_w = inv[mask], lat[mask], w[mask]
    le10 = m_lat <= 10_000
    out = {
        f"{prefix}_total{suffix}": pa.array(np.bincount(m_inv, weights=m_w, minlength=ns)),
        f"{prefix}_le10s{suffix}": pa.array(np.bincount(m_inv[le10], weights=m_w[le10], minlength=ns)),
    }
    for s in AMT_SECS:
        k = m_lat == s * 1000
        out[f"{prefix}_{s:02d}{suffix}"] = pa.array(np.bincount(m_inv[k], weights=m_w[k], minlength=ns))
    return out


def aggregate_day(date: str, pair_table: pa.Table, daily_path: Path | None) -> pa.Table:
    """单日聚合: 撤单配对 (4 列) → 每标的整数秒计数 (全部 + 买 + 卖) + 委托分母。"""
    lat = pair_table.column("cancel_time_ms").to_numpy() - pair_table.column("order_time_ms").to_numpy()
    direction = pair_table.column("direction").to_numpy()
    sd = pc.dictionary_encode(pair_table.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype(np.int64)
    uniq = sd.dictionary.to_pylist()
    ns = len(uniq)
    all_mask = np.ones(len(lat), dtype=bool)
    cols: dict[str, pa.Array] = {"date": pa.array([date] * ns), "symbol": pa.array(uniq)}
    cols.update(_counts(inv, lat, all_mask, ns, ""))
    tbl = pa.table(cols)

    # 分母 + 交易所 + 委托口径: 来自日频委托汇总表 (同日同标的)
    if daily_path is not None and daily_path.exists():
        daily = pq.read_table(daily_path, columns=["symbol", "orders", "exchange", "order_coverage"])
        daily = daily.rename_columns(["symbol", "order_count", "exchange", "order_coverage"])
        tbl = tbl.join(daily, keys="symbol", join_type="left outer")
    else:
        tbl = tbl.append_column("order_count", pa.nulls(ns, pa.int64()))
        tbl = tbl.append_column("exchange", pa.nulls(ns, pa.string()))
        tbl = tbl.append_column("order_coverage", pa.nulls(ns, pa.string()))

    # 方向拆分 (join 可能改变行序, 用 symbol 对齐)
    order = pc.index_in(tbl.column("symbol"), pa.array(uniq)).to_numpy()
    side_cols: dict[str, pa.Array] = {}
    for side, suffix in ((BUY, "_buy"), (SELL, "_sell")):
        part = _counts(inv, lat, direction == side, ns, suffix)
        for k, v in part.items():
            side_cols[k] = pa.array(v.to_numpy()[order])
    for k, v in side_cols.items():
        tbl = tbl.append_column(k, v)

    # 金额: 委托额 与 撤单前已成交额 (order_quantity − quantity 即撤单前成交的部分)
    px = pair_table.column("order_price").to_numpy().astype("float64") / 1e4
    qty = pair_table.column("order_quantity").to_numpy().astype("float64")
    cancelled = pair_table.column("quantity").to_numpy().astype("float64")
    filled = np.maximum(qty - cancelled, 0.0)
    has_fill = (filled > 0).astype("float64")          # 撤单前已有成交的订单 → 计数权重
    for prefix, w in (("amt", px * qty), ("fill", px * filled), ("fillcnt", has_fill)):
        for suffix, mask in (("", all_mask), ("_buy", direction == BUY), ("_sell", direction == SELL)):
            for k, v in _amounts(inv, lat, w, mask, ns, prefix, suffix).items():
                tbl = tbl.append_column(k, pa.array(v.to_numpy()[order]))
    # 群体特征: 委托金额档 × 特征时刻
    band = np.digitize(px * qty, np.asarray(COHORT_EDGES), right=False)
    for k, v in _cohorts(inv, lat, band, ns).items():
        tbl = tbl.append_column(k, pa.array(v.to_numpy()[order]))
    ot = pair_table.column("order_time_ms").to_numpy()
    for k, v in _sessions(inv, ot, lat, px * qty, ns).items():
        tbl = tbl.append_column(k, pa.array(v.to_numpy()[order]))
    tbl = tbl.select(intsec_columns())
    return tbl.sort_by("symbol")


def _write_atomic(table: pa.Table, path: Path) -> None:
    """原子落盘; 在 SMB 挂载上退回「先删再改名」。

    `.data/raw/ugreen` 是指向绿联 NAS 的软链接, 写入实际走 SMB。SMB 不支持覆盖式 rename ——
    目标文件存在且被任何一端持有时 `os.replace` 抛 Errno 16 (Resource busy), 在本地 APFS 上
    则完全正常。并发读同一卷时必现。退路只损失"覆盖瞬间"的原子性 (窗口 < 1ms),
    目标此时是上一轮的旧文件, 崩溃最坏是丢这一天需重算, 不会产生半截文件。
    """
    import errno
    import time as _time
    BUSY = (errno.EBUSY, errno.ENOTEMPTY, errno.EPERM, errno.EACCES)
    tmp = path.with_name(path.name + ".tmp")
    pq.write_table(table, tmp, compression="zstd", compression_level=9)
    last: OSError | None = None
    for attempt in range(6):                       # 0/1/2/4/8/16 秒退避, 合计约 31 秒
        try:
            os.replace(tmp, path)
            return
        except OSError as exc:
            if exc.errno not in BUSY:
                raise
            last = exc
            try:
                path.unlink(missing_ok=True)       # 覆盖式 rename 不行就先删; 删也可能被锁
            except OSError:
                pass
            _time.sleep(2 ** attempt if attempt else 0)
    raise RuntimeError(
        f"{path.name}: SMB 目标被锁 {last}. 常见成因是上一轮进程被 SIGKILL, "
        f"客户端没发 close, NAS 端锁要等超时; 等几分钟或重挂 /Volumes/market 后重试"
    ) from last


def build_intsec_range(
    days: Iterable[str],
    *,
    raw_root: Path,
    out_root: Path | None = None,
    progress_every: int = 20,
    log=print,
) -> list[dict]:
    """按日重建整数秒计数表 (覆盖写, 原子替换)。返回逐日摘要。"""
    pair_dir = raw_root / PAIR_DATASET
    daily_dir = raw_root / DAILY_DATASET
    out_dir = (out_root or raw_root) / INTSEC_DATASET
    out_dir.mkdir(parents=True, exist_ok=True)
    days = [d for d in days if (pair_dir / f"{d}.parquet").exists()]
    if not days:
        return []
    io = ThreadPoolExecutor(max_workers=1)
    pending = io.submit(pq.read_table, pair_dir / f"{days[0]}.parquet", columns=PAIR_COLS)
    rows: list[dict] = []
    t0 = time.time()
    for k, d in enumerate(days, 1):
        t = pending.result()
        if k < len(days):
            pending = io.submit(pq.read_table, pair_dir / f"{days[k]}.parquet", columns=PAIR_COLS)
        tbl = aggregate_day(d, t, daily_dir / f"{d}.parquet")
        _write_atomic(tbl, out_dir / f"{d}.parquet")
        buy = pc.sum(tbl.column("cancels_total_buy")).as_py()
        sell = pc.sum(tbl.column("cancels_total_sell")).as_py()
        rows.append({"date": d, "symbols": tbl.num_rows, "pairs": t.num_rows, "buy": buy, "sell": sell,
                     "order_count_missing": int(pc.sum(pc.is_null(tbl.column("order_count"))).as_py() or 0)})
        if k % progress_every == 0 or k == len(days):
            el = time.time() - t0
            log(f"  [{k}/{len(days)}] {d} 标的 {tbl.num_rows} 撤单 {t.num_rows:,} (买 {buy:,} / 卖 {sell:,})  "
                f"{el:.0f}s  ETA {el / k * (len(days) - k) / 60:.1f}min")
    io.shutdown(wait=True)
    return rows

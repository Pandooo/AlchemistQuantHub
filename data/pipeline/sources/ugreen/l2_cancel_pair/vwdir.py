"""撤单 方向 × 时段 × 体量 × VWAP距离 交叉表 —— 标的级 (cn_eq_stock_l2_unknow_cancel_vwdir)。

用户 2026-09-18 指定的网格底表。与已有 `..._cancel_vwapband` 的三点不同:
  1. **加买卖方向** (direction = +1 买 / −1 卖), 用于总/买/卖/净买单/买卖失衡五种撤单口径
  2. 体量档沿用原表 (4 / 20 / 100 / 500 万), 消费端把 100–500 万与 ≥500 万合并成「大单 >100 万」
  3. **VWAP 距离取绝对值** 分四档 (原表是带符号七档)

偏离 `d = (委托价 − 撤单时刻的日内累计 VWAP) ÷ 该 VWAP`。
**防未来函数**: VWAP 取「撤单时刻所在分钟**已收盘**的最后一根 bar」的累计值 (来自 cn_eq_stock_vwap_1m);
撤单发生在 09:31 之前时当日尚无已收盘 bar, 归 `nv` 档, **不用后面的数据回填**。

一行 = 一个标的一个交易日, 列 = 方向 (2) × 时段 (4) × 体量 (5) × 距离档 (5) × 指标 (3) = 600 列:
  方向: b 买 / s 卖
  时段 (按**下单时刻**): auc 9:15–9:30 / open 9:30–10:00 / mid 10:00–14:30 / close 14:30–15:00
  体量 (委托价 × 原始委托量, 与 sessband 同档): tiny <4 万 / small 4–20 万 / mid 20–100 万 / big 100–500 万 / huge ≥500 万
         —— 消费端把 big + huge 合并成「大单 >100 万」, 故网格上是四档
  距离档 (|d|): d0 ≤0.1% / d1 0.1–0.3% / d2 0.3–1% / d3 >1% / nv 无 VWAP
  指标: c 笔数 / a 被撤订单委托金额 (元, 委托价 × **原始委托量**) / q 撤单金额 (元, 委托价 × **实际撤单量**)
        —— a 与 q 的差就是「撤单前已成交」那部分; 实测部分撤单占 2.4–3.5%, 大单档高达 22.3% (金额比 92.1%)

列名形如 `b_open_tiny_d0_c`。五档相加 = 该 方向×时段×体量 的全部撤单笔数。
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Iterable

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from data.pipeline.sources.ugreen.l2_cancel_pair.intsec import COHORT_EDGES, PAIR_DATASET, _write_atomic
from data.pipeline.sources.ugreen.l2_cancel_pair.sessband import SESSIONS
from data.pipeline.sources.ugreen.l2_cancel_pair.vwap import DATASET as VWAP_DATASET

DATASET = "cn_eq_stock_l2_unknow_cancel_vwdir"
PAIR_COLS = ["symbol", "direction", "order_time_ms", "cancel_time_ms", "order_price", "order_quantity", "quantity"]
DIRS = ("b", "s")                                        # +1 买 / −1 卖
VOLS = ("tiny", "small", "mid", "big", "huge")           # 与 sessband 同档: <4万 / 4–20万 / 20–100万 / 100–500万 / ≥500万
                                                          # 消费端把 big + huge 合并成「大单 >100 万」(用户 2026-09-18 指定)
DISTS = ("d0", "d1", "d2", "d3", "nv")
DIST_EDGES = np.array([0.001, 0.003, 0.01])               # |d| 0.1% / 0.3% / 1%
ND_, NV_, NS_, NDIR = len(DISTS), len(VOLS), len(SESSIONS), len(DIRS)
NKEY = NDIR * NS_ * NV_ * ND_                             # 160

# ── 细分距离档 (2026-09-19 追加, 用户「继续细化 vwap 距离」) ────────────────────
# 与上面的 d0..d3 **并存**, 不改动原档的含义 —— 原档已被 848 个因子的 matrix 消费。
# 边界按 A 股实测分位数定 (小单 |偏离| 中位 0.87% / 75分位 1.73% / 90分位 3.22% / 95分位 4.81%):
# 原来的 >1% 一档装了 40–45% 的样本、跨度 1%~100%+, 信息被压扁在里面。
# 体量只留 消费端实际要用的两档: tiny (≤4万) 与 vx (>100万, 即 big+huge 合并)。
FINE = ("f0", "f1", "f2", "f3", "f4", "f5", "f6", "f7", "fnv")
FINE_EDGES = np.array([0.001, 0.003, 0.005, 0.01, 0.02, 0.04, 0.08])   # 0.1/0.3/0.5/1/2/4/8 %
FVOLS = ("tiny", "vx")
NF_, NFV_ = len(FINE), len(FVOLS)
NFKEY = NDIR * NS_ * NFV_ * NF_

# ── 高频撤单族 (2026-09-19 追加, 用户「撤单维度增加十秒以内高频撤单」) ──────────
# 与 FINE 同结构, 但只统计 **存活 ≤ 10 秒** 的撤单 (cancel_time − order_time ≤ 10000 ms)。
# 列名前缀 h, 例 `b_open_tiny_h3_c`。10 秒口径与 survival 表的前两档 (<1秒 + 1–10秒) 对齐。
# 不变量: 同 方向/时段/体量/距离/指标 下, h 族 ≤ f 族 (高频是全部撤单的子集)。
# ★ 与 survival 表对账会差约 0.27%, 这是**边界归属**不是 bug: survival 用 np.digitize 把
#   存活恰好 10.000 秒的归进下一档 (s10_30), 本族按「十秒以内含边界」收进来。实测 20250605
#   小单存活恰好 10.000 秒有 22,816 笔 = ≤10秒总量的 0.2724%, 与两表差值 0.2732% 吻合。
#   这批整 10 秒是算法节拍的真实聚集, 不应丢弃。
HF = tuple(f"h{i}" for i in range(len(FINE)))
HF_MAX_MS = 10_000

# ── 存活档 × 距离时点 七族 (2026-09-19 追加, 用户三条要求的前两条) ──────────────
# 用户在第四轮报告里挑中「全部撤单·全天·小单·偏离>2%·占全天撤单比」, 要求:
#   ① 把「全部撤单」换成 10秒–1分 / 1–5分 / 5–30分 三个存活档
#   ② 把距离的测量时点从撤单时刻换成下单时刻
# 两条合并成一趟扫表: ② 单独做不划算 —— 实测 ≤10 秒的撤单两个时点 99.6–100% 落在同一距离档,
#   只有长存活档才有区分度 (>10 分钟那档有 27% 会换档), 而长存活档正是 ① 要建的。
# 列名的距离 token 不能含下划线 (消费端按 5 段解析):
#   g{band}{dist} = 撤单时刻距离, band 1/2/3 对应三个存活档
#   k{band}{dist} = 下单时刻距离, band 0 表示不限存活 (全部撤单, 做时点对照)
SURV_BANDS = ((10_000, 60_000), (60_000, 300_000), (300_000, 1_800_000))   # 10秒–1分 / 1–5分 / 5–30分
GBANDS = tuple(f"g{b}{i}" for b in (1, 2, 3) for i in range(len(FINE)))
KBANDS = tuple(f"k{b}{i}" for b in (0, 1, 2, 3) for i in range(len(FINE)))
COLUMNS = ["date", "symbol",
           *[f"{d}_{s}_{v}_{t}_{m}" for d in DIRS for s, _, _ in SESSIONS for v in VOLS for t in DISTS for m in ("c", "a", "q")],
           *[f"{d}_{s}_{v}_{t}_{m}" for d in DIRS for s, _, _ in SESSIONS for v in FVOLS for t in FINE for m in ("c", "a", "q")],
           *[f"{d}_{s}_{v}_{t}_{m}" for d in DIRS for s, _, _ in SESSIONS for v in FVOLS for t in HF for m in ("c", "a", "q")],
           *[f"{d}_{s}_{v}_{t}_{m}" for d in DIRS for s, _, _ in SESSIONS for v in FVOLS
             for t in (*GBANDS, *KBANDS) for m in ("c", "a")]]


def _vwap_lookup(sym_codes, inv, times, vwap_tbl):
    """撤单时刻所在分钟已收盘的最后一根 bar 的累计 VWAP; 无可用 bar 返回 NaN。"""
    vs = np.asarray(vwap_tbl.column("symbol").to_pylist())
    ve = vwap_tbl.column("end_ms").to_numpy().astype("int64")
    vv = vwap_tbl.column("vwap_run").to_numpy().astype("float64")
    grid = np.unique(ve)
    code_to_i = {c: i for i, c in enumerate(sym_codes)}
    vsi = np.fromiter((code_to_i.get(c, -1) for c in vs), dtype="int64", count=len(vs))
    keep = vsi >= 0
    gi = np.searchsorted(grid, ve[keep])
    dense = np.full((len(sym_codes), len(grid)), np.nan)
    dense[vsi[keep], gi] = vv[keep]
    mask = np.isnan(dense)
    idx = np.where(~mask, np.arange(dense.shape[1])[None, :], 0)
    np.maximum.accumulate(idx, axis=1, out=idx)
    dense = dense[np.arange(dense.shape[0])[:, None], idx]
    bi = np.searchsorted(grid, times, side="right") - 1
    out = np.full(len(times), np.nan)
    good = bi >= 0
    out[good] = dense[inv[good], bi[good]]
    return out


def aggregate_day(date: str, pair: pa.Table, vwap_tbl: pa.Table) -> pa.Table:
    ot = pair.column("order_time_ms").to_numpy().astype("int64")
    ct = pair.column("cancel_time_ms").to_numpy().astype("int64")
    px = pair.column("order_price").to_numpy().astype("float64") / 1e4
    amt = px * pair.column("order_quantity").to_numpy().astype("float64")      # 委托金额 (分档依据)
    camt = px * pair.column("quantity").to_numpy().astype("float64")           # 撤单金额 (实际撤掉的部分)
    dirn = pair.column("direction").to_numpy().astype("int64")
    vol = np.digitize(amt, np.asarray(COHORT_EDGES), right=False)  # 0..4
    sd = pc.dictionary_encode(pair.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype("int64")
    uniq = sd.dictionary.to_pylist()
    ns = len(uniq)

    sess = np.full(len(ot), -1, dtype="int64")
    for si, (_, lo, hi) in enumerate(SESSIONS):
        sess[(ot >= lo) & (ot < hi)] = si
    ok = (ct >= ot) & (sess >= 0) & (np.abs(dirn) == 1)

    vw = _vwap_lookup(uniq, inv, ct, vwap_tbl)
    with np.errstate(invalid="ignore", divide="ignore"):
        d = np.abs((px - vw) / vw)
    dist = np.where(np.isfinite(d), np.digitize(np.where(np.isfinite(d), d, 0.0), DIST_EDGES, right=True), ND_ - 1)
    di = (dirn < 0).astype("int64")                                 # 0=买, 1=卖

    key = (((di * NS_ + sess) * NV_ + vol) * ND_ + dist)
    full = inv * NKEY + np.where(ok, key, 0)
    cnt = np.bincount(full[ok], minlength=ns * NKEY).reshape(ns, NDIR, NS_, NV_, ND_)
    asum = np.bincount(full[ok], weights=amt[ok], minlength=ns * NKEY).reshape(ns, NDIR, NS_, NV_, ND_)
    qsum = np.bincount(full[ok], weights=camt[ok], minlength=ns * NKEY).reshape(ns, NDIR, NS_, NV_, ND_)

    # 细分距离档: 体量收敛为 tiny / vx(big+huge), 距离用 FINE_EDGES 重切
    fvol = np.full(len(vol), -1, dtype="int64")
    fvol[vol == 0] = 0                       # tiny
    fvol[vol >= 3] = 1                       # vx = big + huge
    fdist = np.where(np.isfinite(d),
                     np.digitize(np.where(np.isfinite(d), d, 0.0), FINE_EDGES, right=True),
                     NF_ - 1)
    fok = ok & (fvol >= 0)
    fkey = (((di * NS_ + sess) * NFV_ + np.maximum(fvol, 0)) * NF_ + fdist)
    ffull = inv * NFKEY + np.where(fok, fkey, 0)
    fcnt = np.bincount(ffull[fok], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)
    fasum = np.bincount(ffull[fok], weights=amt[fok], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)
    fqsum = np.bincount(ffull[fok], weights=camt[fok], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)

    # 高频族: 在细分档的键上再加一道「存活 ≤ 10 秒」的筛选
    hok = fok & ((ct - ot) <= HF_MAX_MS)
    hcnt = np.bincount(ffull[hok], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)
    hasum = np.bincount(ffull[hok], weights=amt[hok], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)
    hqsum = np.bincount(ffull[hok], weights=camt[hok], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)

    # 七族: 撤单时刻三档 (g1/g2/g3) + 下单时刻四族 (k0 不限存活, k1/k2/k3 三档)
    life = ct - ot
    vw_o = _vwap_lookup(uniq, inv, ot, vwap_tbl)
    with np.errstate(invalid="ignore", divide="ignore"):
        d_o = np.abs((px - vw_o) / vw_o)
    odist = np.where(np.isfinite(d_o),
                     np.digitize(np.where(np.isfinite(d_o), d_o, 0.0), FINE_EDGES, right=True),
                     NF_ - 1)
    extra = {}
    def _fam(tok_base, dist_idx, mask):
        key = (((di * NS_ + sess) * NFV_ + np.maximum(fvol, 0)) * NF_ + dist_idx)
        full_ = inv * NFKEY + np.where(mask, key, 0)
        cnt_ = np.bincount(full_[mask], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)
        amt_ = np.bincount(full_[mask], weights=amt[mask], minlength=ns * NFKEY).reshape(ns, NDIR, NS_, NFV_, NF_)
        extra[tok_base] = (cnt_, amt_)
    for bi, (lo, hi) in enumerate(SURV_BANDS, start=1):
        band = fok & (life > lo) & (life <= hi)
        _fam(f"g{bi}", fdist, band)          # 撤单时刻距离
        _fam(f"k{bi}", odist, band)          # 下单时刻距离
    _fam("k0", odist, fok)                   # 不限存活, 下单时刻 (时点对照)

    cols: dict[str, pa.Array] = {"date": pa.array([date] * ns), "symbol": pa.array(uniq)}
    for dj, dn in enumerate(DIRS):
        for si, (s, _, _) in enumerate(SESSIONS):
            for vi, v in enumerate(VOLS):
                for ti, t in enumerate(DISTS):
                    cols[f"{dn}_{s}_{v}_{t}_c"] = pa.array(cnt[:, dj, si, vi, ti])
                    cols[f"{dn}_{s}_{v}_{t}_a"] = pa.array(asum[:, dj, si, vi, ti])
                    cols[f"{dn}_{s}_{v}_{t}_q"] = pa.array(qsum[:, dj, si, vi, ti])
    for dj, dn in enumerate(DIRS):
        for si, (sname, _, _) in enumerate(SESSIONS):
            for vi, v in enumerate(FVOLS):
                for ti, t in enumerate(FINE):
                    cols[f"{dn}_{sname}_{v}_{t}_c"] = pa.array(fcnt[:, dj, si, vi, ti])
                    cols[f"{dn}_{sname}_{v}_{t}_a"] = pa.array(fasum[:, dj, si, vi, ti])
                    cols[f"{dn}_{sname}_{v}_{t}_q"] = pa.array(fqsum[:, dj, si, vi, ti])
    for dj, dn in enumerate(DIRS):
        for si, (sname, _, _) in enumerate(SESSIONS):
            for vi, v in enumerate(FVOLS):
                for ti, t in enumerate(HF):
                    cols[f"{dn}_{sname}_{v}_{t}_c"] = pa.array(hcnt[:, dj, si, vi, ti])
                    cols[f"{dn}_{sname}_{v}_{t}_a"] = pa.array(hasum[:, dj, si, vi, ti])
                    cols[f"{dn}_{sname}_{v}_{t}_q"] = pa.array(hqsum[:, dj, si, vi, ti])
    for base, (cnt_, amt_) in extra.items():
        for dj, dn in enumerate(DIRS):
            for si, (sname, _, _) in enumerate(SESSIONS):
                for vi, v in enumerate(FVOLS):
                    for ti in range(NF_):
                        cols[f"{dn}_{sname}_{v}_{base}{ti}_c"] = pa.array(cnt_[:, dj, si, vi, ti])
                        cols[f"{dn}_{sname}_{v}_{base}{ti}_a"] = pa.array(amt_[:, dj, si, vi, ti])
    return pa.table(cols).select(COLUMNS).sort_by("symbol")


def build_range(days: Iterable[str], *, raw_root: Path, out_root: Path | None = None,
                progress_every: int = 20, skip_existing: bool = True, log=print) -> list[dict]:
    pair_dir = raw_root / PAIR_DATASET
    vwap_dir = (out_root or raw_root) / VWAP_DATASET
    out_dir = (out_root or raw_root) / DATASET
    out_dir.mkdir(parents=True, exist_ok=True)
    days = [d for d in days if (pair_dir / f"{d}.parquet").exists() and (vwap_dir / f"{d}.parquet").exists()]
    if skip_existing:
        days = [d for d in days if not (out_dir / f"{d}.parquet").exists()]
    if not days:
        return []
    io = ThreadPoolExecutor(max_workers=1)
    pending = io.submit(pq.read_table, pair_dir / f"{days[0]}.parquet", columns=PAIR_COLS)
    rows, t0 = [], time.time()
    for k, d in enumerate(days, 1):
        t = pending.result()
        if k < len(days):
            pending = io.submit(pq.read_table, pair_dir / f"{days[k]}.parquet", columns=PAIR_COLS)
        vt = pq.read_table(vwap_dir / f"{d}.parquet", columns=["symbol", "end_ms", "vwap_run"])
        tbl = aggregate_day(d, t, vt)
        _write_atomic(tbl, out_dir / f"{d}.parquet")
        nb = int(pc.sum(tbl.column("b_open_tiny_d0_c")).as_py() or 0)
        nsl = int(pc.sum(tbl.column("s_open_tiny_d0_c")).as_py() or 0)
        rows.append({"date": d, "symbols": tbl.num_rows, "b": nb, "s": nsl})
        if k % progress_every == 0 or k == len(days):
            el = time.time() - t0
            log(f"[vwdir] {k}/{len(days)} {d} 标的 {tbl.num_rows} 开盘小单VWAP附近 买 {nb} 卖 {nsl} "
                f"用时 {el:.0f}s ({el/k:.2f}s/天)")
    io.shutdown(wait=False)
    return rows

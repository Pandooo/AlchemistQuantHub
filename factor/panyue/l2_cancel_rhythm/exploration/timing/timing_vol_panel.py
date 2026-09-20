"""沪深300 撤单 · 体量对照面板 (验"是不是只有大单才有择时能力") (用户 2026-09-20 第二轮细化: 存活/距离/时段三维加密)。

每日: 撤单对 (只读成分股行, parquet 过滤下推) → 大单 (委托金额 ≥100 万) → 存活 10 档 × |VWAP 距离| 14 档 × 半小时时段 9 档
→ 买卖合计 → 笔数 c / 撤单金额 a → 1 行 2520 列。VWAP 距离复用 vwdir._vwap_lookup (撤单时刻所在分钟已收盘 bar 的累计 VWAP, 防未来)。
落 cache panyue_timing_hs300_fine_daily/panel.parquet。
"""
import sys, time, pathlib, hashlib
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd, pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc
sys.path.insert(0, ".")
from quant_core.data.matrix import MatrixAdapter
from quant_core.data.adapter.cache_writer import CacheWriter
from data.pipeline.sources.ugreen.l2_cancel_pair.vwdir import _vwap_lookup

PAIR = pathlib.Path(".data/raw/derived/cn_eq_stock_l2_unknow_cancel_pair")
VW = pathlib.Path(".data/raw/derived/cn_eq_stock_vwap_1m")
COLS = ["symbol", "direction", "order_time_ms", "cancel_time_ms", "order_price", "order_quantity", "quantity"]
VOL_E = np.array([4e4, 2e5, 1e6, 5e6])                                   # <4万 / 4–20万 / 20–100万 / 100–500万 / ≥500万
VOLS = ["tiny", "small", "mid", "big", "huge"]
SURV = ["le10s", "all"]; DIST = ["ge4", "all"]; SESS_G = ["open2", "mid", "day"]
H = lambda h, m=0: (h * 3600 + m * 60) * 1000
T_OPEN2 = [(H(9, 30), H(10)), (H(13), H(13, 30))]; T_MID = [(H(10), H(14, 30))]; T_DAY = [(H(9, 15), H(15) + 1)]
NV, NS, ND, NT = 5, 2, 2, 3
COLNAMES = [f"v{vi}_s{si}_d{di}_t{ti}_{m}" for vi in range(NV) for si in range(NS) for di in range(ND) for ti in range(NT) for m in ("c", "a")]
A = MatrixAdapter()
mem = A.get_matrix("ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member", warn_stale=False)
if mem.index.nlevels > 1: mem = mem.groupby(level=-1).last()
mem = (mem.fillna(0) > 0); mem.columns = [c.replace(".XSHE", ".SZ").replace(".XSHG", ".SH") for c in mem.columns]; mem.index = pd.to_datetime(mem.index)

def one_day(d, t, vt):
    ot = t.column("order_time_ms").to_numpy().astype("int64"); ct = t.column("cancel_time_ms").to_numpy().astype("int64")
    px = t.column("order_price").to_numpy().astype("float64") / 1e4
    amt = px * t.column("order_quantity").to_numpy().astype("float64"); camt = px * t.column("quantity").to_numpy().astype("float64")
    dirn = t.column("direction").to_numpy().astype("int64")
    sd = pc.dictionary_encode(t.column("symbol").combine_chunks()); inv = np.asarray(sd.indices).astype("int64"); uniq = sd.dictionary.to_pylist()
    ok = (ct >= ot) & (np.abs(dirn) == 1) & (amt > 0)
    if not ok.any(): return np.zeros(len(COLNAMES)), 0
    vw = _vwap_lookup(uniq, inv, ct, vt)
    with np.errstate(invalid="ignore", divide="ignore"): dd = np.abs((px - vw) / vw)
    vi = np.digitize(amt, VOL_E, right=False)                                   # 0..4
    surv = ct - ot; ge4 = np.isfinite(dd) & (dd >= 0.04)
    out = np.zeros(len(COLNAMES)); k = 0
    for v in range(NV):
        mv = ok & (vi == v)
        for si, ms in enumerate([mv & (surv <= 10_000), mv]):
            for di, md in enumerate([ms & ge4, ms]):
                for ti, wins in enumerate([T_OPEN2, T_MID, T_DAY]):
                    mt = np.zeros(len(ot), bool)
                    for lo, hi in wins: mt |= (ot >= lo) & (ot < hi)
                    m = md & mt
                    out[k] = m.sum(); out[k + 1] = camt[m].sum(); k += 2
    return out, int(ok.sum())

days = sorted(p.stem for p in PAIR.glob("*.parquet") if (VW / p.name).exists())
print(f"{len(days)} 天; 列 {len(COLNAMES)}", flush=True)
def load(d):
    ms = [c for c in mem.columns[mem.loc[pd.Timestamp(d)].values]] if pd.Timestamp(d) in mem.index else []
    if not ms: return None, None
    t = pq.read_table(PAIR / f"{d}.parquet", columns=COLS, filters=[("symbol", "in", ms)])
    vt = pq.read_table(VW / f"{d}.parquet", columns=["symbol", "end_ms", "vwap_run"], filters=[("symbol", "in", ms)])
    return t, vt
io = ThreadPoolExecutor(max_workers=1); pend = io.submit(load, days[0])
rows = []; idx = []; t0 = time.time(); nbig = []
for k, d in enumerate(days, 1):
    t, vt = pend.result()
    if k < len(days): pend = io.submit(load, days[k])
    if t is None: continue
    v, n = one_day(d, t, vt); rows.append(v); idx.append(pd.Timestamp(d)); nbig.append(n)
    if k % 100 == 0: print(f"  {k}/{len(days)} {time.time()-t0:.0f}s ({(time.time()-t0)/k:.2f}s/天) 当日大单撤单 {n:,}", flush=True)
io.shutdown(wait=False)
panel = pd.DataFrame(np.vstack(rows), index=pd.DatetimeIndex(idx, name="date"), columns=COLNAMES)
panel["n_cancels"] = nbig
w = CacheWriter(user="panyue", module="timing", name="hs300_vol_daily"); p = w.write_indicator("panel", panel)
w.write_meta(lineage={"data_sources": ["ugreen.cn_eq_stock_l2_unknow_cancel_pair", "ugreen.cn_eq_stock_vwap_1m", "ricequant 000300 成分"]},
             code_hash=hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest(), version="v1",
             extra={"描述": "沪深300 成分股 撤单体量对照面板: 体量5档 × 存活(≤10s/全部) × 距离(≥4%/全部) × 时段(早午开盘30分/中段/全天) × 笔数/金额, 买卖合计",
                    "体量": VOLS, "存活": SURV, "距离": DIST, "时段": SESS_G, "列名": "v{体量}_s{存活}_d{距离}_t{时段}_{c|a}"})
print(f"面板 {panel.shape}, 用时 {time.time()-t0:.0f}s, 写 {p}", flush=True)

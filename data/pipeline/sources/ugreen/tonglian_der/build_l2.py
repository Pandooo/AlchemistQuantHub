"""cn_eq_stock_tonglian_der_l2 — 通联 DER 逐笔成交 / 逐笔委托类日频特征 (研究项目 factor/panyue/tonglian_factors §13.6)。

输入: NAS al2_store/derived 的 trade_pair (成交配对) + cancel_pair (撤单配对), ssh 原样拉到本地临时目录, 用完即删。
输出: `.data/raw/derived/cn_eq_stock_tonglian_der_l2/<yyyymmdd>.parquet` (symbol + 各列)。

口径 (对通联 DER 真值反推, 抽样日截面秩相关见 SPEC §13.6):
- 主动方: 一侧委托缺失 → 缺失侧主动; 两侧都在 → 委托号较大 (后到) 的一侧
- 连续竞价 = 09:30 ~ 14:57; 开盘半小时 = [09:30, 10:00); 盘中 = [10:00, 14:26)
- 委托分档按该委托当日累计成交额: 小 < 4 万 / 中 4~20 万 / 大 20~100 万 / 特大 ≥ 100 万
- 委托提交表 = 成交配对中出现过的委托 ∪ 撤单配对 (收盘仍挂着、既未成交也未撤的委托不可见)
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
DATASET = "cn_eq_stock_tonglian_der_l2"
OUT_DIR = PROJECT_ROOT / ".data" / "raw" / "derived" / DATASET
STREAM = PROJECT_ROOT / ".data" / "tmp" / f"{DATASET}_stream"

SIDE = ("CASE WHEN buy_order_missing AND NOT sell_order_missing THEN 1 WHEN sell_order_missing AND NOT buy_order_missing THEN -1 "
        "WHEN buy_order_id > sell_order_id THEN 1 ELSE -1 END")
CONT = "ms >= 34200000 AND ms < 53820000"
WIN = {"open": "ms >= 34200000 AND ms < 36000000", "open59": "ms >= 34200000 AND ms < 35940000",
       "intra": "ms >= 36000000 AND ms < 52560000"}
CLS = {"S": "< 40000", "M": ">= 40000 AND {c} < 200000", "L": ">= 200000 AND {c} < 1000000", "X": ">= 1000000"}

# 列 → (状态, 抽样日秩相关中位); 公式在 compute_day 的 SQL 与 _finish 里
STATUS = {
    "ACT": ("ok", 0.973), "S_ACT": ("ok", 0.9975), "M_ACT": ("ok", 0.992), "L_ACT": ("ok", 0.979), "X_ACT": ("partial", 0.948),
    "NET_ACTIVE_INT_OPEN": ("ok", 0.955), "INTENT_RATIO_OPEN": ("ok", 0.972), "INTENT_INT_OPEN": ("partial", 0.919),
    "ACTIVE_NET_BUY_INT_OPEN": ("partial", 0.949), "ACTIVE_NET_BUY_INT_INTRA": ("partial", 0.941),
    "ACTIVE_BUY_RATIO_INTRA": ("partial", 0.703), "BUY_ACTIVE_RATE": ("partial", 0.704), "SELL_ACTIVE_RATE": ("partial", 0.704),
    "BUY_NUMBER": ("ok", 1.0), "SELL_NUMBER": ("ok", 0.9999), "SELL_PLUS_BUY": ("ok", 0.998), "SELL_SUB_BUY": ("todo", np.nan), "WEIGHTED_PRICE": ("ok", 1.0),
    "BUY_CONCENTRATE": ("ok", 0.968), "SELL_CONCENTRATE": ("ok", 0.968), "ORDER_CONCENTRATE": ("ok", 0.974), "NET_BUY_CONCENTRATE": ("todo", np.nan),
    "APT_EIGHTY": ("ok", 0.966), "BUYSELL_SHEET": ("partial", 0.872),
    "BIGBUY_BIGSELL_1P0": ("partial", 0.856), "NET_BUY_RATIO_L": ("partial", 0.855), "BUY_RATIO_L": ("partial", 0.853), "SELL_RATIO_L": ("partial", 0.851),
    "MARKET_OR": ("ok", 0.998), "MARKET_LIMIT_OR": ("partial", 0.787), "MARKET_BUY_MARKET_OR": ("partial", 0.811), "MARKET_B_LIMIT_B_OR": ("partial", 0.857),
    "MARKET_S_LIMIT_S_OR": ("partial", 0.787), "MARKET_B_LIMIT_S_OR": ("partial", 0.853), "MARKET_S_LIMIT_B_OR": ("partial", 0.780), "LIMIT_BUY_LIMIT_OR": ("partial", 0.818),
    "S_ORDER_RATIO": ("ok", 0.970), "M_ORDER_RATIO": ("ok", 0.958), "L_ORDER_RATIO": ("ok", 0.964), "XLS_ORDER_RATIO": ("ok", 0.953),
    "TRADE_CBUY_RATIO": ("partial", 0.786), "TRADE_CSELL_RATIO": ("partial", 0.768), "TRADE_CRATIO": ("partial", 0.740),
    # 订单簿 (book.py) 派生
    "OIR": ("partial", 0.833), "DEAL_AMOUNT_VOL": ("partial", 0.846),
    # 集合竞价虚拟撮合 (auction.py) 派生; 通联竞价取价时点相当于本地 09:24:30 指示价; 0/1 标记列用逐值命中率
    "AUC_STAGE_TWO_CLOSE": ("ok", 1.000), "AUC_OVERNIGHT_RET": ("ok", 0.970), "AUC_STAGE_TWO_RET": ("partial", 0.897),
    "AUC_LAST_MINUTE_RET": ("partial", 0.898), "AUC_LAST_HALF_MINUTE_RET": ("partial", 0.843),
    "AUC_STAGE_ONE_UP_LIMIT": ("ok", 0.982), "AUC_STAGE_ONE_DOWN_LIMIT": ("ok", 0.984), "AUC_UP_LIMIT": ("ok", 0.998), "AUC_DOWN_LIMIT": ("ok", 0.998),
}
BOOK_MIN = PROJECT_ROOT / ".data" / "raw" / "derived" / "cn_eq_stock_l2_book_min"
AUC_PATH = PROJECT_ROOT / ".data" / "raw" / "derived" / "cn_eq_stock_l2_auction_path"


def _cls(col: str, c: str) -> str:
    return f"{col} {CLS[c].format(c=col)}"


def fetch(date: str) -> tuple[Path, Path, float]:
    """拉当日两张表; 预取进程正在拉 (有 .fetching 标记) 就等它拉完。"""
    from data.pipeline.sources.ugreen.l2_minute_flow.build import fetch as ssh_fetch

    t0 = time.time()
    mark = STREAM / f"{date}.fetching"
    while mark.exists() and time.time() - t0 < 1800:
        time.sleep(5)
    tp, _, _ = ssh_fetch("trade_pair", date, STREAM)
    cp, _, _ = ssh_fetch("cancel_pair", date, STREAM)
    return tp, cp, time.time() - t0


def prefetch(days: list[str], ahead: int = 6) -> None:
    """按给定顺序提前拉数, 本地暂存最多 ahead 天 (约 2.3 GB/天); 已有产出 / 已在本地的跳过。"""
    from data.pipeline.sources.ugreen.l2_minute_flow.build import fetch as ssh_fetch

    STREAM.mkdir(parents=True, exist_ok=True)
    for d in days:
        if (OUT_DIR / f"{d}.parquet").exists() or (STREAM / f"trade_pair_{d}.parquet").exists():
            continue
        while len(list(STREAM.glob("trade_pair_*.parquet"))) >= ahead:
            time.sleep(10)
        if (OUT_DIR / f"{d}.parquet").exists():
            continue
        mark = STREAM / f"{d}.fetching"
        mark.touch()
        try:
            for attempt in range(3):
                try:
                    ssh_fetch("trade_pair", d, STREAM)
                    ssh_fetch("cancel_pair", d, STREAM)
                    break
                except Exception:  # noqa: BLE001
                    time.sleep(30 * (attempt + 1))
        finally:
            mark.unlink(missing_ok=True)


def compute_day(tp: Path, cp: Path, threads: int = 4, mem: str = "4GB") -> pd.DataFrame:
    """单日成交配对 + 撤单配对 → 每股一行中间量。

    性能要点 (8500 万笔成交 / 9500 万笔委托): 成交级直接对 parquet 流式聚合; 只物化一张精简委托表
    (整数代码 / 方向 / 成交额 / 笔数 / 主动成交额 / 是否参与集合竞价); 委托提交表不分组去重 —
    成交配对里每笔委托取首笔成交行 (buy/sell_fill_seq = 1), 撤单配对只补从未成交的委托 (撤单量 = 委托量)。
    """
    con = duckdb.connect()
    con.execute(f"SET threads={threads}")
    con.execute(f"SET memory_limit='{mem}'")
    con.execute("SET preserve_insertion_order=false")
    con.execute("SET enable_progress_bar=false")
    tmpdir = STREAM / f"duck_tmp_{tp.stem}"
    tmpdir.mkdir(parents=True, exist_ok=True)
    con.execute(f"SET temp_directory='{tmpdir}'")
    src = f"(SELECT thscode, trade_time_ms ms, trade_price * trade_quantity a, trade_quantity q, {SIDE} side, buy_order_id bo, sell_order_id so, buy_order_missing bm, sell_order_missing sm FROM '{tp}' WHERE trade_quantity > 0 AND trade_price > 0)"
    sel = [f"sum(CASE WHEN {CONT} THEN a END) A_cont", "sum(a) A_all", "sum(q) Q_all",
           "sum(CASE WHEN NOT bm THEN q ELSE 0 END) + sum(CASE WHEN NOT sm THEN q ELSE 0 END) f_all",
           f"sum(CASE WHEN {CONT} AND side=1 THEN a END) tkB", f"sum(CASE WHEN {CONT} AND side=-1 THEN a END) tkS"]
    for w, wc in WIN.items():
        sel += [f"sum(CASE WHEN {wc} THEN a END) A_{w}", f"sum(CASE WHEN {wc} AND side=1 THEN a END) tkB_{w}", f"sum(CASE WHEN {wc} AND side=-1 THEN a END) tkS_{w}"]
    tr = con.execute(f"SELECT thscode, {', '.join(sel)} FROM {src} GROUP BY 1").df().set_index("thscode")
    con.execute(f"CREATE TEMP TABLE sym AS SELECT thscode, CAST(row_number() OVER (ORDER BY thscode) AS INTEGER) sid FROM (SELECT DISTINCT thscode FROM '{tp}')")
    agg = lambda sd, col, oid: f"""SELECT sym.sid, CAST({sd} AS TINYINT) side, sum(a) fa, CAST(count(*) AS INTEGER) nf,
        sum(CASE WHEN side={sd} AND {CONT} THEN a ELSE 0 END) ta, CAST(max(CASE WHEN ms < 34200000 OR ms >= 53820000 THEN 1 ELSE 0 END) AS TINYINT) auc
        FROM {src} x JOIN sym USING (thscode) GROUP BY sym.sid, x.{oid}"""
    con.execute(f"CREATE TEMP TABLE o AS {agg(1, 'a', 'bo')}")
    con.execute(f"INSERT INTO o {agg(-1, 'a', 'so')}")
    osel = []
    for c in CLS:
        osel += [f"sum(CASE WHEN side=1 AND {_cls('fa', c)} THEN ta END) tkB{c}", f"sum(CASE WHEN side=-1 AND {_cls('fa', c)} THEN ta END) tkS{c}"]
    osel += ["count(CASE WHEN side=1 THEN 1 END) nbo_all", "count(CASE WHEN side=-1 THEN 1 END) nso_all",
             "count(CASE WHEN side=1 AND auc=0 THEN 1 END) nB", "count(CASE WHEN side=-1 AND auc=0 THEN 1 END) nS",
             "sum(CASE WHEN side=1 AND auc=0 THEN fa END) oB", "sum(CASE WHEN side=-1 AND auc=0 THEN fa END) oS",
             "list_sum(max(CASE WHEN side=1 AND auc=0 THEN fa END, 500)) oB500", "list_sum(max(CASE WHEN side=-1 AND auc=0 THEN fa END, 500)) oS500",
             "sum(CASE WHEN side=1 AND auc=0 AND fa>=20000 THEN fa END) oB2w", "sum(CASE WHEN side=-1 AND auc=0 AND fa>=20000 THEN fa END) oS2w",
             "quantile_cont(CASE WHEN auc=0 THEN fa / nf END, 0.8) apt80"]
    od = con.execute(f"SELECT sym.thscode, {', '.join(osel)} FROM o JOIN sym USING (sid) GROUP BY 1").df().set_index("thscode")
    big = con.execute("""SELECT sym.thscode, sum(fa) oBig FROM o JOIN (SELECT sid, avg(fa) mu, stddev_pop(fa) sd FROM o WHERE auc=0 GROUP BY 1) m USING (sid)
        JOIN sym USING (sid) WHERE auc=0 AND fa >= mu + sd GROUP BY 1""").df().set_index("thscode")
    con.execute("DROP TABLE o")
    # 委托提交: 成交配对首笔成交行 (一笔委托一行) + 撤单配对中从未成交的委托
    first = f"""SELECT thscode, 1 side, buy_order_type ty, buy_order_quantity oq, buy_order_price op FROM '{tp}' WHERE buy_fill_seq = 1 AND NOT buy_order_missing
        UNION ALL SELECT thscode, -1, sell_order_type, sell_order_quantity, sell_order_price FROM '{tp}' WHERE sell_fill_seq = 1 AND NOT sell_order_missing
        UNION ALL SELECT thscode, direction, order_type, order_quantity, order_price FROM '{cp}' WHERE cancel_quantity = order_quantity"""
    ssel = ["sum(oq) q_all"]
    for ty in ("M", "L"):
        ssel += [f"sum(CASE WHEN ty='{ty}' THEN oq END) tq{ty}", f"sum(CASE WHEN ty='{ty}' AND side=1 THEN oq END) tq{ty}B",
                 f"sum(CASE WHEN ty='{ty}' AND side=-1 THEN oq END) tq{ty}S"]
    for c in CLS:
        ssel += [f"sum(CASE WHEN {_cls('oq*op', c)} THEN oq*op END) cls{c}"]
    sb = con.execute(f"SELECT thscode, {', '.join(ssel)} FROM ({first}) GROUP BY 1").df().set_index("thscode")
    cx = con.execute(f"""SELECT thscode, sum(cancel_quantity) c_all, sum(CASE WHEN direction=1 THEN cancel_quantity END) cB,
        sum(CASE WHEN direction=-1 THEN cancel_quantity END) cS FROM '{cp}' GROUP BY 1""").df().set_index("thscode")
    con.close()
    f = tr.join([od, big, sb, cx], how="outer").astype(float)
    return _finish(f)


def _finish(f: pd.DataFrame) -> pd.DataFrame:
    with np.errstate(all="ignore"):
        net = lambda b, s: (b - s) / (b + s)
        o = pd.DataFrame(index=f.index)
        mlx_b = f[["tkBM", "tkBL", "tkBX"]].sum(1, min_count=1)
        mlx_s = f[["tkSM", "tkSL", "tkSX"]].sum(1, min_count=1)
        o["ACT"] = net(mlx_b, mlx_s)
        for c in "SMLX":
            o[f"{c}_ACT"] = net(f[f"tkB{c}"], f[f"tkS{c}"])
        o["NET_ACTIVE_INT_OPEN"] = (f.tkB_open - f.tkS_open) / f.A_open
        o["INTENT_RATIO_OPEN"] = o["NET_ACTIVE_INT_OPEN"]
        o["INTENT_INT_OPEN"] = o["NET_ACTIVE_INT_OPEN"]
        o["ACTIVE_NET_BUY_INT_OPEN"] = (f.tkB_open59 - f.tkS_open59) / f.A_open59
        o["ACTIVE_NET_BUY_INT_INTRA"] = (f.tkB_intra - f.tkS_intra) / f.A_intra
        o["ACTIVE_BUY_RATIO_INTRA"] = f.tkB_intra / (f.tkB_intra + f.tkS_intra)
        o["BUY_ACTIVE_RATE"] = f.tkB / (f.tkB + f.tkS)
        o["SELL_ACTIVE_RATE"] = f.tkS / (f.tkB + f.tkS)
        o["BUY_NUMBER"] = f.nbo_all
        o["SELL_NUMBER"] = f.nso_all
        o["SELL_PLUS_BUY"] = f.nbo_all + f.nso_all
        o["SELL_SUB_BUY"] = f.nso_all - f.nbo_all
        o["WEIGHTED_PRICE"] = f.A_all / f.Q_all
        o["BUY_CONCENTRATE"] = f.oB500 / f.oB
        o["SELL_CONCENTRATE"] = f.oS500 / f.oS
        o["ORDER_CONCENTRATE"] = (f.oB500 + f.oS500) / (f.oB + f.oS)
        o["NET_BUY_CONCENTRATE"] = o["BUY_CONCENTRATE"] - o["SELL_CONCENTRATE"]
        o["APT_EIGHTY"] = f.apt80
        o["BUYSELL_SHEET"] = (f.nS - f.nB) / np.sqrt(f.nS + f.nB)
        o["BIGBUY_BIGSELL_1P0"] = f.oBig / (f.oB + f.oS)
        o["NET_BUY_RATIO_L"] = f.oB2w / f.oB - f.oS2w / f.oS
        o["BUY_RATIO_L"] = f.oB500 / f.oB
        o["SELL_RATIO_L"] = f.oS500 / f.oS
        o["MARKET_OR"] = f.tqM / f.q_all
        o["MARKET_LIMIT_OR"] = f.tqM / f.tqL
        o["MARKET_BUY_MARKET_OR"] = f.tqMB / f.tqM
        o["MARKET_B_LIMIT_B_OR"] = f.tqMB / f.tqLB
        o["MARKET_S_LIMIT_S_OR"] = f.tqMS / f.tqLS
        o["MARKET_B_LIMIT_S_OR"] = f.tqMB / f.tqLS
        o["MARKET_S_LIMIT_B_OR"] = f.tqMS / f.tqLB
        o["LIMIT_BUY_LIMIT_OR"] = f.tqLB / f.tqL
        tot = f[["clsS", "clsM", "clsL", "clsX"]].sum(1, min_count=1)
        o["S_ORDER_RATIO"] = f.clsS / tot
        o["M_ORDER_RATIO"] = f.clsM / tot
        o["L_ORDER_RATIO"] = f.clsL / tot
        o["XLS_ORDER_RATIO"] = f.clsX / tot
        o["TRADE_CBUY_RATIO"] = f.cB / f.f_all
        o["TRADE_CSELL_RATIO"] = f.cS / f.f_all
        o["TRADE_CRATIO"] = f.c_all / f.f_all
        o = o.replace([np.inf, -np.inf], np.nan)
    o.index = o.index.str[:6] + o.index.str[-2:].map({"SZ": ".XSHE", "SH": ".XSHG"})
    return o.rename_axis("symbol").reset_index()


def local_days() -> set[str]:
    return {p.stem for p in OUT_DIR.glob("*.parquet")}


def _daily_rq(date: str) -> pd.DataFrame:
    """米筐日线 (前收 / 开盘 / 涨跌停价), 代码转 thscode 风格 (000001.SZ)。"""
    f = PROJECT_ROOT / ".data/raw/ricequant/cn_cs_quote_1d" / f"{date[:4]}.parquet"
    q = duckdb.sql(f"SELECT secu_code, prev_close, open, limit_up, limit_down FROM '{f}' WHERE date = '{date[:4]}-{date[4:6]}-{date[6:]}'").df()
    return q.set_index("secu_code")


def book_features(bk: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """订单簿快照 → (日频列 OIR / DEAL_AMOUNT_VOL, 每分钟盘口摘要长表)。"""
    syms = bk["symbols"]
    bp1, ap1 = bk["bp"][:, :, 0].astype(float), bk["ap"][:, :, 0].astype(float)
    bq1, aq1 = bk["bq"][:, :, 0].astype(float), bk["aq"][:, :, 0].astype(float)
    bq5, aq5 = bk["bq"].sum(2).astype(float), bk["aq"].sum(2).astype(float)
    ok = np.isfinite(bp1) & np.isfinite(ap1) & (ap1 > bp1)
    with np.errstate(all="ignore"):
        mid = np.where(ok, (bp1 + ap1) / 2, np.nan)
        spr = np.where(ok, (ap1 - bp1) / mid, np.nan)
        oir1 = (bq1 - aq1) / (bq1 + aq1)
        oir5 = (bq5 - aq5) / (bq5 + aq5)
        pb, pa, qb, qa = np.roll(bp1, 1, 1), np.roll(ap1, 1, 1), np.roll(bq1, 1, 1), np.roll(aq1, 1, 1)
        voi = np.where(bp1 < pb, 0, np.where(bp1 == pb, bq1 - qb, bq1)) - np.where(ap1 < pa, aq1, np.where(ap1 == pa, aq1 - qa, 0))
        voi[:, 0] = np.nan
        ca = np.nan_to_num(bk["ca"])
        da = np.diff(ca, axis=1, prepend=np.nan)
        day = pd.DataFrame({"symbol": syms, "OIR": np.nanmean(oir5, 1), "DEAL_AMOUNT_VOL": np.nanstd(da, 1)})
        # 每分钟摘要: 3 秒快照每 20 张一分钟 (09:30:00 那张单独归入第 0 分钟)
        ns = bp1.shape[1]
        mk = np.minimum((np.arange(ns) + 19) // 20, 236) if ns else np.array([], int)
        rows = {}
        for name, arr, how in (("spread_mean", spr, "mean"), ("oir1_mean", oir1, "mean"), ("oir5_mean", oir5, "mean"), ("depth1_mean", bq1 + aq1, "mean"),
                               ("voi_sum", voi, "sum"), ("bp1_end", bp1, "last"), ("ap1_end", ap1, "last"), ("bq1_end", bq1, "last"), ("aq1_end", aq1, "last"),
                               ("bq5_end", bq5, "last"), ("aq5_end", aq5, "last"), ("mid_end", mid, "last")):
            out = np.full((len(syms), 237), np.nan, np.float32)
            for m in range(237):
                cols = np.where(mk == m)[0]
                if len(cols) == 0:
                    continue
                blk = arr[:, cols]
                out[:, m] = np.nanmean(blk, 1) if how == "mean" else (np.nansum(blk, 1) if how == "sum" else blk[:, -1])
            rows[name] = out.ravel()
        long = pd.DataFrame({"symbol": np.repeat(syms, 237), "k": np.tile(np.arange(237, dtype=np.int16), len(syms)), **rows})
    return day, long


def auction_features(au: dict, rq: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    from data.pipeline.sources.ugreen.tonglian_der.auction import SNAP

    syms = au["symbols"]
    p = pd.DataFrame(au["p"]).ffill(axis=1).to_numpy()
    k = lambda hms: int((pd.Timedelta(hms) - pd.Timedelta("09:15:00")).total_seconds() // 3)
    ctx = rq.reindex(syms)
    prev, lu, ld = ctx["prev_close"].to_numpy(float), ctx["limit_up"].to_numpy(float), ctx["limit_down"].to_numpy(float)
    c = k("09:24:30")
    with np.errstate(all="ignore"):
        day = pd.DataFrame({"symbol": syms,
            "AUC_STAGE_TWO_CLOSE": p[:, c], "AUC_OVERNIGHT_RET": p[:, c] / prev - 1,
            "AUC_STAGE_TWO_RET": p[:, c] / p[:, k("09:20:09")] - 1, "AUC_LAST_MINUTE_RET": p[:, c] / p[:, k("09:23:36")] - 1,
            "AUC_LAST_HALF_MINUTE_RET": p[:, c] / p[:, k("09:24:06")] - 1,
            "AUC_STAGE_ONE_UP_LIMIT": np.nanmax((p[:, :k("09:20:00") + 1] >= lu[:, None] - 1e-6).astype(float), 1),
            "AUC_STAGE_ONE_DOWN_LIMIT": np.nanmax((p[:, :k("09:20:00") + 1] <= ld[:, None] + 1e-6).astype(float), 1),
            "AUC_UP_LIMIT": np.nanmax((p[:, k("09:20:00"):c + 1] >= lu[:, None] - 1e-6).astype(float), 1),
            "AUC_DOWN_LIMIT": np.nanmax((p[:, k("09:20:00"):c + 1] <= ld[:, None] + 1e-6).astype(float), 1)})
    ns = len(SNAP)
    long = pd.DataFrame({"symbol": np.repeat(syms, ns), "t_ms": np.tile(SNAP.astype(np.int32), len(syms)),
                         "p": au["p"].ravel().astype(np.float32), "v": au["v"].ravel().astype(np.float32),
                         "db": au["db"].ravel().astype(np.float32), "ds": au["ds"].ravel().astype(np.float32)})
    long = long[np.isfinite(long["p"])]
    return day, long


def _sym_x(s: pd.Series) -> pd.Series:
    return s.str[:6] + s.str[-2:].map({"SZ": ".XSHE", "SH": ".XSHG"})


def build_day(date: str, keep_stream: bool = False) -> dict:
    from data.pipeline.sources.ugreen.tonglian_der import auction as AU
    from data.pipeline.sources.ugreen.tonglian_der import book as BK

    for d in (OUT_DIR, BOOK_MIN, AUC_PATH):
        d.mkdir(parents=True, exist_ok=True)
    tp, cp, fsec = fetch(date)
    t0 = time.time()
    df = compute_day(tp, cp)
    t1 = time.time()
    parts = [book_features(bk) for bk in BK.rebuild_chunks(tp, cp, n_chunks=4)]
    bday = pd.concat([x[0] for x in parts], ignore_index=True)
    bmin = pd.concat([x[1] for x in parts], ignore_index=True)
    del parts
    t2 = time.time()
    rq = _daily_rq(date)
    au = AU.run(tp, cp, rq["prev_close"].to_dict())
    aday, apath = auction_features(au, rq)
    for x in (bday, aday, bmin, apath):
        x["symbol"] = _sym_x(x["symbol"].astype(str))
    df = df.merge(bday, on="symbol", how="outer").merge(aday, on="symbol", how="outer")
    for frame, d in ((df, OUT_DIR), (bmin, BOOK_MIN), (apath, AUC_PATH)):
        tmp = d / f".{date}.parquet.tmp"
        frame.to_parquet(tmp, index=False)
        tmp.replace(d / f"{date}.parquet")
    if not keep_stream:
        tp.unlink(missing_ok=True)
        cp.unlink(missing_ok=True)
    shutil.rmtree(STREAM / f"duck_tmp_{tp.stem}", ignore_errors=True)
    return {"date": date, "fetch_sec": round(fsec, 1), "calc_sec": round(t1 - t0, 1), "book_sec": round(t2 - t1, 1),
            "auc_sec": round(time.time() - t2, 1), "rows": len(df)}

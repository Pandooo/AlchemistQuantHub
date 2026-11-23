"""cn_eq_stock_l2_tail_small_order 加工核心: NAS al2_store 成交配对 → 尾盘 (14:30–15:00) 成交按 方向 × 相对收盘价 × 委托金额档 计数。

一行 = 标的 × 一个格子, 格子由下列维度交叉 (某格无成交则不出行):
    side  0 = 买方委托 / 1 = 卖方委托 (每笔成交拆成买卖两条记录, 各自按本方委托归格)
    prel  相对当日收盘价: -1 = 成交价 < 收盘 / 0 = 等于收盘 (连续竞价) / 1 = 高于收盘 / 2 = 15:00 收盘集合竞价成交 (价 = 收盘)
    szb   本方委托的当日累计成交金额档: 0 <1万 / 1 [1万,2万) / 2 [2万,5万) / 3 [5万,10万) / 4 [10万,20万) /
          5 [20万,50万) / 6 [50万,100万) / 7 ≥100万 / 9 = 委托号缺失 (无法归委托)
    tsm   本笔成交金额 < 2 万 (1) / 否 (0)
度量:
    n      成交笔数        n_ord  去重委托数 (同一委托跨格各计一次)
    qty    成交股数        amt    成交金额 (元)
    qdev   Σ 股数 × 偏离   adev   Σ 金额 × 偏离;  偏离 = (成交价 / 收盘 − 1) × 1e4 (bps)
    close  当日收盘价 (同一标的各行相同): 15:01 前最后一笔成交价 = 收盘集合竞价价 (无集合竞价成交时为最后一笔连续竞价价)
时窗: 成交时刻 ∈ [14:30:00, 15:01:00) —— 含 15:00 收盘集合竞价, 不含科创板 / 创业板盘后定价 (15:05 起)。
委托金额 = 该委托在全天 (含开盘集合竞价) 的累计成交金额 (不用委托量 × 委托价: 沪市委托量是进簿量, 2021-07-23 前沪市无委托流;
          按成交还原两市、全区间口径一致)。委托键 = (标的, 方向, 委托号)。

上游只读: SMB 挂载 /Volumes/market 上 DuckDB 按列读 (只取 6 列, 约 20 秒/日), 先落本地临时文件再多遍扫描。
研究项目: factor/panyue/tonglian_factors (SPEC.4 / SPEC.5)。
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[5]
DATASET = "cn_eq_stock_l2_tail_small_order"
LOCAL_DIR = PROJECT_ROOT / ".data" / "raw" / "derived" / DATASET
STREAM_ROOT = PROJECT_ROOT / ".data" / "tmp" / f"{DATASET}_stream"     # 上游按列抽取的本地临时文件, 用完即删
AGGR_DIR = PROJECT_ROOT / ".data" / "tmp" / "l2tail_aggr"                # 研究用: 额外按主动 / 被动拆分的格子 (只在快速验证时产出)
SMB_AL2 = Path("/Volumes/market/al2_store/derived")                      # AlchemistLevel2 产出, 只读
NAS_AL2 = "/volume2/market/al2_store/derived"
NAS_DIR = f"/volume2/market/derived/{DATASET}"
NAS_POOL_REL = f"derived/{DATASET}"
FIRST_DAY = "20200102"
MEMORY = "6GB"
MIN_MEM_LEVEL = 25
MIN_FREE_GB = 60

T_TAIL, T_AUCTION, T_END = 52_200_000, 53_820_000, 54_060_000            # 14:30 / 14:57 / 15:01 (自午夜毫秒)
SIZE_EDGES = (1e4, 2e4, 5e4, 1e5, 2e5, 5e5, 1e6)
SMALL_TRADE = 2e4


def szb_expr(col: str) -> str:
    edges = " + ".join(f"({col} >= {e:.0f})::INT" for e in SIZE_EDGES)
    return f"CASE WHEN {col} IS NULL THEN 9 ELSE {edges} END"


def al2_days(first: str = FIRST_DAY, last: str = "99991231") -> list[str]:
    from data.pipeline.sources.ugreen.l2_minute_flow.build import ssh
    r = ssh(f"ls {NAS_AL2}/trade_pair", capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"NAS 列目录失败: {r.stderr[-200:]}")
    days = {x[len("trade_pair_"):-8] for x in r.stdout.split() if x.startswith("trade_pair_") and x.endswith(".parquet")}
    return sorted(d for d in days if first <= d <= last)


def local_days() -> list[str]:
    return sorted(p.stem for p in LOCAL_DIR.glob("*.parquet"))


def fetch(date: str, stream: Path, with_aggr: bool) -> tuple[Path, float, float]:
    """SMB 按列读上游 → 本地临时 parquet (zstd 1)。"""
    src = SMB_AL2 / "trade_pair" / f"trade_pair_{date}.parquet"
    if not SMB_AL2.exists():
        raise RuntimeError("NAS SMB 未挂载 (/Volumes/market), 先走 /auto-data:ugreen 复链")
    if not src.exists():
        raise FileNotFoundError(src)
    stream.mkdir(parents=True, exist_ok=True)
    dst = stream / f"tp_{date}.parquet"
    cols = "thscode, trade_time_ms AS tm, trade_price AS p, trade_quantity AS q, buy_order_id AS bid, sell_order_id AS sid"
    if with_aggr:
        cols += ", buy_order_time_ms AS bt, sell_order_time_ms AS st"
    t0 = time.time()
    tmp = dst.with_suffix(".tmp")
    con = duckdb.connect()
    con.execute(f"SET threads=8; SET memory_limit='{MEMORY}'")
    con.execute(f"COPY (SELECT {cols} FROM read_parquet('{src}')) TO '{tmp}' (FORMAT PARQUET, COMPRESSION ZSTD, COMPRESSION_LEVEL 1)")
    con.close()
    tmp.replace(dst)
    return dst, time.time() - t0, dst.stat().st_size / 1e6


def build_day(date: str, stream: Path, with_aggr: bool = False, keep_stream: bool = False) -> dict:
    """加工一个交易日 → LOCAL_DIR/<date>.parquet + <date>.qc.json (原子写); with_aggr 另写 AGGR_DIR/<date>.parquet。"""
    stat: dict = {"date": date}
    out = LOCAL_DIR / f"{date}.parquet"
    loc, s1, m1 = fetch(date, stream, with_aggr)
    stat.update(read_sec=round(s1, 1), local_mb=round(m1))
    t0 = time.time()
    spill = stream / "_spill"
    spill.mkdir(exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET threads=8; SET memory_limit='{MEMORY}'; SET temp_directory='{spill}'; SET preserve_insertion_order=false")
    con.execute(f"CREATE TEMP TABLE tail AS SELECT * FROM '{loc}' WHERE tm >= {T_TAIL} AND tm < {T_END}")
    con.execute("CREATE TEMP TABLE cl AS SELECT thscode, arg_max(p, tm) AS close FROM tail GROUP BY 1")
    # 尾盘出现过的委托 → 全天累计成交金额 (半连接, 只汇总这些委托)
    con.execute(f"""
        CREATE TEMP TABLE osz AS
        SELECT thscode, 0 AS side, t.bid AS oid, sum(t.p * t.q) AS oamt
          FROM '{loc}' t SEMI JOIN (SELECT DISTINCT thscode, bid FROM tail WHERE bid IS NOT NULL) k USING (thscode, bid) GROUP BY ALL
        UNION ALL
        SELECT thscode, 1 AS side, t.sid AS oid, sum(t.p * t.q) AS oamt
          FROM '{loc}' t SEMI JOIN (SELECT DISTINCT thscode, sid FROM tail WHERE sid IS NOT NULL) k USING (thscode, sid) GROUP BY ALL""")
    aggr_cols = ", bt AS ot, st AS xt" if with_aggr else ""
    aggr_cols_s = ", st AS ot, bt AS xt" if with_aggr else ""
    con.execute(f"""
        CREATE TEMP TABLE x AS
        WITH sides AS (
            SELECT thscode, tm, p, q, 0 AS side, bid AS oid, sid AS xid{aggr_cols} FROM tail
            UNION ALL
            SELECT thscode, tm, p, q, 1 AS side, sid AS oid, bid AS xid{aggr_cols_s} FROM tail)
        SELECT s.*, o.oamt, c.close, (s.p / c.close - 1) * 1e4 AS dev,
               (CASE WHEN s.tm >= {T_AUCTION} THEN 2
                     WHEN round(s.p * 1000) < round(c.close * 1000) THEN -1
                     WHEN round(s.p * 1000) = round(c.close * 1000) THEN 0 ELSE 1 END)::TINYINT AS prel,
               ({szb_expr('o.oamt')})::TINYINT AS szb,
               (s.p * s.q < {SMALL_TRADE:.0f})::TINYINT AS tsm
        FROM sides s LEFT JOIN osz o USING (thscode, side, oid) JOIN cl c USING (thscode)""")
    metrics = ("count(*)::INTEGER AS n, count(DISTINCT oid)::INTEGER AS n_ord, sum(q)::BIGINT AS qty, sum(p * q) AS amt, "
               "sum(q * dev) AS qdev, sum(p * q * dev) AS adev")
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    con.execute(f"""
        COPY (SELECT thscode, side::TINYINT AS side, prel, szb, tsm, {metrics}, any_value(close) AS close
              FROM x GROUP BY thscode, side, prel, szb, tsm ORDER BY thscode, side, prel, szb, tsm)
        TO '{tmp}' (FORMAT PARQUET, COMPRESSION ZSTD)""")
    tmp.replace(out)
    if with_aggr:
        # 主动方: 深市委托号大者 (后到) / 沪市委托时刻晚者, 一侧委托缺失 → 缺失侧主动; 两侧都缺 (2021-07-23 前沪市) 或同刻 → 3 = 不可判
        aggr = (f"CASE WHEN tm >= {T_AUCTION} THEN 2 WHEN thscode LIKE '%.SZ' THEN (oid > xid)::INT "
                "WHEN ot IS NULL AND xt IS NOT NULL THEN 1 WHEN ot IS NOT NULL AND xt IS NULL THEN 0 "
                "WHEN ot IS NULL AND xt IS NULL THEN 3 WHEN ot > xt THEN 1 WHEN ot < xt THEN 0 ELSE 3 END")
        AGGR_DIR.mkdir(parents=True, exist_ok=True)
        fa = AGGR_DIR / f"{date}.parquet"
        ta = fa.with_name(fa.name + ".tmp")
        con.execute(f"""
            COPY (SELECT thscode, side::TINYINT AS side, ({aggr})::TINYINT AS aggr, prel, szb, tsm, {metrics}
                  FROM x GROUP BY ALL ORDER BY ALL) TO '{ta}' (FORMAT PARQUET, COMPRESSION ZSTD)""")
        ta.replace(fa)
    # 质检: 分市场 全天成交笔数 / 金额, 尾盘成交笔数 / 金额, 收盘集合竞价笔数 / 金额, 委托号缺失记录数
    rows = con.execute(f"""
        WITH d AS (SELECT right(thscode, 2) AS mkt, count(*) AS n_all, sum(p * q) AS amt_all, count(DISTINCT thscode) AS n_sym FROM '{loc}' GROUP BY 1),
             t AS (SELECT right(thscode, 2) AS mkt, count(*) AS n_tail, sum(p * q) AS amt_tail,
                          count(CASE WHEN tm >= {T_AUCTION} THEN 1 END) AS n_auction, sum(CASE WHEN tm >= {T_AUCTION} THEN p * q END) AS amt_auction,
                          count(DISTINCT thscode) AS n_sym_tail FROM tail GROUP BY 1),
             u AS (SELECT right(thscode, 2) AS mkt, count(*) AS n_side_unknown FROM x WHERE szb = 9 GROUP BY 1)
        SELECT * FROM d LEFT JOIN t USING (mkt) LEFT JOIN u USING (mkt) ORDER BY mkt""").fetchall()
    cols = [c[0] for c in con.description]
    stat["n_rows_out"] = con.execute(f"SELECT count(*) FROM '{out}'").fetchone()[0]
    con.close()
    stat["agg_sec"] = round(time.time() - t0, 1)
    stat["out_mb"] = round(out.stat().st_size / 1e6, 1)
    markets = {r[0]: {c: (float(v) if isinstance(v, float) else (int(v) if v is not None else None)) for c, v in zip(cols[1:], r[1:])} for r in rows}
    write_qc(out, date, markets, stat)
    if not keep_stream:
        loc.unlink(missing_ok=True)
    shutil.rmtree(spill, ignore_errors=True)
    return stat


def write_qc(out: Path, date: str, markets: dict, run: dict) -> Path:
    qc = {"date": date, "dataset": DATASET, "markets": markets, "run": run,
          "upstream": f"{NAS_AL2}/trade_pair/trade_pair_{date}.parquet"}
    p = out.with_suffix(".qc.json")
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(qc, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)
    return p


# ═══════════════ 0.3.0 新口径第一层: cn_eq_stock_l2_tail_taker (内部便携包口径, SPEC §4.1 / §4.6) ═══════════════
# 一行 = 标的 × (side, act, prel, sess, tsb) 一个格子:
#   side  0 买方 / 1 卖方 (每笔成交拆两条)
#   act   本方是否主动方 (便携包规则, 按委托时刻): 买方主动 = 卖方委托时刻 < 买方委托时刻, 或 买方时刻缺且卖方有;
#         卖方主动对称。两侧时刻都缺 (2021-07-23 前沪市) 或同刻 → 两侧都记 0
#   prel  相对收盘价 −1 / 0 / 1; 收盘价 = 全天按成交时刻最后一笔成交价 (便携包 close_map)
#   sess  0 连续竞价 [14:30, 14:57) / 1 收盘集合竞价 [14:57, 15:01) / 2 盘后定价 (≥ 15:01, 科创板 / 创业板)
#   tsb   单笔成交金额档: 0 <1万 / 1 [1,2)万 / 2 [2,5)万 / 3 ≥5万   (便携包小单 = tsb ∈ {0, 1})
# 度量: n / qty / amt / qdev / adev (偏离 = 成交价/收盘 − 1, bps) / close
# 尾盘 = 成交时刻 ≥ 14:30 (无上界, 同便携包); 只取 价 > 0 且 量 > 0 的成交 (同便携包)。

TAKER_DATASET = "cn_eq_stock_l2_tail_taker"
TAKER_DIR = PROJECT_ROOT / ".data" / "raw" / "derived" / TAKER_DATASET
TAKER_STREAM_ROOT = PROJECT_ROOT / ".data" / "tmp" / f"{TAKER_DATASET}_stream"
TRADE_EDGES = (1e4, 2e4, 5e4)


def taker_days() -> list[str]:
    return sorted(p.stem for p in TAKER_DIR.glob("*.parquet"))


def build_day_taker(date: str, stream: Path, keep_stream: bool = False, via: str = "smb") -> dict:
    """新口径第一层单日 → TAKER_DIR/<date>.parquet + <date>.qc.json (原子写)。

    via="smb": SMB 挂载上按列读 (约 450 MB/日); macOS 同一挂载只有一条 SMB 会话, 多进程不叠加吞吐。
    via="ssh": ssh 原样拉整文件到本地临时目录 (约 1.6 GB/日) 再按列读; 每个进程一条独立连接, 可与 smb 进程叠加。
    两种取数结果逐字节相同 (只是搬运方式不同)。
    """
    stream.mkdir(parents=True, exist_ok=True)
    whole = None
    if via == "ssh":
        from data.pipeline.sources.ugreen.l2_minute_flow.build import fetch as ssh_fetch
        whole, _, _ = ssh_fetch("trade_pair", date, stream)
        src = whole
    else:
        src = SMB_AL2 / "trade_pair" / f"trade_pair_{date}.parquet"
        if not SMB_AL2.exists():
            raise RuntimeError("NAS SMB 未挂载 (/Volumes/market), 先走 /auto-data:ugreen 复链")
        if not src.exists():
            raise FileNotFoundError(src)
    loc = stream / f"tk_{date}.parquet"
    stat: dict = {"date": date}
    t0 = time.time()
    con = duckdb.connect()
    con.execute(f"SET threads=8; SET memory_limit='{MEMORY}'")
    tmp = loc.with_suffix(".tmp")
    con.execute(f"""COPY (SELECT thscode, trade_time_ms AS tm, trade_price AS p, trade_quantity AS q,
                                 buy_order_time_ms AS bt, sell_order_time_ms AS st
                          FROM read_parquet('{src}') WHERE trade_price > 0 AND trade_quantity > 0)
                    TO '{tmp}' (FORMAT PARQUET, COMPRESSION ZSTD, COMPRESSION_LEVEL 1)""")
    tmp.replace(loc)
    stat.update(read_sec=round(time.time() - t0, 1), local_mb=round(loc.stat().st_size / 1e6))
    t1 = time.time()
    con.execute(f"CREATE TEMP TABLE cl AS SELECT thscode, arg_max(p, tm) AS close FROM '{loc}' GROUP BY 1")
    con.execute(f"CREATE TEMP TABLE tail AS SELECT * FROM '{loc}' WHERE tm >= {T_TAIL}")
    edges = " + ".join(f"(t.p * t.q >= {e:.0f})::INT" for e in TRADE_EDGES)
    con.execute(f"""
        CREATE TEMP TABLE x AS
        WITH s AS (
            SELECT thscode, tm, p, q, 0 AS side, (coalesce(st < bt, false) OR (bt IS NULL AND st IS NOT NULL)) AS act FROM tail
            UNION ALL
            SELECT thscode, tm, p, q, 1 AS side, (coalesce(bt < st, false) OR (st IS NULL AND bt IS NOT NULL)) AS act FROM tail)
        SELECT t.thscode, t.side, t.act::TINYINT AS act, t.p, t.q, c.close, (t.p / c.close - 1) * 1e4 AS dev,
               (CASE WHEN round(t.p * 1000) < round(c.close * 1000) THEN -1
                     WHEN round(t.p * 1000) = round(c.close * 1000) THEN 0 ELSE 1 END)::TINYINT AS prel,
               (CASE WHEN t.tm < {T_AUCTION} THEN 0 WHEN t.tm < {T_END} THEN 1 ELSE 2 END)::TINYINT AS sess,
               ({edges})::TINYINT AS tsb
        FROM s t JOIN cl c USING (thscode)""")
    TAKER_DIR.mkdir(parents=True, exist_ok=True)
    out = TAKER_DIR / f"{date}.parquet"
    otmp = out.with_name(out.name + ".tmp")
    con.execute(f"""
        COPY (SELECT thscode, side::TINYINT AS side, act, prel, sess, tsb, count(*)::INTEGER AS n, sum(q)::BIGINT AS qty,
                     sum(p * q) AS amt, sum(q * dev) AS qdev, sum(p * q * dev) AS adev, any_value(close) AS close
              FROM x GROUP BY ALL ORDER BY thscode, side, act, prel, sess, tsb)
        TO '{otmp}' (FORMAT PARQUET, COMPRESSION ZSTD)""")
    otmp.replace(out)
    rows = con.execute(f"""
        WITH d AS (SELECT right(thscode, 2) AS mkt, count(*) AS n_all, sum(p * q) AS amt_all, count(DISTINCT thscode) AS n_sym FROM '{loc}' GROUP BY 1),
             t AS (SELECT right(thscode, 2) AS mkt, count(*) AS n_tail, sum(p * q) AS amt_tail,
                          count(CASE WHEN tm >= {T_AUCTION} AND tm < {T_END} THEN 1 END) AS n_auction,
                          count(CASE WHEN tm >= {T_END} THEN 1 END) AS n_post,
                          count(CASE WHEN bt IS NULL AND st IS NULL THEN 1 END) AS n_both_time_null FROM tail GROUP BY 1),
             a AS (SELECT right(thscode, 2) AS mkt, sum(CASE WHEN side = 0 AND act = 1 THEN 1 ELSE 0 END) AS n_active_buy,
                          sum(CASE WHEN side = 1 AND act = 1 THEN 1 ELSE 0 END) AS n_active_sell FROM x GROUP BY 1)
        SELECT * FROM d LEFT JOIN t USING (mkt) LEFT JOIN a USING (mkt) ORDER BY mkt""").fetchall()
    cols = [c[0] for c in con.description]
    stat["n_rows_out"] = con.execute(f"SELECT count(*) FROM '{out}'").fetchone()[0]
    con.close()
    stat["agg_sec"] = round(time.time() - t1, 1)
    stat["out_mb"] = round(out.stat().st_size / 1e6, 1)
    markets = {r[0]: {c: (float(v) if isinstance(v, float) else (int(v) if v is not None else None)) for c, v in zip(cols[1:], r[1:])} for r in rows}
    qc = {"date": date, "dataset": TAKER_DATASET, "markets": markets, "run": stat,
          "upstream": f"{NAS_AL2}/trade_pair/trade_pair_{date}.parquet"}
    q = out.with_suffix(".qc.json")
    qt = q.with_name(q.name + ".tmp")
    qt.write_text(json.dumps(qc, ensure_ascii=False, indent=1), encoding="utf-8")
    qt.replace(q)
    if not keep_stream:
        loc.unlink(missing_ok=True)
        if whole is not None:
            whole.unlink(missing_ok=True)
    stat["via"] = via
    return stat

"""分时段识别的时段特征 (SPEC §4.11 E7 一小时 · §4.12 E8 30 分钟与 10 分钟)。

feat  一小时层: 连续竞价切 8 个半小时块, 滚动一小时 = 相邻两块 (7 个, 编号 0–6; 0/2/4/6 互不重叠), 另算全天版 (编号 9)。
      委托按挂单时刻归入时段; 28 个特征的定义与全天版 (dims.py / dims2.py / rolling.py) 逐字相同, 只换统计范围。
      只读本地缓存 logs/runs/lhb_l2_trial/nas_cache/, 不读 NAS。
fine  更短的两层: 30 分钟 8 个 (编号 100–107) 与 10 分钟 24 个 (编号 200–223), 作为新行追加到同一个逐日文件 (已含的日子跳过)。
work  跟在 fetch.py 后面干活 (§4.15): 清单里每个 (日期, 市场) 缓存齐了就把三层特征一次算出, 沪市先做原单还原 → winsh_<日>.parquet; 可分片 `work 0/3`
full  按日期范围把三层一次补齐 (§4.14): 没有文件的日子一次算出一小时层 + 全天 + 更短两层; 只缺更短两层的日子走行追加; 齐的跳过。
test  一小时层的检验 (intraday_test.py); 更短两层的检验见 intraday_fine.py。

从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/intraday.py feat 20240617      # 单日
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/intraday.py feat --all         # 2024 年全部交易日, 已有的跳过
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/intraday.py fine 20240617      # 追加更短两层 (单日, 带核对)
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/intraday.py fine --all
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/intraday.py full 20231001 20260331   # 起止日期 (含), 本地缓存里有的日子
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/intraday.py test
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/{win_<日>.parquet, e7_*.csv}
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

OUT = Path("logs/runs/lhb_l2_trial")
CACHE = OUT / "nas_cache"
AM0, AM1, PM0, PM1 = 34_200_000, 41_400_000, 46_800_000, 53_820_000
YEAR = "2024"
WINDOWS = {0: "09:30–10:30", 1: "10:00–11:00", 2: "10:30–11:30", 3: "11:00–13:30", 4: "13:00–14:00", 5: "13:30–14:30", 6: "14:00–14:57"}
HOURS = [0, 2, 4, 6]          # 互不重叠, 合起来 = 全天
DAY = 9
HALF = list(range(100, 108))  # 30 分钟, 互不重叠
TEN = list(range(200, 224))   # 10 分钟, 互不重叠
# 10 分钟块 (0–23) → 时段编号。一小时层: 滚动时段 w 由半小时块 w 与 w+1 组成, 全天 = 9
PAIRS = {"hour": [(b, w) for w in range(7) for b in range(24) if b // 3 in (w, w + 1)] + [(b, DAY) for b in range(24)],
         "fine": [(b, 100 + b // 3) for b in range(24)] + [(b, 200 + b) for b in range(24)]}


def label(w: int) -> str:
    """时段编号 → 起止时刻。"""
    if w in WINDOWS:
        return WINDOWS[w]
    if w == DAY:
        return "全天"
    step, i = (30, w - 100) if w < 200 else (10, w - 200)
    half = 120 // step
    base = 570 if i < half else 780
    a = base + (i % half) * step
    b = min(a + step, 897) if i >= half else a + step
    return f"{a // 60:02d}:{a % 60:02d}–{b // 60:02d}:{b % 60:02d}"
MIN_ORDERS, MIN_CANCELS = 30, 10

BEAT = ["g16_int_all", "g16_b1", "g16_b2", "d1_n_share", "g17_le20ms", "g17_b100", "g17_b250", "g17_b500"]
LIFE = ["g7_c_lt100", "g7_c_100_1s", "g7_c_1_10s", "g7_c_gt10m", "g7_wait_med"]
SIZE = ["F1_size_median", "F2_size_dispersion", "g8_big1m", "g8_small1w", "g8_p99_p50", "g8_gini"]
FILL = ["g10_partial_cancel", "g10_nfill", "g10_full_fill", "g10_sweep"]
CANC = ["F6_cancel_share", "F7_fast_cancel_share"]
PRICE = ["g9_deep", "g9_dev_iqr"]
HIT = ["g14_hit_size", "g14_hit_fresh"]
FEATS = BEAT + LIFE + SIZE + FILL + CANC + PRICE + HIT
CANCEL_BASED = set(BEAT) | {"g7_c_lt100", "g7_c_100_1s", "g7_c_1_10s", "g7_c_gt10m", "F7_fast_cancel_share"}


def cont(c: str) -> str:
    return f"(({c} >= {AM0} AND {c} < {AM1}) OR ({c} >= {PM0} AND {c} < {PM1}))"


def bucket(c: str) -> str:
    return f"(CASE WHEN {c} < {AM1} THEN ({c} - {AM0}) // 3000 ELSE 2400 + ({c} - {PM0}) // 3000 END)"


# 每毫秒的最新成交价。沪市没有成交序号, 同一笔主动单在同一毫秒内扫过多个价位时排序键相同 (实测占 7.7% 的 股票-毫秒), 旧写法只按排序键取最后一笔,
# 结果不确定 (同一份数据连跑两次不同); 现加第二排序键: 主动买单按价格升序、主动卖单按价格降序 (先吃优价), 最后一笔 = 扫到的最差价。深市有成交序号, 不受影响。
PX_TABLE = """CREATE TEMP TABLE px AS SELECT thscode, tt, last(p ORDER BY sk, CASE WHEN bid > sid THEN p ELSE -p END) AS p
              FROM tp WHERE tt >= 33900000 GROUP BY thscode, tt"""
SYN = 4_000_000_000_000_000_000   # 沪市无引用号一侧的合成委托号起点 (远大于真实委托号, 「号大 = 后到」对它自然成立)


def cache_files(date: str, market: str = "SZ") -> tuple[Path, Path]:
    tag = "" if market == "SZ" else "sh_"
    return CACHE / f"trade_pair_{tag}{date}.parquet", CACHE / f"cancel_pair_{tag}{date}.parquet"


def win_file(date: str, market: str = "SZ") -> Path:
    return OUT / (f"win_{date}.parquet" if market == "SZ" else f"winsh_{date}.parquet")


def sh_restore(con) -> dict:
    """沪市原单还原 (SPEC §4.15 三): 把 tp / cp 改写成与深市同形, 下游 SQL 不变。

    沪市即时全部成交的订单不进委托流 (成交记录里该侧「订单缺失」); 进簿的订单委托量是进簿量。
    ① 缺失且带委托号的一侧: 按委托号归成一笔; ② 缺失且无委托号: 同一毫秒、同一方向的成交归成一笔, 给合成委托号;
    两者下单时刻 = 首笔成交时刻, 委托量 = 成交量之和, 委托价 = 最不利成交价, 记为限价单。
    ③ 委托流里有的订单: 原单量 = 进簿量 + 它作为后到一方的成交量。
    """
    con.execute(f"""CREATE TEMP TABLE t0 AS
        SELECT thscode, sk, tt, p, q, famt, bmiss AS bmiss0, smiss AS smiss0,
               coalesce(bid, {SYN} + tt) AS bid, coalesce(sid, {SYN} + tt) AS sid, bt, bp, bq, btype, st, sp, sq, stype FROM tp""")
    side = """SELECT thscode, {s} AS side, {me}id AS order_id, bool_or({me}miss0) AS miss, min(tt) AS first_tt, sum(q) AS fill_q,
                     {worst}(p) AS worst_p, any_value({me}t) AS flow_t, any_value({me}p) AS flow_p, any_value({me}q) AS flow_q,
                     sum(CASE WHEN {me}id > {ot}id THEN q ELSE 0 END) AS taker_q
              FROM t0 GROUP BY thscode, {me}id"""
    con.execute("CREATE TEMP TABLE ofix AS " + side.format(s=1, me="b", ot="s", worst="max") + " UNION ALL " + side.format(s=-1, me="s", ot="b", worst="min"))
    chk = con.execute(f"""SELECT avg(miss::INT) AS 缺失订单占比, avg((miss AND order_id >= {SYN})::INT) AS 其中无委托号,
                                 sum(CASE WHEN miss THEN fill_q * worst_p END) / sum(fill_q * worst_p) AS 缺失订单成交额占比,
                                 avg(CASE WHEN miss THEN (taker_q >= fill_q)::INT END) AS 缺失订单全为后到一方,
                                 avg(CASE WHEN NOT miss THEN (taker_q > 0)::INT END) AS 进簿订单有进簿前成交 FROM ofix""").df().iloc[0].to_dict()
    # 验收恒等式: 委托流里有的订单, 进簿量 ≥ 进簿后的成交量 + 撤单量 (不闭合的比例)
    chk["进簿订单不闭合占比"] = con.execute("""SELECT avg((c.qty < coalesce(o.fill_q - o.taker_q, 0) + c.cq)::INT) FROM cp c
                                           LEFT JOIN ofix o ON c.thscode = o.thscode AND c.side = o.side AND c.order_id = o.order_id""").fetchone()[0]
    con.execute("""CREATE OR REPLACE TEMP TABLE tp AS
        SELECT t.thscode, t.sk, t.tt, t.p, t.q, t.famt,
               t.bid, false AS bmiss, CASE WHEN b.miss THEN b.first_tt ELSE t.bt END AS bt, CASE WHEN b.miss THEN b.worst_p ELSE t.bp END AS bp,
               CASE WHEN b.miss THEN b.fill_q ELSE t.bq + b.taker_q END AS bq, CASE WHEN b.miss THEN 'L' ELSE t.btype END AS btype, false AS bph,
               t.sid, false AS smiss, CASE WHEN a.miss THEN a.first_tt ELSE t.st END AS st, CASE WHEN a.miss THEN a.worst_p ELSE t.sp END AS sp,
               CASE WHEN a.miss THEN a.fill_q ELSE t.sq + a.taker_q END AS sq, CASE WHEN a.miss THEN 'L' ELSE t.stype END AS stype, false AS sph
        FROM t0 t JOIN ofix b ON t.thscode = b.thscode AND b.side = 1 AND t.bid = b.order_id
                  JOIN ofix a ON t.thscode = a.thscode AND a.side = -1 AND t.sid = a.order_id""")
    con.execute("""CREATE OR REPLACE TEMP TABLE cp AS
        SELECT c.thscode, c.side, c.order_id, c.otype, c.ot, c.price, c.qty + coalesce(o.taker_q, 0) AS qty, c.ct, c.cq
        FROM cp c LEFT JOIN ofix o ON c.thscode = o.thscode AND c.side = o.side AND c.order_id = o.order_id""")
    return chk


def open_orders(date: str, market: str = "SZ", check: dict | None = None, src: tuple | None = None, where: str | None = None, threads: int = 6,
                tmpdir: Path | None = None, memory: str | None = None, oc_view: bool = False):
    """读一天的逐笔, 建好 tp (成交) / cp (撤单) / filled / oall (每笔委托一行, 全部委托) / oc (其中连续竞价内挂出的有效限价委托) 临时表, 返回连接。
    market = SH 时先做原单还原。文件缺失返回 None。时段特征 (compute)、订单格子 (cells.py, §4.16) 与第一层计数表 (cagg.py, §4.18) 共用。
    src = (成交配对文件, 撤单文件) 时读指定文件而不是本地缓存; where 是加在两张表上的股票筛选条件 (全市场文件分片用);
    tmpdir / memory = 本进程专用的溢写目录与内存上限 (并行长跑用);
    oc_view = True 时 oc 建成视图而不另存一份 (全市场长跑用: 另存一份有效限价委托占单日计算的 9%, 结果相同)。"""
    f_tp, f_cp = src if src is not None else cache_files(date, market)
    if not Path(f_tp).exists() or not Path(f_cp).exists():
        return None
    flt = f" WHERE {where}" if where else ""
    con = duckdb.connect()
    con.execute(f"SET threads = {threads}")
    if tmpdir is not None:   # 并行进程必须各用各的溢写目录: 默认都写当前目录下的 .tmp/, 两个进程会互相写坏 (2026-11-15 长跑首日即因此失败)
        con.execute(f"SET temp_directory = '{tmpdir}'")
    if memory is not None:
        con.execute(f"SET memory_limit = '{memory}'")
    seqkey = "coalesce(trade_seq, greatest(coalesce(buy_order_id, 0), coalesce(sell_order_id, 0)))"
    con.execute(f"""
        CREATE TEMP TABLE tp AS
        SELECT thscode, {seqkey} AS sk, trade_time_ms AS tt, trade_price AS p, trade_quantity AS q, trade_price * trade_quantity AS famt,
               buy_order_id AS bid, buy_order_missing AS bmiss, buy_order_time_ms AS bt, buy_order_price AS bp,
               buy_order_quantity AS bq, buy_order_type AS btype, buy_placeholder AS bph,
               sell_order_id AS sid, sell_order_missing AS smiss, sell_order_time_ms AS st, sell_order_price AS sp,
               sell_order_quantity AS sq, sell_order_type AS stype, sell_placeholder AS sph
        FROM '{f_tp}'{flt}""")
    con.execute(f"""
        CREATE TEMP TABLE cp AS
        SELECT thscode, direction AS side, order_id, order_type AS otype, order_time_ms AS ot, order_price AS price,
               order_quantity AS qty, cancel_time_ms AS ct, cancel_quantity AS cq FROM '{f_cp}'{flt}""")
    if market == "SH":
        chk = sh_restore(con)
        if check is not None:
            check.update(chk)
    side_sql = """SELECT thscode, {side} AS side, {me}id AS order_id, min({me}t) AS ot, any_value({me}p) AS price,
                         any_value({me}q) AS qty, any_value({me}type) AS otype, bool_or({me}ph) AS ph,
                         count(*) AS n_fill, sum(q) AS fill_qty, sum(famt) AS fill_amt, min(tt) AS first_fill, max(tt) AS last_fill,
                         sum(CASE WHEN {c} AND NOT {ot}miss AND {me}id > {ot}id THEN famt ELSE 0 END) AS taker_amt
                  FROM tp WHERE NOT {me}miss AND {me}id IS NOT NULL GROUP BY thscode, {me}id"""
    con.execute("CREATE TEMP TABLE filled AS " + side_sql.format(side=1, me="b", ot="s", c=cont("tt"))
                + " UNION ALL " + side_sql.format(side=-1, me="s", ot="b", c=cont("tt")))
    # 与 dims2.py 相同的委托口径: 连续竞价内挂出的、有真实价格的限价委托; blk = 10 分钟块 0..23
    con.execute("""
        CREATE TEMP TABLE oall AS
        SELECT coalesce(f.thscode, c.thscode) AS thscode, coalesce(f.side, c.side) AS side, coalesce(f.order_id, c.order_id) AS order_id,
               coalesce(f.ot, c.ot) AS ot, coalesce(f.price, c.price) AS price, coalesce(f.qty, c.qty) AS qty,
               coalesce(f.otype, c.otype) AS otype, coalesce(f.ph, c.otype <> 'L' OR c.price <= 0) AS ph,
               coalesce(f.n_fill, 0) AS n_fill, coalesce(f.fill_qty, 0) AS fill_qty, coalesce(f.fill_amt, 0) AS fill_amt,
               f.first_fill, f.last_fill, coalesce(f.taker_amt, 0) AS taker_amt, c.ct, coalesce(c.cq, 0) AS cq
        FROM filled f FULL OUTER JOIN cp c ON f.thscode = c.thscode AND f.side = c.side AND f.order_id = c.order_id""")
    con.execute(f"""
        CREATE TEMP {'VIEW' if oc_view else 'TABLE'} oc AS
        SELECT thscode, side, order_id, ot, price, qty, price * qty AS amt, n_fill, fill_qty, fill_amt, first_fill, last_fill, taker_amt, ct, cq,
               {bucket('ot')} // 200 AS blk
        FROM oall WHERE otype = 'L' AND NOT ph AND price > 0 AND {cont('ot')}""")
    return con


def compute(date: str, mode: str, market: str = "SZ", check: dict | None = None) -> pd.DataFrame | None:
    """算一天的时段特征。mode = hour (一小时层 + 全天) 或 fine (30 分钟 + 10 分钟)。market = SH 时先做原单还原。"""
    con = open_orders(date, market, check)
    if con is None:
        return None
    con.execute(PX_TABLE)
    con.execute("CREATE TEMP TABLE wm AS SELECT * FROM (VALUES " + ", ".join(f"({b}, {w})" for b, w in PAIRS[mode]) + ") t(blk, w)")
    con.execute("CREATE TEMP TABLE ow AS SELECT oc.*, wm.w FROM oc JOIN wm USING (blk)")

    q = {}
    q["a"] = """SELECT thscode, side, w, count(*) AS n_ord, sum(amt) AS w_amt, sum((cq > 0)::INT) AS n_can, sum(fill_amt) AS w_fill,
                       sum((cq > 0 AND ct - ot < 100)::INT) / nullif(sum((cq > 0)::INT), 0) AS g7_c_lt100,
                       sum((cq > 0 AND ct - ot >= 100 AND ct - ot < 1000)::INT) / nullif(sum((cq > 0)::INT), 0) AS g7_c_100_1s,
                       sum((cq > 0 AND ct - ot >= 1000 AND ct - ot < 10000)::INT) / nullif(sum((cq > 0)::INT), 0) AS g7_c_1_10s,
                       sum((cq > 0 AND ct - ot >= 600000)::INT) / nullif(sum((cq > 0)::INT), 0) AS g7_c_gt10m,
                       median(CASE WHEN n_fill > 0 AND taker_amt = 0 THEN ln(first_fill - ot + 10) END) AS g7_wait_med,
                       median(ln(amt)) AS F1_size_median, quantile_cont(ln(amt), 0.9) - quantile_cont(ln(amt), 0.1) AS F2_size_dispersion,
                       sum(CASE WHEN amt >= 1e6 THEN amt ELSE 0 END) / sum(amt) AS g8_big1m, avg((amt < 1e4)::INT) AS g8_small1w,
                       ln(quantile_cont(amt, 0.99) / quantile_cont(amt, 0.5)) AS g8_p99_p50,
                       sum(CASE WHEN fill_qty > 0 AND cq > 0 THEN amt ELSE 0 END) / sum(amt) AS g10_partial_cancel,
                       avg(CASE WHEN n_fill > 0 THEN ln(n_fill) END) AS g10_nfill,
                       sum(CASE WHEN fill_qty >= qty THEN amt ELSE 0 END) / sum(amt) AS g10_full_fill,
                       sum(CASE WHEN fill_qty >= qty AND taker_amt >= 0.999 * fill_amt AND last_fill - ot <= 10 THEN amt ELSE 0 END) / sum(amt) AS g10_sweep,
                       sum(price * cq) / sum(amt) AS F6_cancel_share,
                       sum(CASE WHEN cq > 0 AND ct - ot < 1000 THEN price * cq ELSE 0 END) / nullif(sum(price * cq), 0) AS F7_fast_cancel_share
                FROM ow GROUP BY 1, 2, 3"""
    beat = lambda ms: f"sum((abs(ct - ot - {ms}) <= 10)::INT) / count(*)"
    q["b"] = f"""SELECT thscode, side, w, {beat(1000)} AS g16_b1, {beat(2000)} AS g16_b2,
                        sum((ct - ot >= 990 AND ct - ot <= 60010 AND abs(ct - ot - round((ct - ot) / 1000.0) * 1000) <= 10)::INT) / count(*) AS g16_int_all,
                        sum((ct - ot BETWEEN 2990 AND 3010)::INT) / count(*) AS d1_n_share,
                        sum((ct - ot <= 20)::INT) / count(*) AS g17_le20ms, {beat(100)} AS g17_b100, {beat(250)} AS g17_b250, {beat(500)} AS g17_b500
                 FROM ow WHERE cq > 0 AND ct >= ot GROUP BY 1, 2, 3"""
    q["g"] = """WITH a AS (SELECT thscode, side, w, amt, row_number() OVER (PARTITION BY thscode, side, w ORDER BY amt) AS i,
                                  count(*) OVER (PARTITION BY thscode, side, w) AS n FROM ow)
                SELECT thscode, side, w, 2 * sum(i * amt) / (max(n) * sum(amt)) - (max(n) + 1.0) / max(n) AS g8_gini FROM a GROUP BY 1, 2, 3"""
    con.execute("""CREATE TEMP TABLE od AS SELECT oc.thscode, oc.side, oc.blk, oc.amt, oc.side * (oc.price / x.p - 1) AS dev
                   FROM oc ASOF LEFT JOIN px x ON oc.thscode = x.thscode AND oc.ot >= x.tt""")
    q["p"] = """SELECT thscode, side, w, quantile_cont(dev, 0.75) - quantile_cont(dev, 0.25) AS g9_dev_iqr,
                       sum(CASE WHEN dev < -0.02 THEN amt ELSE 0 END) / nullif(sum(CASE WHEN dev IS NOT NULL THEN amt END), 0) AS g9_deep
                FROM od JOIN wm USING (blk) GROUP BY 1, 2, 3"""
    # 对手结构: 连续竞价内、双方委托都是有效限价委托的成交; 按成交时刻归时段, 方向 = 主动方
    q["h"] = f"""WITH tj AS (SELECT t.thscode, {bucket('t.tt')} // 200 AS blk, t.famt, CASE WHEN t.bid > t.sid THEN 1 ELSE -1 END AS side,
                                    CASE WHEN t.bid > t.sid THEN t.tt - t.st ELSE t.tt - t.bt END AS hit_age,
                                    CASE WHEN t.bid > t.sid THEN t.sp * t.sq ELSE t.bp * t.bq END AS hit_amt
                             FROM tp t JOIN oc b ON t.thscode = b.thscode AND b.side = 1 AND t.bid = b.order_id
                                       JOIN oc s ON t.thscode = s.thscode AND s.side = -1 AND t.sid = s.order_id
                             WHERE {cont('t.tt')} AND NOT t.bmiss AND NOT t.smiss)
                 SELECT thscode, side, w, median(ln(hit_amt)) AS g14_hit_size, sum(CASE WHEN hit_age < 1000 THEN famt ELSE 0 END) / sum(famt) AS g14_hit_fresh
                 FROM tj JOIN wm USING (blk) WHERE hit_age >= 0 AND hit_amt > 0 GROUP BY 1, 2, 3"""
    res = con.execute(q["a"]).df()
    for k in ("b", "g", "p", "h"):
        res = res.merge(con.execute(q[k]).df(), on=["thscode", "side", "w"], how="left")
    res.insert(0, "date", pd.Timestamp(date))
    res["side"] = res["side"].map({1: "buy", -1: "sell"})
    return res[["date", "thscode", "side", "w", "n_ord", "n_can", "w_amt", "w_fill"] + FEATS]


def write(date: str, res: pd.DataFrame) -> None:
    res.to_parquet(OUT / f"win_{date}.parquet.tmp", index=False)
    (OUT / f"win_{date}.parquet.tmp").replace(OUT / f"win_{date}.parquet")


def run_day(date: str) -> dict:
    t0 = time.time()
    res = compute(date, "hour")
    if res is None:
        return {"date": date, "status": "本地缓存缺文件"}
    write(date, res)
    return {"date": date, "status": "ok", "行": len(res), "秒": round(time.time() - t0, 1)}


def append_fine(date: str) -> dict:
    """行追加: 读现有 (一小时层 + 全天) + 只算更短两层 + 拼接 + 原子替换; 已含更短两层的日子跳过。"""
    t0 = time.time()
    old = pd.read_parquet(OUT / f"win_{date}.parquet")
    if (old["w"] >= 100).any():
        return {"date": date, "status": "已含, 跳过"}
    new = compute(date, "fine")
    if new is None:
        return {"date": date, "status": "本地缓存缺文件"}
    write(date, pd.concat([old, new], ignore_index=True))
    return {"date": date, "status": "ok", "追加行": len(new), "秒": round(time.time() - t0, 1)}


def full_main(args: list[str]) -> None:
    """按日期范围补齐三层。已有产物只追加不覆盖。"""
    lo, hi = args[0], args[1] if len(args) > 1 else "99999999"
    for d in sorted(f.name.split("_")[2][:8] for f in CACHE.glob("trade_pair_*.parquet")):
        if not lo <= d <= hi or not (CACHE / f"cancel_pair_{d}.parquet").exists():
            continue
        t0 = time.time()
        if (OUT / f"win_{d}.parquet").exists():
            r = append_fine(d)
            if r["status"] == "ok":
                print(r, flush=True)
            continue
        a, b = compute(d, "hour"), compute(d, "fine")
        if a is None or b is None:
            print({"date": d, "status": "本地缓存缺文件"}, flush=True); continue
        write(d, pd.concat([a, b], ignore_index=True))
        print({"date": d, "status": "ok", "行": len(a) + len(b), "秒": round(time.time() - t0, 1)}, flush=True)


def block_px(date: str, market: str) -> None:
    """每只样本股票在 8 个半小时块末的最新成交价 (市场级等权走势用) → pxh_<市场>_<日>.parquet。"""
    f_tp, _ = cache_files(date, market)
    con = duckdb.connect()
    d = con.execute(f"""SELECT thscode, least({bucket('trade_time_ms')} // 600, 7) AS blk, arg_max(trade_price, trade_time_ms) AS last_px
                        FROM '{f_tp}' WHERE {cont('trade_time_ms')} GROUP BY 1, 2""").df()
    d.to_parquet(OUT / f"pxh_{market}_{date}.parquet.tmp", index=False)
    (OUT / f"pxh_{market}_{date}.parquet.tmp").replace(OUT / f"pxh_{market}_{date}.parquet")


def work_main(args: list[str]) -> None:
    """跟在取数后面干活 (SPEC §4.15): 清单里每个 (日期, 市场), 缓存齐了而时段特征还没有的就算 (三层一次写出); 取数进程都结束且没有可算的就退出。"""
    import json
    import subprocess

    k, n = (int(x) for x in args[0].split("/"))
    while True:
        bags = pd.read_parquet(OUT / "bags.parquet", columns=["date", "market"])
        pairs = sorted({(d.strftime("%Y%m%d"), m) for d, m in zip(bags["date"], bags["market"])}, reverse=True)[k::n]
        did = 0
        for date, mk in pairs:
            if not all(f.exists() for f in cache_files(date, mk)):
                continue
            if not (OUT / f"pxh_{mk}_{date}.parquet").exists():
                block_px(date, mk)
            if win_file(date, mk).exists():
                continue
            t0, chk = time.time(), {}
            a, b = compute(date, "hour", mk, chk), compute(date, "fine", mk)
            res = pd.concat([a, b], ignore_index=True)
            res.to_parquet(str(win_file(date, mk)) + ".tmp", index=False)
            Path(str(win_file(date, mk)) + ".tmp").replace(win_file(date, mk))
            did += 1
            print(json.dumps({"date": date, "market": mk, "status": "ok", "行": len(res), "秒": round(time.time() - t0, 1), **{k_: round(float(v), 3) for k_, v in chk.items()}}, ensure_ascii=False), flush=True)
        fetching = subprocess.run(["pgrep", "-f", "[f]etch.py"], capture_output=True).returncode == 0
        if did == 0 and not fetching:
            print(json.dumps({"status": "没有可算的, 取数也已结束, 退出"}, ensure_ascii=False), flush=True)
            return
        if did == 0:
            time.sleep(60)


def check_fine(date: str) -> None:
    """更短两层的委托数 / 委托金额 / 撤单数加起来应当等于全天; 相邻两个 30 分钟应当等于对应的滚动一小时。"""
    w = pd.read_parquet(OUT / f"win_{date}.parquet")
    key, val = ["thscode", "side"], ["n_ord", "n_can", "w_amt"]
    day = w[w["w"] == DAY].set_index(key)[val]
    out = {}
    for name, ws in (("30 分钟加总对全天", HALF), ("10 分钟加总对全天", TEN)):
        s = w[w["w"].isin(ws)].groupby(key)[val].sum().reindex(day.index).fillna(0)
        out[name] = float(((s - day).abs() / day.clip(lower=1)).max().max())
    for k in (0, 2, 4, 6):
        s = w[w["w"].isin([100 + k, 101 + k])].groupby(key)[val].sum()
        h = w[w["w"] == k].set_index(key)[val]
        out[f"两个 30 分钟对 {WINDOWS[k]}"] = float(((s.reindex(h.index).fillna(0) - h).abs() / h.clip(lower=1)).max().max())
    print(f"{date} 最大相对差: " + "; ".join(f"{k} {v:.1e}" for k, v in out.items()))


def check_day(date: str) -> None:
    """全天版 (w=9) 与已有全天特征逐值核对。"""
    w = pd.read_parquet(OUT / f"win_{date}.parquet")
    w = w[w["w"] == DAY].set_index(["thscode", "side"])
    d2 = pd.read_parquet(OUT / f"dims2_{date}.parquet").set_index(["thscode", "side"])
    d1 = pd.read_parquet(OUT / f"dims_{date}.parquet").set_index(["thscode", "side"])
    b = pd.read_parquet(OUT / "e2_base.parquet")
    b = b[b["date"] == pd.Timestamp(date)].set_index(["thscode", "side"])
    out = {}
    for c in FEATS:
        ref = d2[c] if c in d2.columns else d1[c] if c in d1.columns else b[c] if c in b.columns else None
        if ref is None:
            out[c] = "无对照"; continue
        j = pd.concat([w[c].rename("a"), ref.rename("b")], axis=1).dropna()
        out[c] = f"{(j['a'] - j['b']).abs().max():.2e} (n {len(j)})"
    print(f"{date} 全天版与已有全天特征的最大绝对差:"); print("  " + "; ".join(f"{k} {v}" for k, v in out.items()))


def feat_main(args: list[str]) -> None:
    if args and args[0] == "--all":
        days = sorted(f.name.split("_")[2][:8] for f in CACHE.glob(f"trade_pair_{YEAR}*.parquet"))
        for d in days:
            if (OUT / f"win_{d}.parquet").exists():
                continue
            print(run_day(d), flush=True)
    else:
        for d in args:
            print(run_day(d), flush=True)
            check_day(d)


def fine_main(args: list[str]) -> None:
    if args and args[0] == "--all":
        for d in sorted(f.name[4:12] for f in OUT.glob(f"win_{YEAR}*.parquet")):
            r = append_fine(d)
            if r["status"] == "ok":
                print(r, flush=True)
    else:
        for d in args:
            print(append_fine(d), flush=True)
            check_fine(d)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "feat":
        feat_main(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "fine":
        fine_main(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "work":
        work_main(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "full":
        full_main(sys.argv[2:])
    elif len(sys.argv) > 1 and sys.argv[1] == "test":
        import intraday_test  # noqa: F401  (检验部分见 intraday_test.py)

        intraday_test.main()

"""第一层: 细颗粒度计数表 (SPEC §4.18)。NAS 的逐笔每天只读一次, 流到本地临时文件, 汇总成六张表后删除; 此后的特征研究只读这六张表。

委托口径与时段特征相同 (intraday.open_orders: 沪市先做原单还原)。公共键: 股票 × 方向 × 半小时块 (连续竞价 8 块); 度量全部可加。
    life     有撤单的委托      存活时间 46 档 × 金额 5 档                      → 笔数 / 撤单金额
    size     全部委托          委托金额 42 档 (每个数量级 8 档)                → 笔数 / 委托金额 / 金额对数之和 (档内均值, 分位数用)
    fate     全部委托          结局 8 类 (成交程度 × 是否撤单) × 金额 5 档     → 笔数 / 委托金额 / 成交金额 / 撤单金额
    price    全部委托          委托价相对最新成交价的偏离 41 档 (+1 档无参考价) × 结局 3 类 → 笔数 / 委托金额 / 偏离之和 (档内均值)
    pricesz  全部委托          价位粗档 12 档 (+1 档无参考价) × 金额 5 档      → 笔数 / 委托金额
    wait     有成交的委托      等待首笔成交 26 档 (主动成交单列一档)           → 笔数
    nfill    有成交的委托      成交笔数 7 档 × 金额 5 档                       → 笔数 / 成交金额 / 成交笔数对数之和
    hit      连续竞价内的成交  (按主动方) 被吃挂单的挂出时长 9 档 × 被吃挂单金额 5 档 → 笔数 / 成交金额
    hitsz    连续竞价内的成交  (按主动方) 被吃挂单金额 42 档                   → 笔数 / 成交金额
    kind     全部委托 (含集合竞价与市价委托)  时段 11 段 (8 个半小时块 + 开盘集合竞价 + 收盘集合竞价 + 其他) × 类型 3 类 × 金额 5 档 → 笔数 / 委托金额 / 成交金额 / 撤单笔数
    trade    连续竞价内的成交 (只用成交配对表; 2026-11-18 新增, 两市全区间)  按成交 / 按委托号归并 × 主动 / 被动 × 金额 42 档 → 笔数 / 成交金额 / 成交笔数 / 成交笔数对数之和
             2021-07-23 之前沪市只有这一张 (上游沪市没有委托流与撤单, 只有成交与双方委托号)
各表按键排序后落盘 (压缩率明显更好)。每张表只交叉一到两个细分维度: 六维全交叉的体积接近逐笔本身 (实测全市场 407 MB/天), 不可行。

从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/cagg.py day 20240618 [本地成交配对文件 本地撤单文件]   # 单日两市, 带核对与计时
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/cagg.py work 0/2 [起始日 截止日]                       # 长跑分片: 逐日从 NAS 流入 → 汇总 → 删临时文件
    LHBFP_ORDER=asc .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/cagg.py work 0/2                         # 另一组: 从最早的日期往后建
产出: .data/tmp/lhbfp_grid/<表>/<表>_<市场>_<日>.parquet (只追加日期, 已有的跳过); 运行日志 logs/runs/lhb_l2_trial/cagg_*.log
股票范围: 全市场 (用户裁定)。环境变量 LHBFP_STOCKS 指向一个 parquet (列 date, thscode) 时只算清单内的票-日 (NAS 侧只读筛选), 仅调试用。
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import extract as X  # noqa: E402
import intraday as I  # noqa: E402

GRID = Path(".data/tmp/lhbfp_grid")
TMP = GRID / "_stream"
MARKETS = ("SZ", "SH")
SH_FIRST_DAY = "20210723"   # 上交所逐笔委托首日; 此前上游撤单表沪市为 0 行 (2026-11-18 在 NAS 抽查 20200102 / 20210722 确认), 沪市第一层无法构建
FIRST_DAY = "20200102"   # 2026-11-18 起: 上游 L2 派生表覆盖 2020-01-02 ~ 2026-10-22 (此前本地从 2021-08-02 建)
SHARDS = 16           # 每个市场按股票代码切几片 (控制内存; 2026-11-16 由 8 加到 16)
MEMORY = "3GB"        # 单进程 DuckDB 内存上限。四个进程并行时合计须远小于整机 24 GB:
                      # 原先 6GB × 4 = 整机内存, 2026-11-16 00:30 把机器撑到重启
MIN_MEM_LEVEL = 25    # 系统内存余量指标 (kern.memorystatus_level) 低于此值时, 新的一片先等待
MIN_FREE_GB = 60      # 本地剩余空间低于此值, 长跑自动停

# ── 分档边界 (第二层 dagg.py 复用) ──
SZ_EDGES = [10 ** (3 + k / 8) for k in range(41)]                      # 委托金额 42 档: 档号 = 不大于金额的边界个数; 1 万 / 10 万 / 100 万 / 1000 万在边界上
SZ5_AT = (9, 17, 25, 33)                                               # 细档 → 5 档 (不足 1 万 / 1–10 万 / 10–100 万 / 100–1000 万 / 1000 万以上)
SUB_EDGES = [21, 90, 100, 111, 240, 261, 490, 511]                     # 不足 990 毫秒的存活时间: 档号 1–9
LONG_EDGES = [120_000, 300_000, 600_000, 1_800_000, 3_600_000]         # 超过 60.01 秒: 档号 40–45
PX_NEG = [-0.10, -0.05, -0.03, -0.02, -0.015] + [round(-0.01 + 0.0005 * i, 4) for i in range(20)] + [0.0]   # dev >= 边界 (−1% 以内每 0.05% 一档)
PX_POS = [round(0.0005 * i, 4) for i in range(1, 11)] + [0.0075, 0.01, 0.02]   # 先 dev > 0, 再 dev >= 边界
N_PX = len(PX_NEG) + 1 + len(PX_POS) + 1                               # 41 档 (0–40); 档号 N_PX = 无参考价; 第 len(PX_NEG) 档 = 恰好等于最新价
NF_EDGES = [2, 3, 5, 9, 17, 33]                                        # 成交笔数 7 档
WAIT_EDGES = [10 ** (1 + k / 4) for k in range(1, 25)]                 # (等待毫秒 + 10) 的边界: 被动成交档号 1–25; 0 = 主动成交
AGE_EDGES = [10, 100, 316, 1000, 3162, 10_000, 60_000, 600_000]        # 被吃挂单的挂出时长 9 档
N_LIFE = 46


def nbins(expr: str, edges: list, op: str = ">=") -> str:
    return "(" + " + ".join(f"({expr} {op} {e!r})::INT" for e in edges) + ")"


SZ_SQL = lambda c: nbins(c, SZ_EDGES)                                  # noqa: E731
SZ5_SQL = lambda c: nbins(c, [1e4, 1e5, 1e6, 1e7])                     # noqa: E731
# 存活时间档: 0 负值 | 1–9 不足 990 毫秒 | 10/11 1 秒整数秒档 (整点前/后) | 12–19 2–9 秒整数秒 | 20/21 10 秒整数秒档 (整点前/后)
#            | 22 11–19 秒 | 23 20 秒 | 24 21–29 秒 | 25 30 秒 | 26 31–59 秒 | 27 60 秒 (以上为整数秒 ±10 毫秒)
#            | 28–36 两个整数秒之间 (1–2 秒 … 9–10 秒) | 37 10–20 秒 | 38 20–30 秒 | 39 30–60 秒 | 40–45 超过 60.01 秒
LIFE_SQL = f"""(CASE WHEN L < 0 THEN 0
    WHEN L < 990 THEN 1 + {nbins('L', SUB_EDGES)}
    WHEN L <= 60010 THEN (CASE WHEN abs(L - sec * 1000) <= 10 THEN
            (CASE WHEN sec = 1 THEN (CASE WHEN L < 1000 THEN 10 ELSE 11 END) WHEN sec < 10 THEN 10 + sec
                  WHEN sec = 10 THEN (CASE WHEN L < 10000 THEN 20 ELSE 21 END) WHEN sec < 20 THEN 22 WHEN sec = 20 THEN 23
                  WHEN sec < 30 THEN 24 WHEN sec = 30 THEN 25 WHEN sec < 60 THEN 26 ELSE 27 END)
        ELSE (CASE WHEN L < 10000 THEN 27 + L // 1000 WHEN L < 20000 THEN 37 WHEN L < 30000 THEN 38 ELSE 39 END) END)
    ELSE 40 + {nbins('L', LONG_EDGES)} END)"""
PX_SQL = f"(CASE WHEN dev IS NULL THEN {N_PX} ELSE {nbins('dev', PX_NEG)} + (dev > 0)::INT + {nbins('dev', PX_POS)} END)"
PXC_NEG, PXC_POS = [-0.05, -0.02, -0.01, -0.005, -0.002, 0.0], [0.002, 0.005, 0.01, 0.02]   # 价位粗档 12 档 (0–11; 6 = 恰好等于最新价), 12 = 无参考价
PXC_SQL = f"(CASE WHEN dev IS NULL THEN 12 ELSE {nbins('dev', PXC_NEG)} + (dev > 0)::INT + {nbins('dev', PXC_POS)} END)"
SWEEP = "(fill_qty >= qty AND taker_amt >= 0.999 * fill_amt AND last_fill - ot <= 10)"
FATE_SQL = f"((CASE WHEN {SWEEP} THEN 0 WHEN fill_qty >= qty THEN 1 WHEN fill_qty > 0 THEN 2 ELSE 3 END) * 2 + (cq > 0)::INT)"   # 成交程度 × 是否撤单
SEG_SQL = f"(CASE WHEN {I.cont('ot')} THEN {I.bucket('ot')} // 600 WHEN ot >= 33300000 AND ot < 33900000 THEN 8 WHEN ot >= 53820000 AND ot <= 54000000 THEN 9 ELSE 10 END)"   # 0–7 半小时块, 8 开盘集合竞价, 9 收盘集合竞价, 10 其他

# 「被吃挂单」的底表: 成交 × 买方委托 × 卖方委托 的连接。按挂出时长、按金额两张汇总表共用, 每片只连接一次
# (2026-11-16 前两张表各连一遍, 占单日计算的 23%)
HIT_TABLE = f"""CREATE TEMP TABLE hs AS SELECT * FROM (SELECT t.thscode, {I.bucket('t.tt')} // 200 AS blk, t.famt, CASE WHEN t.bid > t.sid THEN 1 ELSE -1 END AS side,
                      CASE WHEN t.bid > t.sid THEN t.tt - t.st ELSE t.tt - t.bt END AS hit_age,
                      CASE WHEN t.bid > t.sid THEN t.sp * t.sq ELSE t.bp * t.bq END AS hit_amt
               FROM tp t JOIN oc b ON t.thscode = b.thscode AND b.side = 1 AND t.bid = b.order_id
                         JOIN oc s ON t.thscode = s.thscode AND s.side = -1 AND t.sid = s.order_id
               WHERE {I.cont('t.tt')} AND NOT t.bmiss AND NOT t.smiss) WHERE hit_age >= 0 AND hit_amt > 0"""
KEY = "thscode, side::TINYINT AS side, (blk // 3)::TINYINT AS hb"   # hb = 半小时块 0–7 (用户 2026-11-15 裁定: 全市场 + 时间块 30 分钟)
QUERIES = {
    "life": f"""SELECT {KEY}, {LIFE_SQL}::TINYINT AS lb, {SZ5_SQL('amt')}::TINYINT AS sz5, count(*)::INT AS n, sum(price * cq) AS can_amt
                FROM (SELECT *, ct - ot AS L, round((ct - ot) / 1000.0)::BIGINT AS sec FROM oc WHERE cq > 0) GROUP BY ALL ORDER BY ALL""",
    "size": f"SELECT {KEY}, {SZ_SQL('amt')}::TINYINT AS sz, count(*)::INT AS n, sum(amt) AS amt, sum(ln(amt)) AS sla FROM oc GROUP BY ALL ORDER BY ALL",
    "fate": f"""SELECT {KEY}, {FATE_SQL}::TINYINT AS fate, {SZ5_SQL('amt')}::TINYINT AS sz5,
                       count(*)::INT AS n, sum(amt) AS amt, sum(fill_amt) AS fill_amt, sum(price * cq) AS can_amt FROM oc GROUP BY ALL ORDER BY ALL""",
    "price": f"""SELECT {KEY}, {PX_SQL}::TINYINT AS pb, (CASE WHEN fill_qty > 0 THEN 0 WHEN cq > 0 THEN 1 ELSE 2 END)::TINYINT AS f3,
                        count(*)::INT AS n, sum(amt) AS amt, sum(dev) AS sdev FROM od GROUP BY ALL ORDER BY ALL""",
    "pricesz": f"SELECT {KEY}, {PXC_SQL}::TINYINT AS pc, {SZ5_SQL('amt')}::TINYINT AS sz5, count(*)::INT AS n, sum(amt) AS amt FROM od GROUP BY ALL ORDER BY ALL",
    "wait": f"""SELECT {KEY}, (CASE WHEN taker_amt > 0 THEN 0 ELSE 1 + {nbins('first_fill - ot + 10', WAIT_EDGES)} END)::TINYINT AS wt, count(*)::INT AS n
                FROM oc WHERE n_fill > 0 GROUP BY ALL ORDER BY ALL""",
    "nfill": f"""SELECT {KEY}, {nbins('n_fill', NF_EDGES)}::TINYINT AS nf, {SZ5_SQL('amt')}::TINYINT AS sz5, count(*)::INT AS n, sum(fill_amt) AS fill_amt, sum(ln(n_fill)) AS sln
                 FROM oc WHERE n_fill > 0 GROUP BY ALL ORDER BY ALL""",
    "hit": f"""SELECT {KEY}, {nbins('hit_age', AGE_EDGES)}::TINYINT AS age, {SZ5_SQL('hit_amt')}::TINYINT AS hsz5, count(*)::INT AS n, sum(famt) AS famt
               FROM hs GROUP BY ALL ORDER BY ALL""",
    "hitsz": f"SELECT {KEY}, {SZ_SQL('hit_amt')}::TINYINT AS hsz, count(*)::INT AS n, sum(famt) AS famt FROM hs GROUP BY ALL ORDER BY ALL",
    "kind": f"""SELECT thscode, side::TINYINT AS side, {SEG_SQL}::TINYINT AS seg, kind::TINYINT AS kind, {SZ5_SQL('a')}::TINYINT AS sz5,
                       count(*)::INT AS n, sum(a) AS amt, sum(fill_amt) AS fill_amt, sum((cq > 0)::INT)::INT AS n_can
                FROM (SELECT *, CASE WHEN otype <> 'L' THEN 1 WHEN ph OR price <= 0 THEN 2 ELSE 0 END AS kind,
                             CASE WHEN otype = 'L' AND NOT ph AND price > 0 THEN price * qty ELSE fill_amt END AS a FROM oall WHERE ot IS NOT NULL)
                GROUP BY ALL ORDER BY ALL""",
}
TABLES = tuple(QUERIES)

# 成交侧表 (SPEC §4.32, 用户 2026-11-18 裁定): 只用成交配对表就能确定的统计, 两市全区间同一口径。
# 主动方 = 委托号较大的一方 (后到; 与被吃挂单表同一判定)。unit 0 = 按成交 (每笔成交买卖各一行), 1 = 按委托号归并 (该委托在连续竞价内的全部成交,
# 半小时块与主动 / 被动取它的第一笔成交, 金额档按它的成交金额合计)。role 0 = 主动, 1 = 被动。
TRADE = "trade"
TRADE_SQL = f"""
WITH t AS (SELECT thscode, tt, trade_price * trade_quantity AS famt, buy_order_id AS bid, sell_order_id AS sid, {I.bucket('tt')} // 600 AS hb
           FROM src WHERE {I.cont('tt')} AND trade_price > 0 AND trade_quantity > 0 AND buy_order_id IS NOT NULL AND sell_order_id IS NOT NULL),
legs AS (SELECT thscode, hb, tt, famt, 1 AS side, bid AS oid, (bid > sid)::INT AS taker FROM t
         UNION ALL SELECT thscode, hb, tt, famt, -1 AS side, sid AS oid, (sid > bid)::INT AS taker FROM t),
ords AS (SELECT thscode, side, oid, arg_min(hb, tt) AS hb, arg_min(taker, tt) AS taker, count(*) AS nf, sum(famt) AS amt FROM legs GROUP BY thscode, side, oid)
SELECT thscode, side::TINYINT AS side, hb::TINYINT AS hb, 0::TINYINT AS unit, (1 - taker)::TINYINT AS role, {SZ_SQL('famt')}::TINYINT AS sz,
       count(*)::INT AS n, sum(famt) AS amt, count(*)::BIGINT AS nf, 0.0::DOUBLE AS sln
FROM legs GROUP BY ALL
UNION ALL
SELECT thscode, side::TINYINT, hb::TINYINT, 1::TINYINT, (1 - taker)::TINYINT, {SZ_SQL('amt')}::TINYINT,
       count(*)::INT, sum(amt), sum(nf)::BIGINT, sum(ln(nf))::DOUBLE
FROM ords GROUP BY ALL
ORDER BY ALL"""


def compute_trade(date: str, market: str, f_tp, shards: int = SHARDS) -> pd.DataFrame | None:
    """一个 (交易日, 市场) 的成交侧表。按股票代码分片 (控制内存), 各片股票不重叠。"""
    TMP.mkdir(parents=True, exist_ok=True)
    suffix = f"%.{market}"
    syms = [r[0] for r in duckdb.sql(f"SELECT DISTINCT thscode FROM '{f_tp}' WHERE thscode LIKE '{suffix}' ORDER BY 1").fetchall()]
    if not syms:
        return None
    step = -(-len(syms) // shards)
    parts = []
    for i in range(0, len(syms), step):
        lo, hi = syms[i], syms[min(i + step, len(syms)) - 1]
        wait_memory()
        con = duckdb.connect()
        con.execute("SET threads = 4")
        con.execute(f"SET temp_directory = '{TMP / f'duck_{os.getpid()}'}'")
        con.execute(f"SET memory_limit = '{MEMORY}'")
        con.execute(f"""CREATE TEMP VIEW src AS SELECT thscode, trade_time_ms AS tt, trade_price, trade_quantity, buy_order_id, sell_order_id
                        FROM '{f_tp}' WHERE thscode >= '{lo}' AND thscode <= '{hi}' AND thscode LIKE '{suffix}'""")
        parts.append(con.execute(TRADE_SQL).df())
        con.close()
    res = pd.concat(parts, ignore_index=True)
    a0 = res[res["unit"] == 0].groupby("side")["amt"].sum()
    a1 = res[res["unit"] == 1].groupby("side")["amt"].sum()
    n0 = res[res["unit"] == 0].groupby("side")["n"].sum()
    assert np.allclose(a0, a1, rtol=1e-9) and np.allclose(a0.loc[1], a0.loc[-1], rtol=1e-9), "按成交与按委托的成交金额合计、买卖两侧的成交金额合计都应相等"
    assert int(n0.loc[1]) == int(n0.loc[-1]) == int(res[res["unit"] == 1].groupby("side")["nf"].sum().loc[1]), "两侧成交笔数、按委托归并后的成交笔数合计应相等"
    return res


def grid_file(table: str, date: str, market: str) -> Path:
    return GRID / table / f"{table}_{market}_{date}.parquet"


def markets_for(date: str) -> tuple:
    """该交易日能建第一层的市场: 2021-07-23 之前只有深市。"""
    return MARKETS if date >= SH_FIRST_DAY else ("SZ",)


def done(date: str, market: str) -> bool:
    return all(grid_file(t, date, market).exists() for t in TABLES)


def wait_memory(limit: int = MIN_MEM_LEVEL, max_wait: int = 1800) -> None:
    """系统内存吃紧时先等 (最多半小时), 不往上叠新的一片。"""
    t0 = time.time()
    while time.time() - t0 < max_wait:
        try:
            lvl = int(subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True).stdout)
        except ValueError:
            return
        if lvl >= limit:
            return
        time.sleep(30)


def compute(date: str, market: str, src: tuple, shards: int = SHARDS, threads: int = 4) -> tuple[dict, dict] | None:
    """一个 (交易日, 市场) 的六张表。按股票代码分片, 逐片建委托表再汇总 (各片股票不重叠, 直接拼接)。"""
    f_tp, f_cp = src
    TMP.mkdir(parents=True, exist_ok=True)
    suffix = f"%.{market}"
    syms = [r[0] for r in duckdb.sql(f"SELECT DISTINCT thscode FROM '{f_cp}' WHERE thscode LIKE '{suffix}' UNION SELECT DISTINCT thscode FROM '{f_tp}' WHERE thscode LIKE '{suffix}' ORDER BY 1").fetchall()]
    if not syms:
        return None
    step = -(-len(syms) // shards)
    parts, chk = {t: [] for t in TABLES}, {"股票": len(syms), "委托": 0, "有效限价委托": 0}
    for i in range(0, len(syms), step):
        lo, hi = syms[i], syms[min(i + step, len(syms)) - 1]
        c: dict = {}
        wait_memory()
        con = I.open_orders(date, market, check=c, src=src, where=f"thscode >= '{lo}' AND thscode <= '{hi}' AND thscode LIKE '{suffix}'", threads=threads,
                            tmpdir=TMP / f"duck_{os.getpid()}", memory=MEMORY, oc_view=True)
        con.execute(I.PX_TABLE)
        con.execute(HIT_TABLE)
        con.execute("""CREATE TEMP TABLE od AS SELECT oc.thscode, oc.side, oc.blk, oc.amt, oc.fill_qty, oc.cq, oc.side * (oc.price / x.p - 1) AS dev
                       FROM oc ASOF LEFT JOIN px x ON oc.thscode = x.thscode AND oc.ot >= x.tt""")
        for t in TABLES:
            parts[t].append(con.execute(QUERIES[t]).df())
        chk["委托"] += con.execute("SELECT count(*) FROM oall").fetchone()[0]
        chk["有效限价委托"] += con.execute("SELECT count(*) FROM oc").fetchone()[0]
        if market == "SH":   # 原单还原的验收量: 各片按委托数加权
            n = con.execute("SELECT count(*) FROM cp").fetchone()[0]
            chk["_闭合分子"] = chk.get("_闭合分子", 0) + (c.get("进簿订单不闭合占比") or 0) * n
            chk["_闭合分母"] = chk.get("_闭合分母", 0) + n
        con.close()
    if market == "SH":
        chk["进簿订单不闭合占比"] = chk.pop("_闭合分子") / max(chk.pop("_闭合分母"), 1)
    res = {t: pd.concat(parts[t], ignore_index=True) for t in TABLES}
    n_oc = chk["有效限价委托"]   # 各表互相对得上才落盘
    assert int(res["size"]["n"].sum()) == n_oc == int(res["fate"]["n"].sum()) == int(res["price"]["n"].sum()) == int(res["pricesz"]["n"].sum()), "四张全量表的笔数合计应等于有效限价委托数"
    assert int(res["life"]["n"].sum()) == int(res["fate"].loc[res["fate"]["fate"] % 2 == 1, "n"].sum()), "存活时间表应覆盖全部有撤单的委托"
    assert int(res["wait"]["n"].sum()) == int(res["nfill"]["n"].sum()) and int(res["hit"]["n"].sum()) == int(res["hitsz"]["n"].sum()) and int(res["kind"]["n"].sum()) <= chk["委托"]
    if int(res["life"]["n"].sum()) == 0:   # 整个市场一天没有一笔撤单 = 基础表这一天缺撤单 (沪市 2024-06-17 / 2025-09-25): 不落盘, 等源头补好后重跑自动补上
        return None
    return res, chk


def write_one(table: str, date: str, market: str, df: pd.DataFrame) -> int:
    f = grid_file(table, date, market)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    df.to_parquet(tmp, index=False, compression="zstd", compression_level=9)
    tmp.replace(f)
    return f.stat().st_size


def write(date: str, market: str, res: dict) -> int:
    size = 0
    for t in TABLES:
        f = grid_file(t, date, market)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        res[t].to_parquet(tmp, index=False, compression="zstd", compression_level=9)
        tmp.replace(f)
        size += f.stat().st_size
    return size


# ── 从 NAS 流入 (只读; NAS 侧不落文件) ──
def pull(date: str, stocks: list[str] | None, trade_only: bool = False) -> tuple[Path, Path | None]:
    TMP.mkdir(parents=True, exist_ok=True)
    out = []
    pairs = (("trade_pair", X.TP_COLS),) if trade_only else (("trade_pair", X.TP_COLS), ("cancel_pair", X.CP_COLS))
    for table, cols in pairs:
        dst = TMP / f"{table}_{date}_{os.getpid()}.parquet"
        path = f"{X.NAS_AL2}/{table}/{table}_{date}.parquet"
        if stocks is None:
            cmd, inp = f"cat {path}", None
        else:
            cmd, inp = f"{X.NAS_PY} - {path} {','.join(cols)} {','.join(stocks)}", X.REMOTE_FILTER.encode()
        with open(dst, "wb") as fh:
            r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", X.NAS, cmd], input=inp, stdout=fh, stderr=subprocess.PIPE, timeout=3600)
        if r.returncode != 0 or dst.stat().st_size == 0:
            for f in out + [dst]:
                f.unlink(missing_ok=True)
            raise RuntimeError(f"NAS 读取失败 {table} {date}: {r.stderr.decode()[-200:]}")
        out.append(dst)
    return out[0], (out[1] if len(out) > 1 else None)


def nas_days() -> list[str]:
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", X.NAS, f"ls {X.NAS_AL2}/trade_pair {X.NAS_AL2}/cancel_pair"], capture_output=True, text=True, timeout=120)
    tp = {x[11:19] for x in r.stdout.split() if x.startswith("trade_pair_") and x.endswith(".parquet")}
    cp = {x[12:20] for x in r.stdout.split() if x.startswith("cancel_pair_") and x.endswith(".parquet")}
    return sorted(tp & cp)


def trade_done(date: str, market: str) -> bool:
    return grid_file(TRADE, date, market).exists()


def run_day(date: str, src: tuple | None, stocks: list[str] | None = None) -> dict:
    t0 = time.time()
    todo = [m for m in markets_for(date) if not done(date, m)]
    todo_t = [m for m in MARKETS if not trade_done(date, m)]
    if not todo and not todo_t:
        return {"date": date, "status": "已有, 跳过"}
    pulled = src is None
    if pulled:
        src = pull(date, stocks, trade_only=not todo)
    rec = {"date": date, "status": "ok", "读取秒": round(time.time() - t0, 1), "读取MB": round(sum(Path(f).stat().st_size for f in src if f is not None) / 1e6)}
    try:
        for m in todo_t:
            t1 = time.time()
            tr = compute_trade(date, m, src[0])
            rec[f"{m}_成交侧"] = "无数据" if tr is None else {"行": len(tr), "落盘MB": round(write_one(TRADE, date, m, tr) / 1e6, 1), "秒": round(time.time() - t1, 1)}
        for m in todo:
            t1 = time.time()
            out = compute(date, m, src)
            if out is None:
                rec[m] = "无数据, 或基础表这一天缺撤单; 不落盘"
                continue
            res, chk = out
            rec[m] = {**chk, "落盘MB": round(write(date, m, res) / 1e6, 1), "行": {t: len(res[t]) for t in TABLES}, "秒": round(time.time() - t1, 1)}
    finally:
        if pulled:
            for f in src:
                if f is not None:
                    Path(f).unlink(missing_ok=True)
    rec["总秒"] = round(time.time() - t0, 1)
    return rec


def work_main(arg: str, lo: str = FIRST_DAY, hi: str = "99999999") -> None:
    k, n = (int(x) for x in arg.split("/"))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))   # 被停掉时走正常退出, 在途文件由 run_day 的 finally 删掉
    sample = pd.read_parquet(os.environ["LHBFP_STOCKS"]) if os.environ.get("LHBFP_STOCKS") else None
    days = [d for d in nas_days() if lo <= d <= hi and not (all(done(d, m) for m in markets_for(d)) and all(trade_done(d, m) for m in MARKETS))]
    asc = os.environ.get("LHBFP_ORDER") == "asc"   # 两组进程从两头往中间建 (一组从最近往前, 一组从最早往后), 互不重复; 相遇后已有的日期自动跳过
    days = sorted(days, reverse=not asc)[k::n]
    print(json.dumps({"分片": arg, "方向": "从最早往后" if asc else "从最近往前", "待算天数": len(days), "股票范围": "清单" if sample is not None else "全市场"}, ensure_ascii=False), flush=True)
    fails = 0
    for d in days:
        free = shutil.disk_usage(GRID).free / 1e9
        if free < MIN_FREE_GB:
            print(json.dumps({"status": f"本地剩余 {free:.0f} GB, 低于 {MIN_FREE_GB} GB, 停止"}, ensure_ascii=False), flush=True)
            break
        if fails >= 5:   # 连续失败多半是 NAS 掉线或在重写文件: 歇 10 分钟再试, 不空转
            print(json.dumps({"status": "连续 5 天失败, 暂停 10 分钟"}, ensure_ascii=False), flush=True)
            time.sleep(600)
            fails = 0
        stocks = None
        if sample is not None:
            stocks = sorted(sample.loc[sample["date"] == pd.Timestamp(d), "thscode"].unique())
            if not stocks:
                continue
        try:
            rec = run_day(d, None, stocks)
            fails = 0
        except Exception as e:  # noqa: BLE001  (单日失败不拖垮整批, 原因进日志, 下次重跑自动补)
            rec = {"date": d, "status": f"失败 {type(e).__name__}: {str(e)[:300]}"}
            fails += 1
        print(json.dumps(rec, ensure_ascii=False), flush=True)
    print(json.dumps({"status": "本片结束"}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "day":
        src = (Path(sys.argv[3]), Path(sys.argv[4])) if len(sys.argv) > 4 else None
        print(json.dumps(run_day(sys.argv[2], src), ensure_ascii=False, indent=1))
    elif sys.argv[1] == "work":
        work_main(*sys.argv[2:5])

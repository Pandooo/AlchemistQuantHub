"""委托重建 (SPEC §4.2): 从 NAS 的成交配对 + 撤单对, 拼出样本票-日的「每笔委托一行」与 3 秒格成交价。

取数方式: NAS 的文件共享通道在 L2 全历史补建期间极慢 (实测不足 1 MB/s), 所以改为
「NAS 侧用 pyarrow 只挑出样本股票所在的行组与行 → 经 SSH 流回本地 (实测约 20 MB/s) → 本地 DuckDB 做重建」。
NAS 侧只读, 不落任何文件; 筛出的小文件缓存在本地 logs/runs/lhb_l2_trial/nas_cache/ (非持久, 不入 git)。

从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/extract.py 20240617      # 单日
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/extract.py --all         # 样本内全部交易日, 已有的跳过
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

NAS = "panyue10@192.168.31.127"
NAS_AL2 = "/volume2/market/al2_store/derived"
NAS_PY = "/volume2/market/aqh_worker/.venv/bin/python3"
OUT = Path("logs/runs/lhb_l2_trial")
CACHE = OUT / "nas_cache"

TP_COLS = ["thscode", "trade_seq", "trade_time_ms", "trade_price", "trade_quantity"] + [
    f"{s}_order_{c}" for s in ("buy", "sell") for c in ("id", "missing", "time_ms", "price", "quantity", "type")
] + ["buy_placeholder", "sell_placeholder"]
CP_COLS = ["thscode", "direction", "order_id", "order_type", "order_time_ms", "order_price", "order_quantity",
           "cancel_time_ms", "cancel_quantity"]

# 在 NAS 上执行的只读筛选: 按行组统计跳过不含样本股票的行组, 只读需要的列, 结果写到标准输出
REMOTE_FILTER = r"""
import sys
import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc
path, cols, syms = sys.argv[1], sys.argv[2].split(","), sorted(sys.argv[3].split(","))
pf = pq.ParquetFile(path)
ci = pf.schema_arrow.get_field_index("thscode")
vals = pa.array(syms)
sink = pa.PythonFile(sys.stdout.buffer, mode="w")
w = None
for i in range(pf.metadata.num_row_groups):
    st = pf.metadata.row_group(i).column(ci).statistics
    if st is not None and st.has_min_max and not any(st.min <= s <= st.max for s in syms):
        continue
    t = pf.read_row_group(i, columns=cols)
    t = t.filter(pc.is_in(t["thscode"], value_set=vals))
    if t.num_rows == 0:
        continue
    if w is None:
        w = pq.ParquetWriter(sink, t.schema, compression="zstd")
    w.write_table(t)
if w is not None:
    w.close()
"""


def fetch(table: str, date: str, cols: list[str], syms: list[str]) -> Path:
    """NAS 侧筛选 → SSH 流回 → 本地缓存 (已有则直接用)。"""
    CACHE.mkdir(parents=True, exist_ok=True)
    dst = CACHE / f"{table}_{date}.parquet"
    if dst.exists() and dst.stat().st_size > 0:
        return dst
    remote = f"{NAS_PY} - {NAS_AL2}/{table}/{table}_{date}.parquet {','.join(cols)} {','.join(syms)}"
    tmp = dst.with_suffix(".tmp")
    with open(tmp, "wb") as fh:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", NAS, remote], input=REMOTE_FILTER.encode(), stdout=fh,
                           stderr=subprocess.PIPE, timeout=1800)
    if r.returncode != 0 or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"NAS 取数失败 {table} {date}: {r.stderr.decode()[-300:]}")
    tmp.replace(dst)
    return dst


# 连续竞价 (自午夜毫秒): 09:30–11:30, 13:00–14:57; 3 秒一格, 上午 0..2399, 下午 2400..4739
AM0, AM1, PM0, PM1 = 34_200_000, 41_400_000, 46_800_000, 53_820_000
CONT = f"((%s >= {AM0} AND %s < {AM1}) OR (%s >= {PM0} AND %s < {PM1}))"
BUCKET = f"CASE WHEN %s < {AM1} THEN (%s - {AM0}) // 3000 ELSE 2400 + (%s - {PM0}) // 3000 END"


def cont(col: str) -> str:
    return CONT % (col, col, col, col)


def bucket(col: str) -> str:
    return BUCKET % (col, col, col)


def run_day(date: str, bags: pd.DataFrame) -> dict:
    t0 = time.time()
    syms = bags.loc[bags["date"] == pd.Timestamp(date), ["thscode"]].drop_duplicates()
    sym_list = syms["thscode"].tolist()
    try:
        f_tp = fetch("trade_pair", date, TP_COLS, sym_list)
        f_cp = fetch("cancel_pair", date, CP_COLS, sym_list)
    except RuntimeError as e:
        return {"date": date, "status": str(e)[:200]}
    con = duckdb.connect()
    con.execute("SET threads = 4")
    con.register("syms", syms)

    con.execute(f"""
        CREATE TEMP TABLE tp AS
        SELECT thscode, trade_seq AS seq, trade_time_ms AS tt, trade_price AS p, trade_quantity AS q,
               buy_order_id AS bid, buy_order_missing AS bmiss, buy_order_time_ms AS bt, buy_order_price AS bp,
               buy_order_quantity AS bq, buy_order_type AS btype, buy_placeholder AS bph,
               sell_order_id AS sid, sell_order_missing AS smiss, sell_order_time_ms AS st, sell_order_price AS sp,
               sell_order_quantity AS sq, sell_order_type AS stype, sell_placeholder AS sph
        FROM read_parquet('{f_tp}') WHERE thscode IN (SELECT thscode FROM syms)
    """)
    con.execute(f"""
        CREATE TEMP TABLE cp AS
        SELECT thscode, direction AS side, order_id, order_type AS otype, order_time_ms AS ot,
               order_price AS price, order_quantity AS qty, cancel_time_ms AS ct, cancel_quantity AS cq
        FROM read_parquet('{f_cp}') WHERE thscode IN (SELECT thscode FROM syms)
    """)
    t_read = time.time() - t0

    # 成交过的委托: 买卖两侧分别按委托号聚合; 主动方 = 委托号更大 (后到) 的一方, 只在连续竞价且对手订单在场时判定
    side_sql = """
        SELECT thscode, {side} AS side, {me}id AS order_id, min({me}t) AS ot, any_value({me}p) AS price,
               any_value({me}q) AS qty, any_value({me}type) AS otype, bool_or({me}ph) AS ph,
               sum(p * q) AS fill_amt, max(tt) AS last_fill,
               sum(CASE WHEN {c} AND NOT {ot}miss AND {me}id > {ot}id THEN p * q ELSE 0 END) AS taker_amt,
               sum(CASE WHEN {c} AND NOT {ot}miss THEN p * q ELSE 0 END) AS known_amt
        FROM tp WHERE NOT {me}miss AND {me}id IS NOT NULL GROUP BY thscode, {me}id
    """
    con.execute("CREATE TEMP TABLE filled AS " + side_sql.format(side=1, me="b", ot="s", c=cont("tt"))
                + " UNION ALL " + side_sql.format(side=-1, me="s", ot="b", c=cont("tt")))

    con.execute(f"""
        CREATE TEMP TABLE orders AS
        SELECT coalesce(f.thscode, c.thscode) AS thscode, coalesce(f.side, c.side) AS side,
               coalesce(f.ot, c.ot) AS ot, coalesce(f.price, c.price) AS price, coalesce(f.qty, c.qty) AS qty,
               coalesce(f.otype, c.otype) AS otype,
               coalesce(f.ph, c.otype <> 'L' OR c.price <= 0) AS ph,
               coalesce(f.fill_amt, 0) AS fill_amt, coalesce(f.taker_amt, 0) AS taker_amt, coalesce(f.known_amt, 0) AS known_amt,
               f.last_fill, c.ct, coalesce(c.cq, 0) AS cq
        FROM filled f FULL OUTER JOIN cp c ON f.thscode = c.thscode AND f.side = c.side AND f.order_id = c.order_id
    """)
    stat = con.execute(f"""
        SELECT count(*) AS n_all,
               sum(CASE WHEN {cont('ot')} THEN 1 ELSE 0 END) AS n_cont,
               sum(CASE WHEN {cont('ot')} AND otype = 'L' AND NOT ph AND price > 0 THEN 1 ELSE 0 END) AS n_valid,
               sum(fill_amt) AS fill_all,
               sum(CASE WHEN {cont('ot')} AND otype = 'L' AND NOT ph AND price > 0 THEN fill_amt ELSE 0 END) AS fill_valid,
               sum(CASE WHEN ph OR otype <> 'L' THEN fill_amt ELSE 0 END) AS fill_placeholder
        FROM orders
    """).fetchone()
    types = dict(con.execute("SELECT otype, count(*) FROM orders GROUP BY 1 ORDER BY 2 DESC").fetchall())

    OUT.mkdir(parents=True, exist_ok=True)
    f_orders = OUT / f"orders_{date}.parquet"
    f_px = OUT / f"px_{date}.parquet"
    con.execute(f"""
        COPY (
            SELECT thscode, side::TINYINT AS side, ({bucket('ot')})::SMALLINT AS bucket,
                   (price * qty)::FLOAT AS amt, fill_amt::FLOAT AS fill_amt, taker_amt::FLOAT AS taker_amt,
                   known_amt::FLOAT AS known_amt, (price * cq)::FLOAT AS cancel_amt,
                   (coalesce(ct, last_fill) - ot)::BIGINT AS life_ms,
                   (cq > 0 AND ct - ot < 1000) AS fast_cancel
            FROM orders
            WHERE {cont('ot')} AND otype = 'L' AND NOT ph AND price > 0
            ORDER BY thscode, side, bucket
        ) TO '{f_orders}.tmp' (FORMAT PARQUET, COMPRESSION ZSTD)
    """)
    con.execute(f"""
        COPY (
            SELECT thscode, ({bucket('tt')})::SMALLINT AS bucket,
                   -- 格内最后一笔: 按成交时刻, 同毫秒按逐笔序号; 个别日子上游的逐笔序号整列为空 (2024-06-17), 退而用双方委托号的较大者
                   last(p ORDER BY tt, coalesce(seq, greatest(coalesce(bid, 0), coalesce(sid, 0)))) AS last_px,
                   sum(p * q)::DOUBLE AS trade_amt
            FROM tp WHERE {cont('tt')} GROUP BY 1, 2 ORDER BY 1, 2
        ) TO '{f_px}.tmp' (FORMAT PARQUET, COMPRESSION ZSTD)
    """)
    Path(f"{f_orders}.tmp").replace(f_orders)
    Path(f"{f_px}.tmp").replace(f_px)
    n_tp = con.execute("SELECT count(*) FROM tp").fetchone()[0]
    n_cp = con.execute("SELECT count(*) FROM cp").fetchone()[0]
    return {"date": date, "status": "ok", "股票": len(syms), "成交行": n_tp, "撤单行": n_cp,
            "委托总数": stat[0], "连续竞价内": stat[1], "有效价格委托": stat[2],
            "有效委托成交额占比": round(stat[4] / stat[3], 4) if stat[3] else None,
            "占位价委托成交额占比": round(stat[5] / stat[3], 4) if stat[3] else None,
            "委托类型": types, "取数加载秒": round(t_read, 1), "缓存MB": round((f_tp.stat().st_size + f_cp.stat().st_size) / 1e6, 1), "总秒": round(time.time() - t0, 1),
            "产出MB": round(f_orders.stat().st_size / 1e6, 1)}


def main() -> None:
    bags = pd.read_parquet(OUT / "bags.parquet")
    if sys.argv[1] == "--all":
        days = sorted(bags["date"].dt.strftime("%Y%m%d").unique())
    else:
        days = sys.argv[1:]
    for d in days:
        if (OUT / f"orders_{d}.parquet").exists() and (OUT / f"px_{d}.parquet").exists() and len(sys.argv) > 1 and sys.argv[1] == "--all":
            print(d, "已有, 跳过", flush=True)
            continue
        print(run_day(d, bags), flush=True)


if __name__ == "__main__":
    main()

"""九个扩展维度的票-日特征 (SPEC §4.7, E3)。

只读本地缓存 logs/runs/lhb_l2_trial/nas_cache/{trade_pair,cancel_pair}_<日>.parquet (extract.py 取回的样本股票明细), 不再读 NAS。
从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/dims.py 20240617     # 单日
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/dims.py --all        # 全部交易日, 已有的跳过
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/dims_<日>.parquet  (一行 = 股票 × 方向)
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

OUT = Path("logs/runs/lhb_l2_trial")
CACHE = OUT / "nas_cache"
AM0, AM1, PM0, PM1 = 34_200_000, 41_400_000, 46_800_000, 53_820_000      # 连续竞价 09:30–11:30, 13:00–14:57
AUC0, CLOSE1 = 33_300_000, 54_060_000                                     # 09:15; 15:01


def cont(c: str) -> str:
    return f"(({c} >= {AM0} AND {c} < {AM1}) OR ({c} >= {PM0} AND {c} < {PM1}))"


def bucket(c: str) -> str:
    return f"CASE WHEN {c} < {AM1} THEN ({c} - {AM0}) // 3000 ELSE 2400 + ({c} - {PM0}) // 3000 END"


def run_day(date: str) -> dict:
    t0 = time.time()
    f_tp, f_cp = CACHE / f"trade_pair_{date}.parquet", CACHE / f"cancel_pair_{date}.parquet"
    if not f_tp.exists() or not f_cp.exists():
        return {"date": date, "status": "本地缓存缺文件"}
    con = duckdb.connect()
    con.execute("SET threads = 6")
    seqkey = "coalesce(trade_seq, greatest(coalesce(buy_order_id, 0), coalesce(sell_order_id, 0)))"
    con.execute(f"""
        CREATE TEMP TABLE tp AS
        SELECT thscode, {seqkey} AS sk, trade_time_ms AS tt, trade_price AS p, trade_quantity AS q,
               buy_order_id AS bid, buy_order_missing AS bmiss, buy_order_time_ms AS bt, buy_order_price AS bp,
               buy_order_quantity AS bq, buy_order_type AS btype, buy_placeholder AS bph,
               sell_order_id AS sid, sell_order_missing AS smiss, sell_order_time_ms AS st, sell_order_price AS sp,
               sell_order_quantity AS sq, sell_order_type AS stype, sell_placeholder AS sph
        FROM '{f_tp}'""")
    con.execute(f"""
        CREATE TEMP TABLE cp AS
        SELECT thscode, direction AS side, order_id, order_type AS otype, order_time_ms AS ot, order_price AS price,
               order_quantity AS qty, cancel_time_ms AS ct, cancel_quantity AS cq FROM '{f_cp}'""")
    # 每笔委托一行 (成交过的 ∪ 被撤的), 带委托号
    side_sql = """SELECT thscode, {side} AS side, {me}id AS order_id, min({me}t) AS ot, any_value({me}p) AS price,
                         any_value({me}q) AS qty, any_value({me}type) AS otype, bool_or({me}ph) AS ph
                  FROM tp WHERE NOT {me}miss AND {me}id IS NOT NULL GROUP BY thscode, {me}id"""
    con.execute("CREATE TEMP TABLE filled AS " + side_sql.format(side=1, me="b") + " UNION ALL " + side_sql.format(side=-1, me="s"))
    con.execute("""
        CREATE TEMP TABLE o AS
        SELECT thscode, side, ot, price, qty, ct, cq, (price * qty) AS amt
        FROM (SELECT coalesce(f.thscode, c.thscode) AS thscode, coalesce(f.side, c.side) AS side, coalesce(f.ot, c.ot) AS ot,
                     coalesce(f.price, c.price) AS price, coalesce(f.qty, c.qty) AS qty, coalesce(f.otype, c.otype) AS otype,
                     coalesce(f.ph, c.otype <> 'L' OR c.price <= 0) AS ph, c.ct, coalesce(c.cq, 0) AS cq
              FROM filled f FULL OUTER JOIN cp c ON f.thscode = c.thscode AND f.side = c.side AND f.order_id = c.order_id)
        WHERE otype = 'L' AND NOT ph AND price > 0""")
    con.execute(f"CREATE TEMP TABLE oc AS SELECT * FROM o WHERE {cont('ot')}")            # 连续竞价内下的有效价格委托
    con.execute(f"CREATE TEMP TABLE px AS SELECT thscode, tt, last(p ORDER BY sk) AS p FROM tp WHERE tt >= 33900000 GROUP BY thscode, tt")

    # D1 三秒整撤单
    d1 = """SELECT thscode, side,
                   sum(CASE WHEN ct - ot BETWEEN 2990 AND 3010 THEN 1 ELSE 0 END) / count(*) AS d1_n_share,
                   sum(CASE WHEN ct - ot BETWEEN 2990 AND 3010 THEN price * cq ELSE 0 END) / sum(price * cq) AS d1_amt_share,
                   (sum(CASE WHEN ct - ot BETWEEN 2990 AND 3010 THEN 1 ELSE 0 END) / 3.0)
                     / nullif(sum(CASE WHEN ct - ot < 30000 THEN 1 ELSE 0 END) / 3000.0, 0) AS d1_lift,
                   count(*) AS n_cancel
            FROM oc WHERE cq > 0 AND ct >= ot GROUP BY 1, 2"""
    # D2 撤单前的价格走向
    con.execute(f"CREATE TEMP TABLE c0 AS SELECT thscode, side, ct, price, cq, price * cq AS camt, ct - 3000 AS t3, ct - 30000 AS t30 FROM oc WHERE cq > 0 AND {cont('ct')}")
    con.execute("CREATE TEMP TABLE c1 AS SELECT c0.*, x.p AS p0 FROM c0 ASOF LEFT JOIN px x ON c0.thscode = x.thscode AND c0.ct >= x.tt")
    con.execute("CREATE TEMP TABLE c2 AS SELECT c1.*, x.p AS p3 FROM c1 ASOF LEFT JOIN px x ON c1.thscode = x.thscode AND c1.t3 >= x.tt")
    con.execute("CREATE TEMP TABLE c3 AS SELECT c2.*, x.p AS p30 FROM c2 ASOF LEFT JOIN px x ON c2.thscode = x.thscode AND c2.t30 >= x.tt")
    d2 = """SELECT thscode, side,
                   sum(CASE WHEN side * (p0 / p3 - 1) < 0 THEN camt ELSE 0 END) / nullif(sum(CASE WHEN p0 <> p3 THEN camt ELSE 0 END), 0) AS d2_toward_3s,
                   sum(CASE WHEN side * (p0 / p30 - 1) < 0 THEN camt ELSE 0 END) / nullif(sum(CASE WHEN p0 <> p30 THEN camt ELSE 0 END), 0) AS d2_toward_30s,
                   sum(camt * side * (p0 / p3 - 1)) / nullif(sum(CASE WHEN p3 IS NOT NULL THEN camt END), 0) AS d2_move_3s,
                   sum(camt * side * (p0 / p30 - 1)) / nullif(sum(CASE WHEN p30 IS NOT NULL THEN camt END), 0) AS d2_move_30s
            FROM c3 GROUP BY 1, 2"""
    # D3 撤后重挂: 撤单后 1 秒内同股票同方向、数量等于撤单量的新委托
    con.execute("""CREATE TEMP TABLE rp AS
                   SELECT c0.thscode, c0.side, c0.camt, c0.price AS cprice, n.ot - c0.ct AS gap, n.price AS nprice
                   FROM c0 ASOF LEFT JOIN oc n ON c0.thscode = n.thscode AND c0.side = n.side AND c0.cq = n.qty AND c0.ct < n.ot""")
    d3 = """SELECT thscode, side,
                   sum(CASE WHEN gap <= 1000 THEN camt ELSE 0 END) / sum(camt) AS d3_repost_share,
                   median(CASE WHEN gap <= 1000 THEN ln(gap + 10) END) AS d3_gap_med,
                   avg(CASE WHEN gap <= 1000 THEN side * (nprice / cprice - 1) END) AS d3_reprice
            FROM rp GROUP BY 1, 2"""
    # D4 连发链: 同股票同方向、数量完全相同、间隔 ≤ 30 秒, 长度 ≥ 3
    def chain_sql(where: str, pre: str, full: bool) -> str:
        extra = f""", median(CASE WHEN len >= 4 THEN cv END) AS {pre}_gap_cv,
                     sum(CASE WHEN len >= 3 THEN nint ELSE 0 END) / nullif(sum(CASE WHEN len >= 3 THEN ngap ELSE 0 END), 0) AS {pre}_int_gap""" if full else ""
        return f"""
        WITH a AS (SELECT thscode, side, qty, ot, amt, ot - lag(ot) OVER (PARTITION BY thscode, side, qty ORDER BY ot) AS gap FROM oc WHERE {where}),
             g AS (SELECT *, sum(CASE WHEN gap IS NULL OR gap > 30000 THEN 1 ELSE 0 END) OVER (PARTITION BY thscode, side, qty ORDER BY ot ROWS UNBOUNDED PRECEDING) AS cid FROM a),
             ch AS (SELECT thscode, side, qty, cid, count(*) AS len, sum(amt) AS amt,
                           stddev_samp(CASE WHEN gap <= 30000 THEN gap END) / nullif(avg(CASE WHEN gap <= 30000 THEN gap END), 0) AS cv,
                           sum(CASE WHEN gap <= 30000 AND gap >= 1000 AND abs(gap - round(gap / 1000.0) * 1000) <= 20 THEN 1 ELSE 0 END) AS nint,
                           sum(CASE WHEN gap <= 30000 THEN 1 ELSE 0 END) AS ngap
                    FROM g GROUP BY 1, 2, 3, 4)
        SELECT thscode, side, sum(CASE WHEN len >= 3 THEN amt ELSE 0 END) / sum(amt) AS {pre}_chain_share,
               sum(CASE WHEN len >= 3 THEN amt * ln(len) END) / nullif(sum(CASE WHEN len >= 3 THEN amt END), 0) AS {pre}_chain_len{extra}
        FROM ch GROUP BY 1, 2"""
    d4 = chain_sql("TRUE", "d4", True)
    d4x = chain_sql("qty % 1000 <> 0 AND qty > 500", "d4x", False)
    # D5 整数偏好
    d5 = """SELECT thscode, side, avg((qty % 1000 = 0)::INT) AS d5_q1000, avg((qty % 10000 = 0)::INT) AS d5_q10000, avg((qty = 100)::INT) AS d5_one_lot,
                   avg((amt >= 10000 AND abs(amt - round(amt / 10000.0) * 10000) <= 100)::INT) AS d5_round_amt, count(*) AS n_order
            FROM oc GROUP BY 1, 2"""
    # D6 成交后价格走向 (主动方 = 委托号更大的一方)
    con.execute(f"""CREATE TEMP TABLE f0 AS SELECT thscode, tt, p, p * q AS famt, CASE WHEN bid > sid THEN 1 ELSE -1 END AS tside,
                                                  tt + 3000 AS t3, tt + 30000 AS t30, tt + 300000 AS t300
                    FROM tp WHERE {cont('tt')} AND NOT bmiss AND NOT smiss""")
    con.execute("CREATE TEMP TABLE f1 AS SELECT f0.*, x.p AS p3 FROM f0 ASOF LEFT JOIN px x ON f0.thscode = x.thscode AND f0.t3 >= x.tt")
    con.execute("CREATE TEMP TABLE f2 AS SELECT f1.*, x.p AS p30 FROM f1 ASOF LEFT JOIN px x ON f1.thscode = x.thscode AND f1.t30 >= x.tt")
    con.execute("CREATE TEMP TABLE f3 AS SELECT f2.*, x.p AS p300 FROM f2 ASOF LEFT JOIN px x ON f2.thscode = x.thscode AND f2.t300 >= x.tt")
    d6t = """SELECT thscode, tside AS side, sum(famt * tside * (p3 / p - 1)) / sum(famt) AS d6_taker_3s,
                    sum(famt * tside * (p30 / p - 1)) / sum(famt) AS d6_taker_30s, sum(famt * tside * (p300 / p - 1)) / sum(famt) AS d6_taker_300s
             FROM f3 GROUP BY 1, 2"""
    d6m = "SELECT thscode, -tside AS side, sum(famt * (-tside) * (p30 / p - 1)) / sum(famt) AS d6_maker_30s FROM f3 GROUP BY 1, 2"
    # D7 对孤立价格跳动的响应
    con.execute(f"""CREATE TEMP TABLE ev AS
                    WITH a AS (SELECT thscode, tt, p, lag(p) OVER (PARTITION BY thscode ORDER BY tt, sk) AS lp FROM tp WHERE {cont('tt')}),
                         b AS (SELECT thscode, tt, tt - lag(tt) OVER (PARTITION BY thscode ORDER BY tt) AS since FROM a WHERE lp IS NOT NULL AND p <> lp)
                    SELECT thscode, tt AS te FROM b WHERE since IS NULL OR since >= 3000""")
    con.execute("CREATE TEMP TABLE rc AS SELECT c0.thscode, c0.side, c0.ct - e.te AS dt FROM c0 ASOF LEFT JOIN ev e ON c0.thscode = e.thscode AND c0.ct >= e.te")
    con.execute("CREATE TEMP TABLE ro AS SELECT oc.thscode, oc.side, oc.ot - e.te AS dt FROM oc ASOF LEFT JOIN ev e ON oc.thscode = e.thscode AND oc.ot >= e.te")
    d7c = "SELECT thscode, side, sum((dt < 100)::INT) / nullif(sum((dt < 3000)::INT), 0) AS d7_cancel_fast, sum((dt < 3000)::INT) AS d7_n_cancel FROM rc GROUP BY 1, 2"
    d7o = "SELECT thscode, side, sum((dt < 100)::INT) / nullif(sum((dt < 3000)::INT), 0) AS d7_order_fast FROM ro GROUP BY 1, 2"
    # D8 买卖双向同步 (票-日级)
    con.execute(f"""CREATE TEMP TABLE grid AS
                    WITH s AS (SELECT DISTINCT thscode FROM oc), b AS (SELECT range AS bk FROM range(4740)),
                         na AS (SELECT thscode, {bucket('ot')} AS bk, sum(CASE WHEN side = 1 THEN amt ELSE 0 END) AS ob, sum(CASE WHEN side = -1 THEN amt ELSE 0 END) AS os FROM oc GROUP BY 1, 2),
                         ca AS (SELECT thscode, {bucket('ct')} AS bk, sum(CASE WHEN side = 1 THEN camt ELSE 0 END) AS cb, sum(CASE WHEN side = -1 THEN camt ELSE 0 END) AS cs FROM c0 GROUP BY 1, 2)
                    SELECT s.thscode, b.bk, coalesce(na.ob, 0) AS ob, coalesce(na.os, 0) AS os, coalesce(ca.cb, 0) AS cb, coalesce(ca.cs, 0) AS cs
                    FROM s CROSS JOIN b LEFT JOIN na ON s.thscode = na.thscode AND b.bk = na.bk LEFT JOIN ca ON s.thscode = ca.thscode AND b.bk = ca.bk""")
    d8 = """SELECT thscode, corr(ob, os) AS d8_order_corr, corr(cb, cs) AS d8_cancel_corr,
                   sum((ob > 0 AND os > 0)::INT) / nullif(sum((ob > 0 OR os > 0)::INT), 0) AS d8_both_share
            FROM grid GROUP BY 1"""
    # D9 时段形状与集合竞价 (这里要用全天的有效价格委托)
    d9 = f"""SELECT thscode, side,
                    sum(CASE WHEN ot >= {AUC0} AND ot < {AM0} THEN amt ELSE 0 END) / sum(amt) AS d9_open_auc,
                    sum(CASE WHEN ot >= {PM1} AND ot < {CLOSE1} THEN amt ELSE 0 END) / sum(amt) AS d9_close_auc,
                    sum(CASE WHEN ot >= {AUC0} AND ot < {AM0} THEN price * cq ELSE 0 END) / nullif(sum(CASE WHEN ot >= {AUC0} AND ot < {AM0} THEN amt ELSE 0 END), 0) AS d9_open_auc_cancel,
                    sum(CASE WHEN ot >= {AM0} AND ot < {AM0 + 1_800_000} THEN amt ELSE 0 END) / nullif(sum(CASE WHEN {cont('ot')} THEN amt ELSE 0 END), 0) AS d9_open30,
                    sum(CASE WHEN ot >= {PM1 - 1_620_000} AND ot < {PM1} THEN amt ELSE 0 END) / nullif(sum(CASE WHEN {cont('ot')} THEN amt ELSE 0 END), 0) AS d9_close27
             FROM o GROUP BY 1, 2"""

    parts = {k: con.execute(v).df() for k, v in dict(d1=d1, d2=d2, d3=d3, d4=d4, d4x=d4x, d5=d5, d6t=d6t, d6m=d6m, d7c=d7c, d7o=d7o, d9=d9).items()}
    res = parts["d5"]
    for k, v in parts.items():
        if k != "d5":
            res = res.merge(v, on=["thscode", "side"], how="left")
    res = res.merge(con.execute(d8).df(), on="thscode", how="left")
    res.insert(0, "date", pd.Timestamp(date))
    res["side"] = res["side"].map({1: "buy", -1: "sell"})
    res.to_parquet(OUT / f"dims_{date}.parquet", index=False)
    return {"date": date, "status": "ok", "行": len(res), "列": res.shape[1], "秒": round(time.time() - t0, 1)}


def main() -> None:
    if sys.argv[1] == "--all":
        days = sorted(f.name.split("_")[2][:8] for f in CACHE.glob("trade_pair_*.parquet"))
        for d in days:
            if (OUT / f"dims_{d}.parquet").exists():
                continue
            print(run_day(d), flush=True)
    else:
        for d in sys.argv[1:]:
            print(run_day(d), flush=True)


if __name__ == "__main__":
    main()

"""新增 16 个家族 63 个假设特征 (SPEC §4.8, E4)。

只读本地缓存 logs/runs/lhb_l2_trial/nas_cache/{trade_pair,cancel_pair}_<日>.parquet, 不读 NAS。
从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/dims2.py 20240617     # 单日
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/dims2.py --all        # 全部交易日, 已有的跳过
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/dims2.py --e1         # 只算 E1 的 37 天 (先行验证)
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/dims2_<日>.parquet  (一行 = 股票 × 方向; 票-日级特征买卖同值)
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

OUT = Path("logs/runs/lhb_l2_trial")
CACHE = OUT / "nas_cache"
AM0, AM1, PM0, PM1 = 34_200_000, 41_400_000, 46_800_000, 53_820_000


def cont(c: str) -> str:
    return f"(({c} >= {AM0} AND {c} < {AM1}) OR ({c} >= {PM0} AND {c} < {PM1}))"


def bucket(c: str) -> str:
    return f"(CASE WHEN {c} < {AM1} THEN ({c} - {AM0}) // 3000 ELSE 2400 + ({c} - {PM0}) // 3000 END)"


def run_day(date: str, bags: pd.DataFrame) -> dict:
    t0 = time.time()
    f_tp, f_cp = CACHE / f"trade_pair_{date}.parquet", CACHE / f"cancel_pair_{date}.parquet"
    if not f_tp.exists() or not f_cp.exists():
        return {"date": date, "status": "本地缓存缺文件"}
    con = duckdb.connect()
    con.execute("SET threads = 6")
    lim = bags.loc[bags["date"] == pd.Timestamp(date), ["thscode", "limit_up", "limit_down"]].rename(columns={"limit_up": "lu", "limit_down": "ld"})
    con.register("lim", lim)
    seqkey = "coalesce(trade_seq, greatest(coalesce(buy_order_id, 0), coalesce(sell_order_id, 0)))"
    con.execute(f"""
        CREATE TEMP TABLE tp AS
        SELECT thscode, {seqkey} AS sk, trade_time_ms AS tt, trade_price AS p, trade_quantity AS q, trade_price * trade_quantity AS famt,
               buy_order_id AS bid, buy_order_missing AS bmiss, buy_order_time_ms AS bt, buy_order_price AS bp,
               buy_order_quantity AS bq, buy_order_type AS btype, buy_placeholder AS bph,
               sell_order_id AS sid, sell_order_missing AS smiss, sell_order_time_ms AS st, sell_order_price AS sp,
               sell_order_quantity AS sq, sell_order_type AS stype, sell_placeholder AS sph
        FROM '{f_tp}'""")
    con.execute(f"""
        CREATE TEMP TABLE cp AS
        SELECT thscode, direction AS side, order_id, order_type AS otype, order_time_ms AS ot, order_price AS price,
               order_quantity AS qty, cancel_time_ms AS ct, cancel_quantity AS cq FROM '{f_cp}'""")
    side_sql = """SELECT thscode, {side} AS side, {me}id AS order_id, min({me}t) AS ot, any_value({me}p) AS price,
                         any_value({me}q) AS qty, any_value({me}type) AS otype, bool_or({me}ph) AS ph,
                         count(*) AS n_fill, sum(q) AS fill_qty, sum(famt) AS fill_amt, min(tt) AS first_fill, max(tt) AS last_fill,
                         sum(CASE WHEN {c} AND NOT {ot}miss AND {me}id > {ot}id THEN famt ELSE 0 END) AS taker_amt
                  FROM tp WHERE NOT {me}miss AND {me}id IS NOT NULL GROUP BY thscode, {me}id"""
    con.execute("CREATE TEMP TABLE filled AS " + side_sql.format(side=1, me="b", ot="s", c=cont("tt"))
                + " UNION ALL " + side_sql.format(side=-1, me="s", ot="b", c=cont("tt")))
    con.execute(f"""
        CREATE TEMP TABLE oc AS
        SELECT thscode, side, order_id, ot, price, qty, price * qty AS amt, n_fill, fill_qty, fill_amt, first_fill, last_fill, taker_amt, ct, cq,
               {bucket('ot')} AS bk
        FROM (SELECT coalesce(f.thscode, c.thscode) AS thscode, coalesce(f.side, c.side) AS side, coalesce(f.order_id, c.order_id) AS order_id,
                     coalesce(f.ot, c.ot) AS ot, coalesce(f.price, c.price) AS price, coalesce(f.qty, c.qty) AS qty,
                     coalesce(f.otype, c.otype) AS otype, coalesce(f.ph, c.otype <> 'L' OR c.price <= 0) AS ph,
                     coalesce(f.n_fill, 0) AS n_fill, coalesce(f.fill_qty, 0) AS fill_qty, coalesce(f.fill_amt, 0) AS fill_amt,
                     f.first_fill, f.last_fill, coalesce(f.taker_amt, 0) AS taker_amt, c.ct, coalesce(c.cq, 0) AS cq
              FROM filled f FULL OUTER JOIN cp c ON f.thscode = c.thscode AND f.side = c.side AND f.order_id = c.order_id)
        WHERE otype = 'L' AND NOT ph AND price > 0 AND {cont('coalesce(f.ot, c.ot)').replace('coalesce(f.ot, c.ot)', 'ot')}""")
    con.execute(f"CREATE TEMP TABLE px AS SELECT thscode, tt, last(p ORDER BY sk) AS p FROM tp WHERE tt >= 33900000 GROUP BY thscode, tt")
    # 大单 / 漫长订单的阈值 (该票当日 90% 分位)
    con.execute("""CREATE TEMP TABLE thr AS SELECT thscode, quantile_cont(amt, 0.9) AS a90,
                          quantile_cont(CASE WHEN n_fill > 0 THEN last_fill - ot END, 0.9) AS d90 FROM oc GROUP BY 1""")
    con.execute("""CREATE TEMP TABLE ob AS SELECT oc.*, (amt >= a90) AS big, (n_fill > 0 AND last_fill - ot >= d90) AS lng,
                          ((side = 1 AND lu > 0 AND price >= lu - 1e-6) OR (side = -1 AND ld > 0 AND price <= ld + 1e-6)) AS at_limit
                   FROM oc JOIN thr USING (thscode) LEFT JOIN lim USING (thscode)""")
    # 连续竞价内、双方委托都在场的成交, 带双方委托属性
    con.execute(f"""CREATE TEMP TABLE tj AS
                    SELECT t.thscode, t.tt, t.famt, CASE WHEN t.bid > t.sid THEN 1 ELSE -1 END AS tside, {bucket('t.tt')} AS bk,
                           b.big AS bbig, s.big AS sbig, b.lng AS blng, s.lng AS slng,
                           CASE WHEN t.bid > t.sid THEN t.tt - t.st ELSE t.tt - t.bt END AS hit_age,
                           CASE WHEN t.bid > t.sid THEN t.sp * t.sq ELSE t.bp * t.bq END AS hit_amt
                    FROM tp t JOIN ob b ON t.thscode = b.thscode AND b.side = 1 AND t.bid = b.order_id
                              JOIN ob s ON t.thscode = s.thscode AND s.side = -1 AND t.sid = s.order_id
                    WHERE {cont('t.tt')} AND NOT t.bmiss AND NOT t.smiss""")
    q = {}
    # ---- 票-日级 ----
    q["g1"] = """SELECT thscode, sum(CASE WHEN bbig AND sbig THEN famt ELSE 0 END) / sum(famt) AS g1_bb,
                        sum(CASE WHEN bbig AND NOT sbig THEN famt ELSE 0 END) / sum(famt) AS g1_bs,
                        sum(CASE WHEN NOT bbig AND sbig THEN famt ELSE 0 END) / sum(famt) AS g1_sb,
                        sum(CASE WHEN NOT bbig AND NOT sbig THEN famt ELSE 0 END) / sum(famt) AS g1_ss,
                        sum(CASE WHEN blng AND slng THEN famt ELSE 0 END) / sum(famt) AS g1_ll,
                        sum(CASE WHEN blng AND NOT slng THEN famt ELSE 0 END) / sum(famt) AS g1_ls,
                        sum(CASE WHEN NOT blng AND slng THEN famt ELSE 0 END) / sum(famt) AS g1_sl,
                        sum(tside * famt) / sum(famt) AS g3_imb_all,
                        sum(CASE WHEN tt < 36000000 THEN tside * famt ELSE 0 END) / nullif(sum(CASE WHEN tt < 36000000 THEN famt ELSE 0 END), 0) AS g3_imb_open30,
                        sum(CASE WHEN tt >= 52200000 THEN tside * famt ELSE 0 END) / nullif(sum(CASE WHEN tt >= 52200000 THEN famt ELSE 0 END), 0) AS g3_imb_close27,
                        sum(CASE WHEN (tside = 1 AND bbig) OR (tside = -1 AND sbig) THEN tside * famt ELSE 0 END)
                          / nullif(sum(CASE WHEN (tside = 1 AND bbig) OR (tside = -1 AND sbig) THEN famt ELSE 0 END), 0) AS g3_imb_big
                 FROM tj GROUP BY 1"""
    q["g2"] = """WITH e AS (SELECT thscode, tt, tside, sum(famt) AS a FROM tj GROUP BY 1, 2, 3),
                      g AS (SELECT *, tt - lag(tt) OVER (PARTITION BY thscode ORDER BY tt) AS gp, lead(tt) OVER (PARTITION BY thscode ORDER BY tt) - tt AS gn FROM e),
                      h AS (SELECT *, (coalesce(gp, 99999) >= 1000 AND coalesce(gn, 99999) >= 1000) AS iso FROM g)
                 SELECT thscode, sum(CASE WHEN iso THEN a ELSE 0 END) / sum(a) AS g2_iso_share,
                        sum(CASE WHEN iso THEN tside * a ELSE 0 END) / nullif(sum(CASE WHEN iso THEN a ELSE 0 END), 0) AS g2_iso_imb,
                        sum(CASE WHEN NOT iso THEN tside * a ELSE 0 END) / nullif(sum(CASE WHEN NOT iso THEN a ELSE 0 END), 0) AS g2_noniso_imb
                 FROM h GROUP BY 1"""
    q["g4"] = f"""WITH a AS (SELECT thscode, bk // 100 AS b5, sum(CASE WHEN side = 1 THEN amt ELSE 0 END) AS ob, sum(CASE WHEN side = -1 THEN amt ELSE 0 END) AS os,
                                   sum(CASE WHEN side = 1 AND cq > 0 AND {cont('ct')} THEN price * cq ELSE 0 END) AS cb,
                                   sum(CASE WHEN side = -1 AND cq > 0 AND {cont('ct')} THEN price * cq ELSE 0 END) AS cs
                            FROM oc GROUP BY 1, 2)
                  SELECT thscode, (sum(ob) - sum(os)) / sum(ob + os) AS g4_order_imb, (sum(cb) - sum(cs)) / nullif(sum(cb + cs), 0) AS g4_cancel_imb,
                         ((sum(ob) - sum(cb)) - (sum(os) - sum(cs))) / sum(ob + os) AS g4_net_imb,
                         stddev_samp(CASE WHEN ob + os > 0 THEN (ob - os) / (ob + os) END) AS g4_imb_vol
                  FROM a GROUP BY 1"""
    con.execute(f"""CREATE TEMP TABLE m1 AS
                    WITH a AS (SELECT thscode, {bucket('tt')} // 20 AS mi, last(p ORDER BY tt, sk) AS p, sum(famt) AS a FROM tp WHERE {cont('tt')} GROUP BY 1, 2),
                         s AS (SELECT thscode, bk // 20 AS mi, sum(tside * famt) AS sa FROM tj GROUP BY 1, 2)
                    SELECT a.thscode, a.mi, a.a, coalesce(s.sa, 0) AS sa, a.p / lag(a.p) OVER (PARTITION BY a.thscode ORDER BY a.mi) - 1 AS r
                    FROM a LEFT JOIN s ON a.thscode = s.thscode AND a.mi = s.mi""")
    q["g5"] = """SELECT thscode, sqrt(sum(r * r)) AS g5_rv,
                        (sum(CASE WHEN r > 0 THEN r * r ELSE 0 END) - sum(CASE WHEN r < 0 THEN r * r ELSE 0 END)) / nullif(sum(r * r), 0) AS g5_rsj,
                        max(r) AS g5_max1m, corr(abs(r), a) AS g5_pv_corr,
                        avg(abs(r) / nullif(a, 0)) * 1e8 AS g6_amihud, regr_slope(r, sa) * 1e8 AS g6_lambda
                 FROM m1 WHERE r IS NOT NULL GROUP BY 1"""
    con.execute("""CREATE TEMP TABLE bt0 AS SELECT thscode, tt, famt, tside, tt + 3000 AS t3, tt + 30000 AS t30 FROM tj
                   WHERE (tside = 1 AND bbig) OR (tside = -1 AND sbig)""")
    con.execute("CREATE TEMP TABLE bt1 AS SELECT bt0.*, x.p AS p3 FROM bt0 ASOF LEFT JOIN px x ON bt0.thscode = x.thscode AND bt0.t3 >= x.tt")
    con.execute("CREATE TEMP TABLE bt2 AS SELECT bt1.*, x.p AS p30 FROM bt1 ASOF LEFT JOIN px x ON bt1.thscode = x.thscode AND bt1.t30 >= x.tt")
    q["g6r"] = "SELECT thscode, sum(famt * (-tside) * (p30 / p3 - 1)) / sum(famt) AS g6_resil FROM bt2 GROUP BY 1"
    # ---- 买卖各一套 ----
    q["g7"] = """SELECT thscode, side,
                        sum((cq > 0 AND ct - ot < 100)::INT) / nullif(sum((cq > 0)::INT), 0) AS g7_c_lt100,
                        sum((cq > 0 AND ct - ot >= 100 AND ct - ot < 1000)::INT) / nullif(sum((cq > 0)::INT), 0) AS g7_c_100_1s,
                        sum((cq > 0 AND ct - ot >= 1000 AND ct - ot < 10000)::INT) / nullif(sum((cq > 0)::INT), 0) AS g7_c_1_10s,
                        sum((cq > 0 AND ct - ot >= 600000)::INT) / nullif(sum((cq > 0)::INT), 0) AS g7_c_gt10m,
                        median(CASE WHEN n_fill > 0 AND taker_amt = 0 THEN ln(first_fill - ot + 10) END) AS g7_wait_med,
                        sum(CASE WHEN amt >= 1e6 THEN amt ELSE 0 END) / sum(amt) AS g8_big1m, avg((amt < 1e4)::INT) AS g8_small1w,
                        ln(quantile_cont(amt, 0.99) / quantile_cont(amt, 0.5)) AS g8_p99_p50,
                        sum(CASE WHEN fill_qty > 0 AND cq > 0 THEN amt ELSE 0 END) / sum(amt) AS g10_partial_cancel,
                        avg(CASE WHEN n_fill > 0 THEN ln(n_fill) END) AS g10_nfill,
                        sum(CASE WHEN fill_qty >= qty THEN amt ELSE 0 END) / sum(amt) AS g10_full_fill,
                        sum(CASE WHEN fill_qty >= qty AND taker_amt >= 0.999 * fill_amt AND last_fill - ot <= 10 THEN amt ELSE 0 END) / sum(amt) AS g10_sweep,
                        sum(amt * bk) / sum(amt) / 4740.0 AS g13_time_com, sum(CASE WHEN bk < 2400 THEN amt ELSE 0 END) / sum(amt) AS g13_am_share,
                        sum(CASE WHEN at_limit THEN price * cq ELSE 0 END) / nullif(sum(price * cq), 0) AS g12_limit_cancel,
                        sum(CASE WHEN at_limit AND cq > 0 AND ct - ot < 3000 THEN price * cq ELSE 0 END) / nullif(sum(CASE WHEN at_limit THEN price * cq ELSE 0 END), 0) AS g12_limit_fast,
                        sum(CASE WHEN at_limit THEN amt ELSE 0 END) / sum(amt) AS g9_limit
                 FROM ob GROUP BY 1, 2"""
    q["g8g"] = """WITH a AS (SELECT thscode, side, amt, row_number() OVER (PARTITION BY thscode, side ORDER BY amt) AS i, count(*) OVER (PARTITION BY thscode, side) AS n FROM oc)
                  SELECT thscode, side, 2 * sum(i * amt) / (max(n) * sum(amt)) - (max(n) + 1.0) / max(n) AS g8_gini FROM a GROUP BY 1, 2"""
    con.execute("CREATE TEMP TABLE od AS SELECT oc.thscode, oc.side, oc.amt, oc.side * (oc.price / x.p - 1) AS dev FROM oc ASOF LEFT JOIN px x ON oc.thscode = x.thscode AND oc.ot >= x.tt")
    q["g9"] = """SELECT thscode, side, median(dev) AS g9_dev_med, quantile_cont(dev, 0.75) - quantile_cont(dev, 0.25) AS g9_dev_iqr,
                        sum(CASE WHEN dev > 0 THEN amt ELSE 0 END) / nullif(sum(CASE WHEN dev IS NOT NULL THEN amt END), 0) AS g9_improve,
                        sum(CASE WHEN dev < -0.02 THEN amt ELSE 0 END) / nullif(sum(CASE WHEN dev IS NOT NULL THEN amt END), 0) AS g9_deep
                 FROM od GROUP BY 1, 2"""
    q["g11"] = """WITH s AS (SELECT DISTINCT thscode FROM tj), b AS (SELECT range AS bk FROM range(4740)),
                       a AS (SELECT thscode, bk, sum(CASE WHEN tside = 1 THEN famt ELSE 0 END) AS tb, sum(CASE WHEN tside = -1 THEN famt ELSE 0 END) AS ts,
                                    sum(CASE WHEN tside = 1 AND bbig THEN famt ELSE 0 END) AS bb, sum(CASE WHEN tside = -1 AND sbig THEN famt ELSE 0 END) AS bs FROM tj GROUP BY 1, 2),
                       g AS (SELECT s.thscode, b.bk, coalesce(a.tb, 0) AS tb, coalesce(a.ts, 0) AS ts, coalesce(a.bb, 0) AS bb, coalesce(a.bs, 0) AS bs
                             FROM s CROSS JOIN b LEFT JOIN a ON s.thscode = a.thscode AND b.bk = a.bk),
                       h AS (SELECT *, lead(tb) OVER (PARTITION BY thscode ORDER BY bk) AS ntb, lead(ts) OVER (PARTITION BY thscode ORDER BY bk) AS nts FROM g)
                  SELECT thscode, side, CASE WHEN side = 1 THEN fb ELSE fs END AS g11_follow FROM (
                      SELECT thscode, sum(CASE WHEN ntb + nts > 0 THEN bb * (ntb - nts) / (ntb + nts) END) / nullif(sum(CASE WHEN ntb + nts > 0 THEN bb END), 0) AS fb,
                             sum(CASE WHEN ntb + nts > 0 THEN bs * (nts - ntb) / (ntb + nts) END) / nullif(sum(CASE WHEN ntb + nts > 0 THEN bs END), 0) AS fs
                      FROM h GROUP BY 1) CROSS JOIN (SELECT 1 AS side UNION ALL SELECT -1)"""
    q["g13t"] = """WITH a AS (SELECT thscode, side, bk // 100 AS b5, sum(amt) AS a FROM oc GROUP BY 1, 2, 3)
                   SELECT thscode, side, max(a) / sum(a) AS g13_top5m FROM a GROUP BY 1, 2"""
    q["g14"] = """SELECT thscode, tside AS side, median(ln(hit_age + 10)) AS g14_hit_age,
                         sum(CASE WHEN hit_age < 1000 THEN famt ELSE 0 END) / sum(famt) AS g14_hit_fresh, median(ln(hit_amt)) AS g14_hit_size
                  FROM tj WHERE hit_age >= 0 AND hit_amt > 0 GROUP BY 1, 2"""
    beat = lambda ms: f"sum((abs(ct - ot - {ms}) <= 10)::INT) / count(*)"
    q["g16"] = f"""SELECT thscode, side, {beat(1000)} AS g16_b1, {beat(2000)} AS g16_b2, {beat(5000)} AS g16_b5, {beat(10000)} AS g16_b10,
                          {beat(30000)} AS g16_b30, {beat(60000)} AS g16_b60,
                          sum((ct - ot >= 990 AND ct - ot <= 60010 AND abs(ct - ot - round((ct - ot) / 1000.0) * 1000) <= 10)::INT) / count(*) AS g16_int_all,
                          sum((ct - ot <= 20)::INT) / count(*) AS g17_le20ms, {beat(100)} AS g17_b100, {beat(250)} AS g17_b250, {beat(500)} AS g17_b500
                   FROM oc WHERE cq > 0 AND ct >= ot GROUP BY 1, 2"""
    side_keys = ["g7", "g8g", "g9", "g11", "g13t", "g14", "g16"]
    res = con.execute(q["g7"]).df()
    for k in side_keys[1:]:
        res = res.merge(con.execute(q[k]).df(), on=["thscode", "side"], how="left")
    for k in ("g1", "g2", "g4", "g5", "g6r"):
        res = res.merge(con.execute(q[k]).df(), on="thscode", how="left")
    res.insert(0, "date", pd.Timestamp(date))
    res["side"] = res["side"].map({1: "buy", -1: "sell"})
    res.to_parquet(OUT / f"dims2_{date}.parquet", index=False)
    return {"date": date, "status": "ok", "行": len(res), "列": res.shape[1], "秒": round(time.time() - t0, 1)}


def main() -> None:
    bags = pd.read_parquet(OUT / "bags.parquet")
    if sys.argv[1] in ("--all", "--e1"):
        days = sorted(f.name.split("_")[2][:8] for f in CACHE.glob("trade_pair_*.parquet"))
        if sys.argv[1] == "--e1":
            e1 = set(pd.read_parquet(OUT / "bags_e1.parquet")["date"].dt.strftime("%Y%m%d"))
            days = [d for d in days if d in e1]
        for d in days:
            if (OUT / f"dims2_{d}.parquet").exists():
                continue
            print(run_day(d, bags), flush=True)
    else:
        for d in sys.argv[1:]:
            print(run_day(d, bags), flush=True)


if __name__ == "__main__":
    main()

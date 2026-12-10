"""VWAP 过滤对撤单时长节拍的影响: 远离 VWAP (≥4%) 的撤单, 整数秒 (3/6/9) 尖峰是否下降。
样本 = 六个交易日, 连续竞价下单 (9:30–11:30 / 13:00–15:00), 存活 ≤10 s, 10 ms 分辨率 (与 intsec 同, 整数秒尖峰=单格 delta 不设容差)。
维度: 池 (全A / 沪深300 成分) × 体量 (小单 <4万 / 中 / 大单 ≥100万) × VWAP 距离档 (≤0.3% / 0.3–1% / 1–4% / 4–8% / ≥8%)。"""
import sys, duckdb, numpy as np, pandas as pd
sys.path.insert(0, ".")
from quant_core.data.matrix import MatrixAdapter
DAYS = sys.argv[1:] or ["20220315", "20230608", "20240206", "20240930", "20250408", "20250820"]
A = MatrixAdapter(); mem = A.get_matrix("ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member", warn_stale=False)
if mem.index.nlevels > 1: mem = mem.groupby(level=-1).last()
mem = (mem.fillna(0) > 0); mem.columns = [c.replace(".XSHE", ".SZ").replace(".XSHG", ".SH") for c in mem.columns]; mem.index = pd.to_datetime(mem.index)
con = duckdb.connect(); con.execute("SET threads=6; SET memory_limit='10GB'")
out = []
for d in DAYS:
    row = mem.loc[:pd.Timestamp(d)].iloc[-1]; members = pd.DataFrame({"symbol": row[row].index.tolist()})
    con.register("members", members)
    q = f"""
    WITH v AS (SELECT symbol, end_ms, vwap_run FROM read_parquet('.data/raw/derived/cn_eq_stock_vwap_1m/{d}.parquet')),
    p AS (SELECT symbol, cancel_time_ms, order_price/10000.0 AS px, order_price*order_quantity/10000.0 AS amt,
                 cancel_time_ms - order_time_ms AS surv
          FROM read_parquet('.data/raw/derived/cn_eq_stock_l2_unknow_cancel_pair/{d}.parquet')
          WHERE cancel_time_ms - order_time_ms BETWEEN 0 AND 10000
            AND ((order_time_ms >= 34200000 AND order_time_ms < 41400000) OR (order_time_ms >= 46800000 AND order_time_ms < 54000000))),
    j AS (SELECT p.symbol, p.surv, p.amt, abs(p.px - v.vwap_run)/v.vwap_run AS dd
          FROM p ASOF JOIN v ON p.symbol = v.symbol AND p.cancel_time_ms >= v.end_ms)
    SELECT (symbol IN (SELECT symbol FROM members)) AS hs300,
           CASE WHEN amt < 40000 THEN 'tiny' WHEN amt >= 1000000 THEN 'big' ELSE 'mid' END AS size,
           CASE WHEN dd <= 0.003 THEN 'd0_le0.3' WHEN dd <= 0.01 THEN 'd1_0.3-1' WHEN dd < 0.04 THEN 'd2_1-4' WHEN dd < 0.08 THEN 'd3_4-8' ELSE 'd4_ge8' END AS dist,
           surv, count(*) AS n
    FROM j GROUP BY 1,2,3,4
    """
    t = con.execute(q).df(); t["date"] = d; out.append(t); print(d, f"{int(t.n.sum()):,} 笔", flush=True)
C = pd.concat(out); C.to_parquet("logs/runs/vwap_filter_rhythm_counts.parquet", index=False)
print("saved", len(C))

"""澄清「|委托价 − VWAP| ≥ 4%」的语义: 是把单挂到离盘口 4 个点以外, 还是股票本身已偏离当日 VWAP 4%, 还是占位价委托 (深市市价/本方最优) 混入?
样本: 大单 (委托价×原始委托量 ≥ 100 万) × 存活 ≤10 秒 × 早午开盘各 30 分 (按下单时刻), 全 A。
分钟价 = 该分钟成交额增量 ÷ 成交量增量 (米筐分钟线), 作为「当时市价」的代理。"""
import sys, duckdb, numpy as np, pandas as pd
pd.set_option("display.width", 220); pd.set_option("display.max_columns", 30)
DAYS = sys.argv[1:] or ["20220315", "20230608", "20240206", "20240930", "20250408", "20250820"]
con = duckdb.connect(); con.execute("SET threads=4; SET memory_limit='6GB'")
print("duckdb", duckdb.__version__)
allrows = []
for d in DAYS:
    pair = f".data/raw/derived/cn_eq_stock_l2_unknow_cancel_pair/{d}.parquet"
    vw = f".data/raw/derived/cn_eq_stock_vwap_1m/{d}.parquet"
    q = f"""
    WITH v AS (
      SELECT symbol, end_ms, vwap_run,
             (amt_cum - lag(amt_cum) OVER w) / NULLIF(vol_cum - lag(vol_cum) OVER w, 0) AS px_min
      FROM read_parquet('{vw}') WINDOW w AS (PARTITION BY symbol ORDER BY end_ms)
    ), v2 AS (
      SELECT symbol, end_ms, vwap_run,
             coalesce(px_min, last_value(px_min IGNORE NULLS) OVER (PARTITION BY symbol ORDER BY end_ms ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)) AS px_min
      FROM v
    ), p AS (
      SELECT symbol, exchange, direction, order_type, order_time_ms, cancel_time_ms, order_price/10000.0 AS px
      FROM read_parquet('{pair}')
      WHERE order_price*order_quantity >= 10000000000
        AND cancel_time_ms - order_time_ms <= 10000
        AND ((order_time_ms >= 34200000 AND order_time_ms < 36000000) OR (order_time_ms >= 46800000 AND order_time_ms < 48600000))
    )
    SELECT p.*, v2.vwap_run, v2.px_min,
           (p.px - v2.vwap_run)/v2.vwap_run AS d,
           (v2.px_min - v2.vwap_run)/v2.vwap_run AS s,
           (p.px - v2.px_min)/v2.px_min AS gap
    FROM p ASOF JOIN v2 ON p.symbol = v2.symbol AND p.cancel_time_ms >= v2.end_ms
    """
    df = con.execute(q).df(); df["date"] = d; allrows.append(df)
    n = len(df); far = df[df.d.abs() >= 0.04]
    print(f"\n===== {d}: 大单·≤10秒·早午开盘 撤单 {n:,} 笔, |d|≥4% 占 {len(far)/max(n,1):.1%} ({len(far):,} 笔)")
    print("  类型构成 (交易所×委托类型) 全部 vs |d|≥4%:")
    a = df.groupby(["exchange", "order_type"]).size().rename("全部"); b = far.groupby(["exchange", "order_type"]).size().rename("|d|≥4%")
    t = pd.concat([a, b], axis=1).fillna(0).astype(int); t["远档占本类型比"] = (t["|d|≥4%"] / t["全部"]).round(3); print(t.to_string())
    lim = far[far.order_type.isin(["0", "A"])]
    if len(lim):
        print(f"  限价类远档 {len(lim):,} 笔: |委托价−分钟价| 分位 10/50/90% = {np.nanpercentile(lim.gap.abs(),[10,50,90]).round(4)};"
              f" 贴市 (|gap|<0.5%) {(lim.gap.abs()<0.005).mean():.1%} · 远挂 (|gap|≥2%) {(lim.gap.abs()>=0.02).mean():.1%}")
        print(f"  同批 股票自身偏离 |s|≥3% 的占比 {(lim.s.abs()>=0.03).mean():.1%}, |s| 中位 {lim.s.abs().median():.4f}")
        sign = pd.crosstab(lim.direction.map({1: "买", -1: "卖"}), np.where(lim.d > 0, "委托价高于VWAP", "委托价低于VWAP"))
        print("  方向×高低:\n" + sign.to_string())
A = pd.concat(allrows); A.to_parquet("logs/runs/vwap_dist_semantics_sample.parquet", index=False)
print("\n===== 六日合并")
far = A[A.d.abs() >= 0.04]
print(f"全部 {len(A):,} 笔, |d|≥4% {len(far):,} 笔 ({len(far)/len(A):.1%})")
ct = far.groupby(["exchange", "order_type"]).size(); print("远档类型构成占比:\n" + (ct / ct.sum()).round(3).to_string())
lim = far[far.order_type.isin(["0", "A"])]
g = lim.gap.abs()
print(f"限价类远档 {len(lim):,}: 贴市(<0.5%) {(g<0.005).mean():.1%} · 0.5–2% {((g>=0.005)&(g<0.02)).mean():.1%} · 2–4% {((g>=0.02)&(g<0.04)).mean():.1%} · ≥4% {(g>=0.04).mean():.1%}")
print(f"股票自身偏离 |s|: <1% {(lim.s.abs()<0.01).mean():.1%} · 1–3% {((lim.s.abs()>=0.01)&(lim.s.abs()<0.03)).mean():.1%} · ≥3% {(lim.s.abs()>=0.03).mean():.1%}")
print("方向×高低 (限价类远档):\n" + pd.crosstab(lim.direction.map({1: "买", -1: "卖"}), np.where(lim.d > 0, "高于VWAP", "低于VWAP"), normalize=True).round(3).to_string())

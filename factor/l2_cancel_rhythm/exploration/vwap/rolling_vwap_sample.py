"""滚动 VWAP 抽样对比 (用户 2026-10-13): 累计 VWAP 在实际交易中没有意义, 算法下单对标的是过去一段时间的滚动 VWAP。
在 6 个样本日上比较四种参照价 —— 开盘以来累计 (旧研究口径) / 滚动 5 / 15 / 30 分钟 —— 下撤单离参照价的距离:
  ① 距离分布 (各体量 × 参照价 × 测量时点的分位数)
  ② 距离五分位 (每种参照价各自按分位切, 档内样本量相同, 可横向比) 内的算法节拍: 3/6/9 秒、5 秒、1 秒、半秒、四分之一秒整撤单的
     抬升倍数 (该 10 ms 格笔数 ÷ 0–30 秒全部 10 ms 格均值, 全局本底口径) 与整数秒占比、前 100 ms 占比
  ③ 下单时刻与撤单时刻落入同一距离五分位的比例 (按存活时长)
口径: 滚动 VWAP = 窗口内成交额 ÷ 成交量, 按交易分钟 bar 滚动 (午休不计); 开盘后不足 W 根时用开盘以来全部 bar (即退化为累计);
      参照价取测量时刻**已收盘**的最后一根 bar (09:31 前无值, 不回填); 只取连续竞价时段下的单 (9:30–11:30, 13:00–15:00);
      只取 A 股 (撤单对表含 ETF / 债券, 分钟 VWAP 只有股票); 剔除占位价委托 (深市市价 1 / 本方最优 U, 委托价 ≤ 0); 体量 = 委托价 × 原始委托量: 小单 <4 万 / 大单 ≥100 万。
输出: logs/runs/rolling_vwap_{quant,lift,agree}.csv
用法 (项目根): .venv/bin/python3 factor/panyue/l2_cancel_rhythm/exploration/vwap/rolling_vwap_sample.py [日期 ...]
"""
from __future__ import annotations

import sys
import time

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, ".")
from quant_core.data.matrix import MatrixAdapter  # noqa: E402

DAYS = sys.argv[1:] or ["20220315", "20230608", "20240206", "20240930", "20250408", "20250820"]
REFS = {"cum": "累计", "r5": "滚动5分", "r15": "滚动15分", "r30": "滚动30分"}
TPS = {"o": "下单时刻", "c": "撤单时刻"}
PAIR = ".data/raw/derived/cn_eq_stock_l2_unknow_cancel_pair/{}.parquet"
VWAP = ".data/raw/derived/cn_eq_stock_vwap_1m/{}.parquet"
QS = [0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99]

mem = MatrixAdapter().get_matrix("ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member", warn_stale=False)
if mem.index.nlevels > 1:
    mem = mem.groupby(level=-1).last()
mem = mem.fillna(0) > 0
mem.columns = [c.replace(".XSHE", ".SZ").replace(".XSHG", ".SH") for c in mem.columns]
mem.index = pd.to_datetime(mem.index)
con = duckdb.connect()
con.execute("SET threads=8; SET memory_limit='14GB'")


def day_table(d: str) -> None:
    """建当日的 撤单 × 四种参照价 × 两个时点 距离表 (TEMP TABLE j)。"""
    row = mem.loc[:pd.Timestamp(d)].iloc[-1]
    con.register("members", pd.DataFrame({"symbol": row[row].index.tolist()}))
    roll = lambda w: (f"(amt_cum - coalesce(lag(amt_cum, {w}) OVER s, 0)) / "            # noqa: E731
                      f"NULLIF(vol_cum - coalesce(lag(vol_cum, {w}) OVER s, 0), 0)")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE v AS
        SELECT symbol, end_ms, vwap_run AS cum, {roll(5)} AS r5, {roll(15)} AS r15, {roll(30)} AS r30
        FROM read_parquet('{VWAP.format(d)}') WINDOW s AS (PARTITION BY symbol ORDER BY end_ms)""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE p AS
        SELECT symbol, order_time_ms AS ot, cancel_time_ms AS ct, cancel_time_ms - order_time_ms AS surv,
               order_price / 1e4 AS px, order_price * order_quantity / 1e4 AS amt
        FROM read_parquet('{PAIR.format(d)}')
        WHERE (symbol LIKE '60%' OR symbol LIKE '68%' OR symbol LIKE '00%' OR symbol LIKE '30%')
          AND cancel_time_ms >= order_time_ms AND order_price > 0 AND NOT (exchange = 'SZ' AND order_type IN ('1', 'U'))
          AND ((order_time_ms >= 34200000 AND order_time_ms < 41400000) OR (order_time_ms >= 46800000 AND order_time_ms < 54000000))
          AND (order_price * order_quantity < 400000000 OR order_price * order_quantity >= 10000000000)""")
    dist = lambda a: ", ".join(f"abs(p.px - {a}.{r}) / {a}.{r} AS {k}_{r}" for r in REFS for k in [a])   # noqa: E731
    con.execute(f"""CREATE OR REPLACE TEMP TABLE j AS
        SELECT p.symbol IN (SELECT symbol FROM members) AS hs300, CASE WHEN p.amt < 40000 THEN 'tiny' ELSE 'big' END AS size,
               p.surv, {dist('o')}, {dist('c')}
        FROM p ASOF LEFT JOIN v o ON p.symbol = o.symbol AND p.ot >= o.end_ms
               ASOF LEFT JOIN v c ON p.symbol = c.symbol AND p.ct >= c.end_ms""")


# ---------- 第一遍: 距离分位 (每天每组算分位, 再对 6 天取中位) → 五分位边界
t0 = time.time()
qrows = []
for d in DAYS:
    day_table(d)
    for tp in TPS:
        for r in REFS:
            col = f"{tp}_{r}"
            q = con.execute(f"""SELECT size, count({col}) AS n, count(*) - count({col}) AS nv,
                    {", ".join(f"quantile_cont({col}, {x}) AS q{int(x*100)}" for x in QS + [0.2, 0.4, 0.6, 0.8])},
                    avg(({col} <= 0.001)::INT) AS le01, avg(({col} <= 0.003)::INT) AS le03, avg(({col} <= 0.01)::INT) AS le1
                FROM j GROUP BY size""").df()
            q["date"], q["tp"], q["ref"] = d, tp, r
            qrows.append(q)
    print(f"[分位] {d} {time.time() - t0:.0f}s", flush=True)
Q = pd.concat(qrows)
QM = Q.groupby(["tp", "ref", "size"]).median(numeric_only=True)
QM.to_csv("logs/runs/rolling_vwap_quant.csv")

# ---------- 第二遍: 五分位 × 10 ms 格计数 (存活 ≤30 秒) + 时点一致率
crows, arows = [], []
for d in DAYS:
    day_table(d)
    for r in REFS:
        e = {(tp, s): [QM.loc[(tp, r, s), f"q{k}"] for k in (20, 40, 60, 80)] for tp in TPS for s in ("tiny", "big")}
        band = lambda tp: ("CASE " + " ".join(                                              # noqa: E731
            f"WHEN size = '{s}' THEN (CASE WHEN {tp}_{r} IS NULL THEN 0 " +
            " ".join(f"WHEN {tp}_{r} <= {e[(tp, s)][i]} THEN {i + 1}" for i in range(4)) + " ELSE 5 END)" for s in ("tiny", "big")) + " END")
        c = con.execute(f"""SELECT hs300, size, {band('o')} AS bo, {band('c')} AS bc, (surv // 10) * 10 AS cell, count(*) AS n
            FROM j WHERE surv <= 30000 GROUP BY ALL""").df()
        c["date"], c["ref"] = d, r
        crows.append(c)
        a = con.execute(f"""SELECT size, CASE WHEN surv < 1000 THEN '<1秒' WHEN surv < 10000 THEN '1–10秒' WHEN surv < 60000 THEN '10秒–1分'
                    WHEN surv < 600000 THEN '1–10分' ELSE '≥10分' END AS sv, avg(({band('o')} = {band('c')})::INT) AS same, count(*) AS n
            FROM j GROUP BY ALL""").df()
        a["date"], a["ref"] = d, r
        arows.append(a)
    print(f"[节拍] {d} {time.time() - t0:.0f}s", flush=True)
C = pd.concat(crows)
C.to_parquet("logs/runs/rolling_vwap_counts.parquet", index=False)
A = pd.concat(arows).groupby(["ref", "size", "sv"]).apply(lambda g: np.average(g.same, weights=g.n)).unstack("sv")
A.to_csv("logs/runs/rolling_vwap_agree.csv")


def lifts(s: pd.Series) -> dict:
    s = s.reindex(range(0, 30001, 10), fill_value=0)
    base, tot = s.mean(), s.sum()
    g = lambda ms: s.get(ms, 0) / base if base > 0 else np.nan                              # noqa: E731
    return {"笔数": int(tot), "3/6/9秒": np.mean([g(3000), g(6000), g(9000)]), "5秒": g(5000), "1秒": g(1000),
            "半秒": np.mean([g(500 + 1000 * k) for k in range(10)]), "四分之一秒": np.mean([g(250 + 500 * k) for k in range(20)]),
            "整数秒占比": sum(s.get(k * 1000, 0) for k in range(1, 11)) / tot, "前100ms占比": s.loc[:90].sum() / tot}


rows = []
POOLS = {"全A": lambda x: x, "沪深300": lambda x: x[x.hs300]}
for (r, size), g0 in C.groupby(["ref", "size"]):
    for pool, pick in POOLS.items():
        g = pick(g0)
        for tp, bcol in (("o", "bo"), ("c", "bc")):
            key = dict(参照=REFS[r], 池=pool, 体量="小单" if size == "tiny" else "大单", 时点=TPS[tp])
            for b in range(0, 6):
                sub = g[g[bcol] == b]
                if sub.n.sum():
                    rows.append(dict(key, 距离档="无参照" if b == 0 else f"Q{b}", **lifts(sub.groupby("cell").n.sum())))
            rows.append(dict(key, 距离档="全部", **lifts(g.groupby("cell").n.sum())))
L = pd.DataFrame(rows)
L.to_csv("logs/runs/rolling_vwap_lift.csv", index=False)
pd.set_option("display.width", 250)
print("\n=== 距离分位 (6 日中位, %) ===")
print((QM[[f"q{int(x*100)}" for x in QS]] * 100).round(3).to_string())
print((QM[["le01", "le03", "le1"]] * 100).round(1).to_string())
print("\n=== 节拍抬升: Q1 (最近) vs Q5 (最远), 下单时刻 ===")
k = L[(L.时点 == "下单时刻") & L.距离档.isin(["Q1", "Q5", "全部"])]
print(k.round(2).to_string(index=False))
print("\n=== 下单 / 撤单时刻落同一五分位的比例 ===")
print(A.round(3).to_string())
print(f"完成 {time.time() - t0:.0f}s")

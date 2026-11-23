"""通联逐笔类 DER 公式实验台 (§13): 抽样日委托级表 + 成交级候选特征 → 对 DER 真值的截面秩相关。

委托表 ordx_<day>.parquet (每个 标的 × 方向 × 委托号 一行):
  thscode side oid  ot(委托时刻 ms) op oq ty(M 市价 / L 限价 …)
  fa fq nf(成交额 / 量 / 笔数)  ta tq(作为主动方的成交额 / 量)  t0 t1(首 / 末成交时刻)  afill(集合竞价成交量)
  ct cq(撤单时刻 / 撤单量; 未撤为空)
来源: 本地 .data/tmp/tonglian_lab/l2/ 的成交配对 + 撤单配对 (只做研究对照; 正式计算落 data/pipeline)。
已知盲区: 当日既未成交也未撤单的委托不可见 (收盘仍挂着的单)。

用法:
    from order_lab import con_day, score_df
    con = con_day("2024-05-20")            # duckdb 连接, 已注册视图 t (成交配对) / c (撤单配对) / o (委托表)
    df = con.execute("SELECT thscode, ... FROM o GROUP BY 1").df()
    score_df("T_OR_OP1", {"2024-05-20": df.set_index("thscode")["x"]})
"""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from der_lab import LAB, Lab  # noqa: E402

SIDE = ("CASE WHEN buy_order_missing AND NOT sell_order_missing THEN 1 WHEN sell_order_missing AND NOT buy_order_missing THEN -1 "
        "WHEN buy_order_id > sell_order_id THEN 1 ELSE -1 END")
_lab = Lab()


def _d(day: str) -> str:
    return day.replace("-", "")


def build_orders(day: str, mem: str = "6GB") -> Path:
    out = LAB / f"ordx_{_d(day)}.parquet"
    if out.exists():
        return out
    tp, cp = LAB / "l2" / f"trade_pair_{_d(day)}.parquet", LAB / "l2" / f"cancel_pair_{_d(day)}.parquet"
    con = duckdb.connect()
    con.execute(f"SET memory_limit='{mem}'")
    con.execute("SET threads=6")
    con.execute("SET enable_progress_bar=false")
    con.execute("SET preserve_insertion_order=false")
    tmp = LAB / f"duck_tmp_ordx_{_d(day)}"
    tmp.mkdir(exist_ok=True)
    con.execute(f"SET temp_directory='{tmp}'")
    leg = lambda s, o: f"""SELECT thscode, CAST({s} AS TINYINT) side, {o}_order_id oid, max({o}_order_time_ms) ot, max({o}_order_price) op,
        max({o}_order_quantity) oq, max({o}_order_type) ty, sum(trade_price*trade_quantity) fa, sum(trade_quantity) fq, CAST(count(*) AS INTEGER) nf,
        sum(CASE WHEN sd = {s} THEN trade_price*trade_quantity ELSE 0 END) ta, sum(CASE WHEN sd = {s} THEN trade_quantity ELSE 0 END) tq,
        min(trade_time_ms) t0, max(trade_time_ms) t1,
        sum(CASE WHEN trade_time_ms < 34200000 OR trade_time_ms >= 53820000 THEN trade_quantity ELSE 0 END) afill
        FROM (SELECT *, {SIDE} sd FROM '{tp}' WHERE trade_quantity > 0 AND trade_price > 0 AND NOT {o}_order_missing) GROUP BY 1, 2, 3"""
    con.execute(f"CREATE TEMP TABLE f AS {leg(1, 'buy')} UNION ALL {leg(-1, 'sell')}")
    con.execute(f"""COPY (
        SELECT coalesce(f.thscode, c.thscode) thscode, coalesce(f.side, c.direction) side, coalesce(f.oid, c.order_id) oid,
               coalesce(f.ot, c.order_time_ms) ot, coalesce(f.op, c.order_price) op, coalesce(f.oq, c.order_quantity) oq, coalesce(f.ty, c.order_type) ty,
               coalesce(f.fa, 0) fa, coalesce(f.fq, 0) fq, coalesce(f.nf, 0) nf, coalesce(f.ta, 0) ta, coalesce(f.tq, 0) tq, f.t0, f.t1, coalesce(f.afill, 0) afill,
               c.cancel_time_ms ct, c.cancel_quantity cq
        FROM f FULL OUTER JOIN (SELECT thscode, CAST(direction AS TINYINT) direction, order_id, any_value(order_time_ms) order_time_ms, any_value(order_price) order_price,
                                       any_value(order_quantity) order_quantity, any_value(order_type) order_type, max(cancel_time_ms) cancel_time_ms, sum(cancel_quantity) cancel_quantity
                                FROM '{cp}' GROUP BY 1, 2, 3) c
          ON f.thscode = c.thscode AND f.side = c.direction AND f.oid = c.order_id
    ) TO '{out}' (FORMAT parquet, COMPRESSION zstd)""")
    con.close()
    import shutil

    shutil.rmtree(tmp, ignore_errors=True)
    return out


def con_day(day: str, mem: str = "6GB") -> duckdb.DuckDBPyConnection:
    o = build_orders(day)
    con = duckdb.connect()
    con.execute(f"SET memory_limit='{mem}'")
    con.execute("SET threads=6")
    con.execute("SET enable_progress_bar=false")
    con.execute(f"CREATE VIEW t AS SELECT *, {SIDE} sd FROM '{LAB / 'l2' / f'trade_pair_{_d(day)}.parquet'}' WHERE trade_quantity > 0 AND trade_price > 0")
    con.execute(f"CREATE VIEW c AS SELECT * FROM '{LAB / 'l2' / f'cancel_pair_{_d(day)}.parquet'}'")
    con.execute(f"CREATE VIEW o AS SELECT * FROM '{o}'")
    return con


def to_sym(idx: pd.Index) -> pd.Index:
    s = pd.Series(idx.astype(str))
    return pd.Index(s.str[:6] + s.str[-2:].map({"SZ": ".XSHE", "SH": ".XSHG"}))


def score_df(col: str, vals: dict[str, pd.Series], verbose: bool = True) -> pd.DataFrame:
    """vals: {day: Series(index=thscode 或 .XSHE 代码)} → 逐日 spearman / pearson / 覆盖 / 真值÷本地 中位。"""
    t = _lab.truth(col)
    rows = []
    for day, x in vals.items():
        x = x.copy()
        if len(x) and str(x.index[0]).endswith((".SZ", ".SH")):
            x.index = to_sym(x.index)
        d = pd.Timestamp(day)
        y = t.loc[d] if d in t.index else pd.Series(dtype=float)
        x = x.reindex(y.index).astype(float)
        m = x.notna() & y.notna() & np.isfinite(x)
        n = int(m.sum())
        rows.append({"day": day, "spearman": x[m].rank().corr(y[m].rank()) if n > 50 else np.nan, "pearson": x[m].corr(y[m]) if n > 50 else np.nan,
                     "n": n, "truth_n": int(y.notna().sum()), "scale": (y[m] / x[m]).replace([np.inf, -np.inf], np.nan).median() if n > 50 else np.nan})
    r = pd.DataFrame(rows)
    if verbose:
        print(f"{col:24s} sp {r.spearman.median():+.4f} (min {r.spearman.min():+.4f}) pe {r.pearson.median():+.4f} "
              f"覆盖 {r.n.sum()}/{r.truth_n.sum()} 比例 {r.scale.median():.4g}", flush=True)
    return r

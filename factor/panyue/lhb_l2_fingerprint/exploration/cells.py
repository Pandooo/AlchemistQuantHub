"""订单格子 (SPEC §4.16 E12): 每笔委托落入 金额 5 档 × 结局 13 类 = 65 个格子之一, 按 10 分钟块汇总笔数与金额。

委托口径与时段特征相同 (intraday.open_orders 的 oc 表: 连续竞价内挂出的、有真实价格的限价委托; 沪市用还原后的原单)。
只读本地逐笔缓存, 不读 NAS; 已有的日子跳过 (追加, 不覆盖)。

从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/cells.py day 20240618 SZ     # 单日, 带核对
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/cells.py work 0/3            # 清单里全部 (日期, 市场), 分片
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/cell_<市场>_<日>.parquet   列: thscode, side, blk (10 分钟块 0–23), cell (0–64), n, amt
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import intraday as I  # noqa: E402

OUT = I.OUT
SIZE_EDGES = [1e4, 5e4, 2e5, 1e6]
SIZE_CN = ["不足1万", "1–5万", "5–20万", "20–100万", "100万以上"]
OUTCOME_CN = ["即时全部成交·吃新单", "即时全部成交·吃老单", "其余未撤的成交委托", "部分成交后撤", "全撤·不足100ms",
              "全撤·100ms–1秒·踩点", "全撤·100ms–1秒·不踩点", "全撤·1–10秒·整数秒", "全撤·1–10秒·非整数秒",
              "全撤·10–60秒·整数秒", "全撤·10–60秒·非整数秒", "全撤·1–10分钟", "全撤·10分钟以上"]
NO, NSIZE = len(OUTCOME_CN), len(SIZE_CN)
NCELL = NO * NSIZE


def cell_name(c: int) -> str:
    return f"{SIZE_CN[c // NO]} × {OUTCOME_CN[c % NO]}"


def cell_file(date: str, market: str) -> Path:
    return OUT / f"cell_{market}_{date}.parquet"


SIZE_SQL = "(CASE " + " ".join(f"WHEN amt < {e} THEN {i}" for i, e in enumerate(SIZE_EDGES)) + f" ELSE {len(SIZE_EDGES)} END)"
INT_SEC = "abs(L - round(L / 1000.0) * 1000) <= 10"
OUTCOME_SQL = f"""(CASE
    WHEN cq = 0 AND fill_qty >= qty AND taker_amt >= 0.999 * fill_amt AND last_fill - ot <= 10 THEN (CASE WHEN fresh_amt >= 0.5 * fill_amt THEN 1 ELSE 2 END)
    WHEN cq = 0 THEN 3
    WHEN fill_qty > 0 THEN 4
    WHEN L < 100 THEN 5
    WHEN L < 990 THEN (CASE WHEN abs(L - 100) <= 10 OR abs(L - 250) <= 10 OR abs(L - 500) <= 10 THEN 6 ELSE 7 END)
    WHEN L < 10010 THEN (CASE WHEN {INT_SEC} THEN 8 ELSE 9 END)
    WHEN L <= 60010 THEN (CASE WHEN {INT_SEC} THEN 10 ELSE 11 END)
    WHEN L < 600000 THEN 12
    ELSE 13 END)"""


def compute(date: str, market: str, with_check: bool = False) -> pd.DataFrame | None:
    con = I.open_orders(date, market)
    if con is None:
        return None
    # 每笔委托作为主动方、吃到「挂出不足 1 秒的对手单」的成交额 (连续竞价内)
    fr = """SELECT thscode, {side} AS side, {me}id AS order_id, sum(famt) AS fresh_amt FROM tp
            WHERE {c} AND NOT {ot}miss AND NOT {me}miss AND {me}id > {ot}id AND tt - {ot}t < 1000 GROUP BY 1, 3"""
    con.execute("CREATE TEMP TABLE fr AS " + fr.format(side=1, me="b", ot="s", c=I.cont("tt")) + " UNION ALL " + fr.format(side=-1, me="s", ot="b", c=I.cont("tt")))
    con.execute(f"""CREATE TEMP TABLE oz AS
        SELECT thscode, side, blk, amt, {SIZE_SQL} * {NO} + {OUTCOME_SQL} - 1 AS cell
        FROM (SELECT oc.*, ct - ot AS L, coalesce(fr.fresh_amt, 0) AS fresh_amt
              FROM oc LEFT JOIN fr ON oc.thscode = fr.thscode AND oc.side = fr.side AND oc.order_id = fr.order_id)""")
    res = con.execute("SELECT thscode, side, blk::TINYINT AS blk, cell::TINYINT AS cell, count(*)::INT AS n, sum(amt) AS amt FROM oz GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4").df()
    res["side"] = res["side"].map({1: "buy", -1: "sell"})
    if with_check:
        tot = con.execute("SELECT count(*), sum(amt) FROM oc").fetchone()
        print(f"{date} {market}: 委托 {tot[0]:,} 笔 / 格子表合计 {int(res['n'].sum()):,} 笔; 金额相对差 {abs(res['amt'].sum() - tot[1]) / tot[1]:.1e}; 行 {len(res):,}; 格子范围 {res['cell'].min()}–{res['cell'].max()}")
        g = res.groupby(res["cell"] % NO)[["n", "amt"]].sum()
        g = g / g.sum()
        print("  各结局占比 (笔数 / 金额): " + "; ".join(f"{OUTCOME_CN[i]} {r.n:.1%}/{r.amt:.1%}" for i, r in g.iterrows()))
        s = res.groupby(res["cell"] // NO)[["n", "amt"]].sum()
        s = s / s.sum()
        print("  各金额档占比 (笔数 / 金额): " + "; ".join(f"{SIZE_CN[i]} {r.n:.1%}/{r.amt:.1%}" for i, r in s.iterrows()))
        w = I.win_file(date, market)
        if w.exists():   # 与时段特征表的全天委托笔数 / 金额逐票核对
            d = pd.read_parquet(w, filters=[("w", "==", I.DAY)]).set_index(["thscode", "side"])[["n_ord", "w_amt"]]
            c = res.groupby(["thscode", "side"])[["n", "amt"]].sum().reindex(d.index)
            print(f"  与时段特征表全天口径核对: 笔数最大差 {int((c['n'] - d['n_ord']).abs().max())}, 金额最大相对差 {((c['amt'] - d['w_amt']).abs() / d['w_amt']).max():.1e} ({len(d)} 个票-方向)")
    return res


def write(date: str, market: str, res: pd.DataFrame) -> None:
    f = cell_file(date, market)
    res.to_parquet(str(f) + ".tmp", index=False)
    Path(str(f) + ".tmp").replace(f)


def work_main(arg: str) -> None:
    k, n = (int(x) for x in arg.split("/"))
    bags = pd.read_parquet(OUT / "bags.parquet", columns=["date", "market"])
    pairs = sorted({(d.strftime("%Y%m%d"), m) for d, m in zip(bags["date"], bags["market"])}, reverse=True)[k::n]
    print(json.dumps({"分片": arg, "本片": len(pairs)}, ensure_ascii=False), flush=True)
    for date, mk in pairs:
        if cell_file(date, mk).exists():
            continue
        t0 = time.time()
        try:
            res = compute(date, mk)
        except Exception as e:   # 单日失败不拖垮整批, 记下来
            print(json.dumps({"date": date, "market": mk, "status": f"失败 {type(e).__name__}: {str(e)[:200]}"}, ensure_ascii=False), flush=True)
            continue
        if res is None:
            print(json.dumps({"date": date, "market": mk, "status": "本地缓存缺文件"}, ensure_ascii=False), flush=True)
            continue
        write(date, mk, res)
        print(json.dumps({"date": date, "market": mk, "status": "ok", "行": len(res), "秒": round(time.time() - t0, 1)}, ensure_ascii=False), flush=True)
    print(json.dumps({"status": "本片结束"}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "day":
        r = compute(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "SZ", with_check=True)
        write(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "SZ", r)
    elif sys.argv[1] == "work":
        work_main(sys.argv[2])

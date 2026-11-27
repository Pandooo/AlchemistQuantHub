"""第一层 (l2_cagg) 上游时段缺失审计 → rounds/r6/align/l2c_gap_days.csv (SPEC §13.13「上游时段缺失」)。

判据 (2026-11-27 定, 本脚本 2026-11-28 固化):
- 逐笔成交 / 快照: 交易所 × 连续竞价分钟 (0~236) 的全市场成交笔数 / 快照张数, 低于前后 21 个交易日同一分钟中位数的 20% 记缺失分钟;
  当天整分钟缺失要补 0 (否则缺失段直接不出现在透视表里, 查不出来)
- 开盘集合竞价新增委托笔数 (分钟号 < 0) 低于前后 21 日中位数的 50% 记「开盘竞价委托不足」
每日分钟计数缓存在 rounds/r6/align/l2c_minute_counts_{flow,snap}.parquet, 只补缓存里没有的日子。
    .venv/bin/python3 factor/panyue/tonglian_factors/exploration/gap_audit.py
"""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
ALIGN = HERE.parent / "rounds/r6/align"
DER = ROOT / ".data/raw/derived"
SRC = {"flow": ("cn_eq_stock_l2c_flow_min", "wind", "sum(n_add) n_add, sum(n_tk) n_tk"),
       "snap": ("cn_eq_stock_l2c_snap_min", "symbol", "sum(n_snap) n_snap")}


def counts(kind: str) -> pd.DataFrame:
    tab, sym, agg = SRC[kind]
    cache = ALIGN / f"l2c_minute_counts_{kind}.parquet"
    old = pd.read_parquet(cache) if cache.exists() else pd.DataFrame(columns=["d"])
    have = set(old.d)
    todo = sorted(p for p in (DER / tab).glob("*.parquet") if p.stem.isdigit() and p.stem not in have)
    if todo:
        con = duckdb.connect()
        con.execute("SET threads=4")
        con.execute("SET memory_limit='4GB'")
        files = "[" + ",".join(f"'{p}'" for p in todo) + "]"
        new = con.execute(f"""SELECT regexp_extract(filename, '(\\d{{8}})\\.parquet$', 1) d, right({sym}, 2) ex, k, {agg}
                              FROM read_parquet({files}, filename=true) GROUP BY ALL""").df()
        old = pd.concat([old, new], ignore_index=True).sort_values(["d", "ex", "k"]).reset_index(drop=True)
        old.to_parquet(cache, index=False)
        print(f"{kind}: 补 {len(todo)} 天 ({todo[0].stem}~{todo[-1].stem})")
    return old


def hm(k: int) -> str:   # 连续竞价分钟号 → 时刻
    m = 9 * 60 + 30 + k if k < 120 else 13 * 60 + (k - 120) + 1
    return f"{m // 60:02d}:{m % 60:02d}"


def low_mask(df: pd.DataFrame, val: str, ks: list[int]) -> pd.DataFrame:
    p = (df[df.k.isin(ks)].pivot_table(index="d", columns=["ex", "k"], values=val, aggfunc="sum")
         .reindex(columns=pd.MultiIndex.from_product([["SH", "SZ"], ks])).fillna(0).sort_index())
    base = p.rolling(21, center=True, min_periods=5).median()
    return (p < 0.2 * base) & (base > 0)


def ranges(row: pd.Series) -> str:
    ks_ = [k for k, v in row.items() if v]
    if not ks_:
        return ""
    out, a, b = [], ks_[0], ks_[0]
    for k in ks_[1:]:
        if k == b + 1:
            b = k
        else:
            out.append((a, b))
            a = b = k
    out.append((a, b))
    return "; ".join(f"{hm(x)}~{hm(y)}" if x != y else hm(x) for x, y in out)


def main() -> None:
    f, s = counts("flow"), counts("snap")
    ks = list(range(0, 237))
    lt, ls = low_mask(f, "n_tk", ks), low_mask(s, "n_snap", ks)
    days = sorted(f.d.unique())
    fa = f[f.k < 0].pivot_table(index="d", columns="ex", values="n_add", aggfunc="sum").reindex(index=days, columns=["SH", "SZ"]).fillna(0)
    ba = fa.rolling(21, center=True, min_periods=5).median()
    la = (fa < 0.5 * ba) & (ba > 0)
    rows = []
    for d in sorted(set(lt.index[lt.any(axis=1)]) | set(ls.index[ls.any(axis=1)]) | set(la.index[la.any(axis=1)])):
        for ex in ["SZ", "SH"]:
            t = lt.loc[d, ex] if d in lt.index else pd.Series(dtype=bool)
            q = ls.loc[d, ex] if d in ls.index else pd.Series(dtype=bool)
            auc = bool(la.loc[d, ex]) if d in la.index else False
            if t.sum() or q.sum() or auc:
                rows.append({"date": d, "exchange": ex, "trade_gap_min": int(t.sum()), "trade_gap": ranges(t),
                             "snap_gap_min": int(q.sum()), "snap_gap": ranges(q), "open_auction_orders_short": auc})
    g = pd.DataFrame(rows)
    g.to_csv(ALIGN / "l2c_gap_days.csv", index=False)
    big = g.groupby("date")[["trade_gap_min", "snap_gap_min"]].max()
    big = big[(big >= 10).any(axis=1)]
    print(f"审计 {len(days)} 天 ({days[0]}~{days[-1]}), 涉及交易日 {g.date.nunique()}")
    print("缺失 ≥10 分钟的日子", len(big), big.index.tolist())
    print("开盘竞价委托不足", sorted(g[g.open_auction_orders_short].date.unique()))


if __name__ == "__main__":
    main()

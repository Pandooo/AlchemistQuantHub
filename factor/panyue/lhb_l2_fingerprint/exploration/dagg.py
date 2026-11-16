"""第二层: 由第一层计数表 (cagg.py) 聚合出时段特征 (SPEC §4.18)。只读 .data/tmp/lhbfp_grid/, 不读逐笔, 不读 NAS。

输出与旧的时段特征表 (intraday.py 的 win_<日>.parquet) 同形: 日期 × 股票 × 方向 × 时段编号 (0–6 滚动一小时, 9 全天, 100–107 半小时; 十分钟时段随第一层改半小时块而取消)。
22 个由档边界上的比例定义的特征与逐笔算法逐值相等; 7 个分位数类特征 (QUANT) 由直方图在档内线性插值, 基尼系数按档内取均值。

从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/dagg.py check 20240618        # 与旧逐笔特征文件对账 (两市)
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/dagg.py build [起始日 截止日]   # 逐 (日, 市场) 落特征文件, 已有的跳过
产出: .data/tmp/lhbfp_grid/feat/feat_<市场>_<日>.parquet
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import cagg as C  # noqa: E402
import intraday as I  # noqa: E402

QUANT = ["F1_size_median", "F2_size_dispersion", "g8_p99_p50", "g8_gini", "g9_dev_iqr", "g7_wait_med", "g14_hit_size"]
KEYS = ["thscode", "side", "w"]
# 半小时块 hb (0–7) → 时段编号: 滚动一小时 w = 相邻两块 (0–6), 全天 9, 半小时 100–107。第一层的时间块是 30 分钟, 不再有十分钟时段
WM = sorted([(h, w) for w in range(7) for h in (w, w + 1)] + [(h, I.DAY) for h in range(8)] + [(h, 100 + h) for h in range(8)])

# 各直方图的档边界 (变换后的空间): lo[b], hi[b]
LN_SZ = np.log(np.array(C.SZ_EDGES))
SZ_LO, SZ_HI = np.r_[LN_SZ[0] - np.log(10), LN_SZ], np.r_[LN_SZ, LN_SZ[-1] + np.log(10)]                 # 42 档
LN_WT = np.log(np.array([10.0] + C.WAIT_EDGES + [10 ** 7.25]))
WT_LO, WT_HI = LN_WT[:-1], LN_WT[1:]                                                                      # 被动成交 25 档 (档号 1–25)


def _hist(con, table: str, col: str, nb: int, first: int = 0, cond: str = "", measures=("n",)) -> tuple[pd.MultiIndex, list[np.ndarray]]:
    """某张表按 (股票, 方向, 时段) × 档 汇总成稠密矩阵。"""
    d = con.execute(f"SELECT thscode, side, w, {col} AS b, {', '.join(f'sum({m}) AS {m}' for m in measures)} FROM {table} JOIN wm USING (hb) {cond} GROUP BY ALL").df()
    g = pd.MultiIndex.from_frame(d[KEYS].drop_duplicates().sort_values(KEYS))
    gi = g.get_indexer(pd.MultiIndex.from_frame(d[KEYS]))
    out = []
    for m in measures:
        a = np.zeros((len(g), nb))
        a[gi, d["b"].to_numpy() - first] = d[m].to_numpy()
        out.append(a)
    return g, out


def _quantile(cnt: np.ndarray, lo: np.ndarray, hi: np.ndarray, q: float) -> np.ndarray:
    """直方图分位数: 目标位置落在哪一档, 就在该档内线性插值。"""
    tot = cnt.sum(1)
    cum = np.cumsum(cnt, 1)
    tgt = q * tot
    b = np.minimum((cum < tgt[:, None]).sum(1), cnt.shape[1] - 1)
    r = np.arange(len(tot))
    prev = np.where(b > 0, cum[r, np.maximum(b - 1, 0)], 0.0)
    frac = np.clip((tgt - prev) / np.where(cnt[r, b] > 0, cnt[r, b], 1.0), 0, 1)
    return np.where(tot > 0, lo[b] + frac * (hi[b] - lo[b]), np.nan)


def _quantile_mean(cnt: np.ndarray, tot_x: np.ndarray, q: float) -> np.ndarray:
    """直方图分位数 (取档均值版): 目标位置落在哪一档, 就取该档内的均值 (tot_x = 档内之和)。"""
    tot = cnt.sum(1)
    b = np.minimum((np.cumsum(cnt, 1) < (q * tot)[:, None]).sum(1), cnt.shape[1] - 1)
    r = np.arange(len(tot))
    return np.where(tot > 0, tot_x[r, b] / np.where(cnt[r, b] > 0, cnt[r, b], 1.0), np.nan)


def features(date: str, market: str) -> pd.DataFrame | None:
    if not C.done(date, market):
        return None
    con = duckdb.connect()
    con.execute("SET threads = 4")
    for t in C.TABLES:
        con.execute(f"CREATE VIEW {t} AS SELECT * FROM '{C.grid_file(t, date, market)}'")
    con.execute("CREATE TEMP TABLE wm AS SELECT * FROM (VALUES " + ", ".join(f"({b}, {w})" for b, w in WM) + ") t(hb, w)")
    share = lambda cond, m="n", den=None: f"sum({m}) FILTER (WHERE {cond}) / nullif({den or f'sum({m})'}, 0)"   # noqa: E731
    pos = "sum(n) FILTER (WHERE lb >= 1)"
    q = {
        "fate": f"""SELECT thscode, side, w, sum(n)::BIGINT AS n_ord, sum(amt) AS w_amt, coalesce(sum(n) FILTER (WHERE fate % 2 = 1), 0)::BIGINT AS n_can, sum(fill_amt) AS w_fill,
                           coalesce({share('fate IN (1, 3, 5)', 'amt')}, 0) AS g10_partial_cancel, coalesce({share('fate <= 3', 'amt')}, 0) AS g10_full_fill,
                           coalesce({share('fate <= 1', 'amt')}, 0) AS g10_sweep, sum(can_amt) / sum(amt) AS F6_cancel_share FROM fate JOIN wm USING (hb) GROUP BY ALL""",
        "life": f"""SELECT thscode, side, w, coalesce({share('lb <= 3')}, 0) AS g7_c_lt100, coalesce({share('lb BETWEEN 4 AND 10')}, 0) AS g7_c_100_1s,
                           coalesce({share('lb = 11 OR lb BETWEEN 12 AND 20 OR lb BETWEEN 28 AND 36')}, 0) AS g7_c_1_10s, coalesce({share('lb >= 43')}, 0) AS g7_c_gt10m,
                           coalesce({share('lb <= 10', 'can_amt')}, 0) AS F7_fast_cancel_share,
                           coalesce({share('lb IN (10, 11)', den=pos)}, 0) AS g16_b1, coalesce({share('lb = 12', den=pos)}, 0) AS g16_b2,
                           coalesce({share('lb BETWEEN 10 AND 27', den=pos)}, 0) AS g16_int_all, coalesce({share('lb = 13', den=pos)}, 0) AS d1_n_share,
                           coalesce({share('lb = 1', den=pos)}, 0) AS g17_le20ms, coalesce({share('lb IN (3, 4)', den=pos)}, 0) AS g17_b100,
                           coalesce({share('lb = 6', den=pos)}, 0) AS g17_b250, coalesce({share('lb = 8', den=pos)}, 0) AS g17_b500,
                           {pos} AS _n_pos, sum(can_amt) AS _can FROM life JOIN wm USING (hb) GROUP BY ALL""",
        "size": f"""SELECT thscode, side, w, coalesce({share('sz >= 25', 'amt')}, 0) AS g8_big1m, coalesce({share('sz < 9')}, 0) AS g8_small1w FROM size JOIN wm USING (hb) GROUP BY ALL""",
        "price": f"""SELECT thscode, side, w, coalesce(sum(amt) FILTER (WHERE pb <= 3), 0) / nullif(sum(amt) FILTER (WHERE pb < {C.N_PX}), 0) AS g9_deep FROM price JOIN wm USING (hb) GROUP BY ALL""",
        "nfill": "SELECT thscode, side, w, sum(sln) / sum(n) AS g10_nfill FROM nfill JOIN wm USING (hb) GROUP BY ALL",
        "hit": f"SELECT thscode, side, w, coalesce({share('age <= 3', 'famt')}, 0) AS g14_hit_fresh FROM hit JOIN wm USING (hb) GROUP BY ALL",
    }
    res = con.execute(q["fate"]).df()
    for k in ("life", "size", "price", "nfill", "hit"):
        res = res.merge(con.execute(q[k]).df(), on=KEYS, how="left")
    # 没有撤单的 (票, 方向, 时段): 存活时间占比是 0 / 0 (逐笔算法里是空值); 撤单金额为 0 时快撤金额占比为空; 没有非负存活时间的撤单时整数秒类为空
    nocan = res["n_can"] == 0
    res.loc[nocan, ["g7_c_lt100", "g7_c_100_1s", "g7_c_1_10s", "g7_c_gt10m"]] = np.nan
    res.loc[nocan | (res["_can"].fillna(0) == 0), "F7_fast_cancel_share"] = np.nan
    res.loc[res["_n_pos"].fillna(0) == 0, I.BEAT] = np.nan
    res = res.drop(columns=["_n_pos", "_can"]).set_index(KEYS)

    # 金额分位数: 目标位置落在哪一档就取该档的均值 (委托金额成簇, 档内均匀插值会把簇抹平; 实测取档均值明显更贴近逐笔分位数)
    g, (n, amt, sla) = _hist(con, "size", "sz", 42, measures=("n", "amt", "sla"))
    qs = {x: _quantile_mean(n, sla, x) for x in (0.1, 0.5, 0.9, 0.99)}
    tot, s = n.sum(1), amt.sum(1)
    before = np.cumsum(n, 1) - n
    gini = 2 * (amt * (before + (n + 1) / 2)).sum(1) / (tot * s) - (tot + 1) / tot
    res = res.join(pd.DataFrame({"F1_size_median": qs[0.5], "F2_size_dispersion": qs[0.9] - qs[0.1], "g8_p99_p50": qs[0.99] - qs[0.5], "g8_gini": gini}, index=g))
    g, (n, sdev) = _hist(con, "price", "pb", C.N_PX, cond=f"WHERE pb < {C.N_PX}", measures=("n", "sdev"))
    res = res.join(pd.Series(_quantile_mean(n, sdev, 0.75) - _quantile_mean(n, sdev, 0.25), index=g, name="g9_dev_iqr"))
    g, (n,) = _hist(con, "wait", "wt", 25, first=1, cond="WHERE wt >= 1")
    res = res.join(pd.Series(_quantile(n, WT_LO, WT_HI, 0.5), index=g, name="g7_wait_med"))
    g, (n,) = _hist(con, "hitsz", "hsz", 42)
    res = res.join(pd.Series(_quantile(n, SZ_LO, SZ_HI, 0.5), index=g, name="g14_hit_size"))
    con.close()
    res = res.reset_index()
    res.insert(0, "date", pd.Timestamp(date))
    res["side"] = res["side"].map({1: "buy", -1: "sell"})
    return res[["date", "thscode", "side", "w", "n_ord", "n_can", "w_amt", "w_fill"] + I.FEATS]


def feat_file(date: str, market: str) -> Path:
    return C.GRID / "feat" / f"feat_{market}_{date}.parquet"


def check(date: str) -> None:
    """与旧的逐笔特征文件对账 (验收规则 ① ②)。"""
    pd.set_option("display.width", 250)
    for mk in C.MARKETS:
        old_f = I.win_file(date, mk)
        new = features(date, mk)
        if new is None or not old_f.exists():
            print(mk, "缺第一层或旧特征文件, 跳过"); continue
        old = pd.read_parquet(old_f)
        old = old[old["w"] < 200]   # 第一层是半小时块, 十分钟时段不再有
        m = old.merge(new, on=["thscode", "side", "w"], suffixes=("_o", "_n"), how="left", indicator=True)
        print(f"\n[{mk} {date}] 旧文件 {len(old)} 行 ({old['thscode'].nunique()} 只), 新特征里找到 {(m['_merge'] == 'both').mean():.2%}")
        exact = [f for f in I.FEATS + ["n_ord", "n_can", "w_amt", "w_fill"] if f not in QUANT]
        rows = []
        for f in exact:
            a, b = m[f + "_o"].astype(float), m[f + "_n"].astype(float)
            scale = 1.0 if f not in ("w_amt", "w_fill", "n_ord", "n_can") else np.maximum(a.abs(), 1)
            rows.append({"特征": f, "最大绝对差": float(((a - b).abs() / scale).max()), "空值不一致": int((a.isna() != b.isna()).sum())})
        e = pd.DataFrame(rows)
        print(f"比例类 {len(exact)} 项: 最大绝对差的最大值 {e['最大绝对差'].max():.2e}, 空值不一致合计 {e['空值不一致'].sum()}")
        bad = e[(e["最大绝对差"] > 1e-9) | (e["空值不一致"] > 0)]
        if len(bad):
            print(bad.to_string(index=False))
        ok = m[(m["n_ord_o"] >= I.MIN_ORDERS)]
        rows = []
        for f in QUANT:
            for name, sub in (("全天", ok[ok["w"] == I.DAY]), ("一小时", ok[ok["w"].isin(I.HOURS)]), ("半小时", ok[ok["w"].isin(I.HALF)])):
                x = sub[[f + "_o", f + "_n", "side"]].dropna()
                rc = np.mean([v[[f + "_o", f + "_n"]].corr(method="spearman").iloc[0, 1] for _, v in x.groupby("side")])
                rows.append({"特征": f, "时段": name, "秩相关": rc, "绝对差中位数": float((x[f + "_o"] - x[f + "_n"]).abs().median()), "旧值标准差": float(x[f + "_o"].std())})
        t = pd.DataFrame(rows).pivot(index="特征", columns="时段", values="秩相关")[["全天", "一小时", "半小时"]]
        d = pd.DataFrame(rows).query("时段 == '全天'").set_index("特征")[["绝对差中位数", "旧值标准差"]]
        print("分位数类 7 项: 与旧值的截面秩相关 (买卖平均) 及全天的绝对差"); print(t.join(d).round(4).to_string())


def build(lo: str = "00000000", hi: str = "99999999") -> None:
    files = sorted(C.GRID.glob("kind/kind_*.parquet"))
    for f in files:
        _, mk, d = f.stem.split("_")
        if not lo <= d <= hi or feat_file(d, mk).exists():
            continue
        t0 = time.time()
        res = features(d, mk)
        if res is None:
            continue
        out = feat_file(d, mk)
        out.parent.mkdir(parents=True, exist_ok=True)
        res.to_parquet(out.with_suffix(".tmp"), index=False, compression="zstd")
        out.with_suffix(".tmp").replace(out)
        print(json.dumps({"date": d, "market": mk, "行": len(res), "秒": round(time.time() - t0, 1)}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "check":
        check(sys.argv[2])
    elif sys.argv[1] == "build":
        build(*sys.argv[2:4])

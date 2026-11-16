"""现行择时信号的解读诊断 (2026-10-14, 用户问: 信号如何解读 / 收益来源 / ≤10 秒与滚动 VWAP 距离两个阈值意味着什么 / 为何分母用全天成交额)。

panel   沪深300 当日成分股 (2021-08 起) 逐日聚合 → logs/runs/timing_explain_parts/<日期>.parquet (--shard i/n, 已有跳过)
          ① 信号人群 (100–500 万 · 9:30–10:00 下单 · ≤10 秒 · 离滚动 15 分钟 VWAP >0.5%, 剔除占位价) 与对照人群 (同条件但离滚动 VWAP ≤0.2%) 的构成:
             方向 × 委托价在滚动 VWAP 上 / 下; 距离拆解 = 股价偏离 (当时分钟价 vs 滚动 VWAP) + 订单偏移 (委托价 vs 当时分钟价);
             激进 (买价高于 / 卖价低于当时分钟价) 与被动; 贡献股票数与前 5 只占比
          ② 当日背景: 成分股开盘至 10:00 的成交额 / 全天成交额、开盘 30 分钟等权涨跌与平均绝对涨跌、|涨跌|>1% 的股票占比
analyze 合并 + 时序分析 (各档背景 / 早盘波动对照 / 分母阶梯) → logs/runs/timing_explain.json
分钟价 = 测量时刻已收盘的最后一根分钟线的成交额增量 ÷ 成交量增量 (该分钟无成交则沿用上一分钟), 作「当时市价」的代理。
用法 (项目根): .venv/bin/python3 factor/panyue/l2_cancel_rhythm/exploration/timing/timing_explain.py panel --shard 0/3 | analyze
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
import timing as T                                                                        # noqa: E402
import timing_scan as S                                                                   # noqa: E402

PARTS = ROOT / "logs/runs/timing_explain_parts"
H = T.H
T930, T1000 = H(9, 30), H(10)


def minute_tables(uniq, vt):
    """成分股 × 分钟网格上的 累计成交额 / 累计成交量 (前向填充) → 滚动 15 分钟 VWAP 与分钟价。"""
    vs = np.asarray(vt.column("symbol").to_pylist()); ve = vt.column("end_ms").to_numpy().astype("int64")
    grid = np.unique(ve); pos = {c: i for i, c in enumerate(uniq)}
    si = np.fromiter((pos.get(c, -1) for c in vs), dtype="int64", count=len(vs)); keep = si >= 0
    gi = np.searchsorted(grid, ve[keep]); out = {}
    for col in ("amt_cum", "vol_cum"):
        x = np.full((len(uniq), len(grid)), np.nan); x[si[keep], gi] = vt.column(col).to_numpy().astype("float64")[keep]
        idx = np.where(~np.isnan(x), np.arange(x.shape[1])[None, :], 0); np.maximum.accumulate(idx, axis=1, out=idx)
        out[col] = np.nan_to_num(x[np.arange(x.shape[0])[:, None], idx], nan=0.0)
    A, V = out["amt_cum"], out["vol_cum"]
    lag = lambda a, w: np.concatenate([np.zeros((a.shape[0], w)), a[:, :-w]], axis=1)    # noqa: E731
    with np.errstate(invalid="ignore", divide="ignore"):
        dv15 = V - lag(V, 15); roll = np.where(dv15 > 0, (A - lag(A, 15)) / dv15, np.nan)
        dv1 = V - lag(V, 1); pmin = np.where(dv1 > 0, (A - lag(A, 1)) / dv1, np.nan)
    idx = np.where(~np.isnan(pmin), np.arange(pmin.shape[1])[None, :], 0); np.maximum.accumulate(idx, axis=1, out=idx)
    pmin = pmin[np.arange(pmin.shape[0])[:, None], idx]                                  # 无成交的分钟沿用上一分钟价
    return grid, A, roll, pmin


def day_stats(d: str, members: list[str]) -> dict | None:
    t = pq.read_table(T.PAIR / f"{d}.parquet", columns=S.PAIR_COLS, filters=[("symbol", "in", members)])
    vt = pq.read_table(T.VWAP_1M / f"{d}.parquet", columns=["symbol", "end_ms", "amt_cum", "vol_cum"], filters=[("symbol", "in", members)])
    if t.num_rows == 0 or vt.num_rows == 0:
        return None
    sd = pc.dictionary_encode(t.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype("int64"); uniq = sd.dictionary.to_pylist()
    grid, A, roll, pmin = minute_tables(uniq, vt)
    ot = t.column("order_time_ms").to_numpy().astype("int64"); ct = t.column("cancel_time_ms").to_numpy().astype("int64")
    px = t.column("order_price").to_numpy().astype("float64") / 1e4
    amt = px * t.column("order_quantity").to_numpy().astype("float64")
    dirn = t.column("direction").to_numpy().astype("int64")
    ex = np.asarray(t.column("exchange").to_pylist()); oty = np.asarray(t.column("order_type").to_pylist())
    base = ((ct >= ot) & (np.abs(dirn) == 1) & (px > 0) & ~((ex == "SZ") & np.isin(oty, ["1", "U"]))
            & (amt >= 1e6) & (amt < 5e6) & (ot >= T930) & (ot < T1000) & (ct - ot <= 10_000))
    bi = np.searchsorted(grid, ot, side="right") - 1
    ok = base & (bi >= 0)
    r = np.full(len(ot), np.nan); p = np.full(len(ot), np.nan)
    r[ok] = roll[inv[ok], bi[ok]]; p[ok] = pmin[inv[ok], bi[ok]]
    with np.errstate(invalid="ignore", divide="ignore"):
        dist = (px - r) / r; dev = (p - r) / r; gap = (px - p) / p                       # 带符号: 距离 = 股价偏离 + 订单偏移 (近似)
    buy = dirn > 0
    out = {}
    for tag, m in (("sig", ok & np.isfinite(dist) & (np.abs(dist) > 0.005)), ("near", ok & np.isfinite(dist) & (np.abs(dist) <= 0.002))):
        n = int(m.sum()); out[f"{tag}_n"] = n
        if n == 0:
            continue
        b, ab = buy[m], dist[m] > 0
        out[f"{tag}_buy_above"] = int((b & ab).sum()); out[f"{tag}_buy_below"] = int((b & ~ab).sum())
        out[f"{tag}_sell_above"] = int((~b & ab).sum()); out[f"{tag}_sell_below"] = int((~b & ~ab).sum())
        dv, gp = np.abs(dev[m]), np.abs(gap[m])
        out[f"{tag}_stock_moved"] = int(((dv > 0.005) & (gp <= 0.005)).sum())           # 股价已偏离、订单贴市
        out[f"{tag}_order_far"] = int(((dv <= 0.005) & (gp > 0.005)).sum())             # 股价没偏、订单挂远
        out[f"{tag}_both"] = int(((dv > 0.005) & (gp > 0.005)).sum())
        aggr = np.where(b, gap[m] > 0.0005, gap[m] < -0.0005); pas = np.where(b, gap[m] < -0.0005, gap[m] > 0.0005)
        out[f"{tag}_aggr"] = int(aggr.sum()); out[f"{tag}_passive"] = int(pas.sum())
        cnt = np.bincount(inv[m], minlength=len(uniq)); nz = np.sort(cnt[cnt > 0])[::-1]
        out[f"{tag}_stocks"] = int(len(nz)); out[f"{tag}_top5"] = float(nz[:5].sum() / nz.sum())
        out[f"{tag}_dev_med"] = float(np.nanmedian(dev[m] * np.sign(dist[m])))         # 股价偏离 (按距离方向取号)
        out[f"{tag}_gap_med"] = float(np.nanmedian(gap[m] * np.sign(dist[m])))
    k10 = np.searchsorted(grid, T1000, side="right") - 1                                 # 10:00 那根 (含) 之前
    k0 = int(np.searchsorted(grid, T930, side="right"))                                  # 9:31 第一根
    if k10 >= k0:
        p0, p10 = pmin[:, k0], pmin[:, k10]
        with np.errstate(invalid="ignore", divide="ignore"):
            r30 = p10 / p0 - 1
        r30 = r30[np.isfinite(r30)]
        out.update(ret30_mean=float(np.mean(r30)), ret30_abs=float(np.mean(np.abs(r30))), mv1pct=float(np.mean(np.abs(r30) > 0.01)),
                   amt_to10=float(A[:, k10].sum() / 1e8), amt_day=float(A[:, -1].sum() / 1e8))
    return out


def panel(shard: str) -> None:
    PARTS.mkdir(parents=True, exist_ok=True)
    mem = T.hs300_members()
    days = sorted(p.stem for p in T.PAIR.glob("*.parquet") if p.stem >= "20210801" and (T.VWAP_1M / p.name).exists())
    i, n = (int(x) for x in shard.split("/"))
    todo = [d for d in days[i::n] if not (PARTS / f"{d}.json").exists()]
    t0 = time.time()
    for k, d in enumerate(todo, 1):
        ts = pd.Timestamp(d)
        if ts not in mem.index or not mem.loc[ts].any():
            continue
        st = day_stats(d, list(mem.columns[mem.loc[ts].values]))
        if st is not None:
            (PARTS / f"{d}.json").write_text(json.dumps(st))
        if k % 100 == 0 or k == len(todo):
            print(f"[panel {shard}] {k}/{len(todo)} {d} {time.time() - t0:.0f}s", flush=True)


def load_parts() -> pd.DataFrame:
    rows = {pd.Timestamp(f.stem): json.loads(f.read_text()) for f in sorted(PARTS.glob("*.json"))}
    return pd.DataFrame.from_dict(rows, orient="index").sort_index()


def composition(P: pd.DataFrame, tag: str, days=None) -> dict:
    X = P if days is None else P.loc[P.index.intersection(days)]
    n = X[f"{tag}_n"].sum()
    sh = lambda c: round(float(X[f"{tag}_{c}"].sum() / n), 3)                          # noqa: E731
    return dict(n_day=round(float(X[f"{tag}_n"].mean()), 1), buy_above=sh("buy_above"), buy_below=sh("buy_below"), sell_above=sh("sell_above"),
                sell_below=sh("sell_below"), stock_moved=sh("stock_moved"), order_far=sh("order_far"), both=sh("both"), aggr=sh("aggr"), passive=sh("passive"),
                stocks=round(float(X[f"{tag}_stocks"].mean()), 1), top5=round(float(X[f"{tag}_top5"].mean()), 3),
                dev_med=round(float(X[f"{tag}_dev_med"].median()) * 100, 2), gap_med=round(float(X[f"{tag}_gap_med"].median()) * 100, 2))


def analyze() -> None:
    P = load_parts().loc[T.START:]
    inp = T.inputs_from_cache()
    D = S.Data()
    ma = lambda x: x.rolling(T.SMOOTH, min_periods=max(2, T.SMOOTH // 2)).mean()       # noqa: E731
    pct = lambda x: x.rolling(T.WIN, min_periods=60).apply(lambda v: (v[:-1] < v[-1]).mean(), raw=True)   # noqa: E731
    r = T.run(inp)
    bins = pd.Series(r["series"]["bin"], index=pd.to_datetime(r["series"]["dates"]), dtype="float")
    sig = (ma(inp.num) / ma(inp.den)).loc[T.START:]
    px = T.hs300_close(sig.index)
    out = {}
    # ① 构成
    out["comp"] = {"信号人群": composition(P, "sig"), "对照: 离滚动 VWAP ≤0.2%": composition(P, "near")}
    out["comp_year"] = {str(y): composition(P[P.index.year == y], "sig") for y in range(2021, 2027) if (P.index.year == y).any()}
    out["comp_bin"] = {f"档{b}": composition(P, "sig", bins.index[bins == b]) for b in range(5)}
    # ② 各档背景 (所有有档位的日子, 非重叠只用于收益评价; 这里看背景是描述性的)
    pos = {d: i for i, d in enumerate(px.index)}
    fut = pd.Series({d: (px.iloc[pos[d] + 6] / px.iloc[pos[d] + 1] - 1) if pos[d] + 6 < len(px) else np.nan for d in sig.index})
    past5 = pd.Series({d: (px.iloc[pos[d]] / px.iloc[pos[d] - 5] - 1) if pos[d] >= 5 else np.nan for d in sig.index})
    past20 = pd.Series({d: (px.iloc[pos[d]] / px.iloc[pos[d] - 20] - 1) if pos[d] >= 20 else np.nan for d in sig.index})
    C = pd.DataFrame({"bin": bins, "fut5": fut, "past5": past5, "past20": past20, "ret30": ma(P.ret30_mean), "abs30": ma(P.ret30_abs), "mv1": ma(P.mv1pct),
                      "num_pct": pct(ma(inp.num)).loc[T.START:], "den_pct": pct(ma(inp.den)).loc[T.START:], "stocks": ma(P.sig_stocks),
                      "buy_share": ma(P.sig_buy_above + P.sig_buy_below) / ma(P.sig_n), "aggr_share": ma(P.sig_aggr) / ma(P.sig_n)}).dropna(subset=["bin"])
    g = C.groupby("bin")
    out["bin_ctx"] = {f"档{int(b)}": {k: (round(float(v), 4) if pd.notna(v) else None) for k, v in g.mean().loc[b].items()} for b in g.mean().index}
    # ③ 早盘波动对照: 早盘平均绝对涨跌 (5 日均) 单独做信号; 以及控制早盘波动后信号还剩多少
    prox = ma(P.ret30_abs)
    out["proxy_alone"] = {k: v for k, v in S.eval_sig(prox).items() if k != "run"}
    out["proxy_mv1_alone"] = {k: v for k, v in S.eval_sig(ma(P.mv1pct)).items() if k != "run"}
    ls, lp = np.log(sig), np.log(prox.reindex(sig.index))
    res = pd.Series(np.nan, index=sig.index)
    for i in range(T.WIN, len(sig)):
        y, x = ls.iloc[i - T.WIN + 1:i + 1], lp.iloc[i - T.WIN + 1:i + 1]
        m = y.notna() & x.notna()
        if m.sum() >= 60:
            b1, b0 = np.polyfit(x[m], y[m], 1); res.iloc[i] = ls.iloc[i] - (b0 + b1 * lp.iloc[i])
    out["sig_resid_proxy"] = {k: v for k, v in S.eval_sig(res).items() if k != "run"}
    out["corr_sig_proxy"] = round(float(pct(sig).corr(pct(prox.reindex(sig.index)))), 3)
    C["prox_t"] = pd.qcut(pct(prox.reindex(sig.index)).reindex(C.index), 3, labels=["低", "中", "高"])
    out["cond"] = {}
    for t_, gg in C.dropna(subset=["prox_t", "fut5"]).groupby("prox_t", observed=True):
        mm = gg.groupby("bin").fut5.mean()
        out["cond"][str(t_)] = dict(by_bin=[round(float(mm.get(b, np.nan)) * 100, 3) for b in range(5)],
                                    rho=round(float(pd.Series(mm.values).corr(pd.Series(mm.index), method="spearman")), 2) if len(mm) == 5 else None, n=int(len(gg)))
    # ④ 分母阶梯 (分子固定 = 现行信号的撤单笔数, 分子分母各自 5 日均)
    A = D.o
    tot = lambda sl: pd.Series(A[(slice(None),) + sl].reshape(len(A), -1).sum(axis=1), index=D.idx)                    # noqa: E731
    ladder = [("不除 (只用撤单笔数)", pd.Series(1.0, index=D.idx)),
              ("全天成交额 (现行)", inp.den),
              ("开盘至 10:00 成交额", P.amt_to10.reindex(D.idx)),
              ("全天全部撤单 (所有体量 / 时段 / 存活 / 距离)", tot((slice(None),))),
              ("9:30–10:00 全部撤单 (所有体量)", tot((slice(None), 1))),
              ("100–500 万 · 9:30–10:00 全部撤单", tot((slice(3, 5), 1))),
              ("100–500 万 · 9:30–10:00 · ≤10 秒 全部距离 (= 距离档占比)", tot((slice(3, 5), 1, slice(0, 4))))]
    num = inp.num.reindex(D.idx)
    out["ladder"] = []
    for name, dd in ladder:
        m = S.metrics(num, dd.reindex(D.idx))
        lv = dd.reindex(D.idx).loc["2022":"2025"]
        out["ladder"].append(dict(name=name, **{k: m[k] for k in ("rho", "npos", "yr", "spread", "t")},
                                  drift=round(float(lv.loc["2025"].mean() / lv.loc["2022"].mean()), 2) if name != "不除 (只用撤单笔数)" else None,
                                  corr_num=round(float(np.log(num.loc[T.START:]).corr(np.log(dd.reindex(D.idx).loc[T.START:]))), 3) if name != "不除 (只用撤单笔数)" else None))
    for name, dd in (("只看全天成交额 (分子取常数)", inp.den), ("只看开盘至 10:00 成交额", P.amt_to10.reindex(D.idx))):
        m = S.metrics(pd.Series(1.0, index=D.idx), dd.reindex(D.idx))
        out["ladder"].append(dict(name=name, **{k: m[k] for k in ("rho", "npos", "yr", "spread", "t")}, drift=None, corr_num=None))
    lv = num.loc["2022":"2025"]; out["num_drift"] = round(float(lv.loc["2025"].mean() / lv.loc["2022"].mean()), 2)
    y, x = np.log(num.loc[T.START:]).replace(-np.inf, np.nan), np.log(inp.den.loc[T.START:])
    m = y.notna() & x.notna(); b1, b0 = np.polyfit(x[m], y[m], 1)
    out["elastic"] = dict(beta=round(float(b1), 2), r2=round(float(np.corrcoef(x[m], y[m])[0, 1] ** 2), 3))
    out["corr_pct_ratio_vs_num"] = round(float(pct(sig).corr(pct(ma(num).loc[T.START:]))), 3)
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                       else None if isinstance(o, float) and not np.isfinite(o) else int(o) if isinstance(o, np.integer) else float(o) if isinstance(o, np.floating) else o)
    (ROOT / "logs/runs/timing_explain.json").write_text(json.dumps(clean(out), ensure_ascii=False, indent=1, allow_nan=False))
    print(json.dumps(clean(out), ensure_ascii=False, indent=1))


# ═══════ panel2: 不用 VWAP 的参照 (用户 2026-10-14: 大单不是 VWAP 算法, 改看订单与成交价的距离 / 股价短时涨跌) ═══════
PARTS2 = ROOT / "logs/runs/timing_purify_parts"
GAP_EDGES = [0.002, 0.005, 0.01]                                                          # |委托价 − 当时分钟价| 四档: ≤0.2 / 0.5 / 1 / >1%
MOVE_EDGES = [0.002, 0.005, 0.01]                                                         # |近 N 分钟涨跌| 四档
HORIZONS = (1, 3, 5)
SHAPE2 = (len(HORIZONS), 4, 4, 2, 2)                                                      # 窗口 × 订单离市价档 × 股价涨跌档 × 离滚动 VWAP >0.5% × 主动/被动


def day_purify(d: str, members: list[str]) -> np.ndarray | None:
    t = pq.read_table(T.PAIR / f"{d}.parquet", columns=S.PAIR_COLS, filters=[("symbol", "in", members)])
    vt = pq.read_table(T.VWAP_1M / f"{d}.parquet", columns=["symbol", "end_ms", "amt_cum", "vol_cum"], filters=[("symbol", "in", members)])
    if t.num_rows == 0 or vt.num_rows == 0:
        return None
    sd = pc.dictionary_encode(t.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype("int64"); uniq = sd.dictionary.to_pylist()
    grid, A, roll, pmin = minute_tables(uniq, vt)
    ot = t.column("order_time_ms").to_numpy().astype("int64"); ct = t.column("cancel_time_ms").to_numpy().astype("int64")
    px = t.column("order_price").to_numpy().astype("float64") / 1e4
    amt = px * t.column("order_quantity").to_numpy().astype("float64")
    dirn = t.column("direction").to_numpy().astype("int64")
    ex = np.asarray(t.column("exchange").to_pylist()); oty = np.asarray(t.column("order_type").to_pylist())
    ok = ((ct >= ot) & (np.abs(dirn) == 1) & (px > 0) & ~((ex == "SZ") & np.isin(oty, ["1", "U"]))
          & (amt >= 1e6) & (amt < 5e6) & (ot >= T930) & (ot < T1000) & (ct - ot <= 10_000))
    bi = np.searchsorted(grid, ot, side="right") - 1
    ok &= bi >= 0
    ii, bb = inv[ok], bi[ok]; pxo, dro = px[ok], dirn[ok]
    p = pmin[ii, bb]; r = roll[ii, bb]
    with np.errstate(invalid="ignore", divide="ignore"):
        gap = (pxo - p) / p; d15 = np.abs((pxo - r) / r) > 0.005
    good = np.isfinite(gap)
    gb = np.digitize(np.abs(np.nan_to_num(gap)), GAP_EDGES, right=True)
    side = np.where(dro > 0, gap > 0, gap < 0).astype("int64")                           # 1 = 主动 (买价高于 / 卖价低于当时市价)
    out = np.zeros(SHAPE2, "int64")
    for h, N in enumerate(HORIZONS):
        pb = pmin[ii, np.maximum(bb - N, 0)]                                              # 开盘后不足 N 根: 用开盘以来 (与滚动 VWAP 的处理一致)
        with np.errstate(invalid="ignore", divide="ignore"):
            mv = p / pb - 1
        g2 = good & np.isfinite(mv)
        mb = np.digitize(np.abs(np.nan_to_num(mv)), MOVE_EDGES, right=True)
        key = np.ravel_multi_index((np.full(g2.sum(), h), gb[g2], mb[g2], d15[g2].astype("int64"), side[g2]), SHAPE2)
        out += np.bincount(key, minlength=int(np.prod(SHAPE2))).reshape(SHAPE2)
    return out


def panel2(shard: str) -> None:
    PARTS2.mkdir(parents=True, exist_ok=True)
    mem = T.hs300_members()
    days = sorted(p.stem for p in T.PAIR.glob("*.parquet") if p.stem >= "20210801" and (T.VWAP_1M / p.name).exists())
    i, n = (int(x) for x in shard.split("/"))
    todo = [d for d in days[i::n] if not (PARTS2 / f"{d}.npy").exists()]
    t0 = time.time()
    for k, d in enumerate(todo, 1):
        ts = pd.Timestamp(d)
        if ts not in mem.index or not mem.loc[ts].any():
            continue
        a = day_purify(d, list(mem.columns[mem.loc[ts].values]))
        if a is not None:
            np.save(PARTS2 / f"{d}.npy", a)
        if k % 100 == 0 or k == len(todo):
            print(f"[panel2 {shard}] {k}/{len(todo)} {d} {time.time() - t0:.0f}s", flush=True)


def analyze2() -> None:
    files = sorted(PARTS2.glob("*.npy"))
    idx = pd.to_datetime([f.stem for f in files])
    X = np.stack([np.load(f) for f in files]).astype("float64")                           # 日 × 窗口 × 订单离市价档 × 股价涨跌档 × 离滚动VWAP>0.5% × 主动
    D = S.Data(); den = D.den
    ev = lambda num: S.metrics(pd.Series(num, index=idx).reindex(D.idx).fillna(0), den)   # noqa: E731
    rows = []
    def add(group, name, num):
        m = ev(num); rows.append(dict(组=group, 口径=name, **{k: m[k] for k in ("yr", "rho", "npos", "early", "late", "t", "daily")}))
    h0 = X[:, 0]
    add("参照", "不加距离条件 (大单 · 9:30–10:00 · ≤10 秒 全部)", h0.sum(axis=(1, 2, 3, 4)))
    add("参照", "现行: 离滚动 15 分钟 VWAP >0.5%", h0[:, :, :, 1].sum(axis=(1, 2, 3)))
    for x, gi in (("0.2%", 1), ("0.5%", 2), ("1%", 3)):
        add("订单离当时市价", f"委托价离当时市价 >{x}", h0[:, gi:].sum(axis=(1, 2, 3, 4)))
    add("订单离当时市价", "委托价离当时市价 >0.5% · 主动 (越过市价)", h0[:, 2:, :, :, 1].sum(axis=(1, 2, 3)))
    add("订单离当时市价", "委托价离当时市价 >0.5% · 被动 (挂在市价后面)", h0[:, 2:, :, :, 0].sum(axis=(1, 2, 3)))
    for h, N in enumerate(HORIZONS):
        Y = X[:, h]
        for x, mi in (("0.2%", 1), ("0.5%", 2), ("1%", 3)):
            add(f"股价近 {N} 分钟涨跌", f"股价近 {N} 分钟涨跌 >{x}", Y[:, :, mi:].sum(axis=(1, 2, 3, 4)))
        tot = Y.sum(axis=(1, 2, 3, 4)); both_small = Y[:, :2, :2].sum(axis=(1, 2, 3, 4))
        add(f"并集 / 交集 ({N} 分钟)", f"委托价离市价 >0.5% 或 股价近 {N} 分钟涨跌 >0.5%", tot - both_small)
        add(f"并集 / 交集 ({N} 分钟)", f"委托价离市价 >0.5% 且 股价近 {N} 分钟涨跌 >0.5%", Y[:, 2:, 2:].sum(axis=(1, 2, 3, 4)))
    out = dict(rows=rows)
    tot = h0.sum(axis=(1, 2, 3, 4)).sum(); far = h0[:, 2:].sum(); fa = h0[:, 2:, :, :, 1].sum()
    out["far_share"] = round(float(far / tot), 3); out["far_aggr_share"] = round(float(fa / far), 3)
    (ROOT / "logs/runs/timing_purify.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float))
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 60)
    print(pd.DataFrame(rows).to_string(index=False)); print("委托价离市价 >0.5% 占全部:", out["far_share"], "其中主动:", out["far_aggr_share"])


# ═══════ panel3: 委托价贴近市价 × 短期市价波动 细扫 (用户 2026-10-14: 主动单按市价下单, 市价大幅波动时快速撤单再追) ═══════
PARTS3 = ROOT / "logs/runs/timing_market_parts"
GAP3 = [0.0005, 0.001, 0.002, 0.005, 0.01]                                               # |委托价 − 市价|: ≤0.05 / 0.1 / 0.2 / 0.5 / 1 / >1%
MOVE3 = [0.001, 0.002, 0.005, 0.01, 0.02]                                                # |近 N 分钟涨跌|: ≤0.1 / 0.2 / 0.5 / 1 / 2 / >2%
SHAPE3 = (2, len(HORIZONS), 6, 6, 2, 2)                                                  # 市价口径 (上一根已收盘 / 下单所在分钟) × 窗口 × 距离档 × 涨跌档 × 顺着涨跌方向 × 离滚动VWAP>0.5%


def day_market(d: str, members: list[str]) -> np.ndarray | None:
    t = pq.read_table(T.PAIR / f"{d}.parquet", columns=S.PAIR_COLS, filters=[("symbol", "in", members)])
    vt = pq.read_table(T.VWAP_1M / f"{d}.parquet", columns=["symbol", "end_ms", "amt_cum", "vol_cum"], filters=[("symbol", "in", members)])
    if t.num_rows == 0 or vt.num_rows == 0:
        return None
    sd = pc.dictionary_encode(t.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype("int64"); uniq = sd.dictionary.to_pylist()
    grid, A, roll, pmin = minute_tables(uniq, vt)
    ot = t.column("order_time_ms").to_numpy().astype("int64"); ct = t.column("cancel_time_ms").to_numpy().astype("int64")
    px = t.column("order_price").to_numpy().astype("float64") / 1e4
    amt = px * t.column("order_quantity").to_numpy().astype("float64")
    dirn = t.column("direction").to_numpy().astype("int64")
    ex = np.asarray(t.column("exchange").to_pylist()); oty = np.asarray(t.column("order_type").to_pylist())
    ok = ((ct >= ot) & (np.abs(dirn) == 1) & (px > 0) & ~((ex == "SZ") & np.isin(oty, ["1", "U"]))
          & (amt >= 1e6) & (amt < 5e6) & (ot >= T930) & (ot < T1000) & (ct - ot <= 10_000))
    bi = np.searchsorted(grid, ot, side="right") - 1
    ok &= bi >= 0
    ii, bb, pxo, dro = inv[ok], bi[ok], px[ok], dirn[ok]
    nb = pmin.shape[1]
    with np.errstate(invalid="ignore", divide="ignore"):
        d15 = (np.abs((pxo - roll[ii, bb]) / roll[ii, bb]) > 0.005).astype("int64")
    out = np.zeros(SHAPE3, "int64")
    for ref, col in ((0, bb), (1, np.minimum(bb + 1, nb - 1))):                          # 0 上一根已收盘 / 1 下单所在分钟 (收盘后算信号, 仅作分类)
        pm = pmin[ii, col]
        with np.errstate(invalid="ignore", divide="ignore"):
            gap = np.abs(pxo - pm) / pm
        gb = np.digitize(np.nan_to_num(gap, nan=9), GAP3, right=True)
        for h, N in enumerate(HORIZONS):
            pb = pmin[ii, np.maximum(bb - N, 0)]
            with np.errstate(invalid="ignore", divide="ignore"):
                mv = pmin[ii, bb] / pb - 1                                               # 涨跌只用已收盘分钟线, 与市价口径无关
            g2 = np.isfinite(gap) & np.isfinite(mv)
            mb = np.digitize(np.abs(mv[g2]), MOVE3, right=True)
            fol = (np.sign(dro[g2]) == np.sign(mv[g2])).astype("int64")
            key = np.ravel_multi_index((np.full(g2.sum(), ref), np.full(g2.sum(), h), gb[g2], mb, fol, d15[g2]), SHAPE3)
            out += np.bincount(key, minlength=int(np.prod(SHAPE3))).reshape(SHAPE3)
    return out


def panel3(shard: str) -> None:
    PARTS3.mkdir(parents=True, exist_ok=True)
    mem = T.hs300_members()
    days = sorted(p.stem for p in T.PAIR.glob("*.parquet") if p.stem >= "20210801" and (T.VWAP_1M / p.name).exists())
    i, n = (int(x) for x in shard.split("/"))
    todo = [d for d in days[i::n] if not (PARTS3 / f"{d}.npy").exists()]
    t0 = time.time()
    for k, d in enumerate(todo, 1):
        ts = pd.Timestamp(d)
        if ts not in mem.index or not mem.loc[ts].any():
            continue
        a = day_market(d, list(mem.columns[mem.loc[ts].values]))
        if a is not None:
            np.save(PARTS3 / f"{d}.npy", a)
        if k % 100 == 0 or k == len(todo):
            print(f"[panel3 {shard}] {k}/{len(todo)} {d} {time.time() - t0:.0f}s", flush=True)


GAPN = ["≤0.05%", "0.05–0.1%", "0.1–0.2%", "0.2–0.5%", "0.5–1%", ">1%"]
MOVEN = ["≤0.1%", "0.1–0.2%", "0.2–0.5%", "0.5–1%", "1–2%", ">2%"]
GCUT = ["0.05%", "0.1%", "0.2%", "0.5%", "1%"]                                           # 第 k 个门槛 = 前 k+1 档的上沿
REFN = ["上一根已收盘分钟线均价", "下单所在分钟的均价"]
KEYS3 = ("rho", "yr", "t", "slope_t", "half", "half_pos", "daily")


def analyze3() -> None:
    files = sorted(PARTS3.glob("*.npy"))
    idx = pd.to_datetime([f.stem for f in files])
    X = np.stack([np.load(f) for f in files]).astype("float64")                           # 日 × 市价口径 × 窗口 × 距离档 × 涨跌档 × 顺向 × 离VWAP>0.5%
    D = S.Data(); den = D.den
    memo = {}

    def ev(num):
        k = hash(num.tobytes())
        if k not in memo:
            m = S.metrics(pd.Series(num, index=idx).reindex(D.idx).fillna(0), den)
            memo[k] = {q: m[q] for q in KEYS3}
        return memo[k]
    out = dict(n_days=len(files), gapn=GAPN, moven=MOVEN, refn=REFN, horizons=list(HORIZONS))
    cur = T.run(T.inputs_from_cache())["summary"]
    out["current"] = dict(rho=cur["yearly_rho_mean_2022_2025"], t=cur["spread_t"], slope_t=cur["slope_t"], half=cur["half_rho_mean"], half_pos=cur["half_pos"])
    # ① 距离单独: 各档单独 / ≤G / >G (距离与涨跌窗口无关, 取窗口 0)
    dist = {}
    for r in (0, 1):
        G = X[:, r, 0].sum(axis=(2, 3, 4))                                                # 日 × 距离档
        tot = G.sum(axis=1)
        dist[REFN[r]] = dict(
            band=[dict(label=GAPN[g], share=round(float(G[:, g].sum() / tot.sum()), 3), **ev(G[:, g])) for g in range(6)],
            le=[dict(label=f"≤{GCUT[g]}", **ev(G[:, :g + 1].sum(axis=1))) for g in range(5)],
            gt=[dict(label=f">{GCUT[g]}", **ev(G[:, g + 1:].sum(axis=1))) for g in range(5)])
    out["dist"] = dist; out["all"] = ev(X[:, 0, 0].sum(axis=(1, 2, 3, 4)))
    # ② 短期涨跌单独
    move = {}
    for h, N in enumerate(HORIZONS):
        M = X[:, 0, h].sum(axis=(1, 3, 4))                                                # 日 × 涨跌档
        move[f"{N}"] = dict(band=[dict(label=MOVEN[m], share=round(float(M[:, m].sum() / M.sum()), 3), **ev(M[:, m])) for m in range(6)],
                            gt=[dict(label=f">{MOVEN[m].split('–')[0].lstrip('≤')}", **ev(M[:, m:].sum(axis=1))) for m in range(1, 6)])
    out["move"] = move
    # ③ 贴市 × 大幅波动: 距离 ≤G (G = 0.05…1% / 不限) 且 涨跌 >M (M = 不限 / 0.1…2%)
    grid = {}
    for r in (0, 1):
        for h, N in enumerate(HORIZONS):
            Y = X[:, r, h].sum(axis=(3, 4))                                               # 日 × 距离档 × 涨跌档
            cells = []
            for g in list(range(5)) + [5]:
                row = []
                for m in range(6):
                    row.append(ev(Y[:, :g + 1, m:].sum(axis=(1, 2))))
                cells.append(row)
            grid[f"{r}_{N}"] = cells
    out["grid"] = grid; out["grid_rows"] = [f"≤{c}" for c in GCUT] + ["不限"]; out["grid_cols"] = ["不限"] + [f">{MOVEN[m].split('–')[0].lstrip('≤')}" for m in range(1, 6)]
    # ④ 方向: 顺着涨跌 (追) / 逆着, 在若干代表组合上
    fol = []
    for r, N, g, m in ((0, 1, 2, 1), (0, 3, 2, 2), (1, 1, 2, 1), (1, 3, 2, 2), (1, 3, 1, 2), (0, 3, 5, 2)):
        h = HORIZONS.index(N); Y = X[:, r, h]
        base = f"{REFN[r]} · 距离 ≤{GCUT[g] if g < 5 else '不限'} · 近 {N} 分钟涨跌 >{MOVEN[m].split('–')[0].lstrip('≤')}"
        fol.append(dict(label=base, both=ev(Y[:, :g + 1, m:].sum(axis=(1, 2, 3, 4))),
                        follow=ev(Y[:, :g + 1, m:, 1].sum(axis=(1, 2, 3))), against=ev(Y[:, :g + 1, m:, 0].sum(axis=(1, 2, 3)))))
    out["follow"] = fol
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    (ROOT / "logs/runs/timing_market.json").write_text(json.dumps(clean(out), ensure_ascii=False, default=float, allow_nan=False))
    f = lambda e: f"均{e['rho']} t{e['t']} 斜率t{e['slope_t']} 半年{e['half']}({e['half_pos']}) 日均{e['daily']}"   # noqa: E731
    print("现行:", out["current"]); print("全部 (不加距离):", f(out["all"]))
    for rn, d in dist.items():
        print(f"\n== 距离 · {rn}")
        for kind in ("band", "le", "gt"):
            for e in d[kind]:
                print(f"  {e['label']:>10} {f(e)}" + (f" 占比{e['share']}" if kind == "band" else ""))
    for N, d in move.items():
        print(f"\n== 近 {N} 分钟涨跌")
        for kind in ("band", "gt"):
            for e in d[kind]:
                print(f"  {e['label']:>10} {f(e)}")
    for key, cells in grid.items():
        r, N = key.split("_")
        print(f"\n== 网格 {REFN[int(r)]} · 近 {N} 分钟: 行=距离≤G 列=涨跌>M  [逐年均 / 斜率t / 日均]")
        print(" " * 9 + "".join(f"{c:>20}" for c in out["grid_cols"]))
        for gi, row in enumerate(cells):
            print(f"{out['grid_rows'][gi]:>8} " + "".join(f"{str(e['rho']) + '/' + str(e['slope_t']) + '/' + str(int(e['daily'])):>20}" for e in row))
    print("\n== 顺向 / 逆向")
    for e in fol:
        print(" ", e["label"]); [print(f"    {k:>8} {f(e[k])}") for k in ("both", "follow", "against")]


def review3() -> None:
    """E23 结果页: timing_market.json (analyze3) + timing_fine.json (analyze4) + timing_refcross.json + 离市网格 / 大幅波动逐档 / 追价逆向 / 候选信号
    → logs/runs/timing_market.html (模板 timing_market.html)"""
    J = json.loads((ROOT / "logs/runs/timing_market.json").read_text())
    J["fine"] = json.loads((ROOT / "logs/runs/timing_fine.json").read_text())
    J["refcross"] = json.loads((ROOT / "logs/runs/timing_refcross.json").read_text())
    D = S.Data(); den = D.den
    files = sorted(PARTS3.glob("*.npy")); idx = pd.to_datetime([f.stem for f in files])
    X = np.stack([np.load(f) for f in files]).astype("float64")
    ser = lambda num, ix=idx: pd.Series(num, index=ix).reindex(D.idx).fillna(0)          # noqa: E731
    pick = lambda m: {q: m[q] for q in KEYS3}                                            # noqa: E731
    memo = {}

    def ev(num):
        k = hash(num.tobytes())
        if k not in memo:
            memo[k] = pick(S.metrics(ser(num), den))
        return memo[k]
    # 离市 × 涨跌: 距离 >G (G = 0.05…1%) × 涨跌 >M (不限 / 0.1…2%) 与 × 涨跌 ≤M (0.1…2%)
    far_gt, far_le = {}, {}
    for r in (0, 1):
        for h, N in enumerate(HORIZONS):
            Y = X[:, r, h].sum(axis=(3, 4))
            far_gt[f"{r}_{N}"] = [[ev(Y[:, g + 1:, m:].sum(axis=(1, 2))) for m in range(6)] for g in range(5)]
            far_le[f"{r}_{N}"] = [[ev(Y[:, g + 1:, :m + 1].sum(axis=(1, 2))) for m in range(5)] for g in range(5)]
    J.update(far_gt=far_gt, far_le=far_le, far_rows=[f">{c}" for c in GCUT], far_le_cols=[f"≤{MOVEN[m].split('–')[-1].lstrip('≤')}" for m in range(5)])
    big = {}
    for r in (1, 0):
        for N in (3, 5):
            h = HORIZONS.index(N)
            big[f"{r}_{N}"] = [dict(label=GAPN[g], **ev(X[:, r, h, g, 4:].sum(axis=(1, 2, 3)))) for g in range(6)]
    side = []
    for N, g in ((3, 1), (3, 2), (5, 1), (5, 2)):
        h = HORIZONS.index(N); Y = X[:, 1, h, :g + 1, 4:]
        side.append(dict(label=f"贴市 ≤{GCUT[g]} · 近 {N} 分钟涨跌 >1%",
                         **{k: ev(v) for k, v in (("both", Y.sum(axis=(1, 2, 3, 4))), ("follow", Y[..., 1, :].sum(axis=(1, 2, 3))),
                                                  ("against", Y[..., 0, :].sum(axis=(1, 2, 3))))}))
    J.update(big=big, side=side)
    # 候选信号 (面板 4: 已与面板 3 逐格对账)
    f4 = sorted(PARTS4.glob("*.npy")); ix4 = pd.to_datetime([f.stem for f in f4])
    X4 = np.stack([np.load(f) for f in f4]).astype("float64")
    H4 = {N: i for i, N in enumerate(HOR4)}
    Y1, Y0 = X4[:, 1].sum(axis=(4, 5)), X4[:, 0].sum(axis=(4, 5))                        # 日 × 窗口 × 距离 × 涨跌 × 当分钟
    cands = [("现行", "现行: 离滚动 15 分钟 VWAP >0.5%", None),
             ("★ 贴市 0.1% · 5 分钟", "贴市 ≤0.1% · 近 5 分钟涨跌 >1%", Y1[:, H4[5], :2, 4:].sum(axis=(1, 2, 3))),
             ("贴市 0.2% · 5 分钟", "贴市 ≤0.2% · 近 5 分钟涨跌 >1%", Y1[:, H4[5], :4, 4:].sum(axis=(1, 2, 3))),
             ("贴市 0.1% · 3 分钟", "贴市 ≤0.1% · 近 3 分钟涨跌 >1%", Y1[:, H4[3], :2, 4:].sum(axis=(1, 2, 3))),
             ("贴市 · 当分钟跳动", "贴市 ≤0.1% · 下单那一分钟涨跌 >0.5%", Y1[:, H4[5], :2, :, 2:].sum(axis=(1, 2, 3))),
             ("离市 0.2–0.5%", "离市: 离下单所在分钟均价 0.2–0.5% · 近 5 分钟涨跌 >1%", Y1[:, H4[5], 4:6, 4:].sum(axis=(1, 2, 3))),
             ("离旧价 · 安静", "离市 (旧价口径): 离上一分钟均价 >0.5% · 近 5 分钟涨跌 ≤0.2%", Y0[:, H4[5], 6:, 0].sum(axis=(1, 2)))]
    sig, Q = [], {}
    for short, name, num in cands:
        inp = T.inputs_from_cache() if num is None else pd.DataFrame({"num": ser(num, ix4), "den": den}).dropna(subset=["den"])
        r = T.run(inp)
        yrs = {y: v for y, v in r["years"].items() if y >= "2022"}
        yr14 = [round(float(pd.Series(yrs[y]["mean_pct"][1:]).corr(pd.Series(range(4)), method="spearman")), 2) if y in yrs and min(yrs[y]["n"][1:]) >= 3 else None
                for y in ("2022", "2023", "2024", "2025")]
        sig.append(dict(short=short, name=name, summary=r["summary"], bins=r["bins"], years=yrs, nav=r["nav"], yr14=yr14,
                        daily=round(float(inp.num.loc[T.START:].mean()), 1)))
        Q[short] = pd.Series(r["series"]["quantile"], index=pd.to_datetime(r["series"]["dates"]), dtype="float64")
    Qd = pd.DataFrame(Q).dropna()
    J.update(signals=sig, corr=dict(names=list(Q), m=Qd.corr(method="spearman").round(2).values.tolist()))
    # 分位窗口 (120 / 250 日) × 档数 (5 / 4) 稳健性 (标准择时算法要求两组都报)
    robust, keep = [], (T.WIN, T.K)
    try:
        for win, k in ((120, 5), (120, 4), (250, 5), (250, 4)):
            T.WIN, T.K = win, k
            for short, name, num in [c for c in cands if c[0] in ("现行", "★ 贴市 0.1% · 5 分钟", "贴市 0.2% · 5 分钟", "贴市 0.1% · 3 分钟")]:
                inp = T.inputs_from_cache() if num is None else pd.DataFrame({"num": ser(num, ix4), "den": den}).dropna(subset=["den"])
                robust.append(dict(win=win, k=k, name=name, **T.run(inp)["summary"]))
    finally:
        T.WIN, T.K = keep
    J["robust"] = robust
    # E24: 4 档 + 刷新式持有, N = 1 / 5 / 10 (另附静止 5 作参照)
    abl = []
    for sg, nm in T.SIGNALS.items():
        inp = T.inputs_from_cache(sg)
        for rule, n in (("refresh", 1), ("refresh", 5), ("refresh", 10), ("static", 5)):
            r = T.run(inp, n_hold=n, rule=rule, k=4)
            abl.append(dict(sig=sg, name=nm, rule=rule, n=n, summary=r["summary"], bins=r["bins"],
                            years={y: v for y, v in r["years"].items() if y >= "2022"}, nav=r["nav"] if rule == "refresh" else None, top_net=r.get("top_net")))
    J["ablation"] = abl
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    data = json.dumps(clean(J), ensure_ascii=False, separators=(",", ":"), default=float, allow_nan=False)
    tpl = (Path(__file__).parent / "timing_market.html").read_text()
    assert "</script>" not in data and "DATA_BLOB" in tpl
    (ROOT / "logs/runs/timing_market.html").write_text(tpl.replace("DATA_BLOB", data))
    print("写出", ROOT / "logs/runs/timing_market.html")
    for g in sig:
        print(g["name"], g["summary"], "档1–4", g["yr14"])


# ═══════ panel4: 「贴市 × 大幅波动」邻近参数稳健性 (用户 2026-10-14 倾向 贴市 0.1% · 近 5 分钟; 检验周边是否平台而非孤点) ═══════
PARTS4 = ROOT / "logs/runs/timing_fine_parts"
HOR4 = (2, 3, 4, 5, 7, 10)
GAP4 = [0.0005, 0.001, 0.0015, 0.002, 0.003, 0.005, 0.01]                                # ≤0.05 / 0.1 / 0.15 / 0.2 / 0.3 / 0.5 / 1 / >1%
MOVE4 = [0.002, 0.005, 0.0075, 0.01, 0.0125, 0.015, 0.02]                                # ≤0.2 / 0.5 / 0.75 / 1 / 1.25 / 1.5 / 2 / >2%
CUR4 = [0.002, 0.005, 0.01]                                                              # 下单所在分钟相对上一分钟: ≤0.2 / 0.5 / 1 / >1%
SHAPE4 = (2, len(HOR4), 8, 8, 2, 2, 4)                                                   # 市价口径 × 窗口 × 距离档 × 近 N 分钟涨跌档 × 顺着涨跌方向 × 越过市价 (主动) × 当分钟涨跌档


def day_fine(d: str, members: list[str]) -> np.ndarray | None:
    t = pq.read_table(T.PAIR / f"{d}.parquet", columns=S.PAIR_COLS, filters=[("symbol", "in", members)])
    vt = pq.read_table(T.VWAP_1M / f"{d}.parquet", columns=["symbol", "end_ms", "amt_cum", "vol_cum"], filters=[("symbol", "in", members)])
    if t.num_rows == 0 or vt.num_rows == 0:
        return None
    sd = pc.dictionary_encode(t.column("symbol").combine_chunks())
    inv = np.asarray(sd.indices).astype("int64"); uniq = sd.dictionary.to_pylist()
    grid, A, roll, pmin = minute_tables(uniq, vt)
    ot = t.column("order_time_ms").to_numpy().astype("int64"); ct = t.column("cancel_time_ms").to_numpy().astype("int64")
    px = t.column("order_price").to_numpy().astype("float64") / 1e4
    amt = px * t.column("order_quantity").to_numpy().astype("float64")
    dirn = t.column("direction").to_numpy().astype("int64")
    ex = np.asarray(t.column("exchange").to_pylist()); oty = np.asarray(t.column("order_type").to_pylist())
    ok = ((ct >= ot) & (np.abs(dirn) == 1) & (px > 0) & ~((ex == "SZ") & np.isin(oty, ["1", "U"]))
          & (amt >= 1e6) & (amt < 5e6) & (ot >= T930) & (ot < T1000) & (ct - ot <= 10_000))
    bi = np.searchsorted(grid, ot, side="right") - 1
    ok &= bi >= 0
    ii, bb, pxo, dro = inv[ok], bi[ok], px[ok], dirn[ok]
    nb = pmin.shape[1]
    with np.errstate(invalid="ignore", divide="ignore"):
        cur = np.abs(pmin[ii, np.minimum(bb + 1, nb - 1)] / pmin[ii, bb] - 1)            # 下单所在分钟的均价相对上一根已收盘: 含下单后几十秒, 仅作分类 (信号收盘后算)
    cb = np.digitize(np.nan_to_num(cur, nan=0), CUR4, right=True)
    out = np.zeros(SHAPE4, "int64")
    for ref, col in ((0, bb), (1, np.minimum(bb + 1, nb - 1))):
        pm = pmin[ii, col]
        with np.errstate(invalid="ignore", divide="ignore"):
            gap = np.abs(pxo - pm) / pm
            aggr = (np.sign(dro) * (pxo - pm) > 0).astype("int64")                       # 买价高于市价 / 卖价低于市价 = 越过市价
        gb = np.digitize(np.nan_to_num(gap, nan=9), GAP4, right=True)
        for h, N in enumerate(HOR4):
            pb = pmin[ii, np.maximum(bb - N, 0)]
            with np.errstate(invalid="ignore", divide="ignore"):
                mv = pmin[ii, bb] / pb - 1
            g2 = np.isfinite(gap) & np.isfinite(mv) & np.isfinite(cur)
            mb = np.digitize(np.abs(mv[g2]), MOVE4, right=True)
            fol = (np.sign(dro[g2]) == np.sign(mv[g2])).astype("int64")
            key = np.ravel_multi_index((np.full(g2.sum(), ref), np.full(g2.sum(), h), gb[g2], mb, fol, aggr[g2], cb[g2]), SHAPE4)
            out += np.bincount(key, minlength=int(np.prod(SHAPE4))).reshape(SHAPE4)
    return out


def panel4(shard: str) -> None:
    PARTS4.mkdir(parents=True, exist_ok=True)
    mem = T.hs300_members()
    days = sorted(p.stem for p in T.PAIR.glob("*.parquet") if p.stem >= "20210801" and (T.VWAP_1M / p.name).exists())
    i, n = (int(x) for x in shard.split("/"))
    todo = [d for d in days[i::n] if not (PARTS4 / f"{d}.npy").exists()]
    t0 = time.time()
    for k, d in enumerate(todo, 1):
        ts = pd.Timestamp(d)
        if ts not in mem.index or not mem.loc[ts].any():
            continue
        a = day_fine(d, list(mem.columns[mem.loc[ts].values]))
        if a is not None:
            np.save(PARTS4 / f"{d}.npy", a)
        if k % 100 == 0 or k == len(todo):
            print(f"[panel4 {shard}] {k}/{len(todo)} {d} {time.time() - t0:.0f}s", flush=True)


GAPN4 = ["≤0.05%", "0.05–0.1%", "0.1–0.15%", "0.15–0.2%", "0.2–0.3%", "0.3–0.5%", "0.5–1%", ">1%"]
GCUT4 = ["0.05%", "0.1%", "0.15%", "0.2%", "0.3%", "0.5%"]                               # ≤ 第 k 个门槛 = 前 k+1 档
MCUT4 = ["0.2%", "0.5%", "0.75%", "1%", "1.25%", "1.5%", "2%"]                           # > 第 k 个门槛 = 第 k+1 档起
CURN4 = ["≤0.2%", "0.2–0.5%", "0.5–1%", ">1%"]


def analyze4() -> None:
    """E23 续: 邻近参数稳健性 (贴市门槛 × 窗口 × 涨跌门槛) + 当分钟涨跌拆解 (离市正结论是否来自下单那一分钟的突然跳动) → logs/runs/timing_fine.json"""
    files = sorted(PARTS4.glob("*.npy"))
    idx = pd.to_datetime([f.stem for f in files])
    X = np.stack([np.load(f) for f in files]).astype("float64")                           # 日 × 市价口径 × 窗口 × 距离档 × 涨跌档 × 顺向 × 主动 × 当分钟涨跌档
    D = S.Data(); den = D.den
    memo = {}

    def ev(num):
        k = hash(num.tobytes())
        if k not in memo:
            m = S.metrics(pd.Series(num, index=idx).reindex(D.idx).fillna(0), den)
            r = m.pop("run")
            yrs = r["years"] if r else {}
            m14 = [round(float(pd.Series(yrs[y]["mean_pct"][1:]).corr(pd.Series(range(4)), method="spearman")), 2) if y in yrs and min(yrs[y]["n"][1:]) >= 3 else None
                   for y in ("2022", "2023", "2024", "2025")]                                # 只看档 1–4 的逐年单调性 (用户关注档 0 不在末位)
            v = [x for x in m14 if x is not None]
            memo[k] = dict({q: m[q] for q in KEYS3}, yr14=m14, rho14=round(float(np.mean(v)), 3) if v else None)
        return memo[k]
    H = {N: i for i, N in enumerate(HOR4)}
    Y1 = X[:, 1].sum(axis=(4, 5))                                                         # 下单所在分钟口径: 日 × 窗口 × 距离 × 涨跌 × 当分钟
    out = dict(n_days=len(files), hor=list(HOR4), gapn=GAPN4, gcut=GCUT4, mcut=MCUT4, curn=CURN4)
    gle = lambda k: slice(0, k + 1) if k < 6 else slice(None)                             # noqa: E731  ≤门槛 (k=6 不限)
    # A. 贴市门槛 × 窗口 (涨跌 >1%)
    out["A"] = [[ev(Y1[:, H[N], gle(k), 4:].sum(axis=(1, 2, 3))) for N in HOR4] for k in range(7)]
    # B / C. 涨跌门槛 × 窗口 (贴市 ≤0.1% / ≤0.2%)
    for key, k in (("B", 1), ("C", 3)):
        out[key] = [[ev(Y1[:, H[N], gle(k), m + 1:].sum(axis=(1, 2, 3))) for N in HOR4] for m in range(1, 7)]
    # D. 近 5 分钟涨跌 >1% 下逐个距离档
    out["D"] = [dict(label=GAPN4[g], **ev(Y1[:, H[5], g, 4:].sum(axis=(1, 2)))) for g in range(8)]
    # E. 离上一分钟均价 >0.5% 且 近 5 分钟涨跌 ≤0.2% (E22 的「股价没动、订单挂远」): 按下单那一分钟的涨跌拆开
    Y0 = X[:, 0].sum(axis=(4, 5))
    far_q = Y0[:, H[5], 6:, 0]                                                            # 日 × 距离 (>0.5%) × 当分钟
    out["E"] = [dict(label="合计", share=1.0, **ev(far_q.sum(axis=(1, 2))))] + [
        dict(label=f"下单那一分钟涨跌 {CURN4[c]}", share=round(float(far_q[:, :, c].sum() / far_q.sum()), 3), **ev(far_q[:, :, c].sum(axis=1))) for c in range(4)]
    # F. 贴市 (下单所在分钟口径) × 下单那一分钟涨跌 >C  (C = 不限 / 0.2 / 0.5 / 1%), 不看之前 N 分钟
    out["F"] = [[ev(Y1[:, 0, gle(k), :, c:].sum(axis=(1, 2, 3))) for c in range(4)] for k in range(7)]
    # G. 合并口径: 贴市 ≤0.1% 且 (近 5 分钟涨跌 >1% 或 下单那一分钟涨跌 >0.5%)
    Z = Y1[:, H[5], :2]                                                                   # 日 × 距离 (≤0.1%) × 涨跌 × 当分钟
    g_or = Z.sum(axis=(1, 2, 3)) - Z[:, :, :4, :2].sum(axis=(1, 2, 3))
    out["G"] = [dict(label="贴市 ≤0.1% · 近 5 分钟涨跌 >1%", **ev(Z[:, :, 4:].sum(axis=(1, 2, 3)))),
                dict(label="贴市 ≤0.1% · 下单那一分钟涨跌 >0.5%", **ev(Z[:, :, :, 2:].sum(axis=(1, 2, 3)))),
                dict(label="贴市 ≤0.1% · 两者任一 (近 5 分钟 >1% 或 下单那一分钟 >0.5%)", **ev(g_or)),
                dict(label="贴市 ≤0.1% · 两者同时", **ev(Z[:, :, 4:, 2:].sum(axis=(1, 2, 3)))),
                dict(label="贴市 ≤0.1% · 近 5 分钟 >1% 但下单那一分钟 ≤0.5%", **ev(Z[:, :, 4:, :2].sum(axis=(1, 2, 3)))),
                dict(label="贴市 ≤0.1% · 下单那一分钟 >0.5% 但近 5 分钟 ≤1%", **ev(Z[:, :, :4, 2:].sum(axis=(1, 2, 3))))]
    # H. 离市 (下单所在分钟口径 >0.2%) × 近 5 分钟涨跌: 越过市价 (主动) / 挂在市价后面 (被动)
    W = X[:, 1, H[5], 4:].sum(axis=(3, 5))                                                # 日 × 距离 (>0.2%) × 涨跌 × 主动
    out["H"] = [dict(label=f"离市 >0.2% · 近 5 分钟涨跌 >{MCUT4[m]}", both=ev(W[:, :, m + 1:].sum(axis=(1, 2, 3))),
                     aggr=ev(W[:, :, m + 1:, 1].sum(axis=(1, 2))), pas=ev(W[:, :, m + 1:, 0].sum(axis=(1, 2)))) for m in (0, 1, 3)]
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    (ROOT / "logs/runs/timing_fine.json").write_text(json.dumps(clean(out), ensure_ascii=False, default=float, allow_nan=False))
    f = lambda e: f"{str(e['rho']):>6}/{str(e['slope_t']):>5}/{str(e['half']):>6}({e['half_pos']})/{int(e['daily']):>4}"   # noqa: E731
    rl = [f"≤{c}" for c in GCUT4] + ["不限"]
    for key, rows, title in (("A", rl, "贴市门槛 × 窗口 · 涨跌 >1%"), ("B", [f">{c}" for c in MCUT4[1:]], "涨跌门槛 × 窗口 · 贴市 ≤0.1%"),
                             ("C", [f">{c}" for c in MCUT4[1:]], "涨跌门槛 × 窗口 · 贴市 ≤0.2%")):
        print(f"\n== {key} {title}  [均/斜率t/半年(正/有效)/日均]"); print(" " * 8 + "".join(f"{str(N) + '分':>28}" for N in HOR4))
        for i, row in enumerate(out[key]):
            print(f"{rows[i]:>7} " + "".join(f"{f(e):>28}" for e in row))
    print("\n== D 近 5 分钟涨跌 >1% 下逐个距离档"); [print(f"  {e['label']:>10} {f(e)}") for e in out["D"]]
    print("\n== E 离上一分钟均价 >0.5% · 近 5 分钟 ≤0.2%: 按下单那一分钟涨跌拆"); [print(f"  {e['label']:>22} 占{e['share']} {f(e)}") for e in out["E"]]
    print("\n== F 贴市 × 下单那一分钟涨跌 >C"); print(" " * 8 + "".join(f"{c:>28}" for c in ("不限", ">0.2%", ">0.5%", ">1%")))
    for i, row in enumerate(out["F"]):
        print(f"{rl[i]:>7} " + "".join(f"{f(e):>28}" for e in row))
    print("\n== G 合并口径"); [print(f"  {e['label']} {f(e)} 档1–4逐年{e['yr14']}") for e in out["G"]]
    print("\n== H 离市 主动 / 被动")
    for e in out["H"]:
        print(" ", e["label"]); [print(f"    {k:>5} {f(e[k])}") for k in ("both", "aggr", "pas")]


def refcross() -> None:
    """E23 续: 抽样 (2022 起每 25 个交易日一天) 逐笔对照两种市价口径的距离档 → logs/runs/timing_refcross.json"""
    mem = T.hs300_members()
    days = sorted(p.stem for p in T.PAIR.glob("*.parquet") if p.stem >= "20220101" and (T.VWAP_1M / p.name).exists())[::25]
    recs = []
    for d in days:
        ts = pd.Timestamp(d)
        if ts not in mem.index:
            continue
        members = list(mem.columns[mem.loc[ts].values])
        t = pq.read_table(T.PAIR / f"{d}.parquet", columns=S.PAIR_COLS, filters=[("symbol", "in", members)])
        vt = pq.read_table(T.VWAP_1M / f"{d}.parquet", columns=["symbol", "end_ms", "amt_cum", "vol_cum"], filters=[("symbol", "in", members)])
        sd = pc.dictionary_encode(t.column("symbol").combine_chunks()); inv = np.asarray(sd.indices).astype("int64")
        grid, A, roll, pmin = minute_tables(sd.dictionary.to_pylist(), vt)
        ot = t.column("order_time_ms").to_numpy().astype("int64"); ct = t.column("cancel_time_ms").to_numpy().astype("int64")
        px = t.column("order_price").to_numpy().astype("float64") / 1e4; amt = px * t.column("order_quantity").to_numpy().astype("float64")
        dirn = t.column("direction").to_numpy().astype("int64")
        ex = np.asarray(t.column("exchange").to_pylist()); oty = np.asarray(t.column("order_type").to_pylist())
        ok = ((ct >= ot) & (np.abs(dirn) == 1) & (px > 0) & ~((ex == "SZ") & np.isin(oty, ["1", "U"])) & (amt >= 1e6) & (amt < 5e6)
              & (ot >= T930) & (ot < T1000) & (ct - ot <= 10_000))
        bi = np.searchsorted(grid, ot, side="right") - 1; ok &= bi >= 0
        ii, bb, pxo = inv[ok], bi[ok], px[ok]; nb = pmin.shape[1]
        p0, p1 = pmin[ii, bb], pmin[ii, np.minimum(bb + 1, nb - 1)]
        with np.errstate(invalid="ignore", divide="ignore"):
            recs.append(pd.DataFrame(dict(g0=np.abs(pxo - p0) / p0, g1=np.abs(pxo - p1) / p1, cur=np.abs(p1 / p0 - 1),
                                          m5=np.abs(p0 / pmin[ii, np.maximum(bb - 5, 0)] - 1))))
    R = pd.concat(recs).dropna()
    b0, b1 = np.digitize(R.g0, GAP3, right=True), np.digitize(R.g1, GAP3, right=True)
    ctab = pd.crosstab(b0, b1, normalize="index").reindex(index=range(6), columns=range(6), fill_value=0)
    q = R[(R.g0 > 0.005) & (R.m5 <= 0.002)]
    out = dict(n_days=len(days), n_orders=len(R), gapn=GAPN, cross=ctab.round(3).values.tolist(),
               quiet_far=dict(n=len(q), near1_le01=round(float((q.g1 <= 0.001).mean()), 3), near1_le02=round(float((q.g1 <= 0.002).mean()), 3),
                              cur_gt05=round(float((q.cur > 0.005).mean()), 3), cur_med_pct=round(float(q.cur.median() * 100), 2)))
    (ROOT / "logs/runs/timing_refcross.json").write_text(json.dumps(out, ensure_ascii=False))
    print(json.dumps(out, ensure_ascii=False))


def cache4() -> None:
    """E24: 面板 4 的「下单所在分钟口径」切片入 cache panyue_timing_hs300_market_daily (正式择时贴市信号的分子来源)。
    列 h{窗口}_g{距离档}_m{涨跌档}: 窗口 3 / 5 分钟 × 距离 8 档 (GAP4) × 近 N 分钟涨跌 8 档 (MOVE4), 值 = 撤单笔数 (买卖、追价逆向、越价与否、当分钟涨跌全部合计)。"""
    from quant_core.data.adapter import CacheWriter
    files = sorted(PARTS4.glob("*.npy"))
    X = np.stack([np.load(f) for f in files]).astype("float64")[:, 1].sum(axis=(4, 5, 6))   # 日 × 窗口 × 距离 × 涨跌
    cols = {}
    for N in (3, 5):
        h = HOR4.index(N)
        for g in range(8):
            for m in range(8):
                cols[f"h{N}_g{g}_m{m}"] = X[:, h, g, m]
    P = pd.DataFrame(cols, index=pd.to_datetime([f.stem for f in files])).rename_axis("date")
    root = ROOT / ".data/cache/panyue_timing_hs300_market_daily"
    w = CacheWriter("panyue", "timing", "hs300_market_daily", root=root)
    w.write_indicator("panel", P)
    w.write_meta(version="v1", extra={"说明": "沪深300 成分股日汇总 · 100–500 万 · 9:30–10:00 下单 · 存活 ≤10 秒 · 剔除占位价 的撤单笔数, 按 委托价离下单所在分钟均价 × 近 N 分钟涨跌 分档 (SPEC E23/E24)",
                                      "距离档": "≤0.05/0.1/0.15/0.2/0.3/0.5/1/>1% (右闭)", "涨跌档": "|涨跌| ≤0.2/0.5/0.75/1/1.25/1.5/2/>2% (右闭)",
                                      "上游": "撤单对 cn_eq_stock_l2_unknow_cancel_pair + 米筐分钟线 cn_eq_stock_vwap_1m (面板 timing_explain.py panel4)"})
    print(f"cache {P.shape} → {root}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd"); ap.add_argument("--shard", default="0/1"); a = ap.parse_args()
    {"panel": lambda: panel(a.shard), "panel2": lambda: panel2(a.shard), "analyze": analyze, "analyze2": analyze2, "panel3": lambda: panel3(a.shard), "analyze3": analyze3, "review3": review3, "panel4": lambda: panel4(a.shard), "analyze4": analyze4, "refcross": refcross, "cache4": cache4}[a.cmd]()

"""沪深300 撤单择时 · 正式信号 (SPEC §6.4 / E30, 2026-10-15): 两个市价信号, 不除分母, 规则 4 档 + 刷新式持有 5 日。

信号 (每个交易日, 取沪深300 当日成分股): 委托金额 100–500 万 · 9:30–10:00 下单 · 存活 ≤10 秒 · 剔除占位价委托 (深市市价 / 本方最优, 委托价 ≤0) 中,
  委托价离「下单所在分钟的成交均价」≤0.1% 且 下单前近 5 分钟 (near01_mv5) / 近 3 分钟 (near01_mv3) 股价涨跌幅绝对值 >1% 的撤单笔数, 买卖合计;
  分钟价 = 分钟线累计成交额增量 ÷ 累计成交量增量 (无成交沿用上一分钟), 涨跌只用已收盘分钟线, 开盘后不足 N 根用第一根 (含集合竞价)。
  信号 = 分子 5 日均, **不除分母** (E28 / E29; 用户 2026-10-15 裁定)。--denom turnover = 2026-10-15 之前的口径: 分子 5 日均 ÷ 成分股成交额 (亿元) 5 日均。
历史信号 (LEGACY_SIGNALS, 仍计算、可复现, 不再正式使用): rollvwap (E20, 2026-10-13 – 10-14 正式) |委托价 − 滚动 15 分钟 VWAP| > 0.5%;
  滚动 VWAP = 下单时刻之前已收盘的最后 15 根交易分钟线的成交额 ÷ 成交量 (午休不计, 开盘后不足 15 根用开盘以来)。用户 2026-10-15 裁定去掉 VWAP 约束。
规则 (SPEC E24, 2026-10-14 用户改): 信号相对过去 120 日的分位 → 4 档 → 某档 T 日触发 → T+1 收盘买入沪深300, 持有到该档最后一次触发 + 1 + N 日的收盘
  (持有期内同档再触发即刷新), N = 5 (1 / 5 / 10 消融选定); 各档按持有日评价单调性。旧的「5 档 · 静止持有 5 根」保留为 run(rule="static", k=5)。
  样本起点 2021-09-01 (上交所逐笔委托 2021-07-23 才开始, 之前沪市撤单不可观测)。
替换前的信号 (累计 VWAP 版, E15 第十二轮): 大单 ≥100 万 · 早午开盘各 30 分 · ≤10 秒 · |委托价 − 开盘以来累计 VWAP| ≥4%;
  保留为 inputs_legacy_from_cache(), 供 E19 / E20 脚本作对照。

输入: 默认读 cache —— 分子: 贴市信号读 panyue_timing_hs300_market_daily, rollvwap 读 panyue_timing_hs300_scan_daily/agg_o (实验 E20 面板);
      分母 (--denom turnover 时) = panyue_timing_hs300_vx_cancel_daily 的 act_trade_amount。
      inputs_from_cache / inputs_from_raw 的 denom 参数函数默认仍为 "turnover" (旧口径, 供 E15–E29 历史脚本原样复现), 正式入口 (命令行) 显式用 DENOM。
      --from-raw 从撤单对 / 分钟 VWAP / 逐日委托统计直接重算 (只在内存, 不写 cache);
      --check-days N 抽 N 个交易日从原始数据重算, 与 cache 逐日比对。
输出: logs/runs/timing_final_{信号}.csv (各档) · timing_final_{信号}.json (各档 / 逐年 / 累计净值 / 顶档持有策略 / 逐日信号、分位、分档)。

用法 (项目根目录): .venv/bin/python3 factor/panyue/l2_cancel_rhythm/exploration/timing/timing.py [--signal all|near01_mv5|near01_mv3|rollvwap] [--denom none|turnover] [--hold 5] [--from-raw | --check-days 20]
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))
from quant_core.data.matrix import MatrixAdapter                                        # noqa: E402
from data.pipeline.sources.ugreen.l2_cancel_pair.vwdir import _roll_vwap_lookup         # noqa: E402

START, SMOOTH, WIN, K, N_HOLD, RULE = "2021-09-01", 5, 120, 4, 5, "refresh"         # SPEC E24: 4 档 + 刷新式持有 5 日 (N = 1 / 5 / 10 消融选 5)
MIN_DAYS_YEAR, MIN_DAYS_HALF = 10, 5                                                   # 刷新规则下逐年 / 半年段单调性: 每档持有日下限
VOL_LO, VOL_HI, MAX_SURV_MS, MIN_DIST = 1e6, 5e6, 10_000, 0.005                      # 100–500 万 · ≤10 秒 · 离滚动 VWAP >0.5%
NEAR_GAP, NEAR_MOVE = 0.001, 0.01                                                      # 贴市信号: 委托价离下单所在分钟均价 ≤0.1% · 近 N 分钟涨跌 >1%
SIGNALS = {"near01_mv5": "贴市 ≤0.1% · 近 5 分钟涨跌 >1%",                            # 正式 (SPEC E30: 只保留市价约束)
           "near01_mv3": "贴市 ≤0.1% · 近 3 分钟涨跌 >1%"}
LEGACY_SIGNALS = {"rollvwap": "离滚动 15 分钟 VWAP >0.5%"}                              # E20–E29 的正式信号之一, 保留供复现
ALL_SIGNALS = {**LEGACY_SIGNALS, **SIGNALS}
DENOM = "none"                                                                         # SPEC E30: 不除分母; "turnover" = 成分股全天成交额 (2026-10-15 之前)
DENOMS = {"none": "不除 (只看撤单笔数)", "turnover": "成分股全天成交额"}
MOVE_N = {"near01_mv5": 5, "near01_mv3": 3}
H = lambda h, m=0: (h * 3600 + m * 60) * 1000                                           # noqa: E731
OPEN_WINDOWS = [(H(9, 30), H(10))]
DERIVED = ROOT / ".data/raw/derived"
PAIR, VWAP_1M, ORDER_DAILY = (DERIVED / f"cn_eq_stock_{x}" for x in ("l2_unknow_cancel_pair", "vwap_1m", "l2_unknow_order_daily"))
CACHE = ROOT / ".data/cache"
OUT = ROOT / "logs/runs"


# 信号域 (SPEC E27 / E29): 名称 + 交易指数代码 + 成分表 (米筐; 中证800 = 沪深300 ∪ 中证500, 米筐无 000906 成分表; 全市场 = 当日在市 A 股, 不含北交所, 交易中证全指)
_MEM = "ricequant_cn_eq_stock_universe_1d_index_{}_xshg_member".format
INDEXES = {"hs300": ("沪深300", "000300.XSHG", (_MEM("000300"),)), "csi500": ("中证500", "000905.XSHG", (_MEM("000905"),)),
           "csi800": ("中证800", "000906.XSHG", (_MEM("000300"), _MEM("000905"))), "csi1000": ("中证1000", "000852.XSHG", (_MEM("000852"),)),
           "all": ("全市场", "000985.XSHG", ("ricequant_cn_eq_stock_universe_1d_all_market_member",))}


# ───────────────────────── 输入: 分子 / 分母日序列 ─────────────────────────
def index_members(key: str = "hs300") -> pd.DataFrame:
    A, out = MatrixAdapter(), None
    for name in INDEXES[key][2]:
        m = A.get_matrix(name, warn_stale=False)
        if m.index.nlevels > 1:
            m = m.groupby(level=-1).last()
        m = m.fillna(0) > 0
        m.columns = [c.replace(".XSHE", ".SZ").replace(".XSHG", ".SH") for c in m.columns]
        m.index = pd.to_datetime(m.index)
        out = m if out is None else (out.reindex(index=out.index.union(m.index), columns=out.columns.union(m.columns), fill_value=False)
                                     | m.reindex(index=out.index.union(m.index), columns=out.columns.union(m.columns), fill_value=False))
    return out


def hs300_members() -> pd.DataFrame:
    return index_members("hs300")


def _minute_prices(uniq: list[str], vt) -> tuple[np.ndarray, np.ndarray]:
    """成分股 × 分钟网格 (当日 bar 收盘时刻并集) 上的分钟成交均价 = 累计成交额增量 ÷ 累计成交量增量; 无成交的分钟沿用上一分钟价。"""
    vs = np.asarray(vt.column("symbol").to_pylist()); ve = vt.column("end_ms").to_numpy().astype("int64")
    grid = np.unique(ve); pos = {c: i for i, c in enumerate(uniq)}
    si = np.fromiter((pos.get(c, -1) for c in vs), dtype="int64", count=len(vs)); keep = si >= 0
    gi = np.searchsorted(grid, ve[keep]); cum = {}
    for col in ("amt_cum", "vol_cum"):
        x = np.full((len(uniq), len(grid)), np.nan); x[si[keep], gi] = vt.column(col).to_numpy().astype("float64")[keep]
        idx = np.where(~np.isnan(x), np.arange(x.shape[1])[None, :], 0); np.maximum.accumulate(idx, axis=1, out=idx)
        cum[col] = np.nan_to_num(x[np.arange(x.shape[0])[:, None], idx], nan=0.0)
    lag = lambda a: np.concatenate([np.zeros((a.shape[0], 1)), a[:, :-1]], axis=1)      # noqa: E731
    with np.errstate(invalid="ignore", divide="ignore"):
        dv = cum["vol_cum"] - lag(cum["vol_cum"]); pmin = np.where(dv > 0, (cum["amt_cum"] - lag(cum["amt_cum"])) / dv, np.nan)
    idx = np.where(~np.isnan(pmin), np.arange(pmin.shape[1])[None, :], 0); np.maximum.accumulate(idx, axis=1, out=idx)
    return grid, pmin[np.arange(pmin.shape[0])[:, None], idx]


def raw_day_sym(d: str, members: list[str]) -> pd.DataFrame:
    """从原始数据算一天, 逐标的: 三个信号的分子 (撤单笔数) 与分母 (当日成交额, 亿元); 行 = members (无撤单的为 0, 无成交记录的分母为 NaN)。
    读取时先按下单时段过滤, 人群条件筛完再查滚动 VWAP / 分钟价 —— 逐行查找与其他行无关, 分钟网格全市场统一 (240 根), 结果与逐行全量算一致 (SPEC E27)。"""
    lo, hi = min(w[0] for w in OPEN_WINDOWS), max(w[1] for w in OPEN_WINDOWS)
    t = pq.read_table(PAIR / f"{d}.parquet", filters=[("symbol", "in", members), ("order_time_ms", ">=", lo), ("order_time_ms", "<", hi)],
                      columns=["symbol", "exchange", "order_type", "direction", "order_time_ms", "cancel_time_ms", "order_price", "order_quantity"])
    vt = pq.read_table(VWAP_1M / f"{d}.parquet", columns=["symbol", "end_ms", "amt_cum", "vol_cum"], filters=[("symbol", "in", members)])
    ot = t.column("order_time_ms").to_numpy().astype("int64")
    ct = t.column("cancel_time_ms").to_numpy().astype("int64")
    px = t.column("order_price").to_numpy().astype("float64") / 1e4
    amt = px * t.column("order_quantity").to_numpy().astype("float64")
    dirn = t.column("direction").to_numpy().astype("int64")
    placeholder = (pc.equal(t.column("exchange"), "SZ").to_numpy(zero_copy_only=False)
                   & pc.is_in(t.column("order_type"), value_set=pa.array(["1", "U"])).to_numpy(zero_copy_only=False))
    in_open = np.zeros(len(ot), bool)
    for w_lo, w_hi in OPEN_WINDOWS:
        in_open |= (ot >= w_lo) & (ot < w_hi)
    base = ((ct >= ot) & (np.abs(dirn) == 1) & (px > 0) & ~placeholder & (amt >= VOL_LO) & (amt < VOL_HI) & (ct - ot <= MAX_SURV_MS) & in_open)
    uniq = list(members)                                                                 # 标的轴 = members, 人群子集上查价格
    sel = np.flatnonzero(base)
    pos = {c: i for i, c in enumerate(uniq)}
    inv = np.fromiter((pos[c] for c in t.column("symbol").take(pa.array(sel)).to_pylist()), dtype="int64", count=len(sel))
    ot, px = ot[sel], px[sel]
    cnt = lambda m: np.bincount(inv[m], minlength=len(uniq)).astype("float64")         # noqa: E731
    out = {}
    vwap = _roll_vwap_lookup(uniq, inv, ot, vt)
    with np.errstate(invalid="ignore", divide="ignore"):
        dist = np.abs((px - vwap) / vwap)
    out["rollvwap"] = cnt(np.isfinite(dist) & (dist > MIN_DIST))
    grid, pmin = _minute_prices(uniq, vt)                                               # 贴市信号: 下单所在分钟均价 / 近 N 分钟涨跌 (只用已收盘分钟线)
    bb = np.searchsorted(grid, ot, side="right") - 1                                     # 下单时刻已收盘的最后一根; 9:31 之前下的单没有
    ok = bb >= 0
    bbc = np.clip(bb, 0, None)
    with np.errstate(invalid="ignore", divide="ignore"):
        p_cur = pmin[inv, np.minimum(bbc + 1, pmin.shape[1] - 1)]
        gap = np.abs(px - p_cur) / p_cur
        for sig, n in MOVE_N.items():
            mv = pmin[inv, bbc] / pmin[inv, np.maximum(bbc - n, 0)] - 1                  # 开盘后不足 N 根用第一根 (含集合竞价)
            out[sig] = cnt(ok & np.isfinite(gap) & (gap <= NEAR_GAP) & np.isfinite(mv) & (np.abs(mv) > NEAR_MOVE))
    res = pd.DataFrame(out, index=pd.Index(uniq, name="symbol"))
    od = ORDER_DAILY / f"{d}.parquet"
    if od.exists():
        o = pq.read_table(od, columns=["symbol", "trade_amount"], filters=[("symbol", "in", members)]).to_pandas()
        res["den"] = o.groupby("symbol").trade_amount.sum().reindex(res.index) / 1e8
    else:
        res["den"] = np.nan
    return res


def raw_day(d: str, members: list[str]) -> dict[str, float]:
    """从原始数据算一天: 三个信号的分子 (撤单笔数) 与分母 (成分股成交额, 亿元)。"""
    r = raw_day_sym(d, members)
    out = {k: float(r[k].sum()) for k in ALL_SIGNALS}
    out["den"] = float(r["den"].sum()) if r["den"].notna().any() else np.nan
    return out


def raw_panel(days: list[str] | None = None) -> pd.DataFrame:
    mem = hs300_members()
    if days is None:
        days = sorted(p.stem for p in PAIR.glob("*.parquet") if (VWAP_1M / p.name).exists())
    rows, t0 = {}, time.time()
    for k, d in enumerate(days, 1):
        ts = pd.Timestamp(d)
        if ts not in mem.index or not mem.loc[ts].any():
            continue
        rows[ts] = raw_day(d, list(mem.columns[mem.loc[ts].values]))
        if k % 100 == 0:
            print(f"  {k}/{len(days)} {time.time() - t0:.0f}s", flush=True)
    return pd.DataFrame.from_dict(rows, orient="index").rename_axis("date")                 # 列 = 三个信号的分子 + den


def _with_denom(num: pd.Series, den: pd.Series, denom: str) -> pd.DataFrame:
    if denom not in DENOMS:
        raise ValueError(f"denom 只能是 {list(DENOMS)}")
    return pd.DataFrame({"num": num, "den": den if denom == "turnover" else 1.0}).rename_axis("date")


def inputs_from_raw(days: list[str] | None = None, signal: str = "rollvwap", denom: str = "turnover") -> pd.DataFrame:
    R = raw_panel(days)
    return _with_denom(R[signal], R["den"], denom)


def _den_from_cache(idx) -> pd.Series:
    P = pd.read_parquet(CACHE / "panyue_timing_hs300_vx_cancel_daily/panel.parquet")
    P.index = pd.to_datetime(P.index)
    return P["act_trade_amount"].reindex(idx) / 1e8


def inputs_from_cache(signal: str = "rollvwap", denom: str = "turnover") -> pd.DataFrame:
    """near01_mv5 / near01_mv3: 读 E24 cache panyue_timing_hs300_market_daily 的 距离档 0–1 (≤0.1%) × 涨跌档 4–7 (>1%);
    rollvwap (历史): 读 E20 面板 agg_o 的 体量 100–200 万 + 200–500 万 · 9:30–10:00 · 存活 <100ms…3–10 秒 · 距离 >0.5% 全部档 · 买卖。
    denom: "turnover" = 成分股全天成交额 (函数默认, 旧口径); "none" = 不除 (正式, 见 DENOM)。"""
    if signal in MOVE_N:
        P = pd.read_parquet(CACHE / "panyue_timing_hs300_market_daily/panel.parquet")
        P.index = pd.to_datetime(P.index)
        num = sum(P[f"h{MOVE_N[signal]}_g{g}_m{m}"] for g in (0, 1) for m in range(4, 8))
        return _with_denom(num, _den_from_cache(P.index), denom)
    A = pd.read_parquet(CACHE / "panyue_timing_hs300_scan_daily/agg_o.parquet")
    A.index = pd.to_datetime(A.index)
    X = A.to_numpy("float64").reshape((len(A), 6, 10, 7, 9, 2))                          # 体量 × 时段 × 存活 × 距离 × 方向 (timing_scan.SHAPE)
    num = pd.Series(X[:, 3:5, 1, 0:4, 2:8, :].sum(axis=(1, 2, 3, 4)), index=A.index)
    return _with_denom(num, _den_from_cache(A.index), denom)


def inputs_legacy_from_cache() -> pd.DataFrame:
    """替换前的信号 (累计 VWAP 版, E15 第十二轮): 100–500 万 + ≥500 万 · 早午开盘 · ≤10 秒 · 离累计 VWAP ≥4%; 分母同上。"""
    V = pd.read_parquet(CACHE / "panyue_timing_hs300_vol_daily/panel.parquet")
    V.index = pd.to_datetime(V.index)
    return pd.DataFrame({"num": V["v3_s0_d0_t0_c"] + V["v4_s0_d0_t0_c"], "den": _den_from_cache(V.index)}).rename_axis("date")


# ───────────────────────── 信号与择时规则 ─────────────────────────
def index_close(idx: pd.DatetimeIndex, code: str = "000300.XSHG") -> pd.Series:
    px = MatrixAdapter().get_matrix("ricequant_cn_eq_index_quote_1d_close", columns=[code], warn_stale=False)
    if px.index.nlevels > 1:
        px = px.groupby(level=-1).last()
    px = px[code].astype(float)
    px.index = pd.to_datetime(px.index)
    px = px.dropna()
    return px.reindex(px.index.union(idx)).ffill()


def hs300_close(idx: pd.DatetimeIndex) -> pd.Series:
    return index_close(idx, "000300.XSHG")


def signal_bins(inp: pd.DataFrame, k: int, win: int) -> tuple[pd.DatetimeIndex, pd.Series, pd.Series, pd.Series]:
    """分子分母各自 SMOOTH 日均后相除 → 当日值在过去 win 日里的分位 → × k 向下取整得档 0 … k−1。"""
    ma = lambda x: x.rolling(SMOOTH, min_periods=max(2, SMOOTH // 2)).mean()           # noqa: E731
    idx = inp.loc[START:].index
    sig = (ma(inp.num) / ma(inp.den.replace(0, np.nan))).reindex(idx)
    q = sig.rolling(win, min_periods=60).apply(lambda x: (x[:-1] < x[-1]).mean(), raw=True)   # 当日值在过去 win 日里的分位
    return idx, sig, q, np.floor(q * k).clip(upper=k - 1)


def run(inp: pd.DataFrame, k: int | None = None, n_hold: int | None = None, rule: str | None = None, win: int | None = None,
        close=None) -> dict:
    """标准择时检验。rule="refresh" (现行, SPEC E24): 某档触发 → T+1 收盘买入, 持有到该档最后一次触发 + 1 + n_hold 的收盘 (持有期内再触发即刷新);
    rule="static" (E15–E23): 触发后静止持有 n_hold 根, 持有期内同档不再触发。各档单独评价。
    close: 交易指数收盘价函数 idx → Series (默认沪深300; SPEC E27 换域时传 lambda idx: index_close(idx, 指数代码))。"""
    k, n_hold, rule, win = (K if k is None else k), (N_HOLD if n_hold is None else n_hold), (RULE if rule is None else rule), (WIN if win is None else win)
    idx, sig, q, b = signal_bins(inp, k, win)
    out = (_run_refresh if rule == "refresh" else _run_static)(b, q, idx, k, n_hold, close or hs300_close)
    fmt = lambda s, n: [None if not np.isfinite(v) else round(float(v), n) for v in s.values]   # noqa: E731
    out["spec"] = {"start": START, "smooth": SMOOTH, "win": win, "K": k, "hold": n_hold, "rule": rule}
    out["series"] = {"dates": [d.strftime("%Y-%m-%d") for d in idx], "num": fmt(inp.num.reindex(idx), 1),
                     "den": fmt(inp.den.reindex(idx), 2), "signal": fmt(sig, 5), "quantile": fmt(q, 3),
                     "bin": [None if not np.isfinite(v) else int(v) for v in b.values]}
    return out


def _slope_t(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 3 or np.unique(x).size < 2:
        return np.nan
    c = np.polyfit(x, y, 1); res = y - np.polyval(c, x)
    return float(c[0] / np.sqrt(res.var(ddof=2) / ((x - x.mean()) ** 2).sum()))


def _rho(means: pd.Series, k: int) -> float | None:
    return None if len(means) < k else round(float(spearmanr(means.index, means.values).correlation), 2)


def _max_dd(nav: np.ndarray) -> float:
    return float((nav / np.maximum.accumulate(nav) - 1).min()) if len(nav) else np.nan


def _run_refresh(b: pd.Series, q: pd.Series, idx: pd.DatetimeIndex, k: int, n_hold: int, close) -> dict:
    """刷新式持有: 第 d 日 (收益 = d−1 收盘 → d 收盘) 计入档 j ⇔ 档 j 在 d−n_hold−1 … d−2 日至少触发过一次。"""
    px = close(idx)
    pos0 = {d: i for i, d in enumerate(px.index)}
    px = px.iloc[: min(len(px), pos0[idx[-1]] + 2 + n_hold)]                               # 截到最后一个信号日之后的最长持有期, 基准与各档同一区间
    pos = {d: i for i, d in enumerate(px.index)}
    r = px.pct_change().to_numpy()
    held = np.zeros((k, len(px)), bool)
    for d, v in b.dropna().items():
        i = pos[d]
        held[int(v), i + 2: i + 2 + n_hold] = True
    first = pos[q.first_valid_index()]
    dates = px.index
    years = {}
    rows, pool_x, pool_y, nav, seg_all = [], [], [], {}, 0
    for j in range(k):
        h = held[j].copy(); h[:first + 1] = False
        rr = r[h]
        seg = int(np.sum(h[1:] & ~h[:-1]) + h[0])
        seg_all += seg
        ann = (np.prod(1 + rr) ** (244 / len(rr)) - 1) * 100 if len(rr) else np.nan
        rows.append({"档": j, "持有天数": int(h.sum()), "持有段数": seg, "日均%": round(float(rr.mean() * 100), 4) if len(rr) else None,
                     "日胜率": round(float((rr > 0).mean()), 3) if len(rr) else None, "年化%": round(float(ann), 2) if len(rr) else None})
        pool_x.append(np.full(len(rr), j, float)); pool_y.append(rr)
        cur = np.cumprod(np.where(h, 1 + np.nan_to_num(r), 1.0))[first:]
        nav[f"档{j}"] = [[d.strftime("%Y-%m-%d"), round(float(v), 4)] for d, v in zip(dates[first:], cur)]
    bench = px.iloc[first:] / px.iloc[first]
    nav["无条件持有"] = [[d.strftime("%Y-%m-%d"), round(float(v), 4)] for d, v in bench.items()]
    D = pd.DataFrame({"r": np.tile(r, k), "bin": np.repeat(np.arange(k), len(r)), "held": held.ravel(), "date": np.tile(dates, k)})
    D = D[D.held & (np.tile(np.arange(len(r)), k) > first)]
    for y, g in D.groupby(D.date.dt.year):
        m, n = g.groupby("bin").r.mean(), g.groupby("bin").size()
        ok = len(m) == k and (n >= MIN_DAYS_YEAR).all()
        years[str(y)] = {"rho": _rho(m, k) if ok else None, "mean_pct": [round(float(v), 4) for v in m.reindex(range(k)) * 100],
                         "n": n.reindex(range(k), fill_value=0).tolist()}
    hh = D[(D.date >= "2022-01-01") & (D.date < "2026-01-01")]
    halves = []
    for _, g in hh.groupby(hh.date.dt.year.astype(str) + np.where(hh.date.dt.month <= 6, "H1", "H2")):
        m, n = g.groupby("bin").r.mean(), g.groupby("bin").size()
        if len(m) == k and (n >= MIN_DAYS_HALF).all():
            halves.append(float(spearmanr(m.index, m.values).correlation))
    ys = [v["rho"] for y, v in years.items() if y in ("2022", "2023", "2024", "2025") and v["rho"] is not None]
    top, bot = D[D.bin == k - 1].r, D[D.bin == 0].r
    se = np.sqrt(top.var(ddof=1) / len(top) + bot.var(ddof=1) / len(bot))
    m_all, n_all = D.groupby("bin").r.mean(), D.groupby("bin").size()
    # 顶档持有策略: 只在最高档持有期内做多沪深300, 进出各按单边千 1.5 (P13)
    ht = held[k - 1].copy(); ht[:first + 1] = False
    rt = np.where(ht, np.nan_to_num(r), 0.0)
    entry = ht & ~np.concatenate([[False], ht[:-1]]); exit_ = ~ht & np.concatenate([[False], ht[:-1]])
    cost = (entry | exit_).astype(float) * 0.0015                                        # 买入日 (持有首日的前一收盘) 与卖出 (持有末日收盘) 各一次; 按持有首日 / 次日记账
    nav_g = np.cumprod(1 + rt)[first:]; nav_n = np.cumprod((1 + rt) * (1 - cost))[first:]
    nd = len(nav_g)
    ann = lambda v: float(v[-1] ** (244 / nd) - 1) * 100 if nd else np.nan             # noqa: E731
    return {"bins": rows, "years": years, "nav": nav,
            "summary": {"full_rho": _rho(m_all, k) if (n_all >= MIN_DAYS_YEAR).all() and len(m_all) == k else None,
                        "yearly_rho_mean_2022_2025": round(float(np.mean(ys)), 3) if ys else None, "yearly_pos": f"{sum(v > 0 for v in ys)}/{len(ys)}",
                        "spread_pct": round(float(top.mean() - bot.mean()) * 100, 4), "spread_t": round(float((top.mean() - bot.mean()) / se), 2),
                        "n_trades": seg_all, "slope_t": round(_slope_t(np.concatenate(pool_x), np.concatenate(pool_y)), 2) if pool_x else None,
                        "half_rho_mean": round(float(np.mean(halves)), 3) if halves else None, "half_pos": f"{sum(v > 0 for v in halves)}/{len(halves)}",
                        "top_exposure": round(float(ht[first:].mean()), 3), "top_ann": round(ann(nav_g), 2), "top_ann_net": round(ann(nav_n), 2),
                        "top_mdd": round(_max_dd(nav_g) * 100, 2), "top_mdd_net": round(_max_dd(nav_n) * 100, 2),
                        "top_segments": int(entry[first:].sum()), "bench_ann": round(ann(bench.to_numpy()), 2), "bench_mdd": round(_max_dd(bench.to_numpy()) * 100, 2)},
            "top_net": [[d.strftime("%Y-%m-%d"), round(float(v), 4)] for d, v in zip(dates[first:], nav_n)]}


def _run_static(b: pd.Series, q: pd.Series, idx: pd.DatetimeIndex, k: int, n_hold: int, close) -> dict:
    """E15–E23 的静止持有: 触发 → T+1 收盘买入、持有 n_hold 根; 持有期内同档不再触发 (只用于复现历史数字)。"""
    px = close(idx)
    pos = {d: i for i, d in enumerate(px.index)}

    def hold_ret(i):                                                                     # T+1 收盘买入, 持有 n_hold 根
        return np.nan if i + 1 + n_hold >= len(px) else float(px.iloc[i + 1 + n_hold] / px.iloc[i + 1] - 1)

    rec = []
    for j in range(k):
        last = None
        for d in b.index[b == j]:
            i = pos[d]
            if last is not None and i <= last + n_hold:                                 # 静止: 持有期内同档不再触发
                continue
            rr = hold_ret(i)
            if np.isfinite(rr):
                rec.append((j, d, px.index[i + 1 + n_hold], rr))
                last = i
    tr = pd.DataFrame(rec, columns=["bin", "date", "exit", "r"])

    def rho(g):                                                                          # 每档 ≥3 笔才评
        m, n = g.groupby("bin").r.mean(), g.groupby("bin").size()
        return None if len(m) < k or (n < 3).any() else round(float(spearmanr(m.index, m.values).correlation), 2)

    ann = lambda x: ((1 + x).prod() ** (244 / max(len(x) * n_hold, 1)) - 1) * 100 if len(x) else np.nan   # noqa: E731
    bins = pd.DataFrame({"样本": tr.groupby("bin").size(), "均值%": tr.groupby("bin").r.mean() * 100,
                         "胜率": tr.groupby("bin").r.apply(lambda x: (x > 0).mean()),
                         "年化%": tr.groupby("bin").r.apply(ann)}).rename_axis("档").round(3)
    years = {str(y): {"rho": rho(g), "mean_pct": [round(float(v), 3) for v in g.groupby("bin").r.mean().reindex(range(k)) * 100],
                      "n": g.groupby("bin").size().reindex(range(k), fill_value=0).tolist()}
             for y, g in tr.groupby(tr.date.dt.year)}
    top, bot = tr[tr.bin == k - 1].r, tr[tr.bin == 0].r
    se = np.sqrt(top.var(ddof=1) / len(top) + bot.var(ddof=1) / len(bot))
    ys = [v["rho"] for y, v in years.items() if y in ("2022", "2023", "2024", "2025") and v["rho"] is not None]
    hh = tr[(tr.date >= "2022-01-01") & (tr.date < "2026-01-01")]
    halves = []
    for _, g in hh.groupby(hh.date.dt.year.astype(str) + np.where(hh.date.dt.month <= 6, "H1", "H2")):
        m, n = g.groupby("bin").r.mean(), g.groupby("bin").size()
        if len(m) == k and (n >= 2).all():
            halves.append(float(spearmanr(m.index, m.values).correlation))
    nav = {f"档{j}": [[e.strftime("%Y-%m-%d"), round(float(v), 4)] for e, v in
                      zip(tr[tr.bin == j].sort_values("exit").exit, (1 + tr[tr.bin == j].sort_values("exit").r).cumprod())]
           for j in range(k)}
    ref, i, i_end = [], pos[q.first_valid_index()], pos[idx[-1]]                          # 对照: 无条件每 n_hold+1 根持有一次
    while i + 1 + n_hold <= i_end:
        rr = hold_ret(i)
        if np.isfinite(rr):
            ref.append((px.index[i + 1 + n_hold], rr))
        i += n_hold + 1
    rdf = pd.DataFrame(ref, columns=["exit", "r"])
    nav["无条件持有"] = [[e.strftime("%Y-%m-%d"), round(float(v), 4)] for e, v in zip(rdf.exit, (1 + rdf.r).cumprod())]
    return {"bins": bins.reset_index().to_dict("records"), "years": years, "nav": nav,
            "summary": {"full_rho": rho(tr), "yearly_rho_mean_2022_2025": round(float(np.mean(ys)), 3) if ys else None,
                        "yearly_pos": f"{sum(v > 0 for v in ys)}/{len(ys)}", "spread_pct": round(float(top.mean() - bot.mean()) * 100, 2),
                        "spread_t": round(float((top.mean() - bot.mean()) / se), 2), "n_trades": len(tr),
                        "slope_t": round(_slope_t(tr.bin.to_numpy("float64"), tr.r.to_numpy("float64")), 2),
                        "half_rho_mean": round(float(np.mean(halves)), 3) if halves else None,
                        "half_pos": f"{sum(v > 0 for v in halves)}/{len(halves)}"}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--signal", default="all", choices=["all", *ALL_SIGNALS], help="信号 (默认 all = 两个正式市价信号; rollvwap 为历史信号)")
    ap.add_argument("--denom", default=DENOM, choices=list(DENOMS), help=f"分母 (默认 {DENOM} = 不除; turnover = 2026-10-15 之前的成分股成交额)")
    ap.add_argument("--hold", type=int, default=None, help=f"持有天数 N (默认 {N_HOLD})")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--from-raw", action="store_true", help="从原始数据重算分子分母 (不读 cache)")
    g.add_argument("--check-days", type=int, metavar="N", help="抽 N 天从原始数据重算, 与 cache 比对后退出")
    a = ap.parse_args()
    sigs = list(SIGNALS) if a.signal == "all" else [a.signal]
    if a.check_days:
        ref = inputs_from_cache(sigs[0], denom="turnover")                                # 核对分子与成交额两者, 与 --denom 无关
        days = ref.index[np.linspace(0, len(ref) - 1, a.check_days).astype(int)].strftime("%Y%m%d").tolist()
        R = raw_panel(days); ok_all = True
        for sg in sigs:
            c = inputs_from_cache(sg, denom="turnover").reindex(R.index)
            ok = np.isclose(c.num, R[sg]) & np.isclose(c.den, R["den"], rtol=1e-12, equal_nan=True)
            ok_all &= bool(ok.all())
            print(f"{sg} ({ALL_SIGNALS[sg]}): {int(ok.sum())}/{len(ok)} 天一致" + ("" if ok.all() else "\\n" + c.join(R[[sg, "den"]], rsuffix="_raw")[~ok].to_string()))
        sys.exit(0 if ok_all else 1)
    OUT.mkdir(parents=True, exist_ok=True)
    R = raw_panel() if a.from_raw else None
    for sg in sigs:
        inp = _with_denom(R[sg], R["den"], a.denom) if R is not None else inputs_from_cache(sg, denom=a.denom)
        res = run(inp, n_hold=a.hold)
        res["signal"] = {"key": sg, "name": ALL_SIGNALS[sg], "denom": a.denom}
        pd.DataFrame(res["bins"]).to_csv(OUT / f"timing_final_{sg}.csv", index=False)
        json.dump(res, open(OUT / f"timing_final_{sg}.json", "w"), ensure_ascii=False)
        s = res["summary"]
        print(f"\n== {ALL_SIGNALS[sg]} · 分母 {DENOMS[a.denom]} · {res['spec']['K']} 档 · {res['spec']['rule']} 持有 {res['spec']['hold']} 日")
        print(pd.DataFrame(res["bins"]).to_string(index=False))
        print(f"逐年 ρ " + " / ".join(str(res["years"].get(y, {}).get("rho")) for y in ("2022", "2023", "2024", "2025"))
              + f" (均 {s['yearly_rho_mean_2022_2025']}) · 顶−底 t {s['spread_t']} · 斜率 t {s['slope_t']} · 半年段 {s['half_rho_mean']} ({s['half_pos']})")
        if "top_ann" in s:
            print(f"顶档持有: 年化 {s['top_ann']}% (扣千1.5 {s['top_ann_net']}%) · 回撤 {s['top_mdd']}% · 持仓占比 {s['top_exposure']} · 进出 {s['top_segments']} 次; 沪深300 年化 {s['bench_ann']}% 回撤 {s['bench_mdd']}%")
        print(f"写出 {OUT / f'timing_final_{sg}.json'}")


if __name__ == "__main__":
    main()

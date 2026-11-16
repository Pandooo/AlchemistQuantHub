"""支撑线 / 通道 / 收敛三角突破的事件研究 (SPEC §3)。

三种画线形态 (全部由因果 ZigZag 拐点自动画线, 拐点确认后才可见, 线一经画出不再挪动):
  T1 趋势线: 上升趋势 = 一串抬高的低点, 连「这串的第一个低点」与「最新低点」; 收盘跌破 → 趋势结束 (向下);
            下降趋势对称 (一串降低的高点, 收盘升破 → 向上)
  T2 平行通道 / 箱体: 最近两高两低, 上下沿斜率差 × 跨度 ≤ 25% 通道宽; 斜率 × 跨度 ≤ 25% 宽 记为箱体 (横线)
  T3 收敛三角 / 楔形: 最近两高两低, 上沿斜率 < 下沿斜率且末端宽度 ≤ 起点宽度 70%
  突破: 拐点确认后到下一个拐点确认前, 第一根收盘越线的 bar (T0); T+1 收盘进场 (P13)
对照 (不画线的普通突破):
  D20 收盘创 20 日新高 / 新低 (同向 20 日内只计第一次)
  SW  收盘越过最近一个已确认的摆动高点 / 低点 (水平前高前低)
结果: 进场后 5/20/60 根对数收益按突破方向取号; 减去事前漂移 (同标的进场前 5 年同长度平均), 美股另减同窗等权市场
显著性: 按事件所在周聚类自助 (同一周大量标的同时突破, 不是独立样本)
运行 (项目根): .venv/bin/python3 strategy/panyue/timing/sr_breakout_stat/exploration/sr_events.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
EW = ROOT / "strategy/panyue/timing/elliott_wave_weibo/exploration"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(EW))
import px  # noqa: E402  (elliott_wave_weibo 的行情快照: 非股票资产)
import wave_engine as we  # noqa: E402
from quant_core.matrix.matrix_query import MatrixAdapter  # noqa: E402

HS = (5, 20, 60)
SCALES = (3.0, 5.0)
MAX_SCAN = 60          # 形态最后一个拐点确认后最多再等 60 根
TOP_N = 500
OUT = HERE / "data"


# ---------------------------------------------------------------- 数据
def load_us_universe() -> tuple[dict[str, pd.DataFrame], pd.DataFrame, pd.Series]:
    """美股池层 (mdl, 含退市): 每月按 60 日成交额中位数取前 500; 按链号切段; 返回 {段名: OHLC}, 成员掩码, 等权市场对数收益。"""
    ma = MatrixAdapter()
    g = lambda n, cols=None: ma.get_matrix(n, columns=cols, start="2009-01-01", warn_stale=False).astype("float32")
    close, vol = g("fmp_us_acs_eod_mdl_1d_close"), g("fmp_us_acs_eod_mdl_1d_volume")
    dv = (close * vol).rolling(60, min_periods=40).median()
    me = dv.groupby(dv.index.to_period("M")).last().shift(1)  # 上月末排名作用于本月 (无月内前视)
    me = me.reindex(dv.index.to_period("M")).set_axis(dv.index)
    rank = me.rank(axis=1, ascending=False)
    mask = rank <= TOP_N
    tick = list(mask.columns[mask.any()])
    o, h, l = (g(f"fmp_us_acs_eod_mdl_1d_{f}", tick) for f in ("open", "high", "low"))
    c = close[tick]
    fac = g("fmp_us_acs_eod_mdl_1d_total_return_adj_factor", tick)
    act = g("fmp_us_acs_eod_mdl_1d_is_active", tick)
    chain = g("fmp_us_acs_eod_mdl_1d_chain_index", tick)
    ok = act.fillna(0) > 0
    adj = {f: (x * fac).where(ok) for f, x in (("open", o), ("high", h), ("low", l), ("close", c))}
    lr = np.log(adj["close"]).diff().where(mask[tick].shift(1, fill_value=False))
    mkt = lr.mean(axis=1).fillna(0.0)
    assets = {}
    for s in tick:
        df = pd.DataFrame({f: adj[f][s] for f in adj}).dropna(subset=["close"])
        if len(df) < 300:
            continue
        df["high"] = df[["high", "open", "close"]].max(axis=1)
        df["low"] = df[["low", "open", "close"]].min(axis=1)
        ch = chain[s].reindex(df.index).ffill()
        for k, seg in df.groupby(ch.values):
            if len(seg) >= 300:
                assets[f"{s}#{int(k)}"] = seg.astype("float64")
    return assets, mask, mkt


def load_other() -> dict[str, pd.DataFrame]:
    P = px.get_px()
    keep = [a for a in P if (a.startswith("^") or a == "DXY" or px.MULTI.get(a) in ("fx", "fut", "crypto"))
            and (P[a]["high"] != P[a]["low"]).mean() > 0.5 and len(P[a]) > 1000]
    return {a: P[a].loc["2010-01-01":] for a in keep}


# ---------------------------------------------------------------- 形态
def _line(i1, p1, i2, p2):
    s = (p2 - p1) / (i2 - i1)
    return lambda t: p1 + s * (t - i1), s


def detect(df: pd.DataFrame, m: float) -> list[dict]:
    c = df["close"].to_numpy()
    n = len(c)
    piv = we.zigzag(df, m)
    ev = []
    for k in range(1, len(piv)):
        start = piv[k].confirm_i + 1
        stop = min(n - 1, piv[k + 1].confirm_i if k + 1 < len(piv) else n - 1, piv[k].confirm_i + MAX_SCAN)
        if start > stop:
            continue
        seq = piv[: k + 1]
        cands = []
        # T1 趋势线: 最新同类拐点往回找单调串
        for kind, d in ((-1, -1), (1, +1)):  # 低点串(上升趋势, 跌破向下) / 高点串(下降趋势, 升破向上)
            pts = [p for p in seq if p.kind == kind]
            if len(pts) < 2:
                continue
            j = len(pts) - 1
            while j > 0 and ((pts[j - 1].price < pts[j].price) if kind == -1 else (pts[j - 1].price > pts[j].price)):
                j -= 1
            if j == len(pts) - 1:
                continue
            a, b = pts[j], pts[-1]
            f, _ = _line(a.i, a.price, b.i, b.price)
            seg = np.arange(a.i, b.i + 1)
            if kind == -1 and (c[seg] < f(seg) * 0.999).any():
                continue
            if kind == 1 and (c[seg] > f(seg) * 1.001).any():
                continue
            cands.append(("T1", "趋势线", f, None, d, len(pts) - j))
        # T2/T3 用最近两高两低
        hi = [p for p in seq if p.kind == 1][-2:]
        lo = [p for p in seq if p.kind == -1][-2:]
        if len(hi) == 2 and len(lo) == 2:
            fu, su = _line(hi[0].i, hi[0].price, hi[1].i, hi[1].price)
            fl, sl = _line(lo[0].i, lo[0].price, lo[1].i, lo[1].price)
            i0, i1 = min(hi[0].i, lo[0].i), max(hi[1].i, lo[1].i)
            span = i1 - i0
            w0, w1 = fu(i0) - fl(i0), fu(i1) - fl(i1)
            if span > 0 and w0 > 0 and w1 > 0:
                if abs(su - sl) * span <= 0.25 * w1:
                    sub = "箱体" if abs((su + sl) / 2) * span <= 0.25 * w1 else ("上升通道" if su > 0 else "下降通道")
                    cands.append(("T2", sub, fu, fl, 0, 0))
                elif su < sl and w1 <= 0.7 * w0:
                    sub = "对称三角" if su < 0 < sl else ("上升楔形" if su > 0 else ("下降楔形" if sl < 0 else "三角"))
                    cands.append(("T3", sub, fu, fl, 0, 0))
        for typ, sub, fu, fl, d, runlen in cands:
            t = np.arange(start, stop + 1)
            if typ == "T1":
                line = fu(t)
                hit = np.where(c[t] < line)[0] if d == -1 else np.where(c[t] > line)[0]
                if not len(hit):
                    continue
                t0, direction, lv = int(t[hit[0]]), d, float(line[hit[0]])
                inside0 = (c[start - 1] >= fu(start - 1)) if d == -1 else (c[start - 1] <= fu(start - 1))
                if not inside0:
                    continue
            else:
                up, dn = fu(t), fl(t)
                if not (fl(start - 1) <= c[start - 1] <= fu(start - 1)):
                    continue
                hu, hd = np.where(c[t] > up)[0], np.where(c[t] < dn)[0]
                fu_, fd_ = (hu[0] if len(hu) else 10**9), (hd[0] if len(hd) else 10**9)
                if fu_ == fd_ == 10**9:
                    continue
                if fu_ < fd_:
                    t0, direction, lv = int(t[fu_]), 1, float(up[fu_])
                else:
                    t0, direction, lv = int(t[fd_]), -1, float(dn[fd_])
            ev.append(dict(t0=t0, dir=direction, typ=typ, sub=sub, level=lv, m=m, run=runlen))
    return ev


def baseline_events(df: pd.DataFrame) -> list[dict]:
    c, h, l = (df[k].to_numpy() for k in ("close", "high", "low"))
    n = len(c)
    ev = []
    hh = pd.Series(h).rolling(20).max().shift(1).to_numpy()
    ll = pd.Series(l).rolling(20).min().shift(1).to_numpy()
    last = {1: -99, -1: -99}
    for t in range(21, n):
        for d, cond in ((1, c[t] > hh[t]), (-1, c[t] < ll[t])):
            if cond and t - last[d] > 20:
                ev.append(dict(t0=t, dir=d, typ="D20", sub="20日新高/新低", level=hh[t] if d == 1 else ll[t], m=0, run=0))
                last[d] = t
    for m in SCALES:  # SW: 越过最近一个已确认的摆动高/低点
        piv = we.zigzag(df, m)
        for k in range(len(piv)):
            p = piv[k]
            start, stop = p.confirm_i + 1, min(n - 1, piv[k + 1].confirm_i if k + 1 < len(piv) else n - 1, p.confirm_i + MAX_SCAN)
            if start > stop:
                continue
            t = np.arange(start, stop + 1)
            hit = np.where(c[t] > p.price)[0] if p.kind == 1 else np.where(c[t] < p.price)[0]
            if len(hit) and ((c[start - 1] <= p.price) if p.kind == 1 else (c[start - 1] >= p.price)):
                ev.append(dict(t0=int(t[hit[0]]), dir=p.kind, typ="SW", sub="前高/前低", level=p.price, m=m, run=0))
    return ev


# ---------------------------------------------------------------- 结果
def outcomes(name: str, df: pd.DataFrame, ev: list[dict], mkt: pd.Series | None, member: pd.Series | None) -> list[dict]:
    c = df["close"].to_numpy()
    lc = np.log(c)
    n = len(c)
    cs = np.r_[0, np.cumsum(lc)]
    mk = None
    if mkt is not None:
        mk = np.r_[0, np.cumsum(mkt.reindex(df.index).fillna(0).to_numpy())]
    rows = []
    for e in ev:
        t0 = e["t0"]
        en = t0 + 1  # P13: T0 收盘确认, T+1 收盘进场
        if en >= n or t0 < 260:
            continue
        if member is not None and not bool(member.get(df.index[t0], False)):
            continue
        r = dict(asset=name, date=df.index[t0], **e)
        back = np.where(c[t0 + 1:min(n, t0 + 6)] * e["dir"] < e["level"] * e["dir"])[0] if e["typ"] != "D20" else []
        r["false5"] = bool(len(back)) if e["typ"] != "D20" else np.nan
        for h in HS:
            if en + h >= n:
                continue
            ret = lc[en + h] - lc[en]
            lo = max(0, en - 1260)
            k = en - h - lo + 1
            drift = ((cs[lo + h + k] - cs[lo + h]) - (cs[lo + k] - cs[lo])) / k if k > 60 else np.nan
            r[f"s{h}"] = e["dir"] * ret
            r[f"x{h}"] = e["dir"] * (ret - drift)
            if mk is not None:
                r[f"mx{h}"] = e["dir"] * (ret - (mk[en + h + 1] - mk[en + 1]))
        rows.append(r)
    return rows


def run() -> pd.DataFrame:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    us, mask, mkt = load_us_universe()
    print("美股段数", len(us), flush=True)
    for name, df in us.items():
        tk = name.split("#")[0]
        member = mask[tk].reindex(df.index).fillna(False)
        ev = [e for m in SCALES for e in detect(df, m)] + baseline_events(df)
        rows += [dict(r, universe="美股前500") for r in outcomes(name, df, ev, mkt, member)]
    oth = load_other()
    print("非股票资产", len(oth), flush=True)
    for name, df in oth.items():
        ev = [e for m in SCALES for e in detect(df, m)] + baseline_events(df)
        rows += [dict(r, universe="指数/商品/外汇/加密") for r in outcomes(name, df, ev, None, None)]
    res = pd.DataFrame(rows)
    res.to_parquet(OUT / "sr_events.parquet", index=False)
    return res


def week_boot(g: pd.DataFrame, col: str, n: int = 2000, seed: int = 1) -> tuple[float, float, float]:
    g = g.dropna(subset=[col])
    wk = g["date"].dt.to_period("W")
    agg = g.groupby(wk)[col].agg(["sum", "count"])
    s, cnt = agg["sum"].to_numpy(), agg["count"].to_numpy()
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(s), (n, len(s)))
    boots = s[idx].sum(1) / cnt[idx].sum(1)
    return float(s.sum() / cnt.sum()), float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


def summarize(res: pd.DataFrame) -> pd.DataFrame:
    out = []
    keys = ["universe", "typ", "sub", "dir"]
    for (u, typ, sub, d), g in res.groupby(keys):
        if len(g) < 100:
            continue
        for h in HS:
            col = f"mx{h}" if u == "美股前500" else f"x{h}"
            e, lo, hi = week_boot(g, col)
            out.append(dict(universe=u, typ=typ, sub=sub, dir=d, H=h, n=int(g[col].notna().sum()), mean=e, lo=lo, hi=hi,
                            hit=float((g[col] > 0).mean()), false5=float(g["false5"].mean()) if g["false5"].notna().any() else np.nan))
    return pd.DataFrame(out)


if __name__ == "__main__":
    res = run()
    s = summarize(res)
    s.to_csv(OUT / "sr_summary.csv", index=False)
    pd.set_option("display.width", 220)
    print(s.round(4).to_string())

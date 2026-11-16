"""生成研究报告 HTML (内联 SVG, 无外部图表库) → rounds/r3/report.html。数字全部从 data/*.parquet 现读。
运行 (项目根): .venv/bin/python3 strategy/panyue/timing/elliott_wave_weibo/exploration/report_build.py
"""
from __future__ import annotations

import html
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import px  # noqa: E402
from eval_robust import block_boot  # noqa: E402

D = HERE / "data"
ROOT_DIR = HERE.parents[4]
OUT = HERE.parent / "rounds" / "r3" / "report.html"


def _scale(v, a, b, A, B):
    return A + (np.asarray(v, float) - a) / (b - a) * (B - A)


def price_chart(asset: str, start: str, marks: pd.DataFrame, hlines=(), w=880, h=300, log=False, title=""):
    s = px.get_px()[asset]["close"].loc[start:]
    x0, x1 = s.index[0].value, s.index[-1].value
    y = np.log(s.values) if log else s.values
    lv = np.log(marks.level.values) if log and len(marks) else marks.level.values if len(marks) else np.array([])
    allv = np.r_[y, lv, [np.log(v) if log else v for v, _ in hlines]]
    lo, hi = np.nanmin(allv), np.nanmax(allv)
    pad = (hi - lo) * 0.06
    lo, hi = lo - pad, hi + pad
    L, R, T, B = 56, w - 12, 18, h - 26
    X = _scale([d.value for d in s.index], x0, x1, L, R)
    Y = _scale(y, lo, hi, B, T)
    pts = " ".join(f"{a:.1f},{b:.1f}" for a, b in zip(X, Y))
    g = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(title)}" class="chart">']
    for k in range(5):
        vv = lo + (hi - lo) * k / 4
        yy = _scale(vv, lo, hi, B, T)
        lab = np.exp(vv) if log else vv
        g.append(f'<line x1="{L}" x2="{R}" y1="{yy:.1f}" y2="{yy:.1f}" class="grid"/>'
                 f'<text x="{L - 6}" y="{yy + 4:.1f}" class="tick" text-anchor="end">{lab:,.0f}</text>')
    for yr in range(s.index[0].year + 1, s.index[-1].year + 1):
        d = pd.Timestamp(f"{yr}-01-01").value
        xx = _scale(d, x0, x1, L, R)
        g.append(f'<line x1="{xx:.1f}" x2="{xx:.1f}" y1="{T}" y2="{B}" class="grid"/><text x="{xx + 3:.1f}" y="{h - 8}" class="tick">{yr}</text>')
    for v, lab in hlines:
        yy = _scale(np.log(v) if log else v, lo, hi, B, T)
        g.append(f'<line x1="{L}" x2="{R}" y1="{yy:.1f}" y2="{yy:.1f}" class="ref"/><text x="{R - 4}" y="{yy - 4:.1f}" class="tick ref-t" text-anchor="end">{html.escape(lab)}</text>')
    g.append(f'<polyline points="{pts}" class="px"/>')
    for r in marks.itertuples():
        xx = _scale(pd.Timestamp(r.avail_time).value, x0, x1, L, R)
        yy = _scale(np.log(r.level) if log else r.level, lo, hi, B, T)
        cls = "hit" if r.hit else "miss"
        g.append(f'<circle cx="{xx:.1f}" cy="{yy:.1f}" r="3.2" class="{cls}"><title>{pd.Timestamp(r.avail_time):%Y-%m-%d} 目标 {r.level:,.2f} · {"60根内触及" if r.hit else "60根内未触及"}</title></circle>')
    g.append("</svg>")
    return "".join(g)


def bars(groups, w=880, h=230):
    """groups: [(组名, [(系列名, 值, css类)]...)]"""
    L, R, T, B = 40, w - 10, 14, h - 40
    n = len(groups)
    gw = (R - L) / n
    g = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" aria-label="目标触及率对比">']
    for k in range(6):
        v = k / 5 * 0.7
        yy = _scale(v, 0, 0.7, B, T)
        g.append(f'<line x1="{L}" x2="{R}" y1="{yy:.1f}" y2="{yy:.1f}" class="grid"/><text x="{L - 6}" y="{yy + 4:.1f}" class="tick" text-anchor="end">{v:.0%}</text>')
    for i, (name, ser) in enumerate(groups):
        bw = gw * 0.8 / len(ser)
        for j, (sn, v, cls) in enumerate(ser):
            xx = L + i * gw + gw * 0.1 + j * bw
            yy = _scale(v, 0, 0.7, B, T)
            g.append(f'<rect x="{xx:.1f}" y="{yy:.1f}" width="{bw - 3:.1f}" height="{B - yy:.1f}" class="{cls}"><title>{sn} {v:.1%}</title></rect>'
                     f'<text x="{xx + (bw - 3) / 2:.1f}" y="{yy - 4:.1f}" class="tick" text-anchor="middle">{v:.0%}</text>')
        g.append(f'<text x="{L + i * gw + gw / 2:.1f}" y="{h - 18}" class="lab" text-anchor="middle">{html.escape(name)}</text>')
    g.append("</svg>")
    return "".join(g)


def cum_chart(tr: pd.DataFrame, w=880, h=260):
    t = tr.sort_values("date")
    a, b = t.ret.cumsum().values, t.base.cumsum().values
    x = [d.value for d in t.date]
    x0, x1 = x[0], x[-1]
    lo, hi = min(a.min(), b.min(), 0), max(a.max(), b.max())
    L, R, T, B = 56, w - 12, 14, h - 26
    X = _scale(x, x0, x1, L, R)
    g = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" aria-label="买 2 浪规则累计收益">']
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        yy = _scale(v, lo, hi, B, T)
        g.append(f'<line x1="{L}" x2="{R}" y1="{yy:.1f}" y2="{yy:.1f}" class="grid"/><text x="{L - 6}" y="{yy + 4:.1f}" class="tick" text-anchor="end">{v:.1f}</text>')
    sx = _scale(pd.Timestamp("2022-01-01").value, x0, x1, L, R)
    g.append(f'<rect x="{sx:.1f}" y="{T}" width="{R - sx:.1f}" height="{B - T}" class="oos"/><text x="{sx + 6:.1f}" y="{T + 14}" class="tick">样本外 2022→</text>')
    for yr in range(t.date.iloc[0].year + 1, t.date.iloc[-1].year + 1, 2):
        xx = _scale(pd.Timestamp(f"{yr}-01-01").value, x0, x1, L, R)
        g.append(f'<text x="{xx:.1f}" y="{h - 8}" class="tick">{yr}</text>')
    for arr, cls in ((b, "base"), (a, "rule")):
        Y = _scale(arr, lo, hi, B, T)
        g.append(f'<polyline points="{" ".join(f"{p:.1f},{q:.1f}" for p, q in zip(X, Y))}" class="{cls}"/>')
    g.append("</svg>")
    return "".join(g)


def cum_multi(dates, series, w=880, h=260):
    """series: [(名称, 值数组, css类)] 逐笔累加, 同一日期轴。"""
    x = [d.value for d in dates]
    x0, x1 = x[0], x[-1]
    cums = [(n, np.cumsum(v), c) for n, v, c in series]
    lo = min(0, min(c.min() for _, c, _ in cums)); hi = max(c.max() for _, c, _ in cums)
    L, R, T, B = 56, w - 12, 14, h - 26
    X = _scale(x, x0, x1, L, R)
    g = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" aria-label="逐笔收益分解累计">']
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        yy = _scale(v, lo, hi, B, T)
        g.append(f'<line x1="{L}" x2="{R}" y1="{yy:.1f}" y2="{yy:.1f}" class="grid"/><text x="{L - 6}" y="{yy + 4:.1f}" class="tick" text-anchor="end">{v:.0f}</text>')
    y0 = _scale(0, lo, hi, B, T)
    g.append(f'<line x1="{L}" x2="{R}" y1="{y0:.1f}" y2="{y0:.1f}" class="zero"/>')
    sx = _scale(pd.Timestamp("2022-01-01").value, x0, x1, L, R)
    g.append(f'<rect x="{sx:.1f}" y="{T}" width="{R - sx:.1f}" height="{B - T}" class="oos"/><text x="{sx + 6:.1f}" y="{T + 14}" class="tick">样本外 2022→</text>')
    for yr in range(dates[0].year + 1, dates[-1].year + 1, 2):
        xx = _scale(pd.Timestamp(f"{yr}-01-01").value, x0, x1, L, R)
        g.append(f'<text x="{xx:.1f}" y="{h - 8}" class="tick">{yr}</text>')
    for n, cv, cls in cums:
        Y = _scale(cv, lo, hi, B, T)
        g.append(f'<polyline points="{" ".join(f"{p:.1f},{q:.1f}" for p, q in zip(X, Y))}" class="{cls}"><title>{html.escape(n)} 末值 {cv[-1]:.1f}</title></polyline>')
    g.append("</svg>")
    return "".join(g)


def ci_dots(rows, w=880, row_h=24, lo=-1.2, hi=1.2):
    """rows: [(标签, 均值, 下限, 上限, 显著?)] 单位 %; 点 + 误差线, 0 线居中。"""
    L, R, T = 210, w - 20, 22
    h = T + row_h * len(rows) + 30
    X = lambda v: _scale(np.clip(v, lo, hi), lo, hi, L, R)
    g = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" aria-label="画线突破后 20 根超额收益与 95% 区间">']
    for v in np.linspace(lo, hi, 7):
        g.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{T - 6}" y2="{h - 26}" class="{"zero" if abs(v) < 1e-9 else "grid"}"/><text x="{X(v):.1f}" y="{h - 10}" class="tick" text-anchor="middle">{v:+.1f}%</text>')
    g.append(f'<rect x="{X(-0.3):.1f}" y="{T - 6}" width="{X(0.3) - X(-0.3):.1f}" height="{h - 26 - T + 6}" class="oos"/><text x="{X(0.3) + 4:.1f}" y="{T + 2}" class="tick">±0.3% = 一次往返费用</text>')
    for k, (lab, m, a, b, sig) in enumerate(rows):
        y = T + 10 + k * row_h
        g.append(f'<text x="{L - 10}" y="{y + 4}" class="lab" text-anchor="end">{html.escape(lab)}</text>'
                 f'<line x1="{X(a):.1f}" x2="{X(b):.1f}" y1="{y}" y2="{y}" class="whisk"/>'
                 f'<circle cx="{X(m):.1f}" cy="{y}" r="4" class="{"dot-sig" if sig else "dot"}"><title>{html.escape(lab)} {m:+.2f}% [{a:+.2f}, {b:+.2f}]</title></circle>')
    g.append("</svg>")
    return "".join(g)


def sr_section():
    SR = ROOT_DIR / "strategy/panyue/timing/sr_breakout_stat/exploration/data/sr_summary.csv"
    if not SR.exists():
        return {}
    s = pd.read_csv(SR)
    u = s[(s.universe == "美股前500") & (s.H == 20)]
    order = [("T1", "趋势线"), ("T2", "箱体"), ("T2", "上升通道"), ("T2", "下降通道"), ("T3", "对称三角"), ("T3", "上升楔形"), ("T3", "下降楔形"), ("SW", "前高/前低"), ("D20", "20日新高/新低")]
    rows, trs = [], []
    for typ, sub in order:
        for d in (1, -1):
            r = u[(u.typ == typ) & (u["sub"] == sub) & (u["dir"] == d)]
            if r.empty:
                continue
            r = r.iloc[0]
            lab = f"{sub} · {'向上突破' if d == 1 else '向下跌破'}" + ("  (对照)" if typ in ("SW", "D20") else "")
            sig = (r.lo > 0) or (r.hi < 0)
            rows.append((lab, r["mean"] * 100, r.lo * 100, r.hi * 100, sig))
            g60 = s[(s.universe == "美股前500") & (s.H == 60) & (s.typ == typ) & (s["sub"] == sub) & (s["dir"] == d)]
            m60 = g60.iloc[0] if len(g60) else None
            trs.append(f"<tr><td>{html.escape(lab)}</td><td class='num'>{int(r.n):,}</td><td class='num'>{r['mean']:+.2%}</td>"
                       f"<td class='num'>{'' if m60 is None else f'{m60[chr(109)+chr(101)+chr(97)+chr(110)]:+.2%}'}</td>"
                       f"<td class='num'>{'—' if pd.isna(r.false5) else f'{r.false5:.0%}'}</td></tr>")
    ev = pd.read_parquet(SR.parent / "sr_events.parquet", columns=["universe", "typ"])
    return dict(ch_sr=ci_dots(rows), sr_rows="".join(trs), sr_n=f"{len(ev):,}", sr_us=f"{(ev.universe == '美股前500').sum():,}",
                sr_oth=f"{(ev.universe != '美股前500').sum():,}")


def decompose_rows(D):
    from scipy import stats as st
    out = []
    for name, g in D:
        g = g.dropna(subset=["drift", "mkt"])
        X = np.c_[np.ones(len(g)), g.mkt]
        b = np.linalg.lstsq(X, g.ret, rcond=None)[0]
        res = g.ret - X @ b
        se = np.sqrt(np.sum(res ** 2) / (len(g) - 2) * np.linalg.inv(X.T @ X).diagonal())
        tim = g.ret - g.drift
        out.append(f"<tr><td>{name}</td><td class='num'>{len(g)}</td><td class='num'>{g.ret.mean():+.2%}</td><td class='num'>{g.drift.mean():+.2%}</td>"
                   f"<td class='num {'neg' if st.ttest_1samp(tim, 0).statistic < -2 else ''}'>{tim.mean():+.2%} (t={st.ttest_1samp(tim, 0).statistic:+.1f})</td>"
                   f"<td class='num'>{g.base.mean():+.2%}</td><td class='num'>{b[1]:.2f}</td><td class='num'>{b[0]:+.2%} (t={b[0] / se[0]:+.1f})</td></tr>")
    return "".join(out)


def main():
    A = pd.read_parquet(D / "eval_touch_robust.parquet")
    C = pd.read_parquet(D / "eval_direction.parquet")
    C["blk"] = C["asset"] + "|" + pd.to_datetime(C["time"]).dt.strftime("%Y-%m")
    Bl = pd.read_parquet(D / "eval_lines.parquet")
    T = pd.read_parquet(D / "fib_tight.parquet")
    F = pd.read_parquet(D / "fib_reverse.parquet")
    O = pd.read_parquet(D / "compare_algo.parquet")
    S = pd.read_csv(D / "bt_wave_summary.csv")
    TR = pd.read_parquet(D / "bt_wave_trades.parquet")
    lv = pd.read_parquet(D / "levels.parquet")
    alg = O[O["_cmp"].isna()].copy()
    alg[["hit", "mirror_hit"]] = alg[["hit", "mirror_hit"]].astype(bool)
    cmp_ = O[O["_cmp"].fillna(False).astype(bool)].copy()
    cmp_["dir_agree"] = cmp_["dir_agree"].astype(bool)

    stat = {}
    for h in (20, 60):
        a = A[A.H == h]
        stat[h] = dict(n=len(a), blk=a.blk.nunique(), hit=a.hit.mean(), mir=a.mirror_hit.mean(), gbm=a.p_gbm.mean(), emp=a.p_emp.mean(),
                       d_m=block_boot(a, lambda x: x.hit.mean() - x.mirror_hit.mean(), 3000),
                       d_g=block_boot(a, lambda x: x.hit.mean() - x.p_gbm.mean(), 3000),
                       d_e=block_boot(a, lambda x: x.hit.mean() - x.p_emp.mean(), 3000))
        al = alg[alg.H == h].copy()
        al["blk"] = al["asset"] + "|" + pd.to_datetime(al["avail_time"]).dt.strftime("%Y-%m")
        stat[h]["alg_hit"], stat[h]["alg_mir"] = al.hit.mean(), al.mirror_hit.mean()
        stat[h]["alg_d"] = block_boot(al, lambda x: x.hit.mean() - x.mirror_hit.mean(), 2000)
        c = C[C.H == h]
        stat[h]["dir_n"], stat[h]["dir_acc"], stat[h]["dir_base"] = len(c), c.correct.mean(), c.p_base.mean()
        stat[h]["dir_ex"] = block_boot(c, lambda x: x.excess.mean(), 3000)
        cc = cmp_[cmp_.H == h]
        stat[h]["loss_med"], stat[h]["loss1"], stat[h]["agree"] = cc.loss.median(), (cc.loss <= 0.01).mean(), cc.dir_agree.mean()
    bl = Bl[Bl.crossed].copy()
    bl["blk"] = bl["asset"] + "|" + pd.to_datetime(bl["avail_time"]).dt.strftime("%Y-%m")
    line_ci = block_boot(bl, lambda x: x.signed_excess.mean(), 3000)

    n_pre = int(((~lv.claim) & lv.asset.notna()).sum())
    n_claim = int((lv.claim & lv.asset.notna()).sum())
    a60 = A[A.H == 60]
    gold = a60[a60.asset == "XAUUSD"]
    nv = a60[a60.asset == "NVDA"]
    ch_gold = price_chart("XAUUSD", "2024-01-01", gold, title="黄金与博主事前目标")
    ch_nv = price_chart("NVDA", "2024-06-01", nv, hlines=[(243.37, "高 243.37 (2026-10-06)"), (183.49, "0.382 → 183.49"), (146.50, "0.618 → 146.50"), (86.62, "低 86.62 (2025-04-07)")], title="英伟达与博主事前目标")
    s20, s60 = stat[20], stat[60]
    ch_bar = bars([
        ("20 根内 · 博主目标", [("博主目标命中", s20["hit"], "b-hit"), ("同窗镜像价位", s20["mir"], "b-mir"), ("波动率基准", s20["gbm"], "b-gbm"), ("5 年历史基准", s20["emp"], "b-emp")]),
        ("60 根内 · 博主目标", [("博主目标命中", s60["hit"], "b-hit"), ("同窗镜像价位", s60["mir"], "b-mir"), ("波动率基准", s60["gbm"], "b-gbm"), ("5 年历史基准", s60["emp"], "b-emp")]),
        ("20 根内 · 算法目标", [("算法目标命中", s20["alg_hit"], "b-hit"), ("同窗镜像价位", s20["alg_mir"], "b-mir")]),
        ("60 根内 · 算法目标", [("算法目标命中", s60["alg_hit"], "b-hit"), ("同窗镜像价位", s60["alg_mir"], "b-mir")]),
    ])
    best = TR[(TR.m == 5.0) & (TR.zone == "0.2-0.618") & (TR["stop"] == "L0")]
    ch_bt = cum_chart(best)
    DC = pd.read_parquet(D / "bt_decompose.parquet")
    DB = DC[DC.cfg == "5|0.2-0.618|L0"].dropna(subset=["drift"]).sort_values("date")
    ch_dec = cum_multi(list(DB.date), [("规则逐笔收益", DB.ret.values, "rule"), ("同标的同持有长度漂移", DB.drift.values, "drift"), ("择时 = 收益 − 漂移", (DB.ret - DB.drift).values, "timing")])
    dec_rows = decompose_rows([("该组 · 样本内", DC[(DC.cfg == "5|0.2-0.618|L0") & (DC.per == "IS")]), ("该组 · 样本外", DC[(DC.cfg == "5|0.2-0.618|L0") & (DC.per == "OOS")]),
                               ("12 组合并 · 样本内", DC[DC.per == "IS"]), ("12 组合并 · 样本外", DC[DC.per == "OOS"])])
    cls = lambda a: "美股个股 / ADR" if a in px.US_STOCKS or px.MULTI.get(a) == "us" else ("指数" if a.startswith("^") or a == "DXY" else ("商品 / 外汇 / 加密" if px.MULTI.get(a) in ("fx", "fut", "crypto") else "韩港个股"))
    DBk = DB.assign(k=DB.asset.map(cls)).groupby("k").agg(n=("ret", "size"), r=("ret", "mean"), d=("drift", "mean"), b=("base", "mean"))
    dec_cls = "".join(f"<tr><td>{k}</td><td class='num'>{int(r.n)}</td><td class='num'>{r.r:+.2%}</td><td class='num'>{r.d:+.2%}</td><td class='num'>{r.r - r.d:+.2%}</td><td class='num'>{r.b:+.2%}</td></tr>" for k, r in DBk.iterrows())
    agg = DB.groupby("asset").agg(s=("ret", "sum"))
    dec_tot, dec_drift = DB.ret.sum(), DB.drift.sum()
    dec_top = agg.s.sort_values(ascending=False).head(10).sum() / agg.s.sum()

    def ci(t, pct=True):
        f = (lambda v: f"{v * 100:+.1f} 个点") if pct else (lambda v: f"{v * 100:+.2f}%")
        return f"{f(t[0])} <span class='ci'>[{f(t[1])}, {f(t[2])}]</span>"

    rows_bt = "".join(
        f"<tr><td>{r.m:g} ATR</td><td>{r.zone}</td><td>{'1 浪起点' if r.stop == 'L0' else '2 浪低点'}</td><td>{r.period}</td>"
        f"<td class='num'>{r.n}</td><td class='num'>{r.win:.0%}</td><td class='num'>{r.payoff:.2f}</td><td class='num'>{r.exp:+.2%}</td>"
        f"<td class='num'>{r.base:+.2%}</td><td class='num {'pos' if r.t_edge > 2 else 'neg' if r.t_edge < -2 else ''}'>{r.edge:+.2%}</td><td class='num'>{r.t_edge:+.2f}</td></tr>"
        for r in S.itertuples())

    body = TEMPLATE.format(
        n_pre=n_pre, n_claim=n_claim,
        h20n=s20["n"], h20blk=s20["blk"], h60n=s60["n"],
        hit20=f"{s20['hit']:.1%}", mir20=f"{s20['mir']:.1%}", gbm20=f"{s20['gbm']:.1%}", emp20=f"{s20['emp']:.1%}",
        hit60=f"{s60['hit']:.1%}", mir60=f"{s60['mir']:.1%}",
        dm20=ci(s20["d_m"]), dg20=ci(s20["d_g"]), de20=ci(s20["d_e"]), dm60=ci(s60["d_m"]), dg60=ci(s60["d_g"]), de60=ci(s60["d_e"]),
        dir20n=s20["dir_n"], dir20=f"{s20['dir_acc']:.1%}", dirb20=f"{s20['dir_base']:.1%}", dirx20=ci(s20["dir_ex"], False),
        dir60=f"{s60['dir_acc']:.1%}", dirb60=f"{s60['dir_base']:.1%}", dirx60=ci(s60["dir_ex"], False),
        line_n=len(bl), line_all=len(Bl), line_ci=ci(line_ci, False), line_mc=f"{Bl.mc_mean.mean() * 100:+.2f}%",
        fib_loose=f"{F.matched.mean():.1%}", fib_loose_c=f"{F.ctrl_rate.mean():.1%}",
        fib_t=f"{T.ok.mean():.1%}", fib_tc=f"{T.ctrl.mean():.1%}", fib_tn=len(T),
        fib_tt=f"{T[T.kind == 'target'].ok.mean():.0%}", fib_ttc=f"{T[T.kind == 'target'].ctrl.mean():.0%}",
        fib_tm=f"{T[T.kind == 'monitor'].ok.mean():.0%}", fib_tmc=f"{T[T.kind == 'monitor'].ctrl.mean():.0%}",
        loss20=f"{s20['loss_med']:.1%}", loss1=f"{s20['loss1']:.0%}", agree20=f"{s20['agree']:.0%}", agree60=f"{s60['agree']:.0%}",
        algd20=ci(s20["alg_d"]), algd60=ci(s60["alg_d"]),
        gold_n=len(gold), gold_hit=f"{gold.hit.mean():.0%}", gold_mir=f"{gold.mirror_hit.mean():.0%}",
        nv_n=len(nv), ch_gold=ch_gold, ch_dec=ch_dec, dec_rows=dec_rows, dec_cls=dec_cls, dec_tot=f"{dec_tot:.1f}", dec_drift=f"{dec_drift:.1f}", dec_tim=f"{dec_tot - dec_drift:+.1f}", dec_top=f"{dec_top:.0%}", ch_nv=ch_nv, ch_bar=ch_bar, ch_bt=ch_bt, rows_bt=rows_bt,
        bt_n=len(best), bt_assets=TR.asset.nunique(), **sr_section(), bt_is=S[(S.m == 5) & (S.zone == "0.2-0.618") & (S["stop"] == "L0") & (S.period == "IS")].iloc[0],
        bt_oos=S[(S.m == 5) & (S.zone == "0.2-0.618") & (S["stop"] == "L0") & (S.period == "OOS")].iloc[0],
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(body, encoding="utf-8")
    print(OUT)


TEMPLATE = open(HERE / "report_template.html", encoding="utf-8").read() if (HERE / "report_template.html").exists() else ""

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""把 ensemble_group_backtest.py 的产物渲染成单文件 HTML 报告。

图表全部用内联 SVG 手绘 (不引外部库): 20 组净值时序、20 组年化收益柱状图、
多头/空头/多空净值对纳指基准。表格为逐年风险收益指标。

视觉语言与 render_r1_training_report.py 一致 (IBM Plex 超家族 + 冷调仪器盘) ——
两份是配套文档, 刻意统一而非省事。

用法:
    python render_ensemble_backtest_report.py --result-dir <dir> --output report.html
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

import numpy as np
import pandas as pd

MODE_LABEL = {"hold_short": "5 日持有", "hold_long": "10 日持有"}
SERIES_LABEL = {"long": "多头 G20", "short": "空头 G01", "long_short": "多空 G20−G01"}
METRIC_COLS = [
    ("ann_return", "年化收益", "pct"),
    ("bench_ann_return", "纳指年化", "pct"),
    ("excess_ann_return", "超额年化", "pct"),
    ("ann_vol", "年化波动", "pct"),
    ("sharpe", "夏普", "num"),
    ("max_drawdown", "最大回撤", "pct"),
    ("bench_max_drawdown", "纳指回撤", "pct"),
    ("info_ratio", "信息比", "num"),
    ("win_rate", "胜率", "pct"),
    ("periods", "期数", "int"),
]


def esc(x) -> str:
    return html.escape(str(x))


def fmt(v, kind) -> str:
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return "—"
    if kind == "pct":
        return f"{v:+.2%}" if abs(v) < 10 else "—"
    if kind == "int":
        return f"{int(v)}"
    return f"{v:+.2f}"


# ── SVG 基元 ────────────────────────────────────────────────────
def _scale(vals, lo, hi, a, b):
    span = (hi - lo) or 1.0
    return [a + (b - a) * (v - lo) / span for v in vals]


def svg_lines(frames: dict[str, pd.Series], *, w=880, h=330, pad=(52, 18, 34, 12),
              logy=False, colors=None, title_y="净值", highlight=()) -> str:
    """多序列折线图。frames: {label: Series(index=datetime, value=nav)}"""
    L, R, B, T = pad
    x0, x1, y0, y1 = L, w - R, h - B, T
    all_idx = sorted({t for s in frames.values() for t in s.index})
    if not all_idx:
        return "<p>无数据</p>"
    tmin, tmax = all_idx[0].value, all_idx[-1].value
    vals = np.concatenate([s.to_numpy(dtype="float64") for s in frames.values()])
    vals = vals[np.isfinite(vals)]
    if logy:
        vals = np.log(np.clip(vals, 1e-6, None))
    vlo, vhi = float(vals.min()), float(vals.max())
    m = (vhi - vlo) * 0.06 or 0.06
    vlo, vhi = vlo - m, vhi + m

    def px(ts):
        return x0 + (x1 - x0) * (ts.value - tmin) / ((tmax - tmin) or 1)

    def py(v):
        vv = np.log(max(v, 1e-6)) if logy else v
        return y0 - (y0 - y1) * (vv - vlo) / ((vhi - vlo) or 1)

    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" class="chart">']
    # y 轴网格 + 刻度 (刻度值一定是图上真实到达的值域内)
    n_tick = 5
    for i in range(n_tick + 1):
        vv = vlo + (vhi - vlo) * i / n_tick
        real = float(np.exp(vv)) if logy else vv
        y = py(real)
        parts.append(f'<line class="grid" x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}"/>')
        parts.append(f'<text class="tick" x="{x0-7}" y="{y+3.5:.1f}" text-anchor="end">{real:.2f}</text>')
    # x 轴年份刻度
    years = sorted({t.year for t in all_idx})
    for yr in years:
        first = next((t for t in all_idx if t.year == yr), None)
        if first is None:
            continue
        x = px(first)
        parts.append(f'<line class="grid v" x1="{x:.1f}" y1="{y1}" x2="{x:.1f}" y2="{y0}"/>')
        parts.append(f'<text class="tick" x="{x:.1f}" y="{y0+16}" text-anchor="middle">{yr}</text>')
    parts.append(f'<text class="axis-label" x="{x0-7}" y="{y1-5}" text-anchor="end">{esc(title_y)}</text>')
    # 折线
    for i, (label, s) in enumerate(frames.items()):
        s = s.dropna()
        if s.empty:
            continue
        pts = " ".join(f"{px(t):.1f},{py(v):.1f}" for t, v in s.items())
        col = (colors or {}).get(label)
        cls = "ln hi" if label in highlight else "ln"
        style = f' style="stroke:{col}"' if col else ""
        parts.append(f'<polyline class="{cls}" points="{pts}"{style}/>')
    parts.append("</svg>")
    return "".join(parts)


def svg_bars(labels, values, *, w=880, h=270, pad=(52, 18, 40, 14), fmt_pct=True) -> str:
    L, R, B, T = pad
    x0, x1, y0, y1 = L, w - R, h - B, T
    vals = [v if np.isfinite(v) else 0.0 for v in values]
    vlo, vhi = min(0.0, min(vals)), max(0.0, max(vals))
    m = (vhi - vlo) * 0.08 or 0.08
    vlo, vhi = vlo - m, vhi + m

    def py(v):
        return y0 - (y0 - y1) * (v - vlo) / ((vhi - vlo) or 1)

    n = len(vals)
    slot = (x1 - x0) / n
    bw = slot * 0.66
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" class="chart">']
    for i in range(6):
        vv = vlo + (vhi - vlo) * i / 5
        y = py(vv)
        parts.append(f'<line class="grid" x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}"/>')
        lab = f"{vv:+.1%}" if fmt_pct else f"{vv:+.2f}"
        parts.append(f'<text class="tick" x="{x0-7}" y="{y+3.5:.1f}" text-anchor="end">{lab}</text>')
    yz = py(0.0)
    parts.append(f'<line class="zero" x1="{x0}" y1="{yz:.1f}" x2="{x1}" y2="{yz:.1f}"/>')
    for i, (lab, v) in enumerate(zip(labels, vals, strict=True)):
        cx = x0 + slot * (i + 0.5)
        top, bot = (py(v), yz) if v >= 0 else (yz, py(v))
        cls = "bar pos" if v >= 0 else "bar neg"
        parts.append(f'<rect class="{cls}" x="{cx-bw/2:.1f}" y="{top:.1f}" '
                     f'width="{bw:.1f}" height="{max(bot-top,0.8):.1f}"/>')
        if i % 2 == 0 or n <= 20:
            parts.append(f'<text class="tick sm" x="{cx:.1f}" y="{y0+15}" '
                         f'text-anchor="middle">{esc(lab)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def yearly_html(t: pd.DataFrame) -> str:
    head = "".join(f"<th>{esc(lab)}</th>" for _, lab, _ in METRIC_COLS)
    rows = []
    for idx, r in t.iterrows():
        cells = []
        for key, _, kind in METRIC_COLS:
            v = r.get(key)
            neg = isinstance(v, (int, float)) and np.isfinite(v) and v < 0 and kind != "int"
            cells.append(f'<td class="n{" neg" if neg else ""}">{fmt(v, kind)}</td>')
        cls = ' class="tot"' if str(idx) == "全期" else ""
        rows.append(f'<tr{cls}><th>{esc(idx)}</th>{"".join(cells)}</tr>')
    return (f'<div class="scroll"><table class="mt"><thead><tr><th>年份</th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def build(result_dir: Path, summary: dict) -> str:
    modes = list(summary["modes"])
    sections = []
    for mode in modes:
        info = summary["modes"][mode]
        gnav = pd.read_parquet(result_dir / f"{mode}__group_nav.parquet")
        lsnav = pd.read_parquet(result_dir / f"{mode}__ls_nav.parquet")
        bnav = pd.read_parquet(result_dir / f"{mode}__bench_nav.parquet")["bench_nav"]
        gstats = pd.read_parquet(result_dir / f"{mode}__group_stats.parquet")

        # 20 组净值: 单色相由浅到深 (G01→G20)
        ramp = {c: f"hsl(203 62% {72 - 46*i/19:.0f}%)" for i, c in enumerate(gnav.columns)}
        chart_groups = svg_lines({c: gnav[c] for c in gnav.columns},
                                 colors=ramp, logy=True, title_y="净值 (对数轴)",
                                 highlight=(gnav.columns[0], gnav.columns[-1]))
        chart_bars = svg_bars(list(gstats.index),
                              [float(gstats.loc[g, "ann_return"]) for g in gstats.index])
        ls_colors = {"多头 G20": "var(--good)", "空头 G01": "var(--crit)",
                     "多空 G20−G01": "var(--accent)", "纳指 ^IXIC": "var(--muted)"}
        chart_ls = svg_lines({
            "多头 G20": lsnav["long"], "空头 G01": lsnav["short"],
            "多空 G20−G01": lsnav["long_short"], "纳指 ^IXIC": bnav,
        }, colors=ls_colors, logy=True, title_y="净值 (对数轴)",
            highlight=("多空 G20−G01",))

        bi = info["benchmark"]
        trunc = ("<p class=\"note\">纳指基准数据止于 <strong>"
                 f"{esc(bi['bench_end'])}</strong>，而回测事件轴到 "
                 f"<strong>{esc(bi['event_end'])}</strong> —— 末段基准以最后可得值前向填充，"
                 "该区间的超额与信息比含此口径影响。</p>") if bi["truncated"] else ""

        tabs = "".join(
            f'<div class="panel"><h3>{esc(SERIES_LABEL[k])}</h3>'
            f'{yearly_html(pd.read_parquet(result_dir / f"{mode}__yearly_{k}.parquet"))}</div>'
            for k in ("long", "short", "long_short"))

        legend = "".join(
            f'<span class="lg"><i style="background:{v}"></i>{esc(k)}</span>'
            for k, v in ls_colors.items())

        sections.append(f"""
<section>
  <div class="sec-head"><p class="eyebrow">{esc(MODE_LABEL.get(mode, mode))} · 每 {info['step_days']} 交易日调仓</p>
    <h2>20 分组净值</h2>
    <p class="lede">得分升序等分 20 组，组内等权。共 {info['periods']} 期，
    {esc(info['event_start'])} → {esc(info['event_end'])}；每期可入选标的中位数
    {info['eligible_median']:,}、最少 {info['eligible_min']:,}。颜色由浅到深对应 G01→G20，
    首末两组加粗。纵轴取对数以免高净值组压平其余曲线。</p></div>
  <div class="chart-box">{chart_groups}</div>
</section>

<section>
  <div class="sec-head"><p class="eyebrow">{esc(MODE_LABEL.get(mode, mode))}</p>
    <h2>各组年化收益</h2>
    <p class="lede">单调性是分组回测的核心检验：若因子有效，柱高应自 G01 向 G20 递增。</p></div>
  <div class="chart-box">{chart_bars}</div>
</section>

<section>
  <div class="sec-head"><p class="eyebrow">{esc(MODE_LABEL.get(mode, mode))}</p>
    <h2>多头 · 空头 · 多空 对纳指</h2>
    <p class="lede">多头取 G20、空头取 G01（空头曲线为该组自身净值，非做空收益）；
    多空为两组收益之差，两边各自已扣单边 0.0015 费率。</p></div>
  <div class="legend">{legend}</div>
  <div class="chart-box">{chart_ls}</div>
  {trunc}
</section>

<section>
  <div class="sec-head"><p class="eyebrow">{esc(MODE_LABEL.get(mode, mode))}</p>
    <h2>逐年风险收益</h2>
    <p class="lede">年化按该年实际期数折算（每年约 {info['periods_per_year']:.0f} 期）。
    夏普为年化收益 / 年化波动，未扣无风险利率。</p></div>
  <div class="two">{tabs}</div>
</section>""")

    m0 = summary["modes"][modes[0]]
    hs = m0["yearly"]["long_short"].get("全期", {})
    return f"""<title>Alpha 集成分组回测</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Serif:wght@500;600&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<style>
:root {{
  --ground:#f6f7f9; --surface:#ffffff; --raised:#eef1f5;
  --ink:#141a22; --ink-2:#3d4855; --muted:#5b6672; --line:#d8dee6;
  --accent:#1d6fa5; --accent-ink:#12557f;
  --good:#177a5a; --warn:#a8621a; --crit:#a8321a;
  --serif:"IBM Plex Serif",Georgia,serif;
  --sans:"IBM Plex Sans",system-ui,-apple-system,sans-serif;
  --mono:"IBM Plex Mono",ui-monospace,Menlo,monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --ground:#101519; --surface:#171d24; --raised:#1f262f;
    --ink:#e6ebf0; --ink-2:#b3bec9; --muted:#8b97a3; --line:#2c353f;
    --accent:#4fa3d6; --accent-ink:#7cc0e8;
    --good:#3ea882; --warn:#d08a3e; --crit:#d2664c;
  }}
}}
:root[data-theme="dark"] {{
  --ground:#101519; --surface:#171d24; --raised:#1f262f;
  --ink:#e6ebf0; --ink-2:#b3bec9; --muted:#8b97a3; --line:#2c353f;
  --accent:#4fa3d6; --accent-ink:#7cc0e8;
  --good:#3ea882; --warn:#d08a3e; --crit:#d2664c;
}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--ground);color:var(--ink);font-family:var(--sans);
  font-size:15px;line-height:1.6;-webkit-font-smoothing:antialiased}}
.wrap{{max-width:1000px;margin:0 auto;padding:44px 26px 72px;display:flex;
  flex-direction:column;gap:38px}}
h1,h2,h3{{font-family:var(--serif);font-weight:600;text-wrap:balance;margin:0}}
h1{{font-size:33px;letter-spacing:-.015em;line-height:1.2}}
h2{{font-size:20px}} h3{{font-size:14.5px;font-family:var(--sans)}}
.eyebrow{{font-family:var(--mono);font-size:11px;letter-spacing:.14em;
  text-transform:uppercase;color:var(--muted);font-weight:500}}
.lede{{color:var(--ink-2);max-width:68ch;margin:0;font-size:14px}}
section{{display:flex;flex-direction:column;gap:14px}}
.sec-head{{display:flex;flex-direction:column;gap:5px;
  border-bottom:1px solid var(--line);padding-bottom:10px}}
header .meta{{display:flex;flex-wrap:wrap;gap:6px 18px;font-family:var(--mono);
  font-size:11.5px;color:var(--muted);margin-top:12px}}
header .meta b{{color:var(--ink-2);font-weight:500}}
.strip{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
  gap:1px;background:var(--line);border:1px solid var(--line);border-radius:3px;
  overflow:hidden}}
.strip div{{background:var(--surface);padding:13px 15px;display:flex;
  flex-direction:column;gap:2px}}
.strip dt{{font-family:var(--mono);font-size:10.5px;letter-spacing:.1em;
  text-transform:uppercase;color:var(--muted)}}
.strip dd{{margin:0;font-family:var(--mono);font-size:20px;font-weight:500;
  font-variant-numeric:tabular-nums;letter-spacing:-.02em}}
.chart-box{{border:1px solid var(--line);border-radius:3px;background:var(--surface);
  padding:14px 12px 8px;overflow-x:auto}}
svg.chart{{display:block;width:100%;min-width:660px;height:auto}}
.grid{{stroke:var(--line);stroke-width:1}}
.grid.v{{stroke-dasharray:2 4;opacity:.7}}
.zero{{stroke:var(--ink-2);stroke-width:1.2}}
.tick{{fill:var(--muted);font:400 10.5px var(--mono)}}
.tick.sm{{font-size:9.5px}}
.axis-label{{fill:var(--muted);font:500 10px var(--mono);letter-spacing:.08em}}
.ln{{fill:none;stroke-width:1.05;opacity:.85}}
.ln.hi{{stroke-width:2.1;opacity:1}}
.bar.pos{{fill:var(--accent)}} .bar.neg{{fill:var(--crit)}}
.legend{{display:flex;flex-wrap:wrap;gap:6px 18px;font-family:var(--mono);font-size:11.5px;
  color:var(--ink-2)}}
.lg{{display:inline-flex;align-items:center;gap:6px}}
.lg i{{width:14px;height:3px;border-radius:1px;display:inline-block}}
.two{{display:grid;grid-template-columns:1fr;gap:16px}}
.panel{{border:1px solid var(--line);border-radius:3px;background:var(--surface);
  padding:15px 16px;display:flex;flex-direction:column;gap:10px}}
.scroll{{overflow-x:auto}}
table.mt{{border-collapse:collapse;width:100%;min-width:720px;font-size:12.5px}}
table.mt th{{font-family:var(--mono);font-size:10px;letter-spacing:.07em;
  text-transform:uppercase;color:var(--muted);font-weight:500;text-align:right;
  padding:0 8px 7px 0;border-bottom:1px solid var(--line);white-space:nowrap}}
table.mt thead th:first-child,table.mt tbody th{{text-align:left}}
table.mt tbody th{{font-family:var(--mono);font-size:12px;color:var(--ink-2);
  font-weight:500;padding:7px 10px 7px 0;border-bottom:1px solid var(--line)}}
table.mt td{{padding:7px 8px 7px 0;border-bottom:1px solid var(--line);
  font-family:var(--mono);font-variant-numeric:tabular-nums;text-align:right;
  white-space:nowrap}}
table.mt td.neg{{color:var(--crit)}}
table.mt tr.tot th,table.mt tr.tot td{{background:var(--raised);font-weight:500}}
.note{{border-left:2px solid var(--warn);padding:10px 0 10px 14px;font-size:13px;
  color:var(--ink-2)}}
.note strong{{font-family:var(--mono);font-weight:500;color:var(--ink)}}
footer{{border-top:1px solid var(--line);padding-top:16px;font-size:12.5px;
  color:var(--muted);display:flex;flex-direction:column;gap:5px}}
footer code{{font-family:var(--mono);font-size:11.5px;color:var(--ink-2)}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important;transition:none!important}}}}
</style>

<div class="wrap">
<header>
  <p class="eyebrow">us_abcm_research · r3 · weekly · 5 seed 集成</p>
  <h1>Alpha 集成分组回测</h1>
  <p class="lede">因子值 = 五个 seed 模型 alpha 头输出的均值。每年取当年 walk-forward
  模型的 serving 输出，跨年拼成 2019–2026 连续序列，按得分分 20 组等权持有，
  以纳斯达克综合指数为基准。</p>
  <div class="meta">
    <span>调仓 <b>T0 出信号 · T+1 收盘</b></span>
    <span>费率 <b>单边 0.0015</b></span>
    <span>基准 <b>^IXIC</b></span>
    <span>SPEC <b>0.3.42</b></span>
  </div>
</header>

<section>
  <div class="sec-head"><p class="eyebrow">摘要</p><h2>关键定值</h2>
    <p class="lede">下列取自 {esc(MODE_LABEL.get(modes[0], modes[0]))} 档全期。</p></div>
  <dl class="strip">
    <div><dt>多空年化</dt><dd>{fmt(hs.get('ann_return'), 'pct')}</dd></div>
    <div><dt>多空夏普</dt><dd>{fmt(hs.get('sharpe'), 'num')}</dd></div>
    <div><dt>多空回撤</dt><dd>{fmt(hs.get('max_drawdown'), 'pct')}</dd></div>
    <div><dt>纳指年化</dt><dd>{fmt(hs.get('bench_ann_return'), 'pct')}</dd></div>
    <div><dt>超额年化</dt><dd>{fmt(hs.get('excess_ann_return'), 'pct')}</dd></div>
    <div><dt>期数</dt><dd>{fmt(hs.get('periods'), 'int')}</dd></div>
  </dl>
</section>
{''.join(sections)}
<footer>
  <span>口径沿用 <code>train_r1.py</code> 内 SPEC 锁定的分组诊断：每 5 / 10 交易日出信号，
  T0 出信号、T+1 收盘建仓，持有收盘到收盘，组内等权，费率按 turnover 事件扣单边 0.0015
  （首期全额建仓、中间取 |新权重 − 漂移后旧权重|、末期全额清仓）。</span>
  <span>因子值取 5 个 seed 的 <code>alpha_pred</code> 均值（<code>nanmean</code>，
  个别 seed 缺格不拖累整格）；各年使用当年模型的 serving 输出。</span>
  <span>基准 <code>^IXIC</code> 取自 <code>fmp_global_benchmark_dividend_adjusted_eod_1d_close</code>，
  股息调整口径，与组合所用 <code>close_adj</code> 全收益价可比。夏普与信息比未扣无风险利率。</span>
</footer>
</div>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--result-dir", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    d = Path(args.result_dir)
    summary = json.loads((d / "summary.json").read_text(encoding="utf-8"))
    Path(args.output).write_text(build(d, summary), encoding="utf-8")
    print(f"写出 {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

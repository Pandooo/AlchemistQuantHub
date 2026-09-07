#!/usr/bin/env python3
"""把四个股票池的向量化回测产物渲染成单文件 HTML 报告。

组织结构按**可投资性**排序: 全市场 → 纳斯达克板块 → 半导体行业 → S&P 500。
这个顺序不是任意编号, 它本身是论点 —— 多空年化沿它单调衰减。

图表全部内联 SVG 手绘, 不引外部库。
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

import numpy as np
import pandas as pd

ORDER = ["all", "nasdaq", "semi", "sp500"]
SERIES = {
    "top30_long": ("多头 30", "var(--good)"),
    "top30_short": ("空头 30", "var(--crit)"),
    "top30_long_short": ("多空", "var(--accent)"),
    "^IXIC": ("纳指 ^IXIC", "var(--muted)"),
}
METRICS = [
    ("ann_return", "年化"), ("ann_vol", "波动"), ("sharpe", "夏普"),
    ("max_drawdown", "最大回撤"), ("win_rate", "胜率"), ("periods", "期数"),
]


def esc(x) -> str:
    return html.escape(str(x))


def pct(v, nd=2):
    return "—" if v is None or not np.isfinite(v) else f"{v:+.{nd}%}"


def num(v, nd=2):
    return "—" if v is None or not np.isfinite(v) else f"{v:+.{nd}f}"


def svg_lines(series: dict[str, tuple[pd.Series, str]], *, w=760, h=280, logy=True) -> str:
    L, R, T, B = 54, 14, 14, 30
    x0, x1, y0, y1 = L, w - R, h - B, T
    idx = sorted({t for s, _ in series.values() for t in s.index})
    if not idx:
        return "<p>无数据</p>"
    t0, t1 = idx[0].value, idx[-1].value
    vals = np.concatenate([s.dropna().to_numpy(dtype="float64") for s, _ in series.values()])
    vals = vals[np.isfinite(vals) & (vals > 0)] if logy else vals[np.isfinite(vals)]
    if not len(vals):
        return "<p>无数据</p>"
    f = np.log if logy else (lambda z: z)
    lo, hi = float(f(vals.min())), float(f(vals.max()))
    pad = (hi - lo) * 0.07 or 0.07
    lo, hi = lo - pad, hi + pad
    px = lambda ts: x0 + (x1 - x0) * (ts.value - t0) / ((t1 - t0) or 1)
    py = lambda v: y0 - (y0 - y1) * (float(f(max(v, 1e-9) if logy else v)) - lo) / ((hi - lo) or 1)

    out = [f'<svg viewBox="0 0 {w} {h}" role="img" class="chart">']
    for i in range(5):
        vv = lo + (hi - lo) * i / 4
        real = float(np.exp(vv)) if logy else vv
        y = py(real)
        out.append(f'<line class="grid" x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}"/>')
        out.append(f'<text class="tick" x="{x0-6}" y="{y+3.5:.1f}" text-anchor="end">{real:.2f}</text>')
    for yr in sorted({t.year for t in idx}):
        first = next(t for t in idx if t.year == yr)
        x = px(first)
        out.append(f'<line class="grid v" x1="{x:.1f}" y1="{y1}" x2="{x:.1f}" y2="{y0}"/>')
        out.append(f'<text class="tick" x="{x:.1f}" y="{y0+15}" text-anchor="middle">{yr}</text>')
    out.append(f'<line class="axis" x1="{x0}" y1="{py(1.0):.1f}" x2="{x1}" y2="{py(1.0):.1f}"/>')
    for label, (s, color) in series.items():
        s = s.dropna()
        if s.empty:
            continue
        pts = " ".join(f"{px(t):.1f},{py(v):.1f}" for t, v in s.items())
        out.append(f'<polyline class="ln" points="{pts}" style="stroke:{color}"/>')
    out.append("</svg>")
    return "".join(out)


def svg_bars(labels, values, *, w=760, h=200, hl=()) -> str:
    L, R, T, B = 54, 14, 12, 26
    x0, x1, y0, y1 = L, w - R, h - B, T
    v = [x if np.isfinite(x) else 0.0 for x in values]
    lo, hi = min(0.0, min(v)), max(0.0, max(v))
    pad = (hi - lo) * 0.1 or 0.1
    lo, hi = lo - pad, hi + pad
    py = lambda z: y0 - (y0 - y1) * (z - lo) / ((hi - lo) or 1)
    slot = (x1 - x0) / len(v)
    bw = slot * 0.68
    out = [f'<svg viewBox="0 0 {w} {h}" role="img" class="chart">']
    for i in range(5):
        vv = lo + (hi - lo) * i / 4
        y = py(vv)
        out.append(f'<line class="grid" x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}"/>')
        out.append(f'<text class="tick" x="{x0-6}" y="{y+3.5:.1f}" text-anchor="end">{vv:+.0%}</text>')
    yz = py(0.0)
    out.append(f'<line class="axis" x1="{x0}" y1="{yz:.1f}" x2="{x1}" y2="{yz:.1f}"/>')
    for i, (lab, val) in enumerate(zip(labels, v, strict=True)):
        cx = x0 + slot * (i + 0.5)
        top, bot = (py(val), yz) if val >= 0 else (yz, py(val))
        cls = "bar hl" if lab in hl else ("bar pos" if val >= 0 else "bar neg")
        out.append(f'<rect class="{cls}" x="{cx-bw/2:.1f}" y="{top:.1f}" '
                   f'width="{bw:.1f}" height="{max(bot-top,0.8):.1f}"/>')
        if i % 2 == 0:
            out.append(f'<text class="tick sm" x="{cx:.1f}" y="{y0+14}" text-anchor="middle">{esc(lab)}</text>')
    out.append("</svg>")
    return "".join(out)


def build(d: Path) -> str:
    meta = json.loads((d / "summary.json").read_text(encoding="utf-8"))
    S = {t: pd.read_parquet(d / f"{t}__summary.parquet") for t in ORDER}
    NAV = {t: pd.read_parquet(d / f"{t}__portfolio_nav.parquet") for t in ORDER}
    BY = {t: pd.read_parquet(d / f"{t}__summary_by_year.parquet") for t in ORDER}

    # 论点条: 多空年化沿可投资性衰减
    ls = [float(S[t].loc["top30_long_short", "ann_return"]) for t in ORDER]
    thesis = svg_bars([meta[t]["label"] for t in ORDER], ls, h=170,
                      hl=(meta["sp500"]["label"],))

    blocks = []
    for t in ORDER:
        m, s, nav = meta[t], S[t], NAV[t]
        gs = [float(s.loc[f"G{i:02d}", "ann_return"]) for i in range(1, 21)]
        chart_g = svg_bars([f"G{i:02d}" for i in range(1, 21)], gs, h=185,
                           hl=("G01", "G20"))
        chart_n = svg_lines({lab: (nav[k], col) for k, (lab, col) in SERIES.items() if k in nav.columns})
        rows = []
        for k, (lab, _) in SERIES.items():
            if k not in s.index:
                continue
            r = s.loc[k]
            cells = "".join(
                f'<td class="n{" neg" if isinstance(r.get(key), float) and np.isfinite(r.get(key)) and r.get(key) < 0 and key != "periods" else ""}">'
                f'{(f"{int(r[key])}" if key == "periods" else (num(r.get(key)) if key == "sharpe" else pct(r.get(key))))}</td>'
                for key, _ in METRICS)
            rows.append(f"<tr><th>{esc(lab)}</th>{cells}</tr>")
        head = "".join(f"<th>{esc(l)}</th>" for _, l in METRICS)
        legend = "".join(f'<span class="lg"><i style="background:{c}"></i>{esc(l)}</span>'
                         for _, (l, c) in SERIES.items())
        sp = m["group_monotonicity_spearman"]
        verdict = ("多空为负 — 因子在该池内方向相反" if ls[ORDER.index(t)] < 0
                   else "多空为正, 但排序能力弱" if abs(sp) < 0.35
                   else "多空为正且分组有一定单调性")
        blocks.append(f"""
<section>
  <div class="sec-head">
    <p class="eyebrow">{esc(m['label'])} · 逐期可选 {m['eligible_median']:,} 只 · {m['periods']} 期</p>
    <h2>{esc(m['label'])}</h2>
    <p class="lede">分组单调性 Spearman <b>{sp:+.3f}</b> · {esc(verdict)}</p>
  </div>
  <div class="grid2">
    <div class="panel">
      <h3>20 组年化收益</h3>
      <div class="chart-box">{chart_g}</div>
      <p class="cap">若因子有排序能力, 柱高应自 G01 向 G20 递增。首末两组着重色。</p>
    </div>
    <div class="panel">
      <h3>净值 (对数轴)</h3>
      <div class="legend">{legend}</div>
      <div class="chart-box">{chart_n}</div>
      <p class="cap">多头/空头各固定 30 只等权; 多空按做空实现 0.5·多 − 0.5·空。</p>
    </div>
  </div>
  <div class="scroll"><table class="mt">
    <thead><tr><th>组合</th>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>
</section>""")

    m0 = meta["all"]
    return f"""<title>四池因子分组回测</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Serif:wght@500;600&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<style>
:root {{
  --ground:#f6f7f9; --surface:#fff; --raised:#eef1f5;
  --ink:#141a22; --ink-2:#3d4855; --muted:#5b6672; --line:#d8dee6;
  --accent:#1d6fa5; --good:#177a5a; --warn:#a8621a; --crit:#a8321a;
  --serif:"IBM Plex Serif",Georgia,serif;
  --sans:"IBM Plex Sans",system-ui,-apple-system,sans-serif;
  --mono:"IBM Plex Mono",ui-monospace,Menlo,monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --ground:#101519; --surface:#171d24; --raised:#1f262f;
    --ink:#e6ebf0; --ink-2:#b3bec9; --muted:#8b97a3; --line:#2c353f;
    --accent:#4fa3d6; --good:#3ea882; --warn:#d08a3e; --crit:#d2664c;
  }}
}}
:root[data-theme="dark"] {{
  --ground:#101519; --surface:#171d24; --raised:#1f262f;
  --ink:#e6ebf0; --ink-2:#b3bec9; --muted:#8b97a3; --line:#2c353f;
  --accent:#4fa3d6; --good:#3ea882; --warn:#d08a3e; --crit:#d2664c;
}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--ground);color:var(--ink);font-family:var(--sans);
  font-size:15px;line-height:1.6;-webkit-font-smoothing:antialiased}}
.wrap{{max-width:1020px;margin:0 auto;padding:42px 24px 70px;display:flex;flex-direction:column;gap:36px}}
h1,h2,h3{{font-family:var(--serif);font-weight:600;text-wrap:balance;margin:0}}
h1{{font-size:32px;letter-spacing:-.015em;line-height:1.2}}
h2{{font-size:19px}} h3{{font-size:14px;font-family:var(--sans);font-weight:600}}
.eyebrow{{font-family:var(--mono);font-size:10.5px;letter-spacing:.13em;text-transform:uppercase;
  color:var(--muted);font-weight:500;margin:0}}
.lede{{color:var(--ink-2);max-width:70ch;margin:0;font-size:13.5px}}
.cap{{color:var(--muted);font-size:12px;margin:0}}
section{{display:flex;flex-direction:column;gap:14px}}
.sec-head{{display:flex;flex-direction:column;gap:5px;border-bottom:1px solid var(--line);padding-bottom:10px}}
.strip{{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:1px;
  background:var(--line);border:1px solid var(--line);border-radius:3px;overflow:hidden}}
.strip div{{background:var(--surface);padding:13px 15px;display:flex;flex-direction:column;gap:2px}}
.strip dt{{font-family:var(--mono);font-size:10px;letter-spacing:.09em;text-transform:uppercase;color:var(--muted)}}
.strip dd{{margin:0;font-family:var(--mono);font-size:19px;font-weight:500;font-variant-numeric:tabular-nums}}
.strip dd.neg{{color:var(--crit)}} .strip dd.pos{{color:var(--good)}}
.grid2{{display:grid;grid-template-columns:1fr;gap:16px}}
@media(min-width:860px){{.grid2{{grid-template-columns:1fr 1fr}}}}
.panel{{border:1px solid var(--line);border-radius:3px;background:var(--surface);padding:14px 15px;
  display:flex;flex-direction:column;gap:9px}}
.chart-box{{overflow-x:auto}}
svg.chart{{display:block;width:100%;min-width:420px;height:auto}}
.grid{{stroke:var(--line);stroke-width:1}} .grid.v{{stroke-dasharray:2 4;opacity:.6}}
.axis{{stroke:var(--ink-2);stroke-width:1.2}}
.tick{{fill:var(--muted);font:400 10px var(--mono)}} .tick.sm{{font-size:9px}}
.ln{{fill:none;stroke-width:1.7}}
.bar.pos{{fill:var(--accent)}} .bar.neg{{fill:var(--crit)}} .bar.hl{{fill:var(--warn)}}
.legend{{display:flex;flex-wrap:wrap;gap:5px 14px;font-family:var(--mono);font-size:10.5px;color:var(--ink-2)}}
.lg{{display:inline-flex;align-items:center;gap:5px}}
.lg i{{width:13px;height:3px;border-radius:1px;display:inline-block}}
.scroll{{overflow-x:auto;border:1px solid var(--line);border-radius:3px;background:var(--surface)}}
table.mt{{border-collapse:collapse;width:100%;min-width:560px;font-size:12.5px}}
table.mt th{{font-family:var(--mono);font-size:9.5px;letter-spacing:.07em;text-transform:uppercase;
  color:var(--muted);font-weight:500;text-align:right;padding:8px 9px 7px 0;border-bottom:1px solid var(--line);white-space:nowrap}}
table.mt thead th:first-child,table.mt tbody th{{text-align:left;padding-left:12px}}
table.mt tbody th{{font-size:12px;color:var(--ink-2);font-weight:500;font-family:var(--sans)}}
table.mt td{{padding:8px 9px 8px 0;border-bottom:1px solid var(--line);font-family:var(--mono);
  font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}}
table.mt td.neg{{color:var(--crit)}}
.note{{border-left:2px solid var(--warn);padding:11px 0 11px 14px;font-size:13px;color:var(--ink-2)}}
.note strong{{font-family:var(--mono);font-weight:500;color:var(--ink)}}
footer{{border-top:1px solid var(--line);padding-top:16px;font-size:12px;color:var(--muted);
  display:flex;flex-direction:column;gap:5px}}
footer code{{font-family:var(--mono);font-size:11px;color:var(--ink-2)}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important;transition:none!important}}}}
</style>

<div class="wrap">
<header>
  <p class="eyebrow">us_abcm_research · 5 seed 集成 · 2020-01-01 起 · NET 单边 0.0015</p>
  <h1>四池因子分组回测</h1>
  <p class="lede">同一因子值, 只换股票池。四个池按<b>可投资性</b>从低到高排列 ——
  全市场含大量微盘, S&amp;P 500 全是可交易大盘股。多空年化沿这个方向单调衰减,
  这是本报告的主要发现。</p>
</header>

<section>
  <div class="sec-head"><p class="eyebrow">主要发现</p>
    <h2>可投资性越高, 因子越失效</h2>
    <p class="lede">下图为各池"多头 30 − 空头 30"的年化收益。S&amp;P 500 一列着重标出:
    在真正可投资的大盘股里, 多空为负 —— 因子方向是反的。</p></div>
  <div class="panel"><div class="chart-box">{thesis}</div></div>
  <dl class="strip">
    {''.join(f'<div><dt>{esc(meta[t]["label"])}</dt>'
             f'<dd class="{"neg" if ls[i] < 0 else "pos"}">{ls[i]:+.1%}</dd></div>'
             for i, t in enumerate(ORDER))}
  </dl>
  <p class="note"><strong>为什么</strong>会这样: 全市场的多空收益来自从 4,170 只里挑最极端的
  30 只, 靠的是微盘极端值的分离而非选股。池子越干净、可选标的越少 (半导体仅 80 只),
  "最高 30 / 最低 30" 就越接近取整个池子, 两腿重叠 → 多空归零。</p>
</section>

{''.join(blocks)}

<footer>
  <span>口径: T0 出信号、T+1 收盘建仓 (P13); 每周最后一个交易日出信号; 组内等权;
  费率单边 0.0015 按换手事件扣, 所有净值/年化/回撤为 <code>NET</code>。</span>
  <span>因子值 = 5 个 seed 模型 alpha 头输出的均值, 各年取当年 walk-forward 模型的 serving 输出。
  已剔除 6 只复权价存在未调整尺度台阶的标的 (ASTI/CYRN/JE/SNMP/XTKG/ZSAN)。</span>
  <span>S&amp;P 500 用 <code>historical-sp500-constituent</code> 变更史反推 <b>PIT 成分</b>,
  非当前 503 只 —— 2020-01-02 与当前成分交集仅 408 只, 直接用当前成分会引入幸存者偏差。
  半导体池为 <code>industry == Semiconductors</code> 行业代理, <b>不是</b> 费城半导体指数成分。</span>
  <span>引擎: <code>quant_core.factor.vector_backtest</code> (向量化, 四池共 1.4–2.6 秒);
  评分侧复用 A 股同一套预处理/分组/调度组件。</span>
</footer>
</div>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--result-dir", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    Path(args.output).write_text(build(Path(args.result_dir)), encoding="utf-8")
    print(f"写出 {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

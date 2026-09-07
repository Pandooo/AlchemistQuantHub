#!/usr/bin/env python3
"""把 S&P500 多头分析渲染成 HTML 报告。

用法: python render_sp500_long_report.py --input <dir>/viz_payload.json --output <file>.html
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

W, H = 940, 330
PAD_L, PAD_R, PAD_T, PAD_B = 58, 14, 14, 30


def nav_chart(series: dict[str, tuple[list[str], list[float], str]], log: bool = False) -> str:
    values = [v for _, vs, _ in series.values() for v in vs if v > 0]
    lo, hi = min(values), max(values)
    n = max(len(vs) for _, vs, _ in series.values())
    span = (math.log10(hi) - math.log10(lo)) if log else (hi - lo)
    span = span or 1.0

    def sx(i: int) -> float:
        return PAD_L + (W - PAD_L - PAD_R) * (i / max(n - 1, 1))

    def sy(v: float) -> float:
        t = ((math.log10(max(v, lo)) - math.log10(lo)) / span) if log else ((v - lo) / span)
        return H - PAD_B - (H - PAD_T - PAD_B) * t

    ticks = []
    if log:
        e = math.floor(math.log10(lo))
        while 10.0 ** e <= hi * 1.05:
            for m in (1, 2, 5):
                if lo * 0.95 <= m * 10.0 ** e <= hi * 1.05:
                    ticks.append(m * 10.0 ** e)
            e += 1
    else:
        ticks = [lo + span * f for f in (0, .25, .5, .75, 1)]

    p = [f'<svg viewBox="0 0 {W} {H}" role="img" preserveAspectRatio="xMidYMid meet">']
    for t in ticks:
        y = sy(t)
        p.append(f'<line class="grid" x1="{PAD_L}" y1="{y:.1f}" x2="{W-PAD_R}" y2="{y:.1f}"/>'
                 f'<text class="tick" x="{PAD_L-7}" y="{y+3.5:.1f}" text-anchor="end">{t:.2f}x</text>')
    if lo <= 1.0 <= hi:
        p.append(f'<line class="base" x1="{PAD_L}" y1="{sy(1.0):.1f}" x2="{W-PAD_R}" y2="{sy(1.0):.1f}"/>')
    dates = next(iter(series.values()))[0]
    for f in (0, .25, .5, .75, 1.0):
        i = int(f * (n - 1))
        p.append(f'<text class="tick" x="{sx(i):.1f}" y="{H-PAD_B+18}" text-anchor="middle">'
                 f'{dates[min(i,len(dates)-1)][:7]}</text>')
    for label, (_, vs, color) in series.items():
        d = " ".join(f"{'M' if i==0 else 'L'}{sx(i):.1f},{sy(v):.1f}"
                     for i, v in enumerate(vs) if v > 0)
        p.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2" '
                 f'stroke-linejoin="round"><title>{label}</title></path>')
    p.append("</svg>")
    return "".join(p)


def bar_chart(values: list[float], labels: list[str], colors: list[str],
              width: int = 940, height: int = 250, pct: bool = True) -> str:
    pad_l, pad_b, pad_t = 52, 32, 12
    lo, hi = min(values + [0.0]), max(values + [0.0])
    span = (hi - lo) or 1.0

    def sy(v: float) -> float:
        return height - pad_b - (height - pad_b - pad_t) * ((v - lo) / span)

    slot = (width - pad_l - 12) / len(values)
    bw = slot * 0.66
    p = [f'<svg viewBox="0 0 {width} {height}" role="img" preserveAspectRatio="xMidYMid meet">']
    for f in (0, .25, .5, .75, 1.0):
        v = lo + span * f
        y = sy(v)
        lbl = f"{v*100:.0f}%" if pct else f"{v:.2f}"
        p.append(f'<line class="grid" x1="{pad_l}" y1="{y:.1f}" x2="{width-8}" y2="{y:.1f}"/>'
                 f'<text class="tick" x="{pad_l-7}" y="{y+3.5:.1f}" text-anchor="end">{lbl}</text>')
    p.append(f'<line class="base" x1="{pad_l}" y1="{sy(0):.1f}" x2="{width-8}" y2="{sy(0):.1f}"/>')
    for i, (v, lab, col) in enumerate(zip(values, labels, colors)):
        x = pad_l + slot * i + (slot - bw) / 2
        y, h = sy(max(v, 0.0)), abs(sy(v) - sy(0.0))
        p.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{max(h,1):.1f}" fill="{col}" rx="1.5"/>')
        p.append(f'<text class="tick" x="{x+bw/2:.1f}" y="{height-pad_b+16}" text-anchor="middle">{lab}</text>')
    p.append("</svg>")
    return "".join(p)


def pct(x: float) -> str:
    return f"{x*100:+,.2f}%"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    a = ap.parse_args()
    d = json.loads(Path(a.input).read_text(encoding="utf-8"))

    FACTOR, BENCH, EQW = "var(--factor)", "var(--bench)", "var(--eqw)"
    sp_dates = list(d["sp500"]["nav_long"].keys())
    eq_dates = list(d["eqw_bench"].keys())
    charts = {
        "sp500_nav": nav_chart({
            "因子多头 30 只": (sp_dates, list(d["sp500"]["nav_long"].values()), FACTOR),
            "S&P500 域内等权": (eq_dates, list(d["eqw_bench"].values()), EQW),
            "^IXIC 纳斯达克": (list(d["sp500"]["nav_bench"].keys()),
                            list(d["sp500"]["nav_bench"].values()), BENCH),
        }),
        "all_nav": nav_chart({
            "因子多头 30 只": (list(d["all_market"]["nav_long"].keys()),
                            list(d["all_market"]["nav_long"].values()), FACTOR),
            "^IXIC 纳斯达克": (list(d["all_market"]["nav_bench"].keys()),
                            list(d["all_market"]["nav_bench"].values()), BENCH),
        }),
    }
    years = sorted(set(d["sp500"]["yearly"]) & set(d["eqw_yearly"]))
    excess = [d["sp500"]["yearly"][y]["total_return"] - d["eqw_yearly"][y] for y in years]
    charts["excess"] = bar_chart(
        excess, years,
        ["var(--ok)" if e > 0 else "var(--alert)" for e in excess], height=230)
    charts["groups_all"] = bar_chart(
        d["all_market"]["groups"], [f"{i+1:02d}" for i in range(20)],
        [FACTOR] * 20, height=210)
    charts["groups_sp"] = bar_chart(
        d["sp500"]["groups"], [f"{i+1:02d}" for i in range(20)],
        [FACTOR] * 20, height=210)

    rows = "\n".join(
        f"<tr><td class='m'>{y}</td>"
        f"<td class='num'>{pct(d['sp500']['yearly'][y]['total_return'])}</td>"
        f"<td class='num'>{pct(d['eqw_yearly'][y])}</td>"
        f"<td class='num strong' style='color:{'var(--ok)' if e>0 else 'var(--alert)'}'>{pct(e)}</td>"
        f"<td class='num'>{d['sp500']['yearly'][y]['sharpe']:.2f}</td>"
        f"<td class='num'>{pct(d['sp500']['yearly'][y]['max_drawdown'])}</td></tr>"
        for y, e in zip(years, excess))

    L, S = d["all_market"]["legs"]["long"], d["sp500"]["legs"]["long"]
    Path(a.output).write_text(TEMPLATE.format(
        rows=rows, **{k: v for k, v in charts.items()},
        all_total=pct(L["total_return"]), all_ann=pct(L["ann_return"]),
        all_sharpe=f"{L['sharpe']:.2f}", all_dd=pct(L["max_drawdown"]),
        sp_total=pct(S["total_return"]), sp_ann=pct(S["ann_return"]),
        sp_sharpe=f"{S['sharpe']:.2f}", sp_dd=pct(S["max_drawdown"]),
        sp_pool=f"{d['sp500']['eligible']:.0f}", all_pool=f"{d['all_market']['eligible']:.0f}",
    ), encoding="utf-8")
    print(f"写出 {a.output}")
    return 0


TEMPLATE = """<title>因子在标普内失效</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,400;6..72,600&family=Public+Sans:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap">
<style>
:root {{
  --ground:#F2F4F7; --surface:#FFFFFF; --ink:#171A1F; --muted:#596273; --hair:#DCE0E8;
  --factor:#2D4A8A; --bench:#A07A2C; --eqw:#6B7280; --alert:#A6342C; --ok:#2C6B4F;
  --serif:"Newsreader",Georgia,serif; --sans:"Public Sans",-apple-system,sans-serif;
  --mono:"JetBrains Mono",ui-monospace,Menlo,monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --ground:#101318; --surface:#191D24; --ink:#E4E8EF; --muted:#8A93A3; --hair:#282E38;
    --factor:#7B9BE0; --bench:#D8AC5A; --eqw:#9AA3B2; --alert:#E0776B; --ok:#63BE93;
  }}
}}
:root[data-theme="dark"] {{
  --ground:#101318; --surface:#191D24; --ink:#E4E8EF; --muted:#8A93A3; --hair:#282E38;
  --factor:#7B9BE0; --bench:#D8AC5A; --eqw:#9AA3B2; --alert:#E0776B; --ok:#63BE93;
}}
body {{ background:var(--ground); color:var(--ink); font-family:var(--sans); line-height:1.6;
  -webkit-font-smoothing:antialiased; }}
.wrap {{ max-width:1020px; margin:0 auto; padding:42px 22px 70px; }}
h1 {{ font-family:var(--serif); font-weight:600; font-size:2.1rem; line-height:1.15;
  margin:0 0 12px; letter-spacing:-.015em; text-wrap:balance; }}
h2 {{ font-family:var(--serif); font-weight:600; font-size:1.3rem; margin:0 0 6px; text-wrap:balance; }}
.eyebrow {{ font-family:var(--mono); font-size:.68rem; letter-spacing:.15em; text-transform:uppercase;
  color:var(--muted); margin:0 0 12px; }}
.lede {{ font-size:1.06rem; color:var(--muted); max-width:66ch; margin:0; }}
section {{ margin-top:42px; }}
.sub {{ color:var(--muted); font-size:.9rem; margin:0 0 16px; max-width:74ch; }}
.card {{ background:var(--surface); border:1px solid var(--hair); border-radius:9px; padding:18px 20px; }}
.verdict {{ background:var(--surface); border:1px solid var(--hair); border-left:4px solid var(--alert);
  border-radius:9px; padding:20px 22px; margin:26px 0; }}
.verdict b {{ font-family:var(--serif); font-size:1.15rem; display:block; margin-bottom:6px; }}
.grid2 {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(310px,1fr)); gap:16px; }}
.stat {{ background:var(--surface); border:1px solid var(--hair); border-radius:9px; padding:16px 18px; }}
.stat h3 {{ font-size:.78rem; font-weight:600; color:var(--muted); margin:0 0 10px;
  text-transform:uppercase; letter-spacing:.06em; }}
.stat dl {{ display:grid; grid-template-columns:auto 1fr; gap:5px 14px; margin:0; }}
.stat dt {{ font-size:.83rem; color:var(--muted); }}
.stat dd {{ margin:0; font-family:var(--mono); font-size:.9rem; text-align:right;
  font-variant-numeric:tabular-nums; }}
svg {{ width:100%; height:auto; display:block; }}
.grid {{ stroke:var(--hair); stroke-width:1; }}
.base {{ stroke:var(--muted); stroke-width:1; stroke-dasharray:3 3; opacity:.6; }}
.tick {{ font-family:var(--mono); font-size:10px; fill:var(--muted); }}
.legend {{ display:flex; gap:18px; flex-wrap:wrap; font-family:var(--mono); font-size:.73rem;
  color:var(--muted); margin:0 0 12px; }}
.legend i {{ display:inline-block; width:14px; height:2.5px; vertical-align:middle;
  margin-right:5px; border-radius:2px; }}
.scroll {{ overflow-x:auto; }}
table {{ border-collapse:collapse; width:100%; font-size:.87rem; min-width:560px; }}
th {{ font-family:var(--mono); font-weight:500; font-size:.68rem; letter-spacing:.07em;
  text-transform:uppercase; color:var(--muted); text-align:right; padding:0 11px 8px;
  border-bottom:1px solid var(--hair); white-space:nowrap; }}
th:first-child {{ text-align:left; }}
td {{ padding:8px 11px; border-bottom:1px solid var(--hair); }}
td.num {{ font-family:var(--mono); text-align:right; font-variant-numeric:tabular-nums; }}
td.strong {{ font-weight:600; }}
td.m {{ font-family:var(--mono); }}
ul {{ padding-left:18px; margin:8px 0; }} li {{ margin:6px 0; }}
code {{ font-family:var(--mono); font-size:.85em; }}
footer {{ margin-top:46px; padding-top:16px; border-top:1px solid var(--hair);
  font-size:.79rem; color:var(--muted); }}
</style>
<div class="wrap">
<p class="eyebrow">us_abcm_research · SPEC 0.4.0 · gild 重训后回测</p>
<h1>因子在全市场有效，在标普 500 里失效</h1>
<p class="lede">同一个因子、同一份价格、同一套口径，只换可投资域。
全市场多头年化 {all_ann}，标普 500 域内 {sp_ann} —— 而域内等权基准是 +12.63%。
选股超额只剩 <b>+0.57%/年</b>，且风险调整后更差。</p>

<div class="verdict">
<b>结论：这个因子的收益来自标普 500 之外的中小盘。</b>
在 500 只大盘股里选 30 只，六年半跑赢"随便等权买这 500 只"不到 4 个百分点（累计），
夏普反而从 0.75 掉到 0.62，最大回撤从 −32.67% 恶化到 −42.61%。
逐年看 7 年里 <b>4 年为负超额</b>，正超额集中在 2025（+18.53%）与 2026（+7.86%）。
</div>

<section>
<h2>两个域的多头对比</h2>
<p class="sub">口径完全一致：5 日调仓 · T0 出信号 T+1 收盘建仓 · 固定持有 30 只 · 组内等权 ·
单边千 1.5（含印花税、买卖对称）· 复权价计算净值。</p>
<div class="grid2">
<div class="stat"><h3>全市场（可选池中位 {all_pool}）</h3><dl>
<dt>总收益</dt><dd>{all_total}</dd>
<dt>年化</dt><dd>{all_ann}</dd>
<dt>Sharpe</dt><dd>{all_sharpe}</dd>
<dt>最大回撤</dt><dd>{all_dd}</dd>
</dl></div>
<div class="stat"><h3>标普 500 域（可选池中位 {sp_pool}）</h3><dl>
<dt>总收益</dt><dd>{sp_total}</dd>
<dt>年化</dt><dd>{sp_ann}</dd>
<dt>Sharpe</dt><dd>{sp_sharpe}</dd>
<dt>最大回撤</dt><dd>{sp_dd}</dd>
</dl></div>
</div>
</section>

<section>
<h2>标普 500 域内净值</h2>
<p class="sub">关键对照是<b>域内等权</b>——它回答"从这 500 只里挑 30 只，比随便等权买这 500 只强吗"。
纳斯达克指数只作背景参照，它不是这个域的合适基准。</p>
<div class="legend">
<span><i style="background:var(--factor)"></i>因子多头 30 只</span>
<span><i style="background:var(--eqw)"></i>标普 500 域内等权</span>
<span><i style="background:var(--bench)"></i>^IXIC 纳斯达克</span></div>
<div class="card">{sp500_nav}</div>
</section>

<section>
<h2>逐年超额（多头 − 域内等权）</h2>
<div class="card">{excess}</div>
<div class="card scroll" style="margin-top:14px">
<table>
<thead><tr><th>年</th><th>因子多头</th><th>域内等权</th><th>超额</th><th>Sharpe</th><th>最大回撤</th></tr></thead>
<tbody>
{rows}
</tbody></table>
</div>
</section>

<section>
<h2>分组单调性：全市场 vs 标普 500</h2>
<p class="sub">G01 = 最低分组，G20 = 最高分组，纵轴为全期总收益。
全市场的排序近乎完美（Spearman <code>+0.961</code>）；标普 500 域内只剩最高组还站得住，
中间与低分组基本无序。</p>
<div class="card">
<p style="margin:0 0 8px;font-size:.85rem;color:var(--muted)"><b>全市场</b> · 20 组</p>
{groups_all}
<p style="margin:16px 0 8px;font-size:.85rem;color:var(--muted)"><b>标普 500 域</b> · 20 组</p>
{groups_sp}
</div>
</section>

<section>
<h2>全市场多头净值（对照）</h2>
<div class="legend">
<span><i style="background:var(--factor)"></i>因子多头 30 只</span>
<span><i style="background:var(--bench)"></i>^IXIC 纳斯达克</span></div>
<div class="card">{all_nav}</div>
</section>

<section>
<h2>三条必须一起读的限制</h2>
<div class="card"><ul>
<li><b>前视偏差。</b>价格层剔除了 100 条缺陷链（复权价陈旧 8 + 未复权拆股 94），
判据用的是<b>全历史</b>统计再从全部历史剔除——实盘不可能预知哪些标的的供应商复权数据会出问题。
故上述所有结果<b>偏乐观</b>。</li>
<li><b>做空成本完全未建模。</b>本报告只谈多头正是因为这一点：全市场口径下多空的 Sharpe
被空头主导（空头贡献 82.2% 的对数收益），而融券费率、券源可得性、容量约束一概没算。
多头没有这些问题，成本就是已计入的单边千 1.5。</li>
<li><b>标普 500 成分来自 FMP 的 941 份历史快照</b>（1957-2026，按 <code>snapshot ≤ T</code> 取最近一份），
经 1201 历史代码变更区间翻译到 chain_id。312 个历史 ticker 未能匹配到链，多为 2000 年前的
早期退市成分，对 2020 年起的回测影响有限但非零。</li>
</ul></div>
</section>

<footer>
数据：gild 美股主板普通股（<code>secucategory==74 ∩ secumarket∈{{76,77,78}}</code>），
chain_id 身份轴，9,235 日 × 9,574 链，可建模池 7,335。
因子：3 seed（990203/3407/1729）alpha 头均值，2020-2026 逐年 walk-forward。
脚本：<code>exploration/sp500_long_backtest.py</code> · <code>exploration/ensemble_group_backtest.py</code>。
</footer>
</div>
"""


if __name__ == "__main__":
    raise SystemExit(main())

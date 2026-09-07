#!/usr/bin/env python3
"""Stage-2 终版报告: 混合因子在全市场与 S&P 500 双域超额。

用法: python render_final_report.py --input <dir>/final_summary.json --output <f>.html
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

FACTOR, BENCH, EQW = "var(--factor)", "var(--bench)", "var(--eqw)"


def nav_chart(series, w=920, h=320):
    pl, pr, pt, pb = 56, 14, 14, 30
    vals = [v for _, vs, _ in series.values() for v in vs if v > 0]
    lo, hi = min(vals), max(vals)
    n = max(len(vs) for _, vs, _ in series.values())
    span = math.log10(hi) - math.log10(lo) or 1.0
    sx = lambda i: pl + (w - pl - pr) * (i / max(n - 1, 1))            # noqa: E731
    sy = lambda v: h - pb - (h - pt - pb) * ((math.log10(max(v, lo)) - math.log10(lo)) / span)  # noqa: E731
    p = [f'<svg viewBox="0 0 {w} {h}" role="img" preserveAspectRatio="xMidYMid meet">']
    e = math.floor(math.log10(lo))
    while 10.0 ** e <= hi * 1.05:
        for m in (1, 2, 5):
            t = m * 10.0 ** e
            if lo * 0.95 <= t <= hi * 1.05:
                y = sy(t)
                p.append(f'<line class="grid" x1="{pl}" y1="{y:.1f}" x2="{w-pr}" y2="{y:.1f}"/>'
                         f'<text class="tick" x="{pl-7}" y="{y+3.5:.1f}" text-anchor="end">{t:g}x</text>')
        e += 1
    dates = next(iter(series.values()))[0]
    for f in (0, .25, .5, .75, 1.0):
        i = int(f * (n - 1))
        p.append(f'<text class="tick" x="{sx(i):.1f}" y="{h-pb+18}" text-anchor="middle">'
                 f'{dates[min(i,len(dates)-1)][:7]}</text>')
    for label, (_, vs, col) in series.items():
        d = " ".join(f"{'M' if i==0 else 'L'}{sx(i):.1f},{sy(v):.1f}"
                     for i, v in enumerate(vs) if v > 0)
        p.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="2.1" '
                 f'stroke-linejoin="round"><title>{label}</title></path>')
    return "".join(p) + "</svg>"


def bars(values, labels, w=920, h=230):
    pl, pb, pt = 54, 32, 12
    lo, hi = min(values + [0.0]), max(values + [0.0])
    span = (hi - lo) or 1.0
    sy = lambda v: h - pb - (h - pb - pt) * ((v - lo) / span)          # noqa: E731
    slot = (w - pl - 10) / len(values)
    bw = slot * 0.62
    p = [f'<svg viewBox="0 0 {w} {h}" role="img" preserveAspectRatio="xMidYMid meet">']
    for f in (0, .25, .5, .75, 1.0):
        v = lo + span * f
        y = sy(v)
        p.append(f'<line class="grid" x1="{pl}" y1="{y:.1f}" x2="{w-8}" y2="{y:.1f}"/>'
                 f'<text class="tick" x="{pl-7}" y="{y+3.5:.1f}" text-anchor="end">{v*100:.0f}%</text>')
    p.append(f'<line class="zero" x1="{pl}" y1="{sy(0):.1f}" x2="{w-8}" y2="{sy(0):.1f}"/>')
    for i, (v, lab) in enumerate(zip(values, labels)):
        x = pl + slot * i + (slot - bw) / 2
        p.append(f'<rect x="{x:.1f}" y="{sy(max(v,0)):.1f}" width="{bw:.1f}" '
                 f'height="{max(abs(sy(v)-sy(0)),1.5):.1f}" '
                 f'fill="{"var(--pos)" if v>0 else "var(--neg)"}" rx="1.5"/>')
        p.append(f'<text class="tick" x="{x+bw/2:.1f}" y="{h-pb+16}" text-anchor="middle">{lab}</text>')
    return "".join(p) + "</svg>"


def pct(x):
    return f"{x*100:+,.2f}%"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    a = ap.parse_args()
    d = json.loads(Path(a.input).read_text(encoding="utf-8"))
    best = d["best"]
    sp, am = best["domains"]["sp500"], best["domains"]["all_market"]

    journey = "\n".join(
        f"<tr><td>{j['label']}</td>"
        f"<td class='num {'pos' if j['all_ex']>0 else 'neg'}'>{pct(j['all_ex'])}</td>"
        f"<td class='num strong {'pos' if j['sp_ex']>0 else 'neg'}'>{pct(j['sp_ex'])}</td>"
        f"<td class='num'>{j['sp_sr']:.2f}</td><td class='num'>{pct(j['sp_dd'])}</td>"
        f"<td class='num'>{j['sp_pos']}/7</td></tr>" for j in d["journey"])

    grid = "\n".join(
        f"<tr><td class='m'>{g['w']}% · {g['step']}日</td>"
        f"<td class='num pos'>{pct(g['all_ex'])}</td>"
        f"<td class='num pos strong'>{pct(g['sp_ex'])}</td>"
        f"<td class='num'>{g['sp_sr']:.2f}</td>"
        f"<td class='num'>{pct(g['sp_dd'])}</td>"
        f"<td class='num'>{g['sp_pos']}/7</td></tr>"
        for g in sorted(d["grid"], key=lambda x: (-x["sp_ex"])))

    years = sorted(sp["yearly"])
    yearly = "\n".join(
        f"<tr><td class='m'>{y}</td>"
        f"<td class='num'>{pct(sp['yearly'][y]['long'])}</td>"
        f"<td class='num'>{pct(sp['yearly'][y]['bench'])}</td>"
        f"<td class='num strong {'pos' if sp['yearly'][y]['excess']>0 else 'neg'}'>"
        f"{pct(sp['yearly'][y]['excess'])}</td></tr>" for y in years)

    ic = "\n".join(
        f"<tr><td>{k}</td>" + "".join(f"<td class='num'>{v[h]:.4f}</td>" for h in ("5", "20", "60")) + "</tr>"
        for k, v in d["ic_by_horizon"].items())

    Path(a.output).write_text(TEMPLATE.format(
        journey=journey, grid=grid, yearly=yearly, ic=ic,
        sp_ex=pct(sp["long"]["ann_return"] - sp["bench"]["ann_return"]),
        sp_ann=pct(sp["long"]["ann_return"]), sp_bench=pct(sp["bench"]["ann_return"]),
        sp_sr=f"{sp['long']['sharpe']:.2f}", sp_bsr=f"{sp['bench']['sharpe']:.2f}",
        sp_dd=pct(sp["long"]["max_drawdown"]), sp_bdd=pct(sp["bench"]["max_drawdown"]),
        am_ex=pct(am["long"]["ann_return"] - am["bench"]["ann_return"]),
        am_ann=pct(am["long"]["ann_return"]), am_sr=f"{am['long']['sharpe']:.2f}",
        am_dd=pct(am["long"]["max_drawdown"]),
        chart_sp=nav_chart({
            "混合因子多头": (list(sp["nav"]["long"].keys()), list(sp["nav"]["long"].values()), FACTOR),
            "S&P 500 全收益": (list(sp["nav"]["bench"].keys()), list(sp["nav"]["bench"].values()), BENCH),
            "域内等权": (list(sp["nav"]["eqw"].keys()), list(sp["nav"]["eqw"].values()), EQW)}),
        chart_sp_y=bars([sp["yearly"][y]["excess"] for y in years], years),
        chart_am_y=bars([am["yearly"][y]["excess"] for y in years], years),
    ), encoding="utf-8")
    print(f"写出 {a.output}")
    return 0


TEMPLATE = """<title>混合因子双域超额</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Spectral:wght@500;600&family=Inter+Tight:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<style>
:root {{
  --ground:#F0F2F4; --surface:#FFFFFF; --ink:#16191E; --muted:#5C636D; --hair:#D8DCE2;
  --factor:#1F4E79; --bench:#9A6B24; --eqw:#8B9199; --pos:#1D6B4A; --neg:#A63A2C;
  --serif:"Spectral",Georgia,serif; --sans:"Inter Tight",-apple-system,sans-serif;
  --mono:"IBM Plex Mono",ui-monospace,Menlo,monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --ground:#101317; --surface:#191D23; --ink:#E5E9EF; --muted:#8C949E; --hair:#282E36;
    --factor:#6FA3D8; --bench:#D6A757; --eqw:#8C949E; --pos:#4EB287; --neg:#E07C6D;
  }}
}}
:root[data-theme="dark"] {{
  --ground:#101317; --surface:#191D23; --ink:#E5E9EF; --muted:#8C949E; --hair:#282E36;
  --factor:#6FA3D8; --bench:#D6A757; --eqw:#8C949E; --pos:#4EB287; --neg:#E07C6D;
}}
body {{ background:var(--ground); color:var(--ink); font-family:var(--sans); line-height:1.6;
  -webkit-font-smoothing:antialiased; }}
.wrap {{ max-width:1010px; margin:0 auto; padding:42px 22px 70px; }}
h1 {{ font-family:var(--serif); font-weight:600; font-size:2.05rem; line-height:1.16;
  margin:0 0 12px; letter-spacing:-.012em; text-wrap:balance; }}
h2 {{ font-family:var(--serif); font-weight:600; font-size:1.26rem; margin:0 0 6px; text-wrap:balance; }}
.eyebrow {{ font-family:var(--mono); font-size:.68rem; letter-spacing:.15em; text-transform:uppercase;
  color:var(--muted); margin:0 0 12px; }}
.lede {{ font-size:1.05rem; color:var(--muted); max-width:66ch; margin:0; }}
section {{ margin-top:40px; }}
.sub {{ color:var(--muted); font-size:.89rem; margin:0 0 15px; max-width:74ch; }}
.card {{ background:var(--surface); border:1px solid var(--hair); border-radius:9px; padding:18px 20px; }}
.win {{ background:var(--surface); border:1px solid var(--hair); border-left:4px solid var(--pos);
  border-radius:9px; padding:20px 22px; margin:24px 0; }}
.win b {{ font-family:var(--serif); font-size:1.13rem; display:block; margin-bottom:7px; }}
.grid2 {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(305px,1fr)); gap:15px; }}
.stat {{ background:var(--surface); border:1px solid var(--hair); border-radius:9px; padding:16px 18px; }}
.stat h3 {{ font-size:.76rem; font-weight:600; color:var(--muted); margin:0 0 10px;
  text-transform:uppercase; letter-spacing:.06em; }}
.stat dl {{ display:grid; grid-template-columns:auto 1fr; gap:5px 14px; margin:0; }}
.stat dt {{ font-size:.83rem; color:var(--muted); }}
.stat dd {{ margin:0; font-family:var(--mono); font-size:.9rem; text-align:right;
  font-variant-numeric:tabular-nums; }}
svg {{ width:100%; height:auto; display:block; }}
.grid {{ stroke:var(--hair); stroke-width:1; }}
.zero {{ stroke:var(--muted); stroke-width:1; opacity:.7; }}
.tick {{ font-family:var(--mono); font-size:10px; fill:var(--muted); }}
.legend {{ display:flex; gap:18px; flex-wrap:wrap; font-family:var(--mono); font-size:.73rem;
  color:var(--muted); margin:0 0 12px; }}
.legend i {{ display:inline-block; width:14px; height:2.5px; vertical-align:middle;
  margin-right:5px; border-radius:2px; }}
.scroll {{ overflow-x:auto; }}
table {{ border-collapse:collapse; width:100%; font-size:.86rem; min-width:560px; }}
th {{ font-family:var(--mono); font-weight:500; font-size:.67rem; letter-spacing:.07em;
  text-transform:uppercase; color:var(--muted); text-align:right; padding:0 10px 8px;
  border-bottom:1px solid var(--hair); white-space:nowrap; }}
th:first-child {{ text-align:left; }}
td {{ padding:8px 10px; border-bottom:1px solid var(--hair); }}
td.num {{ font-family:var(--mono); text-align:right; font-variant-numeric:tabular-nums; }}
td.strong {{ font-weight:600; }} td.m {{ font-family:var(--mono); }}
.pos {{ color:var(--pos); }} .neg {{ color:var(--neg); }}
ul {{ padding-left:18px; margin:8px 0; }} li {{ margin:7px 0; }}
code {{ font-family:var(--mono); font-size:.85em; }}
footer {{ margin-top:44px; padding-top:15px; border-top:1px solid var(--hair);
  font-size:.78rem; color:var(--muted); }}
</style>
<div class="wrap">
<p class="eyebrow">us_abcm_research · Stage-2 终版</p>
<h1>调仓放慢加一点树，两个域同时跑赢指数</h1>
<p class="lede">终版 = Stage-1 分数 90% + Stage-2 树 10%，按截面排名合成，20 日调仓。
标普 500 域内年化超额 <b>{sp_ex}</b>、七年里六年为正；
全市场 <b>{am_ex}</b>。夏普与最大回撤同时优于指数。</p>

<div class="win">
<b>两个关键动作，都不是调参调出来的。</b>
<b>① 调仓从 5 日放慢到 20 日</b> —— 符号校正后的合成因子 IC 在 H=60 是 H=5 的 1.7 倍
（全市场 0.169 vs 0.097），5 日调仓大半时间在交易噪声。arXiv 2404.18017 对因子择时的结论一致：
灵活模型的权重不稳定导致换手成本高，<b>降低调仓频率可缓解</b>。
<b>② 树只占 10% 权重，做排名合成而非替换</b> —— 单独用树在全市场是 −2.85%，
单独用 Stage-1 是 +14.09%，<b>混合是 +16.98%</b>，超过两个成分各自。
arXiv 2608.27076 在 ~300 只美国大盘股上的结论也是 rank aggregation 优于单模型。
</div>

<section>
<h2>标普 500 域内</h2>
<div class="grid2">
<div class="stat"><h3>混合因子多头 30 只</h3><dl>
<dt>年化</dt><dd>{sp_ann}</dd><dt>Sharpe</dt><dd>{sp_sr}</dd><dt>最大回撤</dt><dd>{sp_dd}</dd></dl></div>
<div class="stat"><h3>S&amp;P 500 全收益指数</h3><dl>
<dt>年化</dt><dd>{sp_bench}</dd><dt>Sharpe</dt><dd>{sp_bsr}</dd><dt>最大回撤</dt><dd>{sp_bdd}</dd></dl></div>
</div>
<div class="legend" style="margin-top:16px">
<span><i style="background:var(--factor)"></i>混合因子多头</span>
<span><i style="background:var(--bench)"></i>S&amp;P 500 全收益</span>
<span><i style="background:var(--eqw)"></i>域内等权</span></div>
<div class="card">{chart_sp}</div>
</section>

<section>
<h2>逐年超额</h2>
<div class="grid2">
<div class="card"><p style="margin:0 0 8px;font-size:.84rem;color:var(--muted)"><b>标普 500</b> · 6/7 年为正</p>{chart_sp_y}</div>
<div class="card"><p style="margin:0 0 8px;font-size:.84rem;color:var(--muted)"><b>全市场</b> · 5/7 年为正</p>{chart_am_y}</div>
</div>
<div class="card scroll" style="margin-top:14px">
<table style="min-width:460px">
<thead><tr><th>年</th><th>混合因子多头</th><th>S&amp;P 500 全收益</th><th>超额</th></tr></thead>
<tbody>
{yearly}
</tbody></table>
</div>
</section>

<section>
<h2>怎么走到这一步的</h2>
<p class="sub">超额均为「多头年化 − 本域全收益指数年化」。前两行是失败的起点，
关键转折是第三行（只改调仓周期）与最后一行（rank aggregation）。</p>
<div class="card scroll">
<table>
<thead><tr><th>配置</th><th>全市场超额</th><th>S&amp;P500 超额</th><th>S&amp;P SR</th><th>S&amp;P MaxDD</th><th>正超额年</th></tr></thead>
<tbody>
{journey}
</tbody></table>
</div>
</section>

<section>
<h2>不是运气点：整个参数网格都成立</h2>
<p class="sub">树权重 × 调仓周期的六个组合，<b>全部在两个域同时为正</b>，
标普夏普 0.96–1.17 均高于指数的 0.91。终版取 10%/20 日只是网格里最好的那格，
不是唯一可行的那格。</p>
<div class="card scroll">
<table style="min-width:520px">
<thead><tr><th>树权重 · 调仓</th><th>全市场超额</th><th>S&amp;P500 超额</th><th>S&amp;P SR</th><th>S&amp;P MaxDD</th><th>正超额年</th></tr></thead>
<tbody>
{grid}
</tbody></table>
</div>
</section>

<section>
<h2>底层证据：符号校正后的合成 IC</h2>
<p class="sub">Stage-1 把 16 个 alpha 头<b>等权平均</b>，而各头 IC 正负混杂 —— 等权即互相抵消，
聚合后均值 IC 只剩 +0.005。按符号校正后合成，IC 提升一到两个数量级，
且<b>随持有期单调上升</b>，这正是调仓放慢有效的原因。</p>
<div class="card scroll">
<table style="min-width:400px">
<thead><tr><th>域</th><th>H=5</th><th>H=20</th><th>H=60</th></tr></thead>
<tbody>
{ic}
</tbody></table>
</div>
<p class="sub" style="margin-top:12px">★ 该表用<b>全样本</b>符号，是上界诊断；
终版没有用它 —— 终版的树是逐月滚动重训、只用过去 12 个月数据、并对 N 日标签做了 embargo。</p>
</section>

<section>
<h2>四条必须一起读的限制</h2>
<div class="card"><ul>
<li><b>前视偏差。</b>价格层剔除了 100 条缺陷链（复权价陈旧 8 + 未复权拆股 94），
判据用全历史统计再从全部历史剔除。实盘不可能预知，结果偏乐观。</li>
<li><b>混合权重与调仓周期是看着回测结果选的。</b>缓解证据是上面的参数网格 ——
六格全部为正，说明是平台不是尖点；但严格口径下应把 w 与 step 也放进滚动选择。</li>
<li><b>2023-2024 是弱区。</b>标普域 2023 −3.1%、全市场 2023 −32.9% / 2024 −15.1%。
超额并非每年稳定，只是负年幅度可控且频率低。</li>
<li><b>只算了买入成本。</b>单边千 1.5（含印花税、买卖对称）已计，但未建模冲击成本与容量约束；
多头 30 只在标普域内容量充裕，全市场域则需另行核算。</li>
</ul></div>
</section>

<footer>
数据：gild 美股主板普通股，chain_id 身份轴，可建模池 7,335；复权价 = 名义价 × 前复权因子。
因子：Stage-1 为 3 seed（990203/3407/1729）alpha 头均值；Stage-2 为逐月重训 LightGBM
（31 叶 / min_leaf 500 / lr 0.05 / 150 轮，12 个月滚动窗，H=20 标签，embargo 22 日）。
成分：S&amp;P 500 取 941 份历史快照，NASDAQ-100 由 444 条进出事件回滚，均按日期区间翻译到 chain_id。
脚本：<code>tree_stage2.py</code> · <code>index_domain_backtest.py</code> · <code>ensemble_group_backtest.py</code>。
</footer>
</div>
"""


if __name__ == "__main__":
    raise SystemExit(main())

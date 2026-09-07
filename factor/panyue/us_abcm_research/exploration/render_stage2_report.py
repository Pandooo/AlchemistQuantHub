#!/usr/bin/env python3
"""把 Stage-2 全部实验渲染成 HTML 报告。

用法: python render_stage2_report.py --input <dir>/stage2_summary.json --output <f>.html
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def bars(values: list[float], labels: list[str], width: int = 900, height: int = 250,
         pos: str = "var(--pos)", neg: str = "var(--neg)") -> str:
    pad_l, pad_b, pad_t = 56, 34, 12
    lo, hi = min(values + [0.0]), max(values + [0.0])
    span = (hi - lo) or 1.0

    def sy(v: float) -> float:
        return height - pad_b - (height - pad_b - pad_t) * ((v - lo) / span)

    slot = (width - pad_l - 12) / len(values)
    bw = slot * 0.6
    p = [f'<svg viewBox="0 0 {width} {height}" role="img" preserveAspectRatio="xMidYMid meet">']
    for f in (0, .25, .5, .75, 1.0):
        v = lo + span * f
        y = sy(v)
        p.append(f'<line class="grid" x1="{pad_l}" y1="{y:.1f}" x2="{width-8}" y2="{y:.1f}"/>'
                 f'<text class="tick" x="{pad_l-7}" y="{y+3.5:.1f}" text-anchor="end">{v*100:.0f}%</text>')
    p.append(f'<line class="zero" x1="{pad_l}" y1="{sy(0):.1f}" x2="{width-8}" y2="{sy(0):.1f}"/>')
    for i, (v, lab) in enumerate(zip(values, labels)):
        x = pad_l + slot * i + (slot - bw) / 2
        y, h = sy(max(v, 0.0)), abs(sy(v) - sy(0.0))
        p.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{max(h,1.5):.1f}" '
                 f'fill="{pos if v>0 else neg}" rx="1.5"/>')
        p.append(f'<text class="tick" x="{x+bw/2:.1f}" y="{height-pad_b+16}" '
                 f'text-anchor="middle">{lab}</text>')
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

    order = ["stage1", "tree_cs_zscore", "tree_sp500_internal",
             "icsel_all_h20", "icsel_k20", "icsel_k10", "icsel_k6"]
    rows = []
    for tag in order:
        v = d["variants"].get(tag)
        if not v:
            continue
        am, sp = v["domains"]["all_market"], v["domains"]["sp500"]
        ax = am["long"]["ann_return"] - am["bench"]["ann_return"]
        sx = sp["long"]["ann_return"] - sp["bench"]["ann_return"]
        cls = lambda x: "pos" if x > 0 else "neg"  # noqa: E731
        rows.append(
            f"<tr><td>{v['label']}</td>"
            f"<td class='num'>{pct(am['long']['ann_return'])}</td>"
            f"<td class='num strong {cls(ax)}'>{pct(ax)}</td>"
            f"<td class='num'>{pct(sp['long']['ann_return'])}</td>"
            f"<td class='num strong {cls(sx)}'>{pct(sx)}</td>"
            f"<td class='num'>{sp['long']['sharpe']:.2f}</td>"
            f"<td class='num'>{pct(sp['long']['max_drawdown'])}</td></tr>")

    ic_rows = "\n".join(
        f"<tr><td>{k}</td><td class='num'>{v['mean']:+.4f}</td>"
        f"<td class='num'>{v['best']:.4f}</td>"
        f"<td class='num strong {'pos' if v['n']>=8 else 'neg'}'>{v['n']} / 32</td></tr>"
        for k, v in d["domain_ic"].items())

    head_rows = "\n".join(
        f"<tr><td class='m'>{h['head']}</td><td class='num'>{h['ic']:+.4f}</td>"
        f"<td class='num'>{h['min_abs']:.4f}</td></tr>" for h in d["head_ic"]["top"])

    y = d["variants"]["stage1"]["domains"]["all_market"]["yearly"]
    years = sorted(y)
    chart_stage1 = bars([y[k]["excess"] for k in years], years)
    yt = d["variants"]["tree_cs_zscore"]["domains"]["all_market"]["yearly"]
    chart_tree = bars([yt[k]["excess"] for k in years], years)
    a08 = d["alpha08_yearly"]
    chart_a08 = bars([a08[k] for k in sorted(a08)], sorted(a08), height=200)

    Path(a.output).write_text(TEMPLATE.format(
        rows="\n".join(rows), ic_rows=ic_rows, head_rows=head_rows,
        chart_stage1=chart_stage1, chart_tree=chart_tree, chart_a08=chart_a08,
        n_stable=d["head_ic"]["n_sign_stable"], n_total=d["head_ic"]["n_total"],
    ), encoding="utf-8")
    print(f"写出 {a.output}")
    return 0


TEMPLATE = """<title>Stage-2 搜索到头了</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Bitter:wght@500;600&family=Karla:wght@400;500;600&family=Roboto+Mono:wght@400;500&display=swap">
<style>
:root {{
  --ground:#ECEEF0; --surface:#FFFFFF; --ink:#14181D; --muted:#5A6169; --hair:#D5DAE0;
  --pos:#1F6B4D; --neg:#A83C2E; --accent:#35506E;
  --serif:"Bitter",Georgia,serif; --sans:"Karla",-apple-system,sans-serif;
  --mono:"Roboto Mono",ui-monospace,Menlo,monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --ground:#111418; --surface:#1A1E24; --ink:#E3E7EC; --muted:#8B939C; --hair:#2A3038;
    --pos:#4FB187; --neg:#E07A6B; --accent:#7C9BC4;
  }}
}}
:root[data-theme="dark"] {{
  --ground:#111418; --surface:#1A1E24; --ink:#E3E7EC; --muted:#8B939C; --hair:#2A3038;
  --pos:#4FB187; --neg:#E07A6B; --accent:#7C9BC4;
}}
body {{ background:var(--ground); color:var(--ink); font-family:var(--sans); line-height:1.62;
  -webkit-font-smoothing:antialiased; }}
.wrap {{ max-width:1000px; margin:0 auto; padding:40px 22px 70px; }}
h1 {{ font-family:var(--serif); font-weight:600; font-size:2rem; line-height:1.18;
  margin:0 0 12px; letter-spacing:-.01em; text-wrap:balance; }}
h2 {{ font-family:var(--serif); font-weight:600; font-size:1.24rem; margin:0 0 6px; text-wrap:balance; }}
.eyebrow {{ font-family:var(--mono); font-size:.68rem; letter-spacing:.15em; text-transform:uppercase;
  color:var(--muted); margin:0 0 12px; }}
.lede {{ font-size:1.05rem; color:var(--muted); max-width:66ch; margin:0; }}
section {{ margin-top:40px; }}
.sub {{ color:var(--muted); font-size:.9rem; margin:0 0 15px; max-width:74ch; }}
.card {{ background:var(--surface); border:1px solid var(--hair); border-radius:8px; padding:18px 20px; }}
.finding {{ background:var(--surface); border:1px solid var(--hair); border-left:4px solid var(--neg);
  border-radius:8px; padding:19px 21px; margin:24px 0; }}
.finding b {{ font-family:var(--serif); font-size:1.1rem; display:block; margin-bottom:6px; }}
.scroll {{ overflow-x:auto; }}
table {{ border-collapse:collapse; width:100%; font-size:.86rem; min-width:600px; }}
th {{ font-family:var(--mono); font-weight:500; font-size:.67rem; letter-spacing:.07em;
  text-transform:uppercase; color:var(--muted); text-align:right; padding:0 10px 8px;
  border-bottom:1px solid var(--hair); white-space:nowrap; }}
th:first-child {{ text-align:left; }}
td {{ padding:8px 10px; border-bottom:1px solid var(--hair); }}
td.num {{ font-family:var(--mono); text-align:right; font-variant-numeric:tabular-nums; }}
td.strong {{ font-weight:600; }} td.m {{ font-family:var(--mono); }}
.pos {{ color:var(--pos); }} .neg {{ color:var(--neg); }}
svg {{ width:100%; height:auto; display:block; }}
.grid {{ stroke:var(--hair); stroke-width:1; }}
.zero {{ stroke:var(--muted); stroke-width:1; opacity:.7; }}
.tick {{ font-family:var(--mono); font-size:10px; fill:var(--muted); }}
.grid2 {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:15px; }}
ul {{ padding-left:18px; margin:8px 0; }} li {{ margin:7px 0; }}
code {{ font-family:var(--mono); font-size:.85em; }}
footer {{ margin-top:44px; padding-top:15px; border-top:1px solid var(--hair);
  font-size:.78rem; color:var(--muted); }}
</style>
<div class="wrap">
<p class="eyebrow">us_abcm_research · Stage-2 选择器 · 七个变体</p>
<h1>树选不出信号里没有的东西</h1>
<p class="lede">按 SPEC §10.1 登记的设计做了 Stage-2：LightGBM 短树与 IC 线性选头，
两个训练域、四档集中度、两个持有期，共七个变体。
<b>没有一个在全市场与 S&amp;P 500 同时取得正超额。</b>
原因在诊断里已经量出来了，不在模型端。</p>

<div class="finding">
<b>根因：这批弱因子在大盘股里没有信号。</b>
32 个头对 5 日前瞻收益的 Spearman IC —— 全市场有 10 个头 |IC|&gt;0.02、最好 0.055；
<b>S&amp;P 500 里只有 2 个勉强过线、最好 0.030、均值 +0.0010</b>；NASDAQ-100 更低。
Stage-2 是选择器不是信号发生器，特征里没有的东西，任何模型都造不出来。
</div>

<section>
<h2>逐头 IC：信号在哪里，不在哪里</h2>
<div class="card scroll">
<table>
<thead><tr><th>域</th><th>32 头均值 IC</th><th>最好 |IC|</th><th>|IC| &gt; 0.02 的头数</th></tr></thead>
<tbody>
{ic_rows}
</tbody></table>
</div>
</section>

<section>
<h2>七个变体，无一达标</h2>
<p class="sub">超额 = 多头年化 − 本域全收益指数年化（全市场对 ^IXIC，S&amp;P 500 对 ^SP500TR）。
口径统一：5 日调仓 · T0 出信号 T+1 收盘建仓 · 固定 30 只 · 单边千 1.5 · 复权价计净值。</p>
<div class="card scroll">
<table>
<thead><tr><th>变体</th><th>全市场 年化</th><th>全市场 超额</th>
<th>S&amp;P500 年化</th><th>S&amp;P500 超额</th><th>S&amp;P Sharpe</th><th>S&amp;P MaxDD</th></tr></thead>
<tbody>
{rows}
</tbody></table>
</div>
<p class="sub" style="margin-top:14px">两条值得注意的规律：
<b>① 头选得越少越差</b>（top-6 / top-10 / top-20 / 约70 依次变好）—— 24 个月滚动 IC
排名噪声太大，选不出真正稳定的那几个；
<b>② IC 选头版把风险指标压得最好</b>（S&amp;P 500 Sharpe 0.82、最大回撤 −22.7%，
均优于 Stage-1 的 0.62 / −42.6%），但收益被摊薄，超额仍为负。</p>
</section>

<section>
<h2>全市场那点超额，也不稳定</h2>
<p class="sub">逐年超额 vs ^IXIC。全期看 Stage-1 +12.32%、树 +13.03% 都不错，
但拆开看<b>全部来自 2020-2022</b>，2023 年起四年里三年为负。</p>
<div class="grid2">
<div class="card"><p style="margin:0 0 8px;font-size:.84rem;color:var(--muted)"><b>Stage-1 基线</b></p>{chart_stage1}</div>
<div class="card"><p style="margin:0 0 8px;font-size:.84rem;color:var(--muted)"><b>树 H=5 全池</b></p>{chart_tree}</div>
</div>
</section>

<section>
<h2>一个真实但被埋掉的信号</h2>
<p class="sub">96 个头里有 <b>{n_stable} / {n_total}</b> 个七年同号。最强的
<code>990203/a08</code> 逐年 IC 全部为负、量级 0.03–0.07 —— 这是稳定信号，
只是 Stage-1 把 16 个头<b>等权平均</b>，正负相消，聚合后均值 IC 只剩 +0.005。</p>
<div class="card">{chart_a08}</div>
<div class="card scroll" style="margin-top:14px">
<table style="min-width:420px">
<thead><tr><th>头</th><th>七年均值 IC</th><th>逐年最小 |IC|</th></tr></thead>
<tbody>
{head_rows}
</tbody></table>
</div>
<p class="sub" style="margin-top:12px">★ <b>但这几个头是用全样本 IC 挑出来的，属前视</b>。
滚动 24 个月窗口的 top-K 选头恰恰选不中它们 —— 这正是 top-6/top-10 表现最差的原因。
「全样本稳定」不等于「实时可复现」。</p>
</section>

<section>
<h2>接下来该动哪里</h2>
<div class="card"><ul>
<li><b>不要再调 Stage-2。</b>七个变体覆盖了模型族（树 / 线性）、训练域（全池 / 域内）、
集中度（6 / 10 / 20 / 70 头）、持有期（5 / 20 日）四个维度，结论一致且与 IC 诊断吻合。
继续调超参是在拟合噪声。</li>
<li><b>Stage-1 的聚合方式要改。</b>16 头等权是把稳定的反号信号消掉的直接原因。
可在 Stage-1 训练时就对 alpha 头施加符号一致性约束，或把聚合改成可学习的加权。</li>
<li><b>大盘股需要不同的特征。</b>纯 OHLCV 的六维输入在 S&amp;P 500 里 IC 接近零。
要在大盘上做出超额，得引入基本面、分析师预期或行业结构信息 —— 这是 Stage-1 的输入问题，
不是 Stage-2 的组合问题。</li>
<li><b>先确认 2023 年后失效的原因。</b>全市场超额集中在 2020-2022，
2023 起转负。是市场结构变化（小盘/动量失效）还是模型陈旧，会决定要不要继续这条线。</li>
</ul></div>
</section>

<footer>
数据：gild 美股主板普通股，chain_id 身份轴，可建模池 7,335。
弱因子：3 seed × 32 头（16 alpha + 16 risk），2020-2026 逐年 walk-forward serving 产出。
成分：S&amp;P 500 取 <code>us_sp500_constituent</code> 941 份历史快照；
NASDAQ-100 由当前 102 只 + 444 条进出事件回滚重建，均按日期区间翻译到 chain_id。
脚本：<code>tree_stage2.py</code> · <code>ic_head_selector.py</code> · <code>index_domain_backtest.py</code>。
★ 价格层剔除的 100 条缺陷链带前视信息，全部结果偏乐观。
</footer>
</div>
"""


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""多域回测 HTML 报告: 池定义规则 + 统计 + 21 张标准图表 (base64 内嵌)。

用法: python render_multi_universe_report.py --input-dir <dir> --output <f>.html
"""

from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

ORDER = ["ndx100", "sp500", "r1000", "tmt", "value", "growth", "highdiv"]
PIT = {"ndx100": "✓", "sp500": "✓", "r1000": "✓", "tmt": "✗ 行业为当前快照",
       "value": "✓", "growth": "✓", "highdiv": "✓"}


def pct(x: float) -> str:
    return f"{x*100:+,.2f}%"


def img(path: Path) -> str:
    b = base64.b64encode(path.read_bytes()).decode("ascii")
    return f'<img src="data:image/png;base64,{b}" alt="{path.stem}" loading="lazy">'


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input-dir", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--baseline-dir", nargs="*", default=[],
                    help="同窗口基线 run 目录, 可给多个 (每个一节 A/B 对照: 超额/Sharpe/MaxDD/正年/最差年)")
    a = ap.parse_args()
    d = Path(a.input_dir)
    p = json.loads((d / "multi_universe.json").read_text(encoding="utf-8"))
    U = p["universes"]

    rules = "\n".join(
        f"<tr><td><b>{U[k]['label']}</b></td><td>{U[k]['rule']}</td>"
        f"<td class='c'>{PIT[k]}</td><td class='m'>{U[k]['bench'] or 'EQW'}</td>"
        f"<td class='num'>{U[k]['membership'].get('median_members_per_day', '—')}</td></tr>"
        for k in ORDER)

    stats = []
    for k in ORDER:
        u, L, B = U[k], U[k]["long"], U[k]["bench_stats"]
        ex = L["ann_return"] - B["ann_return"]
        pos = sum(1 for r in u["yearly"].values() if r["excess"] > 0)
        stats.append(
            f"<tr><td><b>{u['label']}</b></td>"
            f"<td class='num'>{pct(L['ann_return'])}</td><td class='num'>{pct(B['ann_return'])}</td>"
            f"<td class='num strong {'pos' if ex>0 else 'neg'}'>{pct(ex)}</td>"
            f"<td class='num'>{L['sharpe']:.2f} <span class='dim'>/ {B['sharpe']:.2f}</span></td>"
            f"<td class='num'>{pct(L['max_drawdown'])} <span class='dim'>/ {pct(B['max_drawdown'])}</span></td>"
            f"<td class='num'>{pos}/7</td></tr>")

    ab_parts = []
    for bdir in a.baseline_dir:
        bp = json.loads((Path(bdir) / "multi_universe.json").read_text(encoding="utf-8"))
        BU = bp["universes"]
        ab_rows = []
        for k in ORDER:
            n, b = U[k], BU[k]
            ne = n["long"]["ann_return"] - n["bench_stats"]["ann_return"]
            be = b["long"]["ann_return"] - b["bench_stats"]["ann_return"]
            npos = sum(1 for r in n["yearly"].values() if r["excess"] > 0)
            bpos = sum(1 for r in b["yearly"].values() if r["excess"] > 0)
            nmin = min(r["excess"] for r in n["yearly"].values())
            bmin = min(r["excess"] for r in b["yearly"].values())
            delta = ne - be  # 不叫 d: 外层 d 是 input_dir 的 Path, 曾被这里遮蔽成 float
            ab_rows.append(
                f"<tr><td><b>{n['label']}</b></td>"
                f"<td class='num'>{pct(be)}</td><td class='num'>{pct(ne)}</td>"
                f"<td class='num strong {'pos' if delta > 0 else 'neg'}'>{pct(delta)}</td>"
                f"<td class='num'>{b['long']['sharpe']:.2f} → {n['long']['sharpe']:.2f}</td>"
                f"<td class='num'>{pct(b['long']['max_drawdown'])} → {pct(n['long']['max_drawdown'])}</td>"
                f"<td class='num'>{bpos}/7 → {npos}/7</td>"
                f"<td class='num'>{pct(bmin)} → {pct(nmin)}</td></tr>")
        ab_parts.append(AB_TEMPLATE.format(rows="\n".join(ab_rows),
                                           base_desc=bp["config"].get("score_desc") or "基线"))
    ab_html = "\n".join(ab_parts)
    sections = []
    for k in ORDER:
        u, L, B = U[k], U[k]["long"], U[k]["bench_stats"]
        ex = L["ann_return"] - B["ann_return"]
        pos = sum(1 for r in u["yearly"].values() if r["excess"] > 0)
        gr = u["group_total_return"]
        mono = "单调" if all(gr[i] <= gr[i + 1] for i in range(len(gr) - 1)) else \
               f"G10 − G01 = {pct(gr[-1] - gr[0])}"
        sections.append(f"""
<section id="{k}">
<h2>{u['label']}</h2>
<p class="sub"><b>规则</b> {u['rule']}　·　<b>基准</b> {u['bench_label']}　·
成分中位 {u['membership'].get('median_members_per_day', '—')} 只／日　·
<b>超额 {pct(ex)}</b>（{pos}/7 年为正）　·　Sharpe {L['sharpe']:.2f} vs {B['sharpe']:.2f}　·
分组 G10−G01 {pct(gr[-1] - gr[0])}</p>
<div class="fig">{img(d / 'charts' / f'{k}__long_nav.png')}</div>
<div class="fig">{img(d / 'charts' / f'{k}__groups_nav.png')}</div>
<div class="fig">{img(d / 'charts' / f'{k}__annual.png')}</div>
</section>""")

    nav = " · ".join(f'<a href="#{k}">{U[k]["label"]}</a>' for k in ORDER)
    Path(a.output).write_text(TEMPLATE.format(
        rules=rules, stats="\n".join(stats), sections="\n".join(sections), nav=nav,
        n_groups=p["config"]["n_groups"], top_n=p["config"]["top_n"],
        rebalance_desc=p["config"].get("rebalance_desc") or f"{p['config'].get('step', 20)} 日调仓",
        score_desc=p["config"].get("score_desc") or "Stage-2 终版（Stage-1 90% + 树 10% 排名合成）",
        ab_section=ab_html,
    ), encoding="utf-8")
    print(f"写出 {a.output}")
    return 0


TEMPLATE = """<title>七域多头回测</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,500;8..60,600&family=Source+Sans+3:wght@400;500;600&family=Source+Code+Pro:wght@400;500&display=swap">
<style>
:root {{
  --ground:#F1F2F4; --surface:#FFFFFF; --ink:#181B20; --muted:#5B6270; --hair:#D9DDE3;
  --pos:#1E6A4A; --neg:#A4382B; --accent:#2A4F80;
  --serif:"Source Serif 4",Georgia,serif; --sans:"Source Sans 3",-apple-system,sans-serif;
  --mono:"Source Code Pro",ui-monospace,Menlo,monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --ground:#111419; --surface:#1A1E25; --ink:#E4E8EE; --muted:#8B939F; --hair:#293039;
    --pos:#52B48A; --neg:#E17B6C; --accent:#7FA4D6;
  }}
}}
:root[data-theme="dark"] {{
  --ground:#111419; --surface:#1A1E25; --ink:#E4E8EE; --muted:#8B939F; --hair:#293039;
  --pos:#52B48A; --neg:#E17B6C; --accent:#7FA4D6;
}}
body {{ background:var(--ground); color:var(--ink); font-family:var(--sans); line-height:1.6;
  -webkit-font-smoothing:antialiased; }}
.wrap {{ max-width:1180px; margin:0 auto; padding:40px 22px 70px; }}
h1 {{ font-family:var(--serif); font-weight:600; font-size:2rem; line-height:1.18;
  margin:0 0 10px; letter-spacing:-.012em; text-wrap:balance; }}
h2 {{ font-family:var(--serif); font-weight:600; font-size:1.35rem; margin:0 0 6px; }}
.eyebrow {{ font-family:var(--mono); font-size:.68rem; letter-spacing:.15em; text-transform:uppercase;
  color:var(--muted); margin:0 0 12px; }}
.lede {{ font-size:1.04rem; color:var(--muted); max-width:70ch; margin:0 0 14px; }}
nav.toc {{ font-size:.85rem; color:var(--muted); margin:0 0 6px; }}
nav.toc a {{ color:var(--accent); text-decoration:none; }}
section {{ margin-top:40px; }}
.sub {{ color:var(--muted); font-size:.88rem; margin:0 0 14px; }}
.card {{ background:var(--surface); border:1px solid var(--hair); border-radius:9px; padding:18px 20px; }}
.scroll {{ overflow-x:auto; }}
table {{ border-collapse:collapse; width:100%; font-size:.86rem; min-width:640px; }}
th {{ font-family:var(--mono); font-weight:500; font-size:.67rem; letter-spacing:.07em;
  text-transform:uppercase; color:var(--muted); text-align:right; padding:0 10px 8px;
  border-bottom:1px solid var(--hair); white-space:nowrap; }}
th:first-child, th.l {{ text-align:left; }}
td {{ padding:8px 10px; border-bottom:1px solid var(--hair); vertical-align:top; }}
td.num {{ font-family:var(--mono); text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
td.strong {{ font-weight:600; }} td.m {{ font-family:var(--mono); }} td.c {{ text-align:center; }}
.pos {{ color:var(--pos); }} .neg {{ color:var(--neg); }} .dim {{ color:var(--muted); }}
.fig {{ background:var(--surface); border:1px solid var(--hair); border-radius:9px;
  padding:10px; margin:12px 0; }}
.fig img {{ width:100%; height:auto; display:block; }}
ul {{ padding-left:18px; margin:8px 0; }} li {{ margin:7px 0; }}
code {{ font-family:var(--mono); font-size:.85em; }}
footer {{ margin-top:44px; padding-top:15px; border-top:1px solid var(--hair);
  font-size:.78rem; color:var(--muted); }}
</style>
<div class="wrap">
<p class="eyebrow">us_abcm_research · 多域多策略 · 同一因子 × 七个标的池</p>
<h1>七个历史标的池上的多头回测</h1>
<p class="lede">因子 = {score_desc}。每个池：2020 年起，
{n_groups} 组分层，多头 Top{top_n}，{rebalance_desc}，T0 出信号 T+1 收盘建仓，单边千 1.5，复权价计净值。
有标准宽基指数的池对标本域全收益指数，没有的用池内等权合成。图表沿用
<code>/auto-factor-replicate:backtest</code> 的 charts 布局与配色。</p>
<nav class="toc">跳转：{nav}</nav>

<section>
<h2>池定义规则</h2>
<p class="sub">规则来源：Russell 方法论（市值前 1000）、Fama-French 30/40/30 断点（价值/成长；
本仓库无账面价值，用盈利收益率 E/P 代理，负 EPS 按惯例剔除）、S&amp;P High Dividend / DJ Select
Dividend 的"TTM 股息率取前 N"口径。风格池全部建在 R1000 代理之内，与 ^RLV / ^RLG 同域可比，
并避免被微盘主导。arXiv 2605.20636 的 FF5+MOM 归因印证价值/成长/收益是可分离的风格暴露。</p>
<div class="card scroll">
<table>
<thead><tr><th class="l">池</th><th class="l">规则</th><th>PIT</th><th>基准</th><th>成分中位</th></tr></thead>
<tbody>
{rules}
</tbody></table>
</div>
</section>

<section>
<h2>七池汇总</h2>
<p class="sub">年化超额 = 多头年化 − 基准年化。Sharpe / MaxDD 列为「多头 / 基准」。</p>
<div class="card scroll">
<table>
<thead><tr><th class="l">池</th><th>多头年化</th><th>基准年化</th><th>超额</th><th>Sharpe</th><th>MaxDD</th><th>正超额年</th></tr></thead>
<tbody>
{stats}
</tbody></table>
</div>
</section>

{ab_section}

{sections}

<section>
<h2>必须一起读的限制</h2>
<div class="card"><ul>
<li><b>前视偏差（价格层）。</b>价格层剔除的 100 条缺陷链用全历史判据，实盘不可预知，所有结果偏乐观。</li>
<li><b>TMT 的行业标签是当前快照。</b>FMP profile 只给现在的 sector，2020 年的 TMT 成分是用今天的标签回填的，
存在幸存者/分类漂移偏差；其它六池均为 PIT 构建。</li>
<li><b>Russell 1000 是代理。</b>官方年度重构、含浮动调整；本脚本逐月按总市值取前 1000，
成分中位恰为 1000 只但与官方名单有差异。^RUI 仍是最合适的可得基准。</li>
<li><b>价值/成长用 E/P 而非 B/M。</b>Fama-French 原始定义用账面市值比；E/P 代理会把高盈利周期股归入价值、
亏损成长股整体剔除（EPS&lt;0 无法定义 E/P），与 ^RLV / ^RLG 的构成有系统差异。</li>
<li><b>高分红无长历史指数。</b>^SPDVDCC / ^DJBGIPUP 分别 2024-10 / 2023-08 起，覆盖不足；用池内等权作基准，
故其"超额"是纯选股口径，不可与其它池的指数超额直接比大小。</li>
<li><b>调仓周期与树权重是看着回测选的</b>（参数网格六格全正是缓解证据，但严格口径应放进滚动选择）。</li>
</ul></div>
</section>

<footer>
数据：gild 美股主板普通股，chain_id 身份轴，可建模池 7,335；市值/EPS 来自 gild 日行情，股息来自 gild 分红表（美元、正常现金股利，TTM 滚动），
行业来自 FMP profile 快照；成分：S&amp;P 500 941 份历史快照，NASDAQ-100 由 444 条进出事件回滚。
脚本：<code>multi_universe_backtest.py</code> · <code>render_multi_universe_charts.py</code>。
</footer>
</div>
"""

AB_TEMPLATE = """<section>
<h2>与同窗口基线的对照</h2>
<p class="sub">基线 = {base_desc}。两者用同一条合成管线、同一个起点（2020-01-02 首个信号日，含 COVID 崩盘），
只有权重不同。每格「基线 → 三方」；Δ超额 = 三方 − 基线。「最差年」是逐年超额的最小值，衡量稳定性。</p>
<div class="card scroll">
<table>
<thead><tr><th class="l">池</th><th>基线超额</th><th>三方超额</th><th>Δ超额</th><th>Sharpe</th><th>MaxDD</th><th>正超额年</th><th>最差年</th></tr></thead>
<tbody>
{rows}
</tbody></table>
</div>
</section>"""


if __name__ == "__main__":
    raise SystemExit(main())

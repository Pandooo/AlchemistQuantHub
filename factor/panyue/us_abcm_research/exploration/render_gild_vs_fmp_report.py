#!/usr/bin/env python3
"""把 gild_vs_fmp_backtest.py 的产物渲染成 HTML 报告 (含净值曲线与分组柱状图)。

用法:
    python render_gild_vs_fmp_report.py --input <dir>/gild_vs_fmp.json --output <file>.html
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

W, H = 980, 360
PAD_L, PAD_R, PAD_T, PAD_B = 62, 18, 16, 34

GILD = "var(--gild)"
FMP = "var(--fmp)"


def _log_ticks(lo: float, hi: float) -> list[float]:
    out, exp = [], math.floor(math.log10(max(lo, 1e-6)))
    while 10.0**exp <= hi * 1.05:
        for mult in (1, 3):
            value = mult * 10.0**exp
            if lo * 0.95 <= value <= hi * 1.05:
                out.append(value)
        exp += 1
    return out or [lo, hi]


def nav_chart(series: dict[str, tuple[list[str], list[float], str]], title: str) -> str:
    """series: label → (dates, navs, color)。对数轴 —— 净值跨两个数量级。"""
    all_values = [v for _, values, _ in series.values() for v in values if v > 0]
    lo, hi = min(all_values), max(all_values)
    n = max(len(values) for _, values, _ in series.values())

    def sx(i: int) -> float:
        return PAD_L + (W - PAD_L - PAD_R) * (i / max(n - 1, 1))

    def sy(v: float) -> float:
        t = (math.log10(max(v, lo)) - math.log10(lo)) / max(
            math.log10(hi) - math.log10(lo), 1e-9
        )
        return H - PAD_B - (H - PAD_T - PAD_B) * t

    parts = [
        f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{title}" '
        f'preserveAspectRatio="xMidYMid meet">'
    ]
    for value in _log_ticks(lo, hi):
        y = sy(value)
        label = f"{value:g}x" if value >= 1 else f"{value:.2g}x"
        parts.append(
            f'<line class="grid" x1="{PAD_L}" y1="{y:.1f}" x2="{W - PAD_R}" y2="{y:.1f}"/>'
            f'<text class="tick" x="{PAD_L - 8}" y="{y + 3.5:.1f}" text-anchor="end">{label}</text>'
        )
    y1 = sy(1.0)
    parts.append(
        f'<line class="base" x1="{PAD_L}" y1="{y1:.1f}" x2="{W - PAD_R}" y2="{y1:.1f}"/>'
    )

    dates = next(iter(series.values()))[0]
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        i = int(frac * (n - 1))
        parts.append(
            f'<text class="tick" x="{sx(i):.1f}" y="{H - PAD_B + 20}" '
            f'text-anchor="middle">{dates[min(i, len(dates) - 1)][:7]}</text>'
        )

    for label, (_, values, color) in series.items():
        d = " ".join(
            f"{'M' if i == 0 else 'L'}{sx(i):.1f},{sy(v):.1f}"
            for i, v in enumerate(values)
            if v > 0
        )
        parts.append(
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.9" '
            f'stroke-linejoin="round" stroke-linecap="round"><title>{label}</title></path>'
        )
    parts.append("</svg>")
    return "".join(parts)


def group_chart(fmp: list[float], gild: list[float]) -> str:
    """G01..G20 全期总收益, 两源并排。"""
    width, height = 980, 300
    pad_l, pad_b, pad_t = 52, 34, 12
    values = fmp + gild
    lo, hi = min(values + [0.0]), max(values + [0.0])
    span = hi - lo or 1.0

    def sy(v: float) -> float:
        return height - pad_b - (height - pad_b - pad_t) * ((v - lo) / span)

    slot = (width - pad_l - 14) / 20
    bar = slot * 0.36
    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="分组总收益" preserveAspectRatio="xMidYMid meet">'
    ]
    for frac in (0, 0.25, 0.5, 0.75, 1.0):
        v = lo + span * frac
        y = sy(v)
        parts.append(
            f'<line class="grid" x1="{pad_l}" y1="{y:.1f}" x2="{width - 8}" y2="{y:.1f}"/>'
            f'<text class="tick" x="{pad_l - 8}" y="{y + 3.5:.1f}" text-anchor="end">{v * 100:.0f}%</text>'
        )
    parts.append(
        f'<line class="base" x1="{pad_l}" y1="{sy(0):.1f}" x2="{width - 8}" y2="{sy(0):.1f}"/>'
    )
    for i in range(20):
        x0 = pad_l + slot * i + slot * 0.12
        for offset, (value, color) in enumerate(
            ((fmp[i], FMP), (gild[i], GILD))
        ):
            y = sy(max(value, 0.0))
            bar_h = abs(sy(value) - sy(0.0))
            parts.append(
                f'<rect x="{x0 + offset * bar:.1f}" y="{y:.1f}" width="{bar:.1f}" '
                f'height="{max(bar_h, 0.6):.1f}" fill="{color}" rx="1"/>'
            )
        parts.append(
            f'<text class="tick" x="{x0 + bar:.1f}" y="{height - pad_b + 18}" '
            f'text-anchor="middle">{i + 1:02d}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def pct(x: float) -> str:
    return f"{x * 100:+,.1f}%"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    data = json.loads(Path(args.input).read_text(encoding="utf-8"))

    mode = data["modes"]["hold_short"]
    fmp, gild = mode["fmp_excl6"], mode["gild_excl6"]
    dates = list(fmp["nav"]["long_short"].keys())

    charts = {
        "ls": nav_chart(
            {
                "FMP 多空": (dates, list(fmp["nav"]["long_short"].values()), FMP),
                "gild 多空": (dates, list(gild["nav"]["long_short"].values()), GILD),
            },
            "多空净值",
        ),
        "long": nav_chart(
            {
                "FMP 多头": (dates, list(fmp["nav"]["long"].values()), FMP),
                "gild 多头": (dates, list(gild["nav"]["long"].values()), GILD),
            },
            "多头净值",
        ),
        "short": nav_chart(
            {
                "FMP 空头组合": (dates, list(fmp["nav"]["short"].values()), FMP),
                "gild 空头组合": (dates, list(gild["nav"]["short"].values()), GILD),
            },
            "空头组合自身净值",
        ),
        "groups": group_chart(
            list(fmp["metrics"]["_groups"].values()),
            list(gild["metrics"]["_groups"].values()),
        ),
    }

    rows = []
    for mode_key, mode_label in (("hold_short", "5 日持有"), ("hold_long", "10 日持有")):
        block = data["modes"][mode_key]
        for label, name in (("fmp_excl6", "FMP"), ("gild_excl6", "gild")):
            m = block[label]["metrics"]
            rows.append(
                f"<tr><td>{mode_label}</td><td class='src {label.split('_')[0]}'>{name}</td>"
                f"<td class='num'>{pct(m['long']['total_return'])}</td>"
                f"<td class='num'>{pct(m['short']['total_return'])}</td>"
                f"<td class='num strong'>{pct(m['long_short']['total_return'])}</td>"
                f"<td class='num'>{m['long_short']['sharpe']:.2f}</td>"
                f"<td class='num'>{pct(m['long_short']['max_drawdown'])}</td>"
                f"<td class='num'>{block[label]['eligible_median']:.0f}</td></tr>"
            )
    table_rows = "\n".join(rows)

    html = TEMPLATE.format(
        table_rows=table_rows,
        chart_ls=charts["ls"],
        chart_long=charts["long"],
        chart_short=charts["short"],
        chart_groups=charts["groups"],
        covered=f"{data['gild_mapping']['covered_symbols']:,}",
        total=f"{data['gild_mapping']['total_symbols']:,}",
    )
    Path(args.output).write_text(html, encoding="utf-8")
    print(f"写出 {args.output}")
    return 0


TEMPLATE = """<title>gild 价格源迁移</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Serif:wght@500;600&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<style>
:root {{
  --ground:#F4F5F7; --surface:#FFFFFF; --ink:#1A1D23; --muted:#5C6470;
  --hair:#DDE0E6; --gild:#0E7C6B; --fmp:#B4622A; --alert:#B3352F; --ok:#2F6F4E;
  --serif:"IBM Plex Serif",Georgia,serif;
  --sans:"IBM Plex Sans",-apple-system,"Helvetica Neue",sans-serif;
  --mono:"IBM Plex Mono",ui-monospace,Menlo,monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --ground:#12151A; --surface:#1A1E25; --ink:#E6E9EE; --muted:#8B94A3;
    --hair:#2A303A; --gild:#3FBFA8; --fmp:#E0904F; --alert:#E4736C; --ok:#66C08E;
  }}
}}
:root[data-theme="dark"] {{
  --ground:#12151A; --surface:#1A1E25; --ink:#E6E9EE; --muted:#8B94A3;
  --hair:#2A303A; --gild:#3FBFA8; --fmp:#E0904F; --alert:#E4736C; --ok:#66C08E;
}}
body {{ background:var(--ground); color:var(--ink); font-family:var(--sans);
  line-height:1.62; -webkit-font-smoothing:antialiased; }}
.wrap {{ max-width:1080px; margin:0 auto; padding:44px 22px 80px; }}
h1 {{ font-family:var(--serif); font-weight:600; font-size:2.05rem; line-height:1.2;
  margin:0 0 10px; text-wrap:balance; letter-spacing:-.01em; }}
h2 {{ font-family:var(--serif); font-weight:600; font-size:1.28rem; margin:0 0 4px;
  text-wrap:balance; }}
.eyebrow {{ font-family:var(--mono); font-size:.7rem; letter-spacing:.14em;
  text-transform:uppercase; color:var(--muted); margin:0 0 14px; }}
.lede {{ font-size:1.05rem; color:var(--muted); max-width:64ch; margin:0 0 6px; }}
section {{ margin-top:44px; }}
.sub {{ color:var(--muted); font-size:.9rem; margin:0 0 18px; max-width:72ch; }}
.card {{ background:var(--surface); border:1px solid var(--hair); border-radius:10px;
  padding:20px 22px; }}
.scroll {{ overflow-x:auto; }}
table {{ border-collapse:collapse; width:100%; font-size:.88rem; min-width:660px; }}
th {{ font-family:var(--mono); font-weight:500; font-size:.7rem; letter-spacing:.08em;
  text-transform:uppercase; color:var(--muted); text-align:left;
  padding:0 12px 9px; border-bottom:1px solid var(--hair); white-space:nowrap; }}
td {{ padding:9px 12px; border-bottom:1px solid var(--hair); }}
td.num {{ font-family:var(--mono); text-align:right; font-variant-numeric:tabular-nums; }}
td.strong {{ font-weight:600; }}
td.src {{ font-family:var(--mono); font-weight:500; }}
td.src.gild {{ color:var(--gild); }} td.src.fmp {{ color:var(--fmp); }}
svg {{ width:100%; height:auto; display:block; }}
.grid {{ stroke:var(--hair); stroke-width:1; }}
.base {{ stroke:var(--muted); stroke-width:1; stroke-dasharray:3 3; opacity:.65; }}
.tick {{ font-family:var(--mono); font-size:10px; fill:var(--muted); }}
.legend {{ display:flex; gap:20px; flex-wrap:wrap; font-family:var(--mono);
  font-size:.75rem; color:var(--muted); margin:2px 0 14px; }}
.legend i {{ display:inline-block; width:15px; height:2.5px; vertical-align:middle;
  margin-right:6px; border-radius:2px; }}
.grid2 {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:18px; }}
.stat {{ background:var(--surface); border:1px solid var(--hair); border-radius:10px;
  padding:15px 17px; }}
.stat b {{ display:block; font-family:var(--mono); font-size:1.5rem; font-weight:500;
  letter-spacing:-.02em; margin-bottom:2px; }}
.stat span {{ font-size:.8rem; color:var(--muted); }}
.note {{ border-left:3px solid var(--alert); padding:12px 0 12px 16px; margin:20px 0;
  font-size:.9rem; color:var(--muted); }}
.note b {{ color:var(--ink); }}
code, .m {{ font-family:var(--mono); font-size:.86em; }}
ul {{ padding-left:19px; margin:10px 0; }} li {{ margin:6px 0; }}
.tag {{ font-family:var(--mono); font-size:.68rem; padding:2px 7px; border-radius:4px;
  border:1px solid var(--hair); color:var(--muted); white-space:nowrap; }}
footer {{ margin-top:52px; padding-top:18px; border-top:1px solid var(--hair);
  font-size:.8rem; color:var(--muted); }}
</style>
<div class="wrap">
<p class="eyebrow">us_abcm_research · 数据源迁移验证</p>
<h1>换成 gild 价格后, 同一个因子表现如何</h1>
<p class="lede">因子值、调仓时点、费率、持仓数全部不变, 只把价格源从 FMP 换成聚源。
两次回测的持仓重合率多头中位 100%、空头 96.7% —— 拿的几乎是同一批票。</p>

<section>
<h2>回测对比</h2>
<p class="sub">2020-01-02 → 2026-08-25 · 5 seed alpha 均值 · 20 分组 · 多空各固定 30 只 ·
T0 出信号 T+1 收盘建仓 · 单边千 1.5 · 基准纳斯达克综合指数。
"空头"列是空头组合**自身**的净值 (非做空收益), 越低说明选空越准。</p>
<div class="card scroll">
<table>
<thead><tr><th>持有期</th><th>价格源</th><th>多头</th><th>空头组合</th><th>多空</th>
<th>Sharpe</th><th>最大回撤</th><th>可选池</th></tr></thead>
<tbody>
{table_rows}
</tbody></table>
</div>
<div class="note"><b>这些绝对收益不可当作策略预期。</b>
多空腿按 <span class="m">0.5·r_long − 0.5·r_short</span> 逐期复利, 空头组合跌到 −99.9%
意味着做空端持续获利并滚动再投 —— 现实中受融券额度、借券成本与微盘容量约束, 做不到。
可比的是**两列之间的差**与风险指标, 不是净值本身。</div>
</section>

<section>
<h2>多空净值</h2>
<div class="legend"><span><i style="background:var(--fmp)"></i>FMP</span>
<span><i style="background:var(--gild)"></i>gild</span>
<span>对数轴 · 5 日持有</span></div>
<div class="card">{chart_ls}</div>
</section>

<section>
<h2>拆开看两条腿</h2>
<p class="sub">gild 的多头收益比 FMP <b>低</b> (+268% vs +663%), 空头组合跌得更深
(−99.99% vs −99.94%)。两边都说明 FMP 的价格缺陷在**虚增收益** —— 微盘的假上涨同时
落进多头 (虚增盈利) 和空头 (虚增亏损), 净效应是拉低夏普、放大回撤。</p>
<div class="grid2">
<div class="card"><div class="legend"><span><i style="background:var(--fmp)"></i>FMP 多头</span>
<span><i style="background:var(--gild)"></i>gild 多头</span></div>{chart_long}</div>
<div class="card"><div class="legend"><span><i style="background:var(--fmp)"></i>FMP 空头组合</span>
<span><i style="background:var(--gild)"></i>gild 空头组合</span></div>{chart_short}</div>
</div>
</section>

<section>
<h2>差异从哪来: 单只票就能决定一期</h2>
<p class="sub">逐期收益差的中位数是 <span class="m">+0.00000</span> (多头) 与
<span class="m">+0.00002</span> (空头) —— 绝大多数期两源完全一致。差异集中在极少数期,
每期由**一只**票主导。</p>
<div class="card">
<p style="margin:0 0 10px"><b>2024-12-06 空头持仓 (5 日持有期)</b></p>
<div class="scroll"><table style="min-width:420px">
<thead><tr><th>标的</th><th>FMP 期收益</th><th>gild 期收益</th><th>差</th></tr></thead>
<tbody>
<tr><td class="m">APVO</td><td class="num" style="color:var(--alert)">+3,364.3%</td>
<td class="num">−6.4%</td><td class="num strong">−3,370.7%</td></tr>
<tr><td class="m">GRI</td><td class="num">+15.58%</td><td class="num">+15.58%</td>
<td class="num">+0.005%</td></tr>
<tr><td class="m">BTCS</td><td class="num">+8.708%</td><td class="num">+8.709%</td>
<td class="num">+0.001%</td></tr>
<tr><td class="m">HWH</td><td class="num">−1.0204%</td><td class="num">−1.0204%</td>
<td class="num">1e−5%</td></tr>
</tbody></table></div>
<p class="sub" style="margin:12px 0 0">另外 29 只持仓两源一致到 1e−7。APVO (Aptevo
Therapeutics) 在 FMP 里是一次未复权的反向拆股台阶 —— 它落在**空头**book 里, 于是这一期
FMP 的空头组合被记成 +107.8%, 对做空方是灾难性亏损。</p>
</div>
</section>

<section>
<h2>分组结构</h2>
<p class="sub">G01 (最低分) → G20 (最高分) 全期总收益。gild 的中间 18 组明显更平,
两端分离更干净; FMP 的 G03/G04 各有 +115%/+104% 的凸起, 与因子单调性不符, 是噪声。
两源共同的结论没变: <b>只有两端有效, 中间无序</b>。</p>
<div class="card"><div class="legend"><span><i style="background:var(--fmp)"></i>FMP</span>
<span><i style="background:var(--gild)"></i>gild</span><span>横轴 = 分组 01–20</span></div>
{chart_groups}</div>
</section>

<section>
<h2>价格源本身的质量</h2>
<div class="grid2" style="margin-bottom:18px">
<div class="stat"><b style="color:var(--gild)">0.00 ppm</b>
<span>gild 复权后 |日收益|&gt;1000% 的比例 (清洗前 5.72 ppm)</span></div>
<div class="stat"><b>99.72%</b><span>两源复权日收益差 &lt;1% 的格子占比,
中位差 2.5e−07</span></div>
<div class="stat"><b>{covered} / {total}</b><span>score 标的中能映到 gild chain 的数量</span></div>
<div class="stat"><b>100 条</b><span>因缺陷被整链废弃 adj_factor 的链
(陈旧 8 + 未复权拆股 94)</span></div>
</div>
<p class="sub">gild 的缺陷是<b>局部且可枚举</b>的, FMP 的是<b>结构性</b>的 ——
未调整的拆股台阶与正常价格无法用阈值区分。gild 三类缺陷已全部定位并处理:</p>
<div class="card">
<ul>
<li><span class="tag">A 瞬态坏值</span> 复权表里孤立的错值 (DFNS 在 1000 与 0.0037 之间反复跳)。
复权因子只在分红拆股日阶跃、<b>永不回弹</b>, 故"偏离前后邻域而邻域彼此一致"即坏值 —— 已按此判据剔除。</li>
<li><span class="tag">B 未复权拆股</span> 复权表根本没登记该次反向拆股, 原始价台阶直接透传。
<code>cap_events</code> 修不了 (SPRB 登记 75:1 于 2025-08-07, 实际跳变 ×14.8 于 2025-10-06)。整链废弃。</li>
<li><span class="tag">C 复权价陈旧</span> 原始价在动而复权价不动 (CWBC 2023 年复权价长期钉在 12.9044)。
命中 9 条, 其中 WSO.B / MOG.B / HVT.A / TAP.A 是几乎不成交的双重股份类别。整链废弃。</li>
</ul>
</div>
<div class="note"><b>废弃这 100 条链携带前视信息。</b>
用全历史统计判定缺陷, 再从**全部历史**中剔除 —— 实盘不可能预先知道哪些标的的供应商复权数据
会出问题。故上面的回测结果<b>偏乐观</b>。需要无前视口径时, 用原始价 +
<code>dividend</code>/<code>cap_events</code> 事件表自行重算复权
(已验证 CVCY corr 0.9994 / SPKE corr 1.0000)。原始 OHLCV 不受此剔除影响。</div>
</section>

<section>
<h2>身份轴: 为什么列键是 chain_id 而不是 ticker</h2>
<p class="sub">两项硬要求 —— 同一主体换票/换所/改名后历史要<b>连续</b>,
不同主体复用同一 ticker 要<b>分开</b>。四个候选键实测:</p>
<div class="card scroll">
<table style="min-width:600px">
<thead><tr><th>键</th><th>连续性</th><th>区分性</th><th>覆盖</th><th>PIT 可重建</th></tr></thead>
<tbody>
<tr><td class="m">ticker</td><td style="color:var(--alert)">✗</td>
<td style="color:var(--alert)">✗</td><td class="num">100%</td>
<td style="color:var(--alert)">✗</td></tr>
<tr><td class="m">isin</td><td>75% 需缝合</td>
<td style="color:var(--alert)">✗ 借壳同码 + 36 处区间重叠</td><td class="num">98.8%</td>
<td style="color:var(--alert)">✗ 无历史表</td></tr>
<tr><td class="m">companycode</td><td style="color:var(--ok)">✓</td>
<td style="color:var(--alert)">✗ 借壳同码</td><td class="num">100%</td>
<td style="color:var(--ok)">✓</td></tr>
<tr><td class="m"><b>innercode</b></td><td>需缝合</td>
<td style="color:var(--ok)"><b>✓</b></td><td class="num"><b>100%</b></td>
<td style="color:var(--ok)">✓</td></tr>
</tbody></table>
</div>
<p class="sub" style="margin-top:16px">决定性反例: SPAC 借壳 Bite Acquisition → Above Food,
两者 <b>ISIN 与 companycode 全同</b> (<span class="m">CA00373V1004</span> /
<span class="m">124323395</span>), 只有 innercode 分得开。而 ISIN 还有 36 处区间重叠撞码 ——
AMN Healthcare 的 AHS (2001–2016) 与 AMN (2001–2026) 共用一个 ISIN 并存 15 年,
做列键会在 pivot 时静默覆盖掉一条。</p>
<div class="grid2">
<div class="stat"><b>9,775 → 9,574</b><span>innercode 经缝合后的 chain 数, 链内零重叠</span></div>
<div class="stat"><b>99.67%</b><span>score 的 ticker 经 1201 历史区间 + 后缀归一后的命中率
(只按当前代码匹配仅 87.96%)</span></div>
</div>
<p class="sub" style="margin-top:14px">缝合按"关联证据 ≥1 且无任一阻断项"裁决, 宁可漏缝不可错缝:
漏缝只是历史被截断 (保守可恢复), 错缝会伪造一根收益率 (事后不可发现)。
结果 UHAL 与 UHAL.B 正确分成两条链, GigCapital 借壳 Kaleyra 被拦下,
Campbell's 与 Cooper 的历史接回 1990 年。全部 497 个候选对的逐项裁决与拒因落在
<span class="m">gild_us_eq_stock_chain_audit</span>。</p>
</section>

<footer>
产出 matrix: <span class="m">gild_us_eq_stock_1d_{{open,high,low,close,volume,adj_factor}}</span> ·
<span class="m">gild_us_eq_stock_chain_lineage</span> ·
<span class="m">gild_us_eq_stock_chain_audit</span> —
1990-01-02 → 2026-09-02, 9,235 日 × 9,574 chain。
代码: <span class="m">matrix/gild/us_eq_stock_{{chain,quote}}.py</span>,
对比脚本 <span class="m">factor/panyue/us_abcm_research/exploration/gild_vs_fmp_backtest.py</span>。
</footer>
</div>
"""


if __name__ == "__main__":
    raise SystemExit(main())

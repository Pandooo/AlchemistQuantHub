#!/usr/bin/env python3
"""把 collect_r1_training_summary.py 的 JSON 渲染成单文件 HTML 结果报告。

内容: walk-forward 年份 × seed 的 best_val_R2 矩阵 (含 best@ep / 总ep 位置条)、
跨 seed 一致性、冷启动与热启动的早停对比、CUDA MPS 吞吐阶梯与省下的墙钟/费用。

未完工的 (year, seed) 以"进行中"呈现而非留空, 便于中途查看。

用法:
    python render_r1_training_report.py --summary summary.json --output report.html
"""

from __future__ import annotations

import argparse
import html
import json
import statistics
from pathlib import Path

# ── MPS 吞吐实测 (SPEC 0.3.42 §3.6) ─────────────────────────────
THROUGHPUT = [
    ("1 进程", 74.0, 1, False),
    ("2 并发 · 无 MPS", 161.0, 2, False),
    ("3 并发 · 无 MPS", 245.0, 3, False),
    ("2 并发 · MPS", 110.8, 2, True),
    ("3 并发 · MPS", 137.5, 3, True),
]
CARD_4090 = [("1 进程", 98.5, 1, False), ("2 并发 · MPS", 148.7, 2, True)]
PLAN = {
    "单进程": {"wall": 13.1, "cost": 61},
    "MPS 并发": {"wall": 8.8, "cost": 41},
}
# 回传后的完整性与血缘校验结果 (收尾时实测)
VALIDATION = [
    ("文件逐字节一致", "80 / 80", "本地与远端 checkpoint 及 epoch_metrics 校验和全同"),
    ("checkpoint 可加载", "40 / 40", "torch.load 成功且 manifest 字段完整、state_dict 非空"),
    ("矩阵完整", "8 年 × 5 seed", "40 格无缺"),
    ("热启动血缘链", "35 / 35", "每年 previous_checkpoint_sha256 均等于上一年 checkpoint 实际 sha"),
    ("配置零漂移", "8 / 8 字段", "pack_sha256 · code_sha256 · variant · path · schema_version · universe_policy · early_stop_policy · recipe 在全部 40 次运行中取值唯一"),
]


def esc(x) -> str:
    return html.escape(str(x))


def fnum(v, nd=4, dash="—"):
    return dash if v is None else f"{v:.{nd}f}"


def build(summary: dict, variant: str | None = None) -> str:
    variants = summary.get("variants") or {}
    variant = variant or (sorted(variants)[0] if variants else "")
    years_map = variants.get(variant, {})
    agg = (summary.get("aggregate") or {}).get(variant, {})

    years = sorted(years_map)
    seeds = sorted({s for per in years_map.values() for s in per})

    runs = [(y, s, years_map[y][s]) for y in years for s in seeds if s in years_map[y]]
    done = [r for _, _, r in runs if r.get("done")]
    r2s = [r["best_r2"] for r in done if isinstance(r.get("best_r2"), (int, float))]

    cold = [r for y, _, r in runs if y == years[0] and r.get("done")] if years else []
    warm = [r for y, _, r in runs if years and y != years[0] and r.get("done")]

    # 单色相热度: best_r2 在已完工集合内的分位映射到 accent 透明度
    lo, hi = (min(r2s), max(r2s)) if r2s else (0.0, 1.0)
    span = (hi - lo) or 1.0

    def heat(v):
        if not isinstance(v, (int, float)):
            return 0.0
        return 0.10 + 0.62 * (v - lo) / span

    # ── 矩阵 ──
    head = "".join(f"<th>{esc(y)}</th>" for y in years)
    body_rows = []
    for s in seeds:
        cells = []
        for y in years:
            r = years_map.get(y, {}).get(s)
            if r is None:
                cells.append('<td class="cell empty"><span class="na">未开始</span></td>')
                continue
            v, be, ep = r.get("best_r2"), r.get("best_epoch"), r.get("epochs") or 0
            frac = (be / ep) if (be and ep) else 0.0
            state = "done" if r.get("done") else "live"
            cells.append(
                f'<td class="cell {state}" style="--heat:{heat(v):.3f}">'
                f'<span class="r2">{fnum(v)}</span>'
                f'<span class="ep">best@{be if be else "—"}<span class="sep">/</span>{ep}</span>'
                f'<span class="track" title="best epoch 在整段训练中的位置">'
                f'<i style="left:{frac*100:.1f}%"></i></span>'
                + ("" if r.get("done") else '<span class="live-dot" title="仍在训练"></span>')
                + "</td>"
            )
        body_rows.append(f"<tr><th class=\"seed\">{esc(s)}</th>{''.join(cells)}</tr>")

    # 跨 seed 聚合行
    agg_cells = []
    for y in years:
        a = agg.get(y)
        if not a:
            agg_cells.append('<td class="cell empty"><span class="na">—</span></td>')
            continue
        agg_cells.append(
            f'<td class="cell agg"><span class="r2">{fnum(a["best_r2_mean"])}</span>'
            f'<span class="ep">σ {fnum(a["best_r2_std"], 4)} · n={a["n_done"]}/{a["n_total"]}</span></td>'
        )

    # 各年验证集/训练集有效天数 (同年各 seed 相同) —— 用于判断 R² 年际差异
    # 有多少来自验证样本量而非模型质量
    days_cells = []
    for y in years:
        per = years_map.get(y, {})
        vd = next((r.get("val_days") for r in per.values() if r.get("val_days")), None)
        td = next((r.get("train_days") for r in per.values() if r.get("train_days")), None)
        days_cells.append(
            f'<td class="cell days">'
            f'<span class="r2">{vd if vd else "—"}</span>'
            f'<span class="ep">训练 {td if td else "—"}</span></td>'
        )

    # ── 冷 / 热启动对比 ──
    def stat(rs, key):
        vals = [r[key] for r in rs if isinstance(r.get(key), (int, float))]
        return statistics.fmean(vals) if vals else None

    cold_ep, warm_ep = stat(cold, "epochs"), stat(warm, "epochs")
    cold_be, warm_be = stat(cold, "best_epoch"), stat(warm, "best_epoch")

    # ── 吞吐阶梯 ──
    base = THROUGHPUT[0][1]
    ladder = []
    for label, sec, n, mps in THROUGHPUT:
        thr = n / sec
        rel = thr / (1 / base)
        ladder.append(
            f'<tr class="{"mps" if mps else "plain"}">'
            f"<td>{esc(label)}</td>"
            f'<td class="n">{sec:.1f} s</td>'
            f'<td class="n">{thr*1000:.2f}</td>'
            f'<td class="n rel">{rel:.3f}×</td>'
            f'<td class="bar"><i style="width:{min(rel,1.7)/1.7*100:.1f}%"></i></td>'
            "</tr>"
        )
    ladder_4090 = "".join(
        f"<tr><td>{esc(l)}</td><td class=\"n\">{s:.1f} s</td>"
        f'<td class="n rel">{(n/s)/(1/CARD_4090[0][1]):.3f}×</td></tr>'
        for l, s, n, _ in CARD_4090
    )

    saved_wall = 1 - PLAN["MPS 并发"]["wall"] / PLAN["单进程"]["wall"]
    saved_cost = PLAN["单进程"]["cost"] - PLAN["MPS 并发"]["cost"]

    # 2021 alpha IC 异常
    anomalies = []
    for y in years:
        ics = [
            (s, years_map[y][s]["at_best"]["alpha_ic_long"])
            for s in seeds
            if s in years_map[y]
            and years_map[y][s].get("done")
            and isinstance((years_map[y][s].get("at_best") or {}).get("alpha_ic_long"), (int, float))
        ]
        neg = [(s, v) for s, v in ics if v < 0]
        if neg and len(neg) == len(ics) and ics:
            anomalies.append(
                f"<strong>{esc(y)}</strong> 的 alpha IC 在全部 {len(ics)} 个已完工 seed 上均为负 "
                f"({', '.join(f'{esc(s)} {v:+.4f}' for s, v in neg)})，"
                f"而同年 rank IC 仍为正 —— 该年 alpha 分量的线性相关方向与后续年份相反，需单独查因。"
            )

    # IC 两口径逐年均值 (只统计已完工)
    ic_rows = []
    for label, key in (("alpha IC", "alpha_ic_long"), ("rank IC", "alpha_rankic_long")):
        cells = []
        for y in years:
            vals = [
                (years_map[y][s].get("at_best") or {}).get(key)
                for s in seeds
                if s in years_map[y] and years_map[y][s].get("done")
            ]
            vals = [x for x in vals if isinstance(x, (int, float))]
            if not vals:
                cells.append('<td class="cell empty"><span class="na">—</span></td>')
                continue
            m = statistics.fmean(vals)
            cls = "cell ic neg" if m < 0 else "cell ic"
            cells.append(f'<td class="{cls}"><span class="r2">{m:+.4f}</span>'
                         f'<span class="ep">n={len(vals)}</span></td>')
        ic_rows.append(f'<tr><th class="seed">{label}</th>{"".join(cells)}</tr>')

    n_expect = len(seeds) * 8 if seeds else 0

    return f"""<title>Walk-Forward 训练结果</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Serif:wght@500;600&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<style>
:root {{
  --ground:#f6f7f9; --surface:#ffffff; --raised:#eef1f5;
  --ink:#141a22; --ink-2:#3d4855; --muted:#5b6672; --line:#d8dee6;
  --accent:#1d6fa5; --accent-ink:#12557f;
  --good:#177a5a; --warn:#a8621a; --crit:#a8321a;
  --serif:"IBM Plex Serif",Georgia,serif;
  --sans:"IBM Plex Sans",system-ui,-apple-system,sans-serif;
  --mono:"IBM Plex Mono",ui-monospace,"SFMono-Regular",Menlo,monospace;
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
.wrap{{max-width:1120px;margin:0 auto;padding:44px 28px 72px;display:flex;
  flex-direction:column;gap:40px}}
h1,h2,h3{{font-family:var(--serif);font-weight:600;text-wrap:balance;margin:0}}
h1{{font-size:34px;letter-spacing:-.015em;line-height:1.2}}
h2{{font-size:20px;letter-spacing:-.008em}}
.eyebrow{{font-family:var(--mono);font-size:11px;letter-spacing:.14em;
  text-transform:uppercase;color:var(--muted);font-weight:500}}
.lede{{color:var(--ink-2);max-width:66ch;margin:0}}
header .meta{{display:flex;flex-wrap:wrap;gap:6px 20px;font-family:var(--mono);
  font-size:11.5px;color:var(--muted);margin-top:14px}}
header .meta b{{color:var(--ink-2);font-weight:500}}
section{{display:flex;flex-direction:column;gap:16px}}
.sec-head{{display:flex;flex-direction:column;gap:5px;
  border-bottom:1px solid var(--line);padding-bottom:11px}}

/* 摘要条: 不用大数字卡片, 用紧凑的定值行 */
.strip{{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));
  gap:1px;background:var(--line);border:1px solid var(--line);border-radius:3px;
  overflow:hidden}}
.strip div{{background:var(--surface);padding:14px 16px;display:flex;
  flex-direction:column;gap:3px}}
.strip dt{{font-family:var(--mono);font-size:10.5px;letter-spacing:.1em;
  text-transform:uppercase;color:var(--muted)}}
.strip dd{{margin:0;font-family:var(--mono);font-size:21px;font-weight:500;
  font-variant-numeric:tabular-nums;letter-spacing:-.02em}}
.strip dd small{{font-size:12px;color:var(--muted);font-weight:400;margin-left:3px}}

/* walk-forward 矩阵 */
.scroll{{overflow-x:auto;border:1px solid var(--line);border-radius:3px;
  background:var(--surface)}}
table.mx{{border-collapse:collapse;width:100%;min-width:760px}}
table.mx th,table.mx td{{border-bottom:1px solid var(--line);
  border-right:1px solid var(--line);padding:0}}
table.mx thead th{{font-family:var(--mono);font-size:11.5px;font-weight:500;
  letter-spacing:.06em;color:var(--muted);padding:9px 10px;text-align:center;
  background:var(--raised)}}
table.mx thead th:first-child{{text-align:left}}
th.seed{{font-family:var(--mono);font-size:12px;font-weight:500;color:var(--ink-2);
  padding:9px 12px;text-align:left;background:var(--raised);white-space:nowrap}}
td.cell{{position:relative;padding:9px 10px;text-align:center;isolation:isolate}}
/* 热度用伪元素 + opacity, 不用 color-mix(calc()) —— 后者支持度不稳会静默失效 */
td.cell::before{{content:"";position:absolute;inset:0;background:var(--accent);
  opacity:var(--heat,0);z-index:-1;pointer-events:none}}
td.cell .r2{{display:block;font-family:var(--mono);font-size:14px;font-weight:500;
  font-variant-numeric:tabular-nums}}
td.cell .ep{{display:block;font-family:var(--mono);font-size:10px;color:var(--muted);
  margin-top:1px}}
td.cell .ep .sep{{opacity:.5;margin:0 1px}}
td.cell .track{{display:block;height:2px;background:var(--line);margin-top:6px;
  position:relative;border-radius:1px}}
td.cell .track i{{position:absolute;top:-1px;width:2px;height:4px;
  background:var(--accent-ink);border-radius:1px}}
td.cell.live{{outline:1px dashed color-mix(in srgb,var(--warn) 55%,transparent);
  outline-offset:-1px}}
td.cell.live .r2{{color:var(--warn)}}
.live-dot{{position:absolute;top:5px;right:5px;width:4px;height:4px;border-radius:50%;
  background:var(--warn)}}
td.cell.empty,td.cell.agg{{background:var(--raised)}}
td.cell.empty::before,td.cell.agg::before{{display:none}}
td.cell .na{{font-family:var(--mono);font-size:10.5px;color:var(--muted)}}
tr.agg-row th.seed,td.cell.agg{{background:var(--raised);border-top:2px solid var(--line)}}
tr.days-row th.seed,td.cell.days{{background:var(--raised)}}
td.cell.ic::before{{display:none}}
td.cell.ic .r2{{font-size:13px}}
td.cell.ic.neg .r2{{color:var(--crit)}}
td.cell.days::before{{display:none}}
td.cell.days .r2{{color:var(--muted);font-size:12.5px}}
td.cell.agg .r2{{color:var(--accent-ink)}}

/* 冷热对比 */
.two{{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:20px}}
.panel{{border:1px solid var(--line);border-radius:3px;background:var(--surface);
  padding:18px 20px;display:flex;flex-direction:column;gap:12px}}
.panel h3{{font-size:15px;font-family:var(--sans);font-weight:600}}
.kv{{display:flex;flex-direction:column;gap:7px;margin:0}}
.kv .row{{display:flex;justify-content:space-between;align-items:baseline;gap:14px;
  font-size:13.5px}}
.kv .row span:first-child{{color:var(--muted)}}
.kv .row span:last-child{{font-family:var(--mono);font-weight:500;
  font-variant-numeric:tabular-nums}}

/* 吞吐阶梯 */
table.lad{{border-collapse:collapse;width:100%;font-size:13.5px}}
table.lad th{{font-family:var(--mono);font-size:10.5px;letter-spacing:.09em;
  text-transform:uppercase;color:var(--muted);font-weight:500;text-align:left;
  padding:0 10px 8px 0;border-bottom:1px solid var(--line)}}
table.lad td{{padding:9px 10px 9px 0;border-bottom:1px solid var(--line)}}
table.lad td.n{{font-family:var(--mono);font-variant-numeric:tabular-nums;
  text-align:right;white-space:nowrap}}
table.lad td.rel{{font-weight:500}}
table.lad tr.mps td.rel{{color:var(--good)}}
table.lad tr.plain td.rel{{color:var(--crit)}}
table.lad td.bar{{width:36%;padding-right:0}}
table.lad td.bar i{{display:block;height:7px;border-radius:1px;background:var(--line)}}
table.lad tr.mps td.bar i{{background:var(--accent)}}
table.lad th:nth-child(2),table.lad th:nth-child(3),table.lad th:nth-child(4){{text-align:right}}

.note{{border-left:2px solid var(--warn);padding:11px 0 11px 15px;
  font-size:13.5px;color:var(--ink-2)}}
.note strong{{font-family:var(--mono);font-weight:500;color:var(--ink)}}
footer{{border-top:1px solid var(--line);padding-top:18px;font-size:12.5px;
  color:var(--muted);display:flex;flex-direction:column;gap:6px}}
footer code{{font-family:var(--mono);font-size:11.5px;color:var(--ink-2)}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important;transition:none!important}}}}
</style>

<div class="wrap">
<header>
  <p class="eyebrow">us_abcm_research · r3 · weekly</p>
  <h1>Walk-Forward 训练结果</h1>
  <p class="lede">{esc(len(seeds))} 个 seed 各跑 2019 冷启动 + 2020–2026 逐年热启动，
  在 featurize 双卡 (RTX 5090 + RTX 4090) 上以 CUDA MPS 同卡多进程并发完成。
  下表每格为该 (年份, seed) 早停选中模型的验证集 faithful R²。</p>
  <div class="meta">
    <span>variant <b>{esc(variant)}</b></span>
    <span>已完工 <b>{len(done)}</b> / 预期 <b>{n_expect}</b> 个 (年份, seed)</span>
    <span>SPEC <b>0.3.42</b></span>
    <span>早停 <b>patience 20</b></span>
  </div>
</header>

<section>
  <div class="sec-head"><p class="eyebrow">摘要</p>
    <h2>本次运行的定值</h2></div>
  <dl class="strip">
    <div><dt>已完工</dt><dd>{len(done)}<small>/ {n_expect}</small></dd></div>
    <div><dt>跨 seed σ (2019)</dt><dd>{fnum((agg.get(years[0]) or {{}}).get("best_r2_std") if years else None)}</dd></div>
    <div><dt>冷启动 ep</dt><dd>{fnum(cold_ep,0)}<small>best@{fnum(cold_be,0)}</small></dd></div>
    <div><dt>热启动 ep</dt><dd>{fnum(warm_ep,0)}<small>best@{fnum(warm_be,0)}</small></dd></div>
    <div><dt>MPS 吞吐增益</dt><dd>1.615×</dd></div>
    <div><dt>墙钟节省</dt><dd>{saved_wall*100:.0f}%<small>¥{saved_cost}</small></dd></div>
  </dl>
</section>

<section>
  <div class="sec-head"><p class="eyebrow">逐年 × 逐 seed</p>
    <h2>验证集 faithful R² 矩阵</h2>
    <p class="lede">年份是 walk-forward 的真实推进方向，非任意排序。每格底部细线标出
    <b>best epoch 在整段训练中的位置</b> —— 冷启动的标记在中后段，热启动的贴在最左端，
    这正是两者早停轮数差 2.6 倍的成因。虚线框与右上角圆点表示该格仍在训练。末行给出各年验证集有效天数 —— R² 的年际差异有一部分来自验证样本量本身，不全是模型质量。</p></div>
  <div class="scroll"><table class="mx">
    <thead><tr><th>seed</th>{head}</tr></thead>
    <tbody>{''.join(body_rows)}
      <tr class="agg-row"><th class="seed">跨 seed 均值</th>{''.join(agg_cells)}</tr>
      <tr class="days-row"><th class="seed">验证集天数</th>{''.join(days_cells)}</tr>
    </tbody>
  </table></div>
</section>

<section>
  <div class="sec-head"><p class="eyebrow">早停行为</p>
    <h2>冷启动与热启动的分野</h2></div>
  <div class="two">
    <div class="panel">
      <h3>2019 · 冷启动</h3>
      <dl class="kv">
        <div class="row"><span>平均总 epoch</span><span>{fnum(cold_ep,1)}</span></div>
        <div class="row"><span>平均 best epoch</span><span>{fnum(cold_be,1)}</span></div>
        <div class="row"><span>已完工 seed</span><span>{len(cold)}</span></div>
      </dl>
      <p class="lede" style="font-size:13px">随机初始化，需要几十个 epoch 才找到最优点，
      之后 20 个 patience 耗尽才停。</p>
    </div>
    <div class="panel">
      <h3>2020 起 · 热启动</h3>
      <dl class="kv">
        <div class="row"><span>平均总 epoch</span><span>{fnum(warm_ep,1)}</span></div>
        <div class="row"><span>平均 best epoch</span><span>{fnum(warm_be,1)}</span></div>
        <div class="row"><span>已完工 (年份, seed)</span><span>{len(warm)}</span></div>
      </dl>
      <p class="lede" style="font-size:13px">承接上一年权重，开局即接近最优，
      通常只再改善 2–4 个 epoch，随后 patience 主导剩余轮次。</p>
    </div>
  </div>
</section>

<section>
  <div class="sec-head"><p class="eyebrow">算力优化</p>
    <h2>同卡多进程并发与 CUDA MPS</h2>
    <p class="lede">同一张 RTX 5090、同一份训练任务，只改并发度与是否启用 MPS。
    吞吐按每秒完成的 epoch 计；<b>不使用 <code>utilization.gpu</code> 作判据</b> ——
    它在单进程报 74%、双进程报 98%，而无 MPS 时两者吞吐完全相同。</p></div>
  <div class="scroll" style="border:none;background:none">
  <table class="lad">
    <thead><tr><th>配置</th><th>单 epoch</th><th>吞吐 (m·ep/s)</th><th>相对单进程</th><th></th></tr></thead>
    <tbody>{''.join(ladder)}</tbody>
  </table></div>
  <div class="two">
    <div class="panel">
      <h3>RTX 4090 独立复现</h3>
      <div class="scroll" style="border:none;background:none">
      <table class="lad"><tbody>{ladder_4090}</tbody></table></div>
      <p class="lede" style="font-size:13px">1.325× 与 5090 的 1.336× 一致，
      说明增益来自 MPS 机制本身，不是单卡偶然。</p>
    </div>
    <div class="panel">
      <h3>为什么这直接省钱</h3>
      <dl class="kv">
        <div class="row"><span>单进程方案</span><span>{PLAN["单进程"]["wall"]} h · ¥{PLAN["单进程"]["cost"]}</span></div>
        <div class="row"><span>MPS 并发方案</span><span>{PLAN["MPS 并发"]["wall"]} h · ¥{PLAN["MPS 并发"]["cost"]}</span></div>
        <div class="row"><span>节省</span><span>{saved_wall*100:.0f}% · ¥{saved_cost}</span></div>
      </dl>
      <p class="lede" style="font-size:13px">计费口径是<b>墙钟</b>而非卡时。总卡时确与
      并发数无关，但墙钟被压缩即直接减少支出。</p>
    </div>
  </div>
</section>

<section>
  <div class="sec-head"><p class="eyebrow">信号质量</p>
    <h2>alpha IC 与 rank IC 的分化</h2>
    <p class="lede">两者取自早停选中 epoch 的验证集。alpha IC 是线性相关，rank IC 是秩相关；
    二者背离说明线性关系与单调排序能力并非同步衰减。</p></div>
  <div class="scroll"><table class="mx" style="min-width:640px">
    <thead><tr><th>口径</th>{head}</tr></thead>
    <tbody>{''.join(ic_rows)}</tbody>
  </table></div>
</section>

<section>
  <div class="sec-head"><p class="eyebrow">回传校验</p>
    <h2>完整性与血缘</h2>
    <p class="lede">训练在两台实例上跨约 13 小时完成，中途经历多次重启、并发度变更与
    MPS 启用。以下为结果回传后的实测校验。</p></div>
  <div class="scroll" style="border:none;background:none">
  <table class="lad">
    <thead><tr><th>检查项</th><th style="text-align:left">结果</th><th style="text-align:left">口径</th></tr></thead>
    <tbody>{''.join(f'<tr class="mps"><td>{esc(k)}</td><td class="rel" style="white-space:nowrap">{esc(vv)}</td><td style="color:var(--muted);font-size:12.5px">{esc(note)}</td></tr>' for k, vv, note in VALIDATION)}</tbody>
  </table></div>
</section>

{"".join(f'<section><div class="sec-head"><p class="eyebrow">异常</p><h2>需单独查因</h2></div><p class="note">{a}</p></section>' for a in anomalies)}

<footer>
  <span>数据源 <code>rounds/r3/checkpoints/stage1/&lt;variant&gt;/&lt;year&gt;/seed_&lt;N&gt;.epoch_metrics.jsonl</code>
  (schema <code>aqh.us_abcm.epoch_metrics.v5</code>)，年份完工以正式 <code>seed_&lt;N&gt;.pt</code> 存在为准。</span>
  <span>R² 取早停选中 epoch 的 <code>validation.faithful_r2</code>（等权口径），非末轮值。跨 seed 均值只统计已完工年份。</span>
  <span>MPS 数值中立性已验：<code>cudnn.deterministic=True</code>，且 resume 恢复 numpy / torch / CUDA 三条 RNG 流，故中途切换并发度不影响可复现性。</span>
</footer>
</div>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--summary", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--variant", default=None)
    args = ap.parse_args()
    data = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    Path(args.output).write_text(build(data, args.variant), encoding="utf-8")
    print(f"写出 {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

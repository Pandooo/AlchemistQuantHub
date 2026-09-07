#!/usr/bin/env python3
"""报告 ①: Stage-2 树目标函数消融 (SPEC 0.4.7) 可视化 —— IC 稳定性 / 权重-IC-Top20 脱钩 / 尾部宽度 / 相位稳健。

输入 (rounds/r3/stage2_tree/): ic_objective_eval.parquet · icrank_weight_sweep.parquet · tail_width_sweep.parquet · phase_robust_eval.parquet
用法: python render_ic_objective_report.py --output <f>.html
"""
from __future__ import annotations
import argparse, base64, io
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from quant_core.factor.charts import BLUE, GRAY, RED, _group_colors, _setup_plot_style, _style_axis  # noqa: E402

O = Path("factor/panyue/us_abcm_research/rounds/r3/stage2_tree")
GREEN = "#2E8B57"; ORANGE = "#D9822B"; PURPLE = "#6A4C93"


def b64(fig) -> str:
    buf = io.BytesIO(); fig.tight_layout(); fig.savefig(buf, format="png", dpi=150, bbox_inches="tight"); plt.close(fig)
    return f'<img src="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}" loading="lazy">'


def fig_ic_objective(ev: pd.DataFrame) -> str:
    """树单独 vs raw.9+树.1: 全市场 IC>0 概率 与 IC 均值, 按目标函数分组。"""
    objs = ["regression(基线)", "cs_rank 回归", "rank_xendcg", "lambdarank"]
    kinds = [("长树单独", "长树单独"), ("raw.9+长.1", "raw.9+长.1"), ("短树单独", "短树单独"), ("raw.9+短.1", "raw.9+短.1")]
    fig, axes = plt.subplots(1, 2, figsize=(16, 5.6))
    x = np.arange(len(objs)); w = 0.2; cols = [BLUE, "#7FB3E6", RED, "#F0A79A"]
    raw_hit = ev.loc[ev.object == "weekly raw 单独", "all_market_hit"].iloc[0]; raw_ic = ev.loc[ev.object == "weekly raw 单独", "all_market_ic"].iloc[0]
    for ax, col, ylabel, ref in ((axes[0], "all_market_hit", "全市场 逐日 IC > 0 概率", raw_hit), (axes[1], "all_market_ic", "全市场 逐日 rank IC 均值", raw_ic)):
        for k, (suffix, label) in enumerate(kinds):
            vals = []
            for o in objs:
                r = ev[ev.object == f"{o} {suffix}"]; vals.append(r[col].iloc[0] if len(r) else np.nan)
            ax.bar(x + (k - 1.5) * w, vals, width=w, color=cols[k], label=label)
        ax.axhline(ref, color=GRAY, linestyle="--", linewidth=1.0, label=f"weekly raw 单独 {ref:.3f}" if col == "all_market_ic" else f"weekly raw 单独 {ref:.1%}")
        ax.set_xticks(x); ax.set_xticklabels(objs); ax.set_title(ylabel, pad=8); ax.legend(frameon=False, ncol=3, fontsize=8)
        if col == "all_market_hit": ax.set_ylim(0.25, 0.9); ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
        _style_axis(ax)
    return b64(fig)


def fig_weight_sweep(ws: pd.DataFrame) -> str:
    """树权重 0.1→1.0: 全市场 IC (左轴) 与 Top20 四相位均值超额 (右轴) —— 脱钩。"""
    fig, axes = plt.subplots(1, 3, figsize=(17, 5.2), sharey=False)
    for ax, tree, color in zip(axes, ["cs_rank长", "lambdarank长", "regression长(基线)"], [GREEN, PURPLE, BLUE]):
        d = ws[ws.tree == tree].sort_values("w_tree")
        ax.plot(d.w_tree, d.am_ic, marker="o", color=color, linewidth=1.6, label="全市场 IC 均值 (左轴)")
        ax.set_ylabel("IC"); ax.set_xlabel("树权重 (raw = 1 − 树)"); ax.set_ylim(0.08, 0.125)
        ax2 = ax.twinx(); ax2.plot(d.w_tree, d.am_ex_mean, marker="s", color=RED, linewidth=1.6, label="Top20 超额 四相位均 (右轴)")
        ax2.plot(d.w_tree, d.am_ex_min, marker="v", color=RED, linewidth=1.0, linestyle=":", label="Top20 超额 最差相位")
        ax2.axhline(0, color=GRAY, linewidth=0.8); ax2.set_ylim(-25, 30); ax2.set_ylabel("Top20 超额 %")
        ic_trend = "IC↑" if d.am_ic.iloc[-1] > d.am_ic.iloc[0] else "IC 先平后↓"
        ax.set_title(f"{tree}: 树权重↑ → {ic_trend}, Top20↓", pad=8)
        h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels(); ax.legend(h1 + h2, l1 + l2, frameon=False, fontsize=8, loc="lower left")
        _style_axis(ax)
    return b64(fig)


def fig_tail(tw: pd.DataFrame) -> str:
    fig, ax = plt.subplots(figsize=(13, 5.6))
    colors = {"weekly raw": GRAY, "raw.9+regression长.1": BLUE, "raw.9+cs_rank长.1": GREEN, "raw.7+cs_rank长.3": "#7FBF7F", "cs_rank 长树单独": ORANGE, "regression 长树单独": RED}
    for name, d in tw.groupby("score", sort=False):
        d = d.sort_values("top_n"); ax.plot(d.top_n, d.excess, marker="o", color=colors.get(name, GRAY), linewidth=1.6, label=name)
    ax.axhline(0, color="#9a9a9a", linewidth=0.8); ax.set_xscale("log"); ax.set_xticks([20, 50, 100, 200, 500, 700]); ax.set_xticklabels(["Top20", "Top50", "Top100", "Top200", "Top500", "G10≈700"])
    ax.set_ylabel("年化超额 vs ^IXIC (%)"); ax.set_title("全市场 · 月末 · 多头尾部宽度 vs 超额 —— 超额全部来自前 20–50 名; 任何分数的 G10 都跑输纳指", pad=8)
    ax.legend(frameon=False, ncol=2); _style_axis(ax)
    return b64(fig)


def fig_phase(pr: pd.DataFrame) -> str:
    """相位稳健表: 每个候选 5 个相位的 S&P / 全市场超额 (点), 直观看离散。"""
    fig, axes = plt.subplots(1, 2, figsize=(17, 6.4), sharey=False)
    cands = pr.candidate.tolist(); y = np.arange(len(cands))
    for ax, dom, title in ((axes[0], "sp500", "S&P 500 Top20 超额 (%) —— 5 个相位"), (axes[1], "all_market", "全市场 Top20 超额 (%) —— 5 个相位")):
        for ph, mk, c in (("月末", "D", RED), ("20d+0", "o", BLUE), ("20d+5", "o", "#7FB3E6"), ("20d+10", "o", "#4F86C6"), ("20d+15", "o", "#2B5F9E")):
            ax.scatter(pr[f"{dom}_{ph}"], y, marker=mk, s=42 if mk == "D" else 26, color=c, label=ph, zorder=3)
        ax.axvline(0, color="#9a9a9a", linewidth=0.8); ax.set_yticks(y); ax.set_yticklabels(cands, fontsize=8); ax.invert_yaxis(); ax.set_title(title, pad=8); ax.legend(frameon=False, fontsize=8, ncol=5, loc="lower right"); _style_axis(ax)
    return b64(fig)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument("--output", required=True); a = ap.parse_args()
    _setup_plot_style()
    ev = pd.read_parquet(O / "ic_objective_eval.parquet"); ws = pd.read_parquet(O / "icrank_weight_sweep.parquet")
    tw = pd.read_parquet(O / "tail_width_sweep.parquet"); pr = pd.read_parquet(O / "phase_robust_eval.parquet")
    for c in pr.columns:
        if c.startswith(("sp500_", "all_market_")) and pr[c].dtype != object: pr[c] = pr[c].astype(float)
    def row(o):
        r = ev[ev.object == o].iloc[0]
        return (f"<tr><td>{o}</td><td class='num'>{r.all_market_ic:+.3f}</td><td class='num'>{r.all_market_hit:.1%}</td><td class='num'>{r.all_market_icir:.2f}</td>"
                f"<td class='num'>{r.sp500_ic:+.3f}</td><td class='num'>{r.sp500_hit:.1%}</td><td class='num'>{r.all_market_rho_mean:+.2f} / {r.all_market_rho_min:+.2f}</td>"
                f"<td class='num'>{r.sp500_rho_mean:+.2f} / {r.sp500_rho_min:+.2f}</td><td class='num'>{r.all_market_ex_p4mean:+.1f} / {r.all_market_ex_min:+.1f} / {r.all_market_ex_me:+.1f}</td>"
                f"<td class='num'>{r.sp500_ex_p4mean:+.1f} / {r.sp500_ex_min:+.1f} / {r.sp500_ex_me:+.1f}</td></tr>")
    order = ["weekly raw 单独"] + [f"{o} {k}" for o in ("regression(基线)", "cs_rank 回归", "lambdarank", "rank_xendcg") for k in ("长树单独", "raw.9+长.1", "短树单独", "raw.9+短.1")]
    rows = "\n".join(row(o) for o in order if (ev.object == o).any())
    html = TEMPLATE.format(fig1=fig_ic_objective(ev), fig2=fig_weight_sweep(ws), fig3=fig_tail(tw), fig4=fig_phase(pr), rows=rows)
    Path(a.output).write_text(html, encoding="utf-8"); print(f"写出 {a.output}"); return 0


TEMPLATE = """<title>树目标函数消融</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,500;8..60,600&family=Source+Sans+3:wght@400;500;600&family=Source+Code+Pro:wght@400;500&display=swap">
<style>
:root {{ --ground:#F1F2F4; --surface:#FFFFFF; --ink:#181B20; --muted:#5B6270; --hair:#D9DDE3; --pos:#1E6A4A; --neg:#A4382B; --accent:#2A4F80;
  --serif:"Source Serif 4",Georgia,serif; --sans:"Source Sans 3",-apple-system,sans-serif; --mono:"Source Code Pro",ui-monospace,Menlo,monospace; }}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{ --ground:#111419; --surface:#1A1E25; --ink:#E4E8EE; --muted:#8B939F; --hair:#293039; --pos:#52B48A; --neg:#E17B6C; --accent:#7FA4D6; }} }}
:root[data-theme="dark"] {{ --ground:#111419; --surface:#1A1E25; --ink:#E4E8EE; --muted:#8B939F; --hair:#293039; --pos:#52B48A; --neg:#E17B6C; --accent:#7FA4D6; }}
body {{ background:var(--ground); color:var(--ink); font-family:var(--sans); line-height:1.6; }}
.wrap {{ max-width:1180px; margin:0 auto; padding:40px 22px 70px; }}
h1 {{ font-family:var(--serif); font-weight:600; font-size:2rem; margin:0 0 10px; text-wrap:balance; }} h2 {{ font-family:var(--serif); font-weight:600; font-size:1.35rem; margin:0 0 6px; }}
.eyebrow {{ font-family:var(--mono); font-size:.68rem; letter-spacing:.15em; text-transform:uppercase; color:var(--muted); margin:0 0 12px; }}
.lede {{ font-size:1.04rem; color:var(--muted); max-width:72ch; margin:0 0 14px; }} .sub {{ color:var(--muted); font-size:.88rem; margin:0 0 14px; }}
section {{ margin-top:40px; }} .card {{ background:var(--surface); border:1px solid var(--hair); border-radius:9px; padding:18px 20px; }} .scroll {{ overflow-x:auto; }}
table {{ border-collapse:collapse; width:100%; font-size:.82rem; min-width:900px; }} th {{ font-family:var(--mono); font-weight:500; font-size:.66rem; letter-spacing:.07em; text-transform:uppercase; color:var(--muted); text-align:right; padding:0 8px 8px; border-bottom:1px solid var(--hair); white-space:nowrap; }}
th:first-child {{ text-align:left; }} td {{ padding:6px 8px; border-bottom:1px solid var(--hair); }} td.num {{ font-family:var(--mono); text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
.fig {{ background:var(--surface); border:1px solid var(--hair); border-radius:9px; padding:10px; margin:12px 0; }} .fig img {{ width:100%; height:auto; display:block; }}
ul {{ padding-left:18px; }} li {{ margin:7px 0; }} .pos {{ color:var(--pos); }} .neg {{ color:var(--neg); }}
</style>
<div class="wrap">
<p class="eyebrow">us_abcm_research · Stage-2 · SPEC 0.4.7</p>
<h1>树的目标函数改成 IC 之后</h1>
<p class="lede">问题：LightGBM 二阶段树把训练目标从"截面标准化收益"改成"IC 对齐"（rank 标签回归 / rank_xendcg / lambdarank），
能否改善因子的 IC 稳定性、分组单调性与多头收益？口径：64 特征（daily + weekly 各 32，逐 seed 等权聚合）、31 叶、其余同基线；
三项指标均按相位稳健口径评（逐日 IC 与相位无关；分组 ρ 与 Top20 超额取月末 + 四个 20 日相位）。</p>

<section><h2>一、IC 稳定性：树本身改善，合成后被 raw 淹没</h2>
<p class="sub">左：全市场逐日 IC > 0 概率；右：IC 均值。虚线 = Stage-1 weekly raw 单独。cs_rank 长树单独的 IC 与命中率超过 raw，是全部实验中最高的单一分数；但 raw.9 + 树.1 的四种目标都与 raw 重合。rank_xendcg 单独为负（学出反向的小市值倾斜），不可用。</p>
<div class="fig">{fig1}</div></section>

<section><h2>二、IC 与多头收益在尾部脱钩：树权重越高，IC 越高，Top20 越差</h2>
<p class="sub">树权重从 0.1 提到 1.0，全市场 IC 单调上升（cs_rank 到 0.120），Top20 四相位均值超额单调下降到 −15%。IC 度量整个截面的排序，Top20 度量最顶部 20 个名字；树把中段排好，顶部却是特征极值下的噪声名字。</p>
<div class="fig">{fig2}</div></section>

<section><h2>三、尾部宽度：全市场"+23% 超额"是前 20–50 名的现象</h2>
<p class="sub">合成分数 Top20 +23 → Top50 +12 → Top100 +3～6 → Top200 ≈ 0 → G10（约 700 只）−3。任何分数的十分组 G10 都跑输 ^IXIC，但十分组 ρ 0.94～0.98：全市场池是 7,335 只等权、小市值为主，^IXIC 是市值加权大盘科技指数，排序能力的对照应是池内等权。</p>
<div class="fig">{fig3}</div></section>

<section><h2>四、相位稳健：13 个候选 × 5 个相位</h2>
<p class="sub">S&amp;P 500 里没有任何候选的 Top20 超额在五个相位下同为正；全市场各候选均为正但离散大。菱形 = 月末相位（用户口径）。</p>
<div class="fig">{fig4}</div></section>

<section><h2>五、全表</h2>
<div class="card scroll"><table>
<thead><tr><th>对象</th><th>全市场 IC</th><th>IC>0</th><th>ICIR</th><th>S&amp;P IC</th><th>IC>0</th><th>全市场 ρ 均/min</th><th>S&amp;P ρ 均/min</th><th>全市场 Top20 均/min/月末</th><th>S&amp;P Top20 均/min/月末</th></tr></thead>
<tbody>{rows}</tbody></table></div></section>

<section><h2>结论</h2><div class="card"><ul>
<li><b>IC 稳定性</b>：cs_rank 目标把树自身 IC>0 概率从 75.5% 提到 83.4%，ICIR 0.64 → 0.92，确有效。合成 .3 权重时 83.7%，是所有合成中最高。</li>
<li><b>单调性</b>：全市场各配置 ρ 0.96～0.99 本来就单调；S&amp;P 最差相位 ρ 从 −0.02 提到 0.12～0.35，均值不变。</li>
<li><b>多头收益</b>：没有改善。Top20 随树权重单调下降；S&amp;P 各配置均值 0.9～6.3、最差相位 −5.7～+0.2，仍是抛硬币。</li>
<li><b>选点按用途分开</b>：Top-N 策略维持 raw.9 + regression 长.1；需要高 IC 的宽池排序信号用 raw.7 + cs_rank 长.3。</li>
</ul></div></section>
</div>"""


if __name__ == "__main__":
    raise SystemExit(main())

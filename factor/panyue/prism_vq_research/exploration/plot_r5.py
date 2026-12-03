"""r5 报告图 (SPEC.4.23; 本机运行, 读 eval_r5 的打分与 rounds/r5/bt 的本机回测产物)。

六幅 (沪深300, 2018 年起, 与华源 V3 / 主复现 r2 / 起点版本并排):
  ① 标准月度回测: 前 10% ÷ 域内等权 的相对净值;  ② 最终合成的十组相对净值扇形;  ③ 各打分十组年化超额柱状图;
  ④ 对 5 日收益的累计秩 IC;  ⑤ 对 20 日收益的累计秩 IC;  ⑥ 全相位检验: 20 个调仓相位各自的前 10% 年化超额。
用法 (AQH 根目录, PYTHONPATH=项目根):
    python .../plot_r5.py <最终单版本> <最终合成 (s5:名字)> [输出文件前缀, 默认 r5_final]
    python .../plot_r5.py --r5b <候选一> <候选二> [输出文件前缀, 默认 r5b_final]     r5b (SPEC.4.24): 对标主复现 r2, 不画华源 V3;
                                                                             ⑥ 的标注改为全相位的 超额 / 信息比率 / 回撤 与逐相位对 r2 占优的个数
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.ticker  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_r5 as E  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
START = E.BT_START


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    r5b = argv[0] == "--r5b"
    if r5b:
        argv = argv[1:]
    single, combo = argv[0], argv[1]
    prefix = argv[2] if len(argv) > 2 else ("r5b_final" if r5b else "r5_final")
    if r5b:       # combo = 候选一 (主推), single = 候选二
        single, combo = argv[1], argv[0]
        S = {"r2": ("主复现 r2 (目标)", "#111111", "-"), combo: ("r5b 候选一: 三周期等权 + 行业内标签", "#c0392b", "-"),
             single: ("r5b 候选二: 10 日主目标 + 行业内标签 (稳定性门槛全过)", "#d9822b", "-"),
             "s5:final_e30": ("r5 合成 (上一轮, 原标签)", "#2166ac", "-"), "r4e_m": ("起点版本", "#7f8c8d", "--")}
    else:
        S = {"v3": ("华源 V3 (目标)", "#111111", "-"), combo: ("r5 合成", "#c0392b", "-"), single: ("r5 单版本 (特征随机置零)", "#d9822b", "-"),
             "r2": ("主复现 r2", "#2e9e6b", "-"), "r4e_m": ("起点版本", "#7f8c8d", "--")}
    head = "r2" if r5b else "v3"
    sc = {n: E.score(n) for n in S}
    ds = {n: E.daily_series(s, START) for n, s in sc.items()}
    bt = {n: E.run_bt(n) for n in S}
    ph = {n: E.phase_stats(s) for n, s in sc.items()}
    fig, axes = plt.subplots(2, 3, figsize=(27, 12))

    ax = axes[0, 0]
    for n, (lab, col, ls) in S.items():
        b = E.bt_stats(bt[n])
        rel = b["_rel"] / b["_rel"].iloc[0]
        ax.plot(rel.index, rel.values, color=col, ls=ls, lw=2.2 if n in (head, combo) else 1.5,
                label=f"{lab}: 年化 {b['超额 2018 起']:+.1%}, 信息比率 {b['信息比率 2018 起']:.2f}, 回撤 {b['回撤 2018 起']:.0%}")
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}"))
    ax.yaxis.set_minor_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}"))
    ax.set_title("① 标准月度回测 (月末出信号, 次月首日收盘调仓, 已扣费): 前 10% ÷ 域内等权", fontsize=13)
    ax.legend(fontsize=10, loc="upper left")

    ax = axes[0, 1]
    ln = pd.read_parquet(bt[combo] / "long_nav.parquet")
    gs = pd.read_parquet(bt[combo] / "group_nav.parquet")
    cm = plt.get_cmap("RdYlGn")
    for i, c in enumerate(gs.columns):
        rel = gs[c] / ln["benchmark_nav"]
        ax.plot(rel.index, (rel / rel.iloc[0]).values, color=cm(i / 9), lw=1.6, label=f"第 {i + 1} 组" + (" (打分最低)" if i == 0 else " (打分最高)" if i == 9 else ""))
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}"))
    ax.yaxis.set_minor_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}"))
    ax.set_title(("② r5b 候选一" if r5b else "② r5 合成") + ": 十组 ÷ 域内等权 的相对净值", fontsize=13)
    ax.legend(fontsize=8, ncol=2, loc="upper left")

    ax = axes[0, 2]
    w = 0.16
    for j, (n, (lab, col, _)) in enumerate(S.items()):
        g = E.bt_stats(bt[n])["十组"]
        ax.bar(np.arange(10) + (j - 2) * w, g, width=w, color=col, label=lab, alpha=0.9)
    ax.axhline(0, color="k", lw=0.8)
    ax.set_xticks(np.arange(10))
    ax.set_xticklabels([f"第 {i + 1} 组" for i in range(10)])
    ax.set_ylabel("年化超额 (%)")
    ax.set_title("③ 十组年化超额 (相对域内等权, 标准月度回测)", fontsize=13)
    ax.legend(fontsize=10)

    for ax, col_, ttl, key in ((axes[1, 0], "ic", "④ 对 5 日收益的累计秩 IC (逐日)", "IC"), (axes[1, 1], "ic20", "⑤ 对 20 日收益的累计秩 IC (逐日)", "IC20")):
        for n, (lab, col, ls) in S.items():
            x = ds[n][col_].dropna()
            ax.plot(x.index, x.cumsum().values, color=col, ls=ls, lw=2.2 if n in (head, combo) else 1.5,
                    label=f"{lab}: 均值 {x.mean():.3f}, 胜率 {(x > 0).mean():.0%}, ICIR {x.mean() / x.std():.2f}")
        ax.set_title(ttl, fontsize=13)
        ax.legend(fontsize=10, loc="upper left")

    ax = axes[1, 2]
    rng = np.random.default_rng(0)
    for j, (n, (lab, col, _)) in enumerate(S.items()):
        r = ph[n]
        vals = np.array(r["相位"])
        ax.scatter(np.full(len(vals), j) + rng.uniform(-0.12, 0.12, len(vals)), vals, color=col, s=42, alpha=0.75)
        ax.hlines(r["均值"] * 100, j - 0.3, j + 0.3, color=col, lw=3)
        if r5b:
            b0 = ph["r2"]
            win = "" if n == "r2" else (f"\n对 r2 占优 {int((r['_超额'] > b0['_超额']).sum())} / {int((r['_信息比率'] > b0['_信息比率']).sum())} / "
                                        f"{int((r['_回撤'] > b0['_回撤']).sum())}")
            ax.text(j, vals.max() + 0.8, f"超额 {r['均值']:.1%}\n信息比率 {r['_信息比率'].mean():.2f}\n回撤 {r['_回撤'].mean():.1%}{win}", ha="center", fontsize=9.5)
        else:
            ax.text(j, vals.max() + 0.8, f"均值 {r['均值']:.1%}\n最差 {r['最差相位']:.1%}", ha="center", fontsize=10)
    ax.axhline(0, color="k", lw=0.8)
    ax.set_ylim(top=max(max(r["相位"]) for r in ph.values()) + (7.5 if r5b else 4.5))
    ax.set_xticks(range(len(S)))
    ax.set_xticklabels([v[0].split(":")[0] for v in S.values()], fontsize=10)
    ax.set_ylabel("前 10% 年化超额 (%)")
    ax.set_title("⑥ 全相位检验: 每 20 日调仓, 起点错开 0–19 天, 每个点是一个相位 (已扣费)", fontsize=13)

    for ax in (axes[0, 0], axes[0, 1], axes[1, 0], axes[1, 1]):
        ax.xaxis.set_major_locator(mdates.YearLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        ax.grid(alpha=0.25)
    for ax in (axes[0, 2], axes[1, 2]):
        ax.grid(alpha=0.25, axis="y")
    fig.suptitle("PRISM-VQ r5b (沪深300, 2016–2026 每年冷启动, 因子值取 α): 对标主复现 r2 —— 多头超额 / 超额稳定性 / 回撤, 2018 年起" if r5b else
                 "PRISM-VQ r5 (沪深300, 2016–2026 每年冷启动, 因子值取 α): 与华源 V3、主复现 r2 的对比, 2018 年起", fontsize=15, y=1.0)
    fig.tight_layout()
    out = E.OUT / "report" / f"{prefix}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=110, bbox_inches="tight")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

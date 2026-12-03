"""r5c 回测图 (SPEC.4.24; 本机运行): 标准月度回测 (前 10% 与前 30 只) + 20 个调仓相位的均值, 对标主复现 r2。全部用种子 0–4。

六幅 (沪深300, 2018 年起, 相对域内等权, 已扣费):
  ① 标准月度回测 · 前 10% 相对净值      ② 标准月度回测 · 前 30 只相对净值      ③ 标准月度回测 · 前 30 只多头绝对净值与基准
  ④ 20 相位均值 · 前 10% 相对净值路径    ⑤ 20 相位均值 · 前 30 只相对净值路径    ⑥ 前 30 只: 20 个相位各自的年化超额
20 相位: 每 20 个交易日调仓一次, 起点依次错开 0–19 天; T 日出信号、T+1 收盘成交、持有到 T+20 收盘; 扣单边千 1.5。相位均值路径 = 20 条相对净值按日取平均。
用法 (AQH 根目录, PYTHONPATH=项目根):  python .../plot_r5c.py <名字=图例>... [--out 前缀] [--title 总标题]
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
COLORS = ["#111111", "#c0392b", "#d9822b", "#2166ac", "#2e9e6b", "#762a83", "#7f8c8d"]
START = E.BT_START


def phase_paths(s: pd.DataFrame, topn: int | None, step: int = 20, fee: float = 0.0015):
    """返回 (20 个相位各自的每期超额序列, 交易日序列)。topn=None 取前 10%, 否则取前 topn 只。"""
    df = E.label_frame()[["date", "symbol", "ret_20d"]].merge(s, on=["date", "symbol"]).dropna()
    df = df[df["date"] >= START]
    days = np.sort(df["date"].unique())
    g = {d: x for d, x in df.groupby("date")}
    out = []
    for k in range(step):
        prev, rows = None, []
        for d in days[k::step]:
            x = g[d]
            top = x.nlargest(topn or max(int(round(len(x) * 0.1)), 1), "pred")
            cur = set(top["symbol"])
            to = 1.0 if prev is None else 1 - len(cur & prev) / len(cur)
            rows.append((d, (1 + top["ret_20d"].mean() - to * 2 * fee) / (1 + x["ret_20d"].mean()) - 1))
            prev = cur
        out.append(pd.Series(dict(rows)))
    return out, pd.DatetimeIndex(days)


def phase_summary(ps) -> dict:
    ann = [(1 + x).prod() ** (252 / (20 * len(x))) - 1 for x in ps]
    ir = [x.mean() / x.std() * np.sqrt(252 / 20) for x in ps]
    mdd = []
    for x in ps:
        nav = np.cumprod(1 + np.r_[0.0, x.to_numpy()])
        mdd.append(float((nav / np.maximum.accumulate(nav) - 1).min()))
    return {"超额": float(np.mean(ann)), "信息比率": float(np.mean(ir)), "回撤": float(np.mean(mdd)), "各相位": np.array(ann)}


def mean_path(ps, days: pd.DatetimeIndex) -> pd.Series:
    """20 条相对净值 (每期收益在下一个调仓日记入) 按日前向填充后取平均。"""
    cols = []
    for x in ps:
        nav = (1 + x).cumprod()
        end = list(x.index[1:]) + [days[-1]]
        s = pd.Series(nav.to_numpy(), index=pd.DatetimeIndex(end))
        s = s[~s.index.duplicated(keep="last")]
        cols.append(s.reindex(days, method="ffill").fillna(1.0))
    return pd.concat(cols, axis=1).mean(axis=1)


def std_stats(rel: pd.Series) -> dict:
    rel = rel / rel.iloc[0]
    dr = rel.pct_change().dropna()
    ann = float(rel.iloc[-1]) ** (252 / max(len(rel) - 1, 1)) - 1
    return {"超额": ann, "信息比率": ann / (dr.std() * np.sqrt(252)), "回撤": float((rel / rel.cummax() - 1).min())}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    prefix = "r5c_backtest"
    if "--out" in argv:
        i = argv.index("--out")
        prefix = argv[i + 1]
        del argv[i:i + 2]
    title = None
    if "--title" in argv:
        i = argv.index("--title")
        title = argv[i + 1]
        del argv[i:i + 2]
    S = dict(a.split("=", 1) for a in argv)
    fig, axes = plt.subplots(2, 3, figsize=(28, 13))
    rows, rng = [], np.random.default_rng(0)
    for j, (n, lab) in enumerate(S.items()):
        col, lw, ls = COLORS[j % len(COLORS)], (2.4 if j <= 1 else 1.6), ("--" if n == "r4e_m" else "-")
        sc = E.score(n)
        ln = pd.read_parquet(E.run_bt(n) / "long_nav.parquet")
        moved = ln["long_nav"].ne(1.0) | ln["benchmark_nav"].ne(1.0)
        ln = ln.iloc[max(ln.index.get_loc(moved.idxmax()) - 1, 0):]
        r10, r30 = ln["long_nav"] / ln["benchmark_nav"], ln["top30_long_nav"] / ln["top30_benchmark_nav"]
        s10, s30 = std_stats(r10), std_stats(r30)
        axes[0, 0].plot(r10.index, (r10 / r10.iloc[0]).values, color=col, lw=lw, ls=ls,
                        label=f"{lab}: {s10['超额']:+.1%} / {s10['信息比率']:.2f} / {s10['回撤']:.0%}")
        axes[0, 1].plot(r30.index, (r30 / r30.iloc[0]).values, color=col, lw=lw, ls=ls,
                        label=f"{lab}: {s30['超额']:+.1%} / {s30['信息比率']:.2f} / {s30['回撤']:.0%}")
        a30 = ln["top30_long_nav"] / ln["top30_long_nav"].iloc[0]
        axes[0, 2].plot(a30.index, a30.values, color=col, lw=lw, ls=ls,
                        label=f"{lab}: 年化 {float(a30.iloc[-1]) ** (252 / (len(a30) - 1)) - 1:+.1%}, 回撤 {float((a30 / a30.cummax() - 1).min()):.0%}")
        if j == 0:
            bm = ln["top30_benchmark_nav"] / ln["top30_benchmark_nav"].iloc[0]
            axes[0, 2].plot(bm.index, bm.values, color="#999999", lw=1.6, ls=":",
                            label=f"域内等权基准: 年化 {float(bm.iloc[-1]) ** (252 / (len(bm) - 1)) - 1:+.1%}, 回撤 {float((bm / bm.cummax() - 1).min()):.0%}")
        p10, days = phase_paths(sc, None)
        p30, _ = phase_paths(sc, 30)
        q10, q30 = phase_summary(p10), phase_summary(p30)
        m10, m30 = mean_path(p10, days), mean_path(p30, days)
        axes[1, 0].plot(m10.index, m10.values, color=col, lw=lw, ls=ls, label=f"{lab}: {q10['超额']:+.1%} / {q10['信息比率']:.2f} / {q10['回撤']:.1%}")
        axes[1, 1].plot(m30.index, m30.values, color=col, lw=lw, ls=ls, label=f"{lab}: {q30['超额']:+.1%} / {q30['信息比率']:.2f} / {q30['回撤']:.1%}")
        v = q30["各相位"] * 100
        axes[1, 2].scatter(np.full(len(v), j) + rng.uniform(-0.13, 0.13, len(v)), v, color=col, s=44, alpha=0.75)
        axes[1, 2].hlines(v.mean(), j - 0.32, j + 0.32, color=col, lw=3)
        axes[1, 2].text(j, v.max() + 0.7, f"均值 {v.mean():.1f}%\n最差 {v.min():.1f}%", ha="center", fontsize=10)
        rows.append({"打分": lab, "标准·前10% 超额": s10["超额"], "标准·前10% 信息比率": s10["信息比率"], "标准·前10% 回撤": s10["回撤"],
                     "标准·前30只 超额": s30["超额"], "标准·前30只 信息比率": s30["信息比率"], "标准·前30只 回撤": s30["回撤"],
                     "20相位·前10% 超额": q10["超额"], "20相位·前10% 信息比率": q10["信息比率"], "20相位·前10% 回撤": q10["回撤"],
                     "20相位·前30只 超额": q30["超额"], "20相位·前30只 信息比率": q30["信息比率"], "20相位·前30只 回撤": q30["回撤"],
                     "20相位·前30只 最差相位": float(v.min()) / 100, "20相位·前30只 最好相位": float(v.max()) / 100})
    titles = [["① 标准月度回测 · 前 10% ÷ 域内等权 (图例: 年化超额 / 信息比率 / 相对回撤)", "② 标准月度回测 · 前 30 只 ÷ 域内等权", "③ 标准月度回测 · 前 30 只多头绝对净值"],
              ["④ 20 相位均值 · 前 10% 的相对净值 (20 条按日平均; 图例为 20 个相位各项的均值)", "⑤ 20 相位均值 · 前 30 只的相对净值", "⑥ 前 30 只: 20 个相位各自的年化超额 (每个点一个相位)"]]
    for a in range(2):
        for b in range(3):
            ax = axes[a, b]
            ax.set_title(titles[a][b], fontsize=13)
            if (a, b) != (1, 2):
                ax.set_yscale("log")
                ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}"))
                ax.yaxis.set_minor_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}"))
                ax.xaxis.set_major_locator(mdates.YearLocator())
                ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
                ax.legend(fontsize=10, loc="upper left")
                ax.grid(alpha=0.25)
    ax = axes[1, 2]
    ax.axhline(0, color="k", lw=0.8)
    ax.set_xticks(range(len(S)))
    ax.set_xticklabels([v.split(" (")[0].replace(": ", ":\n").replace(" + ", "\n+ ") for v in S.values()], fontsize=10)     # 长图例折行, 避免相邻标签重叠
    ax.set_ylabel("前 30 只年化超额 (%)")
    ax.set_ylim(top=ax.get_ylim()[1] + 2.5)
    ax.grid(alpha=0.25, axis="y")
    fig.suptitle(title or "PRISM-VQ r5c (沪深300, 2016–2026 每年冷启动, 因子值取 α, 各 5 个种子): 月度回测与 20 相位均值, 2018 年起, 相对域内等权, 已扣费", fontsize=15, y=1.0)
    fig.tight_layout()
    out = E.OUT / "report" / f"{prefix}.png"
    fig.savefig(out, dpi=110, bbox_inches="tight")
    t = pd.DataFrame(rows)
    t.to_csv(E.OUT / "report" / f"{prefix}.csv", index=False, encoding="utf-8")
    pd.set_option("display.width", 320)
    pd.set_option("display.max_columns", 40)
    print(t.round(3).to_string(index=False))
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

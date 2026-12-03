"""PRISM-VQ r9 评价 (SPEC.4.34): 15 个一级因子值经 r2 模型的非线性合成 vs 三集等权合成 (同测试年), 参照日线候选一。

三条线 (都截到 [2020-01-01, 训练包共同末日]):
  非线性合成   rounds/r9_tf15/preds/h05_l20/style6/oos_ensemble.parquet (阶段二 5 种子集成)
  三集等权     日线 / 30 分钟线 / 周线三版各自 5 种子集成 → 截面百分位等权平均 (同 SPEC.8.36, 换成延伸轮次)
  日线候选一   日线完整轮次 5 种子集成
打分落 rounds/r5/scores/r9_*.parquet, 回测走 backtest_r4 (起点 2020-01-01, 本机, 扣费)。

在 AQH 根目录运行 (PYTHONPATH=项目根):
  python factor/panyue/prism_vq_research/exploration/eval_tf15.py scores [--stale]   # 落三条线的打分 + 两两秩相关
  python .../eval_tf15.py bt [--stale]       # 标准月度回测 (已有则跳过)
  python .../eval_tf15.py stats [--stale]    # 回测 / 全相位 / 逐日指标 / 逐月差 (对三集等权) / 逐年 → rounds/r5/report/r9_tf15*_*.csv
  python .../eval_tf15.py plot [--stale]     # → rounds/r5/report/r9_tf15*_overview.png
--stale: 冒烟, 读 r9_tf15_stale (未延伸数据训练包) 与未延伸的一级轮次。
--lines ew: 只评三集等权 (不读非线性合成, 用户 2026-12-03 "只给我等权版"), 例: scores/bt/stats/plot --lines ew --end 2026-12-01
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_r5 as E  # noqa: E402
from build_pack_tf15 import SOURCES  # noqa: E402

START = "2020-01-01"
WINDOWS = {"2020起": "2020-01-01", "2021起": "2021-01-01", "2024起": "2024-01-01", "2026起": "2026-01-01"}
SC, REP = E.OUT / "scores", E.OUT / "report"
SEEDS = (0, 1, 2, 3, 4)


class Cfg:
    def __init__(self, stale: bool, end: str | None = None, lines: tuple[str, ...] = ("nl", "ew", "d")):
        assert "ew" in lines and set(lines) <= {"nl", "ew", "d"}, lines   # 三集等权是对比基准, 必须在
        self.stale, self.keys = stale, tuple(k for k in ("nl", "ew", "d") if k in lines)
        self.round = "r9_tf15" + ("_stale" if stale else "")
        meta = json.loads((E.ROUNDS / self.round / "cache" / "pack" / "meta.json").read_text(encoding="utf-8"))
        self.end = min(meta["common_end"], end) if end else meta["common_end"]   # --end: 只评到该日 (如先训到 2025 年)
        self.oos = E.ROUNDS / self.round / "preds" / "h05_l20" / "style6" / "oos_ensemble.parquet"
        if "nl" in self.keys and self.oos.exists():   # 非线性合成只训了部分模型年 / 测试段止于先验末日: 各线一起截到它的最后一天
            last = pd.read_parquet(self.oos, columns=["date"])["date"].max()
            self.end = str(min(pd.Timestamp(self.end), last).date())
        self.src = {k: (v[1] if stale else v[0]) for k, v in SOURCES.items()}
        # 起点距末日不足半年的窗口不评 (冒烟只有部分年份时自动跳过)
        self.windows = {w: st for w, st in WINDOWS.items() if pd.Timestamp(st) < pd.Timestamp(self.end) - pd.Timedelta(days=180)}
        suf = ("_stale" if stale else "") + (f"_to{self.end[:4]}" if end else "")
        self.names = {"nl": f"r9_nl{suf}", "ew": f"r9_ew3{suf}", "d": f"r9_d{suf}"}
        self.labels = {"nl": "非线性合成 (r2 模型, 15 个因子)", "ew": "三集等权合成", "d": "日线候选一 (参照)"}
        self.pfx = (self.round + suf.replace("_stale", "") + "_" if not stale else self.round + "_") + ("" if "nl" in self.keys else "_".join(self.keys) + "_")

    def s5(self, k: str) -> str:
        return f"s5:{self.names[k]}"


def _cut(s: pd.DataFrame, end: str) -> pd.DataFrame:
    return s[(s["date"] >= pd.Timestamp(START)) & (s["date"] <= pd.Timestamp(end))].reset_index(drop=True)


def _rank(s: pd.DataFrame) -> pd.Series:
    return s.groupby("date")["pred"].rank(pct=True).set_axis(pd.MultiIndex.from_frame(s[["date", "symbol"]]))


def cmd_scores(c: Cfg) -> None:
    if "nl" in c.keys:
        assert c.oos.exists(), f"{c.round} 还没有拼接后的集成预测 ({c.oos})"
        nl = pd.read_parquet(c.oos, columns=["date", "symbol", "pred"])
        yrs = sorted(nl["date"].dt.year.unique())
        assert c.stale or (yrs == list(range(2020, pd.Timestamp(c.end).year + 1))), f"非线性合成的年份 {yrs} 不完整"
    ens = {k: E.ensemble(r, SEEDS) for k, r in c.src.items()}
    for k, e in ens.items():
        assert e.attrs["seeds"] == list(SEEDS), (k, e.attrs)
    ew = pd.concat([_rank(_cut(e, c.end)).rename(k) for k, e in ens.items()], axis=1)
    assert not ew.isna().any().any(), "三版在共同区间内覆盖不一致"
    out = {"ew": ew.mean(axis=1).rename("pred").reset_index(), "d": _cut(ens["D"], c.end)}
    if "nl" in c.keys:
        out["nl"] = _cut(nl, c.end)
    out = {k: out[k] for k in c.keys}
    for k, s in out.items():
        s.to_parquet(SC / f"{c.names[k]}.parquet", index=False)
        print(f"{c.labels[k]}: {len(s)} 行, {s['date'].min().date()} ~ {s['date'].max().date()}")
    pairs = [(a, b) for a, b in (("nl", "ew"), ("nl", "d"), ("ew", "d")) if a in out and b in out]
    if not pairs:
        return
    w = pd.concat([_rank(out[k]).rename(k) for k in out], axis=1).dropna()
    rows = []
    for a, b in pairs:
        cc = w.groupby(level="date").apply(lambda g: g[a].corr(g[b]))
        yr = cc.groupby(cc.index.year).mean()
        rows.append({"组合": f"{c.labels[a]} × {c.labels[b]}", "全期": cc.mean(), **{str(y): v for y, v in yr.items()}})
    t = pd.DataFrame(rows)
    t.to_csv(REP / f"{c.pfx}rankcorr.csv", index=False, encoding="utf-8")
    print(t.round(3).to_string(index=False))


def _bt_dir(name: str) -> Path:
    return E.OUT / "bt" / "domains" / f"s5_{name}_from{START.replace('-', '')}" / "hs300" / "g10"


def cmd_bt(c: Cfg) -> None:
    import backtest_r4
    for k in c.keys:
        if not (_bt_dir(c.names[k]) / "summary.parquet").exists():
            backtest_r4.run(c.s5(k), "沪深300", START, (10,), "r5")
        print(c.labels[k], "→", _bt_dir(c.names[k]).relative_to(E.OUT), flush=True)


def _rel(c: Cfg, k: str) -> pd.Series:
    ln = pd.read_parquet(_bt_dir(c.names[k]) / "long_nav.parquet")
    moved = ln["long_nav"].ne(1.0) | ln["benchmark_nav"].ne(1.0)
    ln = ln.iloc[max(ln.index.get_loc(moved.idxmax()) - 1, 0):]
    rel = ln["long_nav"] / ln["benchmark_nav"]
    return rel[rel.index <= pd.Timestamp(c.end)]


def _monthly(rel: pd.Series) -> pd.Series:
    return rel.resample("ME").last().pct_change().dropna()


def _t(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.mean() / x.std(ddof=1) * np.sqrt(len(x))) if len(x) > 2 else np.nan


def cmd_stats(c: Cfg) -> None:
    rows, drows = [], []
    for w, st in c.windows.items():
        base = E._from(_rel(c, "ew"), st)
        base_m = _monthly(base / base.iloc[0])
        bph = E.phase_stats(E.score(c.s5("ew")), st)
        bds = E.daily_series(E.score(c.s5("ew")), st, c.end).resample("ME").mean()
        for k in c.keys:
            rel = E._from(_rel(c, k), st)
            rel = rel / rel.iloc[0]
            dr = rel.pct_change().dropna()
            m = _monthly(rel)
            d = (m - base_m).dropna()
            ph = bph if k == "ew" else E.phase_stats(E.score(c.s5(k)), st)
            ds = E.daily_stats(E.score(c.s5(k)), st, c.end)
            rows.append({
                "打分": c.labels[k], "窗口": w,
                "标准回测 超额": E._ann(rel), "标准回测 信息比率": E._ann(rel) / (dr.std() * np.sqrt(252)),
                "标准回测 相对回撤": float((rel / rel.cummax() - 1).min()), "跟踪波动 (逐月)": m.std(ddof=1) * np.sqrt(12),
                "逐月差均值 (对三集等权, 个点)": d.mean() * 100 if k != "ew" else np.nan, "逐月差 t": _t(d) if k != "ew" else np.nan,
                "全相位 超额": ph["均值"], "全相位 信息比率": ph["_信息比率"].mean(), "全相位 回撤": ph["_回撤"].mean(),
                "占优相位 (超额/信息比率/回撤, 对三集等权)": "—" if k == "ew" else
                f"{int((ph['_超额'] > bph['_超额']).sum())}/{int((ph['_信息比率'] > bph['_信息比率']).sum())}/{int((ph['_回撤'] > bph['_回撤']).sum())}",
                "5日IC": ds["IC"], "20日IC": ds["IC20"], "头部5日超额(年化)": ds["头部"], "头部20日超额(年化)": ds["头部20"],
            })
            if k != "ew":
                x = E.daily_series(E.score(c.s5(k)), st, c.end).resample("ME").mean()
                dd = (x - bds).dropna(how="all")
                drows.append({"打分": c.labels[k], "窗口": w,
                              **{f"{n} 差": dd[col].mean() * (252 / h if h else 1) for n, col, h in
                                 (("5日IC", "ic", 0), ("20日IC", "ic20", 0), ("头部5日(年化)", "top", 5), ("头部20日(年化)", "top20", 20))},
                              **{f"{n} t": _t(dd[col]) for n, col in (("5日IC", "ic"), ("20日IC", "ic20"), ("头部5日", "top"), ("头部20日", "top20"))}})
    t, dt = pd.DataFrame(rows), pd.DataFrame(drows)
    t.to_csv(REP / f"{c.pfx}versus.csv", index=False, encoding="utf-8")
    dt.to_csv(REP / f"{c.pfx}daily_diff.csv", index=False, encoding="utf-8")
    yrows = []
    for k in c.keys:
        rel = _rel(c, k)
        ye = pd.concat([rel.iloc[:1], rel.resample("YE").last()])
        yrows.append({"打分": c.labels[k], **{str(i.year): v for i, v in ye.pct_change().dropna().items()}})
    yt = pd.DataFrame(yrows)
    yt.to_csv(REP / f"{c.pfx}yearly.csv", index=False, encoding="utf-8")
    pd.set_option("display.width", 400)
    pd.set_option("display.max_columns", 40)
    for x in (t, dt, yt):
        print(x.round(3).to_string(index=False))


def _cn_dates(loc):
    """中文日期刻度 (ConciseDateFormatter 默认月份是英文缩写)。"""
    import matplotlib.dates as mdates
    return mdates.ConciseDateFormatter(loc, formats=["%Y", "%-m月", "%-d日", "%H:%M", "%H:%M", "%S.%f"],
                                       zero_formats=["", "%Y", "%-m月", "%-m月%-d日", "%H:%M", "%H:%M"],
                                       offset_formats=["", "%Y", "%Y-%m", "%Y-%m-%d", "%Y-%m-%d", "%Y-%m-%d %H:%M"])


def cmd_plot(c: Cfg) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    plt.rcParams["font.family"] = ["Hiragino Sans GB"]
    plt.rcParams["axes.unicode_minus"] = False
    col = {"nl": "#b8323a", "ew": "#1f3a5f", "d": "#7f8c9a"}
    fig = plt.figure(figsize=(15, 11))
    gs = fig.add_gridspec(2, 2, height_ratios=[1.2, 1], hspace=0.3, wspace=0.22)
    wins = list(c.windows.items())
    for i, (w, st) in enumerate([wins[0], wins[-1]]):
        ax = fig.add_subplot(gs[0, i])
        for k in c.keys:
            rel = E._from(_rel(c, k), st)
            rel = rel / rel.iloc[0]
            ax.plot(rel.index, rel.values, color=col[k], lw=2.2 if k != "d" else 1.3, ls="--" if k == "d" else "-", label=c.labels[k])
        ax.axhline(1, color="#999", lw=0.8)
        ax.set_title(f"前 10% 相对域内等权净值 ({w}, 截至 {c.end}, 标准月度回测扣费)", fontsize=11)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.2f}"))
        import matplotlib.dates as mdates
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=8))
        ax.xaxis.set_major_formatter(_cn_dates(ax.xaxis.get_major_locator()))
        ax.grid(alpha=0.3)
        if i == 0:
            ax.legend(fontsize=9, loc="upper left")
    ax = fig.add_subplot(gs[1, 0])
    others = [k for k in c.keys if k != "ew"]
    if others:
        m = {k: _monthly(_rel(c, k)) for k in c.keys}
        for k in others:
            cum = (1 + (m[k] - m["ew"]).dropna()).cumprod()
            ax.plot(cum.index, cum.values, color=col[k], lw=1.8, ls="--" if k == "d" else "-", label=f"{c.labels[k]} 相对三集等权")
        ax.axhline(1, color="#999", lw=0.8)
        ax.set_title("逐月相对收益差的累计 (对三集等权; 向上 = 跑赢三集等权)", fontsize=11)
    else:   # 只有三集等权: 画相对净值的回撤
        rel = E._from(_rel(c, "ew"), wins[0][1])
        dd = (rel / rel.cummax() - 1) * 100
        ax.fill_between(dd.index, dd.values, 0, color=col["ew"], alpha=0.35, lw=0)
        ax.plot(dd.index, dd.values, color=col["ew"], lw=1.0)
        ax.set_title(f"相对净值回撤 (%, {wins[0][0]})", fontsize=11)
    import matplotlib.dates as mdates
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=8))
    ax.xaxis.set_major_formatter(_cn_dates(ax.xaxis.get_major_locator()))
    ax.grid(alpha=0.3)
    if others:
        ax.legend(fontsize=9, loc="upper left")
    ax = fig.add_subplot(gs[1, 1])
    yt = pd.read_csv(REP / f"{c.pfx}yearly.csv").set_index("打分")
    yrs = list(yt.columns)
    x = np.arange(len(yrs))
    bw = 0.8 / len(c.keys)
    for j, k in enumerate(c.keys):
        v = yt.loc[c.labels[k]].to_numpy() * 100
        ax.bar(x + (j - (len(c.keys) - 1) / 2) * bw, v, width=bw, color=col[k], label=c.labels[k])
        if len(c.keys) == 1:
            for xi, vi in zip(x, v):
                ax.text(xi, vi + (0.6 if vi >= 0 else -0.6), f"{vi:.1f}", ha="center", va="bottom" if vi >= 0 else "top", fontsize=9)
    ax.set_xticks(x, [y if y != str(pd.Timestamp(c.end).year) else f"{y}\n(至 {c.end[5:]})" for y in yrs])
    ax.axhline(0, color="#999", lw=0.8)
    ax.set_title("逐年前 10% 相对收益 (%; 标准月度回测)", fontsize=11)
    ax.grid(alpha=0.3, axis="y")
    ax.legend(fontsize=9)
    head = ("r9: 三周期 15 个因子的非线性合成 vs 三集等权" if "nl" in c.keys else
            "三集等权合成 (日线 / 30 分钟线 / 周线, 各 5 种子, 截面百分位等权) 前 10%")
    fig.suptitle(f"{head} (沪深300, 2020-01 ~ {c.end})" + (" [冒烟: 未延伸数据]" if c.stale else ""), fontsize=13, y=0.97)
    out = REP / f"{c.pfx}overview.png"
    fig.savefig(out, dpi=130, bbox_inches="tight")
    print(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["scores", "bt", "stats", "plot"])
    ap.add_argument("--stale", action="store_true")
    ap.add_argument("--end", default=None, help="只评到该日 (如 2025-12-31)")
    ap.add_argument("--lines", default="nl,ew,d", help="评哪几条线 (逗号分隔, 须含 ew); 只要等权版用 --lines ew")
    a = ap.parse_args(argv)
    c = Cfg(a.stale, a.end, tuple(a.lines.split(",")))
    {"scores": cmd_scores, "bt": cmd_bt, "stats": cmd_stats, "plot": cmd_plot}[a.cmd](c)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

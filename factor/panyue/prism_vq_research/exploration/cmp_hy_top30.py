"""三集等权前 30 只 vs 华源 6 个版本 + 主复现 r2, 基准沪深300 全收益指数 H00300 (SPEC.4.36 / 4.40, 用户 2026-12-03)。

在 AQH 根目录运行 (PYTHONPATH=项目根):
  python factor/panyue/prism_vq_research/exploration/cmp_hy_top30.py scores   # 华源各版本打分落 rounds/r5/scores/cmp_hy_*.parquet (11-30 补占位行, 见 SPEC.4.36);
                                                                              # 主复现 r2: 拼 rounds/r2_e (原 2016–2025 + r2_y 延伸推断的 2026, 到 12-02) → cmp_r2e.parquet (SPEC.4.40 追加)
  python .../cmp_hy_top30.py bt       # 标准月度回测 (backtest_r4, 起点 2020-01-01, 已有则跳过) + 占位取反号对照 + r2 原回测与延伸回测重叠段对照
  python .../cmp_hy_top30.py stats    # 绝对 / 相对全收益基准 / 逐月差 (对三集等权) / 全相位 / 逐日 IC / 逐年 → rounds/r5/report/cmp_hy_top30_*.csv
  python .../cmp_hy_top30.py plot     # → rounds/r5/report/cmp_hy_top30_overview.png
三集等权沿用 SPEC.8.39 的回测产物 (s5_r9_ew3_to2026), 净值截到 2026-11-30 (11 月持仓来自 10-30 信号, 11-30 的信号 12-01 收盘才成交)。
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

from quant_core.runtime import paths  # noqa: E402

START, END = "2020-01-01", "2026-11-30"
HY_LAST = pd.Timestamp("2026-11-23")          # 华源打分末日
R2_LAST = pd.Timestamp("2026-12-02")          # 主复现 r2 延伸推断末日 (六风格先验延伸到 12-01 后, SPEC.4.40 追加; 首版只到 11-24)
R2_ROUND, R2_SCORE, R2_PREV = "r2_y", "cmp_r2e", "cmp_r2"   # 推断轮次 / 对比打分 / 首版 (到 11-24, 11-30 占位) 打分
WINDOWS = {"2020起": "2020-01-01", "2021起": "2021-01-01", "2024起": "2024-01-01", "2026起": "2026-01-01"}
SC, REP = E.OUT / "scores", E.OUT / "report"
HY = ["V0", "V2", "V3", "V3_FAST", "V4", "V4_STYLE"]
LINES = ({"ew": ("三集等权", "r9_ew3_to2026")} | {f"hy_{v}": (f"华源 {v.replace('_FAST', ' 快速版').replace('_STYLE', ' 风格版')}", f"cmp_hy_{v.lower()}") for v in HY}
         | {"r2": ("主复现 r2", R2_SCORE)})
COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]   # 分类色第 1–8 位, 固定顺序 (r2 后加, 用第 8 位, 原 7 条线颜色不变)
FEE, N_TOP, STEP = 0.0015, 30, 20
ROUNDS = Path(__file__).resolve().parents[1] / "rounds"
R8X = ROUNDS / "r8x" / "cache" / "pack"
SP = ("preds", "h05_l20", "style6")


def _bt_dir(name: str) -> Path:
    return E.OUT / "bt" / "domains" / f"s5_{name}_from{START.replace('-', '')}" / "hs300" / "g10"


def cmd_scores(_a) -> None:
    root = Path(paths.factor_result_root())
    for v in HY + ["V3_NEGPH"]:
        base = v.replace("_NEGPH", "")
        w = pd.read_parquet(root / f"remote_hy_scores_{base.lower()}" / "score.parquet")
        w = w[(w.index >= pd.Timestamp("2019-12-01")) & (w.index <= HY_LAST)]
        assert w.index.max() == HY_LAST, (v, w.index.max())
        # 占位行: 只把 11 月信号日定在 11-30、截止日延到 11-30 (该信号 12-01 收盘成交, 不进评价区间); 取反号版用来验证占位不影响净值
        ph = w.loc[[HY_LAST]].copy() * (-1 if v.endswith("_NEGPH") else 1)
        ph.index = [pd.Timestamp(END)]
        s = pd.concat([w, ph]).stack().rename("pred").reset_index()
        s.columns = ["date", "symbol", "pred"]
        name = f"cmp_hy_{v.lower()}"
        s.to_parquet(SC / f"{name}.parquet", index=False)
        print(f"{name}: {len(s)} 行, {s['date'].min().date()} ~ {s['date'].max().date()} (真实打分到 {HY_LAST.date()})")
    # 主复现 r2 (SPEC.4.40): 原 2016–2025 年集成 + 延伸推断 (r2_x, 2026 模型年检查点对延伸包 r8x) 的 2026 年
    old = pd.read_parquet(ROUNDS.joinpath("r2", *SP) / "oos_ensemble.parquet")
    new = pd.read_parquet(ROUNDS.joinpath(R2_ROUND, *SP) / "Y2026" / "ensemble.parquet")
    assert new["date"].min() == pd.Timestamp("2026-01-05") and new["date"].max() == R2_LAST, (new["date"].min(), new["date"].max())
    full = pd.concat([old[old["date"] < pd.Timestamp("2026-01-01")], new], ignore_index=True)[["date", "symbol", "pred", "ret"]]
    assert not full.duplicated(["date", "symbol"]).any()
    out = ROUNDS.joinpath("r2_e", *SP)
    out.mkdir(parents=True, exist_ok=True)
    full.to_parquet(out / "oos_ensemble.parquet", index=False)
    print(f"r2_e: {len(full)} 行, {full['date'].min().date()} ~ {full['date'].max().date()} → {out / 'oos_ensemble.parquet'}")
    s = full[(full["date"] >= pd.Timestamp("2019-12-01"))][["date", "symbol", "pred"]]
    if R2_LAST < pd.Timestamp(END):                                     # 打分不到对比末日时补占位行, 同华源
        s = pd.concat([s, s[s["date"] == R2_LAST].assign(date=pd.Timestamp(END))], ignore_index=True)
    s.to_parquet(SC / f"{R2_SCORE}.parquet", index=False)
    print(f"{R2_SCORE}: {len(s)} 行, {s['date'].min().date()} ~ {s['date'].max().date()} (真实打分到 {R2_LAST.date()})")


def cmd_bt(_a) -> None:
    import backtest_r4
    names = [n for _, n in LINES.values() if n != "r9_ew3_to2026"] + ["cmp_hy_v3_negph"]
    for n in names:
        if not (_bt_dir(n) / "summary.parquet").exists():
            backtest_r4.run(f"s5:{n}", "沪深300", START, (10,), "r5")
    a = _top30("cmp_hy_v3")
    b = _top30("cmp_hy_v3_negph")
    d = float((a / b - 1).abs().max())
    print(f"占位取反号对照 (V3, 至 {END}): 前 30 只净值逐日最大相对差 {d:.2e}")
    assert d < 1e-12, "占位行影响了评价区间内的净值"
    # r2 原回测 (打分到 2026-08-17) 与延伸回测在重叠段 (至 08-17) 的前 30 只净值须一致 (SPEC.4.40)
    if not (E.OUT / "bt" / "domains" / f"r2_from{START.replace('-', '')}" / "hs300" / "g10" / "summary.parquet").exists():
        backtest_r4.run("r2", "沪深300", START, (10,), "r5")
    o = pd.read_parquet(E.OUT / "bt" / "domains" / f"r2_from{START.replace('-', '')}" / "hs300" / "g10" / "long_nav.parquet")["top30_long_nav"]
    x = _top30(R2_SCORE)
    for lab, ref in (("原回测 (打分到 08-17)", o), ("首版延伸 (打分到 11-24, 11-30 占位)", _top30(R2_PREV) if (_bt_dir(R2_PREV) / "long_nav.parquet").exists() else None)):
        if ref is None:
            continue
        ov = ref.index.intersection(x.index)
        a, b = x.reindex(ov), ref.reindex(ov)
        d = float(((a / a.iloc[0]) / (b / b.iloc[0]) - 1).abs().max())
        print(f"r2 {lab} vs 当前延伸回测: 重叠 {ov[0].date()} ~ {ov[-1].date()}, 前 30 只净值逐日最大相对差 {d:.2e}")
        assert d < 1e-9, f"r2 延伸回测在重叠段与{lab}不一致"


def _top30(name: str) -> pd.Series:
    ln = pd.read_parquet(_bt_dir(name) / "long_nav.parquet")
    nav = ln["top30_long_nav"]
    moved = nav.ne(1.0)
    nav = nav.iloc[max(nav.index.get_loc(moved.idxmax()) - 1, 0):]
    return nav[nav.index <= pd.Timestamp(END)]


_IDX = None


def index_tr() -> pd.Series:
    """沪深300 全收益指数 H00300 收盘 (米筐指数行情)。"""
    global _IDX
    if _IDX is None:
        from quant_core.matrix import MatrixAdapter
        m = MatrixAdapter().get_matrix("ricequant_cn_eq_index_quote_1d_close", start="2019-12-01", end="2026-12-02")
        if isinstance(m.index, pd.MultiIndex):
            m = m.groupby(level=-1).last()
        _IDX = m["H00300.INDX"].dropna().astype(float)
    return _IDX


def _monthly(x: pd.Series) -> pd.Series:
    return x.resample("ME").last().pct_change().dropna()


def _t(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.mean() / x.std(ddof=1) * np.sqrt(len(x))) if len(x) > 2 else np.nan


def _mdd(x: pd.Series) -> float:
    return float((x / x.cummax() - 1).min())


# ── 前视安全的未来收益面板 (行情 + 沪深300 成分, 到 12-01): 全相位与逐日 IC 用 ──
_PANEL = None


def panel() -> dict:
    global _PANEL
    if _PANEL is None:
        from quant_core.matrix import MatrixAdapter
        ma = MatrixAdapter()

        def g(n):
            x = ma.get_matrix(n, start="2019-12-01", end="2026-12-01")
            return x.groupby(level=-1).last() if isinstance(x.index, pd.MultiIndex) else x
        meta = json.loads((R8X / "meta.json").read_text(encoding="utf-8"))
        dates, syms = pd.to_datetime(meta["dates"]), meta["symbols"]
        mem = pd.DataFrame(np.load(R8X / "member.npy"), index=dates, columns=syms)
        mem = mem[mem.index >= pd.Timestamp("2019-12-01")]
        px = (g("ricequant_cn_eq_stock_quote_1d_close") * g("ricequant_cn_eq_stock_quote_1d_adj_factor")).reindex(index=mem.index, columns=syms)
        idx = index_tr().reindex(mem.index)
        fwd = {h: px.shift(-h) / px.shift(-1) - 1 for h in (5, STEP)}          # T 日信号, T+1 收盘买入, 持有到 T+h 收盘
        ifwd = idx.shift(-STEP) / idx.shift(-1) - 1
        _PANEL = {"mem": mem, "fwd": fwd, "ifwd": ifwd}
    return _PANEL


def _score_wide(name: str) -> pd.DataFrame:
    s = pd.read_parquet(SC / f"{name}.parquet")
    s = s[s["date"] <= HY_LAST]                       # 两边都截到华源真实打分末日 (去掉占位行)
    return s.pivot(index="date", columns="symbol", values="pred")


def phase_stats(name: str, start: str) -> dict:
    """全相位: 每 20 个交易日调仓、持有前 30 只等权, 收益 C_{t+20}/C_{t+1} − 1, 基准同期沪深300 全收益; 换手费用 = 新进占比 × 2 × 千 1.5。"""
    P = panel()
    sw = _score_wide(name).reindex(columns=P["mem"].columns)
    r20, ib = P["fwd"][STEP], P["ifwd"]
    days = [d for d in sw.index if d >= pd.Timestamp(start) and d in r20.index and pd.notna(ib.get(d))]
    out, irs, mdds = [], [], []
    for k in range(STEP):
        prev, xs = None, []
        picks = days[k::STEP]
        for d in picks:
            ok = P["mem"].loc[d] & sw.loc[d].notna() & r20.loc[d].notna()
            x = sw.loc[d][ok]
            top = x.nlargest(N_TOP).index
            cur = set(top)
            to = 1.0 if prev is None else 1 - len(cur & prev) / len(cur)
            xs.append((1 + r20.loc[d, top].mean() - to * 2 * FEE) / (1 + ib.loc[d]) - 1)
            prev = cur
        xs = np.array(xs)
        nav = np.cumprod(1 + xs)
        out.append(nav[-1] ** (252 / (STEP * len(picks))) - 1)
        irs.append(xs.mean() / xs.std() * np.sqrt(252 / STEP))
        mdds.append(float((nav / np.maximum.accumulate(nav) - 1).min()))
    return {"超额": np.array(out), "信息比率": np.array(irs), "回撤": np.array(mdds), "末信号日": str(days[-1].date())}


def daily_ic(name: str, start: str) -> dict:
    P = panel()
    sw = _score_wide(name).reindex(columns=P["mem"].columns)
    res = {}
    for h in (5, STEP):
        f = P["fwd"][h]
        ics = []
        for d in sw.index:
            if d < pd.Timestamp(start) or d not in f.index:
                continue
            ok = P["mem"].loc[d] & sw.loc[d].notna() & f.loc[d].notna()
            if ok.sum() >= 30:
                ics.append(sw.loc[d][ok].rank().corr(f.loc[d][ok].rank()))
        res[h] = float(np.mean(ics)) if ics else np.nan
    return res


def cmd_stats(_a) -> None:
    idx = index_tr()
    navs = {k: _top30(n) for k, (_, n) in LINES.items()}
    first = {k: v.index[0] for k, v in navs.items()}
    assert len(set(first.values())) == 1 and len({v.index[-1] for v in navs.values()}) == 1, (first, {k: v.index[-1] for k, v in navs.items()})
    rows = []
    for w, st in WINDOWS.items():
        base_m = None
        bph = phase_stats(LINES["ew"][1], st)
        for k, (lab, n) in LINES.items():
            nav = E._from(navs[k], st)
            nav = nav / nav.iloc[0]
            bench = idx.reindex(nav.index)
            assert bench.notna().all(), "全收益指数缺日"
            bench = bench / bench.iloc[0]
            rel = nav / bench
            m = _monthly(rel)
            if k == "ew":
                base_m = m
            d = (m - base_m).dropna()
            ph = bph if k == "ew" else phase_stats(n, st)
            ic = daily_ic(n, st)
            rows.append({
                "打分": lab, "窗口": w,
                "绝对年化": E._ann(nav), "绝对最大回撤": _mdd(nav), "基准年化": E._ann(bench),
                "超额 (相对全收益)": E._ann(rel), "信息比率": E._ann(rel) / (rel.pct_change().dropna().std() * np.sqrt(252)),
                "相对回撤": _mdd(rel), "跟踪波动 (逐月)": m.std(ddof=1) * np.sqrt(12),
                "逐月差均值 (对三集等权, 个点)": np.nan if k == "ew" else d.mean() * 100, "逐月差 t": np.nan if k == "ew" else _t(d),
                "全相位 超额": ph["超额"].mean(), "全相位 信息比率": ph["信息比率"].mean(), "全相位 回撤": ph["回撤"].mean(),
                "全相位 最差 / 最好": f"{ph['超额'].min():.3f} / {ph['超额'].max():.3f}",
                "占优相位 (超额/信息比率/回撤, 对三集等权)": "—" if k == "ew" else
                f"{int((ph['超额'] > bph['超额']).sum())}/{int((ph['信息比率'] > bph['信息比率']).sum())}/{int((ph['回撤'] > bph['回撤']).sum())}",
                "5日IC": ic[5], "20日IC": ic[STEP], "全相位末信号日": ph["末信号日"],
            })
            print(w, lab, f"超额 {rows[-1]['超额 (相对全收益)']:.3f}", flush=True)
    t = pd.DataFrame(rows)
    t.to_csv(REP / "cmp_hy_top30_versus.csv", index=False, encoding="utf-8")
    yrows = []
    for k, (lab, _) in LINES.items():
        nav = navs[k]
        rel = nav / (idx.reindex(nav.index) / idx.reindex(nav.index).iloc[0])
        ye = pd.concat([rel.iloc[:1], rel.resample("YE").last()]).pct_change().dropna()
        ya = pd.concat([nav.iloc[:1], nav.resample("YE").last()]).pct_change().dropna()
        yrows.append({"打分": lab, "口径": "超额", **{str(i.year): v for i, v in ye.items()}})
        yrows.append({"打分": lab, "口径": "绝对", **{str(i.year): v for i, v in ya.items()}})
    b = idx.reindex(navs["ew"].index)
    yb = pd.concat([b.iloc[:1], b.resample("YE").last()]).pct_change().dropna()
    yrows.append({"打分": "沪深300 全收益", "口径": "绝对", **{str(i.year): v for i, v in yb.items()}})
    yt = pd.DataFrame(yrows)
    yt.to_csv(REP / "cmp_hy_top30_yearly.csv", index=False, encoding="utf-8")
    pd.set_option("display.width", 400)
    pd.set_option("display.max_columns", 40)
    print(t.round(3).to_string(index=False))
    print(yt.round(3).to_string(index=False))


def cmd_plot(_a) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    plt.rcParams["font.family"] = ["Hiragino Sans GB"]
    plt.rcParams["axes.unicode_minus"] = False

    def cn(ax):
        loc = mdates.AutoDateLocator(maxticks=8)
        ax.xaxis.set_major_locator(loc)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(
            loc, formats=["%Y", "%-m月", "%-d日", "%H:%M", "%H:%M", "%S.%f"],
            zero_formats=["", "%Y", "%-m月", "%-m月%-d日", "%H:%M", "%H:%M"],
            offset_formats=["", "%Y", "%Y-%m", "%Y-%m-%d", "%Y-%m-%d", "%Y-%m-%d %H:%M"]))
        ax.grid(alpha=0.25, lw=0.6)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    idx = index_tr()
    navs = {k: _top30(n) for k, (_, n) in LINES.items()}
    keys = list(LINES)
    fig = plt.figure(figsize=(16, 11.5))
    gs = fig.add_gridspec(2, 2, height_ratios=[1.15, 1], hspace=0.32, wspace=0.18)
    for i, (w, st) in enumerate((("2020起", "2020-01-01"), ("2024起", "2024-01-01"))):
        ax = fig.add_subplot(gs[0, i])
        ends = []
        for j, k in enumerate(keys):
            nav = E._from(navs[k], st)
            b = idx.reindex(nav.index)
            rel = (nav / nav.iloc[0]) / (b / b.iloc[0])
            ax.plot(rel.index, rel.values, color=COLORS[j], lw={"ew": 2.6, "r2": 2.0}.get(k, 1.3), alpha=1 if k in ("ew", "r2") else 0.9,
                    label=LINES[k][0], zorder=3 if k == "ew" else 2)
            ends.append((float(rel.iloc[-1]), rel.index[-1]))
        lo, hi = ax.get_ylim()
        gap, ys = (hi - lo) * 0.03, []
        for v, _ in sorted(ends):                          # 终点数字按数值排开, 相邻至少隔 3% 纵轴高度
            ys.append(max(v, ys[-1] + gap) if ys else v)
        dx = (rel.index[-1] - rel.index[0]) * 0.012
        for (v, x), y in zip(sorted(ends), ys):
            ax.annotate(f"{v:.2f}", (x, v), xytext=(x + dx, y), textcoords="data", fontsize=8, color="#333", va="center",
                        annotation_clip=False)
        ax.axhline(1, color="#999", lw=0.8)
        ax.set_title(f"前 30 只相对沪深300 全收益 ({w}, 至 {END}, 月末调仓扣费)", fontsize=11)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.2f}"))
        cn(ax)
        if i == 0:
            ax.legend(fontsize=9, loc="upper left", frameon=False)
    ax = fig.add_subplot(gs[1, 0])
    b = idx.reindex(navs["ew"].index)
    for j, k in enumerate(keys):
        nav = navs[k] / navs[k].iloc[0]
        ax.plot(nav.index, nav.values, color=COLORS[j], lw={"ew": 2.2, "r2": 1.8}.get(k, 1.1), label=LINES[k][0], zorder=3 if k == "ew" else 2)
    ax.plot(b.index, (b / b.iloc[0]).values, color="#555", lw=1.6, ls="--", label="沪深300 全收益")
    ax.set_title("前 30 只绝对净值 (2020起) 与基准", fontsize=11)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.1f}"))
    cn(ax)
    ax.legend(fontsize=8, loc="upper left", frameon=False, ncol=2)
    ax = fig.add_subplot(gs[1, 1])
    yt = pd.read_csv(REP / "cmp_hy_top30_yearly.csv")
    yt = yt[yt["口径"] == "超额"].set_index("打分")
    yrs = [c for c in yt.columns if c.isdigit()]
    x = np.arange(len(yrs))
    bw = 0.84 / len(keys)
    for j, k in enumerate(keys):
        v = yt.loc[LINES[k][0], yrs].to_numpy(dtype=float) * 100
        ax.bar(x + (j - (len(keys) - 1) / 2) * bw, v, width=bw * 0.92, color=COLORS[j], label=LINES[k][0])
    ax.set_xticks(x, [y if y != "2026" else "2026\n(至 11-30)" for y in yrs])
    ax.axhline(0, color="#999", lw=0.8)
    ax.set_title("逐年超额 (%, 相对沪深300 全收益, 月末调仓)", fontsize=11)
    ax.grid(alpha=0.25, axis="y", lw=0.6)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.suptitle(f"三集等权、主复现 r2 vs 华源 6 个版本: 沪深300 前 30 只, 基准沪深300 全收益指数 (2020-01 ~ {END})", fontsize=13, y=0.975)
    out = REP / "cmp_hy_top30_overview.png"
    fig.savefig(out, dpi=130, bbox_inches="tight")
    print(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["scores", "bt", "stats", "plot"])
    a = ap.parse_args(argv)
    {"scores": cmd_scores, "bt": cmd_bt, "stats": cmd_stats, "plot": cmd_plot}[a.cmd](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

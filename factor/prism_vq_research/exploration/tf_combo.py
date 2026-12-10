"""SPEC.4.32 诊断: 候选一的日线 / 日内线 / 周线三版打分 —— 两两截面秩相关与按秩合成 (配候选一 10 种子集成作权重对照)。

两个版本 (第二个参数, 默认 h60):
  h60  日线 / 一小时线 `r7_h60` / 周线; 一小时线只训了模型年 2016–2025, 统计截到 2025-12-31; 产物前缀 tfc_
  m30  日线 / 30 分钟线 `r7_m30` / 周线 (用户 2026-12-02 裁定替换一小时线); 统计到 2026-08-17; 产物前缀 tfc_m30_

在 AQH 根目录运行 (PYTHONPATH=项目根):
  python factor/panyue/prism_vq_research/exploration/tf_combo.py build [h60|m30]   # 落日内线集成与各合成打分 (rounds/r5/scores/<前缀>*.parquet)
  python .../tf_combo.py corr   [h60|m30]   # 两两秩相关 (全期 / 逐年) → rounds/r5/report/<前缀>rankcorr.csv
  python .../tf_combo.py bt     [h60|m30]   # 标准月度回测 (backtest_r4, 已有则跳过)
  python .../tf_combo.py stats  [h60|m30]   # 回测 / 全相位 / 逐日指标 / 逐月差 → <前缀>versus.csv
  python .../tf_combo.py icdiff [h60|m30]   # 逐日指标对日线的逐月配对差 t + 逐年 → <前缀>daily_diff.csv、<前缀>yearly.csv
  python .../tf_combo.py plot   [h60|m30]   # → rounds/r5/report/<前缀>overview.png
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_r5 as E  # noqa: E402

SC = E.OUT / "scores"
REP = E.OUT / "report"
BASE = "s5:r5_n_fd2_h20eq_s01234"
D10 = "s5:r5_n_fd2_h20eq_s0123456789"
WEEK = "s5:r8_w5_s01234"

VARIANTS = {
    "h60": {"round": "r7_h60", "lab": "一小时线", "end": "2025-12-31", "pfx": "tfc_", "k": "h",
            "windows": {"2018起": "2018-01-01", "2021起": "2021-01-01"}},
    "m30": {"round": "r7_m30", "lab": "30 分钟线", "end": "2026-08-17", "pfx": "tfc_m30_", "k": "m",
            "windows": {"2018起": "2018-01-01", "2021起": "2021-01-01", "2024起": "2024-01-01"}},
}
V = VARIANTS[sys.argv[2] if len(sys.argv) > 2 else "h60"]
END, WINDOWS, PFX, LAB = V["end"], V["windows"], V["pfx"], V["lab"]
INTRA = f"s5:{V['round']}_s01234"
K = V["k"]
# 合成名沿用 h60 版的旧名 (tfc_dh / tfc_dw / tfc_hw / tfc_dhw), m30 版为 tfc_m30_dm / tfc_m30_dw / tfc_m30_mw / tfc_m30_dmw
COMBOS = {f"{PFX}d{K}": [BASE, INTRA], f"{PFX}dw": [BASE, WEEK], f"{PFX}{K}w": [INTRA, WEEK], f"{PFX}d{K}w": [BASE, INTRA, WEEK]}
SINGLE = {BASE: "日线 (候选一)", INTRA: LAB, WEEK: "周线"}
LINES = {  # 回测对比的各条线, 顺序即作图 / 表格顺序
    BASE: "日线 (候选一, 5 个模型)",
    D10: "权重对照: 日线 10 种子 (10 个模型)",
    INTRA: LAB,
    WEEK: "周线",
    f"s5:{PFX}d{K}": f"日线 + {LAB} (10 个模型)",
    f"s5:{PFX}dw": "日线 + 周线 (10 个模型)",
    f"s5:{PFX}{K}w": f"{LAB} + 周线",
    f"s5:{PFX}d{K}w": "三者合成 (15 个模型)",
}


def _rank(name: str) -> pd.Series:
    s = E.score(name)
    return s.groupby("date")["pred"].rank(pct=True).set_axis(pd.MultiIndex.from_frame(s[["date", "symbol"]])).rename(name)


def cmd_build() -> None:
    f = SC / f"{V['round']}_s01234.parquet"
    e = E.ensemble(V["round"], (0, 1, 2, 3, 4))
    assert e.attrs["seeds"] == [0, 1, 2, 3, 4], e.attrs
    if f.exists():  # 已有 (他会话落的) 集成文件: 核对与本机逐种子现算一致
        o = pd.read_parquet(f).set_index(["date", "symbol"])["pred"]
        j = pd.concat([o, e.set_index(["date", "symbol"])["pred"]], axis=1, join="inner")
        assert len(j) == len(o) == len(e), (len(j), len(o), len(e))
        print(f"{LAB}集成文件已存在, 与逐种子现算最大绝对差 {float((j.iloc[:, 0] - j.iloc[:, 1]).abs().max()):.2e}")
    else:
        e.to_parquet(f, index=False)
    print(f"{LAB}集成 {len(e)} 行, {e['date'].min().date()} ~ {e['date'].max().date()}")
    ranks = {n: _rank(n) for n in (BASE, INTRA, WEEK)}
    for new, parts in COMBOS.items():
        ens = pd.concat([ranks[p] for p in parts], axis=1).mean(axis=1).rename("pred").reset_index()
        ens.to_parquet(SC / f"{new}.parquet", index=False)
        print(f"{new}: {len(ens)} 行, {ens['date'].min().date()} ~ {ens['date'].max().date()}")
    # 与周线会话的 r8_combo 核对 (同一口径应一致)
    a = pd.read_parquet(SC / f"{PFX}dw.parquet").set_index(["date", "symbol"])["pred"]
    b = pd.read_parquet(SC / "r8_combo.parquet").set_index(["date", "symbol"])["pred"]
    j = pd.concat([a, b], axis=1, join="inner")
    print(f"{PFX}dw vs r8_combo: 共同 {len(j)} 行, 最大绝对差 {float((j.iloc[:, 0] - j.iloc[:, 1]).abs().max()):.2e}")


def cmd_corr() -> None:
    names = {**SINGLE, "s5:r5_n_fd2_h20eq_s56789": "日线 (种子 5–9)"}
    w = pd.concat([_rank(n) for n in names], axis=1)
    w = w[w.index.get_level_values("date") <= pd.Timestamp(END)]
    pairs = [(BASE, INTRA), (BASE, WEEK), (INTRA, WEEK), (BASE, "s5:r5_n_fd2_h20eq_s56789")]
    rows = []
    for a, b in pairs:
        x = w[[a, b]].dropna()
        c = x.groupby(level="date").apply(lambda g: g[a].corr(g[b]))
        yr = c.groupby(c.index.year).mean()
        rows.append({"组合": f"{names[a]} × {names[b]}", "全期": c.mean(), "最低年": yr.min(), "最高年": yr.max(),
                     **{str(y): v for y, v in yr.items()}, "天数": len(c)})
    t = pd.DataFrame(rows)
    REP.mkdir(parents=True, exist_ok=True)
    t.to_csv(REP / f"{PFX}rankcorr.csv", index=False, encoding="utf-8")
    pd.set_option("display.width", 300)
    print(t.round(3).to_string(index=False))


def cmd_bt() -> None:
    for n in LINES:
        d = E.run_bt(n)
        print(n, "→", d.relative_to(E.OUT), flush=True)


def _rel_nav(name: str) -> pd.Series:
    ln = pd.read_parquet(E.bt_dir(name) / "long_nav.parquet")
    moved = ln["long_nav"].ne(1.0) | ln["benchmark_nav"].ne(1.0)
    ln = ln.iloc[max(ln.index.get_loc(moved.idxmax()) - 1, 0):]
    rel = ln["long_nav"] / ln["benchmark_nav"]
    return rel[rel.index <= pd.Timestamp(END)]


def _monthly(rel: pd.Series) -> pd.Series:
    return rel.resample("ME").last().pct_change().dropna()


def _t(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.mean() / x.std(ddof=1) * np.sqrt(len(x))) if len(x) > 2 else np.nan


def cmd_stats() -> None:
    rows = []
    for w, st in WINDOWS.items():
        base_rel = E._from(_rel_nav(BASE), st)
        base_m = _monthly(base_rel / base_rel.iloc[0])
        bph = E.phase_stats(E.score(BASE).query("date <= @END"), st)
        for n, lab in LINES.items():
            rel = E._from(_rel_nav(n), st)
            rel = rel / rel.iloc[0]
            dr = rel.pct_change().dropna()
            m = _monthly(rel)
            d = (m - base_m).dropna()
            ph = bph if n == BASE else E.phase_stats(E.score(n).query("date <= @END"), st)
            ds = E.daily_stats(E.score(n), st, END)
            rows.append({
                "打分": lab, "窗口": w,
                "标准回测 超额": E._ann(rel), "标准回测 信息比率": E._ann(rel) / (dr.std() * np.sqrt(252)),
                "标准回测 相对回撤": float((rel / rel.cummax() - 1).min()), "跟踪波动 (逐月)": m.std(ddof=1) * np.sqrt(12),
                "逐月差均值 (对日线, 个点)": d.mean() * 100 if n != BASE else np.nan, "逐月差 t": _t(d) if n != BASE else np.nan,
                "全相位 超额": ph["均值"], "全相位 信息比率": ph["_信息比率"].mean(), "全相位 回撤": ph["_回撤"].mean(),
                "占优相位 (超额/信息比率/回撤)": "—" if n == BASE else
                f"{int((ph['_超额'] > bph['_超额']).sum())}/{int((ph['_信息比率'] > bph['_信息比率']).sum())}/{int((ph['_回撤'] > bph['_回撤']).sum())}",
                "5日IC": ds["IC"], "20日IC": ds["IC20"], "头部5日超额(年化)": ds["头部"], "头部20日超额(年化)": ds["头部20"],
            })
            print(w, lab, "完成", flush=True)
    t = pd.DataFrame(rows)
    t.to_csv(REP / f"{PFX}versus.csv", index=False, encoding="utf-8")
    pd.set_option("display.width", 400)
    pd.set_option("display.max_columns", 40)
    print(t.round(3).to_string(index=False))


def cmd_icdiff() -> None:
    """逐日指标对日线的逐月配对差 (月内日均之差) 的均值与 t: 5 / 20 日 IC、头部 5 / 20 日超额; 另出逐年表。"""
    base = E.daily_series(E.score(BASE), None, END)
    rows = []
    for w, st in WINDOWS.items():
        bm = base[base.index >= pd.Timestamp(st)].resample("ME").mean()
        for n, lab in LINES.items():
            if n == BASE:
                continue
            x = E.daily_series(E.score(n), st, END).resample("ME").mean()
            d = (x - bm).dropna(how="all")
            rows.append({"打分": lab, "窗口": w, **{f"{k} 差": d[c].mean() * (252 / h if h else 1) for k, c, h in
                                                  (("5日IC", "ic", 0), ("20日IC", "ic20", 0), ("头部5日(年化)", "top", 5), ("头部20日(年化)", "top20", 20))},
                         **{f"{k} t": _t(d[c]) for k, c in (("5日IC", "ic"), ("20日IC", "ic20"), ("头部5日", "top"), ("头部20日", "top20"))}})
    t = pd.DataFrame(rows)
    t.to_csv(REP / f"{PFX}daily_diff.csv", index=False, encoding="utf-8")
    mrows = []
    for n, lab in LINES.items():
        rel = _rel_nav(n)
        ye = pd.concat([rel.iloc[:1], rel.resample("YE").last()])
        mrows.append({"打分": lab, **{str(k.year): v for k, v in ye.pct_change().dropna().items()}})
    pd.DataFrame(mrows).to_csv(REP / f"{PFX}yearly.csv", index=False, encoding="utf-8")
    pd.set_option("display.width", 300)
    print(t.round(3).to_string(index=False))
    print(pd.DataFrame(mrows).round(3).to_string(index=False))


def cmd_plot() -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    plt.rcParams["font.family"] = ["Hiragino Sans GB"]
    plt.rcParams["axes.unicode_minus"] = False
    corr = pd.read_csv(REP / f"{PFX}rankcorr.csv")
    vs = pd.read_csv(REP / f"{PFX}versus.csv")
    fig = plt.figure(figsize=(15, 12))
    gs = fig.add_gridspec(2, 2, height_ratios=[1.25, 1], hspace=0.32, wspace=0.32)
    col = {LINES[BASE]: "#1f3a5f", LINES[D10]: "#7f8c9a", LAB: "#d98c2b", "周线": "#4f9a6a", LINES[f"s5:{PFX}d{K}w"]: "#b8323a",
           LINES[f"s5:{PFX}d{K}"]: "#a66fb5", LINES[f"s5:{PFX}dw"]: "#3fa7c4"}
    end_txt = pd.Timestamp(END).strftime("%Y-%m")
    for i, (w, st) in enumerate(list(WINDOWS.items())[:2]):
        ax = fig.add_subplot(gs[0, i])
        for n, lab in LINES.items():
            if lab not in col:
                continue
            rel = E._from(_rel_nav(n), st)
            rel = rel / rel.iloc[0]
            lw = 2.2 if lab.startswith(("日线 (候选一", "三者")) else 1.3
            ls = "--" if lab.startswith("权重对照") else "-"
            ax.plot(rel.index, rel.values, color=col[lab], lw=lw, ls=ls, label=lab)
        ax.axhline(1, color="#999", lw=0.8)
        ax.set_title(f"前 10% 相对域内等权净值 ({w}, 截至 {end_txt}, 标准月度回测扣费)", fontsize=11)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.2f}"))
        ax.grid(alpha=0.3)
        if i == 0:
            ax.legend(fontsize=8.5, loc="upper left")
    ax = fig.add_subplot(gs[1, 0])
    yrs = [c for c in corr.columns if c.isdigit()]
    cc = ["#d98c2b", "#4f9a6a", "#8a6bbf", "#7f8c9a"]
    for k, r in corr.iterrows():
        ax.plot([int(y) for y in yrs], [r[y] for y in yrs], marker="o", color=cc[k], label=f"{r['组合']} (全期 {r['全期']:.2f})",
                ls="--" if "种子" in r["组合"] else "-")
    ax.set_ylim(0, 1)
    ax.set_title("两两打分截面秩相关 (逐年均值; 虚线 = 日线两组种子, 同模型的上限参照)", fontsize=11)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8.5, loc="lower left")
    ax = fig.add_subplot(gs[1, 1])
    v = vs[vs["窗口"] == "2018起"].reset_index(drop=True)
    y = np.arange(len(v))
    ax.barh(y - 0.2, v["标准回测 超额"] * 100, height=0.4, color="#1f3a5f", label="标准月度回测 超额")
    ax.barh(y + 0.2, v["全相位 超额"] * 100, height=0.4, color="#d98c2b", label="全相位均值 超额")
    for k, r in v.iterrows():
        txt = "" if pd.isna(r["逐月差 t"]) else f"  逐月差 t {r['逐月差 t']:+.2f}"
        ax.text(max(r["标准回测 超额"], r["全相位 超额"]) * 100 + 0.3, k, f"回撤 {r['标准回测 相对回撤']*100:.0f}%{txt}", va="center", fontsize=8.5)
    ax.set_yticks(y, v["打分"], fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(0, max(v["标准回测 超额"].max(), v["全相位 超额"].max()) * 100 + 10)
    ax.set_title("2018 起年化超额 (%; 标注 = 标准回测相对回撤与对日线逐月差 t)", fontsize=11)
    ax.legend(fontsize=8.5, loc="upper right")
    ax.grid(alpha=0.3, axis="x")
    start = pd.Timestamp(E.score(INTRA)["date"].min()).year
    fig.suptitle(f"候选一: 日线 / {LAB} / 周线三版打分的相关与合成 (沪深300, {start}-01 ~ {END} 共同区间)", fontsize=13, y=0.97)
    out = REP / f"{PFX}overview.png"
    fig.savefig(out, dpi=130, bbox_inches="tight")
    print(out)


if __name__ == "__main__":
    {"build": cmd_build, "corr": cmd_corr, "bt": cmd_bt, "stats": cmd_stats, "icdiff": cmd_icdiff, "plot": cmd_plot}[sys.argv[1]]()

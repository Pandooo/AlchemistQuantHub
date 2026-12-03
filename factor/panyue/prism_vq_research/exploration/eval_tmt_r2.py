"""SPEC.4.41: 科技域补主复现 R2 版 —— 与 SPEC.4.37 三版及三集等权同口径并列 (本机)。

R2 版 = SPEC.4.12 的科技域内训练版 r3_tech (主复现 r2 同训练器同设定, 每年冷启动, 模型年 2016–2026),
2026 模型年用原检查点对延伸包 tmt_pxs (六风格先验到 12-01) 推断到 12-02 (轮次 r3_tech_y), 拼成 r3_tech_e。
评价完全复用 eval_tmt.py (TMT 分支会话的脚本, 本文件不改它): 打分截取 / 回测 / 全相位 / 逐日指标 / 逐月差都走它的函数,
只把线换成 三集等权 + 三版 + R2 (R2 取代它的 "参照: 至 2026-08" 线), 表与图写到 rounds/r5/report/tmt_r2/。

在 AQH 根目录运行 (PYTHONPATH=项目根):
  python factor/panyue/prism_vq_research/exploration/eval_tmt_r2.py stitch   # r3_tech 2016–2025 + r3_tech_y 2026 → r3_tech_e
  python .../eval_tmt_r2.py check    # 一致性门: 标准化统计量 = 检查点记录; 重叠段逐行 / 集成秩相关 / 月末前 30 只
  python .../eval_tmt_r2.py scores   # → rounds/r5/scores/tmt_r2e.parquet (截到 [START, END])
  python .../eval_tmt_r2.py bt       # 只跑 R2 线的科技域标准月度回测 (三版回测须已由 eval_tmt.py bt 生成)
  python .../eval_tmt_r2.py stats    # → rounds/r5/report/tmt_r2/tmt_versus.csv、tmt_yearly.csv
  python .../eval_tmt_r2.py plot     # → rounds/r5/report/tmt_r2/tmt_r2_overview.png
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_r5 as E  # noqa: E402
import eval_tmt as T  # noqa: E402

R2_LINE = ("主复现 R2 (科技域内训练)", "tmt_r2e")
T.LINES = {k: v for k, v in T.LINES.items() if k != "ref"} | {"r2": R2_LINE}
T.COLORS = {**T.COLORS, "r2": "#d1495b"}
T.REP = E.OUT / "report" / "tmt_r2"
T.REP.mkdir(parents=True, exist_ok=True)
CFG = ("h05_l20", "style6")
ORIG, EXT, FULL = "r3_tech", "r3_tech_y", "r3_tech_e"
OVERLAP = ("2026-01-05", "2026-08-17")


def _preds(rnd: str) -> Path:
    return E.ROUNDS / rnd / "preds" / CFG[0] / CFG[1]


def cmd_stitch(_a) -> None:
    old = pd.read_parquet(_preds(ORIG) / "oos_ensemble.parquet")
    new = pd.read_parquet(_preds(EXT) / "Y2026" / "ensemble.parquet")
    assert json.loads((_preds(EXT) / "Y2026" / "summary.json").read_text())["year"] == 2026
    df = pd.concat([old[old["date"].dt.year < 2026], new], ignore_index=True).sort_values(["date", "symbol"])
    assert sorted(df["date"].dt.year.unique()) == list(range(2016, 2027))
    out = _preds(FULL) / "oos_ensemble.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".parquet.tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, out)
    print(f"→ {out.relative_to(E.ROUNDS)}: {len(df)} 行, {df['date'].min().date()} ~ {df['date'].max().date()}; "
          f"2026 年 {new['date'].nunique()} 日 (原 {old[old['date'].dt.year == 2026]['date'].nunique()} 日), 日均 {new.groupby('date').size().mean():.0f} 只")


def cmd_check(_a) -> None:
    import torch
    os.environ.update(PRISM_ROUND=EXT, PRISM_PACK_ROUND="tmt_pxs", PRISM_TRAIN_DOMAIN="科技")
    import train_r2 as R
    ck = E.ROUNDS / EXT / "checkpoints" / CFG[0] / CFG[1] / "Y2026"
    rec = torch.load(ck / "stage1_s42.pt", map_location="cpu", weights_only=False)
    gp = R.GpuPackR2(E.ROUNDS / "tmt_pxs" / "cache" / "pack", CFG[1], 5, 20, 2026, torch.device("cpu"))
    ok = True
    for k in ("feature_median", "feature_scale", "prior_median", "prior_scale"):
        a, b = np.asarray(gp.norm[k]), np.asarray(rec["norm"][k])
        d = float(np.max(np.abs(a - b) / np.maximum(np.abs(b), 1e-12)))
        ok &= d < 1e-6
        print(f"① {k}: 最大相对差 {d:.2e}")
    print(f"① 拟合样本行数: 重算 {gp.norm['fit_rows']} / 检查点 {rec['norm']['fit_rows']}; 训练段 {gp.segments['train']} / {tuple(rec['segments']['train'])}; "
          f"验证段 {gp.segments['valid']} / {tuple(rec['segments']['valid'])}; 测试段 {gp.segments['test']}")
    ok &= gp.norm["fit_rows"] == rec["norm"]["fit_rows"] and tuple(gp.segments["train"]) == tuple(rec["segments"]["train"])
    del gp
    lo, hi = map(pd.Timestamp, OVERLAP)
    o = pd.read_parquet(_preds(ORIG) / "Y2026" / "s0.parquet").set_index(["date", "symbol"])
    n = pd.read_parquet(_preds(EXT) / "Y2026" / "s0.parquet").set_index(["date", "symbol"])
    n = n[(n.index.get_level_values(0) >= lo) & (n.index.get_level_values(0) <= hi)]
    assert o.index.sort_values().equals(n.index.sort_values()), f"② 重叠段行集合不同: 原 {len(o)} / 新 {len(n)}"
    m = o.join(n, lsuffix="_o", rsuffix="_n")
    code = [c for c in o.columns if c.startswith("code")]
    diff = (m["pred_o"] - m["pred_n"]).abs()
    same = (m[f"{code[0]}_o"] == m[f"{code[0]}_n"]) if code else pd.Series(True, index=m.index)
    print(f"② 种子 0: {len(m)} 行; 码本分配一致 {int(same.sum())} 行, 最大差 {float(diff[same].max()):.2e}; 翻转 {int((~same).sum())} 行 "
          f"(差 {float(diff[~same].min()) if (~same).any() else 0:.3g}–{float(diff[~same].max()) if (~same).any() else 0:.3g})")
    ok &= float(diff[same].max()) <= 1e-5
    oe = pd.read_parquet(_preds(ORIG) / "oos_ensemble.parquet")
    oe = oe[(oe["date"] >= lo) & (oe["date"] <= hi)].set_index(["date", "symbol"])["pred"]
    ne = pd.read_parquet(_preds(EXT) / "Y2026" / "ensemble.parquet")
    ne = ne[(ne["date"] >= lo) & (ne["date"] <= hi)].set_index(["date", "symbol"])["pred"]
    j = pd.concat([oe.rename("o"), ne.rename("n")], axis=1)
    assert not j.isna().any().any(), "② 集成行集合不同"
    rc = j.groupby(level="date").apply(lambda g: g["o"].corr(g["n"], method="spearman"))
    ok &= float(rc.min()) >= 0.999
    me = j.index.get_level_values(0).to_series().groupby(j.index.get_level_values(0).to_period("M")).max().unique()
    hold = []
    for d in me:
        g = j.loc[d]
        a, b = set(g.nlargest(30, "o").index), set(g.nlargest(30, "n").index)
        k = max(int(round(len(g) * 0.1)), 1)
        a10, b10 = set(g.nlargest(k, "o").index), set(g.nlargest(k, "n").index)
        hold.append((str(pd.Timestamp(d).date()), len(a & b), len(a10 & b10), k))
    print(f"② 集成: 逐日秩相关最小 {float(rc.min()):.5f} (均值 {float(rc.mean()):.5f}); 月末前 30 只 / 前 10% 重合: {hold}")
    ok &= all(x[1] == 30 for x in hold)
    print("一致性门:", "通过" if ok else "未通过 —— 停, 不评")
    if not ok:
        raise SystemExit(1)


def cmd_scores(_a) -> None:
    s = T._cut(pd.read_parquet(_preds(FULL) / "oos_ensemble.parquet", columns=["date", "symbol", "pred"]))
    s.to_parquet(E.OUT / "scores" / f"{R2_LINE[1]}.parquet", index=False)
    print(f"{R2_LINE[0]}: {len(s)} 行, {s['date'].min().date()} ~ {s['date'].max().date()}, 日均 {s.groupby('date').size().mean():.0f} 只")
    miss = [T.LINES[k][1] for k in ("ew", "d", "m", "w") if not (E.OUT / "scores" / f"{T.LINES[k][1]}.parquet").exists()]
    if miss:
        print(f"三版打分尚未齐 ({miss}), 秩相关待 eval_tmt.py scores 跑完后再算")
        return
    ew = pd.read_parquet(E.OUT / "scores" / f"{T.LINES['ew'][1]}.parquet")
    rk = pd.concat([T._rank(s).rename("r2"), T._rank(ew).rename("ew")], axis=1)
    cover = rk.notna().groupby(level="date").sum()
    print(f"与三集等权的覆盖: 两者都有 {int(rk.dropna().shape[0])} 行; 只有 R2 {int((rk['r2'].notna() & rk['ew'].isna()).sum())} 行, "
          f"只有三集等权 {int((rk['ew'].notna() & rk['r2'].isna()).sum())} 行; 日均只数 R2 {cover['r2'].mean():.0f} / 三集等权 {cover['ew'].mean():.0f}")
    rk = rk.dropna()
    cc = rk.groupby(level="date").apply(lambda g: g["r2"].corr(g["ew"]))
    t = pd.DataFrame([{"组合": f"{R2_LINE[0]} × 三集等权", "全期": cc.mean(), **{str(y): v for y, v in cc.groupby(cc.index.year).mean().items()}}])
    for k in ("d", "m", "w"):
        x = pd.read_parquet(E.OUT / "scores" / f"{T.LINES[k][1]}.parquet")
        q = pd.concat([T._rank(s).rename("r2"), T._rank(x).rename(k)], axis=1).dropna()
        c = q.groupby(level="date").apply(lambda g: g["r2"].corr(g[k]))
        t.loc[len(t)] = {"组合": f"{R2_LINE[0]} × {T.LINES[k][0]}", "全期": c.mean(), **{str(y): v for y, v in c.groupby(c.index.year).mean().items()}}
    t.to_csv(T.REP / "tmt_r2_rankcorr.csv", index=False, encoding="utf-8")
    print(t.round(3).to_string(index=False))


def cmd_bt(_a) -> None:
    missing = [k for k in ("ew", "d", "m", "w") if not (T._bt_dir(k) / "summary.parquet").exists()]
    lines = T.LINES
    T.LINES = {"r2": R2_LINE}
    try:
        T.cmd_bt(None)
    finally:
        T.LINES = lines
    if missing:
        print(f"注意: 三版回测尚未生成 ({missing}), 需等 eval_tmt.py bt 跑完再 stats")


def cmd_stats(_a) -> None:
    T.cmd_stats(None)


def cmd_plot(_a) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    plt.rcParams["font.family"] = ["Hiragino Sans GB"]
    plt.rcParams["axes.unicode_minus"] = False
    END = T.END
    fig = plt.figure(figsize=(15, 16))
    gs = fig.add_gridspec(3, 2, height_ratios=[1.2, 1.2, 1], hspace=0.32, wspace=0.2)
    order = ("w", "m", "d", "ew", "r2")
    width = {"ew": 2.6, "r2": 2.4}

    def fmt(ax, title):
        ax.axhline(1, color="#999", lw=0.8)
        ax.set_title(title, fontsize=11)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.2f}"))
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=9))
        ax.xaxis.set_major_formatter(T._cn_dates(ax.xaxis.get_major_locator()))
        ax.grid(alpha=0.3)

    def nav_panel(ax, kind, st, title, legend):
        for k in order:
            rel = E._from(T._rel(k, kind), st)
            rel = rel / rel.iloc[0]
            ax.plot(rel.index, rel.values, color=T.COLORS[k], lw=width.get(k, 1.1), alpha=1 if k in width else 0.75,
                    label=T.LINES[k][0], zorder=5 if k in width else 2)
        fmt(ax, title)
        if legend:
            ax.legend(fontsize=9, loc="upper left")

    nav_panel(fig.add_subplot(gs[0, 0]), "top10", "2018-01-01", f"前 10% 相对域内等权净值 (2018 起, 截至 {END}, 标准月度回测扣费)", True)
    nav_panel(fig.add_subplot(gs[0, 1]), "top30", "2018-01-01", f"前 30 只相对域内等权净值 (2018 起, 截至 {END})", False)
    nav_panel(fig.add_subplot(gs[1, 0]), "top10", "2024-01-01", "前 10% 相对域内等权净值 (2024 起)", False)
    nav_panel(fig.add_subplot(gs[1, 1]), "top30", "2024-01-01", "前 30 只相对域内等权净值 (2024 起)", False)
    ax = fig.add_subplot(gs[2, 0])
    for kind, lab, ls in (("top10", "前 10%", "-"), ("top30", "前 30 只", "--")):
        r = E._from(T._rel("r2", kind), "2018-01-01")
        b = E._from(T._rel("ew", kind), "2018-01-01")
        x = (r / r.iloc[0]) / (b / b.iloc[0]).reindex(r.index)
        ax.plot(x.index, x.values, color=T.COLORS["r2"], ls=ls, lw=1.6, label=f"{lab}: R2 ÷ 三集等权")
    fmt(ax, "R2 相对三集等权 (两条相对净值之比; 向上 = R2 更好)")
    ax.legend(fontsize=9, loc="upper left")
    yt = pd.read_csv(T.REP / "tmt_yearly.csv")
    ax = fig.add_subplot(gs[2, 1])
    yrs = [c for c in yt.columns if c.isdigit()]
    x = np.arange(len(yrs))
    bars = [("前 10%", "ew", "#1f3a5f"), ("前 10%", "r2", "#d1495b"), ("前 30 只", "ew", "#6b8fbf"), ("前 30 只", "r2", "#ec9aa5")]
    bw = 0.8 / len(bars)
    for j, (lab, k, c) in enumerate(bars):
        v = yt[(yt["口径"] == lab) & (yt["打分"] == T.LINES[k][0])][yrs].to_numpy().ravel() * 100
        ax.bar(x + (j - (len(bars) - 1) / 2) * bw, v, width=bw, color=c, label=f"{'R2' if k == 'r2' else '三集等权'} · {lab}")
    ax.set_xticks(x, [y if y != END[:4] else f"{y}\n(至 {END[5:]})" for y in yrs])
    ax.axhline(0, color="#999", lw=0.8)
    ax.set_title("逐年相对域内等权收益 (%; 标准月度回测)", fontsize=11)
    ax.grid(alpha=0.3, axis="y")
    ax.legend(fontsize=8.5, ncol=2, loc="upper left")
    fig.suptitle(f"TMT (科技域) 上补主复现 R2 版: 与三集等权及日线 / 30 分钟线 / 周线三版并列 (基准域内等权, 2018-01 ~ {END})", fontsize=13, y=0.95)
    out = T.REP / "tmt_r2_overview.png"
    fig.savefig(out, dpi=130, bbox_inches="tight")
    print(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["stitch", "check", "scores", "bt", "stats", "plot"])
    a = ap.parse_args(argv)
    {"stitch": cmd_stitch, "check": cmd_check, "scores": cmd_scores, "bt": cmd_bt, "stats": cmd_stats, "plot": cmd_plot}[a.cmd](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

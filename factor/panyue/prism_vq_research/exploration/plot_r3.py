"""r3 报告图表与汇总表 (读 backtest_r3.py 产物; 本地运行, 中文字体)。

  hs300   第一步: 沪深300 域内, r2 的周度 / 双周 / 月度标签打分一律按月调仓 (基准 = 域内等权) + 逐周衰减
  domains 第二步: 全 A 重训的周度打分 (六风格先验) 在 18 个域内按月调仓 (基准 = 域内等权)

输出 rounds/r3/report/。年化与回撤从第一个调仓日 (首次建仓) 起算, 去掉建仓前的平段。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

R3 = Path(__file__).resolve().parents[1] / "rounds" / "r3"
OUT = R3 / "report"
CFG = {"h05_l20": "周度标签", "h10_l20": "双周标签", "h20_l20": "月度标签"}
CFG_COLOR = {"h05_l20": "#2a6fdb", "h10_l20": "#d9822b", "h20_l20": "#2e9e6b"}
VAR = {"style6": "六风格超额", "jkp13": "JKP 13 主题", "rq10": "米筐十维"}
END_COMMON = "2025-12-31"
DOMAIN_ORDER = ["沪深300", "中证500", "中证800", "中证1000", "中证2000", "全市场", "创业板", "科创板", "红利",
                "科技", "医药", "消费", "新能源", "制造", "资源周期", "军工", "金融地产", "新兴产业"]


def _years(ax, step=2):
    ax.xaxis.set_major_locator(mdates.YearLocator(step))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.grid(alpha=0.3)


def _ann(nav: pd.Series) -> float:
    nav = nav.dropna()
    return float(nav.iloc[-1] / nav.iloc[0]) ** (252 / max(len(nav) - 1, 1)) - 1


def _mdd(nav: pd.Series) -> float:
    return float((nav / nav.cummax() - 1).min())


def _live(ln: pd.DataFrame) -> pd.DataFrame:
    """去掉首次建仓前净值恒为 1 的平段 (从建仓日前一日起算)。"""
    moved = ln["long_nav"].ne(1.0) | ln["benchmark_nav"].ne(1.0)
    first = moved.idxmax() if moved.any() else ln.index[0]
    k = max(ln.index.get_loc(first) - 1, 0)
    return ln.iloc[k:]


def pack(d: Path, end: str | None = None) -> dict:
    ln = _live(pd.read_parquet(d / "long_nav.parquet"))
    if end:
        ln = ln.loc[:end]
    rel = ln["long_nav"] / ln["benchmark_nav"]
    ic = pd.read_parquet(d / "ic_series.parquet").iloc[:, 0].dropna()
    ic = ic.loc[ln.index[0]:ln.index[-1]]
    gs = pd.read_parquet(d / "group_nav.parquet").loc[ln.index[0]:ln.index[-1]]
    g_ann = [_ann(gs[c]) for c in gs.columns]
    rho = pd.Series(g_ann).rank().corr(pd.Series(range(len(g_ann))).rank())
    return {"rank_ic": ic.mean(), "ic_win": (ic > 0).mean(), "long": _ann(ln["long_nav"]),
            "bench": _ann(ln["benchmark_nav"]), "rel": _ann(rel), "rel_mdd": _mdd(rel),
            "ls": _ann(ln["long_short_nav"]), "mono": rho, "g1": g_ann[0], "start": str(ln.index[0].date()),
            "end": str(ln.index[-1].date()), "_rel": rel, "_g": g_ann, "_gnav": gs.div(ln["benchmark_nav"], axis=0)}


def sub_ann(rel: pd.Series, a: str | None = None, b: str | None = None) -> float:
    """区间 [a, b] 的年化 (从 a 之前最后一个交易日的值起链, 不丢区间第一天)。"""
    x = rel.loc[:b] if b else rel
    if a:
        k = max(int((x.index < pd.Timestamp(a)).sum()) - 1, 0)
        x = x.iloc[k:]
    return _ann(x) if len(x.dropna()) > 1 else np.nan


def yearly(rel: pd.Series) -> pd.Series:
    ye = rel.groupby(rel.index.year).last()
    prev = ye.shift(1)
    prev.iloc[0] = rel.iloc[0]
    return ye / prev - 1


# --------------------------------------------------------------------------- 第一步: 沪深300
def hs300() -> None:
    base = R3 / "hs300_monthly"
    rows, P = [], {}
    for c in CFG:
        for v in VAR:
            for g in (10, 20):
                P[(c, v, g)] = p = pack(base / c / v / f"g{g}", END_COMMON)
                rows.append({"打分": CFG[c], "先验": VAR[v], "分组": g, **{k: x for k, x in p.items() if not k.startswith("_")}})
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / "hs300_monthly_six_pack.csv", index=False, encoding="utf-8")

    fig, axes = plt.subplots(1, 3, figsize=(18, 4.6), sharey=True)
    for ax, v in zip(axes, VAR):
        for c in CFG:
            p = P[(c, v, 10)]
            ax.plot(p["_rel"].index, p["_rel"], color=CFG_COLOR[c], lw=1.6,
                    label=f"{CFG[c]}  年化超额 {p['rel'] * 100:+.1f}%  相对回撤 {p['rel_mdd'] * 100:.0f}%")
        ax.axhline(1, color="#555", lw=0.8)
        ax.set_title(f"先验: {VAR[v]}", fontsize=11)
        ax.legend(fontsize=9, loc="upper left")
        _years(ax)
    fig.suptitle("沪深300 内按月调仓: 多头端 (第 10 组, 约 30 只) ÷ 沪深300 等权  |  2016-02 ~ 2025-12, 已扣单边千 1.5, "
                 "月末出信号、次月首个交易日收盘调仓", y=1.03)
    fig.tight_layout()
    fig.savefig(OUT / "hs300_monthly_long_relative.png", dpi=130, bbox_inches="tight")
    plt.close(fig)

    # 十组相对净值 (六风格) + 分组年化柱状
    fig, axes = plt.subplots(2, 3, figsize=(18, 8.5))
    cmap = plt.get_cmap("RdYlGn")
    for k, c in enumerate(CFG):
        p = P[(c, "style6", 10)]
        ax = axes[0, k]
        gn = p["_gnav"]
        for i, col in enumerate(gn.columns):
            ax.plot(gn.index, gn[col], color=cmap(i / 9), lw=1.6 if i in (0, 9) else 0.8,
                    label=f"第 {i + 1} 组" if i in (0, 9) else None)
        ax.axhline(1, color="#555", lw=0.8)
        ax.set_title(f"{CFG[c]} · 十组 ÷ 沪深300 等权", fontsize=10)
        ax.legend(fontsize=8, loc="upper left")
        _years(ax)
        ax = axes[1, k]
        ax.bar(range(1, 11), np.array(p["_g"]) * 100, color=[cmap(i / 9) for i in range(10)])
        ax.axhline(p["bench"] * 100, color="#333", ls="--", lw=1, label=f"沪深300 等权 {p['bench'] * 100:.1f}%")
        ax.set_title(f"{CFG[c]} · 各组年化 (%)  单调性秩相关 {p['mono']:.2f}", fontsize=10)
        ax.set_xticks(range(1, 11))
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3, axis="y")
    fig.suptitle("先验 = 六风格超额 (保留的先验), 沪深300 内按月调仓, 2016-02 ~ 2025-12", y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / "hs300_monthly_groups_style6.png", dpi=120, bbox_inches="tight")
    plt.close(fig)

    # 逐周衰减
    dec = pd.read_csv(R3 / "decay" / "rank_ic_by_window.csv")
    dec = dec[dec["sample"] == "月末"]
    weeks = ["第1周", "第2周", "第3周", "第4周"]
    fig, axes = plt.subplots(1, 3, figsize=(17, 4.2), sharey=True)
    for ax, v in zip(axes, VAR):
        x = np.arange(4)
        for k, c in enumerate(CFG):
            s = dec[(dec.config == c) & (dec.variant == v)].set_index("window")
            m20 = float(s.loc["20日", "rank_ic"])
            ax.bar(x + (k - 1) * 0.27, s.loc[weeks, "rank_ic"], width=0.26, color=CFG_COLOR[c],
                   label=f"{CFG[c]} (20 日累计 {m20:.3f})")
        ax.set_xticks(x)
        ax.set_xticklabels([f"{w}\n(建仓后第 {5 * i + 1}–{5 * i + 5} 日)" for i, w in enumerate(weeks)], fontsize=8)
        ax.set_title(f"先验: {VAR[v]}", fontsize=11)
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3, axis="y")
    fig.suptitle("月末打分对建仓后每一周收益的秩相关 (沪深300, 2016-01 ~ 2025-12 共 120 个月末)", y=1.03)
    fig.tight_layout()
    fig.savefig(OUT / "hs300_weekly_decay.png", dpi=130, bbox_inches="tight")
    plt.close(fig)

    show = tab[["打分", "先验", "分组", "rank_ic", "ic_win", "long", "bench", "rel", "rel_mdd", "ls", "mono"]]
    print(show.round(4).to_string(index=False))


# --------------------------------------------------------------------------- 第二步: 18 个域
def domains(src: str = "r3") -> None:
    base = R3 / "domains" / src
    slug = {json.loads((d / "g10" / "domain.json").read_text())["domain"]: d.name
            for d in base.iterdir() if (d / "g10" / "domain.json").exists()}
    names = [n for n in DOMAIN_ORDER if n in slug]
    rows, P = [], {}
    for n in names:
        meta = json.loads((base / slug[n] / "g10" / "domain.json").read_text())
        for g in (10, 20):
            if not (base / slug[n] / f"g{g}" / "summary.parquet").exists():
                continue
            P[(n, g)] = p = pack(base / slug[n] / f"g{g}")
            rows.append({"域": n, "分组": g, "域内只数中位": meta["median_names"],
                         **{k: x for k, x in p.items() if not k.startswith("_")},
                         "rel_to2017": sub_ann(p["_rel"], b="2017-12-31"), "rel_from2018": sub_ann(p["_rel"], a="2018-01-01"),
                         "rel_from2024h2": sub_ann(p["_rel"], a="2024-07-01")})
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / f"domains_{src}_six_pack.csv", index=False, encoding="utf-8")

    # 多头端相对净值, 18 宫格
    fig, axes = plt.subplots(3, 6, figsize=(24, 10.5), sharey=False)
    for ax, n in zip(axes.ravel(), names):
        for g, col, lw in ((10, "#2a6fdb", 1.6), (20, "#d9822b", 1.0)):
            if (n, g) in P:
                p = P[(n, g)]
                ax.plot(p["_rel"].index, p["_rel"], color=col, lw=lw,
                        label=f"{'前 10%' if g == 10 else '前 5%'} {p['rel'] * 100:+.1f}%/年")
        ax.axhline(1, color="#555", lw=0.8)
        p = P[(n, 10)]
        ax.set_title(f"{n} (约 {tab[(tab.域 == n)].域内只数中位.iloc[0]:.0f} 只)  IC {p['rank_ic']:.3f}", fontsize=10)
        ax.legend(fontsize=7.5, loc="upper left")
        _years(ax, 3)
    for ax in axes.ravel()[len(names):]:
        ax.axis("off")
    fig.suptitle("全 A 重训的周度打分 (六风格先验) 按月调仓: 多头端 ÷ 域内等权  |  已扣单边千 1.5, 月末出信号、"
                 "次月首个交易日收盘调仓; 图例为年化超额", y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / f"domains_{src}_long_relative.png", dpi=110, bbox_inches="tight")
    plt.close(fig)

    # 各域分组年化柱状
    fig, axes = plt.subplots(3, 6, figsize=(24, 10))
    cmap = plt.get_cmap("RdYlGn")
    for ax, n in zip(axes.ravel(), names):
        p = P[(n, 10)]
        ax.bar(range(1, 11), np.array(p["_g"]) * 100, color=[cmap(i / 9) for i in range(10)])
        ax.axhline(p["bench"] * 100, color="#333", ls="--", lw=1)
        ax.set_title(f"{n}  单调性 {p['mono']:.2f}  域内等权 {p['bench'] * 100:.1f}%", fontsize=9.5)
        ax.set_xticks(range(1, 11))
        ax.grid(alpha=0.3, axis="y")
    for ax in axes.ravel()[len(names):]:
        ax.axis("off")
    fig.suptitle("各域十组年化收益 (%, 已扣费; 虚线 = 域内等权)", y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / f"domains_{src}_group_bars.png", dpi=110, bbox_inches="tight")
    plt.close(fig)

    # 逐年超额热力图 (前 10%)
    yr = pd.DataFrame({n: yearly(P[(n, 10)]["_rel"]) for n in names}).T
    yr.to_csv(OUT / f"domains_{src}_yearly_excess.csv", encoding="utf-8")
    fig, ax = plt.subplots(figsize=(1.0 * yr.shape[1] + 3, 0.45 * len(names) + 1.5))
    lim = np.nanpercentile(np.abs(yr.values), 95)
    im = ax.imshow(yr.values * 100, cmap="RdYlGn", vmin=-lim * 100, vmax=lim * 100, aspect="auto")
    ax.set_xticks(range(yr.shape[1]))
    ax.set_xticklabels([str(c) for c in yr.columns])
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names)
    for i in range(yr.shape[0]):
        for j in range(yr.shape[1]):
            v = yr.values[i, j]
            if not np.isnan(v):
                ax.text(j, i, f"{v * 100:+.0f}", ha="center", va="center", fontsize=8)
    fig.colorbar(im, ax=ax, shrink=0.6, label="%")
    ax.set_title("逐年超额 (%, 前 10% 多头端 ÷ 域内等权, 上年末到本年末; 2026 年到 08-17)", fontsize=11)
    fig.tight_layout()
    fig.savefig(OUT / f"domains_{src}_yearly_heatmap.png", dpi=120, bbox_inches="tight")
    plt.close(fig)
    print(tab[tab.分组 == 10][["域", "域内只数中位", "start", "rank_ic", "ic_win", "long", "bench", "rel", "rel_mdd",
                              "ls", "mono", "rel_to2017", "rel_from2018", "rel_from2024h2"]].round(4).to_string(index=False))


def compare_hs300() -> None:
    """沪深300 域: 全 A 重训 (r3) vs 只在沪深300 上训练 (r2), 同为周度标签 + 六风格先验, 按月调仓。"""
    a = pack(R3 / "domains" / "r3" / "hs300" / "g10")
    b = pack(R3 / "domains" / "r2" / "hs300" / "g10")
    fig, ax = plt.subplots(figsize=(10, 4.6))
    for p, nm, col in ((a, "全 A 重训", "#2a6fdb"), (b, "只在沪深300 训练 (r2)", "#999")):
        ax.plot(p["_rel"].index, p["_rel"], color=col, lw=1.8,
                label=f"{nm}: 年化超额 {p['rel'] * 100:+.1f}%, IC {p['rank_ic']:.3f}, 相对回撤 {p['rel_mdd'] * 100:.0f}%")
    ax.axhline(1, color="#555", lw=0.8)
    ax.legend(fontsize=9, loc="upper left")
    _years(ax)
    ax.set_title("沪深300 域内: 训练股票池放大到全 A 之后 (周度标签、六风格先验, 按月调仓, 多头端 ÷ 沪深300 等权)",
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "hs300_fullA_vs_hs300trained.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


# --------------------------------------------------------------------------- Kronos 对照 (SPEC.4.8)
CLEAN = "2024-07-01"          # Kronos 预训练数据到 2024-06, 之后才是它的干净样本外
SRC = {"r3": ("PRISM-VQ (全 A 重训)", "#2a6fdb"), "kronos_base": ("Kronos-base 冻结表征", "#d9822b"),
       "kronos_small": ("Kronos-small 冻结表征", "#2e9e6b")}


def _scores() -> dict[str, pd.DataFrame]:
    p = R3 / "preds" / "h05_l20" / "style6"
    if (p / "oos_ensemble.parquet").exists():
        r3 = pd.read_parquet(p / "oos_ensemble.parquet")
    else:                     # r3 未拼接时只读各模型年的集成打分 (与 stitch 同口径)
        r3 = pd.concat([pd.read_parquet(f) for f in sorted(p.glob("Y*/ensemble.parquet"))], ignore_index=True)
    out = {"r3": r3}
    for m in ("kronos_small", "kronos_base"):
        out[m] = pd.read_parquet(R3 / "preds" / m / "l120" / "oos.parquet")
    return {k: v[["date", "symbol", "pred", "ret"]].dropna() for k, v in out.items()}


def _daily_ic(df: pd.DataFrame) -> pd.Series:
    r = df.groupby("date")[["pred", "ret"]].rank()
    r["date"] = df["date"].to_numpy()
    return r.groupby("date")[["pred", "ret"]].apply(lambda x: x["pred"].corr(x["ret"]) if len(x) > 2 else np.nan).dropna()


def kronos() -> None:
    sc = _scores()
    end = min(v["date"].max() for v in sc.values())
    key = None
    for v in sc.values():
        k = pd.MultiIndex.from_frame(v[["date", "symbol"]])
        key = k if key is None else key.intersection(k)
    ics, rows = {}, []
    for s, df in sc.items():
        df = df[df["date"] <= end]
        inter = df.set_index(["date", "symbol"]).loc[key].reset_index()
        for sample, d in (("各自全部", df), ("三者共同股票", inter)):
            ic = _daily_ic(d)
            ics[(s, sample)] = ic
            for win, lo, hi in (("全段 2016-01 起", "2016-01-01", end), ("Kronos 预训练期内 2016-01~2024-06", "2016-01-01", "2024-06-30"),
                                ("干净样本外 2024-07 起", CLEAN, end)):
                x = ic.loc[lo:hi]
                rows.append({"打分": SRC[s][0], "样本": sample, "窗口": win, "日数": len(x), "RankIC": x.mean(),
                             "ICIR(年化)": x.mean() / x.std() * np.sqrt(252), "胜率": (x > 0).mean(),
                             "日均只数": d[(d["date"] >= lo) & (d["date"] <= hi)].groupby("date").size().mean()})
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / "kronos_rank_ic.csv", index=False, encoding="utf-8")
    yr = pd.DataFrame({SRC[s][0]: ics[(s, "三者共同股票")].groupby(ics[(s, "三者共同股票")].index.year).mean() for s in sc})
    yr.to_csv(OUT / "kronos_rank_ic_yearly.csv", encoding="utf-8")

    fig, axes = plt.subplots(1, 2, figsize=(16, 4.8))
    for s in sc:
        ic = ics[(s, "三者共同股票")]
        axes[0].plot(ic.index, ic.cumsum(), color=SRC[s][1], lw=1.6, label=f"{SRC[s][0]}  日均 {ic.mean():.3f}")
        c = ic.loc[CLEAN:]
        axes[1].plot(c.index, c.cumsum(), color=SRC[s][1], lw=1.8, label=f"{SRC[s][0]}  日均 {c.mean():.3f}")
    axes[0].axvline(pd.Timestamp(CLEAN), color="#888", ls="--", lw=1)
    axes[0].text(pd.Timestamp(CLEAN), axes[0].get_ylim()[1] * 0.95, " Kronos 预训练截止", fontsize=8, color="#666")
    axes[0].set_title("全 A 共同股票: 累计 RankIC (5 日收益), 2016 起", fontsize=10)
    axes[1].set_title("干净样本外 (2024-07 起): 累计 RankIC", fontsize=10)
    for ax in axes:
        ax.legend(fontsize=8.5, loc="upper left")
        ax.grid(alpha=0.3)
    _years(axes[0])
    axes[1].xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    fig.tight_layout()
    fig.savefig(OUT / "kronos_cum_ic.png", dpi=120, bbox_inches="tight")
    plt.close(fig)

    # 18 个域: 多头端 (前 10%) ÷ 域内等权
    drows, P = [], {}
    for n in DOMAIN_ORDER:
        for s in sc:
            base = R3 / "domains" / s
            hit = [d for d in base.iterdir() if (d / "g10" / "domain.json").exists()
                   and json.loads((d / "g10" / "domain.json").read_text())["domain"] == n] if base.exists() else []
            if not hit or not (hit[0] / "g10" / "summary.parquet").exists():
                continue
            p = pack(hit[0] / "g10")
            rel = p["_rel"]
            c = rel.loc[CLEAN:]
            P[(n, s)] = rel
            drows.append({"域": n, "打分": SRC[s][0], "全段年化超额": p["rel"], "全段相对回撤": p["rel_mdd"],
                          "干净期年化超额": _ann(c / c.iloc[0]) if len(c) > 20 else np.nan,
                          "干净期相对回撤": _mdd(c / c.iloc[0]) if len(c) > 20 else np.nan, "RankIC": p["rank_ic"]})
    dt = pd.DataFrame(drows)
    dt.to_csv(OUT / "kronos_domains.csv", index=False, encoding="utf-8")
    fig, axes = plt.subplots(3, 6, figsize=(24, 10.5))
    for ax, n in zip(axes.ravel(), DOMAIN_ORDER):
        for s in sc:
            if (n, s) in P:
                rel = P[(n, s)]
                row = dt[(dt.域 == n) & (dt.打分 == SRC[s][0])].iloc[0]
                ax.plot(rel.index, rel, color=SRC[s][1], lw=1.4,
                        label=f"{SRC[s][0][:9]} {row['全段年化超额'] * 100:+.1f}% / 干净期 {row['干净期年化超额'] * 100:+.1f}%")
        ax.axhline(1, color="#555", lw=0.8)
        ax.axvline(pd.Timestamp(CLEAN), color="#888", ls="--", lw=0.8)
        ax.set_title(n, fontsize=10)
        ax.legend(fontsize=6.8, loc="upper left")
        _years(ax, 3)
    fig.suptitle("18 个域按月调仓: 前 10% ÷ 域内等权 (已扣单边千 1.5)  |  图例: 全段年化超额 / 2024-07 起年化超额; "
                 "虚线 = Kronos 预训练截止", y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / "kronos_domains_long_relative.png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    print(tab.round(4).to_string(index=False))
    print(yr.round(4).to_string())
    print(dt.pivot(index="域", columns="打分", values=["全段年化超额", "干净期年化超额"]).reindex(DOMAIN_ORDER).round(3).to_string())


# --------------------------------------------------------------------------- 冷启动对照 (SPEC.4.9)
COLD = {"r3": ("全 A + 热启动 (r3)", "#2a6fdb"), "r3_cold": ("全 A + 冷启动", "#d9822b"),
        "r2": ("沪深300 + 冷启动 (r2)", "#777777")}
COLD_FROM = "20240101"


def _pred(src: str) -> pd.DataFrame:
    rnd = {"r3": "r3", "r3_cold": "r3_cold", "r2": "r2"}[src]
    df = pd.read_parquet(R3.parent / rnd / "preds" / "h05_l20" / "style6" / "oos_ensemble.parquet")
    return df.loc[df["date"] >= "2024-01-01", ["date", "symbol", "pred", "ret"]].dropna()


def cold() -> None:
    sc = {s: _pred(s) for s in COLD}
    hs = pd.MultiIndex.from_frame(sc["r2"][["date", "symbol"]])          # 沪深300 成分 = r2 当日有打分的股票
    ic_rows, ics = [], {}
    for s, df in sc.items():
        for sample in ("沪深300 成分", "全 A") if s != "r2" else ("沪深300 成分",):
            d = df.set_index(["date", "symbol"]).reindex(hs).dropna().reset_index() if sample == "沪深300 成分" else df
            ic = _daily_ic(d)
            ics[(s, sample)] = ic
            by = ic.groupby(ic.index.year).mean()
            ic_rows.append({"打分": COLD[s][0], "样本": sample, "全段": ic.mean(), **{str(k): v for k, v in by.items()},
                            "胜率": (ic > 0).mean(), "日均只数": d.groupby("date").size().mean()})
    ict = pd.DataFrame(ic_rows)
    ict.to_csv(OUT / "cold_rank_ic.csv", index=False, encoding="utf-8")

    # 沪深300 域按月调仓, 2024-01-31 起三方同窗口
    P, rows = {}, []
    for s in COLD:
        for g in (10, 20):
            d = R3 / "domains" / f"{s}_from{COLD_FROM}" / "hs300" / f"g{g}"
            P[(s, g)] = p = pack(d)
            y = yearly(p["_rel"])
            rows.append({"打分": COLD[s][0], "分组": g, "月度 RankIC": p["rank_ic"], "年化超额": p["rel"],
                         "相对最大回撤": p["rel_mdd"], "十组单调性": p["mono"], "多空年化": p["ls"],
                         **{f"{k} 超额": v for k, v in y.items()}, "start": p["start"], "end": p["end"]})
    hst = pd.DataFrame(rows)
    hst.to_csv(OUT / "cold_hs300.csv", index=False, encoding="utf-8")

    fig, axes = plt.subplots(1, 3, figsize=(24, 5))
    for s in COLD:
        p = P[(s, 10)]
        ln = _live(pd.read_parquet(R3 / "domains" / f"{s}_from{COLD_FROM}" / "hs300" / "g10" / "long_nav.parquet"))
        axes[0].plot(ln.index, ln["long_nav"] / ln["long_nav"].iloc[0], color=COLD[s][1], lw=1.8,
                     label=f"{COLD[s][0]}: 年化 {p['long'] * 100:.1f}%")
        if s == "r3":
            axes[0].plot(ln.index, ln["benchmark_nav"] / ln["benchmark_nav"].iloc[0], color="#222", lw=1.2, ls="--",
                         label=f"沪深300 等权: 年化 {p['bench'] * 100:.1f}%")
        axes[1].plot(p["_rel"].index, p["_rel"], color=COLD[s][1], lw=1.8,
                     label=f"{COLD[s][0]}: 年化超额 {p['rel'] * 100:+.1f}%, 相对回撤 {p['rel_mdd'] * 100:.0f}%")
        ic = ics[(s, "沪深300 成分")]
        axes[2].plot(ic.index, ic.cumsum(), color=COLD[s][1], lw=1.8, label=f"{COLD[s][0]}: 日均 {ic.mean():.3f}")
    axes[1].axhline(1, color="#555", lw=0.8)
    axes[0].set_title("沪深300 内按月调仓: 前 10% 多头净值 (已扣费)", fontsize=10)
    axes[1].set_title("前 10% ÷ 沪深300 等权 (2024-01-31 信号起同一起点)", fontsize=10)
    axes[2].set_title("沪深300 成分上的累计 RankIC (5 日收益, 逐日)", fontsize=10)
    for ax in axes:
        ax.legend(fontsize=8.5, loc="upper left")
        ax.grid(alpha=0.3)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    fig.tight_layout()
    fig.savefig(OUT / "cold_hs300_three_way.png", dpi=130, bbox_inches="tight")
    plt.close(fig)

    # 18 个域: 热启动 vs 冷启动 (全 A, 同窗口)
    drows, D = [], {}
    for n in DOMAIN_ORDER:
        for s in ("r3", "r3_cold"):
            d = R3 / "domains" / f"{s}_from{COLD_FROM}" / DOMAIN_SLUG_REV[n] / "g10"
            if not (d / "summary.parquet").exists():
                continue
            D[(n, s)] = p = pack(d)
            drows.append({"域": n, "打分": COLD[s][0], "年化超额": p["rel"], "相对最大回撤": p["rel_mdd"],
                          "月度 RankIC": p["rank_ic"], "十组单调性": p["mono"]})
    dt = pd.DataFrame(drows)
    dt.to_csv(OUT / "cold_domains.csv", index=False, encoding="utf-8")
    fig, axes = plt.subplots(3, 6, figsize=(24, 10.5))
    for ax, n in zip(axes.ravel(), DOMAIN_ORDER):
        for s in ("r3", "r3_cold"):
            if (n, s) in D:
                p = D[(n, s)]
                ax.plot(p["_rel"].index, p["_rel"], color=COLD[s][1], lw=1.5,
                        label=f"{'热启动' if s == 'r3' else '冷启动'} {p['rel'] * 100:+.1f}%/年")
        ax.axhline(1, color="#555", lw=0.8)
        ax.set_title(n, fontsize=10)
        ax.legend(fontsize=7.5, loc="upper left")
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%y-%m"))
        ax.grid(alpha=0.3)
    fig.suptitle("全 A 训练, 热启动 vs 冷启动: 18 个域按月调仓前 10% ÷ 域内等权 (2024-01-31 起, 已扣单边千 1.5)", y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / "cold_domains_long_relative.png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    print(ict.round(4).to_string(index=False))
    print(hst.round(4).to_string(index=False))
    if len(dt):
        print(dt.pivot(index="域", columns="打分", values="年化超额").reindex(DOMAIN_ORDER).round(4).to_string())


# --------------------------------------------------------------------------- 中证500 分域训练对照 (SPEC.4.10)
DOMAIN_TRAIN = {"中证500": "r3_csi500", "中证1000": "r3_csi1000", "创业板": "r3_chinext", "科技": "r3_tech",
                "消费": "r3_consumer"}       # 分域训练对照 (SPEC.4.10–4.12): 域 → 训练轮次
FULL_FROM = {"中证1000": "20180101"}        # 全期对照起点 (中证1000 成分 2014-10 起, 只训模型年 2018–2026; 用户裁定)


def _full(name: str) -> tuple[str, str]:
    """全期窗口的产物后缀与显示名。"""
    f = FULL_FROM.get(name)
    return (f"_from{f}", f"{f[:4]} 起") if f else ("", "全期")


def _monthly(rel: pd.Series) -> pd.Series:
    m = rel.groupby(rel.index.to_period("M")).last()
    return m.pct_change().dropna()


def _diff_t(a: pd.Series, b: pd.Series) -> dict:
    """a − b 的月度相对收益差: 均值 / t 值 / a 占优月份比例 (只取两边都有的月份)。"""
    d = (_monthly(a) - _monthly(b)).dropna()
    return {"月数": len(d), "月均差": d.mean(), "t": d.mean() / d.std(ddof=1) * np.sqrt(len(d)), "占优月份": (d > 0).mean()}


def domain_train(name: str) -> None:
    slug, own = DOMAIN_SLUG_REV[name], DOMAIN_TRAIN[name]
    CSI = {"r3": ("全 A + 热启动 (r3)", "#2a6fdb"), "r3_cold": ("全 A + 冷启动", "#d9822b"), own: (f"{name} + 冷启动", "#2e9e6b")}
    raw = {s: pd.read_parquet(R3.parent / s / "preds" / "h05_l20" / "style6" / "oos_ensemble.parquet")
           [["date", "symbol", "pred", "ret"]].dropna() for s in CSI}
    zz = pd.MultiIndex.from_frame(raw[own][["date", "symbol"]])     # 域成分 = 分域版当日有打分的股票
    ics, ic_rows = {}, []
    for s, df in raw.items():
        d = df.set_index(["date", "symbol"]).reindex(zz).dropna().reset_index()
        ic = ics[s] = _daily_ic(d)
        by = ic.groupby(ic.index.year).mean()
        ic_rows.append({"打分": CSI[s][0], "全段": ic.mean(), "2024 起": ic.loc["2024":].mean(),
                        **{str(k): v for k, v in by.items()}, "胜率": (ic > 0).mean(), "日均只数": d.groupby("date").size().mean()})
    ict = pd.DataFrame(ic_rows)
    ict.to_csv(OUT / f"{slug}_rank_ic.csv", index=False, encoding="utf-8")

    P, rows = {}, []
    fsuf, flab = _full(name)
    windows = {flab: (fsuf, ("r3", own)), "2024 起": (f"_from{COLD_FROM}", tuple(CSI))}
    for w, (suf, srcs) in windows.items():
        for s in srcs:
            for g in (10, 20):
                d = R3 / "domains" / f"{s}{suf}" / slug / f"g{g}"
                if not (d / "summary.parquet").exists():
                    continue
                P[(w, s, g)] = p = pack(d)
                y = yearly(p["_rel"])
                rows.append({"窗口": w, "打分": CSI[s][0], "分组": g, "月度 RankIC": p["rank_ic"], "多头年化": p["long"],
                             "域内等权年化": p["bench"], "年化超额": p["rel"], "相对最大回撤": p["rel_mdd"],
                             "十组单调性": p["mono"], "多空年化": p["ls"],
                             "2018 起超额": sub_ann(p["_rel"], "2018-01-01") if w == flab else np.nan,
                             "2024-07 起超额": sub_ann(p["_rel"], "2024-07-01"),
                             **{f"{k} 超额": v for k, v in y.items()}, "start": p["start"], "end": p["end"]})
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / f"{slug}_domain_train.csv", index=False, encoding="utf-8")
    pairs = [(flab, own, "r3"), ("2024 起", own, "r3_cold"), ("2024 起", own, "r3"),
             ("2024 起", "r3_cold", "r3")]
    tt = pd.DataFrame([{"窗口": w, "比较": f"{CSI[a][0]} − {CSI[b][0]}", **_diff_t(P[(w, a, 10)]["_rel"], P[(w, b, 10)]["_rel"])}
                       for w, a, b in pairs if (w, a, 10) in P and (w, b, 10) in P])
    tt.to_csv(OUT / f"{slug}_monthly_diff_t.csv", index=False, encoding="utf-8")

    for w, (suf, srcs) in windows.items():
        fig, axes = plt.subplots(1, 4, figsize=(30, 5.2), gridspec_kw={"width_ratios": [1, 1, 1, 0.8]})
        for s in srcs:
            p = P[(w, s, 10)]
            ln = _live(pd.read_parquet(R3 / "domains" / f"{s}{suf}" / slug / "g10" / "long_nav.parquet"))
            axes[0].plot(ln.index, ln["long_nav"] / ln["long_nav"].iloc[0], color=CSI[s][1], lw=1.8,
                         label=f"{CSI[s][0]}: 年化 {p['long'] * 100:.1f}%")
            if s == "r3":
                axes[0].plot(ln.index, ln["benchmark_nav"] / ln["benchmark_nav"].iloc[0], color="#222", lw=1.2, ls="--",
                             label=f"{name} 域内等权: 年化 {p['bench'] * 100:.1f}%")
            axes[1].plot(p["_rel"].index, p["_rel"], color=CSI[s][1], lw=1.8,
                         label=f"{CSI[s][0]}: 年化超额 {p['rel'] * 100:+.1f}%, 相对回撤 {p['rel_mdd'] * 100:.0f}%")
            ic = ics[s].loc[ln.index[0]:]
            axes[2].plot(ic.index, ic.cumsum(), color=CSI[s][1], lw=1.8, label=f"{CSI[s][0]}: 日均 {ic.mean():.3f}")
        k, width = len(srcs), 0.8 / len(srcs)
        for i, s in enumerate(srcs):
            g = (pd.Series(P[(w, s, 10)]["_g"]) + 1) / (1 + P[(w, s, 10)]["bench"]) - 1
            axes[3].bar(np.arange(1, 11) + (i - (k - 1) / 2) * width, g * 100, width=width, color=CSI[s][1],
                        label=f"{CSI[s][0]} (单调性 {P[(w, s, 10)]['mono']:.2f})")
        axes[3].axhline(0, color="#555", lw=0.8)
        axes[3].set_xticks(range(1, 11))
        axes[1].axhline(1, color="#555", lw=0.8)
        start = P[(w, srcs[0], 10)]["start"]
        axes[0].set_title(f"{name} 内按月调仓: 前 10% 多头净值 (已扣费, {start} 起)", fontsize=10)
        axes[1].set_title(f"前 10% ÷ {name} 域内等权", fontsize=10)
        axes[2].set_title(f"{name} 成分上的累计 RankIC (5 日收益, 逐日)", fontsize=10)
        axes[3].set_title("十组年化相对域内等权 (%)", fontsize=10)
        for ax in axes:
            ax.legend(fontsize=8.5, loc="upper left")
            ax.grid(alpha=0.3)
        for ax in axes[:3]:
            if w == flab:
                _years(ax)
            else:
                ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
        fig.tight_layout()
        fig.savefig(OUT / f"{slug}_domain_train_{'full' if w == flab else 'from2024'}.png", dpi=130, bbox_inches="tight")
        plt.close(fig)
    pd.set_option("display.width", 250)
    print(ict.round(4).to_string(index=False))
    print(tab.round(4).to_string(index=False))
    print(tt.round(4).to_string(index=False))


def domain_summary() -> None:
    """分域训练对照合并 (沪深300 = r2, 其余 SPEC.4.10–4.12): 全期 (中证1000 为 2018 起) 与 2024 起同窗口, 前 10%。"""
    own = {"沪深300": "r2", **DOMAIN_TRAIN}
    rows, P = [], {}
    for n, o in own.items():
        slug = DOMAIN_SLUG_REV[n]
        fsuf, flab = _full(n)
        for w, suf, srcs in ((flab, fsuf, ("r3", o)), ("2024 起", f"_from{COLD_FROM}", ("r3", "r3_cold", o))):
            for s in srcs:
                P[(n, w, s)] = p = pack(R3 / "domains" / f"{s}{suf}" / slug / "g10")
                lab = {"r3": "全 A + 热启动", "r3_cold": "全 A + 冷启动"}.get(s, "本域 + 冷启动")
                y = yearly(p["_rel"])
                rows.append({"域": n, "窗口": w, "打分": lab, "年化超额": p["rel"], "相对最大回撤": p["rel_mdd"],
                             "十组单调性": p["mono"], "月度 RankIC": p["rank_ic"],
                             **({f"{k}": v for k, v in y.items()} if w == "2024 起" else {})})
            t = _diff_t(P[(n, w, o)]["_rel"], P[(n, w, "r3")]["_rel"])
            rows.append({"域": n, "窗口": w, "打分": "本域 − 全 A 热启动 (月度差)", "年化超额": t["月均差"] * 12,
                         "t": t["t"], "占优月份": t["占优月份"], "月数": t["月数"]})
            if w == "2024 起":
                t = _diff_t(P[(n, w, o)]["_rel"], P[(n, w, "r3_cold")]["_rel"])
                rows.append({"域": n, "窗口": w, "打分": "本域 − 全 A 冷启动 (月度差)", "年化超额": t["月均差"] * 12,
                             "t": t["t"], "占优月份": t["占优月份"], "月数": t["月数"]})
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / "domain_train_summary.csv", index=False, encoding="utf-8")
    fig, axes = plt.subplots(len(own), 2, figsize=(20, 4.6 * len(own)))
    col = {"r3": "#2a6fdb", "r3_cold": "#d9822b"}
    for j, (n, o) in enumerate(own.items()):
        flab = _full(n)[1]
        for i, (w, srcs) in enumerate(((flab, ("r3", o)), ("2024 起", ("r3", "r3_cold", o)))):
            ax = axes[j, i]
            for s in srcs:
                p = P[(n, w, s)]
                lab = {"r3": "全 A + 热启动", "r3_cold": "全 A + 冷启动"}.get(s, f"只在{n}训练")
                ax.plot(p["_rel"].index, p["_rel"], color=col.get(s, "#2e9e6b"), lw=1.7,
                        label=f"{lab}: {p['rel'] * 100:+.1f}%/年")
            t = _diff_t(P[(n, w, o)]["_rel"], P[(n, w, "r3")]["_rel"])
            ax.axhline(1, color="#555", lw=0.8)
            ax.set_title(f"{n} · {w}: 前 10% ÷ 域内等权 (本域减全 A 热启动 t = {t['t']:+.2f})", fontsize=10)
            ax.legend(fontsize=8.5, loc="upper left")
            ax.grid(alpha=0.3)
            if w != "2024 起":
                _years(ax)
            else:
                ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    fig.suptitle("分域训练 vs 全 A 训练: 按月调仓前 10% 相对域内等权 (已扣单边千 1.5; 沪深300 的本域版为 r2; 中证1000 左列为 2018 起)", y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / "domain_train_summary.png", dpi=120, bbox_inches="tight")
    plt.close(fig)
    pd.set_option("display.width", 250)
    print(tab.round(4).to_string(index=False))


INDEX_CODE = {"沪深300": ("000300.XSHG", "沪深300 指数"), "中证500": ("000905.XSHG", "中证500 指数"),
              "创业板": ("399102.XSHE", "创业板综指"), "中证1000": ("000852.XSHG", "中证1000 指数")}


def top30() -> None:
    """各分域 × 三种训练 (全 A 热启动 / 全 A 冷启动 / 本域冷启动), 每月末持有域内打分前 30 只等权 (引擎模拟, 已扣单边千 1.5),
    2024-01-31 信号起。相对 = 前 30 只净值 ÷ 域内等权净值; 指数为价格指数, 只作绝对走势参照。"""
    from quant_core.matrix import MatrixAdapter
    idx = MatrixAdapter().get_matrix("ricequant_cn_eq_index_quote_1d_close", start="2024-01-01", warn_stale=False)
    if idx.index.nlevels > 1:
        idx = idx.droplevel([n for n in idx.index.names if n != "biz_date"])
    own = {"沪深300": "r2", **DOMAIN_TRAIN}
    lab = {"r3": ("全 A + 热启动", "#2a6fdb"), "r3_cold": ("全 A + 冷启动", "#d9822b")}
    rows, curves = [], {}
    for n, o in own.items():
        slug = DOMAIN_SLUG_REV[n]
        for s in ("r3", "r3_cold", o):
            ln = pd.read_parquet(R3 / "domains" / f"{s}_from{COLD_FROM}" / slug / "g10" / "long_nav.parquet")
            moved = ln["top30_long_nav"].ne(1.0) | ln["top30_benchmark_nav"].ne(1.0)
            ln = ln.iloc[max(ln.index.get_loc(moved.idxmax()) - 1, 0):]
            a, b = ln["top30_long_nav"], ln["top30_benchmark_nav"]
            a, b = a / a.iloc[0], b / b.iloc[0]
            rel = a / b
            curves[(n, s)] = (a, b, rel)
            y, mrel = yearly(rel), _monthly(rel)
            ya = yearly(a)
            rows.append({"域": n, "打分": lab.get(s, (f"只在{n}训练",))[0], "多头年化": _ann(a), "多头最大回撤": _mdd(a),
                         "年化波动": a.pct_change().std() * np.sqrt(252), "域内等权年化": _ann(b), "年化超额": _ann(rel),
                         "相对最大回撤": _mdd(rel), "月度跑赢比例": (mrel > 0).mean(),
                         **{f"{k} 绝对": v for k, v in ya.items()}, **{f"{k} 超额": v for k, v in y.items()},
                         "start": str(a.index[0].date()), "end": str(a.index[-1].date())})
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / "top30_from2024.csv", index=False, encoding="utf-8")

    fig, axes = plt.subplots(len(own), 2, figsize=(20, 4.8 * len(own)))
    for j, (n, o) in enumerate(own.items()):
        ax0, ax1 = axes[j, 0], axes[j, 1]
        for s in ("r3", "r3_cold", o):
            a, b, rel = curves[(n, s)]
            name, c = lab.get(s, (f"只在{n}训练", "#2e9e6b"))
            ax0.plot(a.index, a, color=c, lw=1.8, label=f"{name}: 年化 {_ann(a) * 100:.1f}%, 最大回撤 {_mdd(a) * 100:.0f}%")
            ax1.plot(rel.index, rel, color=c, lw=1.8,
                     label=f"{name}: 年化超额 {_ann(rel) * 100:+.1f}%, 相对回撤 {_mdd(rel) * 100:.0f}%")
        a, b, _ = curves[(n, "r3")]
        ax0.plot(b.index, b, color="#222", lw=1.3, ls="--", label=f"{n} 域内等权: 年化 {_ann(b) * 100:.1f}%")
        if n in INDEX_CODE:
            code, iname = INDEX_CODE[n]
            ix = idx[code].reindex(b.index).ffill()
            ix = ix / ix.iloc[0]
            ax0.plot(ix.index, ix, color="#999", lw=1.2, ls=":", label=f"{iname} (价格): 年化 {_ann(ix) * 100:.1f}%")
        ax1.axhline(1, color="#555", lw=0.8)
        ax0.set_title(f"{n}: 每月持有打分前 30 只 (等权, 已扣费) 绝对净值", fontsize=10.5)
        ax1.set_title(f"{n}: 前 30 只 ÷ {n} 域内等权", fontsize=10.5)
        for ax in (ax0, ax1):
            ax.legend(fontsize=8.5, loc="upper left")
            ax.grid(alpha=0.3)
            ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 4, 7, 10)))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%y-%m"))
    fig.suptitle("前 30 只多头: 全 A 热启动 / 全 A 冷启动 / 只在本域训练 (2024-01-31 信号起, 次月首日收盘调仓, 单边千 1.5; "
                 "沪深300 的本域版为 r2)", y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / "top30_from2024.png", dpi=120, bbox_inches="tight")
    plt.close(fig)
    pd.set_option("display.width", 250)
    print(tab.round(4).to_string(index=False))


# --------------------------------------------------------------------------- 风格画像 (CNE5 十维暴露)
STYLE = {"size": "市值", "non_linear_size": "中盘 (非线性市值)", "beta": "贝塔", "residual_volatility": "残差波动",
         "momentum": "动量", "liquidity": "流动性", "growth": "成长", "book_to_price": "估值 (账面市值比)",
         "earnings_yield": "盈利收益率", "leverage": "杠杆"}
PERIODS = {"2016–2017": ("2016", "2017"), "2018–2023": ("2018", "2023"), "2024 起": ("2024", "2026")}


def style() -> None:
    """r3 打分的风格画像: 每个月末、每个域, 前 10% 相对域内平均的暴露差 (以域内标准差为单位), 及打分与暴露的域内秩相关。
    暴露取月末当日 (描述月末建仓组合的特征, 不用于预测)。"""
    from quant_core.matrix import MatrixAdapter
    ad = MatrixAdapter()
    sc = pd.read_parquet(R3 / "preds" / "h05_l20" / "style6" / "oos_ensemble.parquet", columns=["date", "symbol", "pred"])
    me = sc.groupby(sc["date"].dt.to_period("M"))["date"].max()
    sc = sc[sc["date"].isin(me.values)]
    dom = pd.read_parquet(R3 / "inputs" / "domains_month_end.parquet")
    dom = dom[dom["date"].isin(me.values)]
    ex = {}
    for k in STYLE:
        m = ad.get_matrix(f"mkt_cn_eq_stock_barra_cne5_1d_{k}", start="2015-12-01", warn_stale=False)
        if m.index.nlevels > 1:
            m = m.droplevel([n for n in m.index.names if n != "biz_date"])
        ex[k] = m.reindex(me.values).stack().rename(k)
    ex = pd.concat(ex.values(), axis=1)
    ex.index.names = ["date", "symbol"]
    df = dom.merge(sc, on=["date", "symbol"]).merge(ex.reset_index(), on=["date", "symbol"], how="left")
    rows = []
    for (d, n), g in df.groupby(["date", "domain"]):
        if len(g) < 30:
            continue
        top = g["pred"].rank(pct=True) > 0.9
        r = {"date": d, "domain": n, "n": len(g)}
        for k in STYLE:
            x = g[k]
            sd = x.std()
            r[f"{k}_diff"] = (x[top].mean() - x.mean()) / sd if sd > 0 else np.nan
            r[f"{k}_rho"] = g["pred"].rank().corr(x.rank()) if x.notna().sum() > 30 else np.nan
        rows.append(r)
    res = pd.DataFrame(rows)
    res.to_parquet(OUT / "style_monthly.parquet", index=False)

    def agg(sub: pd.DataFrame, kind: str) -> pd.Series:
        return sub[[f"{k}_{kind}" for k in STYLE]].mean().set_axis(list(STYLE.values()))

    tab_d = pd.DataFrame({n: agg(res[res["domain"] == n], "diff") for n in DOMAIN_ORDER}).T
    tab_r = pd.DataFrame({n: agg(res[res["domain"] == n], "rho") for n in DOMAIN_ORDER}).T
    yr = res["date"].dt.year.astype(str)
    tab_p = pd.DataFrame({p: agg(res[(yr >= a) & (yr <= b)], "diff") for p, (a, b) in PERIODS.items()}).T
    tab_pr = pd.DataFrame({p: agg(res[(yr >= a) & (yr <= b)], "rho") for p, (a, b) in PERIODS.items()}).T
    # 月度暴露差为正的比例 (18 域合并)
    pos = pd.Series({v: (res[f"{k}_diff"] > 0).mean() for k, v in STYLE.items()})
    tab_d.to_csv(OUT / "style_top10_by_domain.csv", encoding="utf-8")
    tab_r.to_csv(OUT / "style_rho_by_domain.csv", encoding="utf-8")
    pd.concat({"前 10% 暴露差": tab_p, "秩相关": tab_pr}).to_csv(OUT / "style_by_period.csv", encoding="utf-8")

    fig, axes = plt.subplots(1, 2, figsize=(22, 8.5), gridspec_kw={"width_ratios": [1.5, 1]})
    v = tab_d.to_numpy()
    lim = np.nanmax(np.abs(v))
    im = axes[0].imshow(v, cmap="RdBu_r", vmin=-lim, vmax=lim, aspect="auto")
    axes[0].set_xticks(range(len(STYLE)), list(STYLE.values()), rotation=30, ha="right")
    axes[0].set_yticks(range(len(DOMAIN_ORDER)), DOMAIN_ORDER)
    for i in range(v.shape[0]):
        for j in range(v.shape[1]):
            axes[0].text(j, i, f"{v[i, j]:+.2f}", ha="center", va="center", fontsize=8,
                         color="white" if abs(v[i, j]) > lim * 0.6 else "#222")
    fig.colorbar(im, ax=axes[0], fraction=0.03)
    axes[0].set_title("前 10% 相对域内平均的风格暴露 (域内标准差为单位, 2016-01 ~ 2026-07 月末平均)", fontsize=10)
    keys = list(STYLE)
    for p, c in zip(PERIODS, ("#999999", "#2a6fdb", "#d9822b")):
        sub = res[(yr >= PERIODS[p][0]) & (yr <= PERIODS[p][1])]
        med = sub.groupby("date")[[f"{k}_diff" for k in keys]].median().mean()
        axes[1].barh(np.arange(len(keys)) + {"2016–2017": -0.27, "2018–2023": 0, "2024 起": 0.27}[p], med.to_numpy(),
                     height=0.26, color=c, label=p)
    axes[1].set_yticks(range(len(keys)), list(STYLE.values()))
    axes[1].invert_yaxis()
    axes[1].axvline(0, color="#555", lw=0.8)
    axes[1].legend(fontsize=9)
    axes[1].grid(alpha=0.3, axis="x")
    axes[1].set_title("分时段: 18 个域暴露差的中位数 (每月取中位, 再按月平均)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "style_exposure.png", dpi=120, bbox_inches="tight")
    plt.close(fig)

    # 关键维度逐月走势 (18 域中位数, 12 个月滚动均值)
    fig, ax = plt.subplots(figsize=(14, 4.5))
    for k, c in zip(("size", "beta", "growth", "residual_volatility", "liquidity", "momentum"),
                    ("#2a6fdb", "#d9822b", "#2e9e6b", "#a23b72", "#777777", "#c9a227")):
        s = res.groupby("date")[f"{k}_diff"].median()
        ax.plot(s.index, s.rolling(12, min_periods=6).mean(), color=c, lw=1.8, label=STYLE[k])
    ax.axhline(0, color="#555", lw=0.8)
    ax.legend(fontsize=9, ncol=6, loc="upper left")
    _years(ax, 1)
    ax.set_title("前 10% 相对域内平均的暴露差: 18 个域每月中位数, 12 个月滚动平均", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "style_exposure_ts.png", dpi=120, bbox_inches="tight")
    plt.close(fig)
    pd.set_option("display.width", 250)
    print("前 10% 暴露差 (域内标准差):\n", tab_d.round(2).to_string())
    print("打分与暴露的域内秩相关:\n", tab_r.round(2).to_string())
    print("分时段 前 10% 暴露差:\n", tab_p.round(2).to_string())
    print("分时段 秩相关:\n", tab_pr.round(2).to_string())
    print("暴露差为正的月份比例:\n", pos.round(2).to_string())


DOMAIN_SLUG_REV = {"沪深300": "hs300", "中证500": "csi500", "中证1000": "csi1000", "中证800": "csi800",
                   "中证2000": "csi2000", "全市场": "all_market", "创业板": "chinext", "科创板": "star", "科技": "tech",
                   "医药": "pharma", "消费": "consumer", "新能源": "new_energy", "制造": "manufacturing",
                   "资源周期": "resources", "军工": "defense", "金融地产": "finance_re", "新兴产业": "emerging",
                   "红利": "dividend"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("part", choices=("hs300", "domains", "compare", "kronos", "cold", "csi500", "chinext", "summary", "top30", "style"))
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    {"hs300": hs300, "domains": domains, "compare": compare_hs300, "kronos": kronos, "cold": cold, "csi500": lambda: domain_train("中证500"), "chinext": lambda: domain_train("创业板"), "summary": domain_summary, "top30": top30, "style": style}[a.part]()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

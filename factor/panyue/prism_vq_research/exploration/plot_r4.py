"""r4 报告图表与汇总表 (SPEC.4.15; 本地运行, 读 train_r4 / backtest_r4 产物, 复用 plot_r3 的净值与统计函数)。

三个域 × 三种打分: r4 的特质 α (对暴露投影后的 α̃) / 原模型 (本域训练版) 的完整预测 / 原模型只取 α。
- 残差 IC: 以 r4 模型自己的暴露为尺子 (5 个种子残差 ε 的平均), 三种打分对同一个 ε 算日度秩 IC;
- 前 30 只组合: 每日打分前 30 只的 ε 等权均值 (5 日残差收益) 的均值与标准差; 六风格暴露 β_p 均值减域内均值;
- 回测: 按月调仓前 10% / 前 30 只相对域内等权 (SPEC.7.6), 全期 (科技 2018 起) 与 2024-01-31 信号起。
输出 rounds/r4/report/。在 AQH 根目录运行。
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plot_r3 as P3  # noqa: E402

ROUNDS = Path(__file__).resolve().parents[1] / "rounds"
DOM = ROUNDS / "r3" / "domains"
OUT = ROUNDS / "r4" / "report"
#: 域 → (r4 轮次, 原模型本域训练版, 全期窗口后缀 (原模型), 全期显示名)
CASES = {"沪深300": ("r4_hs300", "r2", "", "全期"), "中证500": ("r4_csi500", "r3_csi500", "", "全期"),
         "科技": ("r4_tech", "r3_tech", "_from20180101", "2018 起")}
SCORE = {"r4": ("r4 特质 α", "#c0392b"), "y": ("原模型 完整预测", "#2e9e6b"), "a": ("原模型 只取 α", "#7f8c8d")}
STYLE = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长", "nation": "国家", "big": "大市值"}
TOP_N = 30


def _rank_corr(df: pd.DataFrame, a: str, b: str) -> pd.Series:
    x = df[["date", a, b]].dropna()
    r = x.groupby("date")[[a, b]].rank()
    r["date"] = x["date"].to_numpy()
    return r.groupby("date")[[a, b]].apply(lambda g: g[a].corr(g[b]) if len(g) > 2 else np.nan).dropna()


def scores(name: str) -> pd.DataFrame:
    """r4 集成 (pred / ret / eps / bp_*) 为底, 并入原模型完整预测与只取 α (按 r4 当日成分对齐)。"""
    r4, base = CASES[name][:2]
    df = pd.read_parquet(ROUNDS / r4 / "preds" / "h05_l20" / "style6" / "oos_ensemble.parquet").rename(columns={"pred": "r4"})
    y = pd.read_parquet(ROUNDS / base / "preds" / "h05_l20" / "style6" / "oos_ensemble.parquet", columns=["date", "symbol", "pred"])
    a = pd.read_parquet(ROUNDS / base / "preds" / "h05_l20" / "style6" / "oos_decomp_ensemble.parquet",
                        columns=["date", "symbol", "alpha"])
    df = df.merge(y.rename(columns={"pred": "y"}), on=["date", "symbol"], how="left")
    return df.merge(a.rename(columns={"alpha": "a"}), on=["date", "symbol"], how="left")


def top_stats(df: pd.DataFrame, s: str) -> tuple[pd.Series, pd.Series]:
    """每日打分前 TOP_N 只: ε 等权均值序列; 六风格暴露 (前 N 均值 − 当日域内均值) 的逐日均值。"""
    bp = [c for c in df.columns if c.startswith("bp_")]
    d = df.dropna(subset=[s])
    top = d[d.groupby("date")[s].rank(ascending=False, method="first") <= TOP_N]
    eps = top.groupby("date")["eps"].mean().dropna()
    expo = (top.groupby("date")[bp].mean() - d.groupby("date")[bp].mean()).mean()
    expo.index = [STYLE.get(c[3:], c[3:]) for c in expo.index]
    return eps, expo


def train_diag(rnd: str) -> pd.DataFrame:
    """各模型年 5 个种子平均: 早停轮次、验证集 1 − R²、验证集特质 α 的秩 IC (早停那一轮 / 训练过程中最高)。"""
    import json
    rows = []
    for yd in sorted((ROUNDS / rnd / "logs" / "h05_l20" / "style6").glob("Y20*")):
        for s in range(5):
            h = [json.loads(x) for x in (yd / f"stage2_s{s}.jsonl").read_text().splitlines()]
            d = [json.loads(x) for x in (yd / f"stage2_s{s}_diag.jsonl").read_text().splitlines()]
            be = h[-1]["best_epoch"]
            rows.append({"年": int(yd.name[1:]), "种子": s, "轮数": len(h), "早停轮": be, "验证 1−R²": min(x["val"] for x in h),
                         "验证 α IC (早停轮)": d[be - 1]["val_alpha_rank_ic"] if len(d) == len(h) else np.nan,
                         "验证 α IC (最高)": max(x["val_alpha_rank_ic"] for x in d),
                         "最高所在轮": int(np.argmax([x["val_alpha_rank_ic"] for x in d])) + 1})
    return pd.DataFrame(rows).groupby("年").mean(numeric_only=True).drop(columns="种子")


def bt_dirs(name: str) -> dict:
    r4, base, fsuf, flab = CASES[name]
    return {(flab, "r4"): f"{r4}", (flab, "y"): f"{base}{fsuf}", (flab, "a"): f"{base}_alpha{fsuf}",
            ("2024 起", "r4"): f"{r4}_from{P3.COLD_FROM}", ("2024 起", "y"): f"{base}_from{P3.COLD_FROM}",
            ("2024 起", "a"): f"{base}_alpha_from{P3.COLD_FROM}"}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    ic_rows, bt_rows, t_rows, expo_rows, C = [], [], [], [], {}
    for n in CASES:
        slug = P3.DOMAIN_SLUG_REV[n]
        df = scores(n)
        for s in SCORE:
            ic, ice = _rank_corr(df, s, "ret"), _rank_corr(df, s, "eps")
            eps, expo = top_stats(df, s)
            C[("ice", n, s)], C[("expo", n, s)] = ice, expo
            ic_rows.append({"域": n, "打分": SCORE[s][0], "残差 RankIC": ice.mean(), "残差 ICIR": ice.mean() / ice.std(),
                            "残差 IC 胜率": (ice > 0).mean(), "残差 IC 2024 起": ice.loc["2024":].mean(),
                            "原始 RankIC": ic.mean(), "原始 IC 2024 起": ic.loc["2024":].mean(),
                            f"前{TOP_N}只 残差均值 (5 日)": eps.mean(), f"前{TOP_N}只 残差波动 (5 日)": eps.std(),
                            "残差均值/波动": eps.mean() / eps.std(), "与 r4 秩相关": _rank_corr(df, s, "r4").mean() if s != "r4" else 1.0,
                            "日均只数": df.dropna(subset=[s]).groupby("date").size().mean(),
                            "start": str(df["date"].min().date()), "end": str(df["date"].max().date())})
            expo_rows.append({"域": n, "打分": SCORE[s][0], **expo.to_dict(), "绝对暴露和": expo.abs().sum()})
        for (w, s), src in bt_dirs(n).items():
            d = DOM / src / slug / "g10"
            if not (d / "summary.parquet").exists():
                print(f"缺回测 {d}")
                continue
            p = P3.pack(d)
            a30, r30 = P3._top30_rel(d)
            C[(n, w, s)] = (p["_rel"], r30)
            bt_rows.append({"域": n, "窗口": w, "打分": SCORE[s][0], "前10% 年化超额": p["rel"], "前10% 相对回撤": p["rel_mdd"],
                            "前10% 多头年化": p["long"], "域内等权年化": p["bench"], "十组单调性": p["mono"],
                            "月度 RankIC": p["rank_ic"], "前30只 年化超额": P3._ann(r30), "前30只 多头年化": P3._ann(a30),
                            "前30只 相对回撤": P3._mdd(r30), "start": p["start"], "end": p["end"]})
        flab = CASES[n][3]
        for w in (flab, "2024 起"):
            for s in ("y", "a"):
                if (n, w, "r4") in C and (n, w, s) in C:
                    t10 = P3._diff_t(C[(n, w, "r4")][0], C[(n, w, s)][0])
                    t30 = P3._diff_t(C[(n, w, "r4")][1], C[(n, w, s)][1])
                    t_rows.append({"域": n, "窗口": w, "比较": f"r4 特质 α − {SCORE[s][0]}", "前10% 差 (年化)": t10["月均差"] * 12,
                                   "前10% t": t10["t"], "前30只 差 (年化)": t30["月均差"] * 12, "前30只 t": t30["t"],
                                   "月数": t10["月数"]})
    for n in CASES:
        C[("diag", n)] = train_diag(CASES[n][0])
    diag = pd.concat({n: C[("diag", n)] for n in CASES}, names=["域"]).reset_index()
    tabs = {"r4_rank_ic": pd.DataFrame(ic_rows), "r4_train_diag": diag, "r4_backtest": pd.DataFrame(bt_rows), "r4_diff_t": pd.DataFrame(t_rows),
            "r4_style_exposure": pd.DataFrame(expo_rows)}
    for k, v in tabs.items():
        v.to_csv(OUT / f"{k}.csv", index=False, encoding="utf-8")

    fig, axes = plt.subplots(len(CASES), 4, figsize=(34, 5.0 * len(CASES)), gridspec_kw={"width_ratios": [1, 1, 1, 0.8]})
    for j, n in enumerate(CASES):
        flab = CASES[n][3]
        for i, (w, k, what) in enumerate(((flab, 0, "前 10%"), ("2024 起", 1, "前 30 只"))):
            ax = axes[j, i]
            for s in SCORE:
                if (n, w, s) in C:
                    r = C[(n, w, s)][k]
                    ax.plot(r.index, r, color=SCORE[s][1], lw=1.8 if s == "r4" else 1.4,
                            label=f"{SCORE[s][0]}: {P3._ann(r) * 100:+.1f}%/年, 相对回撤 {P3._mdd(r) * 100:.0f}%")
            ax.axhline(1, color="#555", lw=0.8)
            ax.set_title(f"{n} · {w}: {what} ÷ 域内等权 (按月调仓, 已扣费)", fontsize=10)
            ax.legend(fontsize=8.5, loc="upper left")
            ax.grid(alpha=0.3)
            if w == "2024 起":
                ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
                ax.xaxis.set_major_formatter(mdates.DateFormatter("%y-%m"))
            else:
                P3._years(ax)
        ax = axes[j, 2]
        for s in SCORE:
            ice = C[("ice", n, s)]
            ax.plot(ice.index, ice.cumsum(), color=SCORE[s][1], lw=1.7, label=f"{SCORE[s][0]}: 日均 {ice.mean():.3f}")
        ax.set_title(f"{n}: 累计残差 RankIC (对 r4 暴露回归后的 5 日残差, 逐日)", fontsize=10)
        ax.legend(fontsize=8.5, loc="upper left")
        ax.grid(alpha=0.3)
        P3._years(ax)
        ax = axes[j, 3]
        dg = C[("diag", n)]
        x = np.arange(len(dg))
        ax.bar(x - 0.2, dg["验证 α IC (早停轮)"], width=0.4, color="#c0392b",
               label=f"早停那一轮 (平均第 {dg['早停轮'].mean():.0f} 轮): 均值 {dg['验证 α IC (早停轮)'].mean():.3f}")
        ax.bar(x + 0.2, dg["验证 α IC (最高)"], width=0.4, color="#e6a39b",
               label=f"训练中最高 (平均第 {dg['最高所在轮'].mean():.0f} 轮): 均值 {dg['验证 α IC (最高)'].mean():.3f}")
        ax.set_xticks(x)
        ax.set_xticklabels([str(y) for y in dg.index], fontsize=8.5)
        ax.axhline(0, color="#555", lw=0.8)
        ax.set_title(f"{n}: 各模型年验证集特质 α 的秩 IC (早停只看解释项)", fontsize=10)
        ax.legend(fontsize=8.5, loc="upper left")
        ax.grid(alpha=0.3, axis="y")
    fig.suptitle("r4 对齐多因子模型的特质 α vs 原模型 (本域训练版) 的完整预测与只取 α (科技 2018 起; 单边千 1.5)", y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / "r4_vs_baseline.png", dpi=115, bbox_inches="tight")
    plt.close(fig)
    pd.set_option("display.width", 250)
    for k, v in tabs.items():
        print(f"== {k}")
        print(v.round(4).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

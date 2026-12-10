"""r4c 报告图表与汇总表 (SPEC.4.19; 本地运行, 读 train_r4 / backtest_r4 产物, 复用 plot_r3 的净值与统计函数)。

沪深300, 单阶段端到端 y = α + Σ β·zq, 因子值取 α, 早停看共性项的 R2。两版: A = β 读个股摘要 (用户原图), B = β 只由状态决定。
- 三种打分 (α / 共性项 / α + 共性项) 的日度 RankIC 与按月调仓前 10% 相对域内等权; 对照主复现完整预测、
  r4b 不分组、主复现打分 8 组内去均值;
- 早停监控: 早停轮分布; 验证集 1 − R2、α 与共性项的 IC、α 与共性项的截面相关 随轮次;
  早停那一轮的 α 验证 IC 与它在训练过程中的最高值 (按 R2 早停让 α 损失了多少)。
输出 rounds/r4/report/r4c_*。在 AQH 根目录运行。
"""

from __future__ import annotations

import json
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
import plot_r3 as P3  # noqa: E402

ROUNDS = Path(__file__).resolve().parents[1] / "rounds"
DOM = ROUNDS / "r3" / "domains"
OUT = ROUNDS / "r4" / "report"
SP = ("preds", "h05_l20", "style6")
#: 版本集合: 运行时由命令行第一个参数选 (默认 r4c); 输出文件以集合名为前缀
VERSETS = {
    "r4c": {"r4c_a": ("A 版 (β 读个股摘要, 按 R2 早停)", "#c0392b"), "r4c_b": ("B 版 (β 只由状态, 按 R2 早停)", "#2166ac"),
            "r4d_b": ("B 版 (β 只由状态, 按 α 早停)", "#762a83")},
    # r4e (SPEC.4.19 追加行): 共性项梯度不回传编码器 / 码本 + 学习率调度按 20 轮; 峰值学习率三档, 另一档不阻断梯度作对照
    "r4e": {"r4d_b": ("r4d (修正前: 1e-4, 调度 70 轮)", "#762a83"), "r4e_h": ("阻断 + 1e-4", "#c0392b"),
            "r4e_m": ("阻断 + 3e-5", "#d9822b"), "r4e_l": ("阻断 + 1e-5", "#2166ac"), "r4e_mn": ("不阻断 + 3e-5", "#7f8c8d")},
}
SET = "r4c"
VER = VERSETS[SET]
PART = {"": ("α (因子值)", "-"), "_common": ("共性项", ":"), "_comp": ("α + 共性项", "--")}
BASE = {"r2": ("主复现 完整预测", "#2e9e6b"), "r2neu_k8": ("主复现打分 8 组内去均值", "#a6dba0"), "r4b_k1": ("r4b 不分组", "#f4a582")}


def _rank_corr(df: pd.DataFrame, a: str, b: str) -> pd.Series:
    x = df[["date", a, b]].dropna()
    r = x.groupby("date")[[a, b]].rank()
    r["date"] = x["date"].to_numpy()
    return r.groupby("date")[[a, b]].apply(lambda g: g[a].corr(g[b]) if len(g) > 2 else np.nan).dropna()


def load_scores() -> dict[str, pd.DataFrame]:
    out = {}
    for v in VER:
        e = pd.read_parquet(ROUNDS.joinpath(v, *SP) / "oos_ensemble.parquet")
        for suf, col in (("", "pred"), ("_common", "common"), ("_comp", "comp")):
            out[v + suf] = e[["date", "symbol", col, "ret"]].rename(columns={col: "pred"})
    out["r2"] = pd.read_parquet(ROUNDS.joinpath("r2", *SP) / "oos_ensemble.parquet", columns=["date", "symbol", "pred", "ret"])
    out["r2neu_k8"] = pd.read_parquet(ROUNDS.joinpath("r4b_k8", *SP) / "oos_r2neu.parquet")
    out["r4b_k1"] = pd.read_parquet(ROUNDS.joinpath("r4b_k1", *SP) / "oos_ensemble.parquet", columns=["date", "symbol", "pred", "ret"])
    return out


def train_diag(rnd: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, curves = [], []
    for yd in sorted(ROUNDS.joinpath(rnd, "logs", "h05_l20", "style6").glob("Y20*")):
        for s in range(5):
            h = [json.loads(x) for x in (yd / f"stage2_s{s}.jsonl").read_text().splitlines()]
            d = [json.loads(x) for x in (yd / f"stage2_s{s}_diag.jsonl").read_text().splitlines()]
            assert len(h) == len(d), (yd, s, len(h), len(d))
            be = h[-1]["best_epoch"]
            ia = np.array([x["val_alpha_rank_ic"] for x in d])
            sj = json.loads((ROUNDS.joinpath(rnd, *SP) / yd.name / f"s{s}.json").read_text())
            b = d[be - 1]
            rows.append({"年": int(yd.name[1:]), "种子": s, "轮数": len(h), "早停轮": be,
                         "验证 R2 (早停轮, 万分之一)": (1 - b["val_one_minus_r2"]) * 1e4,
                         "验证 α IC (早停轮)": ia[be - 1], "验证 α IC (训练中最高)": ia.max(), "α IC 最高所在轮": int(ia.argmax()) + 1,
                         "验证 α IC (末轮)": ia[-1], "验证 共性项 IC (早停轮)": b["val_common_rank_ic"],
                         "验证 α 与共性项相关 (早停轮)": b["val_alpha_common_corr"], "验证 α 与共性项相关 (末轮)": d[-1]["val_alpha_common_corr"],
                         "验证 corr 项 (早停轮)": b["val_corr_term"], "每日用到原型数 (早停轮)": b["val_perplexity"],
                         "测试 α IC (单种子)": sj["rank_ic"], "测试 共性项 IC (单种子)": sj["common_rank_ic"]})
            for e, dd in enumerate(d, 1):
                curves.append({"epoch": e, "one_minus_r2": dd["val_one_minus_r2"], "ic_a": dd["val_alpha_rank_ic"],
                               "ic_c": dd["val_common_rank_ic"], "ac": dd["val_alpha_common_corr"], "perp": dd["val_perplexity"]})
    cv = pd.DataFrame(curves).groupby("epoch").agg(["mean", "median", "size"])
    return pd.DataFrame(rows), cv


def bt(src: str, suf: str) -> dict | None:
    d = DOM / f"{src}{suf}" / "hs300" / "g10"
    if not (d / "summary.parquet").exists():
        print(f"缺回测 {d}")
        return None
    p = P3.pack(d)
    p["ir"] = P3._ann(p["_rel"]) / (p["_rel"].pct_change().dropna().std() * np.sqrt(252))
    return p


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    S = load_scores()
    names = {**{v + suf: (f"{VER[v][0]} {PART[suf][0]}", VER[v][1], PART[suf][1]) for v in VER for suf in PART},
             **{k: (lab, c, "-") for k, (lab, c) in BASE.items()}}
    rows, B, IC, t_rows = [], {}, {}, []
    for k, (lab, _, _) in names.items():
        ic = IC[k] = _rank_corr(S[k], "pred", "ret")
        row = {"打分": lab, "日度 RankIC": ic.mean(), "ICIR": ic.mean() / ic.std(), "IC 胜率": (ic > 0).mean(), "IC 2024 起": ic.loc["2024":].mean()}
        for w, suf in (("全期", ""), ("2024 起", f"_from{P3.COLD_FROM}")):
            p = B[(k, w)] = bt(k, suf)
            if p:
                row.update({f"前10% 年化超额 {w}": p["rel"], f"相对回撤 {w}": p["rel_mdd"], f"信息比率 {w}": p["ir"],
                            f"十组单调性 {w}": p["mono"]})
        rows.append(row)
    for k in names:
        for w in ("全期", "2024 起"):
            if k != "r2" and B.get((k, w)) and B.get(("r2", w)):
                t = P3._diff_t(B[(k, w)]["_rel"], B[("r2", w)]["_rel"])
                t_rows.append({"打分": names[k][0], "窗口": w, "减主复现完整预测 (年化)": t["月均差"] * 12, "t": t["t"],
                               "占优月份": t["占优月份"], "月数": t["月数"]})
    rel_rows = []
    for v in VER:
        e = pd.read_parquet(ROUNDS.joinpath(v, *SP) / "oos_ensemble.parquet").merge(
            S["r2"][["date", "symbol", "pred"]].rename(columns={"pred": "y"}), on=["date", "symbol"], how="left")
        rel_rows.append({"版本": VER[v][0], "α 与共性项 秩相关": _rank_corr(e, "pred", "common").mean(),
                         "α 与主复现完整预测 秩相关": _rank_corr(e, "pred", "y").mean(),
                         "共性项与主复现完整预测 秩相关": _rank_corr(e, "common", "y").mean(),
                         "α + 共性项与主复现完整预测 秩相关": _rank_corr(e, "comp", "y").mean()})
    D, CV, d_rows = {}, {}, []
    for v in VER:
        D[v], CV[v] = train_diag(v)
        d_rows.append({"版本": VER[v][0], **D[v].drop(columns=["年", "种子"]).mean().to_dict(),
                       "早停轮中位数": D[v]["早停轮"].median(), "早停轮 ≤ 3 的比例": (D[v]["早停轮"] <= 3).mean(),
                       "验证 R2 ≤ 0 的比例": (D[v]["验证 R2 (早停轮, 万分之一)"] <= 0).mean()})
    tabs = {f"{SET}_summary": pd.DataFrame(rows), f"{SET}_diff_t": pd.DataFrame(t_rows), f"{SET}_relation": pd.DataFrame(rel_rows),
            f"{SET}_train_diag": pd.DataFrame(d_rows),
            f"{SET}_train_diag_by_year": pd.concat({VER[v][0]: D[v].groupby("年").mean(numeric_only=True).drop(columns="种子")
                                                 for v in VER}, names=["版本"]).reset_index()}
    for k, v in tabs.items():
        v.to_csv(OUT / f"{k}.csv", index=False, encoding="utf-8")

    fig, axes = plt.subplots(2, 4, figsize=(34, 11))

    def _nav(ax, keys, w, title):
        for k in keys:
            p = B.get((k, w))
            if p:
                lab, c, ls = names[k]
                ax.plot(p["_rel"].index, p["_rel"], color=c, ls=ls, lw=2.2 if k == "r2" else 1.6,
                        label=f"{lab}: {p['rel'] * 100:+.1f}%/年, 相对回撤 {p['rel_mdd'] * 100:.0f}%, 信息比率 {p['ir']:.2f}",
                        zorder=3 if k == "r2" else 2)
        ax.axhline(1, color="#555", lw=0.8)
        ax.set_title(title, fontsize=10.5)
        ax.legend(fontsize=8.3, loc="upper left")
        ax.grid(alpha=0.3)
        if w == "全期":
            P3._years(ax)
        else:
            ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%y-%m"))

    _nav(axes[0, 0], [*VER, "r2", "r2neu_k8", *(["r4b_k1"] if SET == "r4c" else [])], "全期",
         "因子值 α · 全期: 前 10% ÷ 沪深300 域内等权 (按月调仓, 已扣费)")
    if SET == "r4c":
        _nav(axes[0, 1], ["r4c_b_common", "r4c_b_comp", "r4d_b_common", "r4d_b_comp", "r2"], "全期", "诊断: 共性项与 α + 共性项 (B 版两种早停) · 全期")
        _nav(axes[0, 2], ["r4c_a", "r4c_b", "r4d_b", "r4d_b_comp", "r2", "r2neu_k8"], "2024 起", "2024-01-31 信号起: 前 10% ÷ 域内等权")
    else:
        _nav(axes[0, 1], [*(f"{v}_comp" for v in VER), "r2"], "全期", "用 y = α + 共性项 作因子 · 全期: 前 10% ÷ 域内等权")
        _nav(axes[0, 2], [*VER, "r2", "r2neu_k8"], "2024 起", "因子值 α · 2024-01-31 信号起: 前 10% ÷ 域内等权")
    ax = axes[0, 3]
    x = np.arange(len(PART))
    for i, v in enumerate(VER):
        vals = [IC[v + suf].mean() for suf in PART]
        bw = 0.82 / len(VER)
        off = (i - (len(VER) - 1) / 2) * bw
        ax.bar(x + off, vals, width=bw, color=VER[v][1], label=VER[v][0])
        for xi, u in zip(x, vals):
            ax.text(xi + off, u + 0.001, f"{u:.3f}", ha="center", fontsize=7.5 if len(VER) > 3 else 8.5)
    ax.axhline(IC["r2"].mean(), color=BASE["r2"][1], lw=1.5, ls="--", label=f"主复现完整预测 {IC['r2'].mean():.3f}")
    ax.axhline(IC["r2neu_k8"].mean(), color="#5aae61", lw=1.2, ls=":", label=f"主复现打分 8 组内去均值 {IC['r2neu_k8'].mean():.3f}")
    ax.set_xticks(x)
    ax.set_xticklabels([PART[s][0] for s in PART], fontsize=9.5)
    ax.set_title("日度 RankIC (对未来 5 日收益, 5 种子集成)", fontsize=10.5)
    ax.legend(fontsize=8.5, loc="lower right")
    ax.grid(alpha=0.3, axis="y")

    def _curve(ax, col, title, stat="mean", scale=1.0, ylab=None):
        for v, (lab, c) in VER.items():
            cv = CV[v]
            keep = cv[(col, "size")] >= 0.3 * cv[(col, "size")].iloc[0]
            ax.plot(cv.index[keep], cv[(col, stat)][keep] * scale, color=c, lw=1.8, label=lab)
            ax.axvline(D[v]["早停轮"].median(), color=c, lw=1.0, ls=":")
        ax.set_title(title, fontsize=10.5)
        ax.set_xlabel("轮次")
        ax.legend(fontsize=8.5)
        ax.grid(alpha=0.3)

    ax = axes[1, 0]
    for v, (lab, c) in VER.items():
        cv = CV[v]
        keep = cv[("one_minus_r2", "size")] >= 0.3 * cv[("one_minus_r2", "size")].iloc[0]
        ax.plot(cv.index[keep], (1 - cv[("one_minus_r2", "median")][keep]) * 1e4, color=c, lw=1.8, label=f"{lab}: 早停轮中位数 {D[v]['早停轮'].median():.0f}")
        ax.axvline(D[v]["早停轮"].median(), color=c, lw=1.0, ls=":")
    ax.axhline(0, color="#555", lw=0.8)
    ax.set_yscale("symlog", linthresh=10)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0f}"))     # 默认刻度的负号缺字
    ax.set_title("验证集共性项的 R2 (万分之一, 各任务中位数; 早停只看它; 竖线 = 早停轮中位数)", fontsize=10.5)
    ax.set_xlabel("轮次")
    ax.legend(fontsize=8.5, loc="lower left")
    ax.grid(alpha=0.3)
    ax = axes[1, 1]
    for v, (lab, c) in VER.items():
        cv = CV[v]
        keep = cv[("ic_a", "size")] >= 0.3 * cv[("ic_a", "size")].iloc[0]
        ax.plot(cv.index[keep], cv[("ic_a", "mean")][keep], color=c, lw=1.8, label=f"{lab}: α")
        ax.plot(cv.index[keep], cv[("ic_c", "mean")][keep], color=c, lw=1.6, ls=":", label=f"{lab}: 共性项")
        ax.axvline(D[v]["早停轮"].median(), color=c, lw=1.0, ls=":")
    ax.set_title("验证集 RankIC 随轮次: α (实线) 与共性项 (点线); 竖线 = 早停轮中位数", fontsize=10.5)
    ax.set_xlabel("轮次")
    ax.legend(fontsize=8.5, loc="lower right")
    ax.grid(alpha=0.3)
    _curve(axes[1, 2], "ac", "验证集 α 与共性项的截面相关 随轮次 (竖线 = 早停轮中位数)")
    ax = axes[1, 3]
    xx = np.arange(len(VER))
    v1 = [D[v]["验证 α IC (早停轮)"].mean() for v in VER]
    v2 = [D[v]["验证 α IC (训练中最高)"].mean() for v in VER]
    v3 = [D[v]["测试 α IC (单种子)"].mean() for v in VER]
    v4 = [IC[v].mean() for v in VER]
    for j, (vals, c, lab) in enumerate(((v1, "#fdae61", "验证集, 早停那一轮 (单种子)"), (v2, "#f0e0a0", "验证集, 训练中最高 (单种子)"),
                                        (v3, "#d7191c", "测试集 (单种子)"), (v4, "#7b3294", "测试集 (5 种子集成)"))):
        ax.bar(xx + (j - 1.5) * 0.2, vals, width=0.2, color=c, label=lab)
        for xi, u in zip(xx, vals):
            ax.text(xi + (j - 1.5) * 0.2, u + 0.001, f"{u:.3f}", ha="center", fontsize=8.5)
    ax.axhline(IC["r2"].mean(), color=BASE["r2"][1], lw=1.4, ls="--", label=f"主复现完整预测 (集成) {IC['r2'].mean():.3f}")
    ax.set_xticks(xx)
    ax.set_xticklabels([VER[v][0] for v in VER], fontsize=8.5)
    ax.set_title("α 的 RankIC: 早停那一轮 vs 训练中能达到的最高", fontsize=10.5)
    ax.legend(fontsize=8.3, loc="lower right")
    ax.grid(alpha=0.3, axis="y")
    fig.suptitle({"r4c": "r4c / r4d: 单阶段端到端 y = α + Σ β·zq (沪深300, 2016–2026 每年冷启动, 5 种子; 因子值取 α); 早停看共性项 R2 或看 α; 对照主复现",
                  "r4e": "r4e: 训练稳定性修正 —— 共性项梯度不回传编码器 / 码本 + 学习率调度按 20 轮, 峰值学习率三档 (沪深300, B 版, 按 α 早停); 对照 r4d 与主复现"}[SET], y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / f"{SET}_vs_main.png", dpi=115, bbox_inches="tight")
    plt.close(fig)
    pd.set_option("display.width", 280)
    pd.set_option("display.max_columns", 40)
    for k, v in tabs.items():
        if not k.endswith("_train_diag_by_year"):
            print(f"== {k}")
            print(v.round(4).to_string(index=False))
    return 0


def curves(rnd: str = "r4d_b") -> int:
    """学习过程 (逐轮): 各项损失的训练 / 验证曲线、验证 IC、量化损失与总损失; 判断欠拟合 / 过拟合与下降是否稳定。
    训练侧量化项 = 总损失 − 解释项 − α 项 − 0.5·corr 项 (含对比项与 0.01·专家负载项); 验证侧量化损失不含对比项。"""
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for yd in sorted(ROUNDS.joinpath(rnd, "logs", "h05_l20", "style6").glob("Y20*")):
        for sd in range(5):
            h = [json.loads(x) for x in (yd / f"stage2_s{sd}.jsonl").read_text().splitlines()]
            d = [json.loads(x) for x in (yd / f"stage2_s{sd}_diag.jsonl").read_text().splitlines()]
            for hh, dd in zip(h, d):
                tr = hh["train"]
                rows.append({"task": f"{yd.name}s{sd}", "epoch": hh["epoch"], "best": h[-1]["best_epoch"], "lr": hh["lr"],
                             "tr_total": tr[0], "tr_r2": tr[1], "tr_la": tr[2], "tr_lc": tr[3], "tr_vq": tr[0] - tr[1] - tr[2] - 0.5 * tr[3],
                             "va_r2": dd["val_one_minus_r2"], "va_la": dd["val_l_alpha"], "va_lc": dd["val_corr_term"], "va_vq": dd["val_vq"],
                             "ic_a": dd["val_alpha_rank_ic"], "ic_c": dd["val_common_rank_ic"], "ic_y": dd["val_sum_rank_ic"],
                             "ac": dd["val_alpha_common_corr"], "perp": dd["val_perplexity"]})
    df = pd.DataFrame(rows).sort_values(["task", "epoch"])
    n = df.groupby("epoch").size()
    m = df.groupby("epoch").mean(numeric_only=True)[n >= 0.3 * n.iloc[0]]
    m.assign(n=n).to_csv(OUT / f"{rnd}_learning_curves.csv", encoding="utf-8")
    g = df.groupby("task")
    st = pd.DataFrame({"轮数": g.size(), "早停轮": g["best"].first(),
                       "验证 α 损失最低轮": g.apply(lambda x: int(x.loc[x["va_la"].idxmin(), "epoch"]), include_groups=False),
                       "验证 α IC 最高轮": g.apply(lambda x: int(x.loc[x["ic_a"].idxmax(), "epoch"]), include_groups=False),
                       "训练 α 损失上升的轮次占比": g["tr_la"].apply(lambda x: (x.diff().dropna() > 0).mean()),
                       "训练总损失上升的轮次占比": g["tr_total"].apply(lambda x: (x.diff().dropna() > 0).mean()),
                       "验证 IC 逐轮变化的标准差": g["ic_a"].apply(lambda x: x.diff().dropna().std()),
                       "早停轮 训练 α 损失": g.apply(lambda x: x.loc[x["epoch"] == x["best"].iloc[0], "tr_la"].iloc[0], include_groups=False),
                       "早停轮 验证 α 损失": g.apply(lambda x: x.loc[x["epoch"] == x["best"].iloc[0], "va_la"].iloc[0], include_groups=False),
                       "末轮 训练 α 损失": g["tr_la"].last(), "末轮 验证 α 损失": g["va_la"].last(),
                       "末轮 训练解释项": g["tr_r2"].last(), "末轮 验证解释项": g["va_r2"].last()})
    st.describe().loc[["mean", "50%", "min", "max"]].T.to_csv(OUT / f"{rnd}_learning_stats.csv", encoding="utf-8")
    e_loss, e_stop = st["验证 α 损失最低轮"].median(), st["早停轮"].median()
    ep = m.index
    C1, C2 = "#2166ac", "#c0392b"

    def thin(ax, col, color):
        for _, x in df[df["epoch"] <= ep.max()].groupby("task"):
            ax.plot(x["epoch"], x[col], color=color, lw=0.5, alpha=0.13)

    def marks(ax):
        ax.axvline(e_loss, color="#555", lw=1.0, ls=":")
        ax.axvline(e_stop, color="#762a83", lw=1.0, ls=":")
        ax.grid(alpha=0.3)
        ax.set_xlabel("轮次")

    fig, axes = plt.subplots(2, 3, figsize=(27, 11))
    ax = axes[0, 0]
    thin(ax, "va_la", C2)
    ax.plot(ep, m["tr_la"], color=C1, lw=2.2, label=f"训练: {m['tr_la'].iloc[0]:.3f} → 第 {int(e_stop)} 轮 {m['tr_la'].loc[int(e_stop)]:.3f} → 第 {int(ep.max())} 轮 {m['tr_la'].iloc[-1]:.3f}")
    ax.plot(ep, m["va_la"], color=C2, lw=2.2, ls="--", label=f"验证: 最低 {m['va_la'].min():.4f} (第 {int(m['va_la'].idxmin())} 轮) → 第 {int(ep.max())} 轮 {m['va_la'].iloc[-1]:.3f}")
    ax.axhline(m["va_la"].iloc[0], color="#999", lw=0.8)
    ax.set_title("α 排序损失: 训练 (实线) 与验证 (虚线; 细线 = 各任务的验证损失)", fontsize=10.5)
    ax.legend(fontsize=9, loc="lower left")
    marks(ax)
    ax = axes[0, 1]
    thin(ax, "va_r2", C2)
    ax.plot(ep, m["tr_r2"], color=C1, lw=2.2, label=f"训练: 第 {int(ep.max())} 轮 {m['tr_r2'].iloc[-1]:.3f} (样本内解释 {100 * (1 - m['tr_r2'].iloc[-1]):.0f}%)")
    ax.plot(ep, m["va_r2"], color=C2, lw=2.2, ls="--", label=f"验证: 第 {int(ep.max())} 轮 {m['va_r2'].iloc[-1]:.3f} (大于 1 = 比不解释还差)")
    ax.axhline(1, color="#555", lw=0.8)
    ax.set_title("共性项的 1 - R2: 训练 (实线) 与验证 (虚线); 训练降而验证升 = 记忆", fontsize=10.5)
    ax.legend(fontsize=9, loc="upper left")
    marks(ax)
    ax = axes[0, 2]
    ax.plot(ep, m["tr_vq"], color=C1, lw=2.2, label="训练 (含对比项, 左轴)")
    ax.set_ylabel("训练")
    ax2 = ax.twinx()
    ax2.plot(ep, m["va_vq"], color=C2, lw=2.2, ls="--", label="验证 (不含对比项, 右轴)")
    ax2.set_ylabel("验证")
    ax.set_title(f"量化损失 (编码器输出到码本原型的距离); 验证侧最低 {m['va_vq'].min():.3f}, 最高 {m['va_vq'].max():.3f}", fontsize=10.5)
    hs = ax.get_legend_handles_labels()[0] + ax2.get_legend_handles_labels()[0]
    ax.legend(hs, [h.get_label() for h in hs], fontsize=9, loc="upper center")
    marks(ax)
    ax = axes[1, 0]
    thin(ax, "tr_total", C1)
    ax.plot(ep, m["tr_total"], color=C1, lw=2.4, label=f"训练总损失 (均值); 各任务上升的轮次占 {st['训练总损失上升的轮次占比'].mean() * 100:.0f}%")
    ax.set_title("训练总损失 (细线 = 各任务)", fontsize=10.5)
    ax.legend(fontsize=9, loc="upper center")
    marks(ax)
    ax = axes[1, 1]
    thin(ax, "ic_a", "#762a83")
    ax.plot(ep, m["ic_a"], color="#762a83", lw=2.4, label=f"α: 峰值 {m['ic_a'].max():.3f} (第 {int(m['ic_a'].idxmax())} 轮); 单任务逐轮波动 {st['验证 IC 逐轮变化的标准差'].mean():.3f}")
    ax.plot(ep, m["ic_y"], color="#2e9e6b", lw=1.8, ls="--", label="α + 共性项 (y)")
    ax.plot(ep, m["ic_c"], color="#d9822b", lw=1.8, ls=":", label="共性项")
    ax.axhline(0, color="#555", lw=0.8)
    ax.set_title("验证集 RankIC (细线 = 各任务的 α)", fontsize=10.5)
    ax.legend(fontsize=9, loc="lower center")
    marks(ax)
    ax = axes[1, 2]
    ax.plot(ep, m["tr_lc"], color=C1, lw=2.2, label="corr 项: 训练")
    ax.plot(ep, m["va_lc"], color=C2, lw=2.2, ls="--", label="corr 项: 验证")
    ax.plot(ep, m["ac"], color="#555", lw=1.8, ls="-.", label="验证集 α 与共性项的截面相关")
    ax.set_title(f"去相关项与 α—共性项相关; 末轮学习率为峰值的 {m['lr'].iloc[-1] / m['lr'].max() * 100:.0f}%", fontsize=10.5)
    ax.legend(fontsize=9, loc="center right")
    marks(ax)
    fig.suptitle(f"{rnd} 学习过程 (沪深300, 55 个模型年 × 种子的逐轮均值; 灰色竖线 = 验证 α 损失最低轮中位数 {int(e_loss)}, 紫色竖线 = 早停轮中位数 {int(e_stop)})", y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / f"{rnd}_learning_curves.png", dpi=115, bbox_inches="tight")
    plt.close(fig)
    pd.set_option("display.width", 250)
    print(st.describe().loc[["mean", "50%", "min", "max"]].round(4).T.to_string())
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "curves":
        raise SystemExit(curves(*sys.argv[2:3]))
    if len(sys.argv) > 1:
        SET = sys.argv[1]
        VER = VERSETS[SET]
    raise SystemExit(main())

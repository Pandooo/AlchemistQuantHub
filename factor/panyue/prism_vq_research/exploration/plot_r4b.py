"""r4b 报告图表与汇总表 (SPEC.4.16; 本地运行, 读 train_r4 / backtest_r4 产物, 复用 plot_r3 的净值与统计函数)。

沪深300, 五档 (码本合并成 K 组作公共风险因子, K = 1 即不分组只剥风格) 对照主复现 (r2) 的完整预测、只取 α 与 r4。
- 打分: 原始收益日度 RankIC; 按月调仓前 10% 相对域内等权 (全期 / 2024-01-31 信号起), 月度超额差 t;
- 残差 IC: 各档以自己的残差 ε 为尺子, 主复现打分用同一把尺子;
- 早停监控 (α 按验证 IC 早停): 早停轮分布、训练 / 验证 α 损失曲线、验证 IC 曲线与早停轮附近的波动、验证 IC 与测试 IC 的落差;
- 风险部分: 验证集收益解释度 (只用组别 / 加上风格项)。
输出 rounds/r4/report/r4b_*。在 AQH 根目录运行。
"""

from __future__ import annotations

import json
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
ARMS = {"r4b_k1": ("不分组 (只剥风格)", "#f4a582"), "r4b_k8": ("8 组", "#d6604d"), "r4b_k16": ("16 组", "#b2182b"),
        "r4b_k32": ("32 组", "#762a83"), "r4b_k64": ("64 组", "#2166ac")}
BASE = {"r2": ("主复现 完整预测", "#2e9e6b"), "r2_alpha": ("主复现 只取 α", "#7f8c8d"), "r4_hs300": ("r4 (上一版)", "#bdbdbd")}
#: 对照 "先预测、后剥离": 主复现完整预测按 r4b 同一批码本分组做组内去均值 (落单股票不打分), 不训练
NEU = {"r2neu_k8": ("主复现打分 8 组内去均值", "#a6dba0"), "r2neu_k16": ("主复现打分 16 组内去均值", "#5aae61"),
       "r2neu_k32": ("主复现打分 32 组内去均值", "#1b7837"), "r2neu_k64": ("主复现打分 64 组内去均值", "#00441b")}
SP = ("preds", "h05_l20", "style6")


def _rank_corr(df: pd.DataFrame, a: str, b: str) -> pd.Series:
    x = df[["date", a, b]].dropna()
    r = x.groupby("date")[[a, b]].rank()
    r["date"] = x["date"].to_numpy()
    return r.groupby("date")[[a, b]].apply(lambda g: g[a].corr(g[b]) if len(g) > 2 else np.nan).dropna()


def load_scores() -> dict[str, pd.DataFrame]:
    out = {k: pd.read_parquet(ROUNDS.joinpath(k, *SP) / "oos_ensemble.parquet") for k in ARMS}
    r2 = pd.read_parquet(ROUNDS.joinpath("r2", *SP) / "oos_ensemble.parquet", columns=["date", "symbol", "pred", "ret"])
    al = pd.read_parquet(ROUNDS.joinpath("r2", *SP) / "oos_decomp_ensemble.parquet", columns=["date", "symbol", "alpha", "ret"])
    out["r2"], out["r2_alpha"] = r2, al.rename(columns={"alpha": "pred"})
    out["r4_hs300"] = pd.read_parquet(ROUNDS.joinpath("r4_hs300", *SP) / "oos_ensemble.parquet", columns=["date", "symbol", "pred", "ret"])
    for k in NEU:
        out[k] = pd.read_parquet(ROUNDS.joinpath(f"r4b_k{k.split('_k')[1]}", *SP) / "oos_r2neu.parquet")
    return out


def train_diag(rnd: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """逐 (模型年, 种子) 的早停监控; 另返回按轮次平均的曲线 (验证 IC / 训练与验证 α 损失)。"""
    rows, curves = [], []
    for yd in sorted(ROUNDS.joinpath(rnd, "logs", "h05_l20", "style6").glob("Y20*")):
        for s in range(5):
            h = [json.loads(x) for x in (yd / f"stage2_s{s}.jsonl").read_text().splitlines()]
            d = [json.loads(x) for x in (yd / f"stage2_s{s}_diag.jsonl").read_text().splitlines()]
            assert len(h) == len(d), (yd, s, len(h), len(d))
            be = h[-1]["best_epoch"]
            ic = np.array([x["val_alpha_rank_ic"] for x in d])
            sj = json.loads((ROUNDS.joinpath(rnd, *SP) / yd.name / f"s{s}.json").read_text())
            near = ic[max(be - 6, 0): be + 5]
            rows.append({"年": int(yd.name[1:]), "种子": s, "轮数": len(h), "早停轮": be, "验证 IC (早停轮)": ic[be - 1],
                         "早停轮前后 5 轮验证 IC 标准差": near.std(), "验证 IC 末轮": ic[-1],
                         "测试 IC (单种子)": sj["rank_ic"], "验证减测试": ic[be - 1] - sj["rank_ic"],
                         "训练 α 损失 (早停轮)": h[be - 1]["train"][2], "验证 α 损失 (早停轮)": d[be - 1]["val_l_alpha"],
                         "验证 α 损失最低所在轮": int(np.argmin([x["val_l_alpha"] for x in d])) + 1,
                         "验证解释度 (组别+风格)": 1 - d[be - 1]["val_one_minus_r2"],
                         "验证解释度 (只用组别)": 1 - d[be - 1]["val_one_minus_r2_groups_only"],
                         "训练解释度 (早停轮)": 1 - h[be - 1]["train"][1]})
            for e, (hh, dd) in enumerate(zip(h, d), 1):
                curves.append({"epoch": e, "val_ic": dd["val_alpha_rank_ic"], "val_la": dd["val_l_alpha"], "train_la": hh["train"][2],
                               "val_r2": 1 - dd["val_one_minus_r2"], "train_r2": 1 - hh["train"][1]})
    cv = pd.DataFrame(curves).groupby("epoch").agg(["mean", "size"])
    return pd.DataFrame(rows), cv


def bt(src: str, suf: str) -> dict | None:
    d = DOM / f"{src}{suf}" / "hs300" / "g10"
    if not (d / "summary.parquet").exists():
        print(f"缺回测 {d}")
        return None
    p = P3.pack(d)
    dr = p["_rel"].pct_change().dropna()
    p["ir"] = P3._ann(p["_rel"]) / (dr.std() * np.sqrt(252))
    return p


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    S = load_scores()
    names = {**ARMS, **NEU, **BASE}
    n_ref = S["r2"].dropna(subset=["pred"]).groupby("date").size()
    rows, B, IC, t_rows = [], {}, {}, []
    for k, (lab, _) in names.items():
        df = S[k]
        ic = IC[k] = _rank_corr(df, "pred", "ret")
        row = {"打分": lab, "原始 RankIC": ic.mean(), "ICIR": ic.mean() / ic.std(), "IC 胜率": (ic > 0).mean(),
               "IC 2024 起": ic.loc["2024":].mean(),
               "打分覆盖率": (df.dropna(subset=["pred"]).groupby("date").size() / n_ref).mean()}
        for w, suf in (("全期", ""), ("2024 起", f"_from{P3.COLD_FROM}")):
            p = B[(k, w)] = bt(k, suf)
            if p:
                row.update({f"前10% 年化超额 {w}": p["rel"], f"相对回撤 {w}": p["rel_mdd"], f"信息比率 {w}": p["ir"],
                            f"十组单调性 {w}": p["mono"], f"月度 RankIC {w}": p["rank_ic"]})
        rows.append(row)
    for k in names:
        if k == "r2":
            continue
        for w in ("全期", "2024 起"):
            if B.get((k, w)) and B.get(("r2", w)):
                t = P3._diff_t(B[(k, w)]["_rel"], B[("r2", w)]["_rel"])
                t_rows.append({"打分": names[k][0], "窗口": w, "减主复现完整预测 (年化)": t["月均差"] * 12, "t": t["t"],
                               "占优月份": t["占优月份"], "月数": t["月数"]})
    # 残差 IC: 各档自己的 ε 为尺子
    res_rows = []
    for k in ARMS:
        df = S[k].merge(S["r2"][["date", "symbol", "pred"]].rename(columns={"pred": "y"}), on=["date", "symbol"], how="left")
        df = df.merge(S["r2_alpha"][["date", "symbol", "pred"]].rename(columns={"pred": "a"}), on=["date", "symbol"], how="left")
        nk = f"r2neu_k{k.split('_k')[1]}"
        if nk in S:
            df = df.merge(S[nk][["date", "symbol", "pred"]].rename(columns={"pred": "n"}), on=["date", "symbol"], how="left")
        else:
            df["n"] = np.nan
        e = {c: _rank_corr(df, c, "eps") for c in ("pred", "y", "a", *(("n",) if nk in S else ()))}
        res_rows.append({"尺子": ARMS[k][0], "本档 α 的残差 IC": e["pred"].mean(), "主复现完整预测的残差 IC": e["y"].mean(),
                         "主复现只取 α 的残差 IC": e["a"].mean(),
                         "主复现打分组内去均值的残差 IC": e["n"].mean() if nk in S else np.nan,
                         "本档 α 与主复现完整预测秩相关": _rank_corr(df, "pred", "y").mean(),
                         "本档 α 与主复现打分组内去均值秩相关": _rank_corr(df, "pred", "n").mean() if nk in S else np.nan,
                         "测试期残差占比 (1 − 解释度)": (df["eps"] ** 2).groupby(df["date"]).mean().mean()})
    D, CV, d_rows = {}, {}, []
    for k in ARMS:
        D[k], CV[k] = train_diag(k)
        d_rows.append({"档": ARMS[k][0], **D[k].drop(columns=["年", "种子"]).mean().to_dict(),
                       "早停轮 = 最后可能轮 (70) 的比例": (D[k]["早停轮"] >= 70).mean(),
                       "早停轮 ≤ 3 的比例": (D[k]["早停轮"] <= 3).mean()})
    tabs = {"r4b_summary": pd.DataFrame(rows), "r4b_diff_t": pd.DataFrame(t_rows), "r4b_resid_ic": pd.DataFrame(res_rows),
            "r4b_train_diag": pd.DataFrame(d_rows),
            "r4b_train_diag_by_year": pd.concat({ARMS[k][0]: D[k].groupby("年").mean(numeric_only=True).drop(columns="种子")
                                                 for k in ARMS}, names=["档"]).reset_index()}
    for k, v in tabs.items():
        v.to_csv(OUT / f"{k}.csv", index=False, encoding="utf-8")

    fig, axes = plt.subplots(2, 4, figsize=(34, 11))
    def _nav(ax, keys, w, title):
        for k in keys:
            p = B.get((k, w))
            if p:
                lab, c = names[k]
                ax.plot(p["_rel"].index, p["_rel"], color=c, lw=2.2 if k == "r2" else 1.5, ls="--" if k == "r4_hs300" else "-",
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

    _nav(axes[0, 0], [*ARMS, "r2", "r4_hs300"], "全期", "r4b 各档 (端到端训练的特质 α) · 全期: 前 10% ÷ 沪深300 域内等权 (按月调仓, 已扣费)")
    _nav(axes[0, 1], [*NEU, "r2", "r2_alpha"], "全期", "先预测、后剥离 (主复现打分组内去均值) · 全期: 前 10% ÷ 域内等权")
    _nav(axes[0, 2], ["r4b_k1", "r4b_k16", "r2neu_k16", "r2neu_k64", "r2", "r2_alpha"], "2024 起", "2024-01-31 信号起: 前 10% ÷ 域内等权")
    ax = axes[0, 3]
    ks = [k for k in ARMS if k != "r4b_k1"]
    x = np.arange(len(ks))
    a_ic = [IC[k].mean() for k in ks]
    n_ic = [IC[f"r2neu_k{k.split('_k')[1]}"].mean() for k in ks]
    ax.bar(x - 0.2, a_ic, width=0.4, color="#b2182b", label="r4b 端到端训练的 α")
    ax.bar(x + 0.2, n_ic, width=0.4, color="#1b7837", label="主复现打分组内去均值 (不训练)")
    for xi, u, v in zip(x, a_ic, n_ic):
        ax.text(xi - 0.2, u + 0.001, f"{u:.3f}", ha="center", fontsize=8.5)
        ax.text(xi + 0.2, v + 0.001, f"{v:.3f}", ha="center", fontsize=8.5)
    ax.axhline(IC["r2"].mean(), color=BASE["r2"][1], lw=1.5, ls="--", label=f"主复现完整预测 {IC['r2'].mean():.3f}")
    ax.axhline(IC["r4b_k1"].mean(), color=ARMS["r4b_k1"][1], lw=1.5, ls="--", label=f"r4b 不分组 {IC['r4b_k1'].mean():.3f}")
    ax.set_xticks(x)
    ax.set_xticklabels([ARMS[k][0] for k in ks], fontsize=9)
    ax.set_title("日度 RankIC (对未来 5 日收益): 同一批码本分组下两种做法", fontsize=10.5)
    ax.legend(fontsize=8.5, loc="lower left")
    ax.grid(alpha=0.3, axis="y")
    x = np.arange(len(ARMS))

    ax = axes[1, 0]
    for k, (lab, c) in ARMS.items():
        cv = CV[k]
        keep = cv[("val_ic", "size")] >= 0.3 * cv[("val_ic", "size")].iloc[0]       # 仍在训练的 (年, 种子) 不足三成的轮次不画
        ax.plot(cv.index[keep], cv[("val_ic", "mean")][keep], color=c, lw=1.7,
                label=f"{lab}: 平均第 {D[k]['早停轮'].mean():.0f} 轮早停, 该轮验证 IC {D[k]['验证 IC (早停轮)'].mean():.3f}")
        ax.axvline(D[k]["早停轮"].mean(), color=c, lw=0.8, ls=":")
    ax.set_title("验证集 α 的 RankIC 随训练轮次 (各模型年 × 种子平均; 竖线 = 平均早停轮)", fontsize=10.5)
    ax.set_xlabel("轮次")
    ax.legend(fontsize=8.5, loc="lower right")
    ax.grid(alpha=0.3)
    ax = axes[1, 1]
    for k, (lab, c) in ARMS.items():
        cv = CV[k]
        keep = cv[("val_ic", "size")] >= 0.3 * cv[("val_ic", "size")].iloc[0]
        ax.plot(cv.index[keep], cv[("train_la", "mean")][keep], color=c, lw=1.6, label=f"{lab}: 训练")
        ax.plot(cv.index[keep], cv[("val_la", "mean")][keep], color=c, lw=1.6, ls="--", label=f"{lab}: 验证")
    ax.set_title("α 排序损失: 训练 (实线) 与验证 (虚线)", fontsize=10.5)
    ax.set_xlabel("轮次")
    ax.legend(fontsize=7.5, loc="upper right", ncol=2)
    ax.grid(alpha=0.3)
    ax = axes[1, 2]
    bp = ax.boxplot([D[k]["早停轮"] for k in ARMS], patch_artist=True, widths=0.6)
    for patch, (_, c) in zip(bp["boxes"], ARMS.values()):
        patch.set_facecolor(c)
        patch.set_alpha(0.6)
    ax.set_xticks(range(1, len(ARMS) + 1))
    ax.set_xticklabels([v[0] for v in ARMS.values()], fontsize=9)
    ax.set_title("早停轮分布 (55 个模型年 × 种子; 最多 70 轮, 耐心 15)", fontsize=10.5)
    ax.grid(alpha=0.3, axis="y")
    ax = axes[1, 3]
    v = [D[k]["验证 IC (早停轮)"].mean() for k in ARMS]
    t = [D[k]["测试 IC (单种子)"].mean() for k in ARMS]
    e = [IC[k].mean() for k in ARMS]
    ax.bar(x - 0.27, v, width=0.27, color="#fdae61", label="验证集 (早停轮, 单种子)")
    ax.bar(x, t, width=0.27, color="#d7191c", label="测试集 (单种子)")
    ax.bar(x + 0.27, e, width=0.27, color="#7b3294", label="测试集 (5 种子集成)")
    ax.axhline(IC["r2"].mean(), color=BASE["r2"][1], lw=1.4, ls="--", label=f"主复现完整预测 (集成) {IC['r2'].mean():.3f}")
    ax.set_xticks(x)
    ax.set_xticklabels([v[0] for v in ARMS.values()], fontsize=9)
    ax.set_title("α 的 RankIC: 验证集 vs 测试集 (落差大 = 早停挑到了验证集噪声)", fontsize=10.5)
    ax.legend(fontsize=8.5, loc="lower right")
    ax.grid(alpha=0.3, axis="y")
    fig.suptitle("r4b: 码本分组作公共风险因子 (沪深300, 2016–2026 每年冷启动, 5 种子) —— 分组档位消融与 α 早停监控; 对照主复现", y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / "r4b_vs_main.png", dpi=115, bbox_inches="tight")
    plt.close(fig)
    pd.set_option("display.width", 280)
    pd.set_option("display.max_columns", 40)
    for k, v in tabs.items():
        if k != "r4b_train_diag_by_year":
            print(f"== {k}")
            print(v.round(4).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

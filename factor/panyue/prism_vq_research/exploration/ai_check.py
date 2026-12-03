"""保留模型与 AI 因子的相关检查和增量显著性检查 (SPEC.4.28)。在 AQH 根目录运行 (PYTHONPATH=项目根)。

被检模型: 候选一 (s5:r5_n_fd2_h20eq_s01234) / 特征合成 573 (r2_libcat) / 846 有监督压缩 (r2_libtlai_sup64)。
对照: rounds/r2_lib/inputs/ai_factors/ 的 32 个 AI 因子 + 等权秩合成。

子命令:
  score   打分层: 逐日截面秩相关、月末前 10% 重合; 每个月末残差秩 IC (控制单个 AI / AI 等权合成 / 当月全部 AI) 与 Fama-MacBeth
  port    组合层: 前 10% 逐月超额的相关, 及对 AI 头部收益的时间序列回归截距 (需先跑 logs/runs/prism_aicheck/run_fac_bt.py)
  plot    出图 (读前两步的表)
产物: rounds/r5/report/aicheck_*.csv / aicheck_*.png
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_r5 as E  # noqa: E402

ROUNDS = Path(__file__).resolve().parents[1] / "rounds"
AI_DIR = ROUNDS / "r2_lib" / "inputs" / "ai_factors"
REP = ROUNDS / "r5" / "report"
BT = ROUNDS / "r5" / "bt" / "domains"
MODELS = {"候选一": "s5:r5_n_fd2_h20eq_s01234", "特征合成573": "r2_libcat", "846有监督": "r2_libtlai_sup64"}
WINDOWS = {"2018起": "2018-01-01", "2020起": "2020-01-01"}
MIN_COVER = 0.5          # 当月 AI 因子在沪深300 成分中有值比例低于此, 不进当月控制集
NW_LAG = 3


def ai_codes() -> list[str]:
    return pd.read_csv(ROUNDS / "r2_lib" / "inputs" / "ai_factor_list.csv")["code"].tolist()


def short(code: str) -> str:
    return (code.replace("INTERNAL_AI_", "内部_").replace("REMOTE_HY_", "华源_").replace("REMOTE_GF_", "广发_")
            .replace("_PUBLIC", "").replace("_DAILYQUOTE", "").replace("RNNCOMBZZ500ZZ1000", "RNN组合500/1000")
            .replace("RNNCOMBHS300SZ50", "RNN组合300/50"))


def nw_t(x: pd.Series, lag: int = NW_LAG) -> tuple[float, float, float, int]:
    """均值、Newey-West t、双边 p、样本数。"""
    x = pd.Series(x).dropna().to_numpy(float)
    n = len(x)
    if n < 6:
        return np.nan, np.nan, np.nan, n
    m = x.mean()
    e = x - m
    v = e @ e / n
    for k in range(1, lag + 1):
        v += 2 * (1 - k / (lag + 1)) * (e[k:] @ e[:-k]) / n
    t = m / np.sqrt(v / n)
    return m, t, 2 * stats.t.sf(abs(t), n - 1), n


def wide(name: str) -> pd.DataFrame:
    s = E.score(name)
    return s.pivot(index="date", columns="symbol", values="pred").sort_index()


def load_all():
    lab = E.label_frame()
    members = lab.assign(one=1).pivot(index="date", columns="symbol", values="one").notna()
    y20 = lab.pivot(index="date", columns="symbol", values="ret_20d")
    mods = {k: wide(v).reindex(index=members.index, columns=members.columns).where(members) for k, v in MODELS.items()}
    ais = {c: pd.read_parquet(AI_DIR / f"{c}.parquet").reindex(index=members.index, columns=members.columns).where(members)
           for c in ai_codes()}
    return members, y20, mods, ais


def pct_rank(w: pd.DataFrame) -> pd.DataFrame:
    return w.rank(axis=1, pct=True)


def daily_spearman(a: pd.DataFrame, b: pd.DataFrame) -> pd.Series:
    m = a.notna() & b.notna()
    ra, rb = a.where(m).rank(axis=1), b.where(m).rank(axis=1)
    ra, rb = ra.sub(ra.mean(1), axis=0), rb.sub(rb.mean(1), axis=0)
    c = (ra * rb).sum(1) / np.sqrt((ra ** 2).sum(1) * (rb ** 2).sum(1))
    return c[m.sum(1) >= 30]


def month_ends(idx: pd.DatetimeIndex) -> pd.DatetimeIndex:
    s = pd.Series(idx, index=idx)
    return pd.DatetimeIndex(s.groupby([idx.year, idx.month]).max().values)


def _resid(y: np.ndarray, X: np.ndarray) -> np.ndarray:
    X1 = np.column_stack([np.ones(len(y)), X])
    b, *_ = np.linalg.lstsq(X1, y, rcond=None)
    return y - X1 @ b


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a - a.mean(), b - b.mean()
    d = np.sqrt((a @ a) * (b @ b))
    return float(a @ b / d) if d > 0 else np.nan


def cmd_score(a) -> int:
    members, y20, mods, ais = load_all()
    codes = list(ais)
    ai_rank = {c: pct_rank(w) for c, w in ais.items()}
    cnt = sum(r.notna().astype(int) for r in ai_rank.values())
    ew = (sum(r.fillna(0) for r in ai_rank.values()) / cnt.replace(0, np.nan)).where(cnt >= 1)
    ais_ew = {**ais, "AI等权合成": ew}

    # ① 逐日截面秩相关
    rows = []
    for mk, mw in mods.items():
        for c, aw in ais_ew.items():
            sc = daily_spearman(mw, aw)
            for wn, ws in WINDOWS.items():
                x = sc[sc.index >= ws]
                rows.append({"模型": mk, "AI因子": c, "窗口": wn, "秩相关均值": x.mean(), "天数": len(x)})
    corr = pd.DataFrame(rows)
    yearly = []
    for mk, mw in mods.items():
        for c in ("AI等权合成", "REMOTE_HY_SCORES_V3", "INTERNAL_AI_RNNCOMBHS300SZ50_PUBLIC", "REMOTE_GF_AGRU_DAILYQUOTE"):
            sc = daily_spearman(mw, ais_ew[c])
            for y, v in sc.groupby(sc.index.year).mean().items():
                yearly.append({"模型": mk, "AI因子": c, "年": y, "秩相关": v})
    pd.DataFrame(yearly).to_csv(REP / "aicheck_corr_yearly.csv", index=False)
    # 模型两两
    pair = [{"A": x, "B": y, "窗口": wn, "秩相关均值": daily_spearman(mods[x], mods[y]).loc[ws:].mean()}
            for i, x in enumerate(mods) for y in list(mods)[i + 1:] for wn, ws in WINDOWS.items()]
    pd.DataFrame(pair).to_csv(REP / "aicheck_corr_models.csv", index=False)

    # ② 月末: 前 10% 重合、残差 IC、Fama-MacBeth
    mes = [d for d in month_ends(members.index) if d >= pd.Timestamp("2018-01-01")]
    yr = pct_rank(y20)
    recs, single = [], []
    for d in mes:
        y = yr.loc[d]
        for mk, mw in mods.items():
            m = mw.loc[d]
            ok = m.notna() & y.notna()
            if ok.sum() < 100:
                continue
            idx = ok[ok].index
            mv = m[idx].rank(pct=True).to_numpy() - 0.5
            yv = y[idx].rank(pct=True).to_numpy() - 0.5
            # 当月可用 AI 控制集 (缺失按中位 0)
            Xs, used = [], []
            for c in codes:
                v = ais[c].loc[d, idx]
                if v.notna().mean() >= MIN_COVER:
                    Xs.append((v.rank(pct=True) - 0.5).fillna(0).to_numpy())
                    used.append(c)
            rec = {"date": d, "模型": mk, "n": len(idx), "可用AI数": len(used), "IC": _corr(mv, yv)}
            k = max(1, int(round(len(idx) * 0.1)))
            top_m = set(m[idx].nlargest(k).index)
            if used:
                X = np.column_stack(Xs)
                e_v = ew.loc[d, idx]
                ev = (e_v.rank(pct=True) - 0.5).fillna(0).to_numpy()
                rec["残差IC_AI等权"] = _corr(_resid(mv, ev[:, None]), yv)
                rec["残差IC_全部AI"] = _corr(_resid(mv, X), yv)
                rec["AI等权IC"] = _corr(ev, yv)
                # Fama-MacBeth: y 对 [模型, AI...] 回归, 系数为 1 个标准差秩变动对应的收益秩变动
                def fm(Z):
                    Z1 = np.column_stack([np.ones(len(yv)), mv / mv.std(), Z / np.where(Z.std(0) > 0, Z.std(0), 1)])
                    b, *_ = np.linalg.lstsq(Z1, yv, rcond=None)
                    return b[1]
                rec["FM系数_仅模型"] = fm(np.empty((len(yv), 0)))
                rec["FM系数_含AI等权"] = fm(ev[:, None])
                rec["FM系数_含全部AI"] = fm(X)
                top_e = set(e_v.nlargest(k).index)
                rec["前10%重合_AI等权"] = len(top_m & top_e) / k
                for c, xv in zip(used, Xs):
                    single.append({"date": d, "模型": mk, "AI因子": c, "残差IC": _corr(_resid(mv, xv[:, None]), yv),
                                   "AI_IC": _corr(xv, yv),
                                   "前10%重合": len(top_m & set(ais[c].loc[d, idx].nlargest(k).index)) / k})
            recs.append(rec)
    me_df = pd.DataFrame(recs)
    me_df.to_csv(REP / "aicheck_monthly.csv", index=False)
    sg = pd.DataFrame(single)

    # 汇总: 打分层显著性
    out = []
    for mk in mods:
        for wn, ws in WINDOWS.items():
            x = me_df[(me_df["模型"] == mk) & (me_df["date"] >= ws)]
            for col in ("IC", "残差IC_AI等权", "残差IC_全部AI", "FM系数_仅模型", "FM系数_含AI等权", "FM系数_含全部AI", "AI等权IC"):
                m_, t_, p_, n_ = nw_t(x[col])
                out.append({"模型": mk, "窗口": wn, "统计量": col, "均值": m_, "t": t_, "p": p_, "月数": n_})
            out.append({"模型": mk, "窗口": wn, "统计量": "前10%重合_AI等权", "均值": x["前10%重合_AI等权"].mean(), "月数": len(x)})
    sig = pd.DataFrame(out)
    sig.to_csv(REP / "aicheck_score_sig.csv", index=False)

    # 单个 AI 因子逐个控制
    srows = []
    for (mk, c), g in sg.groupby(["模型", "AI因子"]):
        for wn, ws in WINDOWS.items():
            x = g[g["date"] >= ws]
            m_, t_, p_, n_ = nw_t(x["残差IC"])
            am, at, ap, _ = nw_t(x["AI_IC"])
            srows.append({"模型": mk, "AI因子": c, "窗口": wn, "残差IC": m_, "残差IC_t": t_, "残差IC_p": p_, "月数": n_,
                          "AI因子IC": am, "AI因子IC_t": at, "前10%重合": x["前10%重合"].mean()})
    single_t = pd.DataFrame(srows).merge(corr.rename(columns={"秩相关均值": "打分秩相关"})[["模型", "AI因子", "窗口", "打分秩相关"]],
                                         on=["模型", "AI因子", "窗口"], how="left")
    single_t.to_csv(REP / "aicheck_single.csv", index=False)
    corr.to_csv(REP / "aicheck_corr.csv", index=False)

    pd.set_option("display.width", 220)
    print(sig[sig["窗口"] == "2020起"].pivot_table(index="统计量", columns="模型", values=["均值", "t"]).round(3))
    print(sig[sig["窗口"] == "2018起"].pivot_table(index="统计量", columns="模型", values=["均值", "t"]).round(3))
    w = single_t[single_t["窗口"] == "2020起"]
    for mk in mods:
        x = w[w["模型"] == mk].sort_values("打分秩相关", ascending=False)
        print(f"\n{mk} (2020 起) 与各 AI 因子: 打分秩相关 / 前10%重合 / 控制后残差 IC (t)")
        print(x[["AI因子", "打分秩相关", "前10%重合", "残差IC", "残差IC_t", "AI因子IC"]].head(8).round(3).to_string(index=False))
        print(f"  最弱残差 IC: {x['残差IC'].min():.3f} (t {x.loc[x['残差IC'].idxmin(), '残差IC_t']:.2f}, {x.loc[x['残差IC'].idxmin(), 'AI因子']})")
    c2 = corr[(corr["窗口"] == "2020起") & (corr["AI因子"] == "AI等权合成")]
    print("\n与 AI 等权合成的打分秩相关 (2020 起):", c2[["模型", "秩相关均值"]].round(3).to_string(index=False))
    return 0


# ---------------------------------------------------------------- 组合层
SRC = {"候选一": "s5_r5_n_fd2_h20eq_s01234", "特征合成573": "r2_libcat", "846有监督": "r2_libtlai_sup64"}


def head_monthly(src: str) -> pd.Series | None:
    f = BT / f"{src}_from20180101" / "hs300" / "g10" / "long_nav.parquet"
    if not f.exists():
        return None
    nav = pd.read_parquet(f)["group_top_relative_nav"].dropna()
    moved = nav[(nav - 1).abs() > 1e-12]
    if moved.empty:
        return None
    first = moved.index[0]
    m = nav.resample("ME").last()
    r = m.pct_change()
    return r[r.index > first + pd.offsets.MonthEnd(0)].dropna()


def ts_reg(y: pd.Series, X: pd.DataFrame) -> dict:
    import statsmodels.api as sm
    d = pd.concat([y.rename("y"), X], axis=1).dropna()
    if len(d) < 24:
        return {"月数": len(d)}
    res = sm.OLS(d["y"], sm.add_constant(d.drop(columns="y"))).fit(cov_type="HAC", cov_kwds={"maxlags": NW_LAG})
    beta = ";".join(f"{k}={v:.2f}" for k, v in res.params.drop("const").items())
    return {"年化截距": res.params["const"] * 12, "截距t": res.tvalues["const"], "截距p": res.pvalues["const"],
            "R2": res.rsquared, "β": beta, "月数": len(d), "原始年化": d["y"].mean() * 12,
            "原始t": nw_t(d["y"])[1]}


def cmd_port(a) -> int:
    heads = {k: head_monthly(v) for k, v in SRC.items()}
    ai = {**{c: head_monthly(f"fac_{c}") for c in ai_codes()}, "AI_EW": head_monthly("s5_aicheck_ai_ew")}
    miss = [c for c, v in ai.items() if v is None]
    if miss:
        print("缺 AI 因子回测:", miss)
    ai = {c: v for c, v in ai.items() if v is not None}
    A = pd.DataFrame(ai)
    rows, single = [], []
    for wn, ws in WINDOWS.items():
        Aw = A[A.index >= ws]
        full = Aw.drop(columns="AI_EW", errors="ignore").dropna(axis=1, thresh=int(len(Aw) * 0.9)).dropna()
        pcs = None
        if full.shape[1] >= 3:
            z = (full - full.mean()) / full.std()
            u, s_, vt = np.linalg.svd(z.to_numpy(), full_matrices=False)
            # 主成分组合收益: 载荷作用在原始 (不去均值) 头部收益上, 保留各 AI 头部的平均超额, 截距才是 "扣掉 AI 头部收益后" 的剩余
            w = vt[:3].T / full.std().to_numpy()[:, None]
            w = w * np.sign(w.sum(0))
            pcs = pd.DataFrame(full.to_numpy() @ w, index=full.index, columns=["PC1", "PC2", "PC3"])
            ev = s_ ** 2 / (s_ ** 2).sum()
            print(f"{wn}: AI 头部收益前三主成分解释 {ev[0]:.0%} / {ev[1]:.0%} / {ev[2]:.0%} ({full.shape[1]} 个因子, {len(full)} 个月)")
        for mk, h in heads.items():
            y = h[h.index >= ws]
            base = {"模型": mk, "窗口": wn}
            rows.append({**base, "控制": "无", **ts_reg(y, pd.DataFrame(index=y.index))})
            if "AI_EW" in A:
                rows.append({**base, "控制": "AI等权合成头部", "相关": y.corr(Aw["AI_EW"]), **ts_reg(y, Aw[["AI_EW"]])})
            if pcs is not None:
                rows.append({**base, "控制": "AI头部前3主成分", **ts_reg(y, pcs)})
            for c in ai:
                if c == "AI_EW":
                    continue
                r = ts_reg(y, Aw[[c]])
                single.append({**base, "AI因子": c, "头部收益相关": y.corr(Aw[c]), **r})
    port = pd.DataFrame(rows)
    sg = pd.DataFrame(single)
    port.to_csv(REP / "aicheck_port_sig.csv", index=False)
    sg.to_csv(REP / "aicheck_port_single.csv", index=False)
    pd.set_option("display.width", 220)
    print(port.round(3).to_string(index=False))
    for wn in WINDOWS:
        w = sg[sg["窗口"] == wn]
        print(f"\n{wn}: 单个 AI 因子逐个控制 —— 头部收益相关最高 3 个 / 截距 t 最低")
        for mk in heads:
            x = w[w["模型"] == mk].sort_values("头部收益相关", ascending=False)
            lo = x.loc[x["截距t"].idxmin()]
            print(f"  {mk}: " + "; ".join(f"{short(r['AI因子'])} {r['头部收益相关']:.2f}" for _, r in x.head(3).iterrows())
                  + f" | 最低截距 t {lo['截距t']:.2f} ({short(lo['AI因子'])}, 年化 {lo['年化截距']*100:.1f}%, p {lo['截距p']:.3f})")
    return 0


# ---------------------------------------------------------------- 出图
def cmd_plot(a) -> int:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
    plt.rcParams["axes.unicode_minus"] = False
    corr = pd.read_csv(REP / "aicheck_corr.csv")
    port_s = pd.read_csv(REP / "aicheck_port_single.csv")
    sig = pd.read_csv(REP / "aicheck_score_sig.csv")
    port = pd.read_csv(REP / "aicheck_port_sig.csv")
    yearly = pd.read_csv(REP / "aicheck_corr_yearly.csv")
    mods = list(MODELS)
    colors = {"候选一": "#2a6fdb", "特征合成573": "#e07b39", "846有监督": "#3aa76d"}

    fig = plt.figure(figsize=(17, 16))
    gs = fig.add_gridspec(3, 2, height_ratios=[1.1, 1, 1], hspace=0.55, wspace=0.18, top=0.95)

    # (1) 打分秩相关热图 + 头部收益相关
    ax = fig.add_subplot(gs[0, :])
    c = corr[corr["窗口"] == "2020起"].pivot(index="模型", columns="AI因子", values="秩相关均值").reindex(mods)
    order = c.mean().sort_values(ascending=False).index
    c = c[order]
    p = port_s[port_s["窗口"] == "2020起"].pivot(index="模型", columns="AI因子", values="头部收益相关").reindex(mods)
    p = p.reindex(columns=order)
    for m in mods:   # AI 等权合成的头部收益相关取自组合层汇总表
        r = port[(port["窗口"] == "2020起") & (port["模型"] == m) & (port["控制"] == "AI等权合成头部")]
        p.loc[m, "AI等权合成"] = r["相关"].iloc[0] if len(r) else np.nan
    M = np.vstack([c.to_numpy(), p.to_numpy()])
    im = ax.imshow(M, cmap="RdBu_r", vmin=-0.8, vmax=0.8, aspect="auto")
    ax.set_yticks(range(6), [f"{m} · 打分秩相关" for m in mods] + [f"{m} · 头部收益相关" for m in mods], fontsize=9)
    ax.set_xticks(range(len(order)), [short(x) if x != "AI等权合成" else "AI等权合成" for x in order], rotation=70, fontsize=8)
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            if np.isfinite(M[i, j]):
                ax.text(j, i, f"{M[i, j]:.2f}", ha="center", va="center", fontsize=6.5, color="white" if abs(M[i, j]) > 0.5 else "black")
    ax.axhline(2.5, color="k", lw=1)
    ax.set_title("与 32 个 AI 因子的相关 (2020 年起; 上: 逐日打分截面秩相关均值, 下: 前 10% 逐月相对超额收益相关; 按打分相关从高到低排)", fontsize=11)
    fig.colorbar(im, ax=ax, fraction=0.015, pad=0.01)

    # (2) 与 AI 等权合成的逐年打分秩相关
    ax = fig.add_subplot(gs[1, 0])
    y = yearly[yearly["AI因子"] == "AI等权合成"]
    for m in mods:
        x = y[y["模型"] == m]
        ax.plot(x["年"], x["秩相关"], marker="o", color=colors[m], label=m)
    ax.set_title("与 AI 等权合成的打分秩相关, 逐年", fontsize=11)
    ax.axvline(2019.5, color="grey", ls=":", lw=1)
    ax.text(2019.6, ax.get_ylim()[0] + 0.02, "2020 起 32 个 AI 因子齐全", fontsize=8, color="grey")
    ax.legend(fontsize=9)
    ax.grid(alpha=0.3)

    # (3) 残差 IC 柱状 (2020 起)
    ax = fig.add_subplot(gs[1, 1])
    cols = [("IC", "原始 20 日秩 IC"), ("残差IC_AI等权", "控制 AI 等权合成后"), ("残差IC_全部AI", "控制全部 AI 因子后")]
    s20 = sig[sig["窗口"] == "2020起"]
    w = 0.26
    for i, (col, lab) in enumerate(cols):
        for j, m in enumerate(mods):
            r = s20[(s20["模型"] == m) & (s20["统计量"] == col)].iloc[0]
            b = ax.bar(j + (i - 1) * w, r["均值"], w, color=colors[m], alpha=[1, 0.65, 0.35][i], edgecolor="k", lw=0.5,
                       label=lab if j == 0 else None)
            ax.text(j + (i - 1) * w, r["均值"] + 0.002, f"t={r['t']:.1f}", ha="center", fontsize=7.5)
    ae = s20[(s20["统计量"] == "AI等权IC")]["均值"].iloc[0]
    ax.axhline(ae, color="purple", ls="--", lw=1)
    ax.text(1.0, ae - 0.008, f"AI 等权合成本身 {ae:.3f}", color="purple", fontsize=8, ha="center")
    ax.set_ylim(0, ae * 1.12)
    ax.set_xticks(range(3), mods)
    ax.set_title("月末 20 日秩 IC: 原始 vs 控制 AI 因子后的残差 (2020 起, 柱上为 t 值)", fontsize=11)
    ax.legend(fontsize=8, loc="upper left")
    ax.grid(alpha=0.3, axis="y")

    # (4) 时序: 头部相对超额 vs 对冲掉 AI 等权合成头部后的剩余
    import statsmodels.api as sm
    heads = {k: head_monthly(v) for k, v in SRC.items()}
    aiew = head_monthly("s5_aicheck_ai_ew")
    for k, (wn, ws) in enumerate(WINDOWS.items()):
        ax = fig.add_subplot(gs[2, k])
        for m in mods:
            yv = heads[m][heads[m].index >= ws]
            d = pd.concat([yv.rename("y"), aiew.rename("x")], axis=1).dropna()
            b = sm.OLS(d["y"], sm.add_constant(d["x"])).fit().params["x"]
            ax.plot((1 + d["y"]).cumprod(), color=colors[m], lw=1.8, label=f"{m} 头部相对超额")
            ax.plot((1 + d["y"] - b * d["x"]).cumprod(), color=colors[m], lw=1.2, ls="--", label=f"{m} 扣除 AI 等权部分 (β={b:.2f})")
        d = aiew[aiew.index >= ws]
        ax.plot((1 + d).cumprod(), color="purple", lw=1.2, alpha=0.7, label="AI 等权合成头部相对超额")
        ax.axhline(1, color="grey", lw=0.8)
        ax.set_title(f"前 10% 相对域内等权累计超额, {wn} (实线 原始 / 虚线 扣除 AI 等权合成可解释部分)", fontsize=10)
        ax.legend(fontsize=7, ncol=2)
        ax.grid(alpha=0.3)
    fig.suptitle("保留模型 × AI 因子: 相关与增量 (沪深300, 月末出信号次月首日收盘调仓, 已扣费)", fontsize=13, y=0.985)
    out = REP / "aicheck_overview.png"
    fig.savefig(out, dpi=130, bbox_inches="tight")
    print(out)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    sp = p.add_subparsers(dest="cmd", required=True)
    sp.add_parser("score")
    sp.add_parser("port")
    sp.add_parser("plot")
    a = p.parse_args(argv)
    return {"score": cmd_score, "port": cmd_port, "plot": cmd_plot}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())

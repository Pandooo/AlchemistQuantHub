"""r11 (SPEC.4.20): 因子滚动风格标签 —— 每月只用已走完的持有期 (第 t−61 至 t−2 期) 给每个标准因子打风格标签, 并做四项样本外验证。
输入: rounds/r3/results/factor_monthly.parquet (因子月度秩相关与多头超额); 风格子项目 rounds/r13/results 的五条风格指数日收益。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[1] / "rounds"
SIM = Path(__file__).resolve().parents[2] / "style_index_monitor"
OUT = BASE / "r11" / "results"
OUT.mkdir(parents=True, exist_ok=True)
STY = ["lvd", "micro", "valq", "growth", "nation"]
CN = {"lvd": "低波红利", "micro": "高波低流", "valq": "价值", "growth": "成长", "nation": "国家", "residual": "残差型"}
COL = {"lvd": "#2a78d6", "micro": "#eb6834", "valq": "#1baf7a", "growth": "#eda100", "nation": "#8a5cd6", "residual": "#c9cdd2"}
RESID_R2, MIN_VALID, T0 = 0.2, 0.8, 61

fm = pd.read_parquet(BASE / "r3" / "results" / "factor_monthly.parquet")
sig = pd.DatetimeIndex(sorted(fm["date"].unique())); T = len(sig)
IC, TOP, BOT = (fm.pivot(index="date", columns="code", values=c).reindex(sig) for c in ("ic", "top_ex", "bot_ex"))
codes = IC.columns; F = len(codes)
ICv, TOPv, BOTv = IC.values, TOP.values, BOT.values
sd = pd.read_csv(SIM / "rounds" / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
days = sd.index
bounds = [days[days > d][0] for d in sig] + [days[-1]]
hold = pd.DataFrame([(1 + sd.loc[(sd.index > bounds[k]) & (sd.index <= bounds[k + 1])]).prod() - 1 for k in range(T)], index=sig)
SX = hold[STY].sub(hold["bench"], axis=0).values                                  # 第 k 期五个风格的持有期超额


def fit_window(lo, hi):
    """用第 lo..hi 期 (含) 打标。返回 方向 / 系数 / 标准化系数 / 解释比例 / 主导风格序号 (−1 = 残差型) / 方向符号 / 是否有效。"""
    n = hi - lo + 1
    icw = ICv[lo:hi + 1]
    cnt = (~np.isnan(icw)).sum(axis=0)
    direction = np.where(np.nanmean(np.where(cnt > 0, icw, 0.0) if False else icw, axis=0) >= 0, 1.0, -1.0)
    Y = np.where(direction > 0, TOPv[lo:hi + 1], BOTv[lo:hi + 1])
    valid = (~np.isnan(Y)).sum(axis=0) >= int(n * MIN_VALID)
    Xw = SX[lo:hi + 1]
    B, SBm, R2 = np.full((F, 5), np.nan), np.full((F, 5), np.nan), np.full(F, np.nan)
    full = valid & ~np.isnan(Y).any(axis=0)
    X1 = np.hstack([np.ones((n, 1)), Xw])
    if full.any():
        b, *_ = np.linalg.lstsq(X1, Y[:, full], rcond=None)
        res = Y[:, full] - X1 @ b
        B[full] = b[1:].T; R2[full] = 1 - res.var(axis=0) / Y[:, full].var(axis=0)
        SBm[full] = (b[1:] * Xw.std(axis=0)[:, None] / Y[:, full].std(axis=0)[None, :]).T
    for j in np.flatnonzero(valid & ~full):
        ok = ~np.isnan(Y[:, j]); y = Y[ok, j]; Xj = X1[ok]
        b, *_ = np.linalg.lstsq(Xj, y, rcond=None); res = y - Xj @ b
        B[j] = b[1:]; R2[j] = 1 - res.var() / y.var(); SBm[j] = b[1:] * Xw[ok].std(axis=0) / y.std()
    dom = np.where(valid, np.nanargmax(np.abs(np.nan_to_num(SBm)), axis=1), -9)
    sgn = np.where(valid, np.sign(np.take_along_axis(np.nan_to_num(SBm), np.clip(dom, 0, 4)[:, None], axis=1)[:, 0]), 0)
    lab = np.where(valid, np.where(R2 >= RESID_R2, dom, -1), -9)
    return direction, B, SBm, R2, lab, dom, sgn, valid


def run(window):
    """window: 整数 = 滚动月数; None = 扩展窗。"""
    out = {k: [] for k in ("dir", "B", "SB", "R2", "lab", "dom", "sgn", "valid")}
    for t in range(T0, T):
        hi = t - 2; lo = 0 if window is None else hi - window + 1
        r = fit_window(lo, hi)
        for k, v in zip(out, r):
            out[k].append(v)
    return {k: np.array(v) for k, v in out.items()}


def validate(R):
    ts = np.arange(T0, T)
    Yreal = np.where(R["dir"] > 0, TOPv[ts], BOTv[ts])                           # 第 t 期按 t 月方向取的多头超额
    pred = np.einsum("tfk,tk->tf", np.nan_to_num(R["B"]), SX[ts])
    ok = R["valid"] & ~np.isnan(Yreal)
    r2_oos = float(1 - ((Yreal - pred)[ok] ** 2).sum() / (Yreal[ok] ** 2).sum())
    # 上限: 全样本静态暴露 (含未来信息)
    X1 = np.hstack([np.ones((len(ts), 1)), SX[ts]]); num = den = 0.0
    for j in range(F):
        m = ok[:, j]
        if m.sum() < 36:
            continue
        b, *_ = np.linalg.lstsq(X1[m], Yreal[m, j], rcond=None)
        num += ((Yreal[m, j] - SX[ts][m] @ b[1:]) ** 2).sum(); den += (Yreal[m, j] ** 2).sum()
    r2_static = float(1 - num / den)
    by_year = {}
    for y in sorted(set(sig[ts].year)):
        m = ok & (sig[ts].year == y)[:, None]
        by_year[int(y)] = float(1 - ((Yreal - pred)[m] ** 2).sum() / (Yreal[m] ** 2).sum())
    # V1 一致率
    lab_s = np.where(R["lab"] >= 0, R["lab"] * 2 + (R["sgn"] > 0), R["lab"])      # 带方向的标签编码; −1 残差型
    agree = {}
    for h in (1, 3, 6, 12, 24):
        a_, l_ = [], []
        for i in range(len(ts) - h):
            m = (lab_s[i] > -9) & (lab_s[i + h] > -9)
            if m.sum() < 50:
                continue
            x, z = lab_s[i][m], lab_s[i + h][m]
            a_.append((x == z).mean())
            px, pz = pd.Series(x).value_counts(normalize=True), pd.Series(z).value_counts(normalize=True)
            l_.append(sum(px.get(k, 0) * pz.get(k, 0) for k in set(px.index) | set(pz.index)))
        agree[h] = (float(np.mean(a_)), float(np.mean(l_)))
    # V3 顺风逆风
    fav_rows = []
    for j in range(F):
        m = ok[:, j] & (R["lab"][:, j] >= 0)
        if m.sum() < 30:
            continue
        sxd = SX[ts][np.arange(len(ts)), np.clip(R["lab"][:, j], 0, 4)]
        fav = (np.sign(sxd) == R["sgn"][:, j]) & m; unf = (np.sign(sxd) == -R["sgn"][:, j]) & m
        if fav.sum() < 12 or unf.sum() < 12:
            continue
        g1, g0 = Yreal[fav, j], Yreal[unf, j]
        fav_rows.append({"code": codes[j], "diff_ann": (g1.mean() - g0.mean()) * 1200, "t": (g1.mean() - g0.mean()) / np.sqrt(g1.var() / len(g1) + g0.var() / len(g0))})
    FV = pd.DataFrame(fav_rows)
    # V4 标签 × 风格强弱 配因子
    rows = []
    for i, t in enumerate(ts):
        st12 = SX[t - 13:t - 1].sum(axis=0)                                       # 已走完的最近 12 期
        o = np.argsort(st12); top2, bot2 = set(o[-2:]), set(o[:2])
        m = ok[i]
        pick = m & (((np.isin(R["lab"][i], list(top2))) & (R["sgn"][i] > 0)) | ((np.isin(R["lab"][i], list(bot2))) & (R["sgn"][i] < 0)))
        anti = m & (((np.isin(R["lab"][i], list(bot2))) & (R["sgn"][i] > 0)) | ((np.isin(R["lab"][i], list(top2))) & (R["sgn"][i] < 0)))
        rows.append({"date": sig[t], "pick": Yreal[i][pick].mean() if pick.sum() >= 5 else np.nan, "anti": Yreal[i][anti].mean() if anti.sum() >= 5 else np.nan, "all": Yreal[i][m].mean(),
                     "n_pick": int(pick.sum()), "n_anti": int(anti.sum()), "n_all": int(m.sum())})
    V4 = pd.DataFrame(rows).set_index("date")
    dser = (V4["pick"] - V4["all"]).dropna()
    tt = lambda x: float(x.mean() / x.std() * np.sqrt(len(x)))  # noqa: E731
    cnt = pd.DataFrame({CN[STY[k]] if k >= 0 else "残差型": (R["lab"] == k).sum(axis=1) for k in (0, 1, 2, 3, 4, -1)}, index=sig[ts])
    signed = {f"{CN[STY[k]]}{'+' if p else '−'}": int(((R["lab"] == k) & ((R["sgn"] > 0) == bool(p)))[-1].sum()) for k in range(5) for p in (1, 0)}
    return {"oos_r2": r2_oos, "static_r2_upper": r2_static, "oos_r2_by_year": by_year, "agree": {str(h): {"一致率": a, "纯运气": l, "倍数": a / l} for h, (a, l) in agree.items()},
            "fav": {"n": int(len(FV)), "share_positive": float((FV["diff_ann"] > 0).mean()), "share_t_ge_2": float((FV["t"] >= 2).mean()), "median_diff_ann": float(FV["diff_ann"].median())},
            "v4": {"pick_ann": float(V4["pick"].mean() * 1200), "all_ann": float(V4["all"].mean() * 1200), "anti_ann": float(V4["anti"].mean() * 1200), "diff_ann": float(dser.mean() * 1200), "diff_t": tt(dser),
                   "diff_h1": float(dser.loc[:"2019"].mean() * 1200), "diff_h2": float(dser.loc["2020":].mean() * 1200), "pick_t": tt(V4["pick"].dropna()), "all_t": tt(V4["all"]), "n_pick_mean": float(V4["n_pick"].mean()),
                   "months": int(len(dser))}, "latest_signed_counts": signed}, V4, cnt, FV


RES = {}
R60 = run(60); S60, V4, CNT, FV = validate(R60); RES["60 个月"] = S60
for nm, w in (("36 个月", 36), ("扩展窗", None)):
    RES[nm] = validate(run(w))[0]
    print(nm, "done", flush=True)
ts = np.arange(T0, T)
lab_long = pd.DataFrame({"date": np.repeat(sig[ts].values, F), "code": np.tile(codes.values, len(ts)), "valid": R60["valid"].ravel(), "direction": R60["dir"].ravel().astype("int8"), "label": R60["lab"].ravel().astype("int8"),
                         "sign": R60["sgn"].ravel().astype("int8"), "r2": R60["R2"].ravel().astype("float32"), **{f"sb_{s}": R60["SB"][:, :, k].ravel().astype("float32") for k, s in enumerate(STY)},
                         **{f"b_{s}": R60["B"][:, :, k].ravel().astype("float32") for k, s in enumerate(STY)}})
lab_long = lab_long[lab_long["valid"]].drop(columns="valid")
lab_long.to_parquet(OUT / "rolling_labels.parquet")
V4.round(5).to_csv(OUT / "v4_label_rotation_monthly.csv", encoding="utf-8"); CNT.to_csv(OUT / "label_counts_monthly.csv", encoding="utf-8"); FV.round(3).to_csv(OUT / "v3_tailwind.csv", index=False, encoding="utf-8")
s = S60
verdict = {"V1 12 个月一致率 ≥ 纯运气 2 倍": bool(s["agree"]["12"]["倍数"] >= 2), "V2 样本外解释比例 > 0 且 ≥ 上限的一半": bool(s["oos_r2"] > 0 and s["oos_r2"] >= 0.5 * s["static_r2_upper"]),
           "V3 顺风减逆风为正的因子 ≥ 80%": bool(s["fav"]["share_positive"] >= 0.8), "V4 标签配因子: 年化差为正且 t ≥ 2 且两段同号": bool(s["v4"]["diff_ann"] > 0 and s["v4"]["diff_t"] >= 2 and s["v4"]["diff_h1"] > 0 and s["v4"]["diff_h2"] > 0)}
(OUT / "r11_summary.json").write_text(json.dumps({"sample": [str(sig[T0].date()), str(sig[-1].date()), int(T - T0)], "n_factors": int(F), "windows": RES, "verdict_60": verdict}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(2, 2, figsize=(15.5, 10.5))
ax = axes[0, 0]
sh = CNT.div(CNT.sum(axis=1), axis=0)
ax.stackplot(sh.index, [sh[c] for c in sh.columns], labels=list(sh.columns), colors=[COL[k] for k in STY + ["residual"]], alpha=0.9)
ax.set_ylim(0, 1); ax.legend(fontsize=8.5, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=6); ax.set_title("① 每月各标签的因子占比 (60 个月滚动)", fontsize=11, loc="left")
ax = axes[0, 1]
hs = [1, 3, 6, 12, 24]
ax.plot(hs, [s["agree"][str(h)]["一致率"] for h in hs], color="#eb6834", lw=2.4, marker="o", label="带方向的标签一致率")
ax.plot(hs, [s["agree"][str(h)]["纯运气"] for h in hs], color="#9aa1a9", lw=1.6, ls="--", marker="o", label="按标签频率算的纯运气")
for h in hs:
    ax.text(h, s["agree"][str(h)]["一致率"] + 0.02, f"{s['agree'][str(h)]['一致率']:.2f}", ha="center", fontsize=9)
ax.set_xticks(hs); ax.set_ylim(0, 1); ax.set_xlabel("相隔月数", fontsize=9.5); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper right"); ax.set_title("② 标签隔一段时间后还一样的比例", fontsize=11, loc="left")
ax = axes[1, 0]
yrs = list(s["oos_r2_by_year"].keys()); vals = [s["oos_r2_by_year"][y] for y in yrs]
ax.bar(yrs, vals, color=["#2a78d6" if v >= 0 else "#eb6834" for v in vals], edgecolor="white")
ax.axhline(s["oos_r2"], color="#14181d", lw=1.2, ls="--"); ax.text(yrs[0] - 0.4, s["oos_r2"] + 0.01, f"全期 {s['oos_r2']:.2f} (全样本静态暴露的上限 {s['static_r2_upper']:.2f})", fontsize=9)
ax.axhline(0, color="#14181d", lw=0.8); ax.grid(alpha=0.25, axis="y"); ax.set_title("③ 实时暴露 × 当期风格超额, 解释因子当期多头超额的比例 (样本外, 逐年)", fontsize=10.5, loc="left")
ax = axes[1, 1]
c4 = V4[["pick", "all", "anti"]].fillna(0).cumsum() * 100
ax.plot(c4.index, c4["pick"], color="#eb6834", lw=2.4, label=f"顺强弱的标签因子 (年化 {s['v4']['pick_ann']:.1f}%)")
ax.plot(c4.index, c4["all"], color="#14181d", lw=1.8, label=f"全部因子等权 (年化 {s['v4']['all_ann']:.1f}%)")
ax.plot(c4.index, c4["anti"], color="#9aa1a9", lw=1.4, ls="--", label=f"逆强弱的标签因子 (年化 {s['v4']['anti_ann']:.1f}%)")
ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper left"); ax.set_ylabel("累计多头超额 (百分点; 纸面, 不扣费)", fontsize=9)
ax.set_title(f"④ 用标签 × 风格强弱配因子: 比全部等权每年多 {s['v4']['diff_ann']:+.1f} 个百分点 (t {s['v4']['diff_t']:.2f})", fontsize=10.5, loc="left")
fig.suptitle("因子滚动风格标签: 稳定性与样本外的用处", fontsize=13.5, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97)); fig.savefig(OUT / "rolling_labels.png", dpi=125)
for nm, v in RES.items():
    print(nm, json.dumps({k: v[k] for k in ("oos_r2", "static_r2_upper", "agree", "fav", "v4")}, ensure_ascii=False, default=lambda x: round(float(x), 3)))
print("逐年:", {k: round(v, 2) for k, v in s["oos_r2_by_year"].items()}); print("最新标签数:", s["latest_signed_counts"]); print("判定:", verdict)
print("DONE")

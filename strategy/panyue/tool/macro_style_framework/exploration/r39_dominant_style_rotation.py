"""第三十九轮 (SPEC.4.73): 主导风格池 + 质量门综合因子的新轮动, 与之前的风格轮动、单因子、风格增强等权对照。
主导风格: 过去 156 周, 中证全指全收益周收益对六条风格指数周收益多元回归, 线性贡献 βᵢ·cov(xᵢ,y)/var(y) 从大到小贪心累加到 ≥ 0.5;
主导风格池 = 选中风格得分按贡献加权合成后, 全 A 可投股票前 40%;
因子质量门 (全 A, 窗口 t−61 至 t−2): |IC t| ≥ 2 且五分组单调 |相关| ≥ 0.3; 按 IR 加权合成; 池内取前 N (池 <500 取 30, <1000 取 50, 其余 100) 等权。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r39_dominant_style_rotation.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import enh_lib as EL  # noqa: E402
import r17_lib as RL  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r39" / "results"; OUT.mkdir(parents=True, exist_ok=True)
END = pd.Timestamp("2026-06-30"); H2 = pd.Timestamp("2021-01-01")
C = PL.Ctx(); FA = EL.Factors(); sig, T, U, RET, MV = C.sig, C.T, C.U, C.RET, C.MV
TR = int(np.flatnonzero(sig == END)[0]) + 1; T0 = 62
WWIN, POOL_PCT, GATE_T, GATE_MONO = 156, 0.40, 2.0, 0.3
bench = C.bench

# ── 1 主导风格 ──
d = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
DOM, CONTRIB = {}, {}
for t in range(T0, TR):
    w = (1 + d.loc[:sig[t]]).groupby(pd.Grouper(freq="W-FRI")).prod().sub(1).tail(WWIN)
    y, X = w["bench"].values, w[STY].values
    Z = np.column_stack([np.ones(len(y)), X]); b = np.linalg.lstsq(Z, y, rcond=None)[0][1:]
    c = b * np.array([np.cov(X[:, i], y)[0, 1] for i in range(len(STY))]) / np.var(y, ddof=1)
    o = np.argsort(-c); acc, sel = 0.0, []
    for i in o:
        sel.append(i); acc += c[i]
        if acc >= 0.5:
            break
    wt = np.array([max(c[i], 0) for i in sel]); wt = wt / wt.sum() if wt.sum() > 0 else np.ones(len(sel)) / len(sel)
    DOM[t] = dict(zip([STY[i] for i in sel], wt)); CONTRIB[sig[t]] = {CN[s]: float(c[i]) for i, s in enumerate(STY)} | {"R²": float(c.sum()), "选中": "、".join(CN[STY[i]] for i in sel)}
CT = pd.DataFrame(CONTRIB).T; CT.to_csv(OUT / "dominant_style_monthly.csv", encoding="utf-8")
print("主导风格个数分布:", CT["选中"].str.count("、").add(1).value_counts().sort_index().to_dict(), "| 第一风格:", CT["选中"].str.split("、").str[0].value_counts().to_dict(), flush=True)

# ── 2 因子月度秩相关与五分组收益 (全 A; 第 t 期用的是第 t 期持有期收益, 只在窗口 t−61..t−2 里使用) ──
IC, _, _ = RL.factor_monthly(C, FA, TR)
G = np.full((FA.F, T, 5), np.nan, dtype=np.float32)
for t in range(TR):
    idx = np.flatnonzero(U[t] & ~np.isnan(RET[t]))
    if len(idx) < 500:
        continue
    X = FA.R[:, t, idx].astype(np.float32); y = RET[t, idx]
    q = np.clip(np.floor(X * 5), 0, 4)
    for g in range(5):
        m = (q == g)
        cnt = m.sum(axis=1)
        G[:, t, g] = np.where(cnt >= 20, (m * y[None, :]).sum(axis=1) / np.maximum(cnt, 1), np.nan)
print("因子月度秩相关与五分组完成", flush=True)


def gate(t: int, lag: int = 2):
    """月末 t 可用的质量门 (窗口止于 t−lag; lag=2 为正式口径, lag=1 只作前视对照)。返回 入选因子、IR。"""
    lo, hi = t - 60 - lag + 1, t - lag + 1
    w = IC[:, lo:hi]; cnt = (~np.isnan(w)).sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        mu, sd = np.nanmean(w, axis=1), np.nanstd(w, axis=1, ddof=1)
        ts, ir = mu / sd * np.sqrt(cnt), mu / sd
        gm = np.nanmean(G[:, lo:hi, :], axis=1)
        gc = gm - gm.mean(axis=1, keepdims=True); k = np.arange(5) - 2.0
        mono = (gc * k).sum(axis=1) / np.sqrt((gc ** 2).sum(axis=1) * (k ** 2).sum())
    ok = (cnt >= 48) & (np.abs(np.nan_to_num(ts)) >= GATE_T) & (np.abs(np.nan_to_num(mono)) >= GATE_MONO)
    f = np.flatnonzero(ok)
    return f, ir[f]


def composite(t, f, w, idx):
    X = FA.R[f, t][:, idx].astype(np.float32); ok = ~np.isnan(X)
    s = np.where(ok, (X - 0.5) * w[:, None], 0.0).sum(axis=0) / np.abs(w).sum()
    s[ok.sum(axis=0) < max(1, len(f) / 2)] = np.nan
    return s


def n_of(size: int) -> int:
    return 30 if size < 500 else (50 if size < 1000 else 100)


def top(idx, score, n):
    ok = ~np.isnan(score); return idx[ok][np.argsort(-score[ok], kind="stable")[:n]]


W = {k: np.zeros((T, C.n), dtype=np.float32) for k in ("甲 新轮动", "乙 综合因子·全A", "丙 主导风格池·只按风格", "丁 事前最好的单因子·全A", "对照 新轮动·窗口错用到 t−1")}
REC = []
for t in range(T0, TR):
    ua = np.flatnonzero(U[t])
    sc = sum(wt * np.nan_to_num(C.S5[s].values[t, ua]) for s, wt in DOM[t].items())
    pool = ua[np.argsort(-sc, kind="stable")[:int(len(ua) * POOL_PCT)]]
    scp = pd.Series(sc, index=ua).reindex(pool).values
    n_p, n_a = n_of(len(pool)), n_of(len(ua))
    f, ir = gate(t)
    if len(f):
        pa = top(pool, composite(t, f, ir, pool), n_p); W["甲 新轮动"][t, pa] = 1 / len(pa)
        pb = top(ua, composite(t, f, ir, ua), n_a); W["乙 综合因子·全A"][t, pb] = 1 / len(pb)
        j = int(np.argmax(np.abs(ir))); fb = f[[j]]
        pd_ = top(ua, composite(t, fb, ir[[j]], ua), n_a); W["丁 事前最好的单因子·全A"][t, pd_] = 1 / len(pd_)
    pc = pool[np.argsort(-scp, kind="stable")[:n_p]]; W["丙 主导风格池·只按风格"][t, pc] = 1 / len(pc)
    f1, ir1 = gate(t, lag=1)
    if len(f1):
        p1 = top(pool, composite(t, f1, ir1, pool), n_p); W["对照 新轮动·窗口错用到 t−1"][t, p1] = 1 / len(p1)
    REC.append({"信号月末": sig[t], "主导风格": "、".join(CN[s] for s in DOM[t]), "池子只数": len(pool), "持有只数": n_p, "通过质量门的因子数": int(len(f)),
                "其中外部因子": int(sum(str(FA.codes[i]).startswith("remote_") for i in f)), "最好的单因子": str(FA.codes[f[int(np.argmax(np.abs(ir)))]]) if len(f) else ""})
RECD = pd.DataFrame(REC).set_index("信号月末"); RECD.to_csv(OUT / "monthly_selection.csv", encoding="utf-8")


def run(Wk):
    Wk = Wk.copy(); Wk[TR:] = 0
    return C.run(Wk, T0).iloc[:TR - T0]["net"]


NET = {k: run(v) for k, v in W.items()}

# 之前的风格轮动 (SPEC.4.68: 六风格指数; 同一区间)
WS = C.style_weights()
cal = (1 + d).groupby(pd.Grouper(freq="ME")).prod() - 1
lx = np.log1p(cal[STY]).sub(np.log1p(cal["bench"]), axis=0)
lx.index = [sig[sig <= i][-1] if (sig <= i).any() else i for i in lx.index]
lx = lx[~lx.index.duplicated()].reindex(sig); m12 = lx.rolling(12).sum()
A_ew = np.zeros((T, len(STY))); A_ew[T0:TR] = 1 / len(STY)
A_m = np.zeros((T, len(STY)))
for t in range(T0, TR):
    A_m[t, np.argsort(m12.iloc[t].values)[-2:]] = 0.5
for nm, A in (("戊 六风格等权 (之前)", A_ew), ("戊 过去12个月最强2个 (之前)", A_m)):
    Wk = np.zeros((T, C.n), dtype=np.float32)
    for j, s in enumerate(STY):
        Wk += A[:, j][:, None].astype(np.float32) * WS[s]
    NET[nm] = run(Wk)
AM = pd.read_csv(PL.ROUNDS / "r28" / "results" / "alloc_monthly_net.csv", index_col=0, parse_dates=True)
NET["参考 现行风格增强等权·全市场域"] = AM["全市场|等权"].reindex(sig[T0:TR])
b = bench.iloc[T0:TR]


def stats(r):
    r = r.dropna(); x = np.log1p(r) - np.log1p(b.reindex(r.index)); rel = np.exp(x.cumsum()); nav = (1 + r).cumprod()
    return {"起": r.index[0].strftime("%Y-%m"), "月数": len(r), "年化%": float(nav.iloc[-1] ** (12 / len(r)) - 1) * 100, "最大回撤%": float((nav / nav.cummax() - 1).min() * 100),
            "年化超额%": float(x.mean() * 1200), "信息比率": float(x.mean() / x.std() * np.sqrt(12)), "超额最大回撤%": float((rel / rel.cummax() - 1).min() * 100), "月度跑赢%": float((x > 0).mean() * 100),
            "前段超额%": float(x[x.index < H2].mean() * 1200), "后段超额%": float(x[x.index >= H2].mean() * 1200)}


TAB = pd.DataFrame({k: stats(v) for k, v in NET.items()}).T
ew = NET["戊 六风格等权 (之前)"]
for k, v in NET.items():
    dv, dt = PL.diff_t(v, ew.reindex(v.index)); TAB.loc[k, "对六风格等权%"] = dv; TAB.loc[k, "对六风格等权t"] = dt
    for lab, msk in (("前段", v.index < H2), ("后段", v.index >= H2)):
        TAB.loc[k, f"{lab}对六风格等权%"] = PL.diff_t(v[msk], ew.reindex(v.index)[msk])[0]
A_ = NET["甲 新轮动"]
for k in ("乙 综合因子·全A", "丁 事前最好的单因子·全A", "丙 主导风格池·只按风格"):
    dv, dt = PL.diff_t(A_, NET[k]); TAB.loc[k, "甲减本组%"] = dv; TAB.loc[k, "甲减本组t"] = dt
TAB.round(3).to_csv(OUT / "r39_table.csv", encoding="utf-8")
ta = TAB.loc["甲 新轮动"]; old = TAB.loc[["戊 六风格等权 (之前)", "戊 过去12个月最强2个 (之前)"]]
ok = bool((ta["年化超额%"] > old["年化超额%"]).all() and (ta["信息比率"] > old["信息比率"]).all() and ta["对六风格等权t"] >= 2 and ta["前段对六风格等权%"] > 0 and ta["后段对六风格等权%"] > 0)
SUMM = {"样本": [str(sig[T0].date()), str(sig[TR - 1].date())], "判定·比之前的风格轮动好": ok, "主导风格个数分布": CT["选中"].str.count("、").add(1).value_counts().sort_index().to_dict(),
        "第一风格": CT["选中"].str.split("、").str[0].value_counts().to_dict(), "通过质量门的因子数(均值/最少/最多)": [float(RECD["通过质量门的因子数"].mean()), int(RECD["通过质量门的因子数"].min()), int(RECD["通过质量门的因子数"].max())],
        "其中外部因子占比": float(RECD["其中外部因子"].sum() / max(RECD["通过质量门的因子数"].sum(), 1)), "表": TAB.round(3).reset_index().to_dict("records")}
(OUT / "r39_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 30)
print(TAB.round(2).to_string()); print(json.dumps({k: v for k, v in SUMM.items() if k != "表"}, ensure_ascii=False, indent=1))

# ── 图 ──
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
LS = {"甲 新轮动": ("#d1495b", 2.6, "-"), "乙 综合因子·全A": ("#2a78d6", 1.6, "-"), "丙 主导风格池·只按风格": ("#1baf7a", 1.4, "-"), "丁 事前最好的单因子·全A": ("#8a5cd6", 1.4, "-"),
      "戊 六风格等权 (之前)": ("#5b6b7f", 1.6, "--"), "戊 过去12个月最强2个 (之前)": ("#eda100", 1.4, "--"), "参考 现行风格增强等权·全市场域": ("#14181d", 1.3, ":")}
fig, ax = plt.subplots(3, 1, figsize=(13, 15), gridspec_kw={"height_ratios": [2.4, 1.2, 1.0]}, sharex=True)
xd = C.exit[T0:TR]
for k, (c, lw, ls) in LS.items():
    r = NET[k].reindex(sig[T0:TR]); x = (np.log1p(r) - np.log1p(b.values)).fillna(0).cumsum(); t_ = TAB.loc[k]
    ax[0].plot(xd, np.exp(x.values), color=c, lw=lw, ls=ls, label=f"{k}  超额 {t_['年化超额%']:.1f}%, 信息比率 {t_['信息比率']:.2f}, 超额回撤 {t_['超额最大回撤%']:.0f}%")
ax[0].set_yscale("log"); ax[0].yaxis.set_major_locator(LogLocator(subs=(1, 1.5, 2, 3, 5, 7))); ax[0].yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}")); ax[0].yaxis.set_minor_formatter(NullFormatter())
ax[0].axhline(1, color="#b9bec4", lw=0.8); ax[0].grid(alpha=0.25); ax[0].legend(fontsize=9, frameon=False, loc="upper left")
ax[0].set_title("相对中证全指全收益的净值 (扣费后; 对数坐标)", loc="left", fontsize=12)
COLS = {"低波红利": "#2a78d6", "小微": "#eb6834", "价值": "#1baf7a", "成长": "#eda100", "国家": "#8a5cd6", "大市值": "#5b6b7f"}
Wm = pd.DataFrame([{CN[s]: DOM[t].get(s, 0.0) for s in STY} for t in range(T0, TR)], index=xd)
ax[1].stackplot(xd, Wm.T.values, labels=Wm.columns, colors=[COLS[c] for c in Wm.columns], alpha=0.9, step="post")
ax[1].set_ylim(0, 1); ax[1].legend(ncol=6, fontsize=9, frameon=False, loc="lower right", bbox_to_anchor=(1, 1.0)); ax[1].set_title("主导风格及其在合成风格分里的权重", loc="left", fontsize=12)
ax[2].plot(xd, RECD["通过质量门的因子数"].values, color="#d1495b", lw=1.8, label="通过质量门的因子数")
ax[2].plot(xd, RECD["其中外部因子"].values, color="#9aa3ad", lw=1.4, label="其中外部因子")
ax[2].grid(alpha=0.25); ax[2].legend(fontsize=9, frameon=False, loc="upper left"); ax[2].set_title("每月通过质量门的因子数", loc="left", fontsize=12)
fig.suptitle(f"新的风格轮动: 主导风格池 + 质量门综合因子 (信号 {sig[T0].date()} 至 {sig[TR - 1].date()})", fontsize=14, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97)); fig.savefig(OUT / "r39_rotation.png", dpi=100)
print("DONE")

"""r15 (SPEC.4.26): 提高信号纯度 —— 按「去掉行业、市值、风格之后的有效性」选因子; 全市场评估 / 池内评估; 等权 / 按 t 值加权; 20 / 40 个因子。
构造固定: 行业 × 市值分层, 合成分去掉风格, 每层保留三分之二。验收同 SPEC.4.25。"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import enh_lib as EL  # noqa: E402
import port_lib as PL  # noqa: E402
from port_lib import CN, STY  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

BASE = PL.ROUNDS
OUT = BASE / "r15" / "results"
OUT.mkdir(parents=True, exist_ok=True)
C = PL.Ctx(); FA = EL.Factors()
T, n, T0, KEEP = C.T, C.n, EL.T0, 2 / 3
U, MV, RET, sig, cols = C.U, C.MV, C.RET, C.sig, C.cols
a = MatrixAdapter()


def member(name):
    m = a.get_matrix(f"gild_cn_eq_stock_universe_1d_{name}_member")
    if m.index.nlevels > 1:
        m = m.droplevel([x for x in m.index.names if x != m.index.names[-1]])
    return (PL.L._at(m.reindex(columns=cols), sig, cols, 5).fillna(0).values > 0) & U


ind = np.nan_to_num(C.P["ind"].values, nan=-1).astype(int)
dy = C.P["D"]["L1"].where(C.P["univ"])
spk = {s: C.E.picks(C.S5[s]) for s in STY}
POOLS = {}
for s in STY:
    m = np.zeros((T, n), dtype=bool)
    for t in range(T):
        m[t, spk[s][t]] = True
    POOLS[f"{CN[s]}指数成分"] = (m, "sqrt_mv")
POOLS |= {"沪深300": (member("hs300"), "mv"), "中证500": (member("csi500"), "mv"), "中证1000": (member("csi1000"), "mv"),
          "高股息池": ((dy.ge(dy.quantile(0.80, axis=1), axis=0) & C.P["univ"]).values, "mv"), "科技池": (np.isin(ind, [801080, 801750, 801770, 801760]) & U, "mv")}
SZ = np.stack([np.nan_to_num(C.S5[s].values.astype(float)) for s in STY], axis=2)


def design(t, idx):
    return np.column_stack([np.ones(len(idx)), np.log(MV[t, idx]), SZ[t, idx]] + [(ind[t, idx] == c).astype(float) for c in np.unique(ind[t, idx])[1:]])


def resid_rows(R, X):
    """R: 因子 × 股票 (缺失已填 0.5); 每一行对 X 回归取残差。"""
    G = np.linalg.pinv(X.T @ X)
    return R - (R @ X) @ G @ X.T


def pure_ic(dom, min_n=100):
    """因子与下期收益都对行业、对数市值、五个风格得分取残差后的秩相关 (因子 × 月)。"""
    IC = np.full((FA.F, T), np.nan, dtype=np.float32)
    for t in range(T):
        idx = np.flatnonzero(dom[t] & ~np.isnan(RET[t]))
        if len(idx) < min_n:
            continue
        X = design(t, idx)
        R = FA.R[:, t, idx].astype(np.float32); ok = ~np.isnan(R); cnt = ok.sum(axis=1)
        Rr = resid_rows(np.where(ok, R, 0.5), X)
        y = pd.Series(RET[t, idx]).rank(pct=True).values; yr = y - X @ (np.linalg.pinv(X.T @ X) @ X.T @ y)
        Rz = np.where(ok, Rr, 0.0); yz = np.where(ok, yr[None, :], 0.0)
        with np.errstate(invalid="ignore", divide="ignore"):
            mx, my = Rz.sum(axis=1) / cnt, yz.sum(axis=1) / cnt
            cov = (Rz * yz).sum(axis=1) / cnt - mx * my
            ic = cov / np.sqrt(((Rz ** 2).sum(axis=1) / cnt - mx ** 2) * ((yz ** 2).sum(axis=1) / cnt - my ** 2))
        ic[cnt < len(idx) * 0.5] = np.nan
        IC[:, t] = ic
    return IC


icf = OUT / "pure_ic.npz"
if icf.exists():
    PIC = dict(np.load(icf))
else:
    PIC = {"全市场": pure_ic(U)}; print("纯有效性: 全市场", flush=True)
    for p, (m, _) in POOLS.items():
        PIC[p] = pure_ic(m, 60); print("纯有效性:", p, flush=True)
    np.savez_compressed(icf, **PIC)
RAW_ALL = dict(np.load(BASE / "r12" / "results" / "domain_ic.npz"))["all"]
rawf = OUT / "raw_pool_ic.npz"
if rawf.exists():
    RAW_POOL = dict(np.load(rawf))
else:
    RAW_POOL = {p: FA.domain_ic(m, RET, 60) for p, (m, _) in POOLS.items()}
    np.savez_compressed(rawf, **RAW_POOL)


def choose(IC, t, N):
    ts = FA.tstat(IC, t)
    cand = np.flatnonzero(np.abs(np.nan_to_num(ts)) >= EL.T_MIN)
    cand = cand[np.argsort(-np.abs(ts[cand]), kind="stable")][:N]
    return cand, ts[cand]


def metrics(r, base):
    x = (np.log1p(r["net"]) - np.log1p(base["net"])).dropna()
    v = np.exp(x.cumsum()); peak = np.maximum.accumulate(np.maximum(v.values, 1.0))
    yr = x.groupby(x.index.year).sum(); longest = cur = 0
    for u in (v.values < peak):
        cur = cur + 1 if u else 0; longest = max(longest, cur)
    return {"年化相对%": float(x.mean() * 1200), "相对最大回撤%": float((v.values / peak - 1).min() * 100), "月胜率%": float((x > 0).mean() * 100), "年胜率%": float((yr > 0).mean() * 100), "跑输的年份": int((yr < 0).sum()),
            "直线拟合优度": float(np.corrcoef(np.arange(len(v)), np.log(v.values))[0, 1] ** 2), "最长水下月数": int(longest), "相对跟踪误差%": float(x.std() * np.sqrt(12) * 100),
            "信息比率": float(x.mean() / x.std() * np.sqrt(12)), "月均换手%": float(r["turn"].iloc[1:].mean() * 100), "扣费前年化相对%": float((np.log1p(r["gross"]) - np.log1p(base["gross"])).mean() * 1200)}, v


rows, REL = [], {}
for pname, (pool, scheme) in POOLS.items():
    Wb = np.zeros((T, n), dtype=np.float32); pre = {}
    for t in range(T0, T):
        idx = np.flatnonzero(pool[t])
        if len(idx) < 30:
            continue
        w = np.sqrt(MV[t, idx]) if scheme == "sqrt_mv" else MV[t, idx]; b = w / w.sum(); Wb[t, idx] = b
        pre[t] = (idx, b, ind[t, idx] * 10 + pd.qcut(pd.Series(MV[t, idx]).rank(method="first"), 3, labels=False).values, design(t, idx))
    base = C.run(Wb, T0)
    for kind, where, wt, N in itertools.product(("原始", "纯"), ("全市场", "池内"), ("等权", "t值加权"), (20, 40)):
        IC = (RAW_ALL if where == "全市场" else RAW_POOL[pname]) if kind == "原始" else PIC["全市场" if where == "全市场" else pname]
        W = np.zeros((T, n), dtype=np.float32); nsel = []
        for t, (idx, b, g, X) in pre.items():
            fidx, ts = choose(IC, t, N); nsel.append(len(fidx))
            if len(fidx) == 0:
                W[t, idx] = b; continue
            R = FA.R[fidx, t][:, idx].astype(np.float32); ok = ~np.isnan(R)
            Rr = resid_rows(np.where(ok, R, 0.5), X)                                         # 逐个因子去掉行业、市值、风格
            wf = np.sign(ts) if wt == "等权" else ts
            sc = (Rr * wf[:, None]).sum(axis=0) / np.abs(wf).sum()
            d = pd.DataFrame({"g": g, "s": sc, "b": b})
            cnt = d.groupby("g")["s"].transform("size"); rk = d.groupby("g")["s"].rank(ascending=False, method="first")
            kept = rk <= np.maximum(1, np.round(cnt * KEEP))
            gw = d.groupby("g")["b"].transform("sum"); kw = d["b"].where(kept, 0.0); ks = kw.groupby(d["g"]).transform("sum")
            W[t, idx] = (gw * kw / ks).values
        r = C.run(W, T0); m, v = metrics(r, base)
        rows.append({"股票池": pname, "选因子": kind, "评估范围": where, "合成": wt, "因子数": N, "入选因子数(月均)": float(np.mean(nsel)), **m, "回撤≤10": m["相对最大回撤%"] >= -10, "月胜率≥70": m["月胜率%"] >= 70,
                     "稳定": m["直线拟合优度"] >= 0.90 and m["跑输的年份"] == 0})
        rows[-1]["通过"] = bool(rows[-1]["回撤≤10"] and rows[-1]["月胜率≥70"] and rows[-1]["稳定"])
        REL[(pname, kind, where, wt, N)] = pd.Series(v.values, index=C.exit[T0:][-len(v):])
    print(pname, "done", flush=True)
TAB = pd.DataFrame(rows)
TAB.round(3).to_csv(OUT / "pure_signal_grid.csv", index=False, encoding="utf-8")
COLS = ["年化相对%", "相对最大回撤%", "月胜率%", "信息比率", "直线拟合优度", "跑输的年份", "回撤≤10", "月胜率≥70", "通过"]
MARG = {d: TAB.groupby(d)[COLS].mean().round(3) for d in ("选因子", "评估范围", "合成", "因子数")}
cfg = {d: m["信息比率"].idxmax() for d, m in MARG.items()}                                   # 各维度按信息比率的平均取档 (与月胜率同向)
UNI = TAB[(TAB["选因子"] == cfg["选因子"]) & (TAB["评估范围"] == cfg["评估范围"]) & (TAB["合成"] == cfg["合成"]) & (TAB["因子数"] == cfg["因子数"])].set_index("股票池")
PREV = TAB[(TAB["选因子"] == "原始") & (TAB["评估范围"] == "全市场") & (TAB["合成"] == "等权") & (TAB["因子数"] == 20)].set_index("股票池")
summ = {"marginal": {d: m.reset_index().to_dict("records") for d, m in MARG.items()}, "unified_config": {k: (int(v) if isinstance(v, (int, np.integer)) else v) for k, v in cfg.items()},
        "unified": UNI.reset_index().round(3).to_dict("records"), "previous": PREV.reset_index().round(3).to_dict("records"),
        "n_pass_two_numeric": int((UNI["回撤≤10"] & UNI["月胜率≥70"]).sum()), "n_pass_all": int(UNI["通过"].sum()), "best_winrate_per_pool": TAB.groupby("股票池")["月胜率%"].max().round(1).to_dict(),
        "configs_pass_two_numeric_per_pool": (TAB["回撤≤10"] & TAB["月胜率≥70"]).groupby(TAB["股票池"]).sum().to_dict()}
(OUT / "r15_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=lambda v: float(v) if isinstance(v, (np.floating, np.integer)) else str(v)), encoding="utf-8")
ku = lambda p: (p, cfg["选因子"], cfg["评估范围"], cfg["合成"], cfg["因子数"])  # noqa: E731
pd.DataFrame({f"{p}|统一配置": REL[ku(p)] for p in POOLS} | {f"{p}|上一步": REL[(p, "原始", "全市场", "等权", 20)] for p in POOLS}).round(5).to_csv(OUT / "relative_nav.csv", encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
old = pd.read_csv(BASE / "r14" / "results" / "relative_nav.csv", index_col=0, parse_dates=True)
fig, axes = plt.subplots(2, 5, figsize=(22, 9.5))
for ax, p in zip(axes.ravel(), POOLS):
    u = UNI.loc[p]; two = bool(u["回撤≤10"] and u["月胜率≥70"])
    ax.plot(old.index, old[f"{p}|原做法"], color="#c9cdd2", lw=1.3, ls="--", label="最初做法 (取头部三分之一)")
    v0 = REL[(p, "原始", "全市场", "等权", 20)]; ax.plot(v0.index, v0, color="#7a838d", lw=1.5, label="分层 + 去掉风格")
    v1 = REL[ku(p)]; ax.plot(v1.index, v1, color="#1baf7a" if two else "#eb6834", lw=2.5, label="再加: 按纯有效性选因子" if cfg["选因子"] == "纯" else "统一配置")
    ax.axhline(1, color="#14181d", lw=0.8); ax.grid(alpha=0.25)
    ax.set_title(f"{p}: {'回撤与胜率都过' if two else '未过'}\n每年 {u['年化相对%']:+.1f}% · 回撤 {u['相对最大回撤%']:.1f}% · 月胜率 {u['月胜率%']:.0f}% · 跑输 {int(u['跑输的年份'])} 年", fontsize=10.5, loc="left")
    if p == list(POOLS)[0]:
        ax.legend(fontsize=8.5, frameon=False, loc="upper left")
fig.suptitle(f"增强 ÷ 基准 的相对净值 (扣费后) —— 统一配置: {cfg['选因子']}有效性 · {cfg['评估范围']}评估 · {cfg['合成']} · {cfg['因子数']} 个因子 · 行业×市值分层 · 每层保留三分之二", fontsize=13, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(OUT / "pure_signal.png", dpi=115)
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 30)
for d, m in MARG.items():
    print(f"—— {d} ——"); print(m.to_string())
print("统一配置:", cfg)
show = ["年化相对%", "相对最大回撤%", "月胜率%", "年胜率%", "跑输的年份", "直线拟合优度", "最长水下月数", "相对跟踪误差%", "信息比率", "月均换手%", "回撤≤10", "月胜率≥70", "通过"]
print(UNI[show].round(2).to_string()); print("上一步 (原始有效性 · 全市场 · 等权 · 20):"); print(PREV[show].round(2).to_string())
print("每个池最高月胜率:", summ["best_winrate_per_pool"]); print("每个池两条数字标准都过的组合数:", summ["configs_pass_two_numeric_per_pool"])
print("DONE")

"""r14 (SPEC.4.25): 按用户的验收标准重做增强 —— 分层 (行业 / 行业 × 市值) + 合成分去掉风格 + 每层保留比例 + 因子数。
10 个股票池 × 54 种组合; 验收: 相对最大回撤 ≤ 10、月胜率 ≥ 70%、相对净值稳定 (直线拟合优度 ≥ 0.90 且没有自然年跑输)。"""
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
OUT = BASE / "r14" / "results"
OUT.mkdir(parents=True, exist_ok=True)
C = PL.Ctx(); FA = EL.Factors()
T, n, T0 = C.T, C.n, EL.T0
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
for s in STY:                                             # 风格指数的成分; 基准 = 风格指数 (流通市值平方根加权)
    m = np.zeros((T, n), dtype=bool)
    for t in range(T):
        m[t, spk[s][t]] = True
    POOLS[f"{CN[s]}指数成分"] = (m, "sqrt_mv")
POOLS |= {"沪深300": (member("hs300"), "mv"), "中证500": (member("csi500"), "mv"), "中证1000": (member("csi1000"), "mv"),
          "高股息池": ((dy.ge(dy.quantile(0.80, axis=1), axis=0) & C.P["univ"]).values, "mv"), "科技池": (np.isin(ind, [801080, 801750, 801770, 801760]) & U, "mv")}
SZ = np.stack([np.nan_to_num(C.S5[s].values.astype(float)) for s in STY], axis=2)                 # 月 × 股票 × 5 风格得分
IC_all = dict(np.load(BASE / "r12" / "results" / "domain_ic.npz"))["all"]
NS, KEEPS, STRATA, NEUT = (20, 40, 80), (1 / 3, 1 / 2, 2 / 3), ("不分层", "行业", "行业×市值"), (False, True)
SEL = {(t, N): FA.select(IC_all, t, N) for t in range(T0, T) for N in NS}


def bench_w(idx, t, scheme):
    w = np.sqrt(MV[t, idx]) if scheme == "sqrt_mv" else MV[t, idx]
    return w / w.sum()


def metrics(r, base):
    x = (np.log1p(r["net"]) - np.log1p(base["net"])).dropna()
    v = np.exp(x.cumsum()); peak = np.maximum.accumulate(np.maximum(v.values, 1.0))
    dd = float((v.values / peak - 1).min() * 100)
    r2 = float(np.corrcoef(np.arange(len(v)), np.log(v.values))[0, 1] ** 2)
    yr = x.groupby(x.index.year).sum()
    under = (v.values < peak).astype(int); longest, cur = 0, 0
    for u in under:
        cur = cur + 1 if u else 0; longest = max(longest, cur)
    return {"年化相对%": float(x.mean() * 1200), "相对最大回撤%": dd, "月胜率%": float((x > 0).mean() * 100), "年胜率%": float((yr > 0).mean() * 100), "跑输的年份": int((yr < 0).sum()), "直线拟合优度": r2,
            "最长水下月数": int(longest), "相对跟踪误差%": float(x.std() * np.sqrt(12) * 100), "信息比率": float(x.mean() / x.std() * np.sqrt(12)), "月均换手%": float(r["turn"].iloc[1:].mean() * 100),
            "扣费前年化相对%": float((np.log1p(r["gross"]) - np.log1p(base["gross"])).mean() * 1200)}, v


rows, REL = [], {}
for pname, (pool, scheme) in POOLS.items():
    Wb = np.zeros((T, n), dtype=np.float32); pre = {}
    for t in range(T0, T):
        idx = np.flatnonzero(pool[t])
        if len(idx) < 30:
            continue
        b = bench_w(idx, t, scheme); Wb[t, idx] = b
        size3 = pd.qcut(pd.Series(MV[t, idx]).rank(method="first"), 3, labels=False).values
        X = np.column_stack([np.ones(len(idx)), np.log(MV[t, idx]), SZ[t, idx]] + [(ind[t, idx] == c).astype(float) for c in np.unique(ind[t, idx])[1:]])
        comp = {}
        for N in NS:
            fidx, sg = SEL[(t, N)]
            s = np.nan_to_num(FA.composite(t, fidx, sg, idx))                      # 没有打分的股票记为中性
            beta, *_ = np.linalg.lstsq(X, s, rcond=None)
            comp[(N, False)], comp[(N, True)] = s, s - X @ beta
        pre[t] = (idx, b, ind[t, idx], size3, comp)
    base = C.run(Wb, T0)
    for N, keep, strat, neut in itertools.product(NS, KEEPS, STRATA, NEUT):
        W = np.zeros((T, n), dtype=np.float32)
        for t, (idx, b, ic_, sz_, comp) in pre.items():
            g = np.zeros(len(idx), dtype=int) if strat == "不分层" else (ic_ if strat == "行业" else ic_ * 10 + sz_)
            d = pd.DataFrame({"g": g, "s": comp[(N, neut)], "b": b})
            cnt = d.groupby("g")["s"].transform("size"); rk = d.groupby("g")["s"].rank(ascending=False, method="first")
            kept = rk <= np.maximum(1, np.round(cnt * keep))
            gw = d.groupby("g")["b"].transform("sum"); kw = d["b"].where(kept, 0.0); ks = kw.groupby(d["g"]).transform("sum")
            W[t, idx] = (gw * kw / ks).values
        r = C.run(W, T0)
        m, v = metrics(r, base)
        ok = bool(m["相对最大回撤%"] >= -10 and m["月胜率%"] >= 70 and m["直线拟合优度"] >= 0.90 and m["跑输的年份"] == 0)
        rows.append({"股票池": pname, "因子数": N, "保留比例": round(keep, 2), "分层": strat, "去掉风格": "是" if neut else "否", **m, "回撤≤10": m["相对最大回撤%"] >= -10, "月胜率≥70": m["月胜率%"] >= 70,
                     "稳定": m["直线拟合优度"] >= 0.90 and m["跑输的年份"] == 0, "通过": ok})
        REL[(pname, N, round(keep, 2), strat, neut)] = pd.Series(v.values, index=C.exit[T0:][-len(v):])
    print(pname, "done", flush=True)
TAB = pd.DataFrame(rows)
TAB.round(3).to_csv(OUT / "stable_enhance_grid.csv", index=False, encoding="utf-8")
# 每个维度各档在 10 个池上的平均 (看是否单调)
MARG = {dim: TAB.groupby(dim)[["年化相对%", "相对最大回撤%", "月胜率%", "直线拟合优度", "跑输的年份", "相对跟踪误差%", "信息比率", "通过"]].mean().round(3) for dim in ("分层", "去掉风格", "保留比例", "因子数")}
order = {"分层": list(STRATA), "去掉风格": ["否", "是"], "保留比例": [round(k, 2) for k in KEEPS], "因子数": list(NS)}
pick = {}
for dim, mg in MARG.items():
    mg = mg.reindex(order[dim]); MARG[dim] = mg
    w, dd = mg["月胜率%"].values, mg["相对最大回撤%"].values
    mono_w = bool(np.all(np.diff(w) >= 0) or np.all(np.diff(w) <= 0)); mono_d = bool(np.all(np.diff(dd) >= 0) or np.all(np.diff(dd) <= 0))
    score = pd.Series(w, index=mg.index).rank() + pd.Series(dd, index=mg.index).rank()            # 胜率高、回撤浅各记名次
    pick[dim] = {"取": score.idxmax(), "月胜率单调": mono_w, "回撤单调": mono_d}
cfg = {d: pick[d]["取"] for d in pick}
UNI = TAB[(TAB["分层"] == cfg["分层"]) & (TAB["去掉风格"] == cfg["去掉风格"]) & (TAB["保留比例"] == cfg["保留比例"]) & (TAB["因子数"] == cfg["因子数"])].set_index("股票池")
OLD = TAB[(TAB["分层"] == "不分层") & (TAB["去掉风格"] == "否") & (TAB["保留比例"] == 0.33) & (TAB["因子数"] == 40)].set_index("股票池")
best_any = TAB.groupby("股票池")["通过"].sum()
summ = {"sample": [str(sig[T0].date()), str(sig[-1].date()), int(T - T0)], "n_configs": int(len(TAB) / len(POOLS)), "marginal": {d: m.reset_index().to_dict("records") for d, m in MARG.items()}, "pick": pick, "unified_config": cfg,
        "unified": UNI.reset_index().round(3).to_dict("records"), "old_style": OLD.reset_index().round(3).to_dict("records"), "n_pass_unified": int(UNI["通过"].sum()), "n_pass_old": int(OLD["通过"].sum()),
        "configs_passing_per_pool": best_any.to_dict(), "share_pass_by_criterion": {k: float(TAB[k].mean()) for k in ("回撤≤10", "月胜率≥70", "稳定", "通过")}}
(OUT / "r14_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
key_u = lambda p: (p, cfg["因子数"], cfg["保留比例"], cfg["分层"], cfg["去掉风格"] == "是")  # noqa: E731
pd.DataFrame({f"{p}|统一配置": REL[key_u(p)] for p in POOLS} | {f"{p}|原做法": REL[(p, 40, 0.33, "不分层", False)] for p in POOLS}).round(5).to_csv(OUT / "relative_nav.csv", encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(2, 5, figsize=(22, 9.5))
for ax, p in zip(axes.ravel(), POOLS):
    vo, vu = REL[(p, 40, 0.33, "不分层", False)], REL[key_u(p)]
    ax.plot(vo.index, vo, color="#9aa1a9", lw=1.5, ls="--", label="原做法 (取头部三分之一)")
    ax.plot(vu.index, vu, color="#1baf7a" if UNI.loc[p, "通过"] else "#eb6834", lw=2.4, label="统一配置")
    ax.axhline(1, color="#14181d", lw=0.8); ax.grid(alpha=0.25)
    u = UNI.loc[p]
    ax.set_title(f"{p}: {'通过' if u['通过'] else '未过'}\n每年 {u['年化相对%']:+.1f}% · 回撤 {u['相对最大回撤%']:.1f}% · 月胜率 {u['月胜率%']:.0f}%", fontsize=10.5, loc="left")
    if p == list(POOLS)[0]:
        ax.legend(fontsize=8.5, frameon=False, loc="upper left")
fig.suptitle(f"增强 ÷ 基准 的相对净值 (扣费后): 统一配置 = {cfg['分层']} · {'合成分去掉风格' if cfg['去掉风格'] == '是' else '原始合成分'} · 每层保留 {cfg['保留比例']} · {cfg['因子数']} 个因子", fontsize=13, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(OUT / "stable_enhance.png", dpi=115)
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 30)
for d, m in MARG.items():
    print(f"—— {d} ——"); print(m.to_string())
print("各维度取:", json.dumps(pick, ensure_ascii=False)); print("统一配置:", cfg)
show = ["年化相对%", "相对最大回撤%", "月胜率%", "年胜率%", "跑输的年份", "直线拟合优度", "最长水下月数", "相对跟踪误差%", "信息比率", "月均换手%", "通过"]
print(UNI[show].round(2).to_string()); print("原做法:"); print(OLD[show].round(2).to_string())
print("各标准的通过比例 (全部 540 个):", summ["share_pass_by_criterion"]); print("每个池有多少种组合通过:", best_any.to_dict())
print("DONE")

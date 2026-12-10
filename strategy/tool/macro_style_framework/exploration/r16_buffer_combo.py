"""r16 (SPEC.4.27): 换手缓冲 (0 / 0.25 / 0.5) + 组合层 (五风格等权 / 过去 12 个月最强的 2 个) + 全市场池。
构造与因子同 r15 的统一配置: 全市场评估的原始有效性、t 值加权、40 个因子; 行业 × 市值分层; 合成分去掉风格; 每层保留三分之二。"""
from __future__ import annotations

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
OUT = BASE / "r16" / "results"
OUT.mkdir(parents=True, exist_ok=True)
C = PL.Ctx(); FA = EL.Factors()
T, n, T0, KEEP, NF = C.T, C.n, EL.T0, 2 / 3, 40
U, MV, RET, sig, cols = C.U, C.MV, C.RET, C.sig, C.cols
a = MatrixAdapter()


RQ_MEMBER = {"hs300": "000300", "csi500": "000905", "csi1000": "000852"}


def member(name):
    m = a.get_matrix(f"gild_cn_eq_stock_universe_1d_{name}_member")
    if m.index.nlevels > 1:
        m = m.droplevel([x for x in m.index.names if x != m.index.names[-1]])
    if PL.L.LIVE:                                                        # 延伸模式 (SPEC.4.30): 聚源成分表最后一日之后用米筐同一指数的成分表接上
        e = a.get_matrix(f"ricequant_cn_eq_stock_universe_1d_index_{RQ_MEMBER[name]}_xshg_member")
        if e.index.nlevels > 1:
            e = e.droplevel([x for x in e.index.names if x != e.index.names[-1]])
        m = pd.concat([m, e.loc[e.index > m.index.max()]]).sort_index()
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
          "高股息池": ((dy.ge(dy.quantile(0.80, axis=1), axis=0) & C.P["univ"]).values, "mv"), "科技池": (np.isin(ind, [801080, 801750, 801770, 801760]) & U, "mv"), "全市场": (U, "mv")}
SZ = np.stack([np.nan_to_num(C.S5[s].values.astype(float)) for s in STY], axis=2)
IC = dict(np.load(BASE / "r12" / "results" / "domain_ic.npz"))["all"]
SEL = {}
for t in range(T0, T):
    ts = FA.tstat(IC, t); cand = np.flatnonzero(np.abs(np.nan_to_num(ts)) >= EL.T_MIN)
    cand = cand[np.argsort(-np.abs(ts[cand]), kind="stable")][:NF]; SEL[t] = (cand, ts[cand])


def metrics(net, bnet, turn=None):
    x = (np.log1p(net) - np.log1p(bnet)).dropna()
    v = np.exp(x.cumsum()); peak = np.maximum.accumulate(np.maximum(v.values, 1.0))
    yr = x.groupby(x.index.year).sum(); longest = cur = 0
    for u in (v.values < peak):
        cur = cur + 1 if u else 0; longest = max(longest, cur)
    m = {"年化相对%": float(x.mean() * 1200), "相对最大回撤%": float((v.values / peak - 1).min() * 100), "月胜率%": float((x > 0).mean() * 100), "年胜率%": float((yr > 0).mean() * 100), "跑输的年份": int((yr < 0).sum()),
         "直线拟合优度": float(np.corrcoef(np.arange(len(v)), np.log(v.values))[0, 1] ** 2), "最长水下月数": int(longest), "相对跟踪误差%": float(x.std() * np.sqrt(12) * 100), "信息比率": float(x.mean() / x.std() * np.sqrt(12))}
    if turn is not None:
        m["月均换手%"] = float(turn.iloc[1:].mean() * 100)
    m["回撤≤10"], m["月胜率≥70"] = m["相对最大回撤%"] >= -10, m["月胜率%"] >= 70
    m["稳定"] = bool(m["直线拟合优度"] >= 0.90 and m["跑输的年份"] == 0); m["通过"] = bool(m["回撤≤10"] and m["月胜率≥70"] and m["稳定"])
    return m, v


rows, REL, WKEEP, BKEEP = [], {}, {}, {}
for pname, (pool, scheme) in POOLS.items():
    Wb = np.zeros((T, n), dtype=np.float32); pre = {}
    for t in range(T0, T):
        idx = np.flatnonzero(pool[t])
        if len(idx) < 30:
            continue
        w = np.sqrt(MV[t, idx]) if scheme == "sqrt_mv" else MV[t, idx]; b = w / w.sum(); Wb[t, idx] = b
        X = np.column_stack([np.ones(len(idx)), np.log(MV[t, idx]), SZ[t, idx]] + [(ind[t, idx] == c).astype(float) for c in np.unique(ind[t, idx])[1:]])
        fidx, ts = SEL[t]
        R = FA.R[fidx, t][:, idx].astype(np.float32); ok = ~np.isnan(R); R0 = np.where(ok, R, 0.5)
        Rr = R0 - (R0 @ X) @ np.linalg.pinv(X.T @ X) @ X.T
        sc = (Rr * ts[:, None]).sum(axis=0) / np.abs(ts).sum()
        g = ind[t, idx] * 10 + pd.qcut(pd.Series(MV[t, idx]).rank(method="first"), 3, labels=False).values
        pre[t] = (idx, b, g, sc)
    base = C.run(Wb, T0); BKEEP[pname] = (Wb, base)
    for buf in (0.0, 0.25, 0.5):
        W = np.zeros((T, n), dtype=np.float32); held = np.zeros(n, dtype=bool)
        for t, (idx, b, g, sc) in pre.items():
            d = pd.DataFrame({"g": g, "s": sc, "b": b, "h": held[idx]})
            d["rk"] = d.groupby("g")["s"].rank(ascending=False, method="first"); d["k"] = np.maximum(1, np.round(d.groupby("g")["s"].transform("size") * KEEP))
            stay = d["h"] & (d["rk"] <= d["k"] * (1 + buf))                          # 已持有且名次仍在缓冲带内 → 继续持有
            d["pri"] = np.where(stay, -1.0, d["rk"])                                  # 续持的排最前, 其余按名次补足名额
            d["rk2"] = d.groupby("g")["pri"].rank(method="first")
            kept = d["rk2"] <= d["k"]
            gw = d.groupby("g")["b"].transform("sum"); kw = d["b"].where(kept, 0.0); ks = kw.groupby(d["g"]).transform("sum")
            W[t, idx] = (gw * kw / ks).values
            held[:] = False; held[idx[kept.values]] = True
        r = C.run(W, T0); m, v = metrics(r["net"], base["net"], r["turn"])
        m["扣费前年化相对%"] = float((np.log1p(r["gross"]) - np.log1p(base["gross"])).mean() * 1200); m["基准月均换手%"] = float(base["turn"].iloc[1:].mean() * 100)
        rows.append({"股票池": pname, "缓冲": buf, **m}); REL[(pname, buf)] = pd.Series(v.values, index=C.exit[T0:][-len(v):]); WKEEP[(pname, buf)] = W
    print(pname, "done", flush=True)
TAB = pd.DataFrame(rows)
TAB.round(3).to_csv(OUT / "buffer_grid.csv", index=False, encoding="utf-8")
MARG = TAB.groupby("缓冲")[["年化相对%", "相对最大回撤%", "月胜率%", "信息比率", "月均换手%", "直线拟合优度", "跑输的年份"]].mean().round(3)
buf_pick = 0.25 if PL.L.LIVE else float(MARG["信息比率"].idxmax())          # 延伸模式沿用冻结样本定下的缓冲档, 不重新选
UNI = TAB[TAB["缓冲"] == buf_pick].set_index("股票池")
# 组合层
d = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
cal = (1 + d).groupby(pd.Grouper(freq="ME")).prod() - 1
lx = np.log1p(cal[STY]).sub(np.log1p(cal["bench"]), axis=0)
lx.index = [sig[sig <= i][-1] if (sig <= i).any() else i for i in lx.index]
m12 = lx[~lx.index.duplicated()].reindex(sig).rolling(12).sum()
A_ew = np.full((T, 5), 0.2); A_m12 = np.zeros((T, 5))
for t in range(T0, T):
    A_m12[t, np.argsort(m12.iloc[t].values)[-2:]] = 0.5
combo, CREL = [], {}
for nm, A in (("五风格等权", A_ew), ("过去 12 个月最强的 2 个", A_m12)):
    Wp = np.zeros((T, n), dtype=np.float32); We = np.zeros((T, n), dtype=np.float32)
    for j, s in enumerate(STY):
        Wp += A[:, j][:, None].astype(np.float32) * BKEEP[f"{CN[s]}指数成分"][0]; We += A[:, j][:, None].astype(np.float32) * WKEEP[(f"{CN[s]}指数成分", buf_pick)]
    p, e = C.run(Wp, T0), C.run(We, T0)
    m, v = metrics(e["net"], p["net"], e["turn"])
    pb, eb = PL.perf(p["net"], C.bench.iloc[T0:]), PL.perf(e["net"], C.bench.iloc[T0:])
    combo.append({"配法": nm, **m, "未增强: 对中证全指超额%": pb["年化超额%"], "未增强: 超额最大回撤%": pb["超额最大回撤%"], "增强后: 对中证全指超额%": eb["年化超额%"], "增强后: 超额最大回撤%": eb["超额最大回撤%"],
                  "增强后: 对中证全指信息比率": eb["信息比率"]})
    CREL[nm] = pd.Series(v.values, index=C.exit[T0:][-len(v):])
CT = pd.DataFrame(combo)
x5 = pd.DataFrame({CN[s]: np.log(REL[(f"{CN[s]}指数成分", buf_pick)]).diff() for s in STY}).dropna()
corr5 = x5.corr()
summ = {"buffer_marginal": MARG.reset_index().to_dict("records"), "buffer_pick": buf_pick, "pools": UNI.reset_index().round(3).to_dict("records"), "n_two_numeric": int((UNI["回撤≤10"] & UNI["月胜率≥70"]).sum()),
        "n_all_three": int(UNI["通过"].sum()), "combo": CT.round(3).to_dict("records"), "sleeve_excess_corr_mean": float(corr5.values[np.triu_indices(5, 1)].mean()), "sleeve_excess_corr": corr5.round(2).to_dict()}
(OUT / "r16_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=lambda v: float(v) if isinstance(v, (np.floating, np.integer)) else (bool(v) if isinstance(v, np.bool_) else str(v))), encoding="utf-8")
pd.DataFrame({f"{p}|缓冲{b}": v for (p, b), v in REL.items()} | {f"组合|{k}": v for k, v in CREL.items()}).round(5).to_csv(OUT / "relative_nav.csv", encoding="utf-8")
if PL.L.LIVE:                                                            # 延伸模式另存逐期净收益 (基准池 / 增强后), 供「走到今天」的净值汇报
    NR = {f"{p}|基准": BKEEP[p][1]["net"] for p in POOLS} | {f"{p}|增强": C.run(WKEEP[(p, buf_pick)], T0)["net"] for p in POOLS}
    NR["中证全指全收益"] = C.bench.iloc[T0:]
    pd.DataFrame(NR).round(6).to_csv(OUT / "net_returns.csv", encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(3, 5, figsize=(22, 13.5))
axs = axes.ravel()
for ax, p in zip(axs, POOLS):
    u = UNI.loc[p]; two = bool(u["回撤≤10"] and u["月胜率≥70"])
    v0 = REL[(p, 0.0)]; ax.plot(v0.index, v0, color="#9aa1a9", lw=1.4, ls="--", label="不加缓冲")
    v1 = REL[(p, buf_pick)]; ax.plot(v1.index, v1, color="#1baf7a" if two else "#eb6834", lw=2.5, label=f"缓冲 {buf_pick}")
    ax.axhline(1, color="#14181d", lw=0.8); ax.grid(alpha=0.25)
    ax.set_title(f"{p}: {'回撤与胜率都过' if two else '未过'}\n每年 {u['年化相对%']:+.1f}% · 回撤 {u['相对最大回撤%']:.1f}% · 月胜率 {u['月胜率%']:.0f}% · 跑输 {int(u['跑输的年份'])} 年", fontsize=10.5, loc="left")
    if p == list(POOLS)[0]:
        ax.legend(fontsize=8.5, frameon=False, loc="upper left")
for ax, (nm, v) in zip(axs[11:13], CREL.items()):
    u = CT.set_index("配法").loc[nm]; two = bool(u["回撤≤10"] and u["月胜率≥70"])
    ax.plot(v.index, v, color="#1baf7a" if two else "#eb6834", lw=2.6); ax.axhline(1, color="#14181d", lw=0.8); ax.grid(alpha=0.25)
    ax.set_title(f"组合 · {nm}: {'回撤与胜率都过' if two else '未过'}\n每年 {u['年化相对%']:+.1f}% · 回撤 {u['相对最大回撤%']:.1f}% · 月胜率 {u['月胜率%']:.0f}% · 跑输 {int(u['跑输的年份'])} 年", fontsize=10.5, loc="left")
for ax in axs[13:]:
    ax.axis("off")
fig.suptitle("增强 ÷ 基准 的相对净值 (扣费后): 行业×市值分层 · 合成分去掉风格 · 每层保留三分之二 · 换手缓冲", fontsize=13.5, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.96)); fig.savefig(OUT / "buffer_combo.png", dpi=110)
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 30)
print(MARG.to_string()); print("缓冲取:", buf_pick)
show = ["年化相对%", "相对最大回撤%", "月胜率%", "年胜率%", "跑输的年份", "直线拟合优度", "最长水下月数", "相对跟踪误差%", "信息比率", "月均换手%", "基准月均换手%", "扣费前年化相对%", "回撤≤10", "月胜率≥70", "通过"]
print(UNI[show].round(2).to_string())
print(CT.round(2).T.to_string()); print("五个风格增强的相对收益两两相关 (均值):", round(summ["sleeve_excess_corr_mean"], 2))
print("DONE")

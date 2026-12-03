"""r11 之二 (SPEC.4.24): 价值风格的改进候选 —— 纠错 F0、金融业不参与价值打分 K1、归属复核 K5、新特征 V18/V19 (合并判定) 与 V20 (单列)。
其余三个风格的得分固定为现行采用版; 每一步按事前写定的保留规则判定。不改 rounds/r7/results/ 的现行产物。"""
from __future__ import annotations

import json
import math
import pickle
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402
import pool as PL  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

SRC, OUT = L.PROJ / "rounds" / "r7" / "results", L.PROJ / "rounds" / "r11" / "results"
OUT.mkdir(parents=True, exist_ok=True)
K0, WIN, STY, CN = 36, 36, L.STYLES, L.CN
FIN = [801780, 801790, 801190]                                                             # 银行、非银金融、金融服务(旧)
CONSUMER = [801120, 801110, 801150, 801980, 801210, 801200, 801130, 801140, 801880, 801010]
NEW_CN = {"V13n": "类现金资产占比(更正)", "V18": "应收账款占收入", "V19": "销售费用率", "V20": "面向居民的行业"}
NEW_SIGN = {"V13n": 1, "V18": -1, "V19": 1, "V20": 1}
L.DESC_CN.update(NEW_CN); L.DESC_SIGN.update(NEW_SIGN)
P = L.build_cache()
sig, cols, univ, T = P["sig"], P["cols"], P["univ"], len(P["sig"])
U, MV, RET = univ.values, P["mv"].values.astype(float), P["ret"].values.astype(float)
WT, ind = np.sqrt(MV), P["ind"].values
S0 = {s: pd.read_parquet(SRC / f"style_score_{s}.parquet").reindex(index=sig, columns=cols) for s in STY}
SV = {s: S0[s].values.astype(float) for s in STY}


# ════════ 新描述符 (按公告日可见; 流量取近十二个月, 存量取最新已披露季度) ════════
def build_new():
    f = OUT / "new_descriptors.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    a = MatrixAdapter()
    RQ = "ricequant_cn_eq_stock_"
    src = {"cash": RQ + "fin_bs_all_cash_equivalent", "ta": RQ + "fin_bs_all_total_assets", "rev": RQ + "fin_is_all_revenue", "bar": RQ + "fin_bs_all_bill_accts_receivable",
           "ar": RQ + "fin_bs_all_net_accts_receivable", "se": RQ + "fin_is_all_selling_expense"}
    A = {k: L._AsOf(a, n, cols) for k, n in src.items()}
    out = {k: [] for k in ("V13n", "V18", "V19")}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for T_ in sig:
            C = {k: s.advance(T_) for k, s in A.items()}
            g = int(np.flatnonzero((~np.isnan(C["ta"])).any(axis=1)).max())
            rows6 = list(range(g - 5, g + 1))
            ta, rev = C["ta"][rows6], L._ttm_rows(C["rev"], rows6)
            revp = np.where(rev > 0, rev, np.nan)
            out["V13n"].append(L._lastvalid(C["cash"][rows6] / np.where(ta > 0, ta, np.nan)))
            arr = np.where(~np.isnan(C["bar"]), C["bar"], C["ar"])[rows6]
            out["V18"].append(L._lastvalid(np.where(~np.isnan(revp), np.nan_to_num(arr), np.nan) / revp))      # 有收入而无应收记录 → 0
            se = L._ttm_rows(np.where(~np.isnan(C["rev"]), np.nan_to_num(C["se"]), np.nan), rows6)             # 有利润表而销售费用为空 → 0
            out["V19"].append(L._lastvalid(se / revp))
    D = {k: pd.DataFrame(np.array(v, dtype="float32"), index=sig, columns=cols).replace([np.inf, -np.inf], np.nan) for k, v in out.items()}
    f.write_bytes(pickle.dumps(D, protocol=4))
    return D


DN = build_new()
DN["V20"] = pd.DataFrame(np.where(np.isnan(ind), np.nan, np.isin(ind, CONSUMER).astype(float)), index=sig, columns=cols)
fin = pd.DataFrame(np.isin(ind, FIN), index=sig, columns=cols)


def raw_of(k):
    return DN[k] if k in DN else L.get_desc(P, k)


def zmat(k, mask):
    x = raw_of(k)
    if k == "V20":
        xu = x.where(mask); zz = xu.sub(xu.mean(axis=1), axis=0).div(xu.std(axis=1).replace(0, np.nan), axis=0)
    else:
        zz = L.winsor_z(x, mask)
    return (L.DESC_SIGN[k] * zz).values.astype(float)


def wcorr(x, y):
    ok = U & ~np.isnan(x) & ~np.isnan(y) & ~np.isnan(WT)
    ww = np.where(ok, WT, 0); sw_ = ww.sum(1)
    xm, ym = np.where(ok, x * ww, 0).sum(1) / sw_, np.where(ok, y * ww, 0).sum(1) / sw_
    xc, yc = np.where(ok, x - xm[:, None], 0), np.where(ok, y - ym[:, None], 0)
    return (xc * yc * ww).sum(1) / np.sqrt((xc ** 2 * ww).sum(1) * (yc ** 2 * ww).sum(1))


def xcorr(x, y):
    """逐月不加权截面相关的样本外均值。"""
    out = []
    for t in range(K0, T):
        ok = U[t] & ~np.isnan(x[t]) & ~np.isnan(y[t])
        out.append(np.corrcoef(x[t][ok], y[t][ok])[0, 1] if ok.sum() > 50 else np.nan)
    return float(np.nanmean(out))


def w_p1(Zs):
    M = np.stack([wcorr(z, RET) ** 2 for z in Zs], axis=1); W = np.full((T, len(Zs)), 1.0 / len(Zs))
    for t in range(T):
        idx = np.arange(max(0, t - 1 - WIN), t - 1)
        if len(idx) >= 12:
            m = np.nanmean(M[idx], axis=0)
            if np.isfinite(m).all() and m.sum() > 0:
                W[t] = m / m.sum()
    return W


def pooled(Zs, W=None):
    Zs = np.stack(Zs); Wt = np.ones((len(Zs), T)) if W is None else W.T
    ok = ~np.isnan(Zs)
    num, den = np.where(ok, Zs * Wt[:, :, None], 0).sum(0), np.where(ok, Wt[:, :, None], 0).sum(0)
    raw = np.where((den > 1e-12) & (ok.sum(0) >= math.ceil(len(Zs) / 3)), num / np.where(den > 1e-12, den, 1), np.nan)
    return raw


def value_score(ks, mask):
    Zs = [zmat(k, mask) for k in ks]
    W = w_p1(Zs)
    return L._standardize(pd.DataFrame(pooled(Zs, W), index=sig, columns=cols), univ, P["mv"]), W, Zs


def wls(y, X, w):
    sw_ = np.sqrt(w)
    b, *_ = np.linalg.lstsq(X * sw_[:, None], y * sw_, rcond=None)
    res = y - X @ b
    return b, 1 - np.sum(w * res ** 2) / np.sum(w * (y - np.average(y, weights=w)) ** 2)


def slice_panel(k0):
    Q = dict(P)
    for key in ("sig", "entry", "exit"):
        Q[key] = P[key][k0:]
    for key in ("univ", "mv", "ret", "dlnpb", "ind"):
        Q[key] = P[key].iloc[k0:]
    Q["B"] = {k: v.iloc[k0:] for k, v in P["B"].items()}
    return Q


E = L.Engine(slice_panel(K0))
SERIES = {}


def evaluate(name, ks, mask):
    V, W, Zs = value_score(ks, mask)
    v = V.values.astype(float)
    S = {**S0, "valq": V}
    res = E.evaluate({s: S[s].iloc[K0:] for s in STY}, "ind")
    m = res["metrics"]
    single, uniq, un = [], [], []
    for t in range(K0, T):
        ok = U[t] & ~np.isnan(RET[t]) & ~np.isnan(WT[t]) & ~np.isnan(v[t]) & np.all([~np.isnan(SV[s][t]) for s in STY], axis=0)
        y, w, one = RET[t][ok], WT[t][ok], np.ones((int(ok.sum()), 1))
        X3 = np.column_stack([SV[s][t][ok] for s in STY if s != "valq"])
        single.append(wls(y, np.hstack([one, v[t][ok][:, None]]), w)[1])
        uniq.append(wls(y, np.hstack([one, X3, v[t][ok][:, None]]), w)[1] - wls(y, np.hstack([one, X3]), w)[1])
        Zt = np.column_stack([np.nan_to_num(z[t][ok]) for z in Zs])
        r_un = wls(y, np.hstack([one, Zt]), w)[1]
        un.append(1 - (1 - r_un) * (ok.sum() - 1) / (ok.sum() - len(ks) - 1))
    pk = res["picks"]["valq"]
    bank, cons = [], []
    for j, p in enumerate(pk):
        t = K0 + j
        w = np.sqrt(MV[t, p]); w = w / w.sum()
        bank.append(w[np.isin(ind[t, p], FIN)].sum()); cons.append(w[np.isin(ind[t, p], CONSUMER)].sum())
    pc = {k: v_ for k, v_ in m["pair_corr"].items() if "价值" in k}
    SERIES[name] = {"single": pd.Series(single, index=sig[K0:]), "idx": res["idx"]["valq"], "score": V, "weights": pd.DataFrame(W, index=sig, columns=[L.DESC_CN[k] for k in ks])}
    return {"版本": name, "特征个数": len(ks), "价值单独解释比例%": float(np.mean(single) * 100), "价值独有贡献%": float(np.mean(uniq) * 100),
            "原料上限%": float(np.mean(un) * 100), "合成保留比例": float(np.mean(single) / np.mean(un)),
            "价值与其余风格月超额相关(最大绝对值)": float(max(abs(x) for x in pc.values())), **{f"月超额相关 {k}": v_ for k, v_ in pc.items()},
            "得分截面相关 价值×低波红利": xcorr(v, SV["lvd"]), "截面解释力比": m["c1_xs_ratio"], "宽基": m["c2_broad_median"], "行业": m["c3_sw_median"],
            "行业归属": m["c6_industry_hits"], "阶段命中": m["c7_stage_hit"], "阶段总数": m["c7_stage_total"], "未命中": "；".join(m["stage_miss"]),
            "中证消费锚": m["anchors"]["价值"].get("中证消费"), "价值里金融业占比%": float(np.mean(bank) * 100), "价值里消费类占比%": float(np.mean(cons) * 100),
            "价值年化超额%": m["perf"]["价值"]["年化超额"], "价值超额最大回撤%": m["perf"]["价值"]["超额最大回撤"]}


def keep(prev, cur):
    a = cur["价值单独解释比例%"] >= prev["价值单独解释比例%"] - 0.02 and cur["价值独有贡献%"] >= prev["价值独有贡献%"] - 0.02
    b = cur["价值与其余风格月超额相关(最大绝对值)"] <= prev["价值与其余风格月超额相关(最大绝对值)"] + 0.01
    c = (cur["截面解释力比"] >= prev["截面解释力比"] - 0.005 and cur["宽基"] >= prev["宽基"] - 0.005 and cur["行业归属"] == 6 and cur["阶段命中"] >= prev["阶段命中"])
    d = (cur["价值单独解释比例%"] >= prev["价值单独解释比例%"] + 0.05) or (cur["价值与其余风格月超额相关(最大绝对值)"] <= prev["价值与其余风格月超额相关(最大绝对值)"] - 0.02)
    return {"a 解释力不降": bool(a), "b 相关不升": bool(b), "c 整体不退": bool(c), "d 有实质改善": bool(d), "保留": bool(a and b and c and d)}


ALL, NOFIN = univ, univ & ~fin
POOL0 = list(PL.POOL_ADOPTED["valq"])
rows, verdict = [], {}
r0 = evaluate("0 现行采用版", POOL0, ALL)
chk = float(np.nanmax(np.abs(SERIES["0 现行采用版"]["score"].values - SV["valq"])))
print(f"[核对] 重算的现行价值得分与已落盘的最大差 = {chk:.2e}", flush=True)
rows.append(r0)
POOL1 = [("V13n" if k == "V13" else k) for k in POOL0]
r1 = evaluate("1 纠错: 类现金资产占比", POOL1, ALL); rows.append(r1); verdict[r1["版本"]] = {"保留": True, "说明": "纠错, 不受规则约束"}
base, base_pool, base_mask = r1, POOL1, ALL
r2 = evaluate("2 金融业不参与价值打分", POOL1, NOFIN); rows.append(r2); verdict[r2["版本"]] = keep(base, r2)
if verdict[r2["版本"]]["保留"]:
    base, base_mask = r2, NOFIN
print(pd.DataFrame(rows)[["版本", "价值单独解释比例%", "价值独有贡献%", "价值与其余风格月超额相关(最大绝对值)", "截面解释力比", "宽基", "阶段命中", "价值里金融业占比%"]].round(3).to_string(index=False), flush=True)

# ── K5 归属复核 (在当前保留的版本上) ──
Zb = {k: zmat(k, base_mask) for k in base_pool}
att = []
for k in base_pool:
    loo = pooled([Zb[j] for j in base_pool if j != k])
    own = xcorr(Zb[k], loo)
    oth = {s: xcorr(Zb[k], SV[s]) for s in STY if s != "valq"}
    att.append({"编号": k, "特征": L.DESC_CN[k], "与其余价值特征合成的相关": own, **{f"与{CN[s]}得分相关": v for s, v in oth.items()}, "归属成立": bool(own > 0 and own > max(oth.values()))})
ATT = pd.DataFrame(att)
ATT.round(3).to_csv(OUT / "k5_attribution.csv", index=False, encoding="utf-8")
print("\n[K5 归属复核]\n", ATT.round(2).to_string(index=False), flush=True)
POOL3 = [k for k in base_pool if bool(ATT.set_index("编号").at[k, "归属成立"])]
r3 = evaluate("3 归属复核后的池", POOL3, base_mask); rows.append(r3); verdict[r3["版本"]] = keep(base, r3)
if verdict[r3["版本"]]["保留"]:
    base, base_pool = r3, POOL3

# ── 新特征的入池研究 (在当前保留的版本上) ──
vb = SERIES[base["版本"]]["score"].values.astype(float)
XS4 = np.stack([vb if s == "valq" else SV[s] for s in STY], axis=2)
study = []
for k in ("V18", "V19", "V20"):
    z = zmat(k, base_mask)
    cov = {y: float((~np.isnan(raw_of(k).where(base_mask).values[t_]) & base_mask.values[t_]).sum() / base_mask.values[t_].sum())
           for y, t_ in (("2013", sig.get_indexer([pd.Timestamp("2013-06-30")], method="ffill")[0]), ("2025", sig.get_indexer([pd.Timestamp("2025-06-30")], method="ffill")[0]))}
    corr = {s: xcorr(z, vb if s == "valq" else SV[s]) for s in STY}
    one_r2, inc = [], []
    for t in range(K0, T):
        ok = U[t] & ~np.isnan(RET[t]) & ~np.isnan(z[t]) & ~np.isnan(XS4[t]).any(axis=1)
        y, w, one = RET[t][ok], WT[t][ok], np.ones((int(ok.sum()), 1))
        one_r2.append(wls(y, np.hstack([one, z[t][ok][:, None]]), w)[1])
        inc.append(wls(y, np.hstack([one, XS4[t][ok], z[t][ok][:, None]]), w)[1] - wls(y, np.hstack([one, XS4[t][ok]]), w)[1])
    own, other = corr["valq"], max(v for s, v in corr.items() if s != "valq")
    study.append({"编号": k, "特征": L.DESC_CN[k], "方向": "+" if L.DESC_SIGN[k] > 0 else "−", "覆盖率2013": cov["2013"], "覆盖率2025": cov["2025"],
                  **{f"与{CN[s]}得分相关": v for s, v in corr.items()}, "归属成立": bool(own > 0 and own > other),
                  "单独解释比例%": float(np.mean(one_r2) * 100), "在四风格之上的增量%": float(np.mean(inc) * 100)})
STUDY = pd.DataFrame(study)
STUDY.round(3).to_csv(OUT / "new_feature_study.csv", index=False, encoding="utf-8")
print("\n[新特征入池研究]\n", STUDY.round(3).to_string(index=False), flush=True)
adm = [k for k in ("V18", "V19") if bool(STUDY.set_index("编号").at[k, "归属成立"])]
if adm:
    r4 = evaluate("4 加入 " + "、".join(L.DESC_CN[k] for k in adm), base_pool + adm, base_mask); rows.append(r4); verdict[r4["版本"]] = keep(base, r4)
    if len(adm) == 2:
        for k in adm:
            rr = evaluate(f"4′ 只加 {L.DESC_CN[k]} (参考)", base_pool + [k], base_mask); rows.append(rr); verdict[rr["版本"]] = {**keep(base, rr), "说明": "参考, 不参与接续"}
    if verdict[r4["版本"]]["保留"]:
        base, base_pool = r4, base_pool + adm
FINAL, FINAL_POOL = base["版本"], list(base_pool)
r5 = evaluate("5 再加 面向居民的行业 (单列)", base_pool + ["V20"], base_mask); rows.append(r5); verdict[r5["版本"]] = {**keep(base, r5), "说明": "单列, 采用与否由用户定"}

# ── 参考组合 (不在规则链内; 规则链里没被保留的候选互相叠加后的样子, 供用户权衡) ──
Zn = {k: zmat(k, NOFIN) for k in POOL1}
att_n = []
for k in POOL1:
    own = xcorr(Zn[k], pooled([Zn[j] for j in POOL1 if j != k])); oth = max(xcorr(Zn[k], SV[s]) for s in STY if s != "valq")
    att_n.append({"编号": k, "特征": L.DESC_CN[k], "与其余价值特征合成的相关": own, "与其余三风格得分相关的最大值": oth, "归属成立": bool(own > 0 and own > oth)})
ATT_N = pd.DataFrame(att_n)
ATT_N.round(3).to_csv(OUT / "k5_attribution_nofin.csv", index=False, encoding="utf-8")
POOL3N = [k for k in POOL1 if bool(ATT_N.set_index("编号").at[k, "归属成立"])]
print("\n[参考: 去掉金融业后的归属复核]\n", ATT_N.round(2).to_string(index=False), flush=True)
REFS = [("参考A 归属复核 + 销售费用率", POOL3 + ["V19"], ALL), ("参考B 金融业不参与 + 归属复核", POOL3N, NOFIN),
        ("参考C 金融业不参与 + 归属复核 + 销售费用率", POOL3N + ["V19"], NOFIN)]
for nm, ks, mk in REFS:
    rr = evaluate(nm, ks, mk); rows.append(rr); verdict[nm] = {"说明": "参考组合, 不在规则链内", **{k: v for k, v in keep(r1, rr).items() if k != "保留"}}

TAB = pd.DataFrame(rows)
TAB.round(4).to_csv(OUT / "value_candidates_chain.csv", index=False, encoding="utf-8")
SERIES[FINAL]["score"].astype("float32").to_parquet(OUT / "style_score_valq_candidate.parquet")
SERIES[FINAL]["weights"].round(4).to_csv(OUT / "valq_candidate_feature_weights.csv", encoding="utf-8")
wf = SERIES[FINAL]["weights"].iloc[K0:].mean().sort_values(ascending=False)

# ── 图 ──
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
N0, N3, NC = "0 现行采用版", "3 归属复核后的池", "参考C 金融业不参与 + 归属复核 + 销售费用率"
C = {N0: "#7a838d", N3: "#2a78d6", NC: "#eb6834"}
LAB = {N0: "0 现行采用版", N3: "3 纠错 + 归属复核", NC: "参考C 金融业不参与 + 归属复核 + 销售费用率"}
show = [N0, N3, NC]
fig, axes = plt.subplots(2, 2, figsize=(15, 9.6))
ax = axes[0, 0]
bm = E.bench
for nm in show:
    rel = ((1 + SERIES[nm]["idx"]).cumprod() / (1 + bm).cumprod())
    ax.plot(rel.index, rel, color=C[nm], lw=1.8, label=LAB[nm])
cons_idx = E.P["idx_px"].reindex(bm.index)["000932.XSHG"] if "000932.XSHG" in E.P["idx_px"].columns else None
if cons_idx is not None:
    ref = E.P["idx_px"].reindex(bm.index)["000985.XSHG"]
    rr_ = (cons_idx / cons_idx.iloc[0]) / (ref / ref.iloc[0])
    ax.plot(rr_.index, rr_, color="#14181d", lw=1.2, ls="--", label="中证消费 ÷ 中证全指 (价格指数, 参照)")
ax.axhline(1, color="#b9bec4", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper left")
ax.set_title("价值指数相对中证全指的净值 (2013-01 = 1; 纸面组合)", fontsize=11, loc="left")
ax = axes[0, 1]
for nm in show:
    y = SERIES[nm]["single"].rolling(12).mean() * 100
    ax.plot(y.index, y, color=C[nm], lw=1.8, label=LAB[nm])
ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper right")
ax.set_title("价值得分单独的截面解释比例 (%, 滚动 12 个月均值)", fontsize=11, loc="left")
ax = axes[1, 0]
names = [r["版本"] for r in rows if "′" not in r["版本"]]
x = np.arange(len(names))
tb = TAB.set_index("版本")
ax.bar(x - 0.2, tb.loc[names, "价值单独解释比例%"], width=0.38, color="#2a78d6", label="单独解释比例 %", edgecolor="white")
ax.bar(x + 0.2, tb.loc[names, "价值独有贡献%"], width=0.38, color="#eda100", label="独有贡献 % (去掉价值后四风格的损失)", edgecolor="white")
for i, nm in enumerate(names):
    ax.text(i - 0.2, tb.at[nm, "价值单独解释比例%"] + 0.03, f"{tb.at[nm, '价值单独解释比例%']:.2f}", ha="center", fontsize=8.5)
    ax.text(i + 0.2, tb.at[nm, "价值独有贡献%"] + 0.03, f"{tb.at[nm, '价值独有贡献%']:.2f}", ha="center", fontsize=8.5)
ax.set_xticks(x); ax.set_xticklabels([n.split(" ")[0] for n in names], fontsize=9)
ax.grid(alpha=0.25, axis="y"); ax.legend(fontsize=9, frameon=False, loc="upper left"); ax.set_ylim(0, max(tb.loc[names, "价值单独解释比例%"].max() * 1.3, 1))
ax.set_title("各版本下价值的解释力 (0–5 为规则链, 参考A–C 为叠加组合)", fontsize=11, loc="left")
ax = axes[1, 1]
ax.bar(x - 0.27, tb.loc[names, "价值里金融业占比%"], width=0.26, color="#7a838d", label="价值成分里金融业占比 %", edgecolor="white")
ax.bar(x, tb.loc[names, "价值里消费类占比%"], width=0.26, color="#1baf7a", label="价值成分里消费类行业占比 %", edgecolor="white")
ax.bar(x + 0.27, tb.loc[names, "价值与其余风格月超额相关(最大绝对值)"] * 100, width=0.26, color="#2a78d6", label="价值与其余风格月超额相关的最大绝对值 ×100", edgecolor="white")
ax.set_xticks(x); ax.set_xticklabels([n.split(" ")[0] for n in names]); ax.grid(alpha=0.25, axis="y"); ax.legend(fontsize=9, frameon=False, loc="upper left")
ax.set_ylim(0, 100); ax.set_title("各版本下价值的成分与相关", fontsize=11, loc="left")
fig.suptitle("价值风格的改进候选 (样本外 2013-01 ~ 2026-06)", fontsize=13, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97))
fig.savefig(OUT / "value_candidates.png", dpi=130)

(OUT / "r11_summary.json").write_text(json.dumps({"chain": TAB.to_dict("records"), "verdict": verdict, "final": FINAL, "final_pool": [L.DESC_CN[k] for k in FINAL_POOL],
                                                  "attribution": ATT.to_dict("records"), "new_feature_study": STUDY.to_dict("records"),
                                                  "final_weights_oos_mean": wf.round(4).to_dict()}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 40); pd.set_option("display.max_colwidth", 120)
print("\n[逐步结果]\n", TAB.drop(columns=["未命中"]).round(3).T.to_string())
print("\n[未命中]"); [print(" ", r["版本"], "→", r["未命中"]) for r in rows]
print("\n[判定]"); [print(" ", k, v) for k, v in verdict.items()]
print("\n按规则走完的版本:", FINAL, "| 池:", [L.DESC_CN[k] for k in FINAL_POOL])
print("该版本的样本外平均权重:", wf.round(3).to_dict())
print("DONE")

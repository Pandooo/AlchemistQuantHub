"""价值风格检验的共用部件 (从 r11b 的前半段抽出, 口径不变; r11b 本身保持原样作为第十一轮的记录)。
原说明: r11 之二 (SPEC.4.24): 价值风格的改进候选 —— 纠错 F0、金融业不参与价值打分 K1、归属复核 K5、新特征 V18/V19 (合并判定) 与 V20 (单列)。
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
POOL0 = list(PL.POOL_ADOPTED["valq"])                                                    # 第七轮采用版的 14 个
POOL1 = [("V13n" if k == "V13" else k) for k in POOL0]                                   # 纠错后
POOL3 = [k for k in POOL1 if k not in ("V5", "V6", "V10", "V11")]                        # 归属复核后 (SPEC.4.26 用户裁定), 10 个
POOL_V3 = POOL3 + ["V16"]                                                               # ★ 现行采用版第三版 (SPEC.4.32): 加入自由现金流占总资产; 配 NOFIN

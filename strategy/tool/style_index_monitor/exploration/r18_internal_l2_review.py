"""第十八轮 (诊断, 不改现行产物): 内部风格打分脚本 (l2_scores.py) 与复现手册第 5 节的差异, 在我们的数据上量化。
差异: 甲 成长少了「在建工程占比」; 乙 合成时除以有值特征个数, 而不是按有值特征的权重重新归一;
丙 每个特征要求窗口内至少 12 期解释力, 有一个不足就整组等权; 丁 大市值也去极值 (另测)。
对每个风格比: 与现行得分的逐月秩相关、全 A 前 40% 重合度、风格指数成分重合度与指数月收益差。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/style_index_monitor/exploration/r18_internal_l2_review.py"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pool as PO  # noqa: E402
import style_lib as L  # noqa: E402
import value_lib as V  # noqa: E402

OUT = L.PROJ / "rounds" / "r18" / "results"; OUT.mkdir(parents=True, exist_ok=True)
P = L.add_pool_descriptors(V.P); V.P = P; sig, cols, T = V.sig, V.cols, V.T
U, MV, RET, univ = V.U, V.MV, V.RET, V.univ
R12 = L.PROJ / "rounds" / "r12" / "results"
E = L.Engine(P); POOLM = np.asarray(E.pool)
FEATS = {"lvd": PO.POOL_ADOPTED["lvd"], "micro": PO.POOL_ADOPTED["micro"], "valq": list(V.POOL_V3) if hasattr(V, "POOL_V3") else None, "growth": PO.POOL_ADOPTED["growth"]}
assert FEATS["valq"] is not None and "G8" in FEATS["growth"]
MASK = {s: (univ & ~V.fin) if s == "valq" else univ for s in FEATS}
WIN = 36


def weights(Zs, rule):
    M = np.stack([V.wcorr(z, RET) ** 2 for z in Zs], axis=1); W = np.full((T, len(Zs)), 1.0 / len(Zs))
    for t in range(T):
        idx = np.arange(max(0, t - 1 - WIN), t - 1)
        if len(idx) < 12:
            continue
        blk = M[idx]
        if rule == "内部" and ((~np.isnan(blk)).sum(axis=0) < 12).any():
            continue
        m = np.nanmean(blk, axis=0)
        if np.isfinite(m).all() and m.sum() > 0:
            W[t] = m / m.sum()
    return W


def pooled(Zs, W, rule):
    Zs = np.stack(Zs); Wt = W.T[:, :, None]; ok = ~np.isnan(Zs)
    num = np.where(ok, Zs * Wt, 0).sum(0)
    den = np.where(ok, Wt, 0).sum(0) if rule == "手册" else ok.sum(0) / Zs.shape[0]      # 内部: Σ有值 w·z ÷ 有值个数 (再整体乘特征数, 只差一个常数)
    return np.where((den > 1e-12) & (ok.sum(0) >= math.ceil(len(Zs) / 3)), num / np.where(den > 1e-12, den, 1), np.nan)


def zmat(k, mask):
    """同现行 (style_lib.style_scores): 0/1 特征 (无分析师覆盖、第一大股东国有) 只标准化不去极值。"""
    if k in ("M4", "L9"):
        x = L.get_desc(P, k).where(mask)
        return (L.DESC_SIGN[k] * x.sub(x.mean(axis=1), axis=0).div(x.std(axis=1).replace(0, np.nan), axis=0)).values.astype(float)
    return V.zmat(k, mask)


def score(s, feats, wrule="手册", crule="手册"):
    Zs = [zmat(k, MASK[s]) for k in feats]
    return L._standardize(pd.DataFrame(pooled(Zs, weights(Zs, wrule), crule), index=sig, columns=cols), univ, P["mv"]).values


def rank_corr(a, b, t):
    ok = U[t] & ~np.isnan(a[t]) & ~np.isnan(b[t])
    return pd.Series(a[t][ok]).rank().corr(pd.Series(b[t][ok]).rank()) if ok.sum() > 100 else np.nan


def picks(S, t, frac=None):
    if frac is not None:
        u = np.flatnonzero(U[t]); return set(u[np.argsort(-np.nan_to_num(S[t, u], nan=-9), kind="stable")[:int(len(u) * frac)]])
    p = np.flatnonzero(POOLM[t]); n = max(int(len(p) * 0.1), 20)
    return set(p[np.argsort(-np.nan_to_num(S[t, p], nan=-9), kind="stable")[:n]])


def idx_ret(S, t):
    p = np.array(sorted(picks(S, t))); w = np.sqrt(MV[t, p]); return float((w / w.sum() * np.nan_to_num(RET[t, p])).sum())


def compare(a, b):
    ts = range(V.K0, T - 1)
    rc = np.array([rank_corr(a, b, t) for t in ts]); o40 = np.array([len(picks(a, t, 0.4) & picks(b, t, 0.4)) / max(len(picks(a, t, 0.4)), 1) for t in ts])
    oi = np.array([len(picks(a, t) & picks(b, t)) / len(picks(a, t)) for t in ts])
    ra, rb = np.array([idx_ret(a, t) for t in ts]), np.array([idx_ret(b, t) for t in ts])
    return {"秩相关均值": float(np.nanmean(rc)), "秩相关最低": float(np.nanmin(rc)), "前40%重合": float(o40.mean() * 100), "指数成分重合": float(oi.mean() * 100), "指数成分重合最低": float(oi.min() * 100),
            "指数月收益相关": float(np.corrcoef(ra, rb)[0, 1]), "指数年化差(内部写法−现行)": float((np.log1p(rb) - np.log1p(ra)).mean() * 1200)}


ROWS = []
for s, feats in FEATS.items():
    cur = pd.read_parquet(R12 / f"style_score_{s}.parquet").reindex(index=sig, columns=cols).values
    ours = score(s, feats)
    ROWS.append({"风格": L.CN[s], "变体": "按手册重算 (核对)"} | compare(cur, ours))
    variants = {"乙 合成除以个数": dict(crule="内部"), "丙 权重要求每个特征 12 期": dict(wrule="内部")}
    if s == "growth":
        variants = {"甲 去掉在建工程占比": dict(feats=[k for k in feats if k != "G8"])} | variants
    variants["内部写法 (全部)"] = dict(crule="内部", wrule="内部", feats=[k for k in feats if k != "G8"])
    for nm, kw in variants.items():
        ROWS.append({"风格": L.CN[s], "变体": nm} | compare(cur, score(s, kw.pop("feats", feats), **kw)))
        print(ROWS[-1], flush=True)
# 丁 大市值去极值
big = pd.read_parquet(L.PROJ / "rounds" / "r13" / "results" / "style_score_big.parquet").reindex(index=sig, columns=cols)
bw = L._standardize(L.winsor_z(P["D"]["M1"], univ), univ, P["mv"]).values
ROWS.append({"风格": "大市值", "变体": "丁 大市值也去极值"} | compare(big.values, bw))
TAB = pd.DataFrame(ROWS); TAB.round(3).to_csv(OUT / "internal_l2_review.csv", index=False, encoding="utf-8")
pd.set_option("display.width", 250); print(TAB.round(2).to_string(index=False))
(OUT / "internal_l2_review.json").write_text(json.dumps(TAB.round(3).to_dict("records"), ensure_ascii=False, indent=1), encoding="utf-8")
print("DONE")

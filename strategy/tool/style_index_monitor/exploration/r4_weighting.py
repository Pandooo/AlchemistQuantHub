"""r4 (SPEC.4.10, 0.4.0 事前登记): A 红利加大市值; B 扩展候选池; C 六种特征权重定法的样本外评估。

特征方向始终由经济含义固定、权重非负; 定权重只用当时已实现的持有期收益 (月末 t 用到 t−2 月信号为止)。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/style_index_monitor/exploration/r4_weighting.py
"""
from __future__ import annotations

import json
import math
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

OUT = L.PROJ / "rounds" / "r4" / "results"
OUT.mkdir(parents=True, exist_ok=True)
K0, WIN = 36, 36
STY = L.STYLES
P = L.build_cache()
sig, cols, univ = P["sig"], P["cols"], P["univ"]
T, N = len(sig), len(cols)

# ════════ 候选池扩展 (缓存进 panel.pkl) ════════
if "L10" not in P["D"]:
    a = MatrixAdapter()
    D = P["D"]
    D["L8"], D["L13"] = P["B"]["size"], P["B"]["liquidity"]
    dy = L._mat(a, "ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm", "2004-01-01").reindex(columns=cols)
    dym = dy.resample("ME").last()
    paid = (dym > 0).astype(float).where(dym.notna())
    D["L10"] = L._at(paid.rolling(60, min_periods=24).mean(), sig, cols, 5)
    for k, code, lim in [("M6", "remote_gf_amihud_illiq", 5), ("M8", "remote_zxjt_turn_retail", 25), ("V11", "takeup", 5), ("V12", "advooper", 5),
                         ("V13", "cash_equi", 5), ("V15", "gpm_ttm_yoy", 5), ("G12", "con_forecast_np_3mchg", 5), ("G13", "np_ttm_acceleration", 5),
                         ("G15", "forecast_np_yoy_fy2", 5)]:
        D[k] = L._at(L._score(code), sig, cols, lim)
    D["V15"] = D["V15"].abs()
    (L.CACHE / "panel.pkl").write_bytes(pickle.dumps(P, protocol=4))
    print("[cache] 候选池新增特征已写入", flush=True)
L.DESC_SIGN.update({"L8": 1, "L10": 1, "L13": -1, "M6": 1, "M8": 1, "V11": 1, "V12": 1, "V13": 1, "V15": -1, "G12": 1, "G13": 1, "G15": 1})
L.DESC_CN.update({"L8": "大市值", "L10": "分红持续性", "L13": "低换手", "M6": "非流动性", "M8": "散户交易占比", "V11": "占用上下游资金", "V12": "预收款占比",
                  "V13": "类现金资产占比", "V15": "毛利率波动", "G12": "预期净利三个月变化", "G13": "盈利加速", "G15": "下一年度预期净利增速"})
POOL = {"lvd": ["L1", "L7", "L2", "L3", "L4", "L5", "L6", "L8", "L10", "L13"], "micro": ["M1", "M2", "M3", "M4", "M6", "M8"],
        "valq": ["V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8", "V9", "V10", "V11", "V12", "V13", "V15"],
        "growth": ["G1", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G12", "G13", "G15"]}
E3 = {"lvd": L._one("L1", "L7", "L2", "L3"), "micro": L._one("M1", "M2", "M3"), "valq": L._one("V1", "V2", "V3", "V7", "V8"),
      "growth": L._one("G3", "G4", "G5", "G7", "G9")}

# 语义核对: 非流动性、散户交易占比应当在小票上更高 (与流通市值负相关); 若为正说明该因子的取值方向与名称相反
for k in ("M6", "M8"):
    c = float(np.nanmean([P["D"][k].loc[t].where(univ.loc[t]).corr(P["B"]["size"].loc[t]) for t in sig[::12]]))
    if c > 0:
        L.DESC_SIGN[k] = -1
    print(f"语义核对 {L.DESC_CN[k]}: 与流通市值的截面相关 {c:+.2f} → 方向取 {'+' if L.DESC_SIGN[k] > 0 else '−'}", flush=True)

zc: dict = {}
L.style_scores(P, {s: [[k] for k in ks] for s, ks in POOL.items()}, zc)
Z = {k: zc[k].values.astype(float) for ks in POOL.values() for k in ks}
U = univ.values
R = P["ret"].values.astype(float)
WT = np.sqrt(P["mv"].values.astype(float))


def pooled(s: str, W: np.ndarray | None = None) -> pd.DataFrame:
    """候选池加权合成: 权重 (T × F) 非负; 缺失特征跳过并按可用权重归一; 至少三分之一特征有值。"""
    ks = POOL[s]
    Zs = np.stack([Z[k] for k in ks])
    Wt = np.ones((len(ks), T)) if W is None else W.T
    ok = ~np.isnan(Zs)
    num = np.where(ok, Zs * Wt[:, :, None], 0).sum(0)
    den = np.where(ok, Wt[:, :, None], 0).sum(0)
    raw = np.where((den > 1e-12) & (ok.sum(0) >= math.ceil(len(ks) / 3)), num / np.where(den > 1e-12, den, 1), np.nan)
    return L._standardize(pd.DataFrame(raw, index=sig, columns=cols), univ, P["mv"])


# ════════ 每个特征每月的截面解释力 (加权相关的平方) ════════
def wcorr(x, y, w):
    ok = U & ~np.isnan(x) & ~np.isnan(y) & ~np.isnan(w)
    ww = np.where(ok, w, 0)
    sw_ = ww.sum(1)
    xm, ym = np.where(ok, x * ww, 0).sum(1) / sw_, np.where(ok, y * ww, 0).sum(1) / sw_
    xc, yc = np.where(ok, x - xm[:, None], 0), np.where(ok, y - ym[:, None], 0)
    return (xc * yc * ww).sum(1) / np.sqrt((xc ** 2 * ww).sum(1) * (yc ** 2 * ww).sum(1))


R2U = {k: wcorr(Z[k], R, WT) ** 2 for k in Z}


def w_trailing(s: str, win: int, state: np.ndarray | None = None) -> np.ndarray:
    ks = POOL[s]
    M = np.stack([R2U[k] for k in ks], axis=1)                      # T × F
    W = np.full((T, len(ks)), 1.0 / len(ks))
    for t in range(T):
        lo, hi = max(0, t - 1 - (win if state is None else 120)), t - 1      # 用到 t−2 为止
        idx = np.arange(lo, hi)
        if state is not None:
            idx = idx[state[idx] == state[t]]
            if len(idx) < 12:
                idx = np.arange(max(0, t - 1 - win), hi)
        if len(idx) >= 12:
            m = np.nanmean(M[idx], axis=0)
            if np.isfinite(m).all() and m.sum() > 0:
                W[t] = m / m.sum()
    return W


# ════════ P2 线性优化: 非负权重最大化过去 36 个月的联合截面解释力 ════════
FEATS = [(s, k) for s in STY for k in POOL[s]]
BLK = {s: [i for i, (ss, _) in enumerate(FEATS) if ss == s] for s in STY}
Fn = len(FEATS)
Mst, cst, vst = np.zeros((T, Fn, Fn)), np.zeros((T, Fn)), np.zeros(T)
for t in range(T):
    ok = U[t] & ~np.isnan(R[t]) & ~np.isnan(WT[t])
    X = np.nan_to_num(np.stack([Z[k][t][ok] for _, k in FEATS], axis=1))
    y, w = R[t][ok], WT[t][ok]
    X = X - np.average(X, axis=0, weights=w); y = y - np.average(y, weights=w)
    Xw = X * w[:, None]
    Mst[t], cst[t], vst[t] = X.T @ Xw, Xw.T @ y, float((y * y * w).sum())


def joint_r2(wv: np.ndarray, idx: np.ndarray) -> float:
    B = np.zeros((Fn, 4))
    for j, s in enumerate(STY):
        B[BLK[s], j] = wv[BLK[s]]
    BMB = np.einsum("fk,tfg,gl->tkl", B, Mst[idx], B) + 1e-9 * np.eye(4)
    Bc = np.einsum("fk,tf->tk", B, cst[idx])
    return float(np.mean(np.einsum("tk,tk->t", Bc, np.linalg.solve(BMB, Bc[:, :, None])[:, :, 0]) / vst[idx]))


def w_optimized(step: int = 6) -> tuple[dict, list]:
    w_eq = np.zeros(Fn)
    for s in STY:
        w_eq[BLK[s]] = 1.0 / len(BLK[s])
    W = np.tile(w_eq, (T, 1))
    cons = [{"type": "eq", "fun": (lambda v, b=BLK[s]: v[b].sum() - 1.0)} for s in STY]
    cur, log = w_eq.copy(), []
    for t in range(K0, T):
        if (t - K0) % step == 0:
            idx = np.arange(max(0, t - 1 - WIN), t - 1)
            res = minimize(lambda v: -joint_r2(v, idx), w_eq, method="SLSQP", bounds=[(0, 1)] * Fn, constraints=cons, options={"maxiter": 40, "ftol": 1e-7})
            cur = np.clip(res.x, 0, None)
            for s in STY:
                cur[BLK[s]] /= cur[BLK[s]].sum()
            log.append({"date": str(sig[t].date()), "r2_in_equal": round(joint_r2(w_eq, idx), 4), "r2_in_opt": round(joint_r2(cur, idx), 4)})
        W[t] = cur
    return {s: W[:, BLK[s]] for s in STY}, log


# ════════ P4 单调神经网络 ════════
def mlp_scores(retrain: int = 12, seeds=(0, 1, 2), steps: int = 120) -> dict:
    import torch
    torch.set_num_threads(4)
    sp_ = torch.nn.functional.softplus
    out = {}
    for s in STY:
        ks = POOL[s]
        F = len(ks)
        X_all = np.nan_to_num(np.stack([Z[k] for k in ks], axis=2))            # T × N × F
        acc = np.zeros((T, N)); n_acc = 0
        for seed in seeds:
            torch.manual_seed(seed)
            pred = np.full((T, N), np.nan)
            for t0 in range(K0, T, retrain):
                tr = [t for t in range(max(0, t0 - 1 - WIN), t0 - 1)]
                data = []
                for t in tr:
                    ok = U[t] & ~np.isnan(R[t]) & ~np.isnan(WT[t])
                    data.append((torch.tensor(X_all[t][ok], dtype=torch.float32), torch.tensor(R[t][ok], dtype=torch.float32), torch.tensor(WT[t][ok], dtype=torch.float32)))
                H = 8
                a = torch.nn.Parameter(torch.randn(F, H) * 0.3 - 2.0); b = torch.nn.Parameter(torch.zeros(H))
                v = torch.nn.Parameter(torch.full((H,), -2.0)); u = torch.nn.Parameter(torch.full((F,), math.log(math.e ** (1.0 / F) - 1)))
                opt = torch.optim.Adam([a, b, v, u], lr=0.03)
                fwd = lambda x: torch.tanh(x @ sp_(a) + b) @ sp_(v) + x @ sp_(u)  # noqa: E731
                for _ in range(steps):
                    opt.zero_grad()
                    loss = 0.0
                    for x, y, w in data:
                        o = fwd(x)
                        om, ym = (o * w).sum() / w.sum(), (y * w).sum() / w.sum()
                        c = ((o - om) * (y - ym) * w).sum() / torch.sqrt((((o - om) ** 2) * w).sum() * (((y - ym) ** 2) * w).sum() + 1e-12)
                        loss = loss - c * c
                    (loss / len(data) + 1e-3 * (sp_(a).pow(2).mean() + sp_(v).pow(2).mean())).backward()
                    opt.step()
                with torch.no_grad():
                    for t in range(t0, min(t0 + retrain, T)):
                        pred[t] = fwd(torch.tensor(X_all[t], dtype=torch.float32)).numpy()
            # 预热期用池内等权
            sc = L._standardize(pd.DataFrame(pred, index=sig, columns=cols).where(~np.all(np.isnan(np.stack([Z[k] for k in ks])), axis=0)), univ, P["mv"]).values
            acc += np.nan_to_num(sc); n_acc += 1
        df = pd.DataFrame(acc / n_acc, index=sig, columns=cols).where(univ)
        base = pooled(s)
        df.iloc[:K0] = base.iloc[:K0]
        out[s] = L._standardize(df, univ, P["mv"])
        print(f"  [P4] {L.CN[s]} 完成", flush=True)
    return out


# ════════ 评估 ════════
def slice_panel(k0):
    Q = dict(P)
    for key in ("sig", "entry", "exit"):
        Q[key] = P[key][k0:]
    for key in ("univ", "mv", "ret", "dlnpb", "ind"):
        Q[key] = P[key].iloc[k0:]
    Q["B"] = {k: v.iloc[k0:] for k, v in P["B"].items()}
    return Q


E_full, E_oos = L.Engine(P), L.Engine(slice_panel(K0))


def row(name, m, extra=None):
    r = {"方案": name, "硬判据通过(7项)": int(sum(v for k, v in m["pass"].items() if k not in ("c8", "c9"))), "1截面解释力比": round(m["c1_xs_ratio"], 3),
         "2宽基": round(m["c2_broad_median"], 3), "3行业": round(m["c3_sw_median"], 3), "5最大相关": round(m["c5_max_pair_corr"], 2),
         "低波红利×成长": m["pair_corr"]["低波红利×成长"], "6行业归属": m["c6_industry_hits"], "7阶段命中": f"{m['c7_stage_hit']}/{m['c7_stage_total']}",
         "残差市值占比": round(m["resid_mv_share_mean"], 2), "红利低波锚": m["anchors"]["低波红利"].get("中证红利低波"), "中证2000锚": m["anchors"]["高波低流"].get("中证2000"),
         "中证消费锚": m["anchors"]["价值"].get("中证消费"), "创业板锚": m["anchors"]["成长"].get("创业板指")}
    r.update(extra or {})
    return r


res, full = [], {}
# A. 红利加大市值 (全样本)
SA0 = L.style_scores(P, E3, zc)
SA1 = L.style_scores(P, {**E3, "lvd": L._one("L1", "L7", "L2", "L3", "L8")}, zc)
A_rows = []
for nm, S in (("E3", SA0), ("E3+红利加大市值", SA1)):
    m = E_full.evaluate(S, "ind")["metrics"]; full["A:" + nm] = m
    A_rows.append(row(nm, m, {"低波红利超额": m["perf"]["低波红利"]["年化超额"], "低波红利×高波低流": m["pair_corr"]["低波红利×高波低流"]}))
TA = pd.DataFrame(A_rows)
TA.to_csv(OUT / "A_lvd_bigcap.csv", index=False, encoding="utf-8")
print("\n[A] 红利加大市值 (全样本 198 期)\n" + TA.to_string(index=False), flush=True)

# C. 权重方案 (样本外)
schemes: dict[str, dict] = {"W0 E3等权": SA0, "P0 全池等权": {s: pooled(s) for s in STY}}
wlog = {}
for win in (24, 36, 60):
    Ws = {s: w_trailing(s, win) for s in STY}
    schemes[f"P1 解释力加权({win}月)"] = {s: pooled(s, Ws[s]) for s in STY}
    wlog[f"P1_{win}"] = Ws
print("[P2] 线性优化 ...", flush=True)
W2, optlog = w_optimized()
schemes["P2 线性优化"] = {s: pooled(s, W2[s]) for s in STY}
schemes["P2 线性优化(与等权各半)"] = {s: pooled(s, 0.5 * W2[s] + 0.5 / W2[s].shape[1]) for s in STY}
wlog["P2"] = W2
print("[P3] 流动性状态 ...", flush=True)
a = MatrixAdapter()
state = np.zeros(T)
for i, d in enumerate(sig):
    c = a.get_matrix("mkt_cn_macro_edb_credit_1m_indicator", T=d.strftime("%Y-%m-%d"))
    if c.index.nlevels > 1:
        c = c.droplevel([n for n in c.index.names if n != "biz_date"])
    g = (c["m1_yoy"] - c["m2_yoy"]).dropna()
    state[i] = np.sign(g.iloc[-1] - g.iloc[-4]) if len(g) > 4 else 0
W3 = {s: w_trailing(s, WIN, state) for s in STY}
schemes["P3 按流动性状态加权"] = {s: pooled(s, W3[s]) for s in STY}
wlog["P3"] = W3
print("[P4] 单调神经网络 ...", flush=True)
schemes["P4 单调神经网络"] = mlp_scores()

for nm, S in schemes.items():
    m = E_oos.evaluate({s: S[s].iloc[K0:] for s in STY}, "ind")["metrics"]; full["C:" + nm] = m
    res.append(row(nm, m))
    print(res[-1], flush=True)
TC = pd.DataFrame(res)
b = TC.iloc[0]
TC["规则_解释度不低"] = (TC["1截面解释力比"] >= b["1截面解释力比"]) & (TC["2宽基"] >= b["2宽基"])
TC["规则_归属阶段"] = (TC["6行业归属"] >= b["6行业归属"] - 1) & (TC["7阶段命中"].str.split("/").str[0].astype(int) >= int(b["7阶段命中"].split("/")[0]) - 1)
TC["规则_两项提升"] = ((TC["1截面解释力比"] > b["1截面解释力比"] + 0.02).astype(int) + (TC["2宽基"] > b["2宽基"] + 0.02).astype(int) + (TC["3行业"] > b["3行业"] + 0.02).astype(int)) >= 2
TC["可取代等权"] = TC[["规则_解释度不低", "规则_归属阶段", "规则_两项提升"]].all(axis=1)
TC.to_csv(OUT / "C_weighting_oos.csv", index=False, encoding="utf-8")
pd.set_option("display.width", 260)
print("\n[C] 权重方案 (样本外 2013-01 ~ 2026-06)\n" + TC.to_string(index=False), flush=True)

# 权重画像: 各特征的平均权重 (样本外前半 / 后半) 与集中度
half = K0 + (T - K0) // 2
prof = []
for tag, Ws in (("P1(36月)", wlog["P1_36"]), ("P2", wlog["P2"]), ("P3", wlog["P3"])):
    for s in STY:
        W = Ws[s]
        for j, k in enumerate(POOL[s]):
            prof.append({"方案": tag, "风格": L.CN[s], "特征": L.DESC_CN.get(k, k), "等权基准": round(1 / len(POOL[s]), 3), "前半段均值": round(float(W[K0:half, j].mean()), 3),
                         "后半段均值": round(float(W[half:, j].mean()), 3), "最小": round(float(W[K0:, j].min()), 3), "最大": round(float(W[K0:, j].max()), 3)})
PR = pd.DataFrame(prof)
PR.to_csv(OUT / "weight_profile.csv", index=False, encoding="utf-8")
conc = {tag: {L.CN[s]: {"集中度(权重平方和)": round(float((Ws[s][K0:] ** 2).sum(1).mean()), 3), "等权时": round(1 / len(POOL[s]), 3),
                        "月均权重变动": round(float(np.abs(np.diff(Ws[s][K0:], axis=0)).sum(1).mean() / 2), 3)} for s in STY}
        for tag, Ws in (("P1(36月)", wlog["P1_36"]), ("P2", wlog["P2"]), ("P3", wlog["P3"]))}
print("\n权重集中度:\n" + json.dumps(conc, ensure_ascii=False, indent=1))
print("\nP1(36月) 权重最高的特征:\n" + PR[PR["方案"] == "P1(36月)"].sort_values(["风格", "后半段均值"], ascending=[True, False]).groupby("风格").head(4).to_string(index=False))
print("\nP2 权重最高的特征:\n" + PR[PR["方案"] == "P2"].sort_values(["风格", "后半段均值"], ascending=[True, False]).groupby("风格").head(4).to_string(index=False))
(OUT / "r4_summary.json").write_text(json.dumps({"A": A_rows, "C": res, "concentration": conc, "opt_log": optlog, "metrics": full,
                                                 "liquidity_state_share_up": float((state[K0:] > 0).mean())}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")

"""第五十轮之二 (SPEC.4.98): 风险应对首批五项。
1 按波动收倾斜的窗口敏感性 (21 / 63 / 126 日; 63 日 = 第四十九轮复算)  2 下行波动  3 条件波动目标 (历史 80% 分位)
4 指数加权波动 (半衰期 21 日)  5 多策略合成 (T3 / T12 / 反风格价差三个倾斜按风险合成, 再统一封顶)。
共同口径与判据同第四十九轮 (SPEC.4.95)。输出 live/rounds/r50/results/。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r50_risk_response.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_lib as EV  # noqa: E402

OUT = HERE.parent / "live" / "rounds" / "r50" / "results"; OUT.mkdir(parents=True, exist_ok=True)
SRC = HERE.parents[1] / "style_index_monitor" / "live" / "rounds" / "r13" / "results" / "style_index_ret_daily.csv"
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]
PAIRS = [("lvd", "growth"), ("micro", "big")]
COST, HIST, NSHUF, HL, EWMAX = 0.0015 * 2, 24, 1000, 21, 252
START = pd.Timestamp("2013-01-01")
KEYS = ["最大回撤", "最差12月", "最差5%月均"]

RD = pd.read_csv(SRC, index_col=0, parse_dates=True)[STY + ["bench"]]
assert RD.notna().all().all()
DAYS = RD.index
SIG = DAYS.to_series().groupby(DAYS.to_period("M")).max()
SIG = pd.DatetimeIndex(SIG[SIG.dt.to_period("M") < DAYS[-1].to_period("M")].to_numpy())
POS = DAYS.get_indexer(SIG); NK = len(SIG)
EW = np.full(6, 1 / 6); EWW = np.tile(EW, (NK, 1))


def hold_returns(R: pd.DataFrame) -> pd.DataFrame:
    out = np.full((NK, R.shape[1]), np.nan); A = R.to_numpy()
    for k in range(NK - 1):
        a, b = POS[k] + 1, POS[k + 1] + 1
        out[k] = np.prod(1 + A[a + 1: b + 1], axis=0) - 1
    return pd.DataFrame(out, index=SIG, columns=R.columns)


# ── 波动口径 (只用信号日及之前 n 个交易日的倾斜日收益) ──
def _win(A, k, d, n):
    if POS[k] + 1 < n or not np.isfinite(d).all():
        return None
    return A[POS[k] + 1 - n: POS[k] + 1, :6] @ d


def vol_std(A, k, d, n=63):
    r = _win(A, k, d, n)
    return np.nan if r is None else np.std(r, ddof=1) * np.sqrt(252)


def vol_down(A, k, d, n=63):
    r = _win(A, k, d, n)
    return np.nan if r is None else np.sqrt(np.mean(np.minimum(r, 0.0) ** 2)) * np.sqrt(252)


def vol_ewma(A, k, d, n=EWMAX):
    """半衰期 HL 日的指数加权波动 (均值按 0, 同 RiskMetrics); 最多回看 n 日, 不足 n 日用已有部分 (至少 63 日)。"""
    m = min(n, POS[k] + 1)
    if m < 63 or not np.isfinite(d).all():
        return np.nan
    r = A[POS[k] + 1 - m: POS[k] + 1, :6] @ d
    w = 0.5 ** (np.arange(m)[::-1] / HL)
    return np.sqrt((w * r ** 2).sum() / w.sum()) * np.sqrt(252)


def lam_from(sig_: np.ndarray, q: float = 0.5) -> np.ndarray:
    lam = np.ones(NK)
    for k in range(NK):
        h = sig_[:k][np.isfinite(sig_[:k])]
        if np.isfinite(sig_[k]) and len(h) >= HIST:
            lam[k] = min(1.0, np.quantile(h, q) / sig_[k])
    return lam


def build(R: pd.DataFrame) -> dict:
    """返回每条规则的 (NK × 6) 目标权重与 λ (或系数); 只用信号日及之前的日收益。"""
    A = R.to_numpy(); nav = np.cumprod(1 + A, axis=0)
    rel = nav[POS][:, :6] / nav[POS][:, [6]]
    D = {}
    for w in (3, 12):
        T = np.full((NK, 6), np.nan)
        for k in range(w, NK):
            ex = rel[k] / rel[k - w] - 1
            T[k] = 0.0; T[k, np.argsort(-ex, kind="stable")[:2]] = 0.5
        D[f"T{w}"] = T - EW
    C = np.full((NK, 6), np.nan)
    for k in range(12, NK):
        C[k] = EW
        for a, b in PAIRS:
            ia, ib = STY.index(a), STY.index(b)
            sp = np.log(rel[k, ia] / rel[k - 12, ia]) - np.log(rel[k, ib] / rel[k - 12, ib])
            if sp != 0:
                hi, lo = (ia, ib) if sp > 0 else (ib, ia)
                C[k, hi] += 1 / 12; C[k, lo] -= 1 / 12
    D["C"] = C - EW
    out = {"D": D, "rules": {}}
    specs = {"1·波动 21 日": (lambda k, d: vol_std(A, k, d, 21), 0.5), "1·波动 63 日 (第四十九轮)": (lambda k, d: vol_std(A, k, d, 63), 0.5),
             "1·波动 126 日": (lambda k, d: vol_std(A, k, d, 126), 0.5), "2·下行波动": (lambda k, d: vol_down(A, k, d), 0.5),
             "3·条件波动目标 (80% 分位)": (lambda k, d: vol_std(A, k, d, 63), 0.8), "4·指数加权波动": (lambda k, d: vol_ewma(A, k, d), 0.5)}
    for nm, (fn, q) in specs.items():
        for key in ("T3", "T12"):
            sg = np.array([fn(k, D[key][k]) for k in range(NK)])
            lam = lam_from(sg, q)
            out["rules"][(nm, key)] = {"lam": lam, "W": EWW + lam[:, None] * np.nan_to_num(D[key]), "sigma": sg}
    # 5 多策略合成
    TL = ["T3", "T12", "C"]
    S = np.array([[vol_std(A, k, D[t][k], 63) for t in TL] for k in range(NK)])     # NK × 3
    cf = np.zeros((NK, 3))
    for k in range(NK):
        if not np.isfinite(S[k]).all():
            continue
        h = S[:k][np.isfinite(S[:k]).all(1)]
        if len(h) >= HIST:
            tau = np.median(np.median(h, axis=0)); c = tau / S[k] / 3
        else:
            c = np.full(3, 1 / 3)
        cf[k] = c / max(1.0, c.sum())
    U = np.zeros((NK, 6))
    for i, t in enumerate(TL):
        U += cf[:, [i]] * np.nan_to_num(D[t])
    sU = np.array([vol_std(A, k, U[k], 63) if np.abs(U[k]).sum() > 0 else np.nan for k in range(NK)])
    lamU = lam_from(sU, 0.5)
    eff = lamU[:, None] * cf
    out["combo"] = {"eff": eff, "lam": lamU, "cf": cf, "W": EWW + lamU[:, None] * U}
    return out


B = build(RD)

# ── 防前视自测 ──
rng = np.random.default_rng(20261129); LA = {}
for c in (60, 120, NK - 6):
    cut = SIG[c]; R2 = RD.copy(); m = R2.index > cut
    R2.loc[m] = rng.normal(0, 0.012, size=(m.sum(), R2.shape[1]))
    B2 = build(R2); ok = True; changed = False
    for rk, v in B["rules"].items():
        ok &= bool(np.array_equal(v["W"][: c + 1], B2["rules"][rk]["W"][: c + 1]))
        changed |= not np.array_equal(v["lam"][c + 1:], B2["rules"][rk]["lam"][c + 1:])
    ok &= bool(np.array_equal(B["combo"]["W"][: c + 1], B2["combo"]["W"][: c + 1]))
    LA[str(cut.date())] = {"截止前逐位相同": ok, "截止后确有变化(检验有效)": bool(changed)}
    assert ok, ("前视", cut)
print("防前视:", LA)

# 63 日档须与第四十九轮逐位一致
L49 = pd.read_csv(HERE.parent / "live" / "rounds" / "r49" / "results" / "lambda.csv", index_col=0, parse_dates=True)
HR = hold_returns(RD); HS, HB = HR[STY].to_numpy(), HR["bench"].to_numpy()
EVAL = (SIG >= START) & np.isfinite(HB); IDX = SIG[EVAL]
for key in ("T3", "T12"):
    a = B["rules"][("1·波动 63 日 (第四十九轮)", key)]["lam"][EVAL]
    assert np.allclose(a, L49[f"{key}·A"].to_numpy(), atol=1e-12, rtol=0), key
print("63 日档与第四十九轮 λ 逐位一致")


def run(W: np.ndarray) -> pd.Series:
    W = W[EVAL]; assert (W > -1e-12).all()
    turn = np.r_[0.0, np.abs(np.diff(W, axis=0)).sum(1) / 2]
    net = (W * HS[EVAL]).sum(1) - turn * COST
    return pd.Series(np.log1p(net) - np.log1p(HB[EVAL]), index=IDX)


def risk(x: pd.Series) -> dict:
    nav = x.cumsum(); n5 = int(np.ceil(0.05 * len(x)))
    return {"最大回撤": float((nav - nav.cummax()).min()), "最差12月": float(x.rolling(12).sum().min()),
            "最差5%月均": float(np.sort(x.to_numpy())[:n5].mean())}


def halves_dd(x: pd.Series):
    f = lambda s: float((s.cumsum() - s.cumsum().cummax()).min())  # noqa: E731
    return f(x[x.index < EV.H2]), f(x[x.index >= EV.H2])


def desc(x: pd.Series) -> dict:
    return {"年化%": float(x.mean() * 1200), "信息比率": float(x.mean() / x.std() * np.sqrt(12)), **{k: v * 100 for k, v in risk(x).items()}}


def judge(x, st, shuf_fn, seed, extra):
    rx, rs = risk(x), risk(st); pr = np.random.default_rng(seed); sh = {k: [] for k in KEYS}
    for _ in range(NSHUF):
        r_ = risk(shuf_fn(pr))
        for k in KEYS:
            sh[k].append(r_[k])
    beat = {k: float(np.mean(np.array(sh[k]) < rx[k])) for k in KEYS}
    hx, hs = halves_dd(x), halves_dd(st); diff = x - st; t = EV.nw_t(diff.to_numpy())
    c1 = all(rx[k] > rs[k] for k in KEYS); c2 = sum(beat[k] >= 0.95 for k in KEYS) >= 2
    c3 = hx[0] >= hs[0] and hx[1] >= hs[1]; c4 = t > -2
    return {**extra, **{f"规则·{k}%": rx[k] * 100 for k in KEYS}, **{f"固定·{k}%": rs[k] * 100 for k in KEYS},
            **{f"优于打乱·{k}": beat[k] for k in KEYS},
            "前段回撤 规则/固定%": f"{hx[0] * 100:.1f} / {hs[0] * 100:.1f}", "后段回撤 规则/固定%": f"{hx[1] * 100:.1f} / {hs[1] * 100:.1f}", "前段回撤 规则%": hx[0] * 100, "前段回撤 固定%": hs[0] * 100, "后段回撤 规则%": hx[1] * 100, "后段回撤 固定%": hs[1] * 100,
            "年化 规则%": float(x.mean() * 1200), "年化 固定%": float(st.mean() * 1200), "对固定 年化差%": float(diff.mean() * 1200), "对固定 t": t,
            "判据1": c1, "判据2": c2, "判据3": c3, "判据4": c4, "成立": bool(c1 and c2 and c3 and c4)}, sh


ROWS, NETS, LAM = [], {"六风格等权": run(EWW)}, {}
for key in ("T3", "T12"):
    NETS[f"{key} 跟踪 (λ=1)"] = run(EWW + np.nan_to_num(B["D"][key]))
for i, ((nm, key), v) in enumerate(B["rules"].items()):
    D = np.nan_to_num(B["D"][key]); lam = v["lam"]; le = lam[EVAL]; lbar = float(le.mean())
    x = run(v["W"]); st = run(EWW + lbar * D)

    def shuf(pr, lam=lam, le=le, D=D):
        lp = lam.copy(); lp[EVAL] = pr.permutation(le); return run(EWW + lp[:, None] * D)
    row, _ = judge(x, st, shuf, 5000 + i, {"规则": nm, "跟踪": key, "平均λ": lbar, "λ<1 占比": float((le < 1).mean())})
    ROWS.append(row); NETS[f"{key} · {nm}"] = x; NETS[f"{key} · {nm} 固定"] = st; LAM[f"{key} · {nm}"] = pd.Series(le, index=IDX)
# 5 多策略合成
eff = B["combo"]["eff"]; DS = [np.nan_to_num(B["D"][t]) for t in ("T3", "T12", "C")]
Wfrom = lambda E: EWW + sum(E[:, [j]] * DS[j] for j in range(3))  # noqa: E731
assert np.allclose(Wfrom(eff), B["combo"]["W"])
xm = run(B["combo"]["W"]); ebar = eff[EVAL].mean(0); stm = run(Wfrom(np.tile(ebar, (NK, 1))))


def shuf_m(pr):
    E = eff.copy(); E[EVAL] = eff[EVAL][pr.permutation(EVAL.sum())]; return run(Wfrom(E))


row, _ = judge(xm, stm, shuf_m, 5999, {"规则": "5·多策略合成", "跟踪": "T3+T12+反风格价差", "平均λ": float(B["combo"]["lam"][EVAL].mean()),
                                        "λ<1 占比": float((B["combo"]["lam"][EVAL] < 1).mean()),
                                        "平均有效系数 T3/T12/价差": " / ".join(f"{e:.2f}" for e in ebar)})
ROWS.append(row); NETS["5·多策略合成"] = xm; NETS["5·多策略合成 固定系数"] = stm
LAM["5·合成 λ"] = pd.Series(B["combo"]["lam"][EVAL], index=IDX)
for j, t in enumerate(("T3", "T12", "价差")):
    LAM[f"5·有效系数 {t}"] = pd.Series(eff[EVAL, j], index=IDX)
RES = pd.DataFrame(ROWS)
VERD = {}
for nm in RES["规则"].unique():
    VERD[nm] = bool(RES[RES["规则"] == nm]["成立"].all())
# 窗口偶然的降级条件: T12 下 21 日与 126 日两档的判据 1、2 都不过
r12 = RES[(RES["跟踪"] == "T12") & RES["规则"].isin(["1·波动 21 日", "1·波动 126 日"])]
DOWNGRADE = bool(((~r12["判据1"]) & (~r12["判据2"])).all())
ew = NETS["六风格等权"]; ref = NETS["T12 · 1·波动 63 日 (第四十九轮)"]
VS = {}
for k, v in NETS.items():
    if k == "六风格等权":
        continue
    d = v - ew; VS[k] = {"对等权 年化%": float(d.mean() * 1200), "对等权 t": EV.nw_t(d.to_numpy())}
dm = xm - ref; VS["5·多策略合成 − T12 第四十九轮规则"] = {"对等权 年化%": float(dm.mean() * 1200), "对等权 t": EV.nw_t(dm.to_numpy())}
DESC = pd.DataFrame({k: desc(v) for k, v in NETS.items()}).T
RES.to_csv(OUT / "risk_response_results.csv", index=False, encoding="utf-8-sig")
DESC.to_csv(OUT / "portfolio_desc.csv", encoding="utf-8-sig")
pd.DataFrame(NETS).to_csv(OUT / "monthly_excess.csv", encoding="utf-8-sig")
pd.DataFrame(LAM).to_csv(OUT / "lambda.csv", encoding="utf-8-sig")
pd.DataFrame(VS).T.to_csv(OUT / "vs_equal_weight.csv", encoding="utf-8-sig")
SUMM = {"样本": [str(IDX[0].date()), str(IDX[-1].date()), int(len(IDX))], "防前视": LA, "规则判定(1–4 须 T3 与 T12 都成立)": VERD,
        "第四十九轮结论降级为窗口偶然": DOWNGRADE}
(OUT / "r50_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 280); pd.set_option("display.max_columns", 50)
print(RES.T.to_string()); print(DESC.round(2).to_string()); print(pd.DataFrame(VS).T.round(2).to_string())
print(json.dumps(SUMM, ensure_ascii=False, default=float, indent=1))

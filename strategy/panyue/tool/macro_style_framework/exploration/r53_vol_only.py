"""第五十三轮 (SPEC.4.103): 只做波动管理、不跟踪。
一 逐风格收 (策略)  二 整体收主动风险 (策略)  三 诊断: 任意方向都收 (15 种固定风格对 + 每月随机抽 2 个 × 1,000)。
收力度公式同第四十九轮: 63 日波动, 历史中位数, 至少 24 个月, λ = min(1, 中位数 / 当前)。
输出 live/rounds/r53/results/。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r53_vol_only.py"""
from __future__ import annotations

import itertools
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

assert os.environ.get("STYLE_LIVE") == "1", "须在延伸样本上运行 (STYLE_LIVE=1)"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_lib as EV  # noqa: E402
import style_alloc_lib as SA  # noqa: E402

OUT = HERE.parent / "live" / "rounds" / "r53" / "results"; OUT.mkdir(parents=True, exist_ok=True)
C = SA.Ctx(); STY, CN, EW, NK = SA.STY, SA.CN, SA.EW, C.NK
NSHUF = 1000


def vol_of(A, k, daily):
    if C.POS[k] + 1 < SA.LOOK:
        return np.nan
    w = daily[C.POS[k] + 1 - SA.LOOK: C.POS[k] + 1]
    return np.std(w, ddof=1) * np.sqrt(252) if np.isfinite(w).all() else np.nan


def build(A: np.ndarray) -> dict:
    """只用信号日及之前的毛日收益。返回两项策略的权重。"""
    ex = A[:, :6] - A[:, [6]]
    lam_s = np.column_stack([C.lam_from(np.array([vol_of(A, k, ex[:, i]) for k in range(NK)])) for i in range(6)])
    a = EW * lam_s; W1 = a / a.sum(1, keepdims=True)
    ewx = A[:, :6].mean(1) - A[:, 6]
    lam2 = C.lam_from(np.array([vol_of(A, k, ewx) for k in range(NK)]))
    return {"W1": W1, "lam_s": lam_s, "W2": lam2[:, None] * EW, "wb2": 1 - lam2, "lam2": lam2}


B = build(C.A)
# ── 防前视自测 ──
rng = np.random.default_rng(20261129); LA = {}
for c in (60, 120, NK - 6):
    A2 = C.A.copy(); m = C.DAYS > C.SIG[c]; A2[m] = rng.normal(0, 0.012, size=(m.sum(), 7))
    B2 = build(A2)
    ok = all(np.array_equal(B[k][: c + 1], B2[k][: c + 1]) for k in ("W1", "W2", "wb2"))
    ch = not np.array_equal(B["W1"][c + 1:], B2["W1"][c + 1:])
    LA[str(C.SIG[c].date())] = {"截止前逐位相同": ok, "截止后确有变化(检验有效)": ch}
    assert ok, ("前视", C.SIG[c])
print("防前视:", LA)

t0 = time.time(); _ = C.stock_level(C.EWW); print(f"单次个股层面计费 {time.time() - t0:.2f}s")
x_ew = C.stock_level(C.EWW)["x"]
# 第五十二轮的跟踪 12 个月 + 按波动收倾斜 (参照)
T = np.full((NK, 6), np.nan)
for k in range(12, NK):
    exr = C.REL[k] / C.REL[k - 12] - 1; T[k] = 0.0; T[k, np.argsort(-exr, kind="stable")[:2]] = 0.5
D12 = np.nan_to_num(T - EW)
lam12 = C.lam_from(np.array([vol_of(C.A, k, C.A[:, :6] @ D12[k]) if np.isfinite(T[k]).all() else np.nan for k in range(NK)]))
x_t12 = C.stock_level(EW + lam12[:, None] * D12)["x"]
R52 = pd.read_csv(HERE.parent / "live" / "rounds" / "r52" / "results" / "monthly_excess.csv", index_col=0, parse_dates=True)
assert np.allclose(x_t12.to_numpy(), R52["跟踪12个月·按波动收倾斜"].reindex(C.IDX).to_numpy(), atol=1e-12), "公共底座与第五十二轮不一致"
assert np.allclose(x_ew.to_numpy(), R52["六风格等权"].reindex(C.IDX).to_numpy(), atol=1e-12)
print("公共底座复现第五十二轮: 一致")


def judge(name, W, wb, seed):
    """判据同 SPEC.4.95 四条; 对照 = 同平均权重的固定组合; 随机时点 = 权重向量整体在月份间打乱。"""
    wb = np.zeros(NK) if wb is None else wb
    x = C.stock_level(W, wb=wb)["x"]
    Wf = np.tile(W[C.EVAL].mean(0), (NK, 1)); wbf = np.full(NK, wb[C.EVAL].mean())
    st = C.stock_level(Wf, wb=wbf)["x"]
    rx, rs = SA.risk(x), SA.risk(st); pr = np.random.default_rng(seed); sh = {k: [] for k in SA.KEYS}
    for _ in range(NSHUF):
        perm = pr.permutation(C.EVAL.sum()); Wp, wbp = W.copy(), wb.copy()
        Wp[C.EVAL] = W[C.EVAL][perm]; wbp[C.EVAL] = wb[C.EVAL][perm]
        r_ = SA.risk(C.stock_level(Wp, wb=wbp)["x"])
        for k in SA.KEYS:
            sh[k].append(r_[k])
    beat = {k: float(np.mean(np.array(sh[k]) < rx[k])) for k in SA.KEYS}
    hx, hs = SA.halves_dd(x), SA.halves_dd(st); d = x - st; t = EV.nw_t(d.to_numpy())
    c1 = all(rx[k] > rs[k] for k in SA.KEYS); c2 = sum(beat[k] >= 0.95 for k in SA.KEYS) >= 2
    c3 = hx[0] >= hs[0] and hx[1] >= hs[1]; c4 = t > -2
    de, dt = x - x_ew, x - x_t12
    row = {"规则": name, **{f"规则·{k}%": rx[k] * 100 for k in SA.KEYS}, **{f"固定·{k}%": rs[k] * 100 for k in SA.KEYS},
           **{f"优于打乱·{k}": beat[k] for k in SA.KEYS}, "前段回撤 规则%": hx[0] * 100, "前段回撤 固定%": hs[0] * 100,
           "后段回撤 规则%": hx[1] * 100, "后段回撤 固定%": hs[1] * 100, "年化 规则%": x.mean() * 1200, "年化 固定%": st.mean() * 1200,
           "对固定 年化差%": d.mean() * 1200, "对固定 t": t, "判据1": c1, "判据2": c2, "判据3": c3, "判据4": c4, "成立": bool(c1 and c2 and c3 and c4),
           "对等权 年化%": de.mean() * 1200, "对等权 t": EV.nw_t(de.to_numpy()), "对跟踪12个月规则 年化%": dt.mean() * 1200, "对跟踪12个月规则 t": EV.nw_t(dt.to_numpy())}
    return row, x, st


ROWS, NETS = [], {"六风格等权": x_ew, "跟踪12个月·按波动收倾斜 (第五十二轮)": x_t12}
r1, x1, s1 = judge("一·逐风格收", B["W1"], None, 5301); ROWS.append(r1); NETS["一·逐风格收"] = x1; NETS["一·逐风格收 固定权重"] = s1
r2, x2, s2 = judge("二·整体收主动风险", B["W2"], B["wb2"], 5302); ROWS.append(r2); NETS["二·整体收主动风险"] = x2; NETS["二·整体收 固定比例"] = s2
RES = pd.DataFrame(ROWS)
PROF = pd.DataFrame({k: SA.stats(v) for k, v in NETS.items()}).T
TURN = {"六风格等权": C.stock_level(C.EWW)["turn"][1:].mean() * 1200, "一·逐风格收": C.stock_level(B["W1"])["turn"][1:].mean() * 1200,
        "二·整体收主动风险": C.stock_level(B["W2"], wb=B["wb2"])["turn"][1:].mean() * 1200}
PROF["个股层面年换手%"] = pd.Series(TURN)

# ── 三 诊断: 任意方向都收 (指数层面计费) ──
def timing(D: np.ndarray) -> dict:
    """D: NK × 6 倾斜 (不跟踪)。返回 收力度 − 同平均力度固定 的统计, 以及风险指标是否变好。"""
    sg = np.array([vol_of(C.A, k, C.A[:, :6] @ D[k]) for k in range(NK)]); lam = C.lam_from(sg)
    x = C.index_level(EW + lam[:, None] * D); lb = lam[C.EVAL].mean(); st = C.index_level(EW + lb * D)
    d = x - st; rx, rs = SA.risk(x), SA.risk(st)
    return {"收力度−固定 年化%": d.mean() * 1200, "t": EV.nw_t(d.to_numpy()), "风险变好项数": sum(rx[k] > rs[k] for k in SA.KEYS),
            "平均λ": lb, "规则 年化%": x.mean() * 1200, "规则 最大回撤%": rx["最大回撤"] * 100, "固定 最大回撤%": rs["最大回撤"] * 100}


PAIRS = []
for a, b in itertools.combinations(range(6), 2):
    Tm = np.zeros(6); Tm[[a, b]] = 0.5; D = np.tile(Tm - EW, (NK, 1))
    PAIRS.append({"风格对": f"{CN[STY[a]]} + {CN[STY[b]]}", **timing(D)})
PAIRS = pd.DataFrame(PAIRS)
REF = {"跟踪 12 个月 (指数层面计费)": timing(D12)}
rr = np.random.default_rng(20261130); RAND = []
for _ in range(1000):
    D = np.zeros((NK, 6))
    for k in range(NK):
        p = rr.choice(6, 2, replace=False); D[k] = -EW; D[k, p] += 0.5
    RAND.append(timing(D))
RAND = pd.DataFrame(RAND)
RSUM = {"收力度−固定 年化% 均值": RAND["收力度−固定 年化%"].mean(), "中位数": RAND["收力度−固定 年化%"].median(),
        "5% / 95% 分位": RAND["收力度−固定 年化%"].quantile([0.05, 0.95]).tolist(), "为正占比": float((RAND["收力度−固定 年化%"] > 0).mean()),
        "t ≥ 2 占比": float((RAND["t"] >= 2).mean()), "三项风险都变好占比": float((RAND["风险变好项数"] == 3).mean()),
        "跟踪 12 个月的分位 (随机中低于它的占比)": float((RAND["收力度−固定 年化%"] < REF["跟踪 12 个月 (指数层面计费)"]["收力度−固定 年化%"]).mean())}

YR = pd.DataFrame(NETS).groupby(C.IDX.year).sum() * 100
EPI = {"2015 下半年股灾": ("2015-06", "2016-01"), "2021 年春抱团瓦解": ("2021-02", "2021-03"), "2024 年初小微急跌": ("2024-01", "2024-02"), "2026-05 以来": ("2026-05", "2026-12")}
EPIT = pd.DataFrame({k: {e: float(v.loc[a:b].sum() * 100) for e, (a, b) in EPI.items()} for k, v in NETS.items()}).T
RES.to_csv(OUT / "vol_only_results.csv", index=False, encoding="utf-8-sig"); PROF.to_csv(OUT / "profile.csv", encoding="utf-8-sig")
pd.DataFrame(NETS).to_csv(OUT / "monthly_excess.csv", encoding="utf-8-sig"); YR.to_csv(OUT / "yearly.csv", encoding="utf-8-sig")
EPIT.to_csv(OUT / "episodes.csv", encoding="utf-8-sig"); PAIRS.to_csv(OUT / "diag_fixed_pairs.csv", index=False, encoding="utf-8-sig")
RAND.to_csv(OUT / "diag_random_pairs.csv", index=False, encoding="utf-8-sig")
pd.DataFrame(B["W1"][C.EVAL], index=C.IDX, columns=[CN[s] for s in STY]).to_csv(OUT / "weights_per_style.csv", encoding="utf-8-sig")
pd.DataFrame({"λ 整体": B["lam2"][C.EVAL], **{f"λ {CN[s]}": B["lam_s"][C.EVAL, i] for i, s in enumerate(STY)}}, index=C.IDX).to_csv(OUT / "lambda.csv", encoding="utf-8-sig")
SUMM = {"样本": [str(C.IDX[0].date()), str(C.IDX[-1].date()), len(C.IDX)], "防前视": LA, "判定": {r["规则"]: r["成立"] for r in ROWS},
        "诊断·随机风格对": RSUM, "诊断·跟踪12个月参照": REF, "诊断·固定风格对 收力度为正的对数": int((PAIRS["收力度−固定 年化%"] > 0).sum()),
        "诊断·固定风格对 t≥2 的对数": int((PAIRS["t"] >= 2).sum()), "诊断·固定风格对 三项风险都变好的对数": int((PAIRS["风险变好项数"] == 3).sum())}
(OUT / "r53_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 50)
print(RES.T.to_string()); print(PROF.round(2).to_string()); print(PAIRS.round(2).to_string()); print(YR.round(1).to_string()); print(EPIT.round(1).to_string())
print(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float))

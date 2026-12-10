"""第四十二轮 (SPEC.4.80): 风格从「筛子」改「约束」。
综合因子 (我方口径, 第三十九/四十轮) 在整个域里选股; 组合的六个风格暴露对域基准 (流通市值加权) 偏离 ≤ 上限。
三种组合: 甲 不约束 (域内前 N 等权) / 乙 风格约束 (线性规划, 上限 0.1·0.3·0.5, 单只 ≤ 1/N) / 丙 现行风格增强等权 (第二十八轮)。
用法: STYLE_LIVE=1 PYTHONPATH=.:strategy/panyue/tool/style_index_monitor/exploration .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r42_style_constraint.py"""
from __future__ import annotations

import json
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linprog

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_lib as DL  # noqa: E402
import r40_internal_diff_ablation as A  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r42" / "results"; OUT.mkdir(parents=True, exist_ok=True)
C, sig, T, T0, TR, MV, H2 = A.C, A.sig, A.T, A.T0, A.TR, A.MV, A.H2
assert DL.C is C and DL.SZ.shape[2] == len(STY)
SZ = DL.SZ
CAPS = (0.1, 0.3, 0.5); MAIN = 0.3
SN = [CN[s] for s in STY]
PER = sig[T0:TR]

S, _ = A.composites((A.MINE["单调"], A.MINE["加权"], A.MINE["缺值"], A.MINE["滞后"], A.MINE["最少期数"]))


def solve(score, F, eb, wmax, cap):
    """max score·w  s.t. Σw=1, 0≤w≤wmax, |F'w − eb| ≤ cap。无解时上限逐次 ×1.5, 返回 (w, 实际上限)。"""
    m = len(score); A_ub = np.vstack([F.T, -F.T]); c = cap
    for _ in range(12):
        b_ub = np.concatenate([eb + c, -(eb - c)])
        r = linprog(-score, A_ub=A_ub, b_ub=b_ub, A_eq=np.ones((1, m)), b_eq=[1.0], bounds=(0, wmax), method="highs")
        if r.status == 0:
            w = np.clip(r.x, 0, None); return w / w.sum(), c
        c *= 1.5
    raise RuntimeError("约束放宽 12 次仍无解")


def build(dom):
    mask = DL.DOMAINS[dom]
    W = {"甲 不约束": np.zeros((T, C.n), np.float32)} | {f"乙 约束{c}": np.zeros((T, C.n), np.float32) for c in CAPS}
    expo, relax, nhold = [], {c: 0 for c in CAPS}, {k: [] for k in W}
    for t in range(T0, TR):
        di = np.flatnonzero(mask[t])
        if len(di) < 20 or np.isnan(S[t, di]).all():
            continue
        N = A.n_rule(len(di), "规则")
        wb = np.nan_to_num(MV[t, di]); wb = wb / wb.sum(); eb = wb @ SZ[t, di]
        cand = di[~np.isnan(S[t, di])]; sc = S[t, cand].astype(float); F = SZ[t, cand].astype(float)
        pb = A.top(di, S[t, di], N)
        if len(pb) < 5:
            continue
        W["甲 不约束"][t, pb] = 1 / len(pb); nhold["甲 不约束"].append(len(pb))
        expo.append({"月末": sig[t], "组合": "甲 不约束", **dict(zip(SN, np.abs(SZ[t, pb].mean(axis=0) - eb)))})
        wmax = 1.0 / min(N, len(cand))
        for c in CAPS:
            w, used = solve(sc, F, eb, wmax, c)
            relax[c] += used > c + 1e-12
            k = f"乙 约束{c}"; W[k][t, cand] = w; nhold[k].append(int((w > 1e-6).sum()))
            expo.append({"月末": sig[t], "组合": k, **dict(zip(SN, np.abs(F.T @ w - eb)))})
    return W, pd.DataFrame(expo), relax, {k: float(np.mean(v)) for k, v in nhold.items()}


def run_full(Wk):
    Wk = Wk.copy(); Wk[TR:] = 0
    return C.run(Wk, T0).iloc[:TR - T0]


def half_stats(r, b):
    out = A.stats(r, b)
    for nm, q in (("前段", r.index < H2), ("后段", r.index >= H2)):
        s = A.stats(r[q], b)
        out[f"{nm}信息比率"] = s.get("信息比率", np.nan); out[f"{nm}年化超额%"] = s.get("年化超额%", np.nan)
    return out


AM = pd.read_csv(PL.ROUNDS / "r28" / "results" / "alloc_monthly_net.csv", index_col=0, parse_dates=True)
rows, NETS, EXPO, RELAX, BENCH = [], {}, [], {}, {}
t_start = time.time()
for dom in DL.NAMES:
    W, ex, relax, nh = build(dom)
    b = A.bench_of(dom); BENCH[dom] = b
    ex["域"] = dom; EXPO.append(ex); RELAX[dom] = relax
    for k, Wk in W.items():
        res = run_full(Wk); NETS[(dom, k)] = res["net"]
        rows.append({"域": dom, "组合": k, **half_stats(res["net"], b), "单边月换手%": float(res["turn"].iloc[1:].mean() * 100), "平均持股": nh[k]})
    ew = AM[f"{dom}|等权"].reindex(PER); NETS[(dom, "丙 现行风格增强等权")] = ew
    rows.append({"域": dom, "组合": "丙 现行风格增强等权", **half_stats(ew, b)})
    print(f"{dom} 完成 {time.time() - t_start:.0f}s 放宽月数 {relax}", flush=True)

TAB = pd.DataFrame(rows); TAB.round(4).to_csv(OUT / "r42_table.csv", index=False, encoding="utf-8")
EX = pd.concat(EXPO); EX.to_csv(OUT / "exposure_deviation_monthly.csv", index=False, encoding="utf-8")
with open(OUT / "r42_nets.pkl", "wb") as fh:
    pickle.dump({"nets": NETS, "bench": BENCH}, fh)


# ── 判定 ──
def piv(col):
    return TAB.pivot(index="域", columns="组合", values=col).reindex(DL.NAMES)


IR, XS, DD = piv("信息比率"), piv("年化超额%"), piv("超额最大回撤%")
IR1, IR2 = piv("前段信息比率"), piv("后段信息比率")
J, K, E = "甲 不约束", f"乙 约束{MAIN}", "丙 现行风格增强等权"


def excess(dom, k):
    r = NETS[(dom, k)].dropna(); return np.log1p(r) - np.log1p(BENCH[dom].reindex(r.index))


def paired(k1, k2):
    D = pd.DataFrame({dom: excess(dom, k1) - excess(dom, k2) for dom in DL.NAMES})
    m = D.mean(axis=1).dropna()
    return D, {"每年%": float(m.mean() * 1200), "t": float(m.mean() / m.std() * np.sqrt(len(m))),
               "前段每年%": float(m[m.index < H2].mean() * 1200), "后段每年%": float(m[m.index >= H2].mean() * 1200),
               "为正的域": int((D.mean() > 0).sum())}


summ = {"主档": MAIN, "放宽月数": RELAX}
for c in CAPS:
    k = f"乙 约束{c}"; dIR = IR[k] - IR[J]
    summ[f"约束{c} 对 不约束"] = {"信息比率提高的域": int((dIR > 0).sum()), "信息比率差中位数": float(dIR.median()),
                              "超额回撤变浅的域": int((DD[k] > DD[J]).sum()), "前段信息比率差中位数": float((IR1[k] - IR1[J]).median()),
                              "后段信息比率差中位数": float((IR2[k] - IR2[J]).median()), "年化超额差中位数%": float((XS[k] - XS[J]).median()),
                              "配对超额差": paired(k, J)[1]}
    summ[f"约束{c} 对 现行等权"] = {"信息比率更高的域": int((IR[k] > IR[E]).sum()), "年化超额更高的域": int((XS[k] > XS[E]).sum()),
                               "信息比率差中位数": float((IR[k] - IR[E]).median()), "年化超额差中位数%": float((XS[k] - XS[E]).median()),
                               "配对超额差": paired(k, E)[1]}
summ["不约束 对 现行等权"] = {"信息比率更高的域": int((IR[J] > IR[E]).sum()), "年化超额更高的域": int((XS[J] > XS[E]).sum()), "配对超额差": paired(J, E)[1]}
m1 = summ[f"约束{MAIN} 对 不约束"]; m2 = summ[f"约束{MAIN} 对 现行等权"]
summ["判定"] = {
    "成立一 约束能控风险": bool(m1["信息比率提高的域"] >= 12 and m1["信息比率差中位数"] > 0 and m1["超额回撤变浅的域"] >= 12
                         and m1["前段信息比率差中位数"] > 0 and m1["后段信息比率差中位数"] > 0 and m1["年化超额差中位数%"] >= -2),
    "成立二 可替代现行模型": bool(m2["信息比率更高的域"] >= 10 and m2["年化超额更高的域"] >= 10)}
summ["18域中位数"] = {k: {"信息比率": float(IR[k].median()), "年化超额%": float(XS[k].median()), "超额最大回撤%": float(DD[k].median())} for k in IR.columns}
summ["暴露偏离月均绝对值"] = EX.groupby("组合")[SN].mean().round(3).to_dict(orient="index")
summ["换手与持股"] = TAB.groupby("组合")[["单边月换手%", "平均持股"]].median().round(1).to_dict(orient="index")
(OUT / "r42_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print(json.dumps(summ, ensure_ascii=False, indent=1, default=float))
print("DONE")

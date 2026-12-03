"""第四十三轮 (SPEC.4.82): 评价框架 —— 时间窗口、防前视自动测试 (含效力检验)、18 域配对增量、噪声底、复核既有结论。
用法: STYLE_LIVE=1 PYTHONPATH=.:strategy/panyue/tool/style_index_monitor/exploration .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r43_eval_framework.py [lookahead|floor|all]"""
from __future__ import annotations

import hashlib
import json
import pickle
import shutil
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
from scipy.optimize import linprog

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_lib as DL  # noqa: E402
import eval_lib as EV  # noqa: E402
import r17_lib as RL  # noqa: E402
import r40_internal_diff_ablation as A  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r43" / "results"; OUT.mkdir(parents=True, exist_ok=True)
C, FA, T0, TR, T = A.C, A.FA, A.T0, A.TR, A.T
CLK = EV.Clock(C.sig, C.exit); CLK.assert_gap(2, start=2, end=TR + 2)
NAMES = DL.NAMES
THETA = json.loads((PL.ROUNDS / "r26" / "results" / "r26_summary.json").read_text(encoding="utf-8"))["采用的门槛"]
CUT_MONTHS = ("2015-06", "2017-06", "2019-06", "2021-06", "2023-06", "2026-06")
CUTS = [int(np.flatnonzero(C.sig.strftime("%Y-%m") == m)[0]) for m in CUT_MONTHS]
assert all(T0 <= c < TR for c in CUTS)
PROD_DOMS = ("全市场", "沪深300", "中证1000", "科技")
t_start = time.time()


def log(*a):
    print(f"[{time.time() - t_start:6.0f}s]", *a, flush=True)


# ---------------------------------------------------------------- 由收益面板算出的全部统计量 (秩相关、五分组)
def five_groups(R):
    G = np.full((FA.F, T, 5), np.nan, dtype=np.float32)
    for t in range(TR):
        idx = np.flatnonzero(C.U[t] & ~np.isnan(R[t]))
        if len(idx) < 500:
            continue
        X = FA.R[:, t, idx].astype(np.float32); y = R[t, idx]; q = np.clip(np.floor(X * 5), 0, 4)
        for g in range(5):
            m = (q == g); cnt = m.sum(axis=1)
            G[:, t, g] = np.where(cnt >= 20, (m * y[None, :]).sum(axis=1) / np.maximum(cnt, 1), np.nan)
    return G


STAT = {}


def stats_of(R):
    key = hashlib.md5(R.tobytes()).hexdigest()
    if key not in STAT:
        if R is C.RET:
            STAT[key] = (A.IC, A.G)
        else:
            IC, _, _ = RL.factor_monthly(SimpleNamespace(U=C.U, RET=R, T=C.T), FA, TR); STAT[key] = (IC, five_groups(R))
    return STAT[key]


# ---------------------------------------------------------------- 综合因子 (第三十九/四十/四十二轮我方口径, 窗口改由 Clock 给出)
def composite(IC, G, months, win=60, minc=48, thr=0.3, leak=None):
    """返回 {月: (综合分行, 入选因子, 权重)}。leak: None / "窗口止于t-1" / "权重含第t期" (后两个是已知前视写法, 只用于效力检验)。"""
    out = {}
    for t in months:
        lo, hi = CLK.window(t, win)
        if leak == "窗口止于t-1":
            lo, hi = lo + 1, hi + 1
        w = IC[:, lo:hi]; cnt = (~np.isnan(w)).sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            mu, sd = np.nanmean(w, axis=1), np.nanstd(w, axis=1, ddof=1)
            ts = mu / sd * np.sqrt(cnt)
            mo = A.mono_of(np.nanmean(G[:, lo:hi, :], axis=1))
        ok = (cnt >= minc) & (np.abs(np.nan_to_num(ts)) >= 2) & (np.abs(np.nan_to_num(mo)) >= thr)
        f = np.flatnonzero(ok)
        if len(f) < 5:
            continue
        ir = (mu / sd)[f]
        if leak == "权重含第t期":
            x = IC[f, lo:t + 1]
            with np.errstate(invalid="ignore", divide="ignore"):
                ir = np.nanmean(x, axis=1) / np.nanstd(x, axis=1, ddof=1)
        ua = np.flatnonzero(C.U[t]); Xf = FA.R[f, t][:, ua].astype(np.float32); okx = ~np.isnan(Xf)
        s = np.where(okx, (Xf - 0.5) * ir[:, None], 0.0).sum(axis=0) / max(np.abs(ir).sum(), 1e-12)
        s[okx.sum(axis=0) < len(f) / 2] = np.nan
        row = np.full(C.n, np.nan, dtype=np.float32); row[ua] = s
        out[t] = (row, f, ir)
    return out


def as_panel(comp):
    S = np.full((T, C.n), np.nan, dtype=np.float32)
    for t, (row, _, _) in comp.items():
        S[t] = row
    return S


def topn(S, t, dom, mult=1.0):
    di = np.flatnonzero(DL.DOMAINS[dom][t])
    if len(di) < 20 or np.isnan(S[t, di]).all():
        return None, di
    N = int(round(A.n_rule(len(di), "规则") * mult))
    pb = A.top(di, S[t, di], N)
    return (pb if len(pb) >= 5 else None), di


def run_top(S, dom, mult=1.0):
    W = np.zeros((T, C.n), np.float32)
    for t in range(T0, TR):
        pb, _ = topn(S, t, dom, mult)
        if pb is not None:
            W[t, pb] = 1 / len(pb)
    return A.run(W)


def solve(score, F, eb, wmax, cap):
    """同第四十二轮: max score·w, Σw=1, 0≤w≤wmax, |F'w − eb| ≤ cap; 无解时上限逐次 ×1.5。"""
    m = len(score); A_ub = np.vstack([F.T, -F.T]); c = cap
    for _ in range(12):
        r = linprog(-score, A_ub=A_ub, b_ub=np.concatenate([eb + c, -(eb - c)]), A_eq=np.ones((1, m)), b_eq=[1.0], bounds=(0, wmax), method="highs")
        if r.status == 0:
            w = np.clip(r.x, 0, None); return w / w.sum()
        c *= 1.5
    raise RuntimeError("无解")


# ---------------------------------------------------------------- 被测管线 (run_fn: 收益面板, 月份 → {月: {项: 数组}})
def pipe_composite(leak=None):
    def fn(R, months):
        IC, G = stats_of(R); comp = composite(IC, G, months, leak=leak); S = as_panel(comp); out = {}
        for t in months:
            if t not in comp:
                continue
            row, f, ir = comp[t]; d = {"综合分": row, "入选因子": f, "因子权重": ir}
            if leak is None:
                for dom in NAMES:
                    pb, _ = topn(S, t, dom); d[f"持仓·{dom}"] = np.array([], int) if pb is None else pb
            out[t] = d
        return out
    return fn


def pipe_constraint(R, months):
    IC, G = stats_of(R); comp = composite(IC, G, months); out = {}
    for t in months:
        if t not in comp:
            continue
        S = comp[t][0]; d = {}
        for dom in NAMES:
            di = np.flatnonzero(DL.DOMAINS[dom][t])
            if len(di) < 20 or np.isnan(S[di]).all():
                continue
            N = A.n_rule(len(di), "规则"); wb = np.nan_to_num(C.MV[t, di]); wb = wb / wb.sum(); eb = wb @ DL.SZ[t, di]
            cand = di[~np.isnan(S[di])]
            d[f"约束0.3权重·{dom}"] = solve(S[cand].astype(float), DL.SZ[t, cand].astype(float), eb, 1.0 / min(N, len(cand)), 0.3)
        out[t] = d
    return out


def pipe_production(dom):
    def fn(R, months):
        IC, _ = stats_of(R); tmp = Path(tempfile.mkdtemp(dir=OUT.parent))
        saved = (DL.RET, DL.IC_ALL, DL.CACHE, DL.CACHE2)
        DL.RET, DL.IC_ALL, DL.CACHE, DL.CACHE2 = R, (DL.IC_ALL if R is C.RET else IC), tmp, tmp
        try:
            o = DL.build_domain_v2(dom, DL.DOMAINS[dom], THETA)
        finally:
            DL.RET, DL.IC_ALL, DL.CACHE, DL.CACHE2 = saved; shutil.rmtree(tmp, ignore_errors=True)
        emp = np.array([], int); out = {}
        for t in months:
            d = {"残差增强": o["picks"]["残差增强"].get(t, emp)}
            for s in STY:
                d[f"保留·{CN[s]}"] = o["picks"]["保留"][CN[s]].get(t, emp); d[f"五个都做·{CN[s]}"] = o["picks"]["五个都做"][CN[s]].get(t, emp)
            if t in o["sets"]:
                d["入选因子"] = {k: v for k, v in o["sets"][t].items()}
            out[t] = d
        return out
    return fn


def stage_lookahead():
    PERT = {c: EV.perturb_after(C.RET, CLK, c) for c in CUTS}
    for c in CUTS:
        stats_of(PERT[c]); log("扰动面板统计量", CLK.sig[c].date())
    upto = lambda c: list(range(T0, c + 1))                                            # noqa: E731
    only = lambda c: [c]                                                               # noqa: E731
    tabs = [EV.lookahead_check(pipe_composite(), C.RET, CLK, CUTS, upto, perturbed=PERT.get, label="甲 综合因子+域内前N")]
    log("甲 完成"); tabs.append(EV.lookahead_check(pipe_constraint, C.RET, CLK, CUTS, only, perturbed=PERT.get, label="乙 风格约束0.3")); log("乙 完成")
    for nm, lk in (("效力·窗口止于t−1", "窗口止于t-1"), ("效力·权重含第t期", "权重含第t期")):
        tabs.append(EV.lookahead_check(pipe_composite(lk), C.RET, CLK, CUTS, only, perturbed=PERT.get, label=nm)); log(nm, "完成")
    for dom in PROD_DOMS:
        tabs.append(EV.lookahead_check(pipe_production(dom), C.RET, CLK, CUTS, upto, perturbed=PERT.get, label=f"丙 现行风格增强·{dom}")); log("丙", dom, "完成")
    TAB = pd.concat(tabs, ignore_index=True); TAB.to_csv(OUT / "lookahead_check.csv", index=False, encoding="utf-8")
    g = TAB.groupby("管线").agg(比对项次=("比对月数", "sum"), 不一致项次=("不一致月数", "sum"))
    g["检验月中有不一致的"] = TAB[TAB["不一致月数"] > 0].groupby("管线")["检验月"].nunique().reindex(g.index).fillna(0).astype(int)
    print(g.to_string()); return g


# ---------------------------------------------------------------- 噪声底与复核
PLACEBOS = {"窗口48个月": dict(win=48, minc=38), "窗口72个月": dict(win=72, minc=58), "最少期数36": dict(minc=36), "不设最少期数": dict(minc=0),
            "持股×2/3": dict(mult=2 / 3), "持股×1.5": dict(mult=1.5), "单调门槛0.25": dict(thr=0.25), "单调门槛0.35": dict(thr=0.35)}


def stage_floor():
    R42 = pickle.load(open(PL.ROUNDS / "r42" / "results" / "r42_nets.pkl", "rb")); BENCH = R42["bench"]; N42 = R42["nets"]
    months = list(range(T0, TR)); base_comp = composite(A.IC, A.G, months); S0 = as_panel(base_comp)
    S_r42, _ = A.composites(("平均", "IR", "剔除", 2, 48))
    assert np.array_equal(S0[T0:TR], S_r42[T0:TR], equal_nan=True), "新写的综合分与第四十二轮不一致"
    log("综合分与第四十二轮逐位一致")
    base = {d: run_top(S0, d) for d in NAMES}
    dev = max(float((base[d] - N42[(d, "甲 不约束")]).abs().max()) for d in NAMES); log("甲净收益与第四十二轮最大差", dev); assert dev < 1e-9
    PL_NETS, PL_SUM, PL_D = {}, {}, {}
    for nm, kw in PLACEBOS.items():
        kw = dict(kw); mult = kw.pop("mult", 1.0)
        S = S0 if not kw else as_panel(composite(A.IC, A.G, months, **kw))
        nets = {d: run_top(S, d, mult) for d in NAMES}; PL_NETS[nm] = nets
        PL_D[nm], PL_SUM[nm] = EV.paired(nets, base, BENCH, NAMES); log("安慰剂", nm, {k: round(v, 2) for k, v in PL_SUM[nm].items()})
    floor = EV.noise_floor(PL_SUM); log("噪声底", floor)

    R40 = pd.read_pickle(PL.ROUNDS / "r40" / "results" / "r40_nets.pkl")["NET2"]
    J, E = "甲 不约束", "丙 现行风格增强等权"
    CHECK = {"甲 主导风格池增量 (我的口径)": ({d: R40[(d, "我的口径")][0] for d in NAMES}, {d: R40[(d, "我的口径")][1] for d in NAMES}),
             "乙 内部口径去前视的池子增量": ({d: R40[(d, "内部口径·窗口 t−2")][0] for d in NAMES}, {d: R40[(d, "内部口径·窗口 t−2")][1] for d in NAMES})}
    for c in (0.1, 0.3, 0.5):
        CHECK[f"丙 约束{c} − 不约束"] = ({d: N42[(d, f"乙 约束{c}")] for d in NAMES}, {d: N42[(d, J)] for d in NAMES})
    CHECK["丁 约束0.3 − 现行风格增强等权"] = ({d: N42[(d, "乙 约束0.3")] for d in NAMES}, {d: N42[(d, E)] for d in NAMES})
    CHECK["丁 不约束 − 现行风格增强等权"] = ({d: N42[(d, J)] for d in NAMES}, {d: N42[(d, E)] for d in NAMES})
    RC_SUM, RC_D, rows = {}, {}, []
    for nm, (a, b) in CHECK.items():
        RC_D[nm], RC_SUM[nm] = EV.paired(a, b, BENCH, NAMES); v = EV.verdict(RC_SUM[nm], floor)
        rows.append({"被复核项": nm, **{k: round(x, 3) if isinstance(x, float) else x for k, x in RC_SUM[nm].items()}, **v}); log("复核", nm, v["结论"])
    RC = pd.DataFrame(rows); RC.to_csv(OUT / "recheck.csv", index=False, encoding="utf-8")
    PT = pd.DataFrame([{"扰动": k, **v} for k, v in PL_SUM.items()]); PT.round(3).to_csv(OUT / "placebo_increments.csv", index=False, encoding="utf-8")
    pickle.dump({"placebo_D": PL_D, "recheck_D": RC_D, "floor": floor}, open(OUT / "r43_paired.pkl", "wb"))
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
    print(PT.round(2).to_string(index=False)); print(RC.to_string(index=False))
    return floor, PT, RC


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    summ = {}
    if what in ("floor", "all"):
        floor, PT, RC = stage_floor()
        summ["噪声底"] = floor; summ["安慰剂"] = PT.round(3).to_dict("records"); summ["复核"] = RC.to_dict("records")
    if what in ("lookahead", "all"):
        g = stage_lookahead(); summ["防前视"] = g.reset_index().to_dict("records")
        cur = g.drop(index=[k for k in g.index if k.startswith("效力")])
        summ["防前视判定"] = {"现行管线全部逐位相同": bool((cur["不一致项次"] == 0).all()),
                         "两个前视写法都被抓到": bool(all(g.loc[k, "检验月中有不一致的"] == len(CUTS) for k in g.index if k.startswith("效力")))}
        summ["防前视判定"]["测试合格"] = all(summ["防前视判定"].values())
    old = json.loads((OUT / "r43_summary.json").read_text(encoding="utf-8")) if (OUT / "r43_summary.json").exists() else {}
    (OUT / "r43_summary.json").write_text(json.dumps(old | summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print(json.dumps(summ.get("防前视判定", {}), ensure_ascii=False)); print("DONE")

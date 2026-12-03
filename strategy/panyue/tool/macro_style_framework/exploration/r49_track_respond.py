"""第四十九轮 (SPEC.4.95): 跟踪风格 + 应对 (风险控制)。
跟踪组合 T3 / T12 = 过去 3 / 12 个月相对中证全指超额最高的 2 个风格各半仓; 实际持仓 = 等权 + λ × (T − 等权)。
应对 A 按波动收倾斜、B 止损回中性; C 反风格价差趋势 (对照)。对照: λ=1、同平均倾斜的固定组合、λ 随机打乱 1,000 次、六风格等权。
防前视: 截止日之后的日收益换成随机数, 截止日及之前的 λ 与权重逐位不变。输出 live/rounds/r49/results/。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r49_track_respond.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_lib as EV  # noqa: E402

OUT = HERE.parent / "live" / "rounds" / "r49" / "results"; OUT.mkdir(parents=True, exist_ok=True)
SRC = HERE.parents[1] / "style_index_monitor" / "live" / "rounds" / "r13" / "results" / "style_index_ret_daily.csv"
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]; CN = dict(zip(STY, ["低波红利", "小微", "价值", "成长", "国家", "大市值"]))
PAIRS = [("lvd", "growth"), ("micro", "big")]
COST, LOOK, HIST, Q, NSHUF = 0.0015 * 2, 63, 24, 0.10, 1000
START = pd.Timestamp("2013-01-01")

RD = pd.read_csv(SRC, index_col=0, parse_dates=True)[STY + ["bench"]]
assert RD.notna().all().all()
DAYS = RD.index
SIG = DAYS.to_series().groupby(DAYS.to_period("M")).max()                 # 每月最后一个交易日
SIG = SIG[SIG.dt.to_period("M") < DAYS[-1].to_period("M")].to_numpy()   # 最后一个月未走完, 不作信号
SIG = pd.DatetimeIndex(SIG)
POS = DAYS.get_indexer(SIG)
REB = DAYS[POS + 1]                                                       # 次月首个交易日 (换仓日)
assert all(REB.month != SIG.month)
NK = len(SIG)


def hold_returns(R: pd.DataFrame) -> pd.DataFrame:
    """第 k 期: (换仓日 k, 换仓日 k+1] 的复合收益; 最后一期没有下一换仓日则为空。"""
    out = np.full((NK, R.shape[1]), np.nan); A = R.to_numpy()
    for k in range(NK - 1):
        a, b = POS[k] + 1, POS[k + 1] + 1                                # 区间 (a, b] 的日收益下标 a+1..b
        out[k] = np.prod(1 + A[a + 1: b + 1], axis=0) - 1
    return pd.DataFrame(out, index=SIG, columns=R.columns)


def signals(R: pd.DataFrame) -> dict:
    """只用信号日及之前的日收益, 返回各规则每个信号月的 λ 与目标权重。"""
    A = R.to_numpy(); nav = np.cumprod(1 + A, axis=0)
    rel = nav[POS][:, :6] / nav[POS][:, [6]]                              # 信号日相对中证全指的净值
    EW = np.full(6, 1 / 6); out = {}
    for w in (3, 12):
        T = np.full((NK, 6), np.nan)
        for k in range(w, NK):
            ex = rel[k] / rel[k - w] - 1
            T[k, np.argsort(-ex, kind="stable")[:2]] = 0.5
            T[k][np.isnan(T[k])] = 0.0
        D = T - EW                                                         # 倾斜
        # A: 本月倾斜回看 63 日的年化波动
        sig_ = np.full(NK, np.nan)
        for k in range(NK):
            if np.isfinite(D[k]).all() and POS[k] + 1 >= LOOK:
                sig_[k] = np.std(A[POS[k] + 1 - LOOK: POS[k] + 1, :6] @ D[k], ddof=1) * np.sqrt(252)
        lamA = np.ones(NK)
        for k in range(NK):
            h = sig_[:k][np.isfinite(sig_[:k])]
            if np.isfinite(sig_[k]) and len(h) >= HIST:
                lamA[k] = min(1.0, np.median(h) / sig_[k])
        # B: 已实际持有的倾斜 (λ=1) 回看 63 日的累计超额
        dD = np.full(len(DAYS), np.nan)                                     # 每日的实际倾斜收益
        for j in range(NK - 1):
            if np.isfinite(D[j]).all():
                a, b = POS[j] + 1, POS[j + 1] + 1
                dD[a + 1: b + 1] = A[a + 1: b + 1, :6] @ D[j]
        if np.isfinite(D[NK - 1]).all():
            a = POS[NK - 1] + 1; dD[a + 1:] = A[a + 1:, :6] @ D[NK - 1]
        L = np.full(NK, np.nan)
        for k in range(NK):
            win = dD[POS[k] + 1 - LOOK: POS[k] + 1]
            if POS[k] + 1 >= LOOK and np.isfinite(win).all():
                L[k] = win.sum()
        lamB = np.ones(NK)
        for k in range(NK):
            h = L[:k][np.isfinite(L[:k])]
            if np.isfinite(L[k]) and len(h) >= HIST and L[k] < np.quantile(h, Q):
                lamB[k] = 0.0
        out[f"T{w}"] = {"T": T, "D": D, "A": lamA, "B": lamB, "sigma": sig_, "L": L}
    C = np.full((NK, 6), 1 / 6)
    for k in range(NK):
        if k < 12:
            C[k] = np.nan; continue
        for a, b in PAIRS:
            ia, ib = STY.index(a), STY.index(b)
            sp = np.log(rel[k, ia] / rel[k - 12, ia]) - np.log(rel[k, ib] / rel[k - 12, ib])
            if sp != 0:
                hi, lo = (ia, ib) if sp > 0 else (ib, ia)
                C[k, hi] += 1 / 12; C[k, lo] -= 1 / 12
    out["C"] = C
    return out


# ── 防前视自测 ──
SG = signals(RD)
rng = np.random.default_rng(20261129)
LA = {}
for c in (60, 120, NK - 6):
    cut = SIG[c]; R2 = RD.copy(); m = R2.index > cut
    R2.loc[m] = rng.normal(0, 0.012, size=(m.sum(), R2.shape[1]))
    S2 = signals(R2); ok = True
    for key in ("T3", "T12"):
        for f in ("T", "A", "B"):
            a, b = SG[key][f][: c + 1], S2[key][f][: c + 1]
            ok &= bool(np.array_equal(a, b, equal_nan=True))
    ok &= bool(np.array_equal(SG["C"][: c + 1], S2["C"][: c + 1], equal_nan=True))
    changed = not np.array_equal(SG["T12"]["A"][c + 1:], S2["T12"]["A"][c + 1:], equal_nan=True)
    LA[str(cut.date())] = {"截止前逐位相同": ok, "截止后确有变化(检验有效)": bool(changed)}
    assert ok, ("前视", cut)
print("防前视:", LA)

HR = hold_returns(RD)
HS, HB = HR[STY].to_numpy(), HR["bench"].to_numpy()
EVAL = (SIG >= START) & np.isfinite(HB)
IDX = SIG[EVAL]
EWW = np.full((NK, 6), 1 / 6)


def run(W: np.ndarray) -> pd.Series:
    W = W[EVAL]; turn = np.r_[0.0, np.abs(np.diff(W, axis=0)).sum(1) / 2]
    net = (W * HS[EVAL]).sum(1) - turn * COST
    return pd.Series(np.log1p(net) - np.log1p(HB[EVAL]), index=IDX)


def risk(x: pd.Series) -> dict:
    nav = x.cumsum(); dd = float((nav - nav.cummax()).min())
    w12 = float(x.rolling(12).sum().min()); n5 = int(np.ceil(0.05 * len(x)))
    return {"最大回撤": dd, "最差12月": w12, "最差5%月均": float(np.sort(x.to_numpy())[:n5].mean())}


def halves_dd(x: pd.Series) -> tuple[float, float]:
    f = lambda s: float((s.cumsum() - s.cumsum().cummax()).min())  # noqa: E731
    return f(x[x.index < EV.H2]), f(x[x.index >= EV.H2])


def desc(x: pd.Series) -> dict:
    return {"年化%": float(x.mean() * 1200), "信息比率": float(x.mean() / x.std() * np.sqrt(12)), **{k: v * 100 for k, v in risk(x).items()}}


ROWS, NETS, LAM, SHUF = [], {"六风格等权": run(EWW)}, {}, {}
KEYS = ["最大回撤", "最差12月", "最差5%月均"]
for key in ("T3", "T12"):
    g = SG[key]; D = g["D"]
    base = run(EWW + D); NETS[f"{key} 跟踪 (λ=1)"] = base
    for rule, nm in (("A", "按波动收倾斜"), ("B", "止损回中性")):
        lam = g[rule]; lbar = float(lam[EVAL].mean()); LAM[f"{key}·{rule}"] = pd.Series(lam[EVAL], index=IDX)
        x = run(EWW + lam[:, None] * D); st = run(EWW + lbar * D)
        NETS[f"{key} + {nm}"] = x; NETS[f"{key} 固定倾斜 λ={lbar:.2f}"] = st
        rx, rs = risk(x), risk(st)
        sh = {k: [] for k in KEYS}; le = lam[EVAL].copy(); pr = np.random.default_rng({"T3A": 491, "T3B": 492, "T12A": 493, "T12B": 494}[key + rule])
        for _ in range(NSHUF):
            lp = lam.copy(); lp[EVAL] = pr.permutation(le)
            r_ = risk(run(EWW + lp[:, None] * D))
            for k in KEYS:
                sh[k].append(r_[k])
        beat = {k: float(np.mean(np.array(sh[k]) < rx[k])) for k in KEYS}   # 打乱结果比规则差的比例
        SHUF[f"{key}·{rule}"] = {k: np.percentile(sh[k], [5, 50, 95]).tolist() for k in KEYS}
        hx, hs = halves_dd(x), halves_dd(st); diff = x - st
        c1 = all(rx[k] > rs[k] for k in KEYS); c2 = sum(beat[k] >= 0.95 for k in KEYS) >= 2
        c3 = hx[0] >= hs[0] and hx[1] >= hs[1]; t = EV.nw_t(diff.to_numpy()); c4 = t > -2
        ROWS.append({"跟踪": key, "应对": nm, "平均λ": lbar, "λ<1 的月份占比": float((le < 1).mean()),
                     **{f"规则·{k}%": rx[k] * 100 for k in KEYS}, **{f"固定·{k}%": rs[k] * 100 for k in KEYS},
                     **{f"λ=1·{k}%": risk(base)[k] * 100 for k in KEYS},
                     **{f"优于打乱比例·{k}": beat[k] for k in KEYS},
                     "前段回撤 规则/固定%": f"{hx[0] * 100:.1f} / {hs[0] * 100:.1f}", "后段回撤 规则/固定%": f"{hx[1] * 100:.1f} / {hs[1] * 100:.1f}",
                     "年化 规则%": float(x.mean() * 1200), "年化 固定%": float(st.mean() * 1200), "年化 λ=1%": float(base.mean() * 1200),
                     "对固定 年化差%": float(diff.mean() * 1200), "对固定 t": t,
                     "判据1 三项优于固定": c1, "判据2 两项优于打乱95%": c2, "判据3 两段回撤不差": c3, "判据4 收益不显著变差": c4,
                     "成立": bool(c1 and c2 and c3 and c4)})
RES = pd.DataFrame(ROWS)

# C 反风格价差趋势 (收益口径)
xc = run(SG["C"]); NETS["反风格价差趋势"] = xc
cw = SG["C"][EVAL].mean(0); xcs = run(np.tile(cw, (NK, 1))); ew = NETS["六风格等权"]
d1, d2 = xc - ew, xc - xcs
CRES = {"对等权 年化%": float(d1.mean() * 1200), "对等权 t": EV.nw_t(d1.to_numpy()), "前段%": float(d1[d1.index < EV.H2].mean() * 1200),
        "后段%": float(d1[d1.index >= EV.H2].mean() * 1200), "对固定 年化%": float(d2.mean() * 1200), "对固定 t": EV.nw_t(d2.to_numpy()), **desc(xc)}
CRES["成立"] = bool(CRES["对等权 t"] >= 2 and CRES["前段%"] > 0 and CRES["后段%"] > 0 and CRES["对固定 t"] >= 2)

VERD = {f"{r}": bool(RES[RES["应对"] == r]["成立"].all()) for r in RES["应对"].unique()}
DESC = pd.DataFrame({k: desc(v) for k, v in NETS.items()}).T
RES.to_csv(OUT / "respond_results.csv", index=False, encoding="utf-8-sig")
DESC.to_csv(OUT / "portfolio_desc.csv", encoding="utf-8-sig")
pd.DataFrame(NETS).to_csv(OUT / "monthly_excess.csv", encoding="utf-8-sig")
pd.DataFrame(LAM).to_csv(OUT / "lambda.csv", encoding="utf-8-sig")
SUMM = {"样本": [str(IDX[0].date()), str(IDX[-1].date()), int(len(IDX))], "防前视": LA, "应对规则判定(T3与T12都成立)": VERD,
        "反风格价差趋势": CRES, "随机打乱分位(5/50/95)": SHUF}
(OUT / "r49_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40)
print(RES.T.to_string()); print(DESC.round(2).to_string()); print(json.dumps({"C": CRES, "判定": VERD}, ensure_ascii=False, default=float, indent=1))

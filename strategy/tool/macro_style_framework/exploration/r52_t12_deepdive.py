"""第五十二轮 (SPEC.4.101, 描述性): 「跟踪 12 个月 + 按波动收倾斜」单策略深挖。
1 收益来源  2 失效时段  3 参数剖面 (窗口 × 持有数 × 满仓/收倾斜; 波动基准两种)  4 换手、费用与容量  5 显著性  6 赌注性质。
收益扣费口径: 个股层面合并计费 (各风格成分按配置权重合成一个股票组合, 个股权重变动含持有期漂移, 单边千 1.5)。
输出 live/rounds/r52/results/。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r52_t12_deepdive.py"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

assert os.environ.get("STYLE_LIVE") == "1", "须在延伸样本上运行 (STYLE_LIVE=1)"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1] / "style_index_monitor" / "exploration"))
import eval_lib as EV  # noqa: E402
import style_index_net as SN  # noqa: E402
import style_lib as L  # noqa: E402
from quant_core.matrix import MatrixAdapter  # noqa: E402

OUT = HERE.parent / "live" / "rounds" / "r52" / "results"; OUT.mkdir(parents=True, exist_ok=True)
SRC = HERE.parents[1] / "style_index_monitor" / "live" / "rounds" / "r13" / "results"
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]; CN = dict(zip(STY, ["低波红利", "小微", "价值", "成长", "国家", "大市值"]))
C1, HIST, LOOK, START = SN.C1, 24, 63, pd.Timestamp("2013-01-01")
EW = np.full(6, 1 / 6)

P = L.build_cache(); E = L.Engine(P)
BK = SN.style_books(P, E, SRC, STY)
RD = pd.DataFrame({s: BK[s].gross for s in STY}); RD["bench"] = E.bench.reindex(RD.index)
assert RD.notna().all().all()
DAYS = RD.index
SIG = DAYS.to_series().groupby(DAYS.to_period("M")).max()
SIG = pd.DatetimeIndex(SIG[SIG.dt.to_period("M") < DAYS[-1].to_period("M")].to_numpy()); POS = DAYS.get_indexer(SIG); NK = len(SIG)
# 策略的月份 k ↔ 风格指数的持有段 j (同一换仓日)
PSIG = pd.DatetimeIndex(P["sig"]); JOF = {d: j for j, d in enumerate(PSIG)}
J = np.array([JOF.get(d, -1) for d in SIG])
for k in range(NK - 1):
    if J[k] >= 0:
        assert P["entry"][J[k]] == DAYS[POS[k] + 1] and P["exit"][J[k]] == DAYS[POS[k + 1] + 1], SIG[k]
A_ = RD.to_numpy(); NAV = np.cumprod(1 + A_, axis=0); REL = NAV[POS][:, :6] / NAV[POS][:, [6]]
HG = np.full((NK, 7), np.nan)
for k in range(NK - 1):
    HG[k] = np.prod(1 + A_[POS[k] + 2: POS[k + 1] + 2], axis=0) - 1
EVAL = (SIG >= START) & np.isfinite(HG[:, 6]) & (J >= 0); IDX = SIG[EVAL]; KE = np.flatnonzero(EVAL)
NS = len(P["cols"])


# ── 信号 (只用信号日及之前的毛日收益) ──
def tilt_vol(k, d, n=LOOK):
    if POS[k] + 1 < n or not np.isfinite(d).all():
        return np.nan
    return np.std(A_[POS[k] + 1 - n: POS[k] + 1, :6] @ d, ddof=1) * np.sqrt(252)


def strategy(win=12, top=2, base="all"):
    """返回 dict: D 倾斜, lam, sigma, W_full, W_rule。base: all = 全部历史中位数 (现行); roll60 = 最近 60 个月中位数。"""
    T = np.full((NK, 6), np.nan)
    for k in range(win, NK):
        ex = REL[k] / REL[k - win] - 1
        T[k] = 0.0; T[k, np.argsort(-ex, kind="stable")[:top]] = 1 / top
    D = T - EW
    sg = np.array([tilt_vol(k, D[k]) for k in range(NK)])
    lam = np.ones(NK)
    for k in range(NK):
        h = sg[:k][np.isfinite(sg[:k])]
        if base == "roll60":
            h = h[-60:]
        if np.isfinite(sg[k]) and len(h) >= HIST:
            lam[k] = min(1.0, np.median(h) / sg[k])
    D0 = np.nan_to_num(D)
    return {"D": D0, "T": np.nan_to_num(T), "lam": lam, "sigma": sg, "W_full": EW + D0, "W_rule": EW + lam[:, None] * D0}


INC = strategy()
L49 = pd.read_csv(HERE.parent / "live" / "rounds" / "r49" / "results" / "lambda.csv", index_col=0, parse_dates=True)
assert np.allclose(INC["lam"][EVAL], L49["T12·A"].reindex(IDX).to_numpy(), atol=1e-10), "与第四十九轮 λ 不一致"


# ── 个股层面合并计费 ──
def stock_level(W: np.ndarray, mult: float = 1.0, keep=False) -> dict:
    """W: NK × 6 配置权重。返回月度对数超额 (净)、每期个股单边换手, keep=True 时返回每期个股买卖权重。"""
    prev_u = None; net, turn, trades = [], [], {}
    for k in range(NK - 1):
        j = J[k]
        if j < 0:
            prev_u = None; continue
        v = np.zeros(NS); grow = np.zeros(6)
        for i, s in enumerate(STY):
            if W[k, i] > 0:
                np.add.at(v, BK[s].picks[j], W[k, i] * BK[s].w0[j])
        R = HG[k, :6]
        u = np.zeros(NS)
        for i, s in enumerate(STY):
            if W[k, i] > 0:
                np.add.at(u, BK[s].picks[j], W[k, i] * (1 + R[i]) * BK[s].wend[j])
        u /= u.sum()
        t = 1.0 if prev_u is None else 0.5 * np.abs(v - prev_u).sum()
        if keep and prev_u is not None:
            trades[k] = np.abs(v - prev_u)
        prev_u = u
        if EVAL[k]:
            g = float(W[k] @ R); n = (1 + g) * (1 - 2 * t * C1 * mult) - 1
            net.append(np.log1p(n) - np.log1p(HG[k, 6])); turn.append(t)
    return {"x": pd.Series(net, index=IDX), "turn": np.array(turn), "trades": trades}


def stats(x: pd.Series) -> dict:
    nav = x.cumsum(); n5 = int(np.ceil(0.05 * len(x)))
    return {"年化%": x.mean() * 1200, "跟踪误差%": x.std() * np.sqrt(12) * 100, "信息比率": x.mean() / x.std() * np.sqrt(12),
            "最大回撤%": float((nav - nav.cummax()).min() * 100), "最差12月%": float(x.rolling(12).sum().min() * 100),
            "最差5%月均%": float(np.sort(x.to_numpy())[:n5].mean() * 100), "月胜率%": float((x > 0).mean() * 100)}


EWW = np.tile(EW, (NK, 1))
S_EW = stock_level(EWW, keep=True); S_RULE = stock_level(INC["W_rule"], keep=True); S_FULL = stock_level(INC["W_full"])
lbar = float(INC["lam"][EVAL].mean()); S_FIX = stock_level(EW + lbar * INC["D"])
x_ew, x_rule, x_fix, x_full = S_EW["x"], S_RULE["x"], S_FIX["x"], S_FULL["x"]
OUTX = pd.DataFrame({"六风格等权": x_ew, "跟踪12个月·满仓": x_full, f"跟踪12个月·固定力度 {lbar:.2f}": x_fix, "跟踪12个月·按波动收倾斜": x_rule})
OUTX.to_csv(OUT / "monthly_excess.csv", encoding="utf-8-sig")
PROF = pd.DataFrame({k: stats(v) for k, v in OUTX.items()}).T
PROF["个股层面年换手%"] = [S_EW["turn"][1:].mean() * 1200, S_FULL["turn"][1:].mean() * 1200, S_FIX["turn"][1:].mean() * 1200, S_RULE["turn"][1:].mean() * 1200]
PROF.to_csv(OUT / "profile.csv", encoding="utf-8-sig")

# ── 1 收益来源 ──
d_sel, d_time, d_tot = x_fix - x_ew, x_rule - x_fix, x_rule - x_ew
SRC1 = {k: {"年化%": v.mean() * 1200, "NW t": EV.nw_t(v.to_numpy())} for k, v in {"跟踪选择 (固定力度 − 等权)": d_sel, "力度时点 (规则 − 固定力度)": d_time, "合计 (规则 − 等权)": d_tot}.items()}
CONT = pd.DataFrame({CN[s]: INC["lam"][KE] * INC["D"][KE, i] * (HG[KE, i] - HG[KE, 6]) for i, s in enumerate(STY)}, index=IDX)
CONT_Y = (CONT.groupby(CONT.index.year).sum() * 100); CONT_Y["倾斜合计"] = CONT_Y.sum(axis=1)
CONT_Y.to_csv(OUT / "tilt_contribution_by_style_year.csv", encoding="utf-8-sig")

# ── 2 失效时段 ──
held = pd.Series([" + ".join(CN[STY[i]] for i in np.flatnonzero(INC["T"][k] > 0)) for k in KE], index=IDX)
sig_pct = pd.Series([float((INC["sigma"][:k][np.isfinite(INC["sigma"][:k])] < INC["sigma"][k]).mean()) if np.isfinite(INC["sigma"][k]) else np.nan for k in KE], index=IDX)
full_tilt = pd.Series([float(INC["D"][k] @ HG[k, :6]) for k in KE], index=IDX)
WORST = pd.DataFrame({"规则−等权%": d_tot * 100, "持有": held, "λ": INC["lam"][KE], "信号日倾斜波动的历史分位": sig_pct,
                      "满仓倾斜收益%": full_tilt * 100, "实际倾斜收益%": full_tilt * INC["lam"][KE] * 100}).sort_values("规则−等权%").head(10)
WORST.to_csv(OUT / "worst_months.csv", encoding="utf-8-sig")
cum = d_tot.cumsum(); EPI = []; pk_t, pk_v, tr_t, tr_v = None, 0.0, None, 0.0
for t, v in cum.items():
    if v >= pk_v:
        if tr_t is not None and pk_v - tr_v > 0.05:
            EPI.append((pk_t, tr_t, t, pk_v - tr_v))
        pk_t, pk_v, tr_t, tr_v = t, v, None, v
    elif tr_t is None or v < tr_v:
        tr_t, tr_v = t, v
if tr_t is not None and pk_v - tr_v > 0.05:
    EPI.append((pk_t, tr_t, None, pk_v - tr_v))
EPIS = []
for p0, tr, rec, depth in EPI:
    m = ((IDX > p0) if p0 is not None else (IDX >= IDX[0])) & (IDX <= tr)
    EPIS.append({"起 (峰值月)": str(p0.date()) if p0 is not None else "起点", "谷": str(tr.date()), "收复": str(rec.date()) if rec is not None else "未收复", "对等权回撤%": -depth * 100,
                 "期间持有": " / ".join(pd.unique(held[m])), "平均λ": float(INC["lam"][KE][m].mean()),
                 "满仓倾斜合计%": float(full_tilt[m].sum() * 100), "实际倾斜合计%": float((full_tilt * INC["lam"][KE])[m].sum() * 100)})
pd.DataFrame(EPIS).to_csv(OUT / "drawdown_episodes.csv", index=False, encoding="utf-8-sig")
# 2014 与 2024 年初的日度剖面
ZOOM = {}
for nm, (a, b) in {"2014": ("2014-01-01", "2015-01-31"), "2023-11 至 2024-03": ("2023-11-01", "2024-03-31")}.items():
    rows = []
    for k in KE:
        if pd.Timestamp(a) <= SIG[k] <= pd.Timestamp(b):
            rows.append({"信号月": str(SIG[k].date()), "持有": held[SIG[k]], "λ": float(INC["lam"][k]), "倾斜波动%": float(INC["sigma"][k] * 100),
                         "波动历史分位": float(sig_pct[SIG[k]]), "下月满仓倾斜%": float(full_tilt[SIG[k]] * 100), "下月规则−等权%": float(d_tot[SIG[k]] * 100)})
    ZOOM[nm] = rows

# ── 3 参数剖面 ──
GRID = []
for win in (6, 9, 12, 18, 24):
    for top in (1, 2, 3):
        g = strategy(win, top)
        for ver, W in (("满仓", g["W_full"]), ("按波动收倾斜", g["W_rule"])):
            x = stock_level(W)["x"]; d = x - x_ew
            GRID.append({"跟踪窗口(月)": win, "持有风格数": top, "版本": ver, "对等权 年化%": d.mean() * 1200, "对等权 t": EV.nw_t(d.to_numpy()),
                         "信息比率": stats(x)["信息比率"], "最大回撤%": stats(x)["最大回撤%"], "最差12月%": stats(x)["最差12月%"]})
GRID = pd.DataFrame(GRID); GRID.to_csv(OUT / "param_grid.csv", index=False, encoding="utf-8-sig")
R60 = strategy(12, 2, "roll60"); x60 = stock_level(R60["W_rule"])["x"]
BASE = {"全历史中位数 (现行)": {**stats(x_rule), "对等权 年化%": d_tot.mean() * 1200, "平均λ": lbar},
        "滚动 60 个月中位数": {**stats(x60), "对等权 年化%": (x60 - x_ew).mean() * 1200, "平均λ": float(R60["lam"][EVAL].mean())}}

# ── 4 换手、费用与容量 ──
COSTS = {}
for mlt in (1, 2, 3):
    xe, xr = stock_level(EWW, mlt)["x"], stock_level(INC["W_rule"], mlt)["x"]
    COSTS[f"费率 × {mlt}"] = {"等权 年化%": xe.mean() * 1200, "规则 年化%": xr.mean() * 1200, "规则 − 等权%": (xr - xe).mean() * 1200,
                            "规则−等权 t": EV.nw_t((xr - xe).to_numpy()), "规则 信息比率": stats(xr)["信息比率"]}
TURNS = {"等权 (只有指数内部调成分)": S_EW["turn"][1:].mean() * 1200, "满仓跟踪 (加上换风格)": S_FULL["turn"][1:].mean() * 1200,
         "固定力度 (换风格 × 平均力度)": S_FIX["turn"][1:].mean() * 1200, "按波动收倾斜 (再加力度变化)": S_RULE["turn"][1:].mean() * 1200}
a = MatrixAdapter()
amt = L._mat(a, "ricequant_cn_eq_stock_quote_1d_total_turnover", "2009-06-01").reindex(columns=P["cols"])
adv = amt.reindex(DAYS).rolling(20, min_periods=10).mean()
CAP = []
for aum in (1e8, 5e8, 1e9, 3e9, 5e9):
    med, p95, over, nt = [], [], [], []
    for k, tr in S_RULE["trades"].items():
        if not EVAL[k]:
            continue
        av = adv.iloc[POS[k]].to_numpy()                  # 信号日 (含) 之前 20 日均成交额 (元)
        tv = tr * aum; m = tv > 0; ok = m & np.isfinite(av) & (av > 0)
        nt.append(float(tv[m & ~ok].sum() / tv[m].sum()))           # 信号日前 20 日成交不足 10 天的股票 (多为停牌中) 的买卖额占比
        part = tv[ok] / av[ok]; w = tv[ok] / tv[ok].sum(); o = np.argsort(part); cw = np.cumsum(w[o])
        med.append(part[o][np.searchsorted(cw, 0.5)]); p95.append(part[o][min(np.searchsorted(cw, 0.95), len(o) - 1)])
        over.append(float(w[part > 0.10].sum()))
    CAP.append({"规模(亿元)": aum / 1e8, "买卖额占日均成交额 · 中位数%": np.median(med) * 100, "95%分位 · 各期中位数%": np.median(p95) * 100,
                "95%分位 · 最差一期%": np.max(p95) * 100, "超过10%的买卖额占比 · 各期均值%": np.mean(over) * 100, "超过10%的买卖额占比 · 最差一期%": np.max(over) * 100,
                "无近期成交的买卖额占比 · 各期均值%": np.mean(nt) * 100, "无近期成交 · 最差一期%": np.max(nt) * 100})
CAP = pd.DataFrame(CAP); CAP.to_csv(OUT / "capacity.csv", index=False, encoding="utf-8-sig")

# ── 5 显著性 ──
rng = np.random.default_rng(20261129)


def block_boot(d: pd.Series, n=5000, blk=12):
    x = d.to_numpy(); T = len(x); nb = int(np.ceil(T / blk)); out = np.empty(n)
    for b in range(n):
        st = rng.integers(0, T, nb); idx = (st[:, None] + np.arange(blk)[None, :]).ravel()[:T] % T
        out[b] = x[idx].mean() * 1200
    return {"年化%": float(x.mean() * 1200), "NW t": EV.nw_t(x), "自助 90% 区间": [float(np.percentile(out, 5)), float(np.percentile(out, 95))], "自助 为正概率": float((out > 0).mean())}


SIGN = {"规则 − 等权": block_boot(d_tot), "规则 − 固定力度": block_boot(d_time), "固定力度 − 等权": block_boot(d_sel)}

# ── 6 赌注性质 ──
TT = INC["T"][KE]; Wr = INC["W_rule"][KE]
runs = {}
for i, s in enumerate(STY):
    h = TT[:, i] > 0; lens = []; c = 0
    for v in h:
        if v:
            c += 1
        elif c:
            lens.append(c); c = 0
    if c:
        lens.append(c)
    runs[CN[s]] = {"被持有月份占比%": float(h.mean() * 100), "平均配置权重%": float(Wr[:, i].mean() * 100), "平均连续持有月数": float(np.mean(lens)) if lens else 0.0}
XS = np.log1p(HG[KE, :6]) - np.log1p(HG[KE, 6])[:, None]
Xr = np.c_[np.ones(len(KE)), XS]; beta = np.linalg.lstsq(Xr, x_rule.to_numpy(), rcond=None)[0]; res = x_rule.to_numpy() - Xr @ beta
REG = {"截距 年化%": float(beta[0] * 1200), **{f"{CN[s]} 系数": float(beta[i + 1]) for i, s in enumerate(STY)}, "R2": float(1 - res.var() / x_rule.var())}
mkt_up = HG[KE, 6] > 0
COND = {"中证全指上涨月": {"规则−等权 月均%": float(d_tot[mkt_up].mean() * 100), "月数": int(mkt_up.sum())},
        "中证全指下跌月": {"规则−等权 月均%": float(d_tot[~mkt_up].mean() * 100), "月数": int((~mkt_up).sum())}}
disp = pd.Series(np.std(XS, axis=1), index=IDX); hi = disp > disp.median()
COND["风格分化大的月份 (横截面离散高于中位)"] = {"规则−等权 月均%": float(d_tot[hi].mean() * 100), "月数": int(hi.sum())}
COND["风格分化小的月份"] = {"规则−等权 月均%": float(d_tot[~hi].mean() * 100), "月数": int((~hi).sum())}

YR = pd.DataFrame({"等权": x_ew, "满仓": x_full, "固定力度": x_fix, "按波动收倾斜": x_rule, "规则−等权": d_tot}).groupby(IDX.year).sum() * 100
YR.to_csv(OUT / "yearly.csv", encoding="utf-8-sig")
pd.DataFrame({"λ": INC["lam"][KE], "倾斜波动": INC["sigma"][KE], "持有": held.values, "波动分位": sig_pct.values}, index=IDX).to_csv(OUT / "lambda_path.csv", encoding="utf-8-sig")
SUMM = {"样本": [str(IDX[0].date()), str(IDX[-1].date()), len(IDX)], "收益来源": SRC1, "显著性": SIGN, "换手(年, 个股层面单边%)": TURNS, "费率敏感": COSTS,
        "波动基准": BASE, "持有频率": runs, "对六风格超额回归": REG, "条件表现": COND, "失效时段": EPIS, "放大剖面": ZOOM}
(OUT / "r52_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
print(PROF.round(2).to_string()); print(CONT_Y.round(1).to_string()); print(WORST.round(2).to_string()); print(pd.DataFrame(EPIS).round(2).to_string())
print(GRID.round(2).to_string()); print(CAP.round(2).to_string()); print(YR.round(1).to_string())
print(json.dumps({k: SUMM[k] for k in ("收益来源", "显著性", "换手(年, 个股层面单边%)", "费率敏感", "波动基准", "持有频率", "对六风格超额回归", "条件表现")}, ensure_ascii=False, indent=1, default=float))
print(json.dumps(ZOOM, ensure_ascii=False, indent=1, default=float))

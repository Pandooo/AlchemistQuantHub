"""r29 第二步 (SPEC.4.56): 只用闸门通过的预期量做五风格轮动, 对照等权 / 12 个月动量 / 同平均持仓的静态组合。
通过闸门的量 (r29_expectation_gate.py): 低波红利成分的盈利预期修正; 国家风格的 PPI 预期变化、出口预期差、国家成分的盈利预期修正。
三种用法: 理论方向直接打分 / 扩展窗口回归拟合未来 3 个月相对强弱 / 预期做 12 个月动量的开关; 持有前 2 (并列时均分) 与按名次倾斜; 月度与季度换仓。
口径同 r10: 风格指数成分持仓, 月末信号, 次月首个交易日收盘换仓, 个股层面扣费 (单边千分之 1.5), 基准中证全指全收益。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r29_rotation.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_lib as PL  # noqa: E402
from port_lib import CN, STY  # noqa: E402

OUT = PL.ROUNDS / "r29" / "results"
END = pd.Timestamp("2026-07-31")
C = PL.Ctx(); WS = C.style_weights(); sig, T = C.sig, C.T
TR = int(np.searchsorted(sig.values, np.datetime64(END), side="right"))      # 信号月末 ≤ 7 月末; 最后一期了结于 8 月初
H2 = pd.Timestamp("2021-01-01")

# ── 信号: 预期量 (日历月末) → 信号月末 ──
X = pd.read_csv(OUT / "expectation_vars.csv", index_col=0, parse_dates=True)
G = pd.read_csv(OUT / "gate_pairs.csv")
PASS = G[G["通过"]]
KEY = {v: k for k, v in CN.items()}
VARS = {s: [] for s in STY}
for _, r in PASS.iterrows():
    VARS[KEY[r["风格"]]].append((r["键"], 1 if r["事前方向"] == "+" else -1))
Xs = X.reindex([t + pd.offsets.MonthEnd(0) for t in sig]); Xs.index = sig


def zexp(s: pd.Series, minp: int = 36) -> pd.Series:
    m, sd = s.expanding(minp).mean(), s.expanding(minp).std()
    return (s - m) / sd


SCORE = pd.DataFrame(0.0, index=sig, columns=STY)
for s, lst in VARS.items():
    if lst:
        SCORE[s] = pd.concat([zexp(Xs[k]) * g for k, g in lst], axis=1).mean(axis=1, skipna=True)

# ── 风格月超额 (信号与拟合目标) ──
d = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
cal = (1 + d).groupby(pd.Grouper(freq="ME")).prod() - 1
lx = np.log1p(cal[STY]).sub(np.log1p(cal["bench"]), axis=0)
lx.index = [sig[sig <= i][-1] if (sig <= i).any() else i for i in lx.index]
lx = lx[~lx.index.duplicated()].reindex(sig)
m12 = lx.rolling(12).sum()
rel = lx.sub(lx.mean(axis=1), axis=0)                     # 相对五风格平均
fwd3 = rel.rolling(3).sum().shift(-3)                     # 未来 3 个月相对强弱 (拟合目标; 只用已实现部分)

START = max(int(np.flatnonzero(m12.notna().all(axis=1).values)[0]), int(np.flatnonzero(SCORE.abs().sum(axis=1).values > 0)[0]))
FIT0 = START + 60                                          # 拟合版至少 60 个月样本


def fitted() -> pd.DataFrame:
    P = pd.DataFrame(np.nan, index=sig, columns=STY)
    for t in range(FIT0, TR):
        for s in STY:
            ok = slice(START, t - 2)                       # 目标 fwd3 在 t−3 及以前已完全实现
            y = fwd3[s].iloc[ok]
            if VARS[s]:
                Xf = pd.concat([Xs[k].iloc[ok] * g for k, g in VARS[s]], axis=1)
                m = y.notna() & Xf.notna().all(axis=1)
                if m.sum() < 36:
                    P.iloc[t, STY.index(s)] = y.mean(); continue
                A = np.column_stack([np.ones(m.sum()), Xf[m].values]); b = np.linalg.lstsq(A, y[m].values, rcond=None)[0]
                x_now = np.array([Xs[k].iloc[t] * g for k, g in VARS[s]])
                P.iloc[t, STY.index(s)] = b[0] + b[1:] @ x_now if not np.isnan(x_now).any() else y.mean()
            else:
                P.iloc[t, STY.index(s)] = y.mean()
    return P


FIT = fitted()


def top2(score: pd.Series) -> np.ndarray:
    v = score.values.astype(float); w = np.zeros(len(v))
    if np.isnan(v).all():
        return np.full(len(v), 0.2)
    v = np.nan_to_num(v, nan=-np.inf); o = np.sort(v)[::-1]; cut = o[1]
    above = v > cut; tied = v == cut
    w[above] = 0.5; w[tied] = (1 - above.sum() * 0.5) / tied.sum()
    return w


def tilt(score: pd.Series) -> np.ndarray:
    return score.rank().values / 15 if score.notna().all() else np.full(len(STY), 0.2)


def alloc(fn, score: pd.DataFrame, t0: int, quarterly: bool) -> np.ndarray:
    A = np.zeros((T, len(STY))); last = None
    for t in range(t0, TR):
        if last is None or not quarterly or sig[t].month in (3, 6, 9, 12):
            last = fn(score.iloc[t])
        A[t] = last
    return A


def switch() -> np.ndarray:
    A = np.zeros((T, len(STY)))
    for t in range(START, TR):
        w = top2(m12.iloc[t]); sel = w > 0
        A[t] = w if (SCORE.iloc[t].values[sel] >= 0).all() else 0.2
    return A


ew = np.zeros((T, len(STY))); ew[START:TR] = 0.2
RULES = {"五风格等权": ew, "12 个月最强 2 个": alloc(top2, m12, START, False)}
for q in (False, True):
    tag = "季度" if q else "月度"
    RULES[f"直接打分 · 前 2 · {tag}"] = alloc(top2, SCORE, START, q)
    RULES[f"直接打分 · 倾斜 · {tag}"] = alloc(tilt, SCORE, START, q)
    RULES[f"拟合 · 前 2 · {tag}"] = alloc(top2, FIT, FIT0, q)
    RULES[f"拟合 · 倾斜 · {tag}"] = alloc(tilt, FIT, FIT0, q)
RULES["开关 · 动量前 2 或等权"] = switch()


def run(A: np.ndarray, t0: int) -> pd.DataFrame:
    W = np.zeros((T, C.n), dtype=np.float32)
    for j, s in enumerate(STY):
        W += A[:, j][:, None].astype(np.float32) * WS[s]
    W[TR:] = 0
    return C.run(W, t0).iloc[:TR - t0]


RES = {nm: run(A, START) for nm, A in RULES.items()}
EWN, MOM = RES["五风格等权"]["net"], RES["12 个月最强 2 个"]["net"]
bench = C.bench.iloc[START:TR]
rows, static = [], {}
for nm, A in RULES.items():
    net = RES[nm]["net"].dropna()
    t0 = FIT0 if nm.startswith("拟合") else START
    avg = A[t0:TR].mean(axis=0)
    S = np.zeros_like(A); S[t0:TR] = avg
    sn = run(S, START)["net"]; static[nm] = {CN[s]: round(float(avg[j]), 3) for j, s in enumerate(STY)}
    p = PL.perf(net, bench.reindex(net.index))
    dvs, dts = PL.diff_t(net, sn.reindex(net.index)); dvm, dtm = PL.diff_t(net, MOM.reindex(net.index)); dve, dte = PL.diff_t(net, EWN.reindex(net.index))
    h = {}
    for lab, msk in (("前段", net.index < H2), ("后段", net.index >= H2)):
        h[f"{lab}对静态"] = PL.diff_t(net[msk], sn.reindex(net.index)[msk])[0]
        h[f"{lab}对动量"] = PL.diff_t(net[msk], MOM.reindex(net.index)[msk])[0]
    ok = dts >= 2 and np.sign(h["前段对静态"]) == np.sign(h["后段对静态"]) == 1 and h["前段对动量"] > 0 and h["后段对动量"] > 0
    rows.append({"规则": nm, "起": str(net.index[0].date()), "年化超额%": p["年化超额%"], "信息比率": p["信息比率"], "超额最大回撤%": p["超额最大回撤%"],
                 "对等权%": dve, "对等权t": dte, "对静态%": dvs, "对静态t": dts, "对动量%": dvm, "对动量t": dtm, **h,
                 "月均换手%": float(RES[nm]["turn"].iloc[1:].mean() * 100), "成立": bool(ok) if nm not in ("五风格等权", "12 个月最强 2 个") else None})
TAB = pd.DataFrame(rows)
TAB.round(3).to_csv(OUT / "rotation_table.csv", index=False, encoding="utf-8")
(OUT / "rotation_summary.json").write_text(json.dumps({"闸门通过的量": {CN[s]: v for s, v in VARS.items() if v}, "样本": [str(sig[START].date()), str(sig[TR - 1].date())],
                                                        "拟合版起": str(sig[FIT0].date()), "静态组合的平均持有": static, "表": TAB.round(3).to_dict("records")}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(TAB.round(2).to_string())

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(1, 2, figsize=(20, 7.5))
show = ["12 个月最强 2 个", "直接打分 · 前 2 · 月度", "直接打分 · 倾斜 · 月度", "拟合 · 前 2 · 季度", "开关 · 动量前 2 或等权"]
xd = C.exit[START:TR]
for nm in show:
    x = (np.log1p(RES[nm]["net"]) - np.log1p(EWN)).fillna(0).cumsum()
    axes[0].plot(xd[:len(x)], np.exp(x.values), lw=2.0 if nm.startswith("直接") else 1.3, label=nm)
axes[0].axhline(1, color="k", lw=0.6); axes[0].set_title("相对五风格等权的净值 (扣费后)", loc="left", fontsize=13); axes[0].legend(fontsize=10, frameon=False); axes[0].grid(alpha=0.25)
for s in STY:
    if VARS[s]:
        axes[1].plot(sig[START:TR], SCORE[s].iloc[START:TR].values, lw=1.6, label=f"{CN[s]}的预期打分")
axes[1].axhline(0, color="k", lw=0.6); axes[1].set_title("闸门通过的预期量合成的打分 (扩展窗口标准分)", loc="left", fontsize=13); axes[1].legend(fontsize=10, frameon=False); axes[1].grid(alpha=0.25)
fig.suptitle(f"宏观预期驱动的风格轮动 (信号 {sig[START].date()} 至 {sig[TR - 1].date()})", fontsize=15, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.93)); fig.savefig(OUT / "rotation_nav.png", dpi=90); plt.close(fig)
print("DONE")

# ── 事后诊断 (看到结果后补的, 不参与判定): 开关用法的增量是不是巧合 ──
def switch_with(score: pd.DataFrame) -> np.ndarray:
    A = np.zeros((T, len(STY)))
    for t in range(START, TR):
        w = top2(m12.iloc[t]); sel = w > 0
        A[t] = w if (np.nan_to_num(score.iloc[t].values[sel]) >= 0).all() else 0.2
    return A


diag = {}
veto = np.array([not (np.nan_to_num(SCORE.iloc[t].values[top2(m12.iloc[t]) > 0]) >= 0).all() for t in range(START, TR)])
diag["开关改持等权的月份占比%"] = float(veto.mean() * 100)
diag["改持等权时被否决的风格次数"] = {CN[s]: int(sum(1 for t in range(START, TR) if top2(m12.iloc[t])[j] > 0 and np.nan_to_num(SCORE.iloc[t, j]) < 0)) for j, s in enumerate(STY)}
plc = {}
for L_ in (12, 24, 36, 48, 60, 72):
    net = run(switch_with(SCORE.shift(L_)), START)["net"]
    plc[L_] = round(PL.diff_t(net, MOM.reindex(net.index))[0], 2)
diag["平移对照_对动量%"] = plc
for lab, keep in (("只用宏观预期 (PPI 预期变化、出口预期差)", ("ppi_exp", "exports_sur")), ("只用盈利预期修正", ("rev_lvd", "rev_nation"))):
    S2 = pd.DataFrame(0.0, index=sig, columns=STY)
    for s, lst in VARS.items():
        sub = [(k, g) for k, g in lst if k in keep]
        if sub:
            S2[s] = pd.concat([zexp(Xs[k]) * g for k, g in sub], axis=1).mean(axis=1, skipna=True)
    net = run(switch_with(S2), START)["net"]
    dv, dt = PL.diff_t(net, MOM.reindex(net.index))
    diag[f"{lab}_对动量%"] = [round(dv, 2), round(dt, 2)]
(OUT / "rotation_diagnostics.json").write_text(json.dumps(diag, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(diag, ensure_ascii=False, indent=1))

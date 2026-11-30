"""第五十四轮 (SPEC.4.105, 描述性): 风格动量的崩盘机制。
风格动量倾斜 = 过去 12 个月超额最高 2 个风格各半仓 − 六风格等权 (满仓); 月度倾斜收益按指数层面毛收益。信号 2011-01 起。
崩盘月 = 倾斜月收益最差 10%。检验: 市场状态、条件贝塔与急反弹、事前市场暴露、倾斜事前状态; 同样分组看按波动收倾斜之后。
输出 live/rounds/r54/results/。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r54_momentum_crash.py"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

assert os.environ.get("STYLE_LIVE") == "1", "须在延伸样本上运行 (STYLE_LIVE=1)"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_lib as EV  # noqa: E402
import style_alloc_lib as SA  # noqa: E402

OUT = HERE.parent / "live" / "rounds" / "r54" / "results"; OUT.mkdir(parents=True, exist_ok=True)
C = SA.Ctx(); STY, CN, EW, NK, A, POS = SA.STY, SA.CN, SA.EW, C.NK, C.A, C.POS
START = pd.Timestamp("2011-01-01"); Q_CRASH = 0.10

# ── 倾斜与规则 (只用信号日及之前的数据) ──
T = np.full((NK, 6), np.nan); TOP = [None] * NK
for k in range(12, NK):
    ex = C.REL[k] / C.REL[k - 12] - 1; o = np.argsort(-ex, kind="stable"); T[k] = 0.0; T[k, o[:2]] = 0.5; TOP[k] = tuple(sorted(o[:2]))
D = T - EW
sig_t = np.array([C.vol(k, A[:, :6] @ D[k]) if np.isfinite(D[k]).all() else np.nan for k in range(NK)])
lam = C.lam_from(sig_t)
navb = np.cumprod(1 + A[:, 6])
EVM = (C.SIG >= START) & np.isfinite(C.HG[:, 6]) & np.isfinite(D).all(1)
KE = np.flatnonzero(EVM); IDX = C.SIG[EVM]


def feat(k: int) -> dict:
    p = POS[k]; d = D[k]; tilt = A[:, :6] @ d
    w = slice(p + 1 - 63, p + 1); rb, rt = A[w, 6], tilt[w]
    beta = np.cov(rt, rb, ddof=1)[0, 1] / np.var(rb, ddof=1)
    hi = navb[max(0, p - 251): p + 1].max()
    ex12 = C.REL[k] / C.REL[k - 12] - 1; o = np.argsort(-ex12, kind="stable")
    age = []
    for i in o[:2]:
        a_ = 0; j = k
        while j >= 12 and TOP[j] is not None and i in TOP[j]:
            a_ += 1; j -= 1
        age.append(a_)
    return {"市场过去12月%": (navb[p] / navb[POS[k - 12]] - 1) * 100, "市场过去24月%": (navb[p] / navb[POS[k - 24]] - 1) * 100 if k >= 24 else np.nan,
            "市场过去1月%": (navb[p] / navb[POS[k - 1]] - 1) * 100, "市场63日波动%": np.std(rb, ddof=1) * np.sqrt(252) * 100,
            "市场距一年高点%": (navb[p] / hi - 1) * 100, "倾斜事前贝塔": beta, "倾斜63日波动%": np.std(rt, ddof=1) * np.sqrt(252) * 100,
            "倾斜过去1月%": float(tilt[POS[k - 1] + 1: p + 1].sum() * 100), "动量信号强度%": float((ex12[o[:2]].mean() - ex12[o[2:]].mean()) * 100),
            "持有时长(月)": float(np.mean(age)), "持有": " + ".join(CN[STY[i]] for i in sorted(o[:2])), "λ": float(lam[k])}


F = pd.DataFrame([feat(k) for k in KE], index=IDX)
y = pd.Series([float(D[k] @ C.HG[k, :6]) * 100 for k in KE], index=IDX, name="倾斜收益%")
ylam = y * F["λ"]; rm = pd.Series(C.HG[KE, 6] * 100, index=IDX)
cut = y.quantile(Q_CRASH); CR = y <= cut
F["次月倾斜收益%"] = y; F["次月倾斜收益·收力度后%"] = ylam; F["次月市场收益%"] = rm; F["崩盘月"] = CR
F.to_csv(OUT / "monthly_features.csv", encoding="utf-8-sig")

# ── 1 市场状态 ──
bear12, bear24 = F["市场过去12月%"] < 0, F["市场过去24月%"] < 0
STATE = {"熊市(过去12月为负) 占全部月份%": float(bear12.mean() * 100), "熊市 占崩盘月%": float(bear12[CR].mean() * 100),
         "熊市(过去24月为负) 占全部月份%": float(bear24.mean() * 100), "熊市24 占崩盘月%": float(bear24[CR].mean() * 100),
         "熊市里 倾斜月均%": float(y[bear12].mean()), "非熊市 倾斜月均%": float(y[~bear12].mean()),
         "熊市里 崩盘频率%": float(CR[bear12].mean() * 100), "非熊市 崩盘频率%": float(CR[~bear12].mean() * 100),
         "崩盘阈值(倾斜月收益%)": float(cut), "崩盘月数": int(CR.sum()), "月数": int(len(y))}


# ── 2 条件贝塔 (分熊市 / 非熊市, 上行 / 下行) ──
def ols(Y, X):
    X = np.c_[np.ones(len(Y)), X]; b = np.linalg.lstsq(X, Y, rcond=None)[0]; e = Y - X @ b
    s2 = e @ e / (len(Y) - X.shape[1]); se = np.sqrt(np.diag(s2 * np.linalg.inv(X.T @ X)))
    return b, b / se


BETA = {}
for nm, m in (("熊市", bear12), ("非熊市", ~bear12)):
    Y, x = y[m].to_numpy(), rm[m].to_numpy()
    b, t = ols(Y, np.c_[x * (x > 0), x * (x <= 0)])
    b1, t1 = ols(Y, x)
    BETA[nm] = {"月数": int(m.sum()), "贝塔": b1[1], "贝塔 t": t1[1], "上行贝塔": b[1], "上行 t": t[1], "下行贝塔": b[2], "下行 t": t[2]}
    Yl = ylam[m].to_numpy(); bl, tl = ols(Yl, np.c_[x * (x > 0), x * (x <= 0)])
    BETA[nm].update({"收力度后 上行贝塔": bl[1], "收力度后 下行贝塔": bl[2]})
# 熊市上行与下行贝塔之差的显著性 (整体回归加交互)
x, Y = rm.to_numpy(), y.to_numpy(); B_ = bear12.to_numpy().astype(float); up = (x > 0).astype(float)
b, t = ols(Y, np.c_[x, x * B_, x * up, x * B_ * up, B_])
BETA["交互回归"] = {"熊市×上涨×市场 系数": b[4], "t": t[4]}
# 熊市后急反弹月: 熊市 且 次月市场涨幅前 1/4
reb = bear12 & (rm >= rm.quantile(0.75))
STATE.update({"熊市后急反弹月数": int(reb.sum()), "急反弹月 倾斜月均%": float(y[reb].mean()), "急反弹月 崩盘频率%": float(CR[reb].mean() * 100),
              "崩盘月中属急反弹的%": float(reb[CR].mean() * 100)})


# ── 3–6 事前变量分组 ──
def sort_tab(col: str, n: int = 5) -> pd.DataFrame:
    v = F[col]; g = pd.qcut(v.rank(method="first"), n, labels=[f"第{i + 1}组(低)" if i == 0 else (f"第{n}组(高)" if i == n - 1 else f"第{i + 1}组") for i in range(n)])
    out = F.groupby(g, observed=True).agg(**{"变量均值": (col, "mean"), "次月倾斜月均%": ("次月倾斜收益%", "mean"), "崩盘频率%": ("崩盘月", lambda s: s.mean() * 100),
                                             "最差月%": ("次月倾斜收益%", "min"), "收力度后 月均%": ("次月倾斜收益·收力度后%", "mean"), "收力度后 最差月%": ("次月倾斜收益·收力度后%", "min"), "月数": ("崩盘月", "size")})
    lo, hi_ = y[g == g.cat.categories[0]], y[g == g.cat.categories[-1]]
    out.attrs["高减低 t"] = float((hi_.mean() - lo.mean()) / np.sqrt(hi_.var() / len(hi_) + lo.var() / len(lo)))
    return out


VARS = ["市场过去12月%", "市场过去1月%", "市场63日波动%", "市场距一年高点%", "倾斜事前贝塔", "倾斜63日波动%", "倾斜过去1月%", "动量信号强度%", "持有时长(月)"]
SORTS = {}
with open(OUT / "sorts.csv", "w", encoding="utf-8-sig") as fh:
    for v in VARS:
        tb = sort_tab(v); SORTS[v] = {"高减低 t": tb.attrs["高减低 t"], "崩盘频率 低组/高组%": [float(tb["崩盘频率%"].iloc[0]), float(tb["崩盘频率%"].iloc[-1])]}
        fh.write(f"# {v} (高减低 t = {tb.attrs['高减低 t']:.2f})\n"); tb.round(3).to_csv(fh); fh.write("\n")
PAIR = F.groupby("持有").agg(月数=("崩盘月", "size"), 次月倾斜月均=("次月倾斜收益%", "mean"), 崩盘月数=("崩盘月", "sum"), 最差月=("次月倾斜收益%", "min")).sort_values("月数", ascending=False)
PAIR.to_csv(OUT / "by_pair.csv", encoding="utf-8-sig")
CRT = F[CR].sort_values("次月倾斜收益%"); CRT.to_csv(OUT / "crash_months.csv", encoding="utf-8-sig")
# 事前变量与崩盘的单变量对照: 崩盘月 vs 其余月的均值
CMP = pd.DataFrame({"崩盘月 均值": F.loc[CR, VARS].mean(), "其余月 均值": F.loc[~CR, VARS].mean(),
                    "崩盘月 在全样本的平均分位": [float(F[v].rank(pct=True)[CR].mean()) for v in VARS]})
CMP.to_csv(OUT / "crash_vs_rest.csv", encoding="utf-8-sig")
H = {"前段(2021前)": IDX < EV.H2, "后段": IDX >= EV.H2}
HALF = {k: {"崩盘月数": int(CR[m].sum()), "倾斜月均%": float(y[m].mean()), "熊市 占崩盘月%": float(bear12[m & CR.to_numpy()].mean() * 100) if (m & CR.to_numpy()).any() else np.nan} for k, m in H.items()}
SUMM = {"样本": [str(IDX[0].date()), str(IDX[-1].date()), len(IDX)], "市场状态": STATE, "条件贝塔": BETA, "分组高减低": SORTS, "分段": HALF}
(OUT / "r54_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
print(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float)); print(CMP.round(3).to_string()); print(PAIR.round(2).to_string())
print(CRT[["持有", "λ", "次月倾斜收益%", "次月倾斜收益·收力度后%", "次月市场收益%", "市场过去12月%", "市场过去1月%", "倾斜事前贝塔", "倾斜63日波动%", "倾斜过去1月%", "动量信号强度%", "持有时长(月)"]].round(2).to_string())
print(open(OUT / "sorts.csv", encoding="utf-8-sig").read())

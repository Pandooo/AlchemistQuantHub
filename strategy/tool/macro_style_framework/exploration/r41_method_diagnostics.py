"""第四十一轮 (方法复盘的诊断, 只报告不判定; SPEC.4.79):
一 主导风格 (解释度最高) 与下一期风格相对收益有没有关系 —— 「解释市场」是否等于「领涨」;
二 综合因子 (内部写法去前视) 在主导风格池内外、按市值分段的秩相关 —— 硬切池子丢掉了哪一段的选股能力。
用法: STYLE_LIVE=1 PYTHONPATH=.:strategy/panyue/tool/style_index_monitor/exploration .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r41_method_diagnostics.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r40_internal_diff_ablation as A  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r41" / "results"; OUT.mkdir(parents=True, exist_ok=True)
C, sig, T0, TR, U, RET, MV = A.C, A.sig, A.T0, A.TR, A.U, A.RET, A.MV
H2 = pd.Timestamp("2021-01-01")
RES = {}

# ── 一 主导风格 vs 下一期风格相对收益 ──
d = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
ent, ext = C.P["entry"], C.P["exit"]
nxt = pd.DataFrame({s: [float((1 + d[s].loc[(d.index > ent[t]) & (d.index <= ext[t])]).prod() - 1) for t in range(T0, TR)] for s in STY + ["bench"]}, index=sig[T0:TR])
rel = np.log1p(nxt[STY]).sub(np.log1p(nxt[STY]).mean(axis=1), axis=0)            # 下一期 对六风格平均 的对数超额
D60 = pd.read_csv(PL.ROUNDS / "repro_anchors" / "60_dominant_style_monthly.csv", index_col=0, parse_dates=True).reindex(sig[T0:TR])
R2s = D60[[f"单风格解释度_{CN[s]}" for s in STY]].values; CTs = D60[[f"线性贡献_{CN[s]}" for s in STY]].values
past12 = pd.DataFrame({s: [float(np.log1p(d[s].loc[(d.index > sig[max(t - 12, 0)]) & (d.index <= sig[t])]).sum() - np.log1p(d["bench"].loc[(d.index > sig[max(t - 12, 0)]) & (d.index <= sig[t])]).sum()) for t in range(T0, TR)] for s in STY}, index=sig[T0:TR])


def xs_rank_ic(X, Y):
    v = [pd.Series(X[i]).rank().corr(pd.Series(Y[i]).rank()) for i in range(len(X))]
    v = pd.Series(v, index=sig[T0:TR]); return {"均值": float(v.mean()), "t": float(v.mean() / v.std() * np.sqrt(len(v))), "前段": float(v[v.index < H2].mean()), "后段": float(v[v.index >= H2].mean())}


one = {}
for nm, X in (("单风格解释度", R2s), ("线性贡献", CTs), ("过去12个月超额 (对照)", past12.values)):
    one[nm] = xs_rank_ic(X, rel.values)
for key in ("主导风格_单风格解释度法(内部)", "主导风格_线性贡献法(我方第三十九轮)"):
    pick = D60[key].str.split("、").apply(lambda xs: [k for k, v in CN.items() if v in xs])
    r = pd.Series([float(rel.iloc[i][pick.iloc[i]].mean()) for i in range(len(rel))], index=rel.index) * 100
    one[f"{key} 下一期相对六风格平均 (个点/月)"] = {"均值": float(r.mean()), "t": float(r.mean() / r.std() * np.sqrt(len(r))), "前段": float(r[r.index < H2].mean()), "后段": float(r[r.index >= H2].mean())}
# 解释度与过去收益的关系: 解释度是不是在描述过去
one["单风格解释度 与 过去12个月超额 的截面秩相关"] = xs_rank_ic(R2s, past12.values)
RES["一 主导风格与下一期"] = one
print(json.dumps(one, ensure_ascii=False, indent=1), flush=True)

# ── 二 综合因子在池内外、按市值分段的秩相关 ──
S, _ = A.composites((A.INTERNAL["单调"], A.INTERNAL["加权"], A.INTERNAL["缺值"], 2, A.INTERNAL["最少期数"]))
rows = []
for t in range(T0, TR):
    ua = np.flatnonzero(U[t] & ~np.isnan(RET[t]) & ~np.isnan(S[t]))
    pool = set(A.pool_of(t, np.flatnonzero(U[t]), "单风格", "并集").tolist())
    inp = np.array([j in pool for j in ua]); mv = MV[t, ua]; q = pd.qcut(pd.Series(mv).rank(method="first"), 3, labels=["小市值三分之一", "中间", "大市值三分之一"]).values
    def ic(m):
        return pd.Series(S[t, ua][m]).rank().corr(pd.Series(RET[t, ua][m]).rank()) if m.sum() > 100 else np.nan
    def top_spread(m):
        idx = ua[m]; s = S[t, idx]; r = RET[t, idx]; o = np.argsort(-s); n = max(len(idx) // 10, 20)
        return float(np.nanmean(r[o[:n]]) - np.nanmean(r)) * 100
    rows.append({"月末": sig[t], "全A": ic(np.ones(len(ua), bool)), "主导风格池内": ic(inp), "池外": ic(~inp), **{k: ic(q == k) for k in ("小市值三分之一", "中间", "大市值三分之一")},
                 "池内前10%超额": top_spread(inp), "池外前10%超额": top_spread(~inp)})
D2 = pd.DataFrame(rows).set_index("月末"); D2.round(4).to_csv(OUT / "composite_ic_by_segment.csv", encoding="utf-8")
two = {c: {"均值": float(D2[c].mean()), "t": float(D2[c].mean() / D2[c].std() * np.sqrt(D2[c].notna().sum())), "前段": float(D2[c][D2.index < H2].mean()), "后段": float(D2[c][D2.index >= H2].mean())} for c in D2.columns}
RES["二 综合因子分段"] = two
print(json.dumps(two, ensure_ascii=False, indent=1))
(OUT / "r41_summary.json").write_text(json.dumps(RES, ensure_ascii=False, indent=1), encoding="utf-8")
print("DONE")

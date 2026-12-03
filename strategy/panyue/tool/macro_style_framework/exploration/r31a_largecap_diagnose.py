"""r31a: 大盘域指数增强为什么不过线 —— 第三十轮结果的诊断 (描述性, 不改任何结论)。
① 合成分在各指数成分股内的月度秩相关 (预测力); ② 约束优化 (换手 ≤ 30%) 的月度主动收益拆解:
   每月在指数成分股内, 用下月收益对 [申万一级行业哑变量、五风格得分、对数市值] 做加权回归 (权重 = 流通市值平方根),
   主动收益 = 主动权重 × (行业部分 + 风格部分 + 市值部分 + 回归残差 = 个股选择); ③ 主动权重的结构 (主动份额、持股数、前十大权重股的偏离)。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r31a_largecap_diagnose.py"""
from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import domain_lib as DL  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r31" / "results"; OUT.mkdir(parents=True, exist_ok=True)
CACHE = PL.ROUNDS / "r30" / "cache"
NAMES = ["沪深300", "中证800", "中证500", "中证1000"]
KEY = "约束优化·换手≤30%"
T0, TR, T, n, sig, RET, MV = DL.T0, DL.TR, DL.T, DL.n, DL.sig, DL.RET, DL.MV
lmv = np.log(np.where(MV > 0, MV, np.nan))
H2 = pd.Timestamp("2021-01-01")


def zlog(t: int) -> np.ndarray:
    u = DL.U[t] & ~np.isnan(lmv[t])
    return np.nan_to_num((lmv[t] - lmv[t, u].mean()) / lmv[t, u].std())


rows_ic, rows_dec, years, struct = [], [], {}, []
for nm in NAMES:
    o = pickle.loads((CACHE / f"v3_{nm}.pkl").read_bytes())
    ic = o["comp_ic"].astype(float)
    rows_ic.append({"指数": nm, "月均秩相关": ic.mean(), "秩相关为正的月份%": (ic > 0).mean() * 100, "秩相关信息比率(年化)": ic.mean() / ic.std() * np.sqrt(12),
                    "前段月均": ic[ic.index < H2].mean(), "后段月均": ic[ic.index >= H2].mean()})
    Wp, Wb = o["W_keep"][KEY], o["W_keep"]["按指数权重持有成分"]
    comp = {k: [] for k in ("行业", "风格", "市值", "个股选择", "合计")}
    for i, t in enumerate(range(T0, TR)):
        w, b = Wp[i].astype(float), Wb[i].astype(float)
        idx = np.flatnonzero((b > 0) | (w > 0))
        r = RET[t, idx]; ok = ~np.isnan(r)
        ic_ = DL.ind[t, idx]; codes = np.unique(ic_)
        D = np.column_stack([(ic_ == c).astype(float) for c in codes])
        S = DL.SZ[t, idx]; Z = zlog(t)[idx][:, None]
        X = np.column_stack([D, S, Z]); sw = np.sqrt(np.nan_to_num(MV[t, idx], nan=0.0))
        Xw, yw = X[ok] * sw[ok, None], r[ok] * sw[ok]
        f = np.linalg.lstsq(Xw, yw, rcond=None)[0]
        e = np.where(ok, np.nan_to_num(r) - X @ f, 0.0)
        a = w[idx] - b[idx]
        nd, ns = D.shape[1], S.shape[1]
        parts = {"行业": a @ (D @ f[:nd]), "风格": a @ (S @ f[nd:nd + ns]), "市值": a @ (Z @ f[nd + ns:]), "个股选择": a @ e}
        parts["合计"] = a @ np.nan_to_num(r)
        for k, v in parts.items():
            comp[k].append(v)
        if nm in ("沪深300", "中证800"):
            top10 = idx[np.argsort(b[idx])[-10:]]
            struct.append({"指数": nm, "月": sig[t], "主动份额%": float(np.abs(a).sum() / 2 * 100), "持股数": int((w > 1e-6).sum()),
                           "前十大权重股: 指数权重%": float(b[top10].sum() * 100), "前十大权重股: 组合权重%": float(w[top10].sum() * 100)})
    dec = pd.DataFrame(comp, index=sig[T0:TR])
    for k in dec.columns:
        x = dec[k]
        rows_dec.append({"指数": nm, "部分": k, "每年 %": x.mean() * 1200, "月胜率%": (x > 0).mean() * 100, "t": x.mean() / x.std() * np.sqrt(len(x)),
                         "前段每年 %": x[x.index < H2].mean() * 1200, "后段每年 %": x[x.index >= H2].mean() * 1200,
                         "跑输月份里的平均 %": x[dec["合计"] < 0].mean() * 100, "跑赢月份里的平均 %": x[dec["合计"] > 0].mean() * 100})
    years[nm] = (dec.groupby(dec.index.year).sum() * 100).round(2)
    dec.to_csv(OUT / f"active_decomposition_{nm}.csv", encoding="utf-8")

IC = pd.DataFrame(rows_ic); DEC = pd.DataFrame(rows_dec); ST = pd.DataFrame(struct)
IC.round(3).to_csv(OUT / "composite_ic_by_index.csv", index=False, encoding="utf-8")
DEC.round(3).to_csv(OUT / "active_decomposition_summary.csv", index=False, encoding="utf-8")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print("== 合成分在成分股内的月度秩相关 =="); print(IC.round(3).to_string(index=False))
print("\n== 约束优化 (换手 ≤ 30%) 的主动收益拆解 (毛, 未扣费) =="); print(DEC.round(2).to_string(index=False))
for nm in ("沪深300", "中证800"):
    print(f"\n== {nm} 逐年 (%) =="); print(years[nm].to_string())
print("\n== 主动权重结构 (月均) =="); print(ST.groupby("指数")[["主动份额%", "持股数", "前十大权重股: 指数权重%", "前十大权重股: 组合权重%"]].mean().round(1).to_string())
(OUT / "r31a_summary.json").write_text(json.dumps({"ic": IC.round(4).to_dict("records"), "decomposition": DEC.round(3).to_dict("records"),
                                                   "years": {k: v.to_dict("index") for k, v in years.items()}}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("DONE")

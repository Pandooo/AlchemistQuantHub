"""r3 因子风格标签与轮动空间 (SPEC.4.3)。

第一步 (本脚本上半): 603 个标准因子 → 月度秩相关 IC、得分最高 10% 与最低 10% 的等权超额 (相对域内等权)。
第二步 (下半): 多头超额对四风格指数超额回归 → 风格标签; 标签稳定性; 样本外条件收益差; 轮动上限与朴素版。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r3_factor.py
"""
from __future__ import annotations

import json
import os
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from panel import ROOT, at, load_panel, load_score  # noqa: E402

from quant_core.state_index import query  # noqa: E402

warnings.filterwarnings("ignore")
BASE = Path(__file__).resolve().parents[1] / "rounds"
CACHE_DIR = BASE / "r3" / "results"                      # 因子月度收益缓存 (与风格版本无关, 各版本共用)
# 在另一版风格指数上重做 (总课题 SPEC.4.14): 用环境变量指定风格清单、指数日收益文件与输出目录; 不设则为第三轮原样
OUT = Path(os.environ["LABEL_OUT"]) if os.environ.get("LABEL_OUT") else BASE / "r3" / "results"
OUT.mkdir(parents=True, exist_ok=True)
STYLES = os.environ["STYLE_LIST"].split(",") if os.environ.get("STYLE_LIST") else ["lvd", "micro", "valq", "growth"]
STYLE_CN = {"lvd": "低波红利", "micro": "高波低流", "valq": "价值", "growth": "成长", "nation": "国家", "residual": "残差型"}
STYLE_CSV = Path(os.environ["STYLE_INDEX_CSV"]) if os.environ.get("STYLE_INDEX_CSV") else BASE / "r2" / "results" / "style_index_ret_daily.csv"
TOP_PCT, MIN_STOCKS, MIN_MONTHS = 0.10, 500, 60
SPLIT = "2018-03-31"           # 前后两段分界 (信号日)
RESID_R2 = 0.2

# ════════ 1. 因子月度收益 ════════
cache = CACHE_DIR / "factor_monthly.parquet"
ents = query.list_entities("factor_standard")
meta = pd.DataFrame([{"code": e["entity_code"].lower(), "name": e["display_name"], "category": e["category"],
                      "origin": e["origin"], "lifecycle": e["lifecycle_state"]} for e in ents]).set_index("code")
if cache.exists():
    fm = pd.read_parquet(cache)
else:
    P = load_panel()
    U = P.univ.values
    Rv = P.ret.where(P.univ).values
    ew = np.nanmean(Rv, axis=1)
    rows, skipped = [], {}
    for i, code in enumerate(meta.index):
        f = ROOT / ".data" / "factor" / "result" / code / "score.parquet"
        if not f.exists():
            skipped[code] = "no_score"; continue
        try:
            sc = at(load_score(code), P.sig, P.cols).values.astype(float)
        except Exception as exc:  # noqa: BLE001
            skipped[code] = f"load_error: {type(exc).__name__}"; continue
        sc = np.where(U, sc, np.nan)
        for k in range(len(P.sig)):
            x, y = sc[k], Rv[k]
            ok = ~np.isnan(x) & ~np.isnan(y)
            n = int(ok.sum())
            if n < MIN_STOCKS:
                continue
            xr = pd.Series(x[ok]).rank().values
            yr = pd.Series(y[ok]).rank().values
            ic = np.corrcoef(xr, yr)[0, 1]
            q = max(int(n * TOP_PCT), 30)
            order = np.argsort(xr, kind="stable")
            yy = y[ok]
            rows.append((code, P.sig[k], n, ic, yy[order[-q:]].mean() - ew[k], yy[order[:q]].mean() - ew[k]))
        if (i + 1) % 50 == 0:
            print(f"  {i + 1}/{len(meta)}", flush=True)
    fm = pd.DataFrame(rows, columns=["code", "date", "n", "ic", "top_ex", "bot_ex"])
    fm.to_parquet(cache)
    (OUT / "skipped_factors.json").write_text(json.dumps(skipped, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"因子月度收益完成: {fm.code.nunique()} 个因子, 跳过 {len(skipped)}", flush=True)

if os.environ.get("R3_STEP1_ONLY"):
    sys.exit(0)

# ════════ 2. 风格指数的持有期超额 (与因子收益同一持有期) ════════
sd = pd.read_csv(STYLE_CSV, index_col=0, parse_dates=True)
sig = pd.DatetimeIndex(sorted(fm["date"].unique()))
days = sd.index
bounds = [days[days > d][0] for d in sig] + [days[-1]]     # 次月首日 (买入日)
hold = []
for k in range(len(sig)):
    seg = sd.loc[(sd.index > bounds[k]) & (sd.index <= bounds[k + 1])]
    hold.append((1 + seg).prod() - 1)
hold = pd.DataFrame(hold, index=sig)
SX = hold[STYLES].sub(hold["bench"], axis=0)

# ════════ 3. 打标 ════════
ic_mean = fm.groupby("code")["ic"].mean()
wide_top = fm.pivot(index="date", columns="code", values="top_ex")
wide_bot = fm.pivot(index="date", columns="code", values="bot_ex")
direction = np.sign(ic_mean).replace(0, 1)
LX = pd.DataFrame({c: (wide_top[c] if direction[c] > 0 else wide_bot[c]) for c in wide_top.columns})
LX = LX.loc[:, LX.notna().sum() >= MIN_MONTHS]
LX.to_csv(OUT / "factor_long_excess_monthly.csv", encoding="utf-8")


def fit(y: pd.Series, X: pd.DataFrame) -> dict | None:
    d = pd.concat([y.rename("y"), X], axis=1).dropna()
    if len(d) < 36:
        return None
    Xm = np.hstack([np.ones((len(d), 1)), d[STYLES].values])
    beta, *_ = np.linalg.lstsq(Xm, d["y"].values, rcond=None)
    res = d["y"].values - Xm @ beta
    dof = len(d) - Xm.shape[1]
    cov = np.linalg.inv(Xm.T @ Xm) * (res @ res / dof)
    tv = beta / np.sqrt(np.diag(cov))
    sb = beta[1:] * d[STYLES].std().values / d["y"].std()
    r2 = 1 - res.var() / d["y"].var()
    out = {"n": len(d), "r2": r2, "alpha_ann": beta[0] * 12, "alpha_t": tv[0], "raw_ann": d["y"].mean() * 12,
           "raw_t": d["y"].mean() / d["y"].std() * np.sqrt(len(d))}
    for i, s in enumerate(STYLES):
        out[f"b_{s}"], out[f"t_{s}"], out[f"sb_{s}"] = beta[i + 1], tv[i + 1], sb[i]
    k = int(np.argmax(np.abs(sb)))
    out["dominant"] = STYLES[k] if r2 >= RESID_R2 else "residual"
    out["dominant_raw"] = STYLES[k]
    out["dominant_sign"] = int(np.sign(sb[k]))
    return out


def label(sample: pd.DataFrame, sx: pd.DataFrame) -> pd.DataFrame:
    rec = {c: fit(sample[c], sx) for c in sample.columns}
    return pd.DataFrame({c: r for c, r in rec.items() if r is not None}).T


lab = label(LX, SX)
lab1, lab2 = label(LX.loc[:SPLIT], SX.loc[:SPLIT]), label(LX.loc[SPLIT:].iloc[1:], SX.loc[SPLIT:].iloc[1:])
lab = lab.join(meta[["name", "category", "origin"]]).join(ic_mean.rename("ic_mean"))
lab.to_csv(OUT / "factor_style_labels.csv", encoding="utf-8")

num = lambda s: pd.to_numeric(s, errors="coerce")  # noqa: E731
both = lab1.index.intersection(lab2.index)
sig_lab = lambda L: L["dominant_raw"] + L["dominant_sign"].astype(int).astype(str)  # noqa: E731
a1, a2 = sig_lab(lab1.loc[both]), sig_lab(lab2.loc[both])
agree = float((a1 == a2).mean())
p1, p2 = a1.value_counts(normalize=True), a2.value_counts(normalize=True)
luck = float(sum(p1.get(k, 0) * p2.get(k, 0) for k in set(p1.index) | set(p2.index)))
agree_style = float((lab1.loc[both, "dominant_raw"] == lab2.loc[both, "dominant_raw"]).mean())
q1, q2 = lab1.loc[both, "dominant_raw"].value_counts(normalize=True), lab2.loc[both, "dominant_raw"].value_counts(normalize=True)
luck_style = float(sum(q1.get(k, 0) * q2.get(k, 0) for k in STYLES))
beta_persist = {s: round(float(num(lab1.loc[both, f"sb_{s}"]).corr(num(lab2.loc[both, f"sb_{s}"]), method="spearman")), 3) for s in STYLES}

# ════════ 4. 样本外条件收益差 (前半段打标, 后半段检验) ════════
LX2, SX2 = LX.loc[SPLIT:].iloc[1:], SX.loc[SPLIT:].iloc[1:]
cond_rows = []
for c in both:
    s, sgn = lab1.at[c, "dominant_raw"], int(lab1.at[c, "dominant_sign"])
    y = LX2[c].dropna()
    fav = (np.sign(SX2[s].reindex(y.index)) == sgn)
    g1, g0 = y[fav], y[~fav]
    if len(g1) < 12 or len(g0) < 12:
        continue
    diff = g1.mean() - g0.mean()
    t = diff / np.sqrt(g1.var() / len(g1) + g0.var() / len(g0))
    cond_rows.append({"code": c, "style": s, "sign": sgn, "r2_first_half": float(lab1.at[c, "r2"]), "fav_mean_m": g1.mean(), "unfav_mean_m": g0.mean(),
                      "diff_m": diff, "t": t})
cond = pd.DataFrame(cond_rows).set_index("code")
cond.to_csv(OUT / "conditional_oos.csv", encoding="utf-8")

# ════════ 5. 轮动: 上限版 (已知当月最优风格) 与朴素版 (上月/近 3 月最优风格), 均在后半段、用前半段标签 ════════
grp = {s: [c for c in both if lab1.at[c, "dominant_raw"] == s and lab1.at[c, "dominant_sign"] > 0 and lab1.at[c, "r2"] >= RESID_R2] for s in STYLES}
basket = pd.DataFrame({s: LX2[grp[s]].mean(axis=1) for s in STYLES if grp[s]})
all_ew = LX2[list(both)].mean(axis=1)
avail = list(basket.columns)
best_now = SX2[avail].idxmax(axis=1)
best_prev1 = SX[avail].shift(1).reindex(SX2.index).idxmax(axis=1)
best_prev3 = SX[avail].rolling(3).sum().shift(1).reindex(SX2.index).idxmax(axis=1)
worst_prev12 = SX[avail].rolling(12).sum().shift(1).reindex(SX2.index).idxmin(axis=1)
pick = lambda ch: pd.Series([basket.at[d, ch[d]] for d in basket.index], index=basket.index)  # noqa: E731


def stat(r: pd.Series) -> dict:
    r = r.dropna()
    nav = (1 + r).cumprod()
    return {"ann_pct": round(float(r.mean() * 12 * 100), 2), "t": round(float(r.mean() / r.std() * np.sqrt(len(r))), 2),
            "max_dd_pct": round(float((nav / nav.cummax() - 1).min() * 100), 2), "months": int(len(r))}


rot = {"全因子等权": stat(all_ew), "上限版_已知当月最优风格": stat(pick(best_now)), "朴素版_上月最优风格": stat(pick(best_prev1)),
       "朴素版_近3月最优风格": stat(pick(best_prev3)), "朴素版_近12月最差风格(反转)": stat(pick(worst_prev12)),
       **{f"风格篮子_{STYLE_CN[s]}({len(grp[s])}个)": stat(basket[s]) for s in avail}}
pd.DataFrame({"all_ew": all_ew, "oracle": pick(best_now), "mom1": pick(best_prev1), "mom3": pick(best_prev3),
              "rev12": pick(worst_prev12), **{f"basket_{s}": basket[s] for s in avail}}).to_csv(OUT / "rotation_oos_monthly.csv", encoding="utf-8")

# ════════ 6. 汇总 ════════
r2s = num(lab["r2"])
by_cat = lab.assign(r2=r2s).groupby("category").agg(n=("r2", "size"), r2_median=("r2", "median")).round(3)
dom_by_cat = pd.crosstab(lab["category"], lab["dominant"])
sig_alpha = (num(lab["alpha_t"]) >= 2).mean()
sig_raw = (num(lab["raw_t"]) >= 2).mean()
summary = {
    "factors": {"registered": int(len(meta)), "with_monthly_returns": int(fm.code.nunique()), "labelled": int(len(lab))},
    "sample": {"first": str(sig[0].date()), "last": str(sig[-1].date()), "split": SPLIT},
    "explain": {"r2_median": round(float(r2s.median()), 3), "r2_p25": round(float(r2s.quantile(.25)), 3), "r2_p75": round(float(r2s.quantile(.75)), 3),
                "residual_type_share": round(float((lab["dominant"] == "residual").mean()), 3),
                "dominant_counts": lab["dominant"].map(STYLE_CN).value_counts().to_dict(),
                "dominant_signed_counts": (lab["dominant_raw"].map(STYLE_CN) + lab["dominant_sign"].map({1: "+", -1: "−"})).where(lab["dominant"] != "residual", "残差型").value_counts().to_dict()},
    "alpha": {"raw_long_excess_ann_median_pct": round(float(num(lab["raw_ann"]).median() * 100), 2),
              "alpha_after_style_ann_median_pct": round(float(num(lab["alpha_ann"]).median() * 100), 2),
              "share_raw_t_ge_2": round(float(sig_raw), 3), "share_alpha_t_ge_2": round(float(sig_alpha), 3)},
    "stability": {"n_both_halves": int(len(both)), "signed_label_agree": round(agree, 3), "signed_luck_baseline": round(luck, 3),
                  "style_agree": round(agree_style, 3), "style_luck_baseline": round(luck_style, 3), "beta_rank_persistence": beta_persist},
    "conditional_oos": {"n": int(len(cond)), "share_diff_positive": round(float((cond["diff_m"] > 0).mean()), 3),
                        "share_t_ge_2": round(float((cond["t"] >= 2).mean()), 3), "luck_baseline_t_ge_2": 0.025,
                        "median_diff_ann_pct": round(float(cond["diff_m"].median() * 12 * 100), 2),
                        "by_style": {STYLE_CN[s]: {"n": int((cond["style"] == s).sum()), "share_t_ge_2": round(float((cond.loc[cond["style"] == s, "t"] >= 2).mean()), 3),
                                                   "median_diff_ann_pct": round(float(cond.loc[cond["style"] == s, "diff_m"].median() * 12 * 100), 2)} for s in STYLES},
                        "high_r2_first_half(>=0.3)": {"n": int((cond["r2_first_half"] >= 0.3).sum()),
                                                      "share_t_ge_2": round(float((cond.loc[cond["r2_first_half"] >= 0.3, "t"] >= 2).mean()), 3)}},
    "rotation_oos": rot,
    "by_category": by_cat.to_dict("index"),
    "dominant_by_category": {c: {STYLE_CN[k]: int(v) for k, v in row.items() if v} for c, row in dom_by_cat.to_dict("index").items()},
}
(OUT / "r3_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=1))

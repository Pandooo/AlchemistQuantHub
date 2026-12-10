"""r3b 因子在各风格域内的有效性 + 产品目标可行性初判 (SPEC.4.3 补充, 版本 0.2.0 登记)。

风格标签有两面: (1) 暴露 —— 因子多头偏向哪种风格 (r3 已做); (2) 域内有效性 —— 因子在哪种风格的股票池里选得出股。
产品搭配用的是第 (2) 面: 红利专户 = 在低波红利域内选在该域有效的因子。
域 = 该风格得分最高的 30% (月末定域, 次月首日收盘换仓); 因子收益 = 域内得分最高/最低 10% 等权 − 域内等权。
可行性初判 (样本外): 前半段 (信号 ≤ 2018-03) 定方向并选因子, 后半段看「等权持有各因子多头」的超额与回撤。
"""
from __future__ import annotations

import json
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
OUT = BASE / "r3" / "results"
STYLES = ["lvd", "micro", "valq", "growth"]
CN = {"lvd": "低波红利域", "micro": "小微域", "valq": "价值域", "growth": "成长域", "all": "全域"}
DOMAIN_PCT, TOP_PCT, MIN_STOCKS, SPLIT = 0.30, 0.10, 150, "2018-03-31"
TOPK = (10, 20, 40)

cache = OUT / "factor_domain_monthly.parquet"
if cache.exists():
    fd = pd.read_parquet(cache)
else:
    P = load_panel()
    S = pd.read_parquet(BASE / "r2" / "results" / "style_scores_monthly.parquet")
    dom = {"all": P.univ.values}
    for s in STYLES:
        sc = S.loc[s].reindex(index=P.sig, columns=P.cols)
        thr = sc.quantile(1 - DOMAIN_PCT, axis=1)
        dom[s] = (sc.ge(thr, axis=0) & P.univ).values
    Rv = P.ret.values
    dom_ew = {d: np.array([np.nanmean(np.where(m[k], Rv[k], np.nan)) for k in range(len(P.sig))]) for d, m in dom.items()}
    codes = [e["entity_code"].lower() for e in query.list_entities("factor_standard")]
    rows = []
    for i, code in enumerate(codes):
        if not (ROOT / ".data" / "factor" / "result" / code / "score.parquet").exists():
            continue
        try:
            sc = at(load_score(code), P.sig, P.cols).values.astype(float)
        except Exception:  # noqa: BLE001
            continue
        for d, m in dom.items():
            for k in range(len(P.sig)):
                ok = m[k] & ~np.isnan(sc[k]) & ~np.isnan(Rv[k])
                n = int(ok.sum())
                if n < MIN_STOCKS:
                    continue
                x, y = sc[k][ok], Rv[k][ok]
                xr = pd.Series(x).rank().values
                ic = np.corrcoef(xr, pd.Series(y).rank().values)[0, 1]
                q = max(int(n * TOP_PCT), 15)
                order = np.argsort(xr, kind="stable")
                rows.append((code, d, P.sig[k], n, ic, y[order[-q:]].mean() - dom_ew[d][k], y[order[:q]].mean() - dom_ew[d][k]))
        if (i + 1) % 50 == 0:
            print(f"  {i + 1}/{len(codes)}", flush=True)
    fd = pd.DataFrame(rows, columns=["code", "domain", "date", "n", "ic", "top_ex", "bot_ex"])
    fd.to_parquet(cache)
    pd.DataFrame({CN[d]: v for d, v in dom_ew.items()}, index=P.sig).to_csv(OUT / "domain_ew_returns.csv", encoding="utf-8")

fd["half"] = np.where(fd["date"] <= SPLIT, 1, 2)


def tstat(x):
    x = x.dropna()
    return x.mean() / x.std() * np.sqrt(len(x)) if len(x) > 11 and x.std() > 0 else np.nan


def stat(r: pd.Series) -> dict:
    r = r.dropna()
    nav = (1 + r).cumprod()
    return {"ann_excess_pct": round(float(r.mean() * 12 * 100), 2), "t": round(float(tstat(r)), 2),
            "max_dd_pct": round(float((nav / nav.cummax() - 1).min() * 100), 2), "ann_te_pct": round(float(r.std() * np.sqrt(12) * 100), 2),
            "months": int(len(r))}


summary, eff = {}, {}
navs = {}
for d in ["all"] + STYLES:
    g = fd[fd.domain == d]
    ic1 = g[g.half == 1].groupby("code")["ic"].agg(["mean", tstat, "count"])
    ic2 = g[g.half == 2].groupby("code")["ic"].agg(["mean", tstat, "count"])
    ic_all = g.groupby("code")["ic"].agg(["mean", tstat])
    both = ic1.index[(ic1["count"] >= 36)].intersection(ic2.index[ic2["count"] >= 36])
    sign1 = np.sign(ic1.loc[both, "mean"])
    top = g.pivot(index="date", columns="code", values="top_ex")
    bot = g.pivot(index="date", columns="code", values="bot_ex")
    long_ex = pd.DataFrame({c: (top[c] if sign1[c] > 0 else bot[c]) for c in both})
    l1, l2 = long_ex.loc[:SPLIT], long_ex.loc[SPLIT:].iloc[1:]
    t1 = l1.apply(tstat)
    eff[d] = pd.DataFrame({"ic_t_full": ic_all["tstat"], "ic_t_h1": ic1["tstat"], "ic_t_h2": ic2["tstat"], "long_t_h1": t1, "long_t_h2": l2.apply(tstat)})
    sig1 = (ic1.loc[both, "tstat"].abs() >= 2)
    persist = float(((np.sign(ic2.loc[both, "mean"]) == sign1) & (ic2.loc[both, "tstat"].abs() >= 2))[sig1].mean())
    picks = {}
    for k in TOPK:
        sel = t1.nlargest(k).index
        r = l2[sel].mean(axis=1)
        picks[f"前半段多头超额最显著的{k}个"] = stat(r)
        if k == 20:
            navs[CN[d]] = r
    picks["全部因子等权"] = stat(l2.mean(axis=1))
    summary[CN[d]] = {
        "n_factors": int(len(both)),
        "share_abs_ic_t_ge_2_full": round(float((ic_all.loc[both, "tstat"].abs() >= 2).mean()), 3),
        "share_abs_ic_t_ge_2_h1": round(float(sig1.mean()), 3),
        "h1_significant_keeps_sign_and_significance_in_h2": round(persist, 3),
        "oos_sleeves": picks,
        "top10_by_h1": [c for c in t1.nlargest(10).index],
    }
E = pd.concat(eff, axis=1)
E.to_csv(OUT / "factor_domain_efficacy.csv", encoding="utf-8")
pd.DataFrame(navs).to_csv(OUT / "domain_top20_oos_excess_monthly.csv", encoding="utf-8")
# 跨域差异: 因子的域内 IC t 值在不同域之间的秩相关 (越低 = 域内有效性越是域特有的)
tt = pd.DataFrame({CN[d]: eff[d]["ic_t_full"] for d in ["all"] + STYLES}).dropna()
summary["域间IC_t值秩相关"] = tt.corr(method="spearman").round(2).to_dict()
sig = tt.abs() >= 2
summary["仅在该域显著(全域不显著)的因子数"] = {c: int((sig[c] & ~sig["全域"]).sum()) for c in tt.columns if c != "全域"}
summary["全域显著但该域不显著的因子数"] = {c: int((~sig[c] & sig["全域"]).sum()) for c in tt.columns if c != "全域"}
(OUT / "r3b_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=1))

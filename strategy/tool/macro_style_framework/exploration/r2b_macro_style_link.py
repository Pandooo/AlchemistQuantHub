"""r2b 宏观 → 风格 的映射检验 (SPEC.1 S-a ~ S-d) + 风格指数收益分解。

(1) 宏观状态 × 风格超额: 每个信号月末只用当时可见的宏观数据 (matrix 按可见日切片), 以「近 3 个月变化的方向」
    把月份分成上行/下行两类, 比较各风格指数次月超额。12 个宏观变量 × 4 风格 = 48 个检验, 运气基线 |t|≥2 约 2.4 个。
(2) 收益分解: 风格指数持有期收益 = 估值变化 (市净率对数变化) + 基本面累积 (净资产增长 + 分红), 回答
    「低波红利赚的是扩表而非分红」「成长赚的是估值扩张」是否成立。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r2b_macro_style_link.py
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from panel import at, load_panel, mat  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

warnings.filterwarnings("ignore")
BASE = Path(__file__).resolve().parents[1] / "rounds"
OUT = BASE / "r2" / "results"
STYLES = ["lvd", "micro", "valq", "growth"]
STYLE_CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长"}
A = MatrixAdapter()
P = load_panel()
sig = P.sig

# ── 风格指数持有期超额 (与信号月末对齐) ──
sd = pd.read_csv(OUT / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
hold = pd.DataFrame([(1 + sd.loc[(sd.index > e) & (sd.index <= x)]).prod() - 1 for e, x in zip(P.entry, P.exit_)], index=sig)
SX = hold[STYLES].sub(hold["bench"], axis=0)


# ── (1) 宏观状态 (按可见日切片) ──
def visible(name: str, T: pd.Timestamp) -> pd.DataFrame:
    df = A.get_matrix(f"mkt_cn_macro_edb_{name}", T=T.strftime("%Y-%m-%d"))
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    return df.sort_index()


def last_change(s: pd.Series, k: int = 3) -> float:
    s = s.dropna()
    return float(s.iloc[-1] - s.iloc[-1 - k]) if len(s) > k else np.nan


def yoy_from_level(s: pd.Series) -> pd.Series:
    s = s.dropna()
    return (s / s.shift(12) - 1) * 100


yld = mat(A, "ricequant_cn_macro_yield_1d_tenor", "2008-01-01")["10Y"].dropna() * 100
rows = []
for T in sig:
    cred, act, prof, odc, bank = (visible(n, T) for n in ("credit_1m_indicator", "activity_1m_indicator", "profit_1m_indicator",
                                                          "odc_bs_1m_indicator", "bank_assets_1m_indicator"))
    ppi = visible("ppi_yoy", T)["CN"]
    ex3 = act["exports_yoy"].dropna().rolling(3).mean()
    rt3 = act["retail_sales_yoy"].dropna().rolling(3).mean()
    y = yld.loc[:T]
    rows.append({
        "银行体系总资产同比": last_change(yoy_from_level(odc["total_assets"])),
        "大型银行总资产同比": last_change(bank["large_banks_yoy"]),
        "社融存量同比": last_change(cred["tsf_stock_yoy"]),
        "贷款余额同比": last_change(cred["loan_balance_yoy"]),
        "M1同比": last_change(cred["m1_yoy"]),
        "M1减M2剪刀差": last_change(cred["m1_yoy"] - cred["m2_yoy"]),
        "出口同比(3月均)": last_change(ex3),
        "社零同比(3月均)": last_change(rt3),
        "工业利润累计同比": last_change(prof["industrial_profit_ytd_yoy"]),
        "PPI同比": last_change(ppi),
        "制造业PMI": last_change(act["pmi_manufacturing"].dropna().rolling(3).mean()),
        "10年国债收益率": float(y.iloc[-1] - y.iloc[-61]) if len(y) > 61 else np.nan,
    })
MS = pd.DataFrame(rows, index=sig)
MS.to_csv(OUT / "macro_state_changes.csv", encoding="utf-8")

EXPECT = {("银行体系总资产同比", "lvd"): "+", ("大型银行总资产同比", "lvd"): "+",
          ("出口同比(3月均)", "micro"): "+", ("M1同比", "micro"): "+", ("社融存量同比", "micro"): "+",
          ("制造业PMI", "valq"): "+", ("社零同比(3月均)", "valq"): "+", ("工业利润累计同比", "valq"): "+",
          ("10年国债收益率", "growth"): "−", ("M1减M2剪刀差", "growth"): "+"}
link_rows = []
for v in MS.columns:
    up = MS[v] > 0
    for s in STYLES:
        d = pd.DataFrame({"x": SX[s], "up": up, "v": MS[v]}).dropna()
        g1, g0 = d.loc[d.up, "x"], d.loc[~d.up, "x"]
        diff = g1.mean() - g0.mean()
        t = diff / np.sqrt(g1.var() / len(g1) + g0.var() / len(g0))
        halves = []
        for a, b in (("2010", "2017"), ("2018", "2026")):
            dd = d.loc[a:b]
            halves.append(float(dd.loc[dd.up, "x"].mean() - dd.loc[~dd.up, "x"].mean()) * 12 * 100)
        link_rows.append({"macro": v, "style": s, "n_up": int(len(g1)), "n_down": int(len(g0)),
                          "up_ann_pct": float(g1.mean() * 1200), "down_ann_pct": float(g0.mean() * 1200),
                          "diff_ann_pct": float(diff * 1200), "t": float(t), "diff_2010_2017": halves[0], "diff_2018_2026": halves[1],
                          "expected": EXPECT.get((v, s), "")})
link = pd.DataFrame(link_rows)
link.to_csv(OUT / "macro_style_link.csv", index=False, encoding="utf-8")
exp = link[link.expected != ""].copy()
exp["sign_ok"] = np.where(exp.expected == "+", exp.diff_ann_pct > 0, exp.diff_ann_pct < 0)
exp["sig_ok"] = exp.sign_ok & (exp.t.abs() >= 2)
exp["stable"] = np.sign(exp.diff_2010_2017) == np.sign(exp.diff_2018_2026)

# ── (2) 收益分解: 估值变化 vs 基本面累积 ──
S = pd.read_parquet(OUT / "style_scores_monthly.parquet")
pb = mat(A, "gild_cn_eq_stock_valuation_1d_pb", "2009-06-01").reindex(columns=P.cols).ffill(limit=10)
dy = at(mat(A, "ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm").reindex(columns=P.cols), sig, P.cols).fillna(0)
pb_e, pb_x = pb.reindex(P.entry), pb.reindex(P.exit_)
dlnpb = pd.DataFrame(np.log(pb_x.where(pb_x > 0).values / pb_e.where(pb_e > 0).values), index=sig, columns=P.cols)
lnret = np.log1p(P.ret)
dec = {}
for s in STYLES + ["all"]:
    acc = []
    for t in sig:
        if s == "all":
            pick = P.univ.columns[P.univ.loc[t].values]
        else:
            sc = S.loc[s].loc[t].dropna()
            pick = sc.nlargest(max(int(len(sc) * 0.10), 20)).index
        w = np.sqrt(P.mv.loc[t, pick])
        ok = dlnpb.loc[t, pick].notna() & lnret.loc[t, pick].notna()
        w = w[ok] / w[ok].sum()
        acc.append({"ret": float((lnret.loc[t, pick][ok] * w).sum()), "val": float((dlnpb.loc[t, pick][ok] * w).sum()),
                    "dy": float((dy.loc[t, pick][ok] * w).sum()), "pb": float(np.exp((np.log(pb_e.loc[P.entry[sig.get_loc(t)], pick][ok].clip(lower=0.05)) * w).sum()))})
    d = pd.DataFrame(acc, index=sig)
    yrs = len(d) / 12
    dec[s] = {"ann_log_ret_pct": round(d.ret.sum() / yrs * 100, 2), "valuation_change_pct": round(d.val.sum() / yrs * 100, 2),
              "fundamental_accrual_pct": round((d.ret.sum() - d.val.sum()) / yrs * 100, 2),
              "avg_dividend_yield_pct": round(d.dy.mean() * 100, 2), "avg_pb": round(float(d.pb.mean()), 2),
              "by_period": {p: {"ret": round(d.loc[a:b, "ret"].sum() / (len(d.loc[a:b]) / 12) * 100, 1),
                                "val": round(d.loc[a:b, "val"].sum() / (len(d.loc[a:b]) / 12) * 100, 1)}
                            for p, (a, b) in {"2010-2014": ("2010", "2014"), "2015-2019": ("2015", "2019"), "2020-2026": ("2020", "2026")}.items()}}
    d.to_csv(OUT / f"decomp_{s}.csv", encoding="utf-8")

# ── (3) 基准口径核对: 中证全指是价格指数 (不含分红), 风格指数用复权价 (含分红) → 超额被系统性高估 ──
Rm = P.ret.where(P.univ)
w_mv = P.mv.where(P.univ)
tr_mv = (Rm * w_mv).sum(axis=1) / w_mv.where(Rm.notna()).sum(axis=1)
tr_ew = Rm.mean(axis=1)
yrs_all = len(sig) / 12
ann = lambda r: float((np.log1p(r).sum() / yrs_all))  # noqa: E731
bench_check = {
    "中证全指(价格指数)_年化对数收益_pct": round(ann(hold["bench"]) * 100, 2),
    "全域流通市值加权(含分红)_年化对数收益_pct": round(ann(tr_mv) * 100, 2),
    "全域等权(含分红)_年化对数收益_pct": round(ann(tr_ew) * 100, 2),
    "风格指数_年化超额_相对中证全指_pct": {STYLE_CN[s]: round((ann(hold[s]) - ann(hold["bench"])) * 100, 2) for s in STYLES},
    "风格指数_年化超额_相对含分红市值加权基准_pct": {STYLE_CN[s]: round((ann(hold[s]) - ann(tr_mv)) * 100, 2) for s in STYLES},
    "风格指数_年化超额_相对全域等权_pct": {STYLE_CN[s]: round((ann(hold[s]) - ann(tr_ew)) * 100, 2) for s in STYLES},
    "corr(中证全指, 含分红市值加权基准)_月": round(float(hold["bench"].corr(tr_mv)), 4),
}
pd.DataFrame({"bench_price": hold["bench"], "tr_mv": tr_mv, "tr_ew": tr_ew, **{s: hold[s] for s in STYLES}}).to_csv(OUT / "hold_returns_monthly.csv", encoding="utf-8")

summary = {
    "benchmark_check": bench_check,
    "macro_style_tests": {"n_tests": int(len(link)), "n_abs_t_ge_2": int((link.t.abs() >= 2).sum()), "luck_baseline": round(len(link) * 0.0455, 1),
                          "expected_pairs": exp[["macro", "style", "expected", "diff_ann_pct", "t", "diff_2010_2017", "diff_2018_2026", "sign_ok", "sig_ok", "stable"]]
                          .assign(style=lambda x: x["style"].map(STYLE_CN)).round(2).to_dict("records"),
                          "expected_sign_hit": f"{int(exp.sign_ok.sum())}/{len(exp)}", "expected_sig_hit": f"{int(exp.sig_ok.sum())}/{len(exp)}",
                          "top_abs_t": link.reindex(link.t.abs().sort_values(ascending=False).index).head(12)
                          .assign(style=lambda x: x["style"].map(STYLE_CN))[["macro", "style", "diff_ann_pct", "t", "diff_2010_2017", "diff_2018_2026"]].round(2).to_dict("records")},
    "return_decomposition": {STYLE_CN.get(k, "全域(流通市值平方根加权)"): v for k, v in dec.items()},
}
(OUT / "r2b_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=1))
print(link.pivot(index="macro", columns="style", values="t").round(2).to_string())

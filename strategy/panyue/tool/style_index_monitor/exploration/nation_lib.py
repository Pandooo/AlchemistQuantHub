"""第五个风格「国家风格」的得分 (SPEC.4.33): 制造业范围内, 境外收入规模 + 占用上下游资金净额 + 占用上下游资金占收入, 三项等权。
提供 five_style(): 返回五个风格的得分, 并把 style_lib 里的风格清单、先验切到五风格 (只影响调用它的脚本)。"""
from __future__ import annotations

import pickle
import warnings

import numpy as np
import pandas as pd

import style_lib as L
from quant_core.matrix import MatrixAdapter

MANU = [801080, 801730, 801890, 801880, 801110, 801030, 801140, 801130, 801740, 801770, 801150, 801050, 801040, 801710, 801070, 801090, 801100, 801060]
R12, R13 = L.PROJ / "rounds" / "r12" / "results", L.PROJ / "rounds" / "r13" / "results"
FEATURES = {"N1": "境外收入规模", "N2": "占用上下游资金净额", "N3": "占用上下游资金占收入"}
STAGES5 = {6: (["nation"], []), 7: ([], ["nation"]), 8: (["nation"], []), 11: ([], ["nation"])}       # 在原阶段表上给国家风格加的断言
PRIOR5 = {801880: ("汽车", "nation"), 801890: ("机械设备", "nation")}


def rank_z(x, mask):
    out = np.full(x.shape, np.nan)
    for t in range(x.shape[0]):
        m = mask[t] & ~np.isnan(x[t])
        if m.sum() > 1:
            r = pd.Series(x[t][m]).rank(pct=True).values
            out[t][m] = (r - r.mean()) / r.std()
    return out


def nation_features(P):
    f = L.PROJ / "rounds" / "r13" / "cache" / "nation_features.pkl"
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.exists():
        return pickle.loads(f.read_bytes())
    a = MatrixAdapter()
    sig, cols = P["sig"], P["cols"]
    RQ, G = "ricequant_cn_eq_stock_", "gild_cn_eq_stock_"
    src = {"ovs": G + "mainoper_pit_overseas_income_annualized", "ta": RQ + "fin_bs_all_total_assets", "ap": RQ + "fin_bs_all_accts_payable", "np_": RQ + "fin_bs_all_notes_payable",
           "adv": RQ + "fin_bs_all_advance_from_customers", "cl": RQ + "fin_bs_all_contract_liabilities", "bar": RQ + "fin_bs_all_bill_accts_receivable",
           "ar": RQ + "fin_bs_all_net_accts_receivable", "br": RQ + "fin_bs_all_bill_receivable", "pre": RQ + "fin_bs_all_prepayment", "rev": RQ + "fin_is_all_revenue"}
    S_ = {k: L._AsOf(a, n, cols) for k, n in src.items()}
    out = {k: [] for k in FEATURES}
    nz = np.nan_to_num
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for T_ in sig:
            C = {k: s.advance(T_) for k, s in S_.items()}
            g = int(np.flatnonzero((~np.isnan(C["ta"])).any(axis=1)).max())
            r6 = list(range(g - 5, g + 1))
            has = ~np.isnan(C["ta"])
            rev = L._ttm_rows(C["rev"], r6); revp = np.where(rev > 0, rev, np.nan)
            ap = np.where(has, nz(C["ap"]) + nz(C["np_"]), np.nan)[r6]
            adv = np.where(has, nz(C["adv"]) + nz(C["cl"]), np.nan)[r6]
            ar = np.where(~np.isnan(C["bar"]), C["bar"], np.where(has, nz(C["ar"]) + nz(C["br"]), np.nan))[r6]
            net = ap + adv - ar - np.where(has, nz(C["pre"]), np.nan)[r6]
            go = int(np.flatnonzero((~np.isnan(C["ovs"])).any(axis=1)).max())
            out["N1"].append(nz(L._lastvalid(C["ovs"][list(range(go - 5, go + 1))])))            # 未披露记 0
            out["N2"].append(L._lastvalid(net)); out["N3"].append(L._lastvalid(net / revp))
    F = {k: np.where(np.isfinite(np.array(v, dtype="float64")), np.array(v, dtype="float64"), np.nan) for k, v in out.items()}
    f.write_bytes(pickle.dumps(F, protocol=4))
    return F


def nation_score(P) -> pd.DataFrame:
    F = nation_features(P)
    U, ind = P["univ"].values, P["ind"].values
    manuU = np.isin(ind, MANU) & U
    zs = [np.nan_to_num(rank_z(np.where(manuU, F[k], np.nan), manuU)) for k in FEATURES]
    raw = pd.DataFrame(np.where(manuU, np.mean(zs, axis=0), np.nan), index=P["sig"], columns=P["cols"])
    return raw


def five_style(P):
    """→ (五个风格的标准化得分, 国家风格用于选股的原始分)。同时把 style_lib 的风格清单与先验切到五风格。"""
    S = {s: pd.read_parquet(R12 / f"style_score_{s}.parquet").reindex(index=P["sig"], columns=P["cols"]) for s in L.STYLES if s != "nation"}
    raw = nation_score(P)
    S["nation"] = L._standardize(raw, P["univ"], P["mv"])          # 范围之外与缺失 → 中性值 0
    if "nation" not in L.STYLES:
        L.STYLES = L.STYLES + ["nation"]
        L.CN["nation"] = "国家"
        L.PRIOR_IND = {**L.PRIOR_IND, **PRIOR5}
        L.STAGES = [(i, a, b, win + STAGES5.get(i, ([], []))[0], lose + STAGES5.get(i, ([], []))[1]) for i, a, b, win, lose in L.STAGES]
    return S, raw

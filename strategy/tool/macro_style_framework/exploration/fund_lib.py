"""基金复现的公共部件 (总课题 SPEC.4.34a / 4.37 / 4.41), r19b (基金对量化模型) 与 r21 (头部基金的选股与择时) 共用。
导入即装载: 各部分 (风格指数 / 标准模型 / 加强模型) 的持有期净收益、7 个资产的周收益、基金池与逐日净值增长率、
基金的周收益与持有期收益, 以及收益法的风格权重回归 (非负、合计为 1)。只在延伸模式下使用 (统一到 7 月底)。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import nnls

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r17_lib as RL  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

R17, R18 = PL.ROUNDS / "r17" / "results", PL.ROUNDS / "r18" / "results"
C = PL.Ctx(); a = MatrixAdapter()
TS, TR = RL.cut_index(C.sig)
T0, sig, ent, ext = RL.T0, C.sig, C.P["entry"], C.P["exit"]
END = RL.CUT
SCHEME = "A7 最大化信息比率加权"
MODELS = {"标准模型": ("相对回撤 ≤ 5%", "甲 按残差选·去风格 | 行业×市值分层·市值加权·每层保留 1/5"), "加强模型": ("相对回撤 ≤ 10%", "甲 按残差选·去风格 | 不分层·市值平方根加权·取前 10%")}
DROP_STYLE = (84, 118, 128, 139, 137, 93, 53, 54)                                # 香港 / 港股 / QDII / 目标日期 / 市场中性
WIN, MINW, FUND = 52, 40, "005741"
ASSETS = [CN[s] for s in STY] + ["中证全指", "现金"]
VERS = ["只持有风格指数", "标准模型", "加强模型"]

# ---------- 1. 各部分的持有期净收益 (已扣各自的换仓费用)
per = sig[T0:TR]
base = pd.DataFrame({CN[s]: C.run(C.weights_from_picks(C.E.picks(C.S5[s])), T0)["net"].iloc[:TR - T0].values for s in STY}, index=per)
bench = C.bench.iloc[T0:TR]
TPA = pd.read_csv(R17 / "tier_pick.csv"); TPA = TPA[TPA["方案"] == SCHEME]
RN = pd.read_csv(R17 / "tier_relative_nav.csv", index_col=0, parse_dates=True)
HV = pd.read_csv(R18 / "residual_hedged_nav.csv", index_col=0, parse_dates=True)
SL = {"只持有风格指数": base.assign(**{"中证全指": bench.values, "现金": 0.0})[ASSETS]}
SLEEVE_CFG = {}
for mn, (tier, rescfg) in MODELS.items():
    tp = TPA[TPA["档"] == tier].set_index("风格"); e = pd.DataFrame(index=per, columns=[CN[s] for s in STY], dtype=float)
    for s in STY:
        rel = RN[f"{SCHEME} | {CN[s]} | {tp.loc[CN[s], '配置']}"].dropna().values
        e[CN[s]] = (1 + base[CN[s]].values) * (rel / np.concatenate([[1.0], rel[:-1]])) - 1
    hv = HV[rescfg].dropna().values
    SL[mn] = e.assign(**{"中证全指": (1 + bench.values) * (hv / np.concatenate([[1.0], hv[:-1]])) - 1, "现金": 0.0})[ASSETS]
    SLEEVE_CFG[mn] = {CN[s]: tp.loc[CN[s], "配置"] for s in STY} | {"市场部分": rescfg.split(" | ")[1]}

# ---------- 2. 资产的周收益 (回归用)
sd = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True).loc[:ext[TR - 1]]
wk = ((1 + sd[STY + ["bench"]]).groupby(pd.Grouper(freq="W-FRI")).prod() - 1)
wk.columns = [CN[s] for s in STY] + ["中证全指"]; wk["现金"] = 0.0

# ---------- 3. 基金池与逐日增长率
A = a.load_frame("gild_cn_fund_archives_ootv_long").reset_index(drop=True)
A = A[(A["fundcode"] == A["maincode"]) & (A["investmenttype"] == 16) & A["fundtypecode"].isin([1101, 1103]) & ~A["investstyle"].isin(DROP_STYLE)]
N = a.load_frame("gild_cn_fund_nav_equity_mixed_ootv_long", columns=["fundcode", "nvdailygrowthrate"])
gf_all = N[N["fundcode"] == FUND].reset_index().set_index("biz_date")["nvdailygrowthrate"].sort_index().loc[:ext[TR - 1]]
N = N[N["fundcode"].isin(set(A["fundcode"]))].reset_index()
span = N.groupby("fundcode")["biz_date"].agg(["min", "max"])
N = N[(N["biz_date"] >= "2015-06-01") & (N["biz_date"] <= ext[TR - 1])]
G = N.pivot_table(index="biz_date", columns="fundcode", values="nvdailygrowthrate", aggfunc="last").astype(np.float32)
del N
n_pool = int(len(A)); names = dict(zip(A["fundcode"], A["investstyle_name"]))
GWK = ((1 + G.fillna(0)).groupby(pd.Grouper(freq="W-FRI")).prod() - 1).where(G.notna().groupby(pd.Grouper(freq="W-FRI")).sum() > 0)
wkx = wk.loc[wk.index.intersection(GWK.index)]; GWK = GWK.reindex(wkx.index); Xall = wkx[ASSETS].values
FP = pd.DataFrame({sig[k]: (1 + G.loc[(G.index > ent[k]) & (G.index <= ext[k])].fillna(0)).prod() - 1 for k in range(T0, TR)}).T      # 基金的持有期收益
POS = {k: int(np.searchsorted(wkx.index, sig[k], side="right")) for k in range(T0, TS)}
BIG = 1e3
ann = lambda r: float((1 + r).prod() ** (12 / len(r)) - 1) * 100  # noqa: E731


def style_weights(y, X):
    """收益法的风格权重: y 对 X 各列回归, 权重非负、合计为 1。y 或 X 有缺失的周剔除, 有效周不足 MINW 返回 None。"""
    ok = ~np.isnan(y) & ~np.isnan(X).any(axis=1)
    if ok.sum() < MINW:
        return None, np.nan
    w, _ = nnls(np.vstack([X[ok], BIG * np.ones(X.shape[1])]), np.concatenate([y[ok], [BIG]]))
    w = w / w.sum() if w.sum() > 0 else w
    r = y[ok] - X[ok] @ w
    return w, (1 - r.var() / y[ok].var()) if y[ok].var() > 0 else np.nan


def weights_at(yv: np.ndarray, end_pos: int):
    """用止于第 end_pos 周 (不含) 的 52 周估风格权重。yv: 基金在 wkx 周序列上的周收益。"""
    lo = max(0, end_pos - WIN)
    return style_weights(yv[lo:end_pos], Xall[lo:end_pos])


def split_general(yv: np.ndarray, ks: list, X: np.ndarray, RM: pd.DataFrame, RS: pd.DataFrame | None = None, half: int = 26, active: dict | None = None) -> pd.DataFrame:
    """把基金相对模型的超额逐期拆开 (SPEC.4.41)。yv: 基金在 wkx 周序列上的周收益; X: 同一周序列上各资产的周收益 (最后一列是现金);
    RM: 模型各部分的持有期净收益 (列顺序同 X); RS: 可选的第二个模型。
    滞后权重 = 52 周窗口止于当月末; 同期权重 = 以当月为中心的 52 周。返回逐期: 模型、同期配比下的模型、仓位择时、风格择时、两组权重。"""
    names_ = list(RM.columns); nw = len(X); nc = X.shape[1]; rows = {}
    for k in ks:
        lo, hi = max(0, POS[k] - WIN), POS[k]
        if active is not None and k not in active:
            continue
        cs = np.flatnonzero(active[k]) if active is not None else np.arange(nc)     # 当月可用的资产 (偏科域只有保留的风格, SPEC.4.47)
        wl_, r2l = style_weights(yv[lo:hi], X[lo:hi][:, cs])
        hc = min(POS[k] + half, nw); wc_, _ = style_weights(yv[max(0, hc - WIN):hc], X[max(0, hc - WIN):hc][:, cs])
        if wl_ is None or wc_ is None or sig[k] not in RM.index:
            continue
        wl = np.zeros(nc); wl[cs] = wl_; wc = np.zeros(nc); wc[cs] = wc_
        on = np.zeros(nc, dtype=bool); on[cs] = True
        R = np.where(on, RM.loc[sig[k]].values.astype(float), 0.0)
        if np.isnan(R).any():
            continue
        el, ec = 1 - wl[-1], 1 - wc[-1]
        ml = wl[:-1] / el if el > 1e-9 else np.zeros(len(wl) - 1); mc = wc[:-1] / ec if ec > 1e-9 else np.zeros(len(wc) - 1)
        rec = {"模型": float(wl @ R), "同期配比": float(wc @ R), "仓位择时": float((ec - el) * (ml @ R[:-1])), "风格择时": float(ec * ((mc - ml) @ R[:-1])), "滞后仓位": el, "同期仓位": ec, "解释比例": r2l,
               **{f"滞后_{a_}": wl[i] for i, a_ in enumerate(names_)}, **{f"同期_{a_}": wc[i] for i, a_ in enumerate(names_)}}
        if RS is not None:
            rec["标准模型"] = float(wl @ np.where(on, RS.loc[sig[k]].values.astype(float), 0.0))
        rows[sig[k]] = rec
    return pd.DataFrame(rows).T


def attribute(yv, ks, X, RM, RB, f, rng, lo_w, nperm: int = 3, active: dict | None = None):
    """一只基金在一套资产下的复现与拆分 (含估计偏差的对照)。返回 (逐期表, 汇总)。active: 各月可用的资产 (不给 = 全部)。"""
    d = split_general(yv, ks, X, RM, RB, active=active)
    if len(d) < 24:
        return None, None
    d = d.astype(float)
    d["基金"] = FP.loc[d.index, f].values; d["超额"] = d["基金"] - d["模型"]; d["选股"] = d["基金"] - d["同期配比"]; d["择时"] = d["同期配比"] - d["模型"]
    wbar = d[[c for c in d.columns if c.startswith("滞后_")]].mean().values; wbar = wbar / wbar.sum()
    NW = len(X); seg = np.arange(lo_w, NW); ys = yv[seg]; okw = ~np.isnan(ys) & ~np.isnan(X[seg]).any(axis=1)
    ever = np.ones(X.shape[1], dtype=bool) if active is None else np.any([active[k] for k in ks if k in active], axis=0)
    ws_, _ = style_weights(ys, X[seg][:, ever]); ws = None
    if ws_ is not None:
        ws = np.zeros(X.shape[1]); ws[ever] = ws_
    pt, pp, ps = [], [], []
    if ws is not None:
        eps = ys[okw] - X[seg][okw] @ ws
        for _ in range(nperm):
            yp = np.full(NW, np.nan); yp[seg[okw]] = X[seg][okw] @ wbar + rng.permutation(eps)
            dp = split_general(yp, ks, X, RM, active=active).reindex(d.index).astype(float)
            pt.append((dp["同期配比"] - dp["模型"]).values); pp.append(dp["仓位择时"].values); ps.append(dp["风格择时"].values)
    d["择时偏差"] = np.nanmean(pt, axis=0) if pt else 0.0; d["仓位偏差"] = np.nanmean(pp, axis=0) if pp else 0.0; d["风格偏差"] = np.nanmean(ps, axis=0) if ps else 0.0
    m = d.mean() * 1200; bias = float(np.nanmean(d["择时偏差"]) * 1200)
    rec = {"月数": int(len(d)), "基金年化%": ann(d["基金"]), "模型年化%": ann(d["模型"]), "只持有风格组合年化%": ann(d["标准模型"]), "月度相关": float(d["基金"].corr(d["模型"])), "回归解释比例": float(d["解释比例"].mean()),
           "超额%": float(m["超额"]), "选股%": float(m["选股"]) + bias, "择时%": float(m["择时"]) - bias, "仓位择时%": float(m["仓位择时"] - np.nanmean(d["仓位偏差"]) * 1200),
           "风格择时%": float(m["风格择时"] - np.nanmean(d["风格偏差"]) * 1200), "估计偏差%": bias, "平均仓位": float(d["同期仓位"].mean()), "跑赢模型": bool(m["超额"] > 0)}
    return d, rec

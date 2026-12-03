"""r20 (SPEC.4.39): 能否构建「产业」风格 —— 政策与金融体系把资源向哪些公司倾斜 (补助、税收、信贷、债券与股权融资、落地)。
个股层面、报表里的代理指标, 15 个候选特征; 逐个检验 不重叠 / 归属 / 独立, 入选的与锚 (补助强度) 合成;
在五风格体系上按四个条件与四个先验阶段判定是否建议设第六个风格。办法同第六、七轮 (国家风格)。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r20_industrial_style.py"""
from __future__ import annotations

import json
import pickle
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r17_lib as RL  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

L = PL.L
OUT = PL.ROUNDS / "r20" / "results"
OUT.mkdir(parents=True, exist_ok=True)
C = PL.Ctx(); a = MatrixAdapter()
TS, TR = RL.cut_index(C.sig)
sig, cols, n, T, U, MV, RET, E = C.sig, C.cols, C.n, C.T, C.U, C.MV, C.RET, C.E
ind = np.nan_to_num(C.P["ind"].values, nan=-1).astype(int)
SW = {801010: "农林牧渔", 801030: "基础化工", 801040: "钢铁", 801050: "有色金属", 801080: "电子", 801110: "家用电器", 801120: "食品饮料", 801130: "纺织服饰", 801140: "轻工制造", 801150: "医药生物",
      801160: "公用事业", 801170: "交通运输", 801180: "房地产", 801200: "商贸零售", 801210: "社会服务", 801230: "综合", 801710: "建筑材料", 801720: "建筑装饰", 801730: "电力设备", 801740: "国防军工",
      801750: "计算机", 801760: "传媒", 801770: "通信", 801780: "银行", 801790: "非银金融", 801880: "汽车", 801890: "机械设备", 801950: "煤炭", 801960: "石油石化", 801970: "环保", 801980: "美容护理"}
NF = U & ~np.isin(ind, [801780, 801790])                                          # 全市场非金融
STAGES = [("2018-01-01", "2018-10-31", -1), ("2019-07-01", "2020-07-31", 1), ("2021-04-01", "2021-11-30", 1), ("2024-09-01", "2025-06-30", 1)]
FCN = {"P1": "补助强度", "P2": "补助强度的变化", "P3": "递延收益占比", "P4": "递延收益增加", "P5": "税费返还强度", "P6": "实际所得税率低", "P7": "综合税负低", "P8": "新增借款强度", "P9": "长期借款占比",
       "P10": "长期借款增加", "P11": "借款利率低", "P12": "发债规模", "P13": "发债融资", "P14": "股权融资", "P15": "在建工程增加"}
DIM = {"P1": "财政", "P2": "财政", "P3": "财政", "P4": "财政", "P5": "税收", "P6": "税收", "P7": "税收", "P8": "信贷", "P9": "信贷", "P10": "信贷", "P11": "信贷", "P12": "债券与股权", "P13": "债券与股权",
       "P14": "债券与股权", "P15": "落地"}
G_ = "gild_cn_eq_stock_fininfo_"


def build_features():
    f = OUT / "features.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    src = {k: G_ + v for k, v in {"oth": "is_ttm_otherrevenue", "nop": "is_ttm_nonoperatingincome", "tp": "is_ttm_totalprofit", "tax": "is_ttm_incometaxcost", "rev": "is_ttm_operatingrevenue",
                                  "intx": "is_ttm_interestfinexp", "ref": "cf_ttm_taxlevyrefund", "paid": "cf_ttm_alltaxespaid", "bor": "cf_ttm_cashfromborrowing", "bis": "cf_ttm_cashfrombondsissue",
                                  "eq": "cf_ttm_cashfrominvest", "def1": "bs_pit_deferredproceeds", "def2": "bs_pit_longdeferincome", "ltl": "bs_pit_longtermloan", "stl": "bs_pit_shorttermloan",
                                  "bond": "bs_pit_bondspayable", "cip": "bs_pit_tconstruinprocess", "ta": "bs_pit_totalassets"}.items()}
    S_ = {k: L._AsOf(a, nm, cols) for k, nm in src.items()}
    out = {k: [] for k in FCN}
    ar = np.arange(n); nz = np.nan_to_num

    def latest(ref, g, back=6):
        rows = np.arange(g - back + 1, g + 1); A = ref[rows]; v = ~np.isnan(A)
        return rows[A.shape[0] - 1 - np.argmax(v[::-1], axis=0)], v.any(axis=0)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for T_ in sig[:TS]:
            Cq = {k: s.advance(T_) for k, s in S_.items()}
            g = int(np.flatnonzero((~np.isnan(Cq["ta"])).any(axis=1)).max())
            # 各表以「该表一定有值的科目」定最新报告期: 资产负债表 = 总资产, 利润表 = 营业收入, 现金流量表 = 支付的各项税费
            rb, hb = latest(Cq["ta"], g); ri, hi = latest(Cq["rev"], g); rc, hc = latest(Cq["paid"], g)

            def at(key, r, has, lag=0, ref=None):
                """取某表在报告期 r (或其一年前) 的值; 该期报表存在而科目为空按 0。"""
                rr = np.maximum(r - lag, 0); exist = has & ~np.isnan(Cq[ref][rr, ar])
                return np.where(exist, nz(Cq[key][rr, ar]), np.nan)

            rev, rev1 = at("rev", ri, hi, 0, "rev"), at("rev", ri, hi, 4, "rev")
            revp, rev1p = np.where(rev > 0, rev, np.nan), np.where(rev1 > 0, rev1, np.nan)
            sub, sub1 = at("oth", ri, hi, 0, "rev") + at("nop", ri, hi, 0, "rev"), at("oth", ri, hi, 4, "rev") + at("nop", ri, hi, 4, "rev")
            ta, ta1 = at("ta", rb, hb, 0, "ta"), at("ta", rb, hb, 4, "ta")
            tap = np.where(ta > 0, ta, np.nan)
            dfi = np.maximum(at("def1", rb, hb, 0, "ta"), at("def2", rb, hb, 0, "ta")); dfi1 = np.maximum(at("def1", rb, hb, 4, "ta"), at("def2", rb, hb, 4, "ta"))   # 两个科目是同一项目的新旧列示, 取较大者防重复
            ltl, ltl1, stl, stl1 = at("ltl", rb, hb, 0, "ta"), at("ltl", rb, hb, 4, "ta"), at("stl", rb, hb, 0, "ta"), at("stl", rb, hb, 4, "ta")
            bond, bond1 = at("bond", rb, hb, 0, "ta"), at("bond", rb, hb, 4, "ta")
            cip, cip1 = at("cip", rb, hb, 0, "ta"), at("cip", rb, hb, 4, "ta")
            tp, tax = at("tp", ri, hi, 0, "rev"), at("tax", ri, hi, 0, "rev")
            intx = np.where(hi, Cq["intx"][ri, ar], np.nan)                       # 利息费用 2018 年起单列, 为空就是没有, 不补 0
            refd, paid = at("ref", rc, hc, 0, "paid"), at("paid", rc, hc, 0, "paid")
            bor, bis, eq = at("bor", rc, hc, 0, "paid"), at("bis", rc, hc, 0, "paid"), at("eq", rc, hc, 0, "paid")
            debt, debt1 = stl + ltl + bond, stl1 + ltl1 + bond1
            davg = (debt + debt1) / 2
            p1 = sub / revp
            out["P1"].append(p1); out["P2"].append(p1 - sub1 / rev1p)
            out["P3"].append(dfi / tap); out["P4"].append((dfi - dfi1) / tap)
            out["P5"].append(refd / revp); out["P6"].append(np.where(tp > 0, -np.clip(tax / np.where(tp > 0, tp, np.nan), -1, 1), np.nan)); out["P7"].append(-(paid - refd) / revp)
            out["P8"].append(bor / tap); out["P9"].append(np.where(ltl + stl > 0, ltl / np.where(ltl + stl > 0, ltl + stl, np.nan), np.nan)); out["P10"].append((ltl - ltl1) / tap)
            out["P11"].append(np.where((davg > 0) & (intx > 0), -intx / np.where(davg > 0, davg, np.nan), np.nan))
            out["P12"].append(bond / tap); out["P13"].append(bis / tap); out["P14"].append(eq / tap); out["P15"].append((cip - cip1) / tap)
    Fs = {}
    for k, v in out.items():
        x = np.full((T, n), np.nan); x[:TS] = np.array(v, dtype="float64"); x[TS:] = x[TS - 1]          # 截断日之后沿用 7 月末截面 (只为算指数时不出空行, 结果统一截到 7 月底)
        Fs[k] = np.where(np.isfinite(x), x, np.nan)
    f.write_bytes(pickle.dumps(Fs, protocol=4))
    return Fs


def rank_z(x, mask):
    out = np.full(x.shape, np.nan)
    for t in range(x.shape[0]):
        m = mask[t] & ~np.isnan(x[t])
        if m.sum() > 30:
            r = pd.Series(x[t][m]).rank(pct=True).values; out[t][m] = (r - r.mean()) / r.std()
    return out


F = build_features()
Z = {k: rank_z(np.where(NF, v, np.nan), NF) for k, v in F.items()}
zmv = rank_z(np.where(NF, MV, np.nan), NF)
SV = {s: C.S5[s].values.astype(float) for s in STY}
SZ = np.stack([np.nan_to_num(SV[s]) for s in STY], axis=2)
K0 = 0
EV = range(K0, TR)                                                                # 截面类统计用的信号月
END = RL.CUT

# 五风格指数与基准的日收益 (风格子项目的延伸产物), 月超额
sd = pd.read_csv(PL.SIMR / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True).loc[:END]
bench_d = sd["bench"]
mon = lambda r: (1 + r).groupby(pd.Grouper(freq="ME")).prod() - 1  # noqa: E731
bench_m = mon(bench_d)
ex5 = mon(sd[STY]).sub(bench_m, axis=0).dropna()
X5 = np.column_stack([np.ones(len(ex5)), ex5.values])


# 宏观量 (季度): 同比的季内变化
def _macro():
    def load(name):
        df = a.get_matrix(name)
        if df.index.nlevels > 1:
            df = df.droplevel([x for x in df.index.names if x != df.index.names[-1]])
        df.index = pd.to_datetime(df.index); df = df[df.index.notna()].sort_index()
        return df[~df.index.duplicated(keep="last")]
    DY = L.ROOT / ".data" / "cache" / "panyue_macro_datayes"
    out = {}
    for grp, col, nm, kind in (("credit_1m", "corp_mlt_loans", "企业中长期贷款余额同比", "level"), ("activity_1m", "fai_manufacturing_ytd_yoy", "制造业投资累计同比", "yoy")):
        df = load(f"mkt_cn_macro_edb_{grp}_indicator"); p = DY / f"ext_{grp}.parquet"
        s = df[col]
        if p.exists():
            e = pd.read_parquet(p); e.index = pd.to_datetime(e.index)
            if col in e.columns:
                s = s.reindex(s.index.union(e.index)).combine_first(e[col])
        s = s.dropna(); s.index = s.index + pd.offsets.MonthEnd(0); s = s[~s.index.duplicated(keep="last")].asfreq("ME")
        out[nm] = (s.pct_change(12) * 100) if kind == "level" else s
    gp = DY / "tsf_gov_bond_stock.parquet"
    if gp.exists():
        gv = pd.read_parquet(gp).iloc[:, 0]; gv.index = pd.to_datetime(gv.index) + pd.offsets.MonthEnd(0); out["政府债存量同比"] = gv.asfreq("ME").pct_change(12) * 100
    return {k: v.resample("QE").last().diff().loc["2010-03-31":"2026-06-30"] for k, v in out.items()}


MQ = _macro()
MAIN_MACRO = "企业中长期贷款余额同比"


def leadlag(y, x, k):
    d = pd.concat([y.rename("y"), x.shift(-k).rename("x")], axis=1).dropna()
    r = d.y.corr(d.x); h1, h2 = d.loc[:"2017"], d.loc["2018":]
    return {"n": len(d), "corr": float(r), "t": float(r * np.sqrt((len(d) - 2) / (1 - r * r))), "前半": float(h1.y.corr(h1.x)), "后半": float(h2.y.corr(h2.x))}


def xcorr(x, y, mask=NF):
    out = []
    for t in EV:
        m = mask[t] & ~np.isnan(x[t]) & ~np.isnan(y[t])
        out.append(np.corrcoef(x[t][m], y[t][m])[0, 1] if m.sum() > 200 else np.nan)
    return float(np.nanmean(out))


def ind_share(z):
    """行业差异占截面方差的比例 (各月平均)。"""
    out = []
    for t in EV:
        m = NF[t] & ~np.isnan(z[t])
        if m.sum() < 200:
            continue
        s = pd.Series(z[t][m]); g = s.groupby(ind[t][m]).transform("mean")
        out.append(g.var() / s.var())
    return float(np.mean(out))


# 残差收益 (五风格之外) 与个股收益截面回归的解释比例
RES = np.full((T, n), np.nan)
for t in EV:
    idx = np.flatnonzero(U[t] & ~np.isnan(RET[t])); X = np.column_stack([np.ones(len(idx)), SZ[t, idx]])
    RES[t, idx] = RET[t, idx] - X @ (np.linalg.pinv(X) @ RET[t, idx])


def wls_r2(y, X, w):
    sw = np.sqrt(w); Xw, yw = X * sw[:, None], y * sw
    b, *_ = np.linalg.lstsq(Xw, yw, rcond=None); r = yw - Xw @ b
    ybar = (w * y).sum() / w.sum()
    return 1 - (r ** 2).sum() / (w * (y - ybar) ** 2).sum()


def xs_gain(z6=None):
    """截面解释比例: 五风格 / 加第六个 / 逐个去掉一个风格。按流通市值平方根加权, 各月平均。"""
    r5, r6, drop = [], [], {s: [] for s in STY}
    for t in EV:
        ok = U[t] & ~np.isnan(RET[t]) & ~np.isnan(MV[t])
        y, w, one = RET[t][ok], np.sqrt(MV[t][ok]), np.ones((int(ok.sum()), 1)); X = SZ[t][ok]
        r5.append(wls_r2(y, np.hstack([one, X]), w))
        if z6 is not None:
            r6.append(wls_r2(y, np.hstack([one, X, np.nan_to_num(z6[t][ok])[:, None]]), w))
        else:
            for j, s in enumerate(STY):
                drop[s].append(wls_r2(y, np.hstack([one, np.delete(X, j, axis=1)]), w))
    return float(np.mean(r5)), (float(np.mean(r6)) if z6 is not None else None), {s: float(np.mean(v)) for s, v in drop.items()} if z6 is None else None


R5, _, DROP = xs_gain()
CONTRIB = {CN[s]: R5 - DROP[s] for s in STY}
MIN_CONTRIB = min(CONTRIB.values())
print("五风格的截面解释比例:", round(R5, 4), "| 各风格的贡献 (去掉后少多少):", {k: round(v, 4) for k, v in CONTRIB.items()}, flush=True)


def ic(x, Y):
    out = []
    for t in EV:
        m = NF[t] & ~np.isnan(x[t]) & ~np.isnan(Y[t])
        out.append(np.corrcoef(pd.Series(x[t][m]).rank().values, pd.Series(Y[t][m]).rank().values)[0, 1] if m.sum() > 200 else np.nan)
    s = pd.Series(out, index=sig[list(EV)]).dropna()
    h1, h2 = s[s.index < "2018-01-01"], s[s.index >= "2018-01-01"]
    return {"均值": float(s.mean()), "t": float(s.mean() / s.std() * np.sqrt(len(s))), "前段": float(h1.mean()), "后段": float(h2.mean()), "月胜率%": float((s > 0).mean() * 100)}


def light(sc, mask=NF):
    """指数层面: 年化超额 / 五风格解释比例与载荷 / 先验阶段 / 宏观联系。"""
    df = pd.DataFrame(np.where(mask, sc, np.nan), index=sig, columns=cols)
    picks = E.picks(df)
    idx = E.index(picks).loc[:END]
    em = (mon(idx) - bench_m).reindex(ex5.index).dropna()
    Xr = X5[ex5.index.isin(em.index)]
    b, *_ = np.linalg.lstsq(Xr, em.values, rcond=None); res = em.values - Xr @ b
    q = (np.log1p((1 + idx).groupby(pd.Grouper(freq="QE")).prod() - 1) - np.log1p((1 + bench_d).groupby(pd.Grouper(freq="QE")).prod() - 1)).loc["2010-03-31":"2026-06-30"]
    st = [float((1 + idx.loc[a_:b_]).prod() - (1 + bench_d.loc[a_:b_]).prod()) for a_, b_, _ in STAGES]
    lm = (np.log1p(mon(idx)) - np.log1p(bench_m)).dropna()
    return {"idx": idx, "em": em, "picks": picks, "df": df, "span": float(1 - res.var() / em.values.var()), "load": {CN[s]: float(b[i + 1]) for i, s in enumerate(STY)},
            "macro": {mk: {k: leadlag(q, mv_, k) for k in (0, 1)} for mk, mv_ in MQ.items()}, "stages": st, "hits": int(sum(np.sign(v) == sg for v, (_, _, sg) in zip(st, STAGES))),
            "ann": float(lm.mean() * 1200), "ann_h1": float(lm[:"2017"].mean() * 1200), "ann_h2": float(lm["2018":].mean() * 1200), "te": float(em.std() * np.sqrt(12) * 100)}


# ---------- 逐个特征
base = light(F["P1"])
rows = []
for k in FCN:
    lt = base if k == "P1" else light(F[k])
    cs = {s: xcorr(Z[k], SV[s]) for s in STY}
    c1 = 1.0 if k == "P1" else xcorr(Z[k], Z["P1"])
    i1, i2 = ic(F[k], RET), ic(F[k], RES)
    a_ = bool(max(abs(v) for v in cs.values()) < 0.3); b_ = bool(c1 > 0 and c1 > max(cs.values())) if k != "P1" else True; c_ = bool(lt["span"] < 0.5)
    rows.append({"编号": k, "渠道": DIM[k], "特征": FCN[k], "覆盖率": float(np.mean([(~np.isnan(F[k][t]) & NF[t]).sum() / NF[t].sum() for t in EV])), "取值为 0 的占比": float(np.mean([((F[k][t] == 0) & NF[t]).sum() / NF[t].sum() for t in EV])),
                 **{f"与{CN[s]}得分相关": cs[s] for s in STY}, "与补助强度相关": c1, "与流通市值相关": xcorr(Z[k], zmv), "行业差异占比": ind_share(Z[k]),
                 "指数年化超额%": lt["ann"], "前段%": lt["ann_h1"], "后段%": lt["ann_h2"], "五风格解释比例": lt["span"], "先验命中": lt["hits"], "先验阶段%": " / ".join(f"{v * 100:+.1f}" for v in lt["stages"]),
                 "对收益的秩相关": i1["均值"], "t": i1["t"], "对残差收益的秩相关": i2["均值"], "残差t": i2["t"], "残差前段": i2["前段"], "残差后段": i2["后段"],
                 "a 不重叠": a_, "b 归属": b_, "c 独立": c_, "入选": bool(a_ and b_ and c_)})
    print(f"[feat] {k} {FCN[k]}: 不重叠 {a_} 归属 {b_} 独立 {c_} | 解释比例 {lt['span']:.2f} | 与补助 {c1:+.2f} | 超额 {lt['ann']:+.1f}% | 残差秩相关 {i2['均值']:+.4f} (t {i2['t']:+.1f})", flush=True)
FT = pd.DataFrame(rows).set_index("编号")
FT.round(4).to_csv(OUT / "feature_study.csv", encoding="utf-8")
anchor_ok = bool(FT.at["P1", "a 不重叠"] and FT.at["P1", "c 独立"])
adm = [k for k in FT.index if k != "P1" and bool(FT.at[k, "入选"])]
print("锚自身过 (a)(c):", anchor_ok, "| 入选:", [FCN[k] for k in adm], flush=True)


# ---------- 合成与判定
def comp(keys, neutral=False, within_ind=False):
    zs = []
    for k in keys:
        z = Z[k].copy()
        if within_ind:
            for t in range(T):
                m = NF[t] & ~np.isnan(F[k][t])
                if m.sum() > 200:
                    s = pd.Series(F[k][t][m]); r = s.groupby(ind[t][m]).rank(pct=True); z[t][m] = ((r - 0.5) / r.std()).values
        if neutral:
            for t in range(T):
                m = NF[t] & ~np.isnan(z[t]) & ~np.isnan(zmv[t])
                if m.sum() > 200:
                    bb = np.polyfit(zmv[t][m], z[t][m], 1); z[t][m] = z[t][m] - np.polyval(bb, zmv[t][m])
        zs.append(z)
    zs = np.array(zs); cnt = (~np.isnan(zs)).sum(axis=0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m_ = np.nanmean(zs, axis=0)
    return np.where(NF & (cnt >= max(1, int(np.ceil(len(keys) / 2)))), m_, np.nan)


def full_eval(name, sc):
    lt = light(sc)
    z = rank_z(lt["df"].values, NF)
    _, r6, _ = xs_gain(z)
    pct, cp = [], []
    for t in EV:
        p = lt["picks"][t]; w = np.sqrt(MV[t, p]); w = w / w.sum()
        pct.append(float((pd.Series(MV[t]).where(U[t]).rank(pct=True).values[p] * w).sum())); cp.append(pd.Series(w).groupby(ind[t, p]).sum())
    cp = pd.DataFrame(cp).fillna(0).mean().sort_values(ascending=False)
    mm = lt["macro"][MAIN_MACRO]
    c_i = any(mm[k]["corr"] > 0 and abs(mm[k]["t"]) >= 2 and mm[k]["前半"] > 0 and mm[k]["后半"] > 0 for k in (0, 1))
    ish = ind_share(z); i2 = ic(sc, RES); i1 = ic(sc, RET)
    rec = {"版本": name, "年化超额%": lt["ann"], "前段%": lt["ann_h1"], "后段%": lt["ann_h2"], "超额年化波动%": lt["te"], "五风格解释比例": lt["span"], **{f"载荷 {k}": v for k, v in lt["load"].items()},
           f"对{MAIN_MACRO}: 同季": mm[0]["corr"], "同季t": mm[0]["t"], "市场领先一季": mm[1]["corr"], "领先t": mm[1]["t"],
           **{f"对{mk}: 同季 / 领先": f"{v[0]['corr']:+.2f} / {v[1]['corr']:+.2f}" for mk, v in lt["macro"].items() if mk != MAIN_MACRO},
           "截面解释比例: 五风格": R5, "加入后": r6, "提升": r6 - R5, "现有风格里最小的贡献": MIN_CONTRIB, "行业差异占比": ish, "先验阶段%": " / ".join(f"{v * 100:+.1f}" for v in lt["stages"]), "先验命中": lt["hits"],
           "对收益的秩相关": i1["均值"], "对残差收益的秩相关": i2["均值"], "残差t": i2["t"], "成分市值分位": float(np.mean(pct)), "前五大行业": "、".join(f"{SW.get(int(c), int(c))} {v * 100:.0f}%" for c, v in cp.head(5).items()),
           "(i) 宏观联系": bool(c_i), "(ii) 没有被吸收": bool(lt["span"] < 0.5), "(iii) 有增量": bool(r6 - R5 >= MIN_CONTRIB), "(iv) 是公司特征": bool(ish < 0.5), "先验 ≥ 3": bool(lt["hits"] >= 3)}
    rec["四条都满足"] = bool(rec["(i) 宏观联系"] and rec["(ii) 没有被吸收"] and rec["(iii) 有增量"] and rec["(iv) 是公司特征"]); rec["建议设立"] = bool(rec["四条都满足"] and rec["先验 ≥ 3"])
    return rec, lt


CH = {"财政": ["P1", "P2", "P3", "P4"], "税收": ["P5", "P6", "P7"], "信贷": ["P8", "P9", "P10", "P11"], "债券与股权": ["P12", "P13", "P14"], "落地": ["P15"]}
VERS = {"锚: 补助强度": F["P1"], **{f"渠道合成: {k}": comp(v) for k, v in CH.items()}, "主: 锚 + 入选特征": comp(["P1"] + adm), "主, 行业内排序": comp(["P1"] + adm, within_ind=True),
        "主, 剔除市值后": comp(["P1"] + adm, neutral=True), "五个渠道全部特征等权": comp(list(FCN))}
ev, LT = [], {}
for nm, sc in VERS.items():
    r, lt = full_eval(nm, sc); ev.append(r); LT[nm] = lt
    print(f"[ver] {nm}: 超额 {r['年化超额%']:+.1f}% | 解释比例 {r['五风格解释比例']:.2f} | 提升 {r['提升']:.4f} (门槛 {MIN_CONTRIB:.4f}) | 行业占比 {r['行业差异占比']:.2f} | 先验 {r['先验命中']}/4 | 宏观 {r['(i) 宏观联系']} | 四条 {r['四条都满足']}", flush=True)
EVT = pd.DataFrame(ev).set_index("版本")
EVT.round(4).to_csv(OUT / "version_eval.csv", encoding="utf-8")
MAINV = "主: 锚 + 入选特征"
pd.DataFrame({nm: lt["idx"] for nm, lt in LT.items()}).assign(bench=bench_d).round(6).to_csv(OUT / "industrial_index_ret_daily.csv", encoding="utf-8")
LT[MAINV]["df"].astype("float32").to_parquet(OUT / "industrial_score_main.parquet")
summ = {"sample": [str(sig[K0].date()), str(sig[TR - 1].date())], "xs_r2_five": R5, "style_contrib": CONTRIB, "anchor_ok": anchor_ok, "admitted": [FCN[k] for k in adm],
        "n_pass_all": int(EVT["四条都满足"].sum()), "n_recommend": int(EVT["建议设立"].sum()), "versions": json.loads(EVT.round(4).reset_index().to_json(orient="records", force_ascii=False)),
        "features": json.loads(FT.round(4).reset_index().to_json(orient="records", force_ascii=False))}
(OUT / "r20_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
fig, axes = plt.subplots(2, 2, figsize=(22, 13.5))
ax = axes[0, 0]
CC = {"锚: 补助强度": "#14181d", "主: 锚 + 入选特征": "#eb6834", "主, 行业内排序": "#2a78d6", "主, 剔除市值后": "#1baf7a", "五个渠道全部特征等权": "#8a5cd6"}
for nm, col in CC.items():
    v = (1 + LT[nm]["idx"]).cumprod() / (1 + bench_d.reindex(LT[nm]["idx"].index)).cumprod(); r = EVT.loc[nm]
    ax.plot(v.index, v, color=col, lw=2.2, label=f"{nm}: 每年 {r['年化超额%']:+.1f}%, 五风格解释 {r['五风格解释比例']:.2f}, 先验 {int(r['先验命中'])}/4")
for a_, b_, sg in STAGES:
    ax.axvspan(pd.Timestamp(a_), pd.Timestamp(b_), color="#1baf7a" if sg > 0 else "#eb6834", alpha=0.10)
ax.axhline(1, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=9.5, frameon=False, loc="upper left")
ax.set_title("候选的产业风格指数 ÷ 中证全指 (绿底 = 事前判断占优的阶段, 橙底 = 落后的阶段)", loc="left", fontsize=12.5)
ax = axes[0, 1]
for nm in [f"渠道合成: {k}" for k in CH]:
    v = (1 + LT[nm]["idx"]).cumprod() / (1 + bench_d.reindex(LT[nm]["idx"].index)).cumprod(); r = EVT.loc[nm]
    ax.plot(v.index, v, lw=2.0, label=f"{nm.split(': ')[1]}: 每年 {r['年化超额%']:+.1f}%, 五风格解释 {r['五风格解释比例']:.2f}")
ax.axhline(1, color="#14181d", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=9.5, frameon=False, loc="upper left"); ax.set_title("各渠道单独合成的指数 ÷ 中证全指", loc="left", fontsize=12.5)
ax = axes[1, 0]
y = np.arange(len(FT)); h = 0.16
for j, s in enumerate(STY):
    ax.barh(y + (j - 2) * h, FT[f"与{CN[s]}得分相关"].values, h, color=PL.COL[s], label=CN[s])
ax.axvline(0.3, color="#14181d", lw=1, ls="--"); ax.axvline(-0.3, color="#14181d", lw=1, ls="--"); ax.set_yticks(y); ax.set_yticklabels([f"{FT.at[k, '特征']}{' (入选)' if FT.at[k, '入选'] else ''}" for k in FT.index], fontsize=10.5); ax.invert_yaxis()
ax.grid(alpha=0.25, axis="x"); ax.legend(ncol=5, fontsize=9.5, frameon=False, loc="upper right"); ax.set_title("15 个候选特征与五个风格得分的截面相关 (虚线 = ±0.3 的不重叠门槛)", loc="left", fontsize=12.5)
ax = axes[1, 1]
ax.barh(y - 0.2, FT["指数年化超额%"].values, 0.38, color="#eb6834", label="单独成指数的年化超额 (%)")
ax.barh(y + 0.2, FT["对残差收益的秩相关"].values * 100, 0.38, color="#2a78d6", label="对个股残差收益的秩相关 (× 100)")
ax.axvline(0, color="#14181d", lw=0.8); ax.set_yticks(y); ax.set_yticklabels(FT["特征"].values, fontsize=10.5); ax.invert_yaxis(); ax.grid(alpha=0.25, axis="x"); ax.legend(fontsize=9.5, frameon=False, loc="lower right")
ax.set_title("各特征的收益含义: 指数超额与对残差收益的预测力", loc="left", fontsize=12.5)
fig.suptitle(f"产业风格的候选: 报表里的政策与融资扶持代理 ({sig[K0].date()} 至 {END.date()})", fontsize=15, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.96)); fig.savefig(OUT / "industrial_style.png", dpi=105)
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 60); pd.set_option("display.max_colwidth", 60)
print(FT.round(3).to_string()); print(EVT.round(3).T.to_string())
print("DONE")

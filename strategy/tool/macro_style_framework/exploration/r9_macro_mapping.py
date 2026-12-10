"""r9 (SPEC.4.17): 宏观到风格的映射重做 —— 逐风格的逻辑假设 → 多时滞 (−6 至 +6 个月) 相关验证 → 上行期/下行期。
风格: 五条风格指数相对中证全指全收益的月度对数超额 (风格子项目 rounds/r13/results)。宏观: 三张宏观 matrix + 通联补充 (缓存)。
不调参数: 3 个月窗口、6 个月判上行、时滞集合均按 SPEC.4.17。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
SIM = HERE.parents[2] / "style_index_monitor"
sys.path.insert(0, str(SIM / "exploration"))
import style_lib as L  # noqa: E402
import nation_lib as N  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

#: 延伸模式 (SPEC.4.30; STYLE_LIVE=1): 读风格子项目的延伸产物, 产物落 live/rounds/; 只用于更新「宏观现在在哪」, 假设成立与否以冻结样本为准
END_D, END_M = ("2099-12-31", "2099-12") if L.LIVE else ("2026-06-30", "2026-06")
OUT = (HERE.parents[1] / "live" / "rounds" if L.LIVE else HERE.parents[1] / "rounds") / "r9" / "results"
OUT.mkdir(parents=True, exist_ok=True)
A = MatrixAdapter()
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]                       # 大市值 (SPEC.4.66)
CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长", "nation": "国家", "big": "大市值"}
KS, KQ = [-6, -3, -1, 0, 1, 3, 6], [-2, -1, 0, 1, 2]
ALLOW = {0, 1, 3, 6}


def load(name):
    df = A.get_matrix(name)
    if df.index.nlevels > 1:
        df = df.droplevel([n for n in df.index.names if n != "biz_date"])
    df = df[df.index.notna()].sort_index()
    return df[~df.index.duplicated(keep="last")]


def mon(s):
    return s.dropna().asfreq("ME")


def fill_jan(s):
    """1–2 月合并发布的量: 1 月缺值用 2 月值补。"""
    s = mon(s).copy()
    for y in sorted(set(s.index.year)):
        j, f = pd.Timestamp(y, 1, 31), pd.Timestamp(y, 2, 1) + pd.offsets.MonthEnd(0)
        if j in s.index and f in s.index and pd.isna(s[j]) and pd.notna(s[f]):
            s[j] = s[f]
    return s


def ma3(s):
    return s.rolling(3, min_periods=2).mean()


def yoy(s):
    return mon(s).pct_change(12) * 100


E_ = "mkt_cn_macro_edb_"
DY = HERE.parents[4] / ".data" / "cache" / "panyue_macro_datayes"


def load_ext(group):
    """本地宏观表 + 通联延伸 (2026-11-23): 本地有值的月份一律用本地; 通联只补本地还没有的月份。延伸序列逐列与本地重合月份核对过 (ext_mapping)。"""
    df = load(E_ + group + "_indicator")
    p = DY / f"ext_{group}.parquet"
    if not p.exists():
        return df
    e = pd.read_parquet(p); e.index = pd.to_datetime(e.index)
    out = df.reindex(df.index.union(e.index)).sort_index()
    for col in e.columns:
        if col in out.columns:
            out[col] = out[col].combine_first(e[col])
    return out


cred, act, prof, odc, gdp = (load_ext(n) for n in ("credit_1m", "activity_1m", "profit_1m", "odc_bs_1m", "gdp_1q"))
bank = load(E_ + "bank_assets_1m_indicator")
y10 = load("ricequant_cn_macro_yield_1d_tenor")["10Y"].dropna().resample("ME").last() * 100
shibor = load("ricequant_cn_macro_shibor_1d_tenor")["3M"].dropna().resample("ME").mean()
gov = pd.read_parquet(DY / "tsf_gov_bond_stock.parquet").iloc[:, 0]
gov.index = pd.to_datetime(gov.index) + pd.offsets.MonthEnd(0)
tsf = mon(cred["tsf_stock"])
tsf_unit = 1.0 if tsf.dropna().iloc[-1] < 5000 else 1e-4          # 统一到万亿元
tsf_ex = (tsf * tsf_unit - gov).dropna()
m1y, m2y, tsfy = mon(cred["m1_yoy"]), mon(cred["m2_yoy"]), mon(cred["tsf_stock_yoy"])
ta = mon(odc["total_assets"])
cum2 = mon(act["electricity_secondary_ytd"])
elec2 = (cum2 / cum2.shift(12) - 1) * 100
inc = gdp["disposable_income_ytd"].dropna().asfreq("QE")

# ── 宏观量 (月) : 键 → (序列, 中文名) ──
MM = {
    "mlt_loans_yoy": (yoy(cred["mlt_loans"]), "中长期贷款余额同比"), "corp_mlt_yoy": (yoy(cred["corp_mlt_loans"]), "企业中长期贷款余额同比"), "hh_mlt_yoy": (yoy(cred["household_mlt_loans"]), "居民中长期贷款余额同比"),
    "tsf_yoy": (tsfy, "社融存量同比"), "bank_assets_yoy": (ta.pct_change(12) * 100, "银行体系总资产同比"), "pmi": (ma3(mon(act["pmi_manufacturing"])), "制造业 PMI (3 月均)"),
    "fai_yoy": (fill_jan(act["fai_ytd_yoy"]), "固定资产投资累计同比"), "infra_yoy": (fill_jan(act["infra_investment_ytd_yoy"]), "基建投资累计同比"), "y10": (y10, "10 年国债收益率"),
    "m1_yoy": (m1y, "M1 同比"), "m1_m2": (m1y - m2y, "M1 减 M2"), "idle_share": (mon(odc["claims_on_nonbank_fin"]) / ta * 100, "资金空转占比"), "excess_liq": (m2y - tsfy, "剩余流动性 (M2 减社融)"),
    "shibor3m": (shibor, "3 个月 SHIBOR"), "retail_yoy": (ma3(fill_jan(act["retail_sales_yoy"])), "社零同比 (3 月均)"), "core_cpi": (mon(act["core_cpi_yoy"]), "核心 CPI 同比"),
    "cpi_ppi": (mon(act["cpi_yoy"]) - mon(act["ppi_yoy"]), "CPI 减 PPI"), "confidence": (mon(prof["consumer_confidence"]), "消费者信心"), "house_price": (mon(act["house_price_70city_yoy"]), "70 城新建住宅价格同比"),
    "prop_sales_yoy": (fill_jan(act["property_sales_area_ytd_yoy"]), "商品房销售面积累计同比"), "prop_inv_yoy": (fill_jan(act["property_investment_ytd_yoy"]), "房地产开发投资累计同比"),
    "profit_yoy": (fill_jan(prof["industrial_profit_ytd_yoy"]), "工业利润累计同比"), "fai_manu_yoy": (fill_jan(act["fai_manufacturing_ytd_yoy"]), "制造业投资累计同比"),
    "equip_yoy": (fill_jan(act["equipment_investment_ytd_yoy"]), "设备工器具购置累计同比"), "hitech_inv_yoy": (fill_jan(act["hightech_investment_ytd_yoy"]), "高技术产业投资累计同比"),
    "semi_yoy": (ma3(mon(act["global_semi_sales_yoy"])), "全球半导体销售额同比 (3 月均)"), "exports_yoy": (ma3(fill_jan(act["exports_yoy"])), "出口同比 (3 月均)"),
    "export_delivery_yoy": (ma3(fill_jan(act["export_delivery_yoy"])), "出口交货值同比 (3 月均)"), "pmi_export": (ma3(mon(act["pmi_new_export_orders"])), "PMI 新出口订单 (3 月均)"),
    "korea_exports": (ma3(mon(act["korea_exports_yoy"])), "韩国出口同比 (3 月均)"), "global_pmi": (mon(act["global_pmi_manufacturing"]), "全球制造业 PMI"), "container_yoy": (ma3(yoy(act["container_throughput"])), "集装箱吞吐量同比 (3 月均)"),
    "ip_yoy": (ma3(fill_jan(act["industrial_output_yoy"])), "工业增加值同比 (3 月均)"), "power_yoy": (ma3(fill_jan(act["power_generation_yoy"])), "发电量同比 (3 月均)"), "elec2_yoy": (elec2, "第二产业用电量累计同比"),
    "freight_yoy": (ma3(fill_jan(act["freight_volume_yoy"])), "货运量同比 (3 月均)"), "imports_yoy": (ma3(fill_jan(act["imports_yoy"])), "进口同比 (3 月均)"), "ppi_yoy": (mon(act["ppi_yoy"]), "PPI 同比"),
    "gov_bond_yoy": (gov.pct_change(12) * 100, "政府债存量同比 [通联]"), "tsf_ex_gov_yoy": (tsf_ex.pct_change(12) * 100, "社融剔除政府债同比 [通联]"), "excess_liq2": (m2y - tsf_ex.pct_change(12) * 100, "剩余流动性 (M2 减社融剔除政府债) [通联]"),
}
MQ = {  # 季度量
    "deflator": (gdp["deflator_yoy"].dropna().asfreq("QE"), "GDP 平减指数同比"), "ngdp_yoy": ((gdp["nominal_gdp"].dropna().pct_change(4) * 100).asfreq("QE"), "名义 GDP 同比"),
    "income_yoy": ((inc / inc.shift(4) - 1) * 100, "居民人均可支配收入同比"), "cap_util": (gdp["capacity_utilization"].dropna().asfreq("QE"), "工业产能利用率"),
}
SHORT = {"gov_bond_yoy", "tsf_ex_gov_yoy", "excess_liq2"}                # 样本自 2018 年, 两段以 2022 年为界
# ── 假设 (SPEC.4.17): (风格, 逻辑, 宏观量键, 预期方向) ──
HYP = [("lvd", "信用与景气扩张时落后", k, -1) for k in ("mlt_loans_yoy", "tsf_yoy", "pmi", "fai_yoy", "y10", "tsf_ex_gov_yoy")]
HYP += [("lvd", "国家加杠杆的承接者", k, 1) for k in ("infra_yoy", "gov_bond_yoy")]
HYP += [("micro", "货币活化", k, 1) for k in ("m1_yoy", "m1_m2", "idle_share", "excess_liq", "excess_liq2")] + [("micro", "资金回到实体或收紧", k, -1) for k in ("pmi", "shibor3m")]
HYP += [("valq", "终端需求与定价权", k, 1) for k in ("retail_yoy", "core_cpi", "cpi_ppi", "confidence")]
HYP += [("valq", "居民资产负债表", k, 1) for k in ("house_price", "prop_sales_yoy", "hh_mlt_yoy", "prop_inv_yoy")]
HYP += [("valq", "名义增长与收入", k, 1) for k in ("deflator", "ngdp_yoy", "income_yoy", "profit_yoy")]
HYP += [("growth", "资产负债表扩张", k, 1) for k in ("corp_mlt_yoy", "fai_manu_yoy", "equip_yoy", "hitech_inv_yoy", "tsf_yoy", "tsf_ex_gov_yoy")]
HYP += [("growth", "产业周期与贴现率", "semi_yoy", 1), ("growth", "产业周期与贴现率", "m1_m2", 1), ("growth", "产业周期与贴现率", "y10", -1)]
HYP += [("nation", "外需与出口", k, 1) for k in ("exports_yoy", "export_delivery_yoy", "pmi_export", "korea_exports", "global_pmi", "container_yoy")]
HYP += [("big", "货币活化的反面", k, -1) for k in ("m1_yoy", "m1_m2", "idle_share", "excess_liq", "excess_liq2")] + [("big", "货币活化的反面", k, 1) for k in ("pmi", "shibor3m")]   # SPEC.4.66
HYP += [("nation", "制造业开工与产出", k, 1) for k in ("ip_yoy", "power_yoy", "elec2_yoy", "freight_yoy", "imports_yoy", "cap_util", "ppi_yoy", "profit_yoy")]
NAME = {k: v[1] for k, v in {**MM, **MQ}.items()}

# ── 风格月度对数超额 ──
d = pd.read_csv(L.PROJ / "rounds" / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True).loc["2010-01-01":END_D]
mret = (1 + d).groupby(pd.Grouper(freq="ME")).prod() - 1
LX = np.log1p(mret[STY]).sub(np.log1p(mret["bench"]), axis=0)
Y3 = LX.rolling(3).sum()
LXQ = LX.groupby(pd.Grouper(freq="QE")).sum()
idx = LX.index
X = pd.DataFrame({k: v[0].reindex(pd.date_range("2008-01-31", "2026-12-31", freq="ME")) for k, v in MM.items()})
DX = X - X.shift(3)                                                        # 3 个月变化
XQ = pd.DataFrame({k: v[0] for k, v in MQ.items()}); DXQ = XQ.diff()


def hac_corr(y, x, lag=5):
    """相关系数与 Newey–West t 值 (标准化后的一元回归斜率)。"""
    ok = ~(np.isnan(y) | np.isnan(x)); y, x = y[ok], x[ok]; n = len(y)
    if n < 30 or x.std() == 0:
        return np.nan, np.nan, n
    ys, xs = (y - y.mean()) / y.std(), (x - x.mean()) / x.std()
    b = float((xs * ys).mean()); u = xs * (ys - b * xs)
    s = float((u * u).sum())
    for j in range(1, lag + 1):
        s += 2 * (1 - j / (lag + 1)) * float((u[j:] * u[:-j]).sum())
    se = np.sqrt(max(s, 1e-12)) / float((xs * xs).sum())
    return b, b / se, n


def leadlag(y: pd.Series, dx: pd.Series, ks, lag):
    out = {}
    for k in ks:
        xs = dx.shift(-k).reindex(y.index)                                 # k > 0: 宏观量在 t+k 的变化 (市场领先)
        r, t, n = hac_corr(y.values.astype(float), xs.values.astype(float), lag)
        out[k] = (r, t, n)
    return out


def run(Y3_, LXQ_):
    rows = []
    for s, logic, key, sgn in HYP:
        q = key in MQ
        y, dx = (LXQ_[s], DXQ[key]) if q else (Y3_[s], DX[key])
        ks = KQ if q else KS
        ll = leadlag(y, dx, ks, 2 if q else 5)
        split = "2022" if key in SHORT else "2018"
        rec = {"style": s, "name": CN[s], "logic": logic, "macro": key, "macro_name": NAME[key], "expect": "+" if sgn > 0 else "−", "freq": "季" if q else "月", "n": ll[0][2]}
        best, hit, anti, lead = None, False, False, False
        for k in ks:
            r, t, _ = ll[k]; km = k * 3 if q else k
            rec[f"r{km:+d}"], rec[f"t{km:+d}"] = r, t
            if np.isnan(r):
                continue
            a_, b_ = y.loc[:str(int(split) - 1)], y.loc[split:]
            h1 = hac_corr(a_.values.astype(float), dx.shift(-k).reindex(a_.index).values.astype(float))[0]; h2 = hac_corr(b_.values.astype(float), dx.shift(-k).reindex(b_.index).values.astype(float))[0]
            same = bool(np.sign(h1) == np.sign(h2) == np.sign(r)) if not (np.isnan(h1) or np.isnan(h2)) else False
            if km in ALLOW:
                if np.sign(r) == sgn and abs(t) >= 2 and same:
                    hit = True
                if np.sign(r) == -sgn and abs(t) >= 2 and same:
                    anti = True
                if best is None or r * sgn > best[1] * sgn:
                    best = (km, r, t)
            elif np.sign(r) == sgn and abs(t) >= 2 and same:
                lead = True
        rec["best_k"], rec["best_r"], rec["best_t"] = best if best else (np.nan, np.nan, np.nan)
        rec["verdict"] = "成立" if hit else ("反向" if anti else ("方向一致" if best and np.sign(best[1]) == sgn else "未获支持"))
        rec["macro_leads"] = bool(lead)
        rows.append(rec)
    return pd.DataFrame(rows)


RES = run(Y3, LXQ)
PLACEBO = run(pd.DataFrame(Y3.values[::-1], index=Y3.index, columns=Y3.columns), pd.DataFrame(LXQ.values[::-1], index=LXQ.index, columns=LXQ.columns))

# ── 上行期 / 下行期 (月频量) ──
S3 = X.rolling(3, min_periods=2).mean()
UP = (S3 - S3.shift(6)) > 0; UPV = (S3 - S3.shift(6)).notna()
reg = []
for s, logic, key, sgn in HYP:
    if key in MQ:
        reg.append({}); continue
    up, ok = UP[key].reindex(idx), UPV[key].reindex(idx)
    y = LX[s]
    a_, b_ = y[up & ok], y[~up & ok]
    up_l, ok_l = UP[key].shift(2).reindex(idx).fillna(False).astype(bool), UPV[key].shift(2).reindex(idx).fillna(False).astype(bool)   # t−1 月的状态 → t+1 月的超额
    c_, d_ = y[up_l & ok_l], y[~up_l & ok_l]
    w = lambda p, q: float((p.mean() - q.mean()) / np.sqrt(p.var() / len(p) + q.var() / len(q))) if len(p) > 12 and len(q) > 12 else np.nan  # noqa: E731
    reg.append({"up_ann": a_.mean() * 1200, "down_ann": b_.mean() * 1200, "diff_ann": (a_.mean() - b_.mean()) * 1200, "diff_t": w(a_, b_), "up_months": int(len(a_)), "down_months": int(len(b_)),
                "lag_up_ann": c_.mean() * 1200, "lag_down_ann": d_.mean() * 1200, "lag_diff_ann": (c_.mean() - d_.mean()) * 1200, "lag_diff_t": w(c_, d_)})
RES = pd.concat([RES, pd.DataFrame(reg)], axis=1)
RES["trackable"] = (np.sign(RES["lag_diff_ann"]) == np.where(RES["expect"] == "+", 1, -1)) & (RES["lag_diff_t"].abs() >= 2)
RES.round(3).to_csv(OUT / "pairs.csv", index=False, encoding="utf-8")

# ── 全表: 五风格 × 全部月频宏观量 × 时滞 (看板用; 不参与假设计数) ──
full = []
for key in MM:
    for s in STY:
        ll = leadlag(Y3[s], DX[key], KS, 5)
        for k in KS:
            r, t, n = ll[k]
            a_, b_ = Y3[s].loc[:"2017"], Y3[s].loc["2018":]
            h1 = hac_corr(a_.values.astype(float), DX[key].shift(-k).reindex(a_.index).values.astype(float))[0]; h2 = hac_corr(b_.values.astype(float), DX[key].shift(-k).reindex(b_.index).values.astype(float))[0]
            full.append({"macro": key, "macro_name": NAME[key], "style": s, "name": CN[s], "k": k, "corr": r, "t": t, "n": n, "same_sign": bool(np.sign(h1) == np.sign(h2) == np.sign(r)) if not (np.isnan(h1) or np.isnan(h2) or np.isnan(r)) else False})
FULL = pd.DataFrame(full)
FULL.round(3).to_csv(OUT / "leadlag_full.csv", index=False, encoding="utf-8")
X.loc["2009-01-31":"2026-11-30"].dropna(how="all").round(3).to_csv(OUT / "macro_monthly.csv", encoding="utf-8")
XQ.loc["2009-03-31":].round(3).to_csv(OUT / "macro_quarterly.csv", encoding="utf-8")

# ── 低波红利的基本面层: 成分的基本面累积 (滚动 12 个月) 对 信贷扩张 ──
P = L.build_cache(); S5, _ = N.five_style(P); E = L.Engine(P)
RETm, DLm, MV, U, entry = P["ret"].values.astype(float), P["dlnpb"].values.astype(float), E.mv, E.univ, P["entry"]
pk = E.picks(S5["lvd"]); fr = []
for k in range(len(P["sig"])):
    p = pk[k]; w = np.sqrt(MV[k, p]); w = w / w.sum(); r = RETm[k, p]; ok = ~np.isnan(r); v = DLm[k, p]; okv = ~np.isnan(v)
    fr.append((entry[k] + pd.offsets.MonthEnd(0), float(np.log1p((r[ok] * w[ok]).sum() / w[ok].sum())) - (float((v[okv] * w[okv]).sum() / w[okv].sum()) if okv.any() else 0.0)))
FUND = pd.Series(dict(fr)).rolling(12).sum() * 100
fund_tab = pd.DataFrame({"低波红利成分的基本面累积 (滚动 12 个月, %)": FUND, "中长期贷款余额同比": X["mlt_loans_yoy"], "银行体系总资产同比": X["bank_assets_yoy"], "社融存量同比": X["tsf_yoy"]}).dropna(subset=["低波红利成分的基本面累积 (滚动 12 个月, %)"])
fund_tab.round(3).to_csv(OUT / "lvd_fundamental_vs_credit.csv", encoding="utf-8")
fund_corr = {c: float(fund_tab.iloc[:, 0].corr(fund_tab[c])) for c in fund_tab.columns[1:]}
fund_corr_yr = {c: float(fund_tab.iloc[::12, 0].corr(fund_tab.iloc[::12][c])) for c in fund_tab.columns[1:]}

# ── 安慰剂的稳健版: 把风格序列循环平移 18–90 个月 (7 次), 看「成立」的平均对数 ──
plc, plc3 = [], []
for sh in range(18, 91, 12):
    r_ = run(pd.DataFrame(np.roll(Y3.values, sh, axis=0), index=Y3.index, columns=Y3.columns), pd.DataFrame(np.roll(LXQ.values, sh // 3, axis=0), index=LXQ.index, columns=LXQ.columns))
    plc.append(int((r_["verdict"] == "成立").sum()))
    plc3.append(int(((r_["verdict"] == "成立") & (r_["best_t"].abs() >= 3)).sum()))
# ── 描述: 信用量在 2018 年之后的子样本 (与通联序列同窗口), 区分「是口径不同」还是「是时期不同」 ──
sub = []
for s in ("lvd", "growth"):
    for key in ("mlt_loans_yoy", "corp_mlt_yoy", "tsf_yoy", "tsf_ex_gov_yoy", "gov_bond_yoy"):
        ll = leadlag(Y3[s].loc["2018-04":], DX[key], KS, 5)
        sub.append({"风格": CN[s], "宏观量": NAME[key], **{f"k={k:+d}": round(ll[k][0], 2) for k in KS}, **{f"t{k:+d}": round(ll[k][1], 1) for k in (1, 3, 6)}})
SUB = pd.DataFrame(sub); SUB.to_csv(OUT / "credit_subsample_2018.csv", index=False, encoding="utf-8")

cnt = RES.groupby("name")["verdict"].value_counts().unstack(fill_value=0).reindex([CN[s] for s in STY]).fillna(0).astype(int)
summ = {"n_pairs": int(len(RES)), "verdict_counts": RES["verdict"].value_counts().to_dict(), "placebo_counts": PLACEBO["verdict"].value_counts().to_dict(), "placebo_shift_established": plc, "placebo_shift_mean": float(np.mean(plc)), "placebo_shift_strict": plc3, "strict_established": int(((RES["verdict"] == "成立") & (RES["best_t"].abs() >= 3)).sum()), "by_style": cnt.to_dict("index"),
        "macro_leads": RES[RES["macro_leads"]][["name", "macro_name"]].to_dict("records"), "trackable": RES[RES["trackable"]][["name", "macro_name", "lag_diff_ann", "lag_diff_t"]].round(2).to_dict("records"),
        "established": RES[RES["verdict"] == "成立"][["name", "logic", "macro_name", "expect", "best_k", "best_r", "best_t", "diff_ann", "diff_t"]].round(2).to_dict("records"),
        "reversed": RES[RES["verdict"] == "反向"][["name", "logic", "macro_name", "expect"]].to_dict("records"), "lvd_fundamental_corr": fund_corr, "lvd_fundamental_corr_nonoverlap": fund_corr_yr,
        "sample": [str(idx[0].date()), str(idx[-1].date()), int(len(idx))], "tsf_unit_factor": tsf_unit}
(OUT / "r9_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 330); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
show = RES[["name", "logic", "macro_name", "expect", "n"] + [c for c in RES.columns if c.startswith("r") and c[1] in "+-"] + ["best_k", "best_t", "verdict", "macro_leads", "diff_ann", "diff_t", "lag_diff_ann", "lag_diff_t"]]
print(show.round(2).to_string(index=False))
print("判定:", summ["verdict_counts"], "| 安慰剂:", summ["placebo_counts"]); print(cnt.to_string())
print("宏观领先:", summ["macro_leads"]); print("可跟踪:", summ["trackable"]); print("低波红利基本面层:", fund_corr, fund_corr_yr)

print("循环平移安慰剂下成立的对数:", plc, "均值", round(float(np.mean(plc)), 1), "| 其中 |t|≥3:", plc3, "| 真实 |t|≥3:", int(((RES["verdict"] == "成立") & (RES["best_t"].abs() >= 3)).sum())); print(SUB.to_string(index=False))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
COL = {"lvd": "#2a78d6", "micro": "#eb6834", "valq": "#1baf7a", "growth": "#eda100", "nation": "#8a5cd6", "big": "#5b6b7f"}
PICK = {"lvd": [("tsf_ex_gov_yoy", -1), ("pmi", -1)], "micro": [("m1_m2", 1), ("idle_share", 1)], "valq": [("house_price", 1), ("confidence", 1)], "growth": [("tsf_ex_gov_yoy", 1), ("semi_yoy", 1)], "nation": [("ppi_yoy", 1), ("global_pmi", 1)], "big": [("m1_m2", -1), ("m1_yoy", -1)]}
z = lambda v: (v - v.mean()) / v.std()  # noqa: E731
EX12 = LX.rolling(12).sum() * 100
fig, axes = plt.subplots(len(STY), 2, figsize=(16, 3.8 * len(STY)), gridspec_kw={"width_ratios": [1.9, 1]})
for i, s in enumerate(STY):
    ax = axes[i, 0]
    y = EX12[s].dropna(); ax.plot(y.index, z(y), color=COL[s], lw=2.4, label=f"{CN[s]}过去 12 个月的超额")
    for (key, sg), ls, cc in zip(PICK[s], ("-", "--"), ("#14181d", "#7a838d")):
        v = X[key].loc["2010-06":END_M].dropna()
        ax.plot(v.index, z(v) * sg, color=cc, lw=1.4, ls=ls, label=NAME[key] + (" (取负)" if sg < 0 else ""))
    ax.axhline(0, color="#b9bec4", lw=0.8); ax.grid(alpha=0.25); ax.legend(fontsize=9, frameon=False, loc="upper left", ncol=3); ax.set_ylim(-3.2, 4.2)
    ax.set_title(f"{CN[s]}: 超额与两个跟踪量 (各自标准化)", fontsize=11, loc="left")
    ax = axes[i, 1]
    g = RES[(RES["style"] == s) & (RES["freq"] == "月")]
    for _, r in g.iterrows():
        v = [r[f"r{k:+d}"] for k in KS]; hit = r["verdict"] == "成立"
        ax.plot(KS, v, color=COL[s] if hit else "#c9cdd2", lw=2.0 if hit else 1.0, marker="o" if hit else None, ms=4, zorder=3 if hit else 1)
        if hit:
            j = int(np.nanargmax(np.abs(v))); ax.annotate(r["macro_name"].replace(" [通联]", "").replace(" (3 月均)", ""), (KS[j], v[j]), textcoords="offset points", xytext=(4, 6 if v[j] > 0 else -12), fontsize=8)
    ax.axhline(0, color="#14181d", lw=0.8); ax.axvline(0, color="#b9bec4", lw=0.8, ls=":"); ax.set_xticks(KS); ax.grid(alpha=0.25); ax.set_ylim(-0.5, 0.5)
    ax.set_title("各时滞的相关 (彩色 = 成立; 灰 = 其余假设)", fontsize=10.5, loc="left")
    if i == 4:
        ax.set_xlabel("← 宏观领先市场 (月)        市场领先宏观 (月) →", fontsize=9.5)
fig.suptitle("宏观到风格的映射: 时序与时滞", fontsize=14, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.98))
fig.savefig(OUT / "macro_mapping.png", dpi=120)

fig, ax = plt.subplots(figsize=(12, 5))
ft = fund_tab.loc["2011":]
ax.plot(ft.index, ft.iloc[:, 0], color=COL["lvd"], lw=2.4, label="低波红利成分的基本面累积 (滚动 12 个月, %)")
ax.plot(ft.index, ft["银行体系总资产同比"], color="#14181d", lw=1.6, label=f"银行体系总资产同比 (相关 {fund_corr['银行体系总资产同比']:+.2f})")
ax.plot(ft.index, ft["中长期贷款余额同比"], color="#7a838d", lw=1.4, ls="--", label=f"中长期贷款余额同比 (相关 {fund_corr['中长期贷款余额同比']:+.2f})")
ax.grid(alpha=0.25); ax.legend(fontsize=9.5, frameon=False, loc="upper right"); ax.set_ylabel("%")
ax.set_title("低波红利的基本面层: 成分的净资产累积跟着银行体系扩表走", fontsize=12, loc="left")
fig.tight_layout(); fig.savefig(OUT / "lvd_fundamental_vs_credit.png", dpi=125)
print("FIG DONE")

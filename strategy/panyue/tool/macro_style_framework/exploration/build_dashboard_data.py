"""看板数据 (宏观与五风格看板): 从各轮已落盘的结果与宏观 matrix 汇成十一份小表, 落 rounds/dashboard/data/。
只汇总与对齐, 不做新的研究计算; 唯一现算的是「风格 × 宏观量」的季度相关 (与 r2e 同一口径, 换成现行五风格的指数) 与国家风格的收益分解 (与总课题 r4 同一算法)。"""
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

R12, R13, R14, R4 = SIM / "rounds" / "r12", SIM / "rounds" / "r13" / "results", SIM / "rounds" / "r14", HERE.parents[1] / "rounds" / "r4" / "results"
#: 延伸模式 (SPEC.4.30; STYLE_LIVE=1): 只有「现在」这几块 (风格相对净值、风格现状、宏观跟踪量及各风格跟踪量的最新值) 读延伸产物; 研究结论各块仍读冻结样本
R13N, R14N = L.PROJ / "rounds" / "r13" / "results", L.PROJ / "rounds" / "r14"
OUT = HERE.parents[1] / ("live/rounds" if L.LIVE else "rounds") / "dashboard" / "data"
OUT.mkdir(parents=True, exist_ok=True)
P = L.build_cache()
S5, _ = N.five_style(P)                                  # 切到五风格 (四风格第三版 + 国家风格)
S5["big"] = pd.read_parquet(R13N / "style_score_big.parquet").reindex(index=P["sig"], columns=P["cols"])   # 大市值 (SPEC.4.66)
STY, CN = list(L.STYLES) + ["big"], {**L.CN, "big": "大市值"}
A = MatrixAdapter()
SW = {801010: "农林牧渔", 801030: "基础化工", 801040: "钢铁", 801050: "有色金属", 801080: "电子", 801110: "家用电器", 801120: "食品饮料", 801130: "纺织服饰", 801140: "轻工制造",
      801150: "医药生物", 801160: "公用事业", 801170: "交通运输", 801180: "房地产", 801200: "商贸零售", 801210: "社会服务", 801230: "综合", 801710: "建筑材料", 801720: "建筑装饰",
      801730: "电力设备", 801740: "国防军工", 801750: "计算机", 801760: "传媒", 801770: "通信", 801780: "银行", 801790: "非银金融", 801880: "汽车", 801890: "机械设备",
      801950: "煤炭", 801960: "石油石化", 801970: "环保", 801980: "美容护理"}
CONSUMER = [801120, 801110, 801150, 801980, 801210, 801200, 801130, 801140, 801880, 801010]


INPUTS = {}


def save(name, df, inputs=""):
    df.to_csv(OUT / f"{name}.csv", index=False, encoding="utf-8")
    INPUTS[name] = inputs
    FRAMES[name] = df
    print(f"{name}: {df.shape}")


FRAMES = {}


# ── 1 风格相对净值 / 2 风格现状 ──
d = pd.read_csv(R13N / "style_index_ret_daily.csv", index_col=0, parse_dates=True).loc["2010-01-01":]
rel = (1 + d[STY]).cumprod().div((1 + d["bench"]).cumprod(), axis=0)
relm = rel.resample("ME").last().dropna()
relm = relm[relm.index <= d.index[-1]]                      # 末尾不足一个月的部分不计
save("style_nav", relm.round(4).reset_index().rename(columns={"index": "date", relm.index.name or "index": "date"}).assign(date=lambda x: x.iloc[:, 0].dt.strftime("%Y-%m-%d")).iloc[:, :1 + len(STY)].set_axis(["date"] + STY, axis=1))
E = L.Engine(P)
sig, cols = P["sig"], P["cols"]
S = {s: S5[s] for s in STY}
pc = pd.read_csv(R14N / "state" / "state_variables_percentile.csv", header=[0, 1], index_col=0)
raw = pd.read_csv(R14N / "state" / "state_variables_monthly.csv", header=[0, 1], index_col=0)
rows = []
ind, MV, U = P["ind"].values, E.mv, E.univ
for s in STY:
    p = E.picks(S[s])[-1]
    w = np.sqrt(MV[-1, p]); w = w / w.sum()
    comp = pd.Series(w).groupby(ind[-1, p]).sum().sort_values(ascending=False)
    c = CN[s]
    rows.append({"style": s, "name": c, "ex1m": (relm[s].iloc[-1] / relm[s].iloc[-2] - 1) * 100, "ex3m": (relm[s].iloc[-1] / relm[s].iloc[-4] - 1) * 100,
                 "ex12m": (relm[s].iloc[-1] / relm[s].iloc[-13] - 1) * 100, "ex_ann": (relm[s].iloc[-1] ** (12 / (len(relm) - 1)) - 1) * 100,
                 **({"pb_mult": float(np.exp(raw[ck]["估值溢价(市净率)"].iloc[-1])), "pb_pct": float(pc[ck]["估值溢价(市净率)"].iloc[-1] * 100), "crowd_pct": float(pc[ck]["成交拥挤度"].iloc[-1] * 100)}
                    if (ck := ("高波低流" if c == "小微" else c)) in raw.columns.get_level_values(0) else {"pb_mult": np.nan, "pb_pct": np.nan, "crowd_pct": np.nan}),   # 状态量是风格子项目第十四轮按五风格算的 (旧名), 大市值没有
                 "top3_share": float(comp.head(3).sum() * 100), "top3": "、".join(SW.get(int(k), str(int(k))) for k in comp.head(3).index),
                 "fin_share": float(comp[[k for k in comp.index if k in (801780, 801790)]].sum() * 100), "consumer_share": float(comp[[k for k in comp.index if k in CONSUMER]].sum() * 100),
                 "n": int(len(p)), "asof": str(relm.index[-1].date()), "signal": str(sig[-1].date())})
NOW = pd.DataFrame(rows)
NOW[["ex1m", "ex3m", "ex12m", "ex_ann", "pb_pct", "crowd_pct", "top3_share", "fin_share", "consumer_share"]] = NOW[["ex1m", "ex3m", "ex12m", "ex_ann", "pb_pct", "crowd_pct", "top3_share", "fin_share", "consumer_share"]].round(1)
NOW["pb_mult"] = NOW["pb_mult"].round(2)
save("style_now", NOW)


# ── 3 宏观跟踪量 / 5 风格 × 宏观量 × 时滞 / 6 每个风格的三个跟踪量 / 假设检验全表 (均来自总课题第九轮, SPEC.4.17) ──
R9 = HERE.parents[1] / "rounds" / "r9" / "results"
R9N = HERE.parents[1] / ("live/rounds" if L.LIVE else "rounds") / "r9" / "results"
Mm = pd.read_csv(R9N / "macro_monthly.csv", index_col=0, parse_dates=True).dropna(how="all")
save("macro_m", Mm.round(2).reset_index().rename(columns={Mm.index.name or "index": "date", "Unnamed: 0": "date"}).assign(date=lambda x: pd.to_datetime(x.iloc[:, 0]).dt.strftime("%Y-%m-%d")))
LK = pd.read_csv(R9 / "leadlag_full.csv")
save("links", LK[["macro", "macro_name", "style", "name", "k", "corr", "t", "same_sign"]].round(2))
PR = pd.read_csv(R9 / "pairs.csv")
r9m = json.load(open(R9 / "r9_summary.json"))


def _lag_text(k):
    k = int(k)
    return "同步" if k == 0 else (f"市场领先 {k} 个月" if k > 0 else f"宏观领先 {-k} 个月")


#: 每个风格固定三个跟踪量 (版式统一): 前两个取该风格假设里证据最强的, 第三个取逻辑上最直接的
TRACK = {"lvd": ["tsf_ex_gov_yoy", "pmi", "bank_assets_yoy"], "micro": ["m1_m2", "idle_share", "excess_liq2"], "valq": ["house_price", "confidence", "cpi_ppi"],
         "growth": ["tsf_ex_gov_yoy", "semi_yoy", "fai_manu_yoy"], "nation": ["ppi_yoy", "global_pmi", "export_delivery_yoy"], "big": ["m1_m2", "m1_yoy", "idle_share"]}
rows = []
for s, keys in TRACK.items():
    for key in keys:
        ser = Mm[key].dropna()
        base = {"style": s, "name": CN[s], "macro": key, "latest": float(ser.iloc[-1]), "latest_date": str(ser.index[-1].date())[:7], "chg12": float(ser.iloc[-1] - ser.iloc[-13])}
        g = PR[(PR["style"] == s) & (PR["macro"] == key)]
        if len(g):
            r = g.iloc[0]
            rows.append({**base, "macro_name": r["macro_name"].replace(" [通联]", ""), "expect": r["expect"], "lag": _lag_text(r["best_k"]), "corr": float(r["best_r"]), "verdict": r["verdict"]})
        else:                                                              # 低波红利的基本面层: 不是超额的假设, 报成分基本面累积与它的水平相关
            rows.append({**base, "macro_name": "银行体系总资产同比", "expect": "+", "lag": "基本面层", "corr": float(r9m["lvd_fundamental_corr"]["银行体系总资产同比"]), "verdict": "成立 (基本面层)"})
save("chain", pd.DataFrame(rows).round(2))
KCOL = ["r-6", "r-3", "r-1", "r+0", "r+1", "r+3", "r+6"]
HY = PR[["name", "logic", "macro_name", "expect", "freq"] + KCOL + ["verdict", "diff_ann", "lag_diff_ann"]].rename(columns={"r-6": "m6", "r-3": "m3", "r-1": "m1", "r+0": "k0", "r+1": "p1", "r+3": "p3", "r+6": "p6"})
HY.insert(0, "id", [f"{a}|{b}" for a, b in zip(PR["style"], PR["macro"])])
save("hypo", HY.round(2))
vc = r9m["verdict_counts"]
save("mapping_summary", pd.DataFrame([{"id": "all", "n_pairs": r9m["n_pairs"], "established": vc.get("成立", 0), "same_dir": vc.get("方向一致", 0), "reversed": vc.get("反向", 0), "unsupported": vc.get("未获支持", 0),
                                       "placebo_mean": round(r9m["placebo_shift_mean"], 1), "placebo_min": min(r9m["placebo_shift_established"]), "placebo_max": max(r9m["placebo_shift_established"]),
                                       "strict": r9m["strict_established"], "placebo_strict_mean": round(float(np.mean(r9m["placebo_shift_strict"])), 1)}]))


# ── 7 解释力时序 (截面 / 宽基滚动) / 8 判据 (新旧口径) ──
xs = pd.read_csv(R14 / "results" / "xs_r2_monthly.csv", index_col=0, parse_dates=True)
ex = pd.DataFrame({"two": xs["两头分开"], "lin": xs["五个得分"], "barra10": xs["Barra 十个"]}).rolling(12).mean().dropna() * 100
save("explain_ts", ex.round(3).reset_index().rename(columns={ex.index.name or "index": "date"}).assign(date=lambda x: pd.to_datetime(x["date"]).dt.strftime("%Y-%m-%d")))
rl = pd.read_csv(R13 / "two_ends_rolling.csv", index_col=0, parse_dates=True)
er = pd.DataFrame({"two": rl["U2 五个风格都两头分开"], "lin": rl["U0 现行: 五个得分"], "barra10": rl["Barra 全部十个"]}).dropna()
save("explain_roll", er.round(3).reset_index().rename(columns={er.index.name or "index": "date"}).assign(date=lambda x: pd.to_datetime(x["date"]).dt.strftime("%Y-%m-%d")))
cr = pd.read_csv(R14 / "results" / "criteria_old_vs_new.csv", dtype=str)
r14 = json.load(open(R14 / "results" / "r14_summary.json"))


def _f(v):
    try:
        return f"{float(v):.3f}"
    except ValueError:
        return str(v)


SC_NAME = ["截面解释力比 (风格 ÷ Barra 十个)", "宽基指数周超额的解释比例 (中位)", "申万一级行业周超额的解释比例 (中位)", "未解释部分的稳定性 (变异系数)", "风格指数月超额两两相关的最大绝对值", "先验行业归属命中", "先验风格阶段命中"]
SC_TH = ["≥ 0.60", "≥ 0.70", "≥ 0.30", "≤ 0.25", "≤ 0.70", "全部命中", "≥ 80%"]
save("scorecard", pd.DataFrame([{"metric": SC_NAME[i], "old": _f(r["五风格 (旧口径)"]), "value": _f(r["五风格 (两头分开)"]), "threshold": SC_TH[i], "pass": "通过" if r["新口径是否通过"] == "True" else "未过"} for i, r in cr.iterrows()]))
hit, tot = (int(x) for x in cr.iloc[6]["五风格 (两头分开)"].split(" ")[0].split("/"))
c_new = {i: cr.iloc[i]["五风格 (两头分开)"] for i in range(7)}
c_old = {i: cr.iloc[i]["五风格 (旧口径)"] for i in range(7)}

# ── 9 收益分解 / 10 证据表 ──
l1 = pd.read_csv(R4 / "l1_decomposition.csv")
RETm, DLm, entry = P["ret"].values.astype(float), P["dlnpb"].values.astype(float), P["entry"]


def _port(k, p, w):
    w = w / w.sum(); r = RETm[k, p]; ok = ~np.isnan(r); v = DLm[k, p]; okv = ~np.isnan(v)
    return float(np.log1p((r[ok] * w[ok]).sum() / w[ok].sum())), (float((v[okv] * w[okv]).sum() / w[okv].sum()) if okv.any() else 0.0)


l1 = l1[l1["组合"] == "全市场"].reset_index(drop=True)                                 # 六个风格都按现行成分现算 (第四轮的表是旧定义; 风格子项目 SPEC.4.49 起成分有规模下限), 只留全市场一行
for s_ in STY:                                                                          # 与第四轮同一算法
    pk = E.picks(S[s_]); rows = []
    for k in range(len(sig)):
        uu = np.flatnonzero(U[k]); a_ = _port(k, uu, np.sqrt(MV[k, uu])); n_ = _port(k, pk[k], np.sqrt(MV[k, pk[k]]))
        rows.append({"date": entry[k] + pd.offsets.MonthEnd(0), "all_ret": a_[0], "all_val": a_[1], "n_ret": n_[0], "n_val": n_[1]})
    Qd = pd.DataFrame(rows).set_index("date").groupby(pd.Grouper(freq="QE")).sum().loc["2010-03-31":"2026-06-30"]; yrs = len(Qd) / 4
    assert abs(Qd["all_ret"].sum() / yrs * 100 - float(l1.loc[l1["组合"] == "全市场", "年化对数收益%"].iloc[0])) < 0.01, "全市场一行与 r4 对不上"
    nr, nv = Qd["n_ret"].sum() / yrs * 100, Qd["n_val"].sum() / yrs * 100; ar, av = Qd["all_ret"].sum() / yrs * 100, Qd["all_val"].sum() / yrs * 100
    l1 = pd.concat([l1, pd.DataFrame([{"组合": CN[s_], "年化对数收益%": nr, "其中估值变动%": nv, "其中基本面累积%": nr - nv, "相对全市场: 收益%": nr - ar, "相对全市场: 估值%": nv - av, "相对全市场: 基本面%": (nr - nv) - (ar - av)}])], ignore_index=True)
save("decomp", l1.rename(columns={"组合": "name", "年化对数收益%": "ret", "其中估值变动%": "val", "其中基本面累积%": "fund", "相对全市场: 收益%": "x_ret", "相对全市场: 估值%": "x_val",
                                  "相对全市场: 基本面%": "x_fund"})[["name", "ret", "val", "fund", "x_ret", "x_val", "x_fund"]].round(1))
r1 = json.load(open(HERE.parents[1] / "rounds" / "r1" / "results" / "r1_summary.json")); r2c = json.load(open(HERE.parents[1] / "rounds" / "r2" / "results" / "r2c_summary.json"))
r4 = json.load(open(R4 / "r4_summary.json")); r8 = json.load(open(R14 / "persistence" / "r8_summary.json")); r9 = json.load(open(R14 / "state" / "r9_summary.json"))
bx = pd.read_csv(R12 / "barra" / "xs_r2_summary.csv").set_index("组")
l2 = pd.read_csv(R4 / "l2_valuation_vs_liquidity.csv"); l2v = l2[(l2["对象"] == "估值变动") & (l2["k"] == 1)].set_index("指标")
l4 = pd.read_csv(R4 / "l4_size_amplification.csv"); l3 = pd.read_csv(R4 / "l3_idle_vs_growth.csv")
lvd_bank = pd.read_csv(R12 / "results" / "lvd_bank_share_monthly.csv", index_col=0, parse_dates=True)
h2, h2s, h3, h5 = r1["H2"]["leadlag"]["odc_assets_yoy|full"], r1["H2"]["subsample"], r1["H3"]["profit~exports|full"], r2c["H5"]["三者联合"]
dm = l1.set_index("组合")
cm = r8["B_截面动量"]
now = NOW.set_index("style")
r6c = json.load(open(HERE.parents[1] / "rounds" / "r6" / "results" / "r6_summary.json"))["candidates"][0]
r7e = json.load(open(HERE.parents[1] / "rounds" / "r7" / "results" / "r7_summary.json"))["eval"][1]
lab = json.load(open(HERE.parents[1] / "rounds" / "r8" / "labels_five" / "r3_summary.json"))
t2 = pd.read_csv(R13 / "two_ends_all_styles.csv", index_col=0)
ends_max = float(pd.read_csv(R13 / "two_ends_by_style.csv", index_col=0)[["两头周收益相关: 2013–2023", "两头周收益相关: 2024 之后"]].values.max())
_pr = lambda s_, k_, col: float(PR[(PR["style"] == s_) & (PR["macro"] == k_)][col].iloc[0])  # noqa: E731
cons_avg = float(pd.read_csv(R12 / "results" / "cashflow_candidates_eval.csv").set_index("版本").loc["只加 自由现金流占总资产", "价值里消费类占比%"])
_rot = pd.read_csv(HERE.parents[1] / "live" / "rounds" / "r36" / "results" / "rotation_table.csv").query("风格范围 == '六风格' and 规则 != '等权'")   # 第三十六轮只在延伸样本上做
EV = [
    ("宏观假设", "H1 消费是增长的结果", "部分成立", f"消费与名义 GDP 同季相关 {r1['H1']['leadlag_quarterly']['nominal_gdp_yoy|full']['corr_lag0']:.2f}, 没有领先关系", "总课题 第一轮"),
    ("宏观假设", "H2 银行体系扩表领先名义增长", "成立, 2017 年后变弱", f"领先 {h2['best_lead_quarters']} 个季度相关 {h2['corr_at_best']:.2f}; 2017 年后 {h2s['odc_assets_yoy|2017-2026']['corr_at_best']:.2f}", "总课题 第一轮"),
    ("宏观假设", "H2′ 大行扩表与增长不是线性关系", "成立", f"大型银行 2017 年后与名义增长同季相关 {h2s['large_banks_yoy|2017-2026']['corr_lag0']:.2f} (逆周期)", "总课题 第一、二轮"),
    ("宏观假设", "H3 出口是企业盈利的来源", "成立", f"工业利润对出口: 解释比例 {h3['r2']:.2f}, t {h3['t']['exports_ytd_yoy']:.1f}", "总课题 第一轮"),
    ("宏观假设", "H5 名义增长由多种驱动共同解释", "成立", f"扩表 + 出口 + 社零 联合解释比例 {h5['r2']:.2f}", "总课题 第二轮"),
    ("风格映射", "低波红利 = 国家资产负债表扩张的载体", "成立 (长周期)", f"成分里银行占 {lvd_bank['银行权重%'].iloc[-12:].mean():.0f}% (全市场 {lvd_bank['银行在全市场的权重%'].iloc[-12:].mean():.0f}%), "
     f"{int(lvd_bank['银行只数'].iloc[-1])}/{int(lvd_bank['全市场银行只数'].iloc[-1])} 家银行入选; 收益里基本面累积年化 {dm.loc['低波红利', '其中基本面累积%']:.1f}%", "风格子项目 第三、十二轮"),
    ("风格映射", "小微 = 货币活化定价", "成立", f"相对估值对后一季 M1 减 M2 剪刀差 {l2v.loc['M1减M2剪刀差', 'corr']:+.2f} (t {l2v.loc['M1减M2剪刀差', 't']:.1f}); 年化 {dm.loc['小微', '年化对数收益%']:.1f}% 里估值占 {dm.loc['小微', '其中估值变动%']:.1f}%", "总课题 第四轮"),
    ("风格映射", "小微的流动性是资金空转, 不对应增长", "成立", f"资金空转领先名义 GDP 3 季的相关 {float(l3[(l3['指标'].str.startswith('资金空转')) & (l3['领先季度数'] == 3)]['年变化相关'].iloc[0]):+.2f}; "
     f"进实体的信用 {float(l3[(l3['指标'].str.startswith('进实体')) & (l3['领先季度数'] == 3)]['年变化相关'].iloc[0]):+.2f}", "总课题 第四轮"),
    ("风格映射", "规模小使资金的作用被放大", "成立", f"流通市值十组的敏感度与组序秩相关 {float(l4['系数与组序的秩相关'].iloc[0]):+.2f}; 小微成分只占全市场流通市值 {r4['share']['高波低流成分流通市值占全市场%']:.1f}%", "总课题 第四轮"),
    ("风格映射", "小微受益于出口", "不成立", "出口同比对其超额、估值、基本面均不为正", "总课题 第四轮"),
    ("风格映射", "价值 = 消费的经济属性", "身份成立, 宏观联系未获支持", f"成分里消费类行业样本外平均占 {cons_avg:.0f}% (全市场约 27%), 最新一期 {now.loc['valq', 'consumer_share']:.0f}%; 金融业不参与; 相对全市场的超额来自基本面 ({dm.loc['价值', '相对全市场: 基本面%']:+.1f}%/年), 估值是拖累 ({dm.loc['价值', '相对全市场: 估值%']:+.1f}%/年)", "风格子项目 第十一、十二轮"),
    ("风格映射", "成长 = 资产负债表扩张", "身份成立, 宏观联系未获支持", f"相对全市场的超额来自基本面 ({dm.loc['成长', '相对全市场: 基本面%']:+.1f}%/年), 持有期内估值回落 ({dm.loc['成长', '相对全市场: 估值%']:+.1f}%/年)", "总课题 第四轮"),
    ("风格映射", "出口需要一个风格来承接", "设国家风格, 不设出口风格", f"境外收入占比组合 {r6c['四风格对它的解释比例']:.0%} 被四风格解释; 国家风格 (制造业内: 境外收入规模 + 占用上下游资金两项) 只有 {r7e['四风格解释比例']:.0%}", "总课题 第五至七轮"),
    ("风格映射", "国家风格 = 制造业基础设施的对外表现", "身份成立, 与出口的季度联系未获支持", f"先验阶段 (2018 贸易摩擦 / 2020–21 出口高增 / 2023–24 出海) 超额 {r7e['先验阶段(2018 / 2020–21 / 2023–24)%']}%, 三段方向都对; 超额对后一季出口的相关 {r7e['对出口: 市场领先一季']:+.2f}", "总课题 第七轮, 风格子项目 第十三轮"),
    ("宏观映射", "小微跟随货币活化, 市场领先约 3 个月", "成立", f"对 M1 减 M2 的相关 {_pr('micro', 'm1_m2', 'r+3'):+.2f}、M1 同比 {_pr('micro', 'm1_yoy', 'r+3'):+.2f}、资金空转占比 {_pr('micro', 'idle_share', 'r+3'):+.2f} (市场领先 3 个月)", "总课题 第九轮"),
    ("宏观映射", "私人部门信用扩张时低波红利落后、成长占优", "成立 (2018 年起的样本)", f"对社融剔除政府债同比: 低波红利 {_pr('lvd', 'tsf_ex_gov_yoy', 'r+1'):+.2f} (市场领先 1 个月), 成长 {_pr('growth', 'tsf_ex_gov_yoy', 'r+6'):+.2f} (市场领先 6 个月); 全样本的中长期贷款余额同比对低波红利 {_pr('lvd', 'mlt_loans_yoy', 'r+1'):+.2f}", "总课题 第九轮"),
    ("宏观映射", "低波红利成分的净资产累积跟随银行体系扩表", "成立 (基本面层)", f"成分基本面累积 (滚动 12 个月) 与银行体系总资产同比的相关 {r9m['lvd_fundamental_corr']['银行体系总资产同比']:+.2f}, 每 12 个月取一个点 {r9m['lvd_fundamental_corr_nonoverlap']['银行体系总资产同比']:+.2f}", "总课题 第九轮"),
    ("宏观映射", "国家风格跟随工业品价格与全球制造业景气", "成立", f"对 PPI 同比 {_pr('nation', 'ppi_yoy', 'r+1'):+.2f} (市场领先 1 个月)、全球制造业 PMI {_pr('nation', 'global_pmi', 'r+0'):+.2f} (同步)、进口同比 {_pr('nation', 'imports_yoy', 'r+1'):+.2f}; 出口交货值上行期之后一个月年化多 {_pr('nation', 'export_delivery_yoy', 'lag_diff_ann'):.1f}%", "总课题 第九轮"),
    ("宏观映射", "价值跟随终端需求、房价与收入", "未获支持", f"12 个宏观量里只有消费者信心成立 ({_pr('valq', 'confidence', 'r+6'):+.2f}, 市场领先 6 个月); 70 城房价同比各时滞都是正的但不显著 ({_pr('valq', 'house_price', 'r+3'):+.2f})", "总课题 第九轮"),
    ("宏观映射", "50 对假设整体上高于纯运气", "证据有限", f"成立 {vc.get('成立', 0)} 对; 把风格序列在时间上平移后的对照平均 {r9m['placebo_shift_mean']:.1f} 对 ({min(r9m['placebo_shift_established'])}–{max(r9m['placebo_shift_established'])}); |t| ≥ 3 的 {r9m['strict_established']} 对, 对照平均 {float(np.mean(r9m['placebo_shift_strict'])):.1f} 对", "总课题 第九轮"),
    ("风格设计", "四个风格好于 Barra 里最贴近的四个", "成立", f"截面解释比例 {bx.loc['四风格', '截面解释比例(月均)'] * 100:.2f}% 对 {bx.loc['B 逐一匹配四个', '截面解释比例(月均)'] * 100:.2f}% (t {bx.loc['B 逐一匹配四个', '差值t']:.1f})", "风格子项目 第十二轮"),
    ("风格设计", "风格的这一头与反面一头不是镜像, 应分开解释", "成立", f"五个风格两头的周收益相关最高 {ends_max:+.2f}; 分开后宽基解释比例 2024 年之后 {t2.loc['U0 现行: 五个得分', '宽基: 2024 之后']:.2f} → {t2.loc['U2 五个风格都两头分开', '宽基: 2024 之后']:.2f} (Barra 十个 {t2.loc['Barra 全部十个', '宽基: 2024 之后']:.2f}), 2013–2023 年 {t2.loc['U0 现行: 五个得分', '宽基: 2013–2023']:.2f} → {t2.loc['U2 五个风格都两头分开', '宽基: 2013–2023']:.2f} (Barra 十个 {t2.loc['Barra 全部十个', '宽基: 2013–2023']:.2f})", "风格子项目 第十三轮"),
    ("风格设计", "五个风格对市场有足够的解释力", "成立", f"两头分开后截面解释力是 Barra 十个的 {float(c_new[0]):.0%} (只用五个得分时 {float(c_old[0]):.0%}); 宽基 {float(c_new[1]):.2f}, 行业 {float(c_new[2]):.2f} (只用五条风格指数时 {float(c_old[1]):.2f} / {float(c_old[2]):.2f})", "风格子项目 第十四轮"),
    ("风格设计", "七项事前判据", f"部分通过 ({r14['n_pass_new']}/7)", f"未过的两项: 低波红利与成长的月超额相关 {r14['pair_corr_five_index']['低波红利×成长']:+.2f} (门槛 0.70); 行业归属 {c_new[5]} (机械设备落在小微, 家用电器落在国家风格)", "风格子项目 第十四轮"),
    ("风格设计", "经得住先验的风格阶段", "成立", f"先验阶段断言命中 {hit}/{tot}", "风格子项目 第十四轮"),
    ("风格设计", "风格强弱会延续", "成立 (1 个月与 12 个月)", f"五风格里按过去 1 个月强弱: 强减弱年化 {cm['1月']['强减弱_年化%']:.1f}% (t {cm['1月']['强减弱_t']:.2f}); 按过去 12 个月 {cm['12月']['强减弱_年化%']:.1f}% (t {cm['12月']['强减弱_t']:.2f})", "风格子项目 第十四轮"),
    ("风格设计", "按过去强弱选下个月持有的风格 (六风格轮动, 数据延长后)", "不成立",
     f"六风格 {len(_rot)} 条规则无一按事前判据成立; 对等权 t 最高 {_rot['对等权t'].max():.2f}, 对同平均持仓的静态组合 t 最高 {_rot['对静态t'].max():.2f}; 多出的收益来自长期多配小微与成长, 不是择时", "总课题 第三十六轮"),
    ("风格设计", "状态量 (估值、拥挤、集中度等) 能预测风格", "不成立", f"五风格 {r9['n_tests']} 个检验 {r9['n_sig']} 个显著, 纯运气约 {r9['luck']} 个", "风格子项目 第十四轮"),
    ("因子标签", "因子在所属风格顺风时更有效", "成立", f"{lab['conditional_oos']['n']} 个因子里 {lab['conditional_oos']['share_diff_positive']:.0%} 顺风时更好, {lab['conditional_oos']['share_t_ge_2']:.0%} 显著 (纯运气 {lab['conditional_oos']['luck_baseline_t_ge_2']:.1%})", "总课题 第八轮"),
    ("因子标签", "国家风格能给因子打标签", "不成立", f"{lab['factors']['labelled']} 个因子里以国家风格为主导的 {lab['explain']['dominant_counts'].get('国家', 0)} 个 (小微 {lab['explain']['dominant_counts']['高波低流']}、成长 {lab['explain']['dominant_counts']['成长']}、低波红利 {lab['explain']['dominant_counts']['低波红利']}、价值 {lab['explain']['dominant_counts']['价值']})", "总课题 第八轮"),
]
save("evidence", pd.DataFrame(EV, columns=["layer", "claim", "verdict", "numbers", "source"]))
(OUT / "_built.json").write_text(json.dumps({"asof_style": NOW["asof"].iloc[0], "asof_macro": str(Mm.index[-1].date()), "files": sorted(p.name for p in OUT.glob("*.csv"))}, ensure_ascii=False, indent=1), encoding="utf-8")
SRC_NOTE = {"style_nav": "风格子项目 rounds/r13/results/style_index_ret_daily.csv", "style_now": "同上 + rounds/r14/state/ 状态量 + 最新一期成分",
            "macro_m": "总课题 rounds/r9/results/macro_monthly.csv (宏观 matrix: 信贷、经济活动、工业利润、银行体系资产负债表、国债收益率、SHIBOR; 社融里的政府债来自通联)",
            "links": "总课题 rounds/r9/results/leadlag_full.csv", "chain": "总课题 rounds/r9/results/pairs.csv + 宏观量最新值", "hypo": "总课题 rounds/r9/results/pairs.csv",
            "mapping_summary": "总课题 rounds/r9/results/r9_summary.json", "explain_ts": "风格子项目 rounds/r14/results/xs_r2_monthly.csv",
            "explain_roll": "风格子项目 rounds/r13/results/two_ends_rolling.csv", "scorecard": "风格子项目 rounds/r14/results/criteria_old_vs_new.csv",
            "decomp": "总课题 rounds/r4/results/l1_decomposition.csv + 国家风格一行 (本脚本按同一算法现算)", "evidence": "各轮汇总结果 (总课题 r1 / r2 / r4 / r6 / r7 / r8 / r9, 风格子项目 r12 / r13 / r14)"}
for nm, df in FRAMES.items():
    rows_ = json.loads(df.to_json(orient="records", force_ascii=False))
    meta = [{"label": "生成脚本", "value": "strategy/panyue/tool/macro_style_framework/exploration/build_dashboard_data.py"}, {"label": "输入", "value": SRC_NOTE[nm]},
            {"label": "风格数据截至", "value": NOW["asof"].iloc[0]}, {"label": "宏观数据截至", "value": str(Mm.index[-1].date())}]
    if L.LIVE and nm in ("style_nav", "style_now"):
        meta.append({"label": "延伸说明", "value": "2026 年 6 月及之后为延伸样本 (按已定版的规则走到最新, 不改定义): 流通市值与市净率自 2026-06-25、Barra 暴露自 2026-08-18、"
                                                  "一致预期自 2026-09-11 起由米筐接替; 预期股息率、散户交易占比两个特征自 2026 年 7 月末起无数据, 所在风格按其余特征归一。研究结论仍以 2026 年 5 月前的冻结样本为准。"})
    (OUT / f"{nm}.json").write_text(json.dumps({"rows": rows_, "meta": meta}, ensure_ascii=False), encoding="utf-8")
print("DONE")

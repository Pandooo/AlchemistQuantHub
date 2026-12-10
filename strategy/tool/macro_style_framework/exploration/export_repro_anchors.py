"""复现手册 (REPRO_MANUAL.md) 的对账锚点导出: 只读延伸样本的既有产物, 不重算任何研究结果。
输出 live/rounds/repro_anchors/ (数据文件, 不入版本): 每层一组参考产出, 供内部复现逐层对账。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/export_repro_anchors.py"""
from __future__ import annotations

import json
import pickle
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import port_lib as PL  # noqa: E402
from port_lib import CN, STY  # noqa: E402

L = PL.L
assert L.LIVE, "须在延伸模式下运行 (STYLE_LIVE=1)"
SIMR = PL.SIMR                                                                         # 风格子项目延伸产物 rounds/
OUT = PL.ROUNDS / "repro_anchors"; OUT.mkdir(parents=True, exist_ok=True)
C = PL.Ctx(); P = C.P; sig, cols = P["sig"], P["cols"]
SAMPLE = [pd.Timestamp(d) for d in ("2015-06-30", "2020-12-31", "2026-06-30")]
KS = [int(np.flatnonzero(sig == d)[0]) for d in SAMPLE]
MAN = {}


def save(df: pd.DataFrame, name: str, note: str):
    f = OUT / name
    (df.to_parquet(f) if name.endswith(".parquet") else df.to_csv(f, encoding="utf-8"))
    MAN[name] = {"说明": note, "行数": int(len(df)), "列数": int(df.shape[1])}
    print(f"{name}: {df.shape}", flush=True)


# ── 0 日历与股票范围 ──
pool = L.pick_pool(P["univ"].values, P["mv"].values.astype("float64"))
cal = pd.DataFrame({"换仓日(次月首个交易日)": P["entry"], "了结日": P["exit"], "可投只数": P["univ"].sum(axis=1).values, "可选池只数": pool.sum(axis=1)}, index=sig)
cal["可选池门槛流通市值(亿)"] = [float(np.nanmin(np.where(pool[k], P["mv"].values[k], np.nan)) / 1e8) for k in range(len(sig))]
save(cal, "00_calendar_universe.csv", "每个信号月末: 换仓日、了结日、可投股票只数、风格指数可选池只数与门槛")
U = pd.DataFrame(P["univ"].values[KS], index=SAMPLE, columns=cols).astype("int8").T
save(U.rename(columns=lambda d: d.strftime("%Y-%m-%d")), "01_universe_sample.parquet", "抽样月末的可投股票 (1 = 在范围内), 行 = 股票代码")

# ── 1 特征原始值 (抽样月末) ──
import pool as POOL  # noqa: E402  (风格子项目的特征池定义)
# 价值风格的现行池 (= 风格子项目 value_lib.POOL_V3; 直接 import 会运行它的研究代码, 这里按同一规则写出): 第七轮的 14 个, 类现金资产占比换成更正版,
# 去掉 净利润现金含量 / 收入波动 / 总资产五年增速 / 占用上下游资金, 再加 自由现金流占总资产
VALQ_POOL = [("V13n" if k == "V13" else k) for k in POOL.POOL_ADOPTED["valq"] if k not in ("V5", "V6", "V10", "V11")] + ["V16"]
L.DESC_CN["V13n"], L.DESC_SIGN["V13n"] = "类现金资产占比(更正: 货币资金÷总资产)", 1

D = dict(P["D"]); D["M3"] = D["L2"]
DN = pickle.loads((SIMR / "r11" / "results" / "new_descriptors.pkl").read_bytes())
NF = pickle.loads((SIMR / "r13" / "cache" / "nation_features.pkl").read_bytes())
keys = {"lvd": POOL.POOL_ADOPTED["lvd"], "micro": POOL.POOL_ADOPTED["micro"], "valq": VALQ_POOL, "growth": POOL.POOL_ADOPTED["growth"]}
rows = []
for s, ks in keys.items():
    for k in ks:
        X = DN[k] if k in DN else D[k]
        for d, kk in zip(SAMPLE, KS):
            v = X.values[kk] if hasattr(X, "values") else X[kk]
            rows.append(pd.Series(v, index=cols, name=(d.strftime("%Y-%m-%d"), CN[s], k, L.DESC_CN.get(k, k), int(L.DESC_SIGN.get(k, 0)))))
for k, nm in {"N1": "境外收入规模", "N2": "占用上下游资金净额", "N3": "占用上下游资金占收入"}.items():
    for d, kk in zip(SAMPLE, KS):
        rows.append(pd.Series(NF[k][kk], index=cols, name=(d.strftime("%Y-%m-%d"), "国家", k, nm, 1)))
FT = pd.DataFrame(rows); FT.index = pd.MultiIndex.from_tuples(FT.index, names=["月末", "风格", "特征编号", "特征", "方向"])
FT = FT.T.astype("float32"); FT.columns = ["|".join(map(str, c)) for c in FT.columns]
save(FT, "10_features_raw_sample.parquet", "抽样月末各特征的原始值 (去极值与标准化之前); 列名 = 月末|风格|编号|特征|方向")

# ── 2 特征权重 (逐月) 与风格得分 ──
shutil.copyfile(SIMR / "r13" / "results" / "feature_weights_monthly.csv", OUT / "20_feature_weights_monthly.csv")
MAN["20_feature_weights_monthly.csv"] = {"说明": "每月各风格内各特征的权重 (过去 36 个月截面解释力滚动; 国家风格三项各 1/3; 大市值只有流通市值一项)"}
SC = pd.concat({CN[s]: pd.DataFrame(C.S5[s].values[KS], index=[d.strftime("%Y-%m-%d") for d in SAMPLE], columns=cols).T for s in STY}, axis=1)
SC.columns = ["|".join(c) for c in SC.columns]
save(SC.astype("float32"), "21_style_scores_sample.parquet", "抽样月末六个风格的得分 (范围内均值 0、标准差 1, 范围内缺失记 0); 列名 = 风格|月末")
xs = []
for k in range(len(sig)):
    m = P["univ"].values[k]
    for s in STY:
        v = C.S5[s].values[k][m]
        xs.append({"月末": sig[k], "风格": CN[s], "有值只数": int((~np.isnan(v)).sum()), "非零只数": int((np.nan_to_num(v) != 0).sum()), "均值": float(np.nanmean(v)), "标准差": float(np.nanstd(v)),
                   "最大": float(np.nanmax(v)), "前10%分位": float(np.nanquantile(v, 0.9))})
save(pd.DataFrame(xs).set_index("月末"), "22_style_scores_monthly_summary.csv", "每月各风格得分的截面统计 (逐月核对用)")

# ── 3 风格指数 ──
shutil.copyfile(SIMR / "r13" / "results" / "style_index_ret_daily.csv", OUT / "30_style_index_ret_daily.csv")
MAN["30_style_index_ret_daily.csv"] = {"说明": "六条风格指数与基准 (中证全指全收益) 的日收益; 2026-11-25 起为加规模下限的版本"}
E = C.E; rows = []
for s in STY:
    pk = E.picks(C.S5[s])
    for d, kk in zip(SAMPLE + [sig[-1]], KS + [len(sig) - 1]):
        p = pk[kk]; w = np.sqrt(P["mv"].values[kk, p].astype(float)); w = w / w.sum()
        rows += [{"月末": d.strftime("%Y-%m-%d"), "风格": CN[s], "股票": str(cols[j]), "权重": float(wi)} for j, wi in zip(p, w)]
save(pd.DataFrame(rows), "31_style_index_constituents_sample.csv", "抽样月末与最新月末的风格指数成分与权重 (流通市值平方根加权)")

# ── 4 因子库: 全市场月度秩相关, 与全 A 选的入选因子 ──
meta = pd.read_parquet(L.ROOT / ".data" / "cache" / "panyue_macro_factor_monthend_live" / "meta.parquet").sort_index()
IC = np.load(PL.ROUNDS / "r17" / "results" / "factor_monthly.npz")["IC"]
save(pd.DataFrame(IC.T, index=sig[:IC.shape[1]], columns=meta["code"].values).astype("float32"), "40_factor_ic_fullmarket.parquet",
     "每个标准因子在全市场可投股票上的月度秩相关 (月末排序分位 对 持有期收益), 行 = 信号月末")
d0 = pickle.loads((PL.ROUNDS / "r26" / "cache" / "v4_全市场_all.pkl").read_bytes())
codes = meta["code"].values; rows = []
for t, st in d0["sets"].items():
    f, w = st["全A选"]
    rows += [{"月末": sig[t].strftime("%Y-%m-%d"), "因子": str(codes[i]), "权重(带方向)": float(wi)} for i, wi in zip(f, w)]
save(pd.DataFrame(rows), "41_factor_selection_fullmarket.csv", "每月全 A 选的入选因子与权重 (最大化信息比率配权; 负权重 = 反向使用); 风格增强在所有域都用这一套")

# ── 5 域内模型 ──
AM = pd.read_csv(PL.ROUNDS / "r28" / "results" / "alloc_monthly_net.csv", index_col=0, parse_dates=True)
BROAD = ["沪深300", "中证500", "中证800", "中证1000", "中证2000", "全市场"]
long, hold, keeps = [], [], []
for nm in dict.fromkeys(c.split("|")[0] for c in AM.columns):
    d = pickle.loads((PL.ROUNDS / "r26" / "cache" / f"v4_{nm}_{'all' if nm in BROAD else 0.2}.pkl").read_bytes())
    enh = d["enh_net"][d["sel"]]; res = d["alpha_net"][d["sel_resid"]]
    df = enh.add_prefix("风格增强:").assign(**{"残差增强": res, "域基准": d["bench_net"], "现行等权": AM[f"{nm}|等权"].reindex(enh.index)})
    df = df.assign(域=nm, 持有只数=d["N"]).reset_index(names="信号月末"); long.append(df)
    kp = d["keep"].astype(int).assign(域=nm).reset_index(names="信号月末"); keeps.append(kp)
    for s, lst in d["latest_enh"].items():
        hold += [{"域": nm, "组合": f"风格增强:{s}", "股票": c} for c in lst]
    hold += [{"域": nm, "组合": "残差增强", "股票": c} for c in d["latest_alpha"]]
save(pd.concat(long, ignore_index=True), "50_domain_monthly_net.csv", "18 个域每月各组合的持有期净收益 (扣费后): 各风格增强 (只在保留的月份有值)、残差增强、域基准、现行等权")
save(pd.concat(keeps, ignore_index=True), "51_domain_keep_styles.csv", "各域每月保留的风格 (1 = 保留); 宽基域六个风格全保留")
save(pd.DataFrame(hold), "52_domain_latest_holdings.csv", f"各域最新月末 ({sig[-1].date()} 前最近一个可用的月末) 各组合的持仓")
for f in ("domain_style_ew_metrics.csv", "domain_style_sleeves_metrics.csv"):
    shutil.copyfile(PL.ROUNDS / "views" / "domain_style_ew" / f, OUT / f"53_{f}"); MAN[f"53_{f}"] = {"说明": "各域汇总指标 (年化、超额、信息比率、相对回撤等)"}

(OUT / "MANIFEST.json").write_text(json.dumps({"样本": [str(sig[0].date()), str(sig[-1].date())], "抽样月末": [d.strftime("%Y-%m-%d") for d in SAMPLE], "文件": MAN},
                                              ensure_ascii=False, indent=1), encoding="utf-8")
print("DONE", OUT, sum(p.stat().st_size for p in OUT.iterdir()) / 1e6, "MB")

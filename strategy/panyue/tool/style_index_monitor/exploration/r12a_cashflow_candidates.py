"""r12 之一 (SPEC.4.30): 价值剔除金融业之后, 现金流指标的入池检验与入池后的整体评估。
基准 = 纠错 + 归属复核 + 剔除金融业 (10 个特征); 其余三个风格固定为第七轮采用版。"""
from __future__ import annotations

import json
import pickle
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import value_lib as V  # noqa: E402

from quant_core.matrix import MatrixAdapter  # noqa: E402

L, E, K0, T, sig, cols, U, MV, ind, univ, RET, WT, STY, CN, SV = V.L, V.E, V.K0, V.T, V.sig, V.cols, V.U, V.MV, V.ind, V.univ, V.RET, V.WT, V.STY, V.CN, V.SV
OUT = L.PROJ / "rounds" / "r12" / "results"
OUT.mkdir(parents=True, exist_ok=True)
L.DESC_CN.update({"V21": "经营现金流占总资产", "V22": "利润未变成现金的部分"}); L.DESC_SIGN.update({"V21": 1, "V22": -1})


def build_cf():
    f = OUT / "cashflow_descriptors.pkl"
    if f.exists():
        return pickle.loads(f.read_bytes())
    a = MatrixAdapter()
    src = {"cfo": "gild_cn_eq_stock_fininfo_cf_pit_netoperatecashflow", "np": "ricequant_cn_eq_stock_fin_is_all_net_profit", "ta": "ricequant_cn_eq_stock_fin_bs_all_total_assets"}
    A = {k: L._AsOf(a, n, cols) for k, n in src.items()}
    out = {"V21": [], "V22": []}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for T_ in sig:
            C = {k: s.advance(T_) for k, s in A.items()}
            g = int(np.flatnonzero((~np.isnan(C["ta"])).any(axis=1)).max())
            rows6 = list(range(g - 5, g + 1))
            ta = np.where(C["ta"][rows6] > 0, C["ta"][rows6], np.nan)
            cfo, npf = L._ttm_rows(C["cfo"], rows6), L._ttm_rows(C["np"], rows6)
            out["V21"].append(L._lastvalid(cfo / ta)); out["V22"].append(L._lastvalid((npf - cfo) / ta))
    D = {k: pd.DataFrame(np.array(v, dtype="float32"), index=sig, columns=cols).replace([np.inf, -np.inf], np.nan) for k, v in out.items()}
    f.write_bytes(pickle.dumps(D, protocol=4))
    return D


V.DN.update(build_cf())
NOFIN, POOL = V.NOFIN, list(V.POOL3)
rows = [V.evaluate("基准: 纠错+归属复核+剔除金融业", POOL, NOFIN)]
base = rows[0]
vb = V.SERIES[base["版本"]]["score"].values.astype(float)
XS4 = np.stack([vb if s == "valq" else SV[s] for s in STY], axis=2)
zroe = V.zmat("V1", NOFIN)


def split(v, g):
    s = pd.Series(v); m = s.groupby(g).transform("mean").values
    return v - m, m


study = []
for k in ("V16", "V22", "V21", "V5"):
    z = V.zmat(k, NOFIN)
    corr = {s: V.xcorr(z, vb if s == "valq" else SV[s]) for s in STY}
    r1, inc, inc_b, inc_w, cw, share = [], [], [], [], [], []
    for t in range(K0, T):
        ok = U[t] & ~np.isnan(RET[t]) & ~np.isnan(z[t]) & ~np.isnan(XS4[t]).any(axis=1) & ~np.isnan(ind[t])
        if ok.sum() < 50:                                  # 延伸模式下某个指标的来源停更时该月无值 (SPEC.4.45); 冻结样本内不触发
            continue
        y, w, one = RET[t][ok], WT[t][ok], np.ones((int(ok.sum()), 1))
        within, between = split(z[t][ok], ind[t][ok])
        b0 = V.wls(y, np.hstack([one, XS4[t][ok]]), w)[1]
        r1.append(V.wls(y, np.hstack([one, z[t][ok][:, None]]), w)[1])
        inc.append(V.wls(y, np.hstack([one, XS4[t][ok], z[t][ok][:, None]]), w)[1] - b0)
        inc_b.append(V.wls(y, np.hstack([one, XS4[t][ok], between[:, None]]), w)[1] - b0)
        inc_w.append(V.wls(y, np.hstack([one, XS4[t][ok], within[:, None]]), w)[1] - b0)
        share.append(1 - within.var() / z[t][ok].var())
        m = ~np.isnan(zroe[t][ok])
        cw.append(np.corrcoef(split(z[t][ok][m], ind[t][ok][m])[0], split(zroe[t][ok][m], ind[t][ok][m])[0])[0, 1])
    own, other = corr["valq"], max(v for s, v in corr.items() if s != "valq")
    cov = float((~np.isnan(V.raw_of(k).where(NOFIN).values[-12]) & NOFIN.values[-12]).sum() / NOFIN.values[-12].sum())
    study.append({"编号": k, "指标": L.DESC_CN[k], "方向": "+" if L.DESC_SIGN[k] > 0 else "−", "覆盖率(最近)": cov, **{f"与{CN[s]}得分相关": v for s, v in corr.items()},
                  "归属成立": bool(own > 0 and own > other), "行业差异占截面方差": float(np.mean(share)), "同行业内与ROE的相关": float(np.mean(cw)),
                  "单独解释比例%": float(np.mean(r1) * 100), "增量%": float(np.mean(inc) * 100), "增量%: 行业均值部分": float(np.mean(inc_b) * 100),
                  "增量%: 同行业内部分": float(np.mean(inc_w) * 100), "是公司特征": bool(np.mean(inc_w) >= np.mean(inc_b))})
STUDY = pd.DataFrame(study)
STUDY.round(4).to_csv(OUT / "cashflow_feature_study.csv", index=False, encoding="utf-8")
pd.set_option("display.width", 320); pd.set_option("display.max_columns", 40); pd.set_option("display.max_colwidth", 120)
print("[现金流指标入池检验]\n", STUDY.round(3).T.to_string(), flush=True)
st = STUDY.set_index("编号")
adm = [k for k in ("V16", "V22") if bool(st.at[k, "归属成立"]) and bool(st.at[k, "是公司特征"])]
print("\n入池:", [L.DESC_CN[k] for k in adm], flush=True)
for k in ("V16", "V22", "V21", "V5"):
    rows.append(V.evaluate(f"只加 {L.DESC_CN[k]}" + (" (参考)" if k in ("V21", "V5") else ""), POOL + [k], NOFIN))
# SPEC.4.32 用户裁定: 加入自由现金流占总资产 (登记的第二项检验设计有误, 不作为否决依据); 按规则的结果仍记在 adm 里
FINAL_POOL = list(V.POOL_V3)
final_name = f"只加 {L.DESC_CN['V16']}"
bank_only = univ & ~pd.DataFrame(ind == 801780, index=sig, columns=cols)
rows.append(V.evaluate("敏感性: 同一池, 只剔除银行", FINAL_POOL, bank_only))
TAB = pd.DataFrame(rows).set_index("版本")
TAB.round(4).to_csv(OUT / "cashflow_candidates_eval.csv", encoding="utf-8")
fin = TAB.loc[final_name]
ok_rule = {"截面解释力比不退": bool(fin["截面解释力比"] >= base["截面解释力比"] - 0.005), "宽基不退": bool(fin["宽基"] >= base["宽基"] - 0.005),
           "行业归属6/6": bool(fin["行业归属"] == 6), "阶段命中不降": bool(fin["阶段命中"] >= base["阶段命中"])}
V.SERIES[final_name]["score"].astype("float32").to_parquet(OUT / "style_score_valq.parquet")
V.SERIES[final_name]["weights"].round(4).to_csv(OUT / "valq_feature_weights_monthly.csv", encoding="utf-8")
wf = V.SERIES[final_name]["weights"].iloc[K0:].mean().sort_values(ascending=False)
cols_show = ["特征个数", "价值单独解释比例%", "价值独有贡献%", "合成保留比例", "价值与其余风格月超额相关(最大绝对值)", "月超额相关 低波红利×价值", f"月超额相关 {L.CN['micro']}×价值", "月超额相关 价值×成长",
             "截面解释力比", "宽基", "行业", "行业归属", "阶段命中", "中证消费锚", "价值里金融业占比%", "价值里消费类占比%", "价值年化超额%", "价值超额最大回撤%"]
print("\n[入池后的整体评估]\n", TAB[cols_show].round(3).T.to_string())
print("\n[未命中]"); [print(" ", k, "→", v) for k, v in TAB["未命中"].items()]
print("\n定版:", final_name, "| 池:", [L.DESC_CN[k] for k in FINAL_POOL], "\n不退步检查:", ok_rule)
print("定版的样本外平均权重:", wf.round(3).to_dict())
(OUT / "r12a_summary.json").write_text(json.dumps({"study": STUDY.to_dict("records"), "admitted": adm, "final": final_name, "final_pool": FINAL_POOL,
                                                   "final_pool_cn": [L.DESC_CN[k] for k in FINAL_POOL], "no_regress": ok_rule, "eval": TAB.reset_index().to_dict("records"),
                                                   "final_weights_oos_mean": wf.round(4).to_dict()}, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print("DONE")

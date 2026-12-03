"""r1 补充诊断 (不是候选评估): ① 每个描述符的截面解释力 (单独 / 在初版四风格之上的增量);
② 行业残差分析 —— 四风格解释不了的行业相对涨跌里, 有没有一个成体系的成分 (第五风格的依据)。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style_lib as L  # noqa: E402

OUT = L.PROJ / "rounds" / "r1" / "results"
SW = {801010: "农林牧渔", 801030: "基础化工", 801040: "钢铁", 801050: "有色金属", 801080: "电子", 801110: "家用电器", 801120: "食品饮料", 801130: "纺织服饰",
      801140: "轻工制造", 801150: "医药生物", 801160: "公用事业", 801170: "交通运输", 801180: "房地产", 801200: "商贸零售", 801210: "社会服务", 801230: "综合",
      801710: "建筑材料", 801720: "建筑装饰", 801730: "电力设备", 801740: "国防军工", 801750: "计算机", 801760: "传媒", 801770: "通信", 801780: "银行",
      801790: "非银金融", 801880: "汽车", 801890: "机械设备", 801950: "煤炭", 801960: "石油石化", 801970: "环保", 801980: "美容护理"}
P = L.build_cache()
E = L.Engine(P)
zc: dict = {}
S0 = L.style_scores(P, L.DESIGNS["D0"], zc)
keys = [k for k in L.DESC_SIGN if k != "M3"]
for k in keys:
    L.style_scores(P, {"x": [[k]]}, zc)

# ① 描述符截面解释力
R, w, univ = P["ret"].values, np.sqrt(E.mv), E.univ
X0 = np.stack([S0[s].values for s in L.STYLES], axis=2).astype(float)
rows = []
for k in keys:
    z = zc[k].values.astype(float)
    u, inc, fr = [], [], []
    for t in range(len(P["sig"])):
        ok = univ[t] & ~np.isnan(R[t]) & ~np.isnan(z[t]) & ~np.isnan(X0[t]).any(axis=1)
        if ok.sum() < 300:
            continue
        y, ww, one = R[t][ok], w[t][ok], np.ones((ok.sum(), 1))
        sw_ = np.sqrt(ww)
        Xu = np.hstack([one, z[t][ok][:, None]])
        b, *_ = np.linalg.lstsq(Xu * sw_[:, None], y * sw_, rcond=None)
        fr.append(b[1])
        u.append(L._wls_r2(y, Xu, ww))
        inc.append(L._wls_r2(y, np.hstack([one, X0[t][ok], z[t][ok][:, None]]), ww) - L._wls_r2(y, np.hstack([one, X0[t][ok]]), ww))
    fr = np.array(fr)
    rows.append({"编号": k, "描述符": L.DESC_CN[k], "单独解释力%": round(float(np.mean(u)) * 100, 2), "在初版四风格之上的增量%": round(float(np.mean(inc)) * 100, 2),
                 "因子收益年化%": round(float(fr.mean() * 1200), 2), "因子收益t": round(float(fr.mean() / fr.std() * np.sqrt(len(fr))), 2),
                 "因子收益年化波动%": round(float(fr.std() * np.sqrt(12) * 100), 2)})
dd = pd.DataFrame(rows).sort_values("单独解释力%", ascending=False)
dd.to_csv(OUT / "descriptor_explanatory.csv", index=False, encoding="utf-8")
print(dd.to_string(index=False))

# ② 行业残差
r = E.evaluate(S0, "ind")
exw = E._period(r["idx"], "W-FRI").sub(E.ref_w, axis=0).dropna()
codes = [f"{c}.INDX" for c in P["sw_codes"] if c in SW and f"{c}.INDX" in E.idx_w.columns]
Y = E.idx_w[codes].sub(E.ref_w, axis=0)
d = pd.concat([Y, exw], axis=1).dropna()
X = np.hstack([np.ones((len(d), 1)), d[L.STYLES].values])
B, *_ = np.linalg.lstsq(X, d[codes].values, rcond=None)
res = pd.DataFrame(d[codes].values - X @ B, index=d.index, columns=[SW[int(c[:6])] for c in codes])
r2_ind = 1 - res.var() / d[codes].var().values
Z = (res - res.mean()) / res.std()
U, sv, Vt = np.linalg.svd(Z.values, full_matrices=False)
share = sv ** 2 / (sv ** 2).sum()
pcs = pd.DataFrame(Vt[:3].T, index=res.columns, columns=["PC1", "PC2", "PC3"])
pcs.to_csv(OUT / "industry_residual_pca.csv", encoding="utf-8")
f1 = pd.Series(U[:, 0] * sv[0], index=res.index)
# 加入第一主成分后的行业解释力上限 (样本内)
X5 = np.hstack([X, f1.values[:, None]])
B5, *_ = np.linalg.lstsq(X5, d[codes].values, rcond=None)
r2_5 = 1 - (d[codes].values - X5 @ B5).var(axis=0) / d[codes].var().values
# 简单的「周期」代理: 周期行业等权 − 其余行业等权 (行业指数层面)
cyc = ["煤炭", "有色金属", "钢铁", "基础化工", "建筑材料", "石油石化"]
proxy = (d[[c for c in codes if SW[int(c[:6])] in cyc]].mean(axis=1) - d[[c for c in codes if SW[int(c[:6])] not in cyc]].mean(axis=1))
half = len(res) // 2
out = {"行业解释力中位数_四风格": round(float(np.median(r2_ind)), 3), "加入残差第一主成分后_样本内上限": round(float(np.median(r2_5)), 3),
       "残差主成分方差占比": [round(float(x), 3) for x in share[:5]],
       "PC1载荷最高6": pcs["PC1"].sort_values(ascending=False).head(6).round(2).to_dict(), "PC1载荷最低6": pcs["PC1"].sort_values().head(6).round(2).to_dict(),
       "PC2载荷最高6": pcs["PC2"].sort_values(ascending=False).head(6).round(2).to_dict(), "PC2载荷最低6": pcs["PC2"].sort_values().head(6).round(2).to_dict(),
       "PC1与周期行业代理的相关": round(float(f1.corr(proxy)), 2),
       "PC1载荷前后两段相关": round(float(np.corrcoef(np.linalg.svd(Z.values[:half], full_matrices=False)[2][0], np.linalg.svd(Z.values[half:], full_matrices=False)[2][0])[0, 1]), 2),
       "PC1与四风格周超额的相关": {L.CN[s]: round(float(f1.corr(d[s])), 2) for s in L.STYLES}}
(OUT / "industry_residual.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=1))

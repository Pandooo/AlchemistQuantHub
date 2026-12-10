"""H2L 真值 × (全部 DER matrix 的 20 日均值 / 20 日标准差) 交叉搜索: 每个 H2L 找最匹配的来源 (各采样月最后 3 个交易日)。"""
import sys, warnings
from pathlib import Path
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from h2l_align import ROOT, ALIGN, TRUTH, transform
from quant_core.matrix import MatrixAdapter
from scipy.stats import rankdata

names = sorted({p.name.removesuffix(".md") for p in (ROOT / ".data/matrix").glob("ugreen_cn_eq_stock_h2lder_1d_*")} |
               {p.name.removesuffix(".md") for p in (ROOT / ".data/matrix").glob("ugreen_cn_eq_stock_tlder_1d_*")})
truth = pd.concat([pd.read_parquet(p) for p in sorted(TRUTH.glob("EQU_H2L_FACTOR_T*.parquet"))], axis=1)
truth = truth.loc[:, ~truth.columns.duplicated()]
truth = truth[truth["date"] >= "2020-01-01"]
days = sorted(truth["date"].unique())
months = pd.Series(days).groupby(pd.Series(days).dt.to_period("M")).apply(lambda s: list(s)[-3:])
eval_days = [d for v in months for d in v]
hcols = [c for c in truth.columns if c not in ("date", "symbol")]
ma = MatrixAdapter()
cand = {}
for n in names:
    m = ma.get_matrix(n, start="2019-10-01", end="2025-04-30", warn_stale=False)
    if isinstance(m.index, pd.MultiIndex): m = m.groupby(level=-1).last()
    m.index = pd.to_datetime(m.index)
    for tf in ("r20m", "r20s"):
        cand[f"{n.split('_1d_')[1].upper()}|{tf}"] = transform(m, tf).reindex(eval_days)
ck = list(cand)
acc = {h: np.zeros(len(ck)) for h in hcols}; cnt = 0
for d in eval_days:
    T = truth[truth["date"] == d].set_index("symbol")[hcols]
    syms = T.index
    X = np.column_stack([cand[k].loc[d].reindex(syms).to_numpy() for k in ck])
    def rk(M):
        M = np.where(np.isfinite(M), M, np.nan); med = np.nanmedian(M, 0, keepdims=True); M = np.where(np.isnan(M), med, M)
        R = np.apply_along_axis(rankdata, 0, M); return (R - R.mean(0)) / R.std(0)
    RX = rk(X); RT = rk(T.to_numpy(float))
    C = RT.T @ RX / len(syms)
    for i, h in enumerate(hcols): acc[h] += np.abs(np.nan_to_num(C[i]))
    cnt += 1
rows = []
for h in hcols:
    s = acc[h] / cnt; o = np.argsort(-s)[:3]
    rows.append({"h2l": h, "best": ck[o[0]], "abs": round(s[o[0]], 4), "2nd": ck[o[1]], "abs2": round(s[o[1]], 4)})
out = pd.DataFrame(rows).sort_values("abs"); out.to_csv(ALIGN / "h2l_xsearch.csv", index=False)
pd.set_option("display.width", 200); print(out.to_string(index=False))
print("≥0.95:", (out["abs"] >= 0.95).sum(), "/", len(out))

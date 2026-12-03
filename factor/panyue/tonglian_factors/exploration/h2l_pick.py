"""每个 H2L: README 映射 vs 交叉搜索前 2 名, 精确评分择优 → rounds/r6/align/h2l_best.csv。"""
import sys, warnings
from pathlib import Path
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from h2l_align import ALIGN, candidate, h2l_truth, score
mp = pd.read_csv(ALIGN / "h2l_der_map_from_readme.csv").set_index("h2l")
xs = pd.read_csv(ALIGN / "h2l_xsearch.csv").set_index("h2l")
rows = []
for h in xs.index:
    cands = []
    if h in mp.index:
        cands.append((mp.loc[h, "der"], mp.loc[h, "tf"].replace("_combo", ""), "readme"))
    for k in ("best", "2nd"):
        der, tf = xs.loc[h, k].split("|"); cands.append((der, tf, "xsearch"))
    y = h2l_truth(h); best = None
    for der, tf, src in dict.fromkeys(cands):
        x = candidate(der, tf)
        if x is None: continue
        s, sign, n = score(x, y)
        if best is None or (s == s and s > best["abs"]): best = {"h2l": h, "der": der, "tf": tf, "src": src, "abs": round(s, 4), "sign": sign, "days": n}
    rows.append(best or {"h2l": h, "abs": np.nan}); print(rows[-1], flush=True)
out = pd.DataFrame(rows).sort_values("abs"); out.to_csv(ALIGN / "h2l_best.csv", index=False)
print("≥0.95:", (out["abs"] >= 0.95).sum(), "| 0.9~0.95:", ((out["abs"] >= 0.9) & (out["abs"] < 0.95)).sum(), "| <0.9:", (out["abs"] < 0.9).sum())

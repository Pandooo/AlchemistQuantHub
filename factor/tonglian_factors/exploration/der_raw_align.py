"""管线产出的 DER 日频 raw vs 通联 DER 真值: 逐日截面秩相关 (全部重叠的采样日)。

用法: .venv/bin/python3 factor/panyue/tonglian_factors/exploration/der_raw_align.py <数据集名> [输出 csv 名]
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[3]
TRUTH = ROOT / ".data/tmp/tonglian_truth"
ds = sys.argv[1] if len(sys.argv) > 1 else "cn_eq_stock_tonglian_der_min"
RAW = ROOT / ".data/raw/derived" / ds
out = Path(__file__).resolve().parents[1] / "rounds/r6/align" / (sys.argv[2] if len(sys.argv) > 2 else f"{ds}_vs_truth.csv")
have = {p.stem: p for p in RAW.glob("*.parquet")}
tabs = {}
for p in sorted(TRUTH.glob("HF_DAILY_DER_TABLE_*.parquet")):   # DER 表优先; 竞价表同名列 (VOLUME_RATIO) 不参与
    for c in pq.ParquetFile(p).schema_arrow.names[2:]:
        tabs.setdefault(c, p)
rows = []
cols = [c for c in pq.ParquetFile(next(iter(have.values()))).schema_arrow.names if c != "symbol"]
truth_cache = {}
for col in cols:
    if col not in tabs:
        continue
    p = tabs[col]
    if p not in truth_cache:
        truth_cache[p] = pd.read_parquet(p)
    t = truth_cache[p]
    sp, n = [], []
    for day, g in t.groupby("date"):
        k = f"{day:%Y%m%d}"
        if k not in have:
            continue
        x = pd.read_parquet(have[k], columns=["symbol", col]).set_index("symbol")[col]
        y = g.set_index("symbol")[col]
        j = pd.concat([x.rename("x"), y.rename("y")], axis=1).dropna()
        if len(j) > 100:
            sp.append(j.x.rank().corr(j.y.rank()))
            n.append(len(j))
    if sp:
        rows.append({"col": col, "days": len(sp), "spearman_med": round(float(np.median(sp)), 4), "spearman_p10": round(float(np.quantile(sp, .1)), 4),
                     "n_med": int(np.median(n))})
        print(rows[-1], flush=True)
pd.DataFrame(rows).sort_values("spearman_med").to_csv(out, index=False)
print("写出", out)

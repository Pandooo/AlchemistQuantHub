"""按 r6 全市场「高分做多」回测的月末 IC 均值符号定方向 → 写回 _factor_specs.csv 的 direction (SPEC §13.8 [假设])。"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
HERE = Path(__file__).resolve().parent
RES = HERE.parent / "rounds" / "r6" / "results" / "all" / "high"
sp = pd.read_csv(HERE / "_factor_specs.csv")
out = []
for r in sp.itertuples():
    f = RES / r.code / "ic_series.parquet"
    if not f.exists():
        out.append(r.direction); continue
    ic = pd.read_parquet(f)
    ic = ic.iloc[:, 0] if isinstance(ic, pd.DataFrame) else ic
    ic.index = pd.to_datetime(ic.index)
    me = ic.groupby(ic.index.to_period("M")).tail(1)
    out.append("high" if np.nanmean(me) >= 0 else "low")
chg = (sp["direction"] != pd.Series(out)).sum()
sp["direction"] = out
sp.to_csv(HERE / "_factor_specs.csv", index=False)
print("写回方向", (sp.direction == "high").sum(), "正向 /", (sp.direction == "low").sum(), "反向; 改动", chg)

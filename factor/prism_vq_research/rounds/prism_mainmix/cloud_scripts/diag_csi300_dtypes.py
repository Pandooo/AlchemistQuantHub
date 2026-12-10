import sys
from pathlib import Path
import pandas as pd
p = Path(sys.argv[1]) / "rounds"
for name in ("r8_w5", "PRISM_VQ_MIX_emerging_w5"):
    df = pd.read_parquet(p / name / "preds/h05_l20/style6/Y2026/s0.parquet")
    idx = df.set_index(["date", "symbol"]).sort_index().index
    print(name, dict(df.dtypes.astype(str)), df.symbol.iloc[0], "levels", idx.levels[0].dtype, idx.levels[1].dtype, "names", idx.names, "sorted", idx.is_monotonic_increasing, "first", idx[0], "date freq-of-day", (df.date.dt.time != df.date.dt.time.iloc[0]).sum())

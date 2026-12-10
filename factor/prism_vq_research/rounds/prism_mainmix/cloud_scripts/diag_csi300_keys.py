import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
project = Path(sys.argv[1])
pack = project / "rounds/prism_px_allA_ext/cache/pack"
meta = json.loads((pack / "meta.json").read_text())
dates, symbols = pd.to_datetime(meta["dates"]), np.asarray(meta["symbols"])
with np.load(Path(__file__).with_name("csi300_member_ext.npz")) as z:
    member = z["member"]
first_all = np.load(pack / "first_idx.npy")
t = np.arange(len(dates))
old = pd.read_parquet(project / "rounds/r8_w5/preds/h05_l20/style6/Y2026/s0.parquet")
end = old.date.max()
old_keys = pd.MultiIndex.from_frame(old[["date", "symbol"]])
cols = np.flatnonzero(member.any(axis=0))
eligible = member[:, cols] & (t[:, None] >= first_all[cols][None, :]) & (t[:, None] >= 19)
rows = [(dates[d], symbols[cols][j]) for d in range(len(dates)) if dates[d] >= pd.Timestamp("2026-01-01") and dates[d] <= end
        for j in np.flatnonzero(eligible[d]) if eligible[d].sum() >= 2]
new_keys = pd.MultiIndex.from_tuples(rows, names=["date", "symbol"])
oo, on = old_keys.difference(new_keys), new_keys.difference(old_keys)
print("old", len(old_keys), "new", len(new_keys), "only_old", len(oo), "only_new", len(on))
for name, idx in (("only_old", oo), ("only_new", on)):
    if len(idx):
        by_day = pd.Series(idx.get_level_values("date")).value_counts().sort_index()
        print(name, "days", len(by_day), "first", str(by_day.index[0].date()), "last", str(by_day.index[-1].date()), "per-day counts", by_day.value_counts().sort_index().tolist()[:5])
        print("  first-day symbols:", sorted(set(idx.get_level_values("symbol")))[:8])

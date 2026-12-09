"""Read-only: compare the keys of the training-round predictions with what the latest inference would emit."""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

project, code_dir = Path(sys.argv[1]), Path(sys.argv[2])
os.environ["PRISM_R2_PROJECT"] = str(project)
sys.path.insert(0, str(code_dir))
import train_r2 as R2  # noqa: E402
from prepare_mix import DOMAINS  # noqa: E402

pack = project / "rounds/prism_px_allA_ext/cache/pack"
meta = json.loads((pack / "meta.json").read_text())
dates, symbols = pd.to_datetime(meta["dates"]), np.asarray(meta["symbols"])
with np.load(Path(__file__).with_name("member_override_v2.npz")) as z:
    member = z["member"].copy()
first_all = np.load(pack / "first_idx.npy")
t = np.arange(len(dates))
for key in [*DOMAINS, "csi300"]:
    old_path = project / "rounds" / ("r8_w5" if key == "csi300" else "PRISM_VQ_MIX_" + key + "_d") / "preds/h05_l20/style6/Y2026/s0.parquet"
    old = pd.read_parquet(old_path)
    end = old.date.max()
    old_keys = pd.MultiIndex.from_frame(old[["date", "symbol"]])
    m = member & (R2.domain_mask(DOMAINS[key], dates, symbols) if DOMAINS[key] else True)
    cols = np.flatnonzero(m.any(axis=0))
    eligible = m[:, cols] & (t[:, None] >= first_all[cols][None, :]) & (t[:, None] >= 19)
    rows = [(dates[d], symbols[cols][j]) for d in range(len(dates)) if dates[d] >= pd.Timestamp("2026-01-01") and dates[d] <= end
            for j in np.flatnonzero(eligible[d]) if eligible[d].sum() >= 2]
    new_keys = pd.MultiIndex.from_tuples(rows, names=["date", "symbol"])
    only_old, only_new = old_keys.difference(new_keys), new_keys.difference(old_keys)
    print(key, "old", len(old_keys), "new", len(new_keys), "dup_old", int(old.duplicated(["date", "symbol"]).sum()),
          "only_old", len(only_old), "only_new", len(only_new), "old_end", str(end.date()))
    for name, idx in (("only_old", only_old), ("only_new", only_new)):
        if len(idx):
            by_day = pd.Series(idx.get_level_values("date")).value_counts().sort_index()
            print("  ", name, "days", len(by_day), "first", str(by_day.index[0].date()), "last", str(by_day.index[-1].date()),
                  "symbols", sorted(set(idx.get_level_values("symbol")))[:6])

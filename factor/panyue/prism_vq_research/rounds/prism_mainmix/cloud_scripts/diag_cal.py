"""Read-only: locate calendar differences between 2026 predictions and pack calendar."""
import json
import sys
from pathlib import Path

import pandas as pd

rounds = Path(sys.argv[1])
calendar = pd.to_datetime(json.loads((rounds / "prism_px_allA_ext/cache/pack/meta.json").read_text())["dates"])
calendar = pd.DatetimeIndex(calendar[(calendar >= "2026-01-01") & (calendar <= "2026-12-02")])
print("calendar", len(calendar), calendar.min().date(), calendar.max().date(), calendar[:3].tolist())
for folder in ("latest_cpu", "latest"):
    root = rounds / "prism_mainmix" / folder
    for path in sorted(root.glob("PRISM_VQ_MAIN_*/s0.parquet")):
        frame = pd.read_parquet(path, columns=["date"])
        days = pd.DatetimeIndex(pd.to_datetime(frame.date.unique())).sort_values()
        extra, missing = days.difference(calendar), calendar.difference(days)
        counts = frame.groupby("date").size()
        print(folder, path.parent.name, len(days), str(days.min().date()), str(days.max().date()),
              "extra", [str(d.date()) for d in extra][:8], "missing", [str(d.date()) for d in missing][:8],
              "rows", len(frame), "min/max per day", int(counts.min()), int(counts.max()))

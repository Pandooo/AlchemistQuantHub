"""Read-only diagnosis: same-code CPU rows whose prediction differs from the native GPU reference."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import torch

from main_health import AuditPack, checkpoint_path, contract, digest, select_days, DOMAINS

parser = argparse.ArgumentParser()
parser.add_argument("--project", type=Path, required=True)
parser.add_argument("--code-dir", type=Path, required=True)
parser.add_argument("--key", required=True)
parser.add_argument("--year", type=int, required=True)
parser.add_argument("--seed", type=int, required=True)
parser.add_argument("--threads", type=int, default=2)
a = parser.parse_args()
torch.set_num_threads(a.threads)
torch.set_num_interop_threads(1)
sys.path.insert(0, str(a.code_dir))
from prism_vq_model import Stage2Predictor

path = checkpoint_path(a.project, a.key, a.year, a.seed)
st = torch.load(path, map_location="cpu", weights_only=False)
contract(st, a.key, a.year, a.seed)
pack = AuditPack(a, a.key, st)
model = Stage2Predictor(158, 6, seq_len=20, pred_len=20)
model.load_state_dict(st["model"], strict=True)
model.eval()
old = pd.read_parquet(a.project / "rounds" / DOMAINS[a.key][0] / "preds/h05_l20/style6" / f"Y{a.year}" / f"s{a.seed}.parquet",
                      columns=["date", "symbol", "pred", "code"])
old["date"] = pd.to_datetime(old.date)
groups = {pd.Timestamp(d): g.set_index("symbol") for d, g in old.groupby("date", sort=False)}
cache = {}


def day(d):
    if d not in cache:
        s, x, prior = pack.batch(d, True)
        if len(s) == 0:
            cache[d] = (np.asarray([], dtype=object), np.zeros(0), np.zeros(0, dtype=int))
        else:
            with torch.no_grad():
                pred, _, codes = model(x, prior)
            cache[d] = (pack.symbols[s], pred.numpy(), codes.numpy())
    return cache[d]


lo, hi = map(pd.Timestamp, st["segments"]["test"])
days = np.flatnonzero((pack.dates >= lo) & (pack.dates <= hi))
eligible = [int(d) for d in days if len(pack.eligible(int(d), True)) >= 2]
chosen = select_days(eligible, 60)
print("segments", st["segments"], "test_days", len(eligible), "chosen", len(chosen))
worst_same, flips, total, same_max_rows = 0.0, 0, 0, []
for d in chosen:
    date = pack.dates[d]
    symbols, pred, codes = day(int(d))
    ref = groups[date].reindex(symbols)
    same = ref.code.to_numpy() == codes
    error = np.abs(ref.pred.to_numpy() - pred)
    flips += int((~same).sum())
    total += len(same)
    for i in np.flatnonzero(same & (error > 1e-5)):
        symbol, rows = symbols[i], []
        for t in range(int(d) - 19, int(d) + 1):
            ts = pack.dates[t]
            ts_symbols, _, ts_codes = day(t)
            j = int(np.searchsorted(ts_symbols, symbol))
            in_universe = j < len(ts_symbols) and ts_symbols[j] == symbol
            old_code = int(groups[ts].loc[symbol, "code"]) if (in_universe and ts in groups and symbol in groups[ts].index) else None
            new_code = int(ts_codes[j]) if in_universe else None
            rows.append({"date": str(ts.date()), "old": old_code, "new": new_code,
                         "flip": old_code is not None and new_code is not None and old_code != new_code})
        same_max_rows.append({"date": str(date.date()), "symbol": symbol, "abs_diff": float(error[i]),
                              "old_code": int(ref.code.to_numpy()[i]), "new_code": int(codes[i]),
                              "window_flips": [r["date"] for r in rows if r["flip"]], "window": rows})
same_max_rows.sort(key=lambda r: -r["abs_diff"])
print("rows_compared", total, "code_flips_on_predicted_day", flips, "same_code_rows_over_1e-5", len(same_max_rows))
for row in same_max_rows[:12]:
    print({k: v for k, v in row.items() if k != "window"})
json.dump({"key": a.key, "year": a.year, "seed": a.seed, "rows_compared": total, "code_flips_on_predicted_day": flips,
           "same_code_rows_over_1e-5": same_max_rows}, open("diag_same_code.json", "w"), indent=1)

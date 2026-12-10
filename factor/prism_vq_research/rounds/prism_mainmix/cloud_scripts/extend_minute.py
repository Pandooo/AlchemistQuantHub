import argparse
import fcntl
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter
from extend_daily_weekly import bits, close, require, sha

parser = argparse.ArgumentParser()
parser.add_argument("--project", type=Path, required=True)
parser.add_argument("--bundle", type=Path, required=True)
args = parser.parse_args()
project, bundle = args.project, args.bundle
sys.path.insert(0, str(project / "exploration"))
import build_pack as BP
import build_pack_intraday as BI

lock = (bundle / "extend_minute.lock").open("a")
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
rounds = project / "rounds"
base = rounds / "prism_px_allA_ext/cache/pack"
rawpath = rounds / "prism_px_allA_ext/inputs/daily_full.npz"
old = rounds / "r7_bars/mainmix_allA_m30"
out = rounds / "r7_bars/mainmix_allA_m30_ext"
require(not (out / "meta.json").exists(), "Extended minute pack already published; do not overwrite")
pm = json.loads((base / "meta.json").read_text())
om = json.loads((old / "meta.json").read_text())
require(pm.get("complete") is True, "Daily extension is incomplete")
sources = {str(p): sha(p) for p in (base / "meta.json", old / "meta.json", Path(BP.__file__), Path(BI.__file__), Path(__file__))}
dates, symbols = pd.to_datetime(pm["dates"]), pm["symbols"]
d0, s0, D, S, B = len(om["dates"]), len(om["symbols"]), len(dates), len(symbols), 8
require(pm["dates"][:d0] == om["dates"] and symbols[:s0] == om["symbols"], "Old axes are not prefixes")
require(om["bars_per_day"] == B and dates[-1] == pd.Timestamp("2026-12-02"), "Wrong bar frequency or cutoff")
manifest = json.loads((bundle / "minute_tail_manifest.json").read_text())
file = bundle / "minute_tail.npz"
require(file.stat().st_size == manifest["bytes"] and hashlib.sha256(file.read_bytes()).hexdigest() == manifest["sha256"], "Minute tail SHA mismatch")
with np.load(file) as z:
    require(z["symbols"].tolist() == symbols, "Minute tail symbols mismatch")
    tail_dates = pd.to_datetime(z["dates"])
    require(tail_dates.equals(dates[dates >= pd.Timestamp("2026-11-02")]), "Minute tail calendar gap")
    tail = {k: z[k] for k in BI.FIELDS}
    require(all(v.shape == (len(tail_dates), B, S) for v in tail.values()), "Minute tail shape mismatch")
with np.load(rawpath) as z:
    require(z["dates"].tolist() == pm["dates"] and z["symbols"].tolist() == symbols, "Daily input axes mismatch")
    daily = {k: z[k] for k in BI.DAILY}
old_feat = np.load(old / "feat_bars.npy", mmap_mode="r")
old_first = np.load(old / "first_idx_bar.npy")
require(old_feat.shape == (d0 * B, s0, 158), "Old feature shape mismatch")
needed = D * B * S * 158 * 4
import shutil
require(needed * 1.05 < shutil.disk_usage(project).free * .7, "Insufficient space for immutable extension")
print("MINUTE_EXTENSION_BUDGET_BYTES", needed, "old features retained; only new rows/new stocks computed", flush=True)
out.mkdir(parents=True, exist_ok=True)
target = out / "feat_bars.tmp.npy"
require(not target.exists() and not (out / "feat_bars.npy").exists(), "Unpublished minute output exists; inspect before retrying expensive copy")
values = None
first = np.empty(S, dtype=np.int32)
first[:s0] = old_first
adapter = MatrixAdapter(auto_update=False)


def load_slots(lo, hi, start_day):
    use_dates = dates[start_day:]
    source_dates = use_dates[use_dates <= pd.Timestamp("2026-11-17")]
    slots = {}
    pos = use_dates.get_indexer(tail_dates)
    keep_tail = pos >= 0
    for field in BI.FIELDS:
        a = np.full((len(use_dates), B, hi - lo), np.nan, dtype=np.float64)
        for slot in range(B):
            name = BI.M30.format(field=field, slot=slot)
            frame = BP._flat(adapter.get_matrix(name, start=str(use_dates[0].date()), end="2026-11-17", columns=symbols[lo:hi], warn_stale=False))
            a[:len(source_dates), slot] = frame.reindex(index=source_dates, columns=symbols[lo:hi]).to_numpy(dtype=np.float64)
        overlap = keep_tail & (tail_dates <= pd.Timestamp("2026-11-17"))
        close(a[pos[overlap]], tail[field][overlap, :, lo:hi], f"{field} minute raw overlap {lo}:{hi}", 1e-9, 1e-9)
        append = keep_tail & (tail_dates > pd.Timestamp("2026-11-17"))
        a[pos[append]] = tail[field][append, :, lo:hi]
        slots[field] = a
        print("MINUTE_SOURCE_LOADED", field, lo, hi, flush=True)
    return slots


def compute(slots, lo, hi, start_day):
    bars = BI.merge_bars(slots, B)
    arrs, fi, _ = BI.bar_inputs(bars, daily["adj_factor"][start_day:, lo:hi], daily["suspended"][start_day:, lo:hi])
    if lo < s0:
        fi = old_first[lo:hi] - start_day * B
    features = BP.alpha158_block(*arrs, fi).astype(np.float32)
    return features, fi + start_day * B


warm_start = max(0, d0 - 25)
for lo, hi, begin in ((0, s0, warm_start), (s0, S, 0)):
    slots = load_slots(lo, hi, begin)
    for i in range(lo, hi, 64):
        j = min(i + 64, hi)
        block = {field: values[:, :, i - lo:j - lo] for field, values in slots.items()}
        features, fi = compute(block, i, j, begin)
        if i < s0:
            check = d0 - 10
            close(old_feat[check * B:d0 * B, i:j], features[(check - begin) * B:(d0 - begin) * B], f"minute feature overlap {i}:{j}", 1e-6, 1e-6)
            if values is None:
                values = np.lib.format.open_memmap(target, mode="w+", dtype=np.float32, shape=(D * B, S, 158))
                for start in range(0, d0 * B, 32):
                    stop = min(start + 32, d0 * B)
                    values[start:stop, :s0] = old_feat[start:stop]
                    bits(values[start:stop, :s0], old_feat[start:stop], f"minute preserved rows {start}:{stop}")
                print("OLD_FEATURES_COPIED_BITWISE", flush=True)
            values[d0 * B:, i:j] = features[(d0 - begin) * B:]
        else:
            values[:, i:j] = features
            first[i:j] = fi
        print("MINUTE_EXTENDED", i, j, flush=True)
values.flush()
last_finite = np.isfinite(values[-B:]).sum(axis=(0, 2))
require(all(sha(Path(p)) == value for p, value in sources.items()), "Minute extension inputs changed during build")
del values
os.replace(target, out / "feat_bars.npy")
np.save(out / "first_idx_bar.tmp.npy", first)
os.replace(out / "first_idx_bar.tmp.npy", out / "first_idx_bar.npy")
meta = dict(om, dates=pm["dates"], symbols=symbols, shape=[D * B, S, 158], base_round="prism_px_allA_ext",
            built_at=time.strftime("%Y-%m-%d %H:%M:%S"), complete=True,
            extension={"old_shape": list(old_feat.shape), "new_dates": D - d0, "new_stocks": S - s0,
                       "warm_start": warm_start, "minute_tail_sha256": manifest["sha256"], "spec": "4.42"})
for key in ("last_day_coverage", "member_full_bar_coverage_by_year", "daily_reconcile", "dead_share"):
    if key in meta:
        meta.setdefault("old_coverage", {})[key] = meta.pop(key)
meta["slot_last_date"] = ["2026-12-02"] * 8
meta["inputs"] = sources
meta["last_day_finite_features_by_symbol"] = last_finite.tolist()
meta["historical_features_bitwise_preserved"] = True
meta["feature_bytes"] = (out / "feat_bars.npy").stat().st_size
(meta_path := out / "meta.tmp.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
os.replace(meta_path, out / "meta.json")
print("DONE_MINUTE_EXTENSION", out, flush=True)

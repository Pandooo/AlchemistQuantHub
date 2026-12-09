"""Read-only: is the CPU forward pass deterministic for one checkpoint (repeat / thread variants)?"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import torch

from main_health import AuditPack, checkpoint_path, contract, digest, select_days

parser = argparse.ArgumentParser()
parser.add_argument("--project", type=Path, required=True)
parser.add_argument("--code-dir", type=Path, required=True)
parser.add_argument("--key", required=True)
parser.add_argument("--year", type=int, required=True)
parser.add_argument("--seeds", type=int, nargs="+", required=True)
parser.add_argument("--threads", type=int, default=2)
a = parser.parse_args()
torch.set_num_threads(a.threads)
torch.set_num_interop_threads(1)
sys.path.insert(0, str(a.code_dir))
from prism_vq_model import Stage2Predictor

old_cache, report = {}, {"threads": a.threads, "seeds": {}}
for seed in a.seeds:
    path = checkpoint_path(a.project, a.key, a.year, seed)
    st = torch.load(path, map_location="cpu", weights_only=False)
    contract(st, a.key, a.year, seed)
    pack = AuditPack(a, a.key, st)
    model = Stage2Predictor(158, 6, seq_len=20, pred_len=20)
    model.load_state_dict(st["model"], strict=True)
    model.eval()
    lo, hi = map(pd.Timestamp, st["segments"]["test"])
    days = np.flatnonzero((pack.dates >= lo) & (pack.dates <= hi))
    eligible = [int(d) for d in days if len(pack.eligible(int(d), True)) >= 2]
    chosen = select_days(eligible, 60)
    worst = {"repeat_same_process": 0.0, "cross_batch_split": 0.0, "threads_1": 0.0}
    for d in chosen:
        s, x, prior = pack.batch(int(d), True)
        with torch.no_grad():
            p1 = model(x, prior)[0].numpy()
            p2 = model(x, prior)[0].numpy()
        worst["repeat_same_process"] = max(worst["repeat_same_process"], float(np.abs(p1 - p2).max()))
        half = len(s) // 2
        with torch.no_grad():
            left = model(x[:half], prior[:half])[0].numpy()
            right = model(x[half:], prior[half:])[0].numpy()
        worst["cross_batch_split"] = max(worst["cross_batch_split"],
                                         float(max(np.abs(p1[:half] - left).max(), np.abs(p1[half:] - right).max())))
        torch.set_num_threads(1)
        with torch.no_grad():
            p3 = model(x, prior)[0].numpy()
        torch.set_num_threads(a.threads)
        worst["threads_1"] = max(worst["threads_1"], float(np.abs(p1 - p3).max()))
    report["seeds"][seed] = worst
    print("SEED", seed, json.dumps(worst), flush=True)
json.dump(report, open("diag/determinism.json", "w"), indent=1)

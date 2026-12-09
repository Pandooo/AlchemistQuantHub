"""Read-only: MoE router margins per code for every MAIN stage-2 checkpoint.

The router gate reads only the quantised code vector, so every stock sharing a code shares one gate value.
A near tie between the two experts is a discrete choice that CPU and GPU may resolve differently.
"""
import argparse
import copy
import json
import numpy as np
from pathlib import Path
import sys
import time

import torch

from main_health import DOMAINS, checkpoint_path, contract, digest, require, save

parser = argparse.ArgumentParser()
parser.add_argument("--project", type=Path, required=True)
parser.add_argument("--code-dir", type=Path, required=True)
parser.add_argument("--output", type=Path, required=True)
parser.add_argument("--threads", type=int, default=2)
a = parser.parse_args()
torch.set_num_threads(a.threads)
torch.set_num_interop_threads(1)
sys.path.insert(0, str(a.code_dir))
from prism_vq_model import Stage2Predictor

rows, started = [], time.monotonic()
for key in DOMAINS:
    for year in range(2016, 2027):
        for seed in range(5):
            path = checkpoint_path(a.project, key, year, seed)
            st = torch.load(path, map_location="cpu", weights_only=False)
            contract(st, key, year, seed)
            model = Stage2Predictor(158, 6, seq_len=20, pred_len=20)
            model.load_state_dict(st["model"], strict=True)
            model.eval()
            gate64 = copy.deepcopy(model.fusion.moe.gate).double()
            with torch.no_grad():
                zq = model.quantizer.embedding.weight
                zn = model.fusion.norm_z(zq)
                probs32 = torch.softmax(model.fusion.moe.gate(zn), dim=1)
            top2 = probs32.topk(2, dim=1).values
            margin = (top2[:, 0] - top2[:, 1])
            best32 = probs32.argmax(1)
            agree = torch.softmax(gate64(zn.double()), dim=1).argmax(1)
            flip_codes = np.flatnonzero(best32 != agree).tolist()
            order = margin.argsort()
            rows.append({"key": key, "year": year, "seed": seed, "checkpoint_sha256": digest(path),
                         "min_margin": float(margin.min()), "min_margin_code": int(order[0]),
                         "codes_margin_lt_1e-6": int((margin < 1e-6).sum()), "codes_margin_lt_1e-4": int((margin < 1e-4).sum()),
                         "float32_vs_float64_expert_differs_codes": flip_codes,
                         "smallest_margins": [[int(c), float(margin[c])] for c in order[:3]]})
        print("SCANNED", key, year, round(time.monotonic() - started), flush=True)
tight = [r for r in rows if r["float32_vs_float64_expert_differs_codes"] or r["min_margin"] < 1e-6]
save(a.output, {"models": len(rows), "models_with_tie": len(tight),
                "definition": "tie: float32 gate argmax differs from float64, or top-2 gate margin < 1e-6 for some code",
                "tight": tight, "all": rows})
print("MOE_SCAN models", len(rows), "with_tie", len(tight), [(r["key"], r["year"], r["seed"], r["float32_vs_float64_expert_differs_codes"]) for r in tight], flush=True)

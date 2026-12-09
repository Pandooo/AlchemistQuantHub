"""Set up the inference-only rounds for the MIX tech three-version repair (SPEC.4.42, user 2026-12-04).

Run on the jump host as panyue. Nothing existing is modified: the derived pack only replaces the member file,
the new rounds only receive copies of the finished 2026 checkpoints, and the trainer then predicts without training.
"""
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np

AH = Path("/lakebase/panyue/aqh")
R = AH / "factor/panyue/prism_vq_research/rounds"
VERSIONS = {"tmt_d": "d", "tmt_m30": "m30", "tmt_w5": "w5"}
source, derived = R / "tmt_px/cache/pack", R / "tmt_px_r/cache/pack"
member = np.load(AH / "logs/runs/prism_mainmix_20261203/member_tmt_v2.npz")["member"]
meta = json.loads((source / "meta.json").read_text(encoding="utf-8"))
assert member.shape == (len(meta["dates"]), len(meta["symbols"])) and member.dtype == bool
old = np.load(source / "member.npy")
added, removed = member & ~old, old & ~member
dates = np.array(meta["dates"])
assert {str(d) for d in dates[added.any(axis=1)]} == {"2026-07-09"} and min(str(d) for d in dates[removed.any(axis=1)]) >= "2026-11-19"
assert not derived.exists(), "derived pack already exists; inspect instead of overwriting"
derived.mkdir(parents=True)
for f in source.iterdir():
    if f.name not in ("member.npy", "meta.json"):
        (derived / f.name).symlink_to(os.path.relpath(f, derived))
np.save(derived / "member.npy", member)
inp = R / "tmt_px_r/inputs"
inp.mkdir()
meta.update(round="tmt_px_r", member_file=str(inp / "member_tmt_r.parquet"),
            derived_from={"pack": "tmt_px", "changed": ["member.npy", "meta.json"], "reason": "SPEC.4.42 tech member repair"})
(derived / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
print("pack", member.shape, "added", int(added.sum()), "removed", int(removed.sum()), "member sha",
      hashlib.sha256((derived / "member.npy").read_bytes()).hexdigest()[:16])

code, new_code = AH / "logs/runs/tmt/code", AH / "logs/runs/tmt/code_r"
assert not new_code.exists(), "code_r already exists"
new_code.mkdir()
for name in ("prism_vq_factor.py", "prism_vq_model.py", "train_r1.py", "train_r2.py", "train_r4.py"):
    shutil.copy2(code / name, new_code / name)
arms = json.loads((code / "r5_arms.json").read_text(encoding="utf-8"))
for src in VERSIONS:
    arms[src + "_r"] = {**arms[src], "pack": "tmt_px_r"}
(new_code / "r5_arms.json").write_text(json.dumps(arms, ensure_ascii=False), encoding="utf-8")
for src in VERSIONS:
    a, b = (R / r / "checkpoints/h05_l20/style6/Y2026" for r in (src, src + "_r"))
    b.mkdir(parents=True)
    for f in sorted(a.glob("stage2_s*.pt")):
        shutil.copy2(f, b / f.name)
        assert hashlib.sha256(f.read_bytes()).digest() == hashlib.sha256((b / f.name).read_bytes()).digest()
    print(src, sorted(p.name for p in b.iterdir()))
sys.exit(0)

"""Reset dispatch locks that were marked failed only because of the root/panyue ownership mismatch.

Never touches finished tasks (their seed json exists) and never touches the all-A 30-minute tasks,
whose failures are real (GPU memory). A lock is only reset when no live process holds it.
"""
import fcntl
import json
import sys
from pathlib import Path

project, plan_path = Path(sys.argv[1]), Path(sys.argv[2])
root = project / "rounds/prism_mainmix"
keep = ("PRISM_VQ_MIX_allA_m30",)
reset, skipped = [], []
for t in json.loads(plan_path.read_text())["tasks"]:
    key = f"{t['round']}_{t['year']}_{t['seed']}"
    path = root / "dispatch_locks" / f"{key}.lock"
    done = (project / "rounds" / t["round"] / "preds/h05_l20/style6" / f"Y{t['year']}" / f"s{t['seed']}.json").exists()
    meta = json.loads(path.read_text() or "{}") if path.exists() else {}
    if done or meta.get("state") not in ("failed", "running") or key.startswith(keep):
        if not done and not key.startswith(keep):
            skipped.append((key, meta.get("state"), meta.get("error")))
        continue
    f = path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        skipped.append((key, "held-by-live-process", meta.get("error")))
        continue
    f.seek(0)
    f.truncate()
    f.write(json.dumps({"state": "pending", "reset": "owner-mismatch 2026-12-07", "previous": meta.get("error")}))
    f.close()   # never LOCK_UN; closing a freshly claimed private lock is safe
    reset.append((key, meta.get("state"), meta.get("error")))
print("RESET", len(reset))
for r in reset:
    print("  ", *r)
print("SKIPPED", len(skipped))
for s in skipped:
    print("  ", *s)

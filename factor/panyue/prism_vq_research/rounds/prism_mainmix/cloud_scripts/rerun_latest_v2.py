"""Rerun the 11-domain MAIN CPU extension with the repaired investable membership, then assemble (SPEC.4.42).

First-run outputs (latest_cpu, missing 2026-07-09 / 2026-11-24) are never modified; the rerun lands in latest_cpu_v2.
After assembly the two runs are compared on the keys they share.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
import pandas as pd

from main_health import digest, require, save

FROZEN = ("rerun_latest_v2.py", "infer_latest.py", "assemble_models.py", "main_health.py", "prepare_mix.py",
          "member_override_v2.npz", "mix_code/prism_vq_model.py", "mix_code/train_r2.py")


def compare_runs(rounds, keys):
    work, rows = rounds / "prism_mainmix", []
    for key in keys:
        name = f"PRISM_VQ_MAIN_{key}_d"
        for seed in range(5):
            old = pd.read_parquet(work / "latest_cpu" / name / f"s{seed}.parquet", columns=["date", "symbol", "pred", "code"])
            new = pd.read_parquet(work / "latest_cpu_v2" / name / f"s{seed}.parquet", columns=["date", "symbol", "pred", "code"])
            for frame in (old, new):
                frame["date"] = pd.to_datetime(frame.date)
            require(not old.duplicated(["date", "symbol"]).any() and not new.duplicated(["date", "symbol"]).any(), f"Duplicate keys {name} s{seed}")
            shared = old.merge(new, on=["date", "symbol"], how="inner", suffixes=("_old", "_new"))
            delta = float(np.abs(shared.pred_old - shared.pred_new).max())
            require(delta <= 1e-5, f"First-run/CPU rerun differ on shared keys: {name} s{seed} {delta}")
            added = sorted({str(d.date()) for d in set(new.date) - set(old.date)})
            removed = sorted({str(d.date()) for d in set(old.date) - set(new.date)})
            require(len(shared) == len(old) and not removed and added == ["2026-07-09", "2026-11-24"],
                    f"Unexpected day change {name} s{seed}: +{added} -{removed}")
            rows.append({"key": key, "seed": seed, "shared_rows": len(shared), "max_abs_difference": delta,
                         "code_mismatch_shared": int((shared.code_old != shared.code_new).sum()),
                         "added_rows": int(len(new) - len(shared)), "added_dates": added})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", type=Path, required=True)
    ap.add_argument("--code-dir", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--threads", type=int, default=2)
    args = ap.parse_args()
    require(all(p.is_absolute() for p in (args.project, args.code_dir, args.output)), "Absolute paths required")
    require(1 <= args.workers <= 4 and 1 <= args.threads <= 2, "CPU resource cap exceeded")
    from prepare_mix import DOMAINS
    root, rounds = Path(__file__).parent, args.project / "rounds"
    keys = [k for k in DOMAINS if k not in ("csi300", "tech")]
    hashes = {str(root / n): digest(root / n) for n in dict.fromkeys(FROZEN)}
    with (args.output / "latest_v2.lock").open("a") as lock:
        import fcntl
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        logdir = args.output / "logs/latest_v2"
        logdir.mkdir(parents=True, exist_ok=True)
        pending = [(k, [sys.executable, str(root / "infer_latest.py"), "--project", str(args.project), "--code-dir", str(args.code_dir),
                        "--key", k, "--model", "MAIN", "--scale", "d", "--device", "cpu", "--threads", str(args.threads),
                        "--cpu-reference-report"]) for k in keys]
        total = len(pending)
        running, done, failed = {}, {}, {}
        start = time.monotonic()
        env = dict(os.environ, CUDA_VISIBLE_DEVICES="", OMP_NUM_THREADS=str(args.threads), MKL_NUM_THREADS=str(args.threads),
                   OPENBLAS_NUM_THREADS=str(args.threads), PYTHONUNBUFFERED="1")
        while pending or running:
            for name, (proc, log, started) in list(running.items()):
                rc = proc.poll()
                if rc is None:
                    continue
                log.close()
                seconds = round(time.monotonic() - started, 1)
                if rc:
                    failed[name] = {"returncode": rc, "seconds": seconds}
                else:
                    done[name] = {"seconds": seconds}
                print("FAILED" if rc else "DONE", name, rc, flush=True)
                del running[name]
            while pending and len(running) < args.workers:
                require(all(digest(Path(p)) == h for p, h in hashes.items()), "Deployed code changed while dispatcher active")
                name, cmd = pending.pop(0)
                log = (logdir / f"{name}.log").open("ab", buffering=0)
                running[name] = (subprocess.Popen(cmd, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                                  start_new_session=True, pass_fds=(lock.fileno(),)), log, time.monotonic())
                print("START", name, flush=True)
            save(args.output / "latest_v2_status.json", {
                "total": total, "done": done, "failed": failed, "pending": [n for n, _ in pending],
                "running": list(running), "elapsed_seconds": time.monotonic() - start, "code": hashes,
                "workers": args.workers, "threads_per_worker": args.threads, "device": "cpu"})
            if pending or running:
                time.sleep(5)
        if failed:
            return 1
        require(all(digest(Path(p)) == h for p, h in hashes.items()), "Deployed code changed")
        cmd = [sys.executable, str(root / "assemble_models.py"), "--project", str(args.project), "--models", "MAIN", "--cpu-main",
               "--keys", *keys, "csi300"]
        rc = subprocess.call(cmd, env=env, cwd=root)
        if rc:
            return rc
        rows = compare_runs(rounds, keys)
        save(args.output / "latest_v2_complete.json", {"total": total, "elapsed_seconds": time.monotonic() - start, "code": hashes,
                                                      "comparison_with_first_run": rows})
        print("LATEST_V2_DONE", json.dumps({"max_shared_diff": max(r["max_abs_difference"] for r in rows),
                                            "code_mismatch": sum(r["code_mismatch_shared"] for r in rows),
                                            "added_rows": sum(r["added_rows"] for r in rows)}), flush=True)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

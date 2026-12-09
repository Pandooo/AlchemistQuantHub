import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from main_health import DOMAINS, digest, require, save


def tasks(args):
    root = Path(__file__).parent
    common = ["--project", str(args.project), "--code-dir", str(args.code_dir)]
    if args.phase == "health":
        return [(f"{key}_{year}", [sys.executable, str(root / "main_health.py"), "evaluate", *common,
                                  "--output", str(args.output / "audit"), "--keys", key,
                                  "--years", str(year), "--days", "60", "--threads", str(args.threads),
                                  "--device", "cpu", "--cpu-reference-report"])
                for year in reversed(range(2016, 2027)) for key in DOMAINS]
    return [(key, [sys.executable, str(root / "infer_latest.py"), *common, "--key", key,
                   "--model", "MAIN", "--scale", "d", "--device", "cpu", "--threads", str(args.threads),
                   "--cpu-reference-report"])
            for key in DOMAINS if key not in ("csi300", "tech")]


def run(args):
    args.output.mkdir(parents=True, exist_ok=True)
    logdir = args.output / "logs" / args.phase
    logdir.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).parent
    sources = [root / name for name in ("main_cpu.py", "main_health.py", "main_health_year.py",
                                        "infer_latest.py", "assemble_models.py", "prepare_mix.py")]
    sources += [args.code_dir / "prism_vq_model.py"]
    hashes = {str(p): digest(p) for p in sources}
    with (args.output / f"{args.phase}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.phase == "health":
            source = root / "main_audit_v2/inventory.json"
            inventory = json.loads(source.read_text())
            require(not inventory["errors"] and len(inventory["records"]) == 858, "Complete clean inventory required")
            target = args.output / "audit/inventory.json"
            if target.exists():
                require(json.loads(target.read_text()) == inventory, "Inventory changed")
            else:
                save(target, inventory)
        pending = tasks(args)
        total = len(pending)
        running, done, failed = {}, [], {}
        start = time.monotonic()
        env = dict(os.environ, CUDA_VISIBLE_DEVICES="", OMP_NUM_THREADS=str(args.threads),
                   MKL_NUM_THREADS=str(args.threads), OPENBLAS_NUM_THREADS=str(args.threads), PYTHONUNBUFFERED="1")
        while pending or running:
            for name, (proc, log, started) in list(running.items()):
                rc = proc.poll()
                if rc is None:
                    continue
                log.close()
                seconds = time.monotonic() - started
                if rc:
                    failed[name] = {"returncode": rc, "seconds": seconds}
                    print("FAILED", name, rc, flush=True)
                else:
                    done.append({"name": name, "seconds": seconds})
                    print("DONE", name, round(seconds, 2), flush=True)
                del running[name]
            while pending and len(running) < args.workers:
                require(all(digest(Path(p)) == h for p, h in hashes.items()), "Deployed code changed while dispatcher active")
                name, cmd = pending.pop(0)
                log = (logdir / f"{name}.log").open("ab", buffering=0)
                proc = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                        start_new_session=True, pass_fds=(lock.fileno(),))
                running[name] = proc, log, time.monotonic()
                print("START", name, proc.pid, flush=True)
            save(args.output / f"{args.phase}_status.json", {
                "total": total, "done": done, "failed": failed, "pending": len(pending),
                "running": [{"name": name, "pid": p.pid} for name, (p, _, _) in running.items()],
                "elapsed_seconds": time.monotonic() - start, "code": hashes,
                "workers": args.workers, "threads_per_worker": args.threads, "device": "cpu",
            })
            if pending or running:
                time.sleep(5)
        if failed:
            return 1
        require(all(digest(Path(p)) == h for p, h in hashes.items()), "Deployed code changed")
        if args.phase == "health":
            cmd = [sys.executable, str(root / "main_health_year.py"), "--output", str(args.output / "audit")]
        else:
            cmd = [sys.executable, str(root / "assemble_models.py"), "--project", str(args.project),
                   "--models", "MAIN", "--cpu-main"]
        rc = subprocess.call(cmd, env=env)
        if not rc:
            save(args.output / f"{args.phase}_complete.json", {
                "total": total, "elapsed_seconds": time.monotonic() - start, "code": hashes,
            })
        return rc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=("health", "latest"))
    ap.add_argument("--project", type=Path, required=True)
    ap.add_argument("--code-dir", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--threads", type=int, default=2)
    args = ap.parse_args()
    require(all(p.is_absolute() for p in (args.project, args.code_dir, args.output)), "Absolute paths required")
    require(1 <= args.workers <= 4 and 1 <= args.threads <= 2, "CPU resource cap exceeded")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())

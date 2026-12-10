#!/usr/bin/env python3
"""MAIN-gated MIX dispatcher; stdlib only. Never kills or restarts orphan children."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone


def absolute(value):
    p = Path(value)
    if not p.is_absolute():
        raise ValueError(f"Expected absolute path: {value}")
    return p


def write_json(path, data):
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))
    os.replace(tmp, path)


def claim(path):
    f = path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        return None
    except BaseException:
        f.close()
        raise
    return f


def record(f, data):
    f.seek(0)
    f.truncate()
    f.write(json.dumps(data, ensure_ascii=False))
    f.flush()
    os.fsync(f.fileno())


def complete(project, t):
    base = project / "rounds" / t["round"]
    suffix = Path("h05_l20/style6") / f"Y{t['year']}"
    pred = base / "preds" / suffix / f"s{t['seed']}.parquet"
    files = [pred, pred.with_suffix(".json"),
             base / "checkpoints" / suffix / f"stage2_s{t['seed']}.pt"]
    if all(p.is_file() for p in files):
        return True
    if pred.exists():
        raise RuntimeError("Incomplete result; manual diagnosis required: " + str(pred))
    return False


def gpu_free():
    text = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=index,memory.free", "--format=csv,noheader,nounits"],
        text=True, timeout=15)
    free = dict(tuple(map(int, row.split(","))) for row in text.strip().splitlines())
    if len(free) != 8 or any(v < 0 for v in free.values()):
        raise ValueError(f"Expected eight GPUs with valid memory.free: {free}")
    return free


def choose(t, free, running):
    candidates = []
    for gpu, memory in free.items():
        users = [r for r in running.values() if gpu in r["gpus"]]
        if (t["gpus"] > 1 and users) or len(users) >= 2 or any(len(r["gpus"]) > 1 for r in users):
            continue
        # Deliberately subtract reservations even if nvidia-smi already sees allocations.
        available = memory - sum(r["task"]["reserve_mib"] for r in users)
        if available >= t["reserve_mib"] + 1024:
            candidates.append((available, gpu))
    selected = [g for _, g in sorted(candidates, reverse=True)[:t["gpus"]]]
    return sorted(selected) if len(selected) == t["gpus"] else []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pod", required=True, choices=("0", "1"))
    parser.add_argument("--plan", required=True, type=absolute)
    parser.add_argument("--code-dir", required=True, type=absolute)
    a = parser.parse_args()
    plan = json.loads(a.plan.read_text(encoding="utf-8"))
    project, arms = absolute(plan["project"]), absolute(plan["arms_file"])
    root = project / "rounds/prism_mainmix"
    locks = root / "dispatch_locks"
    locks.mkdir(parents=True, exist_ok=True)
    pod_lock = claim(locks / f"scheduler_pod{a.pod}.lock")
    if pod_lock is None:
        raise RuntimeError("Pod scheduler/its surviving children still hold lock; do not restart")
    tasks, running, done, failed = {}, {}, set(), {}
    waiting, stopping = {"deps": [], "readiness": []}, []

    def report():
        write_json(root / f"schedule_pod{a.pod}.json", {
            "pod": int(a.pod), "pid": os.getpid(), "waiting": waiting,
            "running": [{**r["task"], "id": k, "pid": r["proc"].pid,
                         "gpus": r["gpus"], "log": r["log"]} for k, r in running.items()],
            "done": len(done), "total": len(tasks), "failed": failed,
            "stopping": bool(stopping), "updated": datetime.now(timezone.utc).isoformat()})

    def stop(signum, _frame):
        stopping.append(signum)  # Drain only; never signal children (also separate sessions).

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    try:
        for t in plan["tasks"]:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", t["round"]):
                raise ValueError(f"Unsafe round: {t['round']}")
            for field in ("year", "seed", "gpus", "reserve_mib"):
                if type(t[field]) is not int or t[field] < 0:
                    raise ValueError(f"Invalid {field}: {t}")
            if t["gpus"] not in (1, 2, 3) or t["reserve_mib"] <= 0:
                raise ValueError(f"Invalid GPU request: {t}")
            absolute(t["ready"])
            key = f"{t['round']}_{t['year']}_{t['seed']}"
            if key in tasks:
                raise ValueError(f"Duplicate task: {key}")
            tasks[key] = t
        deps = [absolute(p) for p in plan["dependencies"][a.pod]]
        if not deps:
            raise ValueError("MAIN dependencies must not be empty")
        ready = sorted({t["ready"] for t in tasks.values()})
        while True:
            waiting["deps"] = [str(p) for p in deps if not p.is_file()]
            waiting["readiness"] = [p for p in ready if not Path(p).is_file()]
            for p in deps:
                if p.is_file() and int(p.read_text().strip()) != 0:
                    raise RuntimeError(f"MAIN dependency failed: {p}")
            report()
            if stopping or not waiting["deps"]:
                break
            time.sleep(30)
        if not stopping and (not arms.is_file() or not (a.code_dir / "train_r4.py").is_file()):
            raise FileNotFoundError("arms_file or code-dir/train_r4.py missing")
        # 全A 30分钟要 3 张整卡: 两个 Pod 都排在全部其他任务之后, 不再与单卡任务抢卡 (用户 2026-12-04)
        base = list(tasks) if a.pod == "0" else list(reversed(tasks))
        order = sorted(base, key=lambda k: tasks[k]["round"] == "PRISM_VQ_MIX_allA_m30")
        while True:
            for key, r in list(running.items()):
                rc = r["proc"].poll()
                if rc is None:
                    continue
                meta = r["meta"]
                meta["state"] = "pending"
                if rc != 75:
                    try:
                        if complete(project, r["task"]):
                            done.add(key)
                        else:
                            meta["failures"] = meta.get("failures", 0) + 1
                            meta["error"] = f"rc={rc}; output triplet missing"
                    except RuntimeError as exc:
                        meta.update(state="failed", error=str(exc))
                record(r["lock"], meta)
                r["lock"].close()  # Never LOCK_UN: inherited flock must survive parent death.
                del running[key]
            free, launched = None, False
            for key in order if not stopping else ():
                if key in done or key in failed or key in running:
                    continue
                if not Path(tasks[key]["ready"]).is_file():
                    continue
                f = claim(locks / f"{key}.lock")
                if f is None:
                    continue
                try:
                    t = tasks[key]
                    f.seek(0)
                    meta = json.loads(f.read() or "{}")
                    if complete(project, t):
                        done.add(key)
                        continue
                    if meta.get("state") == "running":
                        raise RuntimeError("Unacknowledged child exit; manual diagnosis required")
                    if meta.get("state") == "failed" or meta.get("failures", 0) >= 3:
                        raise RuntimeError(meta.get("error", "Retry limit reached"))
                    if stopping or launched:
                        continue
                    free = gpu_free() if free is None else free
                    selected = choose(t, free, running)
                    if not selected:
                        continue
                    env = dict(os.environ, PRISM_R2_PROJECT=str(project), PRISM_R5_ARMS=str(arms),
                               CUDA_VISIBLE_DEVICES=",".join(map(str, selected)),
                               OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", PYTHONUNBUFFERED="1")
                    meta.update(state="running", pod=int(a.pod))
                    record(f, meta)  # A crash from here on is uncertain, NOT an automatic retry.
                    log = root / f"pod{a.pod}_{key}.log"
                    cmd = [sys.executable, str(a.code_dir / "train_r4.py"), "seed", "--round", t["round"],
                           "--year", str(t["year"]), "--seed", str(t["seed"]), "--device", "cuda:0"]
                    with log.open("ab", buffering=0) as out:
                        proc = subprocess.Popen(cmd, cwd=a.code_dir, env=env, stdin=subprocess.DEVNULL,
                                                stdout=out, stderr=subprocess.STDOUT, start_new_session=True,
                                                pass_fds=(f.fileno(), pod_lock.fileno()))
                    running[key] = dict(proc=proc, lock=f, task=t, gpus=selected, meta=meta, log=str(log))
                    f = None
                    launched = True
                except RuntimeError as exc:
                    failed[key] = str(exc)
                    record(f, {"state": "failed", "error": str(exc)})
                finally:
                    if f is not None:
                        f.close()
            waiting["readiness"] = sorted({t["ready"] for k, t in tasks.items() if k not in done and not Path(t["ready"]).is_file()})
            report()
            if not running and (stopping or len(done) + len(failed) == len(tasks)):
                return 0 if len(done) == len(tasks) and not failed else 1
            time.sleep(30)  # At most one new child per tick, including rc=75 retries.
    except Exception as exc:
        failed["__scheduler__"] = f"{type(exc).__name__}: {exc}"
        print(failed["__scheduler__"], file=sys.stderr, flush=True)
        try:
            report()
        except Exception as status_exc:
            print(f"Status write failed: {status_exc}", file=sys.stderr, flush=True)
        return 1  # No wait/kill/unlock: children inherit task + pod locks and independent logs.


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"Scheduler initialization failed: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)

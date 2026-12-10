"""Per-pool MIX inference dispatcher (user 2026-12-07: pools whose training is finished are inferred and assembled first).

Difference from latest_scheduler_v2: the gate is per pool and per version. A task runs when every training task of
its round has its three output files; the old gate waited for the whole plan, so one unfinished round (all-A 30-minute
2025/2026) held back every pool. MAIN is not dispatched here: MAIN inference already ran on CPU (latest_cpu_v2).
Once the three versions of a pool have inferred, the pool score is assembled; other pods assembling at the same
time only makes this one retry on the next tick (the assembly lock is non-blocking).
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

from mix_scheduler import claim, record, write_json
from mix_scheduler_v2 import complete
from prepare_mix import DOMAINS

SCALES = ("d", "m30", "w5")


def idle_gpus():
    lines = subprocess.check_output(["nvidia-smi", "--query-gpu=index,uuid,memory.free", "--format=csv,noheader,nounits"], text=True, timeout=15).splitlines()
    used = set(subprocess.check_output(["nvidia-smi", "--query-compute-apps=gpu_uuid", "--format=csv,noheader,nounits"], text=True, timeout=15).splitlines())
    values = [tuple(s.strip() for s in line.split(",")) for line in lines]
    if len(values) != 8:
        raise RuntimeError("Expected eight GPUs")
    return [int(i) for i, uuid, free in values if uuid not in used and int(free) >= 35000]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--project", type=Path, required=True)
    p.add_argument("--code-dir", type=Path, required=True)
    p.add_argument("--pod", type=int, choices=(0, 1), required=True)
    a = p.parse_args()
    if socket.gethostname() != f"nffund-pod-{a.pod}" or os.getuid() != 1002:
        raise RuntimeError("Wrong host/account; inference must run in the selected Pod as uid1002")
    work = a.project / "rounds/prism_mainmix"
    lock = claim(work / f"latest_pod{a.pod}.lock")
    if lock is None:
        raise RuntimeError("Inference dispatcher or its children already hold the Pod lock")
    here = Path(__file__).resolve().parent
    rounds = {}
    for t in json.loads((here / "mix_plan.json").read_text(encoding="utf-8"))["tasks"]:
        rounds.setdefault(t["round"], []).append(t)
    tasks = [("MIX", key, scale) for key in DOMAINS for scale in SCALES] + [("MIX", "csi300", "w5")]
    queue = [t for i, t in enumerate(tasks) if i % 2 == a.pod]
    pools = [*DOMAINS, "csi300"]
    running, done, failed, assembling, assembled = {}, [], {}, None, []
    assemble_failures = {}
    status = work / f"latest_pod{a.pod}.json"
    finished_rounds = set()

    def ready(key, scale):
        name = f"PRISM_VQ_MIX_{key}_{scale}"
        if name not in rounds:
            return True
        if name in finished_rounds:
            return True
        if all(complete(a.project, t) for t in rounds[name]):
            finished_rounds.add(name)
            print(f"ROUND_READY {name} {time.strftime('%H:%M:%S')}", flush=True)
            return True
        return False

    def inferred(key, scale):
        name = f"PRISM_VQ_MIX_{key}_{scale}"
        if name not in rounds and (key, scale) != ("csi300", "w5"):
            return True          # 2026 predictions come from an existing round (csi300 daily / 30-minute), no extension inference
        return (work / "latest" / name / "complete.json").is_file()

    while queue or running or assembling or len(assembled) < len(pools):
        for gpu, item in list(running.items()):
            proc, name, owned = item
            rc = proc.poll()
            if rc is None:
                continue
            if rc == 0 and (work / "latest" / name / "complete.json").exists():
                done.append(name)
                record(owned, {"state": "done"})
                print(f"DONE {name} {time.strftime('%H:%M:%S')}", flush=True)
            else:
                failed[name] = rc
                record(owned, {"state": "failed", "returncode": rc})
            owned.close()
            del running[gpu]
        if assembling is not None:
            key, proc = assembling
            if proc.poll() is not None:
                if proc.returncode == 0:
                    assembled.append(key)
                    assemble_failures.pop(key, None)
                    print(f"ASSEMBLED PRISM_VQ_MIX_{key} {time.strftime('%H:%M:%S')}", flush=True)
                else:
                    assemble_failures[key] = assemble_failures.get(key, 0) + 1
                    print(f"ASSEMBLE_RETRY {key} rc={proc.returncode} (第 {assemble_failures[key]} 次)", flush=True)
                    if assemble_failures[key] >= 5:
                        failed[f"assemble:{key}"] = proc.returncode
                assembling = None
        if queue and not failed:
            ready_tasks = [t for t in queue if ready(t[1], t[2]) and not (work / "latest" / f"PRISM_VQ_{t[0]}_{t[1]}_{t[2]}" / "complete.json").is_file()]
            free = [g for g in idle_gpus() if g not in running]
            while ready_tasks and free:
                model, key, scale = ready_tasks.pop(0)
                queue.remove((model, key, scale))
                if (work / "latest" / f"PRISM_VQ_{model}_{key}_{scale}" / "complete.json").is_file():
                    done.append(f"PRISM_VQ_{model}_{key}_{scale}")   # completed earlier: its provenance names the script that produced it
                    continue
                name = f"PRISM_VQ_{model}_{key}_{scale}"
                owned = claim(work / f"{name}.latest.lock")
                if owned is None:
                    raise RuntimeError(f"Inference already running: {name}")
                owned.seek(0)
                previous = json.loads(owned.read() or "{}")
                if previous.get("state") in ("running", "failed"):
                    raise RuntimeError(f"Unacknowledged/failed inference needs inspection: {name}")
                gpu = free.pop(0)
                record(owned, {"state": "running", "pod": a.pod, "gpu": gpu})
                cmd = [sys.executable, str(here / "infer_latest_v4.py"), "--project", str(a.project), "--code-dir", str(a.code_dir),
                       "--key", key, "--model", model, "--scale", scale]
                env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu), OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", PYTHONUNBUFFERED="1")
                with (work / f"latest_{name}.log").open("ab", buffering=0) as log:
                    proc = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                            start_new_session=True, pass_fds=(lock.fileno(), owned.fileno()))
                running[gpu] = proc, name, owned
                print(f"START {name} gpu{gpu} {time.strftime('%H:%M:%S')}", flush=True)
        if assembling is None:
            for j, key in enumerate(pools):
                if j % 2 != a.pod:      # 每个池只由一个 Pod 组装 (持有该池日线与 30 分钟线任务的 Pod)
                    continue
                if key not in assembled and assemble_failures.get(key, 0) < 5 and all(inferred(key, s) for s in SCALES):
                    env = dict(os.environ, PYTHONUNBUFFERED="1")
                    proc = subprocess.Popen([sys.executable, str(here / "assemble_models.py"), "--project", str(a.project), "--models", "MIX", "--keys", key],
                                            cwd=str(a.project.parents[2]), env=env, stdin=subprocess.DEVNULL,
                                            stdout=(work / f"assemble_PRISM_VQ_MIX_{key}.log").open("ab", buffering=0),
                                            stderr=subprocess.STDOUT, start_new_session=True)
                    assembling = (key, proc)
                    break
        waiting = sorted(f"PRISM_VQ_MIX_{k}_{s}" for _, k, s in queue if not ready(k, s))
        write_json(status, {"waiting": waiting, "done": done, "failed": failed, "pending": [list(t) for t in queue],
                            "running": [{"gpu": g, "pid": v[0].pid, "name": v[1]} for g, v in running.items()],
                            "assembling": assembling[0] if assembling else None, "assembled": assembled})
        if failed and not running:
            return 1
        time.sleep(30)
    return 0


if __name__ == "__main__":
    sys.exit(main())

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

from mix_scheduler import claim, record, write_json
from prepare_mix import DOMAINS


def idle_gpus():
    lines = subprocess.check_output(["nvidia-smi", "--query-gpu=index,uuid,memory.free", "--format=csv,noheader,nounits"], text=True, timeout=15).splitlines()
    used = set(subprocess.check_output(["nvidia-smi", "--query-compute-apps=gpu_uuid", "--format=csv,noheader,nounits"], text=True, timeout=15).splitlines())
    values = [tuple(s.strip() for s in line.split(",")) for line in lines]
    if len(values) != 8:
        raise RuntimeError("Expected eight GPUs")
    return [int(i) for i, uuid, free in values if uuid not in used and int(free) >= 35000]


def training_dependencies(a, jobs):
    """训练依赖: 退出码为 0 直接通过; 非 0 不改写, 以产物为准 —— 全部任务三件套齐全才放行。"""
    from mix_scheduler_v2 import complete
    names = os.environ.get("PRISM_MIX_DEPS", "prism-mix-pod0-1203,prism-mix-pod1-1203,prism-ext-minute-1203").split(",")
    pending, failed = [], []
    for name in names:
        marker = jobs / name / "run.exitcode"
        if not marker.exists():
            pending.append(str(marker))
        elif int(marker.read_text()) != 0:
            failed.append(name)
    if failed:
        plan = json.loads((Path(__file__).with_name("mix_plan.json")).read_text(encoding="utf-8"))
        missing = [f"{t['round']}_{t['year']}_{t['seed']}" for t in plan["tasks"] if not complete(a.project, t)]
        if missing:
            raise RuntimeError(f"Dependency failed: {failed}; {len(missing)} tasks incomplete, e.g. {missing[:3]}")
    return pending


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
    jobs = a.project.parents[2] / "logs/jobs"
    tasks = [(model, key, scale) for key in DOMAINS for model, scales in (("MAIN", ("d",)), ("MIX", ("d", "m30", "w5"))) for scale in scales]
    tasks.append(("MIX", "csi300", "w5"))
    queue = [t for i, t in enumerate(tasks) if i % 2 == a.pod]
    running, done, failed = {}, [], {}
    status = work / f"latest_pod{a.pod}.json"
    while True:
        pending = training_dependencies(a, jobs)
        write_json(status, {"waiting": pending, "done": done, "failed": failed, "running": [], "total": len(queue)})
        if not pending:
            break
        time.sleep(30)
    while queue or running:
        for gpu, item in list(running.items()):
            proc, name, owned = item
            rc = proc.poll()
            if rc is None:
                continue
            marker = work / "latest" / name / "complete.json"
            if rc == 0 and marker.exists():
                done.append(name)
                record(owned, {"state": "done"})
            else:
                failed[name] = rc
                record(owned, {"state": "failed", "returncode": rc})
            owned.close()
            del running[gpu]
        if queue and not failed:
            free = [g for g in idle_gpus() if g not in running]
            if free:
                model, key, scale = queue.pop(0)
                name = f"PRISM_VQ_{model}_{key}_{scale}"
                owned = claim(work / f"{name}.latest.lock")
                if owned is None:
                    raise RuntimeError(f"Inference already running: {name}")
                owned.seek(0)
                previous = json.loads(owned.read() or "{}")
                if previous.get("state") in ("running", "failed"):
                    raise RuntimeError(f"Unacknowledged/failed inference needs inspection: {name}")
                gpu = free[0]
                record(owned, {"state": "running", "pod": a.pod, "gpu": gpu})
                cmd = [sys.executable, str(Path(__file__).with_name("infer_latest.py")), "--project", str(a.project),
                       "--code-dir", str(a.code_dir), "--key", key, "--model", model, "--scale", scale]
                env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu), OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", PYTHONUNBUFFERED="1")
                with (work / f"latest_{name}.log").open("ab", buffering=0) as log:
                    proc = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                            start_new_session=True, pass_fds=(lock.fileno(), owned.fileno()))
                running[gpu] = proc, name, owned
        write_json(status, {"waiting": [], "done": done, "failed": failed, "pending": queue,
                            "running": [{"gpu": g, "pid": v[0].pid, "name": v[1]} for g, v in running.items()]})
        if failed and not running:
            return 1
        if queue or running:
            time.sleep(30)
    return 0


if __name__ == "__main__":
    sys.exit(main())

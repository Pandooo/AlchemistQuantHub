#!/usr/bin/env python3
"""FactorGCL r3 资产定价升级多卡非 root 调度器 (P14)。

在 nffund-pod-0 的 8 张 RTX PRO 5000 (73 GiB) 上通过文件锁队列并行调度单个研究臂全部 55 个任务 (y2016..y2026 x seed 0..4),
每个任务完成 train + predict 后自动落盘 done 标志, 全部完成后自动执行 5 种子集成。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def _log(msg: str) -> None:
    print(f"[sched-r3 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _acquire_lock(lock_path: Path) -> bool:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"{os.getpid()} {time.strftime('%Y-%m-%d %H:%M:%S')}\n".encode("utf-8"))
        os.close(fd)
        return True
    except FileExistsError:
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL r3 多卡调度器")
    ap.add_argument("--arm", required=True, choices=("w5_apt", "d1_apt", "w5_a158"))
    ap.add_argument("--base-pack", type=Path, required=True)
    ap.add_argument("--mf-pack", type=Path, default=None)
    ap.add_argument("--a158-dir", type=Path, default=None)
    ap.add_argument("--round-dir", type=Path, required=True)
    ap.add_argument("--gpus", default="0,1,2,3,4,5,6,7")
    ap.add_argument("--slots-per-gpu", type=int, default=2)
    ap.add_argument("--splits", default=",".join(f"y{y}" for y in range(2016, 2027)))
    ap.add_argument("--seeds", default="0,1,2,3,4")
    ap.add_argument("--skip-ensemble", action="store_true")
    args = ap.parse_args()

    train_py = Path(__file__).resolve().parent / "train_r3_apt.py"
    gpus = [int(g) for g in args.gpus.split(",") if g.strip()]
    splits = [s.strip() for s in args.splits.split(",") if s.strip()]
    seeds = [int(s) for s in args.seeds.split(",") if s.strip()]
    tasks = [(sp, sd) for sp in splits for sd in seeds]

    lock_dir = args.round_dir / "locks"
    log_dir = args.round_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []

    def _worker(worker_id: int, gpu_id: int) -> None:
        env = os.environ.copy()
        env["CUDA_VISIBLE_DEVICES"] = str(gpu_id)
        env["OMP_NUM_THREADS"] = "2"
        env["MKL_NUM_THREADS"] = "2"
        for sp, sd in tasks:
            done_p = args.round_dir / "preds" / f"oos_{sp}_s{sd}.done.json"
            if done_p.exists():
                continue
            lp = lock_dir / f"{sp}_s{sd}.lock"
            if not _acquire_lock(lp):
                continue
            try:
                if done_p.exists():
                    continue
                cmd = [
                    sys.executable,
                    str(train_py),
                    "train-pred",
                    "--arm", args.arm,
                    "--split", sp,
                    "--seed", str(sd),
                    "--base-pack", str(args.base_pack),
                    "--round-dir", str(args.round_dir),
                    "--device", "cuda:0",
                ]
                if args.mf_pack is not None:
                    cmd.extend(["--mf-pack", str(args.mf_pack)])
                if args.a158_dir is not None:
                    cmd.extend(["--a158-dir", str(args.a158_dir)])
                t0 = time.time()
                lf = log_dir / f"{sp}_s{sd}.log"
                with open(lf, "w", encoding="utf-8") as fh:
                    rc = subprocess.run(cmd, env=env, stdout=fh, stderr=subprocess.STDOUT).returncode
                if rc == 0 and done_p.exists():
                    _log(f"[OK] {args.arm} {sp} s{sd} gpu={gpu_id} w={worker_id} ({time.time()-t0:.1f}s)")
                else:
                    msg = f"{args.arm} {sp} s{sd} rc={rc}"
                    _log(f"[FAIL] {msg} -> {lf}")
                    failures.append(msg)
            finally:
                lp.unlink(missing_ok=True)

    worker_gpus = [g for g in gpus for _ in range(args.slots_per_gpu)]
    _log(f"启动 {args.arm}: {len(tasks)} 任务, {len(worker_gpus)} 并发槽位 (GPUs={gpus}, slots/gpu={args.slots_per_gpu})")
    t_all = time.time()
    with ThreadPoolExecutor(max_workers=len(worker_gpus)) as ex:
        futs = [ex.submit(_worker, wi, g) for wi, g in enumerate(worker_gpus)]
        for f in futs:
            f.result()

    if failures:
        raise SystemExit(f"有 {len(failures)} 个任务失败: {failures[:5]}")
    _log(f"[{args.arm}] 全部 {len(tasks)} 任务完成 ({time.time()-t_all:.1f}s)")

    if not args.skip_ensemble:
        cmd_e = [
            sys.executable,
            str(train_py),
            "ensemble",
            "--arm", args.arm,
            "--seeds", args.seeds,
            "--base-pack", str(args.base_pack),
            "--round-dir", str(args.round_dir),
        ]
        rc = subprocess.run(cmd_e).returncode
        if rc != 0:
            raise SystemExit(f"集成失败 rc={rc}")


if __name__ == "__main__":
    main()

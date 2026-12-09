#!/usr/bin/env python3
"""FactorGCL r5 多卡多臂联合调度器 (依次/并行跑完 w5_l20_6ch / w5_l30_6ch / w5_l20_a158 共 165 任务并各自集成)。"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def _log(msg: str) -> None:
    print(f"[sched-r5 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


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
    ap = argparse.ArgumentParser(description="FactorGCL r5 多卡调度器")
    ap.add_argument("--arms", default="w5_l20_6ch,w5_l30_6ch,w5_l20_a158")
    ap.add_argument("--base-pack", type=Path, required=True)
    ap.add_argument("--w5-pack", type=Path, required=True)
    ap.add_argument("--a158-dir", type=Path, required=True)
    ap.add_argument("--rounds-root", type=Path, required=True)
    ap.add_argument("--gpus", default="0,1,2,3,4,5,6,7")
    ap.add_argument("--slots-per-gpu", type=int, default=2)
    ap.add_argument("--splits", default=",".join(f"y{y}" for y in range(2016, 2027)))
    ap.add_argument("--seeds", default="0,1,2,3,4")
    args = ap.parse_args()

    train_py = Path(__file__).resolve().parent / "train_r5_pricing.py"
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    gpus = [int(g) for g in args.gpus.split(",") if g.strip()]
    splits = [s.strip() for s in args.splits.split(",") if s.strip()]
    seeds = [int(s) for s in args.seeds.split(",") if s.strip()]

    # 三臂混合任务池, 让 8 卡 16 槽持续满载直至全部 165 任务完成
    tasks: list[tuple[str, str, int]] = [(arm, sp, sd) for arm in arms for sp in splits for sd in seeds]
    for arm in arms:
        (args.rounds_root / f"r5_{arm}" / "logs").mkdir(parents=True, exist_ok=True)
        (args.rounds_root / f"r5_{arm}" / "locks").mkdir(parents=True, exist_ok=True)
        (args.rounds_root / f"r5_{arm}" / "preds").mkdir(parents=True, exist_ok=True)
        (args.rounds_root / f"r5_{arm}" / "metrics").mkdir(parents=True, exist_ok=True)

    failures: list[str] = []

    def _worker(wi: int, gpu_id: int) -> None:
        env = os.environ.copy()
        env["CUDA_VISIBLE_DEVICES"] = str(gpu_id)
        env["OMP_NUM_THREADS"] = "2"
        env["MKL_NUM_THREADS"] = "2"
        for arm, sp, sd in tasks:
            rdir = args.rounds_root / f"r5_{arm}"
            done_p = rdir / "preds" / f"oos_{sp}_s{sd}.done.json"
            if done_p.exists():
                continue
            lp = rdir / "locks" / f"{sp}_s{sd}.lock"
            if not _acquire_lock(lp):
                continue
            try:
                if done_p.exists():
                    continue
                cmd = [
                    sys.executable, str(train_py), "train-pred",
                    "--arm", arm, "--split", sp, "--seed", str(sd),
                    "--base-pack", str(args.base_pack),
                    "--round-dir", str(rdir),
                    "--device", "cuda:0",
                ]
                if "a158" in arm:
                    cmd.extend(["--a158-dir", str(args.a158_dir)])
                else:
                    cmd.extend(["--mf-pack", str(args.w5_pack)])
                t0 = time.time()
                lf = rdir / "logs" / f"{sp}_s{sd}.log"
                with open(lf, "w", encoding="utf-8") as fh:
                    rc = subprocess.run(cmd, env=env, stdout=fh, stderr=subprocess.STDOUT).returncode
                if rc == 0 and done_p.exists():
                    _log(f"[OK] r5_{arm} {sp} s{sd} gpu={gpu_id} w={wi} ({time.time()-t0:.1f}s)")
                else:
                    msg = f"r5_{arm} {sp} s{sd} rc={rc}"
                    _log(f"[FAIL] {msg} -> {lf}")
                    failures.append(msg)
            finally:
                lp.unlink(missing_ok=True)

    worker_gpus = [g for g in gpus for _ in range(args.slots_per_gpu)]
    _log(f"启动 r5 三臂联合训练: arms={arms}, 共 {len(tasks)} 任务, {len(worker_gpus)} 并发槽位")
    t_all = time.time()
    with ThreadPoolExecutor(max_workers=len(worker_gpus)) as ex:
        futs = [ex.submit(_worker, wi, g) for wi, g in enumerate(worker_gpus)]
        for f in futs:
            f.result()

    if failures:
        raise SystemExit(f"有 {len(failures)} 个任务失败: {failures[:10]}")
    _log(f"[r5] 全部 {len(tasks)} 任务完成 ({time.time()-t_all:.1f}s)，开始三臂 5 种子集成...")

    for arm in arms:
        rdir = args.rounds_root / f"r5_{arm}"
        rc = subprocess.run([
            sys.executable, str(train_py), "ensemble",
            "--arm", arm, "--seeds", args.seeds,
            "--base-pack", str(args.base_pack), "--round-dir", str(rdir),
        ]).returncode
        if rc != 0:
            raise SystemExit(f"r5_{arm} 集成失败 rc={rc}")
    _log("[r5] 全部三臂训练与集成完毕!")


if __name__ == "__main__":
    main()

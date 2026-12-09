#!/usr/bin/env python3
"""FactorGCL r2 多频 (w5 / m30) GPU Pod 个人身份多卡并发调度器 (dl-train/SKILL.md §6)。"""

from __future__ import annotations

import argparse
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

TRAIN_SCRIPT = Path(__file__).resolve().parent / "train_r2_mf.py"
STOP_REQUESTED = False


def _on_sig(signum, _frame):
    global STOP_REQUESTED
    STOP_REQUESTED = True
    log(f"收到信号 {signum}, 停止派发新任务并等待在跑子进程结束...")


def log(msg: str) -> None:
    print(f"[sched-mf {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def query_gpus() -> list[dict]:
    out = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=index,memory.free,memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
        text=True,
    )
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 4:
            gpus.append({"index": int(parts[0]), "free_mib": int(parts[1]), "used_mib": int(parts[2]), "util": int(parts[3])})
    return gpus


def task_done(round_dir: Path, freq: str, split: str, seed: int) -> bool:
    ckpt = round_dir / "checkpoints" / freq / f"{split}_seed{seed}.pt"
    resume = ckpt.with_name(ckpt.name + ".resume.pt")
    pred = round_dir / "preds" / freq / f"{split}_seed{seed}.parquet"
    return ckpt.exists() and (not resume.exists()) and pred.exists() and pred.with_suffix(".json").exists()


def main() -> int:
    ap = argparse.ArgumentParser(description="FactorGCL 多频多卡调度器 (禁止 root)")
    ap.add_argument("--freq", choices=("w5", "m30"), required=True)
    ap.add_argument("--splits", default="")
    ap.add_argument("--seeds", default="0,1,2,3,4")
    ap.add_argument("--gpus", default="")
    ap.add_argument("--reserve-mib", type=int, default=8000)
    ap.add_argument("--max-per-gpu", type=int, default=2)
    ap.add_argument("--poll-sec", type=int, default=4)
    ap.add_argument("--base-pack", type=Path, required=True)
    ap.add_argument("--mf-pack", type=Path, required=True)
    ap.add_argument("--round-dir", type=Path, required=True)
    ap.add_argument("--no-ensemble", action="store_true")
    args = ap.parse_args()

    uid = os.getuid()
    if uid == 0:
        raise SystemExit("❌ 严禁以 root (uid=0) 运行!")

    signal.signal(signal.SIGTERM, _on_sig)
    signal.signal(signal.SIGINT, _on_sig)

    log_dir = args.round_dir / "logs" / args.freq
    log_dir.mkdir(parents=True, exist_ok=True)
    splits = [s.strip() for s in args.splits.split(",") if s.strip()] or [f"y{y}" for y in range(2016, 2027)]
    seeds = [int(s.strip()) for s in args.seeds.split(",") if s.strip()]
    allowed_gpus = {int(g.strip()) for g in args.gpus.split(",") if g.strip()} if args.gpus else None

    tasks = [(sp, sd) for sp in splits for sd in seeds]
    pending = [t for t in tasks if not task_done(args.round_dir, args.freq, t[0], t[1])]
    log(
        f"启动多频调度器 | host={socket.gethostname()} uid={uid} freq={args.freq} "
        f"done={len(tasks)-len(pending)}/{len(tasks)} max_per_gpu={args.max_per_gpu} reserve={args.reserve_mib}MiB"
    )

    running: dict[tuple[str, int], dict] = {}
    failed: list[tuple[str, int, int]] = []

    while pending or running:
        finished = []
        for key, info in list(running.items()):
            rc = info["proc"].poll()
            if rc is not None:
                info["fp"].close()
                elapsed = time.time() - info["t0"]
                sp, sd = key
                if rc == 0 and task_done(args.round_dir, args.freq, sp, sd):
                    log(f"[DONE] {args.freq} {sp} s{sd} on cuda:{info['gpu']} ({elapsed:.1f}s)")
                else:
                    log(f"[FAIL] {args.freq} {sp} s{sd} on cuda:{info['gpu']} rc={rc} ({elapsed:.1f}s)")
                    failed.append((sp, sd, rc))
                finished.append(key)
        for key in finished:
            running.pop(key, None)

        if pending and not STOP_REQUESTED:
            gpus = query_gpus()
            if allowed_gpus is not None:
                gpus = [g for g in gpus if g["index"] in allowed_gpus]
            per_gpu_cnt: dict[int, int] = {}
            per_gpu_res: dict[int, int] = {}
            for info in running.values():
                gi = info["gpu"]
                per_gpu_cnt[gi] = per_gpu_cnt.get(gi, 0) + 1
                if time.time() - info["t0"] < 35.0:
                    per_gpu_res[gi] = per_gpu_res.get(gi, 0) + args.reserve_mib

            cands = []
            for g in gpus:
                gi = g["index"]
                if per_gpu_cnt.get(gi, 0) >= args.max_per_gpu:
                    continue
                eff_free = g["free_mib"] - per_gpu_res.get(gi, 0)
                if eff_free >= args.reserve_mib:
                    cands.append((eff_free, -per_gpu_cnt.get(gi, 0), gi))

            if cands:
                cands.sort(reverse=True)
                eff_free, _, chosen_gpu = cands[0]
                sp, sd = pending.pop(0)
                lp = log_dir / f"{sp}_seed{sd}.log"
                fp = lp.open("a", encoding="utf-8")
                cmd = [
                    sys.executable, str(TRAIN_SCRIPT), "train",
                    "--freq", args.freq, "--split", sp, "--seed", str(sd),
                    "--base-pack", str(args.base_pack),
                    "--mf-pack", str(args.mf_pack),
                    "--round-dir", str(args.round_dir),
                    "--device", f"cuda:{chosen_gpu}",
                ]
                proc = subprocess.Popen(cmd, stdout=fp, stderr=subprocess.STDOUT)
                running[(sp, sd)] = {"proc": proc, "gpu": chosen_gpu, "t0": time.time(), "fp": fp}
                log(f"[LAUNCH] {args.freq} {sp} s{sd} -> cuda:{chosen_gpu} (eff_free={eff_free}MiB, run={len(running)}, pend={len(pending)})")

        if pending or running:
            time.sleep(args.poll_sec)

    if failed:
        log(f"❌ 存在失败任务: {failed}")
        return 1
    if STOP_REQUESTED:
        return 2
    if not args.no_ensemble:
        subprocess.check_call([
            sys.executable, str(TRAIN_SCRIPT), "ensemble",
            "--freq", args.freq, "--seeds", args.seeds,
            "--base-pack", str(args.base_pack), "--round-dir", str(args.round_dir),
        ])
    log(f"✅ {args.freq} 调度全部完成!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

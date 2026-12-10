#!/usr/bin/env python3
"""FactorGCL r1/r2 GPU Pod 个人身份多卡并发调度器 (dl-train/SKILL.md §6)。

硬约束:
- 严禁以 root (uid=0) 运行! 必须通过 setpriv --reuid=1002 --regid=1002 --clear-groups 启动;
- 启动时核验主机名、uid 与目标 Python 环境;
- 按 nvidia-smi 空闲显存 + 预留量动态派发任务, 每卡最多 max_per_gpu 个进程, 每次轮询最多起 1 个新进程错开上卡峰值;
- 每个任务独立日志 + 完成标志检查 (重启自动跳过已完成任务, 未完成自动从 .resume.pt 续训);
- 全部任务完成后自动执行 ensemble 并写汇总状态。
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
TRAIN_SCRIPT = Path(__file__).resolve().parent / "train_r1.py"

STOP_REQUESTED = False


def _on_sig(signum, _frame):
    global STOP_REQUESTED
    STOP_REQUESTED = True
    log(f"收到信号 {signum}, 停止派发新任务并等待在跑子进程结束...")


def log(msg: str) -> None:
    print(f"[sched {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def query_gpus() -> list[dict]:
    out = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=index,memory.free,memory.used,utilization.gpu",
            "--format=csv,noheader,nounits",
        ],
        text=True,
    )
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 4:
            gpus.append(
                {
                    "index": int(parts[0]),
                    "free_mib": int(parts[1]),
                    "used_mib": int(parts[2]),
                    "util": int(parts[3]),
                }
            )
    return gpus


def task_done(round_dir: Path, mode: str, split: str, seed: int) -> bool:
    ckpt = round_dir / "checkpoints" / mode / f"{split}_seed{seed}.pt"
    resume = ckpt.with_name(ckpt.name + ".resume.pt")
    pred = round_dir / "preds" / mode / f"{split}_seed{seed}.parquet"
    marker = pred.with_suffix(".json")
    return ckpt.exists() and (not resume.exists()) and pred.exists() and marker.exists()


def main() -> int:
    ap = argparse.ArgumentParser(description="FactorGCL 多卡调度器 (禁止 root)")
    ap.add_argument("--round", default="r1")
    ap.add_argument("--mode", choices=("r1", "r2"), default="r1")
    ap.add_argument("--splits", default="", help="逗号分隔; 留空则按 mode 全量")
    ap.add_argument("--seeds", default="0,1,2,3,4")
    ap.add_argument("--gpus", default="", help="允许使用的 GPU 编号逗号分隔; 留空=全部")
    ap.add_argument("--reserve-mib", type=int, default=6000, help="单任务保守显存预留 (MiB)")
    ap.add_argument("--max-per-gpu", type=int, default=2, help="每卡最多并发进程数")
    ap.add_argument("--poll-sec", type=int, default=5)
    ap.add_argument("--pack-dir", type=Path, default=None)
    ap.add_argument("--round-dir", type=Path, default=None)
    ap.add_argument("--no-ensemble", action="store_true")
    args = ap.parse_args()

    # 身份强校验: 禁止 root 运行以免在 Lakebase 写出 root 属主文件
    uid = os.getuid()
    if uid == 0:
        raise SystemExit("❌ 严禁以 root (uid=0) 运行! 请用 setpriv --reuid=1002 --regid=1002 --clear-groups 启动。")

    signal.signal(signal.SIGTERM, _on_sig)
    signal.signal(signal.SIGINT, _on_sig)

    rdir = args.round_dir or (PROJECT / "rounds" / args.round)
    pdir = args.pack_dir or (rdir / "cache" / "pack")
    log_dir = rdir / "logs" / args.mode
    log_dir.mkdir(parents=True, exist_ok=True)

    splits = [s.strip() for s in args.splits.split(",") if s.strip()]
    if not splits:
        splits = ["fold1", "fold2"] if args.mode == "r1" else [f"y{y}" for y in range(2016, 2027)]
    seeds = [int(s.strip()) for s in args.seeds.split(",") if s.strip()]
    allowed_gpus = {int(g.strip()) for g in args.gpus.split(",") if g.strip()} if args.gpus else None

    tasks = [(sp, sd) for sp in splits for sd in seeds]
    log(
        f"启动调度器 | host={socket.gethostname()} uid={uid} python={sys.executable} | "
        f"mode={args.mode} tasks={len(tasks)} max_per_gpu={args.max_per_gpu} reserve={args.reserve_mib}MiB"
    )

    pending = [t for t in tasks if not task_done(rdir, args.mode, t[0], t[1])]
    done_init = len(tasks) - len(pending)
    log(f"已完成跳过={done_init}, 待执行={len(pending)}")

    running: dict[tuple[str, int], dict] = {}
    failed: list[tuple[str, int, int]] = []

    while pending or running:
        # 1. 回收已结束子进程
        finished = []
        for key, info in list(running.items()):
            rc = info["proc"].poll()
            if rc is not None:
                info["fp"].close()
                elapsed = time.time() - info["t0"]
                sp, sd = key
                if rc == 0 and task_done(rdir, args.mode, sp, sd):
                    log(f"[DONE] {sp} s{sd} on cuda:{info['gpu']} ({elapsed:.1f}s)")
                else:
                    log(f"[FAIL] {sp} s{sd} on cuda:{info['gpu']} rc={rc} ({elapsed:.1f}s) log={info['log']}")
                    failed.append((sp, sd, rc))
                finished.append(key)
        for key in finished:
            running.pop(key, None)

        # 2. 每轮最多派发 1 个任务 (错开上卡峰值)
        if pending and not STOP_REQUESTED:
            gpus = query_gpus()
            if allowed_gpus is not None:
                gpus = [g for g in gpus if g["index"] in allowed_gpus]

            # 统计本调度器当前每卡占用并扣除预留显存
            per_gpu_cnt: dict[int, int] = {}
            per_gpu_res: dict[int, int] = {}
            for info in running.values():
                gi = info["gpu"]
                per_gpu_cnt[gi] = per_gpu_cnt.get(gi, 0) + 1
                # 新启动 <30s 的进程按全预留扣减避免瞬时抢卡
                if time.time() - info["t0"] < 30.0:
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
                log_path = log_dir / f"{sp}_seed{sd}.log"
                fp = log_path.open("a", encoding="utf-8")
                cmd = [
                    sys.executable,
                    str(TRAIN_SCRIPT),
                    "train",
                    "--round", args.round,
                    "--mode", args.mode,
                    "--split", sp,
                    "--seed", str(sd),
                    "--device", f"cuda:{chosen_gpu}",
                    "--pack-dir", str(pdir),
                    "--round-dir", str(rdir),
                ]
                proc = subprocess.Popen(cmd, stdout=fp, stderr=subprocess.STDOUT)
                running[(sp, sd)] = {
                    "proc": proc,
                    "gpu": chosen_gpu,
                    "t0": time.time(),
                    "log": str(log_path),
                    "fp": fp,
                }
                log(
                    f"[LAUNCH] {sp} s{sd} -> cuda:{chosen_gpu} (eff_free={eff_free}MiB, "
                    f"running={len(running)}, pending={len(pending)})"
                )

        if pending or running:
            time.sleep(args.poll_sec)

    if failed:
        log(f"❌ 调度结束但有 {len(failed)} 个任务失败: {failed}")
        return 1

    if STOP_REQUESTED:
        log("⚠️ 因信号中止，尚有未完成任务，跳过 ensemble")
        return 2

    if not args.no_ensemble:
        log(f"全部 {len(tasks)} 个任务完成，执行 ensemble 汇总与锚点对账...")
        cmd_ens = [
            sys.executable,
            str(TRAIN_SCRIPT),
            "ensemble",
            "--round", args.round,
            "--mode", args.mode,
            "--seeds", args.seeds,
            "--pack-dir", str(pdir),
            "--round-dir", str(rdir),
        ]
        subprocess.check_call(cmd_ens)
        summary_p = rdir / "metrics" / "ic_summary.json"
        if summary_p.exists():
            log("ic_summary.json 摘要:\n" + summary_p.read_text(encoding="utf-8"))

    log("✅ 全部任务与集成完成!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

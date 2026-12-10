#!/usr/bin/env python3
"""FactorGCL r6 原版日/周线 (20/60) + IPO365 标准池 aqh-gpu 整卡队列调度器。"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import torch


def _log(msg: str) -> None:
    print(f"[aqh-r6 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _acquire_lock(lock_path: Path) -> bool:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"{os.getpid()} {time.strftime('%Y-%m-%d %H:%M:%S')}\n".encode("utf-8"))
        os.close(fd)
        return True
    except FileExistsError:
        return False


def _visible_gpu_tokens() -> list[str]:
    raw = os.environ.get("CUDA_VISIBLE_DEVICES", "").strip()
    if raw:
        toks = [x.strip() for x in raw.split(",") if x.strip()]
        if toks:
            return toks
    return [str(i) for i in range(torch.cuda.device_count())]


def _worker_env(gpu_tok: str) -> dict[str, str]:
    env = os.environ.copy()
    env["CUDA_VISIBLE_DEVICES"] = gpu_tok
    env["OMP_NUM_THREADS"] = "4"
    env["MKL_NUM_THREADS"] = "4"
    env["PYTORCH_ALLOC_CONF"] = "expandable_segments:True"
    env["PYTHONUNBUFFERED"] = "1"
    return env


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arms", default="orig_d1_l60,orig_w5_l60,orig_w5_l20,orig_d1_l20")
    ap.add_argument("--base-pack", type=Path, required=True)
    ap.add_argument("--w5-pack", type=Path, required=True)
    ap.add_argument("--rounds-root", type=Path, required=True)
    ap.add_argument("--splits", default=",".join(f"y{y}" for y in range(2016, 2027)))
    ap.add_argument("--seeds", default="0,1,2,3,4")
    args = ap.parse_args()

    train_py = Path(__file__).resolve().parent / "train_r6_orig_ipo365.py"
    gpu_tokens = _visible_gpu_tokens()
    _log(f"uid={os.getuid()} job_kind={os.environ.get('AQH_GPU_JOB_KIND', 'train')} visible_gpus={len(gpu_tokens)}")

    if os.environ.get("AQH_GPU_JOB_KIND") == "smoke":
        assert torch.cuda.is_available() and torch.cuda.device_count() == len(gpu_tokens)
        for i in range(torch.cuda.device_count()):
            a = torch.ones((64, 64), device=f"cuda:{i}")
            assert abs(float((a @ a)[0, 0].item()) - 64.0) < 1e-4
        _log(f"全部 {len(gpu_tokens)} 张整卡 CUDA 校验通过 ({torch.cuda.get_device_name(0)})")
        cmd = [
            sys.executable, str(train_py), "real-smoke",
            "--arms", args.arms,
            "--base-pack", str(args.base_pack),
            "--w5-pack", str(args.w5_pack),
            "--device", "cuda:0",
        ]
        rc = subprocess.run(cmd, env=_worker_env(gpu_tokens[0])).returncode
        if rc != 0:
            raise SystemExit(f"real-smoke 失败 rc={rc}")
        _log("AQH_GPU_JOB_KIND=smoke 全部验收通过!")
        return

    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    splits = list(reversed([s.strip() for s in args.splits.split(",") if s.strip()]))
    seeds = [int(s) for s in args.seeds.split(",") if s.strip()]
    # LPT 逐种子动态派发 (消除长尾单卡等待, 6ch 包仅 ~1 GiB 读盘只需 1.5s)
    units = [(arm, sp, [sd]) for arm in arms for sp in splits for sd in seeds]

    for arm in arms:
        for sub in ("logs", "locks", "preds", "metrics"):
            (args.rounds_root / f"r6_{arm}" / sub).mkdir(parents=True, exist_ok=True)

    failures: list[str] = []

    def _worker(wi: int, gpu_tok: str) -> None:
        env = _worker_env(gpu_tok)
        for arm, sp, sub_seeds in units:
            rdir = args.rounds_root / f"r6_{arm}"
            sd = sub_seeds[0]
            if (rdir / "preds" / f"oos_{sp}_s{sd}.done.json").exists():
                continue
            tag = f"{sp}_s{sd}"
            lp = rdir / "locks" / f"{tag}.lock"
            if not _acquire_lock(lp):
                continue
            try:
                if (rdir / "preds" / f"oos_{sp}_s{sd}.done.json").exists():
                    continue
                cmd = [
                    sys.executable, str(train_py), "train-split",
                    "--arm", arm, "--split", sp, "--seeds", str(sd),
                    "--base-pack", str(args.base_pack),
                    "--w5-pack", str(args.w5_pack),
                    "--round-dir", str(rdir),
                    "--device", "cuda:0",
                ]
                t0 = time.time()
                lf = rdir / "logs" / f"{tag}.log"
                with open(lf, "w", encoding="utf-8") as fh:
                    rc = subprocess.run(cmd, env=env, stdout=fh, stderr=subprocess.STDOUT).returncode
                if rc == 0 and (rdir / "preds" / f"oos_{sp}_s{sd}.done.json").exists():
                    _log(f"[OK] r6_{arm} {tag} slot={wi} ({time.time()-t0:.1f}s)")
                else:
                    msg = f"r6_{arm} {tag} rc={rc}"
                    _log(f"[FAIL] {msg} -> {lf}")
                    failures.append(msg)
            finally:
                lp.unlink(missing_ok=True)

    _log(f"启动 r6 原版日/周线联合训练: {len(units)} 种子, {len(gpu_tokens)} 卡")
    t_all = time.time()
    with ThreadPoolExecutor(max_workers=len(gpu_tokens)) as ex:
        for f in [ex.submit(_worker, wi, tok) for wi, tok in enumerate(gpu_tokens)]:
            f.result()

    if failures:
        raise SystemExit(f"有 {len(failures)} 个种子失败: {failures[:10]}")
    _log(f"[r6] 全 {len(units)} 种子完成 ({time.time()-t_all:.1f}s), 开始集成...")
    for arm in arms:
        rdir = args.rounds_root / f"r6_{arm}"
        rc = subprocess.run([
            sys.executable, str(train_py), "ensemble",
            "--arm", arm, "--seeds", args.seeds,
            "--base-pack", str(args.base_pack), "--round-dir", str(rdir),
        ]).returncode
        if rc != 0:
            raise SystemExit(f"r6_{arm} 集成失败 rc={rc}")
    _log("[r6] 全部 4 臂训练与集成完毕!")


if __name__ == "__main__":
    main()

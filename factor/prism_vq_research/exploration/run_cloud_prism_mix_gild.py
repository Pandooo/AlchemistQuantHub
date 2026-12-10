#!/usr/bin/env python3
"""PRISM-VQ r10 全A 纯聚源 + IPO365 MIX (d1 + w5) aqh-gpu 整卡队列调度器。

严格遵循 aqh-gpu-queue 与 dl-train 规范:
  - AQH_GPU_JOB_KIND=smoke: 校验全部分配整卡 CUDA + 用真实聚源 IPO365 包对每个臂跑 1 轮短冒烟;
  - 正式训练: LPT 倒序年份动态派发 (2026 -> 2016, 先跑长训练窗消除长尾单卡空转), 文件锁防双写,
             逐种子完成后自动执行 ensemble-arm 与 ensemble-mix。
"""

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
    print(f"[aqh-prism-r10 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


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
    env["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
    env["PYTHONUNBUFFERED"] = "1"
    return env


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm-feats", required=True, help="如 d1=/lakebase/panyue/private/features/...,w5=/lakebase/panyue/private/features/...")
    ap.add_argument("--labels-dir", type=Path, required=True)
    ap.add_argument("--pool-path", type=Path, required=True)
    ap.add_argument("--round-dir", type=Path, required=True)
    ap.add_argument("--years", default=",".join(str(y) for y in range(2016, 2027)))
    ap.add_argument("--seeds", default="0,1,2,3,4")
    args = ap.parse_args()

    arm_map = dict(kv.split("=", 1) for kv in args.arm_feats.split(",") if kv.strip())
    arms = list(arm_map.keys())
    train_py = Path(__file__).resolve().parent / "train_prism_mix_gild.py"
    gpu_tokens = _visible_gpu_tokens()
    _log(f"uid={os.getuid()} job_kind={os.environ.get('AQH_GPU_JOB_KIND', 'train')} visible_gpus={len(gpu_tokens)} arms={arms}")

    if os.environ.get("AQH_GPU_JOB_KIND") == "smoke":
        assert torch.cuda.is_available() and torch.cuda.device_count() == len(gpu_tokens)
        for i in range(torch.cuda.device_count()):
            a = torch.ones((64, 64), device=f"cuda:{i}")
            assert abs(float((a @ a)[0, 0].item()) - 64.0) < 1e-4
        _log(f"全部 {len(gpu_tokens)} 张整卡 CUDA 校验通过 ({torch.cuda.get_device_name(0)})")
        cmd = [
            sys.executable,
            str(train_py),
            "real-smoke",
            "--arm-feats",
            args.arm_feats,
            "--labels-dir",
            str(args.labels_dir),
            "--pool-path",
            str(args.pool_path),
            "--device",
            "cuda:0",
        ]
        rc = subprocess.run(cmd, env=_worker_env(gpu_tokens[0])).returncode
        if rc != 0:
            raise SystemExit(f"real-smoke 失败 rc={rc}")
        _log("AQH_GPU_JOB_KIND=smoke 全部验收通过!")
        return

    years = sorted([int(y) for y in args.years.split(",") if y.strip()], reverse=True)
    seeds = [int(s) for s in args.seeds.split(",") if s.strip()]
    # LPT 派发: 先排大年份 (2026..2016), 两臂交替均衡推进
    units = [(arm, y, sd) for y in years for arm in arms for sd in seeds]

    for arm in arms:
        for sub in ("logs", "locks", "preds", "checkpoints"):
            (args.round_dir / f"arm_{arm}" / sub).mkdir(parents=True, exist_ok=True)

    failures: list[str] = []

    def _worker(wi: int, gpu_tok: str) -> None:
        env = _worker_env(gpu_tok)
        for arm, y, sd in units:
            adir = args.round_dir / f"arm_{arm}"
            done_f = adir / "preds" / f"Y{y}" / f"s{sd}.done.json"
            if done_f.exists():
                continue
            tag = f"Y{y}_s{sd}"
            lp = adir / "locks" / f"{tag}.lock"
            if not _acquire_lock(lp):
                continue
            try:
                if done_f.exists():
                    continue
                cmd = [
                    sys.executable,
                    str(train_py),
                    "train-seed",
                    "--arm",
                    arm,
                    "--year",
                    str(y),
                    "--seed",
                    str(sd),
                    "--feat-dir",
                    arm_map[arm],
                    "--labels-dir",
                    str(args.labels_dir),
                    "--pool-path",
                    str(args.pool_path),
                    "--round-dir",
                    str(args.round_dir),
                    "--device",
                    "cuda:0",
                ]
                t0 = time.time()
                lf = adir / "logs" / f"{tag}.stdout.log"
                with open(lf, "w", encoding="utf-8") as fh:
                    rc = subprocess.run(cmd, env=env, stdout=fh, stderr=subprocess.STDOUT).returncode
                if rc == 0 and done_f.exists():
                    _log(f"[OK] {arm} {tag} slot={wi} ({time.time() - t0:.1f}s)")
                else:
                    msg = f"{arm} {tag} rc={rc}"
                    _log(f"[FAIL] {msg} -> {lf}")
                    failures.append(msg)
            finally:
                lp.unlink(missing_ok=True)

    _log(f"启动 PRISM-VQ r10 全A MIX ({'+'.join(arms)}) 联合训练: {len(units)} 种子, {len(gpu_tokens)} 卡")
    t_all = time.time()
    with ThreadPoolExecutor(max_workers=len(gpu_tokens)) as ex:
        for f in [ex.submit(_worker, wi, tok) for wi, tok in enumerate(gpu_tokens)]:
            f.result()

    if failures:
        raise SystemExit(f"有 {len(failures)} 个种子失败: {failures[:10]}")

    _log(f"全 {len(units)} 种子完成 ({time.time() - t_all:.1f}s), 开始各臂集成与 MIX 合成...")
    for arm in arms:
        rc = subprocess.run(
            [
                sys.executable,
                str(train_py),
                "ensemble-arm",
                "--arm",
                arm,
                "--round-dir",
                str(args.round_dir),
                "--years",
                args.years,
                "--seeds",
                args.seeds,
            ]
        ).returncode
        if rc != 0:
            raise SystemExit(f"arm_{arm} 集成失败 rc={rc}")

    rc = subprocess.run(
        [
            sys.executable,
            str(train_py),
            "ensemble-mix",
            "--arms",
            ",".join(arms),
            "--round-dir",
            str(args.round_dir),
        ]
    ).returncode
    if rc != 0:
        raise SystemExit(f"ensemble-mix 失败 rc={rc}")
    _log("✅ PRISM-VQ r10 全A MIX 训练与集成全部完成!")


if __name__ == "__main__":
    main()

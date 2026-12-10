#!/usr/bin/env python3
"""FactorGCL r5 aqh-gpu 整卡队列统一入口调度器 (原生适配 AQH_GPU_JOB_KIND=smoke 与队列注入的 CUDA_VISIBLE_DEVICES)。

严格遵守 aqh-gpu 协作式整卡队列规范 + dl-train 工程规范:
  1. 绝不硬编码物理卡号: 严格读取队列注入的 CUDA_VISIBLE_DEVICES (GPU UUID 列表), 每张已分配整卡独占 1 个工作槽;
  2. 原生识别 AQH_GPU_JOB_KIND=smoke: 验证全部已分配卡可用 + 对三臂各跑 1 步真实数据前/反向与峰值显存采样 (约 40s 退出);
  3. 正式训练模式: 将 3 臂 × 11 年 = 33 个分片组按任务池动态派发给已分配整卡 (每分片仅 1 次读盘/标准化即跑完 5 种子),
     全部 165 个种子任务完成后自动执行三臂 5 种子集成。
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
    print(f"[aqh-r5 {time.strftime('%H:%M:%S')}] {msg}", flush=True)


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
    """返回队列注入的 CUDA_VISIBLE_DEVICES 列表 (通常为 GPU UUID), 绝不越权访问未分配卡。"""
    raw = os.environ.get("CUDA_VISIBLE_DEVICES", "").strip()
    if raw:
        toks = [x.strip() for x in raw.split(",") if x.strip()]
        if toks:
            return toks
    n = torch.cuda.device_count()
    return [str(i) for i in range(n)]


def _base_worker_env(gpu_tok: str) -> dict[str, str]:
    env = os.environ.copy()
    env["CUDA_VISIBLE_DEVICES"] = gpu_tok
    env["OMP_NUM_THREADS"] = "4"
    env["MKL_NUM_THREADS"] = "4"
    env["PYTORCH_ALLOC_CONF"] = "expandable_segments:True"
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _run_smoke(train_py: Path, args: argparse.Namespace, gpu_tokens: list[str]) -> None:
    _log(f"检测到 AQH_GPU_JOB_KIND=smoke: 校验 {len(gpu_tokens)} 张已分配整卡 + 三臂真实数据冒烟...")
    assert torch.cuda.is_available() and torch.cuda.device_count() == len(gpu_tokens), (
        f"CUDA 设备数异常: count={torch.cuda.device_count()} vs visible={len(gpu_tokens)}"
    )
    # 1) 验证每张已分配整卡真实 CUDA 算子正常
    for i in range(torch.cuda.device_count()):
        dev = torch.device(f"cuda:{i}")
        a = torch.ones((64, 64), device=dev)
        v = float((a @ a)[0, 0].item())
        assert abs(v - 64.0) < 1e-4, f"cuda:{i} 算子校验失败: {v}"
    _log(f"全部 {len(gpu_tokens)} 张已分配整卡 CUDA 算子校验通过 (device_name={torch.cuda.get_device_name(0)})")

    # 2) 在前 gpus_per_worker 张已分配卡上运行指定臂真实数据前/反向 + 峰值显存与吞吐实测
    gpw = int(args.gpus_per_worker)
    assert len(gpu_tokens) >= gpw, f"可见 GPU 数 {len(gpu_tokens)} < gpus_per_worker={gpw}"
    smoke_toks = ",".join(gpu_tokens[:gpw])
    cmd = [
        sys.executable, str(train_py), "real-smoke",
        "--arms", args.arms,
        "--base-pack", str(args.base_pack),
        "--device", "cuda:0",
    ]
    if gpw > 1:
        cmd.extend(["--bar-devices", ",".join(f"cuda:{i}" for i in range(gpw))])
    if args.w5_pack is not None:
        cmd.extend(["--w5-pack", str(args.w5_pack)])
    if args.m30_pack is not None:
        cmd.extend(["--m30-pack", str(args.m30_pack)])
    if args.a158_dir is not None:
        cmd.extend(["--a158-dir", str(args.a158_dir)])
    rc = subprocess.run(cmd, env=_base_worker_env(smoke_toks)).returncode
    if rc != 0:
        raise SystemExit(f"real-smoke 失败 rc={rc}")
    _log("AQH_GPU_JOB_KIND=smoke 全部验收通过!")


def main() -> None:
    ap = argparse.ArgumentParser(description="FactorGCL r5 aqh-gpu 整卡队列调度器")
    ap.add_argument("--arms", default="w5_l20_6ch,w5_l30_6ch,w5_l20_a158")
    ap.add_argument("--base-pack", type=Path, required=True)
    ap.add_argument("--w5-pack", type=Path, default=None)
    ap.add_argument("--m30-pack", type=Path, default=None)
    ap.add_argument("--a158-dir", type=Path, default=None)
    ap.add_argument("--rounds-root", type=Path, required=True)
    ap.add_argument("--splits", default=",".join(f"y{y}" for y in range(2016, 2027)))
    ap.add_argument("--seeds", default="0,1,2,3,4")
    ap.add_argument("--granularity", choices=("split", "seed"), default="split",
                    help="split=同分片5种子共享常驻显存(适合a158); seed=逐(分片,种子)动态LPT派发(消除长序列尾部等待)")
    ap.add_argument("--gpus-per-worker", type=int, default=1,
                    help="每个工作槽占用的整卡数 (m30_l480_a158 设 2 实现 2 卡时间分片常驻, 8 卡并发 4 槽)")
    args = ap.parse_args()

    train_py = Path(__file__).resolve().parent / "train_r5_pricing.py"
    gpu_tokens = _visible_gpu_tokens()
    _log(f"uid={os.getuid()} gid={os.getgid()} job_kind={os.environ.get('AQH_GPU_JOB_KIND', 'train')} visible_gpus={len(gpu_tokens)}")
    assert len(gpu_tokens) >= 1, "未检测到可用 GPU!"

    if os.environ.get("AQH_GPU_JOB_KIND") == "smoke":
        _run_smoke(train_py, args, gpu_tokens)
        return

    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    splits = [s.strip() for s in args.splits.split(",") if s.strip()]
    seeds = [int(s) for s in args.seeds.split(",") if s.strip()]

    # 先排重负载臂 (m30_l480 -> a158 -> d1_l60 -> l30 -> l20) 与近年大窗口分片 (LPT 启发式)
    def _arm_prio(a: str) -> int:
        if "m30" in a:
            return 0
        if "a158" in a:
            return 1
        if "d1" in a:
            return 2
        if "l30" in a:
            return 3
        return 4

    arm_order = sorted(arms, key=_arm_prio)
    split_order = list(reversed(splits))  # y2026 -> y2016 (长训练窗口优先)
    if args.granularity == "seed":
        units: list[tuple[str, str, list[int]]] = [
            (arm, sp, [sd]) for arm in arm_order for sp in split_order for sd in seeds
        ]
    else:
        units = [(arm, sp, list(seeds)) for arm in arm_order for sp in split_order]

    for arm in arms:
        for sub in ("logs", "locks", "preds", "metrics"):
            (args.rounds_root / f"r5_{arm}" / sub).mkdir(parents=True, exist_ok=True)

    failures: list[str] = []

    gpw = int(args.gpus_per_worker)
    assert gpw >= 1 and len(gpu_tokens) >= gpw, f"visible_gpus={len(gpu_tokens)} < gpus_per_worker={gpw}"
    worker_gpu_groups = [
        ",".join(gpu_tokens[i : i + gpw])
        for i in range(0, (len(gpu_tokens) // gpw) * gpw, gpw)
    ]
    bar_devs_arg = ",".join(f"cuda:{i}" for i in range(gpw)) if gpw > 1 else None

    def _worker(wi: int, gpu_tok_group: str) -> None:
        env = _base_worker_env(gpu_tok_group)
        for arm, sp, sub_seeds in units:
            rdir = args.rounds_root / f"r5_{arm}"
            if all((rdir / "preds" / f"oos_{sp}_s{sd}.done.json").exists() for sd in sub_seeds):
                continue
            tag = f"{sp}_s{sub_seeds[0]}" if len(sub_seeds) == 1 else f"{sp}.group"
            lp = rdir / "locks" / f"{tag}.lock"
            if not _acquire_lock(lp):
                continue
            try:
                if all((rdir / "preds" / f"oos_{sp}_s{sd}.done.json").exists() for sd in sub_seeds):
                    continue
                cmd = [
                    sys.executable, str(train_py), "train-split",
                    "--arm", arm, "--split", sp, "--seeds", ",".join(str(x) for x in sub_seeds),
                    "--base-pack", str(args.base_pack),
                    "--round-dir", str(rdir),
                    "--device", "cuda:0",
                ]
                if bar_devs_arg is not None:
                    cmd.extend(["--bar-devices", bar_devs_arg])
                if "a158" in arm:
                    cmd.extend(["--a158-dir", str(args.a158_dir)])
                elif "m30" in arm:
                    cmd.extend(["--mf-pack", str(args.m30_pack)])
                elif "w5" in arm:
                    cmd.extend(["--mf-pack", str(args.w5_pack)])
                t0 = time.time()
                lf = rdir / "logs" / f"{tag}.log"
                with open(lf, "w", encoding="utf-8") as fh:
                    rc = subprocess.run(cmd, env=env, stdout=fh, stderr=subprocess.STDOUT).returncode
                all_done = all((rdir / "preds" / f"oos_{sp}_s{sd}.done.json").exists() for sd in sub_seeds)
                if rc == 0 and all_done:
                    _log(f"[OK] r5_{arm} {tag} ({len(sub_seeds)} seeds) slot={wi} ({time.time()-t0:.1f}s)")
                else:
                    msg = f"r5_{arm} {tag} rc={rc} all_done={all_done}"
                    _log(f"[FAIL] {msg} -> {lf}")
                    failures.append(msg)
            finally:
                lp.unlink(missing_ok=True)

    _log(f"启动 r5 联合训练 (LPT granularity={args.granularity}, gpus_per_worker={gpw}): {len(units)} 个执行单元 (共 {len(arms)*len(splits)*len(seeds)} 种子), {len(worker_gpu_groups)} 个工作槽 ({len(gpu_tokens)} 卡)")
    t_all = time.time()
    with ThreadPoolExecutor(max_workers=len(worker_gpu_groups)) as ex:
        futs = [ex.submit(_worker, wi, grp) for wi, grp in enumerate(worker_gpu_groups)]
        for f in futs:
            f.result()

    if failures:
        raise SystemExit(f"有 {len(failures)} 个单元失败: {failures[:10]}")
    _log(f"[r5] 全部 {len(arms)*len(splits)*len(seeds)} 种子任务完成 ({time.time()-t_all:.1f}s)，开始 5 种子集成...")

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

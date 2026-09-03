#!/usr/bin/env python3
"""Mamba-FactorVAE 并行训练调度器.

将 3 datasets × N seeds = 9 个训练任务分配到可配置的并发进程组中执行.
训练完成后, 运行推理 (全 seed 集成) + 回测.

用法:
  python run_parallel.py \
      --factor-py  factor/panyue/mamba_factorvae/exploration/factor.py \
      --round-dir  factor/panyue/mamba_factorvae/rounds/r1 \
      --spec-md    factor/panyue/mamba_factorvae/SPEC.md \
      --concurrency 3 --seeds 3

环境变量透传:
  AQH_MFVAE_EPOCHS / AQH_MFVAE_HISTORY / AQH_MFVAE_TORCH_THREADS 等
  会原样传递到每个子进程, 无需在此脚本中重复配置.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
SCRIPTS_DIR = PROJECT_ROOT / "agent" / "skills" / "factor" / "backtest" / "scripts"

def _tail_file(path: Path, n: int = 20) -> list[str]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").strip().split("\n")
        return lines[-n:]
    except Exception:
        return []


STAGE1_FACTORS = {
    "daily": "MAMBA_FVAE_DAILY",
    "weekly": "MAMBA_FVAE_WEEKLY",
    "intraday": "MAMBA_FVAE_INTRADAY",
}
COMBINED_CODE = "MAMBA_FVAE_COMBINED"


def _ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _info(msg: str) -> None:
    print(f"[parallel] {_ts()} {msg}", flush=True)


def _build_train_env(seed: int) -> dict[str, str]:
    env = os.environ.copy()
    env["MFVAE_SEED_START"] = str(seed)
    env["MFVAE_SEED_END"] = str(seed + 1)
    env["MFVAE_PHASE"] = "train_only"
    return env


def _build_infer_env() -> dict[str, str]:
    env = os.environ.copy()
    env["MFVAE_PHASE"] = "infer_only"
    env.pop("MFVAE_SEED_START", None)
    env.pop("MFVAE_SEED_END", None)
    return env


def _run_factor_cmd(args: argparse.Namespace, *, filter_code: str, extra_flags: list[str] | None = None) -> list[str]:
    cmd = [
        sys.executable,
        str(SCRIPTS_DIR / "run_factor.py"),
        "--factor-py", args.factor_py,
        "--round-dir", args.round_dir,
        "--spec-md", args.spec_md,
        "--filter-exact", filter_code,
        "--workers", "1",
        "--overwrite",
    ]
    if extra_flags:
        cmd.extend(extra_flags)
    return cmd


def _run_backtest_cmd(args: argparse.Namespace) -> list[str]:
    return [
        sys.executable,
        str(SCRIPTS_DIR / "run_backtest.py"),
        "--round-dir", args.round_dir,
        "--factor-py", args.factor_py,
        "--spec-md", args.spec_md,
    ]


def _dispatch_training(args: argparse.Namespace) -> bool:
    tasks: list[tuple[str, str, int]] = []
    for ds_id, factor_code in STAGE1_FACTORS.items():
        for seed in range(args.seeds):
            tasks.append((ds_id, factor_code, seed))

    _info(f"Phase 1: 并行训练 — {len(tasks)} tasks, concurrency={args.concurrency}")
    for ds_id, fc, seed in tasks:
        _info(f"  task: {ds_id}/seed{seed} → {fc}")

    log_dir = Path(args.round_dir) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    running: list[tuple[str, int, subprocess.Popen, Path]] = []
    log_fps: list = []
    queue = list(tasks)
    failures: list[tuple[str, int, int]] = []
    completed: list[tuple[str, int]] = []
    last_status_ts = 0.0
    status_interval = 60

    while queue or running:
        while queue and len(running) < args.concurrency:
            ds_id, factor_code, seed = queue.pop(0)
            env = _build_train_env(seed)
            cmd = _run_factor_cmd(args, filter_code=factor_code)
            label = f"{ds_id}/seed{seed}"
            task_log = log_dir / f"train_{ds_id}_seed{seed}.log"
            fp = task_log.open("w", encoding="utf-8")
            log_fps.append(fp)
            proc = subprocess.Popen(
                cmd, env=env, cwd=str(PROJECT_ROOT),
                stdout=fp, stderr=subprocess.STDOUT,
            )
            running.append((label, seed, proc, task_log))
            _info(f"  dispatch {label} pid={proc.pid} log={task_log}")

        still_running: list[tuple[str, int, subprocess.Popen, Path]] = []
        for label, seed, proc, task_log in running:
            ret = proc.poll()
            if ret is None:
                still_running.append((label, seed, proc, task_log))
                continue
            if ret == 0:
                completed.append((label, seed))
                _info(f"  done {label} (exit=0)")
            else:
                failures.append((label, seed, ret))
                _info(f"  FAIL {label} (exit={ret})")
                tail = _tail_file(task_log, 20)
                if tail:
                    for line in tail:
                        _info(f"    | {line}")
        running = still_running

        if failures:
            for label, seed, proc, _ in running:
                proc.terminate()
            break

        now = time.time()
        if running and now - last_status_ts >= status_interval:
            _info(f"  status: {len(completed)}/{len(tasks)} done, {len(running)} running, {len(queue)} queued")
            for label, _, _, task_log in running:
                last = _tail_file(task_log, 1)
                if last:
                    _info(f"    {label}: {last[0][:120]}")
            last_status_ts = now

        if queue or running:
            time.sleep(2)

    for fp in log_fps:
        try:
            fp.close()
        except Exception:
            pass

    _info(f"Phase 1 结果: {len(completed)} done, {len(failures)} failed")
    if failures:
        for label, seed, ret in failures:
            _info(f"  FAILED: {label} exit={ret}")
        return False
    return True


def _dispatch_inference(args: argparse.Namespace) -> bool:
    _info("Phase 2: 推理 (全 seed 集成) — 4 factors")
    env = _build_infer_env()

    for factor_code in [*STAGE1_FACTORS.values(), COMBINED_CODE]:
        _info(f"  infer {factor_code} ...")
        cmd = _run_factor_cmd(args, filter_code=factor_code)
        result = subprocess.run(cmd, env=env, cwd=str(PROJECT_ROOT), capture_output=True, text=True)
        if result.returncode != 0:
            _info(f"  FAIL {factor_code} (exit={result.returncode})")
            if result.stdout:
                for line in result.stdout.strip().split("\n")[-20:]:
                    _info(f"    | {line}")
            return False
        _info(f"  done {factor_code}")
    return True


def _dispatch_backtest(args: argparse.Namespace) -> bool:
    _info("Phase 3: 回测 (IC / 分组 / 图表)")
    cmd = _run_backtest_cmd(args)
    result = subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True)
    if result.returncode != 0:
        _info(f"  FAIL (exit={result.returncode})")
        if result.stdout:
            for line in result.stdout.strip().split("\n")[-30:]:
                _info(f"    | {line}")
        return False
    _info("  done")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Mamba-FactorVAE 并行训练调度器")
    parser.add_argument("--factor-py", required=True, help="factor.py 路径")
    parser.add_argument("--round-dir", required=True, help="rounds/rN 路径")
    parser.add_argument("--spec-md", required=True, help="SPEC.md 路径")
    parser.add_argument("--concurrency", type=int, default=3, help="最大并发训练进程数 (default: 3)")
    parser.add_argument("--seeds", type=int, default=3, help="seed 数量 (default: 3)")
    parser.add_argument("--skip-training", action="store_true", help="跳过训练, 仅推理+回测")
    parser.add_argument("--skip-inference", action="store_true", help="跳过推理")
    parser.add_argument("--skip-backtest", action="store_true", help="跳过回测")
    parser.add_argument("--training-only", action="store_true", help="仅训练, 不推理/回测")
    args = parser.parse_args()

    start_time = time.time()
    _info(f"=== Mamba-FactorVAE 并行训练 ===")
    _info(f"  factor_py:   {args.factor_py}")
    _info(f"  round_dir:   {args.round_dir}")
    _info(f"  concurrency: {args.concurrency}")
    _info(f"  seeds:       {args.seeds}")
    _info(f"  tasks:       {len(STAGE1_FACTORS) * args.seeds}")

    if not args.skip_training:
        ok = _dispatch_training(args)
        if not ok:
            _info("训练阶段失败, 退出")
            return 1
        elapsed = time.time() - start_time
        _info(f"训练完成, 耗时 {elapsed/3600:.1f}h")
    else:
        _info("跳过训练")

    if args.training_only:
        _info("仅训练模式, 跳过推理和回测")
        return 0

    if not args.skip_inference:
        ok = _dispatch_inference(args)
        if not ok:
            _info("推理阶段失败, 退出")
            return 1
    else:
        _info("跳过推理")

    if not args.skip_backtest:
        ok = _dispatch_backtest(args)
        if not ok:
            _info("回测阶段失败, 退出")
            return 1
    else:
        _info("跳过回测")

    elapsed = time.time() - start_time
    _info(f"=== 全部完成, 总耗时 {elapsed/3600:.1f}h ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())

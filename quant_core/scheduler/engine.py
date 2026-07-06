"""engine — 计划执行: 子进程隔离 + 并行限流 + 重试/隔离 + 记账。

每个任务 = 一次既有 CLI 子进程 (P1 落点不变):
  Wave1  python -m quant_core.matrix build <name>
  Wave2  python -m data.pipeline.sources.factor_standard.cli update-all --parallel N
  Wave3  python -m data.pipeline.sources.factor_standard.cli backtest-all --parallel N
完整输出落 logs/runs/scheduler/, 状态库任务行只存尾部摘要。
"""
from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from quant_core.scheduler import journal
from quant_core.scheduler.config import PROJECT_ROOT, SchedulerConfig
from quant_core.scheduler.planner import Plan

LOG_ROOT = PROJECT_ROOT / "logs" / "runs" / "scheduler"


def _python(cfg: SchedulerConfig) -> str:
    p = PROJECT_ROOT / cfg.python
    return str(p) if p.exists() else cfg.python


def data_root_healthy(timeout: int = 5) -> bool:
    """PolarFS 健康探针: fuse 守护死亡时任何 I/O 永久阻塞, wave 前必须探活。"""
    try:
        subprocess.run(
            ["ls", str(PROJECT_ROOT / ".data")],
            capture_output=True, timeout=timeout, check=True,
        )
        return True
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError):
        return False


def _run_task(cfg: SchedulerConfig, run_id: int, wave: int, kind: str, name: str,
              cmd: list[str], timeout: int, retries: int = 1) -> bool:
    task_id = journal.add_task(run_id, wave, kind, name)
    log_dir = LOG_ROOT / f"run_{run_id}"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"w{wave}_{kind}_{name.replace('/', '_')}.log"
    for attempt in range(retries + 1):
        journal.task_started(task_id)
        try:
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(f"\n===== attempt {attempt + 1} @ {datetime.now().isoformat(timespec='seconds')}\n")
                fh.write(" ".join(cmd) + "\n")
                fh.flush()
                proc = subprocess.run(
                    cmd, cwd=str(PROJECT_ROOT), stdout=fh, stderr=subprocess.STDOUT, timeout=timeout,
                )
            ok = proc.returncode == 0
        except subprocess.TimeoutExpired:
            ok = False
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(f"!! TIMEOUT after {timeout}s\n")
        except OSError as exc:
            ok = False
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(f"!! OSError: {exc}\n")
        if ok:
            journal.task_finished(task_id, True, _tail(log_path))
            return True
    journal.task_finished(task_id, False, _tail(log_path))
    return False


def _tail(path: Path, n: int = 20) -> str:
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    except OSError:
        return ""


def execute_plan(plan: Plan, cfg: SchedulerConfig) -> dict:
    """执行一个批次; 返回 stats。任何 wave 局部失败不阻断后续 wave (失败节点隔离)。"""
    journal.ensure_tables()
    run_id = journal.create_run(plan.line, plan.mode)
    py = _python(cfg)
    stats: dict = {"run_id": run_id, "plan": plan.to_dict(), "quarantined": []}

    if not data_root_healthy():
        journal.finish_run(run_id, "failed", {**stats, "error": "data_root 探针失败 (PolarFS 挂载疑似挂死)"})
        return {**stats, "status": "failed"}

    # Wave1 — matrix 并行重建
    failed_matrix: list[str] = []
    if plan.matrix_tasks:
        with ThreadPoolExecutor(max_workers=cfg.workers_matrix) as pool:
            futures = {
                pool.submit(
                    _run_task, cfg, run_id, 1, "matrix", name,
                    [py, "-m", "quant_core.matrix", "build", name], cfg.task_timeout,
                ): name
                for name in plan.matrix_tasks
            }
            for fut in as_completed(futures):
                if not fut.result():
                    failed_matrix.append(futures[fut])
    stats["quarantined"] = sorted(failed_matrix)
    stats["wave1"] = {"total": len(plan.matrix_tasks), "failed": len(failed_matrix)}

    # Wave2 — factor score 增量 (CLI 内部按因子水位幂等跳过)
    if plan.factor_stage:
        ok = _run_task(
            cfg, run_id, 2, "factor", "update-all",
            [py, "-m", "data.pipeline.sources.factor_standard.cli",
             "update-all", "--parallel", str(cfg.workers_factor)],
            cfg.wave_timeout, retries=0,
        )
        stats["wave2"] = {"ok": ok}

    # Wave3 — 每日增量回测 (已有产物默认跳过, 幂等)
    if plan.backtest_stage:
        ok = _run_task(
            cfg, run_id, 3, "backtest", "backtest-all",
            [py, "-m", "data.pipeline.sources.factor_standard.cli",
             "backtest-all", "--parallel", str(cfg.workers_factor)],
            cfg.wave_timeout, retries=0,
        )
        stats["wave3"] = {"ok": ok}

    wave_fail = (plan.factor_stage and not stats.get("wave2", {}).get("ok", True)) or (
        plan.backtest_stage and not stats.get("wave3", {}).get("ok", True))
    status = "failed" if (wave_fail and not plan.matrix_tasks) else (
        "partial" if (failed_matrix or wave_fail) else "success")
    journal.finish_run(run_id, status, stats)
    return {**stats, "status": status}

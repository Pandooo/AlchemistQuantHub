#!/usr/bin/env python3
"""Run FactorRunner score calculation from SPEC.7 parameters.

This is the first half of the backtest skill pipeline. It only computes factor
score panels and writes ``rounds/rN/factors/<FACTOR_CODE>/score.parquet`` plus
score-side metadata. Standard score backtest outputs are produced by
``run_backtest.py``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from quant_core.factor.factor_class_registry import load_factor_classes  # noqa: E402
from quant_core.factor.runner import FactorRunner, topological_layers  # noqa: E402
from quant_core.utils.round_manager import save_round_metadata  # noqa: E402

from run_params_from_spec import _add_common_overrides, params_from_args  # noqa: E402


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _info(message: str) -> None:
    print(f"[run_factor] {message}", flush=True)


def _infer_user_factor_name(factor_py: Path) -> tuple[str, str]:
    parts = factor_py.resolve().parts
    if "research" in parts:
        idx = parts.index("research")
        if idx + 2 < len(parts):
            return parts[idx + 1], parts[idx + 2]
    return "default", factor_py.parent.name


def _write_progress(path: Path | None, payload: dict[str, Any]) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _append_progress_event(round_dir: Path, payload: dict[str, Any]) -> None:
    path = round_dir / "progress.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        **payload,
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")


def _preflight_existing_outputs(round_dir: Path, factor_codes: list[str], *, overwrite: bool) -> None:
    if overwrite:
        return
    existing = [
        code for code in factor_codes
        if (round_dir / "factors" / code / "score.parquet").exists()
    ]
    if existing:
        raise FileExistsError(
            "当前 round 已存在 score 产物; 请确认覆盖后传 --overwrite，或回到 construct 创建新 round: "
            + ", ".join(existing)
        )


def _score_path(round_dir: Path, factor_code: str) -> Path:
    return round_dir / "factors" / factor_code / "score.parquet"


def _run_temp_matrix_preflight(
    factor_py: Path,
    factor_codes: list[str],
    *,
    start: str,
    end: str,
    round_dir: Path,
) -> None:
    """Run project-owned temp-matrix maintenance before dependency loading."""
    preflight = factor_py.parent / "build_temp_matrices.py"
    if not preflight.exists() or not factor_codes:
        return
    preflight_abs = preflight.resolve()
    preflight_display = str(preflight_abs.relative_to(PROJECT_ROOT))
    cmd = [
        sys.executable,
        str(preflight_abs),
        "--factors",
        ",".join(factor_codes),
    ]
    if start:
        cmd.extend(["--start", start])
    if end:
        cmd.extend(["--end", end])
    _info(f"temp_matrix preflight: {preflight_display} factors={len(factor_codes)}")
    _append_progress_event(round_dir, {
        "phase": "run_factor",
        "event": "temp_matrix_preflight_start",
        "script": preflight_display,
        "factor_codes": factor_codes,
        "start": start,
        "end": end,
    })
    subprocess.run(cmd, cwd=str(PROJECT_ROOT), check=True)
    _append_progress_event(round_dir, {
        "phase": "run_factor",
        "event": "temp_matrix_preflight_done",
        "script": preflight_display,
        "factor_codes": factor_codes,
    })


_PUBLIC_POST_OUTPUT_ALIASES = {
    "raw": ("original", "n_raw"),
    "non_neutralized": ("non_neutralized", "n_close_nn"),
    "market_neutralized": ("market_neutralized",),
    "industry_neutralized": ("industry_neutralized",),
    "market_industry_neutralized": ("market_industry_neutralized", "n_close"),
    "pct_nn": ("pct_nn",),
    "pct": ("pct",),
}
_PUBLIC_REQUIRED_SCORE_FILES = (
    "score.parquet",
    "score_original.parquet",
    "score_n_raw.parquet",
    "score_non_neutralized.parquet",
    "score_n_close_nn.parquet",
    "score_market_neutralized.parquet",
    "score_market_industry_neutralized.parquet",
    "score_n_close.parquet",
    "score_pct_nn.parquet",
    "score_pct.parquet",
)


def _required_score_files(args: argparse.Namespace, round_dir: Path, factor_code: str) -> list[Path]:
    factor_dir = round_dir / "factors" / factor_code
    if args.collect_post_steps and args.post_output_mode == "public":
        return [factor_dir / name for name in _PUBLIC_REQUIRED_SCORE_FILES]
    return [factor_dir / "score.parquet"]


def _has_required_score_files(args: argparse.Namespace, round_dir: Path, factor_code: str) -> bool:
    return all(path.exists() for path in _required_score_files(args, round_dir, factor_code))


def _safe_name(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in value)


def _materialize_post_output(
    frame,
    output_path: Path,
    *,
    link_source: Path | None = None,
    overwrite: bool = True,
) -> str:
    if output_path.exists() and not overwrite:
        return "existing"
    if output_path.exists():
        output_path.unlink()
    if link_source is not None and link_source.exists():
        try:
            os.link(link_source, output_path)
            return "hardlink"
        except OSError:
            pass
    frame.attrs = {}
    frame.to_parquet(output_path)
    return "parquet"


def _pause_reason(cls: type) -> str:
    reason = str(getattr(cls, "pause_reason", "") or "").strip()
    if reason:
        return reason
    return str(getattr(cls, "blocked_reason", "") or "").strip()


def _is_paused_factor(cls: type) -> bool:
    return bool(getattr(cls, "paused", False) or _pause_reason(cls))


def _paused_entry(cls: type) -> dict[str, str]:
    return {
        "class_name": cls.__name__,
        "factor_code": str(getattr(cls, "factor_code", cls.__name__)),
        "reason": _pause_reason(cls),
        "scope": str(getattr(cls, "pause_scope", "") or "paused"),
    }


def _write_paused_manifest(round_dir: Path, paused: list[dict[str, str]]) -> None:
    if not paused:
        return
    path = round_dir / "paused_factors.json"
    path.write_text(
        json.dumps(
            {
                "count": len(paused),
                "factor_codes": [item["factor_code"] for item in paused],
                "factors": paused,
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )


def _format_cli_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _append_optional_arg(cmd: list[str], args: argparse.Namespace, name: str, flag: str) -> None:
    value = getattr(args, name, None)
    if value is None or value == "":
        return
    cmd.extend([flag, _format_cli_value(value)])


def _child_command(args: argparse.Namespace, factor_code: str, *, round_dir: Path) -> list[str]:
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--factor-py", args.factor_py,
        "--round-dir", args.round_dir,
        "--spec-md", args.spec_md,
        "--filter-exact", factor_code,
        "--workers", "1",
        "--progress-every", str(args.progress_every),
        "--progress-file", str(round_dir / f"run_factor_progress_{_safe_name(factor_code)}.json"),
        "--no-round-metadata",
    ]
    if args.user:
        cmd.extend(["--user", args.user])
    if args.factor_name:
        cmd.extend(["--factor-name", args.factor_name])
    if args.stage != "research":
        cmd.extend(["--stage", args.stage])
    if args.overwrite:
        cmd.append("--overwrite")
    if args.skip_existing:
        cmd.append("--skip-existing")
    if args.skip_existing_score_files:
        cmd.append("--skip-existing-score-files")
    if args.preserve_existing_score_files:
        cmd.append("--preserve-existing-score-files")
    if args.skip_temp_matrix_preflight:
        cmd.append("--skip-temp-matrix-preflight")
    if args.no_post and not args.with_post:
        cmd.append("--no-post")
    elif args.with_post:
        cmd.append("--with-post")
    if args.collect_post_steps:
        cmd.append("--collect-post-steps")
        cmd.extend(["--post-output-mode", args.post_output_mode])
    if args.include_paused:
        cmd.append("--include-paused")
    if args.replication_status:
        cmd.extend(["--replication-status", args.replication_status])
    for artifact in args.artifact:
        cmd.extend(["--artifact", artifact])

    for name, flag in (
        ("start", "--start"),
        ("end", "--end"),
        ("universe", "--universe"),
        ("ids", "--ids"),
        ("skip_post", "--skip-post"),
        ("rebalance_period", "--rebalance-period"),
        ("entry_lag", "--entry-lag"),
        ("n_groups", "--n-groups"),
        ("direction", "--direction"),
        ("benchmark", "--benchmark"),
        ("benchmark_field", "--benchmark-field"),
        ("backtest_universe", "--backtest-universe"),
        ("fuzzy_rebalance_start", "--fuzzy-rebalance-start"),
        ("winsorize_sigma", "--winsorize-sigma"),
        ("standardize", "--standardize"),
        ("neutralize_industry", "--neutralize-industry"),
        ("industry_scheme", "--industry-scheme"),
        ("industry_field", "--industry-field"),
        ("min_listing_days", "--min-listing-days"),
        ("exclude_st", "--exclude-st"),
        ("exclude_suspended", "--exclude-suspended"),
        ("exclude_untradeable", "--exclude-untradeable"),
        ("close_field", "--close-field"),
        ("adj_factor_field", "--adj-factor-field"),
        ("tradeable_field", "--tradeable-field"),
        ("st_field", "--st-field"),
        ("suspended_field", "--suspended-field"),
        ("listed_date_field", "--listed-date-field"),
        ("autocorr_lags", "--autocorr-lags"),
        ("require_universe_preprocess", "--require-universe-preprocess"),
    ):
        _append_optional_arg(cmd, args, name, flag)
    if args.disable_adj_factor:
        cmd.append("--disable-adj-factor")
    return cmd


def _available_score_codes(round_dir: Path, factor_codes: list[str]) -> list[str]:
    return sorted(code for code in factor_codes if _score_path(round_dir, code).exists())


def _process_rss_gb(pid: int) -> float:
    try:
        with Path(f"/proc/{pid}/statm").open("r", encoding="utf-8") as f:
            parts = f.read().split()
        if len(parts) < 2:
            return 0.0
        page_size = os.sysconf("SC_PAGE_SIZE")
        return int(parts[1]) * page_size / (1024 ** 3)
    except Exception:
        return 0.0


def _mem_available_gb() -> float | None:
    meminfo = Path("/proc/meminfo")
    if not meminfo.exists():
        return None
    try:
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return float(line.split()[1]) / (1024 ** 2)
    except Exception:
        return None
    return None


def _dynamic_dispatch_budget(
    args: argparse.Namespace,
    running: list[tuple[str, subprocess.Popen]],
    *,
    workers_cap: int,
) -> dict[str, float | int | str]:
    running_pids = [proc.pid for _, proc in running if proc.poll() is None]
    external_running = _running_factor_processes(args, exclude_pids={os.getpid(), *running_pids})
    external_pids = [pid for pid, _ in external_running]
    running_count = len(running_pids)
    external_count = len(external_pids)
    per_factor_gb = max(float(args.factor_memory_gb), 0.1) * max(float(args.memory_safety), 1.0)
    reserve_gb = max(float(args.memory_reserve_gb), 0.0)
    min_workers = min(max(int(args.min_workers or 0), 0), max(int(workers_cap), 0))
    parent_rss_gb = _process_rss_gb(os.getpid())
    local_child_rss_gb = [_process_rss_gb(pid) for pid in running_pids]
    external_child_rss_gb = [_process_rss_gb(pid) for pid in external_pids]
    rss_gb = parent_rss_gb + sum(local_child_rss_gb) + sum(external_child_rss_gb)
    local_pending_charge_gb = sum(max(per_factor_gb - rss, 0.0) for rss in local_child_rss_gb)
    total_running_count = running_count + external_count
    estimated_running_gb = total_running_count * per_factor_gb

    memory_total_gb = max(float(args.memory_total_gb or 0.0), 0.0)
    if memory_total_gb > 0:
        used_gb = rss_gb + local_pending_charge_gb
        available_gb = max(memory_total_gb - used_gb, 0.0)
        source = "total_minus_rss_plus_local_pending"
    else:
        mem_available_gb = _mem_available_gb()
        if mem_available_gb is None:
            slots = max(workers_cap - running_count, 0)
            return {
                "slots": slots,
                "available_gb": -1.0,
                "rss_gb": rss_gb,
                "charged_used_gb": rss_gb,
                "local_pending_charge_gb": local_pending_charge_gb,
                "estimated_running_gb": estimated_running_gb,
                "per_factor_gb": per_factor_gb,
                "external_running": external_count,
                "total_running": total_running_count,
                "min_workers": min_workers,
                "source": "fixed_fallback",
            }
        future_estimate_gap = max(estimated_running_gb - rss_gb, 0.0)
        available_gb = max(mem_available_gb - future_estimate_gap, 0.0)
        used_gb = rss_gb + future_estimate_gap
        source = "mem_available"

    slots_by_memory = math.floor((available_gb - reserve_gb) / per_factor_gb)
    slots = max(int(slots_by_memory), 0)
    max_new_slots = max(workers_cap - total_running_count, 0)
    slots = min(slots, max_new_slots)
    if min_workers > 0 and total_running_count < min_workers:
        slots = max(slots, min_workers - total_running_count)
        slots = min(slots, max_new_slots)
    if slots == 0 and total_running_count == 0 and workers_cap > 0:
        slots = 1
    return {
        "slots": slots,
        "available_gb": available_gb,
        "rss_gb": rss_gb,
        "charged_used_gb": used_gb,
        "local_pending_charge_gb": local_pending_charge_gb,
        "estimated_running_gb": estimated_running_gb,
        "per_factor_gb": per_factor_gb,
        "external_running": external_count,
        "total_running": total_running_count,
        "min_workers": min_workers,
        "source": source,
    }


def _running_factor_processes(
    args: argparse.Namespace,
    *,
    exclude_pids: set[int] | None = None,
) -> list[tuple[int, str]]:
    exclude_pids = exclude_pids or set()
    try:
        output = subprocess.check_output(
            ["ps", "-eo", "pid=,args="],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        return []
    round_token = f"--round-dir {args.round_dir}"
    processes: list[tuple[int, str]] = []
    for line in output.splitlines():
        line = line.strip()
        if "run_factor.py" not in line or "--filter-exact" not in line:
            continue
        if round_token not in line:
            continue
        try:
            pid_text, cmdline = line.split(maxsplit=1)
            pid = int(pid_text)
        except ValueError:
            continue
        if pid in exclude_pids:
            continue
        match = re.search(r"--filter-exact\s+(\S+)", cmdline)
        if not match:
            continue
        processes.append((pid, match.group(1)))
    return processes


def _running_factor_codes(args: argparse.Namespace, *, exclude_pids: set[int] | None = None) -> set[str]:
    return {code for _, code in _running_factor_processes(args, exclude_pids=exclude_pids)}


def _looks_killed(returncode: int) -> bool:
    return returncode in {-9, 137}


def _run_parallel_children(
    args: argparse.Namespace,
    *,
    round_dir: Path,
    classes: list[type],
    selected_factor_codes: list[str],
    score_params: Any,
) -> int:
    workers = max(int(args.workers), 1)
    layers = topological_layers(classes)
    dynamic_workers = bool(args.dynamic_workers)
    dynamic_config = {
        "enabled": dynamic_workers,
        "memory_total_gb": float(args.memory_total_gb or 0.0),
        "factor_memory_gb": float(args.factor_memory_gb),
        "memory_reserve_gb": float(args.memory_reserve_gb),
        "memory_safety": float(args.memory_safety),
        "restart_killed": bool(args.restart_killed),
        "memory_reserve_step_gb": float(args.memory_reserve_step_gb),
        "skip_running": bool(args.skip_running),
        "min_workers": int(args.min_workers or 0),
    }
    mode = "dynamic" if dynamic_workers else "fixed"
    _info(f"并行 factor 调度: workers_cap={workers} mode={mode} layers={[len(layer) for layer in layers]}")
    _append_progress_event(round_dir, {
        "phase": "run_factor",
        "event": "parallel_start",
        "total": len(classes),
        "workers": workers,
        "worker_mode": mode,
        "dynamic_workers": dynamic_config,
        "layers": [len(layer) for layer in layers],
    })

    failures: list[tuple[str, int]] = []
    completed: list[str] = []
    skipped: list[str] = []
    killed_restarts: list[dict[str, Any]] = []
    for layer_idx, layer in enumerate(layers, start=1):
        classes_by_code = {getattr(cls, "factor_code", cls.__name__): cls for cls in layer}
        queue = list(layer)
        running: list[tuple[str, subprocess.Popen]] = []
        _info(f"parallel layer {layer_idx}/{len(layers)} factors={len(queue)}")
        last_dynamic_log_ts = 0.0
        while queue or running:
            if dynamic_workers:
                budget = _dynamic_dispatch_budget(args, running, workers_cap=workers)
                dispatch_quota = int(budget["slots"])
                now = time.time()
                if dispatch_quota > 0 or now - last_dynamic_log_ts >= 60:
                    _info(
                        "dynamic workers: "
                        f"running={len(running)} start_slots={dispatch_quota} "
                        f"available={float(budget['available_gb']):.1f}G "
                        f"rss={float(budget['rss_gb']):.1f}G "
                        f"charged={float(budget['charged_used_gb']):.1f}G "
                        f"pending_charge={float(budget['local_pending_charge_gb']):.1f}G "
                        f"estimated_running={float(budget['estimated_running_gb']):.1f}G "
                        f"per_factor={float(budget['per_factor_gb']):.1f}G "
                        f"external={int(budget['external_running'])} "
                        f"min_workers={int(budget['min_workers'])} "
                        f"source={budget['source']}"
                    )
                    _append_progress_event(round_dir, {
                        "phase": "run_factor",
                        "event": "dynamic_worker_budget",
                        "running": len(running),
                        **budget,
                    })
                    last_dynamic_log_ts = now
            else:
                dispatch_quota = max(workers - len(running), 0)

            dispatched = 0
            deferred_running = 0
            max_deferred = len(queue)
            while queue and dispatched < dispatch_quota and len(running) < workers:
                cls = queue.pop(0)
                code = getattr(cls, "factor_code", cls.__name__)
                if args.skip_existing and _score_path(round_dir, code).exists():
                    skipped.append(code)
                    _info(f"skip existing {code}")
                    _append_progress_event(round_dir, {
                        "phase": "run_factor",
                        "event": "factor_skipped_existing",
                        "factor_code": code,
                    })
                    continue
                if args.skip_running:
                    own_pids = {proc.pid for _, proc in running if proc.poll() is None}
                    if code in _running_factor_codes(args, exclude_pids={os.getpid(), *own_pids}):
                        queue.append(cls)
                        deferred_running += 1
                        if deferred_running >= max_deferred:
                            break
                        continue
                if args.skip_existing_score_files and _has_required_score_files(args, round_dir, code):
                    skipped.append(code)
                    _info(f"skip complete score files {code}")
                    _append_progress_event(round_dir, {
                        "phase": "run_factor",
                        "event": "factor_skipped_complete_score_files",
                        "factor_code": code,
                    })
                    continue
                cmd = _child_command(args, code, round_dir=round_dir)
                proc = subprocess.Popen(cmd, cwd=str(PROJECT_ROOT))
                running.append((code, proc))
                dispatched += 1
                _append_progress_event(round_dir, {
                    "phase": "run_factor",
                    "event": "parallel_child_start",
                    "factor_code": code,
                    "pid": proc.pid,
                    "layer": layer_idx,
                })
                _info(f"dispatch {code} pid={proc.pid}")

            still_running: list[tuple[str, subprocess.Popen]] = []
            for code, proc in running:
                ret = proc.poll()
                if ret is None:
                    still_running.append((code, proc))
                    continue
                if ret == 0:
                    completed.append(code)
                    _append_progress_event(round_dir, {
                        "phase": "run_factor",
                        "event": "parallel_child_done",
                        "factor_code": code,
                        "returncode": ret,
                    })
                    _info(f"child done {code}")
                else:
                    if (
                        dynamic_workers
                        and args.restart_killed
                        and _looks_killed(int(ret))
                        and not _score_path(round_dir, code).exists()
                    ):
                        old_reserve = float(args.memory_reserve_gb)
                        args.memory_reserve_gb = old_reserve + float(args.memory_reserve_step_gb)
                        restarted = {
                            "factor_code": code,
                            "returncode": ret,
                            "old_memory_reserve_gb": old_reserve,
                            "new_memory_reserve_gb": float(args.memory_reserve_gb),
                        }
                        killed_restarts.append(restarted)
                        cls = classes_by_code.get(code)
                        if cls is not None:
                            queue.insert(0, cls)
                        _append_progress_event(round_dir, {
                            "phase": "run_factor",
                            "event": "parallel_child_killed_restart",
                            **restarted,
                        })
                        _info(
                            "child killed; requeue "
                            f"{code} returncode={ret} "
                            f"memory_reserve_gb={old_reserve:.1f}->{float(args.memory_reserve_gb):.1f}"
                        )
                        continue
                    failures.append((code, ret))
                    _append_progress_event(round_dir, {
                        "phase": "run_factor",
                        "event": "parallel_child_fail",
                        "factor_code": code,
                        "returncode": ret,
                    })
                    _info(f"child fail {code} returncode={ret}")
            running = still_running
            if failures:
                for _, proc in running:
                    proc.terminate()
                break
            if queue or running:
                time.sleep(1)
        if failures:
            break

    available_codes = _available_score_codes(round_dir, selected_factor_codes)
    if failures:
        failed_text = ", ".join(f"{code}:{ret}" for code, ret in failures)
        save_round_metadata(
            round_dir,
            phases={"factor_scores": "failed"},
            factor_codes=available_codes,
            factor_score_params=score_params.to_dict(),
            factor_score_failures=[{"factor_code": code, "returncode": ret} for code, ret in failures],
        )
        raise RuntimeError(f"并行 factor 子进程失败: {failed_text}")

    save_round_metadata(
        round_dir,
        phases={"factor_scores": "done"},
        factor_codes=available_codes,
        factor_score_params=score_params.to_dict(),
        factor_score_parallel={
            "workers": workers,
            "worker_mode": mode,
            "dynamic_workers": dynamic_config,
            "killed_restarts": killed_restarts,
            "completed": sorted(completed),
            "skipped_existing": sorted(skipped),
        },
    )
    _append_progress_event(round_dir, {
        "phase": "run_factor",
        "event": "parallel_done",
        "completed": sorted(completed),
        "skipped_existing": sorted(skipped),
        "killed_restarts": killed_restarts,
        "available": available_codes,
    })
    _info(f"完成并行 factor 调度: completed={len(completed)} skipped={len(skipped)} available={len(available_codes)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Compute factor score panels with FactorRunner")
    parser.add_argument("--factor-py", required=True)
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--spec-md", required=True)
    parser.add_argument("--user", default="")
    parser.add_argument("--factor-name", default="")
    parser.add_argument("--stage", default="research", choices=["research", "standard"])
    parser.add_argument("--filter", default="", help="Only run factor_code/class names containing this text")
    parser.add_argument("--filter-exact", default="", help="Only run the exact factor_code/class name")
    parser.add_argument("--filter-list", default="", help="Comma-separated exact factor_code/class names to run")
    parser.add_argument("--filter-list-file", default="", help="Text file with one exact factor_code/class name per line")
    parser.add_argument("--progress-file", default="")
    parser.add_argument("--progress-every", type=int, default=20, help="Emit intra-factor progress every N output dates; 0 disables")
    parser.add_argument("--workers", type=int, default=1, help="Parallel factor subprocesses per topological layer")
    parser.add_argument(
        "--min-workers",
        type=int,
        default=int(_env_float("AQH_MIN_WORKERS", 0)),
        help="Minimum running factor subprocesses to keep in dynamic mode, still capped by --workers.",
    )
    parser.add_argument(
        "--dynamic-workers",
        action="store_true",
        default=_env_bool("AQH_DYNAMIC_WORKERS"),
        help="Dynamically dispatch factor subprocesses according to available memory.",
    )
    parser.add_argument(
        "--memory-total-gb",
        type=float,
        default=_env_float("AQH_MEMORY_TOTAL_GB", 0.0),
        help="Override real machine memory in GB for dynamic worker dispatch; 0 uses /proc/meminfo.",
    )
    parser.add_argument(
        "--factor-memory-gb",
        type=float,
        default=_env_float("AQH_FACTOR_MEMORY_GB", 5.0),
        help="Estimated memory per factor subprocess in GB for dynamic worker dispatch.",
    )
    parser.add_argument(
        "--memory-reserve-gb",
        type=float,
        default=_env_float("AQH_MEMORY_RESERVE_GB", 2.0),
        help="Memory reserve in GB kept free before dispatching more factor subprocesses.",
    )
    parser.add_argument(
        "--memory-safety",
        type=float,
        default=_env_float("AQH_MEMORY_SAFETY", 1.0),
        help="Safety multiplier applied to --factor-memory-gb for dynamic worker dispatch.",
    )
    parser.add_argument(
        "--restart-killed",
        action="store_true",
        default=_env_bool("AQH_RESTART_KILLED", True),
        help="When dynamic workers are enabled, requeue SIGKILL/OOM-like child exits and increase memory reserve.",
    )
    parser.add_argument(
        "--skip-running",
        action="store_true",
        default=_env_bool("AQH_SKIP_RUNNING", False),
        help="Skip factor codes already running in another run_factor child process for the same round.",
    )
    parser.add_argument(
        "--memory-reserve-step-gb",
        type=float,
        default=_env_float("AQH_MEMORY_RESERVE_STEP_GB", 1.0),
        help="Extra memory reserve GB added after each killed child restart in dynamic mode.",
    )
    parser.add_argument("--skip-existing", action="store_true", help="Skip factors whose score.parquet already exists")
    parser.add_argument(
        "--skip-temp-matrix-preflight",
        action="store_true",
        help="Skip research-owned build_temp_matrices.py freshness checks/rebuilds and consume existing temp_matrix files as-is.",
    )
    parser.add_argument(
        "--skip-existing-score-files",
        action="store_true",
        help=(
            "Skip factors only when all required score*.parquet outputs already exist. "
            "With --collect-post-steps --post-output-mode public this checks the public five-scope files."
        ),
    )
    parser.add_argument(
        "--preserve-existing-score-files",
        action="store_true",
        help="Do not overwrite existing score*.parquet files; missing post outputs are materialized incrementally.",
    )
    parser.add_argument("--include-paused", action="store_true", help="Run factors marked paused/blocked")
    parser.add_argument(
        "--replication-status",
        default="",
        help="Comma-separated replication_status values to run, e.g. replicable",
    )
    parser.add_argument(
        "--no-post",
        action="store_true",
        default=True,
        help="Skip all post-processing steps (default). score.parquet contains raw calc output. Use --with-post to enable.",
    )
    parser.add_argument(
        "--with-post",
        action="store_true",
        default=False,
        help="Enable post-processing pipeline (winsorize/neutralize/standardize). Overrides --no-post.",
    )
    parser.add_argument(
        "--collect-post-steps",
        action="store_true",
        help="Persist FactorRunner post_processing intermediate score panels for alignment/audit.",
    )
    parser.add_argument(
        "--post-output-mode",
        choices=["all", "public"],
        default="all",
        help="Which post_processing outputs to persist when --collect-post-steps is set.",
    )
    parser.add_argument("--no-round-metadata", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--artifact", "----artifact",
        action="append",
        default=[],
        metavar="COMMAND:VALUE",
        help="Pass a manual artifact command to factor.py handle_artifacts; repeatable",
    )
    parser.add_argument("--overwrite", action="store_true")
    _add_common_overrides(parser)
    args = parser.parse_args()

    factor_py = Path(args.factor_py)
    round_dir = Path(args.round_dir)
    user, factor_name = _infer_user_factor_name(factor_py)
    user = args.user or user
    factor_name = args.factor_name or factor_name

    run_params = params_from_args(args)
    run_params.score.require_valid()
    score_params = run_params.score

    classes = load_factor_classes(str(factor_py))
    if args.filter_exact:
        needle = args.filter_exact.lower()
        classes = [
            cls for cls in classes
            if needle == cls.__name__.lower() or needle == getattr(cls, "factor_code", "").lower()
        ]
    elif args.filter_list or args.filter_list_file:
        allowed = set()
        if args.filter_list:
            allowed.update(
                item.strip().lower()
                for item in args.filter_list.split(",")
                if item.strip()
            )
        if args.filter_list_file:
            filter_file = Path(args.filter_list_file)
            allowed.update(
                line.strip().lower()
                for line in filter_file.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.lstrip().startswith("#")
            )
        classes = [
            cls for cls in classes
            if cls.__name__.lower() in allowed or getattr(cls, "factor_code", "").lower() in allowed
        ]
    elif args.filter:
        needle = args.filter.lower()
        classes = [
            cls for cls in classes
            if needle in cls.__name__.lower() or needle in getattr(cls, "factor_code", "").lower()
        ]
    if args.replication_status:
        allowed_statuses = {
            item.strip()
            for item in args.replication_status.split(",")
            if item.strip()
        }
        classes = [
            cls for cls in classes
            if str(getattr(cls, "replication_status", "") or "") in allowed_statuses
        ]
    if not classes:
        raise RuntimeError(f"factor.py 未找到可运行 BaseFactor 子类: {factor_py}")

    paused_entries: list[dict[str, str]] = []
    if not args.include_paused:
        runnable_classes = []
        for cls in classes:
            if _is_paused_factor(cls):
                paused_entries.append(_paused_entry(cls))
            else:
                runnable_classes.append(cls)
        classes = runnable_classes
        if paused_entries:
            _write_paused_manifest(round_dir, paused_entries)
            if not args.no_round_metadata:
                save_round_metadata(
                    round_dir,
                    paused_factor_codes=[item["factor_code"] for item in paused_entries],
                    paused_factors=paused_entries,
                )
            _info(f"paused: 已跳过 {len(paused_entries)} 个缺少 legacy 对齐信息的 factor")

    selected_factor_codes = [getattr(cls, "factor_code", cls.__name__) for cls in classes]
    if args.skip_existing:
        before = len(classes)
        classes = [
            cls for cls in classes
            if not _score_path(round_dir, getattr(cls, "factor_code", cls.__name__)).exists()
        ]
        skipped = before - len(classes)
        if skipped:
            _info(f"skip-existing: 已跳过 {skipped} 个已有 score 的 factor")
    if args.skip_existing_score_files:
        before = len(classes)
        classes = [
            cls for cls in classes
            if not _has_required_score_files(args, round_dir, getattr(cls, "factor_code", cls.__name__))
        ]
        skipped = before - len(classes)
        if skipped:
            _info(f"skip-existing-score-files: 已跳过 {skipped} 个完整 score 文件集的 factor")
    factor_codes = [getattr(cls, "factor_code", cls.__name__) for cls in classes]
    if args.skip_temp_matrix_preflight:
        _info("temp_matrix preflight: skipped by --skip-temp-matrix-preflight")
        _append_progress_event(round_dir, {
            "phase": "run_factor",
            "event": "temp_matrix_preflight_skipped",
            "factor_codes": factor_codes,
            "start": score_params.start,
            "end": score_params.end,
        })
    else:
        _run_temp_matrix_preflight(
            factor_py,
            factor_codes,
            start=score_params.start,
            end=score_params.end,
            round_dir=round_dir,
        )
    _preflight_existing_outputs(
        round_dir,
        factor_codes,
        overwrite=bool(args.overwrite or args.preserve_existing_score_files),
    )
    if not classes:
        available_codes = _available_score_codes(round_dir, selected_factor_codes)
        if not args.no_round_metadata:
            save_round_metadata(
                round_dir,
                phases={"factor_scores": "done"},
                factor_codes=available_codes,
                factor_score_params=score_params.to_dict(),
                paused_factor_codes=[item["factor_code"] for item in paused_entries],
                paused_factors=paused_entries,
            )
        _info(f"无待运行 factor: available={len(available_codes)} paused={len(paused_entries)}")
        return 0
    preserve_existing_codes = {
        code for code in factor_codes if _score_path(round_dir, code).exists()
    } if args.preserve_existing_score_files else set()
    if (
        (int(args.workers) > 1 and len(classes) > 1)
        or (args.dynamic_workers and len(classes) > 1)
        or (args.preserve_existing_score_files and len(classes) > 1 and preserve_existing_codes)
    ):
        return _run_parallel_children(
            args,
            round_dir=round_dir,
            classes=classes,
            selected_factor_codes=selected_factor_codes,
            score_params=score_params,
        )

    score_dir = round_dir / "factors"
    score_dir.mkdir(parents=True, exist_ok=True)
    runner_score_dir = score_dir
    temp_score_root: Path | None = None
    if args.preserve_existing_score_files and len(classes) == 1:
        only_code = getattr(classes[0], "factor_code", classes[0].__name__)
        if _score_path(round_dir, only_code).exists():
            temp_score_root = round_dir / "._tmp_run_factor_preserve" / f"{_safe_name(only_code)}_{os.getpid()}"
            runner_score_dir = temp_score_root / "factors"
            runner_score_dir.mkdir(parents=True, exist_ok=True)
            _info(f"preserve score files: {only_code} 将在临时目录计算后只补缺失口径")
    if args.no_post and not args.with_post:
        if not score_params.skip_post or "*" not in score_params.skip_post:
            from dataclasses import replace as _dc_replace
            score_params = _dc_replace(score_params, skip_post=("*",))
            _info("--no-post: skip all post-processing, score.parquet = raw calc output")

    progress_file = Path(args.progress_file) if args.progress_file else round_dir / "run_factor_progress.json"
    progress = {
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "total": len(classes),
        "done_count": 0,
        "remaining": len(classes),
        "current": None,
        "current_detail": None,
        "done": [],
        "finished": False,
        "step": "run_factor",
    }
    _write_progress(progress_file, progress)
    _append_progress_event(round_dir, {
        "phase": "run_factor",
        "event": "start",
        "total": len(classes),
        "score_start": score_params.start,
        "score_end": score_params.end,
    })

    runner = FactorRunner(
        user=user,
        factor_name=factor_name,
        close_field=score_params.close_field or "",
        adj_factor_field=score_params.adj_factor_field,
    )
    post_step_names = None
    if args.collect_post_steps and args.post_output_mode == "public":
        post_step_names = {
            "raw",
            "non_neutralized",
            "market_neutralized",
            "industry_neutralized",
            "market_industry_neutralized",
            "pct_nn",
            "pct",
        }
    _info(f"score 区间: {score_params.start} ~ {score_params.end}")
    _info(f"score universe: {score_params.universe or 'ids'} ids={len(score_params.ids)}")
    _info(f"Factor 类: {len(classes)}")
    if args.artifact:
        _info(f"artifact commands: {args.artifact}")

    def on_start(cls) -> None:
        code = getattr(cls, "factor_code", cls.__name__)
        progress["current"] = code
        progress["current_detail"] = None
        _write_progress(progress_file, progress)
        _append_progress_event(round_dir, {
            "phase": "run_factor",
            "event": "factor_start",
            "factor_code": code,
        })
        _info(f"start {code}")

    def on_progress(cls, payload: dict[str, Any]) -> None:
        code = getattr(cls, "factor_code", cls.__name__)
        event = str(payload.get("event", "progress"))
        progress["current"] = code
        progress["current_detail"] = payload
        _write_progress(progress_file, progress)
        event_payload = {
            "phase": "run_factor",
            **payload,
            "event": event,
            "factor_code": code,
        }
        _append_progress_event(round_dir, event_payload)
        if event == "dependency_load_start":
            _info(f"load {code} field={payload.get('field')}")
        elif event == "dependency_load_done":
            _info(
                f"loaded {code} field={payload.get('field')} "
                f"shape={payload.get('shape')} elapsed={payload.get('elapsed_sec')}s"
            )
        elif event == "execute_start":
            _info(
                f"execute {code} dates={payload.get('output_dates')} "
                f"deps={payload.get('dependencies')} max_window={payload.get('max_window')}"
            )
        elif event == "artifact_start":
            _info(f"artifact {code} commands={payload.get('commands')}")
        elif event == "artifact_done":
            _info(
                f"artifact done {code} skip_score={payload.get('skip_score')} "
                f"message={payload.get('message')}"
            )
        elif event == "artifact_only":
            _info(f"artifact only {code}: {payload.get('message')}")
        elif event == "execute_progress":
            _info(
                f"progress {code} {payload.get('done')}/{payload.get('total')} "
                f"date={payload.get('current_date')} elapsed={payload.get('elapsed_sec')}s"
            )
        elif event == "execute_done":
            _info(f"execute done {code} shape={payload.get('shape')} elapsed={payload.get('elapsed_sec')}s")
        elif event == "post_process_start":
            _info(
                f"post_process {code} dates={payload.get('total')} "
                f"steps={payload.get('steps')} fields={payload.get('fields')}"
            )
        elif event == "post_process_progress":
            _info(
                f"post_process progress {code} {payload.get('done')}/{payload.get('total')} "
                f"date={payload.get('current_date')}"
            )
        elif event == "post_process_done":
            _info(f"post_process done {code} outputs={payload.get('outputs')}")

    def on_done(cls, result) -> None:
        code = getattr(cls, "factor_code", cls.__name__)
        factor_dir = score_dir / code
        post_outputs = []
        if args.collect_post_steps and result.post_processing_results:
            public_steps = {
                "raw",
                "non_neutralized",
                "market_neutralized",
                "industry_neutralized",
                "market_industry_neutralized",
                "pct_nn",
                "pct",
            }
            output_aliases = {
                **_PUBLIC_POST_OUTPUT_ALIASES,
            }
            for step_name, frame in result.post_processing_results.items():
                if step_name == "final":
                    continue
                if args.post_output_mode == "public" and step_name not in public_steps:
                    continue
                aliases = output_aliases.get(step_name, (step_name,))
                primary_path: Path | None = None
                score_path = factor_dir / "score.parquet"
                for output_name in aliases:
                    output_path = factor_dir / f"score_{_safe_name(output_name)}.parquet"
                    link_source = None
                    if step_name == "market_industry_neutralized" and score_path.exists():
                        link_source = score_path
                    elif primary_path is not None:
                        link_source = primary_path
                    storage = _materialize_post_output(
                        frame,
                        output_path,
                        link_source=link_source,
                        overwrite=not bool(args.preserve_existing_score_files),
                    )
                    if primary_path is None:
                        primary_path = output_path
                    post_outputs.append({
                        "step": step_name,
                        "alias": output_name,
                        "path": str(output_path.relative_to(round_dir)),
                        "shape": list(frame.shape),
                        "storage": storage,
                    })
            (factor_dir / "post_processing_outputs.json").write_text(
                json.dumps(post_outputs, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
        coverage_frame = result.coverage_series.to_frame(name="coverage")
        coverage_frame.attrs = {}
        coverage_frame.to_parquet(factor_dir / "coverage_series.parquet")
        (factor_dir / "score_params.json").write_text(
            json.dumps(score_params.to_dict(), ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        (factor_dir / "score_summary.json").write_text(
            json.dumps(result.to_summary(), ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        artifact_payload = result.metrics.get("artifact")
        if artifact_payload:
            (factor_dir / "artifact_result.json").write_text(
                json.dumps(artifact_payload, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
        progress["done"].append({
            "factor_code": code,
            "shape": list(result.factor_values.shape),
            "coverage_mean": float(result.coverage_series.mean()) if len(result.coverage_series) else None,
            "duration_ms": result.duration_ms,
            "artifact_only": bool(result.metrics.get("artifact_only")),
            "post_outputs": post_outputs,
        })
        progress["done_count"] = len(progress["done"])
        progress["remaining"] = progress["total"] - progress["done_count"]
        progress["current"] = None
        progress["current_detail"] = None
        _write_progress(progress_file, progress)
        _append_progress_event(round_dir, {
            "phase": "run_factor",
            "event": "factor_done",
            "factor_code": code,
            "shape": list(result.factor_values.shape),
            "coverage_mean": float(result.coverage_series.mean()) if len(result.coverage_series) else None,
            "duration_ms": result.duration_ms,
            "artifact_only": bool(result.metrics.get("artifact_only")),
        })
        _info(f"done {code} shape={result.factor_values.shape} duration_ms={result.duration_ms}")

    started = time.time()
    try:
        results = runner.run_many(
            factors=classes,
            score_dir=runner_score_dir,
            stage=args.stage,
            on_factor_start=on_start,
            on_factor_done=on_done,
            on_factor_progress=on_progress,
            progress_every=max(int(args.progress_every), 0),
            collect_post_steps=bool(args.collect_post_steps),
            collect_post_step_names=post_step_names,
            keep_results=False,
            artifact=args.artifact,
            artifact_context={
                "round_dir": str(round_dir),
                "score_dir": str(score_dir),
                "factor_py": str(factor_py),
                "spec_md": str(args.spec_md),
                "user": user,
                "factor_name": factor_name,
            },
            **score_params.to_runner_kwargs(),
        )
    finally:
        if temp_score_root is not None:
            shutil.rmtree(temp_score_root, ignore_errors=True)
    progress["finished"] = True
    progress["elapsed_sec"] = round(time.time() - started, 2)
    _write_progress(progress_file, progress)
    _append_progress_event(round_dir, {
        "phase": "run_factor",
        "event": "done",
        "total": len(results),
        "elapsed_sec": progress["elapsed_sec"],
    })

    factor_score_phase = (
        "artifact_only"
        if results and all(result.metrics.get("artifact_only") for result in results.values())
        else "done"
    )
    if not args.no_round_metadata:
        save_round_metadata(
            round_dir,
            phases={"factor_scores": factor_score_phase},
            factor_codes=_available_score_codes(round_dir, selected_factor_codes),
            factor_score_params=score_params.to_dict(),
            paused_factor_codes=[item["factor_code"] for item in paused_entries],
            paused_factors=paused_entries,
        )
    _info(f"完成 factor 调度: {len(results)} factors phase={factor_score_phase}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

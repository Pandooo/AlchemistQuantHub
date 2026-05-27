"""factor_increment / strategy_increment 共用底座.

从 StateIndex 读取 incremental_ready=true 的实体, subprocess 跑 standard_path 下的
main() 入口, 传入 4 个时间环境变量.

模块名 _increment_base.py 下划线开头, 防止误被 `python -m agent.gateway.tasks._increment_base` 当任务跑.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RUN_RECORDS_DIR = PROJECT_ROOT / ".platform" / "run_records"


def load_registry(kind: str) -> dict:
    """从 StateIndex 读取 incremental_ready 的实体列表.

    kind: "factor" | "strategy"
    """
    entity_type = f"{kind}_standard"
    try:
        from quant_core.state_index import query
        entities = query.list_entities(entity_type, with_deps=True)
        items = []
        for e in entities:
            entry = {
                "name": e.get("entity_code", "").lower(),
                f"{kind}_code": e.get("entity_code", ""),
                "standard_path": e.get("source_path", ""),
                "incremental_ready": bool(e.get("incremental_ready")),
                "schedule": e.get("schedule", ""),
                "matrix_inputs": [
                    {"field": d["dep_code"], "window": d.get("window")}
                    for d in e.get("dependencies", [])
                    if d.get("dep_type") == "matrix"
                ],
            }
            items.append(entry)
        return {f"{kind}s": items}
    except Exception as exc:
        logger.warning("StateIndex 不可用: %s", exc)
        return {f"{kind}s": []}


def detect_incremental_window(cache_dir: Path, indicator: str = "nav") -> tuple[str, str]:
    """从 cache 已有 .parquet 推断增量窗口.

    返回 (eval_start, eval_end). 若 cache 不存在或为空, 用全量回填默认窗口.
    """
    parquet_path = cache_dir / f"{indicator}.parquet"
    today = date.today().isoformat()
    if not parquet_path.exists():
        # cache 为空, 默认从 2014 全量回填
        return ("2014-01-01", today)
    try:
        import pandas as pd
        df = pd.read_parquet(parquet_path)
        if df.empty:
            return ("2014-01-01", today)
        last_date = pd.to_datetime(df.index).max()
        next_date = (last_date + timedelta(days=1)).date().isoformat()
        return (next_date, today)
    except Exception as e:
        logger.warning("推断增量窗口失败 %s: %s, 回退全量", parquet_path, e)
        return ("2014-01-01", today)


def run_incremental(kind: str, entry: dict, *, dry_run: bool = False) -> dict[str, Any]:
    """对单个 factor/strategy 标准包跑增量.

    Returns:
        {"name": ..., "ok": True/False, "stdout": ..., "stderr": ..., "duration_sec": ...}
    """
    name = entry.get("name", "?")
    standard_path = entry.get("standard_path")
    if not standard_path:
        return {"name": name, "ok": False, "error": "缺 standard_path"}
    if not entry.get("incremental_ready", False):
        return {"name": name, "ok": False, "skipped": True, "reason": "incremental_ready=false"}

    code_filename = "factor.py" if kind == "factor" else "strategy.py"
    code_path = PROJECT_ROOT / standard_path / code_filename
    if not code_path.exists():
        return {"name": name, "ok": False, "error": f"代码不存在: {code_path}"}

    cache_dir = PROJECT_ROOT / entry.get("cache_dir", "").lstrip("./")
    eval_start, eval_end = detect_incremental_window(cache_dir)

    env_var_prefix = "AQH_FACTOR" if kind == "factor" else "AQH_STRATEGY"
    env = os.environ.copy()
    env[f"{env_var_prefix}_EVAL_START"] = eval_start
    env[f"{env_var_prefix}_EVAL_END"] = eval_end
    env[f"{env_var_prefix}_START_YEAR"] = eval_start[:4]
    env[f"{env_var_prefix}_END_YEAR"] = eval_end[:4]

    logger.info(
        "跑 %s 增量: %s (window=%s ~ %s, code=%s)",
        kind, name, eval_start, eval_end, code_path.relative_to(PROJECT_ROOT),
    )

    if dry_run:
        return {
            "name": name,
            "ok": True,
            "dry_run": True,
            "window": (eval_start, eval_end),
            "code_path": str(code_path.relative_to(PROJECT_ROOT)),
            "env_vars": {k: v for k, v in env.items() if k.startswith(env_var_prefix)},
        }

    venv_python = str(PROJECT_ROOT / ".venv" / "bin" / "python3")
    if not Path(venv_python).exists():
        venv_python = sys.executable

    started = datetime.now()
    try:
        result = subprocess.run(
            [venv_python, str(code_path)],
            cwd=str(PROJECT_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=3600,  # 1 小时上限
        )
        duration = (datetime.now() - started).total_seconds()
        ok = result.returncode == 0
        outcome = {
            "name": name,
            "ok": ok,
            "returncode": result.returncode,
            "duration_sec": round(duration, 2),
            "window": (eval_start, eval_end),
            "stdout_tail": result.stdout[-500:] if result.stdout else "",
            "stderr_tail": result.stderr[-500:] if result.stderr else "",
        }
        return outcome
    except subprocess.TimeoutExpired:
        duration = (datetime.now() - started).total_seconds()
        outcome = {
            "name": name,
            "ok": False,
            "error": f"超时 ({duration:.0f}s > 3600s)",
            "duration_sec": round(duration, 2),
        }
        return outcome
    except Exception as e:
        return {"name": name, "ok": False, "error": str(e)}




def run_all(kind: str, *, dry_run: bool = False, only: list[str] | None = None) -> dict:
    """跑所有 factor/strategy 增量, 返回汇总."""
    reg = load_registry(kind)
    items = reg.get(f"{kind}s", []) or []
    if only:
        items = [it for it in items if it.get("name") in only or it.get(f"{kind}_code") in only]

    if not items:
        logger.info("registry 中无 %s 待跑批", kind)
        return {"kind": kind, "total": 0, "results": []}

    results = []
    for entry in items:
        results.append(run_incremental(kind, entry, dry_run=dry_run))

    summary = {
        "kind": kind,
        "total": len(items),
        "ok": sum(1 for r in results if r.get("ok")),
        "skipped": sum(1 for r in results if r.get("skipped")),
        "failed": sum(1 for r in results if not r.get("ok") and not r.get("skipped")),
        "results": results,
    }
    return summary
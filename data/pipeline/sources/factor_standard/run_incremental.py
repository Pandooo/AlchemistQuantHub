"""Deterministic factor_standard incremental runner for Web Run.

This module is intentionally local-only: it plans the standard factor update,
writes model plans when needed, then either runs cache update or stops with a
clear requires_training/blocked result. It never starts cloud training.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))


def _dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str)


def _checkpoint(run_id: str, step_key: str, message: str, payload: dict | None = None) -> None:
    if not run_id:
        return
    from quant_core.runtime import checkpoint

    checkpoint(run_id, step_key, message=message, payload=payload or {})


def _complete(run_id: str, *, status: str, message: str, payload: dict | None = None) -> None:
    if not run_id:
        return
    from quant_core.runtime import complete_run

    complete_run(run_id, status=status, message=message, payload=payload or {})


def _summarize_missing(model_plan: dict) -> str:
    tasks = model_plan.get("training_tasks") or []
    blocked = model_plan.get("blocked_ranges") or []
    if tasks:
        parts = []
        for task in tasks:
            year = task.get("year")
            seeds = task.get("missing_seeds") or task.get("seeds") or []
            parts.append(f"{year}: seeds={seeds}")
        return "缺模型权重: " + "; ".join(parts)
    if blocked:
        return f"模型计划 blocked: {len(blocked)} 个区间"
    return f"模型计划状态: {model_plan.get('status', 'unknown')}"


def main(argv: list[str] | None = None) -> int:
    argv = argv or sys.argv[1:]
    if len(argv) != 1:
        print("usage: python -m data.pipeline.sources.factor_standard.run_incremental FACTOR_CODE")
        return 2

    factor_code = argv[0].upper()
    run_id = os.environ.get("AQH_RUN_ID", "")

    try:
        from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline

        pipeline = FactorStandardPipeline()

        _checkpoint(run_id, "plan_update", f"{factor_code}: 计算增量计划")
        spec = pipeline.plan_update(factor_code)
        plan_payload = spec.__dict__
        print("== plan_update ==")
        print(_dump(plan_payload), flush=True)

        model_plan = spec.model_plan
        if model_plan:
            path = pipeline.write_model_update_plan(factor_code, model_plan)
            model_plan = {**model_plan, "model_plan_path": str(path)}
            plan_payload = {**plan_payload, "model_plan": model_plan}
            _checkpoint(run_id, "model_plan", f"{factor_code}: 写入模型计划 {path}", model_plan)
            print("== model_plan ==")
            print(_dump(model_plan), flush=True)
            if model_plan.get("status") in {"requires_training", "blocked"}:
                msg = _summarize_missing(model_plan)
                _complete(run_id, status="failed", message=msg, payload={"plan": plan_payload})
                print(f"STOP: {msg}", flush=True)
                return 2

        if spec.mode == "skip":
            msg = spec.reason or f"{factor_code}: 已是最新"
            _complete(run_id, status="done", message=msg, payload={"plan": plan_payload})
            print(f"DONE: {msg}", flush=True)
            return 0

        _checkpoint(run_id, "update_start", f"{factor_code}: 开始标准增量更新", plan_payload)
        print("== update_factor ==", flush=True)
        result = pipeline.update_factor(factor_code)
        print(_dump(result), flush=True)

        status = str(result.get("status", "unknown"))
        if status in {"done", "skipped"}:
            _complete(run_id, status="done", message=result.get("reason") or f"{factor_code}: 更新完成", payload={"result": result})
            return 0
        if status in {"requires_training", "blocked"}:
            model_plan = result.get("model_plan") or {}
            msg = _summarize_missing(model_plan) if model_plan else result.get("reason", status)
            _complete(run_id, status="failed", message=msg, payload={"result": result})
            return 2

        _complete(run_id, status="failed", message=result.get("error") or result.get("reason") or f"{factor_code}: 更新失败", payload={"result": result})
        return 1
    except Exception as exc:  # noqa: BLE001
        tb = traceback.format_exc()
        print(tb, flush=True)
        _complete(run_id, status="failed", message=f"{type(exc).__name__}: {exc}", payload={"traceback": tb})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""factor_standard 运维管线 CLI.

用法:
    python -m data.pipeline.sources.factor_standard.cli list
    python -m data.pipeline.sources.factor_standard.cli init ANALYST_FORECAST_BIAS
    python -m data.pipeline.sources.factor_standard.cli init ANALYST_FORECAST_BIAS --force
    python -m data.pipeline.sources.factor_standard.cli update ANALYST_FORECAST_BIAS
    python -m data.pipeline.sources.factor_standard.cli update-all
    python -m data.pipeline.sources.factor_standard.cli status [factor_code]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))


def _setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def _init_one(args_tuple):
    """单个因子初始化 (进程池 worker). 日志收集到返回值, 不依赖 stdout."""
    code, force, time_strategy = args_tuple
    import time
    t0 = time.time()
    try:
        from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
        pipeline = FactorStandardPipeline()
        result = pipeline.init_factor(code, force=force, time_strategy=time_strategy)
        result["elapsed_s"] = round(time.time() - t0, 1)
        return code, result
    except Exception as e:
        return code, {
            "status": "failed",
            "error": f"{type(e).__name__}: {e}",
            "elapsed_s": round(time.time() - t0, 1),
        }


def _update_one(code):
    """单个因子增量更新 (进程池 worker)."""
    import time
    t0 = time.time()
    try:
        from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
        pipeline = FactorStandardPipeline()
        result = pipeline.update_factor(code)
        result["elapsed_s"] = round(time.time() - t0, 1)
        return code, result
    except Exception as e:
        return code, {
            "status": "failed",
            "error": f"{type(e).__name__}: {e}",
            "elapsed_s": round(time.time() - t0, 1),
        }


def _init_all_parallel(codes, *, force, time_strategy, n_workers):
    """用进程池并行初始化多个因子, 主进程实时打印完成状态."""
    from concurrent.futures import ProcessPoolExecutor, as_completed
    tasks = [(code, force, time_strategy) for code in codes]
    results = {}
    with ProcessPoolExecutor(max_workers=n_workers) as pool:
        futures = {pool.submit(_init_one, t): t[0] for t in tasks}
        for future in as_completed(futures):
            code, result = future.result()
            results[code] = result
            status = result.get("status", "unknown")
            elapsed = result.get("elapsed_s", "?")
            mark = {"done": "✅", "skipped": "⏭", "failed": "❌"}.get(status, "?")
            err = f" — {result['error']}" if status == "failed" else ""
            print(f"  {mark} {code} ({elapsed}s){err}", flush=True)
    return results


def _update_layer_parallel(codes, *, n_workers):
    """用进程池并行增量更新同一拓扑层内的多个因子."""
    from concurrent.futures import ProcessPoolExecutor, as_completed
    results = {}
    with ProcessPoolExecutor(max_workers=n_workers) as pool:
        futures = {pool.submit(_update_one, code): code for code in codes}
        for future in as_completed(futures):
            code, result = future.result()
            results[code] = result
            status = result.get("status", "unknown")
            elapsed = result.get("elapsed_s", "?")
            mark = {"done": "✅", "skipped": "⏭", "failed": "❌"}.get(status, "?")
            err = f" — {result['error']}" if status == "failed" else ""
            print(f"  {mark} {code} ({elapsed}s){err}", flush=True)
    return results


def main():
    _setup_logging()
    parser = argparse.ArgumentParser(description="factor_standard 运维管线 CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="列出 registry 全部因子")

    p_init = sub.add_parser("init", help="初始化单个因子 cache (跑 FactorRunner 完整区间)")
    p_init.add_argument("factor_code")
    p_init.add_argument("--start")
    p_init.add_argument("--end")
    p_init.add_argument("--force", action="store_true", help="cache 已存在时覆盖")
    p_init.add_argument(
        "--time-strategy", choices=["latest", "spec"], default="latest",
        help="latest=matrix 全量 (默认, 突破研报窗口); spec=SPEC §2.1 区间 (回测对齐)",
    )

    p_init_all = sub.add_parser("init-all", help="批量 init 全部未初始化因子")
    p_init_all.add_argument("--force", action="store_true")
    p_init_all.add_argument("--time-strategy", choices=["latest", "spec"], default="latest")
    p_init_all.add_argument("--continue-on-error", action="store_true", default=True)
    p_init_all.add_argument("--parallel", "-j", type=int, default=1, help="并行进程数 (默认 1 串行)")

    p_upd = sub.add_parser("update", help="增量更新单因子")
    p_upd.add_argument("factor_code")

    p_repair = sub.add_parser("repair-registry", help="用已有 score.parquet 补齐单因子 StateIndex 运行记录")
    p_repair.add_argument("factor_code")
    p_repair.add_argument("--force", action="store_true", help="StateIndex 已有记录时也重写")

    p_upd_all = sub.add_parser("update-all", help="批量增量更新全部因子")
    p_upd_all.add_argument("--parallel", "-j", type=int, default=1, help="并行进程数 (默认 1 串行)")

    p_plan = sub.add_parser("plan", help="查看单因子下一次 init/update 调度计划")
    p_plan.add_argument("factor_code")

    p_plan_model = sub.add_parser("plan-model", help="查看/落地模型类因子的权重训练计划")
    p_plan_model.add_argument("factor_code")
    p_plan_model.add_argument("--write", action="store_true", help="把计划写入 cache artifacts/plans")

    sub.add_parser("plan-all", help="查看全部因子的拓扑分层调度计划")

    p_affected = sub.add_parser("affected-by-matrix", help="反查 matrix 更新影响哪些因子")
    p_affected.add_argument("matrix_fields", nargs="+")
    p_affected.add_argument("--direct-only", action="store_true", help="只看直接依赖, 不展开下游 factor")

    p_stat = sub.add_parser("status", help="查看 cache 状态")
    p_stat.add_argument("factor_code", nargs="?")

    p_state = sub.add_parser("state", help="查看标准化状态投影 (供 agent/Web 消费)")
    p_state.add_argument("factor_code", nargs="?")

    sub.add_parser("state-summary", help="按 next_action 聚合标准因子状态")

    p_analysis = sub.add_parser("analysis", help="生成标准因子分析 parquet 与 PNG")
    p_analysis.add_argument("factor_code")
    p_analysis.add_argument("--horizon", type=int, default=10)
    p_analysis.add_argument("--groups", type=int, default=20)
    p_analysis.add_argument("--no-png", action="store_true")
    p_analysis.add_argument("--force", action="store_true")

    args = parser.parse_args()

    from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
    pipeline = FactorStandardPipeline()

    if args.cmd == "list":
        for entry in pipeline.list_factors():
            print(
                f"  {entry.get('factor_code')} ({entry.get('name')}) → "
                f"{pipeline._cache_dir_for(entry)} [origin={entry.get('origin')}]"
            )
    elif args.cmd == "init":
        result = pipeline.init_factor(
            args.factor_code, start=args.start, end=args.end,
            force=args.force, time_strategy=args.time_strategy,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "init-all":
        codes = [e["factor_code"] for e in pipeline.list_factors()]
        if args.parallel > 1:
            results = _init_all_parallel(
                codes, force=args.force, time_strategy=args.time_strategy,
                n_workers=args.parallel,
            )
        else:
            results = {}
            for code in codes:
                try:
                    results[code] = pipeline.init_factor(
                        code, force=args.force, time_strategy=args.time_strategy
                    )
                except Exception as e:
                    results[code] = {"status": "failed", "error": f"{type(e).__name__}: {e}"}
                    if not args.continue_on_error:
                        break
        done = sum(1 for r in results.values() if r.get("status") == "done")
        skipped = sum(1 for r in results.values() if r.get("status") == "skipped")
        failed = sum(1 for r in results.values() if r.get("status") == "failed")
        print(f"\n=== init-all summary: {done} done / {skipped} skipped / {failed} failed (total {len(results)}) ===\n")
        for code, r in results.items():
            mark = {"done": "✅", "skipped": "⏭", "failed": "❌"}.get(r.get("status"), "?")
            print(f"  {mark} {code}")
        if failed:
            print("\n--- failures ---")
            for code, r in results.items():
                if r.get("status") == "failed":
                    print(f"  {code}: {r.get('error', '')}")
    elif args.cmd == "update":
        result = pipeline.update_factor(args.factor_code)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "repair-registry":
        result = pipeline.repair_cache_registry(args.factor_code, force=args.force)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "analysis":
        from data.pipeline.sources.factor_standard.analysis import run_factor_analysis
        result = run_factor_analysis(
            args.factor_code,
            horizon=args.horizon,
            groups=args.groups,
            render_png=not args.no_png,
            force=args.force,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "update-all":
        if args.parallel > 1:
            result = {}
            plan = pipeline.plan_all()
            entries = pipeline._entry_by_code()
            blocked_or_failed = set()
            for idx, layer in enumerate(plan["layers"], start=1):
                print(f"\n=== topo layer {idx}/{len(plan['layers'])}: {len(layer)} factor(s) ===", flush=True)
                runnable = []
                for code in layer:
                    upstream_blockers = [
                        upstream
                        for upstream in (entries[code].get("upstream_factor_codes") or [])
                        if str(upstream).upper() in blocked_or_failed
                    ]
                    if upstream_blockers:
                        result[code] = {
                            "status": "skipped",
                            "reason": f"上游因子未成功更新: {sorted(set(upstream_blockers))}",
                        }
                        blocked_or_failed.add(code)
                    else:
                        runnable.append(code)
                layer_result = _update_layer_parallel(runnable, n_workers=args.parallel) if runnable else {}
                for code, payload in layer_result.items():
                    if payload.get("status") in {"failed", "requires_training", "blocked"}:
                        blocked_or_failed.add(code)
                result.update(layer_result)
        else:
            result = pipeline.update_all()
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "plan":
        result = pipeline.plan_update(args.factor_code).__dict__
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "plan-model":
        spec = pipeline.plan_update(args.factor_code)
        result = spec.model_plan or {
            "factor_code": args.factor_code,
            "status": "no_model_update_policy",
            "reason": spec.reason,
        }
        if args.write and spec.model_plan:
            path = pipeline.write_model_update_plan(args.factor_code, spec.model_plan)
            result = {**result, "model_plan_path": str(path)}
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "plan-all":
        result = pipeline.plan_all()
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "affected-by-matrix":
        result = pipeline.affected_by_matrix(
            args.matrix_fields,
            include_transitive=not args.direct_only,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "status":
        result = pipeline.status(args.factor_code)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "state":
        result = pipeline.states(args.factor_code)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "state-summary":
        result = pipeline.state_summary()
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()

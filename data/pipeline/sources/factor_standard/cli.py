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


def _add_backtest_args(parser, *, include_skip: bool = True) -> None:
    if include_skip:
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--with-backtest", action="store_true", help="随 score 更新后刷新回测与图表")
        group.add_argument("--skip-backtest", action="store_true", help="兼容旧脚本; 默认已只落 score cache")
    parser.add_argument("--backtest-period", type=int, default=10, help="score 回测调仓/收益评价周期")
    parser.add_argument("--backtest-periods", help="扩容回测调仓周期集合, 逗号或 | 分隔; 默认 5,10,20")
    parser.add_argument("--backtest-groups", type=int, default=20, help="score 回测分组数")
    parser.add_argument("--entry-lag", type=int, default=1, help="建仓延迟, 单位为交易日")
    parser.add_argument("--fuzzy-rebalance-start", action=argparse.BooleanOptionalAction, default=False, help="是否按 N 个交错起点平均 N 日调仓净值")
    parser.add_argument("--direction", choices=["high", "low", "ascending", "descending"], default="high")
    parser.add_argument("--analysis-name", default="analysis", help="扩容回测 analysis 目录名")
    parser.add_argument("--pools", help="回测股票池集合, 逗号或 | 分隔; 默认 all_market + 米筐指数代码 000985.XSHG/932000.INDX/000852.XSHG/000906.XSHG/000905.XSHG/000300.XSHG/000016.XSHG/000510.XSHG")
    parser.add_argument(
        "--preprocess-modes",
        help="评价口径集合, 默认 raw,market_neutralized,industry_neutralized,neutralized",
    )
    parser.add_argument("--long-methods", help="多头定义集合, 默认 group_top,top50,top100")
    parser.add_argument("--label-windows", help="每期标签窗口集合, 默认 1w,1m,1q,half_year,1y,ytd,3y")
    parser.add_argument("--barra-fields", help="Barra/CNE5 风格暴露 matrix 名集合, 逗号或 | 分隔")
    parser.add_argument("--backtest-outputs", help="标准回测产物集合, 逗号或 | 分隔; 默认 all, 可选 summary、barra_regression、style、diagnostics、charts 等")
    parser.add_argument("--benchmark", default="偏股混合基金指数")
    parser.add_argument("--benchmark-field")
    parser.add_argument("--backtest-standardize", choices=["none", "rank_pct", "zscore", "minmax"], default="rank_pct")
    parser.add_argument("--backtest-winsorize-sigma", type=float, default=3.0)
    parser.add_argument("--neutralize-industry", action="store_true")
    parser.add_argument("--neutralize-size", action="store_true")
    parser.add_argument("--industry-scheme")
    parser.add_argument("--industry-field")
    parser.add_argument("--size-field")
    parser.add_argument("--min-listing-days", type=int, default=60)
    parser.add_argument("--exclude-st", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--exclude-suspended", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--tradeable-field")
    parser.add_argument("--st-field")
    parser.add_argument("--suspended-field")
    parser.add_argument("--listed-date-field")
    parser.add_argument("--close-field")
    parser.add_argument("--adj-factor-field")
    parser.add_argument("--disable-adj-factor", action="store_true")
    parser.add_argument("--write-legacy", action="store_true", help="额外写旧版 forward_returns/groups_* 明细产物")
    parser.add_argument("--write-processed-score", action="store_true", help="额外落盘 processed_score.parquet 大面板")
    parser.add_argument("--no-png", action="store_true", help="不渲染 PNG 图表")
    if include_skip:
        parser.add_argument("--force-backtest", action="store_true", help="即使已有回测产物也重跑")
    else:
        parser.add_argument("--force", action="store_true", help="即使已有回测产物也重跑")


def _run_backtest_for_score_update(args) -> bool:
    """Score 更新默认不刷新 analysis; 只有显式 --with-backtest 才跑。"""
    return bool(getattr(args, "with_backtest", False))


def _add_artifact_args(parser) -> None:
    parser.add_argument(
        "--artifact", "----artifact",
        action="append",
        default=[],
        metavar="COMMAND:VALUE",
        help="传给 factor.py handle_artifacts 的手工调度指令; 可重复",
    )


def _csv_tuple(value, *, cast=str) -> tuple:
    if value is None:
        return ()
    raw = value.replace("|", ",").split(",") if isinstance(value, str) else list(value)
    out = []
    for item in raw:
        text = str(item).strip()
        if text:
            out.append(cast(text))
    return tuple(out)


def _make_backtest_spec(args):
    from data.pipeline.sources.factor_standard.pipeline import FactorBacktestSpec

    period = getattr(args, "backtest_period", 10)
    groups = getattr(args, "backtest_groups", 20)
    force = getattr(args, "force_backtest", None)
    if force is None:
        force = getattr(args, "force", False)
    adj_factor_field = getattr(args, "adj_factor_field", None)
    if getattr(args, "disable_adj_factor", False):
        adj_factor_field = ""
    return FactorBacktestSpec(
        rebalance_period=int(period),
        rebalance_periods=_csv_tuple(getattr(args, "backtest_periods", None), cast=int),
        n_groups=int(groups),
        entry_lag=int(getattr(args, "entry_lag", 1)),
        fuzzy_rebalance_start=bool(getattr(args, "fuzzy_rebalance_start", False)),
        direction=getattr(args, "direction", "high"),
        analysis_name=getattr(args, "analysis_name", "analysis"),
        pools=_csv_tuple(getattr(args, "pools", None), cast=str),
        preprocess_modes=_csv_tuple(getattr(args, "preprocess_modes", None), cast=str),
        long_methods=_csv_tuple(getattr(args, "long_methods", None), cast=str),
        label_windows=_csv_tuple(getattr(args, "label_windows", None), cast=str),
        barra_fields=_csv_tuple(getattr(args, "barra_fields", None), cast=str),
        output_items=_csv_tuple(getattr(args, "backtest_outputs", None), cast=str),
        benchmark=getattr(args, "benchmark", "偏股混合基金指数"),
        benchmark_field=getattr(args, "benchmark_field", None),
        winsorize_sigma=getattr(args, "backtest_winsorize_sigma", None),
        standardize=getattr(args, "backtest_standardize", "none"),
        neutralize_industry=bool(getattr(args, "neutralize_industry", False)),
        neutralize_size=bool(getattr(args, "neutralize_size", False)),
        industry_scheme=getattr(args, "industry_scheme", None),
        industry_field=getattr(args, "industry_field", None),
        size_field=getattr(args, "size_field", None),
        min_listing_days=getattr(args, "min_listing_days", None),
        exclude_st=bool(getattr(args, "exclude_st", False)),
        exclude_suspended=bool(getattr(args, "exclude_suspended", False)),
        close_field=getattr(args, "close_field", None),
        adj_factor_field=adj_factor_field,
        tradeable_field=getattr(args, "tradeable_field", None),
        st_field=getattr(args, "st_field", None),
        suspended_field=getattr(args, "suspended_field", None),
        listed_date_field=getattr(args, "listed_date_field", None),
        write_legacy=bool(getattr(args, "write_legacy", False)),
        write_processed_score=True if getattr(args, "write_processed_score", False) else None,
        render_charts=not bool(getattr(args, "no_png", False)),
        force=bool(force),
    )


def _init_one(args_tuple):
    """单个因子初始化 (进程池 worker). 日志收集到返回值, 不依赖 stdout."""
    code, force, time_strategy, run_backtest, backtest_spec, artifacts = args_tuple
    import time
    t0 = time.time()
    try:
        from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
        pipeline = FactorStandardPipeline()
        result = pipeline.init_factor(
            code,
            force=force,
            time_strategy=time_strategy,
            run_backtest=run_backtest,
            backtest_spec=backtest_spec,
            artifacts=artifacts,
        )
        result["elapsed_s"] = round(time.time() - t0, 1)
        return code, result
    except Exception as e:
        return code, {
            "status": "failed",
            "error": f"{type(e).__name__}: {e}",
            "elapsed_s": round(time.time() - t0, 1),
        }


def _update_one(args_tuple):
    """单个因子增量更新 (进程池 worker)."""
    code, run_backtest, backtest_spec, artifacts = args_tuple
    import time
    t0 = time.time()
    try:
        from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
        pipeline = FactorStandardPipeline()
        result = pipeline.update_factor(
            code,
            run_backtest=run_backtest,
            backtest_spec=backtest_spec,
            artifacts=artifacts,
        )
        result["elapsed_s"] = round(time.time() - t0, 1)
        return code, result
    except Exception as e:
        return code, {
            "status": "failed",
            "error": f"{type(e).__name__}: {e}",
            "elapsed_s": round(time.time() - t0, 1),
        }


def _backtest_one(args_tuple):
    """单个因子 score 回测刷新 (进程池 worker)."""
    code, backtest_spec = args_tuple
    import time
    t0 = time.time()
    try:
        from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
        pipeline = FactorStandardPipeline()
        result = pipeline.run_factor_backtest(
            code,
            backtest_spec=backtest_spec,
            force=backtest_spec.force,
        )
        result["elapsed_s"] = round(time.time() - t0, 1)
        return code, result
    except Exception as e:
        return code, {
            "status": "failed",
            "error": f"{type(e).__name__}: {e}",
            "elapsed_s": round(time.time() - t0, 1),
        }


def _init_all_parallel(codes, *, force, time_strategy, run_backtest, backtest_spec, artifacts, n_workers):
    """用进程池并行初始化多个因子, 主进程实时打印完成状态."""
    from concurrent.futures import ProcessPoolExecutor, as_completed
    tasks = [(code, force, time_strategy, run_backtest, backtest_spec, artifacts) for code in codes]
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


def _backtest_all_parallel(codes, *, backtest_spec, n_workers):
    """用进程池并行刷新多个因子的 analysis 派生产物."""
    from concurrent.futures import ProcessPoolExecutor, as_completed
    results = {}
    with ProcessPoolExecutor(max_workers=n_workers) as pool:
        tasks = [(code, backtest_spec) for code in codes]
        futures = {pool.submit(_backtest_one, task): task[0] for task in tasks}
        for future in as_completed(futures):
            code, result = future.result()
            results[code] = result
            status = result.get("status", "unknown")
            elapsed = result.get("elapsed_s", "?")
            mark = {"done": "✅", "skipped": "⏭", "partial": "⚠", "failed": "❌"}.get(status, "?")
            err_msg = result.get("error") or result.get("reason") or result.get("message") or ""
            err = f" — {err_msg}" if status == "failed" and err_msg else ""
            print(f"  {mark} {code} ({elapsed}s){err}", flush=True)
    return results


def _update_layer_parallel(codes, *, run_backtest, backtest_spec, artifacts, n_workers):
    """用进程池并行增量更新同一拓扑层内的多个因子."""
    from concurrent.futures import ProcessPoolExecutor, as_completed
    results = {}
    with ProcessPoolExecutor(max_workers=n_workers) as pool:
        tasks = [(code, run_backtest, backtest_spec, artifacts) for code in codes]
        futures = {pool.submit(_update_one, task): task[0] for task in tasks}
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
    _add_artifact_args(p_init)
    _add_backtest_args(p_init)

    p_init_all = sub.add_parser("init-all", help="批量 init 全部未初始化因子")
    p_init_all.add_argument("--force", action="store_true")
    p_init_all.add_argument("--time-strategy", choices=["latest", "spec"], default="latest")
    p_init_all.add_argument("--continue-on-error", action="store_true", default=True)
    p_init_all.add_argument("--parallel", "-j", type=int, default=1, help="并行进程数 (默认 1 串行)")
    _add_artifact_args(p_init_all)
    _add_backtest_args(p_init_all)

    p_upd = sub.add_parser("update", help="增量更新单因子")
    p_upd.add_argument("factor_code")
    _add_artifact_args(p_upd)
    _add_backtest_args(p_upd)

    p_repair = sub.add_parser("repair-registry", help="用已有 score.parquet 补齐单因子 StateIndex 运行记录")
    p_repair.add_argument("factor_code")
    p_repair.add_argument("--force", action="store_true", help="StateIndex 已有记录时也重写")

    p_upd_all = sub.add_parser("update-all", help="批量增量更新全部因子")
    p_upd_all.add_argument("factor_codes", nargs="*", help="可选: 只更新指定 factor_code 子集")
    p_upd_all.add_argument("--parallel", "-j", type=int, default=1, help="并行进程数 (默认 1 串行)")
    _add_artifact_args(p_upd_all)
    _add_backtest_args(p_upd_all)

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

    p_watermark = sub.add_parser(
        "watermark",
        help="全池数据水位 + 连续性投影 (score 末日 vs dependency_end vs 最新交易日 + 近 60 交易日缺口)",
    )
    p_watermark.add_argument("factor_codes", nargs="*", help="可选: 只看指定 factor_code")
    p_watermark.add_argument("--json", action="store_true", help="输出完整 JSON")

    p_backtest = sub.add_parser(
        "backtest",
        aliases=["analysis"],
        help="基于已落库 score 生成标准回测 parquet 与 PNG",
    )
    p_backtest.add_argument("factor_code")
    _add_backtest_args(p_backtest, include_skip=False)

    p_backtest_all = sub.add_parser(
        "backtest-all",
        aliases=["analysis-all"],
        help="基于已落库 score 并行生成全部标准因子的标准回测 parquet 与 PNG",
    )
    p_backtest_all.add_argument("factor_codes", nargs="*", help="可选: 只刷新指定 factor_code")
    p_backtest_all.add_argument("--parallel", "-j", type=int, default=1, help="并行进程数 (默认 1 串行)")
    p_backtest_all.add_argument("--continue-on-error", action="store_true", default=True)
    _add_backtest_args(p_backtest_all, include_skip=False)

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
        backtest_spec = _make_backtest_spec(args)
        result = pipeline.init_factor(
            args.factor_code, start=args.start, end=args.end,
            force=args.force, time_strategy=args.time_strategy,
            run_backtest=_run_backtest_for_score_update(args),
            backtest_spec=backtest_spec,
            artifacts=args.artifact,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "init-all":
        backtest_spec = _make_backtest_spec(args)
        codes = [e["factor_code"] for e in pipeline.list_factors()]
        if args.parallel > 1:
            results = _init_all_parallel(
                codes,
                force=args.force,
                time_strategy=args.time_strategy,
                run_backtest=_run_backtest_for_score_update(args),
                backtest_spec=backtest_spec,
                artifacts=args.artifact,
                n_workers=args.parallel,
            )
        else:
            results = {}
            for code in codes:
                try:
                    results[code] = pipeline.init_factor(
                        code,
                        force=args.force,
                        time_strategy=args.time_strategy,
                        run_backtest=_run_backtest_for_score_update(args),
                        backtest_spec=backtest_spec,
                        artifacts=args.artifact,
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
        result = pipeline.update_factor(
            args.factor_code,
            run_backtest=_run_backtest_for_score_update(args),
            backtest_spec=_make_backtest_spec(args),
            artifacts=args.artifact,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "repair-registry":
        result = pipeline.repair_cache_registry(args.factor_code, force=args.force)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd in {"backtest", "analysis"}:
        result = pipeline.run_factor_backtest(
            args.factor_code,
            rebalance_period=args.backtest_period,
            groups=args.backtest_groups,
            render_charts=not args.no_png,
            backtest_spec=_make_backtest_spec(args),
            force=args.force,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    elif args.cmd in {"backtest-all", "analysis-all"}:
        backtest_spec = _make_backtest_spec(args)
        codes = [str(code).upper() for code in args.factor_codes] or [
            str(e["factor_code"]).upper()
            for e in pipeline.list_factors()
            if e.get("factor_code")
        ]
        if args.parallel > 1:
            results = _backtest_all_parallel(
                codes,
                backtest_spec=backtest_spec,
                n_workers=args.parallel,
            )
        else:
            results = {}
            for code in codes:
                code, result = _backtest_one((code, backtest_spec))
                results[code] = result
                if result.get("status") == "failed" and not args.continue_on_error:
                    break
        done = sum(1 for r in results.values() if r.get("status") == "done")
        skipped = sum(1 for r in results.values() if r.get("status") == "skipped")
        partial = sum(1 for r in results.values() if r.get("status") == "partial")
        failed = sum(1 for r in results.values() if r.get("status") == "failed")
        print(
            f"\n=== backtest-all summary: {done} done / {skipped} skipped / "
            f"{partial} partial / {failed} failed (total {len(results)}) ===\n"
        )
        for code, r in results.items():
            mark = {"done": "✅", "skipped": "⏭", "partial": "⚠", "failed": "❌"}.get(r.get("status"), "?")
            print(f"  {mark} {code}")
        if failed or partial:
            print("\n--- failures / partial ---")
            for code, r in results.items():
                if r.get("status") in {"failed", "partial"}:
                    print(f"  {code}: {r.get('error', r.get('status', ''))}")
    elif args.cmd == "update-all":
        factor_codes = [str(code).upper() for code in getattr(args, "factor_codes", [])] or None
        if args.parallel > 1:
            result = {}
            plan = pipeline.plan_all(factor_codes)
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
                layer_result = (
                    _update_layer_parallel(
                        runnable,
                        run_backtest=_run_backtest_for_score_update(args),
                        backtest_spec=_make_backtest_spec(args),
                        artifacts=args.artifact,
                        n_workers=args.parallel,
                    )
                    if runnable
                    else {}
                )
                for code, payload in layer_result.items():
                    if payload.get("status") in {"failed", "requires_training", "blocked"}:
                        blocked_or_failed.add(code)
                result.update(layer_result)
        else:
            result = pipeline.update_all(
                factor_codes,
                run_backtest=_run_backtest_for_score_update(args),
                backtest_spec=_make_backtest_spec(args),
                artifacts=args.artifact,
            )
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
    elif args.cmd == "watermark":
        codes = [str(c).upper() for c in (args.factor_codes or [])] or None
        report = pipeline.watermark_report(codes)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        else:
            print(f"全市场最新交易日: {report.get('calendar_end')}")
            print(f"分类汇总: {report.get('summary')}")
            interesting = [
                r for r in report["factors"]
                if r["status"] not in {"at_watermark"} or r["recent_gaps"]
            ]
            for r in interesting:
                extra = f" gaps={r['recent_gaps'][:5]}" if r["recent_gaps"] else ""
                reason = f" ({r['blocked_reason']})" if r.get("blocked_reason") else ""
                print(
                    f"  [{r['status']}] {r['factor_code']}: score_end={r['score_end']} "
                    f"dep_end={r['dependency_end']}{reason}{extra}"
                )


if __name__ == "__main__":
    main()

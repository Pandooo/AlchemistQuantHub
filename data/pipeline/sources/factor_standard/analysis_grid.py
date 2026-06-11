"""analysis_grid — 标准因子参数网格回测跑批 (analysis 域批量构建入口)

把全部 active factor_standard 的 raw score 按 canonical 参数网格
(quant_core.factor.analysis_store.canonical_grid, 3 universe x 2 type x 3 forward x 2 groups)
跑 legacy 标准回测, 产物落 {paths.factor.analysis}/<category>/<name>/<cell>/:

    group_nav.parquet / long_nav.parquet / ic_series.parquet / coverage.parquet
    summary.parquet / params.json / meta.json

单 cell 构建核心 (面板加载 / 回测参数 / meta / 幂等) 统一在
quant_core.factor.analysis_build — 与 Web 按需实时计算共用同一实现, 本脚本只做
任务列举 + multiprocessing 编排:

- 共享面板在每个 worker 进程加载一次 (initializer), 摊薄 IO
- 幂等: cell meta.json 的 (start, end, score_mtime, 中性化数据源) 一致时跳过, --force 重算
- 窗口: --start/--end 是构建窗口 (首批 YTD); 历史全量后续以更早 start 重建覆盖

用法 (主仓库 cwd):
    .venv/bin/python3 -m data.pipeline.sources.factor_standard.analysis_grid \
        --start 2026-01-01 --workers 8
"""

from __future__ import annotations

import argparse
import time
import warnings
from datetime import date
from pathlib import Path

# worker 进程级共享面板 (initializer 填充)
_PANELS: dict = {}


def _init_worker(start: str, end: str) -> None:
    """每个 worker 进程加载一次共享面板。"""
    warnings.filterwarnings("ignore")
    from quant_core.factor.analysis_build import load_shared_panels

    _PANELS.update(load_shared_panels(start, end))


def _run_factor(task: dict) -> dict:
    """单因子 x 全部 cell。返回 {factor_code, built, skipped, errors}."""
    from quant_core.factor.analysis_build import (
        build_factor_cell,
        resolve_build_window,
        should_skip_cell,
    )
    from quant_core.factor.analysis_store import AnalysisCell
    from quant_core.factor.backtest import (
        _listed_days_from_dates,
        _load_frame,
        _normalize_frame,
    )

    factor_code = task["factor_code"]
    start, end = task["start"], task["end"]
    score_path = Path(task["score_path"])
    analysis_dir = Path(task["analysis_dir"])
    cells = [AnalysisCell(**c) for c in task["cells"]]
    force = bool(task["force"])

    result = {"factor_code": factor_code, "built": 0, "skipped": 0, "errors": []}
    try:
        score_mtime = score_path.stat().st_mtime
        score = _normalize_frame(_load_frame(score_path), "score")
        score_last_date = str(score.index.max())[:10] if len(score.index) else ""
    except Exception as exc:  # noqa: BLE001
        result["errors"].append({"cell": "*", "error": f"score 加载失败: {exc}"})
        return result

    listed_days = _listed_days_from_dates(_PANELS["listed_date"], _PANELS["close"].index, score.columns)

    for cell in cells:
        cell_dir = analysis_dir / cell.name
        if not force and should_skip_cell(cell_dir, cell, start=start, end=end, score_mtime=score_mtime):
            result["skipped"] += 1
            continue
        # 重建窗口只扩不缩 (web 按需扩窗的 cell 不被跑批缩回); force 显式重置为跑批窗口
        build_start, build_end = (start, end) if force else resolve_build_window(cell_dir, start, end)
        if build_start < start:
            # 既有窗口早于跑批面板窗口, worker 面板无法支撑 → 交给 web 按需路径维护
            result["skipped"] += 1
            continue
        try:
            build_factor_cell(
                score,
                cell,
                cell_dir,
                _PANELS,
                factor_code=factor_code,
                start=build_start,
                end=build_end,
                score_mtime=score_mtime,
                score_last_date=score_last_date,
                listed_days=listed_days,
            )
            result["built"] += 1
        except Exception as exc:  # noqa: BLE001
            result["errors"].append({"cell": cell.name, "error": f"{type(exc).__name__}: {exc}"})
    return result


def _list_factor_tasks(start: str, end: str, *, only: set[str] | None, limit: int | None, force: bool, cells: list[dict]) -> list[dict]:
    from quant_core.factor.analysis_store import factor_analysis_dir
    from quant_core.runtime.paths import factor_result_root
    from quant_core.state_index import query

    entities = query.list_entities("factor_standard", active_only=True)
    tasks: list[dict] = []
    for e in sorted(entities, key=lambda x: x.get("entity_code", "")):
        code = e.get("entity_code", "")
        if only and code.upper() not in only:
            continue
        category = (e.get("category") or "other").lower()
        name = code.lower()
        score_path = factor_result_root() / category / name / "score.parquet"
        if not score_path.exists():
            candidates = sorted(factor_result_root().glob(f"*/{name}/score.parquet"))
            if not candidates:
                continue
            score_path = candidates[0]
            category = score_path.parent.parent.name
        tasks.append({
            "factor_code": code,
            "category": category,
            "score_path": str(score_path),
            "analysis_dir": str(factor_analysis_dir(category, name)),
            "start": start,
            "end": end,
            "force": force,
            "cells": cells,
        })
        if limit and len(tasks) >= limit:
            break
    return tasks


def main() -> int:
    parser = argparse.ArgumentParser(description="标准因子参数网格回测跑批 (analysis 域)")
    parser.add_argument("--start", required=True, help="构建窗口起点 YYYY-MM-DD (首批 YTD: 2026-01-01)")
    parser.add_argument("--end", default=date.today().isoformat(), help="构建窗口终点, 默认今天")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--factors", help="只跑指定因子 (逗号分隔 factor_code), 默认全部 active")
    parser.add_argument("--limit", type=int, help="只跑前 N 个因子 (调试)")
    parser.add_argument("--force", action="store_true", help="重算已存在 cell")
    args = parser.parse_args()

    from quant_core.factor.analysis_store import canonical_grid

    cells = [c.to_dict() for c in canonical_grid()]
    only = {s.strip().upper() for s in args.factors.split(",") if s.strip()} if args.factors else None
    tasks = _list_factor_tasks(args.start, args.end, only=only, limit=args.limit, force=args.force, cells=cells)
    if not tasks:
        print("没有可跑的因子任务")
        return 1
    print(f"[analysis_grid] factors={len(tasks)} cells/factor={len(cells)} window={args.start}..{args.end} workers={args.workers}")

    t0 = time.time()
    totals = {"built": 0, "skipped": 0, "errors": 0}
    failures: list[dict] = []
    if args.workers <= 1:
        _init_worker(args.start, args.end)
        results = (_run_factor(t) for t in tasks)
        for i, r in enumerate(results, 1):
            totals["built"] += r["built"]
            totals["skipped"] += r["skipped"]
            totals["errors"] += len(r["errors"])
            failures.extend({"factor_code": r["factor_code"], **e} for e in r["errors"])
            print(f"[{i}/{len(tasks)}] {r['factor_code']}: built={r['built']} skipped={r['skipped']} errors={len(r['errors'])} elapsed={time.time()-t0:.0f}s", flush=True)
    else:
        import multiprocessing as mp

        ctx = mp.get_context("spawn")
        with ctx.Pool(processes=args.workers, initializer=_init_worker, initargs=(args.start, args.end)) as pool:
            for i, r in enumerate(pool.imap_unordered(_run_factor, tasks), 1):
                totals["built"] += r["built"]
                totals["skipped"] += r["skipped"]
                totals["errors"] += len(r["errors"])
                failures.extend({"factor_code": r["factor_code"], **e} for e in r["errors"])
                print(f"[{i}/{len(tasks)}] {r['factor_code']}: built={r['built']} skipped={r['skipped']} errors={len(r['errors'])} elapsed={time.time()-t0:.0f}s", flush=True)

    print(f"[analysis_grid] done in {time.time()-t0:.0f}s: {totals}")
    if failures:
        print(f"[analysis_grid] {len(failures)} cell failures (前 20 条):")
        for f in failures[:20]:
            print(f"  - {f['factor_code']} / {f['cell']}: {f['error']}")
    return 0 if totals["errors"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())

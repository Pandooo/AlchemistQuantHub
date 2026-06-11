"""analysis_grid — 标准因子参数网格回测跑批 (analysis 域构建入口)

把全部 active factor_standard 的 raw score 按 canonical 参数网格
(quant_core.factor.analysis_store.canonical_grid, 3 universe x 2 type x 3 forward x 2 groups)
跑 legacy 标准回测 (quant_core.factor.backtest.run_score_backtest, 单一口径不引入 fast 近似),
产物落 {paths.factor.analysis}/<category>/<name>/<cell>/:

    group_nav.parquet / long_nav.parquet / ic_series.parquet / coverage.parquet
    summary.parquet / params.json / meta.json

设计要点:
- 共享面板: close/tradeable/st/suspended/listed_date/industry/size/benchmark/universe 成分
  在每个 worker 进程加载一次 (multiprocessing initializer), 摊薄 IO
- csi800 成分: 本地暂无 000906 成分 matrix, 按中证官方定义用 hs300(000300) ∪ csi500(000905)
  并集精确合成, meta.json 记录 universe_source
- size 中性化字段: ricequant 估值 matrix 已退役, 使用 gild_cn_eq_stock_valuation_1d_negotiablemv (流通市值)
- 幂等: cell meta.json 的 (start, end, score_mtime) 一致时跳过, --force 重算
- 窗口: --start/--end 是构建窗口 (首批 YTD); 历史全量后续以更早 start 重建覆盖

用法 (主仓库 cwd):
    .venv/bin/python3 -m data.pipeline.sources.factor_standard.analysis_grid \
        --start 2026-01-01 --workers 8
"""

from __future__ import annotations

import argparse
import json
import time
import traceback
import warnings
from dataclasses import replace
from datetime import datetime, date
from pathlib import Path

CELL_OUTPUT_ITEMS = ("summary", "group_nav", "long_nav", "ic_series", "coverage")

# 中性化数据源: type-neutralized = 市值 + 行业 (申万一级) 双中性化
# 市值用 RQ 总市值 (cn_cs_factor_1d 全量库, log 后截面 OLS 残差化, 同 Barra SIZE 口径)
SIZE_FIELD = "ricequant_cn_eq_stock_valuation_1d_market_cap"
INDUSTRY_SCHEME = "sw"

# universe → (成分 matrix 列表 取并集, benchmark 标签, benchmark close matrix, benchmark 列)
UNIVERSE_SPECS: dict[str, dict] = {
    "all_market": {
        "member_matrices": (),
        "benchmark": "881001.WI",
        "benchmark_field": "wind_cn_eq_index_wanda_1d_close",
        "benchmark_col": "881001.WI",
    },
    "csi800": {
        # 中证800 官方定义 = 沪深300 ∪ 中证500, 本地无 000906 成分 matrix 时按定义并集合成
        "member_matrices": (
            "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member",
            "ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member",
        ),
        "benchmark": "000906.SH",
        "benchmark_field": "ricequant_cn_eq_index_quote_1d_close",
        "benchmark_col": "000906.XSHG",
    },
    "hs300": {
        "member_matrices": (
            "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member",
        ),
        "benchmark": "000300.SH",
        "benchmark_field": "ricequant_cn_eq_index_quote_1d_close",
        "benchmark_col": "000300.XSHG",
    },
}

# worker 进程级共享面板 (initializer 填充)
_PANELS: dict = {}


def _engine_version() -> str:
    try:
        from importlib.metadata import version

        return version("alchemist-quant-hub")
    except Exception:  # noqa: BLE001
        return "unknown"


def _load_bool_union(adapter, names: tuple[str, ...], start: str, end: str):
    import pandas as pd

    merged = None
    for name in names:
        frame = adapter.get_matrix(name, start=start, end=end, warn_stale=False)
        if not isinstance(frame.index, pd.DatetimeIndex):
            frame = frame.copy()
            frame.index = pd.to_datetime(frame.index)
        flag = frame.fillna(0).astype("float64").ne(0.0)
        if merged is None:
            merged = flag
        else:
            cols = merged.columns.union(flag.columns)
            idx = merged.index.union(flag.index)
            merged = (
                merged.reindex(index=idx, columns=cols, fill_value=False)
                | flag.reindex(index=idx, columns=cols, fill_value=False)
            )
    return merged


def _init_worker(start: str, end: str) -> None:
    """每个 worker 进程加载一次共享面板。"""
    warnings.filterwarnings("ignore")
    import pandas as pd  # noqa: F401
    from quant_core.data.matrix import MatrixAdapter
    from quant_core.factor.backtest import (
        FactorScoreBacktestParams,
        _load_close_frame,
        _load_matrix_field,
        _resolve_industry_field,
        _normalize_frame,
    )

    adapter = MatrixAdapter()
    probe = FactorScoreBacktestParams(rebalance_period=10)
    # close 加载窗口前置 40 自然日缓冲 (entry/pct_change 基点); probe 列必须是全市场列集
    # (_load_close_frame 按 score.columns 限制加载列), 用 1 日切片取 close matrix 全列
    pad_start = (pd.Timestamp(start) - pd.Timedelta(days=40)).date().isoformat()
    all_cols = adapter.get_matrix(probe.close_field, start=end, end=end, warn_stale=False).columns
    window_probe = pd.DataFrame(
        index=pd.DatetimeIndex([pd.Timestamp(pad_start), pd.Timestamp(end)]),
        columns=all_cols,
        dtype="float64",
    )

    close = _load_close_frame(probe, window_probe, close=None, data_loader=None)
    panels: dict = {"close": close}
    for key, field in (
        ("tradeable", probe.tradeable_field),
        ("st", probe.st_field),
        ("suspended", probe.suspended_field),
    ):
        panels[key] = _load_matrix_field(field, window_probe, probe, data_loader=None, name=key, columns=None)

    # listed_date 是静态表, 全量加载, per-factor 转 listed_days
    panels["listed_date"] = adapter.get_matrix(probe.listed_date_field, warn_stale=False)

    industry_field = _resolve_industry_field(
        FactorScoreBacktestParams(rebalance_period=10, neutralize_industry=True, industry_scheme=INDUSTRY_SCHEME)
    )
    panels["industry"] = _normalize_frame(
        adapter.get_matrix(industry_field, start=pad_start, end=end, warn_stale=False), "industry"
    )
    panels["industry_field"] = industry_field
    panels["size"] = _normalize_frame(
        adapter.get_matrix(SIZE_FIELD, start=pad_start, end=end, warn_stale=False), "size"
    )

    benchmarks: dict[str, pd.Series] = {}
    universes: dict[str, pd.DataFrame | None] = {}
    for pool, spec in UNIVERSE_SPECS.items():
        bm = adapter.get_matrix(spec["benchmark_field"], start=pad_start, end=end, warn_stale=False)
        col = spec["benchmark_col"]
        series = bm[col] if col in bm.columns else bm.iloc[:, 0]
        series.index = pd.to_datetime(series.index)
        benchmarks[pool] = series.sort_index().astype(float)
        universes[pool] = (
            _load_bool_union(adapter, spec["member_matrices"], pad_start, end)
            if spec["member_matrices"]
            else None
        )
    panels["benchmarks"] = benchmarks
    panels["universes"] = universes
    _PANELS.update(panels)


def _cell_meta(cell, *, factor_code: str, start: str, end: str, score_mtime: float, score_last_date: str, universe_source: str) -> dict:
    neutralized = cell.type == "neutralized"
    return {
        "factor_code": factor_code,
        "cell": cell.name,
        "params": cell.to_dict(),
        "start": start,
        "end": end,
        "score_mtime": round(float(score_mtime), 3),
        "score_last_date": score_last_date,
        "universe_source": universe_source,
        "size_field": SIZE_FIELD if neutralized else None,
        "industry_scheme": INDUSTRY_SCHEME if neutralized else None,
        "engine": "quant_core.factor.backtest.run_score_backtest",
        "engine_version": _engine_version(),
        "output_items": list(CELL_OUTPUT_ITEMS),
        "built_at": datetime.now().isoformat(timespec="seconds"),
    }


def _should_skip(cell_dir: Path, cell, *, start: str, end: str, score_mtime: float) -> bool:
    meta_path = cell_dir / "meta.json"
    if not meta_path.exists() or not (cell_dir / "group_nav.parquet").exists():
        return False
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return False
    neutralized = cell.type == "neutralized"
    return (
        meta.get("start") == start
        and meta.get("end") == end
        and abs(float(meta.get("score_mtime", -1)) - float(score_mtime)) < 0.5
        # 中性化数据源变更时旧 cell 自动失效重跑 (旧 meta 缺字段 → 不匹配)
        and meta.get("size_field") == (SIZE_FIELD if neutralized else None)
        and meta.get("industry_scheme") == (INDUSTRY_SCHEME if neutralized else None)
    )


def _run_factor(task: dict) -> dict:
    """单因子 x 全部 cell。返回 {factor_code, built, skipped, errors}."""
    import pandas as pd
    from quant_core.factor.analysis_store import AnalysisCell
    from quant_core.factor.backtest import (
        FactorScoreBacktestParams,
        run_score_backtest,
        _listed_days_from_dates,
        _normalize_frame,
        _load_frame,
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

    close = _PANELS["close"]
    listed_days = _listed_days_from_dates(_PANELS["listed_date"], close.index, score.columns)

    for cell in cells:
        cell_dir = analysis_dir / cell.name
        if not force and _should_skip(cell_dir, cell, start=start, end=end, score_mtime=score_mtime):
            result["skipped"] += 1
            continue
        spec = UNIVERSE_SPECS[cell.universe]
        universe_source = (
            " ∪ ".join(spec["member_matrices"]) if spec["member_matrices"] else "all_market"
        )
        neutralized = cell.type == "neutralized"
        params = FactorScoreBacktestParams(
            rebalance_period=int(cell.forward),
            n_groups=int(cell.groups),
            start=start,
            end=end,
            universe=None if cell.universe == "all_market" else cell.universe,
            benchmark=spec["benchmark"],
            benchmark_field=spec["benchmark_field"],
            neutralize_industry=neutralized,
            neutralize_size=neutralized,
            industry_scheme=INDUSTRY_SCHEME if neutralized else None,
            industry_field=_PANELS["industry_field"] if neutralized else None,
            size_field=SIZE_FIELD if neutralized else None,
            output_items=CELL_OUTPUT_ITEMS,
            write_processed_score=False,
        )
        try:
            run_score_backtest(
                score,
                cell_dir,
                params,
                close=close,
                benchmark_close=_PANELS["benchmarks"][cell.universe],
                target_universe=_PANELS["universes"][cell.universe],
                tradeable=_PANELS["tradeable"],
                st=_PANELS["st"],
                suspended=_PANELS["suspended"],
                listed_days=listed_days,
                industry=_PANELS["industry"] if neutralized else None,
                size=_PANELS["size"] if neutralized else None,
                write_charts=False,
            )
            (cell_dir / "meta.json").write_text(
                json.dumps(
                    _cell_meta(
                        cell,
                        factor_code=factor_code,
                        start=start,
                        end=end,
                        score_mtime=score_mtime,
                        score_last_date=score_last_date,
                        universe_source=universe_source,
                    ),
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            result["built"] += 1
        except Exception as exc:  # noqa: BLE001
            result["errors"].append({"cell": cell.name, "error": f"{type(exc).__name__}: {exc}"})
    return result


def _list_factor_tasks(start: str, end: str, *, only: set[str] | None, limit: int | None, force: bool, cells: list[dict]) -> list[dict]:
    from quant_core.runtime.paths import factor_result_root
    from quant_core.factor.analysis_store import factor_analysis_dir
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

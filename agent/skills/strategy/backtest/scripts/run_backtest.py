#!/usr/bin/env python3
"""run_backtest.py — strategy.backtest 主入口.

加载 exploration/strategy.py 所有 Strategy 类 → 调 StrategyRunner →
落 rounds/r{N}/strategies/{STRATEGY_CODE}/ 标准产物 + sanity_check + 单策略 BACKTEST_REPORT.md.

设计:
- ★ StrategyRunner 编排 SPEC 参数解析 + prepare() + RQAlphaPlusRunner 执行
- 多 Strategy 类逐个跑 (StrategyRunner.run 内部是同步事件循环, 跨 Strategy 并行收益小)
- 单 Phase: 策略本身就是输出, 无 factor.backtest 那种 Phase B 策略复现层

用法:
    .venv/bin/python3 agent/skills/strategy/backtest/scripts/run_backtest.py \\
        strategy/{user}/{cat}/{name} \\
        [--round rN]        # 默认用最新 r{N}; 显式指定时覆盖
        [--only "FMT_H3_*"] # fnmatch 过滤 strategy_code (参数矩阵分批跑)
        [--jobs 6]          # 跨 Strategy 进程并行 (单策略内仍串行; 参数网格 ≥50 类场景)

退出码: 0=PASS / 1=路径错 / 2=策略加载失败 / 3=回测失败 / 4=SUSPECT 触发
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.utils.round_manager import get_current_round_dir, set_latest_round_dir  # noqa: E402


def _benchmark_code_candidates(code: str) -> list[str]:
    raw = str(code or "").strip()
    if not raw:
        return []
    candidates = [raw, raw.upper()]
    for item in list(candidates):
        upper = item.upper()
        if upper.endswith(".XSHG"):
            candidates.append(upper.replace(".XSHG", ".SH"))
        elif upper.endswith(".XSHE"):
            candidates.append(upper.replace(".XSHE", ".SZ"))
        elif upper.endswith(".SH"):
            candidates.append(upper.replace(".SH", ".XSHG"))
        elif upper.endswith(".SZ"):
            candidates.append(upper.replace(".SZ", ".XSHE"))
    return list(dict.fromkeys(candidates))


def _series_perf_stats(series, annualizer: int) -> dict[str, float]:
    import math

    import pandas as pd

    s = pd.to_numeric(series, errors="coerce").dropna()
    if len(s) < 2:
        return {"cum_return": 0.0, "annualized_return": 0.0, "max_drawdown": 0.0}
    first = float(s.iloc[0])
    last = float(s.iloc[-1])
    if not math.isfinite(first) or abs(first) < 1e-12 or not math.isfinite(last):
        return {"cum_return": 0.0, "annualized_return": 0.0, "max_drawdown": 0.0}
    cum_return = last / first - 1.0
    annualized_return = (1.0 + cum_return) ** (annualizer / max(len(s) - 1, 1)) - 1.0
    dd = (s / s.cummax() - 1.0).min()
    max_drawdown = float(dd) if math.isfinite(dd) else 0.0
    return {
        "cum_return": float(cum_return),
        "annualized_return": float(annualized_return),
        "max_drawdown": max_drawdown,
    }


def _relative_nav(strategy_nav, benchmark_nav):
    import numpy as np
    import pandas as pd

    joined = pd.concat(
        [strategy_nav.rename("strategy"), benchmark_nav.rename("benchmark")],
        axis=1,
    ).dropna()
    if joined.empty:
        return pd.Series(index=strategy_nav.index, dtype=float)
    base = joined["strategy"].iloc[0] / joined["benchmark"].iloc[0]
    if not np.isfinite(base) or abs(base) < 1e-12:
        return pd.Series(index=strategy_nav.index, dtype=float)
    return ((joined["strategy"] / joined["benchmark"]) / base).reindex(strategy_nav.index)


def _select_matrix_series(frame, code: str, field: str):
    """按统一证券代码候选从 matrix 中选列并规范日期索引。"""
    import pandas as pd

    columns_by_text = {str(col): col for col in frame.columns}
    selected_col = next(
        (columns_by_text[candidate] for candidate in _benchmark_code_candidates(code) if candidate in columns_by_text),
        None,
    )
    if selected_col is None and len(frame.columns) == 1:
        selected_col = frame.columns[0]
    if selected_col is None:
        sample = ", ".join(map(str, list(frame.columns[:8])))
        raise ValueError(f"{field} 找不到基准列 {code}; 可用列样例: {sample}")
    series = pd.to_numeric(frame[selected_col], errors="coerce")
    series.index = pd.DatetimeIndex(pd.to_datetime(series.index)).normalize()
    series = series.groupby(level=0).last().sort_index()
    return series, selected_col


def attach_declared_benchmark_nav(result, strategy_cls) -> dict[str, Any]:
    """用策略类声明的 benchmark close matrix 生成基准净值.

    这里不依赖 rqalpha 内部 benchmark 字段映射；研究策略可以按 class 声明
    benchmark_code/benchmark_field，回测产物和图表统一消费 NavFrame.benchmark_nav。
    """
    import math

    import pandas as pd

    from quant_core.data.matrix import MatrixAdapter

    benchmark_kind = str(getattr(strategy_cls, "benchmark_kind", "official_index") or "official_index").strip()
    benchmark_code = str(getattr(strategy_cls, "benchmark_code", "") or "").strip()
    benchmark_field = str(getattr(strategy_cls, "benchmark_field", "") or "").strip()
    benchmark_name = str(getattr(strategy_cls, "benchmark_name", "") or "").strip()
    if not benchmark_code and not benchmark_field:
        return {}
    if not benchmark_code or not benchmark_field:
        raise ValueError(
            f"{strategy_cls.strategy_code} 基准声明不完整: "
            f"benchmark_code={benchmark_code!r}, benchmark_field={benchmark_field!r}"
        )

    nav = result.nav.nav
    if nav is None or not len(nav):
        raise ValueError(f"{strategy_cls.strategy_code} 缺少策略净值，无法对齐基准")

    nav_dates = pd.DatetimeIndex(pd.to_datetime(nav.index))
    if nav_dates.tz is not None:
        nav_dates = nav_dates.tz_convert(None)
    nav_dates = nav_dates.normalize()
    start = nav_dates.min().strftime("%Y-%m-%d")
    end = nav_dates.max().strftime("%Y-%m-%d")

    adapter = MatrixAdapter(ROOT / ".data" / "matrix")
    frame = adapter.get_matrix(benchmark_field, start=start, end=end, warn_stale=False)
    if frame is None or frame.empty:
        raise ValueError(f"{benchmark_field} 在 {start} ~ {end} 内无基准数据")

    if benchmark_kind == "official_index":
        series, selected_col = _select_matrix_series(frame, benchmark_code, benchmark_field)
        series = series.dropna()
        if series.empty:
            raise ValueError(f"{benchmark_field}.{selected_col} 基准 close 全为空")
        aligned = series.reindex(nav_dates).ffill()
        if aligned.dropna().empty:
            raise ValueError(f"{benchmark_field}.{selected_col} 无法对齐策略净值日期")
        first = float(aligned.dropna().iloc[0])
        if not math.isfinite(first) or first <= 0.0:
            raise ValueError(f"{benchmark_field}.{selected_col} 首个有效基准 close 非法: {first}")
        benchmark_nav = aligned / first
        benchmark_columns = [str(selected_col)]
        weight_field = ""
        weight_lag = 0
    elif benchmark_kind == "free_float_composite":
        components = tuple(getattr(strategy_cls, "benchmark_components", ()) or ())
        weight_field = str(getattr(strategy_cls, "benchmark_weight_field", "") or "").strip()
        weight_lag = int(getattr(strategy_cls, "benchmark_weight_lag", 0) or 0)
        if len(components) < 2 or not weight_field or weight_lag != 1:
            raise ValueError(
                f"{strategy_cls.strategy_code} 组合基准声明非法: "
                f"components={components}, weight_field={weight_field!r}, "
                f"weight_lag={weight_lag}"
            )
        close_columns: dict[str, Any] = {}
        close_panel: dict[str, Any] = {}
        for component in components:
            series, selected_col = _select_matrix_series(frame, str(component), benchmark_field)
            close_panel[str(component)] = series.reindex(nav_dates).ffill()
            close_columns[str(component)] = selected_col
        close_df = pd.DataFrame(close_panel, index=nav_dates)

        weight_frame = adapter.get_matrix(weight_field, start=start, end=end, warn_stale=False)
        if weight_frame is None or weight_frame.empty:
            raise ValueError(f"{weight_field} 在 {start} ~ {end} 内无基准权重数据")
        weight_panel: dict[str, Any] = {}
        for component in components:
            series, _ = _select_matrix_series(weight_frame, str(component), weight_field)
            weight_panel[str(component)] = series.reindex(nav_dates).ffill()
        raw_weights = pd.DataFrame(weight_panel, index=nav_dates).shift(weight_lag)
        weights = raw_weights.div(raw_weights.sum(axis=1), axis=0)
        component_returns = close_df.pct_change(fill_method=None)
        valid = (
            component_returns.notna().all(axis=1) & raw_weights.notna().all(axis=1) & raw_weights.gt(0.0).all(axis=1)
        )
        composite_return = (weights * component_returns).sum(axis=1).where(valid)
        composite_return.iloc[0] = 0.0
        missing_dates = composite_return.index[composite_return.isna()]
        if len(missing_dates):
            sample = ", ".join(date.strftime("%Y-%m-%d") for date in missing_dates[:5])
            raise ValueError(f"{strategy_cls.strategy_code} 组合基准缺少收盘价或 T-1 权重: {sample}")
        benchmark_nav = (1.0 + composite_return).cumprod()
        benchmark_columns = [str(close_columns[str(code)]) for code in components]
    else:
        raise ValueError(f"未知 benchmark_kind: {benchmark_kind}")

    benchmark_nav.index = nav.index
    result.nav.benchmark_nav = benchmark_nav.astype(float)
    return {
        "benchmark_kind": benchmark_kind,
        "benchmark_code": benchmark_code,
        "benchmark_name": benchmark_name or benchmark_code,
        "benchmark_field": benchmark_field,
        "benchmark_columns": benchmark_columns,
        "benchmark_weight_field": weight_field,
        "benchmark_weight_lag": weight_lag,
        "benchmark_start": start,
        "benchmark_end": end,
    }


def save_strategy_artifacts(result, strat_dir: Path) -> dict[str, Any]:
    """落 nav.csv / portfolio.parquet / trades.csv / positions.parquet / summary.json / benchmark_nav.csv / statistic_*."""
    import pandas as pd

    strat_dir.mkdir(parents=True, exist_ok=True)

    nav = result.nav.nav
    if len(nav):
        nav_df = pd.DataFrame(
            {
                "date": nav.index,
                "unit_net_value": nav.values,
                "daily_return": nav.pct_change().fillna(0.0).values,
                "drawdown": (nav / nav.cummax() - 1).values,
            }
        )
        nav_df.to_csv(strat_dir / "nav.csv", index=False)

    if len(result.portfolio):
        result.portfolio.to_parquet(strat_dir / "portfolio.parquet")
    if len(result.trades):
        result.trades.to_csv(strat_dir / "trades.csv", index=False)
    if len(result.positions):
        result.positions.to_parquet(strat_dir / "positions.parquet")

    def _safe(v):
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return None
        if hasattr(v, "isoformat"):
            return v.isoformat()
        return v

    safe_summary = {
        k: _safe(v)
        for k, v in result.summary.items()
        if isinstance(v, (str, int, float, bool, type(None))) or hasattr(v, "isoformat")
    }
    (strat_dir / "summary.json").write_text(json.dumps(safe_summary, indent=2, ensure_ascii=False), encoding="utf-8")

    if result.nav.benchmark_nav is not None and len(result.nav.benchmark_nav):
        bnav = result.nav.benchmark_nav
        pd.DataFrame({"date": bnav.index, "benchmark_nav": bnav.values}).to_csv(
            strat_dir / "benchmark_nav.csv", index=False
        )

    nav_summary = result.nav.summary()
    stat_all = {
        **nav_summary,
        "annualized_returns": safe_summary.get("annualized_returns"),
        "total_returns": safe_summary.get("total_returns"),
        "turnover": safe_summary.get("turnover"),
        "trades": len(result.trades),
        "portfolio_rows": len(result.portfolio),
    }
    if result.nav.benchmark_nav is not None and len(result.nav.benchmark_nav):
        bnav = pd.to_numeric(result.nav.benchmark_nav, errors="coerce").reindex(nav.index).ffill()
        rel_nav = _relative_nav(nav, bnav)
        bstats = _series_perf_stats(bnav, result.nav.annualizer)
        xstats = _series_perf_stats(rel_nav, result.nav.annualizer)
        stat_all.update(
            {
                "benchmark_cum_return": bstats["cum_return"],
                "benchmark_annualized_return": bstats["annualized_return"],
                "excess_cum_return": xstats["cum_return"],
                "excess_annualized_return": xstats["annualized_return"],
                "excess_max_drawdown": xstats["max_drawdown"],
            }
        )
    pd.DataFrame([stat_all]).to_csv(strat_dir / "statistic_all.csv", index=False)

    if len(nav) >= 2:
        yearly = nav.groupby(nav.index.year).agg(["first", "last"])
        yearly.columns = ["start_nav", "end_nav"]
        yearly["annual_return"] = yearly["end_nav"] / yearly["start_nav"] - 1
        rets = nav.pct_change().fillna(0.0)
        yearly["volatility"] = rets.groupby(rets.index.year).std() * (252**0.5)
        yearly["sharpe"] = yearly["annual_return"] / yearly["volatility"].replace(0, float("nan"))
        dd = nav / nav.cummax() - 1
        yearly["max_drawdown"] = dd.groupby(dd.index.year).min()
        if result.nav.benchmark_nav is not None and len(result.nav.benchmark_nav):
            bnav = pd.to_numeric(result.nav.benchmark_nav, errors="coerce").reindex(nav.index).ffill()
            b_yearly = bnav.groupby(bnav.index.year).agg(["first", "last"])
            b_yearly.columns = ["benchmark_start_nav", "benchmark_end_nav"]
            yearly["benchmark_annual_return"] = b_yearly["benchmark_end_nav"] / b_yearly["benchmark_start_nav"] - 1
            rel_nav = _relative_nav(nav, bnav)
            x_yearly = rel_nav.groupby(rel_nav.index.year).agg(["first", "last"])
            x_yearly.columns = ["excess_start_nav", "excess_end_nav"]
            yearly["excess_annual_return"] = x_yearly["excess_end_nav"] / x_yearly["excess_start_nav"] - 1
        yearly.to_csv(strat_dir / "statistic_by_year.csv")

    return stat_all


def render_charts(result, strat_dir: Path) -> None:
    from agent.skills.strategy.backtest.scripts.charts import render_charts as _render

    _render(result, strat_dir)


def write_single_report(strategy_code: str, stat_all: dict, sanity_report: dict, strat_dir: Path) -> None:
    from agent.skills.strategy.backtest.scripts.sanity_check import render_markdown_section

    def _fmt(v, default="—"):
        if v is None:
            return default
        if isinstance(v, float):
            return f"{v:.4f}"
        return str(v)

    lines = [
        f"# Backtest Report — {strategy_code}",
        "",
        f"- 生成时间: {datetime.now().isoformat(timespec='seconds')}",
        "",
        "## 核心指标",
        "",
        "| 指标 | 值 |",
        "|---|---|",
        f"| 累计收益 cum_return | {_fmt(stat_all.get('cum_return'))} |",
        f"| 年化收益 annualized_return | {_fmt(stat_all.get('annualized_return'))} |",
        f"| 年化波动 annualized_vol | {_fmt(stat_all.get('annualized_vol'))} |",
        f"| Sharpe (NavFrame) | {_fmt(stat_all.get('sharpe'))} |",
        f"| Calmar | {_fmt(stat_all.get('calmar'))} |",
        f"| 最大回撤 max_drawdown | {_fmt(stat_all.get('max_drawdown'))} |",
        f"| Turnover | {_fmt(stat_all.get('turnover'))} |",
        f"| 基准年化 benchmark_annualized_return | {_fmt(stat_all.get('benchmark_annualized_return'))} |",
        f"| 超额年化 excess_annualized_return | {_fmt(stat_all.get('excess_annualized_return'))} |",
        f"| 成交笔数 | {_fmt(stat_all.get('trades'))} |",
        f"| Portfolio 行数 | {_fmt(stat_all.get('portfolio_rows'))} |",
        "",
        "## 图表",
        "",
        "![Long NAV](charts/long_nav.png)",
        "",
        "![NAV](charts/nav.png)",
        "",
        "![Drawdown](charts/drawdown.png)",
        "",
        "![Annual Summary](charts/annual_table_actual.png)",
        "",
        "![Annual Heatmap](charts/annual_heatmap.png)",
        "",
        "![Portfolio Exposure](charts/portfolio_exposure.png)",
        "",
        "![Trade Activity](charts/trade_activity.png)",
        "",
    ]
    lines.append(render_markdown_section(sanity_report))
    (strat_dir / "BACKTEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def _save_factor_log(strategy_cls, round_dir: Path) -> None:
    """Write selected_factors CSV from strategy class _factor_log (if any)."""
    log = getattr(strategy_cls, "_factor_log", None)
    if not log:
        return
    import pandas as pd

    panel_dir = round_dir / "results" / "panel"
    panel_dir.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(log, columns=["month_end", "top_k", "top_k_sharpe"])
    out = panel_dir / f"selected_factors_{strategy_cls.strategy_code}.csv"
    df.to_csv(out, index=False)
    print(f"  factor log → {out} ({len(df)} rows)")


def _save_declared_research_frames(strategy_cls, strat_dir: Path) -> None:
    """保存策略 prepare() 显式声明的确定性研究表。"""
    import pandas as pd

    frames = getattr(strategy_cls, "_research_frames", None)
    if not frames:
        return
    if not isinstance(frames, dict):
        raise TypeError(f"{strategy_cls.strategy_code}._research_frames 必须是 dict")
    for name, frame in frames.items():
        if not isinstance(name, str) or not name or not isinstance(frame, pd.DataFrame):
            raise TypeError(f"{strategy_cls.strategy_code}._research_frames 含非法项: {name!r}")
        frame.to_parquet(strat_dir / f"{name}.parquet", index=False)


def _resolve_declared_run_windows(
    strategy_classes: list[type],
    spec_path: Path,
) -> dict[str, dict[str, Any]]:
    """调用策略模块的可选日期钩子，并校验每个 cell 的显式运行窗口。"""
    if not strategy_classes:
        return {}
    module = sys.modules.get(strategy_classes[0].__module__)
    hook = getattr(module, "resolve_strategy_backtest_windows", None) if module else None
    if not callable(hook):
        return {}
    declared = hook(strategy_classes=strategy_classes, spec_path=spec_path)
    if not isinstance(declared, dict):
        raise TypeError("resolve_strategy_backtest_windows 必须返回 dict")

    resolved: dict[str, dict[str, Any]] = {}
    for strategy_cls in strategy_classes:
        code = str(strategy_cls.strategy_code)
        raw = declared.get(code)
        if not isinstance(raw, dict):
            raise ValueError(f"动态回测窗口缺少策略: {code}")
        window = dict(raw)
        start_date = str(window.get("start_date") or getattr(strategy_cls, "backtest_start_date", "") or "")
        end_date = str(window.get("end_date") or getattr(strategy_cls, "backtest_end_date", "") or "")
        if not end_date:
            raise ValueError(f"动态回测窗口未解析 end_date: {code}")
        try:
            end_value = datetime.strptime(end_date, "%Y-%m-%d")
            start_value = datetime.strptime(start_date, "%Y-%m-%d") if start_date else None
        except ValueError as exc:
            raise ValueError(f"动态回测窗口日期格式非法: {code}={window}") from exc
        if start_value is not None and end_value < start_value:
            raise ValueError(f"动态回测窗口结束早于开始: {code}={window}")
        if start_date:
            window["start_date"] = start_date
        window["end_date"] = end_date
        strategy_cls._resolved_backtest_window = dict(window)
        resolved[code] = window
    return resolved


def run_single_strategy(
    strategy_cls,
    round_dir: Path,
    runner,
    spec_path: Path,
    run_window: dict[str, Any] | None = None,
) -> dict:
    from agent.skills.strategy.backtest.scripts.sanity_check import run_all_checks

    strat_dir = round_dir / "strategies" / strategy_cls.strategy_code
    strat_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    resolved_window = dict(run_window or {})
    engine = resolved_window.pop("engine", None)
    if resolved_window:
        strategy_cls._resolved_backtest_window = dict(resolved_window)
    start_date = resolved_window.get("start_date") or getattr(strategy_cls, "backtest_start_date", "") or ""
    end_date = resolved_window.get("end_date") or getattr(strategy_cls, "backtest_end_date", "") or ""
    run_kwargs = {}
    if engine and str(engine).lower() != "rqalpha":
        run_kwargs["engine"] = str(engine).lower()
    if start_date:
        run_kwargs["start_date"] = start_date
    if end_date:
        run_kwargs["end_date"] = end_date
    if getattr(strategy_cls, "benchmark_code", None) and getattr(strategy_cls, "benchmark_field", None):
        run_kwargs["benchmark"] = ""
    try:
        result = runner.run(strategy_cls, spec_md_path=spec_path, **run_kwargs)
        benchmark_meta = attach_declared_benchmark_nav(result, strategy_cls)
        stat_all = save_strategy_artifacts(result, strat_dir)
        _save_declared_research_frames(strategy_cls, strat_dir)
        render_charts(result, strat_dir)
        _save_factor_log(strategy_cls, round_dir)
        sanity_report = run_all_checks(result)
        write_single_report(strategy_cls.strategy_code, stat_all, sanity_report, strat_dir)
        return {
            "strategy_code": strategy_cls.strategy_code,
            "status": "PASS",
            "elapsed": time.time() - t0,
            "start_date": start_date or None,
            "end_date": end_date or None,
            "benchmark": benchmark_meta,
            "stat_all": stat_all,
            "has_suspect": sanity_report["has_suspect"],
            "has_warn": sanity_report["has_warn"],
            "suspect_breaches": sanity_report["suspect_breaches"],
            "warn_breaches": sanity_report["warn_breaches"],
            "error": None,
        }
    except Exception as e:
        return {
            "strategy_code": strategy_cls.strategy_code,
            "status": "FAIL",
            "elapsed": time.time() - t0,
            "start_date": start_date or None,
            "end_date": end_date or None,
            "benchmark": {},
            "stat_all": {},
            "has_suspect": False,
            "has_warn": False,
            "suspect_breaches": [],
            "warn_breaches": [],
            "error": f"{type(e).__name__}: {e}",
        }


def _run_strategy_by_code(
    strategy_py: str,
    code: str,
    round_dir: str,
    spec_path: str,
    run_window: dict[str, Any] | None,
) -> dict:
    """子进程 worker: 按 strategy_code 重新加载类后跑单策略.

    类工厂动态生成的 Strategy 类不可跨进程 pickle, 故传 code 在子进程内重载.
    """
    from quant_core.strategy import StrategyRunner
    from quant_core.strategy.registry import load_strategy_classes

    classes = {c.strategy_code: c for c in load_strategy_classes(Path(strategy_py))}
    return run_single_strategy(
        classes[code],
        Path(round_dir),
        StrategyRunner(),
        Path(spec_path),
        run_window,
    )


def _worker_star(payload: tuple) -> dict:
    try:
        return _run_strategy_by_code(*payload)
    except Exception as e:  # worker 兜底, 保证结果行不丢
        window = payload[4] if len(payload) > 4 and isinstance(payload[4], dict) else {}
        return {
            "strategy_code": payload[1],
            "status": "FAIL",
            "elapsed": 0.0,
            "start_date": window.get("start_date"),
            "end_date": window.get("end_date"),
            "benchmark": None,
            "stat_all": {},
            "has_suspect": False,
            "has_warn": False,
            "suspect_breaches": [],
            "warn_breaches": [],
            "error": f"{type(e).__name__}: {e}",
        }


def write_summary_csv(results: list[dict], round_dir: Path) -> None:
    import pandas as pd

    rows = []
    for r in results:
        s = r.get("stat_all") or {}
        rows.append(
            {
                "strategy_code": r["strategy_code"],
                "status": r["status"],
                "start_date": r.get("start_date"),
                "end_date": r.get("end_date"),
                "benchmark_code": (r.get("benchmark") or {}).get("benchmark_code"),
                "benchmark_field": (r.get("benchmark") or {}).get("benchmark_field"),
                "annualized_return": s.get("annualized_return"),
                "benchmark_annualized_return": s.get("benchmark_annualized_return"),
                "excess_annualized_return": s.get("excess_annualized_return"),
                "excess_max_drawdown": s.get("excess_max_drawdown"),
                "sharpe": s.get("sharpe"),
                "max_drawdown": s.get("max_drawdown"),
                "calmar": s.get("calmar"),
                "turnover": s.get("turnover"),
                "trades": s.get("trades"),
                "suspect": r["has_suspect"],
                "elapsed_sec": round(r["elapsed"], 2),
            }
        )
    (round_dir / "strategies").mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(round_dir / "strategies" / "_summary.csv", index=False)


def write_round_report(results: list[dict], round_dir: Path, spec_path: Path) -> None:
    any_suspect = any(r["has_suspect"] for r in results)
    any_fail = any(r["status"] == "FAIL" for r in results)
    lines = [
        f"# Backtest Report — round {round_dir.name}",
        "",
        f"- 生成时间: {datetime.now().isoformat(timespec='seconds')}",
        f"- SPEC: `{spec_path.name}`",
        f"- 总体: **{'❌ FAIL' if any_fail else ('⚠️ SUSPECT' if any_suspect else '✅ PASS')}**",
        "",
        "## §1 策略列表 (横向汇总)",
        "",
        "| strategy_code | status | benchmark | annual_return | benchmark_ann | excess_ann | sharpe | max_drawdown | calmar | turnover | trades | suspect |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        s = r.get("stat_all") or {}

        def _f(v):
            if v is None:
                return "—"
            if isinstance(v, float):
                return f"{v:.4f}"
            return str(v)

        sus = "⚠️ SUSPECT" if r["has_suspect"] else "—"
        benchmark = (r.get("benchmark") or {}).get("benchmark_code") or "—"
        lines.append(
            f"| {r['strategy_code']} | {r['status']} | {benchmark} | "
            f"{_f(s.get('annualized_return'))} | {_f(s.get('benchmark_annualized_return'))} | "
            f"{_f(s.get('excess_annualized_return'))} | {_f(s.get('sharpe'))} | "
            f"{_f(s.get('max_drawdown'))} | {_f(s.get('calmar'))} | "
            f"{_f(s.get('turnover'))} | {_f(s.get('trades'))} | {sus} |"
        )
    lines.extend(["", "## §2 各策略详细结果", ""])
    for r in results:
        link = f"strategies/{r['strategy_code']}/BACKTEST_REPORT.md"
        flag = "❌" if r["status"] == "FAIL" else ("⚠️" if r["has_suspect"] else "✅")
        err = f" — error: `{r['error']}`" if r["error"] else ""
        lines.append(f"### {flag} {r['strategy_code']}")
        lines.append("")
        lines.append(f"详见 [{link}]({link}){err}")
        lines.append("")
    lines.extend(
        [
            "## §3 下一步",
            "",
            (
                "- ❌ SUSPECT 触发 — 阻止进入最终经验收尾与提交, 路由排查 / 显式覆盖"
                if any_suspect
                else "- ✅ 无 SUSPECT — 可询问用户进入 `/auto-strategy:align` (有研报) 或 `/auto-strategy:experience`（研究主线终点；成熟需发布时显式调用 `/auto-aliyun:aliyun-submit`）"
            ),
        ]
    )
    (round_dir / "BACKTEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def update_round_metadata(round_dir: Path, results: list[dict]) -> None:
    meta_path = round_dir / "_metadata.json"
    meta: dict = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    phases = meta.get("phases", {})
    phases["backtest"] = "done" if all(r["status"] == "PASS" for r in results) else "failed"
    meta["phases"] = phases
    meta["strategy_codes"] = [r["strategy_code"] for r in results]
    meta["benchmarks"] = {r["strategy_code"]: r.get("benchmark") or {} for r in results}
    meta["backtest_suspect"] = any(r["has_suspect"] for r in results)
    meta["suspect_breaches"] = [b for r in results for b in r["suspect_breaches"]]
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="strategy.backtest 主入口")
    parser.add_argument("strategy_dir", help="strategy/{cat}/{name}")
    parser.add_argument("--round", dest="round_name", help="复用指定 r{N}, 默认用最新")
    parser.add_argument("--only", help="fnmatch 过滤 strategy_code (如 'FMT_H3_*')")
    parser.add_argument("--jobs", type=int, default=1, help="跨 Strategy 进程并行数 (默认 1 串行)")
    parser.add_argument("--engine", choices=["rqalpha", "lightbacktest"], default="rqalpha",
                        help="执行引擎: rqalpha (事件驱动逐单撮合, 默认) | lightbacktest (目标持仓向量化; 策略需提供 holding_plan)")
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help=("跳过 strategies/{code}/summary.json 已存在的类 (仅任务级断点续跑，不恢复账户状态或中继 NAV)"),
    )
    args = parser.parse_args()

    sdir = Path(args.strategy_dir)
    if not sdir.is_absolute():
        sdir = ROOT / sdir
    if not sdir.exists():
        print(f"目录不存在: {sdir}", file=sys.stderr)
        return 1
    spec_path = sdir / "SPEC.md"
    strategy_py = sdir / "exploration" / "strategy.py"
    if not spec_path.exists() or not strategy_py.exists():
        print(f"缺 SPEC.md 或 exploration/strategy.py: {sdir}", file=sys.stderr)
        return 1

    rounds_dir = sdir / "rounds"
    if args.round_name:
        round_dir = rounds_dir / args.round_name
    else:
        round_dir = get_current_round_dir(sdir)
        if round_dir is None:
            print("无 rounds/r*: 先跑 /auto-strategy:construct 建立 r1", file=sys.stderr)
            return 1
    if not round_dir.exists():
        print(f"round 目录不存在: {round_dir}", file=sys.stderr)
        return 1
    set_latest_round_dir(round_dir)

    from quant_core.strategy.registry import load_strategy_classes

    try:
        strategy_classes = load_strategy_classes(strategy_py)
    except Exception as e:
        print(f"策略加载失败: {e}", file=sys.stderr)
        return 2

    if args.only:
        patterns = [p.strip() for p in args.only.split(",") if p.strip()]
        strategy_classes = [c for c in strategy_classes if any(fnmatch.fnmatch(c.strategy_code, p) for p in patterns)]
        if not strategy_classes:
            print(f"--only '{args.only}' 未匹配任何 strategy_code", file=sys.stderr)
            return 2
    if args.skip_existing:
        before = len(strategy_classes)
        strategy_classes = [
            c for c in strategy_classes if not (round_dir / "strategies" / c.strategy_code / "summary.json").exists()
        ]
        print(f"--skip-existing: 跳过 {before - len(strategy_classes)} 个已完成类")
        if not strategy_classes:
            print("全部类已有产物, 无需补跑 (汇总请用磁盘重建)")
            return 0

    print(f"=== strategy.backtest — {round_dir.name} ===")
    print(
        f"strategies ({len(strategy_classes)}): "
        f"{[c.strategy_code for c in strategy_classes[:6]]}{'...' if len(strategy_classes) > 6 else ''}"
    )
    print()

    try:
        run_windows = _resolve_declared_run_windows(strategy_classes, spec_path)
    except Exception as exc:
        print(f"动态回测窗口解析失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    payloads = [
        (
            str(strategy_py),
            c.strategy_code,
            str(round_dir),
            str(spec_path),
            {**(run_windows.get(c.strategy_code) or {}), "engine": args.engine},
        )
        for c in strategy_classes
    ]
    t_start = time.time()
    results = []

    if args.jobs == 1:
        for i, payload in enumerate(payloads, 1):
            r = _worker_star(payload)
            avg = (time.time() - t_start) / i
            eta = (len(payloads) - i) * avg / 60
            print(
                f"[{i}/{len(payloads)}] {r['strategy_code']}  {r['status']}  "
                f"elapsed={r['elapsed']:.0f}s  suspect={r['has_suspect']}  "
                f"| ETA ~{eta:.1f} 分",
                flush=True,
            )
            if r["status"] == "FAIL":
                print(f"  error: {r['error']}", flush=True)
            results.append(r)
    else:
        import multiprocessing as mp

        ctx = mp.get_context("spawn")
        # maxtasksperchild=1: 一进程一回测, 跑完即销毁 — 防 rqalpha 进程级全局态
        # (Environment 单例 / instype_singledispatch 闭包 / lru_cache) 跨策略残留,
        # 消除批次顺序敏感 ~0.5% nav 漂移 (P13 计算环境独立性)
        with ctx.Pool(args.jobs, maxtasksperchild=1) as pool:
            for i, r in enumerate(pool.imap_unordered(_worker_star, payloads), 1):
                avg = (time.time() - t_start) / i
                eta = (len(payloads) - i) * avg / 60
                print(
                    f"[{i}/{len(payloads)}] {r['strategy_code']}  {r['status']}  "
                    f"elapsed={r['elapsed']:.0f}s  suspect={r['has_suspect']}  "
                    f"| ETA ~{eta:.1f} 分",
                    flush=True,
                )
                if r["status"] == "FAIL":
                    print(f"  error: {r['error']}", flush=True)
                results.append(r)
    order = {c.strategy_code: i for i, c in enumerate(strategy_classes)}
    results.sort(key=lambda r: order.get(r["strategy_code"], 1 << 30))

    write_summary_csv(results, round_dir)
    write_round_report(results, round_dir, spec_path)
    update_round_metadata(round_dir, results)

    module = sys.modules.get(strategy_classes[0].__module__) if strategy_classes else None
    round_hook = getattr(module, "build_round_artifacts", None) if module else None
    if callable(round_hook) and any(r["status"] == "PASS" for r in results):
        try:
            hook_result = round_hook(
                round_dir=round_dir,
                strategy_classes=strategy_classes,
                results=results,
            )
            print(f"round research artifacts: {hook_result}")
        except Exception as exc:
            print(f"round research artifacts FAIL: {type(exc).__name__}: {exc}")
            return 3

    print()
    try:
        rel = round_dir.relative_to(ROOT)
        print(f"strategies/_summary.csv: {rel}/strategies/_summary.csv")
        print(f"BACKTEST_REPORT.md     : {rel}/BACKTEST_REPORT.md")
    except ValueError:
        print(f"output: {round_dir}")

    if any(r["status"] == "FAIL" for r in results):
        print("\n❌ 部分策略 FAIL")
        return 3
    if any(r["has_suspect"] for r in results):
        print("\n⚠️ 业务嗅探 SUSPECT — 阻止 standard")
        return 4
    print("\n✅ All PASS, no SUSPECT")
    return 0


if __name__ == "__main__":
    sys.exit(main())

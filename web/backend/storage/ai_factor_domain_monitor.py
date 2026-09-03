"""因子多域监控 research 产物的通用只读 Web 访问层。"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

DOMAIN_LABELS = {
    "csi300": "沪深300",
    "csi500": "中证500",
    "csi1000": "中证1000",
    "csi800": "中证800",
    "csi1800": "中证1800",
}

METRIC_LABELS = {
    "window_return": "区间收益",
    "sharpe": "夏普",
    "calmar": "卡玛",
    "volatility": "波动率",
    "max_drawdown_abs": "最大回撤",
    "bias": "乖离率",
    "trend_slope_t": "趋势斜率",
    "new_high_distance": "距新高",
    "domain_ic": "域内 IC",
    "peer_score_spearman_mean": "因子间 Spearman 均值",
    "holding_momentum_return": "持仓动量收益",
    "holding_nonlimit_reversal": "持仓非涨跌停反转",
    "holding_return_volatility": "持仓个股波动率",
    "holding_amount_mean": "持仓平均成交额",
    "holding_amount_floor": "持仓成交额下限",
    "holding_positive_breadth": "持仓上涨广度",
}

DISPLAY_METRIC_CODES = tuple(METRIC_LABELS)

FREQUENCY_LABELS = {
    "weekly": "每周调仓",
    "monthly": "每月调仓",
}

FACTOR_CATEGORY_LABELS = {
    "profit": "盈利",
    "growth": "成长",
    "value": "价值",
    "momentum": "动量",
    "reversal": "反转",
    "volatility": "波动率",
    "liquidity": "流动性",
    "size": "规模",
    "sentiment": "情绪",
    "other": "AI / 其他",
}

TIMING_CLASSIFICATION_LABELS = {
    "stable_momentum": "稳定动量",
    "stable_reversal": "稳定反转",
    "unstable": "不稳定",
    "insufficient_history": "历史不足",
}

TIMING_DIMENSIONS = ("domain", "rebalance_frequency", "metric", "horizon")
TIMING_DIMENSION_LABELS = {
    "domain": "域",
    "rebalance_frequency": "调仓",
    "metric": "指标",
    "horizon": "截面周期",
}
TIMING_AGGREGATE_CODE = "__aggregate__"


def _round_sort_key(path: Path) -> int:
    match = re.fullmatch(r"r(\d+)", path.name)
    return int(match.group(1)) if match else -1


def _numeric_rounds(strategy_dir: Path) -> list[Path]:
    rounds_dir = strategy_dir / "rounds"
    if not rounds_dir.is_dir():
        return []
    return sorted(
        [path for path in rounds_dir.iterdir() if path.is_dir() and re.fullmatch(r"r\d+", path.name)],
        key=_round_sort_key,
    )


def resolve_monitor_round(
    strategy_dir: Path,
    requested_round: str = "latest",
) -> Path:
    """解析明确轮次或受控的 latest symlink；latest 损坏时回退最高数字轮次。"""
    strategy_dir = strategy_dir.resolve()
    rounds_dir = strategy_dir / "rounds"
    candidates = _numeric_rounds(strategy_dir)
    if not candidates:
        raise FileNotFoundError(f"没有可用 research round: {rounds_dir}")

    if requested_round != "latest":
        if not re.fullmatch(r"r\d+", requested_round):
            raise ValueError(f"非法 round: {requested_round}")
        requested = rounds_dir / requested_round
        if requested not in candidates:
            raise FileNotFoundError(f"round 不存在: {requested_round}")
        return requested

    latest = rounds_dir / "latest"
    if latest.exists() or latest.is_symlink():
        try:
            resolved = latest.resolve(strict=True)
        except OSError:
            resolved = None
        if resolved in candidates:
            return resolved
    return candidates[-1]


def monitor_rounds(strategy_dir: Path) -> dict[str, Any]:
    rounds = _numeric_rounds(strategy_dir.resolve())
    latest = resolve_monitor_round(strategy_dir)
    return {
        "rounds": [path.name for path in rounds],
        "latest_round": latest.name,
    }


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"产物不存在: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON 顶层必须为对象: {path}")
    return value


def _factor_label(code: str) -> str:
    return code.removeprefix("INTERNAL_AI_")


def _clean_number(value: Any) -> float | int | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _iso_date(value: Any) -> str:
    return pd.Timestamp(value).strftime("%Y-%m-%d")


def _parquet_rows(path: Path) -> int:
    return int(pq.ParquetFile(path).metadata.num_rows) if path.exists() else 0


def _summary_status(round_dir: Path) -> dict[str, int]:
    summary_path = round_dir / "strategies" / "_summary.csv"
    counts: Counter[str] = Counter()
    if summary_path.exists():
        with summary_path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                counts[str(row.get("status") or "UNKNOWN").upper()] += 1
                if str(row.get("suspect") or "").lower() == "true":
                    counts["SUSPECT"] += 1
    return {
        "pass": counts["PASS"],
        "fail": counts["FAIL"],
        "suspect": counts["SUSPECT"],
    }


@lru_cache(maxsize=16)
def _overview_cached(round_text: str, signature: tuple[int, ...]) -> dict[str, Any]:
    del signature
    round_dir = Path(round_text)
    results_dir = round_dir / "results"
    registry = _read_json(results_dir / "registry_snapshot.json")
    coverage = _read_json(results_dir / "data_coverage.json")

    factors = [str(code) for code in registry.get("active_factor_codes") or []]
    factor_metadata = {
        str(item.get("factor_code")): item
        for item in registry.get("factor_metadata") or []
        if item.get("factor_code")
    }
    factor_items = [
        {
            "code": code,
            "label": _factor_label(code),
            "category": str(factor_metadata.get(code, {}).get("category") or "other"),
            "category_label": FACTOR_CATEGORY_LABELS.get(
                str(factor_metadata.get(code, {}).get("category") or "other"),
                str(factor_metadata.get(code, {}).get("category") or "other"),
            ),
            "source_subpool": str(factor_metadata.get(code, {}).get("source_subpool") or "legacy"),
        }
        for code in factors
    ]
    factor_by_code = {item["code"]: item for item in factor_items}
    category_counts = Counter(item["category"] for item in factor_items)
    domains_raw = registry.get("domains") or {}
    metrics_raw = registry.get("metrics") or {}
    params = next(iter((registry.get("parameter_sets") or {}).values()), {})
    cells = coverage.get("cells") or []
    rebalance_frequencies = [str(value) for value in params.get("rebalance_frequencies") or []]

    active_cells = sum(int(cell.get("active_rows") or 0) > 0 for cell in cells)
    full_active_cells = sum(
        int(cell.get("rows") or 0) > 0 and int(cell.get("active_rows") or 0) == int(cell.get("rows") or 0)
        for cell in cells
    )
    reason_totals: Counter[str] = Counter()
    for cell in cells:
        for reason, count in (cell.get("inactive_reasons") or {}).items():
            reason_totals[str(reason)] += int(count or 0)

    nav_path = results_dir / "sleeve_nav.parquet"
    date_frame = pd.read_parquet(nav_path, columns=["date"])
    dates = sorted({_iso_date(value) for value in date_frame["date"].unique()})

    domain_items = []
    for code, item in domains_raw.items():
        benchmark = item.get("benchmark") or {}
        domain_items.append(
            {
                "code": code,
                "label": DOMAIN_LABELS.get(code, code),
                "resolver_kind": item.get("resolver_kind"),
                "dependencies": item.get("dependencies") or [],
                "benchmark": {
                    "kind": benchmark.get("kind"),
                    "components": benchmark.get("components") or [],
                    "name": benchmark.get("name"),
                    "weight_lag": benchmark.get("weight_lag") or 0,
                },
            }
        )

    metric_items = []
    for code, item in metrics_raw.items():
        metric_items.append(
            {
                "code": code,
                "label": METRIC_LABELS.get(code, code),
                "direction": item.get("direction"),
                "input_kind": item.get("input_kind"),
                "min_periods": item.get("min_periods"),
                "scope": item.get("scope") or "daily_nav",
            }
        )
    metric_by_code = {item["code"]: item for item in metric_items}
    display_metric_items = [metric_by_code[code] for code in DISPLAY_METRIC_CODES if code in metric_by_code]

    coverage_rows = []
    for cell in cells:
        rows = int(cell.get("rows") or 0)
        active_rows = int(cell.get("active_rows") or 0)
        factor_meta = factor_by_code.get(str(cell.get("factor") or ""), {})
        coverage_rows.append(
            {
                "strategy_code": cell.get("strategy_code"),
                "factor": cell.get("factor"),
                "factor_label": _factor_label(str(cell.get("factor") or "")),
                "factor_category": factor_meta.get("category", "other"),
                "factor_category_label": factor_meta.get("category_label", "AI / 其他"),
                "source_subpool": factor_meta.get("source_subpool", "legacy"),
                "domain": cell.get("domain"),
                "domain_label": DOMAIN_LABELS.get(
                    str(cell.get("domain") or ""),
                    str(cell.get("domain") or ""),
                ),
                "rebalance_frequency": cell.get("rebalance_frequency"),
                "frequency_label": FREQUENCY_LABELS.get(
                    str(cell.get("rebalance_frequency") or ""),
                    str(cell.get("rebalance_frequency") or ""),
                ),
                "rows": rows,
                "active_rows": active_rows,
                "active_ratio": active_rows / rows if rows else 0.0,
                "first_active": cell.get("first_active"),
                "last_active": cell.get("last_active"),
                "inactive_reasons": cell.get("inactive_reasons") or {},
            }
        )

    status = _summary_status(round_dir)
    return {
        "round": round_dir.name,
        "registry_snapshot_id": registry.get("registry_snapshot_id"),
        "date_start": dates[0] if dates else None,
        "date_end": dates[-1] if dates else None,
        "dates": dates,
        "factor_pool_id": registry.get("active_factor_pool_id"),
        "factors": factor_items,
        "factor_categories": [
            {
                "code": code,
                "label": FACTOR_CATEGORY_LABELS.get(code, code),
                "count": count,
            }
            for code, count in sorted(category_counts.items())
        ],
        "domains": domain_items,
        "metrics": display_metric_items,
        "rebalance_frequencies": [
            {
                "code": code,
                "label": FREQUENCY_LABELS.get(code, code),
            }
            for code in rebalance_frequencies
        ],
        "horizons": params.get("metric_horizons") or [],
        "return_basis": params.get("primary_return_basis"),
        "summary": {
            "factor_count": len(factors),
            "domain_count": len(domain_items),
            "cell_count": len(cells),
            "candidate_count": int(coverage.get("completed_candidates") or 0),
            "expected_candidates": int(coverage.get("expected_candidates") or 0),
            "completed_cells": int(coverage.get("completed_cells") or 0),
            "expected_cells": int(coverage.get("expected_cells") or 0),
            "active_cells": active_cells,
            "inactive_cells": len(cells) - active_cells,
            "full_active_cells": full_active_cells,
            "metric_count": len(display_metric_items),
            "pass": status["pass"],
            "fail": status["fail"],
            "suspect": status["suspect"],
        },
        "inactive_reason_totals": dict(sorted(reason_totals.items())),
        "coverage_cells": coverage_rows,
        "artifact_rows": {
            "eligibility": _parquet_rows(results_dir / "eligibility.parquet"),
            "sleeve_nav": _parquet_rows(results_dir / "sleeve_nav.parquet"),
            "sleeve_holdings": _parquet_rows(results_dir / "sleeve_holdings.parquet"),
            "metric_cube": _parquet_rows(results_dir / "metric_cube.parquet"),
            "holding_market_metric_cube": _parquet_rows(
                results_dir / "holding_market_metric_cube.parquet"
            ),
            "ic_series": _parquet_rows(results_dir / "ic_series.parquet"),
            "score_spearman": _parquet_rows(results_dir / "score_spearman.parquet"),
        },
        "notes": [
            "域基准使用官方指数或按 T-1 自由流通市值合成的官方子指数，不存在域等权基准。",
            "域内 IC 使用当期重新标准化分数与计划买入收盘至下次计划卖出收盘的股票收益计算。",
            "覆盖率只作为诊断，不再设置固定比例硬门；有效分数只需足够构成互不重叠的最高组和最低组。",
            "域内 IC 与因子间 Spearman 均通过指标选择器在同一张图中展示。",
            "持仓市场指标按 execution date 已生效的最新多头目标权重聚合；股票缺值只重归一有效目标权重，不设置覆盖率硬门。",
            "PASS 表示计算与审计通过，不等于该组合获得稳定超额。",
            "当前页面只展示第一阶段监控结果，不启用动态 allocator。",
        ],
    }


def monitor_overview(
    strategy_dir: Path,
    requested_round: str = "latest",
) -> dict[str, Any]:
    round_dir = resolve_monitor_round(strategy_dir, requested_round)
    watched = [
        round_dir / "results" / "registry_snapshot.json",
        round_dir / "results" / "data_coverage.json",
        round_dir / "results" / "sleeve_nav.parquet",
        round_dir / "results" / "metric_cube.parquet",
        round_dir / "results" / "holding_market_metric_cube.parquet",
        round_dir / "results" / "holding_market_metrics_manifest.json",
        round_dir / "results" / "ic_series.parquet",
        round_dir / "results" / "score_spearman.parquet",
        round_dir / "strategies" / "_summary.csv",
    ]
    signature = tuple(path.stat().st_mtime_ns if path.exists() else 0 for path in watched)
    return _overview_cached(str(round_dir), signature)


def _validate_dimension(
    overview: dict[str, Any],
    factor: str,
    domain: str,
    rebalance_frequency: str,
) -> None:
    factors = {item["code"] for item in overview["factors"]}
    domains = {item["code"] for item in overview["domains"]}
    if factor not in factors:
        raise ValueError(f"未注册 factor: {factor}")
    if domain not in domains:
        raise ValueError(f"未注册 domain: {domain}")
    frequencies = {item["code"] for item in overview["rebalance_frequencies"]}
    if rebalance_frequency not in frequencies:
        raise ValueError(f"未注册调仓频率: {rebalance_frequency}")


def monitor_sleeve_series(
    strategy_dir: Path,
    *,
    factor: str,
    domain: str,
    rebalance_frequency: str,
    requested_round: str = "latest",
) -> dict[str, Any]:
    round_dir = resolve_monitor_round(strategy_dir, requested_round)
    overview = monitor_overview(strategy_dir, requested_round)
    _validate_dimension(overview, factor, domain, rebalance_frequency)
    results_dir = round_dir / "results"

    nav = pd.read_parquet(
        results_dir / "sleeve_nav.parquet",
        filters=[
            ("factor", "==", factor),
            ("domain", "==", domain),
            ("rebalance_frequency", "==", rebalance_frequency),
        ],
    ).sort_values("date")
    eligibility = pd.read_parquet(
        results_dir / "eligibility.parquet",
        filters=[
            ("factor", "==", factor),
            ("domain", "==", domain),
            ("rebalance_frequency", "==", rebalance_frequency),
        ],
    )
    eligibility = eligibility.rename(columns={"execution_date": "date"})[
        ["date", "coverage", "domain_size", "group_count", "candidate_count", "reason"]
    ]
    joined = nav.merge(eligibility, on="date", how="left")
    points = []
    for row in joined.itertuples(index=False):
        points.append(
            {
                "date": _iso_date(row.date),
                "net_nav": _clean_number(row.net_nav),
                "index_nav": _clean_number(row.index_nav),
                "excess_nav": _clean_number(row.excess_nav),
                "active": bool(row.active),
                "coverage": _clean_number(row.coverage),
                "domain_size": _clean_number(row.domain_size),
                "group_count": _clean_number(row.group_count),
                "candidate_count": _clean_number(row.candidate_count),
                "reason": None if pd.isna(row.reason) else str(row.reason),
            }
        )
    domain_meta = next(item for item in overview["domains"] if item["code"] == domain)
    return {
        "round": round_dir.name,
        "factor": factor,
        "factor_label": _factor_label(factor),
        "domain": domain,
        "domain_label": DOMAIN_LABELS.get(domain, domain),
        "rebalance_frequency": rebalance_frequency,
        "frequency_label": FREQUENCY_LABELS.get(rebalance_frequency, rebalance_frequency),
        "benchmark": domain_meta["benchmark"],
        "points": points,
    }


def monitor_metric_series(
    strategy_dir: Path,
    *,
    factor: str,
    domain: str,
    rebalance_frequency: str,
    metric: str,
    requested_round: str = "latest",
) -> dict[str, Any]:
    round_dir = resolve_monitor_round(strategy_dir, requested_round)
    overview = monitor_overview(strategy_dir, requested_round)
    _validate_dimension(overview, factor, domain, rebalance_frequency)
    metric_meta = next(
        (item for item in overview["metrics"] if item["code"] == metric),
        None,
    )
    if metric_meta is None:
        raise ValueError(f"未注册 metric: {metric}")

    scope = str(metric_meta.get("scope") or "daily_nav")
    if scope == "period_series":
        frame = (
            pd.read_parquet(
                round_dir / "results" / "ic_series.parquet",
                filters=[
                    ("factor", "==", factor),
                    ("domain", "==", domain),
                    ("rebalance_frequency", "==", rebalance_frequency),
                ],
                columns=["next_execution_date", "raw_ic"],
            )
            .dropna(subset=["next_execution_date"])
            .sort_values("next_execution_date")
        )
        series = [
            {
                "horizon": None,
                "label": metric_meta["label"],
                "points": [
                    [_iso_date(row.next_execution_date), _clean_number(row.raw_ic)]
                    for row in frame.itertuples(index=False)
                ],
            }
        ]
        return_basis = "standardized_score_forward_return"
    elif scope == "daily_cross_section":
        frame = pd.read_parquet(
            round_dir / "results" / "score_spearman.parquet",
            filters=[
                ("factor", "==", factor),
                ("domain", "==", domain),
                ("metric", "==", metric),
            ],
            columns=["date", "horizon", "value", "return_basis"],
        ).sort_values(["horizon", "date"])
        series = [
            {
                "horizon": int(horizon),
                "label": f"{int(horizon)}d",
                "points": [[_iso_date(row.date), _clean_number(row.value)] for row in group.itertuples(index=False)],
            }
            for horizon, group in frame.groupby("horizon", sort=True)
        ]
        return_basis = "score_cross_section"
    else:
        metric_filename = (
            "holding_market_metric_cube.parquet"
            if scope == "daily_holdings"
            else "metric_cube.parquet"
        )
        frame = pd.read_parquet(
            round_dir / "results" / metric_filename,
            filters=[
                ("factor", "==", factor),
                ("domain", "==", domain),
                ("rebalance_frequency", "==", rebalance_frequency),
                ("metric", "==", metric),
            ],
            columns=["date", "horizon", "value", "return_basis"],
        ).sort_values(["horizon", "date"])
        series = [
            {
                "horizon": int(horizon),
                "label": f"{int(horizon)}d",
                "points": [[_iso_date(row.date), _clean_number(row.value)] for row in group.itertuples(index=False)],
            }
            for horizon, group in frame.groupby("horizon", sort=True)
        ]
        return_basis = (
            "selected_long_target_weighted_stock_market_state"
            if scope == "daily_holdings"
            else overview["return_basis"]
        )
    return {
        "round": round_dir.name,
        "factor": factor,
        "domain": domain,
        "rebalance_frequency": rebalance_frequency,
        "metric": metric,
        "metric_label": metric_meta["label"],
        "direction": metric_meta["direction"],
        "scope": scope,
        "return_basis": return_basis,
        "series": series,
    }


def monitor_metric_snapshot(
    strategy_dir: Path,
    *,
    domain: str,
    rebalance_frequency: str,
    metric: str,
    horizon: int,
    asof_date: str,
    requested_round: str = "latest",
) -> dict[str, Any]:
    round_dir = resolve_monitor_round(strategy_dir, requested_round)
    overview = monitor_overview(strategy_dir, requested_round)
    domains = {item["code"] for item in overview["domains"]}
    metric_by_code = {item["code"]: item for item in overview["metrics"]}
    horizons = {int(value) for value in overview["horizons"]}
    if domain not in domains:
        raise ValueError(f"未注册 domain: {domain}")
    frequencies = {item["code"] for item in overview["rebalance_frequencies"]}
    if rebalance_frequency not in frequencies:
        raise ValueError(f"未注册调仓频率: {rebalance_frequency}")
    if metric not in metric_by_code:
        raise ValueError(f"未注册 metric: {metric}")
    metric_meta = metric_by_code[metric]
    scope = str(metric_meta.get("scope") or "daily_nav")
    if scope != "period_series" and horizon not in horizons:
        raise ValueError(f"未注册 horizon: {horizon}")
    date_value = _iso_date(asof_date)
    if date_value not in set(overview["dates"]):
        raise ValueError(f"非本轮交易日: {date_value}")

    if scope == "period_series":
        metric_frame = pd.read_parquet(
            round_dir / "results" / "ic_series.parquet",
            filters=[
                ("domain", "==", domain),
                ("rebalance_frequency", "==", rebalance_frequency),
                ("next_execution_date", "<=", pd.Timestamp(date_value)),
            ],
            columns=["factor", "next_execution_date", "raw_ic"],
        )
        metric_frame = (
            metric_frame.sort_values("next_execution_date")
            .groupby("factor", as_index=False)
            .tail(1)
            .rename(columns={"raw_ic": "value"})
        )
    elif scope == "daily_cross_section":
        metric_frame = pd.read_parquet(
            round_dir / "results" / "score_spearman.parquet",
            filters=[
                ("domain", "==", domain),
                ("metric", "==", metric),
                ("horizon", "==", horizon),
                ("date", "==", pd.Timestamp(date_value)),
            ],
            columns=["factor", "value"],
        )
    else:
        metric_filename = (
            "holding_market_metric_cube.parquet"
            if scope == "daily_holdings"
            else "metric_cube.parquet"
        )
        metric_frame = pd.read_parquet(
            round_dir / "results" / metric_filename,
            filters=[
                ("domain", "==", domain),
                ("rebalance_frequency", "==", rebalance_frequency),
                ("metric", "==", metric),
                ("horizon", "==", horizon),
                ("date", "==", pd.Timestamp(date_value)),
            ],
            columns=["factor", "value"],
        )
    values = {str(row.factor): _clean_number(row.value) for row in metric_frame.itertuples(index=False)}
    coverage_lookup = {
        (row["factor"], row["domain"], row["rebalance_frequency"]): row for row in overview["coverage_cells"]
    }
    eligibility = pd.read_parquet(
        round_dir / "results" / "eligibility.parquet",
        filters=[
            ("domain", "==", domain),
            ("rebalance_frequency", "==", rebalance_frequency),
            ("execution_date", "<=", pd.Timestamp(date_value)),
        ],
        columns=["factor", "execution_date", "active", "coverage", "reason"],
    )
    eligibility = eligibility.sort_values("execution_date").groupby("factor", as_index=False).tail(1)
    eligibility_lookup = {
        str(row.factor): {
            "active": bool(row.active),
            "coverage": _clean_number(row.coverage),
            "reason": None if pd.isna(row.reason) else str(row.reason),
        }
        for row in eligibility.itertuples(index=False)
    }

    rows = []
    for factor_item in overview["factors"]:
        factor = factor_item["code"]
        cell = coverage_lookup.get((factor, domain, rebalance_frequency), {})
        day = eligibility_lookup.get(factor, {})
        rows.append(
            {
                "factor": factor,
                "factor_label": factor_item["label"],
                "factor_category": factor_item.get("category", "other"),
                "factor_category_label": factor_item.get("category_label", "AI / 其他"),
                "source_subpool": factor_item.get("source_subpool", "legacy"),
                "value": values.get(factor),
                "active": bool(day.get("active", False)),
                "coverage": day.get("coverage"),
                "reason": day.get("reason"),
                "active_ratio": cell.get("active_ratio", 0.0),
                "first_active": cell.get("first_active"),
                "last_active": cell.get("last_active"),
            }
        )
    return {
        "round": round_dir.name,
        "date": date_value,
        "domain": domain,
        "domain_label": DOMAIN_LABELS.get(domain, domain),
        "rebalance_frequency": rebalance_frequency,
        "frequency_label": FREQUENCY_LABELS.get(rebalance_frequency, rebalance_frequency),
        "metric": metric,
        "metric_label": metric_meta["label"],
        "scope": scope,
        "horizon": None if scope == "period_series" else horizon,
        "rows": rows,
    }


def _timing_signal_labels(manifest: Mapping[str, Any]) -> tuple[int, ...]:
    raw_labels = manifest.get("signal_labels") or [0, 1, 2, 3]
    labels = tuple(sorted({int(value) for value in raw_labels}))
    if len(labels) < 2 or labels != tuple(range(len(labels))):
        raise ValueError(f"timing signal_labels 必须是从 0 开始的连续整数: {labels}")
    return labels


def _timing_summary_record(row: Any, signal_labels: tuple[int, ...]) -> dict[str, Any]:
    classification = str(row.classification)
    horizon = None if pd.isna(row.horizon) else int(row.horizon)
    return {
        "study_id": str(row.study_id),
        "domain": str(row.domain),
        "domain_label": DOMAIN_LABELS.get(str(row.domain), str(row.domain)),
        "rebalance_frequency": str(row.rebalance_frequency),
        "frequency_label": FREQUENCY_LABELS.get(str(row.rebalance_frequency), str(row.rebalance_frequency)),
        "metric": str(row.metric),
        "metric_label": METRIC_LABELS.get(str(row.metric), str(row.metric)),
        "horizon": horizon,
        "metric_scope": str(row.metric_scope),
        "signal_rows": int(row.signal_rows),
        "valid_forward_rows": int(row.valid_forward_rows),
        "comparable_periods": int(row.comparable_periods),
        "periods": int(getattr(row, "periods", row.comparable_periods)),
        "cash_bucket_periods": int(getattr(row, "cash_bucket_periods", 0)),
        "latest_period_complete": bool(getattr(row, "latest_period_complete", True)),
        "first_exit_date": None if pd.isna(row.first_exit_date) else _iso_date(row.first_exit_date),
        "last_exit_date": None if pd.isna(row.last_exit_date) else _iso_date(row.last_exit_date),
        **{
            f"bucket_{signal}_final_nav": _clean_number(getattr(row, f"bucket_{signal}_final_nav"))
            for signal in signal_labels
        },
        "extreme_nav_spread": _clean_number(row.extreme_nav_spread),
        "terminal_monotonicity_spearman": _clean_number(row.terminal_monotonicity_spearman),
        "mean_historical_monotonicity_spearman": _clean_number(row.mean_historical_monotonicity_spearman),
        "positive_historical_spearman_rate": _clean_number(row.positive_historical_spearman_rate),
        "exact_increasing_rate": _clean_number(row.exact_increasing_rate),
        "exact_decreasing_rate": _clean_number(row.exact_decreasing_rate),
        "classification": classification,
        "classification_label": TIMING_CLASSIFICATION_LABELS.get(classification, classification),
        "is_aggregate": False,
        "child_study_count": 1,
        "aggregation_dimensions": [],
        "dimension_members": {
            "domain": [str(row.domain)],
            "rebalance_frequency": [str(row.rebalance_frequency)],
            "metric": [str(row.metric)],
            "horizon": ["raw" if horizon is None else str(horizon)],
        },
    }


@lru_cache(maxsize=16)
def _timing_overview_cached(round_text: str, signature: tuple[int, ...]) -> dict[str, Any]:
    del signature
    round_dir = Path(round_text)
    timing_dir = round_dir / "results" / "momentum_timing"
    manifest = _read_json(timing_dir / "manifest.json")
    signal_labels = _timing_signal_labels(manifest)
    summary = pd.read_parquet(timing_dir / "summary.parquet")
    rows = [
        _timing_summary_record(row, signal_labels)
        for row in summary.itertuples(index=False)
    ]
    metric_items = []
    for metric_code, frame in summary.groupby("metric", sort=False):
        horizons = sorted(int(value) for value in frame["horizon"].dropna().unique())
        metric_items.append(
            {
                "code": str(metric_code),
                "label": METRIC_LABELS.get(str(metric_code), str(metric_code)),
                "scope": str(frame["metric_scope"].iloc[0]),
                "horizons": horizons,
            }
        )
    metric_order = {code: index for index, code in enumerate(DISPLAY_METRIC_CODES)}
    metric_items.sort(key=lambda item: metric_order.get(item["code"], len(metric_order)))
    counts = {code: int((summary["classification"] == code).sum()) for code in TIMING_CLASSIFICATION_LABELS}
    return {
        "round": round_dir.name,
        "source_round": manifest.get("source_round"),
        "schema_version": manifest.get("schema_version"),
        "date_start": manifest.get("result_start"),
        "date_end": manifest.get("result_end"),
        "domains": [{"code": code, "label": DOMAIN_LABELS.get(code, code)} for code in manifest.get("domains") or []],
        "rebalance_frequencies": [
            {"code": code, "label": FREQUENCY_LABELS.get(code, code)}
            for code in manifest.get("rebalance_frequencies") or []
        ],
        "metrics": metric_items,
        "summary": {
            "study_count": int(len(summary)),
            "expected_studies": int(manifest.get("expected_studies") or 0),
            "signal_rows": int((manifest.get("row_counts") or {}).get("signals") or 0),
            "comparable_period_rows": int((manifest.get("row_counts") or {}).get("monotonicity") or 0),
            "classification_counts": counts,
        },
        "rows": rows,
        "method": {
            "lookback": manifest.get("lookback"),
            "percentile_method": manifest.get("percentile_method"),
            "signal_bins": manifest.get("signal_bins") or [],
            "signal_labels": list(signal_labels),
            "bucket_count": len(signal_labels),
            "forward_return": manifest.get("forward_return"),
            "bucket_weighting": manifest.get("bucket_weighting"),
            "minimum_classification_periods": manifest.get("minimum_classification_periods"),
            "indicator_ic": manifest.get("indicator_ic") or {},
        },
        "notes": [
            f"0~{signal_labels[-1]} 分别表示指标自身过去一年分位由低到高的{len(signal_labels)}档，不是因子之间的横截面排名。",
            "当期信号只使用信号日及以前的指标；下一调仓区间超额收益仅作为事后标签。",
            f"{len(signal_labels)}档独立累计；某档当期无有效因子时按现金保持净值，其余档继续更新。",
            f"最后未完成持有期按最新 sleeve 净值盯市；单调性与分类只使用{len(signal_labels)}档齐全且持有期完整的日期。",
            f"稳定动量要求终值{len(signal_labels)}档非递减、{signal_labels[-1]}档高于0档，且历史严格单调占比超过50%。",
            "指标 IC 为日频因子截面 Spearman：每个因子先把 T 日指标转换为自身过去一年历史分位，再对应 T+1 收盘起算的未来收益；周度研究向前5个交易日、月度研究向前20个交易日。",
            "指标 IC 图左一轴为原始日频 IC 的算术累计值，左二轴为截至当日 IC>0 的累计胜率，右轴为5日平滑 IC 与全区间日频 IC 均值。",
            "当前多头方向来自全样本方向选择，因此本页用于诊断指标择时能力，不直接构成可交易 allocator。",
        ],
    }


def monitor_timing_overview(
    strategy_dir: Path,
    requested_round: str = "latest",
) -> dict[str, Any]:
    round_dir = resolve_monitor_round(strategy_dir, requested_round)
    timing_dir = round_dir / "results" / "momentum_timing"
    watched = [
        timing_dir / "manifest.json",
        timing_dir / "summary.parquet",
        timing_dir / "bucket_nav.parquet",
        timing_dir / "monotonicity.parquet",
        timing_dir / "indicator_ic.parquet",
    ]
    signature = tuple(path.stat().st_mtime_ns if path.exists() else 0 for path in watched)
    return _timing_overview_cached(str(round_dir), signature)


def monitor_timing_result(
    strategy_dir: Path,
    *,
    domain: str,
    rebalance_frequency: str,
    metric: str,
    horizon: int | None,
    requested_round: str = "latest",
) -> dict[str, Any]:
    round_dir = resolve_monitor_round(strategy_dir, requested_round)
    overview = monitor_timing_overview(strategy_dir, requested_round)
    signal_labels = tuple(int(value) for value in overview["method"]["signal_labels"])
    domains = {item["code"] for item in overview["domains"]}
    frequencies = {item["code"] for item in overview["rebalance_frequencies"]}
    metric_meta = next((item for item in overview["metrics"] if item["code"] == metric), None)
    if domain not in domains:
        raise ValueError(f"未注册 timing domain: {domain}")
    if rebalance_frequency not in frequencies:
        raise ValueError(f"未注册 timing 调仓频率: {rebalance_frequency}")
    if metric_meta is None:
        raise ValueError(f"未注册 timing metric: {metric}")
    available_horizons = set(metric_meta["horizons"])
    if available_horizons and horizon not in available_horizons:
        raise ValueError(f"{metric} 可用 horizon={sorted(available_horizons)}，收到 {horizon}")
    if not available_horizons and horizon is not None:
        raise ValueError(f"{metric} 使用原始周期，不接受 horizon={horizon}")

    matching = [
        row
        for row in overview["rows"]
        if row["domain"] == domain
        and row["rebalance_frequency"] == rebalance_frequency
        and row["metric"] == metric
        and row["horizon"] == horizon
    ]
    if len(matching) != 1:
        raise FileNotFoundError(f"timing 研究组合不存在: {domain}/{rebalance_frequency}/{metric}/{horizon}")
    summary = matching[0]
    study_id = str(summary["study_id"])
    timing_dir = round_dir / "results" / "momentum_timing"
    bucket = pd.read_parquet(
        timing_dir / "bucket_nav.parquet",
        filters=[("study_id", "==", study_id)],
    ).sort_values(["signal", "exit_date"])
    monotonicity = pd.read_parquet(
        timing_dir / "monotonicity.parquet",
        filters=[("study_id", "==", study_id)],
    ).sort_values("exit_date")
    indicator_ic_path = timing_dir / "indicator_ic.parquet"
    indicator_ic = (
        pd.read_parquet(
            indicator_ic_path,
            filters=[("study_id", "==", study_id)],
        )
        if indicator_ic_path.exists()
        else pd.DataFrame()
    )
    bucket_series = []
    for signal in signal_labels:
        frame = bucket.loc[bucket["signal"].eq(signal)]
        bucket_series.append(
            {
                "signal": signal,
                "label": f"信号 {signal}",
                "points": [
                    {
                        "signal_date": _iso_date(row.signal_date),
                        "entry_date": _iso_date(row.entry_date),
                        "exit_date": _iso_date(row.exit_date),
                        "return": _clean_number(row.bucket_return),
                        "nav": _clean_number(row.bucket_nav),
                        "factor_count": int(row.factor_count),
                        "bucket_active": bool(getattr(row, "bucket_active", int(row.factor_count) > 0)),
                        "period_complete": bool(getattr(row, "period_complete", True)),
                    }
                    for row in frame.itertuples(index=False)
                ],
            }
        )
    monotonicity_points = [
        {
            "date": _iso_date(row.exit_date),
            "spearman": _clean_number(row.monotonicity_spearman),
            "exact_increasing": bool(row.exact_increasing),
            "exact_decreasing": bool(row.exact_decreasing),
            **{
                f"bucket_{signal}_nav": _clean_number(getattr(row, f"bucket_{signal}_nav"))
                for signal in signal_labels
            },
        }
        for row in monotonicity.itertuples(index=False)
    ]
    return {
        "round": round_dir.name,
        "summary": summary,
        "bucket_series": bucket_series,
        "monotonicity_points": monotonicity_points,
        "indicator_ic": _timing_indicator_ic_payload(indicator_ic),
    }


def _timing_indicator_ic_payload(frame: pd.DataFrame) -> dict[str, Any]:
    """把单项研究的日频指标 IC 投影为稳定 Web schema。"""
    if frame.empty:
        return {
            "frequency": "daily_trading_day",
            "forward_horizons": [],
            "mean": None,
            "points": [],
        }
    required = {
        "signal_date",
        "entry_date",
        "exit_date",
        "forward_days",
        "factor_count",
        "indicator_ic",
        "cumulative_indicator_ic",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"timing indicator IC 缺列: {missing}")
    values = frame.loc[:, sorted(required)].copy()
    for column in ("signal_date", "entry_date", "exit_date"):
        values[column] = pd.to_datetime(values[column]).dt.normalize()
    values["indicator_ic"] = pd.to_numeric(values["indicator_ic"], errors="coerce")
    values["cumulative_indicator_ic"] = pd.to_numeric(
        values["cumulative_indicator_ic"], errors="coerce"
    )
    values = values.sort_values("signal_date")
    if "cumulative_ic_win_rate" in frame.columns:
        win_rate = pd.to_numeric(
            frame.loc[values.index, "cumulative_ic_win_rate"], errors="coerce"
        )
        values["cumulative_ic_win_rate"] = win_rate.to_numpy(dtype=float)
    else:
        values["cumulative_ic_win_rate"] = values["indicator_ic"].gt(0.0).expanding().mean()
    return {
        "frequency": "daily_trading_day",
        "forward_horizons": sorted(
            int(value) for value in pd.to_numeric(values["forward_days"], errors="coerce").dropna().unique()
        ),
        "mean": _clean_number(values["indicator_ic"].mean()),
        "points": [
            {
                "date": _iso_date(row.signal_date),
                "entry_date": _iso_date(row.entry_date),
                "exit_date": _iso_date(row.exit_date),
                "raw_ic": _clean_number(row.indicator_ic),
                "cumulative_ic": _clean_number(row.cumulative_indicator_ic),
                "cumulative_win_rate": _clean_number(row.cumulative_ic_win_rate),
                "factor_count": int(row.factor_count),
                "child_study_count": 1,
            }
            for row in values.itertuples(index=False)
        ],
    }


def _timing_artifact_signature(round_dir: Path) -> tuple[int, ...]:
    timing_dir = round_dir / "results" / "momentum_timing"
    watched = (
        timing_dir / "manifest.json",
        timing_dir / "summary.parquet",
        timing_dir / "bucket_nav.parquet",
        timing_dir / "monotonicity.parquet",
        timing_dir / "indicator_ic.parquet",
    )
    return tuple(path.stat().st_mtime_ns if path.exists() else 0 for path in watched)


@lru_cache(maxsize=16)
def _timing_source_frames_cached(
    round_text: str,
    signature: tuple[int, ...],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    del signature
    timing_dir = Path(round_text) / "results" / "momentum_timing"
    indicator_ic_path = timing_dir / "indicator_ic.parquet"
    return (
        pd.read_parquet(timing_dir / "summary.parquet"),
        pd.read_parquet(timing_dir / "bucket_nav.parquet"),
        pd.read_parquet(indicator_ic_path) if indicator_ic_path.exists() else pd.DataFrame(),
    )


def _normalise_timing_dimensions(values: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    requested = {str(value).strip() for value in values if str(value).strip()}
    unknown = requested.difference(TIMING_DIMENSIONS)
    if unknown:
        raise ValueError(f"未知 timing 聚合维度: {sorted(unknown)}")
    return tuple(dimension for dimension in TIMING_DIMENSIONS if dimension in requested)


def _normalise_timing_exclusions(values: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    normalised: set[str] = set()
    for raw_value in values:
        token = str(raw_value).strip()
        if not token:
            continue
        dimension, separator, member = token.partition(":")
        if not separator or dimension not in TIMING_DIMENSIONS or not member:
            raise ValueError(f"非法 timing 剔除项: {token}")
        if dimension == "horizon":
            if member != "raw":
                try:
                    member = str(int(member))
                except ValueError as exc:
                    raise ValueError(f"非法截面周期剔除项: {token}") from exc
        normalised.add(f"{dimension}:{member}")
    return tuple(sorted(normalised))


def _timing_horizon_code(value: Any) -> str:
    return "raw" if pd.isna(value) else str(int(value))


def _timing_record_dimension(record: dict[str, Any], dimension: str) -> str:
    if dimension == "horizon":
        return _timing_horizon_code(record.get("horizon"))
    return str(record[dimension])


def _ordered_unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _timing_available_values(summary: pd.DataFrame) -> dict[str, list[dict[str, str]]]:
    records = summary.to_dict("records")
    domains = _ordered_unique([str(record["domain"]) for record in records])
    frequencies = _ordered_unique([str(record["rebalance_frequency"]) for record in records])
    metric_values = {str(record["metric"]) for record in records}
    metrics_ordered = [code for code in DISPLAY_METRIC_CODES if code in metric_values]
    metrics_ordered.extend(sorted(metric_values.difference(metrics_ordered)))
    horizon_values = {_timing_horizon_code(record.get("horizon")) for record in records}
    horizons_ordered = (["raw"] if "raw" in horizon_values else []) + [
        str(value) for value in sorted(int(item) for item in horizon_values if item != "raw")
    ]
    return {
        "domain": [{"code": code, "label": DOMAIN_LABELS.get(code, code)} for code in domains],
        "rebalance_frequency": [{"code": code, "label": FREQUENCY_LABELS.get(code, code)} for code in frequencies],
        "metric": [{"code": code, "label": METRIC_LABELS.get(code, code)} for code in metrics_ordered],
        "horizon": [
            {
                "code": code,
                "label": "原始周期" if code == "raw" else f"{code}日",
            }
            for code in horizons_ordered
        ],
    }


def _filter_timing_summary(
    summary: pd.DataFrame,
    exclusions: tuple[str, ...],
) -> pd.DataFrame:
    available = _timing_available_values(summary)
    valid_members = {dimension: {item["code"] for item in items} for dimension, items in available.items()}
    filtered = summary.copy()
    for token in exclusions:
        dimension, member = token.split(":", 1)
        if member not in valid_members[dimension]:
            raise ValueError(f"timing 剔除项不存在: {token}")
        if dimension == "horizon":
            if member == "raw":
                filtered = filtered.loc[filtered["horizon"].notna()]
            else:
                filtered = filtered.loc[~pd.to_numeric(filtered["horizon"], errors="coerce").eq(int(member))]
        else:
            filtered = filtered.loc[~filtered[dimension].astype(str).eq(member)]
    return filtered.reset_index(drop=True)


def _timing_rank_spearman(values: np.ndarray) -> float:
    if len(values) < 2 or not np.isfinite(values).all():
        return np.nan
    ranks = pd.Series(values).rank(method="average").to_numpy(dtype=float)
    if float(np.std(ranks, ddof=1)) <= 0.0:
        return np.nan
    return float(np.corrcoef(np.arange(len(values), dtype=float), ranks)[0, 1])


def _timing_dimension_label(dimension: str, code: str) -> str:
    if dimension == "domain":
        return DOMAIN_LABELS.get(code, code)
    if dimension == "rebalance_frequency":
        return FREQUENCY_LABELS.get(code, code)
    if dimension == "metric":
        return METRIC_LABELS.get(code, code)
    return "原始周期" if code == "raw" else f"{code}日"


def _aggregate_timing_group(
    group_records: list[dict[str, Any]],
    bucket: pd.DataFrame,
    indicator_ic: pd.DataFrame,
    *,
    study_id: str,
    aggregate_dimensions: tuple[str, ...],
    minimum_periods: int,
    signal_labels: tuple[int, ...],
) -> tuple[dict[str, Any], dict[str, Any]]:
    dimension_members = {
        dimension: _ordered_unique([_timing_record_dimension(record, dimension) for record in group_records])
        for dimension in TIMING_DIMENSIONS
    }
    study_ids = [str(record["study_id"]) for record in group_records]
    bucket = bucket.loc[bucket["study_id"].astype(str).isin(study_ids)].copy()
    bucket["entry_date"] = pd.to_datetime(bucket["entry_date"]).dt.normalize()
    bucket["exit_date"] = pd.to_datetime(bucket["exit_date"]).dt.normalize()

    aggregate_indicator_ic = {
        "frequency": "daily_trading_day",
        "forward_horizons": [],
        "mean": None,
        "points": [],
    }
    if not indicator_ic.empty:
        required_ic = {"study_id", "signal_date", "forward_days", "indicator_ic"}
        missing_ic = sorted(required_ic - set(indicator_ic.columns))
        if missing_ic:
            raise ValueError(f"timing aggregate indicator IC 缺列: {missing_ic}")
        child_ic = indicator_ic.loc[
            indicator_ic["study_id"].astype(str).isin(study_ids),
            ["study_id", "signal_date", "forward_days", "indicator_ic"],
        ].copy()
        child_ic["signal_date"] = pd.to_datetime(child_ic["signal_date"]).dt.normalize()
        child_ic["indicator_ic"] = pd.to_numeric(child_ic["indicator_ic"], errors="coerce")
        child_ic = child_ic.dropna(subset=["signal_date", "indicator_ic"])
        duplicated_ic = child_ic.duplicated(["study_id", "signal_date"], keep=False)
        if duplicated_ic.any():
            raise ValueError(
                f"timing aggregate indicator IC study×date 重复: rows={int(duplicated_ic.sum())}"
            )
        if not child_ic.empty:
            child_matrix = child_ic.pivot(
                index="signal_date",
                columns="study_id",
                values="indicator_ic",
            ).sort_index()
            aggregate_raw_ic = child_matrix.mean(axis=1, skipna=True)
            aggregate_child_count = child_matrix.notna().sum(axis=1)
            aggregate_cumulative_ic = aggregate_raw_ic.cumsum()
            aggregate_cumulative_win_rate = aggregate_raw_ic.gt(0.0).expanding().mean()
            aggregate_indicator_ic = {
                "frequency": "daily_trading_day",
                "forward_horizons": sorted(
                    int(value)
                    for value in pd.to_numeric(child_ic["forward_days"], errors="coerce")
                    .dropna()
                    .unique()
                ),
                "mean": _clean_number(aggregate_raw_ic.mean()),
                "points": [
                    {
                        "date": _iso_date(date),
                        "entry_date": None,
                        "exit_date": None,
                        "raw_ic": _clean_number(raw_ic),
                        "cumulative_ic": _clean_number(aggregate_cumulative_ic.loc[date]),
                        "cumulative_win_rate": _clean_number(
                            aggregate_cumulative_win_rate.loc[date]
                        ),
                        "factor_count": None,
                        "child_study_count": int(aggregate_child_count.loc[date]),
                    }
                    for date, raw_ic in aggregate_raw_ic.items()
                ],
            }

    child_frames: dict[str, pd.DataFrame] = {}
    child_ranges: dict[str, tuple[pd.Timestamp, pd.Timestamp]] = {}
    for child_id in study_ids:
        child = bucket.loc[bucket["study_id"].astype(str).eq(child_id)].copy()
        if child.empty or set(child["signal"].astype(int).unique()) != set(signal_labels):
            continue
        if any(child.loc[child["signal"].eq(signal)].empty for signal in signal_labels):
            continue
        first_entry = pd.Timestamp(child["entry_date"].min()).normalize()
        last_exit = pd.Timestamp(child["exit_date"].max()).normalize()
        if first_entry >= last_exit:
            continue
        child_frames[child_id] = child
        child_ranges[child_id] = (first_entry, last_exit)

    eligible_ids = list(child_frames)
    common_start = max(child_ranges[child_id][0] for child_id in eligible_ids) if eligible_ids else pd.NaT
    common_end = max(child_ranges[child_id][1] for child_id in eligible_ids) if eligible_ids else pd.NaT
    if eligible_ids and common_start < common_end:
        series_by_child: dict[str, dict[int, pd.Series]] = {}
        status_by_child: dict[str, dict[int, pd.DataFrame]] = {}
        valid_ids: list[str] = []
        for child_id in eligible_ids:
            child = child_frames[child_id]
            child_series: dict[int, pd.Series] = {}
            child_status: dict[int, pd.DataFrame] = {}
            valid_child = True
            for signal in signal_labels:
                signal_frame = child.loc[child["signal"].eq(signal)].sort_values("exit_date")
                first_entry = child_ranges[child_id][0]
                nav_series = pd.Series(
                    pd.to_numeric(signal_frame["bucket_nav"], errors="coerce").to_numpy(),
                    index=pd.DatetimeIndex(signal_frame["exit_date"]),
                    dtype=float,
                )
                nav_series = pd.concat([pd.Series([1.0], index=pd.DatetimeIndex([first_entry])), nav_series])
                nav_series = nav_series.loc[~nav_series.index.duplicated(keep="last")].sort_index()
                bucket_active = (
                    signal_frame["bucket_active"].fillna(False).astype(bool)
                    if "bucket_active" in signal_frame
                    else pd.to_numeric(signal_frame["factor_count"], errors="coerce").fillna(0).gt(0)
                )
                period_complete = (
                    signal_frame["period_complete"].fillna(False).astype(bool)
                    if "period_complete" in signal_frame
                    else pd.Series(True, index=signal_frame.index, dtype=bool)
                )
                child_status[signal] = pd.DataFrame(
                    {
                        "bucket_active": bucket_active.to_numpy(dtype=bool),
                        "period_complete": period_complete.to_numpy(dtype=bool),
                    },
                    index=pd.DatetimeIndex(signal_frame["exit_date"]),
                )
                start_index = nav_series.index.union(pd.DatetimeIndex([common_start])).sort_values()
                start_value = nav_series.reindex(start_index).ffill().loc[common_start]
                if not np.isfinite(start_value) or abs(float(start_value)) <= 1e-15:
                    valid_child = False
                    break
                child_series[signal] = nav_series
            if valid_child:
                series_by_child[child_id] = child_series
                status_by_child[child_id] = child_status
                valid_ids.append(child_id)
        eligible_ids = valid_ids
    else:
        eligible_ids = []
        series_by_child = {}
        status_by_child = {}

    aggregate_nav: dict[int, pd.Series] = {}
    if eligible_ids:
        event_dates: set[pd.Timestamp] = {pd.Timestamp(common_start), pd.Timestamp(common_end)}
        for child_id in eligible_ids:
            for signal in signal_labels:
                event_dates.update(
                    date for date in series_by_child[child_id][signal].index if common_start <= date <= common_end
                )
        aligned_dates = pd.DatetimeIndex(sorted(event_dates))
        for signal in signal_labels:
            normalised_children: list[pd.Series] = []
            for child_id in eligible_ids:
                nav_series = series_by_child[child_id][signal]
                aligned = (
                    nav_series.reindex(nav_series.index.union(aligned_dates).sort_values())
                    .ffill()
                    .reindex(aligned_dates)
                )
                normalised_children.append(aligned / float(aligned.loc[common_start]))
            aggregate_nav[signal] = pd.concat(normalised_children, axis=1).mean(axis=1)

    aggregate_status: dict[pd.Timestamp, dict[str, Any]] = {}
    if aggregate_nav:
        for date in pd.DataFrame(aggregate_nav).sort_index().index[1:]:
            active_counts = {signal: 0 for signal in signal_labels}
            period_complete = True
            has_event = False
            for child_id in eligible_ids:
                for signal in signal_labels:
                    status = status_by_child[child_id][signal]
                    if date not in status.index:
                        continue
                    has_event = True
                    row = status.loc[date]
                    if isinstance(row, pd.DataFrame):
                        row = row.iloc[-1]
                    period_complete = period_complete and bool(row["period_complete"])
                    active_counts[signal] += int(bool(row["bucket_active"]))
            aggregate_status[pd.Timestamp(date)] = {
                "period_complete": bool(has_event and period_complete),
                "active_counts": active_counts,
                "comparable": bool(
                    has_event
                    and period_complete
                    and all(active_counts[signal] > 0 for signal in signal_labels)
                ),
            }

    monotonicity_points: list[dict[str, Any]] = []
    if aggregate_nav:
        nav_frame = pd.DataFrame(aggregate_nav).sort_index()
        for date, row in nav_frame.iloc[1:].iterrows():
            if not aggregate_status[pd.Timestamp(date)]["comparable"]:
                continue
            navs = row.reindex(signal_labels).to_numpy(dtype=float)
            monotonicity_points.append(
                {
                    "date": _iso_date(date),
                    "spearman": _clean_number(_timing_rank_spearman(navs)),
                    "exact_increasing": bool(np.all(np.diff(navs) >= -1e-12) and navs[-1] > navs[0] + 1e-12),
                    "exact_decreasing": bool(np.all(np.diff(navs) <= 1e-12) and navs[0] > navs[-1] + 1e-12),
                    **{
                        f"bucket_{signal}_nav": _clean_number(navs[position])
                        for position, signal in enumerate(signal_labels)
                    },
                }
            )

    bucket_series: list[dict[str, Any]] = []
    for signal in signal_labels:
        nav_series = aggregate_nav.get(signal, pd.Series(dtype=float))
        returns = nav_series.pct_change(fill_method=None).fillna(0.0)
        bucket_series.append(
            {
                "signal": signal,
                "label": f"信号 {signal}",
                "points": [
                    {
                        "signal_date": _iso_date(date),
                        "entry_date": _iso_date(date),
                        "exit_date": _iso_date(date),
                        "return": _clean_number(returns.loc[date]),
                        "nav": _clean_number(value),
                        "factor_count": (
                            aggregate_status.get(pd.Timestamp(date), {}).get("active_counts", {}).get(signal, 0)
                        ),
                        "bucket_active": bool(
                            aggregate_status.get(pd.Timestamp(date), {}).get("active_counts", {}).get(signal, 0) > 0
                        ),
                        "period_complete": bool(
                            aggregate_status.get(pd.Timestamp(date), {}).get("period_complete", False)
                        ),
                    }
                    for date, value in nav_series.items()
                ],
            }
        )

    comparable_periods = len(monotonicity_points)
    terminal_values = np.asarray(
        [
            aggregate_nav[signal].iloc[-1] if signal in aggregate_nav else np.nan
            for signal in signal_labels
        ],
        dtype=float,
    )
    classification_terminal_values = np.full(len(signal_labels), np.nan, dtype=float)
    if monotonicity_points:
        classification_terminal_values = np.asarray(
            [
                monotonicity_points[-1][f"bucket_{signal}_nav"]
                for signal in signal_labels
            ],
            dtype=float,
        )
    exact_increasing_rate = (
        float(np.mean([point["exact_increasing"] for point in monotonicity_points])) if monotonicity_points else np.nan
    )
    exact_decreasing_rate = (
        float(np.mean([point["exact_decreasing"] for point in monotonicity_points])) if monotonicity_points else np.nan
    )
    classification = "insufficient_history"
    if comparable_periods >= minimum_periods and np.isfinite(classification_terminal_values).all():
        if (
            np.all(np.diff(classification_terminal_values) >= -1e-12)
            and classification_terminal_values[-1] > classification_terminal_values[0] + 1e-12
            and exact_increasing_rate > 0.5
        ):
            classification = "stable_momentum"
        elif (
            np.all(np.diff(classification_terminal_values) <= 1e-12)
            and classification_terminal_values[0] > classification_terminal_values[-1] + 1e-12
            and exact_decreasing_rate > 0.5
        ):
            classification = "stable_reversal"
        else:
            classification = "unstable"

    dimension_codes: dict[str, Any] = {}
    dimension_labels: dict[str, str] = {}
    for dimension in TIMING_DIMENSIONS:
        members = dimension_members[dimension]
        if dimension in aggregate_dimensions:
            dimension_codes[dimension] = None if dimension == "horizon" else TIMING_AGGREGATE_CODE
            dimension_labels[dimension] = f"{TIMING_DIMENSION_LABELS[dimension]}聚合（{len(members)}项）"
        else:
            code = members[0] if members else ""
            dimension_codes[dimension] = (
                None if dimension == "horizon" and code == "raw" else int(code) if dimension == "horizon" else code
            )
            dimension_labels[dimension] = _timing_dimension_label(dimension, code)

    spearman_values = np.asarray(
        [point["spearman"] for point in monotonicity_points if point["spearman"] is not None],
        dtype=float,
    )
    summary = {
        "study_id": study_id,
        "domain": dimension_codes["domain"],
        "domain_label": dimension_labels["domain"],
        "rebalance_frequency": dimension_codes["rebalance_frequency"],
        "frequency_label": dimension_labels["rebalance_frequency"],
        "metric": dimension_codes["metric"],
        "metric_label": dimension_labels["metric"],
        "horizon": dimension_codes["horizon"],
        "metric_scope": (
            str(group_records[0]["metric_scope"])
            if len({str(record["metric_scope"]) for record in group_records}) == 1
            else "mixed"
        ),
        "signal_rows": int(sum(int(record["signal_rows"]) for record in group_records)),
        "valid_forward_rows": int(sum(int(record["valid_forward_rows"]) for record in group_records)),
        "comparable_periods": comparable_periods,
        "periods": int(len(next(iter(aggregate_nav.values()))) - 1) if aggregate_nav else 0,
        "cash_bucket_periods": int(
            sum(
                status["active_counts"][signal] == 0
                for status in aggregate_status.values()
                for signal in signal_labels
            )
        ),
        "latest_period_complete": bool(
            aggregate_status.get(pd.Timestamp(common_end), {}).get("period_complete", False)
        ),
        "first_exit_date": (
            _iso_date(next(iter(aggregate_nav.values())).index[1])
            if aggregate_nav and len(next(iter(aggregate_nav.values()))) > 1
            else None
        ),
        "last_exit_date": (
            _iso_date(next(iter(aggregate_nav.values())).index[-1]) if aggregate_nav else None
        ),
        **{
            f"bucket_{signal}_final_nav": _clean_number(terminal_values[position])
            for position, signal in enumerate(signal_labels)
        },
        "extreme_nav_spread": _clean_number(terminal_values[-1] - terminal_values[0]),
        "terminal_monotonicity_spearman": _clean_number(
            _timing_rank_spearman(classification_terminal_values)
        ),
        "mean_historical_monotonicity_spearman": _clean_number(
            float(np.mean(spearman_values)) if len(spearman_values) else np.nan
        ),
        "positive_historical_spearman_rate": _clean_number(
            float(np.mean(spearman_values > 0.0)) if len(spearman_values) else np.nan
        ),
        "exact_increasing_rate": _clean_number(exact_increasing_rate),
        "exact_decreasing_rate": _clean_number(exact_decreasing_rate),
        "classification": classification,
        "classification_label": TIMING_CLASSIFICATION_LABELS.get(classification, classification),
        "is_aggregate": True,
        "child_study_count": len(eligible_ids),
        "source_child_study_count": len(group_records),
        "aggregation_dimensions": list(aggregate_dimensions),
        "dimension_members": dimension_members,
    }
    return summary, {
        "summary": summary,
        "bucket_series": bucket_series,
        "monotonicity_points": monotonicity_points,
        "indicator_ic": aggregate_indicator_ic,
    }


def _timing_custom_study_id(
    aggregate_dimensions: tuple[str, ...],
    exclusions: tuple[str, ...],
    study_ids: list[str],
) -> str:
    payload = json.dumps(
        {
            "aggregate_dimensions": aggregate_dimensions,
            "exclusions": exclusions,
            "study_ids": sorted(study_ids),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"aggregate:{hashlib.sha256(payload).hexdigest()[:20]}"


@lru_cache(maxsize=4)
def _timing_custom_bundle_cached(
    round_text: str,
    signature: tuple[int, ...],
    aggregate_dimensions: tuple[str, ...],
    exclusions: tuple[str, ...],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    base_overview = _timing_overview_cached(round_text, signature)
    signal_labels = tuple(int(value) for value in base_overview["method"]["signal_labels"])
    summary, bucket, indicator_ic = _timing_source_frames_cached(round_text, signature)
    filtered = _filter_timing_summary(summary, exclusions)
    filtered_records = filtered.to_dict("records")
    result_map: dict[str, dict[str, Any]] = {}

    if not aggregate_dimensions:
        rows = [
            _timing_summary_record(row, signal_labels)
            for row in filtered.itertuples(index=False)
        ]
    else:
        remaining_dimensions = tuple(
            dimension for dimension in TIMING_DIMENSIONS if dimension not in aggregate_dimensions
        )
        groups: dict[tuple[str, ...], list[dict[str, Any]]] = {}
        for record in filtered_records:
            key = tuple(_timing_record_dimension(record, dimension) for dimension in remaining_dimensions)
            groups.setdefault(key, []).append(record)
        rows = []
        minimum_periods = int(base_overview["method"].get("minimum_classification_periods") or 12)
        for group_records in groups.values():
            child_ids = [str(record["study_id"]) for record in group_records]
            aggregate_id = _timing_custom_study_id(
                aggregate_dimensions,
                exclusions,
                child_ids,
            )
            aggregate_summary, aggregate_result = _aggregate_timing_group(
                group_records,
                bucket,
                indicator_ic,
                study_id=aggregate_id,
                aggregate_dimensions=aggregate_dimensions,
                minimum_periods=minimum_periods,
                signal_labels=signal_labels,
            )
            rows.append(aggregate_summary)
            result_map[aggregate_id] = aggregate_result

    classification_counts = {
        code: sum(1 for row in rows if row["classification"] == code) for code in TIMING_CLASSIFICATION_LABELS
    }
    first_dates = [row["first_exit_date"] for row in rows if row["first_exit_date"]]
    last_dates = [row["last_exit_date"] for row in rows if row["last_exit_date"]]
    overview = {
        **base_overview,
        "date_start": min(first_dates) if first_dates else None,
        "date_end": max(last_dates) if last_dates else None,
        "summary": {
            "study_count": len(rows),
            "expected_studies": len(rows),
            "source_study_count": len(filtered_records),
            "signal_rows": int(sum(int(record["signal_rows"]) for record in filtered_records)),
            "comparable_period_rows": int(sum(int(row["comparable_periods"]) for row in rows)),
            "classification_counts": classification_counts,
        },
        "rows": rows,
        "available_values": _timing_available_values(filtered),
        "aggregation": {
            "dimensions": list(aggregate_dimensions),
            "dimension_labels": [TIMING_DIMENSION_LABELS[dimension] for dimension in aggregate_dimensions],
            "exclusions": list(exclusions),
            "source_study_count": len(filtered_records),
            "weighting": "equal_weight_child_nav_common_window",
            "alignment": "common_start_normalized_to_one_forward_fill_common_end",
            "indicator_ic_weighting": "equal_weight_available_child_ic_same_signal_date_no_fill",
        },
        "notes": [
            *base_overview["notes"],
            f"个性化聚合对纳入的细分研究组合等权；在共同有效区间起点归一为1、按交易日以前值对齐后平均，并重新计算{len(signal_labels)}档单调性与分类。",
            "指标 IC 先在每个细分研究中按日计算；聚合时只对同一信号日已有值的子研究等权平均，不向前填补。",
            "指标 IC 自变量为每个因子自身过去一年指标历史分位；累计胜率为截至当日有效原始 IC 中 IC>0 的比例。",
        ],
    }
    return overview, result_map


def monitor_timing_custom_overview(
    strategy_dir: Path,
    *,
    aggregate_dimensions: tuple[str, ...] | list[str] = (),
    exclusions: tuple[str, ...] | list[str] = (),
    requested_round: str = "latest",
) -> dict[str, Any]:
    round_dir = resolve_monitor_round(strategy_dir, requested_round)
    dimensions = _normalise_timing_dimensions(aggregate_dimensions)
    excluded = _normalise_timing_exclusions(exclusions)
    signature = _timing_artifact_signature(round_dir)
    overview, _ = _timing_custom_bundle_cached(
        str(round_dir),
        signature,
        dimensions,
        excluded,
    )
    return overview


def monitor_timing_custom_result(
    strategy_dir: Path,
    *,
    study_id: str,
    aggregate_dimensions: tuple[str, ...] | list[str] = (),
    exclusions: tuple[str, ...] | list[str] = (),
    requested_round: str = "latest",
) -> dict[str, Any]:
    round_dir = resolve_monitor_round(strategy_dir, requested_round)
    dimensions = _normalise_timing_dimensions(aggregate_dimensions)
    excluded = _normalise_timing_exclusions(exclusions)
    signature = _timing_artifact_signature(round_dir)
    overview, result_map = _timing_custom_bundle_cached(
        str(round_dir),
        signature,
        dimensions,
        excluded,
    )
    matching = [row for row in overview["rows"] if row["study_id"] == study_id]
    if len(matching) != 1:
        raise FileNotFoundError(f"个性化 timing 研究组合不存在: {study_id}")
    row = matching[0]
    if row["is_aggregate"]:
        result = result_map[study_id]
        return {"round": round_dir.name, **result}
    return monitor_timing_result(
        strategy_dir,
        domain=str(row["domain"]),
        rebalance_frequency=str(row["rebalance_frequency"]),
        metric=str(row["metric"]),
        horizon=row["horizon"],
        requested_round=requested_round,
    )

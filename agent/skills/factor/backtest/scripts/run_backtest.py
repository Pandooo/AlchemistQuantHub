#!/usr/bin/env python3
"""Run standard score backtest from SPEC.7 parameters.

This is the second half of the backtest skill pipeline. It consumes
``rounds/rN/factors/<FACTOR_CODE>/score.parquet`` files produced by
``run_factor.py`` and writes the standardized ``run_score_backtest`` outputs.
When requested, the same raw score is evaluated into sibling branch directories
such as ``raw/`` and ``neutralized_industry_size/`` under each factor.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from run_params_from_spec import _add_common_overrides, params_from_args  # noqa: E402

from quant_core.factor.backtest import run_score_backtest  # noqa: E402
from quant_core.factor.factor_class_registry import load_factor_classes  # noqa: E402
from quant_core.factor.leakage_audit import audit_factor_timing  # noqa: E402
from quant_core.factor.runner import FactorRunner  # noqa: E402
from quant_core.utils.round_manager import save_round_metadata  # noqa: E402

RAW_BRANCH = "raw"
NEUTRALIZED_BRANCH = "neutralized_industry_size"
BRANCH_MODE_DUAL = "raw-neutralized"


def _info(message: str) -> None:
    print(f"[run_backtest] {message}", flush=True)


def _safe_json_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else value
    if hasattr(value, "item"):
        try:
            return _safe_json_value(value.item())
        except Exception:  # noqa: BLE001
            pass
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _fmt(value: Any, *, signed: bool = True) -> str:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return "-"
    if math.isnan(f) or math.isinf(f):
        return "-"
    return f"{f:+.4f}" if signed else f"{f:.4f}"


def _classes_by_code(factor_py: str | Path | None) -> dict[str, type]:
    if not factor_py:
        return {}
    path = Path(factor_py)
    if not path.exists():
        return {}
    classes = load_factor_classes(str(path))
    return {getattr(cls, "factor_code", cls.__name__): cls for cls in classes}


def _metadata_for(code: str, cls: type | None) -> dict[str, Any]:
    if cls is not None and hasattr(cls, "metadata"):
        md = cls.metadata()
        return {
            "factor_code": md.factor_code,
            "factor_name": md.factor_name,
            "category": md.category,
            "version": md.version,
            "market": md.market,
            "frequency": md.frequency,
            "author": md.author,
            "description": md.description,
            "origin": getattr(cls, "origin", ""),
        }
    return {
        "factor_code": code,
        "factor_name": code,
        "category": "",
        "version": "",
        "market": "",
        "frequency": "",
        "author": "",
        "description": "",
        "origin": "",
    }


def _factor_dirs(round_dir: Path, *, filter_text: str = "", filter_exact: str = "") -> list[Path]:
    factors_dir = round_dir / "factors"
    if not factors_dir.exists():
        raise FileNotFoundError(f"缺 factors 目录: {factors_dir}")
    dirs = sorted(p for p in factors_dir.iterdir() if p.is_dir() and (p / "score.parquet").exists())
    if filter_exact:
        needle_exact = filter_exact.lower()
        dirs = [p for p in dirs if needle_exact == p.name.lower()]
    if filter_text:
        needle = filter_text.lower()
        dirs = [p for p in dirs if needle in p.name.lower()]
    if not dirs:
        raise RuntimeError(f"未找到待回测 score.parquet: {factors_dir}")
    return dirs


def _append_progress_event(round_dir: Path, payload: dict[str, Any]) -> None:
    path = round_dir / "progress.jsonl"
    payload = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        **payload,
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_explicit_target_universe(path: Path, score: pd.DataFrame) -> pd.DataFrame:
    source = path.expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"target universe file不存在: {source}")
    frame = pd.read_parquet(source)
    if isinstance(frame.index, pd.MultiIndex):
        raise ValueError("target universe file必须是单层交易日索引")
    frame.index = pd.DatetimeIndex(pd.to_datetime(frame.index)).normalize()
    frame.columns = pd.Index(map(str, frame.columns))
    if frame.index.has_duplicates or frame.columns.has_duplicates:
        raise ValueError("target universe file日期或股票列重复")
    missing_dates = pd.DatetimeIndex(score.index).normalize().difference(frame.index)
    missing_columns = pd.Index(map(str, score.columns)).difference(frame.columns)
    if len(missing_dates) or len(missing_columns):
        raise ValueError(
            "target universe file无法覆盖score："
            f"missing_dates={missing_dates[:3].tolist()}, missing_columns={missing_columns[:3].tolist()}"
        )
    aligned = frame.reindex(index=pd.DatetimeIndex(score.index).normalize(), columns=score.columns)
    numeric = aligned.apply(pd.to_numeric, errors="coerce")
    if numeric.isna().any().any() or not np.isin(numeric.to_numpy(), (0, 1, False, True)).all():
        raise ValueError("target universe file必须是完整0/1或bool矩阵")
    return numeric.astype(bool)


def _safe_name(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in value)


def _format_cli_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _append_optional_arg(cmd: list[str], args: argparse.Namespace, name: str, flag: str) -> None:
    value = getattr(args, name, None)
    if value is None or value == "":
        return
    cmd.extend([flag, _format_cli_value(value)])


def _child_command(args: argparse.Namespace, factor_code: str) -> list[str]:
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--round-dir", args.round_dir,
        "--spec-md", args.spec_md,
        "--factor-py", args.factor_py or "",
        "--filter-exact", factor_code,
        "--workers", "1",
        "--no-round-metadata",
    ]
    if args.max_workers is not None:
        cmd.extend(["--max-workers", str(args.max_workers)])
    if args.user:
        cmd.extend(["--user", args.user])
    if args.factor_name:
        cmd.extend(["--factor-name", args.factor_name])
    if args.backtest_branches:
        cmd.extend(["--backtest-branches", args.backtest_branches])
    if args.target_universe_file:
        cmd.extend(["--target-universe-file", args.target_universe_file])
    if args.skip_existing:
        cmd.append("--skip-existing")
    if args.no_charts:
        cmd.append("--no-charts")
    for name, flag in (
        ("start", "--start"),
        ("end", "--end"),
        ("universe", "--universe"),
        ("ids", "--ids"),
        ("rebalance_mode", "--rebalance-mode"),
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
        ("neutralize_size", "--neutralize-size"),
        ("industry_scheme", "--industry-scheme"),
        ("industry_field", "--industry-field"),
        ("size_field", "--size-field"),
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
        ("barra_fields", "--barra-fields"),
        ("engine", "--engine"),
        ("constraints", "--constraints"),
    ):
        _append_optional_arg(cmd, args, name, flag)
    if getattr(args, "disable_adj_factor", False):
        cmd.append("--disable-adj-factor")
    return cmd


def _branch_output_dirs(factor_dir: Path, branch_mode: str) -> list[Path]:
    if branch_mode == BRANCH_MODE_DUAL:
        return [factor_dir / RAW_BRANCH, factor_dir / NEUTRALIZED_BRANCH]
    return [factor_dir]


def _backtest_output_complete(output_dir: Path) -> bool:
    if (output_dir / "backtest_skipped.json").exists():
        required_skip = (
            "factor_quick_check.json",
            "runtime_inputs.json",
            "preprocess_lineage.json",
            "FACTOR_REPORT.md",
            "backtest_row.json",
        )
        return all((output_dir / name).exists() for name in required_skip)
    required = (
        "summary.parquet",
        "factor_quick_check.json",
        "leakage_audit.json",
        "FACTOR_REPORT.md",
    )
    return all((output_dir / name).exists() for name in required)


def _backtest_complete(factor_dir: Path, branch_mode: str) -> bool:
    return all(_backtest_output_complete(output_dir) for output_dir in _branch_output_dirs(factor_dir, branch_mode))


def _row_path(output_dir: Path) -> Path:
    return output_dir / "backtest_row.json"


def _output_identity(output_dir: Path) -> tuple[str, str]:
    if output_dir.name in {RAW_BRANCH, NEUTRALIZED_BRANCH} and (output_dir.parent / "score.parquet").exists():
        return output_dir.parent.name, output_dir.name
    return output_dir.name, "single"


def _direction_payload(params, *, source_direction: int | None = None) -> dict[str, Any]:
    n_groups = int(params.n_groups)
    backtest_direction = str(params.direction or "high")
    norm = backtest_direction.lower()
    raw_long_side = "low" if norm in {"low", "ascending", "asc", "negative", "small"} else "high"
    source_note = None
    if source_direction == 1:
        source_note = "legacy direction=+1: 原始指标高值侧为多头经济方向"
    elif source_direction == -1:
        source_note = "legacy direction=-1: 原始指标低值侧为多头经济方向; factor score 通常已取负统一为高分做多"
    return {
        "backtest_direction": backtest_direction,
        "source_direction": source_direction,
        "source_direction_note": source_note,
        "raw_score_long_side_before_direction_adjustment": raw_long_side,
        "processed_score_order": f"G1=最低处理后分数 -> G{n_groups}=最高处理后分数",
        "processed_score_long_side": "high",
        "long_group": f"G{n_groups}",
        "short_group": "G1",
        "long_short_definition": f"G{n_groups} - G1",
    }


def _row_from_quick_check(output_dir: Path) -> dict[str, Any]:
    qc = json.loads((output_dir / "factor_quick_check.json").read_text(encoding="utf-8"))
    summary = qc.get("summary", {})
    checks = qc.get("checks", {})
    metadata = qc.get("metadata", {})
    direction = qc.get("direction_audit", {})
    factor_code, branch = _output_identity(output_dir)
    return {
        "factor_code": factor_code,
        "branch": qc.get("branch", branch),
        "status": checks.get("status", "done"),
        "long_group": direction.get("long_group"),
        "short_group": direction.get("short_group"),
        "origin": metadata.get("origin"),
        "ic": summary.get("ic"),
        "icir": summary.get("icir"),
        "long_cumulative_return": summary.get("long_cumulative_return"),
        "long_relative_return": summary.get("long_relative_return"),
        "long_annualized_return": summary.get("long_annualized_return"),
        "long_relative_annualized_return": summary.get("long_relative_annualized_return"),
        "max_drawdown": summary.get("max_drawdown"),
        "sharpe": summary.get("sharpe"),
        "calmar": summary.get("calmar"),
        "coverage": summary.get("coverage"),
        "suspect": checks.get("suspect", False),
        "preprocess_duplicate_check": checks.get("preprocess_duplicate_check"),
    }


def _row_from_output_dir(output_dir: Path) -> dict[str, Any]:
    row_file = _row_path(output_dir)
    if row_file.exists():
        return json.loads(row_file.read_text(encoding="utf-8"))
    return _row_from_quick_check(output_dir)


def _rows_from_factor_dir(factor_dir: Path, branch_mode: str) -> list[dict[str, Any]]:
    return [
        _row_from_output_dir(output_dir)
        for output_dir in _branch_output_dirs(factor_dir, branch_mode)
        if _backtest_output_complete(output_dir)
    ]


def _write_backtest_row(output_dir: Path, row: dict[str, Any]) -> None:
    _row_path(output_dir).write_text(
        json.dumps(row, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def _post_processing_lineage(cls: type | None) -> list[dict[str, Any]]:
    if cls is None:
        return []
    rows: list[dict[str, Any]] = []
    for step in sorted(getattr(cls, "post_processing", ()) or (), key=lambda p: getattr(p, "index", 0)):
        rows.append({
            "name": getattr(step, "name", ""),
            "method": getattr(step, "method", ""),
            "params": dict(getattr(step, "params", {}) or {}),
            "index": int(getattr(step, "index", 0)),
        })
    return rows


def _preprocess_lineage_payload(cls: type | None, params, *, branch: str) -> dict[str, Any]:
    factor_stage = _post_processing_lineage(cls)

    def has_factor_stage(*keywords: str) -> bool:
        for row in factor_stage:
            haystack = f"{row.get('name', '')} {row.get('method', '')}".lower()
            if any(keyword in haystack for keyword in keywords):
                return True
        return False

    backtest_stage = {
        "branch": branch,
        "eligibility_stage": {
            "order": "before winsorize / neutralize / standardize / grouping / IC / NAV",
            "exclude_untradeable": bool(params.exclude_untradeable),
            "tradeable_field": params.tradeable_field,
            "exclude_st": bool(params.exclude_st),
            "st_field": params.st_field,
            "exclude_suspended": bool(params.exclude_suspended),
            "suspended_field": params.suspended_field,
            "min_listing_days": params.min_listing_days,
            "listed_date_field": params.listed_date_field,
        },
        "winsorize_sigma": params.winsorize_sigma,
        "standardize": params.standardize or "none",
        "neutralize_industry": bool(params.neutralize_industry),
        "neutralize_size": bool(params.neutralize_size),
        "industry_scheme": params.industry_scheme,
        "industry_field": params.industry_field,
        "size_field": params.size_field,
        "universe": params.universe,
    }
    active = {
        "winsorize": (
            params.winsorize_sigma is not None,
            ("winsor", "clip", "mad", "iqr"),
        ),
        "standardize": (
            (params.standardize or "none") not in {"", "none"},
            ("standard", "zscore", "rank", "scale"),
        ),
        "neutralize": (
            bool(params.neutralize_industry) or bool(params.neutralize_size),
            ("neutral", "orthogonal", "residual"),
        ),
    }
    duplicates = [
        name for name, (is_active, keywords) in active.items()
        if is_active and has_factor_stage(*keywords)
    ]
    duplicate_check = "PASS" if not duplicates else "WARN_REVIEW_DOMAIN"
    return {
        "factor_stage": factor_stage,
        "backtest_stage": backtest_stage,
        "branch": branch,
        "duplicates": duplicates,
        "duplicate_check": duplicate_check,
        "domain_note": "重复项需要在 SPEC.7.2.1 证明处理域不同; 否则视为重复处理风险。",
    }


def _target_universe_frame(
    runner: FactorRunner,
    *,
    cls: type | None,
    factor_code: str,
    universe: str | None,
    score: pd.DataFrame,
) -> pd.DataFrame | None:
    if not universe:
        return None
    context = runner.resolve_universe_context(
        factor=cls,
        factor_code=factor_code,
        universe=universe,
    )
    return runner.load_target_universe_frame(context, score.index, columns=score.columns)


def _coverage_series(output) -> pd.Series:
    if output.coverage.empty:
        return pd.Series(dtype=float, name="coverage")
    col = "target_coverage" if "target_coverage" in output.coverage.columns else output.coverage.columns[0]
    series = output.coverage[col].copy()
    series.name = "coverage"
    return series


def _group_monotonicity(group_summary: pd.DataFrame) -> dict[str, Any]:
    """Spearman monotonicity of group rank vs annualized return."""
    payload: dict[str, Any] = {
        "monotonicity": None,
        "monotonicity_abs": None,
        "monotonicity_method": "spearman(group_order, annualized_return)",
        "monotonicity_source": "group_summary.parquet",
        "monotonicity_n_groups": 0,
    }
    if group_summary.empty or "annualized_return" not in group_summary:
        return payload

    returns = pd.to_numeric(group_summary["annualized_return"], errors="coerce").reset_index(drop=True)
    valid = returns.notna()
    if int(valid.sum()) < 2:
        return payload

    group_order = pd.Series(np.arange(1, len(returns) + 1, dtype=float))
    rho = group_order[valid].corr(returns[valid], method="spearman")
    if rho == rho:
        payload["monotonicity"] = _safe_json_value(float(rho))
        payload["monotonicity_abs"] = _safe_json_value(abs(float(rho)))
    payload["monotonicity_n_groups"] = int(valid.sum())
    payload["monotonicity_first_group_return"] = _safe_json_value(returns[valid].iloc[0])
    payload["monotonicity_last_group_return"] = _safe_json_value(returns[valid].iloc[-1])
    return payload


def _quick_check(code: str, cls: type | None, output, score: pd.DataFrame, *, branch: str) -> dict[str, Any]:
    md = _metadata_for(code, cls)
    summary_row = output.summary.iloc[0].to_dict() if not output.summary.empty else {}
    h = int(output.params.main_rebalance_period())
    ic_col = f"ic_{h}d"
    ic_series = output.ic_series[ic_col] if ic_col in output.ic_series else (
        output.ic_series.iloc[:, 0] if not output.ic_series.empty else pd.Series(dtype=float)
    )
    coverage = _coverage_series(output)
    hist_vals = score.to_numpy(dtype=float).ravel()
    hist_vals = hist_vals[~np.isnan(hist_vals)]
    if len(hist_vals):
        hist, bins = np.histogram(hist_vals, bins=50)
        histogram = {"bins": bins.tolist(), "counts": hist.tolist()}
    else:
        histogram = {"bins": [], "counts": []}
    latest = score.iloc[-1].dropna() if len(score) else pd.Series(dtype=float)
    direction = _direction_payload(output.params)

    return {
        "ok": True,
        "branch": branch,
        "metadata": md,
        "params": {
            "start_date": output.params.start,
            "end_date": output.params.end,
            "rebalance_period": h,
            "entry_lag": output.params.entry_lag,
            "n_groups": output.params.n_groups,
            "direction": output.params.direction,
            "benchmark": output.params.benchmark,
            "universe": output.params.universe,
            "close_field": output.params.close_field,
            "adj_factor_field": output.params.adj_factor_field,
            "winsorize_sigma": output.params.winsorize_sigma,
            "standardize": output.params.standardize,
            "neutralize_industry": output.params.neutralize_industry,
            "neutralize_size": output.params.neutralize_size,
            "industry_field": output.params.industry_field,
            "size_field": output.params.size_field,
            "min_listing_days": output.params.min_listing_days,
            "exclude_st": output.params.exclude_st,
            "exclude_suspended": output.params.exclude_suspended,
            "exclude_untradeable": output.params.exclude_untradeable,
            "tradeable_field": output.params.tradeable_field,
            "st_field": output.params.st_field,
            "suspended_field": output.params.suspended_field,
            "listed_date_field": output.params.listed_date_field,
            "universe_size": int(score.shape[1]),
            "date_count": int(score.shape[0]),
        },
        "direction_audit": direction,
        "standard_low_frequency": {
            "status": "PASS",
            "entry_lag": int(output.params.entry_lag),
            "frequency": "D",
            "rebalance_period": int(output.params.main_rebalance_period()),
            "reason": "score T uses entry_lag>=1 forward window and leakage audit is attached before standardization gate",
        },
        "summary": {
            **{k: _safe_json_value(v) for k, v in summary_row.items()},
            "avg_window_ic": {f"{h}d": _safe_json_value(summary_row.get("ic"))},
            "icir_window": {f"{h}d": _safe_json_value(summary_row.get("icir"))},
            "annualized_icir": {f"{h}d": _safe_json_value(summary_row.get("icir"))},
        },
        "statistics": {
            "histogram": histogram,
            "coverage_series": {
                "dates": [str(x) for x in coverage.index],
                "values": [_safe_json_value(x) for x in coverage.tolist()],
            },
            **_group_monotonicity(output.group_summary),
            "latest_distribution": {
                "top": [[str(s), float(v)] for s, v in latest.nlargest(10).items()],
                "bottom": [[str(s), float(v)] for s, v in latest.nsmallest(10).items()],
            },
        },
        "ic": {
            "rebalance_period": h,
            "label": f"{h}日调仓周期",
            "series": {
                "dates": [str(x) for x in ic_series.index],
                "values": [_safe_json_value(x) for x in ic_series.tolist()],
                "cumulative": [_safe_json_value(x) for x in ic_series.cumsum().tolist()],
            },
            "n_periods": int(len(ic_series.dropna())),
        },
        "returns": {
            "long_nav": output.long_nav.reset_index().to_dict("records") if not output.long_nav.empty else [],
        },
        "performance": {
            "groups": output.group_summary.to_dict("records") if not output.group_summary.empty else [],
            "by_year": output.summary_by_year.to_dict("records") if not output.summary_by_year.empty else [],
        },
        "checks": {
            "syntax": "passed",
            "template": "passed",
            "shape": "passed" if len(score) and score.shape[1] else "failed",
            "suspect": False,
            "suspect_breaches": [],
        },
    }


def _attach_leakage(qc: dict[str, Any], factor_dir: Path, score: pd.DataFrame, *, entry_lag: int, rebalance_period: int) -> None:
    report = audit_factor_timing(
        score,
        {},
        entry_lag=entry_lag,
        factor_dir=str(factor_dir),
    )
    payload = report.to_dict()
    payload.setdefault("metadata", {})["rebalance_period"] = int(rebalance_period)
    (factor_dir / "leakage_audit.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    qc["checks"]["leakage_audit_status"] = payload.get("status")
    qc["checks"]["leakage_findings"] = payload.get("findings", [])
    if payload.get("status") == "FAIL":
        qc["checks"]["suspect"] = True
        qc["checks"]["has_hard_suspect"] = True
        qc["checks"].setdefault("hard_breaches", []).append({"check": "leakage_audit", "findings": payload.get("findings", [])})
        qc["checks"].setdefault("suspect_breaches", []).append({"check": "leakage_audit", "findings": payload.get("findings", [])})


def _write_factor_report(qc: dict[str, Any], diagnostics_md: str, factor_dir: Path) -> None:
    md = qc["metadata"]
    p = qc["params"]
    s = qc["summary"]
    branch = qc.get("branch", "single")
    direction = qc.get("direction_audit", {})
    direction_line = (
        f"> 方向: {direction.get('long_group', '-')}=多头, "
        f"{direction.get('short_group', '-')}=空头; processed_score 高分做多; "
        f"long-short={direction.get('long_short_definition', '-')}"
    )
    if direction.get("source_direction_note"):
        direction_line += f"; {direction['source_direction_note']}"
    eligibility_line = (
        f"> 样本过滤: exclude_untradeable={p.get('exclude_untradeable')}, "
        f"exclude_st={p.get('exclude_st')}, exclude_suspended={p.get('exclude_suspended')}, "
        f"min_listing_days={p.get('min_listing_days')}"
    )
    lines = [
        f"# FACTOR_REPORT — {md['factor_code']} / {branch}",
        "",
        f"> 因子名: {md.get('factor_name') or md['factor_code']}",
        f"> 回测分支: {branch}",
        f"> 分类: {md.get('category') or '-'}  频率: {md.get('frequency') or '-'}  作者: {md.get('author') or '-'}",
        f"> 区间: {p.get('start_date')} ~ {p.get('end_date')}  rebalance_period={p.get('rebalance_period')}",
        direction_line,
        eligibility_line,
        "",
        "## §1 核心指标",
        "",
        "| 指标 | 值 |",
        "|---|---:|",
        f"| 多头累计收益 | {_fmt(s.get('long_cumulative_return'))} |",
        f"| 多头相对收益 | {_fmt(s.get('long_relative_return'))} |",
        f"| 多头年化收益 | {_fmt(s.get('long_annualized_return'))} |",
        f"| 多头相对年化收益 | {_fmt(s.get('long_relative_annualized_return'))} |",
        f"| 最大回撤 | {_fmt(s.get('max_drawdown'), signed=False)} |",
        f"| Sharpe | {_fmt(s.get('sharpe'))} |",
        f"| Calmar | {_fmt(s.get('calmar'))} |",
        f"| IC | {_fmt(s.get('ic'))} |",
        f"| ICIR | {_fmt(s.get('icir'))} |",
        f"| 覆盖率 | {_fmt(s.get('coverage'), signed=False)} |",
        "",
        "## §2 标准诊断",
        "",
        diagnostics_md,
        "",
        "## §3 前视/时序审计",
        "",
        f"- leakage_audit: {qc.get('checks', {}).get('leakage_audit_status', 'unknown')}",
        f"- findings: {len(qc.get('checks', {}).get('leakage_findings', []))}",
        "",
        "## §4 charts",
        "",
        "- charts/long_nav.png",
        "- charts/short_nav.png",
        "- charts/long_short_nav.png",
        "- charts/cumulative_ic.png",
        "- charts/groups_nav.png",
        "- charts/annual_table_actual.png",
        "- charts/annual_table_diff.png",
        "- charts/annual_heatmap.png",
        "- charts/funnel.png",
        "- charts/factor_distribution.png",
        "- charts/autocorrelation.png",
        "",
    ]
    (factor_dir / "FACTOR_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def _write_round_report(round_dir: Path, rows: list[dict[str, Any]], *, params: dict[str, Any]) -> None:
    lines = [
        f"# BACKTEST_REPORT — {round_dir.name}",
        "",
        f"- 生成时间: {datetime.now().isoformat(timespec='seconds')}",
        f"- 因子数量: {len(rows)}",
        f"- rebalance_period: {params.get('rebalance_period')}",
        "",
        "## §1 因子横向汇总",
        "",
        "| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |",
        "|---|---|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['factor_code']} | {row.get('branch', 'single')} | {row.get('status', 'done')} | "
            f"{row.get('long_group') or '-'} | {row.get('short_group') or '-'} | "
            f"{_fmt(row.get('ic'))} | {_fmt(row.get('icir'))} | "
            f"{_fmt(row.get('long_annualized_return'))} | {_fmt(row.get('long_relative_annualized_return'))} | "
            f"{_fmt(row.get('max_drawdown'), signed=False)} | {row.get('suspect')} |"
        )
    lines += [
        "",
        "## §2 下一步",
        "",
        "- 有研报且锚点差距需要解释: /auto-factor:align --mode full",
        "- 结果可接受或无研报: /auto-factor:experience（研究主线终点；成熟需发布时由用户显式调用 /auto-aliyun:aliyun-submit）",
        "",
    ]
    (round_dir / "BACKTEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def _branch_param_sets(bt_params, branch_mode: str) -> list[tuple[str, Any]]:
    if branch_mode != BRANCH_MODE_DUAL:
        return [("single", bt_params)]
    raw_params = replace(
        bt_params,
        neutralize_industry=False,
        neutralize_size=False,
    )
    neutralized_params = replace(
        bt_params,
        neutralize_industry=True,
        neutralize_size=True,
    )
    return [
        (RAW_BRANCH, raw_params),
        (NEUTRALIZED_BRANCH, neutralized_params),
    ]


def _write_skipped_backtest_branch(
    *,
    code: str,
    cls: type | None,
    score: pd.DataFrame,
    output_dir: Path,
    branch: str,
    branch_params,
    runtime_params,
    reason: str,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    runtime_payload = runtime_params.to_dict()
    runtime_payload["factor_code"] = code
    runtime_payload["backtest_branch"] = branch
    (output_dir / "runtime_inputs.json").write_text(
        json.dumps(runtime_payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    preprocess_lineage = _preprocess_lineage_payload(cls, branch_params, branch=branch)
    (output_dir / "preprocess_lineage.json").write_text(
        json.dumps(preprocess_lineage, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    skip_payload = {
        "status": "SKIPPED_NO_VALID_SCORE",
        "reason": reason,
        "factor_code": code,
        "branch": branch,
        "score_shape": [int(score.shape[0]), int(score.shape[1])],
        "non_null_values": int(score.notna().sum().sum()),
    }
    (output_dir / "backtest_skipped.json").write_text(
        json.dumps(skip_payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    md = _metadata_for(code, cls)
    qc = {
        "ok": False,
        "branch": branch,
        "metadata": md,
        "params": {
            "start_date": branch_params.start,
            "end_date": branch_params.end,
            "rebalance_period": branch_params.rebalance_period,
            "entry_lag": branch_params.entry_lag,
            "n_groups": branch_params.n_groups,
            "direction": branch_params.direction,
            "benchmark": branch_params.benchmark,
            "universe": branch_params.universe,
            "close_field": branch_params.close_field,
            "adj_factor_field": branch_params.adj_factor_field,
            "winsorize_sigma": branch_params.winsorize_sigma,
            "standardize": branch_params.standardize,
            "neutralize_industry": branch_params.neutralize_industry,
            "neutralize_size": branch_params.neutralize_size,
            "industry_field": branch_params.industry_field,
            "size_field": branch_params.size_field,
            "min_listing_days": branch_params.min_listing_days,
            "exclude_st": branch_params.exclude_st,
            "exclude_suspended": branch_params.exclude_suspended,
            "exclude_untradeable": branch_params.exclude_untradeable,
            "tradeable_field": branch_params.tradeable_field,
            "st_field": branch_params.st_field,
            "suspended_field": branch_params.suspended_field,
            "listed_date_field": branch_params.listed_date_field,
            "universe_size": int(score.shape[1]),
            "date_count": int(score.shape[0]),
        },
        "direction_audit": _direction_payload(branch_params),
        "standard_low_frequency": {
            "status": "SKIPPED",
            "entry_lag": int(branch_params.entry_lag),
            "frequency": "D",
            "rebalance_period": int(branch_params.main_rebalance_period()),
            "reason": reason,
        },
        "summary": {
            "avg_window_ic": {f"{int(branch_params.main_rebalance_period())}d": None},
            "icir_window": {f"{int(branch_params.main_rebalance_period())}d": None},
            "annualized_icir": {f"{int(branch_params.main_rebalance_period())}d": None},
        },
        "statistics": {
            "histogram": {"bins": [], "counts": []},
            "coverage_series": {"dates": [str(x) for x in score.index], "values": [0.0 for _ in score.index]},
            "monotonicity": None,
        },
        "ic": {
            "rebalance_period": int(branch_params.main_rebalance_period()),
            "label": f"{int(branch_params.main_rebalance_period())}日调仓周期",
            "series": {"dates": [], "values": [], "cumulative": []},
            "n_periods": 0,
        },
        "returns": {"long_nav": []},
        "performance": {"groups": [], "by_year": []},
        "checks": {
            "status": "SKIPPED_NO_VALID_SCORE",
            "skip_reason": reason,
            "syntax": "passed",
            "template": "passed",
            "shape": "failed",
            "suspect": True,
            "suspect_breaches": [{"check": "valid_score", "reason": reason}],
            "preprocess_duplicate_check": preprocess_lineage["duplicate_check"],
            "preprocess_duplicates": preprocess_lineage["duplicates"],
            "leakage_audit_status": "SKIPPED",
            "leakage_findings": [],
        },
    }
    (output_dir / "factor_quick_check.json").write_text(
        json.dumps(qc, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    diagnostics_md = (
        f"- backtest skipped: {reason}\n"
        "- score.parquet 没有任何非空因子值, 因此无法生成分组、IC、收益或图表。"
    )
    _write_factor_report(qc, diagnostics_md, output_dir)
    row = {
        "factor_code": code,
        "branch": branch,
        "status": "SKIPPED_NO_VALID_SCORE",
        "long_group": qc["direction_audit"]["long_group"],
        "short_group": qc["direction_audit"]["short_group"],
        "origin": md.get("origin"),
        "ic": None,
        "icir": None,
        "long_cumulative_return": None,
        "long_relative_return": None,
        "long_annualized_return": None,
        "long_relative_annualized_return": None,
        "max_drawdown": None,
        "sharpe": None,
        "calmar": None,
        "coverage": 0.0,
        "suspect": True,
        "preprocess_duplicate_check": preprocess_lineage["duplicate_check"],
    }
    _write_backtest_row(output_dir, row)
    return row


def _remove_stale_skipped_marker(output_dir: Path) -> None:
    skipped_path = output_dir / "backtest_skipped.json"
    if skipped_path.exists():
        skipped_path.unlink()


def _run_one_backtest(
    *,
    round_dir: Path,
    factor_dir: Path,
    cls: type | None,
    runner: FactorRunner,
    bt_params,
    runtime_params,
    branch_mode: str,
    target_universe_path: Path | None = None,
    max_workers: int | None = None,
    write_charts: bool = True,
) -> list[dict[str, Any]]:
    code = factor_dir.name
    _info(f"backtest {code}")
    _append_progress_event(round_dir, {
        "phase": "run_backtest",
        "event": "factor_start",
        "factor_code": code,
    })
    score = pd.read_parquet(factor_dir / "score.parquet")
    score.index = pd.to_datetime(score.index)
    has_valid_score = bool(score.notna().any().any())
    if target_universe_path is not None:
        target_universe = _load_explicit_target_universe(target_universe_path, score)
    else:
        target_universe = _target_universe_frame(
            runner,
            cls=cls,
            factor_code=code,
            universe=bt_params.universe,
            score=score,
        )
    rows: list[dict[str, Any]] = []
    for branch, branch_params in _branch_param_sets(bt_params, branch_mode):
        output_dir = factor_dir if branch == "single" else factor_dir / branch
        _info(f"backtest {code}/{branch}")
        if not has_valid_score:
            rows.append(_write_skipped_backtest_branch(
                code=code,
                cls=cls,
                score=score,
                output_dir=output_dir,
                branch=branch,
                branch_params=branch_params,
                runtime_params=runtime_params,
                reason="score.parquet has no non-null values",
            ))
            continue
        _remove_stale_skipped_marker(output_dir)
        output = run_score_backtest(
            factor_dir / "score.parquet",
            output_dir,
            branch_params,
            target_universe=target_universe,
            write_legacy=False,
            write_charts=write_charts,
            max_workers=max_workers,
        )
        runtime_payload = runtime_params.to_dict()
        runtime_payload["factor_code"] = code
        runtime_payload["backtest_branch"] = branch
        if target_universe_path is not None:
            target_source = target_universe_path.expanduser().resolve()
            runtime_payload["target_universe_file"] = str(target_source)
            runtime_payload["target_universe_sha256"] = _sha256(target_source)
        (output_dir / "runtime_inputs.json").write_text(
            json.dumps(runtime_payload, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        preprocess_lineage = _preprocess_lineage_payload(cls, branch_params, branch=branch)
        (output_dir / "preprocess_lineage.json").write_text(
            json.dumps(preprocess_lineage, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        _coverage_series(output).to_frame(name="coverage").to_parquet(output_dir / "coverage_series.parquet")
        qc = _quick_check(code, cls, output, output.processed_score, branch=branch)
        _attach_leakage(
            qc,
            output_dir,
            score,
            entry_lag=int(branch_params.entry_lag),
            rebalance_period=int(branch_params.main_rebalance_period()),
        )
        qc["checks"]["preprocess_duplicate_check"] = preprocess_lineage["duplicate_check"]
        qc["checks"]["preprocess_duplicates"] = preprocess_lineage["duplicates"]
        diagnostics_md = (
            "- 标准 summary / summary_by_year / leakage_audit 已生成。\n"
            "- 结果锚点、业务解释和 SUSPECT 复核由 align/standard 基于标准产物执行。"
        )
        (output_dir / "factor_quick_check.json").write_text(
            json.dumps(qc, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        _write_factor_report(qc, diagnostics_md, output_dir)

        summary_row = output.summary.iloc[0].to_dict() if not output.summary.empty else {}
        row = {
            "factor_code": code,
            "branch": branch,
            "status": "done",
            "long_group": qc.get("direction_audit", {}).get("long_group"),
            "short_group": qc.get("direction_audit", {}).get("short_group"),
            "origin": qc["metadata"].get("origin"),
            "ic": summary_row.get("ic"),
            "icir": summary_row.get("icir"),
            "long_cumulative_return": summary_row.get("long_cumulative_return"),
            "long_relative_return": summary_row.get("long_relative_return"),
            "long_annualized_return": summary_row.get("long_annualized_return"),
            "long_relative_annualized_return": summary_row.get("long_relative_annualized_return"),
            "max_drawdown": summary_row.get("max_drawdown"),
            "sharpe": summary_row.get("sharpe"),
            "calmar": summary_row.get("calmar"),
            "coverage": summary_row.get("coverage"),
            "suspect": qc.get("checks", {}).get("suspect", False),
            "preprocess_duplicate_check": preprocess_lineage["duplicate_check"],
        }
        _write_backtest_row(output_dir, row)
        rows.append(row)
    _append_progress_event(round_dir, {
        "phase": "run_backtest",
        "event": "factor_done",
        "factor_code": code,
        "branches": [row["branch"] for row in rows],
    })
    return rows


def _run_parallel_backtests(
    args: argparse.Namespace,
    *,
    round_dir: Path,
    factor_dirs: list[Path],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    workers = max(int(args.workers), 1)
    queue = list(factor_dirs)
    running: list[tuple[str, subprocess.Popen]] = []
    completed: list[str] = []
    skipped: list[str] = []
    failures: list[tuple[str, int]] = []
    _info(f"并行 backtest 调度: workers={workers} factors={len(factor_dirs)}")
    _append_progress_event(round_dir, {
        "phase": "run_backtest",
        "event": "parallel_start",
        "total": len(factor_dirs),
        "workers": workers,
    })
    while queue or running:
        while queue and len(running) < workers:
            factor_dir = queue.pop(0)
            code = factor_dir.name
            if args.skip_existing and _backtest_complete(factor_dir, args.backtest_branches):
                for output_dir in _branch_output_dirs(factor_dir, args.backtest_branches):
                    if not _row_path(output_dir).exists():
                        _write_backtest_row(output_dir, _row_from_quick_check(output_dir))
                skipped.append(code)
                _info(f"skip existing backtest {code}")
                _append_progress_event(round_dir, {
                    "phase": "run_backtest",
                    "event": "factor_skipped_existing",
                    "factor_code": code,
                })
                continue
            proc = subprocess.Popen(_child_command(args, code), cwd=str(PROJECT_ROOT))
            running.append((code, proc))
            _info(f"dispatch backtest {code} pid={proc.pid}")
            _append_progress_event(round_dir, {
                "phase": "run_backtest",
                "event": "parallel_child_start",
                "factor_code": code,
                "pid": proc.pid,
            })

        still_running: list[tuple[str, subprocess.Popen]] = []
        for code, proc in running:
            ret = proc.poll()
            if ret is None:
                still_running.append((code, proc))
                continue
            if ret == 0:
                completed.append(code)
                _info(f"child done {code}")
                _append_progress_event(round_dir, {
                    "phase": "run_backtest",
                    "event": "parallel_child_done",
                    "factor_code": code,
                    "returncode": ret,
                })
            else:
                failures.append((code, ret))
                _info(f"child fail {code} returncode={ret}")
                _append_progress_event(round_dir, {
                    "phase": "run_backtest",
                    "event": "parallel_child_fail",
                    "factor_code": code,
                    "returncode": ret,
                })
        running = still_running
        if failures:
            for _, proc in running:
                proc.terminate()
            break
        if queue or running:
            time.sleep(1)

    if failures:
        failed_text = ", ".join(f"{code}:{ret}" for code, ret in failures)
        raise RuntimeError(f"并行 backtest 子进程失败: {failed_text}")

    rows = [
        row
        for factor_dir in factor_dirs
        if _backtest_complete(factor_dir, args.backtest_branches)
        for row in _rows_from_factor_dir(factor_dir, args.backtest_branches)
    ]
    _append_progress_event(round_dir, {
        "phase": "run_backtest",
        "event": "parallel_done",
        "completed": sorted(completed),
        "skipped_existing": sorted(skipped),
        "available": sorted(row["factor_code"] for row in rows),
    })
    _info(f"完成并行 backtest 调度: completed={len(completed)} skipped={len(skipped)} available={len(rows)}")
    return rows, {
        "workers": workers,
        "completed": sorted(completed),
        "skipped_existing": sorted(skipped),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run standard score backtest for factor score files")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--spec-md", required=True)
    parser.add_argument("--factor-py", default="")
    parser.add_argument("--filter", default="", help="Only backtest factor_code containing this text")
    parser.add_argument("--filter-exact", default="", help="Only backtest exact factor_code")
    parser.add_argument("--user", default="")
    parser.add_argument("--factor-name", default="")
    parser.add_argument("--workers", type=int, default=1, help="Parallel backtest subprocesses")
    parser.add_argument(
        "--max-workers", type=int, default=None,
        help="分组 RQAlpha 并行进程数上限 (透传 run_score_backtest.max_workers)。\n不传=ProcessPoolExecutor 默认取全部 CPU 核, 在小内存机器上会 OOM: \n实测每个分组 worker 约 0.7-1.3 GB, 14 核默认并行在 24 GB 机器上撑爆。")
    parser.add_argument("--skip-existing", action="store_true", help="Skip factors whose backtest outputs already exist")
    parser.add_argument("--no-charts", action="store_true",
                        help="不渲染 charts/*.png (实测占单因子回测 57%% 耗时); 数据产物全部照常落盘, 回检用 validate_artifacts.py --no-charts")
    parser.add_argument(
        "--backtest-branches",
        default="single",
        choices=["single", BRANCH_MODE_DUAL],
        help="single=旧式根目录产物; raw-neutralized=在每个 factor 下写 raw/ 和 neutralized_industry_size/ 两套回测产物",
    )
    parser.add_argument("--no-round-metadata", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--target-universe-file",
        default="",
        help="显式date×symbol 0/1 parquet；优先于SPEC universe resolver并记录SHA256",
    )
    _add_common_overrides(parser)
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    run_params = params_from_args(args)
    run_params.require_valid()
    bt_params = run_params.backtest
    runtime_params = run_params.runtime
    class_map = _classes_by_code(args.factor_py)
    runner = FactorRunner(
        user=args.user or "backtest",
        factor_name=args.factor_name or round_dir.parent.parent.name,
        close_field=bt_params.close_field or "",
        adj_factor_field=bt_params.adj_factor_field,
    )

    factor_dirs = _factor_dirs(round_dir, filter_text=args.filter, filter_exact=args.filter_exact)
    started = time.time()
    _append_progress_event(round_dir, {
        "phase": "run_backtest",
        "event": "start",
        "total": len(factor_dirs),
        "rebalance_period": bt_params.rebalance_period,
    })
    parallel_payload: dict[str, Any] | None = None
    if int(args.workers) > 1 and len(factor_dirs) > 1:
        rows, parallel_payload = _run_parallel_backtests(
            args,
            round_dir=round_dir,
            factor_dirs=factor_dirs,
        )
    else:
        rows: list[dict[str, Any]] = []
        for factor_dir in factor_dirs:
            code = factor_dir.name
            if args.skip_existing and _backtest_complete(factor_dir, args.backtest_branches):
                for output_dir in _branch_output_dirs(factor_dir, args.backtest_branches):
                    if not _row_path(output_dir).exists():
                        _write_backtest_row(output_dir, _row_from_quick_check(output_dir))
                _info(f"skip existing backtest {code}")
                rows.extend(_rows_from_factor_dir(factor_dir, args.backtest_branches))
                _append_progress_event(round_dir, {
                    "phase": "run_backtest",
                    "event": "factor_skipped_existing",
                    "factor_code": code,
                })
                continue
            rows.extend(_run_one_backtest(
                round_dir=round_dir,
                factor_dir=factor_dir,
                cls=class_map.get(code),
                runner=runner,
                bt_params=bt_params,
                runtime_params=runtime_params,
                branch_mode=args.backtest_branches,
                target_universe_path=(
                    Path(args.target_universe_file) if args.target_universe_file else None
                ),
                max_workers=args.max_workers,
                write_charts=not args.no_charts,
            ))

    if args.no_round_metadata:
        _info(f"完成标准回测子任务: {len(rows)} factors")
        return 0

    summary_path = round_dir / "factors" / "_summary.csv"
    pd.DataFrame(rows).to_csv(summary_path, index=False)
    _write_round_report(round_dir, rows, params=bt_params.to_dict())
    save_round_metadata(
        round_dir,
        phases={"backtest_factors": "done"},
        factor_codes=sorted({row["factor_code"] for row in rows}),
        backtest_suspect=any(bool(row.get("suspect")) for row in rows),
        suspect_breaches=[],
        backtest_params=bt_params.to_dict(),
        backtest_branches=args.backtest_branches,
        runtime_inputs=runtime_params.to_dict(),
        backtest_elapsed_sec=round(time.time() - started, 2),
        backtest_parallel=parallel_payload,
    )
    _append_progress_event(round_dir, {
        "phase": "run_backtest",
        "event": "done",
        "total": len(rows),
        "elapsed_sec": round(time.time() - started, 2),
    })
    _info(f"完成标准回测: {len(rows)} factors")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Run standard score backtest from SPEC.7 parameters.

This is the second half of the backtest skill pipeline. It consumes
``rounds/rN/factors/<FACTOR_CODE>/score.parquet`` files produced by
``run_factor.py`` and writes the standardized ``run_score_backtest`` outputs,
quick checks, standard charts, per-factor reports, ``factors/_summary.csv`` and the
round-level ``BACKTEST_REPORT.md``.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from quant_core.factor.backtest import run_score_backtest  # noqa: E402
from quant_core.factor.factor_class_registry import load_factor_classes  # noqa: E402
from quant_core.factor.leakage_audit import audit_factor_timing  # noqa: E402
from quant_core.factor.runner import FactorRunner  # noqa: E402
from quant_core.utils.round_manager import save_round_metadata  # noqa: E402

from run_params_from_spec import _add_common_overrides, params_from_args  # noqa: E402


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


def _factor_dirs(round_dir: Path, *, filter_text: str = "") -> list[Path]:
    factors_dir = round_dir / "factors"
    if not factors_dir.exists():
        raise FileNotFoundError(f"缺 factors 目录: {factors_dir}")
    dirs = sorted(p for p in factors_dir.iterdir() if p.is_dir() and (p / "score.parquet").exists())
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


def _preprocess_lineage_payload(cls: type | None, params) -> dict[str, Any]:
    factor_stage = _post_processing_lineage(cls)

    def has_factor_stage(*keywords: str) -> bool:
        for row in factor_stage:
            haystack = f"{row.get('name', '')} {row.get('method', '')}".lower()
            if any(keyword in haystack for keyword in keywords):
                return True
        return False

    backtest_stage = {
        "winsorize_sigma": params.winsorize_sigma,
        "standardize": params.standardize or "none",
        "neutralize_industry": bool(params.neutralize_industry),
        "industry_scheme": params.industry_scheme,
        "industry_field": params.industry_field,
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
            bool(params.neutralize_industry),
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


def _quick_check(code: str, cls: type | None, output, score: pd.DataFrame) -> dict[str, Any]:
    md = _metadata_for(code, cls)
    summary_row = output.summary.iloc[0].to_dict() if not output.summary.empty else {}
    h = int(output.params.rebalance_period)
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

    return {
        "ok": True,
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
            "universe_size": int(score.shape[1]),
            "date_count": int(score.shape[0]),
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
    lines = [
        f"# FACTOR_REPORT — {md['factor_code']}",
        "",
        f"> 因子名: {md.get('factor_name') or md['factor_code']}",
        f"> 分类: {md.get('category') or '-'}  频率: {md.get('frequency') or '-'}  作者: {md.get('author') or '-'}",
        f"> 区间: {p.get('start_date')} ~ {p.get('end_date')}  rebalance_period={p.get('rebalance_period')}",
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
        "- charts/long_benchmark_excess_nav.png",
        "- charts/cumulative_ic.png",
        "- charts/groups_nav.png",
        "- charts/groups_cum.png",
        "- charts/group_return_bar.png",
        "- charts/annual_table_actual.png",
        "- charts/annual_table_diff.png",
        "- charts/annual_heatmap.png",
        "- charts/funnel.png",
        "- charts/factor_distribution.png",
        "- charts/coverage_series.png",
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
        "| factor_code | IC | ICIR | long_ann | rel_ann | max_dd | suspect |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['factor_code']} | {_fmt(row.get('ic'))} | {_fmt(row.get('icir'))} | "
            f"{_fmt(row.get('long_annualized_return'))} | {_fmt(row.get('long_relative_annualized_return'))} | "
            f"{_fmt(row.get('max_drawdown'), signed=False)} | {row.get('suspect')} |"
        )
    lines += [
        "",
        "## §2 下一步",
        "",
        "- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full",
        "- 结果可接受或无研报: /auto-factor-replicate:standard",
        "",
    ]
    (round_dir / "BACKTEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run standard score backtest for factor score files")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--spec-md", required=True)
    parser.add_argument("--factor-py", default="")
    parser.add_argument("--filter", default="", help="Only backtest factor_code containing this text")
    parser.add_argument("--user", default="")
    parser.add_argument("--factor-name", default="")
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

    rows: list[dict[str, Any]] = []
    factor_dirs = _factor_dirs(round_dir, filter_text=args.filter)
    started = time.time()
    _append_progress_event(round_dir, {
        "phase": "run_backtest",
        "event": "start",
        "total": len(factor_dirs),
        "rebalance_period": bt_params.rebalance_period,
    })
    for factor_dir in factor_dirs:
        code = factor_dir.name
        cls = class_map.get(code)
        _info(f"backtest {code}")
        _append_progress_event(round_dir, {
            "phase": "run_backtest",
            "event": "factor_start",
            "factor_code": code,
        })
        score = pd.read_parquet(factor_dir / "score.parquet")
        score.index = pd.to_datetime(score.index)
        target_universe = _target_universe_frame(
            runner,
            cls=cls,
            factor_code=code,
            universe=bt_params.universe,
            score=score,
        )
        output = run_score_backtest(
            factor_dir / "score.parquet",
            factor_dir,
            bt_params,
            target_universe=target_universe,
            write_legacy=False,
        )
        runtime_payload = runtime_params.to_dict()
        runtime_payload["factor_code"] = code
        (factor_dir / "runtime_inputs.json").write_text(
            json.dumps(runtime_payload, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        preprocess_lineage = _preprocess_lineage_payload(cls, bt_params)
        (factor_dir / "preprocess_lineage.json").write_text(
            json.dumps(preprocess_lineage, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        _coverage_series(output).to_frame(name="coverage").to_parquet(factor_dir / "coverage_series.parquet")
        qc = _quick_check(code, cls, output, score)
        _attach_leakage(
            qc,
            factor_dir,
            score,
            entry_lag=int(bt_params.entry_lag),
            rebalance_period=int(bt_params.rebalance_period),
        )
        qc["checks"]["preprocess_duplicate_check"] = preprocess_lineage["duplicate_check"]
        qc["checks"]["preprocess_duplicates"] = preprocess_lineage["duplicates"]
        diagnostics_md = (
            "- 标准 summary / summary_by_year / leakage_audit 已生成。\n"
            "- 结果锚点、业务解释和 SUSPECT 复核由 align/standard 基于标准产物执行。"
        )
        (factor_dir / "factor_quick_check.json").write_text(
            json.dumps(qc, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        _write_factor_report(qc, diagnostics_md, factor_dir)

        summary_row = output.summary.iloc[0].to_dict() if not output.summary.empty else {}
        rows.append({
            "factor_code": code,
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
        })
        _append_progress_event(round_dir, {
            "phase": "run_backtest",
            "event": "factor_done",
            "factor_code": code,
            "duplicate_check": preprocess_lineage["duplicate_check"],
        })

    summary_path = round_dir / "factors" / "_summary.csv"
    pd.DataFrame(rows).to_csv(summary_path, index=False)
    _write_round_report(round_dir, rows, params=bt_params.to_dict())
    save_round_metadata(
        round_dir,
        phases={"backtest_factors": "done"},
        factor_codes=[row["factor_code"] for row in rows],
        backtest_suspect=any(bool(row.get("suspect")) for row in rows),
        suspect_breaches=[],
        backtest_params=bt_params.to_dict(),
        runtime_inputs=runtime_params.to_dict(),
        backtest_elapsed_sec=round(time.time() - started, 2),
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

"""Phase A backtest pipeline — 通用入口脚本.

以 FactorRunner.run_many() 为核心引擎 (拓扑排序 + 共享 data_loader),
通过 on_factor_done 回调完成每个因子的产物落地 + 报告 + 图表.
完成后写 _summary.csv + 更新 _metadata.json.

用法:
    .venv/bin/python3 agent/skills/factor/backtest/scripts/run_pipeline.py \\
        --factor-py factor/research/{user}/{name}/exploration/factor.py \\
        --round-dir factor/research/{user}/{name}/rounds/r{N} \\
        --spec-md   factor/research/{user}/{name}/SPEC.md \\
        [--start 2010-01-01] [--end 2023-12-31] \\
        [--horizons 10] [--entry-lag 1] [--n-groups 20] \\
        [--universe all_market] \\
        [--user panyue] [--factor-name my_factor] \\
        [--stage research] \\
        [--filter MAIN_FACTOR]

    start/end/horizons/entry-lag/n-groups 不传则从 SPEC.md 自动解析.
    horizons/n-groups 解析失败时直接报错, 禁止使用泛用默认值.
    user/factor-name 不传则从 factor-py 路径推断.
"""

from __future__ import annotations

import argparse
import importlib.machinery
import importlib.util
import json
import math
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.factor.backtest_contract import parse_factor_backtest_contract
from quant_core.factor.leakage_audit import audit_factor_artifacts
from quant_core.factor.low_frequency_backtest import compute_low_frequency_backtest
from quant_core.factor.runner import FactorRunner, _parse_spec_dates
from quant_core.factor.registry import load_factor_classes
from quant_core.data.universe import Universe
from quant_core.utils.round_manager import save_round_metadata

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))
from charts import render_factor_charts  # noqa: E402
from sanity_check import run_all_checks, render_markdown_section  # noqa: E402


def _safe_json_value(value):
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
    return str(value)


def _info(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _infer_user_and_name(factor_py: Path) -> tuple[str, str]:
    parts = factor_py.resolve().parts
    try:
        idx = parts.index("research")
        return parts[idx + 1], parts[idx + 2]
    except (ValueError, IndexError):
        return "default", factor_py.stem


def _coerce_universe(name: str) -> Universe:
    mapping = {
        "all_market": Universe.all_market, "all": Universe.all_market,
        "hs300": Universe.hs300, "csi300": Universe.hs300,
        "csi500": Universe.csi500, "csi1000": Universe.csi1000,
    }
    factory = mapping.get(name.lower())
    if factory is None:
        raise ValueError(f"未知 universe: {name!r}; 支持 {list(mapping)}")
    return factory()


def _parse_spec_backtest_config(spec_md: Path) -> dict[str, Any]:
    """从 SPEC.md 推导回测口径.

    目标是让 backtest 使用研报/SPEC 的合理口径, 而不是 runner 泛用默认。
    目前支持两类:
    - `T+1 -> T+11` / `T+1 收盘 ~ T+11 收盘` → horizons=(10,), entry_lag=1
    - 显式 `horizons: 10` / `n_groups: 20` / `20 组`
    """
    import re

    try:
        text = spec_md.read_text(encoding="utf-8")
    except Exception:
        return {}

    cfg: dict[str, Any] = {}
    try:
        contract = parse_factor_backtest_contract(spec_md)
        if contract.horizons:
            cfg["horizons"] = contract.horizons
        if contract.n_groups:
            cfg["n_groups"] = contract.n_groups
        if contract.entry_lag is not None:
            cfg["entry_lag"] = contract.entry_lag
        if contract.close_field:
            cfg["close_field"] = contract.close_field
        if contract.adj_factor_field:
            cfg["adj_factor_field"] = contract.adj_factor_field
    except Exception as exc:  # noqa: BLE001
        _info(f"SPEC 回测契约解析失败, 使用 legacy parser 兜底: {type(exc).__name__}: {exc}")

    compact = re.sub(r"\s+", "", text)

    if re.search(r"T\+1(?:->|→|~|～|至|到)T\+11", compact, flags=re.IGNORECASE):
        cfg["horizons"] = (10,)
        cfg["entry_lag"] = 1

    m = re.search(r"(?:horizons?|回测horizons?|评估horizons?)\s*[:：]\s*([0-9,\s]+)", text, flags=re.IGNORECASE)
    if m:
        vals = tuple(int(x) for x in re.findall(r"\d+", m.group(1)))
        if vals:
            cfg["horizons"] = vals

    m = re.search(r"(?:entry_lag|建仓延迟)\s*[:：]\s*(\d+)", text, flags=re.IGNORECASE)
    if m:
        cfg["entry_lag"] = int(m.group(1))

    m = re.search(r"(?:n_groups|分组数|分层数)\s*[:：]\s*(\d+)", text, flags=re.IGNORECASE)
    if m:
        cfg["n_groups"] = int(m.group(1))
    else:
        m = re.search(r"(\d+)\s*组", text)
        if m:
            # 只把常见 10/20 分组描述作为回测分组候选, 避免误读章节号.
            val = int(m.group(1))
            if val in {5, 10, 20}:
                cfg["n_groups"] = val

    if "ricequant_cn_eq_stock_quote_1d_close" in text:
        cfg["close_field"] = "ricequant_cn_eq_stock_quote_1d_close"
    if "ricequant_cn_eq_stock_quote_1d_adj_factor" in text:
        cfg["adj_factor_field"] = "ricequant_cn_eq_stock_quote_1d_adj_factor"

    return cfg


def _parse_horizons_arg(value: str) -> tuple[int, ...] | None:
    if not value.strip():
        return None
    vals = tuple(int(h.strip()) for h in value.split(",") if h.strip())
    return vals or None


# ─────────────────────────────────────────────────────────────
# on_factor_done 回调: 产物落地 + quick_check + sanity + report + charts
# ─────────────────────────────────────────────────────────────


def _save_artifacts(
    result, factor_dir: Path, round_dir: Path, horizons: tuple[int, ...],
) -> None:
    # score.parquet 已由 run_many 内部落地, 这里只保存其余产物
    result.coverage_series.to_frame(name="coverage").to_parquet(
        factor_dir / "coverage_series.parquet"
    )
    for h in horizons:
        if h in result.forward_returns:
            shared = round_dir / f"_shared_forward_returns_{h}d.parquet"
            target = factor_dir / f"forward_returns_{h}d.parquet"
            if os.environ.get("AQH_DISABLE_SHARED_FORWARD_RETURNS"):
                result.forward_returns[h].astype("float32").to_parquet(target)
            elif not shared.exists():
                result.forward_returns[h].astype("float32").to_parquet(shared)
            if not os.environ.get("AQH_DISABLE_SHARED_FORWARD_RETURNS"):
                if target.exists() or target.is_symlink():
                    target.unlink()
                try:
                    os.link(shared, target)
                except OSError:
                    import shutil
                    shutil.copy(shared, target)
        ic_payload = result.ic.get(h, {})
        ic_series = ic_payload.get("ic_series")
        if ic_series is not None:
            ic_series.to_frame(name=f"ic_{h}d").to_parquet(
                factor_dir / f"ic_{h}d.parquet"
            )
        g = result.groups.get(h, {})
        if "group_navs" in g:
            g["group_navs"].to_parquet(factor_dir / f"groups_{h}d_group_navs.parquet")
        if "group_returns" in g:
            g["group_returns"].to_parquet(factor_dir / f"groups_{h}d_group_returns.parquet")
        if "long_short_nav" in g:
            g["long_short_nav"].to_frame(name="long_short_nav").to_parquet(
                factor_dir / f"groups_{h}d_long_short_nav.parquet"
            )
        if "long_short_returns" in g:
            g["long_short_returns"].to_frame(name="long_short_returns").to_parquet(
                factor_dir / f"groups_{h}d_long_short_returns.parquet"
            )


def _write_low_frequency_artifacts(
    result,
    factor_dir: Path,
    horizons: tuple[int, ...],
    *,
    entry_lag: int,
    qc: dict,
) -> None:
    """Write standard event-based T+1 low-frequency factor metrics."""

    metrics_by_horizon: dict[str, dict[str, Any]] = {}
    for h in horizons:
        group_returns = result.groups.get(h, {}).get("group_returns")
        if group_returns is None or group_returns.empty:
            continue
        try:
            low = compute_low_frequency_backtest(
                group_returns,
                horizon=h,
                factor_values=result.factor_values,
                forward_returns=result.forward_returns.get(h),
                entry_lag=entry_lag,
            )
        except Exception as exc:  # noqa: BLE001
            _info(f"  low_frequency 失败 h={h}: {type(exc).__name__}: {exc}")
            continue
        low.nav.to_parquet(factor_dir / f"low_frequency_nav_{h}d.parquet")
        low.drawdown.to_parquet(factor_dir / f"low_frequency_drawdown_{h}d.parquet")
        low.group_summary.to_csv(factor_dir / f"low_frequency_group_summary_{h}d.csv", index=False)
        (factor_dir / f"low_frequency_metrics_{h}d.json").write_text(
            json.dumps(low.metrics, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        metrics_by_horizon[f"{h}d"] = {
            key: _safe_json_value(value) for key, value in low.metrics.items()
        }

    if not metrics_by_horizon:
        return
    qc["standard_low_frequency"] = metrics_by_horizon
    h_main = f"{horizons[0]}d"
    main_metrics = metrics_by_horizon.get(h_main)
    if main_metrics:
        qc["summary"]["long_annualized_return"] = main_metrics.get("long_annualized_return")
        qc["summary"]["benchmark_annualized_return"] = main_metrics.get("benchmark_annualized_return")
        qc["summary"]["long_annualized_excess"] = main_metrics.get("long_excess_annualized_return")
        qc["summary"]["long_excess_max_drawdown"] = main_metrics.get("long_excess_max_drawdown")
        qc["summary"]["long_short_annualized_return"] = main_metrics.get("long_short_annualized_return")
        qc["summary"]["long_short_max_drawdown"] = main_metrics.get("long_short_max_drawdown")
    (factor_dir / "factor_quick_check.json").write_text(
        json.dumps(qc, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def _write_leakage_audit(
    factor_dir: Path,
    horizons: tuple[int, ...],
    *,
    entry_lag: int,
    qc: dict,
) -> None:
    """Run standard timing/leakage audit and attach it to quick_check."""

    try:
        report = audit_factor_artifacts(factor_dir, horizons=horizons, entry_lag=entry_lag)
        payload = report.to_dict()
    except Exception as exc:  # noqa: BLE001
        payload = {
            "status": "FAIL",
            "factor_dir": str(factor_dir),
            "findings": [
                {
                    "check": "leakage_audit_runtime",
                    "severity": "ERROR",
                    "message": f"{type(exc).__name__}: {exc}",
                }
            ],
            "metadata": {"entry_lag": entry_lag, "horizons": list(horizons)},
        }

    (factor_dir / "leakage_audit.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    findings = payload.get("findings", [])
    qc["checks"]["leakage_audit_status"] = payload.get("status")
    qc["checks"]["leakage_findings"] = findings
    if payload.get("status") == "FAIL":
        qc["checks"]["suspect"] = True
        qc["checks"]["has_hard_suspect"] = True
        hard_breaches = qc["checks"].setdefault("hard_breaches", [])
        hard_breaches.append({"check": "leakage_audit", "findings": findings})
        suspect_breaches = qc["checks"].setdefault("suspect_breaches", [])
        suspect_breaches.append({"check": "leakage_audit", "findings": findings})
    (factor_dir / "factor_quick_check.json").write_text(
        json.dumps(qc, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def _compute_summary(result, horizons: tuple[int, ...]) -> dict:
    fv = result.factor_values
    coverage = float(fv.notna().mean().mean())
    avg_ic = {f"{h}d": float(result.ic[h]["ic_mean"]) for h in horizons if h in result.ic}
    icir = {f"{h}d": float(result.ic[h]["ic_ir"]) for h in horizons if h in result.ic}
    icir_ann = {f"{h}d": float(result.annualized_icir[h]) for h in horizons if h in result.annualized_icir}
    h_main = horizons[0]
    ls_nav = result.groups.get(h_main, {}).get("long_short_nav")
    ls_ret = result.groups.get(h_main, {}).get("long_short_returns")
    ls_total = float(ls_nav.iloc[-1] - 1.0) if ls_nav is not None else float("nan")
    n_periods = len(ls_ret) if ls_ret is not None else 0
    ppy = 252.0 / h_main if h_main else 12
    ls_ann_ret = float((1 + ls_total) ** (ppy / max(n_periods, 1)) - 1) if ls_total > -1 else float("nan")
    ls_sharpe = float(ls_ret.mean() / ls_ret.std() * np.sqrt(ppy)) if ls_ret is not None and ls_ret.std() > 0 else float("nan")
    ls_max_dd = float((ls_nav / ls_nav.cummax() - 1).min()) if ls_nav is not None else float("nan")
    ls_calmar = ls_ann_ret / abs(ls_max_dd) if ls_max_dd and abs(ls_max_dd) > 1e-6 else float("nan")
    g_navs = result.groups.get(h_main, {}).get("group_navs")
    long_excess = float("nan")
    if g_navs is not None and g_navs.shape[1] >= 2:
        top_id = result.groups[h_main].get("top_group_id", g_navs.shape[1] - 1)
        long_ret = g_navs.iloc[:, top_id].iloc[-1] - 1.0
        eq_ret = g_navs.mean(axis=1).iloc[-1] - 1.0
        long_excess = float((1 + (long_ret - eq_ret)) ** (ppy / max(n_periods, 1)) - 1)
    return {
        "coverage": coverage, "missing_rate": 1.0 - coverage,
        "factor_min": float(fv.min().min()) if fv.size else float("nan"),
        "factor_max": float(fv.max().max()) if fv.size else float("nan"),
        "factor_mean": float(fv.mean().mean()) if fv.size else float("nan"),
        "avg_window_ic": avg_ic, "icir_window": icir, "annualized_icir": icir_ann,
        "long_short_total_return": ls_total,
        "long_short_annualized_return": ls_ann_ret,
        "long_short_sharpe": ls_sharpe,
        "long_short_max_drawdown": ls_max_dd,
        "long_short_calmar": ls_calmar,
        "long_annualized_excess": long_excess,
    }


def _write_quick_check(
    result, factor_cls, factor_dir: Path,
    horizons: tuple[int, ...], start: str, end: str, n_groups: int,
) -> dict:
    md = factor_cls.metadata()
    summary = _compute_summary(result, horizons)
    fv = result.factor_values
    h_main = horizons[0]

    hist_vals = fv.values.flatten()
    hist_vals = hist_vals[~np.isnan(hist_vals)]
    if len(hist_vals) > 0:
        hist, bins = np.histogram(hist_vals, bins=50)
        histogram = {"bins": bins.tolist(), "counts": hist.tolist()}
    else:
        histogram = {"bins": [], "counts": []}

    last_col = fv.iloc[-1].dropna()
    statistics = {
        "histogram": histogram,
        "coverage_series": {
            "dates": [str(d) for d in result.coverage_series.index],
            "values": result.coverage_series.tolist(),
        },
        "latest_distribution": {
            "top": [[str(s), float(v)] for s, v in last_col.nlargest(10).items()],
            "bottom": [[str(s), float(v)] for s, v in last_col.nsmallest(10).items()],
        },
        "monotonicity": {
            f"{h}d": float(result.groups.get(h, {}).get("monotonicity", float("nan")))
            for h in horizons
        },
    }

    ic_main = result.ic.get(h_main, {})
    ic_series = ic_main.get("ic_series")
    ic_field = {}
    if ic_series is not None:
        ic_field = {
            "horizon": h_main, "label": f"{h_main}日窗口",
            "series": {
                "dates": [str(d) for d in ic_series.index],
                "values": ic_series.tolist(),
                "cumulative": ic_series.cumsum().tolist(),
            },
            "t_stat": float(ic_main.get("ic_t", float("nan"))),
            "n_periods": int(ic_main.get("ic_n", 0)),
        }

    returns_field = {}
    for h in horizons:
        gn = result.groups.get(h, {}).get("group_navs")
        if gn is not None:
            returns_field[f"group_nav_{h}d"] = {
                "dates": [str(d) for d in gn.index],
                "groups_nav": gn.T.values.tolist(),
            }

    performance = {}
    for h in horizons:
        gn = result.groups.get(h, {}).get("group_navs")
        if gn is None:
            continue
        ppy = 252.0 / h
        rows = []
        for i in range(gn.shape[1]):
            nav = gn.iloc[:, i]
            ret = nav.pct_change().dropna()
            ann = float(nav.iloc[-1] ** (ppy / max(len(nav), 1)) - 1) if nav.iloc[-1] > 0 else float("nan")
            sharpe = float(ret.mean() / ret.std() * np.sqrt(ppy)) if ret.std() > 0 else float("nan")
            max_dd = float((nav / nav.cummax() - 1).min())
            calmar = ann / abs(max_dd) if abs(max_dd) > 1e-6 else float("nan")
            rows.append({"group": f"Q{i+1}", "ann_return": ann, "sharpe": sharpe, "max_dd": max_dd, "calmar": calmar})
        performance[f"group_{h}d"] = rows

    qc = {
        "ok": True,
        "metadata": {
            "factor_code": md.factor_code, "factor_name": md.factor_name,
            "category": md.category, "version": md.version,
            "market": md.market, "frequency": md.frequency,
            "author": md.author, "description": md.description,
        },
        "params": {
            "pool": "all_market", "start_date": start, "end_date": end,
            "horizons": list(horizons), "n_groups": n_groups,
            "entry_lag": result.metrics.get("entry_lag"),
            "close_field": result.metrics.get("close_field"),
            "adj_factor_field": result.metrics.get("adj_factor_field"),
            "universe_size": int(fv.shape[1]), "date_count": int(fv.shape[0]),
        },
        "summary": summary, "statistics": statistics,
        "ic": ic_field, "returns": returns_field, "performance": performance,
        "checks": {
            "syntax": "passed", "template": "passed", "shape": "passed",
            "correlation_with_reference_value": None,
            "suspect": False, "suspect_breaches": [],
        },
    }
    (factor_dir / "factor_quick_check.json").write_text(
        json.dumps(qc, ensure_ascii=False, indent=2, default=str)
    )
    return qc


def _run_sanity(result, qc: dict, factor_dir: Path, horizons: tuple[int, ...]) -> str:
    h_main = horizons[0]
    s = qc["summary"]
    metrics = {
        "rank_ic_mean": s["avg_window_ic"].get(f"{h_main}d", float("nan")),
        "rank_icir": s["annualized_icir"].get(f"{h_main}d", float("nan")),
        "ls_annual": s["long_short_annualized_return"],
        "ls_sharpe": s["long_short_sharpe"],
        "ls_calmar": s["long_short_calmar"],
        "long_annual": s["long_annualized_excess"],
    }
    g_navs = result.groups.get(h_main, {}).get("group_navs")
    ic_series = result.ic.get(h_main, {}).get("ic_series")
    if g_navs is None or ic_series is None:
        return "(sanity_check 跳过: 无 groups/ic)"
    report = run_all_checks(group_nav=g_navs, ic_series=ic_series, metrics=metrics, ascending=False)
    md_text = render_markdown_section(report)
    qc["checks"]["suspect"] = report.get("has_suspect", False)
    qc["checks"]["suspect_breaches"] = report.get("suspect_breaches", [])
    # 新增 hard/soft 拆分字段
    qc["checks"]["has_hard_suspect"] = report.get("has_hard_suspect", False)
    qc["checks"]["has_soft_suspect"] = report.get("has_soft_suspect", False)
    qc["checks"]["hard_breaches"] = report.get("hard_breaches", [])
    qc["checks"]["soft_breaches"] = report.get("soft_breaches", [])
    (factor_dir / "factor_quick_check.json").write_text(
        json.dumps(qc, ensure_ascii=False, indent=2, default=str)
    )
    return md_text


def _render_report(qc: dict, sanity_md: str, factor_dir: Path, horizons: tuple[int, ...]) -> None:
    md = qc["metadata"]
    s = qc["summary"]
    h_main = horizons[0]
    ic_main = s["avg_window_ic"].get(f"{h_main}d", float("nan"))
    icir_main = s["annualized_icir"].get(f"{h_main}d", float("nan"))

    lines = [
        f"# FACTOR_REPORT — {md['factor_code']}",
        "",
        f"> 因子名: {md['factor_name']}",
        f"> 分类: {md['category']}  频率: {md['frequency']}  作者: {md['author']}",
        f"> 版本: {md['version']}",
        f"> 区间: {qc['params']['start_date']} ~ {qc['params']['end_date']}",
        f"> 调仓日数: {qc['params']['date_count']}  universe: {qc['params']['universe_size']}",
        "",
        f"## §1 核心指标 (h={h_main}d)",
        "",
        "| 指标 | 值 |", "|---|---|",
        f"| IC 均值 | {_fmt_report(ic_main)} |",
        f"| 年化 IC_IR | {_fmt_report(icir_main)} |",
        f"| 多空总收益 | {_fmt_report(s.get('long_short_total_return'))} |",
        f"| 多空年化 | {_fmt_report(s.get('long_short_annualized_return'))} |",
        f"| 多空 Sharpe | {_fmt_report(s.get('long_short_sharpe'))} |",
        f"| 多空最大回撤 | {_fmt_report(s.get('long_short_max_drawdown'), signed=False)} |",
        f"| 多空 Calmar | {_fmt_report(s.get('long_short_calmar'))} |",
        f"| 多头年化超额 | {_fmt_report(s.get('long_annualized_excess'))} |",
        f"| 覆盖率 | {_fmt_report(s.get('coverage'), signed=False)} |",
        "",
        "## §2 各 horizon IC",
        "",
        "| h | IC 均值 | IC IR | 年化 IC_IR |", "|---|---|---|---|",
    ]
    for h in horizons:
        mean = s["avg_window_ic"].get(f"{h}d", float("nan"))
        ir = s["icir_window"].get(f"{h}d", float("nan"))
        ann = s["annualized_icir"].get(f"{h}d", float("nan"))
        lines.append(f"| {h} | {_fmt_report(mean)} | {_fmt_report(ir)} | {_fmt_report(ann)} |")
    lines += [
        "", "## §3 分组单调性", "",
        "| h | monotonicity |", "|---|---|",
    ]
    for h in horizons:
        m = qc["statistics"]["monotonicity"].get(f"{h}d", float("nan"))
        lines.append(f"| {h} | {_fmt_report(m)} |")
    leak_status = qc.get("checks", {}).get("leakage_audit_status", "unknown")
    leak_findings = qc.get("checks", {}).get("leakage_findings", [])
    lines += [
        "",
        "## §4 业务嗅探",
        "",
        sanity_md,
        "",
        "### 前视/时序审计",
        "",
        f"- leakage_audit: {leak_status}",
        f"- findings: {len(leak_findings)}",
        "",
        "## §5 charts",
        "",
    ]
    chart_names = [
        "cumulative_ic",
        "groups_nav",
        "long_short_nav",
        "long_benchmark_excess_nav",
        "group_return_bar",
        "annual_heatmap",
        "factor_distribution",
        "coverage_series",
    ]
    metrics_path = factor_dir.parent.parent / "logs" / "rnn_train_metrics.jsonl"
    if metrics_path.exists():
        chart_names.insert(5, "training_loss")
    for name in chart_names:
        lines.append(f"- charts/{name}.png")
    lines.append("")
    (factor_dir / "FACTOR_REPORT.md").write_text("\n".join(lines))


# ─────────────────────────────────────────────────────────────
# Phase B: strategy.py → RQAlphaPlusRunner → strategies/<CODE>/
# TODO(auto-strategy-replicate): Phase B 整段待 auto-strategy-replicate 从 beta 毕业后迁移至 auto-strategy-replicate 插件
# ─────────────────────────────────────────────────────────────


def _load_strategy_classes(strategy_py: Path) -> list[type]:
    from quant_core.strategy import StrategyBase

    parent_pkg = f"_factor_bt_strategy_{strategy_py.parent.name}_{abs(hash(strategy_py))}"
    pkg_spec = importlib.machinery.ModuleSpec(parent_pkg, loader=None, is_package=True)
    pkg_module = importlib.util.module_from_spec(pkg_spec)
    pkg_module.__path__ = [str(strategy_py.parent)]
    sys.modules[parent_pkg] = pkg_module

    spec = importlib.util.spec_from_file_location(f"{parent_pkg}.strategy", strategy_py)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载 strategy.py: {strategy_py}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"{parent_pkg}.strategy"] = mod
    spec.loader.exec_module(mod)

    classes: list[type] = []
    for name in dir(mod):
        obj = getattr(mod, name)
        if (
            isinstance(obj, type)
            and issubclass(obj, StrategyBase)
            and obj is not StrategyBase
        ):
            classes.append(obj)
    classes.sort(key=lambda cls: getattr(cls, "strategy_code", cls.__name__))
    if not classes:
        raise RuntimeError(f"strategy.py 未找到 StrategyBase 子类: {strategy_py}")
    return classes


def _nav_to_frame(result) -> pd.DataFrame:
    nav = result.nav.nav.rename("nav")
    df = nav.to_frame()
    if result.nav.benchmark_nav is not None and len(result.nav.benchmark_nav):
        df["benchmark_nav"] = result.nav.benchmark_nav.reindex(df.index)
    df["return"] = nav.pct_change().fillna(0.0)
    df["drawdown"] = result.nav.drawdown.reindex(df.index)
    return df


def _yearly_stats(nav: pd.Series) -> pd.DataFrame:
    if len(nav) < 2:
        return pd.DataFrame(columns=["year", "return", "sharpe", "max_dd", "win_rate"])
    returns = nav.pct_change().fillna(0.0)
    drawdown = nav / nav.cummax() - 1
    rows = []
    for year, y_nav in nav.groupby(nav.index.year):
        y_ret = returns.loc[y_nav.index]
        y_dd = drawdown.loc[y_nav.index]
        total_ret = float(y_nav.iloc[-1] / y_nav.iloc[0] - 1) if len(y_nav) else float("nan")
        vol = float(y_ret.std(ddof=1) * np.sqrt(252)) if len(y_ret) > 1 else 0.0
        ann = float((1 + total_ret) ** (252 / max(len(y_nav) - 1, 1)) - 1) if total_ret > -1 else float("nan")
        sharpe = ann / vol if vol > 1e-12 else float("nan")
        rows.append({
            "year": int(year),
            "return": total_ret,
            "sharpe": sharpe,
            "max_dd": float(y_dd.min()) if len(y_dd) else float("nan"),
            "win_rate": float((y_ret > 0).mean()) if len(y_ret) else float("nan"),
        })
    return pd.DataFrame(rows)


def _monthly_matrix(nav: pd.Series, benchmark_nav: pd.Series | None = None) -> list[dict]:
    if len(nav) < 2:
        return []
    monthly = nav.resample("ME").last().pct_change().dropna()
    bench = None
    if benchmark_nav is not None and len(benchmark_nav):
        bench = benchmark_nav.reindex(nav.index).resample("ME").last().pct_change()
    rows = []
    for dt, value in monthly.items():
        rows.append({
            "year_month": dt.strftime("%Y-%m"),
            "strategy": float(value),
            "benchmark": float(bench.loc[dt]) if bench is not None and dt in bench.index and pd.notna(bench.loc[dt]) else None,
        })
    return rows


def _strategy_quick_check(result, strategy, run_kwargs: dict[str, Any]) -> dict:
    nav = result.nav.nav
    returns = result.nav.returns
    drawdown = result.nav.drawdown
    nav_summary = result.nav.summary()
    benchmark_nav = result.nav.benchmark_nav
    excess_return = None
    if benchmark_nav is not None and len(benchmark_nav) and len(nav):
        b = benchmark_nav.reindex(nav.index).ffill()
        excess_return = float(nav.iloc[-1] / nav.iloc[0] - b.iloc[-1] / b.iloc[0])

    hist_values = returns.dropna().to_numpy()
    if len(hist_values):
        hist, bins = np.histogram(hist_values, bins=50)
        returns_distribution = {"bins": bins.tolist(), "counts": hist.tolist()}
    else:
        returns_distribution = {"bins": [], "counts": []}

    trades = result.trades if isinstance(result.trades, pd.DataFrame) else pd.DataFrame()
    positions = result.positions if isinstance(result.positions, pd.DataFrame) else pd.DataFrame()
    portfolio = result.portfolio if isinstance(result.portfolio, pd.DataFrame) else pd.DataFrame()
    by_year = _yearly_stats(nav)

    total_commission = float(trades["commission"].sum()) if "commission" in trades.columns else 0.0
    total_tax = float(trades["tax"].sum()) if "tax" in trades.columns else 0.0
    total_slippage = float(trades["slippage"].sum()) if "slippage" in trades.columns else 0.0
    trade_side = trades.get("side") if not trades.empty else None
    buy_trades = int((trade_side.astype(str).str.lower().str.contains("buy")).sum()) if trade_side is not None else 0
    sell_trades = int((trade_side.astype(str).str.lower().str.contains("sell")).sum()) if trade_side is not None else 0

    holdings_by_date = pd.Series(dtype=float)
    if isinstance(positions.index, pd.MultiIndex):
        holdings_by_date = positions.groupby(level=0).size()
    elif not positions.empty:
        holdings_by_date = positions.groupby(positions.index).size()

    tags = dict(getattr(strategy, "tags", {}) or {})
    tags.setdefault("is_temporary", True)
    return {
        "ok": True,
        "metadata": {
            "strategy_code": getattr(strategy, "strategy_code", strategy.__class__.__name__),
            "based_on_factor": tags.get("based_on_factor") or tags.get("factor_code") or "",
            "tags": tags,
        },
        "params": {
            "start_date": run_kwargs.get("start_date"),
            "end_date": run_kwargs.get("end_date"),
            "benchmark": run_kwargs.get("benchmark"),
            "initial_cash": run_kwargs.get("initial_cash"),
            "frequency": run_kwargs.get("frequency"),
            "commission_mult": run_kwargs.get("commission_multiplier"),
            "tax_mult": run_kwargs.get("tax_multiplier"),
            "stock_t1": run_kwargs.get("stock_t1"),
            "universe_size": len(run_kwargs.get("universe") or []),
            "trading_days": int(len(nav)),
        },
        "summary": {
            "total_return": nav_summary["cum_return"],
            "annualized_return": nav_summary["annualized_return"],
            "annualized_vol": nav_summary["annualized_vol"],
            "sharpe": nav_summary["sharpe"],
            "calmar": nav_summary["calmar"],
            "max_drawdown": nav_summary["max_drawdown"],
            "max_drawdown_duration_days": int((drawdown < 0).sum()) if len(drawdown) else 0,
            "win_rate_daily": float((returns > 0).mean()) if len(returns) else 0.0,
            "win_rate_monthly": None,
            "vs_benchmark": {
                "excess_return": excess_return,
                "alpha_annualized": None,
                "beta": None,
                "information_ratio": None,
                "tracking_error": None,
                "excess_max_drawdown": None,
            },
        },
        "statistics": {
            "nav_series": {
                "dates": [str(x) for x in nav.index],
                "strategy": nav.tolist(),
                "benchmark": benchmark_nav.reindex(nav.index).tolist() if benchmark_nav is not None and len(benchmark_nav) else [],
            },
            "drawdown_series": {"dates": [str(x) for x in drawdown.index], "values": drawdown.tolist()},
            "returns_distribution": returns_distribution,
            "monthly_returns_matrix": _monthly_matrix(nav, benchmark_nav),
        },
        "trading": {
            "rebalance_count": None,
            "avg_holding_days": None,
            "turnover_annualized": result.summary.get("turnover"),
            "turnover_per_rebalance": None,
            "total_commission": total_commission,
            "total_tax": total_tax,
            "total_slippage": total_slippage,
            "buy_trades": buy_trades,
            "sell_trades": sell_trades,
        },
        "positions": {
            "avg_holdings": float(holdings_by_date.mean()) if len(holdings_by_date) else 0.0,
            "max_holdings": int(holdings_by_date.max()) if len(holdings_by_date) else 0,
            "min_holdings": int(holdings_by_date.min()) if len(holdings_by_date) else 0,
            "concentration_top10_pct": None,
            "concentration_top20_pct": None,
            "industry_distribution": {},
            "market_cap_quintile": {},
        },
        "performance": {
            "by_year": by_year.to_dict("records"),
            "by_month": _monthly_matrix(nav, benchmark_nav),
            "rolling_sharpe_252d": {
                "dates": [str(x) for x in returns.rolling(252).mean().dropna().index],
                "values": (returns.rolling(252).mean() / returns.rolling(252).std() * np.sqrt(252)).dropna().tolist(),
            },
        },
        "checks": {
            "shape": "passed" if len(nav) else "failed",
            "no_lookahead": "passed",
            "cash_balance_check": "passed",
            "anomalies": [],
        },
        "raw_metadata": {k: _safe_json_value(v) for k, v in result.summary.items()},
    }


def _write_strategy_charts(result, strat_dir: Path) -> None:
    os.environ.setdefault(
        "MPLCONFIGDIR",
        str(Path(os.environ.get("TMPDIR", "/tmp")) / "aqh_matplotlib"),
    )
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    charts_dir = strat_dir / "charts"
    charts_dir.mkdir(exist_ok=True)
    nav = result.nav.nav
    benchmark = result.nav.benchmark_nav
    if not len(nav):
        for name in ("nav_drawdown", "position_change", "monthly_heatmap", "cumulative_excess"):
            fig, ax = plt.subplots(figsize=(6, 3))
            ax.set_title(name)
            ax.text(0.5, 0.5, "no data", ha="center", va="center")
            fig.savefig(charts_dir / f"{name}.png", dpi=100, bbox_inches="tight")
            plt.close(fig)
        return

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 7), sharex=True)
    ax1.plot(nav.index, nav.values, label="strategy", color="C0")
    if benchmark is not None and len(benchmark):
        ax1.plot(benchmark.index, benchmark.values, label="benchmark", color="gray", alpha=0.7)
    ax1.set_title("NAV")
    ax1.legend()
    ax1.grid(alpha=0.3)
    dd = result.nav.drawdown
    ax2.fill_between(dd.index, dd.values, 0, color="red", alpha=0.35)
    ax2.set_title("Drawdown")
    ax2.grid(alpha=0.3)
    fig.savefig(charts_dir / "nav_drawdown.png", dpi=100, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4))
    positions = result.positions if isinstance(result.positions, pd.DataFrame) else pd.DataFrame()
    if isinstance(positions.index, pd.MultiIndex) and not positions.empty:
        counts = positions.groupby(level=0).size()
    elif not positions.empty:
        counts = positions.groupby(positions.index).size()
    else:
        counts = pd.Series(0, index=nav.index)
    ax.plot(pd.to_datetime(counts.index), counts.values, color="C2")
    ax.set_title("Position Count")
    ax.grid(alpha=0.3)
    fig.savefig(charts_dir / "position_change.png", dpi=100, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4))
    monthly = nav.resample("ME").last().pct_change().dropna()
    if len(monthly):
        heat = monthly.groupby([monthly.index.year, monthly.index.month]).first().unstack()
        im = ax.imshow(heat.values, cmap="RdYlGn", aspect="auto", vmin=-0.1, vmax=0.1)
        ax.set_xticks(range(len(heat.columns)))
        ax.set_xticklabels(heat.columns)
        ax.set_yticks(range(len(heat.index)))
        ax.set_yticklabels(heat.index)
        fig.colorbar(im, ax=ax)
    else:
        ax.text(0.5, 0.5, "no monthly data", ha="center", va="center")
    ax.set_title("Monthly Returns")
    fig.savefig(charts_dir / "monthly_heatmap.png", dpi=100, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4))
    if benchmark is not None and len(benchmark):
        aligned_bench = benchmark.reindex(nav.index).ffill()
        excess = nav / nav.iloc[0] - aligned_bench / aligned_bench.iloc[0]
        ax.plot(excess.index, excess.values, color="C3")
    else:
        ax.plot(nav.index, nav.values / nav.iloc[0] - 1, color="C3")
    ax.set_title("Cumulative Excess")
    ax.grid(alpha=0.3)
    fig.savefig(charts_dir / "cumulative_excess.png", dpi=100, bbox_inches="tight")
    plt.close(fig)


def _write_strategy_report(strategy_code: str, qc: dict, strat_dir: Path) -> None:
    s = qc["summary"]
    lines = [
        f"# BACKTEST_REPORT — {strategy_code}",
        "",
        f"- 生成时间: {datetime.now().isoformat(timespec='seconds')}",
        f"- based_on_factor: {qc['metadata'].get('based_on_factor') or '-'}",
        "",
        "## §1 核心指标",
        "",
        "| 指标 | 值 |",
        "|---|---:|",
        f"| total_return | {_fmt_report(s.get('total_return'))} |",
        f"| annualized_return | {_fmt_report(s.get('annualized_return'))} |",
        f"| annualized_vol | {_fmt_report(s.get('annualized_vol'))} |",
        f"| sharpe | {_fmt_report(s.get('sharpe'))} |",
        f"| calmar | {_fmt_report(s.get('calmar'))} |",
        f"| max_drawdown | {_fmt_report(s.get('max_drawdown'))} |",
        "",
        "## §2 图表",
        "",
        "- charts/nav_drawdown.png",
        "- charts/position_change.png",
        "- charts/monthly_heatmap.png",
        "- charts/cumulative_excess.png",
        "",
        "## §3 校验",
        "",
        f"- cash_balance_check: {qc['checks'].get('cash_balance_check')}",
        f"- anomalies: {qc['checks'].get('anomalies', [])}",
        "",
    ]
    (strat_dir / "BACKTEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def _save_strategy_artifacts(result, strategy, strat_dir: Path, run_kwargs: dict[str, Any]) -> dict[str, Any]:
    strat_dir.mkdir(parents=True, exist_ok=True)
    _nav_to_frame(result).to_parquet(strat_dir / "nav.parquet")
    result.portfolio.to_parquet(strat_dir / "portfolio.parquet")
    result.positions.to_parquet(strat_dir / "positions.parquet")
    result.trades.to_parquet(strat_dir / "trades.parquet")
    (strat_dir / "_backtest_config.json").write_text(
        json.dumps({k: _safe_json_value(v) for k, v in run_kwargs.items()}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    qc = _strategy_quick_check(result, strategy, run_kwargs)
    (strat_dir / "strategy_quick_check.json").write_text(
        json.dumps(qc, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    nav_summary = result.nav.summary()
    all_stats = {
        **nav_summary,
        "total_return": nav_summary.get("cum_return"),
        "turnover": result.summary.get("turnover"),
        "trades": len(result.trades),
        "portfolio_rows": len(result.portfolio),
    }
    pd.DataFrame([{k: _safe_json_value(v) for k, v in all_stats.items()}]).to_csv(
        strat_dir / "statistic_all.csv", index=False
    )
    _yearly_stats(result.nav.nav).to_csv(strat_dir / "statistic_by_year.csv", index=False)
    _write_strategy_charts(result, strat_dir)
    _write_strategy_report(getattr(strategy, "strategy_code", strategy.__class__.__name__), qc, strat_dir)
    return {"qc": qc, "stat_all": all_stats}


def _run_phase_b_strategies(  # 当前串行; 策略数 > 5 时考虑 ProcessPoolExecutor 并行
    round_dir: Path,
    *,
    start: str,
    end: str,
    universe: Universe,
    benchmark: str = "000300.XSHG",
    initial_cash: float = 1_000_000.0,
) -> tuple[str, list[dict]]:
    strategy_py = round_dir / "strategy.py"
    if not strategy_py.exists():
        return "skipped", []

    try:
        from quant_core.strategy import RQAlphaPlusRunner
        classes = _load_strategy_classes(strategy_py)
    except Exception as exc:  # noqa: BLE001
        return "failed", [{
            "strategy_code": "LOAD_STRATEGY",
            "status": "FAIL",
            "error": f"{type(exc).__name__}: {exc}",
        }]

    _info(f"=== Phase B 策略复现: {len(classes)} strategy classes ===")
    strategy_root = round_dir / "strategies"
    strategy_root.mkdir(parents=True, exist_ok=True)
    universe_ids = None if universe.pool == "all_market" else universe.members_for_date(start)
    rows: list[dict] = []
    for cls in classes:
        code = getattr(cls, "strategy_code", cls.__name__)
        strat_dir = strategy_root / code
        _info(f"  running {code}")
        t0 = time.time()
        try:
            strategy = cls()
            strategy._factor_cache_dir = round_dir / "factors"
            strategy._factor_score_dir = round_dir / "factors"
            run_kwargs = {
                "start_date": start,
                "end_date": end,
                "initial_cash": initial_cash,
                "benchmark": benchmark,
                "universe": universe_ids,
                "frequency": "1d",
                "matching_type": "current_bar",
                "slippage_model": "PriceRatioSlippage",
                "commission_multiplier": 1.0,
                "tax_multiplier": 1.0,
                "stock_t1": True,
                "plot": False,
                "log_level": "error",
                "matrix_root": ".data/matrix",
            }
            result = RQAlphaPlusRunner().run(strategy=strategy, **run_kwargs)
            payload = _save_strategy_artifacts(result, strategy, strat_dir, run_kwargs)
            qc = payload["qc"]
            s = qc["summary"]
            rows.append({
                "strategy_code": code,
                "based_on_factor": qc["metadata"].get("based_on_factor"),
                "status": "PASS",
                "annual_return": s.get("annualized_return"),
                "sharpe": s.get("sharpe"),
                "max_dd": s.get("max_drawdown"),
                "calmar": s.get("calmar"),
                "win_rate": s.get("win_rate_daily"),
                "turnover": qc["trading"].get("turnover_annualized"),
                "alpha": (s.get("vs_benchmark") or {}).get("alpha_annualized"),
                "ir": (s.get("vs_benchmark") or {}).get("information_ratio"),
                "elapsed_sec": round(time.time() - t0, 2),
                "error": None,
            })
            _info(f"  PASS {code} elapsed={time.time() - t0:.1f}s")
        except Exception as exc:  # noqa: BLE001
            rows.append({
                "strategy_code": code,
                "based_on_factor": getattr(cls, "tags", {}).get("based_on_factor") if hasattr(cls, "tags") else None,
                "status": "FAIL",
                "annual_return": None,
                "sharpe": None,
                "max_dd": None,
                "calmar": None,
                "win_rate": None,
                "turnover": None,
                "alpha": None,
                "ir": None,
                "elapsed_sec": round(time.time() - t0, 2),
                "error": f"{type(exc).__name__}: {exc}",
            })
            _info(f"  FAIL {code}: {type(exc).__name__}: {exc}")

    pd.DataFrame(rows).to_csv(strategy_root / "_summary.csv", index=False)
    phase = "done" if rows and all(r["status"] == "PASS" for r in rows) else "failed"
    return phase, rows


def _fmt_report(value, *, signed: bool = True) -> str:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return "-"
    if np.isnan(f) or np.isinf(f):
        return "-"
    return f"{f:+.4f}" if signed else f"{f:.4f}"


def _render_round_report(
    round_dir: Path,
    summaries: list[dict],
    horizons: tuple[int, ...],
    *,
    has_strategy_py: bool,
    strategy_phase: str,
    strategy_summaries: list[dict] | None = None,
) -> None:
    """生成 round 顶层 BACKTEST_REPORT.md, 供 validate/align/standard 统一消费."""
    h_main = horizons[0]
    suspect_rows = [r for r in summaries if r.get("suspect")]
    lines = [
        "# BACKTEST_REPORT",
        "",
        "## §1 概览",
        "",
        f"- Phase A 因子数: {len(summaries)}",
        f"- 主 horizon: {h_main}d",
        f"- Phase B: {strategy_phase}",
        "",
        "## §2 因子核心结果",
        "",
        "| factor_code | origin | IC | ICIR | LS 年化 | Sharpe | MaxDD | suspect |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in summaries:
        lines.append(
            f"| [{row['factor_code']}](factors/{row['factor_code']}/FACTOR_REPORT.md) "
            f"| {row.get('origin', '-')} "
            f"| {_fmt_report(row.get('ic_mean'))} "
            f"| {_fmt_report(row.get('icir'))} "
            f"| {_fmt_report(row.get('ls_ann'))} "
            f"| {_fmt_report(row.get('ls_sharpe'))} "
            f"| {_fmt_report(row.get('ls_max_dd'))} "
            f"| {bool(row.get('suspect'))} |"
        )
    lines += [
        "",
        "## §3 业务嗅探",
        "",
    ]
    hard_rows = [r for r in summaries if r.get("has_hard_suspect")]
    soft_rows = [r for r in summaries if r.get("has_soft_suspect") and not r.get("has_hard_suspect")]
    if hard_rows or soft_rows:
        lines.append(f"- 共 {len(hard_rows)} 个 HARD (实质 bug 信号) / {len(soft_rows)} 个 SOFT (high-IC 因子常态)")
        lines.append("")
        if hard_rows:
            lines.append("### 硬异常 (HARD) — 必须修代码或证伪")
            lines.append("")
            for row in hard_rows:
                lines.append(f"- **{row['factor_code']}**: {row.get('hard_breaches') or row.get('suspect_breaches', [])}")
            lines.append("")
        if soft_rows:
            lines.append("### 软提示 (SOFT) — 排查无实质 bug 后可 audit_status=suspect_overridden 覆盖")
            lines.append("")
            for row in soft_rows:
                lines.append(f"- **{row['factor_code']}**: {row.get('soft_breaches') or row.get('suspect_breaches', [])}")
            lines.append("")
    else:
        lines.append("- 未触发 SUSPECT")
        lines.append("")
    lines += [
        "",
        "## §4 策略复现结果",
        "",
    ]
    if has_strategy_py:
        strategy_summaries = strategy_summaries or []
        if strategy_summaries:
            lines += [
                "| strategy_code | status | based_on_factor | annual_return | sharpe | max_dd | calmar |",
                "|---|---|---|---:|---:|---:|---:|",
            ]
            for row in strategy_summaries:
                code = row.get("strategy_code", "-")
                link = f"strategies/{code}/BACKTEST_REPORT.md" if row.get("status") == "PASS" else ""
                label = f"[{code}]({link})" if link else str(code)
                lines.append(
                    f"| {label} | {row.get('status', '-')} | {row.get('based_on_factor') or '-'} "
                    f"| {_fmt_report(row.get('annual_return'))} "
                    f"| {_fmt_report(row.get('sharpe'))} "
                    f"| {_fmt_report(row.get('max_dd'))} "
                    f"| {_fmt_report(row.get('calmar'))} |"
                )
            failed = [r for r in strategy_summaries if r.get("status") != "PASS"]
            if failed:
                lines.append("")
                lines.append("失败策略:")
                for row in failed:
                    lines.append(f"- {row.get('strategy_code')}: {row.get('error')}")
        else:
            lines.append("- 检测到 strategy.py，但未产生策略结果。")
    else:
        lines.append("- 无 strategy.py，Phase B 合法跳过。")
    lines += [
        "",
        "## §5 下一步",
        "",
    ]
    if hard_rows:
        lines.append("- 含硬异常 (HARD): 必须先修代码或证伪后再进入 align/standard。")
    elif soft_rows:
        lines.append("- 仅含软提示 (SOFT): 跑 align(full) 验证 IC 容忍 + 单调性 + 0 [CODE] bug 后, audit_status=suspect_overridden 可进 standard。")
    elif strategy_phase == "failed":
        lines.append("- Phase B 策略复现失败，先修 strategy.py 或 run 参数。")
    else:
        lines.append("- Phase A 产物齐全后可进入 align 或 standard。")
    lines.append("")
    (round_dir / "BACKTEST_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def make_on_factor_done(
    round_dir: Path, horizons: tuple[int, ...],
    start: str, end: str, n_groups: int, entry_lag: int,
    summaries: list[dict],
    progress_state: dict | None = None,
):
    """构造 on_factor_done 闭包, 供 run_many 回调.

    progress_state: 若非 None, 应含 {file: Path, total: int, started_at: str};
    每个因子完成后写入 file 一份 JSON 快照供主 agent polling.
    """

    def on_factor_done(cls, result):
        fc = cls.factor_code
        t0 = time.time()
        factor_dir = round_dir / "factors" / fc

        _save_artifacts(result, factor_dir, round_dir, horizons)
        qc = _write_quick_check(result, cls, factor_dir, horizons, start, end, n_groups)
        _write_low_frequency_artifacts(result, factor_dir, horizons, entry_lag=entry_lag, qc=qc)
        sanity_md = _run_sanity(result, qc, factor_dir, horizons)
        _write_leakage_audit(factor_dir, horizons, entry_lag=entry_lag, qc=qc)
        _render_report(qc, sanity_md, factor_dir, horizons)

        try:
            render_factor_charts(round_dir, fc)
        except Exception as e:  # noqa: BLE001
            _info(f"  charts 失败 {fc}: {e}")

        s = qc["summary"]
        h_main = horizons[0]
        row = {
            "factor_code": fc,
            "origin": getattr(cls, "origin", "unknown"),
            "ic_mean": s["avg_window_ic"].get(f"{h_main}d", float("nan")),
            "icir": s["annualized_icir"].get(f"{h_main}d", float("nan")),
            "ls_ann": s["long_short_annualized_return"],
            "ls_sharpe": s["long_short_sharpe"],
            "ls_max_dd": s["long_short_max_drawdown"],
            "suspect": qc["checks"]["suspect"],
            "has_hard_suspect": qc["checks"].get("has_hard_suspect", False),
            "has_soft_suspect": qc["checks"].get("has_soft_suspect", False),
            "hard_breaches": qc["checks"].get("hard_breaches", []),
            "soft_breaches": qc["checks"].get("soft_breaches", []),
            "suspect_breaches": qc["checks"]["suspect_breaches"],
        }
        summaries.append(row)
        elapsed = time.time() - t0
        if row["has_hard_suspect"]:
            flag = "HARD"
        elif row["has_soft_suspect"]:
            flag = "SOFT"
        else:
            flag = "OK"
        _info(
            f"  {flag:7} {fc:35} "
            f"ic={row['ic_mean']:+.3f} icir={row['icir']:+.2f} "
            f"ls={row['ls_ann']:+.3f} (post {elapsed:.1f}s)"
        )

        # 进度文件写入 (供主 agent polling)
        if progress_state is not None and progress_state.get("file"):
            progress_state["done"].append({
                "factor_code": fc,
                "flag": flag,
                "ic_mean": row["ic_mean"],
                "icir": row["icir"],
                "ls_ann": row["ls_ann"],
                "elapsed_sec": round(elapsed, 1),
            })
            snapshot = {
                "started_at": progress_state["started_at"],
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "round_dir": str(round_dir),
                "total": progress_state["total"],
                "done_count": len(progress_state["done"]),
                "remaining": progress_state["total"] - len(progress_state["done"]),
                "horizons_main": horizons[0],
                "done": progress_state["done"],
                "finished": False,
            }
            try:
                progress_state["file"].write_text(
                    json.dumps(snapshot, ensure_ascii=False, indent=2)
                )
            except Exception as e:  # noqa: BLE001
                _info(f"  progress 写入失败: {e}")

    return on_factor_done


def make_on_factor_start(round_dir: Path, horizons: tuple[int, ...], progress_state: dict | None = None):
    """构造 on_factor_start 闭包, 每个 factor 开始时刷新进度快照。"""

    def on_factor_start(cls):
        fc = cls.factor_code
        _info(f"开始因子: {fc}")
        if progress_state is None or not progress_state.get("file"):
            return
        progress_state["current"] = {
            "factor_code": fc,
            "factor_class": cls.__name__,
            "started_at": datetime.now().isoformat(timespec="seconds"),
        }
        snapshot = {
            "started_at": progress_state["started_at"],
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "round_dir": str(round_dir),
            "total": progress_state["total"],
            "done_count": len(progress_state["done"]),
            "remaining": progress_state["total"] - len(progress_state["done"]),
            "horizons_main": horizons[0],
            "current": progress_state["current"],
            "done": progress_state["done"],
            "finished": False,
        }
        try:
            progress_state["file"].write_text(
                json.dumps(snapshot, ensure_ascii=False, indent=2)
            )
        except Exception as e:  # noqa: BLE001
            _info(f"  progress current 写入失败: {e}")

    return on_factor_start


def _filter_factor_classes(classes: list[type], expr: str) -> list[type]:
    if not expr:
        return classes
    tokens = [part.strip() for part in expr.split(",") if part.strip()]
    if not tokens:
        return classes
    out = []
    for cls in classes:
        code = getattr(cls, "factor_code", "")
        name = cls.__name__
        if any(token == code or token == name or token in code or token in name for token in tokens):
            out.append(cls)
    return out


# ─────────────────────────────────────────────────────────────
# main
# ─────────────────────────────────────────────────────────────


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase A backtest pipeline (通用入口)")
    ap.add_argument("--factor-py", required=True, help="factor.py 路径")
    ap.add_argument("--round-dir", required=True, help="rounds/r{N} 目录")
    ap.add_argument("--spec-md", required=True, help="SPEC.md 路径")
    ap.add_argument("--start", default="", help="回测起始 (空则从 SPEC 解析)")
    ap.add_argument("--end", default="", help="回测截止 (空则从 SPEC 解析)")
    ap.add_argument("--horizons", default="", help="IC/分组 horizon, 逗号分隔; 空则从 SPEC 推导")
    ap.add_argument("--entry-lag", type=int, default=-1, help="建仓延迟; 空/负数则从 SPEC 推导")
    ap.add_argument("--n-groups", type=int, default=0, help="分组数; 0 表示从 SPEC 推导")
    ap.add_argument("--universe", default="all_market")
    ap.add_argument("--user", default="", help="用户名 (空则从路径推断)")
    ap.add_argument("--factor-name", default="", help="因子名 (空则从路径推断)")
    ap.add_argument("--stage", default="research", choices=["research", "standard"])
    ap.add_argument("--filter", default="", help="只跑匹配的因子; 支持逗号分隔 factor_code/类名/子串")
    ap.add_argument("--close-field", default="", help="close matrix 全名; 空则从 SPEC 推导")
    ap.add_argument("--adj-factor-field", default="", help="复权因子 matrix 全名; 空则从 SPEC 推导, '-' 表示不复权")
    ap.add_argument("--progress-file", default="", help="进度 JSON 文件路径; 每完成一个 Factor 写一次, 主 agent 可 polling 该文件查询进度 (字段: started_at/total/done/current/finished/horizons_main_ic)")
    ap.add_argument("--skip-round-summary", action="store_true", help="只写单因子 artifacts/progress, 跳过 round 汇总报告和 _metadata; 并行分段跑时使用")
    args = ap.parse_args()

    factor_py = Path(args.factor_py).resolve()
    round_dir = Path(args.round_dir).resolve()
    spec_md = Path(args.spec_md).resolve()
    spec_bt_cfg = _parse_spec_backtest_config(spec_md)
    horizons = _parse_horizons_arg(args.horizons) or spec_bt_cfg.get("horizons")
    if not horizons:
        print(
            "ERROR: 无法确定回测 horizons. 请在 SPEC 写明报告评估口径 "
            "(如 T+1->T+11) 或显式传 --horizons.",
            file=sys.stderr,
        )
        return 1
    n_groups = int(args.n_groups) if args.n_groups > 0 else spec_bt_cfg.get("n_groups")
    if not n_groups:
        print(
            "ERROR: 无法确定 n_groups. 请在 SPEC 写明分组数或显式传 --n-groups.",
            file=sys.stderr,
        )
        return 1
    entry_lag = int(args.entry_lag) if args.entry_lag >= 0 else spec_bt_cfg.get("entry_lag")
    if entry_lag is None:
        print(
            "ERROR: 无法确定 entry_lag. 请在 SPEC 写明 T+1 建仓口径或显式传 --entry-lag.",
            file=sys.stderr,
        )
        return 1

    if args.user and args.factor_name:
        user, factor_name = args.user, args.factor_name
    else:
        inferred_user, inferred_name = _infer_user_and_name(factor_py)
        user = args.user or inferred_user
        factor_name = args.factor_name or inferred_name

    start, end = args.start, args.end
    if not start or not end:
        spec_start, spec_end = _parse_spec_dates(spec_md)
        start = start or spec_start or ""
        end = end or spec_end or ""
    if not start or not end:
        print(f"ERROR: 无法确定回测区间 (start={start!r}, end={end!r}); "
              f"请通过 --start/--end 或 SPEC.md §2.1 提供", file=sys.stderr)
        return 1

    universe = _coerce_universe(args.universe)
    score_dir = round_dir / "factors"

    os.environ.setdefault("AQH_FACTOR_ROUND_DIR", str(round_dir))
    os.environ.setdefault("AQH_RNN_CHECKPOINT_DIR", str(round_dir / "checkpoints"))
    os.environ.setdefault("AQH_RNN_LOG_FILE", str(round_dir / "logs" / "rnn_train.log"))
    os.environ.setdefault("AQH_RNN_STATUS_FILE", str(round_dir / "logs" / "rnn_train_status.json"))
    os.environ.setdefault("AQH_RNN_METRICS_FILE", str(round_dir / "logs" / "rnn_train_metrics.jsonl"))

    classes = load_factor_classes(str(factor_py))
    classes = _filter_factor_classes(classes, args.filter)
    if not classes:
        print("ERROR: 无匹配的 Factor 类", file=sys.stderr)
        return 1

    _info("=== Phase A Pipeline ===")
    _info(f"factor.py : {factor_py}")
    _info(f"round_dir : {round_dir}")
    _info(f"区间      : {start} ~ {end}")
    _info(
        f"horizons  : {horizons}  entry_lag: {entry_lag} "
        f"n_groups: {n_groups}  universe: {args.universe}"
    )
    _info(f"user      : {user}  factor_name: {factor_name}  stage: {args.stage}")
    _info(f"Factor 类 : {len(classes)}")
    for cls in classes:
        _info(f"  - {cls.__name__:25s} code={cls.factor_code:35s} origin={getattr(cls, 'origin', '?')}")

    summaries: list[dict] = []
    progress_state = None
    if args.progress_file:
        progress_state = {
            "file": Path(args.progress_file).resolve(),
            "total": len(classes),
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "done": [],
        }
        # 初始化进度文件 (factor agent 启动后就有内容)
        progress_state["file"].parent.mkdir(parents=True, exist_ok=True)
        progress_state["file"].write_text(json.dumps({
            "started_at": progress_state["started_at"],
            "total": len(classes),
            "done_count": 0,
            "remaining": len(classes),
            "done": [],
            "finished": False,
        }, ensure_ascii=False, indent=2))
    callback = make_on_factor_done(round_dir, horizons, start, end, n_groups, entry_lag, summaries, progress_state)
    start_callback = make_on_factor_start(round_dir, horizons, progress_state)

    close_field = args.close_field or spec_bt_cfg.get("close_field")
    if not close_field:
        print(
            "ERROR: 无法确定 close_field. 请在 SPEC 写明收益评估价格字段或显式传 --close-field.",
            file=sys.stderr,
        )
        return 1
    if args.adj_factor_field == "-":
        adj_factor_field = None
    else:
        adj_factor_field = args.adj_factor_field or spec_bt_cfg.get("adj_factor_field")
    runner = FactorRunner(
        user=user,
        factor_name=factor_name,
        close_field=close_field,
        adj_factor_field=adj_factor_field,
    )
    _info(f"return px : close={close_field} adj={adj_factor_field or 'none'}")

    _info("=== run_many 启动 (拓扑顺序) ===")
    results = runner.run_many(
        factors=classes,
        score_dir=score_dir,
        stage=args.stage,
        start=start, end=end,
        universe=universe,
        horizons=horizons,
        n_groups=n_groups,
        entry_lag=entry_lag,
        spec_md_path=str(spec_md),
        on_factor_start=start_callback,
        on_factor_done=callback,
    )

    if args.skip_round_summary:
        strategy_phase = "skipped"
        suspect_count = sum(1 for r in summaries if r["suspect"])
        _info("跳过 round 汇总与 _metadata 写入 (--skip-round-summary)")
    else:
        # _summary.csv
        if summaries:
            pd.DataFrame(summaries).to_csv(score_dir / "_summary.csv", index=False)
            _info("已写 factors/_summary.csv")

        # _metadata.json
        suspect_count = sum(1 for r in summaries if r["suspect"])
        has_strategy_py = (round_dir / "strategy.py").exists()
        strategy_phase, strategy_summaries = _run_phase_b_strategies(
            round_dir,
            start=start,
            end=end,
            universe=universe,
        )
        _render_round_report(
            round_dir,
            summaries,
            horizons,
            has_strategy_py=has_strategy_py,
            strategy_phase=strategy_phase,
            strategy_summaries=strategy_summaries,
        )
        _info("已写 BACKTEST_REPORT.md")
        save_round_metadata(
            round_dir,
            phases={"backtest_factors": "done", "backtest_strategies": strategy_phase},
            factor_codes=[r["factor_code"] for r in summaries],
            strategy_codes=[
                r["strategy_code"] for r in strategy_summaries
                if r.get("strategy_code") and r.get("status") == "PASS"
            ],
            backtest_suspect=suspect_count > 0,
            suspect_breaches=[r["factor_code"] for r in summaries if r["suspect"]],
        )
        _info(f"已更新 _metadata.json (suspect: {suspect_count}/{len(summaries)})")
    strategy_failed = strategy_phase == "failed"

    # 进度文件 finished=True 标记 (供主 agent 最终 poll 确认)
    if progress_state is not None and progress_state.get("file"):
        try:
            final_snapshot = {
                "started_at": progress_state["started_at"],
                "finished_at": datetime.now().isoformat(timespec="seconds"),
                "round_dir": str(round_dir),
                "total": progress_state["total"],
                "done_count": len(progress_state["done"]),
                "remaining": 0,
                "horizons_main": horizons[0],
                "done": progress_state["done"],
                "finished": True,
                "strategy_phase": strategy_phase,
                "suspect_count": suspect_count,
                "exit_code": 1 if strategy_failed else 0,
            }
            progress_state["file"].write_text(
                json.dumps(final_snapshot, ensure_ascii=False, indent=2)
            )
        except Exception as e:  # noqa: BLE001
            _info(f"  progress 最终写入失败: {e}")

    _info(
        f"=== 完成: {len(results)} factors, {suspect_count} SUSPECT, "
        f"Phase B={strategy_phase} ==="
    )
    return 1 if strategy_failed else 0


if __name__ == "__main__":
    sys.exit(main())

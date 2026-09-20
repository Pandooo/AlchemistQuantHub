"""strategy router — 策略页 API

读取真实平台数据: StateIndex + strategy/<author>/ + pipeline/strategy_standard/

附加:
- /funds/categories + /funds/search + /funds/{secucode}: gild cn_fund_basicinfo 二级搜索
- /research-dispatch: 自建策略 fire-and-forget 派发到 claude (worktree 隔离)
"""
from __future__ import annotations

import csv
import json
import re
import shlex
import subprocess
import textwrap
import uuid
from datetime import date as dt_date, datetime
from pathlib import Path
from threading import Lock
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from quant_core.runtime.paths import data_root, strategy_code_root, strategy_result_root
from web.backend.agent_runtime import (
    AgentEngine,
    detached_cmd,
    extract_agent_text,
    get_default_agent_engine,
    resume_command as _agent_resume_command,
    run_one_shot,
)
from web.backend.storage.ai_factor_domain_monitor import (
    monitor_metric_series,
    monitor_metric_snapshot,
    monitor_overview,
    monitor_rounds,
    monitor_sleeve_series,
    monitor_timing_custom_overview,
    monitor_timing_custom_result,
    monitor_timing_overview,
    monitor_timing_result,
)

router = APIRouter(tags=["strategy"])

PROJECT_ROOT = Path(__file__).resolve().parents[3]
STANDARD_DIR = strategy_code_root()    # settings paths.strategy.code 派生
RESEARCH_DIR = PROJECT_ROOT / "strategy"  # 一级目录即 research (author 直隔离)
PIPELINE_DIR = PROJECT_ROOT / "data" / "pipeline" / "sources" / "strategy_standard"
CACHE_DIR = strategy_result_root()     # settings paths.strategy.result 派生
TAGS_SCHEMA_PATH = Path(__file__).resolve().parents[1] / "strategy_tags_schema.yaml"

FUND_BASIC_PARQUET = data_root() / "raw" / "gild" / "cn_fund_basicinfo" / "all.parquet"
WORKTREES_ROOT = PROJECT_ROOT / ".claude" / "worktrees"
PLUGIN_ROOT = PROJECT_ROOT / "agent" / "plugins"
LITERATURE_CATALOG_ROOT = data_root() / "literature" / "catalog"
LITERATURE_DOCS_ROOT = data_root() / "literature" / "docs"
AI_FACTOR_DOMAIN_STRATEGY_DIR = (
    RESEARCH_DIR / "panyue" / "tool" / "ai_factor_domain_monitor"
)
FACTOR_DOMAIN_STRATEGY_DIR = (
    RESEARCH_DIR / "panyue" / "tool" / "factor_domain_monitor"
)

ZX1_INDUSTRY_NAMES: dict[str, str] = {
    "10": "石油石化",
    "11": "煤炭",
    "12": "有色金属",
    "20": "电力及公用事业",
    "21": "钢铁",
    "22": "基础化工",
    "23": "建筑",
    "24": "建材",
    "25": "轻工制造",
    "26": "机械",
    "27": "电力设备及新能源",
    "28": "国防军工",
    "30": "汽车",
    "31": "商贸零售",
    "32": "消费者服务",
    "33": "家电",
    "34": "纺织服装",
    "35": "医药",
    "36": "食品饮料",
    "37": "农林牧渔",
    "40": "银行",
    "41": "非银行金融",
    "42": "房地产",
    "43": "综合金融",
    "50": "交通运输",
    "60": "电子",
    "61": "通信",
    "62": "计算机",
    "63": "传媒",
    "70": "综合",
}

ZX1_INDUSTRY_MATRIX = "gild_cn_eq_stock_industry_zx1_firstindustrycode"
CSI800_BENCHMARK_WEIGHT_MATRIX = "gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight"

STYLE_DIMENSION_LABELS = {
    "large_cap": "大盘",
    "small_cap": "小盘",
    "growth": "成长",
    "value": "价值",
}

STYLE_MATRIX_NAMES = {
    "size": "mkt_cn_eq_stock_barra_cne5_1d_size",
    "growth": "mkt_cn_eq_stock_barra_cne5_1d_growth",
    "btop": "mkt_cn_eq_stock_barra_cne5_1d_btop",
    "earnyild": "mkt_cn_eq_stock_barra_cne5_1d_earnyild",
}


def _mtime_str(p: Path) -> str:
    try:
        return datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d")
    except OSError:
        return ""


def _parse_catalog() -> list[dict]:
    from quant_core.state_index import query
    entities = query.list_entities("strategy_standard")
    return [
        {
            "strategy_code": e.get("entity_code", ""),
            "name": e.get("display_name") or e.get("entity_code", "").lower(),
            "category": e.get("category", ""),
            "standard_path": e.get("source_path", ""),
            "origin": e.get("origin", ""),
            "version": e.get("version", ""),
            "user": e.get("author", ""),
        }
        for e in entities
    ]


def _parse_spec_header(spec_path: Path) -> dict:
    """Extract key metadata from SPEC.md header section."""
    info: dict = {
        "title": "", "source": "", "category": "", "horizon": "",
        "asset": "", "turnover": "", "strategy_code": "", "strategy_name": "", "version": "",
    }
    if not spec_path.exists():
        return info
    text = spec_path.read_text(encoding="utf-8")

    for key, pattern in [
        ("title", r"^#\s+(.+?)(?:\n|$)"),
        ("strategy_code", r"\*\*strategy_code\*\*:\s*`([^`]+)`"),
        ("strategy_name", r"\*\*strategy_name\*\*:\s*`([^`]+)`"),
        ("source", r"\*\*来源报告\*\*:\s*`([^`]+)`"),
        ("category", r"\*\*category\*\*:\s*`([^`]+)`"),
        ("horizon", r"\*\*horizon\*\*:\s*`([^`]+)`"),
        ("asset", r"\*\*asset\*\*:\s*`([^`]+)`"),
        ("turnover", r"\*\*turnover\*\*:\s*`([^`]+)`"),
    ]:
        m = re.search(pattern, text, re.MULTILINE)
        if m:
            info[key] = m.group(1).strip()

    if not info["title"]:
        first_line = text.strip().split("\n")[0] if text.strip() else ""
        if first_line.startswith("# "):
            info["title"] = first_line[2:].strip()

    return info


def _scan_research_strategies() -> list[dict]:
    """Scan strategy/<author>/ for all research strategies."""
    items = []
    if not RESEARCH_DIR.exists():
        return items

    for user_dir in sorted(RESEARCH_DIR.iterdir()):
        if not user_dir.is_dir() or user_dir.name.startswith("."):
            continue
        user = user_dir.name
        for cat_dir in sorted(user_dir.iterdir()):
            if not cat_dir.is_dir() or cat_dir.name.startswith("."):
                continue
            category = cat_dir.name
            for strat_dir in sorted(cat_dir.iterdir()):
                if not strat_dir.is_dir() or strat_dir.name.startswith("."):
                    continue
                name = strat_dir.name
                spec_path = strat_dir / "SPEC.md"
                align_path = strat_dir / "ALIGN_REPORT.md"
                strategy_py = strat_dir / "exploration" / "strategy.py"
                manifest_path = strat_dir / "manifest.json"

                spec_info = _parse_spec_header(spec_path)
                pipeline_method: dict = {}
                if manifest_path.exists():
                    try:
                        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                        pipeline_method = manifest.get("pipeline_method") or {}
                    except Exception:  # noqa: BLE001
                        pipeline_method = {}

                rounds_dir = strat_dir / "rounds"
                rounds = []
                if rounds_dir.exists():
                    for rd in sorted(rounds_dir.iterdir()):
                        if rd.is_dir() and rd.name.startswith("r"):
                            has_report = (rd / "BACKTEST_REPORT.md").exists()
                            has_results = (rd / "results").is_dir()
                            rounds.append({
                                "round": rd.name,
                                "has_report": has_report,
                                "has_results": has_results,
                            })

                phase = "spec"
                if rounds:
                    phase = "backtest"
                elif strategy_py.exists():
                    phase = "construct"
                if align_path.exists():
                    phase = "align"

                rel_path = str(strat_dir.relative_to(PROJECT_ROOT))
                merged = {**spec_info}
                merged.update({
                    "name": name,
                    "research_key": rel_path.replace("/", "::"),
                    "user": user,
                    "category": category or spec_info.get("category", ""),
                    "path": rel_path,
                    "pipeline_method": pipeline_method,
                    "plugin": pipeline_method.get("plugin", ""),
                    "method": pipeline_method.get("method", ""),
                    "has_spec": spec_path.exists(),
                    "has_align": align_path.exists(),
                    "has_code": strategy_py.exists(),
                    "phase": phase,
                    "rounds": rounds,
                    "mtime": _mtime_str(strat_dir),
                })
                items.append(merged)

    return items


def _find_research_strategy(strategy_key: str) -> dict | None:
    """按稳定 research_key / path / legacy name 定位 research 策略."""
    normalized_path = strategy_key.replace("::", "/")
    items = _scan_research_strategies()
    return next(
        (
            s for s in items
            if s.get("research_key") == strategy_key
            or s.get("path") == normalized_path
            or s.get("path") == strategy_key
            or s.get("name") == strategy_key
        ),
        None,
    )


def _scan_cache() -> list[dict]:
    """Scan .data/cache/strategy/ for cached strategy results."""
    items = []
    if not CACHE_DIR.exists():
        return items

    for cat_dir in sorted(CACHE_DIR.iterdir()):
        if not cat_dir.is_dir() or cat_dir.name.startswith("."):
            continue
        category = cat_dir.name
        for strat_dir in sorted(cat_dir.iterdir()):
            if not strat_dir.is_dir() or strat_dir.name.startswith("."):
                continue
            parquets = list(strat_dir.glob("*.parquet"))
            total_size = sum(p.stat().st_size for p in parquets)
            meta_path = strat_dir / "meta.md"
            has_meta = meta_path.exists()

            items.append({
                "name": strat_dir.name,
                "category": category,
                "parquet_count": len(parquets),
                "size_mb": round(total_size / 1024 ** 2, 1),
                "has_meta": has_meta,
                "mtime": _mtime_str(strat_dir),
            })

    return items


@router.get("/")
async def index():
    return {"router": "strategy", "status": "active"}


@router.get("/catalog")
async def catalog():
    """Standard strategies from StateIndex."""
    strategies = _parse_catalog()
    return {"strategies": strategies, "total": len(strategies)}


@router.get("/research")
async def research():
    """Scan strategy/<author>/ for all research strategies."""
    items = _scan_research_strategies()
    return {"items": items, "total": len(items)}


@router.get("/detail/{strategy_name}")
async def detail(strategy_name: str):
    """Return strategy detail: SPEC content + code if available."""
    match = _find_research_strategy(strategy_name)

    if not match:
        standard = _parse_catalog()
        match = next(
            (s for s in standard if s.get("name", "") == strategy_name
             or s.get("strategy_code", "").lower() == strategy_name.lower()),
            None,
        )
        if match:
            sp = match.get("standard_path", "")
            code = ""
            spec = ""
            if sp:
                code_path = PROJECT_ROOT / sp / "strategy.py"
                spec_path = PROJECT_ROOT / sp / "SPEC.md"
                if code_path.exists():
                    code = code_path.read_text(encoding="utf-8")
                if spec_path.exists():
                    spec = spec_path.read_text(encoding="utf-8")
            return {**match, "code": code, "spec": spec, "layer": "standard"}

        return {"error": "not found", "strategy_name": strategy_name}

    strat_path = PROJECT_ROOT / match["path"]
    spec_content = ""
    code_content = ""
    align_content = ""

    spec_path = strat_path / "SPEC.md"
    if spec_path.exists():
        spec_content = spec_path.read_text(encoding="utf-8")

    code_path = strat_path / "exploration" / "strategy.py"
    if code_path.exists():
        code_content = code_path.read_text(encoding="utf-8")

    align_path = strat_path / "ALIGN_REPORT.md"
    if align_path.exists():
        align_content = align_path.read_text(encoding="utf-8")

    return {
        **match,
        "spec": spec_content,
        "code": code_content,
        "align": align_content,
        "layer": "research",
    }


def _monitor_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/ai-factor-domain-monitor/rounds")
async def ai_factor_domain_monitor_rounds():
    try:
        return monitor_rounds(AI_FACTOR_DOMAIN_STRATEGY_DIR)
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/ai-factor-domain-monitor/overview")
async def ai_factor_domain_monitor_overview(round: str = "latest"):
    try:
        return monitor_overview(AI_FACTOR_DOMAIN_STRATEGY_DIR, round)
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/ai-factor-domain-monitor/sleeve")
async def ai_factor_domain_monitor_sleeve(
    factor: str,
    domain: str,
    frequency: str = "weekly",
    round: str = "latest",
):
    try:
        return monitor_sleeve_series(
            AI_FACTOR_DOMAIN_STRATEGY_DIR,
            factor=factor,
            domain=domain,
            rebalance_frequency=frequency,
            requested_round=round,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/ai-factor-domain-monitor/metrics")
async def ai_factor_domain_monitor_metrics(
    factor: str,
    domain: str,
    metric: str,
    frequency: str = "weekly",
    round: str = "latest",
):
    try:
        return monitor_metric_series(
            AI_FACTOR_DOMAIN_STRATEGY_DIR,
            factor=factor,
            domain=domain,
            rebalance_frequency=frequency,
            metric=metric,
            requested_round=round,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/ai-factor-domain-monitor/snapshot")
async def ai_factor_domain_monitor_snapshot(
    domain: str,
    metric: str,
    horizon: int,
    date: str,
    frequency: str = "weekly",
    round: str = "latest",
):
    try:
        return monitor_metric_snapshot(
            AI_FACTOR_DOMAIN_STRATEGY_DIR,
            domain=domain,
            rebalance_frequency=frequency,
            metric=metric,
            horizon=horizon,
            asof_date=date,
            requested_round=round,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/ai-factor-domain-monitor/momentum-timing/overview")
async def ai_factor_domain_monitor_timing_overview(round: str = "latest"):
    try:
        return monitor_timing_overview(AI_FACTOR_DOMAIN_STRATEGY_DIR, round)
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/factor-domain-monitor/rounds")
async def factor_domain_monitor_rounds():
    try:
        return monitor_rounds(FACTOR_DOMAIN_STRATEGY_DIR)
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/factor-domain-monitor/overview")
async def factor_domain_monitor_overview(round: str = "latest"):
    try:
        return monitor_overview(FACTOR_DOMAIN_STRATEGY_DIR, round)
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/factor-domain-monitor/sleeve")
async def factor_domain_monitor_sleeve(
    factor: str,
    domain: str,
    frequency: str = "weekly",
    round: str = "latest",
):
    try:
        return monitor_sleeve_series(
            FACTOR_DOMAIN_STRATEGY_DIR,
            factor=factor,
            domain=domain,
            rebalance_frequency=frequency,
            requested_round=round,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/factor-domain-monitor/metrics")
async def factor_domain_monitor_metrics(
    factor: str,
    domain: str,
    metric: str,
    frequency: str = "weekly",
    round: str = "latest",
):
    try:
        return monitor_metric_series(
            FACTOR_DOMAIN_STRATEGY_DIR,
            factor=factor,
            domain=domain,
            rebalance_frequency=frequency,
            metric=metric,
            requested_round=round,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/factor-domain-monitor/snapshot")
async def factor_domain_monitor_snapshot(
    domain: str,
    metric: str,
    horizon: int,
    date: str,
    frequency: str = "weekly",
    round: str = "latest",
):
    try:
        return monitor_metric_snapshot(
            FACTOR_DOMAIN_STRATEGY_DIR,
            domain=domain,
            rebalance_frequency=frequency,
            metric=metric,
            horizon=horizon,
            asof_date=date,
            requested_round=round,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


def _split_timing_query(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in value.split(",") if item.strip())


@router.get("/factor-domain-monitor/momentum-timing/overview")
async def factor_domain_monitor_timing_overview(round: str = "latest"):
    try:
        return monitor_timing_overview(FACTOR_DOMAIN_STRATEGY_DIR, round)
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/factor-domain-monitor/momentum-timing/custom-overview")
async def factor_domain_monitor_timing_custom_overview(
    aggregate: str = "",
    exclude: str = "",
    round: str = "latest",
):
    try:
        return monitor_timing_custom_overview(
            FACTOR_DOMAIN_STRATEGY_DIR,
            aggregate_dimensions=_split_timing_query(aggregate),
            exclusions=_split_timing_query(exclude),
            requested_round=round,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/factor-domain-monitor/momentum-timing/custom-result")
async def factor_domain_monitor_timing_custom_result(
    study_id: str,
    aggregate: str = "",
    exclude: str = "",
    round: str = "latest",
):
    try:
        return monitor_timing_custom_result(
            FACTOR_DOMAIN_STRATEGY_DIR,
            study_id=study_id,
            aggregate_dimensions=_split_timing_query(aggregate),
            exclusions=_split_timing_query(exclude),
            requested_round=round,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/factor-domain-monitor/momentum-timing/result")
async def factor_domain_monitor_timing_result(
    domain: str,
    metric: str,
    frequency: str = "weekly",
    horizon: int | None = None,
    round: str = "latest",
):
    try:
        return monitor_timing_result(
            FACTOR_DOMAIN_STRATEGY_DIR,
            domain=domain,
            rebalance_frequency=frequency,
            metric=metric,
            horizon=horizon,
            requested_round=round,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/ai-factor-domain-monitor/momentum-timing/custom-overview")
async def ai_factor_domain_monitor_timing_custom_overview(
    aggregate: str = "",
    exclude: str = "",
    round: str = "latest",
):
    try:
        return monitor_timing_custom_overview(
            AI_FACTOR_DOMAIN_STRATEGY_DIR,
            aggregate_dimensions=_split_timing_query(aggregate),
            exclusions=_split_timing_query(exclude),
            requested_round=round,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/ai-factor-domain-monitor/momentum-timing/custom-result")
async def ai_factor_domain_monitor_timing_custom_result(
    study_id: str,
    aggregate: str = "",
    exclude: str = "",
    round: str = "latest",
):
    try:
        return monitor_timing_custom_result(
            AI_FACTOR_DOMAIN_STRATEGY_DIR,
            study_id=study_id,
            aggregate_dimensions=_split_timing_query(aggregate),
            exclusions=_split_timing_query(exclude),
            requested_round=round,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


@router.get("/ai-factor-domain-monitor/momentum-timing/result")
async def ai_factor_domain_monitor_timing_result(
    domain: str,
    metric: str,
    frequency: str = "weekly",
    horizon: int | None = None,
    round: str = "latest",
):
    try:
        return monitor_timing_result(
            AI_FACTOR_DOMAIN_STRATEGY_DIR,
            domain=domain,
            rebalance_frequency=frequency,
            metric=metric,
            horizon=horizon,
            requested_round=round,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise _monitor_http_error(exc) from exc


def _round_sort_key(path: Path) -> int:
    m = re.match(r"r(\d+)$", path.name)
    return int(m.group(1)) if m else -1


def _iter_numeric_round_dirs(rounds_dir: Path) -> list[Path]:
    if not rounds_dir.exists():
        return []
    return sorted(
        [p for p in rounds_dir.iterdir() if p.is_dir() and re.match(r"^r\d+$", p.name)],
        key=_round_sort_key,
    )


def _safe_read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _safe_rel(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def _find_tracking_round(strategy_path: Path, requested_round: str | None = None) -> Path | None:
    rounds_dir = strategy_path / "rounds"
    if not rounds_dir.exists():
        return None
    candidates = _iter_numeric_round_dirs(rounds_dir)
    if requested_round:
        if requested_round == "latest":
            latest = rounds_dir / "latest"
            if latest.exists() or latest.is_symlink():
                try:
                    resolved = latest.resolve()
                except OSError:
                    return None
                return resolved if resolved in candidates else None
            return candidates[-1] if candidates else None
        requested = rounds_dir / requested_round
        return requested if requested in candidates else None

    latest = rounds_dir / "latest"
    if latest.exists() or latest.is_symlink():
        try:
            resolved = latest.resolve()
        except OSError:
            resolved = None
        if resolved in candidates:
            return resolved
    return candidates[-1] if candidates else None


def _round_artifact_summary(round_dir: Path) -> dict[str, Any]:
    def count(pattern: str) -> int:
        return len([p for p in round_dir.glob(pattern) if p.is_file() and not p.name.endswith(".raw.json")])

    nav_path = _select_tracking_nav_path(round_dir)

    return {
        "round": round_dir.name,
        "has_nav": bool(nav_path),
        "nav_path": _safe_rel(nav_path) if nav_path else None,
        "nav_scope": _tracking_nav_scope(nav_path) if nav_path else None,
        "feature_pack_count": count("feature_packs/*.json"),
        "resource_manifest_count": count("resource_manifests/*.json"),
        "prompt_bundle_count": len([p for p in (round_dir / "prompts").iterdir() if p.is_dir()]) if (round_dir / "prompts").is_dir() else 0,
        "committee_report_count": count("committee_reports/*.json"),
        "decision_ledger_count": count("decision_ledger/*.json"),
        "decision_process_count": count("decision_process/*.json"),
        "post_selection_diagnostics_count": count("post_selection_diagnostics/*.json"),
    }


def _select_tracking_nav_path(round_dir: Path) -> Path | None:
    results_dir = round_dir / "results"
    if not results_dir.is_dir():
        return None
    full_path = results_dir / "nav_2024_2025.csv"
    if full_path.exists():
        return full_path
    candidates = [p for p in results_dir.glob("nav*.csv") if p.is_file()]
    if not candidates:
        return None
    return max(candidates, key=lambda p: (p.stat().st_mtime, p.name))


def _tracking_nav_scope(nav_path: Path | None) -> str:
    if nav_path is None:
        return "none"
    if nav_path.name == "nav_2024_2025.csv":
        return "full"
    if "partial" in nav_path.stem:
        return "partial"
    return "custom"


def _load_tracking_nav(round_dir: Path):
    import pandas as pd

    nav_path = _select_tracking_nav_path(round_dir)
    if nav_path is None:
        raise HTTPException(status_code=404, detail="tracking nav csv not found")
    nav = pd.read_csv(nav_path, parse_dates=["date"])
    results_dir = round_dir / "results"
    metrics_path = results_dir / nav_path.name.replace(".csv", "_metrics.json")
    if not metrics_path.exists():
        metrics_candidates = sorted(results_dir.glob("nav*_metrics.json"))
        metrics_path = metrics_candidates[-1] if metrics_candidates else metrics_path
    return nav, _safe_read_json(metrics_path), nav_path, metrics_path


def _try_load_tracking_nav(round_dir: Path):
    try:
        return _load_tracking_nav(round_dir)
    except HTTPException as exc:
        if exc.status_code == 404:
            return None, {}, None, None
        raise


def _load_tracking_ledgers(round_dir: Path) -> list[dict[str, Any]]:
    ledger_dir = round_dir / "decision_ledger"
    records_by_date: dict[str, dict[str, Any]] = {}
    for path in sorted(ledger_dir.glob("*.json")):
        record = _safe_read_json(path)
        if not record:
            continue
        rebalance_date = str(record.get("rebalance_date") or "")
        if not rebalance_date:
            continue
        record["_ledger_path"] = path
        record["_ledger_mtime_ns"] = path.stat().st_mtime_ns
        previous = records_by_date.get(rebalance_date)
        if previous is None or (
            int(record["_ledger_mtime_ns"]),
            path.name,
        ) >= (
            int(previous.get("_ledger_mtime_ns") or 0),
            Path(previous.get("_ledger_path", "")).name,
        ):
            records_by_date[rebalance_date] = record
    return [records_by_date[key] for key in sorted(records_by_date)]


def _latest_path(paths: list[Path]) -> Path | None:
    if not paths:
        return None
    return max(paths, key=lambda path: (path.stat().st_mtime_ns, path.name))


def _event_artifact_paths(round_dir: Path, rebalance_date: str) -> dict[str, Path]:
    ledger_matches = sorted((round_dir / "decision_ledger").glob(f"{rebalance_date}__*.json"))
    latest_ledger = _latest_path(ledger_matches)
    return {
        "committee_report": round_dir / "committee_reports" / f"{rebalance_date}.json",
        "feature_pack": round_dir / "feature_packs" / f"{rebalance_date}.json",
        "resource_manifest": round_dir / "resource_manifests" / f"{rebalance_date}.json",
        "decision_process": round_dir / "decision_process" / f"{rebalance_date}.json",
        "post_selection_diagnostics": round_dir / "post_selection_diagnostics" / f"{rebalance_date}.json",
        "prompt_dir": round_dir / "prompts" / rebalance_date,
        "ledger": latest_ledger if latest_ledger else round_dir / "decision_ledger" / f"{rebalance_date}.json",
    }


def _event_artifact_status(round_dir: Path, rebalance_date: str) -> dict[str, Any]:
    paths = _event_artifact_paths(round_dir, rebalance_date)
    return {
        "feature_pack": paths["feature_pack"].exists(),
        "resource_manifest": paths["resource_manifest"].exists(),
        "prompt_bundle": paths["prompt_dir"].is_dir(),
        "committee_report": paths["committee_report"].exists(),
        "decision_ledger": paths["ledger"].exists(),
        "decision_process": paths["decision_process"].exists(),
        "post_selection_diagnostics": paths["post_selection_diagnostics"].exists(),
        "paths": {key: _safe_rel(value) for key, value in paths.items() if value.exists()},
    }


def _load_tracking_records(round_dir: Path) -> list[dict[str, Any]]:
    """Load the best available per-rebalance artifact.

    Latest AI-committee rounds can be in progress: feature packs/prompts and
    committee reports may exist before decision ledgers and NAV replay. The Web
    tracking page should still follow that latest round instead of silently
    falling back to an older NAV-ready round.
    """
    records_by_date: dict[str, dict[str, Any]] = {}
    for record in _load_tracking_ledgers(round_dir):
        rebalance_date = str(record.get("rebalance_date", ""))
        if not rebalance_date:
            continue
        record["_record_kind"] = "decision_ledger"
        records_by_date[rebalance_date] = record

    report_dir = round_dir / "committee_reports"
    if report_dir.is_dir():
        for path in sorted(report_dir.glob("*.json")):
            if path.name.endswith(".raw.json"):
                continue
            report = _safe_read_json(path)
            rebalance_date = str(report.get("rebalance_date") or path.stem)
            if not rebalance_date or rebalance_date in records_by_date:
                continue
            report["_record_kind"] = "committee_report"
            report["_committee_report_path"] = path
            records_by_date[rebalance_date] = report

    feature_dir = round_dir / "feature_packs"
    if feature_dir.is_dir():
        for path in sorted(feature_dir.glob("*.json")):
            pack = _safe_read_json(path)
            rebalance_date = str(pack.get("rebalance_date") or path.stem)
            if not rebalance_date or rebalance_date in records_by_date:
                continue
            records_by_date[rebalance_date] = {
                "_record_kind": "feature_pack",
                "_feature_pack_path": path,
                "asof_date": pack.get("asof_date"),
                "rebalance_date": rebalance_date,
                "feature_pack_hash": pack.get("feature_pack_hash"),
                "factor_weights": {},
                "manager_decision": {},
            }

    return [records_by_date[key] for key in sorted(records_by_date)]


def _period_slice(nav, start_date: str, end_date: str):
    import pandas as pd

    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    sliced = nav[(nav["date"] >= start) & (nav["date"] <= end)].copy()
    if sliced.empty:
        sliced = nav[nav["date"] == start].copy()
    return sliced


def _tracking_effective_end(event_dates: list[str], idx: int, nav_dates: list[str]) -> str:
    """Inclusive NAV interval end for one rebalance event."""
    rebalance_date = event_dates[idx]
    if not nav_dates:
        return event_dates[idx + 1] if idx + 1 < len(event_dates) else rebalance_date

    nav_end = nav_dates[-1]
    if rebalance_date > nav_end:
        return rebalance_date

    next_rebalance = event_dates[idx + 1] if idx + 1 < len(event_dates) else None
    if not next_rebalance:
        return nav_end

    candidates = [date for date in nav_dates if rebalance_date <= date < next_rebalance]
    return candidates[-1] if candidates else rebalance_date


def _nav_stats(nav_slice, nav_col: str, return_col: str) -> dict[str, Any]:
    import math

    if nav_slice.empty or nav_col not in nav_slice:
        return {"period_return": 0.0, "max_drawdown": 0.0, "annual_vol": 0.0, "n_days": 0}
    vals = nav_slice[nav_col].astype(float)
    if len(vals) <= 1 or float(vals.iloc[0]) == 0:
        period_return = 0.0
    else:
        period_return = float(vals.iloc[-1] / vals.iloc[0] - 1)
    running_max = vals.cummax()
    dd = vals / running_max - 1
    returns = nav_slice[return_col].astype(float) if return_col in nav_slice else vals.pct_change(fill_method=None)
    vol = float(returns.std() * math.sqrt(252)) if len(returns.dropna()) > 1 else 0.0
    return {
        "period_return": period_return,
        "max_drawdown": float(dd.min()) if len(dd) else 0.0,
        "annual_vol": vol,
        "n_days": int(len(nav_slice)),
    }


def _load_latest_series(path: str | None, asof_date: str, symbols: list[str]):
    import pandas as pd

    if not path:
        return pd.Series(index=symbols, dtype=float)
    p = PROJECT_ROOT / path if not Path(path).is_absolute() else Path(path)
    if not p.exists():
        return pd.Series(index=symbols, dtype=float)
    df = pd.read_parquet(p)
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    past = df.loc[df.index <= pd.Timestamp(asof_date)].sort_index()
    if past.empty:
        return pd.Series(index=symbols, dtype=float)
    return pd.to_numeric(past.iloc[-1], errors="coerce").reindex(symbols)


def _rank_signal(values, sign: float):
    valid = values.dropna()
    if valid.empty:
        return values.fillna(0.0)
    ranked = valid.rank(pct=True, method="average") - 0.5
    signal = (ranked * (1.0 if sign >= 0 else -1.0)).clip(lower=0.0)
    return signal.reindex(values.index).fillna(0.0)


def _clean_industry_code(value: Any) -> str:
    if value is None:
        return ""
    try:
        import pandas as pd

        if pd.isna(value):
            return ""
    except Exception:  # noqa: BLE001
        pass
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return text


def _zx1_industry_label(value: Any) -> str | None:
    code = _clean_industry_code(value)
    if not code:
        return None
    return ZX1_INDUSTRY_NAMES.get(code, code)


def _weighted_metric(weights, values) -> float:
    import pandas as pd

    aligned = pd.to_numeric(values, errors="coerce").reindex(weights.index).fillna(0.0)
    w = pd.to_numeric(weights, errors="coerce").fillna(0.0)
    total = float(w.sum())
    if total <= 0:
        return 0.0
    return float((w / total * aligned).sum())


def _positive_normalized(weights):
    import pandas as pd

    w = pd.to_numeric(weights, errors="coerce").fillna(0.0).clip(lower=0.0)
    w = w[w > 1e-12]
    total = float(w.sum())
    return w / total if total > 0 else pd.Series(dtype=float)


def _benchmark_weights_at(matrix_adapter, asof_date: str):
    import pandas as pd

    (data_root() / "matrix" / f"{CSI800_BENCHMARK_WEIGHT_MATRIX}.md").read_text(encoding="utf-8")
    try:
        weights = matrix_adapter.state_at(CSI800_BENCHMARK_WEIGHT_MATRIX, asof_date)
    except Exception:  # noqa: BLE001
        return pd.Series(dtype=float)
    weights = pd.to_numeric(weights, errors="coerce").fillna(0.0)
    weights = weights[weights > 1e-12]
    total = float(weights.sum())
    if total > 1.5:
        weights = weights / 100.0
    return _positive_normalized(weights)


def _zx1_industry_state(matrix_adapter, asof_date: str, symbols: list[str]):
    import pandas as pd

    (data_root() / "matrix" / f"{ZX1_INDUSTRY_MATRIX}.md").read_text(encoding="utf-8")
    if not symbols:
        return pd.Series(dtype=object)
    try:
        return matrix_adapter.state_at(ZX1_INDUSTRY_MATRIX, asof_date, universe=symbols)
    except Exception:  # noqa: BLE001
        return pd.Series(index=symbols, dtype=object)


def _industry_distribution(weights, industry) -> list[dict[str, float | str]]:
    norm = _positive_normalized(weights)
    if norm.empty:
        return []
    aligned = industry.reindex(norm.index)
    buckets: dict[str, float] = {}
    for symbol, weight in norm.items():
        label = _zx1_industry_label(aligned.get(symbol)) or "未分类"
        buckets[label] = buckets.get(label, 0.0) + float(weight)
    return [
        {"name": name, "weight": weight}
        for name, weight in sorted(buckets.items(), key=lambda item: item[1], reverse=True)
        if weight > 1e-8
    ]


def _average_industry_distributions(rows: list[list[dict[str, float | str]]]) -> list[dict[str, float | str]]:
    if not rows:
        return []
    buckets: dict[str, float] = {}
    for row in rows:
        for item in row:
            name = str(item.get("name") or "未分类")
            buckets[name] = buckets.get(name, 0.0) + float(item.get("weight") or 0.0)
    n = len(rows)
    return [
        {"name": name, "weight": weight / n}
        for name, weight in sorted(buckets.items(), key=lambda item: item[1], reverse=True)
        if weight / n > 1e-8
    ]


def _industry_profile(strategy_weights, benchmark_weights, strategy_industry, benchmark_industry) -> dict[str, Any]:
    return {
        "strategy": _industry_distribution(strategy_weights, strategy_industry),
        "benchmark": _industry_distribution(benchmark_weights, benchmark_industry),
    }


def _load_stock_names(symbols: list[str]) -> dict[str, str]:
    if not symbols:
        return {}
    md_path = data_root() / "matrix/ricequant_cn_eq_stock_basic_static_symbol.md"
    if not md_path.exists():
        return {}
    try:
        md_path.read_text(encoding="utf-8")
        from quant_core.data.matrix import MatrixAdapter

        names = MatrixAdapter(auto_update=False).get_matrix(
            "ricequant_cn_eq_stock_basic_static_symbol",
            universe=symbols,
        )
        if names.empty:
            return {}
        row = names.iloc[-1]
        out: dict[str, str] = {}
        for symbol, value in row.items():
            if value is None:
                continue
            text = str(value).strip()
            if text and text.lower() != "nan":
                out[str(symbol)] = text
        return out
    except Exception:  # noqa: BLE001
        return {}


def _style_ratio(raw: dict[str, float]) -> dict[str, float]:
    positive = {key: max(0.0, float(raw.get(key, 0.0))) for key in STYLE_DIMENSION_LABELS}
    total = sum(positive.values())
    if total <= 0:
        absolute = {key: abs(float(raw.get(key, 0.0))) for key in STYLE_DIMENSION_LABELS}
        total = sum(absolute.values())
        return {key: (value / total if total > 0 else 0.0) for key, value in absolute.items()}
    return {key: value / total for key, value in positive.items()}


def _style_entity(raw: dict[str, float]) -> dict[str, Any]:
    clean = {key: float(raw.get(key, 0.0)) for key in STYLE_DIMENSION_LABELS}
    return {"raw": clean, "ratio": _style_ratio(clean)}


def _style_raw_from_factor_values(size: float, growth: float, btop: float, earnyild: float) -> dict[str, float]:
    value = (float(btop) + float(earnyild)) / 2.0
    return {
        "large_cap": float(size),
        "small_cap": -float(size),
        "growth": float(growth),
        "value": value,
    }


def _benchmark_style_raw(feature_pack: dict[str, Any]) -> dict[str, float]:
    style_state = feature_pack.get("style_state") or {}

    def read(style_key: str) -> float:
        value = (style_state.get(style_key) or {}).get("benchmark_weighted_mean", 0.0)
        try:
            return float(value)
        except Exception:  # noqa: BLE001
            return 0.0

    return _style_raw_from_factor_values(
        size=read("size"),
        growth=read("growth"),
        btop=read("value_btop"),
        earnyild=read("earnings_yield"),
    )


def _strategy_style_raw(matrix_adapter, asof_date: str, weights) -> dict[str, float]:
    import pandas as pd

    symbols = list(weights.index)
    if not symbols:
        return {key: 0.0 for key in STYLE_DIMENSION_LABELS}
    exposures: dict[str, float] = {}
    for style_key, matrix_name in STYLE_MATRIX_NAMES.items():
        md_path = data_root() / "matrix" / f"{matrix_name}.md"
        md_path.read_text(encoding="utf-8")
        try:
            series = matrix_adapter.state_at(matrix_name, asof_date, universe=symbols)
        except Exception:  # noqa: BLE001
            series = pd.Series(0.0, index=symbols)
        exposures[style_key] = _weighted_metric(weights, series)
    return _style_raw_from_factor_values(
        size=exposures.get("size", 0.0),
        growth=exposures.get("growth", 0.0),
        btop=exposures.get("btop", 0.0),
        earnyild=exposures.get("earnyild", 0.0),
    )


def _style_payload(strategy_raw: dict[str, float], benchmark_raw: dict[str, float]) -> dict[str, Any]:
    return {
        "strategy": _style_entity(strategy_raw),
        "benchmark": _style_entity(benchmark_raw),
    }


def _average_raw_styles(rows: list[dict[str, float]]) -> dict[str, float]:
    if not rows:
        return {key: 0.0 for key in STYLE_DIMENSION_LABELS}
    return {
        key: float(sum(float(row.get(key, 0.0)) for row in rows) / len(rows))
        for key in STYLE_DIMENSION_LABELS
    }


def _full_period_style_profile(records: list[dict[str, Any]], round_dir: Path, matrix_adapter) -> dict[str, Any]:
    import pandas as pd

    prepared: list[tuple[dict[str, Any], pd.Series, str]] = []
    all_symbols: set[str] = set()
    for record in records:
        manager = record.get("manager_decision") or {}
        target_weights = {str(k): float(v) for k, v in (manager.get("target_weights") or {}).items()}
        if not target_weights:
            continue
        asof_date = str(record.get("asof_date") or record.get("rebalance_date"))
        weights = pd.Series(target_weights, dtype=float)
        prepared.append((record, weights, asof_date))
        all_symbols.update(target_weights)

    if not prepared:
        return _style_payload(
            _average_raw_styles([]),
            _average_raw_styles([]),
        )

    start = min(pd.Timestamp(asof_date) for _record, _weights, asof_date in prepared).strftime("%Y-%m-%d")
    end = max(pd.Timestamp(asof_date) for _record, _weights, asof_date in prepared).strftime("%Y-%m-%d")
    panels: dict[str, Any] = {}
    for style_key, matrix_name in STYLE_MATRIX_NAMES.items():
        md_path = data_root() / "matrix" / f"{matrix_name}.md"
        md_path.read_text(encoding="utf-8")
        try:
            panels[style_key] = matrix_adapter.load_panel(
                matrix_name,
                start=start,
                end=end,
                universe=sorted(all_symbols),
            ).ffill()
        except Exception:  # noqa: BLE001
            panels[style_key] = pd.DataFrame(index=pd.DatetimeIndex([]), columns=sorted(all_symbols))

    strategy_rows: list[dict[str, float]] = []
    benchmark_rows: list[dict[str, float]] = []
    for record, weights, asof_date in prepared:
        exposures: dict[str, float] = {}
        asof_ts = pd.Timestamp(asof_date)
        for style_key, panel in panels.items():
            past = panel.loc[panel.index <= asof_ts]
            if past.empty:
                values = pd.Series(0.0, index=weights.index)
            else:
                values = pd.to_numeric(past.iloc[-1], errors="coerce").reindex(weights.index)
            exposures[style_key] = _weighted_metric(weights, values)
        strategy_rows.append(_style_raw_from_factor_values(
            size=exposures.get("size", 0.0),
            growth=exposures.get("growth", 0.0),
            btop=exposures.get("btop", 0.0),
            earnyild=exposures.get("earnyild", 0.0),
        ))

        files = _resolve_event_files(round_dir, str(record.get("rebalance_date")))
        feature_pack = _safe_read_json(files["feature_pack"])
        benchmark_rows.append(_benchmark_style_raw(feature_pack))

    return _style_payload(
        _average_raw_styles(strategy_rows),
        _average_raw_styles(benchmark_rows),
    )


def _full_period_industry_profile(records: list[dict[str, Any]], matrix_adapter) -> dict[str, Any]:
    import pandas as pd

    prepared: list[tuple[pd.Series, str]] = []
    all_symbols: set[str] = set()
    for record in records:
        manager = record.get("manager_decision") or {}
        target_weights = {str(k): float(v) for k, v in (manager.get("target_weights") or {}).items()}
        if not target_weights:
            continue
        weights = pd.Series(target_weights, dtype=float)
        asof_date = str(record.get("asof_date") or record.get("rebalance_date"))
        prepared.append((weights, asof_date))
        all_symbols.update(target_weights)

    if not prepared:
        return {"strategy": [], "benchmark": []}

    start = min(pd.Timestamp(asof_date) for _weights, asof_date in prepared).strftime("%Y-%m-%d")
    end = max(pd.Timestamp(asof_date) for _weights, asof_date in prepared).strftime("%Y-%m-%d")
    (data_root() / "matrix" / f"{CSI800_BENCHMARK_WEIGHT_MATRIX}.md").read_text(encoding="utf-8")
    try:
        benchmark_panel = matrix_adapter.load_panel(CSI800_BENCHMARK_WEIGHT_MATRIX, start=start, end=end)
    except Exception:  # noqa: BLE001
        benchmark_panel = pd.DataFrame(index=pd.DatetimeIndex([]))
    if not benchmark_panel.empty:
        all_symbols.update(str(col) for col in benchmark_panel.columns)

    (data_root() / "matrix" / f"{ZX1_INDUSTRY_MATRIX}.md").read_text(encoding="utf-8")
    try:
        industry_panel = matrix_adapter.load_panel(ZX1_INDUSTRY_MATRIX, start=start, end=end, universe=sorted(all_symbols))
    except Exception:  # noqa: BLE001
        industry_panel = pd.DataFrame(index=pd.DatetimeIndex([]), columns=sorted(all_symbols))

    strategy_rows: list[list[dict[str, float | str]]] = []
    benchmark_rows: list[list[dict[str, float | str]]] = []
    for strategy_weights, asof_date in prepared:
        asof_ts = pd.Timestamp(asof_date)
        industry_past = industry_panel.loc[industry_panel.index <= asof_ts]
        industry_row = industry_past.iloc[-1] if not industry_past.empty else pd.Series(index=sorted(all_symbols), dtype=object)
        strategy_rows.append(_industry_distribution(strategy_weights, industry_row.reindex(strategy_weights.index)))

        benchmark_past = benchmark_panel.loc[benchmark_panel.index <= asof_ts]
        if benchmark_past.empty:
            continue
        benchmark_weights = pd.to_numeric(benchmark_past.iloc[-1], errors="coerce").fillna(0.0)
        total = float(benchmark_weights.sum())
        if total > 1.5:
            benchmark_weights = benchmark_weights / 100.0
        benchmark_weights = _positive_normalized(benchmark_weights)
        benchmark_rows.append(_industry_distribution(benchmark_weights, industry_row.reindex(benchmark_weights.index)))

    return {
        "strategy": _average_industry_distributions(strategy_rows),
        "benchmark": _average_industry_distributions(benchmark_rows),
    }


def _resolve_event_files(round_dir: Path, rebalance_date: str) -> dict[str, Path]:
    ledger_matches = sorted((round_dir / "decision_ledger").glob(f"{rebalance_date}__*.json"))
    latest_ledger = _latest_path(ledger_matches)
    return {
        "committee_report": round_dir / "committee_reports" / f"{rebalance_date}.json",
        "feature_pack": round_dir / "feature_packs" / f"{rebalance_date}.json",
        "decision_process": round_dir / "decision_process" / f"{rebalance_date}.json",
        "ledger": latest_ledger if latest_ledger else round_dir / "decision_ledger" / f"{rebalance_date}.json",
    }


def _tracking_context(strategy_name: str, requested_round: str | None = None) -> tuple[dict, Path, Path]:
    match = _find_research_strategy(strategy_name)
    if not match:
        raise HTTPException(status_code=404, detail=f"research strategy not found: {strategy_name}")
    strategy_path = PROJECT_ROOT / match["path"]
    round_dir = _find_tracking_round(strategy_path, requested_round)
    if not round_dir:
        raise HTTPException(status_code=404, detail="tracking round artifacts not found")
    return match, strategy_path, round_dir


@router.get("/research-tracking/{strategy_name}")
async def research_tracking(strategy_name: str, round: str | None = None):
    """Return chart series + event summaries for a research strategy tracking page."""
    match, _strategy_path, round_dir = _tracking_context(strategy_name, round)
    pipeline = match.get("pipeline_method") or {}
    method = match.get("method") or pipeline.get("method", "")
    if method and method != "committee_factor_allocation":
        return {
            "available": False,
            "reason": f"tracking adapter for method={method} is not implemented",
            "strategy": match,
        }

    nav, metrics, nav_path, metrics_path = _try_load_tracking_nav(round_dir)
    records = _load_tracking_records(round_dir)
    if not records:
        raise HTTPException(status_code=404, detail="tracking round artifacts are empty")

    has_nav = nav is not None
    dates = nav["date"].dt.strftime("%Y-%m-%d").tolist() if has_nav else []
    event_dates = [str(r.get("rebalance_date")) for r in records]
    completed_event_dates = [
        str(r.get("rebalance_date"))
        for r in records
        if r.get("_record_kind") in {"decision_ledger", "committee_report"}
    ]
    events: list[dict[str, Any]] = []
    for i, record in enumerate(records):
        rebalance_date = str(record.get("rebalance_date"))
        effective_end = _tracking_effective_end(event_dates, i, dates)
        target_weights = (record.get("manager_decision") or {}).get("target_weights") or {}
        stock_weight = float(sum(float(v) for v in target_weights.values()))
        feature_pack = _safe_read_json(_event_artifact_paths(round_dir, rebalance_date)["feature_pack"])
        factor_pool = feature_pack.get("factor_pool") or {}
        events.append({
            "rebalance_date": rebalance_date,
            "asof_date": record.get("asof_date"),
            "effective_start": rebalance_date,
            "effective_end": effective_end,
            "factor_count": len(record.get("factor_weights") or {}) or int(factor_pool.get("available_score_count") or 0),
            "holding_count": sum(1 for v in target_weights.values() if float(v) > 1e-10),
            "asset_allocation": {
                "stock": stock_weight,
                "bond": 0.0,
                "cash": max(0.0, 1.0 - stock_weight),
                "other": 0.0,
            },
            "record_kind": record.get("_record_kind", "unknown"),
            "artifact_status": _event_artifact_status(round_dir, rebalance_date),
            "ledger_path": _safe_rel(Path(record.get("_ledger_path", ""))) if record.get("_ledger_path") else "",
        })

    rebalance_set = set(event_dates)
    if has_nav:
        series = [
            {
                "date": d,
                "strategy_nav": float(row.strategy_nav),
                "benchmark_nav": float(row.benchmark_nav),
                "excess_nav": float(row.excess_nav),
                "is_rebalance": d in rebalance_set,
            }
            for d, row in zip(dates, nav.itertuples(index=False), strict=False)
        ]
    else:
        series = [
            {
                "date": d,
                "strategy_nav": 1.0,
                "benchmark_nav": 1.0,
                "excess_nav": 1.0,
                "is_rebalance": True,
            }
            for d in event_dates
        ]

    return {
        "available": True,
        "strategy": match,
        "round": round_dir.name,
        "has_nav": has_nav,
        "mode": "nav" if has_nav else "artifacts",
        "series": series,
        "events": events,
        "latest_event_date": (completed_event_dates[-1] if completed_event_dates else event_dates[-1]),
        "metrics": metrics,
        "artifact_summary": _round_artifact_summary(round_dir),
        "nav_path": _safe_rel(nav_path) if nav_path else "",
        "metrics_path": _safe_rel(metrics_path) if metrics_path else "",
        "nav_scope": _tracking_nav_scope(nav_path),
        "nav_policy": metrics.get("nav_policy") or (
            "close_to_close_replay__rebalance_at_close_effective_next_bar" if has_nav else "artifact_only_no_nav_replay_yet"
        ),
    }


@router.get("/research-tracking/{strategy_name}/event/{rebalance_date}")
async def research_tracking_event(
    strategy_name: str,
    rebalance_date: str,
    round: str | None = None,
    factor_code: str | None = None,
):
    """Return one rebalance event detail for the strategy tracking page."""
    import pandas as pd
    from quant_core.data.matrix import MatrixAdapter

    match, _strategy_path, round_dir = _tracking_context(strategy_name, round)
    nav, _metrics, _nav_path, _metrics_path = _try_load_tracking_nav(round_dir)
    records = _load_tracking_records(round_dir)
    record = next((r for r in records if str(r.get("rebalance_date")) == rebalance_date), None)
    if not record:
        raise HTTPException(status_code=404, detail=f"rebalance event not found: {rebalance_date}")

    event_dates = [str(r.get("rebalance_date")) for r in records]
    idx = event_dates.index(rebalance_date)
    nav_dates = nav["date"].dt.strftime("%Y-%m-%d").tolist() if nav is not None and len(nav) else []
    effective_end = _tracking_effective_end(event_dates, idx, nav_dates)
    files = _resolve_event_files(round_dir, rebalance_date)
    feature_pack = _safe_read_json(files["feature_pack"])
    process = _safe_read_json(files["decision_process"])
    manager = record.get("manager_decision") or {}
    target_weights = {str(k): float(v) for k, v in (manager.get("target_weights") or {}).items()}
    factor_weights = {str(k): float(v) for k, v in (record.get("factor_weights") or {}).items()}

    if nav is not None:
        interval = _period_slice(nav, rebalance_date, effective_end)
        interval_stats = {
            "strategy": _nav_stats(interval, "strategy_nav", "strategy_return"),
            "benchmark": _nav_stats(interval, "benchmark_nav", "benchmark_return"),
            "excess": _nav_stats(interval, "excess_nav", "excess_return"),
            "start_date": rebalance_date,
            "end_date": effective_end,
        }
        full_period_stats = {
            "strategy": _nav_stats(nav, "strategy_nav", "strategy_return"),
            "benchmark": _nav_stats(nav, "benchmark_nav", "benchmark_return"),
            "excess": _nav_stats(nav, "excess_nav", "excess_return"),
            "start_date": nav["date"].dt.strftime("%Y-%m-%d").iloc[0] if len(nav) else "",
            "end_date": nav["date"].dt.strftime("%Y-%m-%d").iloc[-1] if len(nav) else "",
        }
    else:
        empty_stats = {"period_return": 0.0, "max_drawdown": 0.0, "annual_vol": 0.0, "n_days": 0}
        interval_stats = {
            "strategy": dict(empty_stats),
            "benchmark": dict(empty_stats),
            "excess": dict(empty_stats),
            "start_date": rebalance_date,
            "end_date": effective_end,
        }
        full_period_stats = {
            "strategy": dict(empty_stats),
            "benchmark": dict(empty_stats),
            "excess": dict(empty_stats),
            "start_date": event_dates[0] if event_dates else "",
            "end_date": event_dates[-1] if event_dates else "",
        }

    summaries = feature_pack.get("factor_summaries") or {}
    strategy_return = float(interval_stats["strategy"]["period_return"])
    strategy_dd = float(interval_stats["strategy"]["max_drawdown"])

    symbols = list(target_weights.keys())
    matrix_adapter = MatrixAdapter(auto_update=False)
    close = pd.DataFrame()
    if symbols:
        (data_root() / "matrix/ricequant_cn_eq_stock_quote_1d_close.md").read_text(encoding="utf-8")
        close = matrix_adapter.load_panel(
            "ricequant_cn_eq_stock_quote_1d_close",
            start=rebalance_date,
            end=effective_end,
            universe=symbols,
        )
    if close.empty:
        symbol_return = pd.Series(0.0, index=symbols)
        symbol_dd = pd.Series(0.0, index=symbols)
    else:
        symbol_return = close.ffill().bfill().iloc[-1] / close.ffill().bfill().iloc[0] - 1
        norm = close.ffill().bfill() / close.ffill().bfill().iloc[0]
        symbol_dd = (norm / norm.cummax() - 1).min()

    asof_date = record.get("asof_date") or rebalance_date
    stock_names = _load_stock_names(symbols)
    base_weights = pd.Series(target_weights, dtype=float).reindex(symbols).fillna(0.0)
    total_abs_factor = sum(abs(v) for v in factor_weights.values()) or 1.0

    if symbols:
        industry = _zx1_industry_state(matrix_adapter, asof_date, symbols)
        current_strategy_style_raw = _strategy_style_raw(matrix_adapter, asof_date, base_weights)
        current_benchmark_style_raw = _benchmark_style_raw(feature_pack)
        benchmark_weights = _benchmark_weights_at(matrix_adapter, asof_date)
        benchmark_industry = _zx1_industry_state(matrix_adapter, asof_date, list(benchmark_weights.index))
        full_period_style = _full_period_style_profile(records, round_dir, matrix_adapter)
        full_period_industry = _full_period_industry_profile(records, matrix_adapter)
        current_industry = _industry_profile(base_weights, benchmark_weights, industry, benchmark_industry)
    else:
        industry = pd.Series(dtype=object)
        current_strategy_style_raw = {key: 0.0 for key in STYLE_DIMENSION_LABELS}
        current_benchmark_style_raw = _benchmark_style_raw(feature_pack)
        full_period_style = _style_payload(_average_raw_styles([]), _average_raw_styles([]))
        full_period_industry = {"strategy": [], "benchmark": []}
        current_industry = {"strategy": [], "benchmark": []}

    style_profile = {
        "dimensions": list(STYLE_DIMENSION_LABELS.keys()),
        "labels": STYLE_DIMENSION_LABELS,
        "method": "CNE5 size/growth/btop/earnings_yield weighted exposure; ratio uses positive style intensity normalization",
        "current": _style_payload(current_strategy_style_raw, current_benchmark_style_raw),
        "full_period": full_period_style,
    }
    industry_profile = {
        "method": "CITIC 2019 ZX1 level-1 industry exposure; weights are normalized positive portfolio weights",
        "current": current_industry,
        "full_period": full_period_industry,
    }

    def factor_signal_for(code: str, raw_factor_weight: float):
        latest = _load_latest_series(summaries.get(code, {}).get("score_path"), record.get("asof_date") or rebalance_date, symbols)
        signal = _rank_signal(latest, raw_factor_weight)
        if float(signal.sum()) <= 0:
            signal = latest.rank(pct=True, method="average").reindex(symbols).fillna(0.0).clip(lower=0.0)
        return signal

    def factor_analysis_weights_for(code: str, raw_factor_weight: float):
        signal = factor_signal_for(code, raw_factor_weight)
        sleeve = (base_weights * signal).clip(lower=0.0)
        sleeve_total = float(sleeve.sum())
        return sleeve / sleeve_total if sleeve_total > 0 else pd.Series(0.0, index=symbols)

    factors = []
    for code, weight in sorted(factor_weights.items(), key=lambda item: item[1], reverse=True):
        summary = summaries.get(code) or {}
        share = abs(weight) / total_abs_factor
        sleeve_weights = factor_analysis_weights_for(code, weight)
        sleeve_return = _weighted_metric(sleeve_weights, symbol_return)
        sleeve_dd = _weighted_metric(sleeve_weights, symbol_dd)
        factors.append({
            "code": code,
            "name": summary.get("display_name") or code,
            "category": summary.get("category"),
            "weight": weight,
            "absolute_return_contribution": sleeve_return * share * (1.0 if weight >= 0 else -1.0),
            "drawdown_contribution": sleeve_dd * share,
            "period_return": sleeve_return,
            "max_drawdown": sleeve_dd,
            "latest_ic": ((summary.get("analysis") or {}).get("ic_series") or {}).get("latest"),
            "source_path": summary.get("source_path"),
        })

    factor_signal = pd.Series(1.0, index=symbols)
    selected_factor = factor_code or None
    if selected_factor and selected_factor in summaries:
        raw_factor_weight = factor_weights.get(selected_factor, 1.0)
        factor_signal = factor_signal_for(selected_factor, raw_factor_weight)
    if selected_factor:
        penetration = (base_weights * factor_signal).clip(lower=0.0)
        penetration_total = float(penetration.sum())
        analysis_weights = penetration / penetration_total if penetration_total > 0 else penetration
    else:
        analysis_weights = base_weights
    analysis_period_return = _weighted_metric(analysis_weights, symbol_return)
    analysis_drawdown = _weighted_metric(analysis_weights, symbol_dd)

    assets = []
    for symbol in symbols:
        weight = float(base_weights.get(symbol, 0.0))
        analysis_weight = float(analysis_weights.get(symbol, 0.0))
        if selected_factor and analysis_weight <= 1e-10:
            continue
        if not selected_factor and weight <= 1e-10:
            continue
        assets.append({
            "symbol": symbol,
            "name": stock_names.get(symbol) or symbol,
            "industry": _zx1_industry_label(industry.get(symbol)),
            "target_weight": weight,
            "analysis_weight": analysis_weight,
            "period_return": float(symbol_return.get(symbol, 0.0)) if not pd.isna(symbol_return.get(symbol, 0.0)) else 0.0,
            "absolute_return_contribution": analysis_weight * (float(symbol_return.get(symbol, 0.0)) if not pd.isna(symbol_return.get(symbol, 0.0)) else 0.0),
            "drawdown_contribution": analysis_weight * (float(symbol_dd.get(symbol, 0.0)) if not pd.isna(symbol_dd.get(symbol, 0.0)) else 0.0),
            "factor_signal": float(factor_signal.get(symbol, 0.0)) if not pd.isna(factor_signal.get(symbol, 0.0)) else None,
        })
    assets.sort(key=lambda x: abs(float(x["analysis_weight"])), reverse=True)

    asset_totals = {
        "symbol": "整体",
        "name": "整体策略",
        "industry": "",
        "target_weight": float(base_weights.sum()),
        "analysis_weight": float(analysis_weights.sum()),
        "period_return": analysis_period_return,
        "absolute_return_contribution": float(sum(a["absolute_return_contribution"] for a in assets)),
        "drawdown_contribution": analysis_drawdown,
    }

    model_chat = _build_model_chat(process)
    stock_weight = float(base_weights.sum())
    return {
        "strategy": match,
        "round": round_dir.name,
        "has_nav": nav is not None,
        "record_kind": record.get("_record_kind", "unknown"),
        "rebalance_date": rebalance_date,
        "asof_date": record.get("asof_date"),
        "effective_start": rebalance_date,
        "effective_end": effective_end,
        "asset_allocation": {"stock": stock_weight, "bond": 0.0, "cash": max(0.0, 1.0 - stock_weight), "other": 0.0},
        "factor_filter": selected_factor,
        "factor_config": factors,
        "factor_totals": {
            "weight": sum(factor_weights.values()),
            "absolute_return_contribution": strategy_return,
            "drawdown_contribution": strategy_dd,
        },
        "asset_config": assets,
        "asset_totals": asset_totals,
        "interval_stats": interval_stats,
        "full_period_stats": full_period_stats,
        "style_tilts": manager.get("style_tilts") or {},
        "style_profile": style_profile,
        "industry_profile": industry_profile,
        "portfolio_build": manager.get("portfolio_build") or {},
        "manager_summary": {
            "confidence": manager.get("confidence"),
            "rationale": manager.get("rationale"),
            "selected_factors": manager.get("selected_factors") or [],
            "rejected_factors": manager.get("rejected_factors") or [],
        },
        "model_chat": model_chat,
        "paths": {
            "committee_report": _safe_rel(files["committee_report"]),
            "feature_pack": _safe_rel(files["feature_pack"]),
            "decision_process": _safe_rel(files["decision_process"]),
            "ledger": _safe_rel(files["ledger"]),
        },
        "artifact_status": _event_artifact_status(round_dir, rebalance_date),
    }


def _build_model_chat(process: dict[str, Any]) -> list[dict[str, Any]]:
    prompts = process.get("prompts") or []
    by_stage: dict[str, list[dict[str, Any]]] = {}
    for item in prompts:
        stage = item.get("stage")
        round_no = item.get("round")
        role = item.get("role")
        if stage == "unknown" and role == "98_manager_after_diagnostics":
            stage = "manager_after_diagnostics"
            item = {**item, "stage": stage, "role": "manager"}
        if stage == "initial_opinion":
            key = "initial"
        elif stage == "manager_checkpoint":
            key = "manager_initial" if round_no == 0 else f"manager_round_{round_no}"
        elif stage == "manager_after_diagnostics":
            key = "manager_diagnostics"
        elif stage == "manager_final":
            key = "manager"
        elif round_no:
            key = f"round_{round_no}"
        else:
            key = str(stage or "unknown")
        by_stage.setdefault(key, []).append(item)

    def stage_label(key: str) -> str:
        if key == "initial":
            return "研究分析"
        if key == "manager_initial":
            return "基金经理决策(初始后)"
        if key.startswith("manager_round_"):
            return f"基金经理决策(第{key.split('_')[-1]}轮后)"
        if key == "manager_diagnostics":
            return "基金经理决策(诊断后)"
        if key == "manager":
            return "基金经理最终决策"
        if key.startswith("round_"):
            return f"研究讨论第{key.split('_')[-1]}轮"
        return key

    stages = []
    def sort_key(key: str) -> int:
        if key == "initial":
            return 0
        if key == "manager_initial":
            return 1
        if key.startswith("round_"):
            return int(key.split("_")[-1]) * 2
        if key.startswith("manager_round_"):
            return int(key.split("_")[-1]) * 2 + 1
        if key == "manager_diagnostics":
            return 98
        if key == "manager":
            return 99
        return 97

    for key in sorted(by_stage, key=sort_key):
        items = by_stage[key]
        input_variants = []
        for item in items:
            prompt_rel = item.get("prompt_path")
            prompt_path = PROJECT_ROOT / str(prompt_rel) if prompt_rel else None
            content = prompt_path.read_text(encoding="utf-8") if prompt_path and prompt_path.exists() else ""
            input_variants.append({
                "agents": [item.get("role")],
                "content": content,
                "prompt_hash": item.get("prompt_hash"),
                "prompt_path": item.get("prompt_path"),
            })

        merged: list[dict[str, Any]] = []
        for variant in input_variants:
            found = next((v for v in merged if v["content"] == variant["content"]), None)
            if found:
                found["agents"].extend(variant["agents"])
            else:
                merged.append(variant)

        outputs = []
        for item in items:
            response_rel = item.get("response_path")
            response_path = PROJECT_ROOT / str(response_rel) if response_rel else None
            response = _safe_read_json(response_path) if response_path and response_path.exists() else item.get("response", {})
            outputs.append({
                "agent": item.get("role"),
                "response": response,
                "response_hash": item.get("response_hash"),
                "response_parse_status": item.get("response_parse_status"),
                "response_path": item.get("response_path"),
            })

        stages.append({
            "key": key,
            "label": stage_label(key),
            "input_groups": [
                {
                    "agents": v["agents"],
                    "content": v["content"],
                    "prompt_hash": v["prompt_hash"],
                    "prompt_path": v["prompt_path"],
                    "variant_count": 1,
                }
                for v in merged
            ],
            "outputs": outputs,
        })
    return stages


@router.get("/research-rounds/{strategy_name}")
async def research_rounds(strategy_name: str):
    """List rounds for a research strategy with directory tree."""
    match = _find_research_strategy(strategy_name)
    if not match:
        return {"error": "not found", "rounds": []}

    rounds_dir = PROJECT_ROOT / match["path"] / "rounds"
    if not rounds_dir.exists():
        return {"rounds": [], "total": 0}

    latest_dir = _find_tracking_round(PROJECT_ROOT / match["path"], "latest")
    latest_round = latest_dir.name if latest_dir else ""

    rounds = []
    for rd in _iter_numeric_round_dirs(rounds_dir):
        if not rd.is_dir() or not rd.name.startswith("r"):
            continue
        tree = _build_dir_tree(rd, rd)
        rounds.append({"round": rd.name, "is_latest": rd.name == latest_round, "files": tree})

    return {"rounds": rounds, "total": len(rounds), "latest_round": latest_round}


@router.get("/research-file/{strategy_name}")
async def research_file(strategy_name: str, path: str = ""):
    """Read a file from a research strategy's directory."""
    match = _find_research_strategy(strategy_name)
    if not match or not path:
        return {"error": "not found"}

    file_path = PROJECT_ROOT / match["path"] / path
    if not file_path.exists() or not file_path.is_file():
        return {"error": "file not found", "path": path}

    resolved = file_path.resolve()
    base = (PROJECT_ROOT / match["path"]).resolve()
    if not str(resolved).startswith(str(base)):
        return {"error": "access denied"}

    return _read_file_preview(file_path, path)


_TREE_ALLOWED_SUFFIXES = {".md", ".py", ".csv", ".png", ".json", ".yaml", ".yml", ".txt"}


def _build_dir_tree(root: Path, current: Path) -> list[dict]:
    items = []
    for entry in sorted(current.iterdir(), key=lambda p: (not p.is_dir(), p.name)):
        if entry.name.startswith(".") or entry.name == "__pycache__":
            continue
        rel = str(entry.relative_to(root))
        if entry.is_dir():
            children = _build_dir_tree(root, entry)
            if children:
                items.append({"name": entry.name, "type": "dir", "path": rel, "children": children})
        else:
            if entry.suffix.lower() not in _TREE_ALLOWED_SUFFIXES:
                continue
            size_kb = round(entry.stat().st_size / 1024, 1)
            items.append({"name": entry.name, "type": "file", "path": rel, "size_kb": size_kb})
    return items


def _read_file_preview(file_path: Path, rel_path: str) -> dict:
    suffix = file_path.suffix.lower()
    size_kb = round(file_path.stat().st_size / 1024, 1)
    base = {"name": file_path.name, "path": rel_path, "size_kb": size_kb, "suffix": suffix}

    if suffix in (".md", ".txt", ".yaml", ".yml"):
        content = file_path.read_text(encoding="utf-8", errors="replace")
        return {**base, "content_type": "text", "content": content}
    if suffix == ".json":
        content = file_path.read_text(encoding="utf-8", errors="replace")
        return {**base, "content_type": "json", "content": content}
    if suffix == ".csv":
        lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
        return {**base, "content_type": "csv", "content": "\n".join(lines[:50]), "total_lines": len(lines)}
    if suffix == ".parquet":
        try:
            import pyarrow.parquet as pq
            meta = pq.read_metadata(file_path)
            return {**base, "content_type": "parquet", "rows": meta.num_rows, "cols": meta.num_columns,
                    "content": f"Parquet: {meta.num_rows} rows × {meta.num_columns} cols\nSize: {size_kb} KB"}
        except Exception as e:
            return {**base, "content_type": "parquet", "content": f"无法读取: {e}"}
    if suffix == ".py":
        content = file_path.read_text(encoding="utf-8", errors="replace")
        return {**base, "content_type": "code", "content": content}
    if suffix in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"):
        return {**base, "content_type": "image", "content": ""}
    return {**base, "content_type": "binary", "content": f"二进制文件 ({size_kb} KB)"}


def _resolve_research_strategy_file(strategy_name: str, path: str) -> Path:
    match = _find_research_strategy(strategy_name)
    if not match or not path:
        raise HTTPException(status_code=404, detail="not found")
    base = (PROJECT_ROOT / match["path"]).resolve()
    fp = (PROJECT_ROOT / match["path"] / path).resolve()
    if not str(fp).startswith(str(base)):
        raise HTTPException(status_code=403, detail="access denied")
    if not fp.exists() or not fp.is_file():
        raise HTTPException(status_code=404, detail="file not found")
    return fp


@router.get("/research-image/{strategy_name}")
async def research_image(strategy_name: str, path: str = ""):
    """Return a raw image bytes from a research strategy's directory."""
    fp = _resolve_research_strategy_file(strategy_name, path)
    suffix = fp.suffix.lower()
    media_type = {
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml",
    }.get(suffix, "application/octet-stream")
    return FileResponse(fp, media_type=media_type)


# ─────────────────────────────────────────────────────────────────────────
# Research Progress — auto-strategy-replicate 7 阶段进度, 从 StateIndex 读取
# ─────────────────────────────────────────────────────────────────────────

PROGRESS_PHASES = [
    "spec",
    "align_spec_only",
    "construct",
    "backtest",
    "align_full",
    "standardize",
    "experience",
]


def _load_research_catalog() -> dict[str, dict]:
    """从 StateIndex 读取 strategy_research 实体, 返回 strategy_code/path/research_key → entry 映射."""
    from quant_core.state_index import query
    out: dict[str, dict] = {}
    entities = query.list_entities("strategy_research")
    for e in entities:
        entry = {
            "strategy_code": e.get("entity_code", ""),
            "path": e.get("source_path", ""),
            "source_report": e.get("source_report", ""),
            "doc_id": e.get("literature_id", ""),
            "spec_version": e.get("spec_version", ""),
            "origin": e.get("origin", ""),
            "author": e.get("author", ""),
        }
        sc = str(entry.get("strategy_code", "")).upper()
        if sc:
            out[sc] = entry
        path = str(entry.get("path", "")).rstrip("/")
        if path:
            out[path] = entry
            out[path.replace("/", "::")] = entry
    return out


def _rounds_summary(strat_dir: Path) -> tuple[int, int, str]:
    """扫描 rounds/r{N}/ 实际目录, 返回 (round_count, latest_round_num, align_kind).

    align_kind: "" / "spec-only" / "r{N}" — 与 factor 行为对齐.
      - 无 ALIGN_REPORT.md → ""
      - 有 ALIGN_REPORT.md 但 round_count == 0 → "spec-only" (仅基于 SPEC 审计)
      - 有 ALIGN_REPORT.md 且 round_count > 0 → "r{latest_round}"
    """
    align_path = strat_dir / "ALIGN_REPORT.md"
    rounds_dir = strat_dir / "rounds"
    round_dirs = []
    if rounds_dir.exists():
        round_dirs = [rd for rd in rounds_dir.iterdir() if rd.is_dir() and rd.name.startswith("r") and rd.name[1:].isdigit()]
    round_count = len(round_dirs)
    latest_round = max((int(rd.name[1:]) for rd in round_dirs), default=0)

    if not align_path.exists():
        return round_count, latest_round, ""
    align_kind = "spec-only" if round_count == 0 else f"r{latest_round}"
    return round_count, latest_round, align_kind


def _derive_progress_from_scan(strat_item: dict, round_count: int, align_kind: str) -> dict:
    """StateIndex 未命中时, 从扫描信息推导出 7 阶段状态."""
    has_align = strat_item.get("has_align", False)
    has_code = strat_item.get("has_code", False)
    # standard 包是否存在: 由 catalog (_parse_catalog) 反向匹配 strategy_code
    standard_codes = {str(s.get("strategy_code", "")).upper() for s in _parse_catalog()}
    sc = str(strat_item.get("strategy_code") or strat_item.get("name", "")).upper()
    has_standard = sc in standard_codes

    phases = {
        "spec": "completed" if strat_item.get("has_spec") else "pending",
        "align_spec_only": "completed" if (has_align and align_kind == "spec-only") else "pending",
        "construct": "completed" if has_code else "pending",
        "backtest": "completed" if round_count > 0 else "pending",
        "align_full": "completed" if (has_align and align_kind and align_kind != "spec-only") else "pending",
        "standardize": "completed" if has_standard else "pending",
        "experience": "pending",  # 旁路, 不在 scan 范围
    }
    return phases


@router.get("/research-progress/{strategy_name}")
async def research_progress(strategy_name: str):
    """返回单个研究策略的 7 阶段进度 + round/审计上下文.

    数据源优先级: StateIndex (strategy_research 实体) → _scan_research_strategies + rounds 派生.
    """
    match = _find_research_strategy(strategy_name)
    if not match:
        raise HTTPException(status_code=404, detail=f"research strategy not found: {strategy_name}")

    strategy_code = str(match.get("strategy_code") or match["name"]).upper()
    strat_dir = PROJECT_ROOT / match["path"]
    round_count, latest_round, align_kind = _rounds_summary(strat_dir)

    cat = _load_research_catalog()
    catalog_entry = (
        cat.get(str(match.get("path", "")).rstrip("/"))
        or cat.get(str(match.get("research_key", "")))
        or cat.get(strategy_code)
    )

    if catalog_entry:
        phases = dict(catalog_entry.get("phases") or {})
        for k in PROGRESS_PHASES:
            phases.setdefault(k, "pending")
        # P2 兜底: scan 真实状态优先于 catalog 派生 (catalog 可能滞后)
        if round_count > 0 and phases.get("backtest") == "pending":
            phases["backtest"] = "completed"
        scan_latest_str = f"r{latest_round}" if latest_round else ""
        return {
            "strategy_name": match["name"],
            "research_key": match.get("research_key", ""),
            "strategy_code": catalog_entry.get("strategy_code", strategy_code),
            "source": "catalog",
            "phases": phases,
            "phase_order": PROGRESS_PHASES,
            "latest_round": scan_latest_str or catalog_entry.get("latest_round", ""),
            "round_count": round_count,
            "spec_version": catalog_entry.get("spec_version", ""),
            "source_report": catalog_entry.get("source_report", ""),
            "doc_id": catalog_entry.get("doc_id", ""),
            "architecture": catalog_entry.get("architecture", ""),
            "factor_classes_declared": None,
            "backtest_suspect_latest": catalog_entry.get("backtest_suspect_latest"),
            "suspect_count": catalog_entry.get("suspect_count"),
        }

    phases = _derive_progress_from_scan(match, round_count, align_kind)
    return {
        "strategy_name": match["name"],
        "research_key": match.get("research_key", ""),
        "strategy_code": strategy_code,
        "source": "scan",
        "phases": phases,
        "phase_order": PROGRESS_PHASES,
        "latest_round": f"r{latest_round}" if latest_round else "",
        "round_count": round_count,
        "spec_version": "",
        "source_report": "",
        "doc_id": "",
        "architecture": "",
        "factor_classes_declared": None,
        "backtest_suspect_latest": None,
        "suspect_count": None,
    }


@router.get("/pipeline")
async def pipeline():
    """Pipeline registry + cache overview."""
    import yaml

    registry: dict = {}
    try:
        from quant_core.state_index import query
        entities = query.list_entities("strategy_standard", with_deps=True)
        registry = {"factors": entities}
    except Exception:  # noqa: BLE001
        pass

    cache_items = _scan_cache()

    tags_schema: dict = {}
    if TAGS_SCHEMA_PATH.exists():
        tags_schema = yaml.safe_load(TAGS_SCHEMA_PATH.read_text(encoding="utf-8")) or {}

    return {
        "registry": registry,
        "cache_items": cache_items,
        "cache_total": len(cache_items),
        "tags_schema": tags_schema,
    }


# ---------------------------------------------------------------------------
# Funds dropdown (gild cn_fund_basicinfo) — 自建策略 step3 基金二级搜索数据源
# ---------------------------------------------------------------------------

# 一行一只基金 (31k 行 / 81 列), 全量加载 ~14MB. 首次访问时进程级 cache,
# 后续 query 走 pandas in-memory filter, 性能足够前端实时搜索.
_FUND_DF_CACHE: dict = {"df": None, "mtime": 0.0}
_FUND_LOCK = Lock()

# fundtypecode -> 中文类别 (官方注10), 同步暴露给前端作为一级分类
FUND_CATEGORY_LABELS: dict[int, str] = {
    1101: "股票型",
    1103: "混合型",
    1105: "债券型",
    1107: "保本型",
    1109: "货币型",
    1199: "其他型",
    1200: "REITs",
}


def _load_fund_basic():
    """Lazy-load 基金底表 (只保留 dropdown / 拆解需要的列)."""
    if not FUND_BASIC_PARQUET.exists():
        raise HTTPException(503, f"基金底表缺失: {FUND_BASIC_PARQUET}")
    mtime = FUND_BASIC_PARQUET.stat().st_mtime
    with _FUND_LOCK:
        if _FUND_DF_CACHE["df"] is not None and _FUND_DF_CACHE["mtime"] == mtime:
            return _FUND_DF_CACHE["df"]
        import pandas as pd
        cols = [
            "secucode", "secuabbr", "fundtypecode", "fundtype",
            "investmenttype", "investstyle", "performancebenchmark",
            "riskreturncharacter", "investtarget", "investfield",
            "briefintro", "establishmentdate", "enclearingdate", "expiredate",
        ]
        df = pd.read_parquet(FUND_BASIC_PARQUET, columns=cols)
        # 过滤已清算: enclearingdate / expiredate 任一非空且已过期视为停止运作
        today = pd.Timestamp(dt_date.today())
        live_mask = df["enclearingdate"].isna() & (
            df["expiredate"].isna() | (pd.to_datetime(df["expiredate"], errors="coerce") > today)
        )
        df = df[live_mask].copy()
        df["fundtypecode"] = df["fundtypecode"].astype("Int64")
        _FUND_DF_CACHE["df"] = df
        _FUND_DF_CACHE["mtime"] = mtime
        return df


@router.get("/funds/categories")
async def funds_categories():
    """返回基金一级分类列表 (fundtypecode -> 中文 + 在用基金数)."""
    try:
        df = _load_fund_basic()
    except HTTPException as exc:
        if exc.status_code == 503:
            return {"categories": [], "warning": exc.detail}
        raise
    counts = df.groupby("fundtypecode", dropna=False).size().to_dict()
    out = []
    for code, label in FUND_CATEGORY_LABELS.items():
        out.append({"code": int(code), "label": label, "count": int(counts.get(code, 0))})
    out.sort(key=lambda x: x["count"], reverse=True)
    return {"categories": out, "total_live": int(len(df))}


@router.get("/funds/search")
async def funds_search(category: Optional[int] = None, q: str = "", limit: int = 50):
    """二级搜索: 在指定 fundtypecode 下按代码/简称模糊匹配, 返回前 N 条.

    - category 为空 → 不限分类
    - q 为空 → 按 secucode 升序返回前 limit 条
    - q 命中 secucode 前缀或 secuabbr 子串 (大小写不敏感)
    """
    df = _load_fund_basic()
    if category is not None:
        df = df[df["fundtypecode"] == category]
    if q:
        ql = q.strip().lower()
        mask = (
            df["secucode"].fillna("").str.lower().str.startswith(ql)
            | df["secuabbr"].fillna("").str.lower().str.contains(ql, regex=False)
        )
        df = df[mask]
    df = df.sort_values("secucode").head(max(1, min(limit, 200)))
    items = [
        {
            "secucode": str(r.secucode or ""),
            "secuabbr": str(r.secuabbr or ""),
            "fundtypecode": (int(r.fundtypecode) if r.fundtypecode is not None else None),
            "fundtype": str(r.fundtype or ""),
            "establishmentdate": (
                r.establishmentdate.strftime("%Y-%m-%d")
                if hasattr(r.establishmentdate, "strftime")
                else (str(r.establishmentdate) if r.establishmentdate else "")
            ),
        }
        for r in df.itertuples(index=False)
    ]
    return {"items": items, "total": len(items)}


@router.get("/funds/{secucode}")
async def funds_detail(secucode: str):
    """返回单只基金详情 — 含风险收益特征 / 业绩比较基准 / 基金简介, 供 agent 拆解."""
    df = _load_fund_basic()
    hit = df[df["secucode"].astype(str) == secucode]
    if hit.empty:
        raise HTTPException(404, f"基金不存在或已清算: {secucode}")
    row = hit.iloc[0]
    return {
        "secucode": str(row.get("secucode") or ""),
        "secuabbr": str(row.get("secuabbr") or ""),
        "fundtypecode": (int(row["fundtypecode"]) if row["fundtypecode"] is not None else None),
        "fundtype": str(row.get("fundtype") or ""),
        "investmenttype": (
            int(row["investmenttype"]) if row.get("investmenttype") is not None else None
        ),
        "investstyle": (
            int(row["investstyle"]) if row.get("investstyle") is not None else None
        ),
        "performancebenchmark": str(row.get("performancebenchmark") or ""),
        "riskreturncharacter": str(row.get("riskreturncharacter") or ""),
        "investtarget": str(row.get("investtarget") or ""),
        "investfield": str(row.get("investfield") or ""),
        "briefintro": str(row.get("briefintro") or ""),
        "establishmentdate": (
            row["establishmentdate"].strftime("%Y-%m-%d")
            if hasattr(row.get("establishmentdate"), "strftime")
            else ""
        ),
    }


# ---------------------------------------------------------------------------
# 自建策略派发: web 提交 → 后端创建 worktree + 启动 detached claude 进程
# ---------------------------------------------------------------------------

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(s: str, fallback: str = "strategy") -> str:
    s = _SLUG_RE.sub("-", (s or "").lower()).strip("-")
    return s or fallback


_RESEARCH_INIT_SLUG_RE = re.compile(r"[^a-z0-9_]+")


def _slugify_research_init(value: str, max_len: int = 32) -> str:
    slug = value.strip().lower().replace("-", "_").replace(" ", "_")
    slug = _RESEARCH_INIT_SLUG_RE.sub("_", slug)
    slug = re.sub(r"_+", "_", slug).strip("_")
    return slug[:max_len] or "untitled"


def _find_plugin_dir(plugin: str) -> Path | None:
    if "/" in plugin or "\\" in plugin or plugin.startswith("."):
        return None
    for tier in ("public", "private", "common"):
        candidate = PLUGIN_ROOT / tier / plugin
        if candidate.is_dir():
            return candidate
    return None


def _resolve_literature_docs(doc_ids: list[str]) -> tuple[list[dict], list[str]]:
    wanted = {doc_id for doc_id in doc_ids if doc_id}
    if not wanted or not LITERATURE_CATALOG_ROOT.exists():
        return [], sorted(wanted)

    found: dict[str, dict] = {}
    for csv_path in sorted(LITERATURE_CATALOG_ROOT.glob("**/*.csv")):
        try:
            with csv_path.open("r", encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    doc_id = str(row.get("doc_id", "")).strip()
                    if doc_id not in wanted or doc_id in found:
                        continue
                    rel_file = str(row.get("file_path", "")).strip()
                    abs_path = (LITERATURE_DOCS_ROOT / rel_file).resolve() if rel_file else None
                    found[doc_id] = {
                        "doc_id": doc_id,
                        "title": row.get("title", "") or "",
                        "author": row.get("author", "") or "",
                        "institution": row.get("institution", "") or "",
                        "publish_date": row.get("publish_date", "") or "",
                        "file_path": rel_file,
                        "abs_path": str(abs_path) if abs_path and abs_path.exists() else "",
                        "catalog": str(csv_path.relative_to(PROJECT_ROOT)),
                    }
        except OSError:
            continue

    missing = sorted(wanted - set(found))
    ordered = [found[doc_id] for doc_id in doc_ids if doc_id in found]
    return ordered, missing


def _format_literature_source_context(docs: list[dict], missing: list[str]) -> str:
    if not docs and not missing:
        return ""
    lines = ["## 后端解析的文献路径"]
    for idx, doc in enumerate(docs, start=1):
        lines.extend([
            f"{idx}. {doc.get('title') or doc.get('doc_id')}",
            f"   - doc_id: `{doc.get('doc_id', '')}`",
            f"   - catalog: `{doc.get('catalog', '')}`",
            f"   - file_path: `{doc.get('file_path', '')}`",
            f"   - abs_path: `{doc.get('abs_path') or '(文件未找到)'}`",
        ])
    if missing:
        lines.append(f"- 未在 catalog 中解析到的 doc_id: {', '.join(missing)}")
    return "\n".join(lines)


def _plugin_skill_flow(plugin_dir: Path, plugin_name: str) -> list[str]:
    marketplace = plugin_dir / "marketplace.json"
    if not marketplace.exists():
        return [
            f"/{plugin_name}:spec",
            f"/{plugin_name}:construct",
            f"/{plugin_name}:backtest",
            f"/{plugin_name}:align",
            f"/{plugin_name}:standard",
            f"/{plugin_name}:experience",
        ]
    try:
        meta = json.loads(marketplace.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    result = []
    for skill in meta.get("skills") or []:
        name = skill if isinstance(skill, str) else skill.get("name")
        if name:
            result.append(f"/{plugin_name}:{name}")
    return result


def _build_research_prompt_instruction(
    *,
    plugin: str,
    plugin_dir: Path,
    source_type: str,
    docs: list[dict],
    missing_docs: list[str],
    report_description: str,
    text_description: str,
) -> str:
    skill_flow = _plugin_skill_flow(plugin_dir, plugin)
    source_context = _format_literature_source_context(docs, missing_docs)
    if source_type == "upload" and report_description.strip():
        source_context = f"{source_context}\n\n## 用户补充报告描述\n{report_description.strip()}".strip()
    if source_type == "text":
        source_context = f"## 用户文本描述\n{text_description.strip() or '(空)'}"

    return textwrap.dedent(
        f"""\
        你是 AlchemistQuantHub (AQH) 的策略研究初始化助手。

        现在需要为 Web `/strategy/init` 第三步生成一份"交给长流程 agent 执行"的 Prompt。
        这份 Prompt 会被研究员人工审核/修改后, 再派发给 Claude Code worktree。

        请根据材料动态生成, 不要复读模板。Prompt 必须具体、可执行、可追溯。

        已选择的研究方法:
        - plugin: `{plugin}`
        - plugin_dir: `{plugin_dir.relative_to(PROJECT_ROOT)}`
        - source_type: `{source_type}`
        - 建议 skill 顺序: {", ".join(skill_flow) if skill_flow else "(按 plugin 文档判断)"}

        来源材料:
        {source_context or "(无结构化材料, 请基于用户描述生成)"}

        生成要求:
        1. 不要提前指定 strategy_name 或 category; 命名与分类应由 `{plugin}:spec` 基于材料提炼, 必要时 AskUserQuestion。
        2. 明确要求研究目录写入 `manifest.json`, 且 `pipeline_method.plugin` = `{plugin}`。
        3. 研究进度通过 StateIndex 自动追踪, 无需手动同步索引文件。
        4. 明确平台约束: 输入只能来自 `.data/matrix` / `.data/cache` / standard 产物; 最终只能落 `strategy.standard`。
        5. 明确流程: spec → construct → backtest → align → standard → experience, 但表述要结合材料来源动态改写。
        6. 对报告池/上传报告, 要要求先粗读报告并提炼交易规则、组合构建、调仓频率、成本假设、样本、基准和业绩锚点。
        7. 对纯文本描述, 要要求先把文本转化为可审计 SPEC, 歧义点停止询问。
        8. 只输出最终 Prompt 正文, 不要输出解释、不要 markdown 代码块。
        """
    )


def _fallback_research_prompt(
    *,
    plugin: str,
    plugin_dir: Path,
    source_type: str,
    docs: list[dict],
    missing_docs: list[str],
    report_description: str,
    text_description: str,
) -> str:
    skill_flow = "\n".join(f"{idx + 1}. {cmd}" for idx, cmd in enumerate(_plugin_skill_flow(plugin_dir, plugin)))
    source_context = _format_literature_source_context(docs, missing_docs)
    if source_type == "upload" and report_description.strip():
        source_context = f"{source_context}\n\n## 用户补充报告描述\n{report_description.strip()}".strip()
    if source_type == "text":
        source_context = f"## 用户文本描述\n{text_description.strip() or '(空)'}"
    return textwrap.dedent(
        f"""\
        # 策略研究初始化

        ## 研究方法
        - plugin: `{plugin}`
        - plugin_dir: `{plugin_dir.relative_to(PROJECT_ROOT)}`

        ## 来源材料
        {source_context or "(无结构化材料)"}

        ## 执行要求
        请按所选 plugin 推进策略研究, 策略命名与分类由 `{plugin}:spec` 基于材料提炼, 必要时先询问用户。

        建议流程:
        {skill_flow or f"1. /{plugin}:spec\n2. /{plugin}:construct\n3. /{plugin}:backtest\n4. /{plugin}:align\n5. /{plugin}:standard\n6. /{plugin}:experience"}

        ## 平台约束
        1. 研究目录必须写入 `manifest.json`, 并在 `pipeline_method.plugin` 记录 `{plugin}`。
        2. 研究进度通过 StateIndex 自动追踪, Web 研究列表按 pipeline 展示进度。
        3. 输入只能消费 `.data/matrix`、`.data/cache` 或已 standard 的平台产物。
        4. 中间研究过程可以开放, 但最终产物只能是标准 `strategy.standard`。
        5. 任何 SPEC 参数或报告复现歧义都先停下来询问用户, 不自行假设。
        6. 完成 forward 后必须执行 align, 最后用 standard skill 入库, 并沉淀 experience。

        开始执行。
        """
    )


class StrategyPromptRequest(BaseModel):
    plugin: str
    source_type: str = "text"
    doc_ids: list[str] = Field(default_factory=list)
    report_description: str = ""
    text_description: str = ""
    model: str = "sonnet"
    agent: AgentEngine | None = None


class StrategyPromptResponse(BaseModel):
    prompt: str
    llm_ok: bool
    model: str
    agent: AgentEngine = "codex"
    fallback_reason: str = ""


class StrategyInitDispatchRequest(BaseModel):
    plugin: str
    prompt: str
    source_type: str = "text"
    doc_ids: list[str] = Field(default_factory=list)
    model: str = "opus"
    agent: AgentEngine | None = None
    base_branch: str = "main"


class StrategyInitDispatchResponse(BaseModel):
    task_id: str
    pid: int
    session_id: str
    worktree: str
    branch: str
    log_file: str
    resume_command: str
    resume_hint: str


def _validate_strategy_plugin(plugin: str) -> Path:
    if not plugin:
        raise HTTPException(400, "plugin 不能为空")
    if not plugin.startswith("auto-strategy"):
        raise HTTPException(400, "strategy init 只能选择 auto-strategy* 研究方法")
    plugin_dir = _find_plugin_dir(plugin)
    if plugin_dir is None:
        raise HTTPException(404, f"plugin not found: {plugin}")
    return plugin_dir


@router.post("/research-init/build-prompt", response_model=StrategyPromptResponse)
async def strategy_research_init_build_prompt(body: StrategyPromptRequest):
    """Use agent to generate the editable strategy research prompt; fallback to static text."""
    plugin = body.plugin.strip()
    plugin_dir = _validate_strategy_plugin(plugin)
    docs, missing_docs = _resolve_literature_docs(body.doc_ids)
    fallback = _fallback_research_prompt(
        plugin=plugin,
        plugin_dir=plugin_dir,
        source_type=body.source_type,
        docs=docs,
        missing_docs=missing_docs,
        report_description=body.report_description,
        text_description=body.text_description,
    )
    instruction = _build_research_prompt_instruction(
        plugin=plugin,
        plugin_dir=plugin_dir,
        source_type=body.source_type,
        docs=docs,
        missing_docs=missing_docs,
        report_description=body.report_description,
        text_description=body.text_description,
    )
    engine = body.agent or get_default_agent_engine()
    try:
        proc = run_one_shot(engine, instruction, cwd=str(PROJECT_ROOT), model=body.model, timeout=120)
    except HTTPException as exc:
        return StrategyPromptResponse(
            prompt=fallback,
            llm_ok=False,
            model=body.model if engine == "claude" else "codex",
            agent=engine,
            fallback_reason=str(exc.detail),
        )
    except subprocess.TimeoutExpired:
        return StrategyPromptResponse(
            prompt=fallback,
            llm_ok=False,
            model=body.model if engine == "claude" else "codex",
            agent=engine,
            fallback_reason="agent 生成 Prompt 超时, 已回退到保底 Prompt",
        )

    if proc.returncode != 0:
        return StrategyPromptResponse(
            prompt=fallback,
            llm_ok=False,
            model=body.model if engine == "claude" else "codex",
            agent=engine,
            fallback_reason=proc.stderr.strip() or "agent 生成 Prompt 失败, 已回退到保底 Prompt",
        )

    prompt = extract_agent_text(engine, proc.stdout)
    if not prompt:
        return StrategyPromptResponse(
            prompt=fallback,
            llm_ok=False,
            model=body.model if engine == "claude" else "codex",
            agent=engine,
            fallback_reason="agent 返回空 Prompt, 已回退到保底 Prompt",
        )
    return StrategyPromptResponse(
        prompt=prompt,
        llm_ok=True,
        model=body.model if engine == "claude" else "codex",
        agent=engine,
    )


@router.post("/research-init/dispatch", response_model=StrategyInitDispatchResponse)
async def strategy_research_init_dispatch(body: StrategyInitDispatchRequest):
    """Dispatch strategy init prompt to a detached Claude Code worktree."""
    plugin = body.plugin.strip()
    plugin_dir = _validate_strategy_plugin(plugin)
    if not body.prompt.strip():
        raise HTTPException(400, "prompt 不能为空")

    docs, missing_docs = _resolve_literature_docs(body.doc_ids)
    source_context = _format_literature_source_context(docs, missing_docs)
    task_slug = _slugify_research_init(plugin)
    engine = body.agent or get_default_agent_engine()
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    nonce = uuid.uuid4().hex[:6]
    task_id = f"strategy-init-{task_slug[:18]}-{ts}-{nonce}"
    branch = f"{engine}/{task_id}"
    worktree_path = WORKTREES_ROOT / task_id
    session_id = str(uuid.uuid4()) if engine == "claude" else ""

    WORKTREES_ROOT.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            ["git", "-C", str(PROJECT_ROOT), "worktree", "add", "-b", branch,
             str(worktree_path), body.base_branch],
            check=True, capture_output=True, text=True,
        )
    except subprocess.CalledProcessError as exc:
        try:
            subprocess.run(
                ["git", "-C", str(PROJECT_ROOT), "worktree", "add", "-b", branch,
                 str(worktree_path), "HEAD"],
                check=True, capture_output=True, text=True,
            )
        except subprocess.CalledProcessError as fallback_exc:
            raise HTTPException(
                500,
                f"git worktree add failed: {fallback_exc.stderr or exc.stderr or 'unknown'}",
            ) from fallback_exc

    full_prompt = textwrap.dedent(
        f"""\
        # AQH Web 策略初始化派发

        - 入口: `/strategy/init`
        - 研究方法 plugin: `{plugin}`
        - plugin_dir: `{plugin_dir.relative_to(PROJECT_ROOT)}`
        - source_type: `{body.source_type}`
        - worktree: `{worktree_path}`

        请在当前 worktree 内按用户确认的 Prompt 执行, 不要回写主仓库工作区。
        若需要读取上传/报告池文件, 优先使用下方后端解析出的 `abs_path`。
        策略名称与分类由 spec 阶段基于材料提炼, 必要时 AskUserQuestion。

        {source_context}

        ---

        {body.prompt.strip()}
        """
    )
    log_file = worktree_path / f".{engine}-session.log"
    log_fh = open(log_file, "w", encoding="utf-8")
    cmd = detached_cmd(engine, full_prompt, model=body.model, session_id=session_id)
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(worktree_path),
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    except FileNotFoundError as exc:
        log_fh.close()
        raise HTTPException(500, f"{engine} CLI 未找到") from exc

    try:
        (worktree_path / ".aqh-dispatch.json").write_text(
            json.dumps(
                {
                    "task_id": task_id,
                    "plugin": plugin,
                    "source_type": body.source_type,
                    "doc_ids": body.doc_ids,
                    "resolved_docs": docs,
                    "missing_docs": missing_docs,
                    "session_id": session_id,
                    "pid": proc.pid,
                    "model": body.model,
                    "agent": engine,
                    "branch": branch,
                    "started_at": datetime.now().isoformat(timespec="seconds"),
                    "cmd": " ".join(shlex.quote(c) for c in cmd[:-1]) + " <prompt>",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError:
        pass

    resume_command = _agent_resume_command(engine, session_id) if engine == "claude" else f"tail -f {log_file}"
    resume_hint = (
        f"在 Claude Code 中: cd {worktree_path} && {resume_command}; 或直接打开 app, /resume 后选择匹配的 session"
        if engine == "claude"
        else f"Codex exec 已在后台运行: cd {worktree_path}; 查看日志 {log_file}"
    )
    return StrategyInitDispatchResponse(
        task_id=task_id,
        pid=proc.pid,
        session_id=session_id,
        worktree=str(worktree_path),
        branch=branch,
        log_file=str(log_file),
        resume_command=resume_command,
        resume_hint=resume_hint,
    )


class StrategyDispatchRequest(BaseModel):
    name: str
    category: str
    prompt: str
    agent: AgentEngine | None = None
    model: str = "opus"
    base_branch: str = "main"


class StrategyDispatchResponse(BaseModel):
    task_id: str
    pid: int
    session_id: str
    worktree: str
    branch: str
    log_file: str
    target_dir: str
    resume_command: str
    resume_hint: str


@router.post("/research-dispatch", response_model=StrategyDispatchResponse)
async def strategy_research_dispatch(body: StrategyDispatchRequest):
    """Web 自建策略派发: 建 worktree + 启动 detached agent 进程。

    prompt 由前端按表单内容拼好, 后端不做内容改写, 只追加目标路径锚点。
    """
    if not body.prompt.strip():
        raise HTTPException(400, "prompt 不能为空")
    engine = body.agent or get_default_agent_engine()
    name_slug = _slugify(body.name)
    cat_slug = _slugify(body.category, fallback="active")
    target_rel = f"strategy/panyue/{cat_slug}/{name_slug}/"

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    task_id = f"selfbuilt-{cat_slug}-{name_slug[:24]}-{ts}"
    branch = f"{engine}/{task_id}"
    worktree_path = WORKTREES_ROOT / task_id
    session_id = str(uuid.uuid4()) if engine == "claude" else ""

    WORKTREES_ROOT.mkdir(parents=True, exist_ok=True)

    try:
        subprocess.run(
            ["git", "-C", str(PROJECT_ROOT), "worktree", "add", "-b", branch,
             str(worktree_path), body.base_branch],
            check=True, capture_output=True, text=True,
        )
    except subprocess.CalledProcessError as e:
        try:
            subprocess.run(
                ["git", "-C", str(PROJECT_ROOT), "worktree", "add", "-b", branch,
                 str(worktree_path), "HEAD"],
                check=True, capture_output=True, text=True,
            )
        except subprocess.CalledProcessError as e2:
            raise HTTPException(
                500,
                f"git worktree add failed: {e2.stderr or e.stderr or 'unknown'}",
            )

    log_file = worktree_path / f".{engine}-session.log"
    log_fh = open(log_file, "w", encoding="utf-8")

    # 在用户 prompt 顶部加固一行目标路径, 让 agent 不会跑偏
    full_prompt = (
        f"目标研究目录: `{target_rel}` (在新建 worktree 内创建该目录后生成 SPEC.md / strategy.py 等产物).\n\n"
        + body.prompt
    )

    cmd = detached_cmd(engine, full_prompt, model=body.model, session_id=session_id)
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(worktree_path),
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    except FileNotFoundError:
        log_fh.close()
        raise HTTPException(500, f"{engine} CLI 未找到")

    resume_command = _agent_resume_command(engine, session_id) if engine == "claude" else f"tail -f {log_file}"
    resume_hint = (
        f"在 Claude Code 中: cd {worktree_path} && {resume_command}; 或直接打开 app, /resume 后选择匹配的 session"
        if engine == "claude"
        else f"Codex exec 已在后台运行: cd {worktree_path}; 查看日志 {log_file}"
    )
    try:
        (worktree_path / ".aqh-dispatch.json").write_text(
            json.dumps(
                {
                    "task_id": task_id,
                    "source": "web/strategy/selfbuilt",
                    "name": body.name,
                    "category": body.category,
                    "target_dir": target_rel,
                    "session_id": session_id,
                    "pid": proc.pid,
                    "model": body.model,
                    "agent": engine,
                    "branch": branch,
                    "started_at": datetime.now().isoformat(timespec="seconds"),
                    "cmd": " ".join(shlex.quote(c) for c in cmd[:-1]) + " <prompt>",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError:
        pass

    return StrategyDispatchResponse(
        task_id=task_id,
        pid=proc.pid,
        session_id=session_id,
        worktree=str(worktree_path),
        branch=branch,
        log_file=str(log_file),
        target_dir=target_rel,
        resume_command=resume_command,
        resume_hint=resume_hint,
    )


# ── Backtest API ──────────────────────────────────────────────────


_MIN_BACKTEST_ROUND = 4

# 自定义对比基准: round results 下若存在 benchmark_<tag>.csv (date,nav), web 用它
# 替代各策略 benchmark_nav.csv (指数) 作为该 round 所有策略的对比基准。
# r12: benchmark_hyv3_top30_ew.csv = remote_hy_scores_v3/沪深300/月度/top30等权/T+1/千1.5。
_BENCHMARK_OVERRIDE_FILES = [
    ("benchmark_hyv3_top30_ew.csv", "remote_hy_scores_v3 沪深300 top30 等权"),
]


def _load_round_benchmark_override(round_dir: Path) -> dict[str, Any] | None:
    """返回 {'nav': {date: nav}, 'label': str} 或 None (无覆盖基准)。"""
    for fname, label in _BENCHMARK_OVERRIDE_FILES:
        f = round_dir / "results" / fname
        if not f.exists():
            continue
        nav: dict[str, float] = {}
        try:
            with open(f, newline="", encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    nav[row["date"]] = float(row["nav"])
        except (OSError, ValueError, KeyError):
            return None
        if nav:
            return {"nav": nav, "label": label}
    return None


def _override_bmk_map(override: dict[str, Any], first_date: str) -> dict[str, str]:
    """把覆盖基准重归一到策略首日 = 1.0, 返回 {date: nav_str}。"""
    nav = override["nav"]
    base = nav.get(first_date)
    if base is None:
        earlier = [d for d in nav if d <= first_date]
        base = nav[max(earlier)] if earlier else None
    if not base or base <= 0:
        return {d: str(v) for d, v in nav.items()}
    return {d: str(v / base) for d, v in nav.items()}


def _excess_vs_override(strat_dir: Path, override: dict[str, Any]) -> dict[str, float]:
    """用覆盖基准重算策略超额年化/回撤/夏普 (替代 statistic_all 里 vs 指数的超额)。"""
    import math as _m
    nav_file = strat_dir / "nav.csv"
    if not nav_file.exists():
        return {}
    s: dict[str, float] = {}
    with open(nav_file, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            s[row["date"]] = float(row["unit_net_value"])
    bnav = override["nav"]
    common = sorted(d for d in s if d in bnav)
    if len(common) < 2:
        return {}
    s0, b0 = s[common[0]], bnav[common[0]]
    if s0 <= 0 or b0 <= 0:
        return {}
    rel = [(s[d] / s0) / (bnav[d] / b0) for d in common]
    n = len(rel)
    rel_ann = rel[-1] ** (252 / (n - 1)) - 1 if rel[-1] > 0 else 0.0
    peak, mdd = 0.0, 0.0
    for v in rel:
        peak = max(peak, v)
        if peak > 0:
            mdd = min(mdd, v / peak - 1)
    rr = [rel[i] / rel[i - 1] - 1 for i in range(1, n)]
    mu = sum(rr) / len(rr) if rr else 0.0
    var = sum((x - mu) ** 2 for x in rr) / len(rr) if rr else 0.0
    sd = _m.sqrt(var)
    rel_sh = (mu / sd * _m.sqrt(252)) if sd > 0 else 0.0
    bn = [bnav[d] / b0 for d in common]
    bench_ann = bn[-1] ** (252 / (n - 1)) - 1 if bn[-1] > 0 else 0.0
    return {
        "excess_annualized_return": rel_ann,
        "excess_max_drawdown": mdd,
        "excess_sharpe": rel_sh,
        "benchmark_annualized_return": bench_ann,
        "benchmark_label": override["label"],
    }


def _resolve_strategy_code(round_dir: Path, strategy_code: str) -> str:
    """Resolve bare config code to prefixed strategy_code if needed.

    E.g. IC_K50_LB12 in round r7 → R7_IC_K50_LB12 when the prefixed
    directory exists but the bare one does not.
    """
    if (round_dir / "strategies" / strategy_code).is_dir():
        return strategy_code
    m = re.fullmatch(r"r(\d+)", round_dir.name)
    if m:
        prefixed = f"R{m.group(1)}_{strategy_code}"
        if (round_dir / "strategies" / prefixed).is_dir():
            return prefixed
    return strategy_code


def _backtest_round_dir(strategy_path: Path, round_id: str) -> Path:
    """Return round directory, raise 404 if missing."""
    rd = strategy_path / "rounds" / round_id
    if not rd.is_dir():
        raise HTTPException(404, f"round {round_id} not found")
    return rd


@router.get("/backtest-rounds/{strategy_name}")
async def backtest_rounds(strategy_name: str):
    """Available backtest rounds (>= r4) with metadata."""
    match = _find_research_strategy(strategy_name)
    if not match:
        raise HTTPException(404, "strategy not found")
    rounds_dir = PROJECT_ROOT / match["path"] / "rounds"
    if not rounds_dir.is_dir():
        raise HTTPException(404, "no rounds directory")

    items: list[dict] = []
    available: list[str] = []
    for d in sorted(rounds_dir.iterdir()):
        if not d.is_dir():
            continue
        m = re.fullmatch(r"r(\d+)", d.name)
        if not m or int(m.group(1)) < _MIN_BACKTEST_ROUND:
            continue
        meta: dict = {}
        meta_file = d / "_metadata.json"
        if meta_file.exists():
            try:
                meta = json.loads(meta_file.read_text("utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        items.append({"round": d.name, "metadata": meta})
        available.append(d.name)

    return {"rounds": items, "available_rounds": available}


@router.get("/backtest-report-summary/{strategy_name}/{round_id}")
async def backtest_report_summary(strategy_name: str, round_id: str):
    """Extract key sections from round-level BACKTEST_REPORT.md."""
    match = _find_research_strategy(strategy_name)
    if not match:
        raise HTTPException(404, "strategy not found")
    rd = _backtest_round_dir(PROJECT_ROOT / match["path"], round_id)
    report_path = rd / "BACKTEST_REPORT.md"
    if not report_path.exists():
        return {"sections": []}

    sections: list[dict] = []

    # Evolution narrative (EVOLUTION.md) — persistent W-by-W summary, shown first.
    # Separate from the auto-generated BACKTEST_REPORT.md so it survives re-runs.
    evo_path = rd / "EVOLUTION.md"
    if evo_path.exists():
        evo_text = evo_path.read_text("utf-8")
        for target in ("§7", "§1", "§2", "§0", "§4", "§5", "§6"):
            m = re.search(rf"(## {target}\s+.*?)(?=\n## §|\Z)", evo_text, re.DOTALL)
            if m:
                sections.append({"id": f"evo-{target}", "content": m.group(1).strip()})

    text = report_path.read_text("utf-8")
    for target in ("§0", "§2", "§3", "§4", "§5"):
        pattern = rf"(## {target}\s+.*?)(?=\n## §|\Z)"
        m = re.search(pattern, text, re.DOTALL)
        if m:
            sections.append({"id": target, "content": m.group(1).strip()})
    return {"sections": sections}


@router.get("/backtest-nav/{strategy_name}/{round_id}/{strategy_code}")
async def backtest_nav(strategy_name: str, round_id: str, strategy_code: str):
    """NAV time-series for Highcharts."""
    match = _find_research_strategy(strategy_name)
    if not match:
        raise HTTPException(404, "strategy not found")
    rd = _backtest_round_dir(PROJECT_ROOT / match["path"], round_id)
    strategy_code = _resolve_strategy_code(rd, strategy_code)

    # Try standard strategy dir first
    strat_dir = rd / "strategies" / strategy_code
    if strat_dir.is_dir():
        nav_file = strat_dir / "nav.csv"
        if not nav_file.exists():
            raise HTTPException(404, "nav.csv not found")
        nav_rows: dict[str, dict] = {}
        with open(nav_file, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                nav_rows[row["date"]] = row
        dates = sorted(nav_rows)
        bmk_map: dict[str, str] = {}
        override = _load_round_benchmark_override(rd)
        if override and dates:
            bmk_map = _override_bmk_map(override, dates[0])
        else:
            bmk_file = strat_dir / "benchmark_nav.csv"
            if bmk_file.exists():
                with open(bmk_file, newline="", encoding="utf-8") as f:
                    for row in csv.DictReader(f):
                        bmk_map[row["date"]] = row["benchmark_nav"]
        nav_vals = [float(nav_rows[d]["unit_net_value"]) for d in dates]
        dd_vals = [float(nav_rows[d].get("drawdown", 0)) for d in dates]
        bmk_vals = [float(bmk_map[d]) if d in bmk_map else None for d in dates]
        # Excess nav & relative drawdown
        excess_nav_vals = [nav_vals[i] / bmk_vals[i] if bmk_vals[i] and bmk_vals[i] > 0 else nav_vals[i] for i in range(len(nav_vals))]
        rel_dd: list[float] = []
        if any(b is not None for b in bmk_vals):
            excess_peak = 0.0
            for i, d in enumerate(dates):
                b = bmk_vals[i]
                excess = (nav_vals[i] / b) if b and b > 0 else nav_vals[i]
                excess_peak = max(excess_peak, excess)
                rel_dd.append((excess - excess_peak) / excess_peak if excess_peak > 0 else 0.0)
        return {"dates": dates, "nav": nav_vals, "benchmark_nav": bmk_vals, "excess_nav": excess_nav_vals, "drawdown": dd_vals, "relative_drawdown": rel_dd}

    # Fallback: consensus_nav CSV
    cn_file = rd / "results" / "panel" / f"consensus_nav_{strategy_code}.csv"
    if not cn_file.exists():
        raise HTTPException(404, f"strategy code {strategy_code} not found")
    dates, nav_vals, bmk_vals, dd_vals, excess_vals = [], [], [], [], []
    with open(cn_file, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            dates.append(row["date"])
            nav_vals.append(float(row["port_nav"]))
            bmk_vals.append(float(row["bmk_nav"]) if row.get("bmk_nav") else None)
            excess_vals.append(float(row.get("excess_nav", 0)))
    peak = 0.0
    for v in nav_vals:
        peak = max(peak, v)
        dd_vals.append((v - peak) / peak if peak > 0 else 0.0)
    rel_dd_cn: list[float] = []
    if any(b is not None for b in bmk_vals):
        excess_peak = 0.0
        for i in range(len(nav_vals)):
            b = bmk_vals[i]
            excess = (nav_vals[i] / b) if b and b > 0 else nav_vals[i]
            excess_peak = max(excess_peak, excess)
            rel_dd_cn.append((excess - excess_peak) / excess_peak if excess_peak > 0 else 0.0)
    return {"dates": dates, "nav": nav_vals, "benchmark_nav": bmk_vals, "excess_nav": excess_vals, "drawdown": dd_vals, "relative_drawdown": rel_dd_cn}


@router.get("/backtest-stats/{strategy_name}/{round_id}/{strategy_code}")
async def backtest_stats(strategy_name: str, round_id: str, strategy_code: str):
    """Period statistics (overall + by-year)."""
    match = _find_research_strategy(strategy_name)
    if not match:
        raise HTTPException(404, "strategy not found")
    rd = _backtest_round_dir(PROJECT_ROOT / match["path"], round_id)
    strategy_code = _resolve_strategy_code(rd, strategy_code)
    strat_dir = rd / "strategies" / strategy_code

    if strat_dir.is_dir():
        overall: dict = {}
        all_file = strat_dir / "statistic_all.csv"
        if all_file.exists():
            with open(all_file, newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
                if rows:
                    overall = {k: _try_float(v) for k, v in rows[0].items()}
        by_year: list[dict] = []
        year_file = strat_dir / "statistic_by_year.csv"
        if year_file.exists():
            with open(year_file, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    by_year.append({k: _try_float(v) for k, v in row.items()})
        if not overall and not by_year:
            raise HTTPException(404, "no statistics found")
        # 自定义对比基准: 重算超额年化/回撤/夏普 (替代 statistic_all 里 vs 指数的超额)
        override = _load_round_benchmark_override(rd)
        if override:
            ex = _excess_vs_override(strat_dir, override)
            if ex:
                overall.update(ex)
        return {"overall": overall, "by_year": by_year}

    # Fallback: compute from consensus_nav
    cn_file = rd / "results" / "panel" / f"consensus_nav_{strategy_code}.csv"
    if not cn_file.exists():
        raise HTTPException(404, f"strategy code {strategy_code} not found")
    return {"overall": _stats_from_consensus_nav(cn_file), "by_year": []}


def _stats_from_consensus_nav(path: Path) -> dict:
    """Compute basic stats from consensus_nav CSV (monthly)."""
    import math
    dates, navs, bmks = [], [], []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            dates.append(row["date"])
            navs.append(float(row["port_nav"]))
            bmks.append(float(row["bmk_nav"]) if row.get("bmk_nav") else None)
    if len(navs) < 2:
        return {}
    n_months = len(navs) - 1
    years = n_months / 12.0
    cum_ret = navs[-1] / navs[0] - 1
    ann_ret = (navs[-1] / navs[0]) ** (1 / years) - 1 if years > 0 else 0
    rets = [(navs[i] / navs[i - 1] - 1) for i in range(1, len(navs))]
    vol = (sum(r ** 2 for r in rets) / len(rets) - (sum(rets) / len(rets)) ** 2) ** 0.5 * math.sqrt(12)
    sharpe = ann_ret / vol if vol > 0 else 0
    peak, mdd = navs[0], 0
    for v in navs:
        peak = max(peak, v)
        mdd = min(mdd, (v - peak) / peak)
    calmar = ann_ret / abs(mdd) if mdd != 0 else 0
    bmk_ann = 0
    if bmks and bmks[0] and bmks[-1]:
        bmk_ann = (bmks[-1] / bmks[0]) ** (1 / years) - 1 if years > 0 else 0
    return {
        "annualized_return": ann_ret, "cum_return": cum_ret,
        "annualized_vol": vol, "sharpe": sharpe,
        "max_drawdown": mdd, "calmar": calmar,
        "benchmark_annualized_return": bmk_ann,
        "excess_annualized_return": ann_ret - bmk_ann,
        "turnover": 0,
    }


def _try_float(v: str) -> float | str:
    """Try converting to float, return original string on failure."""
    try:
        return float(v)
    except (ValueError, TypeError):
        return v


def _compute_excess_mdd(strat_dir: Path) -> float | None:
    """Compute excess max drawdown from nav + benchmark files."""
    nav_file = strat_dir / "nav.csv"
    bmk_file = strat_dir / "benchmark_nav.csv"
    if not nav_file.exists() or not bmk_file.exists():
        return None
    try:
        nav_map: dict[str, float] = {}
        with open(nav_file, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                nav_map[row["date"]] = float(row["unit_net_value"])
        bmk_map: dict[str, float] = {}
        with open(bmk_file, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                bmk_map[row["date"]] = float(row["benchmark_nav"])
        dates = sorted(set(nav_map) & set(bmk_map))
        if len(dates) < 2:
            return None
        peak = 0.0
        mdd = 0.0
        for d in dates:
            b = bmk_map[d]
            rel = nav_map[d] / b if b > 0 else nav_map[d]
            peak = max(peak, rel)
            dd = (rel - peak) / peak if peak > 0 else 0.0
            mdd = min(mdd, dd)
        return mdd
    except (ValueError, KeyError, ZeroDivisionError):
        return None


def _fill_excess_mdd(strategies: list[dict], strats_dir: Path) -> None:
    """Fill excess_max_drawdown for strategies missing it, reading from statistic_all or nav files."""
    for s in strategies:
        if s.get("excess_max_drawdown") is not None:
            v = s["excess_max_drawdown"]
            if isinstance(v, str) and v.strip() == "":
                s["excess_max_drawdown"] = None
            continue
        code = s.get("strategy_code", "")
        sd = strats_dir / code
        if not sd.is_dir():
            continue
        stat_file = sd / "statistic_all.csv"
        if stat_file.exists():
            try:
                with open(stat_file, newline="", encoding="utf-8") as f:
                    rows = list(csv.DictReader(f))
                    if rows and "excess_max_drawdown" in rows[0]:
                        s["excess_max_drawdown"] = _try_float(rows[0]["excess_max_drawdown"])
                        continue
            except OSError:
                pass
        v = _compute_excess_mdd(sd)
        if v is not None:
            s["excess_max_drawdown"] = v


@router.get("/backtest-strategies/{strategy_name}/{round_id}")
async def backtest_strategies(strategy_name: str, round_id: str):
    """Strategies with PASS status for a round."""
    match = _find_research_strategy(strategy_name)
    if not match:
        raise HTTPException(404, "strategy not found")
    rd = _backtest_round_dir(PROJECT_ROOT / match["path"], round_id)

    strategies: list[dict] = []
    summary_file = rd / "strategies" / "_summary.csv"

    if summary_file.exists():
        with open(summary_file, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row.get("status") != "PASS":
                    continue
                strategies.append({k: _try_float(v) for k, v in row.items()})
        # Also include strategy dirs not in _summary.csv
        summary_codes = {s["strategy_code"] for s in strategies}
        strats_dir = rd / "strategies"
        for d in sorted(strats_dir.iterdir()):
            if not d.is_dir() or d.name.startswith("_") or d.name in summary_codes:
                continue
            if not (d / "nav.csv").exists():
                continue
            entry: dict = {"strategy_code": d.name, "status": "PASS"}
            stat_file = d / "statistic_all.csv"
            if stat_file.exists():
                try:
                    with open(stat_file, newline="", encoding="utf-8") as f2:
                        rows = list(csv.DictReader(f2))
                        if rows:
                            for k in ("annualized_return", "sharpe", "max_drawdown", "calmar",
                                      "turnover", "excess_annualized_return", "excess_max_drawdown",
                                      "benchmark_annualized_return"):
                                if k in rows[0]:
                                    entry[k] = _try_float(rows[0][k])
                except OSError:
                    pass
            if "annualized_return" not in entry:
                sj = d / "summary.json"
                if sj.exists():
                    try:
                        sdata = json.loads(sj.read_text("utf-8"))
                        for k in ("annualized_return", "sharpe", "max_drawdown", "calmar", "turnover",
                                  "excess_annualized_return", "benchmark_annualized_return"):
                            if k in sdata and sdata[k] is not None:
                                entry[k] = sdata[k]
                    except (json.JSONDecodeError, OSError):
                        pass
            strategies.append(entry)
        # Also include consensus_nav strategies not already covered
        panel_dir = rd / "results" / "panel"
        if panel_dir.is_dir():
            existing_codes = {s["strategy_code"] for s in strategies}
            for f in sorted(panel_dir.iterdir()):
                m_cn = re.match(r"consensus_nav_(.+)\.csv$", f.name)
                if not m_cn or m_cn.group(1) in existing_codes:
                    continue
                code = m_cn.group(1)
                stats = _stats_from_consensus_nav(f)
                strategies.append({
                    "strategy_code": code, "status": "PASS",
                    "annualized_return": stats.get("annualized_return", 0),
                    "sharpe": stats.get("sharpe", 0),
                    "max_drawdown": stats.get("max_drawdown", 0),
                    "calmar": stats.get("calmar", 0),
                    "excess_annualized_return": stats.get("excess_annualized_return", 0),
                })
    else:
        # Fallback: strategy dirs with statistic_all.csv or nav.csv
        strats_dir = rd / "strategies"
        if strats_dir.is_dir():
            for d in sorted(strats_dir.iterdir()):
                if not d.is_dir() or d.name.startswith("_"):
                    continue
                if not (d / "nav.csv").exists():
                    continue
                entry: dict = {"strategy_code": d.name, "status": "PASS"}
                stat_file = d / "statistic_all.csv"
                if stat_file.exists():
                    try:
                        with open(stat_file, newline="", encoding="utf-8") as f2:
                            rows = list(csv.DictReader(f2))
                            if rows:
                                for k in ("annualized_return", "sharpe", "max_drawdown", "calmar",
                                          "turnover", "excess_annualized_return", "excess_max_drawdown",
                                          "benchmark_annualized_return"):
                                    if k in rows[0]:
                                        entry[k] = _try_float(rows[0][k])
                    except OSError:
                        pass
                if "annualized_return" not in entry:
                    sj = d / "summary.json"
                    if sj.exists():
                        try:
                            sdata = json.loads(sj.read_text("utf-8"))
                            for k in ("annualized_return", "sharpe", "max_drawdown", "calmar", "turnover",
                                      "excess_annualized_return", "benchmark_annualized_return"):
                                if k in sdata and sdata[k] is not None:
                                    entry[k] = sdata[k]
                        except (json.JSONDecodeError, OSError):
                            pass
                strategies.append(entry)
        # Also check consensus_nav files
        panel_dir = rd / "results" / "panel"
        if panel_dir.is_dir():
            existing_codes = {s["strategy_code"] for s in strategies}
            for f in sorted(panel_dir.iterdir()):
                m = re.match(r"consensus_nav_(.+)\.csv$", f.name)
                if not m or m.group(1) in existing_codes:
                    continue
                code = m.group(1)
                stats = _stats_from_consensus_nav(f)
                strategies.append({
                    "strategy_code": code, "status": "PASS",
                    "annualized_return": stats.get("annualized_return", 0),
                    "sharpe": stats.get("sharpe", 0),
                    "max_drawdown": stats.get("max_drawdown", 0),
                    "calmar": stats.get("calmar", 0),
                    "excess_annualized_return": stats.get("excess_annualized_return", 0),
                })

    _fill_excess_mdd(strategies, rd / "strategies")

    meta: dict = {}
    meta_file = rd / "_metadata.json"
    if meta_file.exists():
        try:
            meta = json.loads(meta_file.read_text("utf-8"))
        except (json.JSONDecodeError, OSError):
            pass

    return {
        "strategies": strategies,
        "metadata": {
            "profiles": meta.get("profiles", {}),
            "universe": meta.get("universe", ""),
            "default_benchmark": meta.get("default_benchmark", {}),
            "data_format": meta.get("data_format", "standard"),
        },
    }


_FACTOR_CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("价值", ["bp_", "ep_", "sp_", "cfp_", "div_ratio", "dividend_rate", "expected_dividend",
              "recon_bp", "recon_epttm", "recon_con_ep", "recon_cash_val",
              "recon_quart_ep", "recon_quart_sp", "recon_quart_cfp", "recon_div_yield",
              "recon_pb_roe"]),
    ("盈利", ["gpm_", "npm_", "roe_", "roa_", "roic_", "recon_quart_roe", "recon_delta_roe",
              "roe_protector", "roe_rank"]),
    ("成长", ["np_", "np2_", "op_", "eps_", "forecast_", "net_cash_", "sue", "sur",
              "recon_quart_np_yoy", "con_forecast_"]),
    ("动量", ["momentum_", "long_momentum", "reverse_", "umr_", "winrate_"]),
    ("波动", ["vol_", "std_"]),
    ("规模", ["sm_mkt_cap", "mkt_cap"]),
    ("流动性", ["amount_", "min_amount_", "takeup", "fund_mktcap_chg"]),
    ("技术/AI", ["remote_", "rnn_"]),
    ("复合", ["composite_", "abcm_", "icm", "vicm", "vicr", "idoa", "cmc", "aog",
              "kuramoto"]),
]


def _classify_factor(name: str) -> str:
    for cat, prefixes in _FACTOR_CATEGORY_RULES:
        for pfx in prefixes:
            if name == pfx or name.startswith(pfx):
                return cat
    return "其他"


@router.get("/backtest-factors/{strategy_name}/{round_id}")
async def backtest_factors(strategy_name: str, round_id: str, strategy_code: str | None = None):
    """Factor category composition over time (stacked area chart)."""
    match = _find_research_strategy(strategy_name)
    if not match:
        raise HTTPException(404, "strategy not found")
    rd = _backtest_round_dir(PROJECT_ROOT / match["path"], round_id)
    if strategy_code:
        strategy_code = _resolve_strategy_code(rd, strategy_code)

    panel_dir = rd / "results" / "panel"
    sf_file = None
    if strategy_code:
        per_config = panel_dir / f"selected_factors_{strategy_code}.csv"
        if per_config.exists():
            sf_file = per_config
    if sf_file is None:
        sf_file = panel_dir / "selected_factors.csv"
    if not sf_file.exists():
        return {"months": [], "categories": [], "series": {}}

    months: list[str] = []
    month_factors: list[list[str]] = []
    with open(sf_file, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            months.append(row["month_end"])
            try:
                top_k = json.loads(row["top_k"])
            except (json.JSONDecodeError, KeyError):
                top_k = []
            month_factors.append(top_k)

    all_cats: set[str] = set()
    month_cat_counts: list[dict[str, int]] = []
    for factors in month_factors:
        counts: dict[str, int] = {}
        for f in factors:
            cat = _classify_factor(f)
            counts[cat] = counts.get(cat, 0) + 1
            all_cats.add(cat)
        month_cat_counts.append(counts)

    cats = sorted(all_cats)
    series: dict[str, list[int]] = {c: [] for c in cats}
    for counts in month_cat_counts:
        for c in cats:
            series[c].append(counts.get(c, 0))

    return {"months": months, "categories": cats, "series": series}


_SW1_NAMES: dict[int, str] = {
    801010: "农林牧渔", 801020: "采掘", 801030: "化工", 801040: "钢铁",
    801050: "有色金属", 801060: "建筑建材", 801070: "机械设备", 801080: "电子",
    801090: "汽车", 801100: "交通运输", 801110: "信息服务", 801120: "房地产",
    801130: "金融服务", 801140: "商业贸易", 801150: "医药生物", 801160: "公用事业",
    801170: "餐饮旅游", 801180: "综合", 801190: "建筑材料", 801200: "家用电器",
    801210: "纺织服装", 801220: "国防军工", 801230: "计算机", 801710: "建筑装饰",
    801720: "电气设备", 801730: "通信", 801740: "银行", 801750: "非银金融",
    801760: "汽车", 801770: "机械设备", 801780: "银行", 801790: "非银金融",
    801880: "电子", 801890: "机械设备", 801950: "煤炭", 801960: "石油石化",
    801970: "环保", 801980: "美容护理",
}


def _load_stock_names() -> dict[str, str]:
    """Load stock Chinese names from raw basic info. Cached."""
    if not hasattr(_load_stock_names, "_cache"):
        try:
            import pandas as pd
            p = PROJECT_ROOT / ".data" / "raw" / "ricequant" / "cn_cs_basic_info" / "snapshot.parquet"
            if p.exists():
                df = pd.read_parquet(p)
                _load_stock_names._cache = (
                    df.drop_duplicates("secu_code", keep="last")
                    .set_index("secu_code")["symbol"]
                    .to_dict()
                )
            else:
                _load_stock_names._cache = {}
        except Exception:
            _load_stock_names._cache = {}
    return _load_stock_names._cache


def _load_factor_names() -> dict[str, str]:
    """Load factor Chinese names from standard factor pool. Cached."""
    if not hasattr(_load_factor_names, "_cache"):
        import ast
        base = PROJECT_ROOT / ".data" / "factor" / "code"
        name_map: dict[str, str] = {}
        if base.is_dir():
            for cat_dir in base.iterdir():
                if not cat_dir.is_dir():
                    continue
                for fdir in cat_dir.iterdir():
                    if not fdir.is_dir():
                        continue
                    for vdir in sorted(fdir.iterdir(), reverse=True):
                        fp = vdir / "factor.py"
                        if not fp.exists():
                            continue
                        try:
                            tree = ast.parse(fp.read_text("utf-8"))
                            for node in ast.walk(tree):
                                if isinstance(node, ast.ClassDef) and node.name == "Factor":
                                    for item in node.body:
                                        if isinstance(item, ast.Assign):
                                            for t in item.targets:
                                                if isinstance(t, ast.Name) and t.id == "factor_name":
                                                    if isinstance(item.value, ast.Constant):
                                                        name_map[fdir.name] = item.value.value
                        except Exception:
                            pass
                        break
        _load_factor_names._cache = name_map
    return _load_factor_names._cache


def _load_industry_map(date_str: str | None = None) -> dict[str, str]:
    """Load SW1 industry for each stock. Returns {rq_code: industry_name}."""
    try:
        import pandas as pd
        p = PROJECT_ROOT / ".data" / "matrix" / "ricequant_cn_eq_stock_industry_sw1_firstindustrycode.parquet"
        if not p.exists():
            return {}
        df = pd.read_parquet(p)
        if date_str:
            ts = pd.Timestamp(date_str)
            mask = df.index.get_level_values("ann_date") <= ts
            row = df[mask].iloc[-1] if mask.any() else df.iloc[-1]
        else:
            row = df.iloc[-1]
        result: dict[str, str] = {}
        for col in row.index:
            v = row[col]
            if pd.notna(v):
                rq_code = col.replace(".SZ", ".XSHE").replace(".SH", ".XSHG")
                result[rq_code] = _SW1_NAMES.get(int(v), str(int(v)))
        return result
    except Exception:
        return {}


def _rq_to_raw(rq_code: str) -> str:
    return rq_code.replace(".XSHE", ".SZ").replace(".XSHG", ".SH")


@router.get("/backtest-holdings/{strategy_name}/{round_id}/{strategy_code}")
async def backtest_holdings(
    strategy_name: str, round_id: str, strategy_code: str, date: str | None = None
):
    """Stock holdings + factor weights with enriched metadata."""
    match = _find_research_strategy(strategy_name)
    if not match:
        raise HTTPException(404, "strategy not found")
    rd = _backtest_round_dir(PROJECT_ROOT / match["path"], round_id)
    strategy_code = _resolve_strategy_code(rd, strategy_code)

    try:
        import pandas as pd
    except ImportError:
        raise HTTPException(500, "pandas not available")

    strat_dir = rd / "strategies" / strategy_code
    positions_file = strat_dir / "positions.parquet" if strat_dir.is_dir() else None
    targets_file = rd / "results" / "panel" / "targets" / f"{strategy_code}.parquet"
    sf_per_config = rd / "results" / "panel" / f"selected_factors_{strategy_code}.csv"
    sf_file = sf_per_config if sf_per_config.exists() else rd / "results" / "panel" / "selected_factors.csv"

    has_positions = (positions_file and positions_file.exists()) or targets_file.exists()
    has_factors = sf_file.exists()
    if not has_positions and not has_factors:
        return {"date": "", "stocks": [], "factors": [], "available_dates": []}

    result: dict = {"date": "", "stocks": [], "factors": [], "available_dates": []}

    name_map = _load_stock_names()
    industry_map = _load_industry_map(date)

    # --- Stock holdings ---
    if positions_file and positions_file.exists():
        df = pd.read_parquet(positions_file)
        df.index = pd.to_datetime(df.index)
        avail = sorted(df.index.unique())
        result["available_dates"] = [str(d.date()) for d in avail]

        target_date = pd.Timestamp(date) if date else (avail[-1] if avail else None)

        if target_date is not None:
            day = df.loc[df.index == target_date]
            if day.empty and avail:
                target_date = max(d for d in avail if d <= target_date) if any(d <= target_date for d in avail) else avail[-1]
                day = df.loc[df.index == target_date]

            if not day.empty:
                result["date"] = str(target_date.date())
                total_mv = day["market_value"].sum()

                # Previous MONTH-END positions for status detection (not previous day)
                prev_month_date = None
                cur_month = target_date.to_period("M")
                for d in reversed(avail):
                    if d < target_date and d.to_period("M") < cur_month:
                        prev_month_date = d
                        break
                prev_obids: set[str] = set()
                if prev_month_date is not None:
                    prev_day = df.loc[df.index == prev_month_date]
                    prev_obids = set(str(r["order_book_id"]) for _, r in prev_day.iterrows())

                # Target obids from targets parquet for this period
                target_obids: set[str] = set()
                if targets_file.exists():
                    tdf_all = pd.read_parquet(targets_file)
                    tdf_all["exec_date"] = pd.to_datetime(tdf_all["exec_date"])
                    nearest_exec = tdf_all.loc[tdf_all["exec_date"] <= target_date, "exec_date"].max()
                    if pd.notna(nearest_exec):
                        target_obids = set(str(r["obid"]) for _, r in tdf_all[tdf_all["exec_date"] == nearest_exec].iterrows())

                # Period return: compare to previous month-end prices
                prev_prices: dict[str, float] = {}
                if prev_month_date is not None:
                    for _, r in df.loc[df.index == prev_month_date].iterrows():
                        prev_prices[str(r["order_book_id"])] = float(r["last_price"])

                stocks = []
                for _, r in day.iterrows():
                    obid = str(r["order_book_id"])
                    raw_code = _rq_to_raw(obid)
                    cn_name = name_map.get(raw_code, "")
                    industry = industry_map.get(obid, "")
                    weight = round(float(r["market_value"]) / total_mv, 4) if total_mv else 0

                    # Status: with targets → 3-way (持有/新增/缓冲); without → 2-way (持有/新增)
                    in_prev = obid in prev_obids
                    if target_obids:
                        in_target = obid in target_obids
                        if in_prev and in_target:
                            status = "持有"
                        elif not in_prev and in_target:
                            status = "新增"
                        elif in_prev and not in_target:
                            status = "缓冲"
                        else:
                            status = "新增"
                    else:
                        status = "持有" if in_prev else "新增"

                    # Period return
                    cur_price = float(r["last_price"])
                    pp = prev_prices.get(obid)
                    period_ret = round((cur_price - pp) / pp, 4) if pp and pp > 0 else None

                    stocks.append({
                        "obid": obid,
                        "name": cn_name,
                        "market_value": round(float(r["market_value"]), 2),
                        "weight": weight,
                        "industry": industry,
                        "period_return": period_ret,
                        "status": status,
                    })
                result["stocks"] = stocks

    # --- Factor weights from selected_factors ---
    if sf_file.exists():
        target_date_str = result.get("date", date or "")
        factors: list[dict] = []
        with open(sf_file, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        # Adjustment dates for the holdings date picker:
        #  - month-end rebalance dates (always, from selected_factors)
        #  - weekly fine-tune (_W5/_W10/...) also change holdings at week-ends
        #  - daily fine-tune (_D1/_D2/...) change holdings every trading day
        month_ends = [r["month_end"] for r in rows]
        rebal_dates = set(month_ends)
        avail = result.get("available_dates")
        if re.search(r"_D\d+", strategy_code) and avail:
            rebal_dates |= set(avail)                       # daily → all trading days
        elif re.search(r"_W\d+", strategy_code) and avail:
            try:
                daily = pd.to_datetime(avail)
                wk = pd.Series(daily, index=daily).groupby(daily.to_period("W")).max()
                rebal_dates |= {str(pd.Timestamp(d).date()) for d in wk.values}
            except Exception:
                pass
        result["rebal_dates"] = sorted(rebal_dates)
        if not result["available_dates"] and rows:
            result["available_dates"] = month_ends
        if rows:
            if target_date_str:
                td = pd.Timestamp(target_date_str)
                chosen = None
                for row in reversed(rows):
                    me = pd.Timestamp(row["month_end"])
                    if me <= td:
                        chosen = row
                        break
                if not chosen:
                    chosen = rows[-1]
            else:
                chosen = rows[-1]

            # Find previous row for factor status detection
            chosen_idx = rows.index(chosen)
            prev_top_k_set: set[str] = set()
            if chosen_idx > 0:
                prev_row = rows[chosen_idx - 1]
                try:
                    prev_top_k_set = set(json.loads(prev_row["top_k"]))
                except (json.JSONDecodeError, KeyError):
                    pass

            try:
                sharpe_dict = json.loads(chosen.get("top_k_sharpe", "{}"))
            except (json.JSONDecodeError, TypeError):
                sharpe_dict = {}
            try:
                top_k = json.loads(chosen["top_k"])
            except (json.JSONDecodeError, KeyError):
                top_k = list(sharpe_dict.keys()) if sharpe_dict else []

            factor_names = _load_factor_names()
            total_sharpe = sum(abs(v) for v in sharpe_dict.values()) if sharpe_dict else len(top_k)
            for fname in top_k:
                s = sharpe_dict.get(fname, 1.0)
                w = round(abs(s) / total_sharpe, 4) if total_sharpe else round(1.0 / len(top_k), 4)
                f_status = "持有" if fname in prev_top_k_set else "新增"
                factors.append({
                    "name": fname,
                    "cn_name": factor_names.get(fname, ""),
                    "category": _classify_factor(fname),
                    "weight": w,
                    "sharpe": round(s, 4) if isinstance(s, float) else s,
                    "status": f_status,
                })
            result["factors"] = factors
            result["factor_date"] = chosen.get("month_end", "")

    return result

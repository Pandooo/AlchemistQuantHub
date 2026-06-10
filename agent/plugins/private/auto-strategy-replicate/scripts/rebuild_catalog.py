#!/usr/bin/env python3
"""rebuild_catalog.py — 刷新 strategy research StateIndex 索引

扫描 strategy/<author>/ 下所有 research 项目, 确保 manifest.json 存在且字段完整,
然后触发 StateIndex scan_strategy_research() 写入 SQLite.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


SPEC_HEADER_FIELDS = [
    "strategy_code",
    "strategy_name",
    "author",
    "version",
    "category",
    "horizon",
    "asset",
    "turnover",
]
DEFAULT_PIPELINE_PLUGIN = "auto-strategy-replicate"
DEFAULT_PIPELINE_WORKFLOW_KIND = "replication"
DEFAULT_PIPELINE_COMMAND = "/auto-strategy-replicate:strategy"
DEFAULT_PIPELINE_SKILLS = ["spec", "construct", "backtest", "align", "standard", "experience"]


def parse_spec_header(spec_md: Path) -> dict:
    out = {}
    text = spec_md.read_text(encoding="utf-8", errors="ignore")
    for field in SPEC_HEADER_FIELDS:
        m = re.search(
            rf">\s*-\s*\*\*{field}\*\*\s*:\s*`?([^`\n]+?)`?\s*(?:←|$)",
            text,
            re.MULTILINE,
        )
        if m:
            out[field] = m.group(1).strip()
    m = re.search(r">\s*-\s*\*\*来源类型\*\*\s*:\s*`?([^`\n]+?)`?\s*$", text, re.MULTILINE)
    if m:
        out["origin"] = m.group(1).strip()
    m = re.search(r">\s*-\s*\*\*文献ID\*\*\s*:\s*`?([^`\n]+?)`?\s*$", text, re.MULTILINE)
    if m:
        out["doc_id"] = m.group(1).strip()
    else:
        m = re.search(r"文献\s*ID\s*[:：]\s*`?([A-Za-z0-9_]+)`?", text)
        if m:
            out["doc_id"] = m.group(1).strip()
    m = re.search(r">\s*-\s*\*\*来源报告\*\*\s*:\s*`?([^`\n]+?)`?\s*$", text, re.MULTILINE)
    if m:
        out["source_report_title"] = m.group(1).strip()
    else:
        m = re.search(r"^\s*[-*]\s*\*\*报告标题\*\*\s*:\s*([^\n]+)", text, re.MULTILINE)
        if m:
            out["source_report_title"] = m.group(1).strip()
    return out


def _load_manifest(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _write_manifest_if_changed(path: Path, payload: dict) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    path.write_text(text, encoding="utf-8")


def default_pipeline_method(origin: str | None = None) -> dict:
    return {
        "plugin": DEFAULT_PIPELINE_PLUGIN,
        "method": origin or "research_replication",
        "workflow_kind": DEFAULT_PIPELINE_WORKFLOW_KIND,
        "entry_command": DEFAULT_PIPELINE_COMMAND,
        "skills": DEFAULT_PIPELINE_SKILLS,
    }


def ensure_research_manifest(strategy_dir: Path, user: str, category: str, header: dict) -> dict:
    path = strategy_dir / "manifest.json"
    existing = _load_manifest(path)
    pipeline_method = {
        **default_pipeline_method(header.get("origin")),
        **(existing.get("pipeline_method") or {}),
    }
    payload = {
        **existing,
        "schema_version": existing.get("schema_version", "research_manifest.v1"),
        "domain": "strategy",
        "author": existing.get("author", user),
        "category": existing.get("category", category),
        "name": existing.get("name", strategy_dir.name),
        "strategy_code": header.get("strategy_code", existing.get("strategy_code", strategy_dir.name)),
        "strategy_name": header.get("strategy_name", existing.get("strategy_name", strategy_dir.name)),
        "path": str(strategy_dir),
        "spec_path": str(strategy_dir / "SPEC.md"),
        "pipeline_method": pipeline_method,
    }
    if header.get("origin"):
        payload["origin"] = header["origin"]
    if header.get("source_report_title"):
        payload["source_report"] = header["source_report_title"]
    if header.get("doc_id"):
        payload["doc_id"] = header["doc_id"]
    _write_manifest_if_changed(path, payload)
    return payload


def scan_rounds(strategy_dir: Path) -> list[dict]:
    rounds_dir = strategy_dir / "rounds"
    if not rounds_dir.exists():
        return []
    rows = []
    for round_dir in sorted(rounds_dir.iterdir()):
        if not round_dir.is_dir():
            continue
        m = re.match(r"r(\d+)$", round_dir.name)
        if not m:
            continue
        meta_path = round_dir / "_metadata.json"
        meta = {}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        rows.append(
            {
                "round_no": int(m.group(1)),
                "round": round_dir.name,
                "phases": meta.get("phases", {}),
                "strategy_codes": meta.get("strategy_codes", []),
                "backtest_suspect": meta.get("backtest_suspect"),
                "created_at": meta.get("created_at"),
                "last_updated_at": meta.get("last_updated_at"),
                "has_construct_log": (round_dir / "CONSTRUCT_LOG.md").exists(),
                "has_backtest_report": (round_dir / "BACKTEST_REPORT.md").exists(),
                "has_align_report": (round_dir / "ALIGN_REPORT.md").exists(),
            }
        )
    return sorted(rows, key=lambda r: r["round_no"])


def aggregate_phases(rounds: list[dict]) -> dict:
    phases = {
        "spec": "pending",
        "align_spec_only": "pending",
        "construct": "pending",
        "backtest": "pending",
        "align_full": "pending",
        "standardize": "pending",
        "experience": "pending",
    }
    for round_meta in rounds:
        raw_phases = round_meta.get("phases", {})
        for key, value in raw_phases.items():
            if value in ("done", "completed", "skipped"):
                if key == "align":
                    phases["align_full"] = value
                else:
                    phases[key] = value
        if round_meta.get("has_construct_log") and phases["construct"] == "pending":
            phases["construct"] = "completed"
        if round_meta.get("has_backtest_report"):
            phases["backtest"] = "completed"
        if round_meta.get("has_align_report"):
            phases["align_full"] = "completed"
    return phases


def scan_strategy_dir(strategy_dir: Path, user: str, category: str) -> dict | None:
    spec = strategy_dir / "SPEC.md"
    if not spec.exists():
        return None
    header = parse_spec_header(spec)
    manifest = ensure_research_manifest(strategy_dir, user, category, header)
    rounds = scan_rounds(strategy_dir)
    latest_round = rounds[-1]["round"] if rounds else None
    strategy_code = header.get("strategy_code", strategy_dir.name)

    phases = aggregate_phases(rounds)
    phases["spec"] = "completed"
    if (strategy_dir / "ALIGN_REPORT.md").exists():
        phases["align_spec_only"] = "completed"
    from quant_core.runtime.paths import strategy_code_root
    std_dir = strategy_code_root() / category / strategy_dir.name
    if std_dir.exists() and any(d.is_dir() and d.name.startswith("v") for d in std_dir.iterdir()):
        phases["standardize"] = "completed"
    # experience: 看 .data/experience/auto-strategy-replicate/<user>/strategies/<name>_v*.md
    exp_dir = Path(".data/experience/auto-strategy-replicate") / user / "strategies"
    if exp_dir.exists() and any(p.name.startswith(f"{strategy_dir.name}_v") for p in exp_dir.iterdir()):
        phases["experience"] = "completed"

    entry = {
        "strategy_code": strategy_code,
        "user": user,
        "category": category,
        "path": str(strategy_dir),
        "spec_version": header.get("version", "v0.1.0"),
        "source_report": header.get("source_report_title") or "(待解析)",
        "doc_id": header.get("doc_id"),
        "origin": header.get("origin") or manifest.get("origin") or "research_replication",
        "manifest_path": str(strategy_dir / "manifest.json"),
        "pipeline_method": manifest.get("pipeline_method") or default_pipeline_method(header.get("origin")),
        "strategy_classes_declared": (
            len(rounds[-1]["strategy_codes"]) if rounds and rounds[-1]["strategy_codes"] else None
        ),
        "phases": phases,
        "latest_round": latest_round,
    }
    if rounds:
        entry["backtest_suspect_latest"] = rounds[-1].get("backtest_suspect")
    return entry


def rebuild(research_root: Path, only_user: str | None = None) -> int:
    if not research_root.exists():
        print(f"ERROR: 研究根目录不存在: {research_root}", file=sys.stderr)
        return 2
    count = 0
    for user_dir in sorted(research_root.iterdir()):
        if not user_dir.is_dir() or user_dir.name.startswith(("_", ".")):
            continue
        if only_user and user_dir.name != only_user:
            continue
        for category_dir in sorted(user_dir.iterdir()):
            if not category_dir.is_dir() or category_dir.name.startswith(("_", ".")):
                continue
            for strategy_dir in sorted(category_dir.iterdir()):
                if not strategy_dir.is_dir():
                    continue
                entry = scan_strategy_dir(strategy_dir, user_dir.name, category_dir.name)
                if entry:
                    count += 1
    print(f"✅ manifest 刷新完成 (n_strategies={count})")
    return 0


def _sync_state_index() -> None:
    """刷新 StateIndex."""
    try:
        from quant_core.state_index.scanner import scan_strategy_research
        scan_strategy_research()
        print("✅ StateIndex strategy_research 已同步")
    except Exception as exc:
        print(f"⚠️  StateIndex 同步失败: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser(description="刷新 strategy research manifest + StateIndex")
    parser.add_argument("--root", default="strategy", help="research 根目录 (默认 strategy; 一级目录即 research)")
    parser.add_argument("--user", default=None, help="只重建某 user 的策略 (默认全用户)")
    args = parser.parse_args()
    rc = rebuild(Path(args.root), args.user)
    if rc == 0:
        _sync_state_index()
    return rc


if __name__ == "__main__":
    sys.exit(main())

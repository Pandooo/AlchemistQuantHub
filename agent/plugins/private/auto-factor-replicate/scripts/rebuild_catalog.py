#!/usr/bin/env python3
"""rebuild_catalog.py — 刷新 factor research StateIndex 索引

扫描 factor/<author>/ 下所有 research 项目, 确保 manifest.json 存在且字段完整,
然后触发 StateIndex scan_factor_research() 写入 SQLite.

退出码: 0=成功, 2=路径错误
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


SPEC_HEADER_FIELDS = [
    "factor_code", "factor_name", "author", "version", "category", "market", "frequency",
]
DEFAULT_PIPELINE_PLUGIN = "auto-factor-replicate"
DEFAULT_PIPELINE_WORKFLOW_KIND = "replication"
DEFAULT_PIPELINE_COMMAND = "/auto-factor-replicate:factor"
DEFAULT_PIPELINE_SKILLS = ["spec", "construct", "backtest", "align", "standard", "experience"]


def parse_spec_header(spec_md: Path) -> dict:
    """从 SPEC.md 头部提取 8 字段 + source_report + 文献ID + 架构路径."""
    out = {}
    text = spec_md.read_text(encoding="utf-8", errors="ignore")
    # SPEC header 格式: > - **field**: `value`
    for f in SPEC_HEADER_FIELDS:
        m = re.search(rf">\s*-\s*\*\*{f}\*\*\s*:\s*`?([^`\n]+?)`?\s*(?:←|$)", text, re.MULTILINE)
        if m:
            out[f] = m.group(1).strip()
    # 文献ID
    m = re.search(r"文献\s*ID\s*[:：]\s*([A-Za-z0-9_]+)", text)
    if m:
        out["doc_id"] = m.group(1)
    # 来源类型 / origin
    m = re.search(r">\s*-\s*\*\*来源类型\*\*\s*:\s*`?([^`\n]+?)`?\s*$", text, re.MULTILINE)
    if m:
        out["origin"] = m.group(1).strip()
    # source report — 优先 header 的 `来源报告` 字段, 次选 §0 报告标题
    m = re.search(r">\s*-\s*\*\*来源报告\*\*\s*:\s*`?([^`\n]+?)`?\s*$", text, re.MULTILINE)
    if m:
        out["source_report_title"] = m.group(1).strip()
    else:
        m = re.search(r"^\s*[-*]\s*\*\*报告标题\*\*\s*:\s*([^\n]+)", text, re.MULTILINE)
        if m:
            out["source_report_title"] = m.group(1).strip()
    # 架构路径
    m = re.search(r"架构路径\s*[:：]\s*([a-z_]+)", text)
    if m:
        out["architecture"] = m.group(1)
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


def ensure_research_manifest(factor_dir: Path, user: str, header: dict) -> dict:
    """创建/刷新 per-factor research manifest, 但不覆盖已有 pipeline_method 决策。"""
    path = factor_dir / "manifest.json"
    existing = _load_manifest(path)
    pipeline_method = {
        **default_pipeline_method(header.get("origin")),
        **(existing.get("pipeline_method") or {}),
    }
    payload = {
        **existing,
        "schema_version": existing.get("schema_version", "research_manifest.v1"),
        "domain": "factor",
        "author": existing.get("author", user),
        "name": existing.get("name", factor_dir.name),
        "factor_code": header.get("factor_code", existing.get("factor_code", factor_dir.name)),
        "factor_name": header.get("factor_name", existing.get("factor_name", factor_dir.name)),
        "path": str(factor_dir),
        "spec_path": str(factor_dir / "SPEC.md"),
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


def scan_rounds(factor_dir: Path) -> list[dict]:
    """扫 rounds/r*/_metadata.json, 按 round 号排序."""
    rounds_dir = factor_dir / "rounds"
    if not rounds_dir.exists():
        return []
    rows = []
    for d in sorted(rounds_dir.iterdir()):
        if not d.is_dir():
            continue
        m = re.match(r"r(\d+)$", d.name)
        if not m:
            continue
        meta_path = d / "_metadata.json"
        if not meta_path.exists():
            continue
        try:
            meta = json.loads(meta_path.read_text())
        except Exception:
            continue
        rows.append({
            "round_no": int(m.group(1)),
            "round": d.name,
            "phases": meta.get("phases", {}),
            "factor_codes": meta.get("factor_codes", []),
            "strategy_codes": meta.get("strategy_codes", []),
            "backtest_suspect": meta.get("backtest_suspect"),
            "align_full_summary": meta.get("align_full_summary"),
            "created_at": meta.get("created_at"),
            "last_updated_at": meta.get("last_updated_at"),
        })
    return rows


def aggregate_phases(rounds: list[dict]) -> dict:
    """聚合多轮 phases: 取最后一轮的状态作为当前 phase."""
    phases = {
        "spec": "pending",
        "align_spec_only": "pending",
        "construct": "pending",
        "backtest_factors": "pending",
        "backtest_strategies": "pending",
        "align_full": "pending",
        "standardize": "pending",
        "experience": "pending",
    }
    for r in rounds:
        for k, v in r["phases"].items():
            if v in ("done", "completed", "skipped"):
                phases[k] = v
    return phases


def scan_factor_dir(factor_dir: Path, user: str) -> dict | None:
    spec = factor_dir / "SPEC.md"
    if not spec.exists():
        return None
    header = parse_spec_header(spec)
    manifest = ensure_research_manifest(factor_dir, user, header)
    rounds = scan_rounds(factor_dir)
    latest_round = rounds[-1]["round"] if rounds else None
    factor_code = header.get("factor_code", factor_dir.name)
    factor_name = header.get("factor_name", factor_dir.name)

    # spec 一定 completed (SPEC.md 存在); align_spec_only 看 ALIGN_REPORT.md (因子根目录)
    aligned_spec_only = (factor_dir / "ALIGN_REPORT.md").exists()
    phases = aggregate_phases(rounds)
    phases["spec"] = "completed"
    if aligned_spec_only:
        phases["align_spec_only"] = "completed"
    # standardize: 看 code 域 <cat>/<name>/v* 是否存在
    cat = header.get("category", "other")
    from quant_core.runtime.paths import factor_code_root
    std_dir = factor_code_root() / cat / factor_dir.name
    if std_dir.exists() and any(d.is_dir() and d.name.startswith("v") for d in std_dir.iterdir()):
        phases["standardize"] = "completed"
    # experience: 看 .data/experience/auto-factor-replicate/<user>/factors/<name>_v*.md
    exp_dir = Path(".data/experience/auto-factor-replicate") / user / "factors"
    if exp_dir.exists() and any(p.name.startswith(f"{factor_dir.name}_v") for p in exp_dir.iterdir()):
        phases["experience"] = "completed"

    entry = {
        "factor_code": factor_code,
        "user": user,
        "path": str(factor_dir),
        "spec_version": header.get("version", "v0.1.0"),
        "source_report": header.get("source_report_title") or "(待解析)",
        "doc_id": header.get("doc_id"),
        "architecture": header.get("architecture", "single_stage"),
        "origin": header.get("origin") or manifest.get("origin") or "research_replication",
        "manifest_path": str(factor_dir / "manifest.json"),
        "pipeline_method": manifest.get("pipeline_method") or default_pipeline_method(header.get("origin")),
        "factor_classes_declared": len(rounds[-1]["factor_codes"]) if rounds and rounds[-1]["factor_codes"] else None,
        "phases": phases,
        "latest_round": latest_round,
    }
    # 把最后一轮 align 摘要拍平
    if rounds and rounds[-1].get("align_full_summary"):
        s = rounds[-1]["align_full_summary"]
        entry["align_full_latest"] = {
            "n_anchors_within": s.get("n_anchors_within"),
            "n_anchors_below": s.get("n_anchors_below"),
            "main_attribution": s.get("main_attribution"),
            "recommended_route": s.get("recommended_route"),
        }
    # 当前 suspect 状态
    if rounds:
        entry["backtest_suspect_latest"] = rounds[-1].get("backtest_suspect")
    return entry


def rebuild(research_root: Path, only_user: str | None = None) -> int:
    if not research_root.exists():
        print(f"ERROR: 研究根目录不存在: {research_root}", file=sys.stderr)
        return 2
    count = 0
    for user_dir in sorted(research_root.iterdir()):
        if not user_dir.is_dir() or user_dir.name.startswith("_") or user_dir.name.startswith("."):
            continue
        if only_user and user_dir.name != only_user:
            continue
        user = user_dir.name
        for factor_dir in sorted(user_dir.iterdir()):
            if not factor_dir.is_dir():
                continue
            entry = scan_factor_dir(factor_dir, user)
            if entry:
                count += 1
    print(f"✅ manifest 刷新完成 (n_factors={count})")
    return 0


def _sync_state_index() -> None:
    """刷新 StateIndex."""
    try:
        from quant_core.state_index.scanner import scan_factor_research
        scan_factor_research()
        print("✅ StateIndex factor_research 已同步")
    except Exception as exc:
        print(f"⚠️  StateIndex 同步失败: {exc}")


def main() -> int:
    p = argparse.ArgumentParser(description="刷新 factor research manifest + StateIndex")
    p.add_argument("--root", default="factor", help="research 根目录 (默认 factor; 一级目录即 research)")
    p.add_argument("--user", default=None, help="只重建某 user 的因子 (默认全用户)")
    args = p.parse_args()
    rc = rebuild(Path(args.root), args.user)
    if rc == 0:
        _sync_state_index()
    return rc


if __name__ == "__main__":
    sys.exit(main())

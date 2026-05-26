#!/usr/bin/env python3
"""rebuild_catalog.py — 重建 strategy/research/catalog.yaml。

派生原则 (P2): catalog.yaml = strategy/research/*/*/manifest.json + SPEC.md (header) + rounds/r*/_metadata.json 派生。

扫描规则:
- 策略根目录: 任何含 SPEC.md 的子目录 (strategy/research/<user>/<cat>/<name>/)
- manifest: strategy/research/<user>/<cat>/<name>/manifest.json, 缺失时补默认 pipeline_method
- header 字段: strategy_code / strategy_name / author / version / category / horizon / asset / turnover / source / 文献ID
- rounds: 扫 rounds/r*/_metadata.json, 取 phases / strategy_codes / suspect
- latest_round: max(r{N})
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

import yaml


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


class NoAliasDumper(yaml.SafeDumper):
    def ignore_aliases(self, data):  # noqa: ANN001
        return True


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
    std_dir = Path("strategy/standard") / category / strategy_dir.name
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


def rebuild(research_root: Path, out_path: Path, only_user: str | None = None) -> int:
    if not research_root.exists():
        print(f"ERROR: 研究根目录不存在: {research_root}", file=sys.stderr)
        return 2
    strategies = []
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
                    strategies.append(entry)
    out = {
        "_header": "派生索引, 由 agent/plugins/private/auto-strategy-replicate/scripts/rebuild_catalog.py 重建; 不手改; 编辑 SPEC.md header / manifest.json / rounds/r*/_metadata.json",
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "strategies": strategies,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        f.write(f"# {out['_header']}\n")
        f.write(f"# generated_at: {out['generated_at']}\n")
        yaml.dump(
            {"strategies": strategies},
            f,
            Dumper=NoAliasDumper,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        )
    print(f"✅ catalog rebuilt: {out_path} (n_strategies={len(strategies)})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="strategy/research", help="research 根目录 (默认 strategy/research)")
    parser.add_argument("--out", default="strategy/research/catalog.yaml", help="输出 catalog.yaml 路径")
    parser.add_argument("--user", default=None, help="只重建某 user 的策略 (默认全用户)")
    parser.add_argument("--dry-run", action="store_true", help="只打印不写盘")
    args = parser.parse_args()
    if args.dry_run:
        out = Path("/tmp/strategy_catalog.yaml.dryrun")
        rc = rebuild(Path(args.root), out, args.user)
        if rc == 0:
            print("---preview---")
            print(out.read_text(encoding="utf-8")[:2000])
        return rc
    return rebuild(Path(args.root), Path(args.out), args.user)


if __name__ == "__main__":
    sys.exit(main())

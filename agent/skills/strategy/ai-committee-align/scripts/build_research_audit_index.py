#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from _align_schema import hash_text


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _file_record(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "exists": False}
    text = path.read_text(encoding="utf-8") if path.suffix in {".json", ".md", ".txt"} else ""
    return {
        "path": str(path),
        "exists": True,
        "size": path.stat().st_size,
        "hash": hash_text(text) if text else None,
    }


def _latest_ledger_for_date(ledger_dir: Path, rebalance_date: str) -> Path | None:
    matches = sorted(ledger_dir.glob(f"{rebalance_date}__*.json"))
    if not matches:
        return None
    return max(matches, key=lambda path: (path.stat().st_mtime_ns, path.name))


def _row(round_dir: Path, rebalance_date: str) -> dict[str, Any]:
    feature = round_dir / "feature_packs" / f"{rebalance_date}.json"
    manifest = round_dir / "resource_manifests" / f"{rebalance_date}.json"
    prompt_dir = round_dir / "prompts" / rebalance_date
    executed_dir = prompt_dir / "executed"
    report = round_dir / "committee_reports" / f"{rebalance_date}.json"
    ledger = _latest_ledger_for_date(round_dir / "decision_ledger", rebalance_date)
    decision_process = round_dir / "decision_process" / f"{rebalance_date}.json"
    prompt_files = [p for p in prompt_dir.glob("*.md") if p.name != "RUNBOOK.md"] if prompt_dir.exists() else []
    executed_prompt_files = [p for p in executed_dir.glob("*.md") if p.name != "RUNBOOK.md"] if executed_dir.exists() else []
    executed_response_count = sum(1 for p in executed_prompt_files if p.with_suffix(".json").exists())
    row: dict[str, Any] = {
        "rebalance_date": rebalance_date,
        "feature_pack": _file_record(feature),
        "resource_manifest": _file_record(manifest),
        "prompt_dir": str(prompt_dir),
        "prompt_count": len(prompt_files),
        "executed_dir": str(executed_dir),
        "executed_prompt_count": len(executed_prompt_files),
        "executed_response_count": executed_response_count,
        "execution_manifest": _file_record(executed_dir / "execution_manifest.json"),
        "committee_report": _file_record(report),
        "ledger": _file_record(ledger) if ledger else {"path": None, "exists": False},
        "decision_process": _file_record(decision_process),
    }
    if feature.exists():
        pack = _read_json(feature)
        row["asof_date"] = pack.get("asof_date")
        row["feature_pack_hash"] = pack.get("feature_pack_hash")
        row["factor_count"] = len(pack.get("factor_summaries") or {})
        row["universe_n"] = (pack.get("universe") or {}).get("n_symbols")
    if report.exists():
        payload = _read_json(report)
        decision = payload.get("manager_decision") or {}
        row["manager_status"] = decision.get("status")
        row["selected_factor_count"] = len(decision.get("selected_factors") or [])
        row["target_weight_count"] = len(decision.get("target_weights") or {})
        row["llm_provider"] = payload.get("llm_provider")
        row["model"] = payload.get("model")
    return row


def _markdown(index: dict[str, Any]) -> str:
    lines = [
        "# AI Committee Research Audit Index",
        "",
        f"- round_dir: `{index['round_dir']}`",
        f"- rows: {index['n_rows']}",
        "",
        "| rebalance | asof | feature | prompts | executed | report | ledger | process | factors | target_weights | manager |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in index["rows"]:
        lines.append(
            "| {rebalance} | {asof} | {feature} | {prompts} | {executed} | {report} | {ledger} | {process} | {factors} | {targets} | {manager} |".format(
                rebalance=row["rebalance_date"],
                asof=row.get("asof_date", ""),
                feature="Y" if row["feature_pack"]["exists"] else "N",
                prompts=row["prompt_count"],
                executed=f"{row['executed_prompt_count']}/{row['executed_response_count']}",
                report="Y" if row["committee_report"]["exists"] else "N",
                ledger="Y" if row["ledger"]["exists"] else "N",
                process="Y" if row["decision_process"]["exists"] else "N",
                factors=row.get("factor_count", ""),
                targets=row.get("target_weight_count", ""),
                manager=row.get("manager_status", ""),
            )
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an audit index for AI committee research artifacts")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--output-json", default=None)
    parser.add_argument("--output-md", default=None)
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    dates = {
        path.stem
        for folder in ("feature_packs", "resource_manifests", "committee_reports", "decision_process")
        for path in (round_dir / folder).glob("*.json")
        if not path.name.endswith(".raw.json")
    }
    dates.update(path.name for path in (round_dir / "prompts").glob("*") if path.is_dir())
    rows = [_row(round_dir, date) for date in sorted(dates)]
    index = {
        "schema_version": "ai_committee_research_audit_index.v1",
        "round_dir": str(round_dir),
        "n_rows": len(rows),
        "rows": rows,
    }
    out_json = Path(args.output_json) if args.output_json else round_dir / "results" / "research_audit_index.json"
    out_md = Path(args.output_md) if args.output_md else round_dir / "results" / "RESEARCH_AUDIT_INDEX.md"
    _write_json(out_json, index)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(_markdown(index), encoding="utf-8")
    print(out_json)
    print(out_md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

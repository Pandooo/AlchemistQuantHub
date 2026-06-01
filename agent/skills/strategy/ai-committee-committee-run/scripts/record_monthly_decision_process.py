#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from _process_log import write_decision_process_record


def _write_json(path: str | Path, data: Any) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _latest_ledger_for_date(ledger_dir: Path, rebalance_date: str) -> Path | None:
    matches = sorted(ledger_dir.glob(f"{rebalance_date}__*.json"))
    if not matches:
        return None
    return max(matches, key=lambda path: (path.stat().st_mtime_ns, path.name))


def _date_in_range(date: str, start: str | None, end: str | None) -> bool:
    if start and date < start:
        return False
    if end and date > end:
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Record monthly AI committee decision process manifests")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--end-date", default=None)
    parser.add_argument("--stop-on-failure", action="store_true")
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    feature_dir = round_dir / "feature_packs"
    manifest_dir = round_dir / "resource_manifests"
    prompt_root = round_dir / "prompts"
    diagnostics_dir = round_dir / "post_selection_diagnostics"
    report_dir = round_dir / "committee_reports"
    ledger_dir = round_dir / "decision_ledger"
    process_dir = round_dir / "decision_process"
    results_dir = round_dir / "results"
    artifacts: list[dict[str, Any]] = []
    exit_code = 0
    for report_path in sorted(report_dir.glob("*.json")):
        if report_path.name.endswith(".raw.json"):
            continue
        rebalance_date = report_path.stem
        if not _date_in_range(rebalance_date, args.start_date, args.end_date):
            continue
        feature_path = feature_dir / f"{rebalance_date}.json"
        resource_manifest_path = manifest_dir / f"{rebalance_date}.json"
        prompt_dir = prompt_root / rebalance_date / "executed"
        diagnostics_path = diagnostics_dir / f"{rebalance_date}.json"
        ledger_path = _latest_ledger_for_date(ledger_dir, rebalance_date)
        output_path = process_dir / f"{rebalance_date}.json"
        missing = [
            str(path)
            for path in (feature_path, resource_manifest_path, prompt_dir, report_path)
            if not path.exists()
        ]
        if ledger_path is None:
            missing.append(str(ledger_dir / f"{rebalance_date}__*.json"))
        item: dict[str, Any] = {
            "rebalance_date": rebalance_date,
            "feature_pack": str(feature_path),
            "resource_manifest": str(resource_manifest_path),
            "prompt_dir": str(prompt_dir),
            "post_selection_diagnostics": str(diagnostics_path) if diagnostics_path.exists() else None,
            "committee_report": str(report_path),
            "ledger": str(ledger_path) if ledger_path else None,
            "decision_process": str(output_path),
        }
        if missing:
            item["status"] = "missing_inputs"
            item["missing"] = missing
            artifacts.append(item)
            exit_code = 1
            if args.stop_on_failure:
                break
            continue
        write_decision_process_record(
            output_path=output_path,
            feature_pack_path=feature_path,
            prompt_dir=prompt_dir,
            resource_manifest_path=resource_manifest_path,
            post_selection_diagnostics_path=diagnostics_path if diagnostics_path.exists() else None,
            committee_report_path=report_path,
            ledger_path=ledger_path,
        )
        item["status"] = "recorded"
        artifacts.append(item)

    summary = {
        "schema_version": "ai_committee_monthly_decision_process_summary.v1",
        "round_dir": str(round_dir),
        "n_attempted": len(artifacts),
        "artifacts": artifacts,
    }
    summary_path = results_dir / "decision_process_batch_summary.json"
    _write_json(summary_path, summary)
    print(summary_path)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from _ledger_schema import append_ledger_record, build_ledger_record, validate_ledger_record


def _read_json(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: str | Path, data: Any) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _date_in_range(date: str, start: str | None, end: str | None) -> bool:
    if start and date < start:
        return False
    if end and date > end:
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Append monthly AI committee reports into decision ledger")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--end-date", default=None)
    parser.add_argument("--require-target-weights", action="store_true")
    parser.add_argument("--stop-on-failure", action="store_true")
    args = parser.parse_args()

    round_dir = Path(args.round_dir)
    feature_dir = round_dir / "feature_packs"
    report_dir = round_dir / "committee_reports"
    ledger_dir = round_dir / "decision_ledger"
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
        item: dict[str, Any] = {
            "rebalance_date": rebalance_date,
            "feature_pack": str(feature_path),
            "committee_report": str(report_path),
        }
        if not feature_path.exists():
            item["status"] = "missing_feature_pack"
            artifacts.append(item)
            exit_code = 1
            if args.stop_on_failure:
                break
            continue
        feature_pack = _read_json(feature_path)
        report = _read_json(report_path)
        target_weights = (report.get("manager_decision") or {}).get("target_weights") or {}
        if args.require_target_weights and not target_weights:
            item["status"] = "missing_target_weights"
            artifacts.append(item)
            exit_code = 1
            if args.stop_on_failure:
                break
            continue
        try:
            record = build_ledger_record(feature_pack, report)
            issues = validate_ledger_record(record)
            if issues:
                raise ValueError("; ".join(issues))
            ledger_path = append_ledger_record(record, ledger_dir)
        except Exception as exc:  # noqa: BLE001
            item["status"] = "failed"
            item["error"] = f"{type(exc).__name__}: {exc}"
            artifacts.append(item)
            exit_code = 1
            if args.stop_on_failure:
                break
            continue
        item.update({
            "status": "appended",
            "ledger": str(ledger_path),
            "n_target_weights": len(target_weights),
        })
        artifacts.append(item)

    summary = {
        "schema_version": "ai_committee_monthly_ledger_summary.v1",
        "round_dir": str(round_dir),
        "n_attempted": len(artifacts),
        "artifacts": artifacts,
    }
    summary_path = results_dir / "ledger_batch_summary.json"
    _write_json(summary_path, summary)
    print(summary_path)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

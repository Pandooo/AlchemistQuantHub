#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from _ledger_schema import (
    append_ledger_record,
    build_ledger_record,
    validate_ledger_record,
)


def _load(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def build_record(feature_pack: dict, committee_report: dict) -> dict:
    return build_ledger_record(feature_pack, committee_report)


def main() -> int:
    parser = argparse.ArgumentParser(description="AI committee decision ledger")
    sub = parser.add_subparsers(dest="command", required=True)

    append_p = sub.add_parser("append")
    append_p.add_argument("--feature-pack", required=True)
    append_p.add_argument("--committee-report", required=True)
    append_p.add_argument("--ledger-dir", required=True)

    validate_p = sub.add_parser("validate")
    validate_p.add_argument("ledger_file")

    args = parser.parse_args()
    if args.command == "append":
        record = build_record(_load(args.feature_pack), _load(args.committee_report))
        path = append_ledger_record(record, args.ledger_dir)
        print(path)
        return 0
    if args.command == "validate":
        issues = validate_ledger_record(_load(args.ledger_file))
        if issues:
            print(json.dumps({"status": "FAIL", "issues": issues}, ensure_ascii=False, indent=2))
            return 1
        print(json.dumps({"status": "PASS", "issues": []}, ensure_ascii=False, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

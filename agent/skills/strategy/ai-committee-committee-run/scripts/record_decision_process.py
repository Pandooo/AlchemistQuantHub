#!/usr/bin/env python3
from __future__ import annotations

import argparse

from _process_log import write_decision_process_record


def main() -> int:
    parser = argparse.ArgumentParser(description="Record a full AI committee decision process manifest")
    parser.add_argument("--feature-pack", required=True)
    parser.add_argument("--prompt-dir", required=True)
    parser.add_argument("--resource-manifest", default=None)
    parser.add_argument("--post-selection-diagnostics", default=None)
    parser.add_argument("--committee-report", default=None)
    parser.add_argument("--ledger", default=None)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    out = write_decision_process_record(
        output_path=args.output,
        feature_pack_path=args.feature_pack,
        prompt_dir=args.prompt_dir,
        resource_manifest_path=args.resource_manifest,
        post_selection_diagnostics_path=args.post_selection_diagnostics,
        committee_report_path=args.committee_report,
        ledger_path=args.ledger,
    )
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

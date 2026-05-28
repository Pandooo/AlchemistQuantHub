#!/usr/bin/env python3
"""CLI for factor score timing / leakage audit."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.factor.leakage_audit import audit_factor_timing  # noqa: E402


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit factor score timing / leakage risks.")
    parser.add_argument("factor_dir")
    parser.add_argument("--rebalance-period", type=int, required=True)
    parser.add_argument("--entry-lag", type=int, required=True)
    parser.add_argument("--output", default="", help="Optional JSON output path.")
    args = parser.parse_args(argv)

    factor_dir = Path(args.factor_dir)
    score = pd.read_parquet(factor_dir / "score.parquet")
    score.index = pd.to_datetime(score.index)
    report = audit_factor_timing(
        score,
        {},
        entry_lag=args.entry_lag,
        factor_dir=str(factor_dir),
    )
    payload = report.to_dict()
    payload.setdefault("metadata", {})["rebalance_period"] = int(args.rebalance_period)
    text = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    print(text)
    return 1 if report.status == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())

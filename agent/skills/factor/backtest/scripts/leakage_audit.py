"""CLI for factor artifact timing / leakage audit."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.factor.leakage_audit import audit_factor_artifacts  # noqa: E402


def _parse_horizons(value: str) -> list[int]:
    horizons = [int(x.strip()) for x in value.split(",") if x.strip()]
    if not horizons:
        raise argparse.ArgumentTypeError("horizons must contain at least one integer")
    return horizons


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit factor artifact timing / leakage risks.")
    parser.add_argument("factor_dir")
    parser.add_argument("--horizons", required=True, type=_parse_horizons, help="Comma-separated horizons, e.g. 10")
    parser.add_argument("--entry-lag", type=int, required=True)
    parser.add_argument("--output", default="", help="Optional JSON output path.")
    args = parser.parse_args(argv)

    report = audit_factor_artifacts(args.factor_dir, horizons=args.horizons, entry_lag=args.entry_lag)
    text = report.to_json()
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    print(text)
    return 1 if report.status == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())

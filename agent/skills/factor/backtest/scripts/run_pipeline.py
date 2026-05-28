#!/usr/bin/env python3
"""Deprecated entrypoint.

The factor backtest skill is now split into two explicit scripts:

1. run_factor.py   — FactorRunner score calculation
2. run_backtest.py — standard run_score_backtest outputs

This file intentionally does not keep compatibility behavior. Update callers
to invoke the two scripts in sequence.
"""

from __future__ import annotations

import sys


def main() -> int:
    print(
        "run_pipeline.py 已废弃且不再兼容。请依次调用:\n"
        "  .venv/bin/python3 agent/skills/factor/backtest/scripts/run_factor.py ...\n"
        "  .venv/bin/python3 agent/skills/factor/backtest/scripts/run_backtest.py ...",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

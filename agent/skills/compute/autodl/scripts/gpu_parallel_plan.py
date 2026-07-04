#!/usr/bin/env python3
"""AutoDL GPU parallel planning wrapper.

This script intentionally delegates the deterministic calculation to
quant_core.runtime.gpu_parallel. It is a skill-facing convenience entrypoint.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quant_core.runtime.gpu_parallel import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())

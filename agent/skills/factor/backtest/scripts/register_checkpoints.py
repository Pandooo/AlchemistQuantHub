"""CLI wrapper for model checkpoint registry generation."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.runtime.checkpoint_registry import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())

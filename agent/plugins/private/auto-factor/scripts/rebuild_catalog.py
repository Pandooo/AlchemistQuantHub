#!/usr/bin/env python3
"""Compatibility wrapper for the old auto-factor catalog rebuild path."""
from __future__ import annotations

import runpy
from pathlib import Path


TARGET = (
    Path(__file__).resolve().parents[1]
    / ".."
    / "auto-factor-replicate"
    / "scripts"
    / "rebuild_catalog.py"
).resolve()


if __name__ == "__main__":
    runpy.run_path(str(TARGET), run_name="__main__")

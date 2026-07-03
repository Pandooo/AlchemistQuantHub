"""smoke — 冒烟测试 (读 matrix → demo 因子 → IC)。"""
from __future__ import annotations

import argparse

from AQH.workspace import VENV_PY, _run


def cmd_smoke(args: argparse.Namespace) -> int:
    print("🔥 aqh smoke — 读 matrix → demo 因子 → IC")
    r = _run([str(VENV_PY), "-m", "pytest", "tests/smoke", "-q", "-s"])
    print("✅ smoke 通过" if r.returncode == 0 else "❌ smoke 失败")
    return r.returncode

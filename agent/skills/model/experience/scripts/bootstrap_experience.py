#!/usr/bin/env python3
"""bootstrap_experience.py — 初始化 .data/experience/model/{user}/ 三级结构.

走 quant_core.experience.ExperienceStore(domain='model').ensure_structure(user).

用法:
    .venv/bin/python3 agent/skills/model/experience/scripts/bootstrap_experience.py \\
        --user panyue
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.experience import ExperienceStore  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--user", default="default")
    args = p.parse_args()
    store = ExperienceStore(domain="model")
    store.ensure_structure(args.user)
    print(f"[OK] .data/experience/model/{args.user}/ 三级结构初始化")
    print(f"     - entries/")
    print(f"     - factors/   (实际 model 版本笔记目录; main API 当前用 factors/ 兼容名)")
    print(f"     - SUMMARY.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())

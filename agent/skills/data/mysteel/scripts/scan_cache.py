#!/usr/bin/env python3
"""Mysteel 缓存扫描。

用法:
  .venv/bin/python3 skills/mysteel/scripts/scan_cache.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from data.pipeline.base.cache_path import MYSTEEL_CACHE


def human_size(nbytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(nbytes) < 1024:
            return f"{nbytes:.1f} {unit}"
        nbytes /= 1024
    return f"{nbytes:.1f} TB"


def scan():
    if not MYSTEEL_CACHE.exists():
        print(f"缓存目录不存在: {MYSTEEL_CACHE}")
        return

    print(f"\n{'='*60}")
    print(f"  Mysteel 缓存扫描: {MYSTEEL_CACHE}")
    print(f"{'='*60}\n")

    total_files = 0
    total_size = 0

    for entry in sorted(MYSTEEL_CACHE.iterdir()):
        if entry.name.startswith("."):
            continue

        if entry.is_dir():
            files = list(entry.rglob("*"))
            files = [f for f in files if f.is_file()]
            dir_size = sum(f.stat().st_size for f in files)
            total_files += len(files)
            total_size += dir_size

            # 最新修改时间
            if files:
                latest = max(f.stat().st_mtime for f in files)
                from datetime import datetime
                latest_str = datetime.fromtimestamp(latest).strftime("%Y-%m-%d %H:%M")
            else:
                latest_str = "-"

            print(f"  📁 {entry.name:<40} {len(files):>4} 文件  {human_size(dir_size):>10}  最近: {latest_str}")
        elif entry.is_file():
            size = entry.stat().st_size
            total_files += 1
            total_size += size
            print(f"  📄 {entry.name:<40} {human_size(size):>10}")

    print(f"\n  合计: {total_files} 文件, {human_size(total_size)}")
    print()


if __name__ == "__main__":
    scan()

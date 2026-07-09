#!/usr/bin/env python3
"""扫描 .data/raw/ifind/ 下所有数据目录的状态，输出格式化表格。"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))
from data.pipeline.base.cache_path import IFIND_CACHE as CACHE_DIR


def _human_size(nbytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(nbytes) < 1024:
            return f"{nbytes:.1f} {unit}"
        nbytes /= 1024  # type: ignore[assignment]
    return f"{nbytes:.1f} PB"


def _freshness(mtime: float) -> tuple[str, str]:
    """返回 (日期字符串, 状态标记)。"""
    dt = datetime.fromtimestamp(mtime, tz=timezone.utc)
    age_days = (datetime.now(tz=timezone.utc) - dt).days
    if age_days <= 3:
        status = "OK"
    elif age_days <= 7:
        status = "WARN"
    else:
        status = "STALE"
    return dt.strftime("%Y-%m-%d"), status


def scan() -> list[dict]:
    if not CACHE_DIR.exists():
        print(f"缓存目录不存在: {CACHE_DIR}")
        return []

    results = []
    for entry in sorted(CACHE_DIR.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue

        files = list(entry.rglob("*.parquet"))
        file_count = len(files)
        total_size = sum(f.stat().st_size for f in files)

        if files:
            latest_mtime = max(f.stat().st_mtime for f in files)
            date_str, status = _freshness(latest_mtime)
        else:
            date_str, status = "N/A", "EMPTY"

        results.append({
            "name": entry.name,
            "files": file_count,
            "size": _human_size(total_size),
            "updated": date_str,
            "status": status,
        })

    return results


def main() -> None:
    results = scan()
    if not results:
        print("未发现 iFinD 缓存数据目录。")
        sys.exit(0)

    # 表头
    header = f"{'目录名':<45} {'文件数':>6} {'大小':>10} {'最近更新':>12} {'状态':>6}"
    print(header)
    print("-" * len(header))

    for r in results:
        print(f"{r['name']:<45} {r['files']:>6} {r['size']:>10} {r['updated']:>12} {r['status']:>6}")

    print(f"\n共 {len(results)} 个 iFinD 数据目录")


if __name__ == "__main__":
    main()

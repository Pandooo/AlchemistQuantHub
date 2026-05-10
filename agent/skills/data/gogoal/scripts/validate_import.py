"""GoGoal 导入数据验证工具。

检查 .data/raw/gogoal/ 中数据集的完整性和质量。

用法:
  .venv/bin/python3 skills/gogoal/scripts/validate_import.py --all
  .venv/bin/python3 skills/gogoal/scripts/validate_import.py cn_eq_consensus/
  .venv/bin/python3 skills/gogoal/scripts/validate_import.py cn_eq_consensus_roll/ --verbose
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from common.cache_path import GOGOAL_CACHE  # noqa: E402


def _sizeof_fmt(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(num) < 1024:
            return f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} TB"


def validate_dataset(dataset_path: Path, verbose: bool = False) -> tuple[int, int]:
    """验证单个数据集。返回 (pass_count, fail_count)。"""
    parquet_files = sorted(dataset_path.glob("*.parquet"))
    if not parquet_files:
        print(f"  ⚠️ 无 parquet 文件")
        return 0, 1

    passes, fails = 0, 0
    schemas = []
    total_rows = 0
    total_size = 0

    for pf in parquet_files:
        try:
            meta = pq.read_metadata(pf)
            schema = pq.read_schema(pf)
            rows = meta.num_rows
            size = pf.stat().st_size
            total_rows += rows
            total_size += size
            schemas.append(set(schema.names))

            if rows == 0:
                print(f"  ✗ {pf.name}: 空文件 (0 rows)")
                fails += 1
            else:
                passes += 1
                if verbose:
                    print(f"  ✓ {pf.name}: {rows:,} rows, {_sizeof_fmt(size)}")
        except Exception as e:
            print(f"  ✗ {pf.name}: 无法读取 ({e})")
            fails += 1

    # Schema 一致性检查
    if len(schemas) > 1:
        base = schemas[0]
        for i, s in enumerate(schemas[1:], 1):
            if s != base:
                diff = base.symmetric_difference(s)
                print(f"  ⚠️ Schema 不一致 ({parquet_files[i].name}): 差异列 {diff}")
                fails += 1

    # 摘要
    status = "✓" if fails == 0 else "✗"
    print(f"  {status} {dataset_path.name}: {len(parquet_files)} 文件, "
          f"{total_rows:,} rows, {_sizeof_fmt(total_size)}")
    return passes, fails


def main():
    parser = argparse.ArgumentParser(description="GoGoal 导入验证")
    parser.add_argument("dataset", nargs="?", help="数据集目录名 (如 cn_eq_consensus/)")
    parser.add_argument("--all", action="store_true", help="验证所有数据集")
    parser.add_argument("--verbose", "-v", action="store_true", help="显示每个文件详情")
    args = parser.parse_args()

    if not GOGOAL_CACHE.exists():
        print(f"错误: 缓存目录不存在 {GOGOAL_CACHE}")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  GoGoal Import Validation")
    print(f"  缓存: {GOGOAL_CACHE}")
    print(f"{'='*60}\n")

    total_pass, total_fail = 0, 0

    if args.all:
        datasets = sorted(d for d in GOGOAL_CACHE.iterdir()
                          if d.is_dir() and not d.name.startswith("."))
    elif args.dataset:
        ds_name = args.dataset.rstrip("/")
        ds_path = GOGOAL_CACHE / ds_name
        if not ds_path.exists():
            print(f"错误: 数据集不存在 {ds_path}")
            sys.exit(1)
        datasets = [ds_path]
    else:
        parser.print_help()
        sys.exit(1)

    for ds in datasets:
        p, f = validate_dataset(ds, verbose=args.verbose)
        total_pass += p
        total_fail += f

    print(f"\n{'─'*40}")
    print(f"  总计: {total_pass} PASS, {total_fail} FAIL")
    if total_fail > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()

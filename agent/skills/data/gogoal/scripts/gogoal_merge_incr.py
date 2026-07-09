"""GoGoal 增量数据合并工具。

将 incr.parquet 合并到 .data/raw/gogoal/ 的年度文件中。

算法 (PIT-safe concat-dedup):
  1. 读取 incr.parquet
  2. 从 manifest 读取 partition_col / pit_col / merge_key, 缺失时保守推断
  3. 按 partition_col 年份拆分增量数据
  4. 每年: concat → PIT 感知去重 → 排序 → 写回；绝不截断历史窗口

用法:
  .venv/bin/python3 skills/gogoal/scripts/gogoal_merge_incr.py /path/to/staged/
  .venv/bin/python3 skills/gogoal/scripts/gogoal_merge_incr.py .data/raw/gogoal/consensus_roll/
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from data.pipeline.base.cache_path import GOGOAL_CACHE  # noqa: E402
from data.pipeline.base.raw_incremental import merge_by_year as _merge_by_year  # noqa: E402


def _sizeof_fmt(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(num) < 1024:
            return f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} TB"


def merge_dataset(dataset_dir: Path, incr_path: Path | None = None, meta: dict | None = None):
    """合并单个数据集的增量数据。"""
    # 查找 incr.parquet
    if incr_path is None:
        incr_path = dataset_dir / "incr.parquet"
    if not incr_path.exists():
        print(f"  跳过 (无 incr.parquet): {dataset_dir.name}")
        return

    print(f"\n─── {dataset_dir.name} ───")
    if meta is None:
        meta = {
            "path_tmpl": f"{dataset_dir.name}" + "/{year}.parquet",
        }
    elif "path_tmpl" not in meta:
        meta = dict(meta)
        meta["path_tmpl"] = f"{dataset_dir.name}" + "/{year}.parquet"

    _merge_by_year(incr_path, meta, GOGOAL_CACHE, source="gogoal")

    # 删除 cache 内已消费的 incr.parquet；staging 临时目录保持只读。
    cache_incr = GOGOAL_CACHE / dataset_dir.name / "incr.parquet"
    if incr_path.resolve() == cache_incr.resolve() and incr_path.exists():
        incr_path.unlink()
        print("  已删除 incr.parquet")


def _load_incr_meta(root: Path) -> dict[str, dict]:
    manifest_path = root / "manifest.json"
    if not manifest_path.exists():
        return {}
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    return manifest.get("incr_meta", {}) or {}


def main():
    parser = argparse.ArgumentParser(description="GoGoal 增量数据合并")
    parser.add_argument("path", type=Path, help="数据集目录 (含 incr.parquet) 或顶级目录")
    args = parser.parse_args()

    target = args.path.resolve()
    if not target.exists():
        print(f"错误: 路径不存在 {target}")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  GoGoal Incremental Merge")
    print(f"  输入: {target}")
    print(f"{'='*60}")

    # 如果目标目录直接包含 incr.parquet → 单数据集
    if (target / "incr.parquet").exists():
        parent_meta = _load_incr_meta(target.parent)
        merge_dataset(target, meta=parent_meta.get(target.name))
    else:
        incr_meta = _load_incr_meta(target)
        # 扫描子目录
        merged_any = False
        for subdir in sorted(target.iterdir()):
            if subdir.is_dir() and (subdir / "incr.parquet").exists():
                merge_dataset(subdir, meta=incr_meta.get(subdir.name))
                merged_any = True
        if not merged_any:
            print("\n  未发现 incr.parquet 文件。")

    print("\n✅ 合并完成")


if __name__ == "__main__":
    main()

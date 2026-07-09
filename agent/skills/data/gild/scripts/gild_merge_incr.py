#!/usr/bin/env python3
"""聚源增量数据合并脚本 — 本地运行。

将 gild_export.py --incremental 产出的增量包合并到 .data/raw/gild/。
支持两种输入：
  1. gild_import.py 已解包的目录 (含 manifest.json)
  2. 原始 tar.gz 或 bin 分片目录 (自动解包)

工作原理:
  - snapshot 数据: 直接覆盖 .data/raw/gild/ 中对应文件 + 全行去重
  - by_year 增量 (incr.parquet):
    1. 读取增量数据
    2. 按 partition_col (业务期/交易日) 拆分到各年份
    3. 与缓存中对应年份 parquet concat，绝不按日期截断历史窗口
    4. 基于 merge_key 或 PIT 感知主键去重，保留同业务期的多 PIT 版本
    5. 写回缓存

用法:
    # 方式一: 先用 gild_import.py 解包，再合并
    .venv/bin/python3 skills/gild/scripts/gild_import.py .source/gild_export --dest /tmp/gild_incr
    .venv/bin/python3 skills/gild/scripts/gild_merge_incr.py /tmp/gild_incr

    # 方式二: 直接传入分片目录 (自动解包到临时目录)
    .venv/bin/python3 skills/gild/scripts/gild_merge_incr.py .source/gild_export
"""
from __future__ import annotations

import json
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
from data.pipeline.base.cache_path import GILD_CACHE as CACHE_DIR
from data.pipeline.base.raw_incremental import (
    copy_snapshot as _copy_snapshot,
    merge_by_year as _merge_by_year,
    merge_snapshot_incremental as _merge_snapshot_incremental,
)


# =============================================================================
# 解包工具 (精简版，兼容 gild_import.py 的打包格式)
# =============================================================================
def _reassemble_and_extract(src_dir: Path, dest: Path) -> Path:
    """拼接 bin 分片 → 解压 tar.gz → 返回数据根目录。"""
    src_dir = Path(src_dir)

    # 1. 查找 tar.gz 或 bin 分片
    tarballs = sorted(src_dir.glob("*.tar.gz"))
    parts = sorted(src_dir.glob("*.part*.bin"))

    if parts and not tarballs:
        # 拼接 bin 分片为 tar.gz
        tar_path = dest / "reassembled.tar.gz"
        print(f"  拼接 {len(parts)} 个分片...", end="", flush=True)
        with open(tar_path, "wb") as out:
            for p in parts:
                out.write(p.read_bytes())
        print(f" {tar_path.stat().st_size / 1024 / 1024:.1f} MB")
        tarballs = [tar_path]

    if not tarballs:
        return src_dir  # 可能已经是解压后的目录

    # 2. 解压每个 tar.gz
    for tb in tarballs:
        print(f"  解压 {tb.name}...", end="", flush=True)
        with tarfile.open(tb, "r:gz") as tar:
            tar.extractall(dest)
        print(" OK")

    # 3. 定位 manifest.json
    for candidate in [dest / "manifest.json", dest / "gild" / "manifest.json"]:
        if candidate.exists():
            return candidate.parent

    # 尝试子目录
    for d in dest.iterdir():
        if d.is_dir() and (d / "manifest.json").exists():
            return d

    return dest


# =============================================================================
# 合并逻辑
# =============================================================================
def merge_by_year(incr_path: Path, meta: dict, cache_dir: Path):
    """将增量 incr.parquet 按 PIT 合同合并到缓存的年份文件中。"""
    _merge_by_year(incr_path, meta, cache_dir, source="gild")


def copy_snapshot(src_path: Path, cache_dir: Path, rel_path: str):
    """复制 snapshot 文件到缓存 (覆盖)，写入前做全行去重。"""
    _copy_snapshot(src_path, cache_dir, rel_path)


def merge_snapshot_incr(incr_src: Path, meta: dict, cache_dir: Path):
    """将 snapshot 增量 incr.parquet 合并到 all.parquet。"""
    _merge_snapshot_incremental(incr_src, meta, cache_dir, source="gild")


# =============================================================================
# 主流程
# =============================================================================
def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    src_input = Path(sys.argv[1])
    if not src_input.exists():
        print(f"ERROR: 路径不存在: {src_input}")
        sys.exit(1)

    # 判断输入类型: 已解包目录 vs 原始分片
    manifest_path = None
    temp_dir = None
    data_root = None

    for candidate in [
        src_input / "manifest.json",
        src_input / "gild" / "manifest.json",
    ]:
        if candidate.exists():
            manifest_path = candidate
            data_root = candidate.parent
            break

    if manifest_path is None:
        # 需要解包
        temp_dir = Path(tempfile.mkdtemp(prefix="gild_incr_"))
        print(f"[解包] {src_input} → {temp_dir}")
        data_root = _reassemble_and_extract(src_input, temp_dir)
        manifest_path = data_root / "manifest.json"

    if not manifest_path or not manifest_path.exists():
        print(f"ERROR: 未找到 manifest.json")
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)
        sys.exit(1)

    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    is_incr = manifest.get("incremental", False)
    lookback = manifest.get("lookback_days")
    incr_meta = manifest.get("incr_meta", {})

    print(f"\n{'='*60}")
    print(f"聚源数据合并")
    print(f"  来源: {data_root}")
    print(f"  模式: {'增量' if is_incr else '全量'} "
          f"{'(最近 ' + str(lookback) + ' 天)' if lookback else ''}")
    print(f"  缓存: {CACHE_DIR.resolve()}")
    print(f"  数据集: {len(manifest.get('files', []))} 文件, "
          f"{manifest.get('total_rows', 0):,} 行")
    print(f"{'='*60}")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    merged_count = 0
    copied_count = 0

    for file_info in manifest.get("files", []):
        rel_path = file_info["path"]
        src_path = data_root / rel_path

        if not src_path.exists():
            print(f"\n[SKIP] {rel_path} — 文件不存在")
            continue

        # 判断文件类型: by_year 增量 / snapshot 增量 / 全量 snapshot
        is_byyear_incr = False
        is_snapshot_incr = False
        matched_meta = None
        if rel_path.endswith("/incr.parquet"):
            for ds_name, meta in incr_meta.items():
                if meta.get("snapshot_incr"):
                    # snapshot 增量: all_path 的目录前缀匹配
                    base = meta["all_path"].rsplit("/", 1)[0]
                    if rel_path.startswith(base):
                        is_snapshot_incr = True
                        matched_meta = meta
                        break
                else:
                    # by_year 增量: path_tmpl 前缀匹配
                    base = meta["path_tmpl"].split("{year}")[0].rstrip("/")
                    if rel_path.startswith(base):
                        is_byyear_incr = True
                        matched_meta = meta
                        break

        ds_display = rel_path.split("/")[0]
        if is_byyear_incr and matched_meta:
            print(f"\n[增量合并] {ds_display}")
            try:
                merge_by_year(src_path, matched_meta, CACHE_DIR)
                merged_count += 1
            except Exception as e:
                print(f"    ERROR: {e}")
        elif is_snapshot_incr and matched_meta:
            print(f"\n[snapshot 增量合并] {ds_display}")
            try:
                merge_snapshot_incr(src_path, matched_meta, CACHE_DIR)
                merged_count += 1
            except Exception as e:
                print(f"    ERROR: {e}")
        else:
            print(f"\n[覆盖] {ds_display}")
            try:
                copy_snapshot(src_path, CACHE_DIR, rel_path)
                copied_count += 1
            except Exception as e:
                print(f"    ERROR: {e}")

    # 清理临时目录
    if temp_dir and temp_dir.exists():
        shutil.rmtree(temp_dir, ignore_errors=True)

    print(f"\n{'='*60}")
    print(f"合并完成: {merged_count} 个增量合并, {copied_count} 个直接覆盖")
    print(f"缓存目录: {CACHE_DIR.resolve()}")


if __name__ == "__main__":
    main()

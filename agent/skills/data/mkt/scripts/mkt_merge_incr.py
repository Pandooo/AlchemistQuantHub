#!/usr/bin/env python3
"""MKT 增量数据合并脚本 — 本地运行。

将 mkt_export.py --incremental 产出的增量包合并到 .data/raw/mkt/。
支持两种输入：
  1. mkt_import.py 已解包的目录 (含 manifest.json)
  2. 原始 tar.gz 或 bin 分片目录 (自动解包)

工作原理:
  - by_year 增量 (incr.parquet):
    1. 读取增量数据
    2. 按 partition_col (业务期/交易日) 拆分到各年份
    3. 与缓存中对应年份 parquet concat，绝不按日期截断历史窗口
    4. 基于 merge_key 或保守推断主键去重
    5. 写回缓存

用法:
    # 方式一: 先用 mkt_import.py 解包，再合并
    .venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py logs/mkt_export --keep-temp
    .venv/bin/python3 agent/skills/data/mkt/scripts/mkt_merge_incr.py /tmp/mkt_import_xxx

    # 方式二: 直接传入分片目录 (自动解包到临时目录)
    .venv/bin/python3 agent/skills/data/mkt/scripts/mkt_merge_incr.py logs/mkt_export
"""
from __future__ import annotations

import json
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

# agent/skills/data/mkt/scripts/mkt_merge_incr.py → parents[5] = 项目根
PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
from data.pipeline.base.cache_path import MKT_CACHE as CACHE_DIR
from data.pipeline.base.raw_incremental import (
    copy_snapshot as _copy_snapshot,
    merge_by_year as _merge_by_year,
)


LEGACY_MAC_PREFIX = "mac/"
RSK_PATH_PREFIX = "cn_eq_barra_cne5/rsk/"
RSK_MERGE_KEY = ["trade_code", "trade_date", "estu"]


def partition_manifest_files(
    files: list[dict],
) -> tuple[list[dict], list[dict]]:
    """隔离旧版 MKT 增量包中混入的 MAC 文件。

    早期导出器曾把 ``mac/`` 分片放进没有 ``package_kind`` 的 MKT
    增量包。当前 MAC 已有独立 raw 根目录与快照导入合同，继续按 MKT
    相对路径覆盖会错误写入 ``.data/raw/mkt/mac``。这里仅允许 MKT
    合并器消费非 MAC 文件；旧 MAC 文件保留在原始传输包中，不落库。
    """
    mkt_files: list[dict] = []
    legacy_mac_files: list[dict] = []
    for file_info in files:
        rel_path = str(file_info.get("path", ""))
        if rel_path.startswith(LEGACY_MAC_PREFIX):
            legacy_mac_files.append(file_info)
        else:
            mkt_files.append(file_info)
    return mkt_files, legacy_mac_files


def normalize_incremental_meta(meta: dict) -> dict:
    """按已登记 raw 合同修正旧包中的已知主键缺失。

    2026-08-18 之前的 MKT 增量导出清单把 CNE5 rsk 主键写成
    ``(trade_code, trade_date)``，遗漏源表主键 ``ESTU``。旧包仍可
    安全重放，但合并时必须补齐该维度，避免把 ESTU=0/1 两条记录
    错误折叠。
    """
    normalized = dict(meta)
    path_tmpl = str(normalized.get("path_tmpl", ""))
    if path_tmpl.startswith(RSK_PATH_PREFIX):
        normalized["merge_key"] = list(RSK_MERGE_KEY)
    return normalized


# =============================================================================
# 解包工具
# =============================================================================
def _reassemble_and_extract(src_dir: Path, dest: Path) -> Path:
    src_dir = Path(src_dir)
    tarballs = sorted(src_dir.glob("*.tar.gz"))
    parts = sorted(src_dir.glob("*.part*.bin"))

    if parts and not tarballs:
        tar_path = dest / "reassembled.tar.gz"
        print(f"  拼接 {len(parts)} 个分片...", end="", flush=True)
        with open(tar_path, "wb") as out:
            for p in parts:
                out.write(p.read_bytes())
        print(f" {tar_path.stat().st_size / 1024 / 1024:.1f} MB")
        tarballs = [tar_path]

    if not tarballs:
        return src_dir

    for tb in tarballs:
        print(f"  解压 {tb.name}...", end="", flush=True)
        with tarfile.open(tb, "r:gz") as tar:
            tar.extractall(dest)
        print(" OK")

    for candidate in [dest / "manifest.json", dest / "mkt" / "manifest.json"]:
        if candidate.exists():
            return candidate.parent

    for d in dest.iterdir():
        if d.is_dir() and (d / "manifest.json").exists():
            return d

    return dest


# =============================================================================
# 合并逻辑
# =============================================================================
def merge_by_year(incr_path: Path, meta: dict, cache_dir: Path):
    """将增量 incr.parquet 按 PIT 合同合并到缓存的年份文件中。"""
    _merge_by_year(incr_path, meta, cache_dir, source="mkt")


def copy_snapshot(src_path: Path, cache_dir: Path, rel_path: str):
    _copy_snapshot(src_path, cache_dir, rel_path)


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

    manifest_path = None
    temp_dir = None
    data_root = None

    for candidate in [
        src_input / "manifest.json",
        src_input / "mkt" / "manifest.json",
    ]:
        if candidate.exists():
            manifest_path = candidate
            data_root = candidate.parent
            break

    if manifest_path is None:
        temp_dir = Path(tempfile.mkdtemp(prefix="mkt_incr_"))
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
    manifest_files = manifest.get("files", [])
    mkt_files, legacy_mac_files = partition_manifest_files(manifest_files)

    if legacy_mac_files:
        isolated_rows = sum(int(item.get("rows", 0) or 0) for item in legacy_mac_files)
        print(
            "\n[旧 MAC 隔离] 检测到旧版混合包中的 "
            f"{len(legacy_mac_files)} 个 MAC 文件、{isolated_rows:,} 行；"
            "不写入 .data/raw/mkt。请使用 package_kind=mac 的独立 MAC 包更新。"
        )

    if not mkt_files:
        print("ERROR: 包内没有可由 MKT 合并器安装的文件")
        if temp_dir and temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"MKT 数据合并")
    print(f"  来源: {data_root}")
    print(f"  模式: {'增量' if is_incr else '全量'} "
          f"{'(最近 ' + str(lookback) + ' 天)' if lookback else ''}")
    print(f"  缓存: {CACHE_DIR.resolve()}")
    print(f"  MKT 文件: {len(mkt_files)}")
    print(f"{'='*60}")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    merged_count = 0
    copied_count = 0
    error_count = 0

    for file_info in mkt_files:
        rel_path = file_info["path"]
        src_path = data_root / rel_path

        if not src_path.exists():
            print(f"\n[ERROR] {rel_path} — 文件不存在")
            error_count += 1
            continue

        is_incr_file = False
        matched_meta = None
        if rel_path.endswith("/incr.parquet"):
            for ds_name, meta in incr_meta.items():
                base = meta["path_tmpl"].split("{year}")[0].rstrip("/")
                if rel_path.startswith(base):
                    is_incr_file = True
                    matched_meta = normalize_incremental_meta(meta)
                    break

        ds_display = "/".join(rel_path.split("/")[:2])
        if is_incr_file and matched_meta:
            print(f"\n[增量合并] {ds_display}")
            try:
                merge_by_year(src_path, matched_meta, CACHE_DIR)
                merged_count += 1
            except Exception as e:
                print(f"    ERROR: {e}")
                error_count += 1
        else:
            print(f"\n[覆盖] {ds_display}")
            try:
                copy_snapshot(src_path, CACHE_DIR, rel_path)
                copied_count += 1
            except Exception as e:
                print(f"    ERROR: {e}")
                error_count += 1

    if temp_dir and temp_dir.exists():
        shutil.rmtree(temp_dir, ignore_errors=True)

    print(f"\n{'='*60}")
    print(f"合并完成: {merged_count} 个增量合并, {copied_count} 个直接覆盖")
    if legacy_mac_files:
        print(f"旧 MAC 隔离: {len(legacy_mac_files)} 个文件（未落库）")
    print(f"错误: {error_count}")
    print(f"缓存目录: {CACHE_DIR.resolve()}")

    if error_count:
        sys.exit(1)


if __name__ == "__main__":
    main()

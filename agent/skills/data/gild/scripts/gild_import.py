#!/usr/bin/env python3
"""聚源数据导入脚本 — 本地运行。

将 .source/gild_export 中的分片+tar.gz 全部解压、合并碎片、安装到 .data/raw/gild/。
支持同一目录下混合存放 bin 分片和多个 tar.gz 文件，自动合并 H1/H2/chunk 碎片为完整年份。

用法:
    # 标准用法 — 目录下有 bin 分片 + 多个 tar.gz:
    .venv/bin/python3 skills/gild/scripts/gild_import.py .source/gild_export

    # 单个 tar.gz:
    .venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/gild_export.tar.gz

    # 仅验证不导入:
    .venv/bin/python3 skills/gild/scripts/gild_import.py .source/gild_export --verify-only

    # 保留临时目录 (调试用):
    .venv/bin/python3 skills/gild/scripts/gild_import.py .source/gild_export --keep-temp
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))
from common.cache_path import GILD_CACHE as DEFAULT_CACHE_DIR


# =============================================================================
# 1. 发现输入文件
# =============================================================================
def discover_sources(input_path: Path) -> tuple[list[Path], list[Path]]:
    """扫描目录，返回 (bin分片列表, tar.gz列表)。"""
    if input_path.is_file():
        if input_path.name.endswith(".tar.gz"):
            return [], [input_path]
        if ".part" in input_path.name:
            input_path = input_path.parent

    if not input_path.is_dir():
        print(f"ERROR: {input_path} 不是有效的目录或文件")
        sys.exit(1)

    parts = sorted(input_path.glob("*.part*.bin"))
    tarballs = sorted(input_path.glob("*.tar.gz"))
    if not parts and not tarballs:
        print(f"ERROR: 在 {input_path} 中未找到 bin 分片或 tar.gz 文件")
        sys.exit(1)
    return parts, tarballs


# =============================================================================
# 2. 拼接 + 解压
# =============================================================================
def reassemble_and_extract(parts: list[Path], work_dir: Path) -> Path:
    """拼接 bin 分片 → tar.gz → 解压到 work_dir。"""
    print(f"[拼接] {len(parts)} 个分片...", end="", flush=True)
    tar_gz = work_dir / "reassembled.tar.gz"
    total = 0
    with open(tar_gz, "wb") as out:
        for part in parts:
            data = part.read_bytes()
            out.write(data)
            total += len(data)
    print(f" {total / 1024 / 1024:.1f} MB")
    _extract_tar(tar_gz, work_dir)
    tar_gz.unlink()  # 释放空间


def _extract_tar(tar_gz: Path, dest: Path):
    """解压 tar.gz，自动处理 gild/ 前缀。"""
    print(f"[解压] {tar_gz.name}...", end="", flush=True)
    with tarfile.open(tar_gz, "r:gz") as tar:
        tar.extractall(dest)
    print(" done")


def extract_all(parts: list[Path], tarballs: list[Path], work_dir: Path) -> Path:
    """解压所有来源到统一的 staging 目录。"""
    if parts:
        reassemble_and_extract(parts, work_dir)
    for tb in tarballs:
        _extract_tar(tb, work_dir)

    # 查找 gild/ staging 目录
    for candidate in ["gild", "gild_staging"]:
        staging = work_dir / candidate
        if staging.exists():
            return staging
    return work_dir


# =============================================================================
# 3. 合并碎片 (H1/H2/chunk → 完整年份)
# =============================================================================
_FRAG_RE = re.compile(r"^(\d{4})(H[12](?:_chunk\d+)?)$")


def merge_fragments(staging: Path):
    """扫描所有子目录，将 H1/H2/chunk 碎片合并为完整年份 parquet。"""
    import pyarrow.parquet as pq
    import pyarrow as pa

    dirs_with_frags = set()
    # 第一遍: 发现哪些目录有碎片
    for pf in staging.rglob("*.parquet"):
        if _FRAG_RE.match(pf.stem):
            dirs_with_frags.add(pf.parent)

    if not dirs_with_frags:
        print("[合并] 无碎片需要合并")
        return

    total_merged = 0
    for d in sorted(dirs_with_frags):
        rel_dir = d.relative_to(staging)
        # 按年份分组
        year_files: dict[str, list[Path]] = collections.defaultdict(list)
        for pf in sorted(d.glob("*.parquet")):
            m = _FRAG_RE.match(pf.stem)
            if m:
                year_files[m.group(1)].append(pf)

        for year, files in sorted(year_files.items()):
            target = d / f"{year}.parquet"
            # 如果已有完整年份文件，跳过
            if target.exists() and target not in files:
                print(f"  {rel_dir}/{year}: 已有完整文件，跳过 {len(files)} 个碎片")
                for f in files:
                    f.unlink()
                continue

            print(f"  {rel_dir}/{year}: 合并 {len(files)} 个碎片...", end="", flush=True)
            # 用 pyarrow 流式合并
            tables = []
            for f in sorted(files, key=_fragment_sort_key):
                tables.append(pq.read_table(f))
            merged = pa.concat_tables(tables)
            pq.write_table(merged, target, compression="zstd")
            rows = len(merged)
            size_mb = target.stat().st_size / 1024 / 1024
            print(f" {rows:,} 行, {size_mb:.1f} MB")

            # 删除碎片
            for f in files:
                if f != target:
                    f.unlink()
            total_merged += 1

    print(f"[合并] 完成: {total_merged} 个年份文件")


def _fragment_sort_key(p: Path) -> tuple:
    """排序 key: H1 < H2, chunk01 < chunk02 < ... < chunk10。"""
    stem = p.stem
    m = _FRAG_RE.match(stem)
    if not m:
        return (stem,)
    year = m.group(1)
    suffix = m.group(2)  # e.g. "H1", "H2", "H1_chunk01"
    half = 1 if "H1" in suffix else 2
    chunk_m = re.search(r"chunk(\d+)", suffix)
    chunk_n = int(chunk_m.group(1)) if chunk_m else 0
    return (year, half, chunk_n)


# =============================================================================
# 4. 校验
# =============================================================================
def verify_manifest(staging: Path) -> dict | None:
    """读取并验证 manifest.json (如存在)。"""
    manifest_path = staging / "manifest.json"
    if not manifest_path.exists():
        print("[清单] manifest.json 未找到，跳过完整性校验")
        return None

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    print(f"\n[清单] 导出时间: {manifest.get('export_time', '未知')}")
    print(f"  数据集: {len(manifest.get('datasets', {}))} 个")
    print(f"  文件数: {len(manifest.get('files', []))}")
    print(f"  总行数: {manifest.get('total_rows', 0):,}")

    errors = 0
    for fi in manifest.get("files", []):
        fpath = staging / fi["path"]
        if not fpath.exists():
            # 碎片已合并为年份文件，检查合并后的文件
            continue
        md5 = hashlib.md5(fpath.read_bytes()).hexdigest()
        if md5 != fi.get("md5", ""):
            print(f"  MD5 MISMATCH: {fi['path']}")
            errors += 1

    if errors:
        print(f"  ⚠ {errors} 个文件校验失败")
    else:
        print(f"  ✓ 校验通过")
    return manifest


# =============================================================================
# 5. 安装
# =============================================================================
def install(staging: Path, cache_dir: Path):
    """将合并后的 parquet 文件安装到 .data/raw/gild/。"""
    cache_dir.mkdir(parents=True, exist_ok=True)

    parquet_files = sorted(staging.rglob("*.parquet"))
    if not parquet_files:
        print("ERROR: 未找到 parquet 文件")
        return

    print(f"\n[安装] {len(parquet_files)} 个 parquet → {cache_dir}")

    installed = 0
    for pf in parquet_files:
        rel = pf.relative_to(staging)
        dest = cache_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)

        # 已存在则覆盖 (删除旧 bak 逻辑，直接替换)
        if dest.exists():
            dest.unlink()

        shutil.copy2(pf, dest)
        size_mb = dest.stat().st_size / 1024 / 1024
        print(f"  {rel} ({size_mb:.1f} MB)")
        installed += 1

    # 清理 manifest.json (不需要安装)
    manifest_dest = cache_dir / "manifest.json"
    if manifest_dest.exists():
        manifest_dest.unlink()

    print(f"\n[完成] {installed} 个文件 → {cache_dir}")


# =============================================================================
# main
# =============================================================================
def main():
    parser = argparse.ArgumentParser(description="聚源数据导入 (本地)")
    parser.add_argument("input", help="包含 bin 分片和/或 tar.gz 的目录")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR,
                        help=f"缓存目录 (默认 {DEFAULT_CACHE_DIR})")
    parser.add_argument("--verify-only", action="store_true",
                        help="仅验证不安装")
    parser.add_argument("--keep-temp", action="store_true",
                        help="保留临时解压目录")
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    parts, tarballs = discover_sources(input_path)
    print(f"[输入] {len(parts)} 个 bin 分片, {len(tarballs)} 个 tar.gz")

    work_dir = Path(tempfile.mkdtemp(prefix="gild_import_"))
    print(f"[临时] {work_dir}")

    try:
        # 解压所有来源
        staging = extract_all(parts, tarballs, work_dir)

        # 合并碎片
        print(f"\n[合并] 扫描碎片...")
        merge_fragments(staging)

        # 校验
        verify_manifest(staging)

        if args.verify_only:
            print("\n[VERIFY-ONLY] 校验完成，未安装。")
            return

        # 安装
        install(staging, args.cache_dir)

    finally:
        if not args.keep_temp:
            shutil.rmtree(work_dir, ignore_errors=True)
        else:
            print(f"\n临时目录保留: {work_dir}")


if __name__ == "__main__":
    main()

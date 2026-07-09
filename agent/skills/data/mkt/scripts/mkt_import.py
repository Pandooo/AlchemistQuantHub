#!/usr/bin/env python3
"""MKT 数据包本地导入脚本。

将邮件收到的 `mkt_*_export.*` 分片/tar.gz 拼接、解压、MD5 校验后归档到 `.data/raw/mkt/`。
通用于 MKT 库的所有一键导出产出 (rsk / dret / ...)。

用法:
    # 将所有分片放在同一目录下:
    .venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/received/

    # 指定某个包前缀 (当同目录有多个导出包时):
    .venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/received/ --prefix mkt_export

    # 单个 tar.gz:
    .venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/mkt_export.tar.gz

    # 仅校验不安装:
    .venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/received/ --verify-only

    # 自定义缓存目录:
    .venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/received/ --cache-dir .data/raw/mkt
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

# agent/skills/data/mkt/scripts/mkt_import.py → parents[5] = 项目根
PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
from data.pipeline.base.cache_path import MKT_CACHE as DEFAULT_CACHE_DIR


def _detect_prefix(input_dir: Path) -> str | None:
    """在目录下自动推断单一包前缀 (形如 mkt_xxx_export)。"""
    candidates: set[str] = set()
    for p in input_dir.iterdir():
        name = p.name
        if name.startswith("mkt_") and ".part" in name and name.endswith(".bin"):
            candidates.add(name.split(".part")[0])
        elif name.startswith("mkt_") and name.endswith(".tar.gz"):
            candidates.add(name[:-len(".tar.gz")])
    if len(candidates) == 1:
        return candidates.pop()
    if len(candidates) > 1:
        print(f"ERROR: 目录下有多个 MKT 包前缀 {sorted(candidates)}, 请用 --prefix 指定")
        sys.exit(1)
    return None


def find_parts(input_path: Path, prefix: str | None) -> tuple[list[Path], str, str]:
    """查找分片或 tar.gz 文件, 返回 (有序文件列表, 模式, 包前缀)。"""
    if input_path.is_file():
        if input_path.name.endswith(".tar.gz"):
            return [input_path], "single", input_path.name[:-len(".tar.gz")]
        if ".part" in input_path.name and input_path.name.endswith(".bin"):
            prefix = prefix or input_path.name.split(".part")[0]
            input_path = input_path.parent

    if not input_path.is_dir():
        print(f"ERROR: {input_path} 不是有效的目录或文件")
        sys.exit(1)

    if prefix is None:
        prefix = _detect_prefix(input_path)
    if prefix is None:
        print(f"ERROR: 在 {input_path} 中未找到 MKT 导出包 (mkt_*.tar.gz 或 mkt_*.part*.bin)")
        sys.exit(1)

    parts = sorted(input_path.glob(f"{prefix}.part*.bin"))
    if parts:
        return parts, "parts", prefix

    tgz = input_path / f"{prefix}.tar.gz"
    if tgz.exists():
        return [tgz], "single", prefix

    print(f"ERROR: 未找到 {prefix}.tar.gz / {prefix}.part*.bin in {input_path}")
    sys.exit(1)


def reassemble(parts: list[Path], mode: str, work_dir: Path, prefix: str) -> Path:
    if mode == "single":
        return parts[0]
    print(f"[拼接] {len(parts)} 个分片 ({prefix})...", end="", flush=True)
    tar_gz = work_dir / f"{prefix}.tar.gz"
    total = 0
    with open(tar_gz, "wb") as out:
        for part in parts:
            data = part.read_bytes()
            out.write(data)
            total += len(data)
    print(f" {total / 1024 / 1024:.1f} MB")
    return tar_gz


def extract(tar_gz: Path, work_dir: Path) -> Path:
    """解压 tar.gz → 返回 staging 目录。MKT 导出脚本统一 arcname='mkt'。"""
    print(f"[解压] {tar_gz.name}...", end="", flush=True)
    with tarfile.open(tar_gz, "r:gz") as tar:
        tar.extractall(work_dir)
    for candidate in ["mkt", "mkt_staging", "mkt_barra_cne5_staging"]:
        extracted = work_dir / candidate
        if extracted.exists():
            print(f" → {extracted}")
            return extracted
    print(f" → {work_dir}")
    return work_dir


def verify_manifest(staging: Path) -> dict | None:
    manifest_path = staging / "manifest.json"
    if not manifest_path.exists():
        print("[清单] manifest.json 未找到, 跳过完整性校验")
        return None

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    print(f"\n[清单] 导出时间: {manifest.get('export_time', '未知')}")
    if "tables" in manifest:
        print(f"  来源表: {manifest['tables']}")
    print(f"  数据集: {list(manifest.get('datasets', {}).keys())}")
    print(f"  文件数: {len(manifest.get('files', []))}")
    print(f"  总行数: {manifest.get('total_rows', 0):,}")

    errors = 0
    for fi in manifest.get("files", []):
        fpath = staging / fi["path"]
        if not fpath.exists():
            print(f"  MISSING: {fi['path']}")
            errors += 1
            continue
        md5 = hashlib.md5(fpath.read_bytes()).hexdigest()
        if md5 != fi.get("md5", ""):
            print(f"  MD5 MISMATCH: {fi['path']} (expected {fi['md5']}, got {md5})")
            errors += 1

    if errors:
        print(f"  ⚠ {errors} 个文件校验失败")
    else:
        print(f"  ✓ 所有文件校验通过")
    return manifest


def install(staging: Path, cache_dir: Path, manifest: dict | None):
    """将 parquet 文件复制到 .data/raw/mkt/, 覆盖前先 .bak 备份。"""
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

        if dest.exists():
            bak = dest.with_suffix(".parquet.bak")
            if bak.exists():
                bak.unlink()
            dest.rename(bak)

        shutil.copy2(pf, dest)
        size_mb = dest.stat().st_size / 1024 / 1024
        print(f"  {rel} ({size_mb:.1f} MB)")
        installed += 1

    src_manifest = staging / "manifest.json"
    if src_manifest.exists() and manifest is not None:
        exported = manifest.get("datasets_exported", [])
        tag = "_".join(exported) if exported else "mkt"
        dest_manifest = cache_dir / f"manifest_{tag}.json"
        shutil.copy2(src_manifest, dest_manifest)
        print(f"  manifest_{tag}.json")

    print(f"\n[安装] 完成: {installed} 个文件 → {cache_dir}")


def is_incremental_package(staging: Path, manifest: dict | None) -> bool:
    return bool(manifest and manifest.get("incremental")) or any(
        p.name == "incr.parquet" for p in staging.rglob("*.parquet")
    )


def merge_incremental(staging: Path):
    merge_script = Path(__file__).with_name("mkt_merge_incr.py")
    print("\n[增量合并] 检测到 incremental 包，调用 PIT 安全合并逻辑")
    subprocess.run([sys.executable, str(merge_script), str(staging)], check=True)


def main():
    parser = argparse.ArgumentParser(description="MKT 数据包本地导入")
    parser.add_argument("input", help="分片目录或 tar.gz 文件路径")
    parser.add_argument("--prefix", help="包前缀 (如 mkt_export), 目录内多包时必填")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR,
                        help=f"缓存目录 (默认 {DEFAULT_CACHE_DIR})")
    parser.add_argument("--verify-only", action="store_true", help="仅校验不安装")
    parser.add_argument("--keep-temp", action="store_true", help="保留临时解压目录")
    parser.add_argument("--no-merge-incremental", action="store_true",
                        help="增量包仅解压/安装 incr.parquet，不自动合并 (调试用)")
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    parts, mode, prefix = find_parts(input_path, args.prefix)
    print(f"[输入] {prefix}: 找到 {len(parts)} 个文件 (模式: {mode})")

    work_dir = Path(tempfile.mkdtemp(prefix="mkt_import_"))
    print(f"[临时] {work_dir}")

    try:
        tar_gz = reassemble(parts, mode, work_dir, prefix)
        staging = extract(tar_gz, work_dir)
        manifest = verify_manifest(staging)

        if args.verify_only:
            print("\n[VERIFY-ONLY] 校验完成, 未安装。")
            return

        if is_incremental_package(staging, manifest) and not args.no_merge_incremental:
            merge_incremental(staging)
        else:
            install(staging, args.cache_dir, manifest)
    finally:
        if not args.keep_temp:
            shutil.rmtree(work_dir, ignore_errors=True)
        else:
            print(f"\n临时目录保留: {work_dir}")


if __name__ == "__main__":
    main()

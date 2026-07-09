"""GoGoal 数据本地导入工具。

将远端 gogoal_export.py 产出的 tar.gz / bin 分片导入到 .data/raw/gogoal/。

流程:
  1. 发现输入 (bin 分片 / tar.gz)
  2. bin 分片拼接为 tar.gz
  3. 解压到临时目录
  4. 校验 manifest.json (MD5)
  5. 安装到 .data/raw/gogoal/{dataset}/

用法:
  .venv/bin/python3 skills/gogoal/scripts/gogoal_import.py /path/to/received/
  .venv/bin/python3 skills/gogoal/scripts/gogoal_import.py /path/to/file.tar.gz
  .venv/bin/python3 skills/gogoal/scripts/gogoal_import.py /path/to/dir --verify-only
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from data.pipeline.base.cache_path import GOGOAL_CACHE  # noqa: E402


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sizeof_fmt(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(num) < 1024:
            return f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} TB"


def _discover_sources(input_path: Path) -> tuple[dict[str, list[Path]], list[Path]]:
    """发现 bin 分片 (按 stem 分组) 和 tar.gz 文件。"""
    if input_path.is_file() and input_path.suffix == ".gz":
        return {}, [input_path]
    if not input_path.is_dir():
        return {}, []
    tarballs = sorted(input_path.glob("*.tar.gz"))
    bin_parts = sorted(input_path.glob("*.part*.bin"))
    groups: dict[str, list[Path]] = {}
    for p in bin_parts:
        stem = re.sub(r"\.part\d+\.bin$", "", p.name)
        groups.setdefault(stem, []).append(p)
    return groups, tarballs


def _part_sort_key(p: Path) -> int:
    """从 .partNN.bin 提取数字用于排序。"""
    m = re.search(r"\.part(\d+)\.bin$", p.name)
    return int(m.group(1)) if m else 0


def _reassemble_parts(parts: list[Path], work_dir: Path) -> Path:
    """拼接 bin 分片为单个 tar.gz。"""
    stem = re.sub(r"\.part\d+\.bin$", "", parts[0].name)
    out_path = work_dir / f"{stem}.gz"
    parts_sorted = sorted(parts, key=_part_sort_key)
    print(f"  拼接 {len(parts_sorted)} 个分片 → {out_path.name}")
    with open(out_path, "wb") as out:
        for p in parts_sorted:
            with open(p, "rb") as f:
                shutil.copyfileobj(f, out)
    print(f"  → {_sizeof_fmt(out_path.stat().st_size)}")
    return out_path


def _extract_tarball(tar_path: Path, work_dir: Path) -> Path:
    """解压 tar.gz，返回 gogoal/ 子目录路径。"""
    print(f"  解压 {tar_path.name}...")
    with tarfile.open(tar_path, "r:gz") as tar:
        tar.extractall(work_dir)

    # 查找 gogoal/ 子目录
    gogoal_dir = work_dir / "gogoal"
    if gogoal_dir.is_dir():
        return gogoal_dir
    # 兜底: 直接用 work_dir
    return work_dir


def _verify_manifest(staging_dir: Path) -> dict | None:
    """校验 manifest.json 中的 MD5。返回 manifest dict 或 None。"""
    manifest_path = staging_dir / "manifest.json"
    if not manifest_path.exists():
        print("  ⚠️ 无 manifest.json，跳过校验")
        return None

    with open(manifest_path) as f:
        manifest = json.load(f)

    datasets = manifest.get("datasets", {})
    errors = 0
    for rel_path, meta in datasets.items():
        file_path = staging_dir / rel_path.replace("\\", "/")
        if not file_path.exists():
            print(f"  ✗ 文件缺失: {rel_path}")
            errors += 1
            continue
        expected_md5 = meta.get("md5", "")
        if expected_md5:
            actual_md5 = _md5(file_path)
            if actual_md5 != expected_md5:
                print(f"  ✗ MD5 不匹配: {rel_path}")
                errors += 1

    if errors:
        print(f"  ⚠️ {errors} 个文件校验失败")
    else:
        print(f"  ✓ manifest 校验通过 ({len(datasets)} 个文件)")
    return manifest


def _install_to_cache(staging_dir: Path, verify_only: bool = False):
    """安装 parquet 文件到 .data/raw/gogoal/。"""
    parquet_files = sorted(staging_dir.rglob("*.parquet"))
    if not parquet_files:
        print("  无 parquet 文件可安装。")
        return

    print(f"\n  安装 {len(parquet_files)} 个文件到 {GOGOAL_CACHE}/")
    installed = 0
    for pf in parquet_files:
        rel = pf.relative_to(staging_dir)
        dest = GOGOAL_CACHE / rel
        if verify_only:
            print(f"  [DRY] {rel}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pf, dest)
        installed += 1

    if not verify_only:
        print(f"  ✓ 已安装 {installed} 个文件")


def _install_snapshot_files(staging_dir: Path):
    """安装增量包中随附的快照/年度文件, 不覆盖已合并的 incr.parquet。"""
    parquet_files = sorted(
        pf for pf in staging_dir.rglob("*.parquet") if pf.name != "incr.parquet"
    )
    if not parquet_files:
        return

    print(f"\n  安装 {len(parquet_files)} 个非增量文件到 {GOGOAL_CACHE}/")
    installed = 0
    for pf in parquet_files:
        rel = pf.relative_to(staging_dir)
        dest = GOGOAL_CACHE / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pf, dest)
        installed += 1
    print(f"  ✓ 已安装 {installed} 个非增量文件")


def _is_incremental_package(staging_dir: Path, manifest: dict | None) -> bool:
    return bool(manifest and manifest.get("incremental")) or any(
        p.name == "incr.parquet" for p in staging_dir.rglob("*.parquet")
    )


def _merge_incremental(staging_dir: Path):
    merge_script = Path(__file__).with_name("gogoal_merge_incr.py")
    print("\n  [增量合并] 检测到 incremental 包，调用 PIT 安全合并逻辑")
    subprocess.run([sys.executable, str(merge_script), str(staging_dir)], check=True)


def main():
    parser = argparse.ArgumentParser(description="GoGoal 数据本地导入")
    parser.add_argument("input_path", type=Path, help="输入目录或 tar.gz 文件")
    parser.add_argument("--verify-only", action="store_true", help="仅校验不安装")
    parser.add_argument("--no-merge-incremental", action="store_true",
                        help="增量包仅解压/安装 incr.parquet，不自动合并 (调试用)")
    args = parser.parse_args()

    input_path = args.input_path.resolve()
    if not input_path.exists():
        print(f"错误: 路径不存在 {input_path}")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  GoGoal Import")
    print(f"  输入: {input_path}")
    print(f"  目标: {GOGOAL_CACHE}")
    if args.verify_only:
        print(f"  模式: 仅验证")
    print(f"{'='*60}\n")

    part_groups, tarballs = _discover_sources(input_path)

    if part_groups:
        print(f"  发现 {len(part_groups)} 个分片包:")
        for stem, parts in part_groups.items():
            print(f"    {stem} ({len(parts)} parts)")

    with tempfile.TemporaryDirectory() as tmpdir:
        work_dir = Path(tmpdir)

        # 拼接每组 bin 分片为独立 tar.gz
        for stem, parts in part_groups.items():
            tar_path = _reassemble_parts(parts, work_dir)
            tarballs.append(tar_path)

        if not tarballs:
            print("未发现可导入的文件 (需要 .tar.gz 或 .part*.bin)")
            sys.exit(1)

        # 解压所有 tarballs 到同一 work_dir
        staging_dir = None
        for tb in tarballs:
            staging_dir = _extract_tarball(tb, work_dir)

        if staging_dir is None:
            print("解压失败")
            sys.exit(1)

        # 校验
        manifest = _verify_manifest(staging_dir)

        # 安装
        if args.verify_only:
            _install_to_cache(staging_dir, verify_only=True)
        elif _is_incremental_package(staging_dir, manifest) and not args.no_merge_incremental:
            _install_snapshot_files(staging_dir)
            _merge_incremental(staging_dir)
        else:
            _install_to_cache(staging_dir, verify_only=False)

    print("\n✅ 导入完成")


if __name__ == "__main__":
    main()

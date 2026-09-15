#!/usr/bin/env python3
"""Wind 数据导入脚本 — 本地运行。

将邮件收到的 wind_export 分片文件拼接、解压、归档到 .data/raw/wind/。

用法:
    # 将所有分片放在同一目录下，然后运行:
    .venv/bin/python3 skills/wind/scripts/wind_import.py /path/to/received/

    # 如果是单个 tar.gz (未分片):
    .venv/bin/python3 skills/wind/scripts/wind_import.py /path/to/wind_export.tar.gz

    # 指定输出目录:
    .venv/bin/python3 skills/wind/scripts/wind_import.py /path/to/received/ --cache-dir .data/raw/wind

    # 仅验证不导入:
    .venv/bin/python3 skills/wind/scripts/wind_import.py /path/to/received/ --verify-only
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

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
# parents[1] = skill 根 (agent/skills/data/wind); 同级脚本不从 PROJECT_ROOT 重拼
# "skills/wind/..." —— 那是 data/ 域层插入前的旧布局。
SKILL_ROOT = Path(__file__).resolve().parents[1]
from data.pipeline.base.cache_path import WIND_CACHE as DEFAULT_CACHE_DIR


_PART_RE = re.compile(r"^(?P<pkg>.+)\.part\d+\.bin$")


def _select_one_package(parts: list[Path], want: str | None) -> list[Path]:
    """同一目录里可能躺着**两轮**导出的分片。

    分片是裸字节流, 拼接时只按序号排序 —— 两轮混在一起拼出来的 tar 必然坏,
    而且坏在解压才报错, 这时已经浪费了一次完整的导出 + 搬运。包名带时间戳
    (wind_export_YYYYmmdd_HHMMSS.partNNN.bin) 就是为了让这里能区分开。
    """
    groups: dict[str, list[Path]] = {}
    for f in parts:
        m = _PART_RE.match(f.name)
        groups.setdefault(m.group("pkg") if m else "?", []).append(f)
    if want:
        hit = [k for k in groups if want in k]
        if len(hit) != 1:
            print(f"ERROR: --package {want!r} 匹配到 {len(hit)} 个包: {hit or list(groups)}")
            sys.exit(2)
        return sorted(groups[hit[0]])
    if len(groups) <= 1:
        return parts
    print(f"ERROR: 目录里有 {len(groups)} 批不同的导出包, 混在一起拼接必然拼坏:")
    for k, v in sorted(groups.items()):
        mb = sum(f.stat().st_size for f in v) / 1024 / 1024
        print(f"    {k}  —— {len(v)} 片 / {mb:,.0f} MB")
    print("  用 --package <包名片段> 指定装哪一批, 或把另一批移出这个目录。")
    sys.exit(2)


def find_parts(input_path: Path, package: str | None = None) -> tuple[list[Path], str]:
    """查找分片或 tar.gz 文件，返回 (有序文件列表, 模式)。"""
    if input_path.is_file():
        if input_path.name.endswith(".tar.gz"):
            return [input_path], "single"
        if ".part" in input_path.name:
            input_path = input_path.parent

    if not input_path.is_dir():
        print(f"ERROR: {input_path} 不是有效的目录或文件")
        sys.exit(1)

    # 包名带时间戳后就不该再按固定前缀 glob —— 只按 *.partNNN.bin 收, 再按包分组
    parts = sorted(input_path.glob("*.part*.bin"))
    if parts:
        return _select_one_package(parts, package), "parts"

    tgz = sorted(input_path.glob("*.tar.gz"))
    if tgz:
        return tgz[:1], "single"

    print(f"ERROR: 在 {input_path} 中未找到 wind 导出文件")
    print(f"  期望: *.partNNN.bin 分片 或 *.tar.gz")
    sys.exit(1)


def validate_part_sequence(parts: list[Path]) -> list[Path]:
    """校验分片序列连续，并按 part number 返回。"""
    numbered: dict[int, Path] = {}
    unnumbered: list[Path] = []

    for part in parts:
        match = re.search(r"\.part(\d+)\.bin$", part.name)
        if not match:
            unnumbered.append(part)
            continue

        number = int(match.group(1))
        if number in numbered:
            print(f"ERROR: 分片序号重复: part{number:03d}")
            print(f"  {numbered[number]}")
            print(f"  {part}")
            sys.exit(1)
        numbered[number] = part

    if unnumbered or not numbered:
        print("ERROR: 分片文件名不符合 *.partNNN.bin 约定，无法校验顺序")
        for part in unnumbered:
            print(f"  {part.name}")
        sys.exit(1)

    max_number = max(numbered)
    missing = [number for number in range(1, max_number + 1) if number not in numbered]
    if missing:
        missing_names = ", ".join(f"part{number:03d}" for number in missing)
        print("ERROR: Wind 导出分片不连续，已停止导入")
        print(f"  缺失分片: {missing_names}")
        print("  请补齐缺失文件后重新运行 wind_import.py。")
        sys.exit(1)

    return [numbered[number] for number in range(1, max_number + 1)]


def reassemble(parts: list[Path], mode: str, work_dir: Path) -> Path:
    """拼接分片 → tar.gz。"""
    if mode == "single":
        return parts[0]

    print(f"[拼接] {len(parts)} 个分片...", end="", flush=True)
    tar_gz = work_dir / "reassembled.tar.gz"
    total = 0
    with open(tar_gz, "wb") as out:
        for part in parts:
            data = part.read_bytes()
            out.write(data)
            total += len(data)
    print(f" {total / 1024 / 1024:.1f} MB")
    return tar_gz


def extract(tar_gz: Path, work_dir: Path) -> Path:
    """解压 tar.gz → 返回 staging 目录。"""
    print(f"[解压] {tar_gz.name}...", end="", flush=True)
    with tarfile.open(tar_gz, "r:gz") as tar:
        tar.extractall(work_dir)
    for candidate in ["wind", "wind_staging"]:
        extracted = work_dir / candidate
        if extracted.exists():
            print(f" → {extracted}")
            return extracted
    print(f" → {work_dir}")
    return work_dir


def verify_manifest(staging: Path) -> dict | None:
    """读取并验证 manifest.json。"""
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
            print(f"  MISSING: {fi['path']}")
            errors += 1
            continue
        md5 = hashlib.md5(fpath.read_bytes()).hexdigest()
        if md5 != fi.get("md5", ""):
            print(f"  MD5 MISMATCH: {fi['path']} (expected {fi['md5']}, got {md5})")
            errors += 1

    if errors:
        print(f"  ⚠ {errors} 个文件校验失败")
        sys.exit(1)
    else:
        print(f"  ✓ 所有文件校验通过")

    return manifest


def install(staging: Path, cache_dir: Path, manifest: dict | None):
    """将 parquet 文件复制到 .data/raw/wind/。"""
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
            dest.rename(bak)

        shutil.copy2(pf, dest)
        size_mb = dest.stat().st_size / 1024 / 1024
        print(f"  {rel} ({size_mb:.1f} MB)")
        installed += 1

    print(f"\n[安装] 完成: {installed} 个文件 → {cache_dir}")


def is_incremental_package(staging: Path, manifest: dict | None) -> bool:
    return bool(manifest and manifest.get("incremental")) or any(
        p.name == "incr.parquet" for p in staging.rglob("*.parquet")
    )


def merge_incremental(staging: Path):
    merge_script = Path(__file__).with_name("wind_merge_incr.py")
    print("\n[增量合并] 检测到 incremental 包，调用 PIT 安全合并逻辑")
    subprocess.run([sys.executable, str(merge_script), str(staging)], check=True)


def main():
    parser = argparse.ArgumentParser(description="Wind 数据导入 (本地)")
    parser.add_argument("input", help="分片目录或 tar.gz 文件路径")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR,
                        help=f"缓存目录 (默认 {DEFAULT_CACHE_DIR})")
    parser.add_argument("--verify-only", action="store_true",
                        help="仅验证不安装")
    parser.add_argument("--keep-temp", action="store_true",
                        help="保留临时解压目录")
    parser.add_argument("--package",
                        help="目录里有多批导出包时, 指定装哪一批 (包名片段, 如时间戳 20260916)")
    parser.add_argument("--no-merge-incremental", action="store_true",
                        help="增量包仅解压/安装 incr.parquet，不自动合并 (调试用)")
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    parts, mode = find_parts(input_path, args.package)
    if mode == "parts":
        parts = validate_part_sequence(parts)
    print(f"[输入] 找到 {len(parts)} 个文件 (模式: {mode})")

    work_dir = Path(tempfile.mkdtemp(prefix="wind_import_"))
    print(f"[临时] {work_dir}")

    try:
        tar_gz = reassemble(parts, mode, work_dir)
        staging = extract(tar_gz, work_dir)
        manifest = verify_manifest(staging)

        if args.verify_only:
            print("\n[VERIFY-ONLY] 校验完成，未安装。")
            return

        if is_incremental_package(staging, manifest) and not args.no_merge_incremental:
            merge_incremental(staging)
        else:
            install(staging, args.cache_dir, manifest)

        validate_script = SKILL_ROOT / "scripts" / "validate_import.py"
        if validate_script.exists():
            print(f"\n提示: 运行验证脚本确认数据完整性:")
            print(f"  .venv/bin/python3 {validate_script} --all")

    finally:
        if not args.keep_temp:
            shutil.rmtree(work_dir, ignore_errors=True)
        else:
            print(f"\n临时目录保留: {work_dir}")


if __name__ == "__main__":
    main()

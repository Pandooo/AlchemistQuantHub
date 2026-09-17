#!/usr/bin/env python3
"""MKT / MAC Oracle 数据包本地导入脚本。

将邮件收到的 `mkt_export.*` 或 `mac_export.*` 分片/tar.gz 拼接、解压、
MD5 校验后按包类型归档。MKT 落 `.data/raw/mkt/`；MAC 整库/部分表 full
与 incremental 包按各自替换或主键合并语义，滚动年/日分区并原子安装到
`.data/raw/mac/`；独立 `mac_static_export.*` 包校验后安装到
`.data/static/`，不写入 raw parquet。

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
import base64
import gzip
import hashlib
import json
import mimetypes
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid
from pathlib import Path

import pandas as pd

# agent/skills/data/mkt/scripts/mkt_import.py → parents[5] = 项目根
PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
from agent.skills.data.mkt.scripts.mac_raw_catalog import (  # noqa: E402
    REQUIRED_CORE_TABLES as MAC_REQUIRED_CORE_TABLES,
)
from agent.skills.data.mkt.scripts.mac_raw_catalog import (  # noqa: E402
    TABLE_CONTRACTS as MAC_TABLE_CONTRACTS,
)
from agent.skills.data.mkt.scripts.mac_raw_catalog import write_catalog  # noqa: E402
from agent.skills.data.mkt.scripts.mac_raw_partition import (  # noqa: E402
    partition_mac_source,
)
from data.pipeline.base.cache_path import CACHE_ROOT, MKT_CACHE  # noqa: E402

DEFAULT_CACHE_DIR = MKT_CACHE


def _detect_prefix(input_dir: Path) -> str | None:
    """在目录下自动推断单一 MKT/MAC 包前缀。"""
    candidates: set[str] = set()
    for p in input_dir.iterdir():
        name = p.name
        is_supported = name.startswith(("mkt_", "mac_"))
        if is_supported and ".part" in name and name.endswith(".bin"):
            candidates.add(name.split(".part")[0])
        elif is_supported and name.endswith(".tar.gz"):
            candidates.add(name[:-len(".tar.gz")])
    if len(candidates) == 1:
        return candidates.pop()
    if len(candidates) > 1:
        print(f"ERROR: 目录下有多个 MKT/MAC 包前缀 {sorted(candidates)}, 请用 --prefix 指定")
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
        print(
            f"ERROR: 在 {input_path} 中未找到 MKT/MAC 导出包 "
            "(mkt_*/mac_*.tar.gz 或 .part*.bin)"
        )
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
    """解压 tar.gz → 返回 MKT 或 MAC staging 根目录。"""
    print(f"[解压] {tar_gz.name}...", end="", flush=True)
    with tarfile.open(tar_gz, "r:gz") as tar:
        tar.extractall(work_dir, filter="data")
    for candidate in [
        "mkt",
        "mac_export",
        "mac_static_export",
        "mkt_staging",
        "mac_staging",
        "mkt_barra_cne5_staging",
    ]:
        extracted = work_dir / candidate
        if extracted.exists():
            print(f" → {extracted}")
            return extracted
    print(f" → {work_dir}")
    return work_dir


def _md5_file(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _staged(staging: Path, rel: str) -> Path:
    """按 manifest 里的相对路径定位落地文件。

    ★ manifest 的 path 可能是**反斜杠**的 —— 导出脚本跑在 Windows 上时
      `str(Path.relative_to())` 产出 `AShareCashFlow\\2018.parquet`, 而 tar 里
      始终是正斜杠。不归一化的话每个文件都判 MISSING (2026-09-17 wind 那轮 1696/1696
      全挂)。
    """
    return staging / rel.replace("\\", "/")


def verify_manifest(staging: Path) -> dict | None:
    manifest_path = staging / "manifest.json"
    if not manifest_path.exists():
        print("[清单] manifest.json 未找到, 跳过完整性校验")
        return None

    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    print(f"\n[清单] 导出时间: {manifest.get('export_time', '未知')}")
    if "tables" in manifest:
        print(f"  来源表: {manifest['tables']}")
    print(f"  数据集: {list(manifest.get('datasets', {}).keys())}")
    print(f"  文件数: {len(manifest.get('files', []))}")
    print(f"  总行数: {manifest.get('total_rows', 0):,}")

    errors = 0
    for fi in manifest.get("files", []):
        fpath = _staged(staging, fi["path"])
        if not fpath.exists():
            print(f"  MISSING: {fi['path']}")
            errors += 1
            continue
        md5 = _md5_file(fpath)
        if md5 != fi.get("md5", ""):
            print(f"  MD5 MISMATCH: {fi['path']} (expected {fi['md5']}, got {md5})")
            errors += 1

    if errors:
        raise ValueError(f"manifest 完整性校验失败: {errors} 个文件")
    print("  ✓ 所有文件校验通过")
    return manifest


def _manifest_snapshot_name(manifest: dict) -> str:
    export_time = str(manifest.get("export_time") or "unknown")
    safe = "".join(char if char.isalnum() else "_" for char in export_time)
    return f"manifest__{safe}.json"


def _base64_snapshot_name(manifest: dict) -> str:
    export_time = str(manifest.get("export_time") or "unknown")
    safe = "".join(char if char.isalnum() else "_" for char in export_time)
    return f"mac_static_payloads__{safe}.jsonl.gz"


def _asset_records_snapshot_name(manifest: dict) -> str:
    export_time = str(manifest.get("export_time") or "unknown")
    safe = "".join(char if char.isalnum() else "_" for char in export_time)
    return f"asset_records__{safe}.parquet"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_static_path(static_root: Path, relative: str) -> Path:
    if not relative or "\\" in relative or "\x00" in relative:
        raise ValueError(f"不安全的 static 相对路径: {relative!r}")
    relative_path = Path(*relative.split("/"))
    if relative_path.is_absolute() or any(
        part in {"", ".", ".."} for part in relative_path.parts
    ):
        raise ValueError(f"不安全的 static 相对路径: {relative!r}")
    resolved_root = static_root.resolve()
    destination = static_root / relative_path
    if resolved_root not in destination.resolve().parents:
        raise ValueError(f"static 路径越界: {relative!r}")
    return destination


def _verify_base64_payloads(
    payload_path: Path,
    expected_objects: dict[str, tuple[int, Path]],
) -> None:
    """兼容 Base64 必须与同包二进制对象逐字节一致。"""
    seen: set[str] = set()
    with gzip.open(payload_path, "rt", encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, start=1):
            record = json.loads(line)
            sha256 = str(record.get("sha256") or "")
            if sha256 not in expected_objects or sha256 in seen:
                raise ValueError(
                    f"payloads.jsonl.gz 第 {line_no} 行 sha256 非法或重复"
                )
            try:
                payload = base64.b64decode(
                    str(record.get("content_base64") or ""),
                    validate=True,
                )
            except Exception as exc:
                raise ValueError(
                    f"payloads.jsonl.gz 第 {line_no} 行 Base64 非法"
                ) from exc
            expected_bytes, source = expected_objects[sha256]
            if (
                len(payload) != expected_bytes
                or hashlib.sha256(payload).hexdigest() != sha256
                or payload != source.read_bytes()
            ):
                raise ValueError(
                    f"payloads.jsonl.gz 第 {line_no} 行与二进制对象不一致"
                )
            seen.add(sha256)
    if seen != set(expected_objects):
        raise ValueError("payloads.jsonl.gz 未覆盖全部成功内容对象")


def _static_content_type(path: Path) -> str:
    with path.open("rb") as source:
        prefix = source.read(4096)
    if prefix.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if prefix.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if prefix.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if prefix.startswith(b"RIFF") and prefix[8:12] == b"WEBP":
        return "image/webp"
    if prefix.startswith(b"BM"):
        return "image/bmp"
    if prefix.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    if b"<svg" in prefix.lstrip(b"\xef\xbb\xbf \t\r\n").lower():
        return "image/svg+xml"
    guessed, _ = mimetypes.guess_type(path.name)
    return str(guessed or "") if str(guessed or "").startswith("image/") else ""


def _merge_static_index(
    static_root: Path,
    successful: pd.DataFrame,
) -> Path:
    index_path = static_root / "mac_static_asset_index.parquet"
    if index_path.is_file():
        existing = pd.read_parquet(index_path)
        combined = pd.concat([existing, successful], ignore_index=True)
    else:
        combined = successful
    if not combined.empty:
        combined = (
            combined.sort_values(
                ["export_updated_at", "request_id"],
                kind="stable",
                na_position="first",
            )
            .drop_duplicates("request_id", keep="last")
            .reset_index(drop=True)
        )
    temporary_index = index_path.with_suffix(".parquet.tmp")
    combined.to_parquet(
        temporary_index,
        compression="zstd",
        index=False,
    )
    temporary_index.replace(index_path)
    return index_path


def install_mac_static_package(
    staging: Path,
    static_root: Path,
    manifest: dict,
) -> Path:
    """校验并原子安装独立 mac_static 包，生成 Web 唯一白名单索引。"""
    if manifest.get("package_kind") != "mac_static":
        raise ValueError("install_mac_static_package 只接受 package_kind=mac_static")
    records_path = staging / "asset_records.parquet"
    source_root = staging / "static"
    if not records_path.is_file() or not source_root.is_dir():
        raise FileNotFoundError(
            "mac_static 包必须包含 asset_records.parquet 与 static/"
        )
    records = pd.read_parquet(records_path)
    required = {
        "request_id",
        "export_status",
        "local_relative_path",
        "content_type",
        "sha256",
        "bytes",
    }
    missing = sorted(required - set(records.columns))
    if missing:
        raise ValueError(f"mac_static asset_records 缺字段: {missing}")
    successful = records.loc[
        records["export_status"].isin(["success", "success_svg_variant"])
    ].copy()
    expected_objects: dict[str, tuple[int, Path, str]] = {}
    for row in successful.to_dict(orient="records"):
        relative = str(row.get("local_relative_path") or "").strip()
        source = _safe_static_path(source_root, relative)
        if not source.is_file():
            raise FileNotFoundError(f"静态对象缺失: {relative}")
        sha256 = str(row.get("sha256") or "").strip()
        size = int(row.get("bytes") or 0)
        if (
            not sha256
            or source.stat().st_size != size
            or _sha256_file(source) != sha256
        ):
            raise ValueError(f"静态对象 hash/size 校验失败: {relative}")
        actual_content_type = _static_content_type(source)
        if (
            not actual_content_type
            or actual_content_type
            != str(row.get("content_type") or "").split(";", 1)[0].strip()
        ):
            raise ValueError(f"静态对象 MIME 校验失败: {relative}")
        if str(row.get("locator_kind") or "") == "minio_object":
            bucket = str(row.get("bucket") or "").strip().strip("/")
            object_key = str(
                row.get("resolved_object_key") or ""
            ).strip().lstrip("/")
            expected_relative = f"{bucket}/{object_key}"
            if relative != expected_relative:
                raise ValueError(
                    "MinIO 对象未按 bucket/object_key 同构存储: "
                    f"{relative} != {expected_relative}"
                )
        previous = expected_objects.get(relative)
        if previous and previous[2] != sha256:
            raise ValueError(f"同一 MinIO 路径出现内容冲突: {relative}")
        expected_objects[relative] = (size, source, sha256)

    payload_path = staging / "payloads.jsonl.gz"
    if payload_path.is_file():
        by_sha: dict[str, tuple[int, Path]] = {}
        for size, source, sha256 in expected_objects.values():
            previous = by_sha.get(sha256)
            if previous and previous[0] != size:
                raise ValueError(f"同一 SHA256 出现 size 冲突: {sha256}")
            by_sha[sha256] = (size, source)
        _verify_base64_payloads(payload_path, by_sha)

    static_root.mkdir(parents=True, exist_ok=True)
    for relative, (_size, source, _sha256) in sorted(
        expected_objects.items()
    ):
        destination = _safe_static_path(static_root, relative)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(
            f".{destination.name}.incoming-{uuid.uuid4().hex}"
        )
        try:
            shutil.copy2(source, temporary)
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)

    installed_base64: Path | None = None
    if payload_path.is_file():
        base64_root = static_root / "base64"
        base64_root.mkdir(exist_ok=True)
        installed_base64 = (
            base64_root / _base64_snapshot_name(manifest)
        )
        temporary_payload = installed_base64.with_name(
            f".{installed_base64.name}.incoming-{uuid.uuid4().hex}"
        )
        try:
            shutil.copy2(payload_path, temporary_payload)
            temporary_payload.replace(installed_base64)
        finally:
            temporary_payload.unlink(missing_ok=True)

    index_path = _merge_static_index(static_root, successful)

    manifests = static_root / "manifests"
    manifests.mkdir(exist_ok=True)
    manifest_bytes = json.dumps(
        manifest, ensure_ascii=False, indent=2
    ).encode("utf-8")
    (manifests / _manifest_snapshot_name(manifest)).write_bytes(
        manifest_bytes
    )
    records_snapshot = manifests / _asset_records_snapshot_name(manifest)
    temporary_records = records_snapshot.with_name(
        f".{records_snapshot.name}.incoming-{uuid.uuid4().hex}"
    )
    try:
        shutil.copy2(records_path, temporary_records)
        temporary_records.replace(records_snapshot)
    finally:
        temporary_records.unlink(missing_ok=True)
    print(
        f"[安装] MAC static: {len(expected_objects):,} 个静态对象、"
        f"{len(successful):,} 个 locator → {static_root}"
    )
    print(f"[安装] 完整 locator 审计 → {records_snapshot}")
    if installed_base64 is not None:
        print(f"[安装] Base64 兼容载荷 → {installed_base64}")
    return index_path


def install_mac_snapshot(
    staging: Path, raw_root: Path, manifest: dict
) -> Path:
    """构造完整分区 source，并在校验后执行 MAC 原子切换。"""
    if manifest.get("package_kind") != "mac":
        raise ValueError("install_mac_snapshot 只接受 package_kind=mac")
    source = staging / "mac"
    if not source.is_dir():
        raise FileNotFoundError(f"MAC 包缺少 mac/ 数据根: {source}")

    exported = list(manifest.get("datasets_exported") or [])
    expected_tables = {
        key.removeprefix("mac_") for key in exported if key.startswith("mac_")
    }
    actual_tables = {
        path.name for path in source.iterdir() if path.is_dir()
    }
    export_mode = str(manifest.get("export_mode") or "full")
    raw_root.mkdir(parents=True, exist_ok=True)
    destination = raw_root / "mac"
    if not actual_tables <= expected_tables:
        raise ValueError(
            "MAC manifest 与表目录不一致: "
            f"expected={sorted(expected_tables)}, actual={sorted(actual_tables)}"
        )
    unknown = sorted(actual_tables - set(MAC_TABLE_CONTRACTS))
    if unknown:
        raise ValueError(f"MAC 包含未知表目录: {unknown}")
    partition_mode = export_mode
    if export_mode == "full" and set(MAC_TABLE_CONTRACTS) != actual_tables:
        if destination.is_dir():
            partition_mode = "partial_full"
        elif not MAC_REQUIRED_CORE_TABLES <= actual_tables:
            raise ValueError(
                "MAC raw 初始构建至少需要 11 张核心表，缺少 "
                f"{sorted(MAC_REQUIRED_CORE_TABLES - actual_tables)}"
            )
    if export_mode == "incremental" and not (raw_root / "mac").is_dir():
        raise FileNotFoundError("MAC incremental 包需要已有 .data/raw/mac base")
    if export_mode not in {"full", "incremental"}:
        raise ValueError(f"未知 MAC export_mode: {export_mode}")

    incoming = raw_root / f".mac.incoming-{uuid.uuid4().hex}"
    backup = raw_root / f".mac.backup-{uuid.uuid4().hex}"
    try:
        as_of_date = str(
            manifest.get("until")
            or manifest.get("export_time")
            or ""
        )[:10]
        if len(as_of_date) != 10:
            raise ValueError("MAC manifest 缺少可解析的 export_time/until")
        partition_mac_source(
            source,
            incoming,
            mode=partition_mode,
            as_of_date=as_of_date,
            base_source=(
                destination
                if partition_mode in {"incremental", "partial_full"}
                else None
            ),
        )
        manifests = incoming / "manifests"
        manifests.mkdir(exist_ok=True)
        previous_manifests = destination / "manifests"
        if previous_manifests.is_dir():
            for previous in previous_manifests.glob("manifest__*.json"):
                shutil.copy2(previous, manifests / previous.name)
        manifest_bytes = json.dumps(
            manifest, ensure_ascii=False, indent=2
        ).encode("utf-8")
        (incoming / "manifest_latest.json").write_bytes(manifest_bytes)
        (manifests / _manifest_snapshot_name(manifest)).write_bytes(
            manifest_bytes
        )
        profiles = write_catalog(incoming, manifest)
        if destination.exists():
            destination.replace(backup)
        try:
            incoming.replace(destination)
        except Exception:
            if backup.exists() and not destination.exists():
                backup.replace(destination)
            raise
        shutil.rmtree(backup, ignore_errors=True)
    finally:
        shutil.rmtree(incoming, ignore_errors=True)

    print(
        f"\n[安装] MAC source {partition_mode} 合并完成: "
        f"{sum(p['rows'] for p in profiles.values()):,} 行 → {destination}"
    )
    return destination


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
    parser = argparse.ArgumentParser(description="MKT / MAC 数据包本地导入")
    parser.add_argument("input", help="分片目录或 tar.gz 文件路径")
    parser.add_argument(
        "--prefix", help="包前缀 (如 mkt_export/mac_export), 目录内多包时必填"
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help=(
            "安装根目录；默认按包类型选择：MKT→.data/raw/mkt，"
            "MAC→.data/raw"
        ),
    )
    parser.add_argument("--verify-only", action="store_true", help="仅校验不安装")
    parser.add_argument("--keep-temp", action="store_true", help="保留临时解压目录")
    parser.add_argument("--no-merge-incremental", action="store_true",
                        help="增量包仅解压/安装 incr.parquet，不自动合并 (调试用)")
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    parts, mode, prefix = find_parts(input_path, args.prefix)
    print(f"[输入] {prefix}: 找到 {len(parts)} 个文件 (模式: {mode})")

    work_dir = Path(tempfile.mkdtemp(prefix="mkt_mac_import_"))
    print(f"[临时] {work_dir}")

    try:
        tar_gz = reassemble(parts, mode, work_dir, prefix)
        staging = extract(tar_gz, work_dir)
        manifest = verify_manifest(staging)

        if args.verify_only:
            print("\n[VERIFY-ONLY] 校验完成, 未安装。")
            return

        if manifest and manifest.get("package_kind") == "mac_static":
            static_root = (
                args.cache_dir.resolve()
                if args.cache_dir
                else CACHE_ROOT.parent / "static"
            )
            install_mac_static_package(staging, static_root, manifest)
        elif manifest and manifest.get("package_kind") == "mac":
            raw_root = (
                args.cache_dir.resolve() if args.cache_dir else CACHE_ROOT
            )
            install_mac_snapshot(staging, raw_root, manifest)
        elif is_incremental_package(staging, manifest) and not args.no_merge_incremental:
            merge_incremental(staging)
        else:
            cache_dir = (
                args.cache_dir.resolve() if args.cache_dir else MKT_CACHE
            )
            install(staging, cache_dir, manifest)
    finally:
        if not args.keep_temp:
            shutil.rmtree(work_dir, ignore_errors=True)
        else:
            print(f"\n临时目录保留: {work_dir}")


if __name__ == "__main__":
    main()

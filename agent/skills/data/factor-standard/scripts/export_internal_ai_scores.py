#!/usr/bin/env python3
"""在 Windows 上汇集内部 AI 因子逐日 CSV，并生成可校验的 ZIP 交接包。

脚本仅使用 Python 标准库，可以脱离 AlchemistQuantHub 仓库单独运行。
默认源目录为 ``Z:\\data\\Factor``，目录结构应为：

    Z:\\data\\Factor\\<factor_name>\\data\\<date>.csv

示例：

    py export_internal_ai_scores.py --dry-run
    py export_internal_ai_scores.py --output D:\\handoff\\ai_factor_scores.zip --verify
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sys
import tempfile
from typing import Any, Iterable
import zipfile


SCHEMA_VERSION = "aqh.internal_ai_score_bundle.v1"
DEFAULT_SOURCE_ROOT = Path(r"Z:\data\Factor")
BUFFER_SIZE = 4 * 1024 * 1024

# 名称、大小写和顺序均来自用户确认的 2026-08-18 清单。相似名称是不同因子，禁止合并。
FACTOR_NAMES: tuple[str, ...] = (
    "DEEP_GRU",
    "AGRU_DAILYQUOTE_PUBLIC",
    "RNNFUND_PUBLIC",
    "RNNFUND_T20_PUBLIC",
    "RNNFUND_MOMENTUM",
    "RNNFUND_BETA_PUBLIC",
    "RNNCOMBHS300SZ50_PUBLIC",
    "RNNCOMBZZ500ZZ1000_PUBLIC",
    "RnnCombBeta",
    "TRA_PUBLIC",
    "FTRANS9_PUBLIC",
    "FACTORVAE_PUBLIC",
    "FACTORVAE_NEW_PUBLIC",
    "HIST_PUBLIC",
    "FACTORGCL_PUBLIC",
    "FIMAGE_PUBLIC",
    "DL_1_PUBLIC",
    "SCORES_V0_PUBLIC",
    "SCORES_V2_PUBLIC",
    "SCORES_V3_PUBLIC",
    "SCORES_V4_PUBLIC",
    "SCORES_V4_STYLE_PUBLIC",
    "SCORES_V0_HY_PUBLIC",
    "SCORES_V2_HY_PUBLIC",
    "SCORES_V3_HY_PUBLIC",
    "SCORES_V4_HY_PUBLIC",
    "SCORES_V4_STYLE_HY_PUBLIC",
    "SCORES_Citic1_HY_PUBLIC",
    "SCORES_V3_HQB",
)


class InventoryError(RuntimeError):
    """源目录不满足完整打包条件。"""


def _parse_date_from_stem(stem: str) -> str | None:
    for date_format in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(stem, date_format).date().isoformat()
        except ValueError:
            continue
    return None


def _validate_factor_names(factor_names: Iterable[str]) -> None:
    seen: set[str] = set()
    seen_casefold: dict[str, str] = {}
    for factor_name in factor_names:
        if (
            not factor_name
            or factor_name in {".", ".."}
            or "/" in factor_name
            or "\\" in factor_name
        ):
            raise ValueError(f"非法因子名：{factor_name!r}")
        if factor_name in seen:
            raise ValueError(f"因子清单存在重复名称：{factor_name}")
        seen.add(factor_name)

        folded = factor_name.casefold()
        previous = seen_casefold.get(folded)
        if previous is not None:
            raise ValueError(
                "因子清单在 Windows 大小写不敏感文件系统上冲突："
                f"{previous!r} 与 {factor_name!r}"
            )
        seen_casefold[folded] = factor_name


def collect_inventory(source_root: Path) -> dict[str, Any]:
    """只读扫描全部因子目录，不读取 CSV 内容。"""

    _validate_factor_names(FACTOR_NAMES)
    factors: list[dict[str, Any]] = []
    missing_factors: list[str] = []
    empty_factors: list[str] = []
    archive_paths_casefold: dict[str, Path] = {}

    for factor_name in FACTOR_NAMES:
        data_dir = source_root / factor_name / "data"
        if not data_dir.is_dir():
            missing_factors.append(factor_name)
            factors.append(
                {
                    "factor_name": factor_name,
                    "source_data_dir": data_dir,
                    "files": [],
                    "unrecognized_date_files": [],
                }
            )
            continue

        files: list[dict[str, Any]] = []
        unrecognized_date_files: list[str] = []
        csv_paths = sorted(
            (
                path
                for path in data_dir.iterdir()
                if path.is_file() and path.suffix.casefold() == ".csv"
            ),
            key=lambda path: (path.name.casefold(), path.name),
        )
        if not csv_paths:
            empty_factors.append(factor_name)

        for source_path in csv_paths:
            parsed_date = _parse_date_from_stem(source_path.stem)
            if parsed_date is None:
                unrecognized_date_files.append(source_path.name)
            archive_path = str(
                PurePosixPath(factor_name) / "data" / source_path.name
            )
            folded_archive_path = archive_path.casefold()
            previous = archive_paths_casefold.get(folded_archive_path)
            if previous is not None:
                raise InventoryError(
                    "ZIP 内路径在 Windows 大小写不敏感语义下冲突："
                    f"{previous} 与 {source_path}"
                )
            archive_paths_casefold[folded_archive_path] = source_path
            file_stat = source_path.stat()
            files.append(
                {
                    "source_path": source_path,
                    "archive_path": archive_path,
                    "name": source_path.name,
                    "date": parsed_date,
                    "size": file_stat.st_size,
                    "mtime_ns": file_stat.st_mtime_ns,
                }
            )

        factors.append(
            {
                "factor_name": factor_name,
                "source_data_dir": data_dir,
                "files": files,
                "unrecognized_date_files": unrecognized_date_files,
            }
        )

    return {
        "source_root": source_root,
        "factors": factors,
        "missing_factors": missing_factors,
        "empty_factors": empty_factors,
    }


def _inventory_totals(inventory: dict[str, Any]) -> tuple[int, int]:
    file_count = 0
    total_bytes = 0
    for factor in inventory["factors"]:
        file_count += len(factor["files"])
        total_bytes += sum(item["size"] for item in factor["files"])
    return file_count, total_bytes


def _format_size(byte_count: int) -> str:
    size = float(byte_count)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024.0 or unit == "TiB":
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{byte_count} B"


def _recognized_date_range(files: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    dates = sorted(item["date"] for item in files if item["date"] is not None)
    if not dates:
        return None, None
    return dates[0], dates[-1]


def print_inventory(inventory: dict[str, Any]) -> None:
    file_count, total_bytes = _inventory_totals(inventory)
    available_count = sum(bool(factor["files"]) for factor in inventory["factors"])
    print(f"源目录：{inventory['source_root']}")
    print(f"有数据因子：{available_count}/{len(FACTOR_NAMES)}")
    print(f"CSV 文件：{file_count:,}")
    print(f"未压缩大小：{_format_size(total_bytes)}")

    for factor in inventory["factors"]:
        files = factor["files"]
        first_date, last_date = _recognized_date_range(files)
        date_range = (
            f"{first_date} 至 {last_date}"
            if first_date is not None and last_date is not None
            else "无可识别日期"
        )
        print(
            f"  {factor['factor_name']}: {len(files):,} 个文件，{date_range}"
        )
        if factor["unrecognized_date_files"]:
            print(
                "    警告：日期文件名无法识别："
                + ", ".join(factor["unrecognized_date_files"][:10])
                + (" ..." if len(factor["unrecognized_date_files"]) > 10 else "")
            )

    if inventory["missing_factors"]:
        print("缺失目录：" + ", ".join(inventory["missing_factors"]))
    if inventory["empty_factors"]:
        print("无 CSV：" + ", ".join(inventory["empty_factors"]))


def _require_complete_inventory(inventory: dict[str, Any], allow_missing: bool) -> None:
    if allow_missing:
        return
    problems: list[str] = []
    if inventory["missing_factors"]:
        problems.append("缺失目录=" + ", ".join(inventory["missing_factors"]))
    if inventory["empty_factors"]:
        problems.append("无CSV=" + ", ".join(inventory["empty_factors"]))
    if problems:
        raise InventoryError(
            "未生成 ZIP：默认要求 45 个因子全部完整；"
            + "；".join(problems)
            + "。确认要打包不完整数据时，可显式使用 --allow-missing。"
        )


def _write_source_file(
    archive: zipfile.ZipFile,
    file_item: dict[str, Any],
) -> str:
    source_path: Path = file_item["source_path"]
    before = source_path.stat()
    digest = hashlib.sha256()
    bytes_read = 0

    with source_path.open("rb") as source, archive.open(
        file_item["archive_path"], "w", force_zip64=True
    ) as target:
        while True:
            chunk = source.read(BUFFER_SIZE)
            if not chunk:
                break
            target.write(chunk)
            digest.update(chunk)
            bytes_read += len(chunk)

    after = source_path.stat()
    if (
        before.st_size != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
        or bytes_read != before.st_size
        or before.st_size != file_item["size"]
        or before.st_mtime_ns != file_item["mtime_ns"]
    ):
        raise InventoryError(f"源文件在扫描或打包期间发生变化：{source_path}")
    return digest.hexdigest()


def _manifest_factor(factor: dict[str, Any]) -> dict[str, Any]:
    first_date, last_date = _recognized_date_range(factor["files"])
    return {
        "factor_name": factor["factor_name"],
        "archive_prefix": str(PurePosixPath(factor["factor_name"]) / "data"),
        "file_count": len(factor["files"]),
        "first_date": first_date,
        "last_date": last_date,
        "total_uncompressed_bytes": sum(item["size"] for item in factor["files"]),
        "unrecognized_date_files": factor["unrecognized_date_files"],
        "files": [
            {
                "name": item["name"],
                "date": item["date"],
                "archive_path": item["archive_path"],
                "size": item["size"],
                "sha256": item["sha256"],
            }
            for item in factor["files"]
        ],
    }


def build_zip(
    inventory: dict[str, Any],
    output_path: Path,
    *,
    verify: bool,
) -> dict[str, Any]:
    """流式写 ZIP，成功后再原子移动到最终文件名。"""

    output_path = output_path.expanduser().resolve()
    if output_path.exists():
        raise FileExistsError(f"输出文件已存在，请更换名称或先人工处理：{output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{output_path.name}.",
        suffix=".partial",
        dir=output_path.parent,
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    generated_at = dt.datetime.now(dt.timezone.utc).isoformat()

    try:
        with zipfile.ZipFile(
            temporary_path,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=6,
            allowZip64=True,
            strict_timestamps=False,
        ) as archive:
            for factor in inventory["factors"]:
                for item in factor["files"]:
                    item["sha256"] = _write_source_file(archive, item)
                print(
                    f"已打包 {factor['factor_name']}: {len(factor['files']):,} 个文件",
                    flush=True,
                )

            file_count, total_bytes = _inventory_totals(inventory)
            packaged_factor_count = sum(
                bool(factor["files"]) for factor in inventory["factors"]
            )
            manifest = {
                "schema_version": SCHEMA_VERSION,
                "generated_at_utc": generated_at,
                "source_root": str(inventory["source_root"]),
                "factor_count_requested": len(FACTOR_NAMES),
                "factor_count_packaged": packaged_factor_count,
                "file_count": file_count,
                "total_uncompressed_bytes": total_bytes,
                "factor_order": list(FACTOR_NAMES),
                "missing_factors": inventory["missing_factors"],
                "empty_factors": inventory["empty_factors"],
                "stock_strategy_exclusions": [
                    {
                        "factor_name": "SCORES_Citic1_HY_PUBLIC",
                        "reason": "非A股资产轴；原始结果随包交接，但不加入A股策略池",
                    }
                ],
                "factors": [_manifest_factor(factor) for factor in inventory["factors"]],
            }
            manifest_bytes = json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8")
            archive.writestr("manifest.json", manifest_bytes)

        if verify:
            with zipfile.ZipFile(temporary_path, mode="r") as archive:
                bad_file = archive.testzip()
                if bad_file is not None:
                    raise InventoryError(f"ZIP CRC 校验失败：{bad_file}")
                parsed_manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
                if parsed_manifest["schema_version"] != SCHEMA_VERSION:
                    raise InventoryError("ZIP manifest schema_version 校验失败")

        os.replace(temporary_path, output_path)
        return manifest
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def _default_output_path() -> Path:
    timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    return Path.cwd() / f"internal_ai_factor_scores_{timestamp}.zip"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="汇集 45 个内部 AI 因子的逐日 CSV，并生成含 SHA-256 清单的 ZIP。"
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_SOURCE_ROOT,
        help=r"因子根目录，默认 Z:\data\Factor",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="输出 ZIP；默认写到当前目录并带运行时间戳",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只扫描并打印文件数、日期覆盖和缺失项，不读取或压缩 CSV",
    )
    parser.add_argument(
        "--allow-missing",
        action="store_true",
        help="允许缺失因子目录或空目录；默认遇到任一缺失即拒绝生成 ZIP",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="完成后额外读取整个 ZIP 做 CRC 校验（更慢，但回传前建议启用）",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    source_root = args.root.expanduser()
    if not source_root.is_dir():
        print(f"错误：因子根目录不存在或不可访问：{source_root}", file=sys.stderr)
        return 2

    try:
        inventory = collect_inventory(source_root)
        print_inventory(inventory)
        _require_complete_inventory(inventory, args.allow_missing)
        if args.dry_run:
            print("扫描完成：dry-run 未生成 ZIP。")
            return 0

        output_path = args.output if args.output is not None else _default_output_path()
        manifest = build_zip(inventory, output_path, verify=args.verify)
        resolved_output = output_path.expanduser().resolve()
        print(f"ZIP 已生成：{resolved_output}")
        print(f"ZIP 大小：{_format_size(resolved_output.stat().st_size)}")
        print(
            "清单："
            f"{manifest['factor_count_packaged']}/{manifest['factor_count_requested']} 个因子，"
            f"{manifest['file_count']:,} 个 CSV；manifest.json 已写入逐文件 SHA-256。"
        )
        if not args.verify:
            print("提示：正式回传前可加 --verify 重跑，以额外执行 ZIP CRC 全量校验。")
        return 0
    except (InventoryError, FileExistsError, OSError, zipfile.BadZipFile) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

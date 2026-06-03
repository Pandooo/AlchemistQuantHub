#!/usr/bin/env python3
"""将 Wind 样例 Excel 批量转换为 CSV。"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterable

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_SOURCE_DIR = PROJECT_ROOT / ".platform" / "Wind数据字典"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / ".platform" / "Wind数据字典md-csv"


def sanitize_sheet_name(sheet_name: str) -> str:
    """将工作表名称转换为安全的文件名片段。"""
    cleaned = "".join("_" if char in '<>:"/\\|?*' else char for char in sheet_name).strip()
    return cleaned or "Sheet"


def iter_sample_workbooks(source_dir: Path) -> list[Path]:
    """返回样例 Excel 文件列表。"""
    return sorted(source_dir.glob("*_样品列表.xlsx"))


def build_output_path(workbook_path: Path, sheet_name: str, total_sheets: int, output_dir: Path | None) -> Path:
    """根据工作簿和工作表信息构造输出路径。"""
    base_dir = output_dir or workbook_path.parent
    base_name = workbook_path.stem
    if total_sheets == 1:
        return base_dir / f"{base_name}.csv"
    safe_sheet = sanitize_sheet_name(sheet_name)
    return base_dir / f"{base_name}__{safe_sheet}.csv"


def convert_workbook(workbook_path: Path, output_dir: Path | None = None, force: bool = False) -> list[Path]:
    """转换单个工作簿，返回输出的 CSV 路径列表。"""
    sheets = pd.read_excel(workbook_path, sheet_name=None)
    total_sheets = len(sheets)
    written_files: list[Path] = []

    for sheet_name, frame in sheets.items():
        target_path = build_output_path(workbook_path, sheet_name, total_sheets, output_dir)
        if target_path.exists() and not force:
            raise FileExistsError(f"目标文件已存在: {target_path}")
        target_path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(target_path, index=False, encoding="utf-8")
        written_files.append(target_path)

    return written_files


def convert_all_workbooks(source_dir: Path, output_dir: Path | None = None, force: bool = False) -> list[Path]:
    """转换目录下全部样例工作簿。"""
    workbooks = iter_sample_workbooks(source_dir)
    if not workbooks:
        raise FileNotFoundError(f"未找到样例 Excel 文件: {source_dir}")

    created_files: list[Path] = []
    for workbook_path in workbooks:
        created_files.extend(convert_workbook(workbook_path, output_dir=output_dir, force=force))
    return created_files


def format_paths(paths: Iterable[Path]) -> str:
    """格式化路径列表，便于命令行输出。"""
    return "\n".join(f"  - {path}" for path in paths)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="将 Wind 样例 Excel 批量转换为 CSV")
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=DEFAULT_SOURCE_DIR,
        help=f"样例 Excel 所在目录，默认: {DEFAULT_SOURCE_DIR}",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"CSV 输出目录，默认: {DEFAULT_OUTPUT_DIR}",
    )
    parser.add_argument("--force", action="store_true", help="允许覆盖已存在的 CSV 文件")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source_dir = args.source_dir.resolve()
    output_dir = args.output_dir.resolve() if args.output_dir else None

    created_files = convert_all_workbooks(source_dir=source_dir, output_dir=output_dir, force=args.force)
    print(f"已转换 {len(created_files)} 个 CSV 文件:")
    print(format_paths(created_files))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

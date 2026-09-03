#!/usr/bin/env python3
"""从项目关系文档的全量 Topic 文本表构造并安装 MAC 单表 full 快照。

该脚本只解析 ``### Topic`` 下唯一的 ``text`` fenced block，先生成带来源
区段 hash 的标准 MAC staging package，再复用 ``mkt_import.py`` 的清单校验、
滚动分区和原子 source 切换。它不会直接写 ``.data/raw/mac/topic``。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

from agent.skills.data.mkt.scripts.mac_raw_partition import (  # noqa: E402
    parse_mac_time,
)
from agent.skills.data.mkt.scripts.mkt_import import (  # noqa: E402
    install_mac_snapshot,
    verify_manifest,
)
from data.pipeline.base.cache_path import CACHE_ROOT  # noqa: E402

DEFAULT_SOURCE_DOCUMENT = (
    PROJECT_ROOT / "factor" / "panyue" / "agent_market_research_training" / "MAC库核心数据表以及其相应关系.md"
)
TOPIC_SECTION_PATTERN = re.compile(r"(?ms)^### Topic[ \t]*\n(?P<section>.*?)^#### Topic_Item[ \t]*$")
TEXT_BLOCK_PATTERN = re.compile(r"(?ms)^```text[ \t]*\n(?P<table>.*?)^```[ \t]*$")
EXPECTED_COLUMNS = [
    "v_id",
    "v_valid_id",
    "v_group_id",
    "v_visible",
    "v_title",
    "v_description_id",
    "v_create_time",
    "v_cover_id",
    "v_uploader",
    "v_update_time",
    "v_gid",
    "v_level_id",
    "v_primary_app_id",
    "v_template_id",
]
TIME_COLUMNS = ("v_create_time", "v_update_time")
TOPIC_ID_PATTERN = re.compile(r"\d{15}")


def _split_pipe_row(line: str) -> list[str]:
    cells = line.split("|")
    if cells and cells[-1] == "":
        cells.pop()
    return [cell.strip() for cell in cells]


def parse_topic_markdown(
    source_document: Path,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """解析并验证关系文档中的完整 Topic 表。"""
    source_document = source_document.resolve()
    text = source_document.read_text(encoding="utf-8")
    section_match = TOPIC_SECTION_PATTERN.search(text)
    if section_match is None:
        raise ValueError("未找到从 `### Topic` 到 `#### Topic_Item` 的唯一区段")
    section = section_match.group("section")
    text_blocks = list(TEXT_BLOCK_PATTERN.finditer(section))
    if len(text_blocks) != 1:
        raise ValueError(f"Topic 区段必须且只能包含一个 ```text``` 全量数据块，实际={len(text_blocks)}")
    table_text = text_blocks[0].group("table")
    lines = [line.rstrip() for line in table_text.splitlines() if line.strip()]
    if len(lines) < 3:
        raise ValueError("Topic 文本表至少需要表头、分隔线和一行数据")

    columns = [cell.casefold() for cell in _split_pipe_row(lines[0])]
    if columns != EXPECTED_COLUMNS:
        raise ValueError(f"Topic 文本表字段或顺序不符合契约: expected={EXPECTED_COLUMNS}, actual={columns}")
    separator = lines[1].replace("+", "").replace("-", "")
    if separator.strip():
        raise ValueError("Topic 文本表第二行不是合法的 DBeaver 分隔线")

    rows: list[list[str | None]] = []
    for line_number, line in enumerate(lines[2:], start=3):
        cells = _split_pipe_row(line)
        if len(cells) != len(EXPECTED_COLUMNS):
            raise ValueError(f"Topic 数据块第 {line_number} 行字段数={len(cells)}，期望={len(EXPECTED_COLUMNS)}")
        rows.append([cell or None for cell in cells])
    frame = pd.DataFrame(rows, columns=EXPECTED_COLUMNS, dtype="string")
    invalid_ids = frame.loc[
        ~frame["v_id"].fillna("").str.fullmatch(TOPIC_ID_PATTERN),
        "v_id",
    ].tolist()
    if invalid_ids:
        raise ValueError(f"Topic 存在非15位数字主键: {invalid_ids[:5]}")
    duplicated = frame["v_id"].duplicated(keep=False)
    if duplicated.any():
        duplicate_ids = sorted(frame.loc[duplicated, "v_id"].astype(str).unique())
        raise ValueError(f"Topic 主键重复: {duplicate_ids[:10]}")
    for column in TIME_COLUMNS:
        frame[column] = parse_mac_time(frame[column])

    section_bytes = section_match.group(0).encode("utf-8")
    table_bytes = table_text.encode("utf-8")
    metadata = {
        "source_document": str(
            source_document.relative_to(PROJECT_ROOT)
            if source_document.is_relative_to(PROJECT_ROOT)
            else source_document
        ),
        "source_section": "### Topic",
        "source_section_sha256": hashlib.sha256(section_bytes).hexdigest(),
        "source_table_sha256": hashlib.sha256(table_bytes).hexdigest(),
        "rows": len(frame),
        "columns": EXPECTED_COLUMNS,
    }
    return frame, metadata


def _write_staging_package(
    staging: Path,
    frame: pd.DataFrame,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    relative_path = Path("mac/topic/part_00000.parquet")
    parquet_path = staging / relative_path
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(
        parquet_path,
        engine="pyarrow",
        compression="zstd",
        index=False,
    )
    size = parquet_path.stat().st_size
    manifest: dict[str, Any] = {
        "schema_version": "raw_export_manifest.v3",
        "package_kind": "mac",
        "export_mode": "full",
        "incremental": False,
        "since": None,
        "until": None,
        "export_time": datetime.now(UTC).isoformat(),
        "source": "project_markdown_topic_snapshot",
        "source_document": metadata["source_document"],
        "source_section": metadata["source_section"],
        "source_section_sha256": metadata["source_section_sha256"],
        "source_table_sha256": metadata["source_table_sha256"],
        "tables": {"mac_topic": "MAC.T_MAC_APP_TOPIC"},
        "datasets_exported": ["mac_topic"],
        "datasets": {"mac_topic": {"files": 1, "rows": len(frame), "size": size}},
        "files": [
            {
                "path": relative_path.as_posix(),
                "size": size,
                "rows": len(frame),
                "md5": hashlib.md5(parquet_path.read_bytes()).hexdigest(),
            }
        ],
        "total_rows": len(frame),
        "total_size": size,
    }
    (staging / "manifest.json").write_bytes(json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="从项目 MD 全量 Topic 表构造并安装 MAC 单表 full 快照")
    parser.add_argument(
        "--source-document",
        type=Path,
        default=DEFAULT_SOURCE_DOCUMENT,
    )
    parser.add_argument(
        "--raw-root",
        type=Path,
        default=CACHE_ROOT,
        help="raw source 父目录；默认由 settings.storage.cache_root 解析",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="只解析并校验，不安装 raw",
    )
    args = parser.parse_args()

    frame, metadata = parse_topic_markdown(args.source_document)
    print(
        "MAC Topic markdown snapshot\n"
        f"  source: {metadata['source_document']}\n"
        f"  section_sha256: {metadata['source_section_sha256']}\n"
        f"  rows: {len(frame):,}\n"
        f"  id_range: {frame['v_id'].min()} .. {frame['v_id'].max()}"
    )
    with tempfile.TemporaryDirectory(prefix="mac_topic_from_md_") as temp:
        staging = Path(temp)
        _write_staging_package(staging, frame, metadata)
        manifest = verify_manifest(staging)
        if manifest is None:
            raise RuntimeError("内部错误：Topic staging package 缺少 manifest")
        if args.validate_only:
            print("\n[VALIDATE-ONLY] 解析和 package 校验通过，未安装 raw。")
            return 0
        install_mac_snapshot(
            staging,
            args.raw_root.resolve(),
            manifest,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

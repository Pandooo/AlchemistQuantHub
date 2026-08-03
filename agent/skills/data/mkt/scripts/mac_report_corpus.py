#!/usr/bin/env python3
"""将 MAC 深南平台最多 14 张 raw 源表组装为 article/report/chart/image 集合。

边界:
- 本脚本是 data skill 的 canonical 本地构建器，允许读取 `.data/raw/mac/`。
- factor research 不直接读取 raw，只通过 exploration 入口调用本脚本。
- 输出通过 CacheWriter 落 `.data/cache/<user>_<module>_<name>/`。

用法:
    .venv/bin/python3 agent/skills/data/mkt/scripts/mac_report_corpus.py
    .venv/bin/python3 agent/skills/data/mkt/scripts/mac_report_corpus.py --validate-only
    .venv/bin/python3 agent/skills/data/mkt/scripts/mac_report_corpus.py \
        --input-root .data/raw/mac \
        --output-root /tmp/mac_corpus
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import mimetypes
import re
import sys
from collections import defaultdict
from collections.abc import Iterable
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

from agent.skills.data.mkt.scripts.mac_static_export import (  # noqa: E402
    build_static_asset_inventory,
    classify_static_reference,
)
from data.pipeline.base.cache_path import MAC_CACHE  # noqa: E402
from quant_core.data.adapter.cache_writer import CacheWriter  # noqa: E402

TABLE_DIRS = {
    "article": "article",
    "article_body": "article_body",
    "report": "report",
    "structure": "structure",
    "component": "component",
    "text": "text",
    "chart": "chart",
    "chart_custom": "chart_custom",
    "filter": "filter",
    "filter_control": "filter_control",
    "control": "control",
    "topic": "topic",
    "topic_item": "topic_item",
    "image": "image",
}

REQUIRED_COLUMNS = {
    "article": {"v_id", "v_valid_id", "v_level_id", "v_visible"},
    "article_body": {"v_article_id", "v_component_id"},
    "report": {"v_id", "v_valid_id", "v_level_id", "v_visible", "v_structure_root_id"},
    "structure": {"v_id", "v_parent_id"},
    "component": {"v_id", "v_item_id", "v_app_id"},
    "text": {"v_id", "v_content"},
    "chart": {"v_id"},
    "chart_custom": {"v_id"},
    "filter": {"v_id"},
    "filter_control": {"v_filter_id", "v_control_id"},
    "control": {"v_id"},
    "topic": {"v_id", "v_title"},
    "topic_item": {"v_topic_id", "v_item_id", "v_app_id"},
    "image": {
        "v_id",
        "v_path",
    },
}
OPTIONAL_LEGACY_TABLES = frozenset({"topic", "topic_item", "image"})
DEFAULT_MINIO_BUCKET = "software"
DEFAULT_STATIC_ROOT = MAC_CACHE.parents[1] / "static"

ID_PATTERN = re.compile(r"(?<!\d)\d{15}(?!\d)")
DEFAULT_EXCLUDED_UPLOADERS = frozenset({"linyaheng"})
DEFAULT_EXCLUDED_ROOT_IDS = frozenset({"000000000000371"})
DEFAULT_WEEKLY_WORK_REPORT_UPLOADERS = frozenset({"panyue", "zuoyafei", "fengdong", "yanghaiquan"})
WEEKLY_WORK_REPORT_MARKER = "周度工作报告"
EXCLUSION_EVENT_TYPES = frozenset(
    {
        "excluded_uploader_noise",
        "excluded_explicit_damaged_document",
        "excluded_internal_weekly_work_report",
        "excluded_damaged_weekly_work_report",
    }
)
REPLAY_GRAPH_ISSUE_EVENT_TYPES = frozenset(
    {
        "ambiguous_item",
        "article_cycle_or_repeat",
        "component_cycle_or_repeat",
        "empty_item_id",
        "image_static_unavailable",
        "missing_chart",
        "missing_component",
        "missing_control",
        "missing_filter",
        "missing_image",
        "missing_nested_article",
        "missing_source_chart",
        "missing_structure",
        "missing_structure_root_id",
        "missing_text",
        "structure_cycle_or_repeat",
        "text_decode",
        "unknown_component_app",
        "unknown_structure_app",
        "unresolved_item",
    }
)
DEFAULT_CONTENT_AUDIT_UPLOADERS = frozenset({"tangxiaodong"})
CHART_APP_ID = 2
ARTICLE_APP_ID = 3
REPORT_APP_ID = 6
COMPONENT_APP_ID = 7
TEXT_APP_ID = 8
IMAGE_APP_ID = 9
ITEM_STRUCTURE_IMAGE_APP_IDS = frozenset({IMAGE_APP_ID, 14, 22})

DOCUMENT_COLUMNS = [
    "document_id",
    "document_type",
    "source_root_id",
    "structure_root_id",
    "report_root_resolution",
    "title",
    "source_title",
    "title_source",
    "subtitle",
    "uploader",
    "publish_ts",
    "create_ts",
    "update_ts",
    "valid_id",
    "level_id",
    "visible",
    "version",
    "parent_id",
    "topic_id",
    "topic_ids_json",
    "topic_titles_json",
    "topic_relations_json",
    "signature",
    "content_text",
    "content_html",
    "body_html",
    "body_html_source",
    "body_html_provenance_json",
    "content_storage_versions_json",
    "root_content_char_count",
    "recovered_content_char_count",
    "content_recovery_status",
    "content_recovery_methods_json",
    "support_record_ids_json",
    "block_count",
    "text_block_count",
    "chart_block_count",
    "image_block_count",
    "unresolved_ref_count",
    "source_graph_status",
    "replay_issue_types_json",
    "root_metadata_json",
    "block_order_json",
    "source_tables_json",
    "content_hash",
]

BLOCK_COLUMNS = [
    "block_id",
    "document_id",
    "document_type",
    "order_path",
    "block_type",
    "source_table",
    "source_row_id",
    "source_component_id",
    "title",
    "text_html",
    "text_plain",
    "decode_status",
    "payload_json",
    "payload_hash",
]

EDGE_COLUMNS = [
    "document_id",
    "from_type",
    "from_id",
    "relation",
    "to_type",
    "to_id",
    "order_path",
    "source_table",
    "resolved",
]

AUDIT_COLUMNS = [
    "severity",
    "event_type",
    "document_id",
    "entity_type",
    "entity_id",
    "detail",
]


def _clean_scalar(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, (list, tuple)):
        return [_clean_scalar(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _clean_scalar(v) for k, v in value.items()}
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        try:
            return value.item()
        except (ValueError, TypeError):
            pass
    return value


def _row_dict(row: dict[str, Any] | pd.Series) -> dict[str, Any]:
    source = row.to_dict() if isinstance(row, pd.Series) else row
    return {str(k): _clean_scalar(v) for k, v in source.items()}


def _json(value: Any) -> str:
    return json.dumps(_clean_scalar(value), ensure_ascii=False, sort_keys=True)


def _clean_id(value: Any) -> str:
    cleaned = _clean_scalar(value)
    if cleaned is None:
        return ""
    return str(cleaned).strip()


def _normalized_uploader(value: Any) -> str:
    return _clean_id(value).casefold()


def _timestamp(value: Any) -> pd.Timestamp | None:
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    return pd.Timestamp(parsed)


def _app_id(value: Any) -> int | None:
    text = _clean_id(value)
    if not text.isdigit():
        return None
    return int(text)


def _publish_time_sort_key(row: dict[str, Any]) -> tuple[bool, str, str]:
    """PIT 排序只使用根记录 V_PUBLISH_TIME；缺失时间稳定置后。"""
    publish_ts = _timestamp(row.get("v_publish_time"))
    return (
        publish_ts is None,
        publish_ts.isoformat() if publish_ts is not None else "",
        _clean_id(row.get("v_id")),
    )


def _order_value(value: Any) -> tuple[int, str]:
    text = _clean_id(value)
    if not text:
        return (0, "")
    try:
        return (int(text), text)
    except ValueError:
        return (10**9, text)


def _path_token(value: Any, fallback: int = 0) -> str:
    number, text = _order_value(value)
    if text and number < 10**9:
        return f"{number:06d}"
    if text:
        return f"999999:{text}"
    return f"{fallback:06d}"


def _read_table(input_root: Path, key: str) -> pd.DataFrame:
    rel = TABLE_DIRS[key]
    directory = input_root / rel
    candidates: list[Path] = []
    if directory.is_file() and directory.suffix == ".parquet":
        candidates = [directory]
    elif directory.exists():
        candidates = sorted(directory.rglob("*.parquet"))
    else:
        legacy = input_root / f"{rel}.parquet"
        if legacy.exists():
            candidates = [legacy]
    if not candidates:
        raise FileNotFoundError(f"缺少 MAC raw 表 {key}: {directory}")

    frames = [pd.read_parquet(path) for path in candidates]
    frame = pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]
    frame.columns = [str(col).lower() for col in frame.columns]
    missing = REQUIRED_COLUMNS[key] - set(frame.columns)
    if missing:
        raise ValueError(f"MAC raw 表 {key} 缺字段: {sorted(missing)}")
    if key == "structure":
        columns = set(frame.columns)
        item_structure = {"v_item_id", "v_app_id"} <= columns
        legacy_structure = {"v_component_id", "v_text_id"} <= columns
        if not item_structure and not legacy_structure:
            raise ValueError(
                "MAC raw 表 structure 缺少新版字段 "
                "['v_app_id', 'v_item_id']，且不满足旧快照兼容字段 "
                "['v_component_id', 'v_text_id']"
            )
    return frame


def load_tables(input_root: Path) -> dict[str, pd.DataFrame]:
    tables: dict[str, pd.DataFrame] = {}
    for key in TABLE_DIRS:
        try:
            tables[key] = _read_table(input_root, key)
        except FileNotFoundError:
            if key not in OPTIONAL_LEGACY_TABLES:
                raise
            tables[key] = pd.DataFrame(columns=sorted(REQUIRED_COLUMNS[key]))
    return tables


def _records_by_id(frame: pd.DataFrame, id_col: str = "v_id") -> tuple[dict[str, dict[str, Any]], list[str]]:
    records: dict[str, dict[str, Any]] = {}
    duplicates: list[str] = []
    for record in frame.to_dict(orient="records"):
        entity_id = _clean_id(record.get(id_col))
        if not entity_id:
            continue
        if entity_id in records:
            duplicates.append(entity_id)
            continue
        records[entity_id] = record
    return records, duplicates


def _is_published(frame: pd.DataFrame) -> pd.Series:
    visible = frame["v_visible"].astype("string").str.strip().eq("1")
    valid = pd.to_numeric(frame["v_valid_id"], errors="coerce").ge(7)
    level = pd.to_numeric(frame["v_level_id"], errors="coerce").le(4)
    return visible & valid & level


def decode_text_content(content: Any) -> tuple[str, str]:
    """返回 (decoded_html, status)，失败时不抛异常并保留审计状态。"""
    text = _clean_id(content)
    if not text:
        return "", "empty"
    if text.lstrip().startswith("<"):
        return text, "raw_html"
    compact = re.sub(r"\s+", "", text)
    compact += "=" * (-len(compact) % 4)
    try:
        decoded = base64.b64decode(compact.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError):
        return "", "invalid_base64"
    try:
        return decoded.decode("utf-8"), "ok"
    except UnicodeDecodeError:
        return decoded.decode("utf-8", errors="replace"), "utf8_replace"


def normalize_minio_object_key(
    path: Any, bucket: str = DEFAULT_MINIO_BUCKET
) -> tuple[str, str]:
    source = _clean_id(path)
    if not source:
        return "", "missing_path"
    if source.casefold().startswith("data:"):
        return "", "unsupported_data_uri"
    if "\\" in source or "\x00" in source:
        return "", "unsafe_path"
    try:
        parsed = urlsplit(source)
    except ValueError:
        return "", "invalid_url"
    if parsed.scheme and parsed.scheme.casefold() not in {"http", "https"}:
        return "", "invalid_url"
    if parsed.scheme and not parsed.netloc:
        return "", "invalid_url"
    parts = [
        part
        for part in unquote(parsed.path or "").split("/")
        if part not in {"", "."}
    ]
    if not parts or any(part == ".." for part in parts):
        return "", "unsafe_path"
    if bucket in parts:
        parts = parts[parts.index(bucket) + 1 :]
    elif parsed.scheme:
        return "", "unmapped_bucket"
    if parts and parts[0] == bucket:
        parts = parts[1:]
    if not parts:
        return "", "missing_object_key"
    return "/".join(parts), "ok"


def _image_object_candidates(object_key: str) -> list[str]:
    if object_key.casefold().endswith(".png"):
        return [object_key[:-4] + ".svg", object_key]
    return [object_key]


def _static_file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _static_image_content_type(path: Path) -> str:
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


def load_static_asset_index(static_root: Path) -> dict[str, dict[str, Any]]:
    """读取静态包 importer 落地的 locator→本地对象白名单。"""
    path = static_root / "mac_static_asset_index.parquet"
    if not path.is_file():
        return {}
    frame = pd.read_parquet(path)
    required = {
        "request_id",
        "export_status",
        "local_relative_path",
        "sha256",
        "bytes",
        "content_type",
    }
    if not required <= set(frame.columns):
        return {}
    records: dict[str, dict[str, Any]] = {}
    successful = frame["export_status"].isin(
        ["success", "success_svg_variant"]
    )
    for record in frame.loc[successful].to_dict(orient="records"):
        request_id = _clean_id(record.get("request_id"))
        if request_id:
            records[request_id] = record
    return records


def validate_image_asset(
    record: dict[str, Any],
    *,
    static_root: Path,
    index_record: dict[str, Any] | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    locator = classify_static_reference(record.get("v_path"))
    canonical = _clean_id(locator.get("canonical_locator"))
    if not canonical:
        return False, _clean_id(locator.get("inventory_status")), {}
    request_id = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if index_record is None:
        return False, "missing_static_asset", {
            "dataset_static_request_id": request_id,
            "dataset_static_source_object_key": _clean_id(
                locator.get("object_key")
            ),
        }
    relative = _clean_id(index_record.get("local_relative_path"))
    relative_path = Path(*relative.split("/"))
    if (
        not relative
        or relative_path.is_absolute()
        or any(part in {"", ".", ".."} for part in relative_path.parts)
    ):
        return False, "unsafe_static_path", {}
    resolved_root = static_root.resolve()
    candidate = static_root / relative_path
    resolved_candidate = candidate.resolve()
    if (
        resolved_root not in resolved_candidate.parents
        or not candidate.is_file()
    ):
        return False, "missing_static_asset", {}
    content_type = _static_image_content_type(candidate)
    actual_sha256 = _static_file_sha256(candidate)
    actual_bytes = candidate.stat().st_size
    if not content_type:
        return False, "invalid_content_type", {}
    if actual_sha256 != _clean_id(index_record.get("sha256")):
        return False, "sha256_mismatch", {}
    if actual_bytes != int(index_record.get("bytes") or 0):
        return False, "size_mismatch", {}
    return True, "ok", {
        "dataset_static_request_id": request_id,
        "dataset_static_bucket": _clean_id(locator.get("bucket")),
        "dataset_static_source_object_key": _clean_id(
            locator.get("object_key")
        ),
        "dataset_static_object_key": _clean_id(
            index_record.get("resolved_object_key")
        ),
        "dataset_static_relative_path": relative_path.as_posix(),
        "dataset_static_content_type": content_type,
        "dataset_static_sha256": actual_sha256,
        "dataset_static_bytes": actual_bytes,
    }


class _PlainTextParser(HTMLParser):
    BLOCK_TAGS = {
        "p",
        "div",
        "br",
        "li",
        "tr",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_to_text(html: str) -> str:
    if not html:
        return ""
    parser = _PlainTextParser()
    try:
        parser.feed(html)
        text = "".join(parser.parts)
    except Exception:
        text = re.sub(r"<[^>]+>", " ", html)
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


class _CardRefParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.values: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if "card" in name.lower() and value:
                self.values.append(value)


def extract_card_refs(html: str) -> list[str]:
    if not html:
        return []
    parser = _CardRefParser()
    try:
        parser.feed(html)
    except Exception:
        pass
    values = list(parser.values)
    values.extend(
        match.group(1)
        for match in re.finditer(
            r"data-[^=\s>]*card[^=\s>]*\s*=\s*[\"']([^\"']+)[\"']",
            html,
            flags=re.IGNORECASE,
        )
    )
    found: list[str] = []
    seen: set[str] = set()
    for value in values:
        for entity_id in ID_PATTERN.findall(value):
            if entity_id not in seen:
                found.append(entity_id)
                seen.add(entity_id)
    return found


class _ChartRefParser(HTMLParser):
    """提取新式 Article ``table[chart-id]`` 的显式 CustomChart 引用。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.values: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag.casefold() != "table":
            return
        for name, value in attrs:
            if name.casefold() == "chart-id" and value:
                self.values.append(value.strip())


def extract_chart_refs(html: str) -> list[str]:
    if not html:
        return []
    parser = _ChartRefParser()
    try:
        parser.feed(html)
    except Exception:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for value in parser.values:
        if not value.isdigit() or len(value) > 15:
            continue
        chart_id = value.zfill(15)
        if chart_id not in seen:
            found.append(chart_id)
            seen.add(chart_id)
    return found


class _ImageRefParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.values: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag.casefold() != "img":
            return
        for name, value in attrs:
            if name.casefold() == "src" and value:
                self.values.append(value.strip())


def extract_image_refs(html: str) -> list[str]:
    if not html:
        return []
    parser = _ImageRefParser()
    try:
        parser.feed(html)
    except Exception:
        return []
    return parser.values


def load_article_body_html_enrichments(
    root: Path | None,
) -> dict[str, dict[str, Any]]:
    """读取项目侧逐页复核的 Article body_html enrichment。"""
    if root is None:
        return {}
    resolved = root.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"Article enrichment 目录不存在: {resolved}")
    enrichments: dict[str, dict[str, Any]] = {}
    for manifest_path in sorted(resolved.glob("*.json")):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("schema_version") != ("mac_article_body_html_enrichment.v1"):
            raise ValueError(f"Article enrichment schema 不支持: {manifest_path}")
        article_id = _clean_id(manifest.get("article_id"))
        text_id = _clean_id(manifest.get("source_text_id"))
        html_name = _clean_id(manifest.get("body_html_file"))
        image_urls = manifest.get("source_image_urls")
        if not article_id or not text_id or not html_name:
            raise ValueError(f"Article enrichment 缺关键绑定: {manifest_path}")
        if not isinstance(image_urls, list) or not all(
            isinstance(value, str) and value.strip() for value in image_urls
        ):
            raise ValueError(f"Article enrichment 图片 URL 非法: {manifest_path}")
        if int(manifest.get("source_image_count") or -1) != len(image_urls):
            raise ValueError(f"Article enrichment 图片数与 URL 不一致: {manifest_path}")
        html_path = (manifest_path.parent / html_name).resolve()
        if html_path.parent != manifest_path.parent.resolve():
            raise ValueError(f"Article enrichment HTML 必须与 manifest 同目录: {html_path}")
        body_html = html_path.read_text(encoding="utf-8")
        actual_hash = hashlib.sha256(body_html.encode("utf-8")).hexdigest()
        expected_hash = _clean_id(manifest.get("body_html_sha256"))
        if expected_hash != actual_hash:
            raise ValueError(f"Article enrichment HTML hash 不一致: {manifest_path}")
        body_text = html_to_text(body_html)
        if not body_text.strip():
            raise ValueError(f"Article enrichment 没有可消费文本: {manifest_path}")
        if article_id in enrichments:
            raise ValueError(f"Article enrichment 重复 article_id={article_id}")
        enrichments[article_id] = {
            **manifest,
            "article_id": article_id,
            "source_text_id": text_id,
            "source_image_urls": [value.strip() for value in image_urls],
            "body_html": body_html,
            "body_text": body_text,
            "body_html_sha256": actual_hash,
            "manifest_path": str(manifest_path),
        }
    return enrichments


def _extract_ids(value: Any) -> list[str]:
    text = _clean_id(value)
    return list(dict.fromkeys(ID_PATTERN.findall(text)))


def _extract_topic_ids(value: Any) -> list[str]:
    return [topic_id for topic_id in _extract_ids(value) if topic_id.strip("0")]


class MacReportCorpusBuilder:
    def __init__(
        self,
        tables: dict[str, pd.DataFrame],
        *,
        excluded_uploaders: Iterable[str] = DEFAULT_EXCLUDED_UPLOADERS,
        excluded_root_ids: Iterable[str] = DEFAULT_EXCLUDED_ROOT_IDS,
        weekly_work_report_uploaders: Iterable[str] = DEFAULT_WEEKLY_WORK_REPORT_UPLOADERS,
        content_audit_uploaders: Iterable[str] = DEFAULT_CONTENT_AUDIT_UPLOADERS,
        article_body_html_enrichments: dict[str, dict[str, Any]] | None = None,
        static_root: Path = DEFAULT_STATIC_ROOT,
    ) -> None:
        self.tables = tables
        self.static_root = static_root.resolve()
        self.static_asset_index = load_static_asset_index(
            self.static_root
        )
        self.article_body_html_enrichments = article_body_html_enrichments or {}
        self.excluded_uploaders = {
            _normalized_uploader(value) for value in excluded_uploaders if _normalized_uploader(value)
        }
        self.excluded_root_ids = {_clean_id(value) for value in excluded_root_ids if _clean_id(value)}
        self.weekly_work_report_uploaders = {
            _normalized_uploader(value) for value in weekly_work_report_uploaders if _normalized_uploader(value)
        }
        self.content_audit_uploaders = {
            _normalized_uploader(value) for value in content_audit_uploaders if _normalized_uploader(value)
        }
        self.documents: list[dict[str, Any]] = []
        self.blocks: list[dict[str, Any]] = []
        self.edges: list[dict[str, Any]] = []
        self.audit: list[dict[str, Any]] = []
        self.document_storage_versions: dict[str, set[str]] = defaultdict(set)
        self.document_html_chart_refs: set[tuple[str, str]] = set()
        self.topic_table_available = not tables["topic"].empty
        self.topic_item_table_available = not tables["topic_item"].empty

        self.article, dup_article = _records_by_id(tables["article"])
        self.report, dup_report = _records_by_id(tables["report"])
        structure_columns = set(tables["structure"].columns)
        has_item_structure = {"v_item_id", "v_app_id"} <= structure_columns
        has_legacy_structure = {"v_component_id", "v_text_id"} <= structure_columns
        if has_item_structure and has_legacy_structure:
            self.structure_schema = "mixed_structure"
            self.structure_source_table = "MAC.T_MAC_APP_ITEM_STRUCTURE"
        elif has_item_structure:
            self.structure_schema = "item_structure"
            self.structure_source_table = "MAC.T_MAC_APP_ITEM_STRUCTURE"
        elif has_legacy_structure:
            self.structure_schema = "legacy_structure"
            self.structure_source_table = "MAC.T_MAC_APP_STRUCTURE"
        else:
            raise ValueError(
                "Structure 必须提供新版 V_ITEM_ID/V_APP_ID，"
                "或旧快照兼容字段 V_COMPONENT_ID/V_TEXT_ID"
            )
        self.structure, dup_structure = _records_by_id(tables["structure"])
        self.component, dup_component = _records_by_id(tables["component"])
        self.text, dup_text = _records_by_id(tables["text"])
        self.chart, dup_chart = _records_by_id(tables["chart"])
        self.chart_custom, dup_custom = _records_by_id(tables["chart_custom"])
        self.image, dup_image = _records_by_id(tables["image"])
        self.filters, dup_filter = _records_by_id(tables["filter"])
        self.controls, dup_control = _records_by_id(tables["control"])
        self.topic, dup_topic = _records_by_id(tables["topic"])
        self.image_asset_info: dict[str, dict[str, Any]] = {}
        for image_id, record in self.image.items():
            locator = classify_static_reference(record.get("v_path"))
            canonical = _clean_id(locator.get("canonical_locator"))
            request_id = (
                hashlib.sha256(canonical.encode("utf-8")).hexdigest()
                if canonical
                else ""
            )
            valid, status, metadata = validate_image_asset(
                record,
                static_root=self.static_root,
                index_record=self.static_asset_index.get(request_id),
            )
            self.image_asset_info[image_id] = {
                "dataset_payload_valid": valid,
                "dataset_payload_status": status,
                **metadata,
            }
        self.protocol_nested_article_ids = {
            _clean_id(record.get("v_item_id"))
            for record in self.component.values()
            if _app_id(record.get("v_app_id")) == ARTICLE_APP_ID and _clean_id(record.get("v_item_id"))
        }

        for entity_type, duplicates in {
            "article": dup_article,
            "report": dup_report,
            "structure": dup_structure,
            "component": dup_component,
            "text": dup_text,
            "chart": dup_chart,
            "chart_custom": dup_custom,
            "image": dup_image,
            "filter": dup_filter,
            "control": dup_control,
            "topic": dup_topic,
        }.items():
            for entity_id in duplicates:
                self._audit(
                    "error",
                    "duplicate_primary_key",
                    entity_type=entity_type,
                    entity_id=entity_id,
                    detail="同一 raw snapshot 出现重复主键；保留首行用于诊断",
                )

        self.topic_item_memberships: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        topic_item_keys: set[tuple[str, str, int]] = set()
        for row in tables["topic_item"].to_dict(orient="records"):
            topic_id = _clean_id(row.get("v_topic_id"))
            item_id = _clean_id(row.get("v_item_id"))
            app_id = _app_id(row.get("v_app_id"))
            if not topic_id or not item_id or app_id is None:
                self._audit(
                    "warning",
                    "invalid_topic_item",
                    entity_type="topic_item",
                    entity_id=f"{topic_id}:{item_id}",
                    detail=_json(_row_dict(row)),
                )
                continue
            key = (topic_id, item_id, app_id)
            if key in topic_item_keys:
                self._audit(
                    "error",
                    "duplicate_primary_key",
                    entity_type="topic_item",
                    entity_id=":".join(map(str, key)),
                    detail="TopicItem 逻辑复合键重复",
                )
                continue
            topic_item_keys.add(key)
            if app_id == ARTICLE_APP_ID:
                entity_type = "article"
            elif app_id == REPORT_APP_ID:
                entity_type = "report"
            else:
                self._audit(
                    "warning",
                    "unknown_topic_item_app",
                    entity_type="topic_item",
                    entity_id=":".join(map(str, key)),
                    detail=f"V_APP_ID={app_id}",
                )
                continue
            self.topic_item_memberships[(entity_type, item_id)].append(row)
        for rows in self.topic_item_memberships.values():
            rows.sort(
                key=lambda row: (
                    _order_value(row.get("v_priority")),
                    _clean_id(row.get("v_topic_id")),
                )
            )

        self.article_body: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in tables["article_body"].to_dict(orient="records"):
            self.article_body[_clean_id(row.get("v_article_id"))].append(row)
        for rows in self.article_body.values():
            rows.sort(key=lambda row: (_order_value(row.get("v_order")), _order_value(row.get("v_index"))))

        self.article_children: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in tables["article"].to_dict(orient="records"):
            parent_id = _clean_id(row.get("v_parent_id"))
            if parent_id:
                self.article_children[parent_id].append(row)
        for rows in self.article_children.values():
            rows.sort(
                key=lambda row: (
                    _clean_id(row.get("v_publish_time")),
                    _clean_id(row.get("v_create_time")),
                    _clean_id(row.get("v_id")),
                )
            )

        self.structure_children: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in tables["structure"].to_dict(orient="records"):
            self.structure_children[_clean_id(row.get("v_parent_id"))].append(row)
        for rows in self.structure_children.values():
            rows.sort(key=lambda row: (_order_value(row.get("v_index")), _clean_id(row.get("v_id"))))

        self.filter_controls: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in tables["filter_control"].to_dict(orient="records"):
            self.filter_controls[_clean_id(row.get("v_filter_id"))].append(row)
        for rows in self.filter_controls.values():
            rows.sort(key=lambda row: (_order_value(row.get("v_order")), _clean_id(row.get("v_control_id"))))

        for table_name, frame in tables.items():
            self._audit(
                "info",
                "table_rows",
                entity_type=table_name,
                detail=str(len(frame)),
            )
        if self.image:
            image_payload_status: dict[str, int] = defaultdict(int)
            for asset in self.image_asset_info.values():
                valid = bool(asset["dataset_payload_valid"])
                status = _clean_id(asset["dataset_payload_status"])
                image_payload_status["valid" if valid else status] += 1
            self._audit(
                (
                    "warning"
                    if any(key != "valid" for key in image_payload_status)
                    else "info"
                ),
                "image_static_coverage",
                entity_type="image",
                detail=_json(dict(sorted(image_payload_status.items()))),
            )
        for table_name in OPTIONAL_LEGACY_TABLES:
            if tables[table_name].empty:
                self._audit(
                    "warning",
                    "optional_mac_table_missing",
                    entity_type=table_name,
                    detail=(
                        "迁移期兼容运行；完成14表 full 导入后可解析 "
                        "Topic 分类、缺失标题与 Image 原图"
                    ),
                )

    def _audit(
        self,
        severity: str,
        event_type: str,
        *,
        document_id: str = "",
        entity_type: str = "",
        entity_id: str = "",
        detail: str = "",
    ) -> None:
        self.audit.append(
            {
                "severity": severity,
                "event_type": event_type,
                "document_id": document_id,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "detail": detail,
            }
        )

    def _edge(
        self,
        document_id: str,
        from_type: str,
        from_id: str,
        relation: str,
        to_type: str,
        to_id: str,
        order_path: str,
        source_table: str,
        resolved: bool,
    ) -> None:
        self.edges.append(
            {
                "document_id": document_id,
                "from_type": from_type,
                "from_id": from_id,
                "relation": relation,
                "to_type": to_type,
                "to_id": to_id,
                "order_path": order_path,
                "source_table": source_table,
                "resolved": bool(resolved),
            }
        )

    def _block(
        self,
        *,
        document_id: str,
        document_type: str,
        order_path: str,
        block_type: str,
        source_table: str,
        source_row_id: str,
        source_component_id: str = "",
        title: str = "",
        text_html: str = "",
        text_plain: str = "",
        decode_status: str = "",
        payload: Any = None,
    ) -> str:
        payload_json = _json(payload or {})
        block_seed = "|".join(
            [
                document_id,
                order_path,
                block_type,
                source_table,
                source_row_id,
                source_component_id,
            ]
        )
        block_id = hashlib.sha256(block_seed.encode("utf-8")).hexdigest()[:24]
        self.blocks.append(
            {
                "block_id": block_id,
                "document_id": document_id,
                "document_type": document_type,
                "order_path": order_path,
                "block_type": block_type,
                "source_table": source_table,
                "source_row_id": source_row_id,
                "source_component_id": source_component_id,
                "title": title,
                "text_html": text_html,
                "text_plain": text_plain,
                "decode_status": decode_status,
                "payload_json": payload_json,
                "payload_hash": hashlib.sha256(payload_json.encode("utf-8")).hexdigest(),
            }
        )
        return block_id

    def _entity_matches(
        self,
        item_id: str,
        *,
        allowed_types: Iterable[str] | None = None,
    ) -> list[str]:
        allowed = set(allowed_types) if allowed_types is not None else None
        matches: list[str] = []
        for entity_type, records in (
            ("text", self.text),
            ("image", self.image),
            ("chart_custom", self.chart_custom),
            ("chart", self.chart),
            ("structure", self.structure),
        ):
            if (allowed is None or entity_type in allowed) and item_id in records:
                matches.append(entity_type)
        return matches

    def _emit_text(
        self,
        document_id: str,
        document_type: str,
        text_id: str,
        order_path: str,
        *,
        from_type: str,
        from_id: str,
        relation: str,
        component_id: str = "",
    ) -> None:
        record = self.text.get(text_id)
        self._edge(
            document_id,
            from_type,
            from_id,
            relation,
            "text",
            text_id,
            order_path,
            "MAC.T_MAC_APP_TEXT",
            record is not None,
        )
        if record is None:
            self._audit(
                "warning",
                "missing_text",
                document_id=document_id,
                entity_type="text",
                entity_id=text_id,
            )
            return
        decoded_html, status = decode_text_content(record.get("v_content"))
        plain = html_to_text(decoded_html)
        self._block(
            document_id=document_id,
            document_type=document_type,
            order_path=order_path,
            block_type="text",
            source_table="MAC.T_MAC_APP_TEXT",
            source_row_id=text_id,
            source_component_id=component_id,
            text_html=decoded_html,
            text_plain=plain,
            decode_status=status,
            payload=_row_dict(record),
        )
        if status not in {"ok", "raw_html", "empty"}:
            self._audit(
                "warning",
                "text_decode",
                document_id=document_id,
                entity_type="text",
                entity_id=text_id,
                detail=status,
            )
        for offset, ref_id in enumerate(extract_card_refs(decoded_html)):
            self._emit_item(
                document_id,
                document_type,
                ref_id,
                f"{order_path}/card-{offset:04d}",
                from_type="text",
                from_id=text_id,
                relation="html_data_card",
                allowed_types=("chart_custom", "chart"),
            )
        self._emit_html_chart_refs(
            document_id,
            document_type,
            decoded_html,
            order_path,
            from_type="text",
            from_id=text_id,
        )

    def _emit_html_chart_refs(
        self,
        document_id: str,
        document_type: str,
        html: str,
        order_path: str,
        *,
        from_type: str,
        from_id: str,
    ) -> None:
        """按 table[chart-id] 精确勾稽 CustomChart，并在文档内去重。"""
        for offset, chart_id in enumerate(extract_chart_refs(html)):
            key = (document_id, chart_id)
            if key in self.document_html_chart_refs:
                continue
            self.document_html_chart_refs.add(key)
            self._emit_chart(
                document_id,
                document_type,
                "chart_custom",
                chart_id,
                f"{order_path}/chart-{offset:04d}",
                from_type=from_type,
                from_id=from_id,
                relation="html_table_chart_id",
            )

    def _chart_context(
        self,
        chart_type: str,
        record: dict[str, Any],
        document_id: str,
        order_path: str,
    ) -> dict[str, Any]:
        chart_id = _clean_id(record.get("v_id"))
        context: dict[str, Any] = {"record": _row_dict(record), "filter": None, "controls": []}
        filter_id = _clean_id(record.get("v_filter_id"))
        if filter_id:
            filter_record = self.filters.get(filter_id)
            self._edge(
                document_id,
                chart_type,
                chart_id,
                "uses_filter",
                "filter",
                filter_id,
                order_path,
                "MAC.T_MAC_APP_FILTER",
                filter_record is not None,
            )
            if filter_record is None:
                self._audit(
                    "warning",
                    "missing_filter",
                    document_id=document_id,
                    entity_type="filter",
                    entity_id=filter_id,
                )
            else:
                context["filter"] = _row_dict(filter_record)
            for link in self.filter_controls.get(filter_id, []):
                control_id = _clean_id(link.get("v_control_id"))
                control = self.controls.get(control_id)
                self._edge(
                    document_id,
                    "filter",
                    filter_id,
                    "contains_control",
                    "control",
                    control_id,
                    order_path,
                    "MAC.T_MAC_APP_FILTER_CONTROL",
                    control is not None,
                )
                context["controls"].append(
                    {
                        "link": _row_dict(link),
                        "control": _row_dict(control) if control else None,
                    }
                )
                if control is None:
                    self._audit(
                        "warning",
                        "missing_control",
                        document_id=document_id,
                        entity_type="control",
                        entity_id=control_id,
                    )
        if chart_type == "chart_custom":
            source_chart_id = _clean_id(record.get("v_parent_id"))
            if source_chart_id:
                source_chart = self.chart.get(source_chart_id)
                self._edge(
                    document_id,
                    "chart_custom",
                    chart_id,
                    "copyfrom",
                    "chart",
                    source_chart_id,
                    order_path,
                    "MAC.T_MAC_APP_CHART_CUSTOM",
                    source_chart is not None,
                )
                context["source_chart"] = _row_dict(source_chart) if source_chart else None
                if source_chart is None:
                    self._audit(
                        "warning",
                        "missing_source_chart",
                        document_id=document_id,
                        entity_type="chart",
                        entity_id=source_chart_id,
                    )
        return context

    def _emit_chart(
        self,
        document_id: str,
        document_type: str,
        chart_type: str,
        chart_id: str,
        order_path: str,
        *,
        from_type: str,
        from_id: str,
        relation: str,
        component_id: str = "",
    ) -> None:
        records = self.chart_custom if chart_type == "chart_custom" else self.chart
        record = records.get(chart_id)
        table = "MAC.T_MAC_APP_CHART_CUSTOM" if chart_type == "chart_custom" else "MAC.T_MAC_APP_CHART"
        self._edge(
            document_id,
            from_type,
            from_id,
            relation,
            chart_type,
            chart_id,
            order_path,
            table,
            record is not None,
        )
        if record is None:
            self._audit(
                "warning",
                "missing_chart",
                document_id=document_id,
                entity_type=chart_type,
                entity_id=chart_id,
            )
            return
        context = self._chart_context(chart_type, record, document_id, order_path)
        self._block(
            document_id=document_id,
            document_type=document_type,
            order_path=order_path,
            block_type=chart_type,
            source_table=table,
            source_row_id=chart_id,
            source_component_id=component_id,
            title=_clean_id(record.get("v_title")),
            payload=context,
        )

    def _emit_image(
        self,
        document_id: str,
        document_type: str,
        image_id: str,
        order_path: str,
        *,
        from_type: str,
        from_id: str,
        relation: str,
        component_id: str = "",
    ) -> None:
        record = self.image.get(image_id)
        self._edge(
            document_id,
            from_type,
            from_id,
            relation,
            "image",
            image_id,
            order_path,
            "MAC.T_MAC_APP_IMAGE",
            record is not None,
        )
        if record is None:
            self._audit(
                "warning",
                "missing_image",
                document_id=document_id,
                entity_type="image",
                entity_id=image_id,
            )
            return
        asset = self.image_asset_info.get(
            image_id,
            {
                "dataset_payload_valid": False,
                "dataset_payload_status": "missing_static_asset",
            },
        )
        payload = {**_row_dict(record), **asset}
        if not bool(asset["dataset_payload_valid"]):
            self._audit(
                "warning",
                "image_static_unavailable",
                document_id=document_id,
                entity_type="image",
                entity_id=image_id,
                detail=_json(
                    {
                        "status": asset["dataset_payload_status"],
                        "v_path": _clean_id(record.get("v_path")),
                    }
                ),
            )
        self._block(
            document_id=document_id,
            document_type=document_type,
            order_path=order_path,
            block_type="image",
            source_table="MAC.T_MAC_APP_IMAGE",
            source_row_id=image_id,
            source_component_id=component_id,
            title=_clean_id(record.get("v_title")),
            payload=payload,
        )

    def _emit_component(
        self,
        document_id: str,
        document_type: str,
        component_id: str,
        order_path: str,
        *,
        from_type: str,
        from_id: str,
        relation: str,
        visited_structures: set[str] | None = None,
        visited_articles: set[str] | None = None,
        visited_components: set[str] | None = None,
    ) -> None:
        component_path = set(visited_components or ())
        if component_id in component_path:
            self._audit(
                "error",
                "component_cycle_or_repeat",
                document_id=document_id,
                entity_type="component",
                entity_id=component_id,
                detail=order_path,
            )
            return
        component_path.add(component_id)
        component = self.component.get(component_id)
        self._edge(
            document_id,
            from_type,
            from_id,
            relation,
            "component",
            component_id,
            order_path,
            "MAC.T_MAC_APP_COMPONENT",
            component is not None,
        )
        if component is None:
            self._audit(
                "warning",
                "missing_component",
                document_id=document_id,
                entity_type="component",
                entity_id=component_id,
            )
            return
        item_id = _clean_id(component.get("v_item_id"))
        component_app_id = _app_id(component.get("v_app_id"))
        if not item_id:
            self._block(
                document_id=document_id,
                document_type=document_type,
                order_path=order_path,
                block_type="unresolved_item",
                source_table="MAC.T_MAC_APP_COMPONENT",
                source_row_id="",
                source_component_id=component_id,
                payload={"component": _row_dict(component)},
            )
            self._audit(
                "warning",
                "empty_item_id",
                document_id=document_id,
                entity_type="component",
                entity_id=component_id,
            )
            return
        if component_app_id == COMPONENT_APP_ID:
            self._emit_component(
                document_id,
                document_type,
                item_id,
                order_path,
                from_type="component",
                from_id=component_id,
                relation="app_7_component",
                visited_structures=visited_structures,
                visited_articles=visited_articles,
                visited_components=component_path,
            )
            return
        if component_app_id == TEXT_APP_ID:
            self.document_storage_versions[document_id].add("v1_component_text")
            self._emit_text(
                document_id,
                document_type,
                item_id,
                order_path,
                from_type="component",
                from_id=component_id,
                relation="app_8_text",
                component_id=component_id,
            )
            return
        if component_app_id == ARTICLE_APP_ID:
            self.document_storage_versions[document_id].add("v2_component_article")
            self._emit_nested_article(
                document_id,
                document_type,
                item_id,
                order_path,
                from_type="component",
                from_id=component_id,
                relation="app_3_article",
                visited_articles=visited_articles or set(),
            )
            return
        if component_app_id == CHART_APP_ID:
            chart_type = (
                "chart_custom"
                if _clean_id(component.get("v_is_custom")) == "1"
                else "chart"
            )
            self._emit_chart(
                document_id,
                document_type,
                chart_type,
                item_id,
                order_path,
                from_type="component",
                from_id=component_id,
                relation="app_2_chart",
                component_id=component_id,
            )
            return
        if component_app_id == IMAGE_APP_ID:
            self._emit_image(
                document_id,
                document_type,
                item_id,
                order_path,
                from_type="component",
                from_id=component_id,
                relation="app_9_image",
                component_id=component_id,
            )
            return
        self._edge(
            document_id,
            "component",
            component_id,
            "unknown_app_item",
            "unknown",
            item_id,
            order_path,
            "MAC.T_MAC_APP_COMPONENT",
            False,
        )
        self._block(
            document_id=document_id,
            document_type=document_type,
            order_path=order_path,
            block_type="unresolved_item",
            source_table="MAC.T_MAC_APP_COMPONENT",
            source_row_id=item_id,
            source_component_id=component_id,
            payload={
                "component": _row_dict(component),
                "app_id": component_app_id,
            },
        )
        self._audit(
            "warning",
            "unknown_component_app",
            document_id=document_id,
            entity_type="component",
            entity_id=component_id,
            detail=f"V_APP_ID={component_app_id};V_ITEM_ID={item_id}",
        )

    def _emit_nested_article(
        self,
        document_id: str,
        document_type: str,
        article_id: str,
        order_path: str,
        *,
        from_type: str,
        from_id: str,
        relation: str,
        visited_articles: set[str],
    ) -> None:
        record = self.article.get(article_id)
        self._edge(
            document_id,
            from_type,
            from_id,
            relation,
            "article",
            article_id,
            order_path,
            "MAC.T_MAC_APP_ARTICLE",
            record is not None,
        )
        if record is None:
            self._audit(
                "warning",
                "missing_nested_article",
                document_id=document_id,
                entity_type="article",
                entity_id=article_id,
            )
            return
        if article_id in visited_articles:
            self._audit(
                "error",
                "article_cycle_or_repeat",
                document_id=document_id,
                entity_type="article",
                entity_id=article_id,
                detail=order_path,
            )
            return
        visited_articles.add(article_id)
        self._emit_article_record_content(
            document_id,
            record,
            order_prefix=order_path,
            entity_type="article_nested",
            visited_articles=visited_articles,
        )
        visited_articles.discard(article_id)

    def _emit_item(
        self,
        document_id: str,
        document_type: str,
        item_id: str,
        order_path: str,
        *,
        from_type: str,
        from_id: str,
        relation: str,
        component_id: str = "",
        component_payload: dict[str, Any] | None = None,
        visited_structures: set[str] | None = None,
        allowed_types: Iterable[str] | None = None,
    ) -> None:
        if not item_id:
            self._audit(
                "warning",
                "empty_item_id",
                document_id=document_id,
                entity_type=from_type,
                entity_id=from_id,
            )
            return
        matches = self._entity_matches(
            item_id,
            allowed_types=allowed_types,
        )
        if len(matches) != 1:
            event = "unresolved_item" if not matches else "ambiguous_item"
            self._edge(
                document_id,
                from_type,
                from_id,
                relation,
                "unknown" if not matches else "ambiguous",
                item_id,
                order_path,
                "MAC.T_MAC_APP_COMPONENT",
                False,
            )
            self._block(
                document_id=document_id,
                document_type=document_type,
                order_path=order_path,
                block_type=event,
                source_table="MAC.T_MAC_APP_COMPONENT",
                source_row_id=item_id,
                source_component_id=component_id,
                payload={"component": _row_dict(component_payload or {}), "matches": matches},
            )
            self._audit(
                "warning",
                event,
                document_id=document_id,
                entity_type="item",
                entity_id=item_id,
                detail=",".join(matches),
            )
            return

        item_type = matches[0]
        if item_type == "text":
            self._emit_text(
                document_id,
                document_type,
                item_id,
                order_path,
                from_type=from_type,
                from_id=from_id,
                relation=relation,
                component_id=component_id,
            )
        elif item_type in {"chart", "chart_custom"}:
            self._emit_chart(
                document_id,
                document_type,
                item_type,
                item_id,
                order_path,
                from_type=from_type,
                from_id=from_id,
                relation=relation,
                component_id=component_id,
            )
        elif item_type == "image":
            self._emit_image(
                document_id,
                document_type,
                item_id,
                order_path,
                from_type=from_type,
                from_id=from_id,
                relation=relation,
                component_id=component_id,
            )
        else:
            self._emit_structure(
                document_id,
                document_type,
                item_id,
                order_path,
                from_type=from_type,
                from_id=from_id,
                relation=relation,
                visited=visited_structures or set(),
            )

    def _emit_structure(
        self,
        document_id: str,
        document_type: str,
        structure_id: str,
        order_path: str,
        *,
        from_type: str,
        from_id: str,
        relation: str,
        visited: set[str],
    ) -> None:
        node = self.structure.get(structure_id)
        use_legacy_row = bool(
            node is not None
            and self.structure_schema == "mixed_structure"
            and (
                _clean_id(node.get("v_component_id"))
                or _clean_id(node.get("v_text_id"))
            )
            and not (
                _clean_id(node.get("v_item_id"))
                or _clean_id(node.get("v_app_id"))
            )
        )
        node_source_table = (
            "MAC.T_MAC_APP_STRUCTURE"
            if self.structure_schema == "legacy_structure" or use_legacy_row
            else "MAC.T_MAC_APP_ITEM_STRUCTURE"
        )
        self._edge(
            document_id,
            from_type,
            from_id,
            relation,
            "structure",
            structure_id,
            order_path,
            node_source_table,
            node is not None,
        )
        if node is None:
            self._audit(
                "warning",
                "missing_structure",
                document_id=document_id,
                entity_type="structure",
                entity_id=structure_id,
            )
            return
        if structure_id in visited:
            self._audit(
                "error",
                "structure_cycle_or_repeat",
                document_id=document_id,
                entity_type="structure",
                entity_id=structure_id,
                detail=order_path,
            )
            return
        visited.add(structure_id)

        title = _clean_id(node.get("v_title"))
        if title:
            self._block(
                document_id=document_id,
                document_type=document_type,
                order_path=f"{order_path}/title",
                block_type="heading",
                source_table=node_source_table,
                source_row_id=structure_id,
                title=title,
                text_plain=title,
                decode_status="plain",
                payload=_row_dict(node),
            )
        if self.structure_schema != "legacy_structure" and not use_legacy_row:
            self._emit_structure_item(
                document_id,
                document_type,
                node,
                structure_id,
                f"{order_path}/item",
                visited,
            )
        else:
            text_id = _clean_id(node.get("v_text_id"))
            if text_id:
                self._emit_text(
                    document_id,
                    document_type,
                    text_id,
                    f"{order_path}/text",
                    from_type="structure",
                    from_id=structure_id,
                    relation="contains_text",
                )
            component_id = _clean_id(node.get("v_component_id"))
            if component_id:
                self._emit_component(
                    document_id,
                    document_type,
                    component_id,
                    f"{order_path}/component",
                    from_type="structure",
                    from_id=structure_id,
                    relation="contains_component",
                    visited_structures=visited,
                )
        for offset, child in enumerate(self.structure_children.get(structure_id, [])):
            child_id = _clean_id(child.get("v_id"))
            child_path = f"{order_path}/{_path_token(child.get('v_index'), offset)}"
            self._emit_structure(
                document_id,
                document_type,
                child_id,
                child_path,
                from_type="structure",
                from_id=structure_id,
                relation="children",
                visited=visited,
            )
        visited.discard(structure_id)

    def _emit_structure_item(
        self,
        document_id: str,
        document_type: str,
        node: dict[str, Any],
        structure_id: str,
        order_path: str,
        visited_structures: set[str],
    ) -> None:
        item_id = _clean_id(node.get("v_item_id"))
        app_id = _app_id(node.get("v_app_id"))
        if not item_id and app_id is None:
            return
        if not item_id or app_id is None:
            self._block(
                document_id=document_id,
                document_type=document_type,
                order_path=order_path,
                block_type="unresolved_item",
                source_table=self.structure_source_table,
                source_row_id=item_id,
                payload={"structure": _row_dict(node), "app_id": app_id},
            )
            self._audit(
                "warning",
                "empty_item_id" if not item_id else "unknown_structure_app",
                document_id=document_id,
                entity_type="structure",
                entity_id=structure_id,
                detail=f"V_APP_ID={app_id};V_ITEM_ID={item_id}",
            )
            return
        if app_id == COMPONENT_APP_ID:
            self._emit_component(
                document_id,
                document_type,
                item_id,
                order_path,
                from_type="structure",
                from_id=structure_id,
                relation="app_7_component",
                visited_structures=visited_structures,
            )
            return
        if app_id == TEXT_APP_ID:
            self._emit_text(
                document_id,
                document_type,
                item_id,
                order_path,
                from_type="structure",
                from_id=structure_id,
                relation="app_8_text",
            )
            return
        if app_id == ARTICLE_APP_ID:
            self._emit_nested_article(
                document_id,
                document_type,
                item_id,
                order_path,
                from_type="structure",
                from_id=structure_id,
                relation="app_3_article",
                visited_articles=set(),
            )
            return
        if app_id == CHART_APP_ID:
            matches = self._entity_matches(
                item_id,
                allowed_types={"chart", "chart_custom"},
            )
            if len(matches) == 1:
                self._emit_chart(
                    document_id,
                    document_type,
                    matches[0],
                    item_id,
                    order_path,
                    from_type="structure",
                    from_id=structure_id,
                    relation="app_2_chart",
                )
                return
            event = "unresolved_item" if not matches else "ambiguous_item"
            self._block(
                document_id=document_id,
                document_type=document_type,
                order_path=order_path,
                block_type=event,
                source_table=self.structure_source_table,
                source_row_id=item_id,
                payload={"structure": _row_dict(node), "matches": matches},
            )
            self._audit(
                "warning",
                event,
                document_id=document_id,
                entity_type="item",
                entity_id=item_id,
                detail=",".join(matches),
            )
            return
        if app_id in ITEM_STRUCTURE_IMAGE_APP_IDS:
            self._emit_image(
                document_id,
                document_type,
                item_id,
                order_path,
                from_type="structure",
                from_id=structure_id,
                relation=f"app_{app_id}_image",
            )
            return
        self._edge(
            document_id,
            "structure",
            structure_id,
            "unknown_app_item",
            "unknown",
            item_id,
            order_path,
            self.structure_source_table,
            False,
        )
        self._block(
            document_id=document_id,
            document_type=document_type,
            order_path=order_path,
            block_type="unresolved_item",
            source_table=self.structure_source_table,
            source_row_id=item_id,
            payload={"structure": _row_dict(node), "app_id": app_id},
        )
        self._audit(
            "warning",
            "unknown_structure_app",
            document_id=document_id,
            entity_type="structure",
            entity_id=structure_id,
            detail=f"V_APP_ID={app_id};V_ITEM_ID={item_id}",
        )

    def _emit_article_body_html(
        self,
        document_id: str,
        record: dict[str, Any],
        order_path: str,
    ) -> None:
        raw = _clean_id(record.get("v_body_html"))
        if not raw:
            return
        html, status = decode_text_content(raw)
        if status == "invalid_base64":
            html, status = raw, "raw_html_unmarked"
        plain = html_to_text(html)
        self._block(
            document_id=document_id,
            document_type="word",
            order_path=order_path,
            block_type="body_html",
            source_table="MAC.T_MAC_APP_ARTICLE",
            source_row_id=_clean_id(record.get("v_id")),
            text_html=html,
            text_plain=plain,
            decode_status=status,
            payload={"v_body_html": raw},
        )
        self._emit_html_chart_refs(
            document_id,
            "word",
            html,
            order_path,
            from_type="article",
            from_id=_clean_id(record.get("v_id")),
        )

    def _emit_article_body_html_enrichment(
        self,
        document_id: str,
        record: dict[str, Any],
        order_path: str,
    ) -> dict[str, Any] | None:
        article_id = _clean_id(record.get("v_id"))
        enrichment = self.article_body_html_enrichments.get(article_id)
        if enrichment is None:
            return None
        text_id = _clean_id(enrichment.get("source_text_id"))
        expected_title = _clean_id(enrichment.get("title"))
        failures: list[str] = []
        if expected_title and expected_title != _clean_id(record.get("v_title")):
            failures.append("title_mismatch")
        source_was_emitted = any(
            block["document_id"] == document_id
            and block["source_table"] == "MAC.T_MAC_APP_TEXT"
            and block["source_row_id"] == text_id
            for block in self.blocks
        )
        if not source_was_emitted:
            failures.append("source_text_not_in_document")
        source_text = self.text.get(text_id)
        if source_text is None:
            failures.append("source_text_missing")
            source_image_urls: list[str] = []
        else:
            source_html, decode_status = decode_text_content(source_text.get("v_content"))
            if decode_status not in {"ok", "raw_html"}:
                failures.append(f"source_text_decode_status={decode_status}")
            source_image_urls = extract_image_refs(source_html)
        expected_urls = enrichment["source_image_urls"]
        if source_image_urls != expected_urls:
            failures.append("source_image_urls_mismatch")
        if failures:
            self._audit(
                "error",
                "article_body_html_enrichment_rejected",
                document_id=document_id,
                entity_type="article",
                entity_id=article_id,
                detail=_json(
                    {
                        "failures": failures,
                        "source_text_id": text_id,
                        "expected_image_count": len(expected_urls),
                        "actual_image_count": len(source_image_urls),
                    }
                ),
            )
            return None

        provenance = {
            key: value
            for key, value in enrichment.items()
            if key
            not in {
                "body_html",
                "body_text",
                "manifest_path",
            }
        }
        self._block(
            document_id=document_id,
            document_type="word",
            order_path=order_path,
            block_type="body_html_enrichment",
            source_table="AQH.ARTICLE_BODY_HTML_ENRICHMENT",
            source_row_id=article_id,
            source_component_id=text_id,
            text_html=enrichment["body_html"],
            text_plain=enrichment["body_text"],
            decode_status="visual_transcription",
            payload=provenance,
        )
        self._emit_html_chart_refs(
            document_id,
            "word",
            enrichment["body_html"],
            order_path,
            from_type="article",
            from_id=article_id,
        )
        self._audit(
            "info",
            "article_body_html_enrichment",
            document_id=document_id,
            entity_type="article",
            entity_id=article_id,
            detail=_json(
                {
                    "source_text_id": text_id,
                    "source_image_count": len(expected_urls),
                    "body_html_sha256": enrichment["body_html_sha256"],
                    "review_status": enrichment.get("review_status", ""),
                }
            ),
        )
        return enrichment

    def _emit_article_record_content(
        self,
        document_id: str,
        record: dict[str, Any],
        *,
        order_prefix: str,
        entity_type: str,
        visited_articles: set[str] | None = None,
    ) -> None:
        record_id = _clean_id(record.get("v_id"))
        abstract_id = _clean_id(record.get("v_abstract_id"))
        if abstract_id:
            self._emit_text(
                document_id,
                "word",
                abstract_id,
                f"{order_prefix}/abstract",
                from_type=entity_type,
                from_id=record_id,
                relation="has_abstract",
            )
        body_id = _clean_id(record.get("v_body_id"))
        if body_id:
            self.document_storage_versions[document_id].add("v3_inline_text")
            self._emit_text(
                document_id,
                "word",
                body_id,
                f"{order_prefix}/body_id",
                from_type=entity_type,
                from_id=record_id,
                relation="has_body_text",
            )
        self._emit_article_body_html(
            document_id,
            record,
            f"{order_prefix}/body_html",
        )
        for offset, body in enumerate(
            self.article_body.get(record_id, []),
            start=1,
        ):
            component_id = _clean_id(body.get("v_component_id"))
            local_order = _path_token(body.get("v_order"), offset)
            self._emit_component(
                document_id,
                "word",
                component_id,
                f"{order_prefix}/{local_order}",
                from_type=entity_type,
                from_id=record_id,
                relation="body_contains",
                visited_articles=visited_articles,
            )
        for offset, custom_id in enumerate(_extract_ids(record.get("v_custom_ids"))):
            self._emit_item(
                document_id,
                "word",
                custom_id,
                f"{order_prefix}/custom-{offset:04d}",
                from_type=entity_type,
                from_id=record_id,
                relation="custom_ids",
                allowed_types=("chart_custom", "chart"),
            )

    def _article_support_records(
        self,
        root: dict[str, Any],
        document_id: str,
    ) -> list[dict[str, Any]]:
        root_id = _clean_id(root.get("v_id"))
        root_uploader = _normalized_uploader(root.get("v_uploader"))
        root_title = _clean_id(root.get("v_title"))
        root_publish = _timestamp(root.get("v_publish_time"))
        accepted: list[dict[str, Any]] = []
        for candidate in self.article_children.get(root_id, []):
            candidate_id = _clean_id(candidate.get("v_id"))
            if candidate_id in self.protocol_nested_article_ids:
                continue
            reasons: list[str] = []
            if _is_published(pd.DataFrame([candidate])).iloc[0]:
                reasons.append("candidate_is_formal_root")
            if _normalized_uploader(candidate.get("v_uploader")) != root_uploader:
                reasons.append("uploader_mismatch")
            candidate_title = _clean_id(candidate.get("v_title"))
            if candidate_title and candidate_title != root_title:
                reasons.append("title_mismatch")
            candidate_publish = _timestamp(candidate.get("v_publish_time"))
            candidate_create = _timestamp(candidate.get("v_create_time"))
            if root_publish is None:
                reasons.append("root_publish_time_missing")
            elif candidate_publish is not None:
                if candidate_publish > root_publish:
                    reasons.append("candidate_after_root_publish")
            elif candidate_create is None or candidate_create > root_publish:
                reasons.append("candidate_time_not_pit_safe")
            if reasons:
                self._audit(
                    "info",
                    "article_support_rejected",
                    document_id=document_id,
                    entity_type="article",
                    entity_id=candidate_id,
                    detail=_json(reasons),
                )
                continue
            accepted.append(candidate)
        return accepted

    def _document_text_chars(self, block_start: int) -> int:
        text_parts = [row["text_plain"] for row in self.blocks[block_start:] if row["text_plain"]]
        return len("\n\n".join(text_parts))

    def _resolve_document_topics(
        self,
        root: dict[str, Any],
        document_id: str,
        document_type: str,
    ) -> tuple[str, str, list[str], list[str], list[dict[str, Any]]]:
        entity_type = "article" if document_type == "word" else "report"
        root_id = _clean_id(root.get("v_id"))
        candidates: list[dict[str, Any]] = []
        for offset, topic_id in enumerate(_extract_topic_ids(root.get("v_topic_id"))):
            candidates.append(
                {
                    "topic_id": topic_id,
                    "relation": "direct_topic_id",
                    "priority": None,
                    "app_id": (ARTICLE_APP_ID if entity_type == "article" else REPORT_APP_ID),
                    "order_path": f"topic/direct-{offset:04d}",
                    "source_table": ("MAC.T_MAC_APP_ARTICLE" if entity_type == "article" else "MAC.T_MAC_APP_REPORT"),
                }
            )
        for offset, row in enumerate(self.topic_item_memberships.get((entity_type, root_id), [])):
            candidates.append(
                {
                    "topic_id": _clean_id(row.get("v_topic_id")),
                    "relation": "topic_item_membership",
                    "priority": _clean_id(row.get("v_priority")),
                    "app_id": _app_id(row.get("v_app_id")),
                    "order_path": f"topic/item-{offset:04d}",
                    "source_table": "MAC.T_MAC_APP_TOPIC_ITEM",
                }
            )

        topic_ids: list[str] = []
        topic_titles: list[str] = []
        topic_relations: list[dict[str, Any]] = []
        preferred_topic_title = ""
        preferred_topic_id = ""
        for candidate in candidates:
            topic_id = candidate["topic_id"]
            if not topic_id or not topic_id.strip("0"):
                continue
            topic_record = self.topic.get(topic_id)
            resolved = topic_record is not None
            topic_title = _clean_id(topic_record.get("v_title")) if topic_record is not None else ""
            self._edge(
                document_id,
                entity_type,
                root_id,
                candidate["relation"],
                "topic",
                topic_id,
                candidate["order_path"],
                candidate["source_table"],
                resolved,
            )
            if not resolved:
                self._audit(
                    ("warning" if self.topic_table_available else "info"),
                    ("missing_topic" if self.topic_table_available else "topic_lookup_deferred"),
                    document_id=document_id,
                    entity_type="topic",
                    entity_id=topic_id,
                    detail=candidate["relation"],
                )
            elif not topic_title:
                self._audit(
                    "warning",
                    "empty_topic_title",
                    document_id=document_id,
                    entity_type="topic",
                    entity_id=topic_id,
                    detail=candidate["relation"],
                )
            relation = {
                **candidate,
                "resolved": resolved,
                "topic_title": topic_title,
                "topic_visible": (_clean_id(topic_record.get("v_visible")) if topic_record is not None else ""),
                "topic_valid_id": (_clean_id(topic_record.get("v_valid_id")) if topic_record is not None else ""),
                "topic_level_id": (_clean_id(topic_record.get("v_level_id")) if topic_record is not None else ""),
            }
            topic_relations.append(relation)
            if topic_id not in topic_ids:
                topic_ids.append(topic_id)
            if topic_title and topic_title not in topic_titles:
                topic_titles.append(topic_title)
            if topic_title and not preferred_topic_title:
                preferred_topic_title = topic_title
                preferred_topic_id = topic_id

        source_title = _clean_id(root.get("v_title"))
        if source_title:
            return (
                source_title,
                "root_title",
                topic_ids,
                topic_titles,
                topic_relations,
            )
        if preferred_topic_title:
            version = _clean_id(root.get("v_version"))
            if version:
                resolved_title = f"{preferred_topic_title}_第[{version}]期"
                title_source = "topic_version"
            else:
                resolved_title = preferred_topic_title
                title_source = "topic_without_version"
                self._audit(
                    "warning",
                    "topic_title_missing_version",
                    document_id=document_id,
                    entity_type=entity_type,
                    entity_id=root_id,
                    detail=preferred_topic_id,
                )
            self._audit(
                "info",
                "topic_title_fallback",
                document_id=document_id,
                entity_type=entity_type,
                entity_id=root_id,
                detail=_json(
                    {
                        "topic_id": preferred_topic_id,
                        "topic_title": preferred_topic_title,
                        "version": version,
                        "resolved_title": resolved_title,
                    }
                ),
            )
            return (
                resolved_title,
                title_source,
                topic_ids,
                topic_titles,
                topic_relations,
            )
        self._audit(
            "warning",
            "missing_document_title",
            document_id=document_id,
            entity_type=entity_type,
            entity_id=root_id,
            detail=_json({"topic_ids": topic_ids}),
        )
        return "", "missing", topic_ids, topic_titles, topic_relations

    def _finalize_document(
        self,
        root: dict[str, Any],
        document_id: str,
        document_type: str,
        block_start: int,
        audit_start: int,
        *,
        root_content_char_count: int,
        recovery_methods: Iterable[str] = (),
        support_record_ids: Iterable[str] = (),
        body_html: str = "",
        body_html_source: str = "none",
        body_html_provenance: dict[str, Any] | None = None,
        structure_root_id: str = "",
        report_root_resolution: str = "",
    ) -> None:
        doc_blocks = self.blocks[block_start:]
        doc_blocks.sort(key=lambda row: (row["order_path"], row["block_id"]))
        text_parts = [row["text_plain"] for row in doc_blocks if row["text_plain"]]
        html_parts = [row["text_html"] for row in doc_blocks if row["text_html"]]
        block_ids = [row["block_id"] for row in doc_blocks]
        source_tables = sorted({row["source_table"] for row in doc_blocks})
        content_text = "\n\n".join(text_parts)
        content_storage_versions = sorted(self.document_storage_versions.get(document_id, set()))
        recovery_methods_list = sorted(set(recovery_methods))
        support_record_ids_list = sorted(set(support_record_ids))
        (
            resolved_title,
            title_source,
            topic_ids,
            topic_titles,
            topic_relations,
        ) = self._resolve_document_topics(root, document_id, document_type)
        source_tables = sorted(
            set(source_tables)
            | {relation["source_table"] for relation in topic_relations if relation.get("source_table")}
            | ({"MAC.T_MAC_APP_TOPIC"} if any(relation.get("resolved") for relation in topic_relations) else set())
        )
        recovered_content_char_count = max(0, len(content_text) - root_content_char_count)
        if not content_text.strip():
            content_recovery_status = "missing"
        elif recovered_content_char_count and root_content_char_count:
            content_recovery_status = "support_augmented"
        elif recovered_content_char_count:
            content_recovery_status = "support_recovered"
        else:
            content_recovery_status = "root_only"
        if not content_text.strip():
            self._audit(
                "warning",
                "empty_document",
                document_id=document_id,
                entity_type=document_type,
                entity_id=_clean_id(root.get("v_id")),
            )
        document_events = self.audit[audit_start:]
        replay_issue_types = sorted(
            {
                event["event_type"]
                for event in document_events
                if event["severity"] in {"warning", "error"}
                and event["event_type"] in REPLAY_GRAPH_ISSUE_EVENT_TYPES
            }
        )
        unresolved = sum(
            1
            for event in document_events
            if event["severity"] in {"warning", "error"}
        )
        resolved_block_types = {
            row["block_type"]
            for row in doc_blocks
            if row["block_type"] not in {"unresolved_item", "ambiguous_item"}
        }
        if (
            {"missing_structure", "missing_structure_root_id"}
            & set(replay_issue_types)
            and not resolved_block_types
        ):
            source_graph_status = "missing_structure"
        elif resolved_block_types and replay_issue_types:
            source_graph_status = "partial"
        elif resolved_block_types:
            source_graph_status = "resolved"
        elif doc_blocks:
            source_graph_status = "unresolved"
        else:
            source_graph_status = "empty"
        content_hash_input = {
            "root": _row_dict(root),
            "resolved_title": resolved_title,
            "topic_relations": topic_relations,
            "blocks": [(row["block_id"], row["payload_hash"]) for row in doc_blocks],
        }
        self.documents.append(
            {
                "document_id": document_id,
                "document_type": document_type,
                "source_root_id": _clean_id(root.get("v_id")),
                "structure_root_id": structure_root_id,
                "report_root_resolution": report_root_resolution,
                "title": resolved_title,
                "source_title": _clean_id(root.get("v_title")),
                "title_source": title_source,
                "subtitle": _clean_id(root.get("v_sub_title")),
                "uploader": _clean_id(root.get("v_uploader")),
                "publish_ts": _clean_scalar(root.get("v_publish_time")),
                "create_ts": _clean_scalar(root.get("v_create_time")),
                "update_ts": _clean_scalar(root.get("v_update_time")),
                "valid_id": _clean_id(root.get("v_valid_id")),
                "level_id": _clean_id(root.get("v_level_id")),
                "visible": _clean_id(root.get("v_visible")),
                "version": _clean_id(root.get("v_version")),
                "parent_id": _clean_id(root.get("v_parent_id")),
                "topic_id": _clean_id(root.get("v_topic_id")),
                "topic_ids_json": _json(topic_ids),
                "topic_titles_json": _json(topic_titles),
                "topic_relations_json": _json(topic_relations),
                "signature": _clean_id(root.get("v_signature")),
                "content_text": content_text,
                "content_html": "\n".join(html_parts),
                "body_html": body_html,
                "body_html_source": body_html_source,
                "body_html_provenance_json": _json(body_html_provenance or {}),
                "content_storage_versions_json": _json(content_storage_versions),
                "root_content_char_count": root_content_char_count,
                "recovered_content_char_count": (recovered_content_char_count),
                "content_recovery_status": content_recovery_status,
                "content_recovery_methods_json": _json(recovery_methods_list),
                "support_record_ids_json": _json(support_record_ids_list),
                "block_count": len(doc_blocks),
                "text_block_count": sum(
                    row["block_type"]
                    in {
                        "text",
                        "body_html",
                        "body_html_enrichment",
                        "heading",
                    }
                    for row in doc_blocks
                ),
                "chart_block_count": sum(row["block_type"] in {"chart", "chart_custom"} for row in doc_blocks),
                "image_block_count": sum(
                    row["block_type"] == "image" for row in doc_blocks
                ),
                "unresolved_ref_count": unresolved,
                "source_graph_status": source_graph_status,
                "replay_issue_types_json": _json(replay_issue_types),
                "root_metadata_json": _json(_row_dict(root)),
                "block_order_json": _json(block_ids),
                "source_tables_json": _json(source_tables),
                "content_hash": hashlib.sha256(_json(content_hash_input).encode("utf-8")).hexdigest(),
            }
        )
        uploader = _normalized_uploader(root.get("v_uploader"))
        if uploader in self.content_audit_uploaders:
            self._audit(
                ("warning" if content_recovery_status == "missing" else "info"),
                "uploader_content_status",
                document_id=document_id,
                entity_type=document_type,
                entity_id=_clean_id(root.get("v_id")),
                detail=_json(
                    {
                        "uploader": uploader,
                        "status": content_recovery_status,
                        "root_chars": root_content_char_count,
                        "recovered_chars": (recovered_content_char_count),
                        "final_chars": len(content_text),
                        "methods": recovery_methods_list,
                        "support_record_ids": support_record_ids_list,
                    }
                ),
            )
        if not _clean_scalar(root.get("v_publish_time")):
            self._audit(
                "warning",
                "missing_publish_time",
                document_id=document_id,
                entity_type=document_type,
                entity_id=_clean_id(root.get("v_id")),
            )

    def _build_article(self, root: dict[str, Any]) -> None:
        root_id = _clean_id(root.get("v_id"))
        document_id = f"mac:article:{root_id}"
        block_start = len(self.blocks)
        audit_start = len(self.audit)

        self._emit_article_record_content(
            document_id,
            root,
            order_prefix="000000",
            entity_type="article",
            visited_articles={root_id},
        )
        root_content_chars = self._document_text_chars(block_start)
        enrichment = self._emit_article_body_html_enrichment(
            document_id,
            root,
            order_path="050000/body_html_enrichment",
        )
        recovery_methods: list[str] = []
        if enrichment is not None:
            body_html = enrichment["body_html"]
            body_html_source = "visual_transcription"
            body_html_provenance = {
                key: value
                for key, value in enrichment.items()
                if key
                not in {
                    "body_html",
                    "body_text",
                    "manifest_path",
                }
            }
            recovery_methods.append("article_body_html_visual_transcription")
        else:
            raw_body_html = _clean_id(root.get("v_body_html"))
            if raw_body_html:
                body_html, decode_status = decode_text_content(raw_body_html)
                if decode_status == "invalid_base64":
                    body_html = raw_body_html
                    decode_status = "raw_html_unmarked"
                body_html_source = "source_v_body_html"
                body_html_provenance = {
                    "article_id": root_id,
                    "source_table": "MAC.T_MAC_APP_ARTICLE",
                    "source_field": "v_body_html",
                    "decode_status": decode_status,
                }
            else:
                body_html = ""
                body_html_source = "none"
                body_html_provenance = {}
        support_ids: list[str] = []
        for offset, support in enumerate(self._article_support_records(root, document_id)):
            support_id = _clean_id(support.get("v_id"))
            support_ids.append(support_id)
            support_prefix = f"100000/{offset:06d}:{support_id}"
            self._edge(
                document_id,
                "article",
                root_id,
                "has_content_record",
                "article_support",
                support_id,
                support_prefix,
                "MAC.T_MAC_APP_ARTICLE",
                True,
            )
            self._emit_article_record_content(
                document_id,
                support,
                order_prefix=support_prefix,
                entity_type="article_support",
                visited_articles={root_id, support_id},
            )
        if support_ids:
            recovery_methods.append("article_parent_content_record")
        self._finalize_document(
            root,
            document_id,
            "word",
            block_start,
            audit_start,
            root_content_char_count=root_content_chars,
            recovery_methods=recovery_methods,
            support_record_ids=support_ids,
            body_html=body_html,
            body_html_source=body_html_source,
            body_html_provenance=body_html_provenance,
        )

    def _build_report(self, root: dict[str, Any]) -> None:
        root_id = _clean_id(root.get("v_id"))
        document_id = f"mac:report:{root_id}"
        block_start = len(self.blocks)
        audit_start = len(self.audit)
        structure_root = _clean_id(root.get("v_structure_root_id"))
        recovery_methods: list[str] = []
        if not structure_root:
            report_root_resolution = "missing_structure_root_id"
            self._audit(
                "error",
                "missing_structure_root_id",
                document_id=document_id,
                entity_type="report",
                entity_id=root_id,
            )
        elif structure_root in self.structure:
            report_root_resolution = "structure"
            self._emit_structure(
                document_id,
                "ppt",
                structure_root,
                "000000",
                from_type="report",
                from_id=root_id,
                relation="structure_root",
                visited=set(),
            )
        elif structure_root in self.text:
            report_root_resolution = "text_fallback"
            self._audit(
                "info",
                "structure_root_text_fallback",
                document_id=document_id,
                entity_type="report",
                entity_id=root_id,
                detail=structure_root,
            )
            self._emit_text(
                document_id,
                "ppt",
                structure_root,
                "000000",
                from_type="report",
                from_id=root_id,
                relation="structure_root_text_fallback",
            )
            recovery_methods.append("structure_root_text_fallback")
        elif self.structure_children.get(structure_root):
            report_root_resolution = "orphan_children_fallback"
            orphan_children = self.structure_children[structure_root]
            self._audit(
                "info",
                "structure_root_children_fallback",
                document_id=document_id,
                entity_type="report",
                entity_id=root_id,
                detail=_json([_clean_id(child.get("v_id")) for child in orphan_children]),
            )
            for offset, child in enumerate(orphan_children):
                child_id = _clean_id(child.get("v_id"))
                child_path = "000000/orphan-" + _path_token(child.get("v_index"), offset)
                self._emit_structure(
                    document_id,
                    "ppt",
                    child_id,
                    child_path,
                    from_type="report",
                    from_id=root_id,
                    relation="structure_root_child",
                    visited=set(),
                )
            recovery_methods.append("structure_root_children_fallback")
        else:
            report_root_resolution = "missing_structure"
            self._audit(
                "warning",
                "missing_structure",
                document_id=document_id,
                entity_type="structure",
                entity_id=structure_root,
            )
        final_chars = self._document_text_chars(block_start)
        root_chars = 0 if recovery_methods else final_chars
        self._finalize_document(
            root,
            document_id,
            "ppt",
            block_start,
            audit_start,
            root_content_char_count=root_chars,
            recovery_methods=recovery_methods,
            structure_root_id=structure_root,
            report_root_resolution=report_root_resolution,
        )

    def build(self) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        published_articles = self.tables["article"].loc[_is_published(self.tables["article"])]
        published_reports = self.tables["report"].loc[_is_published(self.tables["report"])]
        for document_type, frame in (
            ("word", published_articles),
            ("ppt", published_reports),
        ):
            excluded = frame.loc[frame["v_uploader"].map(_normalized_uploader).isin(self.excluded_uploaders)]
            for row in excluded.to_dict(orient="records"):
                root_id = _clean_id(row.get("v_id"))
                prefix = "article" if document_type == "word" else "report"
                self._audit(
                    "info",
                    "excluded_uploader_noise",
                    document_id=f"mac:{prefix}:{root_id}",
                    entity_type=document_type,
                    entity_id=root_id,
                    detail=_json(
                        {
                            "uploader": _normalized_uploader(row.get("v_uploader")),
                            "title": _clean_id(row.get("v_title")),
                        }
                    ),
                )
        published_articles = published_articles.loc[
            ~published_articles["v_uploader"].map(_normalized_uploader).isin(self.excluded_uploaders)
        ]
        published_reports = published_reports.loc[
            ~published_reports["v_uploader"].map(_normalized_uploader).isin(self.excluded_uploaders)
        ]
        self._audit(
            "info",
            "published_roots",
            entity_type="article",
            detail=str(len(published_articles)),
        )
        self._audit(
            "info",
            "published_roots",
            entity_type="report",
            detail=str(len(published_reports)),
        )

        article_rows = sorted(
            published_articles.to_dict(orient="records"),
            key=_publish_time_sort_key,
        )
        report_rows = sorted(
            published_reports.to_dict(orient="records"),
            key=_publish_time_sort_key,
        )
        for root in article_rows:
            self._build_article(root)
        for root in report_rows:
            self._build_report(root)
        self._apply_document_exclusions()

        if not self.documents:
            raise ValueError("正式发布 Article/Report 均为 0，拒绝生成空语料")

        documents = pd.DataFrame(self.documents, columns=DOCUMENT_COLUMNS)
        blocks = pd.DataFrame(self.blocks, columns=BLOCK_COLUMNS)
        edges = pd.DataFrame(self.edges, columns=EDGE_COLUMNS)
        audit = pd.DataFrame(self.audit, columns=AUDIT_COLUMNS)
        return documents, blocks, edges, audit

    def _apply_document_exclusions(self) -> None:
        """在正文协议回放后按根 ID、作者和损坏状态剔除训练噪音。"""
        excluded: list[tuple[dict[str, Any], str]] = []
        for document in self.documents:
            root_id = _clean_id(document.get("source_root_id"))
            uploader = _normalized_uploader(document.get("uploader"))
            title = _clean_id(document.get("source_title") or document.get("title"))
            is_weekly_work_report = WEEKLY_WORK_REPORT_MARKER in title
            event_type = ""
            if root_id in self.excluded_root_ids:
                event_type = "excluded_explicit_damaged_document"
            elif is_weekly_work_report and uploader in self.weekly_work_report_uploaders:
                event_type = "excluded_internal_weekly_work_report"
            elif is_weekly_work_report and document.get("content_recovery_status") == "missing":
                event_type = "excluded_damaged_weekly_work_report"
            if event_type:
                excluded.append((document, event_type))
        if not excluded:
            return

        excluded_ids = {_clean_id(document.get("document_id")) for document, _ in excluded}
        self.documents = [row for row in self.documents if _clean_id(row.get("document_id")) not in excluded_ids]
        self.blocks = [row for row in self.blocks if _clean_id(row.get("document_id")) not in excluded_ids]
        self.edges = [row for row in self.edges if _clean_id(row.get("document_id")) not in excluded_ids]
        self.audit = [row for row in self.audit if _clean_id(row.get("document_id")) not in excluded_ids]
        for document, event_type in excluded:
            document_id = _clean_id(document.get("document_id"))
            self._audit(
                "info",
                event_type,
                document_id=document_id,
                entity_type=_clean_id(document.get("document_type")),
                entity_id=_clean_id(document.get("source_root_id")),
                detail=_json(
                    {
                        "uploader": _normalized_uploader(document.get("uploader")),
                        "title": _clean_id(document.get("source_title") or document.get("title")),
                        "content_recovery_status": _clean_id(document.get("content_recovery_status")),
                    }
                ),
            )

    def build_primary_datasets(
        self,
        documents: pd.DataFrame,
        blocks: pd.DataFrame,
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """构建显式 article/report 集与全量 chart 联合集。"""
        article = documents.loc[documents["document_type"].eq("word")].copy().reset_index(drop=True)
        report = documents.loc[documents["document_type"].eq("ppt")].copy().reset_index(drop=True)

        references: dict[tuple[str, str], set[str]] = defaultdict(set)
        chart_blocks = blocks.loc[blocks["block_type"].isin(["chart", "chart_custom"])]
        for row in chart_blocks[["block_type", "source_row_id", "document_id"]].itertuples(index=False):
            references[(str(row.block_type), _clean_id(row.source_row_id))].add(str(row.document_id))

        chart_rows: list[dict[str, Any]] = []
        for chart_type, frame, source_table in (
            ("chart", self.tables["chart"], "MAC.T_MAC_APP_CHART"),
            (
                "chart_custom",
                self.tables["chart_custom"],
                "MAC.T_MAC_APP_CHART_CUSTOM",
            ),
        ):
            duplicated = frame["v_id"].astype("string").duplicated(keep=False)
            for record, is_duplicate in zip(
                frame.to_dict(orient="records"),
                duplicated.tolist(),
                strict=True,
            ):
                chart_id = _clean_id(record.get("v_id"))
                filter_id = _clean_id(record.get("v_filter_id"))
                filter_record = self.filters.get(filter_id) if filter_id else None
                controls: list[dict[str, Any]] = []
                unresolved_controls = 0
                for link in self.filter_controls.get(filter_id, []):
                    control_id = _clean_id(link.get("v_control_id"))
                    control = self.controls.get(control_id)
                    if control is None:
                        unresolved_controls += 1
                    controls.append(
                        {
                            "link": _row_dict(link),
                            "control": _row_dict(control) if control else None,
                        }
                    )
                source_chart_id = _clean_id(record.get("v_parent_id")) if chart_type == "chart_custom" else ""
                source_chart = self.chart.get(source_chart_id) if source_chart_id else None
                document_ids = sorted(references.get((chart_type, chart_id), set()))
                context = {
                    "record": _row_dict(record),
                    "source_chart": (_row_dict(source_chart) if source_chart else None),
                    "filter": (_row_dict(filter_record) if filter_record else None),
                    "controls": controls,
                    "document_ids": document_ids,
                }
                row = _row_dict(record)
                row.update(
                    {
                        "dataset_chart_type": chart_type,
                        "dataset_source_table": source_table,
                        "dataset_chart_id": chart_id,
                        "dataset_source_chart_id": source_chart_id,
                        "dataset_source_chart_resolved": bool(not source_chart_id or source_chart is not None),
                        "dataset_filter_id": filter_id,
                        "dataset_filter_resolved": bool(not filter_id or filter_record is not None),
                        "dataset_filter_json": _json(_row_dict(filter_record) if filter_record else {}),
                        "dataset_controls_json": _json(controls),
                        "dataset_control_count": len(controls),
                        "dataset_unresolved_control_count": unresolved_controls,
                        "dataset_document_ids_json": _json(document_ids),
                        "dataset_document_ref_count": len(document_ids),
                        "dataset_duplicate_primary_key": bool(is_duplicate),
                        "dataset_payload_hash": hashlib.sha256(_json(context).encode("utf-8")).hexdigest(),
                    }
                )
                chart_rows.append(row)
        chart = pd.DataFrame(chart_rows)
        derived = [
            "dataset_chart_type",
            "dataset_source_table",
            "dataset_chart_id",
            "dataset_source_chart_id",
            "dataset_source_chart_resolved",
            "dataset_filter_id",
            "dataset_filter_resolved",
            "dataset_filter_json",
            "dataset_controls_json",
            "dataset_control_count",
            "dataset_unresolved_control_count",
            "dataset_document_ids_json",
            "dataset_document_ref_count",
            "dataset_duplicate_primary_key",
            "dataset_payload_hash",
        ]
        chart = chart[derived + [column for column in chart.columns if column not in derived]]
        return article, report, chart

    def build_image_dataset(self, blocks: pd.DataFrame) -> pd.DataFrame:
        """构建一次存储的 Image 搬运集，报告块只保留 ID 引用。"""
        references_by_id: dict[str, set[str]] = defaultdict(set)
        references_by_path: dict[str, set[str]] = defaultdict(set)
        references_by_object_key: dict[str, set[str]] = defaultdict(set)
        for row in blocks.itertuples(index=False):
            document_id = _clean_id(row.document_id)
            if row.block_type == "image":
                references_by_id[_clean_id(row.source_row_id)].add(
                    document_id
                )
            for path in extract_image_refs(_clean_id(row.text_html)):
                references_by_path[path].add(document_id)
                object_key, status = normalize_minio_object_key(path)
                if status == "ok":
                    references_by_object_key[object_key].add(document_id)

        rows: list[dict[str, Any]] = []
        frame = self.tables["image"]
        if frame.empty:
            derived = [
                "dataset_image_id",
                "dataset_source_table",
                "dataset_payload_valid",
                "dataset_payload_status",
                "dataset_document_ids_json",
                "dataset_document_ref_count",
                "dataset_duplicate_primary_key",
                "dataset_payload_hash",
            ]
            return pd.DataFrame(
                columns=derived + list(frame.columns)
            )
        duplicated = (
            frame["v_id"].astype("string").duplicated(keep=False)
        )
        for record, is_duplicate in zip(
            frame.to_dict(orient="records"),
            duplicated.tolist(),
            strict=True,
        ):
            image_id = _clean_id(record.get("v_id"))
            source_path = _clean_id(record.get("v_path"))
            document_ids = set(references_by_id.get(image_id, set()))
            if source_path:
                document_ids.update(references_by_path.get(source_path, set()))
            object_key, path_status = normalize_minio_object_key(source_path)
            if path_status == "ok":
                document_ids.update(
                    references_by_object_key.get(object_key, set())
                )
            asset = self.image_asset_info.get(
                image_id,
                {
                    "dataset_payload_valid": False,
                    "dataset_payload_status": "missing_static_asset",
                },
            )
            valid = bool(asset["dataset_payload_valid"])
            payload_status = _clean_id(asset["dataset_payload_status"])
            row = _row_dict(record)
            row.update(
                {
                    "dataset_image_id": image_id,
                    "dataset_source_table": "MAC.T_MAC_APP_IMAGE",
                    "dataset_payload_valid": valid,
                    "dataset_payload_status": payload_status,
                    "dataset_document_ids_json": _json(
                        sorted(document_ids)
                    ),
                    "dataset_document_ref_count": len(document_ids),
                    "dataset_duplicate_primary_key": bool(is_duplicate),
                    "dataset_payload_hash": hashlib.sha256(
                        _json(
                            {
                                "image_id": image_id,
                                "v_path": record.get("v_path"),
                                "static_path": asset.get(
                                    "dataset_static_relative_path"
                                ),
                                "content_type": asset.get(
                                    "dataset_static_content_type"
                                ),
                                "sha256": asset.get(
                                    "dataset_static_sha256"
                                ),
                                "bytes": asset.get(
                                    "dataset_static_bytes"
                                ),
                                "status": payload_status,
                                "documents": sorted(document_ids),
                            }
                        ).encode("utf-8")
                    ).hexdigest(),
                    **asset,
                }
            )
            rows.append(row)
        image = pd.DataFrame(rows)
        derived = [
            "dataset_image_id",
            "dataset_source_table",
            "dataset_payload_valid",
            "dataset_payload_status",
            "dataset_document_ids_json",
            "dataset_document_ref_count",
            "dataset_duplicate_primary_key",
            "dataset_payload_hash",
        ]
        return image[
            derived
            + [column for column in image.columns if column not in derived]
        ]


def _render_audit_md(
    root: Path,
    article: pd.DataFrame,
    report: pd.DataFrame,
    chart: pd.DataFrame,
    image: pd.DataFrame,
    documents: pd.DataFrame,
    blocks: pd.DataFrame,
    edges: pd.DataFrame,
    audit: pd.DataFrame,
    ppt_replay_audit: pd.DataFrame,
) -> str:
    rel_root = f"cache/{root.name}"
    word_count = int((documents["document_type"] == "word").sum())
    ppt_count = int((documents["document_type"] == "ppt").sum())
    issue_count = int(audit["severity"].isin(["warning", "error"]).sum())
    event_counts = audit.groupby(["severity", "event_type"], dropna=False).size().sort_values(ascending=False)
    event_rows = "\n".join(
        f"| {severity} | `{event_type}` | {count} |" for (severity, event_type), count in event_counts.items()
    )
    referenced_charts = int(chart["dataset_document_ref_count"].gt(0).sum())
    referenced_images = (
        int(image["dataset_document_ref_count"].gt(0).sum())
        if not image.empty
        else 0
    )
    valid_images = (
        int(image["dataset_payload_valid"].fillna(False).sum())
        if not image.empty
        else 0
    )
    empty_documents = int(documents["content_text"].fillna("").str.strip().eq("").sum())
    excluded_documents = int(audit["event_type"].isin(EXCLUSION_EVENT_TYPES).sum())
    topic_linked_documents = int(documents["topic_ids_json"].ne("[]").sum())
    topic_title_fallbacks = int(documents["title_source"].isin(["topic_version", "topic_without_version"]).sum())
    focus_documents = documents.loc[documents["uploader"].map(_normalized_uploader).eq("tangxiaodong")]
    focus_status = focus_documents["content_recovery_status"].value_counts().sort_index().to_dict()
    report_text_status = (
        report["content_recovery_status"].value_counts().sort_index().to_dict()
    )
    report_graph_status = (
        report["source_graph_status"].value_counts().sort_index().to_dict()
    )
    report_blank_reasons = (
        ppt_replay_audit.loc[
            ppt_replay_audit["blank_reason"].ne("has_text"),
            "blank_reason",
        ]
        .value_counts()
        .sort_index()
        .to_dict()
    )
    focus_storage_versions = (
        focus_documents.loc[
            focus_documents["document_type"].eq("word"),
            "content_storage_versions_json",
        ]
        .value_counts()
        .sort_index()
        .to_dict()
    )
    return f"""# MAC 历史报告语料审计

> 导航: [[raw/mac/README|← MAC raw]] · [[{rel_root}/meta|语料元数据]]

## 摘要

- article: {len(article)}
- report: {len(report)}
- chart + custom chart: {len(chart)}
- image: {len(image)}（static valid: {valid_images}）
- documents compatibility view: {len(documents)}
- Word / Article check: {word_count}
- PPT / Report check: {ppt_count}
- blocks: {len(blocks)}
- edges: {len(edges)}
- warning/error: {issue_count}
- empty documents: {empty_documents}
- excluded documents: {excluded_documents}
- charts referenced by formal documents: {referenced_charts}
- images referenced by formal documents: {referenced_images}
- Topic linked documents: {topic_linked_documents}
- Topic title fallbacks: {topic_title_fallbacks}

## Report 回放状态

- text status: `{_json(report_text_status)}`
- source graph status: `{_json(report_graph_status)}`
- empty text reasons: `{_json(report_blank_reasons)}`
- `content_recovery_status=missing` 仅表示没有可训练文字；Structure/Text/Image/Chart
  关系是否走通以 `source_graph_status` 为准，两者不得混用。
- 完整逐篇清单见同目录 `ppt_replay_audit.parquet`；`missing_structure_root_id`
  表示字段本身为空，`root_structure_broken` 表示字段非空但 Structure 根断链。

## tangxiaodong 正文复原

- documents: {len(focus_documents)}
- status: `{_json(focus_status)}`
- Article storage versions: `{_json(focus_storage_versions)}`
- 仅显式关系可进入正文；同标题、近时间或跨表 ID 碰撞只作候选审计。

## 事件分布

| severity | event_type | count |
|---|---|---:|
{event_rows}

## 下游

- [[{rel_root}/meta|Cache 元数据]]
- 下游训练协议由项目 SPEC 管理；本目录仅保存确定性语料产物。
"""


def _build_ppt_replay_audit(report: pd.DataFrame) -> pd.DataFrame:
    """生成 Report 根关系与空正文原因的互斥审计投影。"""
    audit = report[
        [
            "document_id",
            "source_root_id",
            "structure_root_id",
            "report_root_resolution",
            "title",
            "uploader",
            "publish_ts",
            "content_recovery_status",
            "block_count",
            "text_block_count",
            "chart_block_count",
            "image_block_count",
            "unresolved_ref_count",
            "source_graph_status",
            "replay_issue_types_json",
        ]
    ].copy()
    content = report["content_text"].fillna("").astype(str)
    audit["content_char_count"] = content.str.len()
    audit["blank_reason"] = "has_text"
    empty = content.str.strip().eq("")
    audit.loc[empty, "blank_reason"] = "empty_other"
    audit.loc[
        empty & audit["unresolved_ref_count"].gt(0),
        "blank_reason",
    ] = "unresolved_leaf"
    audit.loc[
        empty & audit["text_block_count"].gt(0),
        "blank_reason",
    ] = "empty_text"
    audit.loc[
        empty
        & audit["chart_block_count"].gt(0)
        & audit["image_block_count"].eq(0),
        "blank_reason",
    ] = "custom_chart_visual_only"
    audit.loc[
        empty
        & audit["image_block_count"].gt(0)
        & audit["text_block_count"].eq(0)
        & audit["chart_block_count"].eq(0),
        "blank_reason",
    ] = "image_only"
    audit.loc[
        empty & audit["report_root_resolution"].eq("missing_structure"),
        "blank_reason",
    ] = "root_structure_broken"
    audit.loc[
        empty
        & audit["report_root_resolution"].eq("missing_structure_root_id"),
        "blank_reason",
    ] = "missing_structure_root_id"
    return audit.sort_values(
        ["blank_reason", "publish_ts", "source_root_id"],
        kind="stable",
    ).reset_index(drop=True)


def write_corpus(
    output_root: Path | None,
    *,
    user: str,
    module: str,
    name: str,
    article: pd.DataFrame,
    report: pd.DataFrame,
    chart: pd.DataFrame,
    image: pd.DataFrame,
    static_asset_inventory: pd.DataFrame,
    documents: pd.DataFrame,
    blocks: pd.DataFrame,
    edges: pd.DataFrame,
    audit: pd.DataFrame,
) -> Path:
    writer = CacheWriter(user, module, name, root=output_root)
    article_path = writer.write_indicator("article", article)
    report_path = writer.write_indicator("report", report)
    for path, frame in ((article_path, article), (report_path, report)):
        temporary = path.with_suffix(".parquet.tmp")
        pq.write_table(
            pa.Table.from_pandas(frame, preserve_index=False),
            temporary,
            compression="zstd",
            row_group_size=128,
        )
        temporary.replace(path)
    replay_frames = []
    for dataset_type, frame in (("article", article), ("report", report)):
        replay = frame[
            [
                "document_id",
                "source_root_id",
                "structure_root_id",
                "report_root_resolution",
                "title",
                "source_title",
                "title_source",
                "subtitle",
                "uploader",
                "publish_ts",
                "update_ts",
                "topic_ids_json",
                "topic_titles_json",
                "topic_relations_json",
                "block_count",
                "text_block_count",
                "chart_block_count",
                "image_block_count",
                "unresolved_ref_count",
                "source_graph_status",
                "replay_issue_types_json",
                "content_hash",
                "content_storage_versions_json",
                "root_content_char_count",
                "recovered_content_char_count",
                "content_recovery_status",
                "content_recovery_methods_json",
                "support_record_ids_json",
            ]
        ].copy()
        replay.insert(1, "dataset_type", dataset_type)
        content = frame["content_text"].fillna("").astype(str)
        replay["content_char_count"] = content.str.len()
        replay["content_preview"] = content.str.replace(r"\s+", " ", regex=True).str.strip().str[:240]
        replay_frames.append(replay)
    replay_index = pd.concat(replay_frames, ignore_index=True)
    ppt_replay_audit = _build_ppt_replay_audit(report)
    writer.write_indicator("report_replay_index", replay_index)
    writer.write_indicator("ppt_replay_audit", ppt_replay_audit)
    writer.write_indicator("chart", chart)
    writer.write_indicator("image", image)
    writer.write_indicator("static_asset_inventory", static_asset_inventory)
    writer.write_indicator("documents", documents)
    writer.write_indicator("blocks", blocks)
    writer.write_indicator("edges", edges)
    writer.write_indicator("audit", audit)
    code_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    meta_path = writer.finalize(
        version="report_corpus.v13",
        code_hash=code_hash,
        extra={
            "source": "MAC Oracle via .data/raw/mac",
            "article": len(article),
            "report": len(report),
            "report_replay_index": len(replay_index),
            "ppt_replay_audit": len(ppt_replay_audit),
            "ppt_blank_reason": (
                ppt_replay_audit.loc[
                    ppt_replay_audit["blank_reason"].ne("has_text"),
                    "blank_reason",
                ]
                .value_counts()
                .sort_index()
                .to_dict()
            ),
            "chart": len(chart),
            "image": len(image),
            "static_asset_inventory": len(static_asset_inventory),
            "static_asset_inventory_status": (
                static_asset_inventory["inventory_status"]
                .value_counts()
                .sort_index()
                .to_dict()
                if not static_asset_inventory.empty
                else {}
            ),
            "image_static_status": (
                image["dataset_payload_status"]
                .value_counts()
                .sort_index()
                .to_dict()
                if not image.empty
                else {}
            ),
            "documents": len(documents),
            "blocks": len(blocks),
            "edges": len(edges),
            "warning_error": int(audit["severity"].isin(["warning", "error"]).sum()),
            "excluded_documents": int(audit["event_type"].isin(EXCLUSION_EVENT_TYPES).sum()),
            "exclusion_event_counts": (
                audit.loc[
                    audit["event_type"].isin(EXCLUSION_EVENT_TYPES),
                    "event_type",
                ]
                .value_counts()
                .sort_index()
                .to_dict()
            ),
            "content_recovery_status": (documents["content_recovery_status"].value_counts().sort_index().to_dict()),
            "source_graph_status": (
                documents["source_graph_status"]
                .value_counts()
                .sort_index()
                .to_dict()
            ),
            "article_storage_versions": (
                article["content_storage_versions_json"].value_counts().sort_index().to_dict()
            ),
            "title_source": (documents["title_source"].value_counts().sort_index().to_dict()),
            "body_html_source": (documents["body_html_source"].value_counts().sort_index().to_dict()),
            "topic_linked_documents": int(documents["topic_ids_json"].ne("[]").sum()),
        },
    )
    nav = f"> 导航: [[raw/mac/README|← MAC raw]] · [[cache/{writer.root.name}/CORPUS_AUDIT|语料审计]]\n\n"
    meta_path.write_text(nav + meta_path.read_text(encoding="utf-8"), encoding="utf-8")
    (writer.root / "CORPUS_AUDIT.md").write_text(
        _render_audit_md(
            writer.root,
            article,
            report,
            chart,
            image,
            documents,
            blocks,
            edges,
            audit,
            ppt_replay_audit,
        ),
        encoding="utf-8",
    )
    return writer.root


def _print_summary(
    article: pd.DataFrame,
    report: pd.DataFrame,
    chart: pd.DataFrame,
    image: pd.DataFrame,
    static_asset_inventory: pd.DataFrame,
    documents: pd.DataFrame,
    blocks: pd.DataFrame,
    edges: pd.DataFrame,
    audit: pd.DataFrame,
) -> None:
    print("MAC article/report/chart/image corpus")
    print(f"  article:   {len(article):,}")
    print(f"  report:    {len(report):,}")
    print(f"  chart:     {len(chart):,}")
    print(f"  image:     {len(image):,}")
    print(f"  assets:    {len(static_asset_inventory):,}")
    print(f"  documents: {len(documents):,}")
    print(f"  word:      {(documents['document_type'] == 'word').sum():,}")
    print(f"  ppt:       {(documents['document_type'] == 'ppt').sum():,}")
    print(f"  blocks:    {len(blocks):,}")
    print(f"  edges:     {len(edges):,}")
    print(f"  warnings:  {(audit['severity'] == 'warning').sum():,}")
    print(f"  errors:    {(audit['severity'] == 'error').sum():,}")


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="构建 MAC article/report/chart/image 原始集合"
    )
    parser.add_argument(
        "--input-root",
        type=Path,
        default=MAC_CACHE,
        help="mkt_import.py 安装后的独立 MAC raw 根目录",
    )
    parser.add_argument("--output-root", type=Path, default=None)
    parser.add_argument(
        "--static-root",
        type=Path,
        default=DEFAULT_STATIC_ROOT,
        help="mkt_import.py 安装的 MinIO 静态资产根目录",
    )
    parser.add_argument("--user", default="panyue")
    parser.add_argument("--module", default="corpus")
    parser.add_argument("--name", default="agent_market_research_training_mac")
    parser.add_argument(
        "--article-enrichment-root",
        type=Path,
        default=None,
        help="经逐页人工复核的图片型 Article body_html enrichment 目录",
    )
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    tables = load_tables(args.input_root.resolve())
    enrichments = load_article_body_html_enrichments(
        args.article_enrichment_root.resolve() if args.article_enrichment_root else None
    )
    builder = MacReportCorpusBuilder(
        tables,
        article_body_html_enrichments=enrichments,
        static_root=args.static_root.resolve(),
    )
    documents, blocks, edges, audit = builder.build()
    article, report, chart = builder.build_primary_datasets(documents, blocks)
    image = builder.build_image_dataset(blocks)
    static_asset_inventory = build_static_asset_inventory(
        article,
        chart,
        image,
        report=report,
        referenced_only=True,
    )
    _print_summary(
        article,
        report,
        chart,
        image,
        static_asset_inventory,
        documents,
        blocks,
        edges,
        audit,
    )
    if args.validate_only:
        return 0
    root = write_corpus(
        args.output_root.resolve() if args.output_root else None,
        user=args.user,
        module=args.module,
        name=args.name,
        article=article,
        report=report,
        chart=chart,
        image=image,
        static_asset_inventory=static_asset_inventory,
        documents=documents,
        blocks=blocks,
        edges=edges,
        audit=audit,
    )
    print(f"  output:    {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

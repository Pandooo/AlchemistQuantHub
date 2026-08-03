"""MAC article/report cache 的只读 Web 回放访问层。"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, unquote, urlsplit

import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds

from quant_core.runtime.paths import data_root

MAC_CORPUS_DIR = data_root() / "cache" / "panyue_corpus_agent_market_research_training_mac"
MAC_STATIC_ROOT = data_root() / "static"
MAC_STATIC_INDEX = MAC_STATIC_ROOT / "mac_static_asset_index.parquet"
INDEX_COLUMNS = [
    "document_id",
    "dataset_type",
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
    "content_char_count",
    "content_preview",
]
DETAIL_COLUMNS = [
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
    "topic_id",
    "topic_ids_json",
    "topic_titles_json",
    "topic_relations_json",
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
    "content_hash",
]

_BLOCK_TAGS = {
    "address",
    "article",
    "aside",
    "blockquote",
    "div",
    "figcaption",
    "figure",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "li",
    "main",
    "nav",
    "ol",
    "p",
    "section",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "tr",
    "ul",
}
_IGNORED_TAGS = {"noscript", "script", "style", "template"}
_ALLOWED_IMAGE_SCHEMES = {"http", "https"}
_MAX_IMAGE_URL_LENGTH = 4096
_MAX_IMAGE_LABEL_LENGTH = 500


class _BodyHTMLTextParser(HTMLParser):
    """把 canonical body_html 安全投影为纯文本，不执行其中的脚本。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        normalized = tag.casefold()
        if normalized in _IGNORED_TAGS:
            self.ignored_depth += 1
            return
        if self.ignored_depth == 0 and (normalized in _BLOCK_TAGS or normalized == "br"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        normalized = tag.casefold()
        if normalized in _IGNORED_TAGS:
            self.ignored_depth = max(0, self.ignored_depth - 1)
            return
        if self.ignored_depth == 0 and normalized in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.ignored_depth == 0:
            self.parts.append(data)

    def text(self) -> str:
        lines = [" ".join(line.split()) for line in "".join(self.parts).splitlines()]
        return "\n".join(line for line in lines if line)


def _safe_image_url(value: Any) -> str:
    source = str(_clean(value) or "").strip()
    if not source or len(source) > _MAX_IMAGE_URL_LENGTH or any(ord(char) < 32 for char in source):
        return ""
    try:
        parsed = urlsplit(source)
        hostname = parsed.hostname
    except ValueError:
        return ""
    if (
        parsed.scheme.casefold() not in _ALLOWED_IMAGE_SCHEMES
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        return ""
    return source


def _raw_image_reference(value: Any) -> str:
    source = str(_clean(value) or "").strip()
    if (
        not source
        or len(source) > _MAX_IMAGE_URL_LENGTH
        or any(ord(char) < 32 for char in source)
    ):
        return ""
    return source


class _BodyHTMLImageParser(HTMLParser):
    """只提取可安全交给浏览器图片组件的 img 元数据。"""

    def __init__(self, source_html: str) -> None:
        super().__init__(convert_charrefs=True)
        self.source_html = source_html
        self.images: list[dict[str, str]] = []
        self.ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        normalized = tag.casefold()
        if normalized in _IGNORED_TAGS:
            self.ignored_depth += 1
            return
        if self.ignored_depth or normalized != "img":
            return
        attributes = {key.casefold(): value for key, value in attrs if value is not None}
        src = _raw_image_reference(attributes.get("src"))
        if not src:
            return
        self.images.append(
            {
                "src": src,
                "alt": str(attributes.get("alt") or "")[:_MAX_IMAGE_LABEL_LENGTH],
                "title": str(attributes.get("title") or "")[:_MAX_IMAGE_LABEL_LENGTH],
                "source_html": self.source_html,
            }
        )

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() in _IGNORED_TAGS:
            self.ignored_depth = max(0, self.ignored_depth - 1)


def _extract_html_images(
    sources: list[tuple[str, Any]],
) -> list[dict[str, str]]:
    images: list[dict[str, str]] = []
    seen: set[str] = set()
    for source_html, value in sources:
        html = str(_clean(value) or "")
        if not html.strip():
            continue
        parser = _BodyHTMLImageParser(source_html)
        try:
            parser.feed(html)
            parser.close()
        except Exception:
            continue
        for image in parser.images:
            if image["src"] in seen:
                continue
            seen.add(image["src"])
            images.append(image)
    return images


def _image_static_url(record: dict[str, Any]) -> str:
    relative = str(
        _clean(record.get("local_relative_path")) or ""
    ).strip()
    if not relative or "\\" in relative or "\x00" in relative:
        return ""
    parts = [part for part in relative.split("/") if part]
    if (
        not parts
        or parts[0] not in {"software", "http", "inline"}
        or any(part in {".", ".."} for part in parts)
    ):
        return ""
    return "/api/data/mac-static/" + quote("/".join(parts), safe="/")


def _has_string_field(dataset: ds.Dataset, column: str) -> bool:
    """字段存在且可安全与字符串值做 Arrow 下推比较。"""
    if column not in dataset.schema.names:
        return False
    data_type = dataset.schema.field(column).type
    if pa.types.is_dictionary(data_type):
        data_type = data_type.value_type
    return pa.types.is_string(data_type) or pa.types.is_large_string(data_type)


@lru_cache(maxsize=4)
def _load_static_aliases_cached(
    path_text: str,
    mtime_ns: int,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    del mtime_ns
    frame = pd.read_parquet(path_text)
    required = {
        "request_id",
        "source_values_json",
        "export_status",
        "local_relative_path",
        "sha256",
        "bytes",
        "content_type",
    }
    if not required <= set(frame.columns):
        return {}, {}
    frame = frame.loc[
        frame["export_status"].isin(["success", "success_svg_variant"])
    ]
    by_source: dict[str, dict[str, Any]] = {}
    by_relative: dict[str, dict[str, Any]] = {}
    for record in frame.to_dict(orient="records"):
        relative = str(record.get("local_relative_path") or "").strip()
        if relative:
            by_relative[relative] = record
        try:
            aliases = json.loads(record.get("source_values_json") or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            aliases = []
        for alias in aliases:
            source = str(alias or "").strip()
            if source:
                by_source[source] = record
    return by_source, by_relative


def _static_aliases(
    index_path: Path | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    index_path = index_path or MAC_STATIC_INDEX
    if not index_path.is_file():
        return {}, {}
    return _load_static_aliases_cached(
        str(index_path),
        index_path.stat().st_mtime_ns,
    )


def _json_string_list(value: Any) -> list[str]:
    try:
        parsed = json.loads(str(_clean(value) or "[]"))
    except (TypeError, ValueError, json.JSONDecodeError):
        return []
    if not isinstance(parsed, list):
        return []
    return [
        str(item).strip()
        for item in parsed
        if str(item or "").strip()
    ]


@lru_cache(maxsize=4)
def _load_document_asset_inventory_cached(
    path_text: str,
    mtime_ns: int,
) -> dict[str, list[dict[str, Any]]]:
    del mtime_ns
    frame = pd.read_parquet(path_text)
    required = {
        "request_id",
        "document_ids_json",
        "reference_kinds_json",
        "source_values_json",
    }
    if not required <= set(frame.columns):
        return {}
    result: dict[str, list[dict[str, Any]]] = {}
    for record in frame.to_dict(orient="records"):
        kinds = _json_string_list(record.get("reference_kinds_json"))
        if not set(kinds) & {
            "report_img",
            "article_img",
            "image_v_path",
            "custom_chart_cover",
        }:
            continue
        normalized = {
            "request_id": str(record.get("request_id") or "").strip(),
            "reference_kinds": kinds,
            "source_values": _json_string_list(
                record.get("source_values_json")
            ),
            "fetch_url": str(record.get("fetch_url") or "").strip(),
            "canonical_locator": str(
                record.get("canonical_locator") or ""
            ).strip(),
            "source_scope": str(record.get("source_scope") or "").strip(),
            "custom_chart_ids": _json_string_list(
                record.get("custom_chart_ids_json")
            ),
            "image_ids": _json_string_list(record.get("image_ids_json")),
        }
        for document_id in _json_string_list(record.get("document_ids_json")):
            result.setdefault(document_id, []).append(normalized)
    return result


def _document_asset_inventory(
    root: Path,
    document_id: str,
) -> list[dict[str, Any]]:
    path = root / "static_asset_inventory.parquet"
    if not path.is_file():
        return []
    return _load_document_asset_inventory_cached(
        str(path),
        path.stat().st_mtime_ns,
    ).get(document_id, [])


def _report_image_assets(
    root: Path,
    document_id: str,
    html_images: list[dict[str, str]],
) -> tuple[list[dict[str, str]], int, int]:
    """合并 HTML/Image/CustomChart 引用并只暴露安全可回放资产。"""
    image_path = root / "image.parquet"
    blocks_path = root / "blocks.parquet"
    by_source, _by_relative = _static_aliases()
    inventory = _document_asset_inventory(root, document_id)

    direct_ids: list[str] = []
    custom_chart_order: dict[str, str] = {}
    if blocks_path.exists():
        block_dataset = ds.dataset(blocks_path, format="parquet")
        block_columns = set(block_dataset.schema.names)
        wanted = [
            column
            for column in (
                "block_type",
                "source_row_id",
                "order_path",
            )
            if column in block_columns
        ]
        if (
            block_dataset.count_rows() > 0
            and _has_string_field(block_dataset, "document_id")
            and {"block_type", "source_row_id"} <= set(wanted)
        ):
            direct_rows = block_dataset.to_table(
                columns=wanted,
                filter=ds.field("document_id") == document_id,
            ).to_pylist()
            direct_rows.sort(key=lambda row: str(row.get("order_path") or ""))
            direct_ids = [
                str(row.get("source_row_id") or "").strip()
                for row in direct_rows
                if row.get("block_type") == "image"
                and str(row.get("source_row_id") or "").strip()
            ]
            custom_chart_order = {
                str(row.get("source_row_id") or "").strip(): str(
                    row.get("order_path") or ""
                )
                for row in direct_rows
                if row.get("block_type") == "chart_custom"
                and str(row.get("source_row_id") or "").strip()
            }

    by_id: dict[str, dict[str, Any]] = {}
    if image_path.is_file() and direct_ids:
        image_dataset = ds.dataset(image_path, format="parquet")
        available = set(image_dataset.schema.names)
        if (
            image_dataset.count_rows() > 0
            and _has_string_field(image_dataset, "dataset_image_id")
        ):
            wanted_columns = [
                column
                for column in ("dataset_image_id", "v_title", "v_path")
                if column in available
            ]
            rows = image_dataset.to_table(
                columns=wanted_columns,
                filter=ds.field("dataset_image_id").isin(direct_ids),
            ).to_pylist()
            by_id = {
                str(row.get("dataset_image_id") or "").strip(): row
                for row in rows
            }

    result: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    seen_sources: set[str] = set()
    seen_output_sources: set[str] = set()
    unavailable_request_ids: set[str] = set()
    inventory_scope_by_source = {
        source: str(record.get("source_scope") or "")
        for record in inventory
        for source in record.get("source_values", [])
    }
    for image in html_images:
        source = image["src"]
        asset = by_source.get(source)
        if asset is None:
            fallback = _safe_image_url(source)
            if (
                fallback
                and inventory_scope_by_source.get(source) != "internal"
            ):
                result.append({**image, "transport_status": "remote"})
                seen_output_sources.add(fallback)
            seen_sources.add(source)
            continue
        static_url = _image_static_url(asset)
        if not static_url:
            continue
        result.append(
            {
                **image,
                "src": static_url,
                "source_path": source,
                "transport_status": "local_static",
            }
        )
        seen_sources.add(source)
        seen_output_sources.add(static_url)

    for image_id in direct_ids:
        if image_id in seen_ids:
            continue
        record = by_id.get(image_id)
        if record is None:
            continue
        source = str(record.get("v_path") or "").strip()
        if source in seen_sources:
            seen_ids.add(image_id)
            continue
        asset = by_source.get(source)
        static_url = _image_static_url(asset or {})
        fallback = (
            ""
            if inventory_scope_by_source.get(source) == "internal"
            else _safe_image_url(source)
        )
        if not static_url and not fallback:
            continue
        result.append(
            {
                "src": static_url or fallback,
                "alt": str(record.get("v_title") or "")[
                    :_MAX_IMAGE_LABEL_LENGTH
                ],
                "title": str(record.get("v_title") or "")[
                    :_MAX_IMAGE_LABEL_LENGTH
                ],
                "source_html": "image_component",
                "source_image_id": image_id,
                "source_path": source,
                "transport_status": (
                    "local_static" if static_url else "remote"
                ),
            }
        )
        seen_ids.add(image_id)
        seen_sources.add(source)
        seen_output_sources.add(static_url or fallback)

    def inventory_order(record: dict[str, Any]) -> tuple[str, str]:
        paths = [
            custom_chart_order[chart_id]
            for chart_id in record.get("custom_chart_ids", [])
            if chart_id in custom_chart_order
        ]
        return (
            min(paths) if paths else "999999",
            str(record.get("request_id") or ""),
        )

    for record in sorted(inventory, key=inventory_order):
        candidates = [
            *record.get("source_values", []),
            str(record.get("fetch_url") or ""),
        ]
        candidates = [candidate for candidate in candidates if candidate]
        if any(candidate in seen_sources for candidate in candidates):
            continue
        asset = next(
            (
                by_source[candidate]
                for candidate in candidates
                if candidate in by_source
            ),
            None,
        )
        static_url = _image_static_url(asset or {})
        remote_url = ""
        if not static_url and record.get("source_scope") == "external":
            remote_url = next(
                (
                    safe
                    for candidate in candidates
                    if (safe := _safe_image_url(candidate))
                ),
                "",
            )
        source = next(
            (
                candidate
                for candidate in candidates
                if candidate in by_source
            ),
            candidates[0] if candidates else "",
        )
        if not static_url and not remote_url:
            request_id = str(record.get("request_id") or source)
            if request_id:
                unavailable_request_ids.add(request_id)
            continue
        output_source = static_url or remote_url
        if output_source in seen_output_sources:
            seen_sources.update(candidates)
            continue
        kinds = record.get("reference_kinds", [])
        source_html = (
            "custom_chart_cover"
            if "custom_chart_cover" in kinds
            else "image_component"
            if "image_v_path" in kinds
            else "report_img"
        )
        custom_chart_ids = record.get("custom_chart_ids", [])
        image_ids = record.get("image_ids", [])
        result.append(
            {
                "src": output_source,
                "alt": (
                    f"CustomChart {custom_chart_ids[0]} 封面"
                    if custom_chart_ids
                    else "报告相关图片"
                ),
                "title": (
                    f"CustomChart {custom_chart_ids[0]}"
                    if custom_chart_ids
                    else ""
                ),
                "source_html": source_html,
                "source_chart_id": (
                    custom_chart_ids[0] if custom_chart_ids else ""
                ),
                "source_image_id": image_ids[0] if image_ids else "",
                "source_path": source,
                "transport_status": (
                    "local_static" if static_url else "remote"
                ),
            }
        )
        seen_sources.update(candidates)
        seen_output_sources.add(output_source)

    unavailable_count = len(unavailable_request_ids)
    return result, len(result) + unavailable_count, unavailable_count


def resolve_mac_static_asset(
    asset_path: str,
    *,
    static_root: Path | None = None,
    index_path: Path | None = None,
) -> tuple[Path, str, str]:
    """仅解析静态索引白名单内且 hash/size 仍一致的内容对象。"""
    relative = unquote(str(asset_path or "")).strip()
    if not relative or "\\" in relative or "\x00" in relative:
        raise KeyError(asset_path)
    parts = [part for part in relative.split("/") if part]
    if (
        not parts
        or parts[0] not in {"software", "http", "inline"}
        or any(part in {".", ".."} for part in parts)
    ):
        raise KeyError(asset_path)
    static_root = static_root or MAC_STATIC_ROOT
    index_path = index_path or MAC_STATIC_INDEX
    _by_source, by_relative = _static_aliases(index_path)
    record = by_relative.get("/".join(parts))
    if record is None:
        raise KeyError(asset_path)
    root = static_root.resolve()
    unresolved_candidate = static_root.joinpath(*parts)
    cursor = static_root
    for part in parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise KeyError(asset_path)
    candidate = unresolved_candidate.resolve()
    if root not in candidate.parents or not candidate.is_file():
        raise KeyError(asset_path)
    expected_bytes = int(record.get("bytes") or 0)
    if candidate.stat().st_size != expected_bytes:
        raise KeyError(asset_path)
    digest_builder = hashlib.sha256()
    with candidate.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest_builder.update(chunk)
    digest = digest_builder.hexdigest()
    if digest != str(record.get("sha256") or ""):
        raise KeyError(asset_path)
    content_type = str(record.get("content_type") or "")
    if not content_type.startswith("image/"):
        raise KeyError(asset_path)
    return candidate, content_type, digest


def _clean(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        try:
            return value.item()
        except (TypeError, ValueError):
            pass
    return value


def _display_time(value: Any) -> str:
    cleaned = _clean(value)
    if cleaned is None:
        return ""
    text = str(cleaned).strip()
    compact = "".join(char for char in text if char.isdigit())
    if len(compact) >= 14:
        return f"{compact[:4]}-{compact[4:6]}-{compact[6:8]} {compact[8:10]}:{compact[10:12]}:{compact[12:14]}"
    if len(compact) >= 8:
        return f"{compact[:4]}-{compact[4:6]}-{compact[6:8]}"
    return text


def _root_id_from_document_id(document_id: Any) -> str:
    text = str(_clean(document_id) or "")
    if text.startswith(("mac:article:", "mac:report:")):
        return text.rsplit(":", 1)[-1]
    return ""


def _body_html_to_text(value: Any) -> str:
    html = str(_clean(value) or "")
    if not html.strip():
        return ""
    parser = _BodyHTMLTextParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        return ""
    return parser.text()


@lru_cache(maxsize=4)
def _load_index_cached(path_text: str, mtime_ns: int) -> pd.DataFrame:
    del mtime_ns
    frame = pd.read_parquet(path_text)
    for column in INDEX_COLUMNS:
        if column not in frame:
            frame[column] = ""
    root_ids = frame["source_root_id"].fillna("").astype(str)
    frame["source_root_id"] = root_ids.where(
        root_ids.str.strip().ne(""),
        frame["document_id"].map(_root_id_from_document_id),
    )
    frame = frame[INDEX_COLUMNS]
    for column in (
        "title",
        "source_title",
        "title_source",
        "subtitle",
        "uploader",
        "content_preview",
        "topic_ids_json",
        "topic_titles_json",
        "topic_relations_json",
        "content_storage_versions_json",
        "content_recovery_status",
        "content_recovery_methods_json",
        "support_record_ids_json",
        "source_root_id",
        "structure_root_id",
        "report_root_resolution",
        "source_graph_status",
        "replay_issue_types_json",
    ):
        frame[column] = frame[column].fillna("").astype(str)
    return frame


def _corpus_root(corpus_dir: Path | None) -> Path:
    return (corpus_dir or MAC_CORPUS_DIR).resolve()


def list_reports(
    *,
    document_type: Literal["all", "article", "report"] = "all",
    uploader: str = "",
    recovery_status: Literal[
        "all",
        "root_only",
        "support_augmented",
        "support_recovered",
        "missing",
    ] = "all",
    report_root_resolution: Literal[
        "all",
        "structure",
        "text_fallback",
        "orphan_children_fallback",
        "missing_structure_root_id",
        "missing_structure",
    ] = "all",
    query: str = "",
    page: int = 1,
    page_size: int = 30,
    corpus_dir: Path | None = None,
) -> dict[str, Any]:
    root = _corpus_root(corpus_dir)
    index_path = root / "report_replay_index.parquet"
    if not index_path.exists():
        raise FileNotFoundError(f"MAC 回放索引不存在: {index_path}")
    frame = _load_index_cached(str(index_path), index_path.stat().st_mtime_ns)
    selected = frame
    if document_type != "all":
        selected = selected.loc[selected["dataset_type"].eq(document_type)]
    normalized_uploader = uploader.strip().casefold()
    if normalized_uploader:
        selected = selected.loc[selected["uploader"].str.casefold().eq(normalized_uploader)]
    if recovery_status != "all":
        selected = selected.loc[selected["content_recovery_status"].eq(recovery_status)]
    if report_root_resolution != "all":
        selected = selected.loc[
            selected["report_root_resolution"].eq(
                report_root_resolution
            )
        ]
    normalized_query = query.strip().casefold()
    if normalized_query:
        mask = pd.Series(False, index=selected.index)
        for column in (
            "document_id",
            "source_root_id",
            "title",
            "subtitle",
            "uploader",
            "content_preview",
            "topic_titles_json",
        ):
            mask |= selected[column].str.casefold().str.contains(normalized_query, regex=False, na=False)
        selected = selected.loc[mask]
    selected = selected.assign(_sort_ts=selected["publish_ts"].map(_display_time)).sort_values(
        ["_sort_ts", "document_id"], ascending=[False, False]
    )
    total = len(selected)
    start = (page - 1) * page_size
    stop = start + page_size
    items = []
    for row in selected.iloc[start:stop].drop(columns=["_sort_ts"]).to_dict(orient="records"):
        cleaned = {key: _clean(value) for key, value in row.items()}
        cleaned["publish_ts"] = _display_time(cleaned.get("publish_ts"))
        cleaned["update_ts"] = _display_time(cleaned.get("update_ts"))
        cleaned["quality_status"] = (
            "visual"
            if (
                int(cleaned.get("content_char_count") or 0) == 0
                and int(cleaned.get("image_block_count") or 0) > 0
            )
            else "empty"
            if int(cleaned.get("content_char_count") or 0) == 0
            else "warning"
            if int(cleaned.get("unresolved_ref_count") or 0) > 0
            else "ok"
        )
        items.append(cleaned)
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def get_report(document_id: str, *, corpus_dir: Path | None = None) -> dict[str, Any]:
    if document_id.startswith("mac:article:"):
        dataset_type = "article"
    elif document_id.startswith("mac:report:"):
        dataset_type = "report"
    else:
        raise KeyError(f"未知 MAC document_id: {document_id}")
    root = _corpus_root(corpus_dir)
    path = root / f"{dataset_type}.parquet"
    if not path.exists():
        raise FileNotFoundError(path)
    dataset = ds.dataset(path, format="parquet")
    available_columns = set(dataset.schema.names)
    table = dataset.to_table(
        columns=[column for column in DETAIL_COLUMNS if column in available_columns],
        filter=ds.field("document_id") == document_id,
    )
    rows = table.to_pylist()
    if not rows:
        raise KeyError(document_id)
    result = {key: _clean(value) for key, value in rows[0].items()}
    for column in DETAIL_COLUMNS:
        result.setdefault(column, "")
    result["dataset_type"] = dataset_type
    if not str(result.get("source_root_id") or "").strip():
        result["source_root_id"] = _root_id_from_document_id(document_id)
    result["publish_ts"] = _display_time(result.get("publish_ts"))
    result["create_ts"] = _display_time(result.get("create_ts"))
    result["update_ts"] = _display_time(result.get("update_ts"))
    content = str(result.get("content_text") or "")
    content_html = result.pop("content_html", "")
    body_html = result.pop("body_html", "")
    content_images = _extract_html_images(
        [
            ("content_html", content_html),
            ("body_html", body_html),
        ]
    )
    (
        content_images,
        content_image_reference_count,
        content_image_unavailable_count,
    ) = _report_image_assets(
        root,
        document_id,
        content_images,
    )
    body_html_available = bool(str(body_html or "").strip())
    body_html_fallback = _body_html_to_text(body_html)
    body_html_fallback_used = bool(
        dataset_type == "article"
        and result.get("content_recovery_status") == "missing"
        and not content.strip()
        and body_html_fallback.strip()
    )
    if body_html_fallback_used:
        content = body_html_fallback
    result["content_text"] = content
    result["content_char_count"] = len(content)
    result["body_html_available"] = body_html_available
    result["body_html_fallback_used"] = body_html_fallback_used
    result["content_images"] = content_images
    result["content_image_count"] = len(content_images)
    result["content_image_reference_count"] = (
        content_image_reference_count
    )
    result["content_image_unavailable_count"] = (
        content_image_unavailable_count
    )
    result["content_display_source"] = (
        "body_html_fallback"
        if body_html_fallback_used
        else "canonical_content_text"
        if content.strip()
        else "canonical_images"
        if content_images
        else "none"
    )
    result["quality_status"] = (
        "visual"
        if not content.strip() and content_images
        else "empty"
        if not content.strip()
        else "warning"
        if (body_html_fallback_used or int(result.get("unresolved_ref_count") or 0) > 0)
        else "ok"
    )
    return result

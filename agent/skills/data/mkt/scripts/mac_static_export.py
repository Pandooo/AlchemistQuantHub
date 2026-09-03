#!/usr/bin/env python3
"""MAC 报告静态图片 inventory 与内网导出器。

本文件有两个入口，并保持远端执行时不依赖 AQH 项目代码：

1. ``inventory``：本地从报告 HTML、CustomChart 和 Image 生成按 canonical
   locator 去重的 parquet 清单；canonical builder 默认仅保留实际回放引用。
2. ``export``：在内网读取清单，下载图片、断点续跑、完整性校验并生成静态资产包。

静态包默认传输图片二进制与索引；MinIO 对象按
``static/<bucket>/<resolved_object_key>`` 保持源目录结构。只有显式传入
``--include-base64`` 时才额外生成经过同 hash 校验的兼容载荷。
"""

from __future__ import annotations

import argparse
import base64
import binascii
import gzip
import hashlib
import json
import mimetypes
import os
import re
import shutil
import sqlite3
import tarfile
import threading
import time
from collections.abc import Iterable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import UTC, datetime
from html.parser import HTMLParser
from ipaddress import ip_address
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit, urlunsplit
from urllib.request import ProxyHandler, Request, build_opener

import pandas as pd

SCHEMA_VERSION = "mac_static_asset_inventory.v2"
EXPORT_SCHEMA_VERSION = "mac_static_asset_export.v1"
SELECTION_SCHEMA_VERSION = "mac_static_asset_selection.v1"
DEFAULT_BUCKET = "software"
DEFAULT_DEV_ENDPOINT = "http://10.71.10.43:9000"
DEFAULT_PROD_ENDPOINT = (
    "http://pmsweb.southernfund.com:8080/pms-web/commonagent/minio"
)
DEFAULT_WORKERS = 8
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_ATTEMPTS = 3
DEFAULT_MAX_IMAGE_MB = 30
DEFAULT_MAX_PACKAGE_MB = 48

_INTERNAL_HOSTS = {
    "pmsweb.southernfund.com",
    "sherlock-macro.apps.paas-ap.southernfund.com",
    "10.71.10.43",
    "172.16.238.20",
    "127.0.0.1",
    "localhost",
}
_INTERNAL_PATH_PREFIXES = (
    "/pms-web/commonagent/minio/software/",
    "/software/",
)
_IMAGE_COLUMNS = [
    "request_id",
    "schema_version",
    "canonical_locator",
    "locator_kind",
    "source_scope",
    "bucket",
    "object_key",
    "fetch_url",
    "source_values_json",
    "reference_kinds_json",
    "document_ids_json",
    "document_fields_json",
    "article_document_ids_json",
    "article_fields_json",
    "custom_chart_ids_json",
    "image_ids_json",
    "reference_count",
    "replay_required",
    "inventory_status",
]


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _json_list(value: Any) -> list[str]:
    if isinstance(value, (list, tuple, set)):
        values = value
    else:
        try:
            parsed = json.loads(_clean(value) or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            return []
        values = parsed if isinstance(parsed, list) else []
    return sorted({_clean(item) for item in values if _clean(item)})


def _clean(value: Any) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _safe_object_key(value: str) -> str:
    decoded = unquote(value or "").replace("\\", "/").lstrip("/")
    parts = [part for part in decoded.split("/") if part not in {"", "."}]
    if not parts or any(part == ".." or "\x00" in part for part in parts):
        return ""
    return "/".join(parts)


def _host_is_internal(hostname: str) -> bool:
    host = hostname.casefold().strip(".")
    if host in _INTERNAL_HOSTS or host.endswith(".southernfund.com"):
        return True
    try:
        address = ip_address(host)
    except ValueError:
        return False
    return address.is_private or address.is_loopback


def _object_key_from_url(source: str, *, bucket: str) -> str:
    parsed = urlsplit(source)
    path = unquote(parsed.path or "").replace("\\", "/")
    lowered = path.casefold()
    for prefix in _INTERNAL_PATH_PREFIXES:
        position = lowered.find(prefix.casefold())
        if position >= 0:
            candidate = path[position + len(prefix) :]
            return _safe_object_key(candidate)
    bucket_marker = f"/{bucket.strip('/')}/"
    position = lowered.find(bucket_marker.casefold())
    if position >= 0:
        return _safe_object_key(path[position + len(bucket_marker) :])
    return ""


def classify_static_reference(
    value: Any,
    *,
    bucket: str = DEFAULT_BUCKET,
) -> dict[str, str]:
    """把 HTML/V_PATH 引用分类为 MinIO、HTTP、data URI 或不可恢复引用。"""
    source = _clean(value)
    if not source:
        return {
            "locator_kind": "unsupported",
            "canonical_locator": "",
            "source_scope": "unknown",
            "bucket": "",
            "object_key": "",
            "fetch_url": "",
            "inventory_status": "empty_src",
        }
    lowered = source.casefold()
    if lowered.startswith("data:image/"):
        locator = f"data-sha256:{hashlib.sha256(source.encode('utf-8')).hexdigest()}"
        return {
            "locator_kind": "data_uri",
            "canonical_locator": locator,
            "source_scope": "inline",
            "bucket": "",
            "object_key": "",
            "fetch_url": source,
            "inventory_status": "planned",
        }
    if lowered.startswith(("blob:", "file:")) or re.match(
        r"^[a-zA-Z]:[\\/]", source
    ):
        return {
            "locator_kind": "unsupported",
            "canonical_locator": f"unsupported:{source}",
            "source_scope": "local_runtime",
            "bucket": "",
            "object_key": "",
            "fetch_url": "",
            "inventory_status": "unsupported_runtime_reference",
        }

    try:
        parsed = urlsplit(source)
    except ValueError:
        parsed = None
    if parsed and parsed.scheme.casefold() in {"http", "https"} and parsed.hostname:
        try:
            address = ip_address(parsed.hostname)
        except ValueError:
            address = None
        if address is not None and address.is_loopback:
            return {
                "locator_kind": "unsupported",
                "canonical_locator": f"unsupported:{source}",
                "source_scope": "local_runtime",
                "bucket": "",
                "object_key": "",
                "fetch_url": "",
                "inventory_status": "unsupported_loopback_url",
            }
        object_key = _object_key_from_url(source, bucket=bucket)
        if object_key and _host_is_internal(parsed.hostname):
            locator = f"minio://{bucket}/{object_key}"
            return {
                "locator_kind": "minio_object",
                "canonical_locator": locator,
                "source_scope": "internal",
                "bucket": bucket,
                "object_key": object_key,
                "fetch_url": source,
                "inventory_status": "planned",
            }
        canonical_url = urlunsplit(
            (
                parsed.scheme.casefold(),
                parsed.netloc.casefold(),
                parsed.path,
                parsed.query,
                "",
            )
        )
        scope = "internal" if _host_is_internal(parsed.hostname) else "external"
        return {
            "locator_kind": "http_url",
            "canonical_locator": f"url:{canonical_url}",
            "source_scope": scope,
            "bucket": "",
            "object_key": "",
            "fetch_url": source,
            "inventory_status": "planned",
        }
    if parsed and parsed.scheme:
        return {
            "locator_kind": "unsupported",
            "canonical_locator": f"unsupported:{source}",
            "source_scope": "unknown",
            "bucket": "",
            "object_key": "",
            "fetch_url": "",
            "inventory_status": f"unsupported_scheme:{parsed.scheme}",
        }

    relative = source.replace("\\", "/")
    object_key = _safe_object_key(relative)
    if object_key and object_key.casefold().startswith(("static/", "img/")):
        return {
            "locator_kind": "minio_object",
            "canonical_locator": f"minio://{bucket}/{object_key}",
            "source_scope": "internal",
            "bucket": bucket,
            "object_key": object_key,
            "fetch_url": source,
            "inventory_status": "planned",
        }
    return {
        "locator_kind": "unsupported",
        "canonical_locator": f"unsupported:{source}",
        "source_scope": "unknown",
        "bucket": "",
        "object_key": "",
        "fetch_url": "",
        "inventory_status": "relative_unmapped",
    }


class _ImageSourceParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.sources: list[str] = []

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        if tag.casefold() != "img":
            return
        for name, value in attrs:
            if name.casefold() == "src" and value is not None:
                self.sources.append(value.strip())
                return


def extract_html_image_sources(html: Any) -> list[str]:
    parser = _ImageSourceParser()
    try:
        parser.feed(_clean(html))
        parser.close()
    except Exception:
        return []
    return parser.sources


def custom_chart_cover_object_key(custom_chart_id: Any) -> str:
    source_id = _clean(custom_chart_id)
    if not source_id or not source_id.isdigit():
        return ""
    cover_id = source_id.lstrip("0") or "0"
    return (
        "static/image/chart/cover/"
        f"cover_chart_{cover_id}_0.png"
    )


def _empty_asset(locator: dict[str, str]) -> dict[str, Any]:
    canonical = locator["canonical_locator"]
    return {
        **locator,
        "request_id": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "schema_version": SCHEMA_VERSION,
        "source_values": set(),
        "reference_kinds": set(),
        "document_ids": set(),
        "document_fields": set(),
        "article_document_ids": set(),
        "article_fields": set(),
        "custom_chart_ids": set(),
        "image_ids": set(),
        "reference_count": 0,
        "replay_required": False,
    }


def build_static_asset_inventory(
    article: pd.DataFrame,
    chart_custom: pd.DataFrame,
    image: pd.DataFrame | None = None,
    *,
    report: pd.DataFrame | None = None,
    referenced_only: bool = False,
    bucket: str = DEFAULT_BUCKET,
) -> pd.DataFrame:
    """生成 HTML 图片、CustomChart cover 与 Image.V_PATH 的去重清单。

    ``referenced_only=True`` 只接受 canonical chart/image 数据集，并按
    ``dataset_document_ref_count`` 保留实际进入报告回放图的资源。原始表仍由
    ``referenced_only=False`` 兼容，用于显式全量审计。
    """
    assets: dict[str, dict[str, Any]] = {}

    def add(
        source: str,
        *,
        reference_kind: str,
        document_ids: Iterable[str] = (),
        document_field: str = "",
        article_document_id: str = "",
        article_field: str = "",
        custom_chart_id: str = "",
        image_id: str = "",
    ) -> None:
        locator = classify_static_reference(source, bucket=bucket)
        canonical = locator["canonical_locator"]
        if not canonical:
            canonical = (
                "unsupported-sha256:"
                + hashlib.sha256(source.encode("utf-8")).hexdigest()
            )
            locator["canonical_locator"] = canonical
        record = assets.setdefault(canonical, _empty_asset(locator))
        record["source_values"].add(source)
        record["reference_kinds"].add(reference_kind)
        normalized_document_ids = {
            _clean(value) for value in document_ids if _clean(value)
        }
        record["document_ids"].update(normalized_document_ids)
        if document_field:
            record["document_fields"].add(document_field)
        if article_document_id:
            record["article_document_ids"].add(article_document_id)
        if article_field:
            record["article_fields"].add(article_field)
        if custom_chart_id:
            record["custom_chart_ids"].add(custom_chart_id)
        if image_id:
            record["image_ids"].add(image_id)
        if normalized_document_ids or article_document_id:
            record["replay_required"] = True
        record["reference_count"] += 1

    for dataset_type, frame in (
        ("article", article),
        ("report", report if report is not None else pd.DataFrame()),
    ):
        for row in frame.to_dict(orient="records"):
            document_id = _clean(row.get("document_id"))
            for field in ("content_html", "body_html"):
                for source in extract_html_image_sources(row.get(field)):
                    add(
                        source,
                        reference_kind=f"{dataset_type}_img",
                        document_ids=(document_id,),
                        document_field=f"{dataset_type}.{field}",
                        article_document_id=(
                            document_id if dataset_type == "article" else ""
                        ),
                        article_field=(
                            field if dataset_type == "article" else ""
                        ),
                    )

    chart_frame = chart_custom
    if referenced_only:
        required = {
            "dataset_chart_type",
            "dataset_chart_id",
            "dataset_document_ids_json",
            "dataset_document_ref_count",
        }
        missing = sorted(required - set(chart_frame.columns))
        if missing:
            raise ValueError(
                "referenced_only CustomChart 缺 canonical 字段: "
                + ", ".join(missing)
            )
        chart_frame = chart_frame.loc[
            chart_frame["dataset_chart_type"].eq("chart_custom")
            & pd.to_numeric(
                chart_frame["dataset_document_ref_count"], errors="coerce"
            )
            .fillna(0)
            .gt(0)
        ]
        chart_id_column = "dataset_chart_id"
    else:
        chart_id_column = "v_id"

    if chart_id_column in chart_frame:
        for row in chart_frame.to_dict(orient="records"):
            source_id = _clean(row.get(chart_id_column))
            object_key = custom_chart_cover_object_key(source_id)
            if not object_key:
                continue
            document_ids = (
                _json_list(row.get("dataset_document_ids_json"))
                if referenced_only
                else []
            )
            add(
                object_key,
                reference_kind="custom_chart_cover",
                document_ids=document_ids,
                custom_chart_id=source_id,
            )

    if image is not None and {"v_id", "v_path"} <= set(image.columns):
        image_frame = image
        if referenced_only:
            required = {
                "dataset_document_ids_json",
                "dataset_document_ref_count",
            }
            missing = sorted(required - set(image_frame.columns))
            if missing:
                raise ValueError(
                    "referenced_only Image 缺 canonical 字段: "
                    + ", ".join(missing)
                )
            image_frame = image_frame.loc[
                pd.to_numeric(
                    image_frame["dataset_document_ref_count"],
                    errors="coerce",
                )
                .fillna(0)
                .gt(0)
            ]
        for row in image_frame.to_dict(orient="records"):
            source = _clean(row.get("v_path"))
            if source:
                add(
                    source,
                    reference_kind="image_v_path",
                    document_ids=(
                        _json_list(row.get("dataset_document_ids_json"))
                        if referenced_only
                        else []
                    ),
                    image_id=_clean(row.get("v_id")),
                )

    rows: list[dict[str, Any]] = []
    for record in assets.values():
        rows.append(
            {
                key: record[key]
                for key in (
                    "request_id",
                    "schema_version",
                    "canonical_locator",
                    "locator_kind",
                    "source_scope",
                    "bucket",
                    "object_key",
                    "fetch_url",
                )
            }
            | {
                "source_values_json": _json(sorted(record["source_values"])),
                "reference_kinds_json": _json(
                    sorted(record["reference_kinds"])
                ),
                "document_ids_json": _json(
                    sorted(record["document_ids"])
                ),
                "document_fields_json": _json(
                    sorted(record["document_fields"])
                ),
                "article_document_ids_json": _json(
                    sorted(record["article_document_ids"])
                ),
                "article_fields_json": _json(
                    sorted(record["article_fields"])
                ),
                "custom_chart_ids_json": _json(
                    sorted(record["custom_chart_ids"])
                ),
                "image_ids_json": _json(sorted(record["image_ids"])),
                "reference_count": int(record["reference_count"]),
                "replay_required": bool(record["replay_required"]),
                "inventory_status": record["inventory_status"],
            }
        )
    frame = pd.DataFrame(rows, columns=_IMAGE_COLUMNS)
    if frame.empty:
        return frame
    return frame.sort_values(
        ["locator_kind", "canonical_locator"], kind="stable"
    ).reset_index(drop=True)


def _iter_parquet_files(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    return sorted(root.rglob("*.parquet"))


def _read_parquet_collection(
    path: Path,
    *,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    files = _iter_parquet_files(path)
    if not files:
        return pd.DataFrame(columns=columns or [])
    frames: list[pd.DataFrame] = []
    for file_path in files:
        available = set(pd.read_parquet(file_path).columns)
        wanted = [column for column in (columns or available) if column in available]
        frames.append(pd.read_parquet(file_path, columns=wanted))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def write_inventory(
    *,
    article_path: Path,
    chart_custom_path: Path,
    image_path: Path | None,
    output_path: Path,
    summary_path: Path,
    bucket: str,
) -> pd.DataFrame:
    article = pd.read_parquet(
        article_path,
        columns=["document_id", "content_html", "body_html"],
    )
    chart_custom = _read_parquet_collection(
        chart_custom_path, columns=["v_id"]
    )
    image = (
        _read_parquet_collection(image_path, columns=["v_id", "v_path"])
        if image_path and image_path.exists()
        else pd.DataFrame(columns=["v_id", "v_path"])
    )
    inventory = build_static_asset_inventory(
        article, chart_custom, image, bucket=bucket
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    inventory.to_parquet(temporary, compression="zstd", index=False)
    temporary.replace(output_path)
    counts = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        "article_rows": len(article),
        "custom_chart_rows": len(chart_custom),
        "image_rows": len(image),
        "inventory_rows": len(inventory),
        "locator_kind": inventory["locator_kind"].value_counts().to_dict(),
        "source_scope": inventory["source_scope"].value_counts().to_dict(),
        "inventory_status": inventory[
            "inventory_status"
        ].value_counts().to_dict(),
        "inventory_sha256": _file_digest(output_path, "sha256"),
    }
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_bytes(
        json.dumps(counts, ensure_ascii=False, indent=2).encode("utf-8")
    )
    return inventory


def _file_digest(path: Path, algorithm: str) -> str:
    digest = hashlib.new(algorithm)
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _sniff_content_type(
    payload: bytes, *, header_content_type: str, name: str
) -> str:
    if payload.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if payload.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if payload.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if payload.startswith(b"RIFF") and payload[8:12] == b"WEBP":
        return "image/webp"
    if payload.startswith(b"BM"):
        return "image/bmp"
    if payload.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    prefix = payload[:4096].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if b"<svg" in prefix:
        return "image/svg+xml"
    header = header_content_type.split(";", 1)[0].strip().casefold()
    if header.startswith("image/"):
        return header
    guessed = mimetypes.guess_type(name)[0] or ""
    return guessed if guessed.startswith("image/") else ""


def _download_url(
    url: str,
    *,
    timeout_seconds: float,
    max_bytes: int,
    use_proxy: bool,
) -> tuple[bytes, str, str]:
    opener = build_opener() if use_proxy else build_opener(ProxyHandler({}))
    request_url = _request_url(url)
    request = Request(
        request_url,
        headers={
            "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
            "User-Agent": "AQH-MAC-Static-Exporter/1.0",
        },
        method="GET",
    )
    with opener.open(request, timeout=timeout_seconds) as response:
        length = response.headers.get("Content-Length")
        if length and int(length) > max_bytes:
            raise ValueError("image_too_large")
        payload = response.read(max_bytes + 1)
        if len(payload) > max_bytes:
            raise ValueError("image_too_large")
        if not payload:
            raise ValueError("empty_response")
        resolved_url = str(response.geturl() or url)
        content_type = _sniff_content_type(
            payload,
            header_content_type=str(
                response.headers.get("Content-Type") or ""
            ),
            name=resolved_url,
        )
        if not content_type:
            raise ValueError("payload_is_not_image")
    return payload, content_type, resolved_url


def _request_url(url: str) -> str:
    """把含中文/空格的 HTTP IRI 转成 urllib 可发送的 ASCII URI。"""
    parsed = urlsplit(url)
    if parsed.scheme.casefold() not in {"http", "https"}:
        return url
    path = quote(
        parsed.path,
        safe="/%:@!$&'()*+,;=-._~",
    )
    query = quote(
        parsed.query,
        safe="=&?/:;+,%@!$'()*-._~[]",
    )
    return urlunsplit(
        (
            parsed.scheme,
            parsed.netloc,
            path,
            query,
            "",
        )
    )


def _minio_url(endpoint: str, bucket: str, object_key: str) -> str:
    return (
        endpoint.rstrip("/")
        + "/"
        + quote(bucket.strip("/"), safe="")
        + "/"
        + quote(object_key, safe="/")
    )


def _candidate_minio_keys(object_key: str) -> list[str]:
    if object_key.casefold().endswith(".png"):
        return [object_key[:-4] + ".svg", object_key]
    return [object_key]


def _open_state(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS requests (
          request_id TEXT PRIMARY KEY,
          record_json TEXT NOT NULL,
          status TEXT NOT NULL,
          attempts INTEGER NOT NULL DEFAULT 0,
          result_json TEXT NOT NULL DEFAULT '{}',
          updated_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        "UPDATE requests SET status='pending' WHERE status='running'"
    )
    connection.commit()
    return connection


def _initialize_state(
    connection: sqlite3.Connection, inventory: pd.DataFrame
) -> None:
    now = datetime.now(UTC).isoformat()
    rows = [
        (
            _clean(row["request_id"]),
            json.dumps(row, ensure_ascii=False, default=str),
            (
                "pending"
                if row.get("inventory_status") == "planned"
                else "unsupported"
            ),
            now,
        )
        for row in inventory.to_dict(orient="records")
    ]
    connection.executemany(
        """
        INSERT INTO requests
          (request_id, record_json, status, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(request_id) DO UPDATE SET
          record_json=excluded.record_json
        """,
        rows,
    )
    connection.commit()


def _read_excluded_request_ids(path: Path) -> tuple[set[str], int]:
    """读取旧清单中的 request_id；兼容不同 inventory schema 版本。"""
    try:
        frame = pd.read_parquet(path, columns=["request_id"])
    except Exception as exc:
        raise ValueError(
            f"排除清单必须是含 request_id 的 parquet: {path}"
        ) from exc
    request_ids = {
        _clean(value) for value in frame["request_id"].tolist() if _clean(value)
    }
    if len(request_ids) != len(frame):
        raise ValueError(f"排除清单含空值或重复 request_id: {path}")
    return request_ids, len(frame)


def select_export_inventory(
    inventory_path: Path,
    *,
    source_scopes: set[str] | None = None,
    exclude_inventory_paths: Iterable[Path] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """验证并筛选导出清单，以 request_id 排除旧任务已覆盖的资源。"""
    inventory = pd.read_parquet(inventory_path)
    missing = sorted(set(_IMAGE_COLUMNS) - set(inventory.columns))
    if missing:
        raise ValueError(f"inventory 缺少字段: {missing}")
    if set(inventory["schema_version"].dropna().astype(str)) != {
        SCHEMA_VERSION
    }:
        raise ValueError("inventory schema_version 不一致")
    request_ids = inventory["request_id"].map(_clean)
    if request_ids.eq("").any() or request_ids.duplicated().any():
        raise ValueError("inventory 含空值或重复 request_id")

    input_rows = len(inventory)
    if source_scopes:
        available_scopes = set(inventory["source_scope"].dropna().astype(str))
        unknown_scopes = sorted(source_scopes - available_scopes)
        if unknown_scopes:
            raise ValueError(
                f"inventory 不含 source_scope: {unknown_scopes}"
            )
        inventory = inventory.loc[
            inventory["source_scope"].isin(source_scopes)
        ].copy()
    scope_rows = len(inventory)

    excluded_ids: set[str] = set()
    exclusion_files: list[dict[str, Any]] = []
    for path in exclude_inventory_paths or ():
        resolved = path.resolve()
        ids, row_count = _read_excluded_request_ids(resolved)
        excluded_ids.update(ids)
        exclusion_files.append(
            {
                "file": resolved.name,
                "rows": row_count,
                "request_ids": len(ids),
                "sha256": _file_digest(resolved, "sha256"),
            }
        )
    overlap_rows = int(
        inventory["request_id"].map(_clean).isin(excluded_ids).sum()
    )
    if excluded_ids:
        inventory = inventory.loc[
            ~inventory["request_id"].map(_clean).isin(excluded_ids)
        ].copy()
    inventory = inventory.reset_index(drop=True)
    audit = {
        "schema_version": SELECTION_SCHEMA_VERSION,
        "inventory_file": inventory_path.resolve().name,
        "inventory_sha256": _file_digest(inventory_path.resolve(), "sha256"),
        "input_rows": input_rows,
        "source_scopes": sorted(source_scopes or []),
        "scope_rows": scope_rows,
        "excluded_request_ids": len(excluded_ids),
        "overlap_rows": overlap_rows,
        "selected_rows": len(inventory),
        "exclude_inventories": exclusion_files,
    }
    return inventory, audit


def _extension_for_content_type(content_type: str) -> str:
    return {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/gif": ".gif",
        "image/webp": ".webp",
        "image/bmp": ".bmp",
        "image/tiff": ".tiff",
        "image/svg+xml": ".svg",
    }.get(content_type, mimetypes.guess_extension(content_type) or ".bin")


def _decode_data_uri(source: str, max_bytes: int) -> tuple[bytes, str]:
    header, separator, encoded = source.partition(",")
    if not separator or not header.casefold().startswith("data:image/"):
        raise ValueError("invalid_data_uri")
    try:
        if ";base64" in header.casefold():
            payload = base64.b64decode(encoded, validate=True)
        else:
            payload = unquote(encoded).encode("latin1")
    except (binascii.Error, UnicodeError, ValueError) as exc:
        raise ValueError("invalid_data_uri_payload") from exc
    if len(payload) > max_bytes:
        raise ValueError("image_too_large")
    content_type = _sniff_content_type(
        payload,
        header_content_type=header[5:].split(";", 1)[0],
        name="inline",
    )
    if not content_type:
        raise ValueError("payload_is_not_image")
    return payload, content_type


def _store_static_object(
    work_dir: Path,
    *,
    record: dict[str, Any],
    resolved_object_key: str,
    payload: bytes,
    content_type: str,
) -> tuple[str, str]:
    sha256 = hashlib.sha256(payload).hexdigest()
    kind = _clean(record.get("locator_kind"))
    request_id = _clean(record.get("request_id"))
    if kind == "minio_object":
        bucket = _safe_object_key(
            _clean(record.get("bucket")) or DEFAULT_BUCKET
        )
        object_key = _safe_object_key(resolved_object_key)
        if not bucket or "/" in bucket or not object_key:
            raise ValueError("unsafe_minio_target")
        relative = Path(bucket) / Path(*object_key.split("/"))
    elif kind == "http_url":
        if not request_id:
            raise ValueError("missing_request_id")
        relative = (
            Path("http")
            / request_id
            / f"asset{_extension_for_content_type(content_type)}"
        )
    elif kind == "data_uri":
        if not request_id:
            raise ValueError("missing_request_id")
        relative = Path("inline") / (
            f"{request_id}{_extension_for_content_type(content_type)}"
        )
    else:
        raise ValueError("unsupported_locator_kind")
    asset_root = work_dir / "assets"
    target = asset_root / relative
    resolved_root = asset_root.resolve()
    if resolved_root not in target.resolve().parents:
        raise ValueError("unsafe_static_target")
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if _file_digest(target, "sha256") != sha256:
            raise ValueError("existing_static_object_hash_mismatch")
    else:
        temporary = target.with_name(
            f".{target.name}.tmp-{os.getpid()}-{time.time_ns()}"
        )
        temporary.write_bytes(payload)
        temporary.replace(target)
    return relative.as_posix(), sha256


def _fetch_one(
    record: dict[str, Any],
    *,
    work_dir: Path,
    endpoint: str,
    include_external: bool,
    timeout_seconds: float,
    max_bytes: int,
    attempts: int,
    use_proxy: bool,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    kind = _clean(record.get("locator_kind"))
    if (
        kind == "http_url"
        and record.get("source_scope") == "external"
        and not include_external
    ):
        return {"status": "skipped_external", "error": ""}
    if kind not in {"minio_object", "http_url", "data_uri"}:
        return {
            "status": "unsupported",
            "error": _clean(record.get("inventory_status")) or kind,
        }

    last_error = ""
    if kind == "minio_object":
        bucket = _clean(record.get("bucket")) or DEFAULT_BUCKET
        candidates = [
            (object_key, _minio_url(endpoint, bucket, object_key))
            for object_key in _candidate_minio_keys(
                _clean(record.get("object_key"))
            )
        ]
    else:
        candidates = [("", _clean(record.get("fetch_url")))]

    for candidate_key, url in candidates:
        for attempt in range(1, attempts + 1):
            if cancel_event is not None and cancel_event.is_set():
                return {"status": "cancelled", "error": "interrupted"}
            try:
                if kind == "data_uri":
                    payload, content_type = _decode_data_uri(url, max_bytes)
                    resolved_url = "data-uri"
                else:
                    payload, content_type, resolved_url = _download_url(
                        url,
                        timeout_seconds=timeout_seconds,
                        max_bytes=max_bytes,
                        use_proxy=use_proxy,
                    )
                relative_path, sha256 = _store_static_object(
                    work_dir,
                    record=record,
                    resolved_object_key=candidate_key,
                    payload=payload,
                    content_type=content_type,
                )
                return {
                    "status": (
                        "success_svg_variant"
                        if candidate_key
                        and candidate_key != _clean(record.get("object_key"))
                        else "success"
                    ),
                    "error": "",
                    "resolved_object_key": candidate_key,
                    "resolved_url": resolved_url,
                    "content_type": content_type,
                    "sha256": sha256,
                    "bytes": len(payload),
                    "local_relative_path": relative_path,
                    "attempt_count": attempt,
                }
            except HTTPError as exc:
                last_error = f"HTTP {exc.code}: {exc.reason}"
                if exc.code == 404:
                    break
                if exc.code not in {408, 425, 429} and exc.code < 500:
                    break
            except URLError as exc:
                last_error = f"network_error:{exc.reason}"
            except Exception as exc:
                last_error = f"{type(exc).__name__}:{exc}"
                if isinstance(exc, ValueError):
                    break
            if attempt < attempts:
                retry_delay = min(8.0, float(2 ** (attempt - 1)))
                if cancel_event is not None:
                    if cancel_event.wait(retry_delay):
                        return {
                            "status": "cancelled",
                            "error": "interrupted",
                        }
                else:
                    time.sleep(retry_delay)
    return {"status": "failed", "error": last_error[:1000]}


def run_export(
    *,
    inventory_path: Path,
    exclude_inventory_paths: Iterable[Path] | None = None,
    work_dir: Path,
    endpoint: str,
    include_external: bool,
    source_scopes: set[str] | None = None,
    workers: int,
    attempts: int,
    timeout_seconds: float,
    max_image_mb: int,
    use_proxy: bool,
    limit: int | None,
) -> pd.DataFrame:
    inventory, selection_audit = select_export_inventory(
        inventory_path,
        source_scopes=source_scopes,
        exclude_inventory_paths=exclude_inventory_paths,
    )
    if inventory.empty:
        raise ValueError("筛选和排除后没有待处理静态资源")
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "selection_audit.json").write_bytes(
        json.dumps(
            selection_audit,
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
    )
    state = _open_state(work_dir / "state.sqlite")
    try:
        _initialize_state(state, inventory)
        state.execute(
            """
            CREATE TEMP TABLE selected_requests (
              request_id TEXT PRIMARY KEY
            )
            """
        )
        state.executemany(
            "INSERT INTO selected_requests (request_id) VALUES (?)",
            [
                (_clean(request_id),)
                for request_id in inventory["request_id"].tolist()
            ],
        )
        pending_rows = state.execute(
            """
            SELECT requests.request_id, requests.record_json
            FROM requests
            INNER JOIN selected_requests
              ON selected_requests.request_id = requests.request_id
            WHERE requests.status IN ('pending', 'failed')
            ORDER BY requests.request_id
            """
        ).fetchall()
        if limit is not None:
            pending_rows = pending_rows[:limit]
        max_bytes = max_image_mb * 1024 * 1024
        total = len(pending_rows)
        print(
            "[下载] "
            f"待处理: {total:,}; workers={workers}; "
            f"attempts={attempts}; timeout={timeout_seconds:g}s",
            flush=True,
        )
        executor = ThreadPoolExecutor(max_workers=workers)
        cancel_event = threading.Event()
        pending_iterator = iter(pending_rows)
        active: dict[Any, str] = {}

        def submit_next() -> bool:
            try:
                request_id, record_json = next(pending_iterator)
            except StopIteration:
                return False
            state.execute(
                """
                UPDATE requests
                SET status='running', updated_at=?
                WHERE request_id=?
                """,
                (datetime.now(UTC).isoformat(), request_id),
            )
            state.commit()
            future = executor.submit(
                _fetch_one,
                json.loads(record_json),
                work_dir=work_dir,
                endpoint=endpoint,
                include_external=include_external,
                timeout_seconds=timeout_seconds,
                max_bytes=max_bytes,
                attempts=attempts,
                use_proxy=use_proxy,
                cancel_event=cancel_event,
            )
            active[future] = request_id
            return True

        try:
            for _ in range(min(workers, total)):
                submit_next()
            completed = 0
            last_heartbeat = time.monotonic()
            while active:
                done, _ = wait(
                    tuple(active),
                    timeout=1.0,
                    return_when=FIRST_COMPLETED,
                )
                if not done:
                    now_monotonic = time.monotonic()
                    if now_monotonic - last_heartbeat >= 10.0:
                        print(
                            "[下载] 心跳 "
                            f"{completed:,}/{total:,}; "
                            f"active={len(active):,}; "
                            f"pending={total - completed - len(active):,}",
                            flush=True,
                        )
                        last_heartbeat = now_monotonic
                    continue

                for future in done:
                    request_id = active.pop(future)
                    try:
                        result = future.result()
                    except Exception as exc:
                        result = {
                            "status": "failed",
                            "error": (
                                f"worker_error:{type(exc).__name__}:{exc}"
                            )[:1000],
                        }
                    status = _clean(result.get("status"))
                    state.execute(
                        """
                        UPDATE requests
                        SET status=?, attempts=attempts+?,
                            result_json=?, updated_at=?
                        WHERE request_id=?
                        """,
                        (
                            status,
                            int(result.get("attempt_count") or 1),
                            json.dumps(result, ensure_ascii=False),
                            datetime.now(UTC).isoformat(),
                            request_id,
                        ),
                    )
                    state.commit()
                    completed += 1
                    if (
                        completed == 1
                        or completed % 25 == 0
                        or completed == total
                    ):
                        print(
                            f"[下载] {completed:,}/{total:,}",
                            flush=True,
                        )
                    submit_next()
                    last_heartbeat = time.monotonic()
        except KeyboardInterrupt:
            cancel_event.set()
            for future in active:
                future.cancel()
            state.execute(
                """
                UPDATE requests
                SET status='pending', updated_at=?
                WHERE status='running'
                  AND request_id IN (
                    SELECT request_id FROM selected_requests
                  )
                """,
                (datetime.now(UTC).isoformat(),),
            )
            state.commit()
            executor.shutdown(wait=False, cancel_futures=True)
            print(
                "\n[中断] 已取消未启动任务，并把 running 重置为 pending；"
                "可使用同一 work-dir 续跑。",
                flush=True,
            )
            raise
        else:
            executor.shutdown(wait=True)
        rows = state.execute(
            """
            SELECT
              requests.request_id,
              requests.record_json,
              requests.status,
              requests.attempts,
              requests.result_json,
              requests.updated_at
            FROM requests
            INNER JOIN selected_requests
              ON selected_requests.request_id = requests.request_id
            ORDER BY requests.request_id
            """
        ).fetchall()
    finally:
        state.close()

    output: list[dict[str, Any]] = []
    for _request_id, record_json, status, count, result_json, updated_at in rows:
        record = json.loads(record_json)
        result = json.loads(result_json or "{}")
        output.append(
            {
                **record,
                "export_status": status,
                "export_attempts": count,
                "export_error": _clean(result.get("error")),
                "resolved_object_key": _clean(
                    result.get("resolved_object_key")
                ),
                "resolved_url": _clean(result.get("resolved_url")),
                "content_type": _clean(result.get("content_type")),
                "sha256": _clean(result.get("sha256")),
                "bytes": int(result.get("bytes") or 0),
                "local_relative_path": _clean(
                    result.get("local_relative_path")
                ),
                "export_updated_at": updated_at,
            }
        )
    frame = pd.DataFrame(output)
    result_path = work_dir / "asset_records.parquet"
    temporary = result_path.with_suffix(".parquet.tmp")
    frame.to_parquet(temporary, compression="zstd", index=False)
    temporary.replace(result_path)
    return frame


def _write_base64_payloads(
    work_dir: Path,
    successful: pd.DataFrame,
) -> Path:
    target = work_dir / "payloads.jsonl.gz"
    seen: set[str] = set()
    with gzip.open(target, "wt", encoding="utf-8") as stream:
        for row in successful.to_dict(orient="records"):
            sha256 = _clean(row.get("sha256"))
            if not sha256 or sha256 in seen:
                continue
            seen.add(sha256)
            path = (
                work_dir
                / "assets"
                / _clean(row.get("local_relative_path"))
            )
            stream.write(
                json.dumps(
                    {
                        "sha256": sha256,
                        "content_type": _clean(row.get("content_type")),
                        "bytes": int(row.get("bytes") or 0),
                        "content_base64": base64.b64encode(
                            path.read_bytes()
                        ).decode("ascii"),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    return target


def package_export(
    *,
    inventory_path: Path,
    work_dir: Path,
    output_dir: Path,
    max_package_mb: int,
    include_base64: bool,
) -> tuple[list[Path], dict[str, Any]]:
    records_path = work_dir / "asset_records.parquet"
    if not records_path.exists():
        raise FileNotFoundError("请先运行 export，缺少 asset_records.parquet")
    records = pd.read_parquet(records_path)
    success_mask = records["export_status"].isin(
        ["success", "success_svg_variant"]
    )
    successful = records.loc[success_mask].copy()
    package_root = work_dir / "package"
    if package_root.exists():
        shutil.rmtree(package_root)
    static_root = package_root / "static"
    static_root.mkdir(parents=True)
    shutil.copy2(records_path, package_root / "asset_records.parquet")
    selection_path = work_dir / "selection_audit.json"
    selection_audit: dict[str, Any] | None = None
    if selection_path.exists():
        selection_audit = json.loads(selection_path.read_text(encoding="utf-8"))
        shutil.copy2(selection_path, package_root / selection_path.name)

    object_paths = sorted(
        set(successful["local_relative_path"].dropna().astype(str))
    )
    for relative in object_paths:
        source = work_dir / "assets" / relative
        destination = static_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(source, destination)
        except OSError:
            shutil.copy2(source, destination)
    payload_path = (
        _write_base64_payloads(work_dir, successful)
        if include_base64
        else None
    )
    if payload_path is not None:
        shutil.copy2(payload_path, package_root / payload_path.name)

    files: list[dict[str, Any]] = []
    for path in sorted(
        item for item in package_root.rglob("*") if item.is_file()
    ):
        relative = path.relative_to(package_root).as_posix()
        files.append(
            {
                "path": relative,
                "size": path.stat().st_size,
                "md5": _file_digest(path, "md5"),
                "sha256": _file_digest(path, "sha256"),
            }
        )
    status_counts = (
        records["export_status"].value_counts().sort_index().to_dict()
    )
    manifest = {
        "schema_version": EXPORT_SCHEMA_VERSION,
        "package_kind": "mac_static",
        "export_time": datetime.now(UTC).isoformat(),
        "inventory_sha256": _file_digest(inventory_path, "sha256"),
        "selection": selection_audit,
        "record_count": len(records),
        "success_count": int(success_mask.sum()),
        "unique_object_count": len(object_paths),
        "status_counts": status_counts,
        "source_scope_counts": (
            records["source_scope"].value_counts().sort_index().to_dict()
        ),
        "storage_layout": "static/{<bucket>|http|inline}/...",
        "include_base64": include_base64,
        "files": files,
        "total_size": sum(item["size"] for item in files),
        "total_rows": len(records),
        "datasets": {
            "mac_static_assets": {
                "files": len(files),
                "rows": len(records),
                "size": sum(item["size"] for item in files),
            }
        },
    }
    (package_root / "manifest.json").write_bytes(
        json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    tar_path = output_dir / "mac_static_export.tar.gz"
    with tarfile.open(tar_path, "w:gz", compresslevel=6) as archive:
        archive.add(package_root, arcname="mac_static_export")
    max_bytes = max_package_mb * 1024 * 1024
    if tar_path.stat().st_size <= max_bytes:
        return [tar_path], manifest
    parts: list[Path] = []
    with tar_path.open("rb") as stream:
        part_no = 1
        while chunk := stream.read(max_bytes):
            part = output_dir / f"mac_static_export.part{part_no:03d}.bin"
            part.write_bytes(chunk)
            parts.append(part)
            part_no += 1
    tar_path.unlink()
    return parts, manifest


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="MAC Article/CustomChart 静态图片 inventory 与内网导出"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    inventory = subparsers.add_parser("inventory")
    inventory.add_argument("--article", type=Path, required=True)
    inventory.add_argument("--chart-custom", type=Path, required=True)
    inventory.add_argument("--image", type=Path)
    inventory.add_argument("--output", type=Path, required=True)
    inventory.add_argument("--summary", type=Path, required=True)
    inventory.add_argument("--bucket", default=DEFAULT_BUCKET)

    export = subparsers.add_parser("export")
    export.add_argument("--inventory", type=Path, required=True)
    export.add_argument(
        "--exclude-inventory",
        type=Path,
        action="append",
        default=[],
        help=(
            "按 request_id 排除旧清单已覆盖的资源；可重复传入。"
            "新旧任务必须使用不同 work-dir"
        ),
    )
    export.add_argument("--work-dir", type=Path, default=Path("./mac_static_work"))
    export.add_argument("--output-dir", type=Path, default=Path("./mac_static_packages"))
    export.add_argument("--endpoint")
    export.add_argument("--include-external", action="store_true")
    export.add_argument(
        "--source-scope",
        action="append",
        choices=["internal", "external", "inline", "local_runtime", "unknown"],
        help="仅导出指定 source_scope；可重复传入，默认处理全部",
    )
    export.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    export.add_argument("--attempts", type=int, default=DEFAULT_ATTEMPTS)
    export.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    export.add_argument("--max-image-mb", type=int, default=DEFAULT_MAX_IMAGE_MB)
    export.add_argument("--max-package-mb", type=int, default=DEFAULT_MAX_PACKAGE_MB)
    export.add_argument("--include-base64", action="store_true")
    export.add_argument("--use-proxy", action="store_true")
    export.add_argument("--limit", type=int)
    export.add_argument("--plan-only", action="store_true")
    export.add_argument("--no-package", action="store_true")
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = _parser().parse_args(list(argv) if argv is not None else None)
    if args.command == "inventory":
        frame = write_inventory(
            article_path=args.article.resolve(),
            chart_custom_path=args.chart_custom.resolve(),
            image_path=args.image.resolve() if args.image else None,
            output_path=args.output.resolve(),
            summary_path=args.summary.resolve(),
            bucket=args.bucket,
        )
        print(f"[inventory] {len(frame):,} 个去重 locator → {args.output}")
        print(
            frame["locator_kind"].value_counts().sort_index().to_string()
            if not frame.empty
            else "empty"
        )
        return 0

    inventory_path = args.inventory.resolve()
    source_scopes = set(args.source_scope or [])
    if "external" in source_scopes and not args.include_external:
        raise ValueError(
            "--source-scope external 必须同时传入 --include-external"
        )
    exclude_inventory_paths = [
        path.resolve() for path in args.exclude_inventory
    ]
    inventory, selection_audit = select_export_inventory(
        inventory_path,
        source_scopes=source_scopes or None,
        exclude_inventory_paths=exclude_inventory_paths,
    )
    print(
        "[plan] inventory: "
        f"{selection_audit['input_rows']:,}; "
        f"source_scope 后: {selection_audit['scope_rows']:,}; "
        f"旧清单重叠: {selection_audit['overlap_rows']:,}; "
        f"净新增: {selection_audit['selected_rows']:,}"
    )
    if selection_audit["exclude_inventories"]:
        for item in selection_audit["exclude_inventories"]:
            print(
                "[plan] exclude: "
                f"{item['file']} "
                f"({item['request_ids']:,} request_id)"
            )
    print(
        inventory["locator_kind"].value_counts().sort_index().to_string()
        if not inventory.empty
        else "[plan] 没有净新增资源"
    )
    if args.plan_only:
        return 0
    if inventory.empty:
        print("[result] 没有净新增资源，不初始化状态库、不下载、不打包")
        return 0
    runtime_env = os.getenv("env", "").strip().casefold()
    endpoint = (
        args.endpoint
        or os.getenv("MAC_IMAGE_MINIO_ENDPOINT")
        or (
            DEFAULT_DEV_ENDPOINT
            if runtime_env == "dev"
            else DEFAULT_PROD_ENDPOINT
        )
    )
    if min(
        args.workers,
        args.attempts,
        args.timeout,
        args.max_image_mb,
        args.max_package_mb,
    ) <= 0:
        raise ValueError("workers/attempts/timeout/max-mb 必须 > 0")
    records = run_export(
        inventory_path=inventory_path,
        exclude_inventory_paths=exclude_inventory_paths,
        work_dir=args.work_dir.resolve(),
        endpoint=endpoint.rstrip("/"),
        include_external=args.include_external,
        source_scopes=source_scopes or None,
        workers=args.workers,
        attempts=args.attempts,
        timeout_seconds=args.timeout,
        max_image_mb=args.max_image_mb,
        use_proxy=args.use_proxy,
        limit=args.limit,
    )
    counts = records["export_status"].value_counts().sort_index()
    print("[result]\n" + counts.to_string())
    if not args.no_package:
        parts, _manifest = package_export(
            inventory_path=inventory_path,
            work_dir=args.work_dir.resolve(),
            output_dir=args.output_dir.resolve(),
            max_package_mb=args.max_package_mb,
            include_base64=args.include_base64,
        )
        print("[package]")
        for path in parts:
            print(f"  {path} ({path.stat().st_size / 1024 / 1024:.1f} MiB)")
    failed = int(
        records["export_status"].isin(["failed", "running", "pending"]).sum()
    )
    return 2 if failed else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n[中断] 导出器已强制退出。", flush=True)
        os._exit(130)

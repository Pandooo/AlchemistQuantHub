#!/usr/bin/env python3
"""Article ID≤20 的 Apple Vision × DeepSeek-OCR-2 客观信息互证实验。

脚本只读取 canonical MAC cache 和已校验 static 资产，输出写入独立 benchmark
cache。它不读取 raw，不修改 Article/Report 正文，也不生成训练标签。
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import platform
import re
import subprocess
import time
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

DEFAULT_CORPUS_ROOT = Path(
    ".data/cache/panyue_corpus_agent_market_research_training_mac"
)
DEFAULT_STATIC_ROOT = Path(".data/static")
DEFAULT_OUTPUT_ROOT = Path(
    ".data/cache/panyue_agent_market_research_training_ocr_fusion_id_le_20"
)
DEFAULT_MODEL_DIR = Path(
    ".data/cache/panyue_agent_market_research_training_deepseek_ocr2/model"
)
DEFAULT_COMPAT_DIR = Path(
    ".data/cache/panyue_agent_market_research_training_deepseek_ocr2/model_mps_compat"
)
MODEL_REVISION = "aaa02f3811945a91062062994c5c4a3f4c0af2b0"
FREE_OCR_PROMPT = "<image>\nFree OCR."
SCHEMA_VERSION = "ocr_fusion_id_le_20.v1"

_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9])"
    r"[+\-−]?"
    r"(?:\d{1,4}(?:[./:：\-]\d{1,4})+|\d+(?:[.,]\d+)?)"
    r"(?:%|％|bp|BP|倍|点|亿|万亿|万元|万|元)?"
)
_GROUNDING_RE = re.compile(r"<\|(?:ref|/ref|det|/det)\|>")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[，。；;、（）()【】\[\]“”\"'`·_]+")
_DIRECTIONAL_PAIRS = (
    ("超买", "超卖"),
    ("增持", "减持"),
    ("净买入", "净卖出"),
    ("买入", "卖出"),
    ("上涨", "下跌"),
    ("上升", "下降"),
    ("回升", "回落"),
    ("流入", "流出"),
    ("增加", "减少"),
    ("改善", "恶化"),
    ("走强", "走弱"),
    ("强于", "弱于"),
    ("高估", "低估"),
    ("高位", "低位"),
    ("牛市", "熊市"),
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def _atomic_write_json(path: Path, value: Any) -> None:
    _atomic_write_text(
        path,
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _json_list(value: Any) -> list[Any]:
    if not isinstance(value, str) or not value:
        return []
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


class _ImageSourceParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.sources: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag.lower() != "img":
            return
        source = dict(attrs).get("src")
        if source:
            self.sources.append(source)


def _image_sources(html: Any) -> list[str]:
    if not isinstance(html, str) or not html:
        return []
    parser = _ImageSourceParser()
    parser.feed(html)
    parser.close()
    return parser.sources


def _project_path(project_root: Path, path: Path) -> str:
    return str(path.resolve().relative_to(project_root))


def prepare_manifest(args: argparse.Namespace) -> None:
    import pandas as pd
    from PIL import Image

    project_root = Path(args.project_root).resolve()
    corpus_root = (project_root / args.corpus_root).resolve()
    static_root = (project_root / args.static_root).resolve()
    output_root = (project_root / args.output_root).resolve()

    article_path = corpus_root / "article.parquet"
    inventory_path = corpus_root / "static_asset_inventory.parquet"
    static_index_path = static_root / "mac_static_asset_index.parquet"
    for path in (article_path, inventory_path, static_index_path):
        if not path.is_file():
            raise FileNotFoundError(path)

    articles = pd.read_parquet(article_path)
    inventory = pd.read_parquet(inventory_path)
    static_index = pd.read_parquet(static_index_path)
    numeric_ids = pd.to_numeric(articles["source_root_id"], errors="coerce")
    selected_articles = articles[numeric_ids.le(args.max_article_id)].copy()
    selected_articles["_numeric_id"] = pd.to_numeric(
        selected_articles["source_root_id"],
        errors="raise",
    ).astype(int)
    selected_articles = selected_articles.sort_values(
        ["_numeric_id", "source_root_id"],
        kind="stable",
    )

    request_rows = {
        str(row["request_id"]): row
        for _, row in inventory.iterrows()
    }
    static_rows = {
        str(row["request_id"]): row
        for _, row in static_index.iterrows()
    }
    alias_to_requests: dict[str, set[str]] = defaultdict(set)
    request_to_documents: dict[str, set[str]] = {}
    for request_id, row in request_rows.items():
        request_to_documents[request_id] = set(
            str(item) for item in _json_list(row.get("article_document_ids_json"))
        )
        aliases = _json_list(row.get("source_values_json"))
        aliases.extend(
            [
                row.get("canonical_locator"),
                row.get("fetch_url"),
            ]
        )
        for alias in aliases:
            if isinstance(alias, str) and alias:
                alias_to_requests[alias].add(request_id)

    occurrences: list[dict[str, Any]] = []
    for _, article in selected_articles.iterrows():
        document_id = str(article["document_id"])
        root_id = str(article["source_root_id"])
        ordered_sources = _image_sources(article.get("content_html"))
        body_sources = _image_sources(article.get("body_html"))
        seen_sources = set(ordered_sources)
        for source in body_sources:
            if source in seen_sources:
                continue
            ordered_sources.append(source)
            seen_sources.add(source)

        for page_number, source in enumerate(ordered_sources, start=1):
            candidates = sorted(
                request_id
                for request_id in alias_to_requests.get(source, set())
                if document_id in request_to_documents.get(request_id, set())
            )
            if len(candidates) > 1:
                raise RuntimeError(
                    f"图片 alias 多重命中: {document_id} page={page_number} "
                    f"source={source!r} requests={candidates}"
                )
            request_id = candidates[0] if candidates else None
            inventory_row = request_rows.get(request_id or "")
            static_row = static_rows.get(request_id or "")

            local_relative_path = None
            local_path = None
            indexed_sha256 = None
            indexed_bytes = None
            status = "missing_inventory"
            if inventory_row is not None:
                status = str(inventory_row.get("inventory_status") or "unknown")
            if static_row is not None:
                local_relative_path = static_row.get("local_relative_path")
                indexed_sha256 = static_row.get("sha256")
                indexed_bytes = static_row.get("bytes")
                export_status = str(static_row.get("export_status") or "")
                status = (
                    "available"
                    if export_status == "success" and local_relative_path
                    else f"static_{export_status or 'unknown'}"
                )
            if isinstance(local_relative_path, str) and local_relative_path:
                local_path = static_root / local_relative_path

            actual_sha256 = None
            actual_bytes = None
            width = None
            height = None
            image_format = None
            error = None
            if local_path is not None and local_path.is_file():
                actual_sha256 = _sha256(local_path)
                actual_bytes = local_path.stat().st_size
                if indexed_sha256 and actual_sha256 != str(indexed_sha256):
                    status = "hash_mismatch"
                    error = (
                        f"index_sha256={indexed_sha256}, "
                        f"actual_sha256={actual_sha256}"
                    )
                elif indexed_bytes is not None and actual_bytes != int(indexed_bytes):
                    status = "bytes_mismatch"
                    error = (
                        f"index_bytes={indexed_bytes}, actual_bytes={actual_bytes}"
                    )
                else:
                    try:
                        with Image.open(local_path) as image:
                            width, height = image.size
                            image_format = image.format
                    except Exception as exc:
                        status = "image_decode_failed"
                        error = f"{type(exc).__name__}: {exc}"
            elif status == "available":
                status = "local_file_missing"

            occurrence_id = (
                f"A{int(article['_numeric_id']):02d}_P{page_number:02d}"
            )
            occurrences.append(
                {
                    "schema_version": SCHEMA_VERSION,
                    "occurrence_id": occurrence_id,
                    "document_id": document_id,
                    "source_root_id": root_id,
                    "title": str(article.get("title") or ""),
                    "publish_ts": str(article.get("publish_ts") or ""),
                    "page_number": page_number,
                    "source_url": source,
                    "request_id": request_id,
                    "inventory_status": (
                        str(inventory_row.get("inventory_status"))
                        if inventory_row is not None
                        else None
                    ),
                    "local_relative_path": (
                        _project_path(project_root, local_path)
                        if local_path is not None
                        else None
                    ),
                    "sha256": actual_sha256,
                    "bytes": actual_bytes,
                    "width": width,
                    "height": height,
                    "format": image_format,
                    "availability_status": status,
                    "error": error,
                }
            )

    sha_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for occurrence in occurrences:
        if (
            occurrence["availability_status"] == "available"
            and occurrence["sha256"]
        ):
            sha_groups[str(occurrence["sha256"])].append(occurrence)

    unique_images: list[dict[str, Any]] = []
    for sha256, group in sorted(
        sha_groups.items(),
        key=lambda item: item[1][0]["occurrence_id"],
    ):
        primary = group[0]
        inference_id = f"IMG_{sha256[:16]}"
        for occurrence in group:
            occurrence["inference_id"] = inference_id
        unique_images.append(
            {
                "schema_version": SCHEMA_VERSION,
                "inference_id": inference_id,
                "sha256": sha256,
                "bytes": primary["bytes"],
                "width": primary["width"],
                "height": primary["height"],
                "format": primary["format"],
                "relative_path": primary["local_relative_path"],
                "occurrence_ids": [
                    occurrence["occurrence_id"] for occurrence in group
                ],
                "document_ids": sorted(
                    {occurrence["document_id"] for occurrence in group}
                ),
                "reference_count": len(group),
            }
        )

    for occurrence in occurrences:
        if "inference_id" not in occurrence:
            request_fragment = str(occurrence.get("request_id") or "missing")[:16]
            occurrence["inference_id"] = f"UNAVAILABLE_{request_fragment}"

    article_counts = Counter(
        occurrence["source_root_id"] for occurrence in occurrences
    )
    availability_counts = Counter(
        occurrence["availability_status"] for occurrence in occurrences
    )
    summary = {
        "schema_version": SCHEMA_VERSION,
        "max_article_id": args.max_article_id,
        "corpus_snapshot": _sha256(article_path),
        "inventory_snapshot": _sha256(inventory_path),
        "static_index_snapshot": _sha256(static_index_path),
        "article_count": len(selected_articles),
        "articles_with_images": len(article_counts),
        "image_reference_count": len(occurrences),
        "availability_counts": dict(sorted(availability_counts.items())),
        "unique_available_sha256_count": len(unique_images),
        "deduplicated_inference_savings": (
            availability_counts.get("available", 0) - len(unique_images)
        ),
        "article_image_reference_counts": dict(sorted(article_counts.items())),
    }

    _atomic_write_json(output_root / "occurrences.json", occurrences)
    _atomic_write_json(output_root / "unique_images.json", unique_images)
    _atomic_write_json(output_root / "prepare_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def _compile_apple_binary(
    project_root: Path,
    output_root: Path,
    swift_source: Path,
) -> tuple[Path, dict[str, Any]]:
    binary_path = output_root / "bin" / "apple_vision_ocr"
    build_manifest_path = output_root / "run_manifests" / "apple_build.json"
    source_sha256 = _sha256(swift_source)
    old_manifest = (
        _read_json(build_manifest_path)
        if build_manifest_path.is_file()
        else {}
    )
    if (
        binary_path.is_file()
        and old_manifest.get("source_sha256") == source_sha256
    ):
        return binary_path, old_manifest

    binary_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = binary_path.with_suffix(".tmp")
    result = subprocess.run(
        ["swiftc", str(swift_source), "-o", str(temporary)],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "Apple Vision helper 编译失败:\n"
            + result.stdout
            + "\n"
            + result.stderr
        )
    os.replace(temporary, binary_path)
    manifest = {
        "schema_version": "apple_vision_build.v1",
        "source_path": _project_path(project_root, swift_source),
        "source_sha256": source_sha256,
        "binary_sha256": _sha256(binary_path),
        "swift_version": subprocess.run(
            ["swiftc", "--version"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip(),
    }
    _atomic_write_json(build_manifest_path, manifest)
    return binary_path, manifest


def _parse_apple_output(output: str) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("====="):
            continue
        if line.startswith("ERROR\t"):
            raise RuntimeError(line.removeprefix("ERROR\t"))
        parts = line.split("\t", maxsplit=2)
        if len(parts) != 3:
            raise ValueError(f"无法解析 Apple Vision 输出: {raw_line!r}")
        confidence = float(parts[0])
        box = [float(value) for value in parts[1].split(",")]
        if len(box) != 4:
            raise ValueError(f"Apple Vision box 非4维: {parts[1]!r}")
        observations.append(
            {
                "confidence": confidence,
                "bounding_box": {
                    "x": box[0],
                    "y": box[1],
                    "width": box[2],
                    "height": box[3],
                },
                "text": parts[2],
            }
        )
    return observations


def run_apple(args: argparse.Namespace) -> None:
    project_root = Path(args.project_root).resolve()
    output_root = (project_root / args.output_root).resolve()
    unique_images = _read_json(output_root / "unique_images.json")
    swift_source = (
        project_root
        / "factor/panyue/agent_market_research_training/exploration/"
        "apple_vision_ocr.swift"
    )
    binary_path, build_manifest = _compile_apple_binary(
        project_root,
        output_root,
        swift_source,
    )

    run_started = time.perf_counter()
    processed = 0
    skipped = 0
    failed = 0
    for index, sample in enumerate(unique_images, start=1):
        inference_id = sample["inference_id"]
        record_path = output_root / "records" / "apple" / f"{inference_id}.json"
        if record_path.is_file() and not args.force:
            record = _read_json(record_path)
            if (
                record.get("status") == "ok"
                and record.get("sample", {}).get("sha256") == sample["sha256"]
            ):
                skipped += 1
                print(
                    f"SKIP apple {index}/{len(unique_images)} {inference_id}",
                    flush=True,
                )
                continue

        image_path = project_root / sample["relative_path"]
        started = time.perf_counter()
        result = subprocess.run(
            [str(binary_path), str(image_path)],
            cwd=project_root,
            capture_output=True,
            text=True,
            check=False,
        )
        elapsed = time.perf_counter() - started
        error = None
        observations: list[dict[str, Any]] = []
        try:
            if result.returncode != 0:
                raise RuntimeError(
                    f"exit={result.returncode}: {result.stderr.strip()}"
                )
            observations = _parse_apple_output(result.stdout)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"

        raw_path = output_root / "raw" / "apple" / f"{inference_id}.txt"
        _atomic_write_text(raw_path, result.stdout)
        record = {
            "schema_version": "ocr_fusion_engine_record.v1",
            "sample": sample,
            "backend": "apple_vision",
            "configuration": {
                "recognition_level": "accurate",
                "languages": ["zh-Hans", "en-US"],
                "uses_language_correction": True,
            },
            "status": "ok" if error is None else "failed",
            "error": error,
            "elapsed_seconds": elapsed,
            "observation_count": len(observations),
            "observations": observations,
            "raw_output_path": _project_path(project_root, raw_path),
            "stderr": result.stderr,
        }
        _atomic_write_json(record_path, record)
        processed += 1
        failed += int(error is not None)
        print(
            f"{record['status'].upper()} apple "
            f"{index}/{len(unique_images)} {inference_id} "
            f"{elapsed:.3f}s lines={len(observations)}",
            flush=True,
        )

    run_manifest = {
        "schema_version": "ocr_fusion_engine_run.v1",
        "backend": "apple_vision",
        "platform": platform.platform(),
        "build": build_manifest,
        "sample_count": len(unique_images),
        "processed": processed,
        "skipped": skipped,
        "failed": failed,
        "wall_seconds": time.perf_counter() - run_started,
    }
    _atomic_write_json(
        output_root / "run_manifests" / "apple_vision.json",
        run_manifest,
    )
    print(json.dumps(run_manifest, ensure_ascii=False, indent=2))


def _legacy_free_result(
    project_root: Path,
    sample: dict[str, Any],
) -> dict[str, Any] | None:
    legacy_root = (
        project_root
        / ".data/cache/panyue_agent_market_research_training_ocr_benchmark"
    )
    samples_path = legacy_root / "samples.json"
    run_path = legacy_root / "run_manifests" / "cpu_patch.json"
    if not samples_path.is_file() or not run_path.is_file():
        return None
    run_manifest = _read_json(run_path)
    if (
        run_manifest.get("model_revision") != MODEL_REVISION
        or run_manifest.get("compatibility_backend") != "cpu_patch"
    ):
        return None
    for legacy_sample in _read_json(samples_path):
        if legacy_sample.get("sha256") != sample["sha256"]:
            continue
        legacy_id = legacy_sample["sample_id"]
        record_path = (
            legacy_root
            / "records/deepseek_ocr2/cpu_patch/free"
            / f"{legacy_id}.json"
        )
        if not record_path.is_file():
            continue
        record = _read_json(record_path)
        if record.get("status") != "ok" or record.get("prompt") != FREE_OCR_PROMPT:
            continue
        raw_path = project_root / record["raw_output_path"]
        if not raw_path.is_file():
            continue
        return {
            "legacy_sample_id": legacy_id,
            "legacy_record_path": _project_path(project_root, record_path),
            "legacy_record": record,
            "output": raw_path.read_text(encoding="utf-8").rstrip("\n"),
        }
    return None


def run_ocr2(args: argparse.Namespace) -> None:
    if args.device == "mps":
        os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

    import torch
    import transformers
    from benchmark_report_ocr import (
        _MemoryMonitor,
        _prepare_mps_compat_model,
        _resolve_device,
    )
    from transformers import AutoModel, AutoTokenizer

    project_root = Path(args.project_root).resolve()
    output_root = (project_root / args.output_root).resolve()
    source_dir = (project_root / args.model_dir).resolve()
    compat_dir = (project_root / args.compat_dir).resolve()
    unique_images = _read_json(output_root / "unique_images.json")

    device = _resolve_device(torch, args.device)
    if device == "mps" and not args.allow_invalid_mps:
        raise RuntimeError(
            "本项目已实证当前 MPS 输出无效；如只做兼容性复现，显式传 "
            "--allow-invalid-mps。主实验必须使用 cpu 或 cuda。"
        )
    compatibility_backend = {
        "cuda": "official_cuda",
        "mps": "mps_patch",
        "cpu": "cpu_patch",
    }[device]
    patch_manifest = _prepare_mps_compat_model(source_dir, compat_dir)
    model_dir = source_dir if device == "cuda" else compat_dir
    os.environ["AQH_OCR_MAX_NEW_TOKENS"] = str(args.max_new_tokens)
    os.environ.setdefault(
        "HF_HOME",
        str(
            project_root
            / ".data/cache/panyue_agent_market_research_training_deepseek_ocr2/"
            "hf_home"
        ),
    )

    pending: list[dict[str, Any]] = []
    skipped = 0
    reused = 0
    for sample in unique_images:
        inference_id = sample["inference_id"]
        record_path = (
            output_root
            / "records"
            / "deepseek_ocr2"
            / compatibility_backend
            / f"{inference_id}.json"
        )
        if record_path.is_file() and not args.force:
            record = _read_json(record_path)
            if (
                record.get("status") == "ok"
                and record.get("sample", {}).get("sha256") == sample["sha256"]
                and record.get("prompt") == FREE_OCR_PROMPT
            ):
                skipped += 1
                continue
        legacy = (
            _legacy_free_result(project_root, sample)
            if device == "cpu" and not args.force
            else None
        )
        if legacy is None:
            pending.append(sample)
            continue
        raw_path = (
            output_root
            / "raw"
            / "deepseek_ocr2"
            / compatibility_backend
            / f"{inference_id}.txt"
        )
        _atomic_write_text(raw_path, legacy["output"] + "\n")
        legacy_record = legacy["legacy_record"]
        record = {
            "schema_version": "ocr_fusion_engine_record.v1",
            "sample": sample,
            "backend": "deepseek_ocr2",
            "model": "deepseek-ai/DeepSeek-OCR-2",
            "model_revision": MODEL_REVISION,
            "compatibility_backend": compatibility_backend,
            "device": device,
            "prompt_mode": "free",
            "prompt": FREE_OCR_PROMPT,
            "max_new_tokens": legacy_record.get("max_new_tokens"),
            "status": "ok",
            "error": None,
            "elapsed_seconds": legacy_record.get("elapsed_seconds"),
            "peak_rss_bytes": legacy_record.get("peak_rss_bytes"),
            "output_chars": len(legacy["output"]),
            "raw_output_path": _project_path(project_root, raw_path),
            "reused_from_record": legacy["legacy_record_path"],
            "reused_from_sample_id": legacy["legacy_sample_id"],
        }
        _atomic_write_json(record_path, record)
        reused += 1
        print(
            f"REUSE ocr2 {inference_id} <- {legacy['legacy_sample_id']}",
            flush=True,
        )

    if not pending:
        print(
            json.dumps(
                {
                    "sample_count": len(unique_images),
                    "pending": 0,
                    "skipped": skipped,
                    "reused": reused,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    dtype = torch.bfloat16
    load_started = time.perf_counter()
    with _MemoryMonitor() as load_memory:
        tokenizer = AutoTokenizer.from_pretrained(model_dir, trust_remote_code=True)
        model = AutoModel.from_pretrained(
            model_dir,
            trust_remote_code=True,
            use_safetensors=True,
            low_cpu_mem_usage=True,
            torch_dtype=dtype,
            _attn_implementation="eager",
        )
        model = model.eval().to(device)
    load_seconds = time.perf_counter() - load_started

    run_started = time.perf_counter()
    processed = 0
    failed = 0
    for index, sample in enumerate(pending, start=1):
        inference_id = sample["inference_id"]
        image_path = project_root / sample["relative_path"]
        model_output_dir = (
            output_root
            / "model_outputs"
            / "deepseek_ocr2"
            / compatibility_backend
            / inference_id
        )
        diagnostic_path = (
            output_root
            / "logs"
            / "deepseek_ocr2"
            / compatibility_backend
            / f"{inference_id}.log"
        )
        raw_path = (
            output_root
            / "raw"
            / "deepseek_ocr2"
            / compatibility_backend
            / f"{inference_id}.txt"
        )
        record_path = (
            output_root
            / "records"
            / "deepseek_ocr2"
            / compatibility_backend
            / f"{inference_id}.json"
        )

        import contextlib
        import io

        diagnostic = io.StringIO()
        output = None
        error = None
        started = time.perf_counter()
        with _MemoryMonitor() as memory:
            try:
                with contextlib.redirect_stdout(diagnostic):
                    output = model.infer(
                        tokenizer,
                        prompt=FREE_OCR_PROMPT,
                        image_file=str(image_path),
                        output_path=str(model_output_dir),
                        base_size=1024,
                        image_size=768,
                        crop_mode=True,
                        save_results=False,
                        eval_mode=True,
                    )
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
        elapsed = time.perf_counter() - started
        _atomic_write_text(raw_path, (output or "") + "\n")
        _atomic_write_text(diagnostic_path, diagnostic.getvalue())
        record = {
            "schema_version": "ocr_fusion_engine_record.v1",
            "sample": sample,
            "backend": "deepseek_ocr2",
            "model": "deepseek-ai/DeepSeek-OCR-2",
            "model_revision": MODEL_REVISION,
            "compatibility_backend": compatibility_backend,
            "device": device,
            "prompt_mode": "free",
            "prompt": FREE_OCR_PROMPT,
            "max_new_tokens": args.max_new_tokens,
            "status": "ok" if error is None else "failed",
            "error": error,
            "elapsed_seconds": elapsed,
            "peak_rss_bytes": memory.peak_rss_bytes,
            "output_chars": len(output or ""),
            "raw_output_path": _project_path(project_root, raw_path),
            "diagnostic_log_path": _project_path(
                project_root,
                diagnostic_path,
            ),
        }
        _atomic_write_json(record_path, record)
        processed += 1
        failed += int(error is not None)
        print(
            f"{record['status'].upper()} ocr2 "
            f"{index}/{len(pending)} {inference_id} "
            f"{elapsed:.3f}s chars={len(output or '')}",
            flush=True,
        )
        gc.collect()
        if error is not None and args.fail_fast:
            raise RuntimeError(error)

    run_manifest = {
        "schema_version": "ocr_fusion_engine_run.v1",
        "backend": "deepseek_ocr2",
        "model": "deepseek-ai/DeepSeek-OCR-2",
        "model_revision": MODEL_REVISION,
        "compatibility_backend": compatibility_backend,
        "device": device,
        "dtype": str(dtype),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "prompt": FREE_OCR_PROMPT,
        "max_new_tokens": args.max_new_tokens,
        "sample_count": len(unique_images),
        "pending_at_start": len(pending),
        "processed": processed,
        "skipped": skipped,
        "reused": reused,
        "failed": failed,
        "load_seconds": load_seconds,
        "load_peak_rss_bytes": load_memory.peak_rss_bytes,
        "inference_wall_seconds": time.perf_counter() - run_started,
        "patch_manifest": patch_manifest,
    }
    _atomic_write_json(
        output_root
        / "run_manifests"
        / f"deepseek_ocr2_{compatibility_backend}.json",
        run_manifest,
    )
    print(json.dumps(run_manifest, ensure_ascii=False, indent=2))


def _normalize_text(text: str) -> str:
    value = unicodedata.normalize("NFKC", text)
    value = value.replace("−", "-").replace("：", ":")
    value = _SPACE_RE.sub("", value)
    value = _PUNCT_RE.sub("", value)
    return value.lower().strip()


def _numeric_tokens(text: str) -> list[str]:
    tokens = []
    value = unicodedata.normalize("NFKC", text)
    value = re.sub(r"(?<=[\d.])\s+(?=[\d.%])", "", value)
    for match in _NUMBER_RE.finditer(value):
        token = match.group(0).replace("−", "-").replace("％", "%")
        token = token.replace(",", "")
        tokens.append(token)
    return tokens


def _text_skeleton(text: str) -> str:
    return _NUMBER_RE.sub("#", _normalize_text(text))


def _directional_conflicts(left: str, right: str) -> list[list[str]]:
    normalized_left = _normalize_text(left)
    normalized_right = _normalize_text(right)
    conflicts = []
    for positive, negative in _DIRECTIONAL_PAIRS:
        left_signature = (
            positive in normalized_left,
            negative in normalized_left,
        )
        right_signature = (
            positive in normalized_right,
            negative in normalized_right,
        )
        if (
            any(left_signature)
            and any(right_signature)
            and left_signature != right_signature
        ):
            conflicts.append([positive, negative])
    return conflicts


def _similarity(left: str, right: str) -> float:
    a = _normalize_text(left)
    b = _normalize_text(right)
    if not a or not b:
        return 0.0
    if min(len(a), len(b)) >= 4 and (a in b or b in a):
        return max(0.85, min(len(a), len(b)) / max(len(a), len(b)))
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _segment_ocr2_output(text: str) -> list[str]:
    value = _GROUNDING_RE.sub(" ", text)
    value = value.replace("</td>", "\n").replace("</th>", "\n")
    value = value.replace("</tr>", "\n").replace("<br>", "\n")
    value = value.replace("<br/>", "\n").replace("|", "\n")
    value = _HTML_TAG_RE.sub(" ", value)
    segments: list[str] = []
    for line in value.splitlines():
        for part in re.split(r"(?<=[。！？；])", line):
            cleaned = _SPACE_RE.sub(" ", part).strip(" \t\r\n|-")
            normalized = _normalize_text(cleaned)
            if not cleaned or not normalized:
                continue
            if len(normalized) < 2 and not _numeric_tokens(cleaned):
                continue
            segments.append(cleaned)
    return segments


def _match_segments(
    apple_observations: list[dict[str, Any]],
    ocr2_segments: list[str],
    threshold: float,
) -> dict[str, Any]:
    candidates: list[tuple[float, int, int, bool, tuple[tuple[str, str], ...]]] = []
    for apple_index, observation in enumerate(apple_observations):
        apple_text = str(observation["text"])
        apple_numbers = _numeric_tokens(apple_text)
        apple_skeleton = _text_skeleton(apple_text)
        for ocr_index, ocr_text in enumerate(ocr2_segments):
            score = _similarity(apple_text, ocr_text)
            ocr_numbers = _numeric_tokens(ocr_text)
            skeleton_similarity = SequenceMatcher(
                None,
                apple_skeleton,
                _text_skeleton(ocr_text),
                autojunk=False,
            ).ratio()
            numeric_conflict = bool(
                apple_numbers
                and ocr_numbers
                and Counter(apple_numbers) != Counter(ocr_numbers)
                and skeleton_similarity >= 0.65
            )
            directional_pairs = tuple(
                tuple(pair)
                for pair in _directional_conflicts(apple_text, ocr_text)
                if skeleton_similarity >= 0.65
            )
            if score >= threshold or numeric_conflict or directional_pairs:
                candidates.append(
                    (
                        score,
                        apple_index,
                        ocr_index,
                        numeric_conflict,
                        directional_pairs,
                    )
                )

    used_apple: set[int] = set()
    used_ocr: set[int] = set()
    consensus: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    for (
        score,
        apple_index,
        ocr_index,
        numeric_conflict,
        directional_pairs,
    ) in sorted(
        candidates,
        key=lambda item: (-item[0], item[1], item[2]),
    ):
        if apple_index in used_apple or ocr_index in used_ocr:
            continue
        used_apple.add(apple_index)
        used_ocr.add(ocr_index)
        apple = apple_observations[apple_index]
        ocr_text = ocr2_segments[ocr_index]
        match = {
            "apple_index": apple_index,
            "ocr2_index": ocr_index,
            "similarity": score,
            "apple_text": apple["text"],
            "apple_confidence": apple.get("confidence"),
            "apple_bounding_box": apple.get("bounding_box"),
            "ocr2_text": ocr_text,
            "apple_numeric_tokens": _numeric_tokens(str(apple["text"])),
            "ocr2_numeric_tokens": _numeric_tokens(ocr_text),
            "conflict_types": [
                *(
                    ["numeric_conflict"]
                    if numeric_conflict
                    else []
                ),
                *(
                    ["directional_conflict"]
                    if directional_pairs
                    else []
                ),
            ],
            "directional_pairs": [
                list(pair) for pair in directional_pairs
            ],
        }
        if numeric_conflict or directional_pairs:
            match["status"] = (
                "numeric_and_directional_conflict"
                if numeric_conflict and directional_pairs
                else (
                    "numeric_conflict"
                    if numeric_conflict
                    else "directional_conflict"
                )
            )
            conflicts.append(match)
        else:
            match["status"] = "consensus"
            consensus.append(match)

    apple_only = [
        {
            "status": "apple_only",
            "apple_index": index,
            "text": observation["text"],
            "confidence": observation.get("confidence"),
            "bounding_box": observation.get("bounding_box"),
            "numeric_tokens": _numeric_tokens(str(observation["text"])),
        }
        for index, observation in enumerate(apple_observations)
        if index not in used_apple
    ]
    ocr2_only = [
        {
            "status": "ocr2_only",
            "ocr2_index": index,
            "text": text,
            "numeric_tokens": _numeric_tokens(text),
        }
        for index, text in enumerate(ocr2_segments)
        if index not in used_ocr
    ]
    numeric_conflicts = [
        item for item in conflicts if "numeric_conflict" in item["conflict_types"]
    ]
    directional_conflicts = [
        item
        for item in conflicts
        if "directional_conflict" in item["conflict_types"]
    ]
    return {
        "consensus": consensus,
        "conflicts": conflicts,
        "numeric_conflicts": numeric_conflicts,
        "directional_conflicts": directional_conflicts,
        "apple_only": apple_only,
        "ocr2_only": ocr2_only,
    }


def _counter_intersection_size(left: Counter[str], right: Counter[str]) -> int:
    return sum((left & right).values())


def fuse_results(args: argparse.Namespace) -> None:
    project_root = Path(args.project_root).resolve()
    output_root = (project_root / args.output_root).resolve()
    unique_images = _read_json(output_root / "unique_images.json")
    occurrences = _read_json(output_root / "occurrences.json")
    backend = args.compatibility_backend

    image_results: list[dict[str, Any]] = []
    result_by_inference_id: dict[str, dict[str, Any]] = {}
    for sample in unique_images:
        inference_id = sample["inference_id"]
        apple_path = output_root / "records/apple" / f"{inference_id}.json"
        ocr2_path = (
            output_root
            / "records/deepseek_ocr2"
            / backend
            / f"{inference_id}.json"
        )
        if not apple_path.is_file() or not ocr2_path.is_file():
            result = {
                "schema_version": "ocr_fusion_record.v1",
                "sample": sample,
                "status": "unavailable",
                "error": (
                    f"missing_records apple={apple_path.is_file()} "
                    f"ocr2={ocr2_path.is_file()}"
                ),
            }
        else:
            apple = _read_json(apple_path)
            ocr2 = _read_json(ocr2_path)
            if apple.get("status") != "ok" or ocr2.get("status") != "ok":
                result = {
                    "schema_version": "ocr_fusion_record.v1",
                    "sample": sample,
                    "status": "unavailable",
                    "error": {
                        "apple": apple.get("error"),
                        "ocr2": ocr2.get("error"),
                    },
                    "apple_status": apple.get("status"),
                    "ocr2_status": ocr2.get("status"),
                }
            else:
                raw_path = project_root / ocr2["raw_output_path"]
                ocr2_output = raw_path.read_text(encoding="utf-8")
                apple_observations = apple.get("observations", [])
                ocr2_segments = _segment_ocr2_output(ocr2_output)
                matches = _match_segments(
                    apple_observations,
                    ocr2_segments,
                    args.match_threshold,
                )
                apple_numbers = Counter(
                    token
                    for observation in apple_observations
                    for token in _numeric_tokens(str(observation["text"]))
                )
                ocr2_numbers = Counter(
                    token
                    for segment in ocr2_segments
                    for token in _numeric_tokens(segment)
                )
                numeric_consensus = _counter_intersection_size(
                    apple_numbers,
                    ocr2_numbers,
                )
                apple_chars = sum(
                    len(_normalize_text(str(item["text"])))
                    for item in apple_observations
                )
                ocr2_chars = sum(
                    len(_normalize_text(item)) for item in ocr2_segments
                )
                apple_consensus_chars = sum(
                    len(_normalize_text(str(item["apple_text"])))
                    for item in matches["consensus"]
                )
                ocr2_consensus_chars = sum(
                    len(_normalize_text(str(item["ocr2_text"])))
                    for item in matches["consensus"]
                )
                result = {
                    "schema_version": "ocr_fusion_record.v1",
                    "sample": sample,
                    "status": "ok",
                    "match_threshold": args.match_threshold,
                    "apple_elapsed_seconds": apple.get("elapsed_seconds"),
                    "ocr2_elapsed_seconds": ocr2.get("elapsed_seconds"),
                    "apple_observation_count": len(apple_observations),
                    "ocr2_segment_count": len(ocr2_segments),
                    "consensus_count": len(matches["consensus"]),
                    "apple_only_count": len(matches["apple_only"]),
                    "ocr2_only_count": len(matches["ocr2_only"]),
                    "numeric_conflict_count": len(
                        matches["numeric_conflicts"]
                    ),
                    "directional_conflict_count": len(
                        matches["directional_conflicts"]
                    ),
                    "conflict_pair_count": len(matches["conflicts"]),
                    "apple_normalized_chars": apple_chars,
                    "ocr2_normalized_chars": ocr2_chars,
                    "apple_consensus_char_coverage": (
                        apple_consensus_chars / apple_chars
                        if apple_chars
                        else None
                    ),
                    "ocr2_consensus_char_coverage": (
                        ocr2_consensus_chars / ocr2_chars
                        if ocr2_chars
                        else None
                    ),
                    "apple_numeric_token_count": sum(apple_numbers.values()),
                    "ocr2_numeric_token_count": sum(ocr2_numbers.values()),
                    "numeric_consensus_token_count": numeric_consensus,
                    "apple_numeric_consensus_coverage": (
                        numeric_consensus / sum(apple_numbers.values())
                        if apple_numbers
                        else None
                    ),
                    "ocr2_numeric_consensus_coverage": (
                        numeric_consensus / sum(ocr2_numbers.values())
                        if ocr2_numbers
                        else None
                    ),
                    **matches,
                }
        result_path = output_root / "fusion" / f"{inference_id}.json"
        _atomic_write_json(result_path, result)
        image_results.append(result)
        result_by_inference_id[inference_id] = result

    occurrence_results = []
    for occurrence in occurrences:
        fusion = result_by_inference_id.get(occurrence["inference_id"])
        occurrence_results.append(
            {
                **occurrence,
                "fusion_status": (
                    fusion.get("status") if fusion is not None else "unavailable"
                ),
                "consensus_count": (
                    fusion.get("consensus_count") if fusion is not None else None
                ),
                "apple_only_count": (
                    fusion.get("apple_only_count") if fusion is not None else None
                ),
                "ocr2_only_count": (
                    fusion.get("ocr2_only_count") if fusion is not None else None
                ),
                "numeric_conflict_count": (
                    fusion.get("numeric_conflict_count")
                    if fusion is not None
                    else None
                ),
                "directional_conflict_count": (
                    fusion.get("directional_conflict_count")
                    if fusion is not None
                    else None
                ),
            }
        )
    _atomic_write_json(
        output_root / "occurrence_fusion_results.json",
        occurrence_results,
    )

    ok = [result for result in image_results if result["status"] == "ok"]

    def total(field: str) -> float:
        return sum(float(result.get(field) or 0) for result in ok)

    def mean_non_null(field: str) -> float | None:
        values = [
            float(result[field])
            for result in ok
            if result.get(field) is not None
        ]
        return sum(values) / len(values) if values else None

    prepare_summary = _read_json(output_root / "prepare_summary.json")
    summary = {
        "schema_version": "ocr_fusion_summary.v1",
        "scope": {
            "max_article_id": prepare_summary["max_article_id"],
            "article_count": prepare_summary["article_count"],
            "articles_with_images": prepare_summary["articles_with_images"],
            "image_reference_count": prepare_summary["image_reference_count"],
            "availability_counts": prepare_summary["availability_counts"],
            "unique_available_sha256_count": prepare_summary[
                "unique_available_sha256_count"
            ],
            "deduplicated_inference_savings": prepare_summary[
                "deduplicated_inference_savings"
            ],
        },
        "engine_pair": {
            "compatibility_backend": backend,
            "unique_image_count": len(image_results),
            "paired_success_count": len(ok),
            "paired_failure_count": len(image_results) - len(ok),
        },
        "agreement": {
            "consensus_line_pairs": int(total("consensus_count")),
            "apple_only_candidates": int(total("apple_only_count")),
            "ocr2_only_candidates": int(total("ocr2_only_count")),
            "numeric_conflict_pairs": int(total("numeric_conflict_count")),
            "directional_conflict_pairs": int(
                total("directional_conflict_count")
            ),
            "unique_conflict_pairs": int(total("conflict_pair_count")),
            "mean_apple_consensus_char_coverage": mean_non_null(
                "apple_consensus_char_coverage"
            ),
            "mean_ocr2_consensus_char_coverage": mean_non_null(
                "ocr2_consensus_char_coverage"
            ),
            "apple_numeric_tokens": int(total("apple_numeric_token_count")),
            "ocr2_numeric_tokens": int(total("ocr2_numeric_token_count")),
            "numeric_consensus_tokens": int(
                total("numeric_consensus_token_count")
            ),
            "mean_apple_numeric_consensus_coverage": mean_non_null(
                "apple_numeric_consensus_coverage"
            ),
            "mean_ocr2_numeric_consensus_coverage": mean_non_null(
                "ocr2_numeric_consensus_coverage"
            ),
        },
        "cost": {
            "apple_total_inference_seconds": total(
                "apple_elapsed_seconds"
            ),
            "ocr2_total_inference_seconds": total("ocr2_elapsed_seconds"),
            "apple_mean_seconds_per_unique_image": (
                total("apple_elapsed_seconds") / len(ok) if ok else None
            ),
            "ocr2_mean_seconds_per_unique_image": (
                total("ocr2_elapsed_seconds") / len(ok) if ok else None
            ),
        },
        "interpretation_boundary": (
            "agreement is confidence evidence, not ground truth; "
            "candidate union is not hit rate"
        ),
    }
    _atomic_write_json(output_root / "fusion_summary.json", summary)
    _write_adjudication_template(output_root, occurrences, image_results)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def _write_adjudication_template(
    output_root: Path,
    occurrences: list[dict[str, Any]],
    image_results: list[dict[str, Any]],
) -> None:
    result_by_id = {
        result["sample"]["inference_id"]: result for result in image_results
    }
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()

    anchors = {"A04_P01", "A05_P01", "A09_P06"}
    first_pages = {
        min(
            (
                occurrence["occurrence_id"]
                for occurrence in occurrences
                if occurrence["source_root_id"] == root_id
                and occurrence["availability_status"] == "available"
            ),
            default="",
        )
        for root_id in {
            occurrence["source_root_id"] for occurrence in occurrences
        }
    }
    wanted = anchors | {item for item in first_pages if item}
    for occurrence in occurrences:
        if occurrence["occurrence_id"] not in wanted:
            continue
        if occurrence["inference_id"] in seen:
            continue
        fusion = result_by_id.get(occurrence["inference_id"])
        if fusion is None or fusion.get("status") != "ok":
            continue
        seen.add(occurrence["inference_id"])
        selected.append(
            {
                "occurrence_id": occurrence["occurrence_id"],
                "inference_id": occurrence["inference_id"],
                "document_id": occurrence["document_id"],
                "title": occurrence["title"],
                "page_number": occurrence["page_number"],
                "relative_path": occurrence["local_relative_path"],
                "selection_reason": (
                    "fixed_anchor"
                    if occurrence["occurrence_id"] in anchors
                    else "first_available_page_per_article"
                ),
                "objective_group_ratings": {
                    group: {
                        "applicable": None,
                        "apple": None,
                        "ocr2": None,
                        "fusion": None,
                        "notes": None,
                    }
                    for group in (
                        "title",
                        "explicit_body_text",
                        "legend",
                        "x_axis",
                        "y_axis",
                        "table",
                        "source_and_footer",
                    )
                },
                "rating_scale": [
                    "complete",
                    "partial",
                    "missing",
                    "false",
                    "not_applicable",
                ],
                "apple_true_positive_items": None,
                "apple_false_positive_items": None,
                "ocr2_added_true_positive_items": None,
                "ocr2_added_false_positive_items": None,
                "fusion_accepted_added_items": None,
                "fusion_rejected_false_items": None,
                "ocr2_adds_any_true_objective_information": None,
                "ocr2_adds_any_false_objective_information": None,
                "fusion_net_improvement": None,
                "notes": None,
                "adjudication_status": "pending",
            }
        )
    path = output_root / "adjudication_template.json"
    if not path.exists():
        _atomic_write_json(path, selected)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=["prepare", "apple", "ocr2", "fuse"],
    )
    parser.add_argument("--project-root", default=str(Path.cwd()))
    parser.add_argument("--corpus-root", default=str(DEFAULT_CORPUS_ROOT))
    parser.add_argument("--static-root", default=str(DEFAULT_STATIC_ROOT))
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT))
    parser.add_argument("--max-article-id", type=int, default=20)
    parser.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR))
    parser.add_argument("--compat-dir", default=str(DEFAULT_COMPAT_DIR))
    parser.add_argument(
        "--device",
        choices=["auto", "cuda", "mps", "cpu"],
        default="cpu",
    )
    parser.add_argument("--allow-invalid-mps", action="store_true")
    parser.add_argument("--max-new-tokens", type=int, default=1024)
    parser.add_argument("--match-threshold", type=float, default=0.72)
    parser.add_argument(
        "--compatibility-backend",
        choices=["official_cuda", "mps_patch", "cpu_patch"],
        default="cpu_patch",
    )
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--fail-fast", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.command == "prepare":
        prepare_manifest(args)
    elif args.command == "apple":
        run_apple(args)
    elif args.command == "ocr2":
        run_ocr2(args)
    elif args.command == "fuse":
        fuse_results(args)
    else:
        raise AssertionError(args.command)


if __name__ == "__main__":
    main()

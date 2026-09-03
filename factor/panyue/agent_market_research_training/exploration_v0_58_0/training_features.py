#!/usr/bin/env python3
"""MAC Article PIT 文本清洗、Qoder 八段标注与训练特征集构建。

边界：
- 正式运行只通过 MatrixAdapter 消费 ``mac_cn_doc_article_pit_text``，不读取 raw
  或 Web/canonical replay cache。
- 专业短语旧资产必须重新逐字锚定 matrix 原生正文；目标文档命中只作标签，
  历史检索由严格的 ``publish_ts < target_publish_ts`` 门控制。
- LLM 语义抽取只通过 qodercli；qodercli 禁用工具且不写项目文件。
- parquet 与元数据统一通过 CacheWriter 落入杂项 cache。
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.matrix import MatrixAdapter
from quant_core.runtime.cache_dir import resolve as resolve_cache_dir

try:
    from .codex_text_runtime import (
        CODEX_TEXT_INPUT_PROTOCOL,
        DEFAULT_TRAINING_LLM_EXECUTOR,
        DEFAULT_TRAINING_LLM_MODEL,
        DEFAULT_TRAINING_LLM_REASONING_EFFORT,
        invoke_codex_text,
    )
except ImportError:  # 允许从 exploration/ 目录直接执行 CLI。
    from codex_text_runtime import (
        CODEX_TEXT_INPUT_PROTOCOL,
        DEFAULT_TRAINING_LLM_EXECUTOR,
        DEFAULT_TRAINING_LLM_MODEL,
        DEFAULT_TRAINING_LLM_REASONING_EFFORT,
        invoke_codex_text,
    )

PROJECT_ROOT = Path(__file__).resolve().parents[4]
PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "report_feature_pack.v1.txt"
ARTICLE_MATRIX_NAME = "mac_cn_doc_article_pit_text"
DEFAULT_MATRIX_ROOT = PROJECT_ROOT / ".data" / "matrix"
DEFAULT_MATRIX_AS_OF = "2025-12-31 23:59:59.999999999"
DEFAULT_PHRASE_ROOT = resolve_cache_dir(
    "panyue", "agent", "market_research_training_phrases"
)
DEFAULT_OUTPUT_ROOT = resolve_cache_dir(
    "panyue", "corpus", "agent_market_research_training_features"
)

CLEANER_VERSION = "report_cleaner.v1"
TOKENIZER_VERSION = "aqh_zh_lexical.v1"
PHRASE_PROJECTION_VERSION = "article_native_phrase_pit.v1"
PROMPT_VERSION = "report_feature_pack.v1"
EXTRACTOR_VERSION = "codex_feature_extractor.v1"
FEATURE_SCHEMA_VERSION = "report_feature_pack.v1"
LABEL_SELECTOR_VERSION = "stratified_label_sample.v1"
FEATURE_REPLAY_SCHEMA_VERSION = "training_feature_replay.v2"

EXPECTED_SECTIONS = (
    "1_primary_request_and_intent",
    "2_key_market_concepts_and_regime",
    "3_reference_data_and_evidence",
    "4_core_conflicts",
    "5_causal_logic_and_problem_solving",
    "6_conclusions_and_market_mapping",
    "7_errors_revisions_invalidations_pending",
    "8_current_state_provenance_handoff",
)

TOKEN_RE = re.compile(
    r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]"
    r"|[A-Za-z0-9]+(?:[._%/+:-][A-Za-z0-9]+)*"
    r"|[^\s]",
    flags=re.UNICODE,
)
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
REPORT_TYPE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("annual_outlook", re.compile(r"年度|年报|全年|展望")),
    ("quarterly_outlook", re.compile(r"季度|一季|二季|三季|四季|Q[1-4]")),
    ("market_review", re.compile(r"复盘|回顾|周报|月报|日报|市场表现")),
    ("research_topic", re.compile(r"专题|深度|研究|框架")),
)
DATA_DENSITY_RE = re.compile(
    r"\d+(?:\.\d+)?%?"
    r"|同比|环比|分位|估值|利率|收益率|成交额|换手率|库存|产量|销量|利润|营收|价格"
)
LOGIC_DENSITY_RE = re.compile(
    r"因为|由于|因此|从而|导致|驱动|传导|约束|核心矛盾|但是|然而|如果|则|失效|反转|验证|反证"
)


@dataclass(frozen=True)
class PipelineConfig:
    atomic_span_tokens: int = 20
    chunk_tokens_min: int = 200
    chunk_tokens_max: int = 500
    chunk_overlap_tokens: int = 30
    minimum_document_tokens: int = 80
    near_dedup_hamming: int = 3
    min_prior_years: int = 3


@dataclass(frozen=True)
class QoderConfig:
    executable: str = DEFAULT_TRAINING_LLM_EXECUTOR
    model: str = DEFAULT_TRAINING_LLM_MODEL
    reasoning_effort: str = DEFAULT_TRAINING_LLM_REASONING_EFFORT
    max_output_tokens: int = 16_384
    timeout_seconds: int = 600
    attempts: int = 2
    workers: int = 4


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _stable_id(*parts: Any, length: int = 24) -> str:
    payload = "|".join("" if part is None else str(part) for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:length]


def _clean_scalar(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if hasattr(value, "item"):
        try:
            return value.item()
        except (TypeError, ValueError):
            pass
    return value


def normalize_text(value: Any) -> str:
    """做语义保守的文本规范化，不摘要、不改写数字或结论。"""
    raw = _clean_scalar(value)
    if raw is None:
        return ""
    text = unicodedata.normalize("NFKC", str(raw))
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    text = CONTROL_RE.sub("", text)
    lines = [re.sub(r"[ \t\f\v]+", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def read_article_matrix(
    *,
    matrix_root: Path = DEFAULT_MATRIX_ROOT,
    matrix_name: str = ARTICLE_MATRIX_NAME,
    matrix_as_of: str = DEFAULT_MATRIX_AS_OF,
) -> pd.DataFrame:
    """通过 MatrixAdapter 读取并验证 Article PIT 长表。"""
    adapter = MatrixAdapter(matrix_root=matrix_root, code_style="wind")
    try:
        frame = adapter.get_matrix(
            matrix_name,
            T=matrix_as_of,
            keep_ann=True,
            warn_stale=False,
        )
    finally:
        adapter.close()
    if frame.index.names != ["ann_date", "biz_date", "document_id"]:
        raise ValueError(
            f"{matrix_name} 索引应为 "
            "(ann_date,biz_date,document_id)，实际为 "
            f"{list(frame.index.names)}"
        )
    if not frame.index.is_unique:
        raise ValueError(f"{matrix_name} 完整 PIT 索引不唯一")
    required = {
        "source_root_id",
        "title",
        "subtitle",
        "uploader",
        "publish_ts",
        "content_text",
        "canonical_content_hash",
        "has_text",
        "is_text_trainable",
        "text_source_policy",
        "unresolved_ref_count",
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{matrix_name} 缺字段: {sorted(missing)}")

    documents = frame.reset_index()
    ann_date = pd.to_datetime(documents["ann_date"], errors="coerce")
    biz_date = pd.to_datetime(documents["biz_date"], errors="coerce")
    publish_ts = pd.to_datetime(documents["publish_ts"], errors="coerce")
    if ann_date.isna().any() or biz_date.isna().any() or publish_ts.isna().any():
        raise ValueError(f"{matrix_name} 存在不可解析的 PIT 时间")
    if not ann_date.equals(biz_date) or not ann_date.equals(publish_ts):
        mismatch = documents.loc[
            ann_date.ne(biz_date) | ann_date.ne(publish_ts),
            ["document_id", "ann_date", "biz_date", "publish_ts"],
        ]
        raise ValueError(
            f"{matrix_name} 违反 ann_date=biz_date=publish_ts: "
            f"{mismatch.head(5).to_dict(orient='records')}"
        )
    if documents["document_id"].astype(str).duplicated().any():
        raise ValueError(f"{matrix_name} document_id 不唯一")
    if not documents["text_source_policy"].eq("oracle_text_graph_only_v1").all():
        policies = sorted(set(documents["text_source_policy"].astype(str)))
        raise ValueError(f"{matrix_name} 出现非原生文本策略: {policies}")

    documents["document_type"] = "word"
    documents["content_hash"] = documents["canonical_content_hash"].fillna("").astype(str)
    documents["matrix_name"] = matrix_name
    documents["matrix_as_of"] = matrix_as_of
    return documents


def lexical_tokens(text: str) -> list[Token]:
    return [Token(match.group(0), match.start(), match.end()) for match in TOKEN_RE.finditer(text)]


def infer_report_types(title: str, document_type: str) -> list[str]:
    labels = [name for name, pattern in REPORT_TYPE_RULES if pattern.search(title)]
    if not labels:
        labels.append("presentation" if document_type == "ppt" else "article")
    return labels


def _safe_payload(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    text = normalize_text(value)
    if not text:
        return {}
    try:
        loaded = json.loads(text)
    except json.JSONDecodeError:
        return {"raw": text}
    return loaded if isinstance(loaded, dict) else {"value": loaded}


def _chart_text(row: Mapping[str, Any]) -> str:
    title = normalize_text(row.get("title")) or "未命名图表"
    payload = _safe_payload(row.get("payload_json"))
    return f"### 图表：{title}\n\n```json\n{_json(payload)}\n```"


def _block_text(row: Mapping[str, Any]) -> tuple[str, str]:
    block_type = normalize_text(row.get("block_type"))
    title = normalize_text(row.get("title"))
    plain = normalize_text(row.get("text_plain"))
    if block_type == "heading":
        heading = title or plain
        return (f"## {heading}" if heading else "", "heading")
    if block_type in {"chart", "chart_custom"}:
        return _chart_text(row), "chart"
    if block_type in {"text", "body_html", "body_html_enrichment"}:
        return plain, "paragraph"
    if plain:
        return plain, "mixed"
    return "", block_type or "unknown"


def _frontmatter(document: Mapping[str, Any], clean_hash: str, report_types: list[str]) -> str:
    data = {
        "schema_version": "report_document.v1",
        "doc_id": document["document_id"],
        "title": normalize_text(document.get("title")),
        "publish_ts": _clean_scalar(document.get("publish_ts")),
        "report_type": report_types,
        "authors": [normalize_text(document.get("uploader"))]
        if normalize_text(document.get("uploader"))
        else [],
        "institution": None,
        "source": "mkt_mac",
        "source_record_id": document.get("source_root_id"),
        "content_hash": clean_hash,
        "language": "zh-CN",
    }
    return f"---\nreport_document_json: {_json(data)}\n---"


def _segment_rows(
    document: Mapping[str, Any], block_rows: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    title = normalize_text(document.get("title"))
    subtitle = normalize_text(document.get("subtitle"))
    segments: list[dict[str, Any]] = []
    if title:
        segments.append(
            {
                "block_id": f"{document['document_id']}:title",
                "order_path": "-000002",
                "chunk_type": "heading",
                "section_path": [title],
                "text": f"# {title}",
            }
        )
    if subtitle:
        segments.append(
            {
                "block_id": f"{document['document_id']}:subtitle",
                "order_path": "-000001",
                "chunk_type": "heading",
                "section_path": [title, subtitle],
                "text": f"## {subtitle}",
            }
        )
    section_path = [title] if title else []
    if not block_rows:
        content = normalize_text(document.get("content_text"))
        if content:
            segments.append(
                {
                    "block_id": f"{document['document_id']}:content",
                    "order_path": "000000",
                    "chunk_type": "paragraph",
                    "section_path": list(section_path),
                    "text": content,
                }
            )
        return segments
    for row in sorted(
        block_rows,
        key=lambda item: (
            normalize_text(item.get("order_path")),
            normalize_text(item.get("block_id")),
        ),
    ):
        text, chunk_type = _block_text(row)
        if not text:
            continue
        if chunk_type == "heading":
            heading = normalize_text(row.get("title")) or normalize_text(row.get("text_plain"))
            if heading:
                section_path = ([title] if title else []) + [heading]
        segments.append(
            {
                "block_id": normalize_text(row.get("block_id")),
                "order_path": normalize_text(row.get("order_path")),
                "chunk_type": chunk_type,
                "section_path": list(section_path),
                "text": text,
            }
        )
    return segments


def _make_spans(
    document_id: str,
    segments: list[dict[str, Any]],
    atomic_span_tokens: int,
) -> tuple[list[dict[str, Any]], str]:
    spans: list[dict[str, Any]] = []
    text_parts: list[str] = []
    doc_char_cursor = 0
    doc_token_cursor = 0
    for segment in segments:
        text = segment["text"]
        tokens = lexical_tokens(text)
        segment["token_start"] = doc_token_cursor
        segment["token_end"] = doc_token_cursor + len(tokens)
        segment["char_start"] = doc_char_cursor
        segment["char_end"] = doc_char_cursor + len(text)
        segment["span_ids"] = []
        for offset in range(0, len(tokens), atomic_span_tokens):
            token_slice = tokens[offset : offset + atomic_span_tokens]
            if not token_slice:
                continue
            local_start = token_slice[0].start
            local_end = token_slice[-1].end
            span_id = f"span_{_stable_id(document_id, segment['block_id'], offset)}"
            segment["span_ids"].append(span_id)
            spans.append(
                {
                    "span_id": span_id,
                    "document_id": document_id,
                    "block_id": segment["block_id"],
                    "section_path_json": _json(segment["section_path"]),
                    "token_start": doc_token_cursor + offset,
                    "token_end": doc_token_cursor + offset + len(token_slice),
                    "char_start": doc_char_cursor + local_start,
                    "char_end": doc_char_cursor + local_end,
                    "text": text[local_start:local_end],
                    "content_hash": hashlib.sha256(
                        text[local_start:local_end].encode("utf-8")
                    ).hexdigest(),
                    "tokenizer_version": TOKENIZER_VERSION,
                }
            )
        text_parts.append(text)
        doc_char_cursor += len(text) + 2
        doc_token_cursor += len(tokens)
    return spans, "\n\n".join(text_parts)


def _chunk_row(
    document: Mapping[str, Any],
    pieces: Sequence[Mapping[str, Any]],
    ordinal: int,
    *,
    text_override: str | None = None,
    token_start: int | None = None,
    token_end: int | None = None,
    span_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    text = text_override if text_override is not None else "\n\n".join(
        str(piece["text"]) for piece in pieces
    )
    first = pieces[0]
    last = pieces[-1]
    start = int(first["token_start"]) if token_start is None else token_start
    end = int(last["token_end"]) if token_end is None else token_end
    effective_span_ids = (
        list(span_ids)
        if span_ids is not None
        else [span_id for piece in pieces for span_id in piece["span_ids"]]
    )
    title = normalize_text(document.get("title"))
    section_path = list(first["section_path"])
    context_prefix = " > ".join(item for item in [title, *section_path] if item)
    chunk_id = f"chunk_{_stable_id(document['document_id'], ordinal, start, end, text)}"
    chunk_types = {str(piece["chunk_type"]) for piece in pieces}
    return {
        "chunk_id": chunk_id,
        "document_id": document["document_id"],
        "section_path_json": _json(section_path),
        "chunk_type": next(iter(chunk_types)) if len(chunk_types) == 1 else "mixed",
        "token_start": start,
        "token_end": end,
        "token_count": end - start,
        "text": text,
        "context_prefix": context_prefix,
        "atomic_span_ids_json": _json(effective_span_ids),
        "publish_ts": _clean_scalar(document.get("publish_ts")),
        "content_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "tokenizer_version": TOKENIZER_VERSION,
        "embedding_model_version": "pending",
    }


def _make_chunks(
    document: Mapping[str, Any],
    segments: list[dict[str, Any]],
    config: PipelineConfig,
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    pending_tokens = 0

    def flush() -> None:
        nonlocal pending, pending_tokens
        if pending:
            chunks.append(_chunk_row(document, pending, len(chunks)))
        pending = []
        pending_tokens = 0

    for segment in segments:
        count = int(segment["token_end"]) - int(segment["token_start"])
        if count > config.chunk_tokens_max:
            flush()
            tokens = lexical_tokens(str(segment["text"]))
            step = config.chunk_tokens_max - config.chunk_overlap_tokens
            for offset in range(0, len(tokens), step):
                token_slice = tokens[offset : offset + config.chunk_tokens_max]
                if not token_slice:
                    break
                local_start = token_slice[0].start
                local_end = token_slice[-1].end
                global_start = int(segment["token_start"]) + offset
                global_end = global_start + len(token_slice)
                overlapping = [
                    str(span["span_id"])
                    for span in segment.get("_span_records", [])
                    if int(span["token_start"]) < global_end
                    and int(span["token_end"]) > global_start
                ]
                chunks.append(
                    _chunk_row(
                        document,
                        [segment],
                        len(chunks),
                        text_override=str(segment["text"])[local_start:local_end],
                        token_start=global_start,
                        token_end=global_end,
                        span_ids=overlapping or segment["span_ids"],
                    )
                )
                if global_end >= int(segment["token_end"]):
                    break
            continue
        if pending and pending_tokens + count > config.chunk_tokens_max:
            flush()
        pending.append(segment)
        pending_tokens += count
        if pending_tokens >= config.chunk_tokens_min:
            flush()
    flush()
    return chunks


def _simhash64(text: str) -> int:
    tokens = [token.text.casefold() for token in lexical_tokens(text)]
    if not tokens:
        return 0
    features = tokens if len(tokens) < 3 else [
        "\u241f".join(tokens[index : index + 3]) for index in range(len(tokens) - 2)
    ]
    counts = Counter(features)
    vector = [0] * 64
    for feature, weight in counts.items():
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        bits = int.from_bytes(digest, "big")
        for bit in range(64):
            vector[bit] += weight if bits & (1 << bit) else -weight
    result = 0
    for bit, value in enumerate(vector):
        if value >= 0:
            result |= 1 << bit
    return result


class _UnionFind:
    def __init__(self, values: Iterable[str]) -> None:
        self.parent = {value: value for value in values}

    def find(self, value: str) -> str:
        root = value
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[value] != value:
            parent = self.parent[value]
            self.parent[value] = root
            value = parent
        return root

    def union(self, left: str, right: str) -> None:
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root != right_root:
            self.parent[max(left_root, right_root)] = min(left_root, right_root)


def build_dedup_clusters(
    originals: pd.DataFrame, *, hamming_threshold: int
) -> pd.DataFrame:
    if originals.empty:
        return pd.DataFrame(
            columns=[
                "document_id",
                "exact_cluster_id",
                "near_cluster_id",
                "canonical_document_id",
                "is_exact_duplicate",
                "is_near_duplicate_candidate",
                "simhash64",
            ]
        )
    ids = originals["document_id"].astype(str).tolist()
    exact_union = _UnionFind(ids)
    near_union = _UnionFind(ids)
    by_hash: dict[str, list[str]] = defaultdict(list)
    simhash_by_id: dict[str, int] = {}
    for row in originals.to_dict(orient="records"):
        document_id = str(row["document_id"])
        by_hash[str(row["clean_content_hash"])].append(document_id)
        simhash_by_id[document_id] = int(str(row["simhash64"]), 16)
    for members in by_hash.values():
        for member in members[1:]:
            exact_union.union(members[0], member)
            near_union.union(members[0], member)

    buckets: dict[tuple[int, int], list[str]] = defaultdict(list)
    representatives = [sorted(members)[0] for members in by_hash.values()]
    token_counts = originals.set_index("document_id")["token_count"].to_dict()
    for document_id in representatives:
        value = simhash_by_id[document_id]
        if int(token_counts.get(document_id, 0)) < 20:
            continue
        for band in range(4):
            buckets[(band, (value >> (band * 16)) & 0xFFFF)].append(document_id)
    seen_pairs: set[tuple[str, str]] = set()
    for members in buckets.values():
        for left_index, left in enumerate(members):
            for right in members[left_index + 1 :]:
                pair = tuple(sorted((left, right)))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                distance = (simhash_by_id[left] ^ simhash_by_id[right]).bit_count()
                if distance <= hamming_threshold:
                    near_union.union(left, right)

    exact_members: dict[str, list[str]] = defaultdict(list)
    near_members: dict[str, list[str]] = defaultdict(list)
    for document_id in ids:
        exact_members[exact_union.find(document_id)].append(document_id)
        near_members[near_union.find(document_id)].append(document_id)

    rows: list[dict[str, Any]] = []
    for document_id in ids:
        exact_group = sorted(exact_members[exact_union.find(document_id)])
        near_group = sorted(near_members[near_union.find(document_id)])
        rows.append(
            {
                "document_id": document_id,
                "exact_cluster_id": f"exact_{_stable_id(*exact_group)}",
                "near_cluster_id": f"near_{_stable_id(*near_group)}",
                "canonical_document_id": near_group[0],
                "is_exact_duplicate": len(exact_group) > 1,
                "is_near_duplicate_candidate": len(near_group) > 1,
                "simhash64": f"{simhash_by_id[document_id]:016x}",
            }
        )
    return pd.DataFrame(rows)


def prepare_corpus(
    documents: pd.DataFrame,
    blocks: pd.DataFrame,
    *,
    config: PipelineConfig,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    required_documents = {
        "document_id",
        "document_type",
        "source_root_id",
        "title",
        "publish_ts",
    }
    required_blocks = {
        "block_id",
        "document_id",
        "order_path",
        "block_type",
        "text_plain",
        "payload_json",
    }
    missing_documents = required_documents - set(documents.columns)
    missing_blocks = required_blocks - set(blocks.columns)
    if missing_documents:
        raise ValueError(f"Article matrix 文档视图缺字段: {sorted(missing_documents)}")
    if missing_blocks:
        raise ValueError(f"内存 block 视图缺字段: {sorted(missing_blocks)}")
    if documents["document_id"].astype(str).duplicated().any():
        duplicates = documents.loc[
            documents["document_id"].astype(str).duplicated(keep=False), "document_id"
        ].astype(str)
        raise ValueError(f"Article matrix document_id 重复: {sorted(set(duplicates))[:10]}")

    block_groups = {
        str(document_id): frame.to_dict(orient="records")
        for document_id, frame in blocks.groupby("document_id", dropna=False)
    }
    original_rows: list[dict[str, Any]] = []
    span_rows: list[dict[str, Any]] = []
    chunk_rows: list[dict[str, Any]] = []
    audit_rows: list[dict[str, Any]] = []

    for document in documents.to_dict(orient="records"):
        document_id = str(document["document_id"])
        segments = _segment_rows(document, block_groups.get(document_id, []))
        document_spans, clean_text = _make_spans(
            document_id, segments, config.atomic_span_tokens
        )
        spans_by_block: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for span in document_spans:
            spans_by_block[str(span["block_id"])].append(span)
        for segment in segments:
            segment["_span_records"] = spans_by_block.get(str(segment["block_id"]), [])
        clean_hash = hashlib.sha256(clean_text.encode("utf-8")).hexdigest()
        document_type = normalize_text(document.get("document_type"))
        title = normalize_text(document.get("title"))
        report_types = infer_report_types(title, document_type)
        token_count = len(lexical_tokens(clean_text))
        has_text = (
            bool(normalize_text(document.get("content_text")))
            if "content_text" in document
            else bool(clean_text)
        )
        flags: list[str] = []
        if not has_text:
            flags.append("empty_document")
        if token_count < config.minimum_document_tokens:
            flags.append("short_document")
        if any(segment["chunk_type"] == "chart" for segment in segments):
            flags.append("chart_payload_not_rendered")
        unresolved_count = pd.to_numeric(
            document.get("unresolved_ref_count"), errors="coerce"
        )
        if pd.notna(unresolved_count) and float(unresolved_count) > 0:
            flags.append("upstream_unresolved_refs")
        block_decode_statuses = {
            normalize_text(row.get("decode_status"))
            for row in block_groups.get(document_id, [])
            if normalize_text(row.get("decode_status"))
        }
        if block_decode_statuses - {"ok", "raw_html", "empty"}:
            flags.append("text_decode_issue")
        publish_ts = pd.to_datetime(document.get("publish_ts"), errors="coerce", utc=True)
        if pd.isna(publish_ts):
            flags.append("missing_publish_ts")
            publish_iso = None
            publish_year = None
        else:
            publish_iso = publish_ts.isoformat()
            publish_year = int(publish_ts.year)
        markdown = "\n\n".join(
            [
                _frontmatter(document, clean_hash, report_types),
                clean_text,
            ]
        ).strip()
        original_rows.append(
            {
                "document_id": document_id,
                "document_type": document_type,
                "source_root_id": normalize_text(document.get("source_root_id")),
                "title": title,
                "subtitle": normalize_text(document.get("subtitle")),
                "uploader": normalize_text(document.get("uploader")),
                "publish_ts": publish_iso,
                "publish_year": publish_year,
                "report_types_json": _json(report_types),
                "source_content_hash": normalize_text(document.get("content_hash")),
                "source_matrix": normalize_text(document.get("matrix_name")),
                "source_matrix_as_of": normalize_text(document.get("matrix_as_of")),
                "ann_date": _clean_scalar(document.get("ann_date")),
                "biz_date": _clean_scalar(document.get("biz_date")),
                "text_source_policy": normalize_text(
                    document.get("text_source_policy")
                ),
                "has_text": has_text,
                "is_text_trainable": bool(
                    _clean_scalar(document.get("is_text_trainable"))
                    if "is_text_trainable" in document
                    else has_text
                ),
                "clean_content_hash": clean_hash,
                "clean_text": clean_text,
                "markdown": markdown,
                "token_count": token_count,
                "char_count": len(clean_text),
                "block_count": len(segments),
                "simhash64": f"{_simhash64(clean_text):016x}",
                "quality_status": "review" if flags else "ready",
                "quality_flags_json": _json(flags),
                "cleaner_version": CLEANER_VERSION,
                "tokenizer_version": TOKENIZER_VERSION,
            }
        )
        span_rows.extend(document_spans)
        chunk_rows.extend(_make_chunks(document, segments, config))
        for flag in flags:
            severity = "error" if flag in {"empty_document", "missing_publish_ts"} else "warning"
            audit_rows.append(
                {
                    "severity": severity,
                    "stage": "prepare",
                    "event_type": flag,
                    "document_id": document_id,
                    "detail": f"token_count={token_count}",
                }
            )

    originals = pd.DataFrame(original_rows)
    spans = pd.DataFrame(span_rows)
    chunks = pd.DataFrame(chunk_rows)
    dedup = build_dedup_clusters(
        originals, hamming_threshold=config.near_dedup_hamming
    )
    if not dedup.empty:
        originals = originals.merge(dedup, on=["document_id", "simhash64"], how="left")
        for row in dedup.to_dict(orient="records"):
            if row["is_exact_duplicate"]:
                audit_rows.append(
                    {
                        "severity": "warning",
                        "stage": "prepare",
                        "event_type": "exact_duplicate",
                        "document_id": row["document_id"],
                        "detail": row["exact_cluster_id"],
                    }
                )
            elif row["is_near_duplicate_candidate"]:
                audit_rows.append(
                    {
                        "severity": "info",
                        "stage": "prepare",
                        "event_type": "near_duplicate_candidate",
                        "document_id": row["document_id"],
                        "detail": row["near_cluster_id"],
                    }
                )
    audit = pd.DataFrame(
        audit_rows,
        columns=["severity", "stage", "event_type", "document_id", "detail"],
    )
    return originals, spans, chunks, dedup, audit


PHRASE_OCCURRENCE_COLUMNS = [
    "occurrence_id",
    "phrase_id",
    "document_id",
    "ann_date",
    "biz_date",
    "publish_ts",
    "surface_text",
    "normalized_phrase",
    "category",
    "confidence",
    "candidate_source",
    "matrix_char_start",
    "matrix_char_end",
    "clean_char_start",
    "clean_char_end",
    "source_span_ids_json",
    "evidence_context",
    "asset_decision_label",
    "phrase_type_label",
    "canonical_occurrence_id",
    "is_canonical_occurrence",
    "context_role",
    "matrix_content_hash",
    "projection_version",
]

PHRASE_ASSET_COLUMNS = [
    "phrase_id",
    "phrase_key",
    "sense_id",
    "normalized_phrase_audit",
    "pit_normalized_phrase",
    "surface_forms_json",
    "categories_predicted_json",
    "full_corpus_asset_decision",
    "pit_asset_decision",
    "phrase_type",
    "score_total",
    "source_occurrence_count",
    "native_source_occurrence_count",
    "all_source_occurrences_native",
    "missing_source_occurrence_ids_json",
    "first_native_seen_ts",
    "available_after_ts",
    "semantic_context_eligible",
    "cold_start_eligible",
    "borderline_review_only",
    "meaning_in_context",
    "use_when",
    "do_not_use_when",
    "inference",
    "visibility_rule",
    "projection_version",
]

PHRASE_AUDIT_COLUMNS = [
    "severity",
    "stage",
    "event_type",
    "document_id",
    "detail",
]


def _json_string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    text = normalize_text(value)
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed if str(item)]


def _find_exact_surface(text: str, surface: str, hint: int) -> int:
    if hint >= 0 and text[hint : hint + len(surface)] == surface:
        return hint
    offsets: list[int] = []
    cursor = text.find(surface)
    while cursor >= 0:
        offsets.append(cursor)
        cursor = text.find(surface, cursor + 1)
    if not offsets:
        return -1
    if hint < 0:
        return offsets[0]
    return min(offsets, key=lambda value: (abs(value - hint), value))


def _load_phrase_tables(phrase_root: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    occurrence_path = phrase_root / "candidate_occurrence_augmented.parquet"
    asset_path = phrase_root / "professional_phrase_assets.parquet"
    if not occurrence_path.exists() or not asset_path.exists():
        raise FileNotFoundError(
            "专业短语 PIT 投影缺少 candidate_occurrence_augmented.parquet 或 "
            f"professional_phrase_assets.parquet: {phrase_root}"
        )
    occurrences = pd.read_parquet(occurrence_path)
    assets = pd.read_parquet(asset_path)
    required_occurrence = {
        "occurrence_id",
        "document_id",
        "surface_text",
        "normalized_phrase",
        "category",
        "confidence",
        "publish_ts",
        "surface_start",
        "candidate_source",
    }
    required_asset = {
        "phrase_id",
        "phrase_key",
        "sense_id",
        "normalized_phrase",
        "surface_forms_json",
        "categories_predicted_json",
        "source_occurrence_ids_json",
        "phrase_type",
        "score_total",
        "asset_decision",
        "meaning_in_context",
        "use_when",
        "do_not_use_when",
        "inference",
    }
    if missing := required_occurrence - set(occurrences.columns):
        raise ValueError(f"专业短语 occurrence 缺字段: {sorted(missing)}")
    if missing := required_asset - set(assets.columns):
        raise ValueError(f"专业短语 asset 缺字段: {sorted(missing)}")
    if occurrences["occurrence_id"].astype(str).duplicated().any():
        raise ValueError("专业短语 occurrence_id 重复")
    if assets["phrase_id"].astype(str).duplicated().any():
        raise ValueError("专业短语 phrase_id 重复")
    return occurrences, assets


def project_phrase_features(
    *,
    matrix_documents: pd.DataFrame,
    originals: pd.DataFrame,
    spans: pd.DataFrame,
    phrase_root: Path = DEFAULT_PHRASE_ROOT,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """把旧短语资产重新锚定到当前 Article 原生文本，并构造 PIT 可见性字段。"""
    occurrences, assets = _load_phrase_tables(phrase_root)
    matrix_by_id = {
        str(row["document_id"]): row
        for row in matrix_documents.to_dict(orient="records")
    }
    originals_by_id = {
        str(row["document_id"]): row for row in originals.to_dict(orient="records")
    }
    spans_by_id = {
        str(document_id): frame.to_dict(orient="records")
        for document_id, frame in spans.groupby("document_id", dropna=False)
    }
    assets_by_id = {
        str(row["phrase_id"]): row for row in assets.to_dict(orient="records")
    }
    occurrence_to_phrase_ids: dict[str, list[str]] = defaultdict(list)
    source_ids_by_phrase: dict[str, list[str]] = {}
    for asset in assets.to_dict(orient="records"):
        phrase_id = str(asset["phrase_id"])
        source_ids = sorted(set(_json_string_list(asset["source_occurrence_ids_json"])))
        source_ids_by_phrase[phrase_id] = source_ids
        for occurrence_id in source_ids:
            occurrence_to_phrase_ids[occurrence_id].append(phrase_id)

    projected_rows: list[dict[str, Any]] = []
    audit_rows: list[dict[str, Any]] = []
    valid_publish_by_occurrence: dict[str, pd.Timestamp] = {}
    for occurrence in occurrences.sort_values(
        ["document_id", "publish_ts", "occurrence_id"], kind="stable"
    ).to_dict(orient="records"):
        occurrence_id = str(occurrence["occurrence_id"])
        document_id = str(occurrence["document_id"])
        matrix_document = matrix_by_id.get(document_id)
        if matrix_document is None:
            audit_rows.append(
                {
                    "severity": "info",
                    "stage": "phrase_projection",
                    "event_type": "non_article_or_outside_snapshot",
                    "document_id": document_id,
                    "detail": occurrence_id,
                }
            )
            continue
        phrase_ids = sorted(set(occurrence_to_phrase_ids.get(occurrence_id, [])))
        if len(phrase_ids) != 1:
            audit_rows.append(
                {
                    "severity": "warning",
                    "stage": "phrase_projection",
                    "event_type": (
                        "occurrence_without_asset"
                        if not phrase_ids
                        else "occurrence_mapped_to_multiple_assets"
                    ),
                    "document_id": document_id,
                    "detail": f"{occurrence_id}:{phrase_ids}",
                }
            )
            continue
        phrase_id = phrase_ids[0]
        asset = assets_by_id[phrase_id]
        surface_value = _clean_scalar(occurrence.get("surface_text"))
        surface = "" if surface_value is None else str(surface_value).strip()
        if not surface:
            audit_rows.append(
                {
                    "severity": "warning",
                    "stage": "phrase_projection",
                    "event_type": "empty_surface_text",
                    "document_id": document_id,
                    "detail": occurrence_id,
                }
            )
            continue

        matrix_publish_ts = pd.to_datetime(
            matrix_document.get("publish_ts"), errors="coerce"
        )
        occurrence_publish_ts = pd.to_datetime(
            occurrence.get("publish_ts"), errors="coerce"
        )
        if (
            pd.isna(matrix_publish_ts)
            or pd.isna(occurrence_publish_ts)
            or matrix_publish_ts != occurrence_publish_ts
        ):
            audit_rows.append(
                {
                    "severity": "error",
                    "stage": "phrase_projection",
                    "event_type": "publish_ts_mismatch",
                    "document_id": document_id,
                    "detail": (
                        f"{occurrence_id}: occurrence={occurrence_publish_ts}, "
                        f"matrix={matrix_publish_ts}"
                    ),
                }
            )
            continue

        matrix_content_value = _clean_scalar(matrix_document.get("content_text"))
        matrix_content = (
            "" if matrix_content_value is None else str(matrix_content_value)
        )
        hint_value = pd.to_numeric(occurrence.get("surface_start"), errors="coerce")
        hint = int(hint_value) if pd.notna(hint_value) else -1
        matrix_start = _find_exact_surface(matrix_content, surface, hint)
        if matrix_start < 0:
            audit_rows.append(
                {
                    "severity": "warning",
                    "stage": "phrase_projection",
                    "event_type": "surface_not_in_matrix_native_text",
                    "document_id": document_id,
                    "detail": f"{occurrence_id}:{surface}",
                }
            )
            continue

        original = originals_by_id[document_id]
        clean_text = str(original["clean_text"])
        normalized_content = normalize_text(matrix_content)
        normalized_surface = normalize_text(surface)
        normalized_hint = _find_exact_surface(
            normalized_content, normalized_surface, matrix_start
        )
        content_base = clean_text.find(normalized_content)
        clean_start = (
            content_base + normalized_hint
            if content_base >= 0 and normalized_hint >= 0
            else _find_exact_surface(clean_text, normalized_surface, matrix_start)
        )
        if clean_start < 0:
            audit_rows.append(
                {
                    "severity": "error",
                    "stage": "phrase_projection",
                    "event_type": "surface_not_in_clean_text",
                    "document_id": document_id,
                    "detail": f"{occurrence_id}:{surface}",
                }
            )
            continue
        clean_end = clean_start + len(normalized_surface)
        source_span_ids = [
            str(span["span_id"])
            for span in spans_by_id.get(document_id, [])
            if int(span["char_start"]) < clean_end
            and int(span["char_end"]) > clean_start
        ]
        if not source_span_ids:
            audit_rows.append(
                {
                    "severity": "error",
                    "stage": "phrase_projection",
                    "event_type": "surface_without_source_span",
                    "document_id": document_id,
                    "detail": f"{occurrence_id}:{clean_start}-{clean_end}",
                }
            )
            continue

        context_start = max(0, matrix_start - 240)
        context_end = min(len(matrix_content), matrix_start + len(surface) + 240)
        valid_publish_by_occurrence[occurrence_id] = pd.Timestamp(matrix_publish_ts)
        projected_rows.append(
            {
                "occurrence_id": occurrence_id,
                "phrase_id": phrase_id,
                "document_id": document_id,
                "ann_date": pd.Timestamp(matrix_document["ann_date"]).isoformat(),
                "biz_date": pd.Timestamp(matrix_document["biz_date"]).isoformat(),
                "publish_ts": pd.Timestamp(matrix_publish_ts).isoformat(),
                "surface_text": surface,
                "normalized_phrase": normalize_text(
                    occurrence.get("normalized_phrase")
                ),
                "category": normalize_text(occurrence.get("category")),
                "confidence": pd.to_numeric(
                    occurrence.get("confidence"), errors="coerce"
                ),
                "candidate_source": normalize_text(
                    occurrence.get("candidate_source")
                ),
                "matrix_char_start": matrix_start,
                "matrix_char_end": matrix_start + len(surface),
                "clean_char_start": clean_start,
                "clean_char_end": clean_end,
                "source_span_ids_json": _json(source_span_ids),
                "evidence_context": matrix_content[context_start:context_end],
                "asset_decision_label": normalize_text(
                    asset.get("asset_decision")
                ),
                "phrase_type_label": normalize_text(asset.get("phrase_type")),
                "canonical_occurrence_id": "",
                "is_canonical_occurrence": False,
                "context_role": "target_label_or_strict_prior_retrieval",
                "matrix_content_hash": normalize_text(
                    matrix_document.get("canonical_content_hash")
                ),
                "projection_version": PHRASE_PROJECTION_VERSION,
            }
        )

    projected = pd.DataFrame(projected_rows, columns=PHRASE_OCCURRENCE_COLUMNS)
    if not projected.empty:
        priority = projected["candidate_source"].map(
            {"llm_extractor": 0, "seed_dictionary": 1}
        ).fillna(2)
        projected = (
            projected.assign(
                _source_priority=priority,
                _confidence_sort=pd.to_numeric(
                    projected["confidence"], errors="coerce"
                ).fillna(-1.0),
            )
            .sort_values(
                [
                    "document_id",
                    "phrase_id",
                    "matrix_char_start",
                    "matrix_char_end",
                    "_source_priority",
                    "_confidence_sort",
                    "occurrence_id",
                ],
                ascending=[True, True, True, True, True, False, True],
                kind="stable",
            )
            .reset_index(drop=True)
        )
        group_columns = [
            "document_id",
            "phrase_id",
            "matrix_char_start",
            "matrix_char_end",
        ]
        projected["canonical_occurrence_id"] = projected.groupby(
            group_columns, sort=False
        )["occurrence_id"].transform("first")
        projected["is_canonical_occurrence"] = projected["occurrence_id"].eq(
            projected["canonical_occurrence_id"]
        )
        projected = projected.drop(
            columns=["_source_priority", "_confidence_sort"]
        )[PHRASE_OCCURRENCE_COLUMNS]

    asset_rows: list[dict[str, Any]] = []
    for asset in assets.sort_values("phrase_id", kind="stable").to_dict(
        orient="records"
    ):
        phrase_id = str(asset["phrase_id"])
        source_ids = source_ids_by_phrase[phrase_id]
        native_ids = [
            occurrence_id
            for occurrence_id in source_ids
            if occurrence_id in valid_publish_by_occurrence
        ]
        missing_ids = sorted(set(source_ids) - set(native_ids))
        all_native = bool(source_ids) and not missing_ids
        native_times = [
            valid_publish_by_occurrence[occurrence_id] for occurrence_id in native_ids
        ]
        first_native = min(native_times).isoformat() if native_times else ""
        available_after = max(native_times).isoformat() if all_native else ""
        decision = normalize_text(asset.get("asset_decision"))
        accepted = decision.startswith("accepted_")
        borderline = decision.startswith("borderline_")
        semantic_eligible = all_native and (accepted or borderline)
        asset_rows.append(
            {
                "phrase_id": phrase_id,
                "phrase_key": normalize_text(asset.get("phrase_key")),
                "sense_id": normalize_text(asset.get("sense_id")),
                "normalized_phrase_audit": normalize_text(
                    asset.get("normalized_phrase")
                ),
                "pit_normalized_phrase": (
                    normalize_text(asset.get("normalized_phrase"))
                    if semantic_eligible
                    else ""
                ),
                "surface_forms_json": (
                    str(asset.get("surface_forms_json") or "[]")
                    if semantic_eligible
                    else "[]"
                ),
                "categories_predicted_json": (
                    str(asset.get("categories_predicted_json") or "[]")
                    if semantic_eligible
                    else "[]"
                ),
                "full_corpus_asset_decision": decision,
                "pit_asset_decision": (
                    decision
                    if all_native
                    else "blocked_incomplete_native_evidence"
                ),
                "phrase_type": normalize_text(asset.get("phrase_type")),
                "score_total": pd.to_numeric(
                    asset.get("score_total"), errors="coerce"
                ),
                "source_occurrence_count": len(source_ids),
                "native_source_occurrence_count": len(native_ids),
                "all_source_occurrences_native": all_native,
                "missing_source_occurrence_ids_json": _json(missing_ids),
                "first_native_seen_ts": first_native,
                "available_after_ts": available_after,
                "semantic_context_eligible": semantic_eligible,
                "cold_start_eligible": all_native and accepted,
                "borderline_review_only": all_native and borderline,
                "meaning_in_context": (
                    normalize_text(asset.get("meaning_in_context"))
                    if semantic_eligible
                    else ""
                ),
                "use_when": (
                    normalize_text(asset.get("use_when"))
                    if semantic_eligible
                    else ""
                ),
                "do_not_use_when": (
                    normalize_text(asset.get("do_not_use_when"))
                    if semantic_eligible
                    else ""
                ),
                "inference": (
                    normalize_text(asset.get("inference"))
                    if semantic_eligible
                    else ""
                ),
                "visibility_rule": (
                    "all_source_occurrences_native AND "
                    "available_after_ts < target_publish_ts"
                ),
                "projection_version": PHRASE_PROJECTION_VERSION,
            }
        )
        if source_ids and not all_native:
            audit_rows.append(
                {
                    "severity": "info",
                    "stage": "phrase_projection",
                    "event_type": "asset_semantics_blocked",
                    "document_id": "",
                    "detail": f"{phrase_id}:missing={len(missing_ids)}",
                }
            )

    projected_assets = pd.DataFrame(asset_rows, columns=PHRASE_ASSET_COLUMNS)
    audit = pd.DataFrame(audit_rows, columns=PHRASE_AUDIT_COLUMNS)
    return projected, projected_assets, audit


LABEL_SAMPLE_COLUMNS = [
    "document_id",
    "document_hash",
    "selector_version",
    "corpus_snapshot",
    "eligible",
    "exclusion_reason",
    "selected",
    "sample_rank",
    "publish_year",
    "primary_report_type",
    "document_type",
    "density_profile",
    "data_density",
    "logic_density",
    "quality_status",
    "stratum",
    "selection_hash",
]


def _corpus_snapshot(originals: pd.DataFrame) -> str:
    payload = "\n".join(
        f"{row.document_id}:{row.clean_content_hash}"
        for row in originals[["document_id", "clean_content_hash"]]
        .astype(str)
        .sort_values("document_id")
        .itertuples(index=False)
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _primary_report_type(value: Any) -> str:
    try:
        report_types = json.loads(str(value))
    except json.JSONDecodeError:
        report_types = []
    if isinstance(report_types, list) and report_types:
        return normalize_text(report_types[0]) or "unknown"
    return "unknown"


def build_label_sample_manifest(
    originals: pd.DataFrame,
    *,
    sample_size: int | None,
    minimum_tokens: int = 80,
    start_year: int = 2016,
    end_year: int = 2025,
) -> pd.DataFrame:
    """按稳定 stratum 轮询选择首轮机器预标样本。

    sample_size=None 表示选择全部合格文档；0 表示不选择任何文档。
    """
    snapshot = _corpus_snapshot(originals)
    rows: list[dict[str, Any]] = []
    for document in originals.to_dict(orient="records"):
        document_id = str(document["document_id"])
        text = normalize_text(document.get("clean_text"))
        publish_year = pd.to_numeric(document.get("publish_year"), errors="coerce")
        canonical_id = normalize_text(document.get("canonical_document_id"))
        exclusion_reasons: list[str] = []
        has_text = bool(document.get("has_text", bool(text)))
        if not has_text or not text:
            exclusion_reasons.append("empty_document")
        if pd.isna(publish_year):
            exclusion_reasons.append("missing_publish_ts")
        elif not start_year <= int(publish_year) <= end_year:
            exclusion_reasons.append("outside_label_window")
        if canonical_id and canonical_id != document_id:
            exclusion_reasons.append("noncanonical_near_duplicate")
        token_value = pd.to_numeric(document.get("token_count"), errors="coerce")
        token_count = max(int(token_value) if pd.notna(token_value) else 0, 1)
        if token_count < minimum_tokens:
            exclusion_reasons.append("short_document")
        scale = max(token_count / 1000.0, 1.0)
        data_density = len(DATA_DENSITY_RE.findall(text)) / scale
        logic_density = len(LOGIC_DENSITY_RE.findall(text)) / scale
        primary_type = _primary_report_type(document.get("report_types_json"))
        quality_status = normalize_text(document.get("quality_status")) or "unknown"
        rows.append(
            {
                "document_id": document_id,
                "document_hash": normalize_text(document.get("clean_content_hash")),
                "selector_version": LABEL_SELECTOR_VERSION,
                "corpus_snapshot": snapshot,
                "eligible": not exclusion_reasons,
                "exclusion_reason": "|".join(exclusion_reasons),
                "selected": False,
                "sample_rank": None,
                "publish_year": int(publish_year) if pd.notna(publish_year) else None,
                "primary_report_type": primary_type,
                "document_type": normalize_text(document.get("document_type")) or "unknown",
                "density_profile": "",
                "data_density": round(data_density, 6),
                "logic_density": round(logic_density, 6),
                "quality_status": quality_status,
                "stratum": "",
                "selection_hash": hashlib.sha256(
                    f"{LABEL_SELECTOR_VERSION}|{snapshot}|{document_id}".encode()
                ).hexdigest(),
            }
        )

    frame = pd.DataFrame(rows, columns=LABEL_SAMPLE_COLUMNS)
    eligible = frame.loc[frame["eligible"]].copy()
    if eligible.empty:
        return frame
    data_median = float(eligible["data_density"].median())
    logic_median = float(eligible["logic_density"].median())

    def density_profile(row: pd.Series) -> str:
        data_high = float(row["data_density"]) > data_median
        logic_high = float(row["logic_density"]) > logic_median
        if data_high and logic_high:
            return "balanced_dense"
        if data_high:
            return "data_dense"
        if logic_high:
            return "logic_dense"
        return "sparse"

    frame.loc[frame["eligible"], "density_profile"] = eligible.apply(
        density_profile, axis=1
    ).values
    frame.loc[frame["eligible"], "stratum"] = frame.loc[
        frame["eligible"],
        [
            "publish_year",
            "primary_report_type",
            "document_type",
            "density_profile",
            "quality_status",
        ],
    ].astype(str).agg("|".join, axis=1)

    eligible = frame.loc[frame["eligible"]].copy()
    target = len(eligible) if sample_size is None else min(max(sample_size, 0), len(eligible))
    groups = {
        str(stratum): group.sort_values(["selection_hash", "document_id"])[
            "document_id"
        ].astype(str).tolist()
        for stratum, group in eligible.groupby("stratum", sort=False)
    }
    stratum_order = sorted(
        groups,
        key=lambda value: hashlib.sha256(
            f"{LABEL_SELECTOR_VERSION}|{snapshot}|{value}".encode()
        ).hexdigest(),
    )
    offsets = {stratum: 0 for stratum in stratum_order}
    selected: list[str] = []
    while len(selected) < target:
        progressed = False
        for stratum in stratum_order:
            offset = offsets[stratum]
            members = groups[stratum]
            if offset >= len(members):
                continue
            selected.append(members[offset])
            offsets[stratum] += 1
            progressed = True
            if len(selected) >= target:
                break
        if not progressed:
            break
    rank_by_id = {document_id: rank for rank, document_id in enumerate(selected, 1)}
    frame["selected"] = frame["document_id"].map(rank_by_id).notna()
    frame["sample_rank"] = frame["document_id"].map(rank_by_id).astype("Int64")
    return frame


def _last_json_object(text: str) -> dict[str, Any]:
    candidates = [line.strip() for line in text.splitlines() if line.strip()]
    candidates.append(text.strip())
    for candidate in reversed(candidates):
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("qodercli stdout 不含合法 JSON envelope")


def parse_qoder_envelope(stdout: str) -> tuple[str, dict[str, Any]]:
    envelope = _last_json_object(stdout)
    if envelope.get("subtype") != "success" or envelope.get("is_error"):
        errors = envelope.get("errors") or [envelope.get("subtype", "unknown_error")]
        raise RuntimeError(f"qodercli 执行失败: {errors}")
    result = envelope.get("result")
    if not isinstance(result, str) or not result.strip():
        raise ValueError("qodercli success envelope 缺少 result 文本")
    return result, envelope


def extract_feature_pack(model_text: str) -> tuple[dict[str, Any], str]:
    analysis_match = re.search(
        r"<analysis>\s*(.*?)\s*</analysis>", model_text, flags=re.DOTALL | re.IGNORECASE
    )
    analysis = analysis_match.group(1).strip() if analysis_match else ""
    pack_match = re.search(
        r"<report_feature_pack>\s*(.*?)\s*</report_feature_pack>",
        model_text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    candidate = pack_match.group(1).strip() if pack_match else model_text.strip()
    candidate = re.sub(r"^```(?:json)?\s*", "", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"\s*```$", "", candidate)
    start = candidate.find("{")
    if start < 0:
        raise ValueError("模型结果不含 JSON 对象")
    try:
        value, _ = json.JSONDecoder().raw_decode(candidate[start:])
    except json.JSONDecodeError as exc:
        raise ValueError(f"FeaturePack JSON 解析失败: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError("FeaturePack 顶层必须是 JSON object")
    return value, analysis


def _collect_source_span_refs(value: Any, key: str = "") -> list[str]:
    refs: list[str] = []
    normalized_key = key.casefold()
    is_source_key = "source_span" in normalized_key
    if isinstance(value, dict):
        for child_key, child_value in value.items():
            refs.extend(_collect_source_span_refs(child_value, str(child_key)))
    elif isinstance(value, list):
        for item in value:
            refs.extend(_collect_source_span_refs(item, key))
    elif isinstance(value, str) and is_source_key:
        refs.extend(re.findall(r"span_[0-9a-f]{24}", value))
    return refs


def validate_feature_pack(
    pack: Mapping[str, Any],
    *,
    document_id: str,
    known_span_ids: set[str],
) -> list[str]:
    errors: list[str] = []
    if pack.get("schema_version") != FEATURE_SCHEMA_VERSION:
        errors.append(
            f"schema_version 应为 {FEATURE_SCHEMA_VERSION}, 实际 {pack.get('schema_version')!r}"
        )
    if str(pack.get("document_id", "")) != document_id:
        errors.append(
            f"document_id 应为 {document_id!r}, 实际 {pack.get('document_id')!r}"
        )
    sections = pack.get("sections")
    if not isinstance(sections, dict):
        errors.append("sections 必须是 object")
    else:
        missing = [section for section in EXPECTED_SECTIONS if section not in sections]
        extra = [section for section in sections if section not in EXPECTED_SECTIONS]
        if missing:
            errors.append(f"缺少八段 section: {missing}")
        if extra:
            errors.append(f"出现非八段 section: {extra}")
        for section in EXPECTED_SECTIONS:
            if section in sections and not isinstance(sections[section], dict):
                errors.append(f"section {section} 必须是 object")
    refs = _collect_source_span_refs(pack)
    dangling = sorted(set(refs) - known_span_ids)
    if dangling:
        errors.append(f"存在悬空 source_span_id: {dangling[:20]}")
    return errors


class QoderClient:
    def __init__(self, config: QoderConfig, *, cwd: Path = PROJECT_ROOT) -> None:
        self.config = config
        self.cwd = cwd

    def invoke(self, attachment_text: str, *, repair: bool) -> tuple[str, dict[str, Any]]:
        query = (
            "阅读下方已内联的规范、报告元数据和带 source_span_id 的正文。"
            "严格按规范输出一个 <analysis> 和一个 <report_feature_pack>，不要调用工具。"
        )
        if repair:
            query = (
                "阅读下方已内联的规范、原报告、上次输出与校验错误。"
                "只修复校验错误，仍严格输出一个 <analysis> 和一个 "
                "<report_feature_pack>，不要调用工具。"
            )
        prompt = (
            "你是隔离运行的非交互金融报告抽取器。禁止调用任何工具、命令、"
            "文件或网络；全部输入都已内联在当前消息中。"
            f"\n\n{query}\n\n# 已内联的完整输入\n\n{attachment_text}"
        )
        result = invoke_codex_text(
            prompt,
            executable=self.config.executable,
            model=self.config.model,
            reasoning_effort=self.config.reasoning_effort,
            timeout_seconds=self.config.timeout_seconds,
        )
        return result.text, result.audit


def _annotated_report(
    document: Mapping[str, Any],
    spans: Sequence[Mapping[str, Any]],
    prompt_text: str,
    *,
    repair_errors: Sequence[str] | None = None,
    previous_output: str = "",
) -> str:
    ordered_spans = sorted(spans, key=lambda row: (int(row["token_start"]), row["span_id"]))
    source_map = "\n\n".join(
        f"[{row['span_id']}] {row['text']}" for row in ordered_spans
    )
    metadata = {
        "document_id": document["document_id"],
        "title": document["title"],
        "publish_ts": document["publish_ts"],
        "report_type": json.loads(str(document["report_types_json"])),
        "authors_or_institution": document["uploader"],
        "extractor_version": EXTRACTOR_VERSION,
        "prompt_version": PROMPT_VERSION,
    }
    parts = [
        "# 抽取规范",
        prompt_text,
        "# 报告元数据",
        _json(metadata),
        "# 带来源定位的完整正文",
        source_map,
    ]
    if repair_errors:
        parts.extend(
            [
                "# 上次输出",
                previous_output,
                "# 确定性校验错误",
                "\n".join(f"- {error}" for error in repair_errors),
            ]
        )
    return "\n\n".join(parts)


FEATURE_PACK_COLUMNS = [
    "document_id",
    "document_hash",
    "prompt_version",
    "extractor_version",
    "qoder_model",
    "llm_executor",
    "llm_model",
    "llm_reasoning_effort",
    "llm_input_protocol",
    "status",
    "attempts",
    "analysis",
    "feature_pack_json",
    "raw_response",
    "error",
    "labeled_at",
]


def _pending_pack_row(document: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "document_id": document["document_id"],
        "document_hash": document["clean_content_hash"],
        "prompt_version": PROMPT_VERSION,
        "extractor_version": EXTRACTOR_VERSION,
        "qoder_model": "",
        "llm_executor": "",
        "llm_model": "",
        "llm_reasoning_effort": "",
        "llm_input_protocol": "",
        "status": "pending",
        "attempts": 0,
        "analysis": "",
        "feature_pack_json": "",
        "raw_response": "",
        "error": "",
        "labeled_at": "",
    }


def _label_one_document(
    document: Mapping[str, Any],
    known_spans: Sequence[Mapping[str, Any]],
    *,
    client: QoderClient,
    prompt_text: str,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    document_id = str(document["document_id"])
    known_span_ids = {str(row["span_id"]) for row in known_spans}
    raw_response = ""
    analysis = ""
    pack: dict[str, Any] | None = None
    errors: list[str] = []
    attempts = 0
    for attempt in range(1, client.config.attempts + 1):
        attempts = attempt
        attachment_text = _annotated_report(
            document,
            known_spans,
            prompt_text,
            repair_errors=errors if attempt > 1 else None,
            previous_output=raw_response if attempt > 1 else "",
        )
        try:
            raw_response, _ = client.invoke(
                attachment_text,
                repair=attempt > 1,
            )
        except (
            OSError,
            RuntimeError,
            subprocess.TimeoutExpired,
        ) as exc:
            errors = [f"{type(exc).__name__}: {exc}"]
            pack = None
            break
        try:
            pack, analysis = extract_feature_pack(raw_response)
            errors = validate_feature_pack(
                pack,
                document_id=document_id,
                known_span_ids=known_span_ids,
            )
        except ValueError as exc:
            errors = [f"{type(exc).__name__}: {exc}"]
            pack = None
        if not errors and pack is not None:
            break

    valid = not errors and pack is not None
    row = {
        "document_id": document_id,
        "document_hash": document["clean_content_hash"],
        "prompt_version": PROMPT_VERSION,
        "extractor_version": EXTRACTOR_VERSION,
        "qoder_model": client.config.model or "default",
        "llm_executor": client.config.executable,
        "llm_model": client.config.model,
        "llm_reasoning_effort": client.config.reasoning_effort,
        "llm_input_protocol": CODEX_TEXT_INPUT_PROTOCOL,
        "status": "valid" if valid else "failed",
        "attempts": attempts,
        "analysis": analysis,
        "feature_pack_json": _json(pack) if pack is not None else "",
        "raw_response": raw_response,
        "error": "" if valid else " | ".join(errors),
        "labeled_at": datetime.now(UTC).isoformat(),
    }
    audit = None
    if not valid:
        audit = {
            "severity": "error",
            "stage": "label",
            "event_type": "feature_pack_failed",
            "document_id": document_id,
            "detail": " | ".join(errors),
        }
    return row, audit


def label_documents(
    originals: pd.DataFrame,
    spans: pd.DataFrame,
    *,
    client: QoderClient | None,
    prompt_text: str,
    existing: pd.DataFrame | None = None,
    force: bool = False,
    skip_llm: bool = False,
    label_document_ids: set[str] | None = None,
    checkpoint: Any = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    existing_rows: dict[str, dict[str, Any]] = {}
    if existing is not None and not existing.empty:
        for row in existing.to_dict(orient="records"):
            existing_rows[str(row.get("document_id", ""))] = row
    spans_by_doc = {
        str(document_id): frame.to_dict(orient="records")
        for document_id, frame in spans.groupby("document_id", dropna=False)
    }
    output_rows: dict[str, dict[str, Any]] = {}
    audit_rows: list[dict[str, Any]] = []
    tasks: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []

    def emit_checkpoint() -> None:
        if not checkpoint:
            return
        checkpoint(
            pd.DataFrame(output_rows.values(), columns=FEATURE_PACK_COLUMNS)
            .sort_values("document_id")
            .reset_index(drop=True)
        )

    for document in originals.sort_values(["publish_ts", "document_id"]).to_dict(
        orient="records"
    ):
        document_id = str(document["document_id"])
        previous = existing_rows.get(document_id)
        should_label = label_document_ids is None or document_id in label_document_ids
        if not should_label:
            output_rows[document_id] = _pending_pack_row(document)
            continue
        reusable = (
            not force
            and previous is not None
            and previous.get("status") == "valid"
            and previous.get("document_hash") == document["clean_content_hash"]
            and previous.get("prompt_version") == PROMPT_VERSION
            and previous.get("extractor_version") == EXTRACTOR_VERSION
        )
        if reusable:
            output_rows[document_id] = {
                column: previous.get(column, "") for column in FEATURE_PACK_COLUMNS
            }
            continue
        if skip_llm:
            output_rows[document_id] = _pending_pack_row(document)
            continue
        if client is None:
            raise ValueError("skip_llm=False 时必须提供 QoderClient")
        tasks.append(
            (
                document,
                spans_by_doc.get(document_id, []),
            )
        )
        output_rows[document_id] = _pending_pack_row(document)

    emit_checkpoint()
    if tasks and client is not None:
        workers = min(max(client.config.workers, 1), len(tasks))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(
                    _label_one_document,
                    document,
                    known_spans,
                    client=client,
                    prompt_text=prompt_text,
                ): str(document["document_id"])
                for document, known_spans in tasks
            }
            for future in as_completed(futures):
                document_id = futures[future]
                try:
                    row, audit = future.result()
                except Exception as exc:  # noqa: BLE001
                    document = next(
                        item for item, _ in tasks if str(item["document_id"]) == document_id
                    )
                    row = _pending_pack_row(document)
                    row.update(
                        {
                            "status": "failed",
                            "attempts": client.config.attempts,
                            "qoder_model": client.config.model or "default",
                            "llm_executor": client.config.executable,
                            "llm_model": client.config.model,
                            "llm_reasoning_effort": client.config.reasoning_effort,
                            "llm_input_protocol": CODEX_TEXT_INPUT_PROTOCOL,
                            "error": f"{type(exc).__name__}: {exc}",
                            "labeled_at": datetime.now(UTC).isoformat(),
                        }
                    )
                    audit = {
                        "severity": "error",
                        "stage": "label",
                        "event_type": "feature_pack_failed",
                        "document_id": document_id,
                        "detail": row["error"],
                    }
                output_rows[document_id] = row
                if audit is not None:
                    audit_rows.append(audit)
                emit_checkpoint()

    if len(output_rows) != len(originals):
        raise RuntimeError(
            f"FeaturePack 行数不完整: {len(output_rows)} != {len(originals)}"
        )
    result = (
        pd.DataFrame(output_rows.values(), columns=FEATURE_PACK_COLUMNS)
        .sort_values("document_id")
        .reset_index(drop=True)
    )
    if result["document_id"].astype(str).duplicated().any():
        raise RuntimeError("FeaturePack document_id 重复")
    emit_checkpoint()
    return (
        result,
        pd.DataFrame(
            audit_rows,
            columns=["severity", "stage", "event_type", "document_id", "detail"],
        ),
    )


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _text_labels(value: Any) -> list[str]:
    labels: list[str] = []
    for item in _as_list(value):
        if isinstance(item, str):
            text = normalize_text(item)
        elif isinstance(item, dict):
            text = normalize_text(
                item.get("standardized_concept")
                or item.get("name")
                or item.get("label")
                or item.get("concept")
            )
        else:
            text = normalize_text(item)
        if text and text not in labels:
            labels.append(text)
    return labels


def _item_id(
    item: Mapping[str, Any], key: str, document_id: str, ordinal: int, kind: str
) -> str:
    value = normalize_text(item.get(key))
    return value or f"{kind}_{_stable_id(document_id, ordinal, _json(item))}"


def _valid_packs(feature_packs: pd.DataFrame) -> Iterable[tuple[str, dict[str, Any]]]:
    for row in feature_packs.to_dict(orient="records"):
        if row.get("status") != "valid":
            continue
        document_id = str(row["document_id"])
        try:
            pack = json.loads(str(row["feature_pack_json"]))
        except json.JSONDecodeError:
            continue
        if isinstance(pack, dict):
            yield document_id, pack


def flatten_feature_packs(
    feature_packs: pd.DataFrame,
    originals: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    originals_by_id = {
        str(row["document_id"]): row for row in originals.to_dict(orient="records")
    }
    meta_rows: list[dict[str, Any]] = []
    evidence_rows: list[dict[str, Any]] = []
    edge_rows: list[dict[str, Any]] = []
    chain_rows: list[dict[str, Any]] = []
    conflict_rows: list[dict[str, Any]] = []
    conclusion_rows: list[dict[str, Any]] = []

    for document_id, pack in _valid_packs(feature_packs):
        sections = pack.get("sections", {})
        if not isinstance(sections, dict):
            continue
        original = originals_by_id.get(document_id, {})
        sec1 = sections.get(EXPECTED_SECTIONS[0], {})
        sec2 = sections.get(EXPECTED_SECTIONS[1], {})
        sec3 = sections.get(EXPECTED_SECTIONS[2], {})
        sec4 = sections.get(EXPECTED_SECTIONS[3], {})
        sec5 = sections.get(EXPECTED_SECTIONS[4], {})
        sec6 = sections.get(EXPECTED_SECTIONS[5], {})
        sec7 = sections.get(EXPECTED_SECTIONS[6], {})
        sec8 = sections.get(EXPECTED_SECTIONS[7], {})
        for section_name, value in (
            ("sec1", sec1),
            ("sec2", sec2),
            ("sec3", sec3),
            ("sec4", sec4),
            ("sec5", sec5),
            ("sec6", sec6),
            ("sec7", sec7),
            ("sec8", sec8),
        ):
            if not isinstance(value, dict):
                raise ValueError(f"{document_id} {section_name} 非 object")

        meta_rows.append(
            {
                "document_id": document_id,
                "neutral_title": "",
                "neutral_title_status": "pending",
                "original_title": normalize_text(original.get("title")),
                "publish_ts": original.get("publish_ts"),
                "report_types_json": original.get("report_types_json", "[]"),
                "topics_json": _json(_text_labels(sec2.get("concepts"))),
                "entities_json": _json(_text_labels(sec1.get("scope"))),
                "summary": normalize_text(
                    sec8.get("current_working_model")
                    or sec8.get("current_dominant_view")
                ),
                "core_questions_json": _json(
                    _text_labels(sec1.get("explicit_questions"))
                    + _text_labels(sec1.get("implicit_questions"))
                    + _text_labels(sec7.get("pending_questions"))
                ),
                "regime_tags_json": _json(_text_labels(sec2.get("market_regime"))),
                "primary_conflict_id": normalize_text(sec4.get("primary_conflict_id")),
                "content_hash": original.get("clean_content_hash", ""),
                "feature_schema_version": FEATURE_SCHEMA_VERSION,
            }
        )

        for ordinal, raw_item in enumerate(_as_list(sec3.get("evidence_items"))):
            if not isinstance(raw_item, dict):
                raw_item = {"surface_text": raw_item}
            evidence_rows.append(
                {
                    "document_id": document_id,
                    "evidence_id": _item_id(
                        raw_item, "evidence_id", document_id, ordinal, "evidence"
                    ),
                    "surface_text": normalize_text(raw_item.get("surface_text")),
                    "standardized_concept": normalize_text(
                        raw_item.get("standardized_concept")
                        or raw_item.get("economic_concept")
                    ),
                    "entity_scope_json": _json(raw_item.get("entity_scope")),
                    "indicator": normalize_text(raw_item.get("indicator")),
                    "source": normalize_text(raw_item.get("source")),
                    "time_range_json": _json(raw_item.get("time_range")),
                    "frequency": normalize_text(raw_item.get("frequency")),
                    "value_or_direction_json": _json(raw_item.get("value_or_direction")),
                    "comparison_basis": normalize_text(raw_item.get("comparison_basis")),
                    "evidence_role": normalize_text(raw_item.get("evidence_role")),
                    "source_span_ids_json": _json(raw_item.get("source_span_ids", [])),
                    "confidence": pd.to_numeric(raw_item.get("confidence"), errors="coerce"),
                    "payload_json": _json(raw_item),
                }
            )

        for ordinal, raw_item in enumerate(_as_list(sec5.get("causal_edges"))):
            if not isinstance(raw_item, dict):
                raw_item = {"relation": raw_item}
            edge_rows.append(
                {
                    "document_id": document_id,
                    "edge_id": _item_id(raw_item, "edge_id", document_id, ordinal, "edge"),
                    "source_node": normalize_text(raw_item.get("source_node")),
                    "relation": normalize_text(raw_item.get("relation")),
                    "target_node": normalize_text(raw_item.get("target_node")),
                    "sign": normalize_text(raw_item.get("sign")),
                    "lag": normalize_text(raw_item.get("lag")),
                    "conditions_json": _json(raw_item.get("conditions", [])),
                    "failure_conditions_json": _json(
                        raw_item.get("failure_conditions", [])
                    ),
                    "evidence_refs_json": _json(raw_item.get("evidence_refs", [])),
                    "source_span_ids_json": _json(raw_item.get("source_span_ids", [])),
                    "payload_json": _json(raw_item),
                }
            )

        for ordinal, raw_item in enumerate(_as_list(sec5.get("complete_chains"))):
            item = raw_item if isinstance(raw_item, dict) else {"path": raw_item}
            chain_rows.append(
                {
                    "document_id": document_id,
                    "chain_id": _item_id(item, "chain_id", document_id, ordinal, "chain"),
                    "path_json": _json(
                        item.get("path")
                        or item.get("edge_refs")
                        or item.get("causal_edge_ids")
                        or raw_item
                    ),
                    "conditions_json": _json(item.get("conditions", [])),
                    "failure_conditions_json": _json(
                        item.get("failure_conditions", [])
                    ),
                    "source_span_ids_json": _json(item.get("source_span_ids", [])),
                    "payload_json": _json(item),
                }
            )

        for ordinal, raw_item in enumerate(_as_list(sec4.get("conflict_cards"))):
            if not isinstance(raw_item, dict):
                raw_item = {"force_a": raw_item}
            conflict_rows.append(
                {
                    "document_id": document_id,
                    "conflict_id": _item_id(
                        raw_item, "conflict_id", document_id, ordinal, "conflict"
                    ),
                    "force_a": normalize_text(raw_item.get("force_a")),
                    "force_b": normalize_text(raw_item.get("force_b")),
                    "binding_constraint": normalize_text(
                        raw_item.get("binding_constraint")
                    ),
                    "dominant_force": normalize_text(raw_item.get("dominant_force")),
                    "transmission_path_json": _json(
                        raw_item.get("transmission_path", [])
                    ),
                    "time_horizon": normalize_text(raw_item.get("time_horizon")),
                    "resolution": normalize_text(raw_item.get("resolution")),
                    "reversal_signals_json": _json(
                        raw_item.get("reversal_signals", [])
                    ),
                    "evidence_refs_json": _json(raw_item.get("evidence_refs", [])),
                    "source_span_ids_json": _json(raw_item.get("source_span_ids", [])),
                    "is_primary": normalize_text(sec4.get("primary_conflict_id"))
                    == normalize_text(raw_item.get("conflict_id")),
                    "payload_json": _json(raw_item),
                }
            )

        for ordinal, raw_item in enumerate(_as_list(sec6.get("conclusions"))):
            if not isinstance(raw_item, dict):
                raw_item = {"claim": raw_item}
            conclusion_rows.append(
                {
                    "document_id": document_id,
                    "conclusion_id": _item_id(
                        raw_item, "conclusion_id", document_id, ordinal, "conclusion"
                    ),
                    "claim": normalize_text(raw_item.get("claim")),
                    "horizon": normalize_text(raw_item.get("horizon")),
                    "confidence": pd.to_numeric(raw_item.get("confidence"), errors="coerce"),
                    "evidence_refs_json": _json(raw_item.get("evidence_refs", [])),
                    "causal_chain_refs_json": _json(
                        raw_item.get("causal_chain_refs", [])
                    ),
                    "conflict_refs_json": _json(raw_item.get("conflict_refs", [])),
                    "source_span_ids_json": _json(raw_item.get("source_span_ids", [])),
                    "payload_json": _json(raw_item),
                }
            )

    schemas = {
        "meta_documents": [
            "document_id",
            "neutral_title",
            "neutral_title_status",
            "original_title",
            "publish_ts",
            "report_types_json",
            "topics_json",
            "entities_json",
            "summary",
            "core_questions_json",
            "regime_tags_json",
            "primary_conflict_id",
            "content_hash",
            "feature_schema_version",
        ],
        "evidence_items": [
            "document_id",
            "evidence_id",
            "surface_text",
            "standardized_concept",
            "entity_scope_json",
            "indicator",
            "source",
            "time_range_json",
            "frequency",
            "value_or_direction_json",
            "comparison_basis",
            "evidence_role",
            "source_span_ids_json",
            "confidence",
            "payload_json",
        ],
        "causal_edges": [
            "document_id",
            "edge_id",
            "source_node",
            "relation",
            "target_node",
            "sign",
            "lag",
            "conditions_json",
            "failure_conditions_json",
            "evidence_refs_json",
            "source_span_ids_json",
            "payload_json",
        ],
        "causal_chains": [
            "document_id",
            "chain_id",
            "path_json",
            "conditions_json",
            "failure_conditions_json",
            "source_span_ids_json",
            "payload_json",
        ],
        "conflict_cards": [
            "document_id",
            "conflict_id",
            "force_a",
            "force_b",
            "binding_constraint",
            "dominant_force",
            "transmission_path_json",
            "time_horizon",
            "resolution",
            "reversal_signals_json",
            "evidence_refs_json",
            "source_span_ids_json",
            "is_primary",
            "payload_json",
        ],
        "conclusions": [
            "document_id",
            "conclusion_id",
            "claim",
            "horizon",
            "confidence",
            "evidence_refs_json",
            "causal_chain_refs_json",
            "conflict_refs_json",
            "source_span_ids_json",
            "payload_json",
        ],
    }
    rows_by_name = {
        "meta_documents": meta_rows,
        "evidence_items": evidence_rows,
        "causal_edges": edge_rows,
        "causal_chains": chain_rows,
        "conflict_cards": conflict_rows,
        "conclusions": conclusion_rows,
    }
    return {
        name: pd.DataFrame(rows_by_name[name], columns=columns)
        for name, columns in schemas.items()
    }


SPLIT_COLUMNS = [
    "split_id",
    "test_year",
    "document_id",
    "document_year",
    "role",
    "reason",
    "document_hash",
]


def build_split_assignments(
    originals: pd.DataFrame, *, min_prior_years: int
) -> pd.DataFrame:
    eligible = originals.loc[originals["publish_year"].notna()].copy()
    if eligible.empty:
        return pd.DataFrame(
            [
                {
                    "split_id": "",
                    "test_year": None,
                    "document_id": row["document_id"],
                    "document_year": None,
                    "role": "unassigned",
                    "reason": "missing_publish_ts",
                    "document_hash": row["clean_content_hash"],
                }
                for row in originals.to_dict(orient="records")
            ],
            columns=SPLIT_COLUMNS,
        )
    eligible["publish_year"] = eligible["publish_year"].astype(int)
    years = sorted(set(eligible["publish_year"]))
    valid_test_years = [
        year
        for year in years
        if year - 1 in years
        and len({prior for prior in years if prior <= year - 2}) >= min_prior_years
    ]
    rows: list[dict[str, Any]] = []
    for test_year in valid_test_years:
        split_id = f"walk_forward_{test_year}"
        for document in eligible.to_dict(orient="records"):
            document_year = int(document["publish_year"])
            if document_year <= test_year - 2:
                role = "train"
            elif document_year == test_year - 1:
                role = "validation"
            elif document_year == test_year:
                role = "test"
            else:
                continue
            rows.append(
                {
                    "split_id": split_id,
                    "test_year": test_year,
                    "document_id": document["document_id"],
                    "document_year": document_year,
                    "role": role,
                    "reason": "",
                    "document_hash": document["clean_content_hash"],
                }
            )
    assigned_ids = {str(row["document_id"]) for row in rows}
    if not valid_test_years:
        for document in eligible.to_dict(orient="records"):
            rows.append(
                {
                    "split_id": "",
                    "test_year": None,
                    "document_id": document["document_id"],
                    "document_year": int(document["publish_year"]),
                    "role": "unassigned",
                    "reason": "insufficient_year_history",
                    "document_hash": document["clean_content_hash"],
                }
            )
    for document in originals.to_dict(orient="records"):
        if str(document["document_id"]) not in assigned_ids and pd.isna(
            document["publish_year"]
        ):
            rows.append(
                {
                    "split_id": "",
                    "test_year": None,
                    "document_id": document["document_id"],
                    "document_year": None,
                    "role": "unassigned",
                    "reason": "missing_publish_ts",
                    "document_hash": document["clean_content_hash"],
                }
            )
    return pd.DataFrame(rows, columns=SPLIT_COLUMNS)


def build_feature_replay_tables(
    *,
    originals: pd.DataFrame,
    spans: pd.DataFrame,
    chunks: pd.DataFrame,
    phrase_occurrences: pd.DataFrame,
    phrase_assets: pd.DataFrame,
    sample_manifest: pd.DataFrame,
    feature_packs: pd.DataFrame,
    feature_tables: Mapping[str, pd.DataFrame],
    audit: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    index = originals[
        [
            "document_id",
            "title",
            "publish_ts",
            "publish_year",
            "document_type",
            "report_types_json",
            "quality_status",
            "quality_flags_json",
            "token_count",
            "char_count",
            "exact_cluster_id",
            "near_cluster_id",
            "canonical_document_id",
        ]
    ].copy()
    index = index.merge(
        sample_manifest[
            [
                "document_id",
                "eligible",
                "exclusion_reason",
                "selected",
                "sample_rank",
                "primary_report_type",
                "density_profile",
                "data_density",
                "logic_density",
                "stratum",
                "selector_version",
                "corpus_snapshot",
            ]
        ],
        on="document_id",
        how="left",
        validate="one_to_one",
    )
    index = index.merge(
        feature_packs[
            [
                "document_id",
                "status",
                "attempts",
                "qoder_model",
                "labeled_at",
                "error",
            ]
        ].rename(columns={"error": "label_error"}),
        on="document_id",
        how="left",
        validate="one_to_one",
    )
    index = index.merge(
        feature_tables["meta_documents"][
            [
                "document_id",
                "topics_json",
                "summary",
                "regime_tags_json",
                "primary_conflict_id",
            ]
        ],
        on="document_id",
        how="left",
        validate="one_to_one",
    )

    count_sources = {
        "source_span_count": spans,
        "retrieval_chunk_count": chunks,
        "phrase_occurrence_count": phrase_occurrences.loc[
            phrase_occurrences["is_canonical_occurrence"]
        ]
        if not phrase_occurrences.empty
        else phrase_occurrences,
        "evidence_count": feature_tables["evidence_items"],
        "causal_edge_count": feature_tables["causal_edges"],
        "causal_chain_count": feature_tables["causal_chains"],
        "conflict_count": feature_tables["conflict_cards"],
        "conclusion_count": feature_tables["conclusions"],
    }
    for column, frame in count_sources.items():
        counts = frame.groupby("document_id").size() if not frame.empty else pd.Series(dtype=int)
        index[column] = index["document_id"].map(counts).fillna(0).astype(int)

    if audit.empty:
        index["warning_count"] = 0
        index["error_count"] = 0
    else:
        per_doc = (
            audit.loc[audit["document_id"].astype(str) != ""]
            .groupby(["document_id", "severity"])
            .size()
            .unstack(fill_value=0)
        )
        index["warning_count"] = (
            index["document_id"].map(per_doc.get("warning", pd.Series(dtype=int)))
            .fillna(0)
            .astype(int)
        )
        index["error_count"] = (
            index["document_id"].map(per_doc.get("error", pd.Series(dtype=int)))
            .fillna(0)
            .astype(int)
        )
    for column in (
        "topics_json",
        "summary",
        "regime_tags_json",
        "primary_conflict_id",
        "label_error",
        "labeled_at",
        "qoder_model",
        "status",
        "exclusion_reason",
        "density_profile",
        "stratum",
    ):
        if column in index:
            index[column] = index[column].fillna("")
    index["selected"] = index["selected"].fillna(False).astype(bool)
    index["eligible"] = index["eligible"].fillna(False).astype(bool)
    index["has_feature_pack"] = index["status"].eq("valid")
    index = index.sort_values(
        ["selected", "sample_rank", "publish_ts", "document_id"],
        ascending=[False, True, False, True],
        na_position="last",
    ).reset_index(drop=True)

    selected_ids = set(
        sample_manifest.loc[sample_manifest["selected"], "document_id"].astype(str)
    )
    selected_packs = feature_packs.loc[
        feature_packs["document_id"].astype(str).isin(selected_ids)
    ]
    status_counts = feature_packs["status"].value_counts().to_dict()
    selected_status_counts = selected_packs["status"].value_counts().to_dict()
    publish_years = pd.to_numeric(originals["publish_year"], errors="coerce").dropna()
    summary = pd.DataFrame(
        [
            {
                "schema_version": FEATURE_REPLAY_SCHEMA_VERSION,
                "generated_at": datetime.now(UTC).isoformat(),
                "corpus_snapshot": (
                    str(sample_manifest["corpus_snapshot"].iloc[0])
                    if not sample_manifest.empty
                    else ""
                ),
                "selector_version": LABEL_SELECTOR_VERSION,
                "prompt_version": PROMPT_VERSION,
                "extractor_version": EXTRACTOR_VERSION,
                "documents": len(originals),
                "source_spans": len(spans),
                "retrieval_chunks": len(chunks),
                "phrase_occurrences_pit": len(phrase_occurrences),
                "phrase_occurrences_canonical": int(
                    phrase_occurrences["is_canonical_occurrence"].sum()
                )
                if not phrase_occurrences.empty
                else 0,
                "phrase_assets": len(phrase_assets),
                "phrase_assets_semantic_eligible": int(
                    phrase_assets["semantic_context_eligible"].sum()
                )
                if not phrase_assets.empty
                else 0,
                "phrase_assets_cold_start_eligible": int(
                    phrase_assets["cold_start_eligible"].sum()
                )
                if not phrase_assets.empty
                else 0,
                "label_sample_selected": len(selected_ids),
                "feature_pack_valid": int(status_counts.get("valid", 0)),
                "feature_pack_failed": int(status_counts.get("failed", 0)),
                "feature_pack_pending": int(status_counts.get("pending", 0)),
                "selected_valid": int(selected_status_counts.get("valid", 0)),
                "selected_failed": int(selected_status_counts.get("failed", 0)),
                "selected_pending": int(selected_status_counts.get("pending", 0)),
                "evidence_items": len(feature_tables["evidence_items"]),
                "causal_edges": len(feature_tables["causal_edges"]),
                "causal_chains": len(feature_tables["causal_chains"]),
                "conflict_cards": len(feature_tables["conflict_cards"]),
                "conclusions": len(feature_tables["conclusions"]),
                "audit_warnings": int((audit["severity"] == "warning").sum())
                if not audit.empty
                else 0,
                "audit_errors": int((audit["severity"] == "error").sum())
                if not audit.empty
                else 0,
                "publish_year_min": int(publish_years.min())
                if not publish_years.empty
                else None,
                "publish_year_max": int(publish_years.max())
                if not publish_years.empty
                else None,
            }
        ]
    )
    return index, summary


def _audit_markdown(
    root: Path,
    originals: pd.DataFrame,
    spans: pd.DataFrame,
    chunks: pd.DataFrame,
    phrase_occurrences: pd.DataFrame,
    phrase_assets: pd.DataFrame,
    sample_manifest: pd.DataFrame,
    feature_packs: pd.DataFrame,
    feature_tables: Mapping[str, pd.DataFrame],
    audit: pd.DataFrame,
) -> str:
    rel_root = f"cache/{root.name}"
    counts = feature_packs["status"].value_counts().to_dict() if not feature_packs.empty else {}
    selected_count = (
        int(sample_manifest["selected"].sum()) if not sample_manifest.empty else 0
    )
    issue_count = (
        int(audit["severity"].isin(["warning", "error"]).sum()) if not audit.empty else 0
    )
    canonical_phrase_occurrences = (
        int(phrase_occurrences["is_canonical_occurrence"].sum())
        if not phrase_occurrences.empty
        else 0
    )
    semantic_phrase_assets = (
        int(phrase_assets["semantic_context_eligible"].sum())
        if not phrase_assets.empty
        else 0
    )
    cold_start_phrase_assets = (
        int(phrase_assets["cold_start_eligible"].sum())
        if not phrase_assets.empty
        else 0
    )
    return f"""# A股报告训练特征审计

> 导航: [[matrix/mac_cn_doc_article_pit_text|← Article PIT matrix]] · [[cache/panyue_agent_market_research_training_phrases/meta|专业短语资产]] · [[{rel_root}/meta|特征集元数据]]

## 摘要

- original_documents: {len(originals)}
- source_spans: {len(spans)}
- retrieval_chunks: {len(chunks)}
- phrase_occurrences_pit / canonical:
  {len(phrase_occurrences)} / {canonical_phrase_occurrences}
- phrase_assets semantic / cold_start:
  {semantic_phrase_assets} / {cold_start_phrase_assets}
- label_sample_selected: {selected_count}
- feature_pack valid / failed / pending:
  {counts.get("valid", 0)} / {counts.get("failed", 0)} / {counts.get("pending", 0)}
- evidence_items: {len(feature_tables["evidence_items"])}
- causal_edges: {len(feature_tables["causal_edges"])}
- conflict_cards: {len(feature_tables["conflict_cards"])}
- warning/error: {issue_count}

## 下游

- [[{rel_root}/meta|Cache 元数据与版本]]
- FeaturePack 仍是机器预标；100份分层样本经人工校准后才可成为 gold。
"""


def write_feature_outputs(
    writer: CacheWriter,
    *,
    originals: pd.DataFrame,
    spans: pd.DataFrame,
    chunks: pd.DataFrame,
    phrase_occurrences: pd.DataFrame,
    phrase_assets: pd.DataFrame,
    phrase_projection_audit: pd.DataFrame,
    dedup: pd.DataFrame,
    sample_manifest: pd.DataFrame,
    feature_packs: pd.DataFrame,
    feature_tables: Mapping[str, pd.DataFrame],
    splits: pd.DataFrame,
    audit: pd.DataFrame,
    replay_index: pd.DataFrame,
    build_summary: pd.DataFrame,
) -> Path:
    writer.write_indicator("original_documents", originals)
    writer.write_indicator("source_spans", spans)
    writer.write_indicator("retrieval_chunks", chunks)
    writer.write_indicator("phrase_occurrences_pit", phrase_occurrences)
    writer.write_indicator("phrase_assets_pit", phrase_assets)
    writer.write_indicator("phrase_projection_audit", phrase_projection_audit)
    writer.write_indicator("dedup_clusters", dedup)
    writer.write_indicator("label_sample_manifest", sample_manifest)
    writer.write_indicator("feature_packs", feature_packs)
    for name in (
        "meta_documents",
        "evidence_items",
        "causal_edges",
        "causal_chains",
        "conflict_cards",
        "conclusions",
    ):
        writer.write_indicator(name, feature_tables[name])
    writer.write_indicator("split_assignments", splits)
    writer.write_indicator("feature_audit", audit)
    writer.write_indicator("feature_replay_index", replay_index)
    writer.write_indicator("feature_build_summary", build_summary)
    code_hash = hashlib.sha256(
        Path(__file__).read_bytes() + PROMPT_PATH.read_bytes()
    ).hexdigest()
    valid_count = (
        int((feature_packs["status"] == "valid").sum()) if not feature_packs.empty else 0
    )
    meta_path = writer.finalize(
        version="training_feature_set.v2",
        code_hash=code_hash,
        extra={
            "source": (
                str(originals["source_matrix"].iloc[0])
                if not originals.empty
                else ARTICLE_MATRIX_NAME
            ),
            "matrix_as_of": (
                str(originals["source_matrix_as_of"].iloc[0])
                if not originals.empty
                else ""
            ),
            "documents": len(originals),
            "phrase_occurrences_pit": len(phrase_occurrences),
            "phrase_assets_semantic_eligible": int(
                phrase_assets["semantic_context_eligible"].sum()
            )
            if not phrase_assets.empty
            else 0,
            "feature_pack_valid": valid_count,
            "cleaner_version": CLEANER_VERSION,
            "tokenizer_version": TOKENIZER_VERSION,
            "prompt_version": PROMPT_VERSION,
            "extractor_version": EXTRACTOR_VERSION,
        },
    )
    nav = (
        "> 导航: "
        "[[matrix/mac_cn_doc_article_pit_text|← Article PIT matrix]] · "
        "[[cache/panyue_agent_market_research_training_phrases/meta|专业短语资产]] · "
        f"[[cache/{writer.root.name}/FEATURE_AUDIT|特征审计]]\n\n"
    )
    meta_path.write_text(nav + meta_path.read_text(encoding="utf-8"), encoding="utf-8")
    (writer.root / "FEATURE_AUDIT.md").write_text(
        _audit_markdown(
            writer.root,
            originals,
            spans,
            chunks,
            phrase_occurrences,
            phrase_assets,
            sample_manifest,
            feature_packs,
            feature_tables,
            audit,
        ),
        encoding="utf-8",
    )
    return writer.root


def run_pipeline(
    *,
    matrix_root: Path = DEFAULT_MATRIX_ROOT,
    matrix_name: str = ARTICLE_MATRIX_NAME,
    matrix_as_of: str = DEFAULT_MATRIX_AS_OF,
    phrase_root: Path = DEFAULT_PHRASE_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    pipeline_config: PipelineConfig | None = None,
    qoder_config: QoderConfig | None = None,
    skip_llm: bool = False,
    force: bool = False,
    max_documents: int | None = None,
    document_ids: set[str] | None = None,
    label_sample_size: int | None = 100,
) -> dict[str, Any]:
    pipeline_config = pipeline_config or PipelineConfig()
    qoder_config = qoder_config or QoderConfig()
    documents = read_article_matrix(
        matrix_root=matrix_root,
        matrix_name=matrix_name,
        matrix_as_of=matrix_as_of,
    )
    filtered_run = bool(document_ids) or max_documents is not None
    if document_ids:
        documents = documents.loc[
            documents["document_id"].astype(str).isin(document_ids)
        ].copy()
    if max_documents is not None:
        documents = documents.sort_values(["publish_ts", "document_id"]).head(
            max_documents
        )
    selected_ids = set(documents["document_id"].astype(str))
    existing_originals = output_root / "original_documents.parquet"
    if filtered_run and existing_originals.exists():
        prior_ids = set(
            pd.read_parquet(existing_originals, columns=["document_id"])[
                "document_id"
            ].astype(str)
        )
        if not selected_ids.issuperset(prior_ids):
            raise ValueError(
                "拒绝用子集运行覆盖已有全量特征 cache；请改用新的 --output-root。"
                "失败文档续跑无需指定 document_id，默认会复用 valid 并重试 failed。"
            )
    if documents.empty:
        raise ValueError("筛选后没有可处理文档")
    blocks = pd.DataFrame(
        columns=[
            "block_id",
            "document_id",
            "order_path",
            "block_type",
            "title",
            "text_plain",
            "payload_json",
        ]
    )

    originals, spans, chunks, dedup, prepare_audit = prepare_corpus(
        documents, blocks, config=pipeline_config
    )
    phrase_occurrences, phrase_assets, phrase_projection_audit = (
        project_phrase_features(
            matrix_documents=documents,
            originals=originals,
            spans=spans,
            phrase_root=phrase_root,
        )
    )
    sample_manifest = build_label_sample_manifest(
        originals,
        sample_size=label_sample_size,
        minimum_tokens=pipeline_config.minimum_document_tokens,
    )
    label_document_ids = set(
        sample_manifest.loc[sample_manifest["selected"], "document_id"].astype(str)
    )
    writer = CacheWriter(
        "panyue",
        "corpus",
        "agent_market_research_training_features",
        root=output_root,
    )
    existing_path = output_root / "feature_packs.parquet"
    existing = pd.read_parquet(existing_path) if existing_path.exists() else None
    writer.write_indicator("original_documents", originals)
    writer.write_indicator("source_spans", spans)
    writer.write_indicator("retrieval_chunks", chunks)
    writer.write_indicator("phrase_occurrences_pit", phrase_occurrences)
    writer.write_indicator("phrase_assets_pit", phrase_assets)
    writer.write_indicator("phrase_projection_audit", phrase_projection_audit)
    writer.write_indicator("dedup_clusters", dedup)
    writer.write_indicator("label_sample_manifest", sample_manifest)

    def checkpoint(frame: pd.DataFrame) -> None:
        writer.write_indicator("feature_packs", frame)

    client = None if skip_llm else QoderClient(qoder_config)
    prompt_text = PROMPT_PATH.read_text(encoding="utf-8")
    feature_packs, label_audit = label_documents(
        originals,
        spans,
        client=client,
        prompt_text=prompt_text,
        existing=existing,
        force=force,
        skip_llm=skip_llm,
        label_document_ids=label_document_ids,
        checkpoint=checkpoint,
    )
    feature_tables = flatten_feature_packs(feature_packs, originals)
    splits = build_split_assignments(
        originals, min_prior_years=pipeline_config.min_prior_years
    )
    audit = pd.concat(
        [prepare_audit, phrase_projection_audit, label_audit],
        ignore_index=True,
    )
    status_counts = feature_packs["status"].value_counts().to_dict()
    audit = pd.concat(
        [
            audit,
            pd.DataFrame(
                [
                    {
                        "severity": "info",
                        "stage": "summary",
                        "event_type": "pipeline_summary",
                        "document_id": "",
                        "detail": _json(
                            {
                                "documents": len(originals),
                                "spans": len(spans),
                                "chunks": len(chunks),
                                "phrase_occurrences": len(phrase_occurrences),
                                "phrase_assets_semantic_eligible": int(
                                    phrase_assets[
                                        "semantic_context_eligible"
                                    ].sum()
                                )
                                if not phrase_assets.empty
                                else 0,
                                "feature_status": status_counts,
                            }
                        ),
                    }
                ]
            ),
        ],
        ignore_index=True,
    )
    replay_index, build_summary = build_feature_replay_tables(
        originals=originals,
        spans=spans,
        chunks=chunks,
        phrase_occurrences=phrase_occurrences,
        phrase_assets=phrase_assets,
        sample_manifest=sample_manifest,
        feature_packs=feature_packs,
        feature_tables=feature_tables,
        audit=audit,
    )
    root = write_feature_outputs(
        writer,
        originals=originals,
        spans=spans,
        chunks=chunks,
        phrase_occurrences=phrase_occurrences,
        phrase_assets=phrase_assets,
        phrase_projection_audit=phrase_projection_audit,
        dedup=dedup,
        sample_manifest=sample_manifest,
        feature_packs=feature_packs,
        feature_tables=feature_tables,
        splits=splits,
        audit=audit,
        replay_index=replay_index,
        build_summary=build_summary,
    )
    return {
        "output_root": root,
        "documents": len(originals),
        "spans": len(spans),
        "chunks": len(chunks),
        "phrase_occurrences_pit": len(phrase_occurrences),
        "phrase_assets_semantic_eligible": int(
            phrase_assets["semantic_context_eligible"].sum()
        )
        if not phrase_assets.empty
        else 0,
        "phrase_assets_cold_start_eligible": int(
            phrase_assets["cold_start_eligible"].sum()
        )
        if not phrase_assets.empty
        else 0,
        "label_sample_selected": len(label_document_ids),
        "feature_status": status_counts,
        "audit_issues": int(audit["severity"].isin(["warning", "error"]).sum()),
    }

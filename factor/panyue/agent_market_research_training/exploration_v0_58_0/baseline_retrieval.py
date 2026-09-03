#!/usr/bin/env python3
"""CP2 keyword/no-memory baseline 的确定性 PIT 检索器。"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime.cache_dir import resolve as resolve_cache_dir

try:
    from .training_features import TOKENIZER_VERSION, lexical_tokens, normalize_text
except ImportError:  # 允许从 exploration/ 目录直接执行 CLI。
    from training_features import TOKENIZER_VERSION, lexical_tokens, normalize_text

PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_FEATURE_ROOT = resolve_cache_dir(
    "panyue", "corpus", "agent_market_research_training_features"
)
DEFAULT_OUTPUT_ROOT = resolve_cache_dir(
    "panyue", "agent", "market_research_training_r1_keyword_baseline"
)
DEFAULT_TARGET_DOCUMENT_ID = "mac:article:000000000017402"
DEFAULT_QUESTION = (
    "站在2023年4月13日，面向资产配置委员会，对2023年第二季度国内外宏观环境、"
    "A股、债券、商品与组合配置的核心矛盾、关键证据、传导链和风险情景进行独立"
    "研判。不得假设已知当日会议纪要的结论。"
)
RETRIEVAL_VERSION = "keyword_no_memory_retrieval.v1"
BM25_K1 = 1.2
BM25_B = 0.75
KEYWORD_CANDIDATE_K = 50
FINAL_CONTEXT_K = 12
TERM_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fffA-Za-z0-9]")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _tokens(text: Any) -> list[str]:
    return [
        token.text.casefold()
        for token in lexical_tokens(normalize_text(text))
        if TERM_RE.search(token.text)
    ]


def _json_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    try:
        parsed = json.loads(str(value))
    except (json.JSONDecodeError, TypeError, ValueError):
        return []
    return [str(item) for item in parsed] if isinstance(parsed, list) else []


def _read_required(feature_root: Path, name: str) -> pd.DataFrame:
    path = feature_root / f"{name}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"baseline 缺少特征表 {path}")
    return pd.read_parquet(path)


def _bm25_scores(texts: list[str], query: str) -> list[float]:
    query_terms = list(dict.fromkeys(_tokens(query)))
    if not query_terms:
        raise ValueError("研究问题没有可检索 token")
    tokenized = [_tokens(text) for text in texts]
    lengths = [len(tokens) for tokens in tokenized]
    average_length = sum(lengths) / max(len(lengths), 1)
    document_frequency = {
        term: sum(term in set(tokens) for tokens in tokenized)
        for term in query_terms
    }
    scores: list[float] = []
    document_count = len(tokenized)
    for tokens, length in zip(tokenized, lengths, strict=True):
        counts = Counter(tokens)
        score = 0.0
        for term in query_terms:
            frequency = counts.get(term, 0)
            if not frequency:
                continue
            df = document_frequency[term]
            inverse_document_frequency = math.log(
                1.0 + (document_count - df + 0.5) / (df + 0.5)
            )
            denominator = frequency + BM25_K1 * (
                1.0 - BM25_B + BM25_B * length / max(average_length, 1.0)
            )
            score += inverse_document_frequency * (
                frequency * (BM25_K1 + 1.0) / denominator
            )
        scores.append(score)
    return scores


def _build_phrase_context(
    *,
    final_context: pd.DataFrame,
    phrase_occurrences: pd.DataFrame,
    phrase_assets: pd.DataFrame,
    target_publish_ts: pd.Timestamp,
) -> pd.DataFrame:
    if final_context.empty or phrase_occurrences.empty or phrase_assets.empty:
        return pd.DataFrame()
    chunk_span_ids = {
        str(row["chunk_id"]): set(_json_list(row["atomic_span_ids_json"]))
        for row in final_context.to_dict(orient="records")
    }
    chunks_by_document: dict[str, list[str]] = {}
    for row in final_context.to_dict(orient="records"):
        chunks_by_document.setdefault(str(row["document_id"]), []).append(
            str(row["chunk_id"])
        )
    occurrence_rows: list[dict[str, Any]] = []
    canonical = phrase_occurrences.loc[
        phrase_occurrences["is_canonical_occurrence"].fillna(False)
    ]
    for occurrence in canonical.to_dict(orient="records"):
        document_id = str(occurrence["document_id"])
        chunk_ids = chunks_by_document.get(document_id, [])
        if not chunk_ids:
            continue
        occurrence_spans = set(_json_list(occurrence["source_span_ids_json"]))
        matched_chunks = [
            chunk_id
            for chunk_id in chunk_ids
            if occurrence_spans & chunk_span_ids[chunk_id]
        ]
        if not matched_chunks:
            continue
        row = dict(occurrence)
        row["retrieval_chunk_ids_json"] = _json(sorted(matched_chunks))
        occurrence_rows.append(row)
    if not occurrence_rows:
        return pd.DataFrame()

    matched = pd.DataFrame(occurrence_rows)
    eligible_assets = phrase_assets.loc[
        phrase_assets["cold_start_eligible"].fillna(False)
    ].copy()
    available_ts = pd.to_datetime(
        eligible_assets["available_after_ts"], errors="coerce", utc=True
    )
    eligible_assets = eligible_assets.loc[
        available_ts.notna() & available_ts.lt(target_publish_ts)
    ].copy()
    visible = matched.merge(
        eligible_assets,
        on="phrase_id",
        how="inner",
        validate="many_to_one",
        suffixes=("_occurrence", "_asset"),
    )
    if visible.empty:
        return visible

    rows: list[dict[str, Any]] = []
    for phrase_id, group in visible.groupby("phrase_id", sort=False):
        first = group.sort_values(
            ["publish_ts", "occurrence_id"], kind="stable"
        ).iloc[0]
        rows.append(
            {
                "phrase_id": phrase_id,
                "normalized_phrase": first["pit_normalized_phrase"],
                "phrase_type": first["phrase_type"],
                "meaning_in_context": first["meaning_in_context"],
                "use_when": first["use_when"],
                "do_not_use_when": first["do_not_use_when"],
                "available_after_ts": first["available_after_ts"],
                "evidence_occurrence_ids_json": _json(
                    sorted(set(group["occurrence_id"].astype(str)))
                ),
                "evidence_document_ids_json": _json(
                    sorted(set(group["document_id"].astype(str)))
                ),
                "retrieval_chunk_ids_json": _json(
                    sorted(
                        {
                            chunk_id
                            for value in group["retrieval_chunk_ids_json"]
                            for chunk_id in _json_list(value)
                        }
                    )
                ),
                "visibility_rule": first["visibility_rule"],
            }
        )
    return pd.DataFrame(rows).sort_values(
        ["available_after_ts", "phrase_id"], kind="stable"
    )


def build_keyword_baseline(
    *,
    feature_root: Path = DEFAULT_FEATURE_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    target_document_id: str = DEFAULT_TARGET_DOCUMENT_ID,
    question: str = DEFAULT_QUESTION,
) -> dict[str, Any]:
    originals = _read_required(feature_root, "original_documents")
    chunks = _read_required(feature_root, "retrieval_chunks")
    phrase_occurrences = _read_required(feature_root, "phrase_occurrences_pit")
    phrase_assets = _read_required(feature_root, "phrase_assets_pit")
    feature_packs = _read_required(feature_root, "feature_packs")

    target_rows = originals.loc[
        originals["document_id"].astype(str).eq(target_document_id)
    ]
    if len(target_rows) != 1:
        raise ValueError(
            f"target_document_id 应唯一命中，实际 {len(target_rows)}: "
            f"{target_document_id}"
        )
    target = target_rows.iloc[0]
    target_publish_ts = pd.to_datetime(
        target["publish_ts"], errors="coerce", utc=True
    )
    if pd.isna(target_publish_ts):
        raise ValueError("目标报告 publish_ts 不可解析")
    target_pack = feature_packs.loc[
        feature_packs["document_id"].astype(str).eq(target_document_id)
    ]
    if len(target_pack) != 1 or target_pack.iloc[0]["status"] != "valid":
        raise ValueError("目标报告必须先有合法 FeaturePack，才能进入后续评价")

    target_near_cluster = str(target["near_cluster_id"])
    excluded_document_ids = set(
        originals.loc[
            originals["near_cluster_id"].astype(str).eq(target_near_cluster),
            "document_id",
        ].astype(str)
    )
    publish_ts = pd.to_datetime(chunks["publish_ts"], errors="coerce", utc=True)
    visible = chunks.loc[
        publish_ts.notna()
        & publish_ts.lt(target_publish_ts)
        & ~chunks["document_id"].astype(str).isin(excluded_document_ids)
    ].copy()
    if visible.empty:
        raise ValueError("PIT 与 near-duplicate 过滤后没有可检索 chunk")
    visible["publish_ts_parsed"] = pd.to_datetime(
        visible["publish_ts"], errors="coerce", utc=True
    )
    visible["bm25_score"] = _bm25_scores(visible["text"].astype(str).tolist(), question)
    candidates = (
        visible.loc[visible["bm25_score"].gt(0)]
        .sort_values(
            ["bm25_score", "publish_ts_parsed", "chunk_id"],
            ascending=[False, False, True],
            kind="stable",
        )
        .head(KEYWORD_CANDIDATE_K)
        .reset_index(drop=True)
    )
    if len(candidates) < FINAL_CONTEXT_K:
        raise ValueError(
            f"BM25 正分候选不足 {FINAL_CONTEXT_K}: {len(candidates)}"
        )
    candidates["candidate_rank"] = range(1, len(candidates) + 1)
    candidates["selected_context"] = candidates["candidate_rank"].le(
        FINAL_CONTEXT_K
    )
    final_context = candidates.loc[candidates["selected_context"]].copy()
    final_context["context_rank"] = range(1, len(final_context) + 1)

    visible_phrases = _build_phrase_context(
        final_context=final_context,
        phrase_occurrences=phrase_occurrences,
        phrase_assets=phrase_assets,
        target_publish_ts=target_publish_ts,
    )

    target_span_ids = set(
        _read_required(feature_root, "source_spans")
        .loc[lambda frame: frame["document_id"].astype(str).eq(target_document_id), "span_id"]
        .astype(str)
    )
    final_span_ids = {
        span_id
        for value in final_context["atomic_span_ids_json"]
        for span_id in _json_list(value)
    }
    final_document_ids = set(final_context["document_id"].astype(str))
    final_document_clusters = set(
        originals.loc[
            originals["document_id"].astype(str).isin(final_document_ids),
            "near_cluster_id",
        ].astype(str)
    )
    final_publish_ts = pd.to_datetime(
        final_context["publish_ts"], errors="coerce", utc=True
    )
    phrase_available_ts = (
        pd.to_datetime(
            visible_phrases["available_after_ts"], errors="coerce", utc=True
        )
        if not visible_phrases.empty
        else pd.Series(dtype="datetime64[ns]")
    )
    gate_counts = {
        "future_or_same_time_chunks": int(
            final_publish_ts.isna().sum()
            + final_publish_ts.ge(target_publish_ts).sum()
        ),
        "target_document_chunks": int(
            final_context["document_id"].astype(str).eq(target_document_id).sum()
        ),
        "target_near_cluster_documents": int(
            target_near_cluster in final_document_clusters
        ),
        "target_source_span_overlap": len(target_span_ids & final_span_ids),
        "phrase_availability_violations": int(
            phrase_available_ts.isna().sum()
            + phrase_available_ts.ge(target_publish_ts).sum()
        ),
    }
    hard_gate_pass = all(value == 0 for value in gate_counts.values())
    if not hard_gate_pass:
        raise RuntimeError(f"retrieval leakage hard gate FAIL: {gate_counts}")

    retrieval_candidates = candidates[
        [
            "candidate_rank",
            "selected_context",
            "chunk_id",
            "document_id",
            "publish_ts",
            "section_path_json",
            "chunk_type",
            "token_start",
            "token_end",
            "token_count",
            "text",
            "context_prefix",
            "atomic_span_ids_json",
            "content_hash",
            "bm25_score",
        ]
    ].copy()
    retrieval_context = final_context[
        [
            "context_rank",
            "chunk_id",
            "document_id",
            "publish_ts",
            "text",
            "context_prefix",
            "atomic_span_ids_json",
            "content_hash",
            "bm25_score",
        ]
    ].copy()
    leakage_audit = pd.DataFrame(
        [
            {
                "gate": gate,
                "violation_count": count,
                "status": "pass" if count == 0 else "fail",
            }
            for gate, count in gate_counts.items()
        ]
    )
    snapshot_payload = "\n".join(
        f"{row.chunk_id}:{row.content_hash}"
        for row in retrieval_context.sort_values("context_rank").itertuples()
    )
    retrieval_snapshot = hashlib.sha256(snapshot_payload.encode("utf-8")).hexdigest()
    run_manifest = pd.DataFrame(
        [
            {
                "retrieval_version": RETRIEVAL_VERSION,
                "target_document_id": target_document_id,
                "target_title": target["title"],
                "target_publish_ts": pd.Timestamp(target_publish_ts).isoformat(),
                "target_near_cluster_id": target_near_cluster,
                "question": normalize_text(question),
                "tokenizer_version": TOKENIZER_VERSION,
                "bm25_k1": BM25_K1,
                "bm25_b": BM25_B,
                "keyword_candidate_k": KEYWORD_CANDIDATE_K,
                "final_context_k": FINAL_CONTEXT_K,
                "candidate_count": len(retrieval_candidates),
                "context_count": len(retrieval_context),
                "visible_phrase_asset_count": len(visible_phrases),
                "excluded_near_cluster_document_ids_json": _json(
                    sorted(excluded_document_ids)
                ),
                "retrieval_snapshot": retrieval_snapshot,
                "memory_snapshot": "none",
                "retrieval_kind": "keyword_baseline",
                "hard_gate_pass": hard_gate_pass,
                "gate_counts_json": _json(gate_counts),
            }
        ]
    )

    writer = CacheWriter(
        "panyue",
        "agent",
        "market_research_training_r1_keyword_baseline",
        root=output_root,
    )
    writer.write_indicator("retrieval_candidates", retrieval_candidates)
    writer.write_indicator("retrieval_context", retrieval_context)
    writer.write_indicator("visible_phrase_assets", visible_phrases)
    writer.write_indicator("leakage_audit", leakage_audit)
    writer.write_indicator("run_manifest", run_manifest)
    meta_path = writer.finalize(
        version=RETRIEVAL_VERSION,
        code_hash=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        extra={
            "target_document_id": target_document_id,
            "target_publish_ts": pd.Timestamp(target_publish_ts).isoformat(),
            "candidate_count": len(retrieval_candidates),
            "context_count": len(retrieval_context),
            "visible_phrase_asset_count": len(visible_phrases),
            "retrieval_snapshot": retrieval_snapshot,
            "hard_gate_pass": hard_gate_pass,
        },
    )
    navigation = (
        "> 导航: "
        "[[cache/panyue_corpus_agent_market_research_training_features/meta|"
        "← PIT特征集]] · "
        "[[cache/panyue_agent_market_research_training_phrases/meta|专业短语资产]] · "
        "[[matrix/mac_cn_doc_article_pit_text|Article matrix]]\n\n"
    )
    meta_path.write_text(
        navigation + meta_path.read_text(encoding="utf-8"), encoding="utf-8"
    )
    return {
        "output_root": output_root,
        "target_document_id": target_document_id,
        "target_publish_ts": pd.Timestamp(target_publish_ts).isoformat(),
        "candidate_count": len(retrieval_candidates),
        "context_count": len(retrieval_context),
        "visible_phrase_asset_count": len(visible_phrases),
        "retrieval_snapshot": retrieval_snapshot,
        "hard_gate_pass": hard_gate_pass,
        "gate_counts": gate_counts,
    }

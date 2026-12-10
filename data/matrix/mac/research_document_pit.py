"""MAC Article + Report 统一 Word 研究语料的 PIT 长表。

本 matrix 只重放 Oracle 原生文本关系：

- Article v1/v2/v3 的 Component/Text 显式链；
- Report.structure_root → Structure → Component → Text；
- Topic/TopicItem 的源分类关系。

Chart、Image、静态文件和 OCR 不进入 ``content_text``。v1.1 起唯一例外：研究员
2026-08-06 处置工件 ``TEXT_INTEGRITY_DISPOSITION_v4.0.0.json`` 批准的 9 篇图片型
Article，按 allowlist + sha256 绑定装载逐页人工复核的视觉转录 enrichment 补齐正文；
allowlist 之外的 enrichment 一律不装载。最终四个 topic-column 资料矩阵由 owner 的
冻结 Terra staging 投影，本 matrix 只提供可审计的统一源文档事件表。
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from agent.skills.data.mkt.scripts.mac_report_corpus import (
    REQUIRED_COLUMNS,
    TABLE_DIRS,
    MacReportCorpusBuilder,
    load_article_body_html_enrichments,
)
from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError

# 研究员处置工件（hash 自封）:
# factor/panyue/agent_market_research_training/approvals/TEXT_INTEGRITY_DISPOSITION_v4.0.0.json
# supplement=9: 仅这 9 篇 Article 允许装载视觉转录 enrichment, sha256 逐篇绑定。
_ENRICHMENT_ROOT_RELPATH = (
    "factor/panyue/agent_market_research_training/"
    "exploration_v0_58_0/corpus_enrichments"
)
_TEXT_INTEGRITY_SUPPLEMENT: dict[str, str] = {
    "000000000000656": "5c43ca62af11b81e80a3b27d92fbc576573f872ffa467c10e3d4ba356e961ae5",
    "000000000000659": "622a1d56165a8e94435001bbf3151ca6301d23e17af5053a68a61f6e65892f21",
    "000000000000662": "1b53cfc323f853a504aa383ed303dbcbf7b2e1a31024730ad88d49da4d8e9988",
    "000000000000663": "db37b21d6651defdee0f392a2903a70aa45e896ad97a3d0632b9ad53a788f9e3",
    "000000000000664": "bb8a34b1fb731985fde18fb25213a7d0aac41a6cb0c7ee32f64ff5f63e9547aa",
    "000000000000667": "573e8889564cab99b833c22e919cd88a7444a6c715369182a06e6ae002bf8cfd",
    "000000000000670": "e2288ff255899ed4712d9e515577ba2e8c3f8413c926509e5a36f3ed3a8b9f9a",
    "000000000000677": "1ccac5b8be45fccdd7ccda91ae630e8e7f7edc0e9f4031856a4e43f69308f25b",
    "000000000000678": "8a81a521c0153fa6a506eb62d95658c8e4726fc29bc6875ad87e48e1db96b3e2",
}


def _load_supplement_enrichments(project_root: Any) -> dict[str, dict[str, Any]]:
    """按 allowlist + sha256 绑定装载 9 篇视觉转录 enrichment，fail closed。"""
    root = project_root / _ENRICHMENT_ROOT_RELPATH
    available = load_article_body_html_enrichments(root)
    selected: dict[str, dict[str, Any]] = {}
    for article_id, expected_hash in _TEXT_INTEGRITY_SUPPLEMENT.items():
        enrichment = available.get(article_id)
        if enrichment is None:
            raise MatrixBuildError(
                f"文本完整性 supplement enrichment 缺失: article_id={article_id}"
            )
        if enrichment["body_html_sha256"] != expected_hash:
            raise MatrixBuildError(
                "文本完整性 supplement enrichment hash 与处置工件不一致: "
                f"article_id={article_id}"
            )
        if enrichment.get("review_status") != "page_by_page_reviewed":
            raise MatrixBuildError(
                f"文本完整性 supplement 未经逐页复核: article_id={article_id}"
            )
        selected[article_id] = enrichment
    return selected

_RAW_FIELDS: dict[str, tuple[str, ...]] = {
    "article": (
        "v_id",
        "v_parent_id",
        "v_version",
        "v_level_id",
        "v_valid_id",
        "v_visible",
        "v_title",
        "v_sub_title",
        "v_create_time",
        "v_publish_time",
        "v_uploader",
        "v_abstract_id",
        "v_update_time",
        "v_body_id",
        "v_signature",
        "v_custom_ids",
        "v_topic_id",
    ),
    "article_body": (
        "v_article_id",
        "v_component_id",
        "v_order",
        "v_index",
    ),
    "report": (
        "v_id",
        "v_parent_id",
        "v_version",
        "v_valid_id",
        "v_level_id",
        "v_visible",
        "v_structure_root_id",
        "v_title",
        "v_sub_title",
        "v_uploader",
        "v_publish_time",
        "v_create_time",
        "v_update_time",
        "v_signature",
        "v_topic_id",
    ),
    "structure": (
        "v_id",
        "v_parent_id",
        "v_type",
        "v_title",
        "v_index",
        "v_item_id",
        "v_app_id",
    ),
    "component": (
        "v_id",
        "v_item_id",
        "v_app_id",
        "v_is_custom",
    ),
    "text": (
        "v_id",
        "v_parent_id",
        "v_valid_id",
        "v_source",
        "v_uploader",
        "v_content",
    ),
    "topic": (
        "v_id",
        "v_title",
        "v_valid_id",
        "v_level_id",
        "v_visible",
    ),
    "topic_item": (
        "v_topic_id",
        "v_item_id",
        "v_app_id",
        "v_priority",
    ),
}

_UNIQUE_KEYS: dict[str, tuple[str, ...]] = {
    "article": ("v_id",),
    "article_body": ("v_article_id", "v_component_id"),
    "report": ("v_id",),
    "structure": ("v_id",),
    "component": ("v_id",),
    "text": ("v_id",),
    "topic": ("v_id",),
    "topic_item": ("v_topic_id", "v_item_id", "v_app_id"),
}

_OUTPUT_COLUMNS = (
    "source_document_type",
    "source_root_id",
    "title",
    "source_title",
    "title_source",
    "subtitle",
    "uploader",
    "publish_ts",
    "topic_id",
    "topic_ids_json",
    "topic_titles_json",
    "topic_relations_json",
    "signature",
    "content_text",
    "training_text",
    "canonical_content_hash",
    "content_char_count",
    "content_non_whitespace_char_count",
    "content_line_count",
    "has_text",
    "is_text_trainable",
    "text_source_policy",
    "content_storage_versions_json",
    "root_content_char_count",
    "recovered_content_char_count",
    "content_recovery_status",
    "content_recovery_methods_json",
    "support_record_ids_json",
    "block_count",
    "text_block_count",
    "unresolved_ref_count",
    "source_graph_status",
    "replay_issue_types_json",
    "source_tables_json",
)


def _empty_tables() -> dict[str, pd.DataFrame]:
    return {
        key: pd.DataFrame(columns=sorted(REQUIRED_COLUMNS[key]))
        for key in TABLE_DIRS
    }


def _load_tables(
    ctx: Any,
    dependencies: tuple[MatrixDependency, ...],
) -> dict[str, pd.DataFrame]:
    tables = _empty_tables()
    for dep in dependencies:
        key = dep.ref.rsplit("/", 1)[-1]
        tables[key] = ctx.load_raw(
            dep,
            loader={
                "recursive": True,
                "select_columns": list(_RAW_FIELDS[key]),
            },
            unique_key=_UNIQUE_KEYS[key],
        )
    return tables


def _strings(frame: pd.DataFrame, column: str) -> pd.Series:
    return frame[column].fillna("").astype(str)


def _to_research_word_matrix(documents: pd.DataFrame) -> pd.DataFrame:
    """把 canonical Article/Report 统一为一行一文档的 PIT 文本事件表。"""
    selected = documents.loc[documents["document_type"].isin(["word", "ppt"])].copy()
    if selected.empty:
        raise MatrixBuildError("MAC canonical 关系图没有 Article/Report 文档")
    if selected["document_id"].astype(str).duplicated().any():
        duplicates = selected.loc[
            selected["document_id"].astype(str).duplicated(keep=False),
            "document_id",
        ].astype(str)
        raise MatrixBuildError(f"统一 Word document_id 重复: {duplicates.head(10).tolist()}")

    publish_ts = pd.to_datetime(selected["publish_ts"], errors="coerce")
    if publish_ts.isna().any():
        missing = selected.loc[publish_ts.isna(), "document_id"].astype(str)
        raise MatrixBuildError(
            "统一 Word PIT matrix 不接受缺失 V_PUBLISH_TIME 的正式根: "
            f"{missing.head(10).tolist()}"
        )

    content = _strings(selected, "content_text")
    title = _strings(selected, "title")
    selected["publish_ts"] = publish_ts
    selected["content_text"] = content
    selected["training_text"] = (
        title.str.strip() + "\n\n" + content.str.strip()
    ).str.strip()
    selected["canonical_content_hash"] = _strings(selected, "content_hash")
    selected["content_char_count"] = content.str.len().astype("int64")
    selected["content_non_whitespace_char_count"] = (
        content.str.count(r"\S").astype("int64")
    )
    selected["content_line_count"] = (
        content.str.count(r"(?m)^\s*\S.*$").astype("int64")
    )
    selected["has_text"] = content.str.strip().ne("")
    selected["is_text_trainable"] = selected["has_text"]
    selected["source_document_type"] = selected["document_type"].map(
        {"word": "article", "ppt": "report"}
    )
    selected["text_source_policy"] = selected["document_type"].map(
        {
            "word": "oracle_article_text_graph_only_v1",
            "ppt": "oracle_report_structure_text_only_v1",
        }
    )

    out = selected.loc[:, _OUTPUT_COLUMNS].copy()
    out.index = pd.MultiIndex.from_arrays(
        [
            publish_ts,
            publish_ts,
            selected["document_id"].astype(str),
        ],
        names=["ann_date", "biz_date", "document_id"],
    )
    return out.sort_index(kind="stable")


class MacResearchWordPitTextMatrix(BaseMatrix):
    """Article + Report 的统一原生文本 PIT 长表。"""

    matrix_name = "mac_cn_doc_research_word_pit_text"
    source = "mac"
    author = "panyue"
    version = "v1.1"
    matrix_source = (
        "MAC Article/ArticleBody/Report/ItemStructure/Component/Text/Topic/TopicItem"
    )
    transform_desc = (
        "按 Article v1/v2/v3 与 Report Structure→Component→Text 显式关系重放；"
        "一行一篇正式发布文档，ann_date=biz_date=根 V_PUBLISH_TIME，"
        "document_id 为第三层行身份；v1.1 起按 TEXT_INTEGRITY_DISPOSITION_v4.0.0 "
        "allowlist 对 9 篇图片型 Article 装载逐页复核视觉转录补齐正文"
    )
    derivation = (
        "content_text only concatenates Oracle text blocks in deterministic graph order; "
        "training_text = title + blank line + content_text; visual/body_html/image/chart "
        "payloads are excluded, except 9 allowlisted articles supplemented from "
        "hash-bound page_by_page_reviewed visual transcription enrichments "
        "(TEXT_INTEGRITY_DISPOSITION_v4.0.0)"
    )
    owner_code = "data/matrix/mac/research_document_pit.py::MacResearchWordPitTextMatrix"
    rebuild_hint = (
        ".venv/bin/python3 -m quant_core.matrix build "
        "mac_cn_doc_research_word_pit_text --force"
    )
    scope = "MAC 正式发布 Article + Report 原生文本"
    adjusted = "not applicable"
    frequency = "event/document"
    known_limitations = (
        "本 matrix 是最终四资料矩阵的统一源事件表，不是 v1.2 五个训练矩阵之一。",
        "消费必须使用 MatrixAdapter.get_matrix(..., T=..., keep_ann=True)。",
        "仅保留 Oracle 文本关系；Chart、Image、静态文件、OCR 和 body_html 不进入。"
        "唯一例外：TEXT_INTEGRITY_DISPOSITION_v4.0.0 批准的 9 篇 Article 以视觉转录补齐"
        "（allowlist + sha256 绑定，缺失或漂移即构建失败）。",
        "空正文保留并标记 has_text=false；语义清洗、Topic/质量标注由 Terra staging 完成。",
    )
    dependencies = tuple(
        MatrixDependency(
            ref=f".data/raw/mac/{key}",
            ref_type="raw",
            fields=_RAW_FIELDS[key],
        )
        for key in _RAW_FIELDS
    )

    def build(self, ctx: Any) -> pd.DataFrame:
        tables = _load_tables(ctx, self.dependencies)
        builder = MacReportCorpusBuilder(
            tables,
            article_body_html_enrichments=_load_supplement_enrichments(ctx.project_root),
            static_root=ctx.project_root / ".data" / "static_text_matrix_disabled",
        )
        documents, _, _, _ = builder.build()
        return _to_research_word_matrix(documents)

"""MAC Article 原生文本关系图的 PIT 文档特征 matrix。

只消费 Oracle raw 中可确定性还原的文本：

- v1: ArticleBody → Component(APP_ID=8) → Text
- v2: ArticleBody → Component(APP_ID=3) → nested Article → Text
- v3: Article.V_BODY_ID → Text
- Article 原生 V_BODY_HTML 的纯文本投影、摘要和 Topic 元数据

图片、静态资产、OCR、视觉转录和项目侧 body_html enrichment 均不进入本
matrix。历史视觉实验继续作为回放/审计资产存在，但不是训练文本事实源。
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from agent.skills.data.mkt.scripts.mac_report_corpus import (
    REQUIRED_COLUMNS,
    TABLE_DIRS,
    MacReportCorpusBuilder,
)
from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError

_RAW_FIELDS: dict[str, tuple[str, ...]] = {
    "article": (
        "v_id",
        "v_parent_id",
        "v_version",
        "v_level_id",
        "v_valid_id",
        "v_visible",
        "v_title",
        "v_create_time",
        "v_publish_time",
        "v_uploader",
        "v_abstract_id",
        "v_update_time",
        "v_body_id",
        "v_body_html",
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
    "component": ("v_id",),
    "text": ("v_id",),
    "topic": ("v_id",),
    "topic_item": ("v_topic_id", "v_item_id", "v_app_id"),
}

_EMPTY_COLUMNS: dict[str, set[str]] = {
    "report": {
        "v_id",
        "v_valid_id",
        "v_level_id",
        "v_visible",
        "v_uploader",
        "v_publish_time",
        "v_title",
    },
}

_OUTPUT_COLUMNS = (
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
    tables: dict[str, pd.DataFrame] = {}
    for key in TABLE_DIRS:
        columns = set(REQUIRED_COLUMNS[key]) | _EMPTY_COLUMNS.get(key, set())
        tables[key] = pd.DataFrame(columns=sorted(columns))
    return tables


def _load_article_tables(ctx: Any, dependencies: tuple[MatrixDependency, ...]) -> dict[str, pd.DataFrame]:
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


def _string_series(frame: pd.DataFrame, column: str) -> pd.Series:
    return frame[column].fillna("").astype(str)


def _to_article_text_matrix(documents: pd.DataFrame) -> pd.DataFrame:
    articles = documents.loc[documents["document_type"].eq("word")].copy()
    if articles.empty:
        raise MatrixBuildError("MAC Article canonical 关系图没有正式发布文档")
    if articles["document_id"].duplicated().any():
        duplicated = articles.loc[articles["document_id"].duplicated(), "document_id"].tolist()
        raise MatrixBuildError(f"MAC Article document_id 重复: {duplicated[:10]}")

    publish_ts = pd.to_datetime(articles["publish_ts"], errors="coerce")
    if publish_ts.isna().any():
        missing = articles.loc[publish_ts.isna(), "document_id"].tolist()
        raise MatrixBuildError(
            "MAC Article PIT matrix 不接受缺失 V_PUBLISH_TIME 的正式根: "
            f"{missing[:10]}"
        )

    content = _string_series(articles, "content_text")
    title = _string_series(articles, "title")
    training_text = (title.str.strip() + "\n\n" + content.str.strip()).str.strip()

    articles["publish_ts"] = publish_ts
    articles["content_text"] = content
    articles["training_text"] = training_text
    articles["canonical_content_hash"] = _string_series(articles, "content_hash")
    articles["content_char_count"] = content.str.len().astype("int64")
    articles["content_non_whitespace_char_count"] = content.str.count(r"\S").astype("int64")
    articles["content_line_count"] = content.str.count(r"(?m)^\s*\S.*$").astype("int64")
    articles["has_text"] = content.str.strip().ne("")
    articles["is_text_trainable"] = articles["has_text"]
    articles["text_source_policy"] = "oracle_text_graph_only_v1"

    out = articles.loc[:, _OUTPUT_COLUMNS].copy()
    out.index = pd.MultiIndex.from_arrays(
        [publish_ts, publish_ts, articles["document_id"].astype(str)],
        names=["ann_date", "biz_date", "document_id"],
    )
    return out.sort_index(kind="stable")


class MacArticleTextPitMatrix(BaseMatrix):
    """一行一篇 Article 的原生文本 PIT 长表。"""

    matrix_name = "mac_cn_doc_article_pit_text"
    source = "mac"
    author = "panyue"
    version = "v1"
    matrix_source = (
        "MAC.T_MAC_APP_ARTICLE + ARTICLE_BODY + COMPONENT + TEXT + TOPIC + TOPIC_ITEM"
    )
    transform_desc = (
        "按 Article 三代显式存储协议组装原生文本；一行一篇正式发布 Article，"
        "ann_date=biz_date=根 Article.V_PUBLISH_TIME，document_id 为第三层行身份；"
        "不接入图片、OCR 或视觉转录"
    )
    derivation = (
        "content_text = deterministic Article v1/v2/v3 text graph + source V_BODY_HTML "
        "plain-text projection; training_text = title + blank line + content_text; "
        "canonical_content_hash follows the same deterministic relationship-graph builder"
    )
    owner_code = "data/matrix/mac/article_text_pit.py::MacArticleTextPitMatrix"
    rebuild_hint = (
        ".venv/bin/python3 -m quant_core.matrix build mac_cn_doc_article_pit_text --force"
    )
    scope = "MAC 正式发布 A股市场研究 Article 文本"
    adjusted = "not applicable"
    frequency = "event/document"
    known_limitations = (
        "文档事件长表；消费必须使用 MatrixAdapter.get_matrix(..., T=..., keep_ann=True)，"
        "默认 keep_ann=False 对带额外行身份层的长表会 fail closed。",
        "索引为 (ann_date,biz_date,document_id)：同刻多篇 Article 共享前两层，"
        "完整三层索引保持唯一。",
        "仅保留 Oracle 原生文本关系图；图片、OCR、视觉转录、静态资产和图表数值不进入本 matrix。",
        "空正文 Article 保留并标记 has_text=false，不在 matrix 层按 80-token 等研究阈值删除。",
        "历史正文修复会改变旧 publish day；此时必须全量 build --force，日常 update 只适合新增发布文档。",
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
        tables = _load_article_tables(ctx, self.dependencies)
        builder = MacReportCorpusBuilder(
            tables,
            article_body_html_enrichments={},
            static_root=ctx.project_root / ".data" / "static_text_matrix_disabled",
        )
        documents, _, _, _ = builder.build()
        return _to_article_text_matrix(documents)

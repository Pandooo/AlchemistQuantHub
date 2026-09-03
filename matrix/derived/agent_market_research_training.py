"""Agent Market Research Training v1.2 的四个同构资料矩阵。

上游 ``mac_cn_doc_research_word_pit_text`` 只提供可审计的 Oracle 原生文本事件；
抽取式清洗、Topic 标签和八段 FeaturePack 先由 owner harness 写入 CacheWriter
管理的冻结 staging（v1.7.0 起控制面为 qodercli DeepSeek-V4-Flash；2585 篇
确定性继承自退役 codex 协议，9 篇 supplement 由 qodercli 全新清洗）。
本类仅做确定性合同校验和同构投影：

``index=(ann_date, biz_date, document_id)``，``columns=topic_code``，每个非空
单元格是一篇报告在该 channel 下的文本。同一文档允许一个 primary 和一个
secondary Topic，因此文本可以同时出现在两列，但四个矩阵的轴必须逐元素相同。
"""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError
from quant_core.runtime import resolve_cache_dir


SOURCE_MATRIX = "mac_cn_doc_research_word_pit_text"
STAGING_CACHE = ("panyue", "agent", "market_research_training_v1_2_staging")
STAGING_SCHEMA_VERSION = "research_corpus_staging.v1"
STAGING_PUBLISHED_RUN = "published_run.json"
OUTPUT_CHANNELS = {
    "mac_cn_doc_research_pit_title": "title",
    "mac_cn_doc_research_pit_body": "clean_body",
    "mac_cn_doc_research_pit_summary": "summary_text",
    "mac_cn_doc_research_pit_reference": "reference_text",
}
REQUIRED_SOURCE_COLUMNS = (
    "title",
    "content_text",
    "canonical_content_hash",
    "topic_titles_json",
    "source_document_type",
    "publish_ts",
)
REQUIRED_DOCUMENT_COLUMNS = (
    "document_id",
    "ann_date",
    "biz_date",
    "config_hash",
    "corpus_config_hash",
    "topic_registry_version",
    "pipeline_contract_hash",
    "source_record_hash",
    "primary_topic_code",
    "secondary_topic_code",
    "title",
    "clean_body",
    "summary_text",
    "reference_text",
)


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _text(value: Any, *, default: str = "") -> str:
    if value is None:
        return default
    try:
        if bool(pd.isna(value)):
            return default
    except (TypeError, ValueError):
        pass
    return str(value)


def _source_record_hash(index: tuple[Any, ...], row: pd.Series) -> str:
    payload = {
        "index": [_text(value) for value in index],
        "title": _text(row.get("title")),
        "content_hash": _text(row.get("canonical_content_hash")),
        "topic_titles_json": _text(row.get("topic_titles_json"), default="[]"),
        "source_document_type": _text(row.get("source_document_type")),
        "publish_ts": _text(row.get("publish_ts"), default=_text(index[0])),
    }
    return sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def compute_source_matrix_hash(source_frame: pd.DataFrame) -> str:
    """复核 staging 绑定的统一 Word 源矩阵身份。"""

    missing = set(REQUIRED_SOURCE_COLUMNS) - set(source_frame.columns)
    if missing:
        raise MatrixBuildError(f"统一 Word 源 matrix 缺字段: {sorted(missing)}")
    digest = sha256()
    for index, row in source_frame.sort_index(kind="stable").iterrows():
        payload = {
            "index": [_text(value) for value in index],
            "title": _text(row["title"]),
            "content_hash": _text(row["canonical_content_hash"]),
            "topic_titles_json": _text(
                row["topic_titles_json"],
                default="[]",
            ),
            "source_document_type": _text(row["source_document_type"]),
            "publish_ts": _text(row["publish_ts"]),
        }
        digest.update(_canonical_json(payload).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _filter_source_corpus(
    source_frame: pd.DataFrame,
    staging_manifest: Mapping[str, Any],
) -> pd.DataFrame:
    if "publish_ts" not in source_frame:
        raise MatrixBuildError("统一 Word 源 matrix 缺 publish_ts")
    start_raw = staging_manifest.get("corpus_start")
    end_raw = staging_manifest.get("corpus_end")
    if not start_raw or not end_raw:
        raise MatrixBuildError("Terra staging 缺 corpus_start/corpus_end")
    publish_ts = pd.to_datetime(
        source_frame["publish_ts"],
        errors="coerce",
    )
    if publish_ts.isna().any():
        raise MatrixBuildError("统一 Word 源 matrix 含非法 publish_ts")
    if getattr(publish_ts.dt, "tz", None) is not None:
        publish_ts = publish_ts.dt.tz_convert(
            "Asia/Shanghai"
        ).dt.tz_localize(None)
    filtered = source_frame.loc[
        publish_ts.between(
            pd.Timestamp(start_raw),
            pd.Timestamp(end_raw),
            inclusive="both",
        )
    ]
    if filtered.empty:
        raise MatrixBuildError("Terra staging 对应 corpus 为空")
    return filtered


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise MatrixBuildError(f"Terra staging 缺文件: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise MatrixBuildError(f"Terra staging JSON 非法: {path}") from exc
    if not isinstance(value, dict):
        raise MatrixBuildError(f"Terra staging JSON 顶层必须是对象: {path}")
    return value


def _load_frozen_staging(
    root: Path,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any], dict[str, Any]]:
    pointer: dict[str, Any] | None = None
    if not (root / "documents.parquet").is_file():
        pointer = _read_json(root / STAGING_PUBLISHED_RUN)
        if pointer.get("schema_version") != "published_corpus_run.v1":
            raise MatrixBuildError("Terra published run pointer schema 非法")
        relative = Path(str(pointer.get("relative_run_path") or ""))
        if relative.is_absolute() or ".." in relative.parts:
            raise MatrixBuildError("Terra published run pointer 越界")
        resolved = (root / relative).resolve()
        try:
            resolved.relative_to(root.resolve())
        except ValueError as exc:
            raise MatrixBuildError("Terra published run pointer 越界") from exc
        root = resolved
    required = (
        root / "documents.parquet",
        root / "topic_registry.parquet",
    )
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise MatrixBuildError(
            "Terra staging 尚未封版，禁止构建正式资料矩阵: "
            f"{missing}"
        )
    documents = pd.read_parquet(required[0])
    registry = pd.read_parquet(required[1])
    staging_manifest = _read_json(root / "staging_manifest.json")
    topic_manifest = _read_json(root / "topic_registry_manifest.json")
    if pointer is not None:
        expected = {
            "corpus_config_hash": staging_manifest.get(
                "corpus_config_hash"
            ),
            "source_matrix_hash": staging_manifest.get(
                "source_matrix_hash"
            ),
            "topic_registry_version": staging_manifest.get(
                "topic_registry_version"
            ),
        }
        mismatches = {
            key: {"expected": value, "actual": pointer.get(key)}
            for key, value in expected.items()
            if pointer.get(key) != value
        }
        if mismatches:
            raise MatrixBuildError(
                "Terra published run pointer 身份不一致: "
                + repr(mismatches)
            )
    return documents, registry, staging_manifest, topic_manifest


def _normalized_documents(documents: pd.DataFrame) -> pd.DataFrame:
    missing = set(REQUIRED_DOCUMENT_COLUMNS) - set(documents.columns)
    if missing:
        raise MatrixBuildError(f"Terra documents staging 缺字段: {sorted(missing)}")
    out = documents.copy()
    out["document_id"] = out["document_id"].map(_text)
    if out["document_id"].eq("").any() or out["document_id"].duplicated().any():
        raise MatrixBuildError("Terra documents staging 的 document_id 为空或重复")
    return out.set_index("document_id", drop=False).sort_index(kind="stable")


def _topic_codes(topic_registry: pd.DataFrame) -> tuple[str, ...]:
    if "topic_code" not in topic_registry.columns:
        raise MatrixBuildError("TopicRegistry staging 缺 topic_code")
    codes = tuple(_text(value) for value in topic_registry["topic_code"].tolist())
    if not codes or any(not code for code in codes):
        raise MatrixBuildError("TopicRegistry topic_code 为空")
    if len(codes) != len(set(codes)):
        raise MatrixBuildError("TopicRegistry topic_code 重复")
    if codes.count("UNKNOWN") != 1:
        raise MatrixBuildError("TopicRegistry 必须且只能包含一个 UNKNOWN")
    return codes


def _validate_frozen_contract(
    source_frame: pd.DataFrame,
    documents: pd.DataFrame,
    codes: tuple[str, ...],
    staging_manifest: Mapping[str, Any],
    topic_manifest: Mapping[str, Any],
) -> tuple[str, str]:
    if source_frame.index.names != ["ann_date", "biz_date", "document_id"]:
        raise MatrixBuildError(
            "统一 Word 源 matrix 必须使用 "
            "index=(ann_date,biz_date,document_id)"
        )
    if not source_frame.index.is_unique:
        raise MatrixBuildError("统一 Word 源 matrix 事件索引不唯一")
    if staging_manifest.get("schema_version") != STAGING_SCHEMA_VERSION:
        raise MatrixBuildError("Terra staging schema_version 不兼容")
    if staging_manifest.get("source_matrix") != SOURCE_MATRIX:
        raise MatrixBuildError("Terra staging 绑定了错误的源 matrix")
    if staging_manifest.get("require_complete") is not True:
        raise MatrixBuildError("正式资料矩阵只接受 require_complete=true 的 staging")
    if int(staging_manifest.get("incomplete_record_count", -1)) != 0:
        raise MatrixBuildError("Terra staging 仍有未完成文档")

    source_hash = compute_source_matrix_hash(source_frame)
    if staging_manifest.get("source_matrix_hash") != source_hash:
        raise MatrixBuildError("Terra staging 与当前统一 Word 源 matrix 哈希不一致")
    config_hash = _text(staging_manifest.get("config_hash"))
    corpus_config_hash = _text(
        staging_manifest.get("corpus_config_hash")
    )
    registry_version = _text(staging_manifest.get("topic_registry_version"))
    pipeline_contract_hash = _text(
        staging_manifest.get("pipeline_contract_hash")
    )
    if (
        not config_hash
        or not corpus_config_hash
        or not registry_version
        or len(pipeline_contract_hash) != 64
    ):
        raise MatrixBuildError(
            "Terra staging 缺 producer/corpus/topic/pipeline contract 身份"
        )

    expected_count = len(source_frame)
    count_fields = {
        "source_document_count": expected_count,
        "complete_record_count": expected_count,
    }
    for field, expected in count_fields.items():
        if int(staging_manifest.get(field, -1)) != expected:
            raise MatrixBuildError(
                f"Terra staging {field} 不等于源文档数 {expected}"
            )
    if len(documents) != expected_count:
        raise MatrixBuildError("Terra documents staging 行数与源 matrix 不一致")

    source_ids = pd.Index(
        source_frame.index.get_level_values("document_id").map(_text),
        dtype="object",
    )
    if set(source_ids) != set(documents.index):
        raise MatrixBuildError("Terra documents staging 与源 matrix 文档集合不一致")
    producer_hashes = documents["config_hash"].map(_text)
    if producer_hashes.eq("").any():
        raise MatrixBuildError("Terra documents staging 缺 producer config 身份")
    if not documents["corpus_config_hash"].map(_text).eq(
        corpus_config_hash
    ).all():
        raise MatrixBuildError("Terra documents staging 出现跨语料配置污染")
    if not documents["topic_registry_version"].map(_text).eq(registry_version).all():
        raise MatrixBuildError("Terra documents staging 出现跨 TopicRegistry 污染")
    if not documents["pipeline_contract_hash"].map(_text).eq(
        pipeline_contract_hash
    ).all():
        raise MatrixBuildError("Terra documents staging 出现跨 pipeline 污染")

    topic_expected = {
        "corpus_config_hash": corpus_config_hash,
        "source_matrix_hash": source_hash,
        "corpus_start": staging_manifest.get("corpus_start"),
        "corpus_end": staging_manifest.get("corpus_end"),
        "registry_version": registry_version,
    }
    for field, expected in topic_expected.items():
        if _text(topic_manifest.get(field)) != expected:
            raise MatrixBuildError(f"TopicRegistry manifest {field} 不一致")

    code_set = set(codes)
    for index, source_row in source_frame.sort_index(kind="stable").iterrows():
        document_id = _text(index[2])
        staged = documents.loc[document_id]
        if _text(staged["source_record_hash"]) != _source_record_hash(index, source_row):
            raise MatrixBuildError(f"文档 {document_id} 的源记录哈希漂移")
        primary = _text(staged["primary_topic_code"])
        secondary = _text(staged["secondary_topic_code"])
        if primary not in code_set:
            raise MatrixBuildError(f"文档 {document_id} 缺合法 primary topic_code")
        if secondary and secondary not in code_set:
            raise MatrixBuildError(f"文档 {document_id} 的 secondary topic_code 非法")
        if secondary and secondary == primary:
            raise MatrixBuildError(f"文档 {document_id} 的主次 Topic 重复")
        if pd.Timestamp(staged["ann_date"]) != pd.Timestamp(index[0]):
            raise MatrixBuildError(f"文档 {document_id} 的 ann_date 漂移")
        if pd.Timestamp(staged["biz_date"]) != pd.Timestamp(index[1]):
            raise MatrixBuildError(f"文档 {document_id} 的 biz_date 漂移")
    return config_hash, registry_version


def project_research_document_matrices(
    source_frame: pd.DataFrame,
    documents: pd.DataFrame,
    topic_registry: pd.DataFrame,
    staging_manifest: Mapping[str, Any],
    topic_manifest: Mapping[str, Any],
) -> dict[str, pd.DataFrame]:
    """把冻结 staging 确定性投影为四个轴完全相同的文本矩阵。"""

    staged = _normalized_documents(documents)
    codes = _topic_codes(topic_registry)
    _validate_frozen_contract(
        source_frame,
        staged,
        codes,
        staging_manifest,
        topic_manifest,
    )

    frames = {
        matrix_name: pd.DataFrame(
            pd.NA,
            index=source_frame.index.copy(),
            columns=list(codes),
            dtype="object",
        )
        for matrix_name in OUTPUT_CHANNELS
    }
    for position, index in enumerate(source_frame.index):
        document_id = _text(index[2])
        record = staged.loc[document_id]
        assigned = [_text(record["primary_topic_code"])]
        secondary = _text(record["secondary_topic_code"])
        if secondary:
            assigned.append(secondary)
        for matrix_name, field in OUTPUT_CHANNELS.items():
            value = _text(record[field]).rstrip()
            for topic_code in assigned:
                frames[matrix_name].iat[
                    position,
                    frames[matrix_name].columns.get_loc(topic_code),
                ] = value

    axes = [
        (tuple(frame.index), tuple(frame.columns))
        for frame in frames.values()
    ]
    if any(axis != axes[0] for axis in axes[1:]):
        raise MatrixBuildError("四个资料矩阵未保持完全同构")
    return frames


class AgentMarketResearchTrainingDocumentMatrices(BaseMatrix):
    """标题、正文、八段摘要、参考证据四个同构 owner-derived matrix。"""

    matrix_name = "mac_cn_doc_research_pit_title"
    source = "derived"
    author = "panyue"
    version = "v1.2.1"
    matrix_source = (
        "mac_cn_doc_research_word_pit_text + frozen qodercli DeepSeek staging"
    )
    transform_desc = (
        "校验 config/source/TopicRegistry/逐文档哈希后，将每篇报告按 "
        "primary/optional-secondary topic_code 投影为四个同轴文本矩阵；"
        "v1.2.1 起单元格文本统一 rstrip 尾部空白（SPEC v4.4.4 §4.5④，"
        "恢复 TopicRegistry 冻结时刻序列化口径）"
    )
    derivation = (
        "index=(ann_date,biz_date,document_id); columns=topic_code; "
        "cell=one report channel text; no aggregation and no future fill"
    )
    owner_code = "AGENT_MARKET_RESEARCH_TRAINING_V1_2"
    rebuild_hint = (
        ".venv/bin/python3 -m quant_core.matrix build "
        "mac_cn_doc_research_pit_title --force"
    )
    scope = "MAC Article + Report 文本研究资料"
    adjusted = "not applicable"
    frequency = "event/document"
    known_limitations = (
        "同一文档若含 secondary Topic，其文本会同时出现在两个 topic_code 列。",
        "拒绝或证据不足文档保留同一事件索引，对应 channel 可以是空字符串。",
        "所有正式消费必须通过 MatrixAdapter 并按 ann_date 严格 PIT 过滤。",
    )
    dependencies = (
        MatrixDependency(ref="mac_cn_doc_research_word_pit_text", ref_type="matrix"),
    )
    outputs = (
        MatrixOutput(
            matrix_name="mac_cn_doc_research_pit_title",
            md_overrides={
                "transform_desc": "每篇报告的原始标题按冻结 TopicRegistry 投影",
            },
        ),
        MatrixOutput(
            matrix_name="mac_cn_doc_research_pit_body",
            md_overrides={
                "transform_desc": (
                    "Terra 仅以 source-span keep/drop 抽取式清洗正文后按 Topic 投影"
                ),
            },
        ),
        MatrixOutput(
            matrix_name="mac_cn_doc_research_pit_summary",
            md_overrides={
                "transform_desc": (
                    "完整金融报告八段 FeaturePack 的稳定 JSON 文本按 Topic 投影"
                ),
            },
        ),
        MatrixOutput(
            matrix_name="mac_cn_doc_research_pit_reference",
            md_overrides={
                "transform_desc": (
                    "FeaturePack EvidenceItem 的稳定 JSON 文本按 Topic 投影"
                ),
            },
        ),
    )

    def build(self, ctx: Any) -> dict[str, pd.DataFrame]:
        source_frame = ctx.load_matrix(SOURCE_MATRIX, keep_ann=True)
        staging_root = resolve_cache_dir(*STAGING_CACHE)
        documents, registry, manifest, topic_manifest = _load_frozen_staging(
            staging_root
        )
        source_frame = _filter_source_corpus(source_frame, manifest)
        return project_research_document_matrices(
            source_frame,
            documents,
            registry,
            manifest,
            topic_manifest,
        )

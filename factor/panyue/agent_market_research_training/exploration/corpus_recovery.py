"""少量 fail-closed Terra staging 记录的类型化恢复旁路。

另含研究员质量覆盖旁路（SPEC v4.4.1 §0 决策 5④）：对 complete 但
quality_status=reject 的记录，经研究员显式批准后将 quality_status 人工覆盖为
usable，不重跑清洗 annotation，复用既有 annotation 的 kept spans 仅补跑
八段摘要（FeaturePack）生成；覆盖依据与全部 hash 记入 recovery_audit_json。
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from .qoder_control_runtime import (
    QoderControlInvocation,
    QoderControlJsonRuntime,
)
from .config import ProjectConfig, load_project_config
from .corpus_pipeline import (
    CorpusPipelineError,
    CorpusStagingStore,
    ResearchCorpusProcessor,
    corpus_pipeline_contract_hash,
    split_source_spans,
    _source_record_hash,
)
from .data_annotation import OUTPUT_SCHEMA_PATH as ANNOTATION_SCHEMA_PATH
from .resource_guard import ResourceGuard


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "config.yaml"
PROMPT_DIR = Path(__file__).with_name("prompts")
QUALITY_PROMPT_PATH = (
    PROMPT_DIR / "document_quality_recovery.system.v1.txt"
)
QUALITY_SCHEMA_PATH = (
    PROMPT_DIR / "document_quality_recovery.v1.schema.json"
)
RECOVERY_SCHEMA = "corpus_recovery_audit.v1"
_SPAN_ORDINAL = re.compile(r"^span_(\d{5})_")


class CorpusRecoveryError(RuntimeError):
    """恢复输入、确定性 ID 纠正或质量裁决不满足收窄合同。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def recovery_contract_hash() -> str:
    digest = sha256()
    for path in (
        Path(__file__),
        QUALITY_PROMPT_PATH,
        QUALITY_SCHEMA_PATH,
    ):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def repair_annotation_span_ids(
    payload: Mapping[str, Any],
    known_span_ids: Sequence[str],
) -> tuple[dict[str, Any], tuple[dict[str, str], ...]]:
    """仅按唯一五位序号纠正校验码；不触碰任何标签或正文。"""

    normalized = json.loads(_canonical_json(payload))
    decisions = normalized.get("source_span_decisions")
    if not isinstance(decisions, list):
        raise CorpusRecoveryError("annotation 缺 source_span_decisions")
    known = set(map(str, known_span_ids))
    by_ordinal: dict[str, list[str]] = {}
    for span_id in known:
        match = _SPAN_ORDINAL.match(span_id)
        if match:
            by_ordinal.setdefault(match.group(1), []).append(span_id)
    repairs: list[dict[str, str]] = []
    for decision in decisions:
        if not isinstance(decision, dict):
            raise CorpusRecoveryError("annotation decision 不是对象")
        original = str(decision.get("source_span_id") or "")
        if original in known:
            continue
        match = _SPAN_ORDINAL.match(original)
        candidates = by_ordinal.get(match.group(1), []) if match else []
        if len(candidates) != 1:
            continue
        repaired = candidates[0]
        decision["source_span_id"] = repaired
        repairs.append({"original": original, "repaired": repaired})
    return normalized, tuple(repairs)


def validate_quality_recovery(
    document_id: str,
    payload: Mapping[str, Any],
) -> dict[str, str]:
    expected = {
        "schema_version",
        "document_id",
        "quality_status",
        "reason_code",
        "reason",
    }
    if set(payload) != expected:
        raise CorpusRecoveryError("quality recovery 字段不匹配")
    if payload["schema_version"] != "document_quality_recovery.v1":
        raise CorpusRecoveryError("quality recovery schema 非法")
    if payload["document_id"] != document_id:
        raise CorpusRecoveryError("quality recovery document_id 不匹配")
    status = str(payload["quality_status"])
    if status not in {"usable", "suspect", "insufficient", "reject"}:
        raise CorpusRecoveryError("quality recovery status 非法")
    reason = str(payload["reason"]).strip()
    if not reason or len(reason) > 280:
        raise CorpusRecoveryError("quality recovery reason 非法")
    return {key: str(payload[key]) for key in expected}


class _RecoveringRuntime:
    def __init__(
        self,
        base: QoderControlJsonRuntime,
        *,
        quality_override: str | None,
    ) -> None:
        self.base = base
        self.quality_override = quality_override
        self.annotation_repairs: tuple[dict[str, str], ...] = tuple()
        self.raw_annotation_response_hash: str | None = None
        self.normalized_annotation_response_hash: str | None = None

    def invoke(
        self,
        cfg: ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt_path: str | Path,
        output_schema_path: str | Path,
    ) -> QoderControlInvocation:
        invocation = self.base.invoke(
            cfg,
            request,
            system_prompt_path=system_prompt_path,
            output_schema_path=output_schema_path,
        )
        if Path(output_schema_path).resolve() != ANNOTATION_SCHEMA_PATH.resolve():
            return invocation
        spans = request.get("input", {}).get("source_spans", [])
        known_ids = [str(item["source_span_id"]) for item in spans]
        normalized, repairs = repair_annotation_span_ids(
            invocation.payload,
            known_ids,
        )
        if self.quality_override in {"insufficient", "reject"}:
            normalized["quality_status"] = self.quality_override
        normalized_hash = _hash_json(normalized)
        self.annotation_repairs = repairs
        self.raw_annotation_response_hash = invocation.response_hash
        self.normalized_annotation_response_hash = normalized_hash
        return replace(
            invocation,
            payload=normalized,
            response_hash=normalized_hash,
        )


class _RecoveryAuditStore(CorpusStagingStore):
    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        audit_provider: Any,
    ) -> None:
        super().__init__(cfg)
        self.audit_provider = audit_provider

    def write_record(
        self,
        cfg: ProjectConfig,
        record: Mapping[str, Any],
    ) -> Path:
        enriched = dict(record)
        audit = dict(self.audit_provider())
        enriched["recovery_contract_hash"] = recovery_contract_hash()
        enriched["recovery_audit_json"] = _canonical_json(audit)
        return super().write_record(cfg, enriched)


def _quality_request(
    cfg: ProjectConfig,
    *,
    document_id: str,
    title: str,
    source_spans: Sequence[Any],
) -> dict[str, Any]:
    return {
        "schema_version": "document_quality_recovery.v1",
        "input": {
            "document_id": document_id,
            "title": title,
            "source_spans": [
                {
                    "source_span_id": span.source_span_id,
                    "text": span.text,
                }
                for span in source_spans
            ],
        },
        "runtime": {
            "executor": "qodercli",
            "model": cfg.get("models.control.data_cleaner_labeler.model"),
            "reasoning_effort": cfg.get(
                "models.control.data_cleaner_labeler.reasoning_effort"
            ),
            "config_hash": cfg.config_hash,
        },
    }


def recover_failed_documents(
    cfg: ProjectConfig,
    *,
    document_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    ResourceGuard(cfg).require_capacity(
        cfg,
        stage="terra_staging_recovery",
        estimated_stage_peak_rss_mb=1024.0,
    )
    base_runtime = QoderControlJsonRuntime(cfg)
    probe_store = CorpusStagingStore(cfg)
    probe_processor = ResearchCorpusProcessor(
        cfg,
        runtime=base_runtime,
        store=probe_store,
    )
    source = probe_processor.load_source(cfg)
    registry, source_hash = probe_processor.ensure_topic_registry(cfg, source)
    selected = list(document_ids or ())
    if not selected:
        selected = [
            str(index[2])
            for index, _ in source.sort_index(kind="stable").iterrows()
            if (
                (record := probe_store.load_record(cfg, str(index[2])))
                is not None
                and record.get("status") == "failed"
            )
        ]
    if not selected:
        return {"status": "nothing_to_recover", "documents": []}

    source_by_id = {
        str(index[2]): (index, row)
        for index, row in source.iterrows()
        if str(index[2]) in set(selected)
    }
    results: list[dict[str, Any]] = []
    for document_id in selected:
        if document_id not in source_by_id:
            raise CorpusRecoveryError(f"恢复文档不在 source corpus: {document_id}")
        failed = probe_store.load_record(cfg, document_id)
        if failed is None or failed.get("status") != "failed":
            raise CorpusRecoveryError(f"恢复入口只接受 failed 记录: {document_id}")
        index, row = source_by_id[document_id]
        source_spans = split_source_spans(str(row.get("content_text") or ""))
        quality_invocation: QoderControlInvocation | None = None
        quality_payload: dict[str, str] | None = None
        if (
            failed.get("error_type") == "FeaturePackError"
            and "conclusions 为空" in str(failed.get("error_message") or "")
        ):
            quality_invocation = base_runtime.invoke(
                cfg,
                _quality_request(
                    cfg,
                    document_id=document_id,
                    title=str(row.get("title") or ""),
                    source_spans=source_spans,
                ),
                system_prompt_path=QUALITY_PROMPT_PATH,
                output_schema_path=QUALITY_SCHEMA_PATH,
            )
            quality_payload = validate_quality_recovery(
                document_id,
                quality_invocation.payload,
            )
        quality_override = (
            quality_payload["quality_status"]
            if quality_payload
            and quality_payload["quality_status"] in {"insufficient", "reject"}
            else None
        )
        runtime = _RecoveringRuntime(
            base_runtime,
            quality_override=quality_override,
        )

        def audit() -> dict[str, Any]:
            return {
                "schema_version": RECOVERY_SCHEMA,
                "document_id": document_id,
                "base_pipeline_contract_hash": corpus_pipeline_contract_hash(),
                "recovery_contract_hash": recovery_contract_hash(),
                "original_failure": {
                    "error_type": failed.get("error_type"),
                    "error_message": failed.get("error_message"),
                },
                "annotation_id_repairs": list(runtime.annotation_repairs),
                "raw_annotation_response_hash": (
                    runtime.raw_annotation_response_hash
                ),
                "normalized_annotation_response_hash": (
                    runtime.normalized_annotation_response_hash
                ),
                "quality_recovery": quality_payload,
                "quality_recovery_invocation": (
                    {
                        "model": quality_invocation.model,
                        "reasoning_effort": quality_invocation.reasoning_effort,
                        "prompt_hash": quality_invocation.prompt_hash,
                        "request_hash": quality_invocation.request_hash,
                        "response_hash": quality_invocation.response_hash,
                    }
                    if quality_invocation
                    else None
                ),
            }

        store = _RecoveryAuditStore(cfg, audit_provider=audit)
        processor = ResearchCorpusProcessor(
            cfg,
            runtime=runtime,
            store=store,
        )
        counters = processor.process(
            cfg,
            source,
            registry,
            document_ids=[document_id],
            resume=False,
        )
        record = store.load_record(cfg, document_id)
        results.append(
            {
                "document_id": document_id,
                "status": record.get("status") if record else "missing",
                "counters": counters,
                "quality_override": quality_override,
                "annotation_id_repairs": list(runtime.annotation_repairs),
            }
        )

    manifest = {
        "schema_version": "corpus_recovery_manifest.v1",
        "config_hash": cfg.config_hash,
        "corpus_config_hash": cfg.corpus_config_hash,
        "source_matrix_hash": source_hash,
        "topic_registry_version": registry.registry_version,
        "base_pipeline_contract_hash": corpus_pipeline_contract_hash(),
        "recovery_contract_hash": recovery_contract_hash(),
        "documents": results,
    }
    path = probe_store.root / "recovery_manifest.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2)
        + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)
    manifest["status"] = (
        "recovered"
        if all(item["status"] == "complete" for item in results)
        else "incomplete"
    )
    return manifest


def apply_researcher_usable_override(
    cfg: ProjectConfig,
    *,
    document_ids: Sequence[str],
    override_basis: str,
) -> dict[str, Any]:
    """研究员批准的质量覆盖旁路：complete+reject → usable，仅补跑 FeaturePack。

    不重跑清洗 annotation；复用既有 annotation 的 kept spans 构建 target
    请求。每篇只产生一次 target 控制模型调用。
    """

    if not override_basis.strip():
        raise CorpusRecoveryError("研究员覆盖必须给出 override_basis")
    ResourceGuard(cfg).require_capacity(
        cfg,
        stage="terra_staging_researcher_override",
        estimated_stage_peak_rss_mb=1024.0,
    )
    runtime = QoderControlJsonRuntime(cfg)
    probe_store = CorpusStagingStore(cfg)
    processor = ResearchCorpusProcessor(
        cfg,
        runtime=runtime,
        store=probe_store,
    )
    source = processor.load_source(cfg)
    registry, source_hash = processor.ensure_topic_registry(cfg, source)
    if not document_ids:
        raise CorpusRecoveryError("研究员覆盖必须显式给出 document_id")

    source_by_id = {
        str(index[2]): (index, row)
        for index, row in source.iterrows()
        if str(index[2]) in set(document_ids)
    }
    results: list[dict[str, Any]] = []
    for document_id in document_ids:
        if document_id not in source_by_id:
            raise CorpusRecoveryError(f"覆盖文档不在 source corpus: {document_id}")
        record = probe_store.load_record(cfg, document_id)
        if record is None:
            raise CorpusRecoveryError(f"覆盖文档缺 staging 记录: {document_id}")
        if record.get("status") != "complete":
            raise CorpusRecoveryError(
                f"研究员覆盖只接受 complete 记录: {document_id}"
            )
        if record.get("quality_status") != "reject":
            raise CorpusRecoveryError(
                f"研究员覆盖只接受 quality_status=reject: {document_id}"
            )
        index, row = source_by_id[document_id]
        if record.get("source_record_hash") != _source_record_hash(index, row):
            raise CorpusRecoveryError(f"覆盖文档源记录哈希漂移: {document_id}")
        annotation = record.get("annotation_json")
        if isinstance(annotation, str):
            annotation = json.loads(annotation)
        if not isinstance(annotation, dict):
            raise CorpusRecoveryError(f"覆盖文档 annotation 非法: {document_id}")
        if str(annotation.get("document_id") or "") != document_id:
            raise CorpusRecoveryError(f"覆盖文档 annotation id 不匹配: {document_id}")
        kept_ids = {
            str(decision.get("source_span_id") or "")
            for decision in annotation.get("source_span_decisions") or ()
            if isinstance(decision, dict) and decision.get("action") == "keep"
        }
        source_spans = split_source_spans(str(row.get("content_text") or ""))
        known_ids = {span.source_span_id for span in source_spans}
        if not kept_ids <= known_ids:
            raise CorpusRecoveryError(
                f"覆盖文档 annotation kept spans 越出源 spans: {document_id}"
            )
        kept_spans = tuple(
            span for span in source_spans if span.source_span_id in kept_ids
        )
        if not kept_spans or not str(record.get("clean_body") or "").strip():
            raise CorpusRecoveryError(
                f"覆盖文档无有效正文/kept spans: {document_id}"
            )
        target_request = processor.target_extractor.build_request(
            cfg,
            document_id=document_id,
            title=str(row.get("title") or ""),
            publish_ts=str(row.get("publish_ts") or index[0]),
            report_type=str(row.get("source_document_type") or ""),
            authors_or_institution=str(row.get("uploader") or "") or None,
            source_spans=kept_spans,
        )
        (
            feature_pack,
            target_invocation,
            target_validation_audit,
        ) = processor._invoke_target_with_validation_retry(
            cfg,
            target_request=target_request,
            document_id=document_id,
            source_spans=kept_spans,
        )

        def audit(
            *,
            _document_id: str = document_id,
            _record: Mapping[str, Any] = record,
            _invocation: QoderControlInvocation = target_invocation,
        ) -> dict[str, Any]:
            return {
                "schema_version": RECOVERY_SCHEMA,
                "document_id": _document_id,
                "override_type": "researcher_quality_override",
                "override_basis": override_basis,
                "original_quality_status": _record.get("quality_status"),
                "overridden_quality_status": "usable",
                "annotation_reused_without_reinvocation": True,
                "annotation_response_hash": _record.get(
                    "annotation_response_hash"
                ),
                "base_pipeline_contract_hash": corpus_pipeline_contract_hash(),
                "recovery_contract_hash": recovery_contract_hash(),
                "original_failure": None,
                "annotation_id_repairs": [],
                "raw_annotation_response_hash": None,
                "normalized_annotation_response_hash": None,
                "quality_recovery": None,
                "quality_recovery_invocation": None,
                "target_override_invocation": {
                    "model": _invocation.model,
                    "reasoning_effort": _invocation.reasoning_effort,
                    "prompt_hash": _invocation.prompt_hash,
                    "request_hash": _invocation.request_hash,
                    "response_hash": _invocation.response_hash,
                },
            }

        store = _RecoveryAuditStore(cfg, audit_provider=audit)
        enriched = dict(record)
        enriched.update(
            {
                "quality_status": "usable",
                "summary_text": feature_pack.summary_text,
                "reference_text": feature_pack.reference_text,
                "feature_pack_json": _canonical_json(feature_pack.to_dict()),
                "target_model": target_invocation.model,
                "target_reasoning_effort": target_invocation.reasoning_effort,
                "target_cli_version": target_invocation.cli_version,
                "target_prompt_hash": target_invocation.prompt_hash,
                "target_request_hash": target_invocation.request_hash,
                "target_response_hash": target_invocation.response_hash,
                "target_wall_time_ms": target_invocation.wall_time_ms,
                "target_validation_attempt_count": len(target_validation_audit),
                "target_validation_audit_json": _canonical_json(
                    list(target_validation_audit)
                ),
            }
        )
        store.write_record(cfg, enriched)
        results.append(
            {
                "document_id": document_id,
                "status": "complete",
                "override": "reject->usable",
                "feature_pack_payload_hash": feature_pack.payload_hash,
                "target_request_hash": target_invocation.request_hash,
            }
        )

    manifest = {
        "schema_version": "corpus_researcher_override_manifest.v1",
        "config_hash": cfg.config_hash,
        "corpus_config_hash": cfg.corpus_config_hash,
        "source_matrix_hash": source_hash,
        "topic_registry_version": registry.registry_version,
        "base_pipeline_contract_hash": corpus_pipeline_contract_hash(),
        "recovery_contract_hash": recovery_contract_hash(),
        "override_basis": override_basis,
        "documents": results,
    }
    path = probe_store.root / "researcher_override_manifest.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2)
        + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)
    manifest["status"] = "overridden"
    return manifest


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="对少量 fail-closed Terra staging 记录执行类型化恢复"
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--experiment", default=None)
    parser.add_argument("--document-id", action="append", default=[])
    parser.add_argument(
        "--researcher-usable-override",
        action="store_true",
        help=(
            "研究员质量覆盖旁路：仅对 complete 且 quality_status=reject 的"
            "记录生效，覆盖为 usable 并仅补跑 FeaturePack；必须与 "
            "--override-basis 联用。"
        ),
    )
    parser.add_argument(
        "--override-basis",
        default=None,
        help="研究员覆盖依据（SPEC 版本与决策条目），覆盖模式必填。",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    cfg = load_project_config(args.config, experiment=args.experiment)
    if args.researcher_usable_override:
        if not args.override_basis:
            raise SystemExit("--researcher-usable-override 需要 --override-basis")
        result = apply_researcher_usable_override(
            cfg,
            document_ids=args.document_id,
            override_basis=str(args.override_basis),
        )
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
        return 0 if result["status"] == "overridden" else 2
    result = recover_failed_documents(
        cfg,
        document_ids=args.document_id,
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0 if result["status"] in {"recovered", "nothing_to_recover"} else 2


if __name__ == "__main__":
    raise SystemExit(main())


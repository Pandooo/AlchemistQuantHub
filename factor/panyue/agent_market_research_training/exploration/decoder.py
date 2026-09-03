"""冻结 Qoder decoder：只把 ReportPlan 表达为可读报告。"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Mapping

from .config import ConfigBound, ProjectConfig
from .context_network import ReportPlan
from .qoder_runtime import QoderInvocation, QoderJsonRuntime


DECODER_SCHEMA = "market_research_report.v1"
_PROMPT_DIR = Path(__file__).with_name("prompts")
DECODER_SYSTEM_PROMPT_PATH = _PROMPT_DIR / "frozen_decoder.system.v1.txt"


class DecoderError(RuntimeError):
    """decoder 输入、输出或引用违反冻结合同。"""


@dataclass(frozen=True)
class DecodedReport:
    schema_version: str
    config_hash: str
    plan_hash: str
    decoder_model: str
    report_markdown: str
    used_source_document_ids: tuple[str, ...]
    response_hash: str
    invocation: QoderInvocation | Any

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "config_hash": self.config_hash,
            "plan_hash": self.plan_hash,
            "decoder_model": self.decoder_model,
            "report_markdown": self.report_markdown,
            "used_source_document_ids": list(
                self.used_source_document_ids
            ),
            "response_hash": self.response_hash,
        }


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _plan_source_ids(plan: ReportPlan) -> set[str]:
    result: set[str] = set()
    for items in (
        plan.evidence,
        plan.conflicts,
        plan.causal_edges,
        plan.causal_chains,
        plan.conclusions,
    ):
        for item in items:
            source_ids = item.get("source_document_ids", [])
            if not isinstance(source_ids, list):
                raise DecoderError("ReportPlan source_document_ids 必须是数组")
            result.update(map(str, source_ids))
    return result


class FrozenReportDecoder(ConfigBound):
    """不参与 loss/backward 的单节点冻结表达器。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        runtime: QoderJsonRuntime | None = None,
    ) -> None:
        super().__init__(cfg)
        self.runtime = runtime or QoderJsonRuntime(cfg)
        self.system_prompt = DECODER_SYSTEM_PROMPT_PATH.read_text(
            encoding="utf-8"
        )

    def decode(
        self,
        cfg: ProjectConfig,
        *,
        plan: ReportPlan,
    ) -> DecodedReport:
        self.require_config(cfg)
        if plan.config_hash != cfg.config_hash:
            raise DecoderError("ReportPlan config_hash 不一致")
        request = {
            "schema_version": DECODER_SCHEMA,
            "runtime": {
                "executor": "qodercli",
                "model": cfg.get("models.decoder.model"),
                "config_hash": cfg.config_hash,
            },
            "report_plan": plan.to_dict(),
        }
        invocation = self.runtime.invoke(
            cfg,
            request,
            system_prompt=self.system_prompt,
            role="decoder",
        )
        payload = _validate_decoder_output(
            invocation.payload,
            plan=plan,
        )
        return DecodedReport(
            schema_version=DECODER_SCHEMA,
            config_hash=cfg.config_hash,
            plan_hash=plan.plan_hash,
            decoder_model=str(cfg.get("models.decoder.model")),
            report_markdown=payload["report_markdown"],
            used_source_document_ids=tuple(
                payload["used_source_document_ids"]
            ),
            response_hash=_hash_json(payload),
            invocation=invocation,
        )


def _validate_decoder_output(
    value: Mapping[str, Any],
    *,
    plan: ReportPlan,
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise DecoderError("decoder output 必须是对象")
    expected_fields = {
        "schema_version",
        "plan_hash",
        "report_markdown",
        "used_source_document_ids",
    }
    if set(value) != expected_fields:
        raise DecoderError(
            f"decoder output 字段不匹配: {sorted(set(value))}"
        )
    if value.get("schema_version") != DECODER_SCHEMA:
        raise DecoderError("decoder schema_version 不匹配")
    if value.get("plan_hash") != plan.plan_hash:
        raise DecoderError("decoder plan_hash 不匹配")
    markdown = value.get("report_markdown")
    if not isinstance(markdown, str) or not markdown.strip():
        raise DecoderError("decoder report_markdown 不得为空")
    raw_ids = value.get("used_source_document_ids")
    if (
        not isinstance(raw_ids, list)
        or any(not isinstance(item, str) or not item for item in raw_ids)
        or len(raw_ids) != len(set(raw_ids))
    ):
        raise DecoderError(
            "decoder used_source_document_ids 必须是去重字符串数组"
        )
    allowed = _plan_source_ids(plan)
    unknown = set(raw_ids) - allowed
    if unknown:
        raise DecoderError(
            f"decoder 引用 ReportPlan 外来源: {sorted(unknown)}"
        )
    for document_id in raw_ids:
        if document_id not in markdown:
            raise DecoderError(
                f"decoder 声明引用但正文未出现: {document_id}"
            )
    return {
        "schema_version": DECODER_SCHEMA,
        "plan_hash": plan.plan_hash,
        "report_markdown": markdown.strip(),
        "used_source_document_ids": sorted(raw_ids),
    }

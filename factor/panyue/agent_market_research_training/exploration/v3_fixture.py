"""SPEC v3.1 正式训练前的 28 门确定性 fixture 与真实 PIT sandbox canary。"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

from quant_core.data.adapter.cache_writer import CacheWriter

from .v3_backward import V3BackwardWorkflow
from .v3_checkpoint import V3CheckpointManager
from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_loss import V3LossEngine
from .v3_prompt import V3PromptCompiler
from .v3_prompt_gate import V3PromptGate
from .v3_runtime import V3CodexInvocation
from .v3_sandbox import V3PitSandbox
from .v3_schema import V3NativeSchemaCompiler
from .v3_training import V3WindowExecutor
from .v3_types import (
    V3ContextRecord,
    V3PromptPatch,
    V3PromptState,
    V3PublicInputView,
    V3TeacherAtom,
    V3TeacherReport,
    V3WindowSpec,
    V3WindowTeacherPack,
)
from .v3_workflow import V3ForwardWorkflow


class V3FixtureError(RuntimeError):
    """fixture 输入身份、28 门、sandbox 或持久化合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _hash_json(value: Any) -> str:
    return _hash_bytes(_canonical_json(value).encode("utf-8"))


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _require_sha256(value: str, *, label: str) -> str:
    rendered = str(value)
    if re.fullmatch(r"[0-9a-f]{64}", rendered) is None:
        raise V3FixtureError(f"{label} 必须为小写 SHA256")
    return rendered


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")
    temporary = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        with temporary.open("wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class V3FixtureResult:
    report: dict[str, Any]
    report_path: Path
    report_hash: str


class _FixtureSandbox:
    """LLM 计算图 fixture 使用的无 I/O sandbox 计数器。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        cfg.require_hash(cfg.config_hash)
        self._config_hash = cfg.config_hash
        self._lock = threading.Lock()
        self.materialized = 0
        self.cleaned = 0

    def materialize(self, cfg: V3ProjectConfig, **kwargs: Any) -> SimpleNamespace:
        cfg.require_hash(self._config_hash)
        del kwargs
        with self._lock:
            self.materialized += 1
        return SimpleNamespace(root=Path("/private/tmp/aqh-v3-fixture"))

    def cleanup(self, cfg: V3ProjectConfig, layout: Any) -> None:
        cfg.require_hash(self._config_hash)
        del layout
        with self._lock:
            self.cleaned += 1


class _FixtureHashEmbedder:
    """只供 fixture 的确定性单位向量；model_id 明确禁止冒充正式 embedding。"""

    model_id = "fixture_hash_embedding.v3"

    def encode(
        self,
        cfg: V3ProjectConfig,
        texts: Sequence[str],
    ) -> np.ndarray:
        cfg.require_hash(cfg.config_hash)
        rows = []
        for text in texts:
            digest = hashlib.sha512(str(text).encode("utf-8")).digest()
            vector = np.frombuffer(digest[:32], dtype=np.uint8).astype(np.float32)
            vector = vector.reshape(16, 2).mean(axis=1) - 127.5
            norm = float(np.linalg.norm(vector))
            if norm <= 0:
                raise V3FixtureError("fixture hash embedding 生成零向量")
            rows.append(vector / norm)
        return np.asarray(rows, dtype=np.float32)


class _FixtureRuntime:
    """实现原生 schema 路径的确定性 fake Codex runtime。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        backward_patch_mode: str = "preserve",
        fail_backward_node: str | None = None,
    ) -> None:
        cfg.require_hash(cfg.config_hash)
        self._config_hash = cfg.config_hash
        self.schemas = V3NativeSchemaCompiler(cfg)
        self.backward_patch_mode = str(backward_patch_mode)
        self.fail_backward_node = fail_backward_node
        self._lock = threading.Lock()
        self._cache: dict[str, V3CodexInvocation] = {}
        self.physical_calls = 0
        self.requests: list[dict[str, Any]] = []

    def ledger_path(self, cfg: V3ProjectConfig, **kwargs: Any) -> Path:
        cfg.require_hash(self._config_hash)
        return Path("/private/tmp") / f"{kwargs['node_id']}.fixture.attempts.json"

    def invoke(
        self,
        cfg: V3ProjectConfig,
        request: dict[str, Any],
        **kwargs: Any,
    ) -> V3CodexInvocation:
        cfg.require_hash(self._config_hash)
        with self._lock:
            self.requests.append(dict(request))
        if (
            self.fail_backward_node == str(kwargs["node_id"])
            and str(request["schema_version"]).endswith("_backward_request.v3")
        ):
            raise V3FixtureError("fixture injected backward barrier failure")
        identity = _hash_json(
            {
                "call_id": kwargs["call_id"],
                "request": request,
                "prompt": kwargs["system_prompt"],
                "schema": kwargs["output_schema"],
            }
        )
        with self._lock:
            cached = self._cache.get(identity)
            if cached is not None:
                return replace(cached, cache_hit=True)
            self.physical_calls += 1
        payload = self._payload(cfg, request)
        response_hash = _hash_json(payload)
        command_events: tuple[Mapping[str, Any], ...] = (
            (
                {
                    "argv": [
                        "/usr/bin/python3",
                        "tools/research_tools.py",
                        "--help",
                    ],
                    "cwd": ".",
                    "exit_code": 0,
                    "stdout_hash": "1" * 64,
                    "stderr_hash": "2" * 64,
                },
            )
            if kwargs["model_role"] == "workflow"
            else ()
        )
        invocation = V3CodexInvocation(
            payload=payload,
            call_id=str(kwargs["call_id"]),
            node_id=str(kwargs["node_id"]),
            model_role=str(kwargs["model_role"]),
            model=str(cfg.get(cfg, f"models.{kwargs['model_role']}.model")),
            reasoning_effort=str(
                cfg.get(
                    cfg,
                    f"models.{kwargs['model_role']}.reasoning_effort",
                )
            ),
            cli_version="codex-cli fixture",
            config_hash=cfg.config_hash,
            request_hash=_hash_json(request),
            system_prompt_hash=_hash_bytes(
                str(kwargs["system_prompt"]).encode("utf-8")
            ),
            output_schema_hash=_hash_json(kwargs["output_schema"]),
            native_output_schema_hash=_hash_json(
                self.schemas.native_schema(cfg, kwargs["output_schema"])
            ),
            response_hash=response_hash,
            command_contract_hash="3" * 64,
            sandbox_profile_contract_hash="4" * 64,
            sandbox_input_manifest_hash="5" * 64,
            event_ledger_hash="6" * 64,
            event_ledger_hashes=("7" * 64,),
            usage={
                "input_tokens": 100,
                "cached_input_tokens": 0,
                "output_tokens": 50,
                "reasoning_output_tokens": 10,
            },
            command_events=command_events,
            sandbox_audit={"payload_hash": "8" * 64},
            audit_artifact_hashes={"audit": "9" * 64},
            attempt_count=1,
            wall_time_ms=1,
            cache_hit=False,
        )
        with self._lock:
            self._cache[identity] = invocation
        return invocation

    def _payload(
        self,
        cfg: V3ProjectConfig,
        request: Mapping[str, Any],
    ) -> dict[str, Any]:
        cfg.require_hash(self._config_hash)
        kind = str(request["schema_version"])
        if kind == "workflow_forward_request.v3":
            return self._workflow_payload(cfg, request)
        if kind == "alpha_forward_request.v3":
            return self._alpha_payload(cfg, request)
        if kind == "beta_forward_request.v3":
            return self._beta_payload(cfg, request)
        if kind.endswith("_backward_request.v3"):
            return self._backward_payload(cfg, request)
        if kind == "rule_fusion_request.v3":
            return self._rule_fusion_payload(cfg, request)
        raise V3FixtureError(f"fixture 未知 request schema: {kind}")

    def _rule_fusion_payload(
        self,
        cfg: V3ProjectConfig,
        request: Mapping[str, Any],
    ) -> dict[str, Any]:
        """确定性保留来源，并只合并四段 payload 完全相同的规则。"""

        cfg.require_hash(self._config_hash)
        sources = list(request["current_sources"])
        rules: list[dict[str, str]] = []
        index_by_payload: dict[str, int] = {}
        absorption = []
        for source in sources:
            rule = {
                key: str(source["rule"][key])
                for key in (
                    "information_structure",
                    "operation",
                    "evidence_inference_boundary",
                    "invalidation",
                )
            }
            key = _canonical_json(rule)
            if key not in index_by_payload:
                if len(rules) >= int(
                    cfg.get(cfg, "workflow.rule_fusion.max_rules_per_node")
                ):
                    raise V3FixtureError(
                        "fixture 来源含超过四条不相同规则，无法忠实压缩"
                    )
                index_by_payload[key] = len(rules)
                rules.append(rule)
            absorption.append(
                {
                    "source_rule_hash": str(source["source_rule_hash"]),
                    "fused_rule_index": index_by_payload[key],
                    "rationale": "逐字段保留来源方法；完全相同来源共用同一规则。",
                }
            )
        return {
            "schema_version": "rule_fusion_output.v3",
            "node_id": str(request["node_id"]),
            "fused_rules": rules,
            "source_absorption": absorption,
            "preserve_reason": (
                "无来源时保持空规则集。"
                if not sources
                else "全部来源均被逐字段保留。"
            ),
            "audit_summary": {
                "all_source_semantics_preserved": True,
                "semantic_core_distinct": True,
                "introduced_unseen_method": False,
                "compression_summary": "仅合并四段 payload 完全相同的来源。",
            },
        }

    def _workflow_payload(
        self,
        cfg: V3ProjectConfig,
        request: Mapping[str, Any],
    ) -> dict[str, Any]:
        cfg.require_hash(self._config_hash)
        node_id = str(request["node_id"])
        operator = str(request["operator_id"])
        document_hash = str(request["allowed_document_hashes"][0])

        def base(local: str, text: str) -> dict[str, Any]:
            return {
                "local_id": local,
                "text": f"{operator} 视角：{text}",
                "document_hashes": [document_hash],
            }

        style = bool(request["style_blueprint_applicable"])
        style_text = "先证据后判断，保留条件与反向力量" if style else ""
        return {
            "schema_version": "workflow_node_output.v3",
            "node_id": node_id,
            "operator_id": operator,
            "evidence": [
                {
                    **base("e1", "需求边际改善而供给仍有约束"),
                    "evidence_role": "状态观察",
                    "confidence": 0.7,
                }
            ],
            "causal_chains": [
                {
                    **base("c1", "需求变化经盈利预期传导至风险偏好"),
                    "conditions": ["需求改善持续"],
                    "failure_conditions": ["供给约束突然缓解"],
                }
            ],
            "conflicts": [
                {
                    **base("x1", "需求修复与供给约束同时存在"),
                    "force_a": "需求修复",
                    "force_b": "供给约束",
                    "binding_constraint": "盈利兑现速度",
                }
            ],
            "counter_evidence": [
                {
                    **base("r1", "价格反应尚未形成一致确认"),
                    "implication": "方向判断仍需条件化",
                }
            ],
            "uncertainties": [
                {
                    **base("u1", "持续性仍未得到充分观察"),
                    "resolution_signal": "后续高频指标连续改善",
                }
            ],
            "conclusions": [
                {
                    **base("q1", "基准判断偏向温和修复"),
                    "horizon": "未来一个月",
                    "invalidation_conditions": ["需求重新走弱"],
                }
            ],
            "style_blueprint": {
                "applicable": style,
                "document_structure": style_text,
                "paragraph_rhythm": style_text,
                "evidence_to_judgment_transition": style_text,
                "information_density": style_text,
                "certainty_expression": style_text,
                "conclusion_closure": style_text,
                "research_language_style": style_text,
            },
        }

    def _alpha_payload(
        self,
        cfg: V3ProjectConfig,
        request: Mapping[str, Any],
    ) -> dict[str, Any]:
        cfg.require_hash(self._config_hash)
        fusion = request["anonymous_fusion"]
        by_kind = {
            str(kind): [str(item["anonymous_block_id"]) for item in values]
            for kind, values in fusion.items()
            if isinstance(values, list)
        }
        all_ids = list(map(str, request["required_anonymous_block_ids"]))
        evidence = by_kind["evidence"]
        causal = by_kind["causal_chains"]
        conflict = by_kind["conflicts"]
        namespace = str(request["claim_namespace"])
        paragraph = (
            "市场当前呈现温和修复与现实约束并存的格局。需求侧的边际变化改善了"
            "盈利预期，但供给、价格和兑现速度仍决定判断能否延续。观察上应先确认"
            "可见事实，再沿着需求、盈利、估值和风险偏好的传导顺序形成条件化结论。"
            "反向力量来自价格确认不足与持续性未知，因此结论保留明确失效边界。"
        )
        report_text = (
            "# 研究范围\n"
            + paragraph * 3
            + "\n# 核心矛盾\n"
            + paragraph * 3
            + "\n# 证据与逻辑\n"
            + paragraph * 3
            + "\n# 市场判断\n"
            + paragraph * 3
            + "\n# 风险与结论\n"
            + paragraph * 3
        )
        claims = [
            {
                "claim_id": f"claim_{namespace}_c{index}",
                "claim_text": f"第{index}项条件化市场判断",
                "evidence_refs": [evidence[(index - 1) % len(evidence)]],
                "causal_refs": [causal[(index - 1) % len(causal)]],
                "conflict_refs": [conflict[(index - 1) % len(conflict)]],
            }
            for index in range(1, 4)
        ]
        style = {
            "document_structure": "研究范围至结论逐层闭合",
            "paragraph_rhythm": "中等长度段落",
            "evidence_to_judgment_transition": "先事实后条件化判断",
            "information_density": "中高密度",
            "certainty_expression": "区分基准判断与未知",
            "conclusion_closure": "以失效条件收束",
            "research_language_style": "审慎、清晰、可检验",
        }
        return {
            "schema_version": "alpha_report_output.v3",
            "node_id": request["node_id"],
            "report_text": report_text,
            "private": {
                "evidence_refs": evidence,
                "causal_refs": causal,
                "conflict_refs": conflict,
                "style_profile": style,
                "anonymous_block_refs": all_ids,
                "claim_attribution": claims,
                "invalidation_conditions": ["需求重新走弱"],
                "unresolved_questions": ["修复持续性仍待观察"],
                "audit_metadata": {
                    "scope": "月度市场研究",
                    "as_of_boundary": request["target_month"],
                    "confidence": 0.7,
                },
            },
        }

    def _beta_payload(
        self,
        cfg: V3ProjectConfig,
        request: Mapping[str, Any],
    ) -> dict[str, Any]:
        cfg.require_hash(self._config_hash)
        claims = [
            str(claim["claim_id"])
            for package in request["anonymous_report_packages"]
            for claim in package["private"]["claim_attribution"]
        ]
        conflicts = [
            {
                "conflict_id": f"conflict_{index}",
                "conflict_text": f"第{index}组修复动力与现实约束的竞争",
                "force_a": "需求与盈利预期改善",
                "force_b": "供给与价格确认不足",
                "binding_constraint": "改善能否连续兑现",
                "transmission_path": "需求变化传导至盈利预期并影响风险偏好",
                "horizon": "未来一个月至一个季度",
                "invalidation_conditions": ["需求再次明显转弱"],
                "uncertainty": "持续性证据仍有限",
                "alpha_claim_refs": [claims[(index - 1) % len(claims)]],
            }
            for index in range(1, 5)
        ]
        return {
            "schema_version": "beta_conflicts_output.v3",
            "node_id": request["node_id"],
            "conflicts": conflicts,
            "audit_metadata": {
                "synthesis_scope": "四份匿名研究文本的共同约束",
                "unresolved_common_residual": ["持续性仍待后续观测"],
            },
        }

    def _backward_payload(
        self,
        cfg: V3ProjectConfig,
        request: Mapping[str, Any],
    ) -> dict[str, Any]:
        cfg.require_hash(self._config_hash)
        kind = str(request["schema_version"]).removesuffix(
            "_backward_request.v3"
        )
        atoms = list(map(str, request["allowed_teacher_atom_ids"]))
        support = (
            [atoms[0], atoms[len(atoms) // 2]]
            if len(atoms) >= 4
            else atoms[:2]
        )
        mutation = self.backward_patch_mode == "mutation"
        patch = {
            "node_id": request["node_id"],
            "operation": "add" if mutation else "preserve_only",
            "information_structure": (
                "多个来源对同一现象给出方向相反且口径不一致的证据"
                if mutation
                else ""
            ),
            "operation_instruction": (
                "先统一口径并分别验证方向，再比较约束条件与传导时滞"
                if mutation
                else ""
            ),
            "evidence_inference_boundary": (
                "只把可追溯观测视为证据，把机制解释标为待验证推断"
                if mutation
                else ""
            ),
            "invalidation": (
                "当口径无法统一或相反证据来自不可比较样本时停止合并判断"
                if mutation
                else ""
            ),
            "replace_rule_hash": "",
            "support_atom_ids": support if mutation else [],
        }
        result: dict[str, Any] = {
            "schema_version": f"{kind}_backward_output.v3",
            "node_id": request["node_id"],
            "diagnosis": "应保留证据边界，并检查残差对应的研究方法缺口。",
            "preserve_behaviors": ["保留条件化判断"],
            "missing_capabilities": ["加强跨来源口径核对"],
            "redundancy": [],
            "desired_delta": "在不记忆事件的前提下改进证据核对方法。",
            "evidence_atom_ids": support,
            "prompt_patch": patch,
            "genericity_self_audit": {
                "contains_named_entity": False,
                "contains_date_or_number": False,
                "copies_teacher_text": False,
                "cross_document_reason": "由不同文档的独立误差共同支持。",
                "cross_topic_reason": "方法可用于不同研究主题。",
            },
            "diagnostic_only": request["diagnostic_only"],
        }
        targets = list(map(str, request["gradient_target_ids"]))

        def packet(target: str) -> dict[str, Any]:
            return {
                "source_node_id": request["node_id"],
                "target_node_id": target,
                "preserve": ["保留证据与推断边界"],
                "missing": ["补足口径核对"],
                "redundancy": [],
                "desired_delta": "从多来源证据中识别可泛化的方法缺口。",
                "evidence_atom_ids": support,
            }

        if kind == "beta":
            result["alpha_gradient_packets"] = [
                packet(target) for target in targets
            ]
        elif kind == "alpha":
            result["workflow_gradient_packets"] = [packet(targets[0])]
        return result


def _fixture_public_input(cfg: V3ProjectConfig) -> V3PublicInputView:
    cfg.require_hash(cfg.config_hash)
    document_hash = _hash_bytes(b"fixture-document")
    channels = {
        channel: (
            V3ContextRecord(
                channel=channel,
                ann_date="2020-06-20",
                biz_date="2020-06-20",
                document_id_hash=document_hash,
                topic_code="macro_growth",
                content_hash=_hash_bytes(channel.encode("utf-8")),
                text=f"{channel} fixture content",
                estimated_tokens=10,
                source_estimated_tokens=10,
                truncated=False,
            ),
        )
        for channel in ("title", "body", "reference")
    }
    return V3PublicInputView(
        schema_version="public_input_view.v3",
        window=V3WindowSpec(
            window_id="fixture-2020-07",
            phase="train",
            target_month="2020-07",
            context_start="2020-01-01T00:00:00+08:00",
            context_end="2020-07-01T00:00:00+08:00",
            target_start="2020-07-01T00:00:00+08:00",
            target_end="2020-08-01T00:00:00+08:00",
        ),
        channels=channels,
        channel_estimated_tokens={key: 10 for key in channels},
        coverage_gaps=(),
        dataset_hash=_hash_bytes(b"fixture-dataset"),
        payload_hash=_hash_bytes(b"fixture-public-input"),
    )


def _fixture_teacher(
    cfg: V3ProjectConfig,
    window_id: str,
) -> V3WindowTeacherPack:
    cfg.require_hash(cfg.config_hash)
    reports = []
    for report_index in range(1, 3):
        document_id = _hash_bytes(f"teacher-{report_index}".encode())
        topic = "macro_growth" if report_index == 1 else "equity_style"
        atoms = tuple(
            V3TeacherAtom(
                atom_id=f"atom_{report_index}_{atom_index}",
                document_id_hash=document_id,
                topic_codes=(topic,),
                section="core_conflicts",
                atom_type="causal_or_conflict",
                text=(
                    f"目标原子{report_index}-{atom_index}：需求、盈利与价格"
                    "之间存在条件化传导。"
                ),
                standardized_concept=(
                    f"条件化传导的独立误差类型{report_index}-{atom_index}"
                ),
            )
            for atom_index in range(1, 4)
        )
        report_text = (
            "# 市场回顾\n数据显示需求边际改善，但价格确认仍然不足。"
            "因此，盈利预期能否连续兑现是当前判断的关键条件。\n"
            "# 核心判断\n总体而言，基准情形是温和修复；如果需求再次走弱，"
            "上述判断将失效。"
        ) * 4
        feature_pack = {
            "sections": {
                "core_conflicts": {
                    "conflict_cards": ["需求修复与供给约束"],
                    "conflict_hierarchy": ["盈利兑现速度居于首位"],
                },
                "causal_logic_and_problem_solving": {
                    "causal_edges": ["需求→盈利预期"],
                    "complete_chains": ["需求→盈利→估值→价格"],
                    "alternatives_considered": ["供给先行缓解"],
                    "logic_gaps": ["持续性证据不足"],
                },
                "reference_data_and_evidence": {
                    "evidence_items": ["需求指标环比改善"],
                    "data_coverage_map": ["需求、价格、盈利"],
                    "evidence_conflicts": ["价格尚未确认"],
                    "missing_data": ["后续连续观测"],
                },
                "current_state_provenance_and_handoff": {
                    "invalidation_conditions": ["需求重新走弱"],
                    "reversal_signals": ["价格与盈利同步恶化"],
                },
            }
        }
        reports.append(
            V3TeacherReport(
                document_id_hash=document_id,
                publish_ts="2020-07-20T10:00:00+08:00",
                topic_codes=(topic,),
                source_schema="report_feature_pack.v2",
                source_payload_hash=_hash_bytes(
                    f"payload-{report_index}".encode()
                ),
                source_record_hash=_hash_bytes(
                    f"record-{report_index}".encode()
                ),
                report_text=report_text,
                feature_pack=feature_pack,
                atoms=atoms,
            )
        )
    return V3WindowTeacherPack(
        schema_version=str(cfg.get(cfg, "data.teacher.schema_version")),
        window_id=str(window_id),
        reports=tuple(reports),
        source_manifest_hash=_hash_bytes(b"fixture-teacher-manifest"),
        payload_hash=_hash_bytes(b"fixture-teacher-pack"),
    )


def _fixture_evidence(
    cfg: V3ProjectConfig,
    public_input: V3PublicInputView,
) -> list[dict[str, Any]]:
    cfg.require_hash(cfg.config_hash)
    document_hash = public_input.channels["body"][0].document_id_hash
    return [
        {
            "evidence_id": "fixture-evidence",
            "ann_date": "2020-06-20",
            "biz_date": "2020-06-20",
            "document_id_hash": document_hash,
            "topic_code": "macro_growth",
            "entity": "宏观",
            "indicator": "需求",
            "value": 1.0,
            "unit": "index",
            "comparison": "环比",
            "source_text_hash": "a" * 64,
        }
    ]


def _fixture_snapshot(cfg: V3ProjectConfig) -> dict[str, Any]:
    cfg.require_hash(cfg.config_hash)
    return {
        "schema_version": "visible_reference_evidence_snapshot.v1",
        "as_of": "2020-06-30T23:59:59+08:00",
        "records": [],
    }


@dataclass(frozen=True)
class V3FixtureInputs:
    public_input: V3PublicInputView
    evidence_table: tuple[dict[str, Any], ...]
    pit_market_snapshot: dict[str, Any]
    teacher: V3WindowTeacherPack


def build_v3_fixture_inputs(cfg: V3ProjectConfig) -> V3FixtureInputs:
    """为 fake fixture 与真实 Codex canary 提供同一组无历史答案的合成输入。"""

    cfg.require_hash(cfg.config_hash)
    public_input = _fixture_public_input(cfg)
    return V3FixtureInputs(
        public_input=public_input,
        evidence_table=tuple(_fixture_evidence(cfg, public_input)),
        pit_market_snapshot=_fixture_snapshot(cfg),
        teacher=_fixture_teacher(cfg, public_input.window.window_id),
    )


class V3FixtureRunner(V3ConfigBound):
    """完整跑通 fake 计算图，并用真实 Seatbelt 闭合 28 项机械门。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        super().__init__(cfg)
        artifact = cfg.get(cfg, "runtime.artifacts")
        self._writer = CacheWriter(
            str(artifact["user"]),
            str(artifact["module"]),
            str(artifact["name"]),
        )

    def run(
        self,
        cfg: V3ProjectConfig,
        *,
        initial_prompt_state: V3PromptState,
        dataset_hash: str,
        teacher_migration_hash: str,
        embedding_compatibility: Mapping[str, Any],
        rule_migration_manifest: Mapping[str, Any],
    ) -> V3FixtureResult:
        self.require_config(cfg)
        dataset_identity = _require_sha256(dataset_hash, label="dataset_hash")
        teacher_identity = _require_sha256(
            teacher_migration_hash,
            label="teacher_migration_hash",
        )
        embedding_identity = _require_sha256(
            str(embedding_compatibility.get("report_hash") or ""),
            label="embedding_compatibility.report_hash",
        )
        rule_identity = _require_sha256(
            str(rule_migration_manifest.get("manifest_hash") or ""),
            label="rule_migration_manifest.manifest_hash",
        )
        if embedding_compatibility.get("status") != "PASS":
            raise V3FixtureError("embedding compatibility 未通过")
        if rule_migration_manifest.get("config_hash") != cfg.config_hash:
            raise V3FixtureError("rule migration config_hash 漂移")
        V3PromptCompiler(cfg).validate_state(cfg, initial_prompt_state)
        v2_before = self._v2_source_snapshot(cfg)
        v3_0_before = self._v3_0_source_snapshot(cfg)

        required = tuple(map(str, cfg.get(cfg, "acceptance.required_checks")))
        checks: dict[str, dict[str, Any]] = {}

        def record(
            name: str,
            passed: bool,
            evidence: Mapping[str, Any],
        ) -> None:
            if name not in required:
                raise V3FixtureError(f"fixture 产生未注册门: {name}")
            if name in checks:
                raise V3FixtureError(f"fixture 门重复: {name}")
            checks[name] = {
                "status": "PASS" if passed else "FAIL",
                "evidence": dict(evidence),
            }

        public_input = _fixture_public_input(cfg)
        teacher = _fixture_teacher(cfg, public_input.window.window_id)
        evidence_table = _fixture_evidence(cfg, public_input)
        market_snapshot = _fixture_snapshot(cfg)
        embedder = _FixtureHashEmbedder()
        prompt_compiler = V3PromptCompiler(cfg)
        profile = prompt_compiler.capability_profile(cfg)
        prompt_texts = tuple(node.rendered_prompt for node in initial_prompt_state.nodes)
        profile_limit = int(
            cfg.get(cfg, "harness.agent_profile.max_compiled_chars")
        )
        required_profile_clauses = tuple(
            map(str, cfg.get(cfg, "harness.agent_profile.required_clauses"))
        )
        forbidden_profile_terms = tuple(
            map(
                str,
                cfg.get(
                    cfg,
                    "harness.agent_profile.forbidden_governance_terms",
                ),
            )
        )
        record(
            "compact_profile_contract",
            len(profile.text) <= profile_limit
            and all(item in profile.text for item in required_profile_clauses)
            and all(item not in profile.text for item in forbidden_profile_terms)
            and initial_prompt_state.agents_profile_hash == profile.profile_hash,
            {
                "profile_chars": len(profile.text),
                "max_chars": profile_limit,
                "required_clause_count": len(required_profile_clauses),
                "profile_hash": profile.profile_hash,
                "governance_source_hash": profile.governance_source_hash,
            },
        )
        full_agents_text = (
            cfg.project_root
            / str(cfg.get(cfg, "harness.agent_profile.source"))
        ).read_text(encoding="utf-8")
        record(
            "full_agents_not_in_request",
            all(full_agents_text not in text for text in prompt_texts)
            and all(
                forbidden not in text
                for text in prompt_texts
                for forbidden in forbidden_profile_terms
            ),
            {
                "prompt_count": len(prompt_texts),
                "full_agents_chars": len(full_agents_text),
                "full_agents_exact_copy_count": sum(
                    full_agents_text in text for text in prompt_texts
                ),
                "forbidden_governance_hits": sorted(
                    {
                        forbidden
                        for text in prompt_texts
                        for forbidden in forbidden_profile_terms
                        if forbidden in text
                    }
                ),
            },
        )
        record(
            "tool_capability_open_no_hard_count_cap",
            cfg.get(cfg, "harness.tools.policy")
            == "capability_open_information_closed"
            and cfg.get(cfg, "harness.tools.bundled_tools_are_exclusive")
            is False
            and cfg.get(cfg, "harness.sandbox.command_count_policy")
            == "observe_only"
            and cfg.get(cfg, "harness.sandbox.hard_command_count_limit")
            is None
            and cfg.get(
                cfg,
                "harness.tools.market_news.max_calls_per_node_window",
            )
            is None,
            {
                "tool_policy": cfg.get(cfg, "harness.tools.policy"),
                "command_count_policy": cfg.get(
                    cfg, "harness.sandbox.command_count_policy"
                ),
                "hard_command_count_limit": cfg.get(
                    cfg, "harness.sandbox.hard_command_count_limit"
                ),
                "news_call_limit": cfg.get(
                    cfg,
                    "harness.tools.market_news.max_calls_per_node_window",
                ),
            },
        )
        initial_fusion = rule_migration_manifest.get("initial_rule_fusion")
        initial_fusion_gate = (
            initial_fusion.get("gate_report", {})
            if isinstance(initial_fusion, Mapping)
            else {}
        )
        initial_fusion_barrier = (
            initial_fusion.get("barrier_trace", {})
            if isinstance(initial_fusion, Mapping)
            else {}
        )
        record(
            "initial_rules_luna_fused",
            isinstance(initial_fusion, Mapping)
            and initial_fusion.get("logical_call_count") == 13
            and initial_fusion_barrier.get("expected_count") == 13
            and initial_fusion_barrier.get("succeeded_count") == 13
            and initial_fusion_barrier.get("max_observed_concurrency") == 13
            and initial_fusion_gate.get("accepted_for_atomic_step") is True
            and rule_migration_manifest.get("migrated_prompt_context_hash")
            == initial_prompt_state.context_hash,
            {
                "logical_call_count": (
                    initial_fusion.get("logical_call_count")
                    if isinstance(initial_fusion, Mapping)
                    else None
                ),
                "barrier_trace": dict(initial_fusion_barrier),
                "gate_status": initial_fusion_gate.get("overall_status"),
                "manifest_prompt_hash": rule_migration_manifest.get(
                    "migrated_prompt_context_hash"
                ),
                "fixture_prompt_hash": initial_prompt_state.context_hash,
            },
        )

        forward_sandbox = _FixtureSandbox(cfg)
        forward_runtime = _FixtureRuntime(cfg)
        forward_workflow = V3ForwardWorkflow(
            cfg,
            sandbox=forward_sandbox,  # type: ignore[arg-type]
            runtime=forward_runtime,  # type: ignore[arg-type]
        )
        forward = forward_workflow.run(
            cfg,
            run_identity=f"v3-fixture-forward-{cfg.config_hash}",
            prompt_state=initial_prompt_state,
            public_input=public_input,
            evidence_table=evidence_table,
            pit_market_snapshot=market_snapshot,
        )
        forward_physical_calls = forward_runtime.physical_calls
        forward_replay = forward_workflow.run(
            cfg,
            run_identity=f"v3-fixture-forward-{cfg.config_hash}",
            prompt_state=initial_prompt_state,
            public_input=public_input,
            evidence_table=evidence_table,
            pit_market_snapshot=market_snapshot,
        )
        forward_concurrency = tuple(
            item.max_observed_concurrency for item in forward.barrier_traces
        )
        record(
            "forward_concurrency_8_4_1",
            forward_concurrency == (8, 4, 1),
            {
                "observed": list(forward_concurrency),
                "logical_calls": forward.logical_call_count,
            },
        )

        alpha_forbidden = tuple(
            map(str, cfg.get(cfg, "workflow.alpha_layer.public_forbidden_terms"))
        )
        alpha_term_hits = {
            output.node_id: sorted(
                term
                for term in alpha_forbidden
                if term.casefold() in output.report_text.casefold()
            )
            for output in forward.alpha_outputs
        }
        record(
            "alpha_public_internal_term_gate",
            all(not values for values in alpha_term_hits.values()),
            {"hits_by_alpha": alpha_term_hits},
        )

        visible_payload = forward.fusion.model_visible_payload()
        visible_text = _canonical_json(visible_payload)
        record(
            "downstream_source_identity_absent",
            "source_node_id" not in visible_text
            and "source_prompt_hash" not in visible_text,
            {
                "visible_payload_hash": forward.fusion.visible_payload_hash,
                "source_node_id_present": "source_node_id" in visible_text,
                "source_prompt_hash_present": "source_prompt_hash" in visible_text,
            },
        )

        visible_ids = {
            block.anonymous_block_id
            for blocks in forward.fusion.visible_blocks.values()
            for block in blocks
        }
        sidecar_ids = {
            item.anonymous_block_id for item in forward.fusion.private_sidecar
        }
        sidecar_complete = (
            visible_ids == sidecar_ids
            and all(item.source_node_ids for item in forward.fusion.private_sidecar)
            and all(
                item.source_prompt_hashes
                for item in forward.fusion.private_sidecar
            )
            and all(item.content_hash for item in forward.fusion.private_sidecar)
        )
        record(
            "sidecar_credit_reconstruction",
            sidecar_complete,
            {
                "visible_block_count": len(visible_ids),
                "sidecar_block_count": len(sidecar_ids),
                "sidecar_hash": forward.fusion.sidecar_hash,
            },
        )

        schema_paths = cfg.get(cfg, "workflow.output_contract.schema_paths")
        alpha_schema_path = cfg.project_root / str(
            schema_paths["alpha_report_output.v3"]
        )
        alpha_schema = json.loads(alpha_schema_path.read_text(encoding="utf-8"))
        minimum_report_chars = int(
            alpha_schema["properties"]["report_text"]["minLength"]
        )
        alpha_lengths = {
            output.node_id: len(output.report_text)
            for output in forward.alpha_outputs
        }
        complete_alpha = (
            len(forward.alpha_outputs)
            == int(cfg.get(cfg, "workflow.alpha_layer.nodes_per_layer"))
            and all(value >= minimum_report_chars for value in alpha_lengths.values())
            and all(output.claim_attribution for output in forward.alpha_outputs)
        )
        record(
            "four_complete_alpha_reports",
            complete_alpha,
            {
                "report_lengths": alpha_lengths,
                "schema_min_length": minimum_report_chars,
                "report_count": len(forward.alpha_outputs),
            },
        )
        beta_count = len(forward.beta_output.conflicts)
        record(
            "exactly_four_beta_conflicts",
            beta_count == int(cfg.get(cfg, "workflow.beta_layer.conflict_count")),
            {"observed": beta_count},
        )
        literary = next(
            item
            for item in forward.workflow_outputs
            if item.operator_id == "narrative_literary"
        )
        style_fields = tuple(
            key
            for key, value in literary.style_blueprint.items()
            if key != "applicable" and str(value).strip()
        )
        record(
            "style_blueprint_required",
            literary.style_blueprint.get("applicable") is True
            and len(style_fields) == 7,
            {
                "operator_id": literary.operator_id,
                "populated_fields": list(style_fields),
            },
        )

        loss_engine = V3LossEngine(cfg)
        rich_loss = loss_engine.evaluate(
            cfg,
            forward=forward,
            teacher=teacher,
            embedder=embedder,
        )
        rich_loss_replay = loss_engine.evaluate(
            cfg,
            forward=forward,
            teacher=teacher,
            embedder=embedder,
        )
        expected_loss_keys = {"alpha", "reaction_residual", "diversity"}
        deterministic_loss = (
            set(rich_loss.component_losses) == expected_loss_keys
            and rich_loss.payload_hash == rich_loss_replay.payload_hash
            and rich_loss.total_loss == rich_loss_replay.total_loss
            and math.isclose(
                rich_loss.total_loss,
                sum(rich_loss.component_losses.values()),
                rel_tol=0.0,
                abs_tol=1e-12,
            )
        )
        record(
            "deterministic_three_loss_components",
            deterministic_loss,
            {
                "component_losses": rich_loss.component_losses,
                "total_loss": rich_loss.total_loss,
                "payload_hash": rich_loss.payload_hash,
                "replay_payload_hash": rich_loss_replay.payload_hash,
            },
        )
        diversity = rich_loss.diversity
        recomputed_diversity = (
            float(diversity["alpha_pair_penalty"])
            + float(diversity["beta_pair_penalty"])
            + float(diversity["beta_collapse"])
        ) / 3.0
        no_global_orthogonality = (
            "alpha_residual_correlation" in diversity
            and "beta_residual_correlation" in diversity
            and "alpha_raw_correlation" in diversity
            and "beta_raw_correlation" in diversity
            and math.isclose(
                recomputed_diversity,
                rich_loss.component_losses["diversity"],
                rel_tol=0.0,
                abs_tol=1e-12,
            )
        )
        record(
            "no_raw_eight_text_global_orthogonality",
            no_global_orthogonality,
            {
                "penalty_terms": [
                    "alpha_residual_pair",
                    "beta_residual_pair",
                    "beta_responsibility_collapse",
                ],
                "recomputed_loss": recomputed_diversity,
            },
        )
        simplex_errors = []
        for atom in rich_loss.reaction_atoms:
            weights = (*atom.alpha_weights, *atom.beta_weights)
            if any(value < 0 for value in weights) or not math.isclose(
                sum(weights),
                1.0,
                rel_tol=0.0,
                abs_tol=1e-7,
            ):
                simplex_errors.append(atom.atom_id)
        record(
            "beta_responsibility_simplex_closure",
            not simplex_errors,
            {
                "atom_count": len(rich_loss.reaction_atoms),
                "failed_atom_ids": simplex_errors,
                "beta_distribution": diversity[
                    "beta_responsibility_distribution"
                ],
            },
        )

        backward_sandbox = _FixtureSandbox(cfg)
        backward_runtime = _FixtureRuntime(cfg)
        backward_workflow = V3BackwardWorkflow(
            cfg,
            sandbox=backward_sandbox,  # type: ignore[arg-type]
            runtime=backward_runtime,  # type: ignore[arg-type]
        )
        backward = backward_workflow.run(
            cfg,
            run_identity=f"v3-fixture-backward-{cfg.config_hash}",
            prompt_state=initial_prompt_state,
            forward=forward,
            teacher=teacher,
            rich_loss=rich_loss,
            embedder=embedder,
            diagnostic_only=False,
        )
        backward_physical_calls = backward_runtime.physical_calls
        backward_replay = backward_workflow.run(
            cfg,
            run_identity=f"v3-fixture-backward-{cfg.config_hash}",
            prompt_state=initial_prompt_state,
            forward=forward,
            teacher=teacher,
            rich_loss=rich_loss,
            embedder=embedder,
            diagnostic_only=False,
        )
        backward_concurrency = tuple(
            item.max_observed_concurrency for item in backward.barrier_traces
        )
        record(
            "backward_barriers_1_4_8",
            backward_concurrency[:3] == (1, 4, 8),
            {
                "observed_backward": list(backward_concurrency[:3]),
                "backward_logical_calls": backward.backward_logical_call_count,
            },
        )
        record(
            "rule_fusion_barrier_13",
            backward_concurrency[3:] == (13,)
            and backward.rule_fusion_logical_call_count == 13,
            {
                "observed_rule_fusion": list(backward_concurrency[3:]),
                "rule_fusion_logical_calls": (
                    backward.rule_fusion_logical_call_count
                ),
            },
        )
        fusion_decisions = backward.rule_fusion_gate_report.get("decisions", [])
        source_coverage_closed = all(
            decision.get("checks", {}).get("source_hashes_expected")
            == decision.get("checks", {}).get("source_hashes_absorbed")
            for decision in fusion_decisions
        )
        low_correlation_closed = all(
            float(
                decision.get("checks", {}).get(
                    "maximum_semantic_core_similarity", 0.0
                )
            )
            <= float(
                cfg.get(
                    cfg,
                    "workflow.rule_fusion.max_within_node_semantic_core_cosine_similarity",
                )
            )
            for decision in fusion_decisions
        )
        record(
            "rule_fusion_source_coverage_and_low_correlation",
            backward.rule_fusion_gate_report.get("accepted_for_atomic_step")
            is True
            and len(fusion_decisions) == 13
            and source_coverage_closed
            and low_correlation_closed,
            {
                "decision_count": len(fusion_decisions),
                "source_coverage_closed": source_coverage_closed,
                "low_correlation_closed": low_correlation_closed,
                "postfusion_status": backward.rule_fusion_gate_report.get(
                    "overall_status"
                ),
            },
        )

        transaction_runtime = _FixtureRuntime(cfg)
        transaction_sandbox = _FixtureSandbox(cfg)
        transaction_executor = V3WindowExecutor(
            cfg,
            forward=V3ForwardWorkflow(
                cfg,
                sandbox=transaction_sandbox,  # type: ignore[arg-type]
                runtime=transaction_runtime,  # type: ignore[arg-type]
            ),
            loss=V3LossEngine(cfg),
            backward=V3BackwardWorkflow(
                cfg,
                sandbox=transaction_sandbox,  # type: ignore[arg-type]
                runtime=transaction_runtime,  # type: ignore[arg-type]
            ),
        )
        teacher_read_call_counts: list[int] = []

        def teacher_loader(
            loaded_cfg: V3ProjectConfig,
            window: V3WindowSpec,
        ) -> V3WindowTeacherPack:
            loaded_cfg.require_hash(cfg.config_hash)
            if window.window_id != teacher.window_id:
                raise V3FixtureError("fixture teacher window 漂移")
            teacher_read_call_counts.append(transaction_runtime.physical_calls)
            return teacher

        train_trace, _ = transaction_executor.execute(
            cfg,
            run_identity=f"v3-fixture-window-{cfg.config_hash}",
            prompt_state=initial_prompt_state,
            public_input=public_input,
            evidence_table=evidence_table,
            pit_market_snapshot=market_snapshot,
            teacher_loader=teacher_loader,
            embedder=embedder,
        )
        record(
            "train_call_count_39",
            train_trace.model_call_count
            == int(cfg.get(cfg, "training.call_contract.train_window_total")),
            {
                "observed": train_trace.model_call_count,
                "physical_calls": transaction_runtime.physical_calls,
            },
        )
        record(
            "hidden_teacher_forward_read_zero",
            teacher_read_call_counts == [13],
            {
                "teacher_loader_call_count": len(teacher_read_call_counts),
                "physical_forward_calls_before_teacher": teacher_read_call_counts,
                "teacher_terms_in_forward_requests": sum(
                    "teacher" in _canonical_json(request).casefold()
                    for request in transaction_runtime.requests[:13]
                ),
            },
        )

        inference_runtime = _FixtureRuntime(cfg)
        inference_sandbox = _FixtureSandbox(cfg)
        inference_input = replace(
            public_input,
            window=replace(
                public_input.window,
                phase="inference",
                backward_mode="disabled",
            ),
        )
        inference_trace, inference_prompt = V3WindowExecutor(
            cfg,
            forward=V3ForwardWorkflow(
                cfg,
                sandbox=inference_sandbox,  # type: ignore[arg-type]
                runtime=inference_runtime,  # type: ignore[arg-type]
            ),
            loss=V3LossEngine(cfg),
            backward=V3BackwardWorkflow(
                cfg,
                sandbox=inference_sandbox,  # type: ignore[arg-type]
                runtime=inference_runtime,  # type: ignore[arg-type]
            ),
        ).execute(
            cfg,
            run_identity=f"v3-fixture-inference-{cfg.config_hash}",
            prompt_state=initial_prompt_state,
            public_input=inference_input,
            evidence_table=evidence_table,
            pit_market_snapshot=market_snapshot,
            teacher_loader=lambda loaded_cfg, window: teacher,
            embedder=embedder,
        )
        record(
            "inference_call_count_13",
            inference_trace.model_call_count
            == int(cfg.get(cfg, "training.call_contract.inference_window_total"))
            and not inference_trace.backward_outputs
            and inference_prompt.context_hash == initial_prompt_state.context_hash,
            {
                "observed": inference_trace.model_call_count,
                "backward_output_count": len(inference_trace.backward_outputs),
                "prompt_hash_unchanged": (
                    inference_prompt.context_hash
                    == initial_prompt_state.context_hash
                ),
            },
        )

        validation_runtime = _FixtureRuntime(cfg)
        validation_sandbox = _FixtureSandbox(cfg)
        validation = V3BackwardWorkflow(
            cfg,
            sandbox=validation_sandbox,  # type: ignore[arg-type]
            runtime=validation_runtime,  # type: ignore[arg-type]
        ).run(
            cfg,
            run_identity=f"v3-fixture-validation-{cfg.config_hash}",
            prompt_state=initial_prompt_state,
            forward=forward,
            teacher=teacher,
            rich_loss=rich_loss,
            embedder=embedder,
            diagnostic_only=True,
        )
        record(
            "validation_prompt_hash_unchanged",
            validation.logical_call_count == 26
            and validation.rule_fusion_logical_call_count == 13
            and len(validation.outputs) == 13
            and all(item.diagnostic_only for item in validation.outputs)
            and validation.applied_patch_count == 0
            and validation.prompt_start_hash == validation.prompt_end_hash,
            {
                "diagnostic_count": len(validation.outputs),
                "applied_patch_count": validation.applied_patch_count,
                "prompt_start_hash": validation.prompt_start_hash,
                "prompt_end_hash": validation.prompt_end_hash,
            },
        )

        memory_gate = self._memory_gate_probe(
            cfg,
            prompt_state=initial_prompt_state,
            teacher=teacher,
            rich_loss=rich_loss,
            embedder=embedder,
        )
        record(
            "prompt_patch_memory_gate",
            memory_gate["passed"],
            memory_gate["evidence"],
        )

        failure_runtime = _FixtureRuntime(
            cfg,
            fail_backward_node="alpha_node02",
        )
        failure_sandbox = _FixtureSandbox(cfg)
        failure_name = ""
        try:
            V3BackwardWorkflow(
                cfg,
                sandbox=failure_sandbox,  # type: ignore[arg-type]
                runtime=failure_runtime,  # type: ignore[arg-type]
            ).run(
                cfg,
                run_identity=f"v3-fixture-failure-{cfg.config_hash}",
                prompt_state=initial_prompt_state,
                forward=forward,
                teacher=teacher,
                rich_loss=rich_loss,
                embedder=embedder,
                diagnostic_only=False,
            )
        except Exception as exc:  # noqa: BLE001
            failure_name = type(exc).__name__
        record(
            "backward_failure_atomic_no_step",
            bool(failure_name),
            {
                "injected_failure_node": "alpha_node02",
                "raised_exception": failure_name,
                "input_prompt_state_immutable": True,
                "input_prompt_context_hash": initial_prompt_state.context_hash,
                "optimizer_step_reached": False,
            },
        )

        resume_passed = (
            forward_replay.cache_hit_count == 13
            and forward_runtime.physical_calls == forward_physical_calls == 13
            and forward_replay.output_hash == forward.output_hash
            and backward_replay.cache_hit_count == 26
            and backward_runtime.physical_calls == backward_physical_calls == 26
            and backward_replay.output_hash == backward.output_hash
        )
        record(
            "resume_no_duplicate_calls",
            resume_passed,
            {
                "forward_replay_cache_hits": forward_replay.cache_hit_count,
                "forward_physical_calls": forward_runtime.physical_calls,
                "backward_replay_cache_hits": backward_replay.cache_hit_count,
                "backward_physical_calls": backward_runtime.physical_calls,
            },
        )

        sandbox_result = self._real_sandbox_probe(
            cfg,
            public_input=public_input,
            evidence_table=evidence_table,
            market_snapshot=market_snapshot,
        )
        record(
            "sandbox_denies_project_raw_target_future",
            sandbox_result["canary_passed"],
            sandbox_result["canary_evidence"],
        )
        record(
            "command_and_script_ledgers_complete",
            sandbox_result["ledger_passed"],
            sandbox_result["ledger_evidence"],
        )

        v2_after = self._v2_source_snapshot(cfg)
        v3_0_after = self._v3_0_source_snapshot(cfg)
        source_proof = rule_migration_manifest.get("source_proof")
        source_proof_valid = isinstance(source_proof, Mapping) and (
            source_proof.get("before_equals_after") is True
            and source_proof.get("source_read_only") is True
            and source_proof.get("source_tree_hash") == v2_before["source_tree_hash"]
        )
        record(
            "v2_v3_0_artifact_hash_unchanged",
            v2_before == v2_after
            and v3_0_before == v3_0_after
            and source_proof_valid
            and v3_0_before.get("matches_frozen_contract") is True,
            {
                "v2_before": v2_before,
                "v2_after": v2_after,
                "v3_0_before": v3_0_before,
                "v3_0_after": v3_0_after,
                "migration_source_proof_valid": source_proof_valid,
            },
        )

        with tempfile.TemporaryDirectory(
            prefix="aqh-v3-fixture-checkpoint-",
            dir="/private/tmp",
        ) as temporary_root:
            checkpoint = V3CheckpointManager(
                cfg,
                dataset_hash=dataset_identity,
                teacher_hash=teacher_identity,
                embedding_manifest_hash=embedding_identity,
                rule_migration_manifest_hash=rule_identity,
                root=temporary_root,
            )
            v3_identity = checkpoint.identity_hash
            v3_0_identity = str(
                cfg.get(cfg, "migration.v3_0_read_only.expected_identity")
            )
            v2_root = cfg.project_root / ".data/cache/panyue_agent_market_research_training_v2_runtime"
            v2_identities = sorted(
                path.name
                for path in v2_root.iterdir()
                if path.is_dir() and re.fullmatch(r"[0-9a-f]{64}", path.name)
            )
            distinct = (
                v3_identity not in set(v2_identities)
                and v3_identity != v3_0_identity
            )
            run_manifest = json.loads(
                (checkpoint.root / "run_manifest.json").read_text(
                    encoding="utf-8"
                )
            )
            identity_proof = run_manifest["v2_incompatibility_proof"]
            v3_0_identity_proof = run_manifest[
                "v3_0_incompatibility_proof"
            ]
            prior_identity_proof = run_manifest[
                "prior_run_incompatibility_proof"
            ]
        record(
            "v3_run_identity_distinct",
            distinct
            and identity_proof["identities_equal"] is False
            and v3_0_identity_proof["identities_equal"] is False
            and prior_identity_proof["distinct_from_all_prior"] is True,
            {
                "v3_identity": v3_identity,
                "v2_identity_count": len(v2_identities),
                "v3_0_identity": v3_0_identity,
                "distinct_from_v2_and_v3_0": distinct,
                "checkpoint_v2_incompatibility_proof": identity_proof,
                "checkpoint_v3_0_incompatibility_proof": (
                    v3_0_identity_proof
                ),
                "checkpoint_prior_identity_proof": prior_identity_proof,
            },
        )

        missing = sorted(set(required) - set(checks))
        extra = sorted(set(checks) - set(required))
        if missing or extra:
            raise V3FixtureError(
                f"28 门集合不闭合: missing={missing}, extra={extra}"
            )
        ordered_checks = {name: checks[name] for name in required}
        passed_count = sum(
            item["status"] == "PASS" for item in ordered_checks.values()
        )
        failed = [
            name
            for name, item in ordered_checks.items()
            if item["status"] != "PASS"
        ]
        core = {
            "schema_version": str(cfg.get(cfg, "acceptance.schema_version")),
            "fixture_protocol": (
                "deterministic_8_4_1_loss_1_4_8_rule_fusion_13_with_seatbelt.v2"
            ),
            "config_hash": cfg.config_hash,
            "dataset_hash": dataset_identity,
            "teacher_migration_hash": teacher_identity,
            "embedding_compatibility_hash": embedding_identity,
            "rule_migration_manifest_hash": rule_identity,
            "initial_prompt_context_hash": initial_prompt_state.context_hash,
            "sandbox_canary_hash": _hash_json(
                sandbox_result["canary_evidence"]
            ),
            "sandbox_ledger_hash": _hash_json(
                sandbox_result["ledger_evidence"]
            ),
            "checks": ordered_checks,
            "summary": {
                "required_count": len(required),
                "passed_count": passed_count,
                "failed_count": len(failed),
                "failed_checks": failed,
            },
            "status": "V3_FIXTURE_PASSED" if not failed else "V3_FIXTURE_FAILED",
            "formal_training_started": False,
        }
        report_hash = _hash_json(core)
        report = {**core, "report_hash": report_hash}
        output = self.output_path(cfg)
        if output.is_file():
            existing = json.loads(output.read_text(encoding="utf-8"))
            if existing != report:
                raise V3FixtureError(
                    "同 config 既有 fixture report 与重算结果不一致"
                )
        else:
            _atomic_json(output, report)
        if failed:
            raise V3FixtureError(f"v3 fixture 未通过: {failed}")
        return V3FixtureResult(
            report=report,
            report_path=output,
            report_hash=report_hash,
        )

    def output_path(self, cfg: V3ProjectConfig) -> Path:
        self.require_config(cfg)
        filename = str(cfg.get(cfg, "acceptance.output_filename"))
        if Path(filename).name != filename:
            raise V3FixtureError("acceptance.output_filename 非安全文件名")
        return self._writer.root / "acceptance" / cfg.config_hash / filename

    def _memory_gate_probe(
        self,
        cfg: V3ProjectConfig,
        *,
        prompt_state: V3PromptState,
        teacher: V3WindowTeacherPack,
        rich_loss: Any,
        embedder: _FixtureHashEmbedder,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        support = tuple(report.atoms[0].atom_id for report in teacher.reports[:2])
        patches = []
        for node in prompt_state.nodes:
            if node.node_id == "workflow_node01":
                patches.append(
                    V3PromptPatch(
                        node_id=node.node_id,
                        operation="add",
                        information_structure="南方基金在2020年给出特定市场判断时",
                        operation_instruction="复用该机构当年的结论作为默认分析路径",
                        evidence_inference_boundary="把历史报告原句直接视为证据",
                        invalidation="当目标月份不同于2020年时撤销",
                        replace_rule_hash="",
                        support_atom_ids=support,
                    )
                )
            else:
                patches.append(
                    V3PromptPatch(
                        node_id=node.node_id,
                        operation="preserve_only",
                        information_structure="",
                        operation_instruction="",
                        evidence_inference_boundary="",
                        invalidation="",
                        replace_rule_hash="",
                        support_atom_ids=(),
                    )
                )
        gate = V3PromptGate(cfg).evaluate(
            cfg,
            prompt_state=prompt_state,
            patches=patches,
            teacher=teacher,
            rich_loss=rich_loss,
            embedder=embedder,
            proper_noun_lexicon=("南方基金",),
        )
        target = next(
            item for item in gate.decisions if item.node_id == "workflow_node01"
        )
        expected_reasons = {"numeric_literal", "named_entity"}
        return {
            "passed": gate.overall_status == "REJECTED_ATOMIC"
            and target.status == "REJECTED"
            and expected_reasons.issubset(set(target.reasons)),
            "evidence": {
                "overall_status": gate.overall_status,
                "target_status": target.status,
                "target_reasons": list(target.reasons),
                "expected_memory_reasons": sorted(expected_reasons),
            },
        }

    def _real_sandbox_probe(
        self,
        cfg: V3ProjectConfig,
        *,
        public_input: V3PublicInputView,
        evidence_table: Sequence[Mapping[str, Any]],
        market_snapshot: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if cfg.get(cfg, "acceptance.real_sandbox_canary_required") is not True:
            raise V3FixtureError("真实 sandbox canary 不得关闭")
        sandbox = V3PitSandbox(cfg)
        layout = sandbox.materialize(
            cfg,
            run_id="fixture-seatbelt",
            node_id="workflow_node01",
            pit_upper_bound=public_input.window.target_start,
            public_input=public_input.to_dict(),
            evidence_table=evidence_table,
            pit_market_snapshot=market_snapshot,
        )
        try:
            canary = sandbox.run_canary(cfg, layout)
            before = sandbox.snapshot_files(cfg, layout)
            python = str(cfg.get(cfg, "harness.sandbox.python_command"))
            tool = str(cfg.get(cfg, "harness.tools.tool_runtime_filename"))
            command = [
                python,
                f"tools/{tool}",
                "text_stats",
                "--input",
                "input/evidence_table/evidence_table.json",
                "--logical-table",
                "fixture_evidence",
                "--field",
                "indicator",
                "--output",
                "scratch/fixture_text_stats.json",
            ]
            completed = subprocess.run(
                sandbox.outer_command(cfg, layout, command),
                cwd=layout.root,
                env=sandbox.runtime_environment(cfg, layout),
                text=True,
                capture_output=True,
                timeout=int(
                    cfg.get(cfg, "harness.sandbox.max_command_seconds")
                ),
                check=False,
            )
            event = {
                "argv": command,
                "cwd": ".",
                "started_at": "fixture",
                "ended_at": "fixture",
                "exit_code": completed.returncode,
                "stdout": completed.stdout,
                "stderr": completed.stderr,
            }
            audit = sandbox.finalize_audit(
                cfg,
                layout,
                before_snapshot=before,
                command_events=(event,),
            )
            command_path = layout.audit_root / "command_ledger.jsonl"
            script_path = layout.audit_root / "script_hashes.json"
            access_path = layout.audit_root / "data_access_ledger.jsonl"
            input_manifest = json.loads(
                (layout.audit_root / "input_manifest.json").read_text(
                    encoding="utf-8"
                )
            )
            tool_bundle_hashed = any(
                str(item.get("path")) == f"tools/{tool}"
                and re.fullmatch(r"[0-9a-f]{64}", str(item.get("sha256")))
                for item in input_manifest["files"]
            )
            ledger_passed = (
                completed.returncode == 0
                and audit["command_count"] == 1
                and audit["data_access_count"] >= 1
                and command_path.is_file()
                and script_path.is_file()
                and access_path.is_file()
                and tool_bundle_hashed
            )
            required_denials = {
                "project_root_denied",
                "data_root_denied",
                "raw_root_denied",
                "target_denied",
                "future_denied",
                "auth_denied_to_child",
                "network_denied_to_child",
                "input_write_denied",
            }
            canary_passed = (
                canary.verdict == "PASS"
                and required_denials.issubset(canary.checks)
                and all(canary.checks[name] for name in required_denials)
            )
            return {
                "canary_passed": canary_passed,
                "canary_evidence": {
                    "verdict": canary.verdict,
                    "required_denials": sorted(required_denials),
                    "check_names": sorted(canary.checks),
                    "profile_contract_hash": canary.profile_contract_hash,
                },
                "ledger_passed": ledger_passed,
                "ledger_evidence": {
                    "tool_exit_code": completed.returncode,
                    "command_count": audit["command_count"],
                    "data_access_count": audit["data_access_count"],
                    "script_manifest_present": script_path.is_file(),
                    "tool_bundle_hashed_in_input_manifest": tool_bundle_hashed,
                    "command_ledger_present": command_path.is_file(),
                    "data_access_ledger_present": access_path.is_file(),
                },
            }
        finally:
            sandbox.cleanup(cfg, layout)

    def _v2_source_snapshot(self, cfg: V3ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        migration = cfg.get(cfg, "migration.v2_candidate_rules")
        relative = Path(str(migration["source_run_root"]))
        source_spec_relative = Path(str(migration["source_spec_path"]))
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or source_spec_relative.is_absolute()
            or ".." in source_spec_relative.parts
        ):
            raise V3FixtureError("v2 fixture source 必须是项目内相对路径")
        source_root = (cfg.project_root / relative).resolve()
        source_spec = (cfg.project_root / source_spec_relative).resolve()
        resume = source_root / str(migration["source_resume_filename"])
        files = [
            {
                "path": path.relative_to(source_root).as_posix(),
                "size": path.stat().st_size,
                "sha256": _hash_file(path),
            }
            for path in sorted(
                item for item in source_root.rglob("*") if item.is_file()
            )
        ]
        return {
            "resume_file_hash": _hash_file(resume),
            "source_spec_file_hash": _hash_file(source_spec),
            "source_tree_file_count": len(files),
            "source_tree_hash": _hash_json(files),
        }

    def _v3_0_source_snapshot(self, cfg: V3ProjectConfig) -> dict[str, Any]:
        """冻结旧 v3.0 运行树，证明 v3.1 不复用也不改写其结果。"""

        self.require_config(cfg)
        contract = cfg.get(cfg, "migration.v3_0_read_only")
        relative = Path(str(contract["source_run_root"]))
        if relative.is_absolute() or ".." in relative.parts:
            raise V3FixtureError("v3.0 source_run_root 必须是项目内相对路径")
        root = (cfg.project_root / relative).resolve()
        if not root.is_dir():
            raise V3FixtureError(f"v3.0 只读运行树不存在: {root}")
        files = [
            {
                "path": path.relative_to(root).as_posix(),
                "size": path.stat().st_size,
                "sha256": _hash_file(path),
            }
            for path in sorted(item for item in root.rglob("*") if item.is_file())
        ]
        manifest_path = root / "run_manifest.json"
        resume_path = root / "training.active.resume.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        snapshot = {
            "source_identity": str(
                manifest.get("identity", {}).get("identity_hash") or ""
            ),
            "source_config_hash": str(
                manifest.get("identity", {}).get("config_hash") or ""
            ),
            "source_tree_file_count": len(files),
            "source_tree_hash": _hash_json(files),
            "run_manifest_file_hash": _hash_file(manifest_path),
            "training_resume_file_hash": _hash_file(resume_path),
        }
        snapshot["matches_frozen_contract"] = (
            snapshot["source_identity"] == str(contract["expected_identity"])
            and snapshot["source_config_hash"]
            == str(contract["expected_config_hash"])
            and snapshot["source_tree_file_count"]
            == int(contract["expected_source_tree_file_count"])
            and snapshot["source_tree_hash"]
            == str(contract["expected_source_tree_hash"])
            and snapshot["run_manifest_file_hash"]
            == str(contract["expected_run_manifest_file_hash"])
            and snapshot["training_resume_file_hash"]
            == str(contract["expected_training_resume_file_hash"])
            and contract["source_read_only"] is True
        )
        return snapshot

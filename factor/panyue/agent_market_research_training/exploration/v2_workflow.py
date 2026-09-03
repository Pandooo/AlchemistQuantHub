"""v2 8→4→loss→12 barrier workflow 与节点级 Prompt 更新。"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Protocol

from .v2_config import V2ConfigBound, V2ProjectConfig
from .v2_data import V2DataManager
from .v2_loss import V2RichLossEvaluator
from .v2_prompt import V2PromptCompiler
from .v2_qoder_runtime import V2QoderInvocation
from .v2_types import (
    V2GenerationOutput,
    V2NodeDirection,
    V2PromptState,
    V2PublicInputView,
    V2SemanticOutput,
    V2WindowSpec,
    V2WindowTrace,
)


class V2WorkflowError(RuntimeError):
    """节点 schema、barrier、隐藏 teacher 或更新合同失败。"""


class V2NodeRuntime(Protocol):
    def invoke(
        self,
        cfg: V2ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt: str,
        model_role: str,
        expected_schema: str,
        ledger_path: str | Path,
        payload_validator: Any,
        workspace_snapshot: Mapping[str, Any] | None = None,
        allow_tools: bool,
    ) -> V2QoderInvocation: ...


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes((json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    os.replace(temporary, path)


def _dict_tuple(value: Any, field: str) -> tuple[dict[str, Any], ...]:
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise V2WorkflowError(f"{field} 必须为对象数组")
    return tuple(dict(item) for item in value)


def _string_tuple(value: Any, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise V2WorkflowError(f"{field} 必须为非空字符串数组")
    return tuple(str(item).strip() for item in value)


class V2WorkflowRunner(V2ConfigBound):
    """每个窗口独立执行三层 barrier；完成节点 ledger 可跨重启复用。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        runtime: V2NodeRuntime,
        data_manager: V2DataManager,
        prompt_compiler: V2PromptCompiler,
        loss_evaluator: V2RichLossEvaluator,
        artifact_root: str | Path,
    ) -> None:
        super().__init__(cfg)
        self._runtime = runtime
        self._data = data_manager
        self._prompts = prompt_compiler
        self._loss = loss_evaluator
        self._artifact_root = Path(artifact_root)

    def execute_window(
        self,
        cfg: V2ProjectConfig,
        *,
        epoch: int,
        window: V2WindowSpec,
        prompt_state: V2PromptState,
    ) -> tuple[V2WindowTrace, V2PromptState]:
        self.require_config(cfg)
        if epoch <= 0:
            raise V2WorkflowError("epoch 必须为正整数")
        if window.skipped:
            raise V2WorkflowError("SKIPPED 窗口不得执行")
        self._prompts.validate_state(cfg, prompt_state)
        public = self._data.compile_public_input(cfg, window)
        workspace_snapshot = self._workspace_snapshot(cfg, public)
        window_root = self._artifact_root / "epochs" / f"epoch_{epoch:03d}" / window.phase / window.window_id

        semantic_nodes = tuple(item for item in prompt_state.nodes if item.node_kind == "semantic")
        semantic_outputs, semantic_invocations = self._semantic_barrier(
            cfg,
            epoch=epoch,
            window=window,
            public=public,
            workspace_snapshot=workspace_snapshot,
            prompt_state=prompt_state,
            semantic_nodes=semantic_nodes,
            window_root=window_root,
        )
        generation_nodes = tuple(item for item in prompt_state.nodes if item.node_kind == "generation")
        generation_outputs, generation_invocations = self._generation_barrier(
            cfg,
            epoch=epoch,
            window=window,
            public=public,
            workspace_snapshot=workspace_snapshot,
            prompt_state=prompt_state,
            generation_nodes=generation_nodes,
            semantic_outputs=semantic_outputs,
            window_root=window_root,
        )

        # HiddenTeacherView 只能在 generation 4/4 barrier 后读取。
        teacher_pack = self._data.teacher_pack(cfg, window)
        rich_loss = self._loss.evaluate(
            cfg,
            window_id=window.window_id,
            generation_outputs=generation_outputs,
            teacher_pack=teacher_pack,
            semantic_outputs=semantic_outputs,
        )
        _atomic_json(window_root / "rich_loss.json", rich_loss.to_dict())

        directions: tuple[V2NodeDirection, ...] = tuple()
        backward_invocations: tuple[V2QoderInvocation, ...] = tuple()
        end_state = prompt_state
        applied_count = 0
        if window.backward_mode != "disabled":
            diagnostic_only = window.backward_mode == "diagnostic_only"
            directions, backward_invocations = self._backward_barrier(
                cfg,
                epoch=epoch,
                window=window,
                prompt_state=prompt_state,
                semantic_outputs=semantic_outputs,
                generation_outputs=generation_outputs,
                rich_loss=rich_loss,
                diagnostic_only=diagnostic_only,
                window_root=window_root,
            )
            end_state = self._prompts.apply_directions(
                cfg,
                prompt_state,
                directions,
                diagnostic_only=diagnostic_only,
            )
            if diagnostic_only and end_state.context_hash != prompt_state.context_hash:
                raise V2WorkflowError("验证窗口 Prompt hash 发生变化")
            applied_count = (
                0 if diagnostic_only else sum(bool(item.proposed_prompt_patch.strip()) for item in directions)
            )

        call_count = len(semantic_invocations) + len(generation_invocations) + len(backward_invocations)
        expected_calls = (
            int(cfg.get("training.call_contract.semantic_forward_per_window"))
            + int(cfg.get("training.call_contract.generation_forward_per_window"))
            + (
                0
                if window.backward_mode == "disabled"
                else int(
                    cfg.get(
                        "training.call_contract.backward_per_validation_window"
                        if window.backward_mode == "diagnostic_only"
                        else "training.call_contract.backward_per_train_window"
                    )
                )
            )
        )
        if call_count != expected_calls:
            raise V2WorkflowError(f"窗口调用数漂移: expected={expected_calls}, actual={call_count}")
        invocation_audit = {
            "semantic": [item.to_dict() for item in semantic_invocations],
            "generation": [item.to_dict() for item in generation_invocations],
            "backward": [item.to_dict() for item in backward_invocations],
        }
        stable_invocations = {
            stage: [{key: value for key, value in item.items() if key != "cache_hit"} for item in values]
            for stage, values in invocation_audit.items()
        }
        trace_core = {
            "window": window.to_dict(),
            "prompt_start_hash": prompt_state.context_hash,
            "prompt_end_hash": end_state.context_hash,
            "semantic_outputs": [item.to_dict() for item in semantic_outputs],
            "generation_outputs": [item.to_dict() for item in generation_outputs],
            "rich_loss": rich_loss.to_dict(),
            "directions": [item.to_dict() for item in directions],
            "applied_patch_count": applied_count,
            "model_call_count": call_count,
            "invocations": stable_invocations,
        }
        trace_hash = _hash_json(trace_core)
        trace = V2WindowTrace(
            window=window,
            prompt_start_hash=prompt_state.context_hash,
            prompt_end_hash=end_state.context_hash,
            semantic_outputs=semantic_outputs,
            generation_outputs=generation_outputs,
            rich_loss=rich_loss,
            directions=directions,
            applied_patch_count=applied_count,
            model_call_count=call_count,
            trace_hash=trace_hash,
        )
        _atomic_json(
            window_root / "trace.json",
            {**trace.to_dict(), "invocations": invocation_audit},
        )
        _atomic_json(window_root / "prompt_end.json", end_state.to_dict())
        return trace, end_state

    def _workspace_snapshot(
        self,
        cfg: V2ProjectConfig,
        public: V2PublicInputView,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        records = [record.to_dict() for channel in sorted(public.channels) for record in public.channels[channel]]
        core = {
            "schema_version": "v2_workspace_context_snapshot.v1",
            "bundle_hash": public.payload_hash,
            "dataset_hash": public.dataset_hash,
            "window_id": public.window.window_id,
            "target_asof": public.window.target_start,
            "records": records,
        }
        core["snapshot_hash"] = _hash_json(core)
        return core

    def _semantic_barrier(
        self,
        cfg: V2ProjectConfig,
        *,
        epoch: int,
        window: V2WindowSpec,
        public: V2PublicInputView,
        workspace_snapshot: Mapping[str, Any],
        prompt_state: V2PromptState,
        semantic_nodes: Sequence[Any],
        window_root: Path,
    ) -> tuple[tuple[V2SemanticOutput, ...], tuple[V2QoderInvocation, ...]]:
        self.require_config(cfg)
        expected = int(cfg.get("workflow.semantic.nodes_per_layer"))
        if len(semantic_nodes) != expected:
            raise V2WorkflowError("semantic barrier 节点数漂移")

        def activate(node: Any) -> tuple[V2SemanticOutput, V2QoderInvocation]:
            return self._invoke_semantic(
                cfg,
                epoch=epoch,
                window=window,
                public=public,
                workspace_snapshot=workspace_snapshot,
                prompt_state=prompt_state,
                node=node,
                window_root=window_root,
            )

        workers = int(cfg.get("workflow.semantic.worker_count"))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(activate, node) for node in semantic_nodes]
            pairs = [future.result() for future in futures]
        if len(pairs) != expected:
            raise V2WorkflowError("semantic barrier 未达到全量成功")
        return (
            tuple(pair[0] for pair in pairs),
            tuple(pair[1] for pair in pairs),
        )

    def _invoke_semantic(
        self,
        cfg: V2ProjectConfig,
        *,
        epoch: int,
        window: V2WindowSpec,
        public: V2PublicInputView,
        workspace_snapshot: Mapping[str, Any],
        prompt_state: V2PromptState,
        node: Any,
        window_root: Path,
    ) -> tuple[V2SemanticOutput, V2QoderInvocation]:
        self.require_config(cfg)
        allowed_document_hashes = {
            item.document_id_hash
            for records in public.channels.values()
            for item in records
        }
        if not allowed_document_hashes:
            raise V2WorkflowError("semantic request 缺可引用 PublicInputView 文档")
        reference_cfg = cfg.get(
            "workflow.output_contract.semantic_reference_contract"
        )
        request = {
            "schema_version": "semantic_node_request.v2",
            "config_hash": cfg.config_hash,
            "epoch": epoch,
            "node_id": node.node_id,
            "operator_id": node.operator_id,
            "window": window.to_dict(),
            "public_input": public.to_dict(),
            "reference_contract": {
                "schema_version": str(reference_cfg["protocol_version"]),
                "allowed_document_hashes": sorted(allowed_document_hashes),
                "card_field": str(reference_cfg["card_field"]),
                "top_level_citations": str(
                    reference_cfg["top_level_citations"]
                ),
            },
        }

        def validator(payload: Mapping[str, Any]) -> Mapping[str, Any]:
            return self._validate_semantic_payload(
                cfg,
                payload,
                allowed_document_hashes=allowed_document_hashes,
            )

        invocation = self._runtime.invoke(
            cfg,
            request,
            system_prompt=self._prompts.render(cfg, prompt_state, node.node_id),
            model_role="workspace",
            expected_schema="semantic_node_output.v2",
            ledger_path=window_root / "calls/semantic" / f"{node.node_id}.json",
            payload_validator=validator,
            workspace_snapshot=workspace_snapshot,
            allow_tools=True,
        )
        payload = invocation.payload
        core = {
            "node_id": node.node_id,
            "operator_id": node.operator_id,
            "evidence": payload["evidence"],
            "conflicts": payload["conflicts"],
            "causal_links": payload["causal_links"],
            "conclusions": payload["conclusions"],
            "unknowns": payload["unknowns"],
            "cited_document_hashes": payload["cited_document_hashes"],
            "raw_payload": payload,
        }
        return (
            V2SemanticOutput(
                node_id=node.node_id,
                operator_id=str(node.operator_id),
                evidence=tuple(payload["evidence"]),
                conflicts=tuple(payload["conflicts"]),
                causal_links=tuple(payload["causal_links"]),
                conclusions=tuple(payload["conclusions"]),
                unknowns=tuple(payload["unknowns"]),
                cited_document_hashes=tuple(payload["cited_document_hashes"]),
                raw_payload=dict(payload),
                output_hash=_hash_json(core),
            ),
            invocation,
        )

    def _generation_barrier(
        self,
        cfg: V2ProjectConfig,
        *,
        epoch: int,
        window: V2WindowSpec,
        public: V2PublicInputView,
        workspace_snapshot: Mapping[str, Any],
        prompt_state: V2PromptState,
        generation_nodes: Sequence[Any],
        semantic_outputs: Sequence[V2SemanticOutput],
        window_root: Path,
    ) -> tuple[tuple[V2GenerationOutput, ...], tuple[V2QoderInvocation, ...]]:
        self.require_config(cfg)
        expected = int(cfg.get("workflow.generation.nodes_per_layer"))
        semantic_expected = int(cfg.get("workflow.semantic.nodes_per_layer"))
        if len(generation_nodes) != expected or len(semantic_outputs) != semantic_expected:
            raise V2WorkflowError("generation barrier 输入节点数漂移")

        def activate(node: Any) -> tuple[V2GenerationOutput, V2QoderInvocation]:
            return self._invoke_generation(
                cfg,
                epoch=epoch,
                window=window,
                public=public,
                workspace_snapshot=workspace_snapshot,
                prompt_state=prompt_state,
                node=node,
                semantic_outputs=semantic_outputs,
                window_root=window_root,
            )

        workers = int(cfg.get("workflow.generation.worker_count"))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(activate, node) for node in generation_nodes]
            pairs = [future.result() for future in futures]
        if len(pairs) != expected:
            raise V2WorkflowError("generation barrier 未达到全量成功")
        return (
            tuple(pair[0] for pair in pairs),
            tuple(pair[1] for pair in pairs),
        )

    def _invoke_generation(
        self,
        cfg: V2ProjectConfig,
        *,
        epoch: int,
        window: V2WindowSpec,
        public: V2PublicInputView,
        workspace_snapshot: Mapping[str, Any],
        prompt_state: V2PromptState,
        node: Any,
        semantic_outputs: Sequence[V2SemanticOutput],
        window_root: Path,
    ) -> tuple[V2GenerationOutput, V2QoderInvocation]:
        self.require_config(cfg)
        request = {
            "schema_version": "alpha_beta_head_request.v2",
            "config_hash": cfg.config_hash,
            "epoch": epoch,
            "node_id": node.node_id,
            "window": window.to_dict(),
            "public_input_summary": {
                "payload_hash": public.payload_hash,
                "channel_record_counts": {key: len(value) for key, value in public.channels.items()},
                "channel_estimated_tokens": public.channel_estimated_tokens,
                "coverage_gaps": list(public.coverage_gaps),
            },
            "semantic_outputs": [item.to_dict() for item in semantic_outputs],
        }
        semantic_ids = {item.node_id for item in semantic_outputs}

        def validator(payload: Mapping[str, Any]) -> Mapping[str, Any]:
            return self._validate_generation_payload(
                cfg,
                payload,
                semantic_ids=semantic_ids,
            )

        invocation = self._runtime.invoke(
            cfg,
            request,
            system_prompt=self._prompts.render(cfg, prompt_state, node.node_id),
            model_role="generation",
            expected_schema="alpha_beta_head_output.v2",
            ledger_path=window_root / "calls/generation" / f"{node.node_id}.json",
            payload_validator=validator,
            workspace_snapshot=workspace_snapshot,
            allow_tools=True,
        )
        payload = invocation.payload
        core = {
            "node_id": node.node_id,
            **payload,
        }
        return (
            V2GenerationOutput(
                node_id=node.node_id,
                beta_text=payload["beta_text"],
                alpha_text=payload["alpha_text"],
                evidence_refs=tuple(payload["evidence_refs"]),
                semantic_node_ids=tuple(payload["semantic_node_ids"]),
                invalidation_conditions=tuple(payload["invalidation_conditions"]),
                unresolved_residual=tuple(payload["unresolved_residual"]),
                raw_payload=dict(payload),
                output_hash=_hash_json(core),
            ),
            invocation,
        )

    def _backward_barrier(
        self,
        cfg: V2ProjectConfig,
        *,
        epoch: int,
        window: V2WindowSpec,
        prompt_state: V2PromptState,
        semantic_outputs: Sequence[V2SemanticOutput],
        generation_outputs: Sequence[V2GenerationOutput],
        rich_loss: Any,
        diagnostic_only: bool,
        window_root: Path,
    ) -> tuple[tuple[V2NodeDirection, ...], tuple[V2QoderInvocation, ...]]:
        self.require_config(cfg)
        backward_view = rich_loss.backward_view()
        if "total_loss" in _canonical_json(backward_view):
            raise V2WorkflowError("Backward view 泄漏 total_loss")

        def activate(node: Any) -> tuple[V2NodeDirection, V2QoderInvocation]:
            return self._invoke_backward(
                cfg,
                epoch=epoch,
                window=window,
                prompt_state=prompt_state,
                node=node,
                semantic_outputs=semantic_outputs,
                generation_outputs=generation_outputs,
                rich_loss=rich_loss,
                diagnostic_only=diagnostic_only,
                window_root=window_root,
            )

        nodes = prompt_state.nodes
        expected = int(cfg.get("workflow.backward.expected_node_count"))
        if len(nodes) != expected:
            raise V2WorkflowError("backward 节点数漂移")
        workers = int(cfg.get("workflow.backward.worker_count"))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(activate, node) for node in nodes]
            pairs = [future.result() for future in futures]
        if len(pairs) != expected:
            raise V2WorkflowError("backward barrier 未达到全量成功")
        return (
            tuple(pair[0] for pair in pairs),
            tuple(pair[1] for pair in pairs),
        )

    def _invoke_backward(
        self,
        cfg: V2ProjectConfig,
        *,
        epoch: int,
        window: V2WindowSpec,
        prompt_state: V2PromptState,
        node: Any,
        semantic_outputs: Sequence[V2SemanticOutput],
        generation_outputs: Sequence[V2GenerationOutput],
        rich_loss: Any,
        diagnostic_only: bool,
        window_root: Path,
    ) -> tuple[V2NodeDirection, V2QoderInvocation]:
        self.require_config(cfg)
        loss_slice = self._node_loss_slice(
            cfg,
            node_id=node.node_id,
            node_kind=node.node_kind,
            semantic_outputs=semantic_outputs,
            generation_outputs=generation_outputs,
            rich_loss=rich_loss,
        )
        if "total_loss" in _canonical_json(loss_slice):
            raise V2WorkflowError("节点 Backward request 泄漏 total_loss")
        request = {
            "schema_version": "node_backward_request.v2",
            "config_hash": cfg.config_hash,
            "epoch": epoch,
            "window": window.to_dict(),
            "target_node_id": node.node_id,
            "target_node_kind": node.node_kind,
            "target_operator_id": node.operator_id,
            "current_node_state": node.to_dict(),
            "current_rendered_prompt": self._prompts.render(
                cfg,
                prompt_state,
                node.node_id,
            ),
            "diagnostic_only": diagnostic_only,
            "rich_loss_slice": loss_slice,
        }
        valid_nodes = {item.node_id for item in prompt_state.nodes}
        atom_ids = {str(item["atom_id"]) for item in loss_slice.get("residual_items") or []}

        def validator(payload: Mapping[str, Any]) -> Mapping[str, Any]:
            return self._validate_direction_payload(
                cfg,
                payload,
                node_id=node.node_id,
                diagnostic_only=diagnostic_only,
                valid_nodes=valid_nodes,
                visible_atom_ids=atom_ids,
            )

        invocation = self._runtime.invoke(
            cfg,
            request,
            system_prompt=self._prompts.backward_prompt(cfg),
            model_role="backward",
            expected_schema="node_prompt_direction.v2",
            ledger_path=window_root / "calls/backward" / f"{node.node_id}.json",
            payload_validator=validator,
            workspace_snapshot=None,
            allow_tools=False,
        )
        payload = invocation.payload
        core = dict(payload)
        return (
            V2NodeDirection(
                node_id=node.node_id,
                diagnosis=payload["diagnosis"],
                preserve_behaviors=tuple(payload["preserve_behaviors"]),
                missing_capabilities=tuple(payload["missing_capabilities"]),
                redundant_with_nodes=tuple(payload["redundant_with_nodes"]),
                desired_semantic_delta=payload["desired_semantic_delta"],
                evidence_atom_ids=tuple(payload["evidence_atom_ids"]),
                proposed_prompt_patch=payload["proposed_prompt_patch"],
                confidence=float(payload["confidence"]),
                diagnostic_only=bool(payload["diagnostic_only"]),
                output_hash=_hash_json(core),
            ),
            invocation,
        )

    def _node_loss_slice(
        self,
        cfg: V2ProjectConfig,
        *,
        node_id: str,
        node_kind: str,
        semantic_outputs: Sequence[V2SemanticOutput],
        generation_outputs: Sequence[V2GenerationOutput],
        rich_loss: Any,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        generation_by_id = {item.node_id: item for item in generation_outputs}
        semantic_by_id = {item.node_id: item for item in semantic_outputs}
        if node_kind == "generation":
            head_ids = {node_id}
            own_output: Mapping[str, Any] = generation_by_id[node_id].to_dict()
        else:
            head_ids = {item.node_id for item in generation_outputs if node_id in item.semantic_node_ids}
            own_output = semantic_by_id[node_id].to_dict()
        maximum = int(cfg.get("workflow.backward.max_residual_items_per_node"))
        text_limit = int(cfg.get("workflow.backward.max_atom_text_chars"))
        residuals = [
            item.to_dict() for item in rich_loss.residual_items if not head_ids or item.nearest_head_id in head_ids
        ]
        residuals.sort(key=lambda item: (-float(item["distance"]), item["atom_id"]))
        residuals = [
            {
                **item,
                "text": str(item["text"])[:text_limit],
                "standardized_concept": str(item["standardized_concept"])[:text_limit],
            }
            for item in residuals[:maximum]
        ]
        head_order = [item.node_id for item in generation_outputs]
        head_rows: dict[str, Any] = {}
        for head_id in sorted(head_ids):
            index = head_order.index(head_id)
            head_rows[head_id] = {
                "alpha": list(rich_loss.alpha_correlation_matrix[index]),
                "beta": list(rich_loss.beta_correlation_matrix[index]),
                "head_order": head_order,
            }
        report_rows = [
            item for item in rich_loss.semantic_mse["reports"] if not head_ids or item["nearest_head_id"] in head_ids
        ]
        peer_limit = int(cfg.get("workflow.backward.max_peer_summaries_per_node"))
        peers = []
        for item in (*semantic_outputs, *generation_outputs):
            if item.node_id == node_id:
                continue
            peers.append(
                {
                    "node_id": item.node_id,
                    "output_hash": item.output_hash,
                    "kind": "semantic" if isinstance(item, V2SemanticOutput) else "generation",
                }
            )
        return {
            "schema_version": "node_rich_loss_slice.v2",
            "node_id": node_id,
            "node_kind": node_kind,
            "own_output": own_output,
            "component_losses": dict(rich_loss.component_losses),
            "semantic_mse_reports": report_rows,
            "residual_items": residuals,
            "correlation_rows": head_rows,
            "attribution": rich_loss.attribution,
            "peer_summaries": peers[:peer_limit],
            "rich_loss_payload_hash": rich_loss.payload_hash,
        }

    def _validate_semantic_payload(
        self,
        cfg: V2ProjectConfig,
        payload: Mapping[str, Any],
        *,
        allowed_document_hashes: set[str],
    ) -> Mapping[str, Any]:
        self.require_config(cfg)
        model_expected = {
            "schema_version",
            "evidence",
            "conflicts",
            "causal_links",
            "conclusions",
            "unknowns",
        }
        normalized_expected = model_expected | {"cited_document_hashes"}
        payload_keys = frozenset(payload)
        if payload_keys not in {
            frozenset(model_expected),
            frozenset(normalized_expected),
        } or payload.get("schema_version") != "semantic_node_output.v2":
            raise V2WorkflowError(
                "semantic payload 字段/schema 漂移: "
                f"expected_model_keys={sorted(model_expected)}, "
                f"expected_normalized_keys={sorted(normalized_expected)}, "
                f"actual_keys={sorted(map(str, payload))}, "
                f"actual_schema={payload.get('schema_version')!r}"
            )
        result = {
            "schema_version": "semantic_node_output.v2",
            "evidence": list(_dict_tuple(payload["evidence"], "evidence")),
            "conflicts": list(_dict_tuple(payload["conflicts"], "conflicts")),
            "causal_links": list(_dict_tuple(payload["causal_links"], "causal_links")),
            "conclusions": list(_dict_tuple(payload["conclusions"], "conclusions")),
            "unknowns": list(_string_tuple(payload["unknowns"], "unknowns")),
        }
        card_hashes: set[str] = set()
        for field in ("evidence", "conflicts", "conclusions"):
            for card in result[field]:
                if set(card) != {"text", "document_hashes"}:
                    raise V2WorkflowError(
                        f"semantic {field} card 字段漂移"
                    )
                if not str(card["text"]).strip():
                    raise V2WorkflowError(
                        f"semantic {field} card text 为空"
                    )
                hashes = _string_tuple(
                    card["document_hashes"],
                    f"{field}.document_hashes",
                )
                if not hashes:
                    raise V2WorkflowError(
                        f"semantic {field} card 缺 document hash"
                    )
                card["text"] = str(card["text"]).strip()
                card["document_hashes"] = list(hashes)
                card_hashes.update(hashes)
        for card in result["causal_links"]:
            expected_card = {
                "cause",
                "relation",
                "effect",
                "conditions",
                "document_hashes",
            }
            if set(card) != expected_card:
                raise V2WorkflowError("semantic causal card 字段漂移")
            for field in ("cause", "relation", "effect"):
                value = str(card[field]).strip()
                if not value:
                    raise V2WorkflowError(
                        f"semantic causal {field} 为空"
                    )
                card[field] = value
            card["conditions"] = list(
                _string_tuple(card["conditions"], "causal.conditions")
            )
            hashes = _string_tuple(
                card["document_hashes"],
                "causal.document_hashes",
            )
            if not hashes:
                raise V2WorkflowError(
                    "semantic causal card 缺 document hash"
                )
            card["document_hashes"] = list(hashes)
            card_hashes.update(hashes)
        if any(
            len(value) != 64 or not re_full_hash(value)
            for value in card_hashes
        ):
            raise V2WorkflowError(
                "semantic card document_hashes 非小写 SHA256"
            )
        if not card_hashes.issubset(allowed_document_hashes):
            raise V2WorkflowError(
                "semantic card 引用 PublicInputView 之外文档"
            )
        derived_citations = sorted(card_hashes)
        if "cited_document_hashes" in payload:
            cached_citations = list(
                _string_tuple(
                    payload["cited_document_hashes"],
                    "cited_document_hashes",
                )
            )
            if cached_citations != derived_citations:
                raise V2WorkflowError(
                    "semantic cached citations 不等于 card 引用并集"
                )
        result["cited_document_hashes"] = derived_citations
        return result

    def _validate_generation_payload(
        self,
        cfg: V2ProjectConfig,
        payload: Mapping[str, Any],
        *,
        semantic_ids: set[str],
    ) -> Mapping[str, Any]:
        self.require_config(cfg)
        expected = {
            "schema_version",
            "beta_text",
            "alpha_text",
            "evidence_refs",
            "semantic_node_ids",
            "invalidation_conditions",
            "unresolved_residual",
        }
        if set(payload) != expected or payload.get("schema_version") != "alpha_beta_head_output.v2":
            raise V2WorkflowError(
                "generation payload 字段/schema 漂移: "
                f"expected_keys={sorted(expected)}, actual_keys={sorted(map(str, payload))}, "
                f"actual_schema={payload.get('schema_version')!r}"
            )
        beta = str(payload["beta_text"]).strip()
        alpha = str(payload["alpha_text"]).strip()
        if not beta or not alpha:
            raise V2WorkflowError("alpha/beta text 不得为空")
        node_ids = _string_tuple(payload["semantic_node_ids"], "semantic_node_ids")
        if not node_ids or not set(node_ids).issubset(semantic_ids):
            raise V2WorkflowError("generation semantic_node_ids 非法")
        return {
            "schema_version": "alpha_beta_head_output.v2",
            "beta_text": beta,
            "alpha_text": alpha,
            "evidence_refs": list(_string_tuple(payload["evidence_refs"], "evidence_refs")),
            "semantic_node_ids": list(node_ids),
            "invalidation_conditions": list(
                _string_tuple(payload["invalidation_conditions"], "invalidation_conditions")
            ),
            "unresolved_residual": list(_string_tuple(payload["unresolved_residual"], "unresolved_residual")),
        }

    def _validate_direction_payload(
        self,
        cfg: V2ProjectConfig,
        payload: Mapping[str, Any],
        *,
        node_id: str,
        diagnostic_only: bool,
        valid_nodes: set[str],
        visible_atom_ids: set[str],
    ) -> Mapping[str, Any]:
        self.require_config(cfg)
        expected = {
            "schema_version",
            "node_id",
            "diagnosis",
            "preserve_behaviors",
            "missing_capabilities",
            "redundant_with_nodes",
            "desired_semantic_delta",
            "evidence_atom_ids",
            "proposed_prompt_patch",
            "confidence",
            "diagnostic_only",
        }
        if set(payload) != expected or payload.get("schema_version") != "node_prompt_direction.v2":
            raise V2WorkflowError(
                "direction payload 字段/schema 漂移: "
                f"expected_keys={sorted(expected)}, actual_keys={sorted(map(str, payload))}, "
                f"actual_schema={payload.get('schema_version')!r}"
            )
        if payload.get("node_id") != node_id:
            raise V2WorkflowError("direction node_id 漂移")
        if bool(payload.get("diagnostic_only")) != diagnostic_only:
            raise V2WorkflowError("direction diagnostic_only 漂移")
        redundant = _string_tuple(payload["redundant_with_nodes"], "redundant_with_nodes")
        if not set(redundant).issubset(valid_nodes - {node_id}):
            raise V2WorkflowError("direction redundant_with_nodes 非法")
        evidence = _string_tuple(payload["evidence_atom_ids"], "evidence_atom_ids")
        if not set(evidence).issubset(visible_atom_ids):
            raise V2WorkflowError("direction 引用了不可见 atom_id")
        confidence = float(payload["confidence"])
        if not 0.0 <= confidence <= 1.0:
            raise V2WorkflowError("direction confidence 越界")
        patch = str(payload["proposed_prompt_patch"]).strip()
        if len(patch) > int(cfg.get("training.optimizer.max_patch_chars")):
            raise V2WorkflowError("direction patch 超长")
        diagnosis = str(payload["diagnosis"]).strip()
        delta = str(payload["desired_semantic_delta"]).strip()
        if not diagnosis or not delta:
            raise V2WorkflowError("direction diagnosis/delta 不得为空")
        return {
            "schema_version": "node_prompt_direction.v2",
            "node_id": node_id,
            "diagnosis": diagnosis,
            "preserve_behaviors": list(_string_tuple(payload["preserve_behaviors"], "preserve_behaviors")),
            "missing_capabilities": list(_string_tuple(payload["missing_capabilities"], "missing_capabilities")),
            "redundant_with_nodes": list(redundant),
            "desired_semantic_delta": delta,
            "evidence_atom_ids": list(evidence),
            "proposed_prompt_patch": patch,
            "confidence": confidence,
            "diagnostic_only": diagnostic_only,
        }


def re_full_hash(value: str) -> bool:
    return all(char in "0123456789abcdef" for char in value.lower())

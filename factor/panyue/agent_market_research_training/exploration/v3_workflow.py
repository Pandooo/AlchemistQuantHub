"""SPEC v3 Forward：8 Workflow → 匿名融合 → 4 Alpha → 1 Beta。"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import date
from typing import Any

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_fusion import AnonymousSemanticFusionCompiler
from .v3_prompt import V3PromptCompiler
from .v3_runtime import V3CodexInvocation, V3CodexRuntime
from .v3_sandbox import V3PitSandbox, V3SandboxLayout
from .v3_schema import V3NativeSchemaCompiler
from .v3_types import (
    V3AlphaOutput,
    V3BarrierTrace,
    V3BetaConflict,
    V3BetaOutput,
    V3ClaimAttribution,
    V3ForwardResult,
    V3PromptState,
    V3PublicInputView,
    V3WorkflowOutput,
)


class V3ForwardError(RuntimeError):
    """Forward 输入、barrier、身份隔离或模型结果违反冻结合同。"""


class V3ForwardBarrierError(V3ForwardError):
    """一层 barrier 未完整闭合；成功调用账本仍保留供同 identity 恢复。"""

    def __init__(
        self,
        stage: str,
        trace: V3BarrierTrace,
        errors: Mapping[str, BaseException],
    ) -> None:
        self.stage = str(stage)
        self.trace = trace
        self.errors = dict(errors)
        summary = "; ".join(
            f"{node_id}={type(error).__name__}: {error}"
            for node_id, error in sorted(errors.items())
        )
        super().__init__(f"{stage} barrier 未闭合: {summary}")


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _require_sha256(value: str, *, label: str) -> str:
    rendered = str(value)
    if re.fullmatch(r"[0-9a-f]{64}", rendered) is None:
        raise V3ForwardError(f"{label} 必须为小写 SHA256: {rendered!r}")
    return rendered


def _as_date(value: str, *, label: str) -> date:
    rendered = str(value).strip()
    try:
        return date.fromisoformat(rendered[:10])
    except ValueError as exc:
        raise V3ForwardError(f"{label} 不是 ISO 日期: {value!r}") from exc


class _ConcurrencyMeter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = 0
        self._maximum = 0

    def enter(self) -> None:
        with self._lock:
            self._active += 1
            self._maximum = max(self._maximum, self._active)

    def leave(self) -> None:
        with self._lock:
            self._active -= 1
            if self._active < 0:
                raise V3ForwardError("barrier concurrency 计数下溢")

    @property
    def maximum(self) -> int:
        with self._lock:
            return self._maximum


BarrierTask = Callable[[str], tuple[Any, V3CodexInvocation]]
ProgressCallback = Callable[[str, Mapping[str, Any]], None]


class V3ForwardWorkflow(V3ConfigBound):
    """执行不含 HiddenTeacher 的完整 Forward，并生成私有信用 sidecar。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        sandbox: V3PitSandbox | None = None,
        schemas: V3NativeSchemaCompiler | None = None,
        prompts: V3PromptCompiler | None = None,
        fusion: AnonymousSemanticFusionCompiler | None = None,
        runtime: V3CodexRuntime | None = None,
    ) -> None:
        super().__init__(cfg)
        self._sandbox = sandbox or V3PitSandbox(cfg)
        self._schemas = schemas or V3NativeSchemaCompiler(cfg)
        self._prompts = prompts or V3PromptCompiler(cfg)
        self._fusion = fusion or AnonymousSemanticFusionCompiler(cfg)
        self._runtime = runtime or V3CodexRuntime(
            cfg,
            sandbox=self._sandbox,
            schema_compiler=self._schemas,
        )

    def run(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        prompt_state: V3PromptState,
        public_input: V3PublicInputView,
        evidence_table: Sequence[Mapping[str, Any]],
        pit_market_snapshot: Mapping[str, Any],
        progress_callback: ProgressCallback | None = None,
    ) -> V3ForwardResult:
        """运行 13 个 Forward 逻辑调用；接口刻意不接受 teacher 参数。"""

        self.require_config(cfg)
        if not str(run_identity).strip():
            raise V3ForwardError("run_identity 不得为空")
        self._prompts.validate_state(cfg, prompt_state)
        evidence_rows = tuple(dict(item) for item in evidence_table)
        snapshot = dict(pit_market_snapshot)
        allowed_hashes = self._validate_forward_inputs(
            cfg,
            public_input=public_input,
            evidence_table=evidence_rows,
            pit_market_snapshot=snapshot,
        )
        window = public_input.window

        workflow_results, workflow_trace = self._run_barrier(
            cfg,
            stage="workflow_forward",
            node_ids=self._schemas.workflow_node_ids(cfg),
            worker_count=int(
                cfg.get(cfg, "workflow.workflow_layer.worker_count")
            ),
            task=lambda node_id: self._workflow_activation(
                cfg,
                run_identity=run_identity,
                prompt_state=prompt_state,
                public_input=public_input,
                evidence_table=evidence_rows,
                pit_market_snapshot=snapshot,
                allowed_document_hashes=allowed_hashes,
                node_id=node_id,
            ),
        )
        workflow_outputs = tuple(
            workflow_results[node_id][0]
            for node_id in self._schemas.workflow_node_ids(cfg)
        )
        workflow_invocations = tuple(
            workflow_results[node_id][1]
            for node_id in self._schemas.workflow_node_ids(cfg)
        )
        self._emit_progress(
            cfg,
            progress_callback,
            "workflow_barrier",
            {
                "trace": workflow_trace.to_dict(),
                "outputs": [item.to_dict() for item in workflow_outputs],
                "invocations": [
                    self._checkpoint_invocation_summary(cfg, item)
                    for item in workflow_invocations
                ],
            },
        )
        fusion_bundle = self._fusion.compile(cfg, workflow_outputs)
        self._emit_progress(
            cfg,
            progress_callback,
            "anonymous_fusion",
            {"fusion": fusion_bundle.to_dict()},
        )

        alpha_results, alpha_trace = self._run_barrier(
            cfg,
            stage="alpha_forward",
            node_ids=self._schemas.alpha_node_ids(cfg),
            worker_count=int(cfg.get(cfg, "workflow.alpha_layer.worker_count")),
            task=lambda node_id: self._alpha_activation(
                cfg,
                run_identity=run_identity,
                prompt_state=prompt_state,
                public_input=public_input,
                fusion_payload=fusion_bundle.model_visible_payload(),
                visible_blocks=fusion_bundle.visible_blocks,
                node_id=node_id,
            ),
        )
        alpha_outputs = tuple(
            alpha_results[node_id][0]
            for node_id in self._schemas.alpha_node_ids(cfg)
        )
        alpha_invocations = tuple(
            alpha_results[node_id][1]
            for node_id in self._schemas.alpha_node_ids(cfg)
        )
        fusion_bundle = self._fusion.attach_downstream_attribution(
            cfg,
            fusion_bundle,
            alpha_outputs,
        )
        beta_packages, alpha_sidecar = self._anonymous_alpha_packages(
            cfg,
            prompt_state=prompt_state,
            alpha_outputs=alpha_outputs,
            alpha_invocations=alpha_invocations,
        )
        self._emit_progress(
            cfg,
            progress_callback,
            "alpha_barrier",
            {
                "trace": alpha_trace.to_dict(),
                "outputs": [item.to_dict() for item in alpha_outputs],
                "fusion": fusion_bundle.to_dict(),
                "alpha_identity_sidecar": list(alpha_sidecar),
                "invocations": [
                    self._checkpoint_invocation_summary(cfg, item)
                    for item in alpha_invocations
                ],
            },
        )

        beta_results, beta_trace = self._run_barrier(
            cfg,
            stage="beta_forward",
            node_ids=self._schemas.beta_node_ids(cfg),
            worker_count=int(cfg.get(cfg, "workflow.beta_layer.worker_count")),
            task=lambda node_id: self._beta_activation(
                cfg,
                run_identity=run_identity,
                prompt_state=prompt_state,
                public_input=public_input,
                report_packages=beta_packages,
                node_id=node_id,
            ),
        )
        beta_node_ids = self._schemas.beta_node_ids(cfg)
        beta_output = beta_results[beta_node_ids[0]][0]
        beta_invocation = beta_results[beta_node_ids[0]][1]
        alpha_sidecar = self._attach_beta_attribution(
            cfg,
            alpha_sidecar=alpha_sidecar,
            beta_output=beta_output,
        )
        self._emit_progress(
            cfg,
            progress_callback,
            "beta_forward",
            {
                "trace": beta_trace.to_dict(),
                "output": beta_output.to_dict(),
                "alpha_identity_sidecar": list(alpha_sidecar),
                "invocation": self._checkpoint_invocation_summary(
                    cfg,
                    beta_invocation,
                ),
            },
        )

        invocations = (*workflow_invocations, *alpha_invocations, beta_invocation)
        summaries = tuple(
            self._invocation_summary(cfg, invocation) for invocation in invocations
        )
        logical_calls = len(invocations)
        expected_calls = int(
            cfg.get(cfg, "training.call_contract.forward_per_window")
        )
        if logical_calls != expected_calls:
            raise V3ForwardError(
                f"Forward 逻辑调用数漂移: {logical_calls} != {expected_calls}"
            )
        core = {
            "schema_version": "forward_result.v3",
            "run_identity": str(run_identity),
            "window_id": window.window_id,
            "workflow_outputs": [item.to_dict() for item in workflow_outputs],
            "fusion": fusion_bundle.to_dict(),
            "alpha_outputs": [item.to_dict() for item in alpha_outputs],
            "alpha_identity_sidecar": list(alpha_sidecar),
            "beta_output": beta_output.to_dict(),
        }
        return V3ForwardResult(
            schema_version="forward_result.v3",
            run_identity=str(run_identity),
            window_id=window.window_id,
            workflow_outputs=workflow_outputs,
            fusion=fusion_bundle,
            alpha_outputs=alpha_outputs,
            alpha_identity_sidecar=alpha_sidecar,
            beta_output=beta_output,
            barrier_traces=(workflow_trace, alpha_trace, beta_trace),
            invocation_summaries=summaries,
            logical_call_count=logical_calls,
            cache_hit_count=sum(item.cache_hit for item in invocations),
            output_hash=_hash_json(core),
        )

    def _emit_progress(
        self,
        cfg: V3ProjectConfig,
        callback: ProgressCallback | None,
        stage: str,
        payload: Mapping[str, Any],
    ) -> None:
        self.require_config(cfg)
        if callback is not None:
            callback(str(stage), dict(payload))

    def _run_barrier(
        self,
        cfg: V3ProjectConfig,
        *,
        stage: str,
        node_ids: Sequence[str],
        worker_count: int,
        task: BarrierTask,
    ) -> tuple[dict[str, tuple[Any, V3CodexInvocation]], V3BarrierTrace]:
        self.require_config(cfg)
        nodes = tuple(map(str, node_ids))
        expected = len(nodes)
        if expected < 1 or len(set(nodes)) != expected:
            raise V3ForwardError(f"{stage} node_ids 必须非空且唯一")
        if int(worker_count) != expected:
            raise V3ForwardError(
                f"{stage} worker_count 必须等于节点数: {worker_count} != {expected}"
            )
        timeout = int(
            cfg.get(cfg, "runtime.concurrency.barrier_start_timeout_seconds")
        )
        start_barrier = threading.Barrier(expected, timeout=timeout)
        meter = _ConcurrencyMeter()

        def wrapped(node_id: str) -> tuple[Any, V3CodexInvocation]:
            meter.enter()
            try:
                start_barrier.wait()
                return task(node_id)
            finally:
                meter.leave()

        futures: dict[str, Future[tuple[Any, V3CodexInvocation]]] = {}
        with ThreadPoolExecutor(
            max_workers=worker_count,
            thread_name_prefix=f"v3-{stage}",
        ) as executor:
            for node_id in nodes:
                futures[node_id] = executor.submit(wrapped, node_id)
            results: dict[str, tuple[Any, V3CodexInvocation]] = {}
            errors: dict[str, BaseException] = {}
            for node_id in nodes:
                try:
                    results[node_id] = futures[node_id].result()
                except BaseException as exc:  # noqa: BLE001 - barrier 聚合后失败关闭
                    errors[node_id] = exc
        trace = V3BarrierTrace(
            stage=stage,
            expected_count=expected,
            submitted_count=len(futures),
            succeeded_count=len(results),
            failed_count=len(errors),
            max_observed_concurrency=meter.maximum,
            node_ids=nodes,
        )
        if errors:
            raise V3ForwardBarrierError(stage, trace, errors)
        if len(results) != expected or meter.maximum != expected:
            raise V3ForwardError(
                f"{stage} barrier 并发证明失败: results={len(results)}, "
                f"peak={meter.maximum}, expected={expected}"
            )
        return results, trace

    def _workflow_activation(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        prompt_state: V3PromptState,
        public_input: V3PublicInputView,
        evidence_table: Sequence[Mapping[str, Any]],
        pit_market_snapshot: Mapping[str, Any],
        allowed_document_hashes: Sequence[str],
        node_id: str,
    ) -> tuple[V3WorkflowOutput, V3CodexInvocation]:
        self.require_config(cfg)
        nodes = self._schemas.workflow_node_ids(cfg)
        operators = tuple(
            map(str, cfg.get(cfg, "workflow.workflow_layer.operator_basis"))
        )
        operator_id = operators[nodes.index(node_id)]
        output_schema = self._schemas.specialize_workflow(
            cfg,
            node_id=node_id,
            operator_id=operator_id,
            allowed_document_hashes=allowed_document_hashes,
        )
        request = {
            "schema_version": "workflow_forward_request.v3",
            "node_id": node_id,
            "operator_id": operator_id,
            "window_id": public_input.window.window_id,
            "target_month": public_input.window.target_month,
            "pit_upper_bound_exclusive": public_input.window.target_start,
            "input_paths": {
                "public_reports": "input/public_reports/public_input.json",
                "evidence_table": "input/evidence_table/evidence_table.json",
                "pit_market_snapshot": (
                    "input/pit_market_snapshot/pit_market_snapshot.json"
                ),
                "tool_guide": str(
                    "tools/" + cfg.get(cfg, "harness.tools.guide_filename")
                ),
            },
            "allowed_document_hashes": list(allowed_document_hashes),
            "public_input_payload_hash": public_input.payload_hash,
            "dataset_hash": public_input.dataset_hash,
            "coverage_gaps": list(public_input.coverage_gaps),
            "style_blueprint_applicable": operator_id
            == str(cfg.get(cfg, "workflow.workflow_layer.style_node_operator")),
        }
        invocation = self._invoke_in_sandbox(
            cfg,
            run_identity=run_identity,
            window_id=public_input.window.window_id,
            stage="workflow_forward",
            node_id=node_id,
            model_role="workflow",
            expected_schema=str(
                cfg.get(cfg, "workflow.output_contract.workflow_schema")
            ),
            output_schema=output_schema,
            system_prompt=self._prompts.render(cfg, prompt_state, node_id),
            request=request,
            pit_upper_bound=public_input.window.target_start,
            public_input=public_input.to_dict(),
            evidence_table=evidence_table,
            pit_market_snapshot=pit_market_snapshot,
        )
        self._schemas.validate_instance(cfg, output_schema, invocation.payload)
        return (
            self._parse_workflow_output(
                cfg,
                payload=invocation.payload,
                invocation=invocation,
                node_id=node_id,
                operator_id=operator_id,
                allowed_document_hashes=allowed_document_hashes,
            ),
            invocation,
        )

    def _alpha_activation(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        prompt_state: V3PromptState,
        public_input: V3PublicInputView,
        fusion_payload: Mapping[str, Any],
        visible_blocks: Mapping[str, Sequence[Any]],
        node_id: str,
    ) -> tuple[V3AlphaOutput, V3CodexInvocation]:
        self.require_config(cfg)
        prompt_node = prompt_state.by_id()[node_id]
        claim_namespace = "rpt_" + _hash_json(
            {
                "contract": "opaque_alpha_claim_namespace.v1",
                "run_identity": str(run_identity),
                "window_id": public_input.window.window_id,
                "node_id": node_id,
                "prompt_hash": prompt_node.prompt_hash,
                "fusion_payload_hash": str(fusion_payload["payload_hash"]),
            }
        )[:16]
        block_ids_by_kind = {
            str(kind): tuple(
                str(block.anonymous_block_id) for block in blocks
            )
            for kind, blocks in visible_blocks.items()
        }
        all_ids = tuple(
            sorted(
                block_id
                for values in block_ids_by_kind.values()
                for block_id in values
            )
        )
        output_schema = self._schemas.specialize_alpha(
            cfg,
            node_id=node_id,
            claim_namespace=claim_namespace,
            block_ids_by_kind=block_ids_by_kind,
        )
        request = {
            "schema_version": "alpha_forward_request.v3",
            "node_id": node_id,
            "window_id": public_input.window.window_id,
            "target_month": public_input.window.target_month,
            "claim_namespace": claim_namespace,
            "anonymous_fusion": dict(fusion_payload),
            "required_anonymous_block_ids": list(all_ids),
            "require_complete_formal_report": bool(
                cfg.get(
                    cfg,
                    "workflow.alpha_layer.complete_formal_report_required",
                )
            ),
        }
        invocation = self._invoke_in_sandbox(
            cfg,
            run_identity=run_identity,
            window_id=public_input.window.window_id,
            stage="alpha_forward",
            node_id=node_id,
            model_role="alpha",
            expected_schema=str(
                cfg.get(cfg, "workflow.output_contract.alpha_schema")
            ),
            output_schema=output_schema,
            system_prompt=self._prompts.render(cfg, prompt_state, node_id),
            request=request,
            pit_upper_bound=public_input.window.target_start,
            public_input=request,
            evidence_table=(),
            pit_market_snapshot=self._no_market_snapshot(
                cfg, public_input.window.target_start
            ),
        )
        self._schemas.validate_instance(cfg, output_schema, invocation.payload)
        return (
            self._parse_alpha_output(
                cfg,
                payload=invocation.payload,
                invocation=invocation,
                node_id=node_id,
                claim_namespace=claim_namespace,
                block_ids_by_kind=block_ids_by_kind,
            ),
            invocation,
        )

    def _beta_activation(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        prompt_state: V3PromptState,
        public_input: V3PublicInputView,
        report_packages: Sequence[Mapping[str, Any]],
        node_id: str,
    ) -> tuple[V3BetaOutput, V3CodexInvocation]:
        self.require_config(cfg)
        claims = tuple(
            sorted(
                str(claim["claim_id"])
                for package in report_packages
                for claim in package["private"]["claim_attribution"]
            )
        )
        output_schema = self._schemas.specialize_beta(
            cfg,
            node_id=node_id,
            allowed_alpha_claim_ids=claims,
        )
        request = {
            "schema_version": "beta_forward_request.v3",
            "node_id": node_id,
            "window_id": public_input.window.window_id,
            "target_month": public_input.window.target_month,
            "anonymous_report_packages": [dict(item) for item in report_packages],
            "required_conflict_count": int(
                cfg.get(cfg, "workflow.beta_layer.conflict_count")
            ),
        }
        self._assert_beta_input_isolation(cfg, request)
        invocation = self._invoke_in_sandbox(
            cfg,
            run_identity=run_identity,
            window_id=public_input.window.window_id,
            stage="beta_forward",
            node_id=node_id,
            model_role="beta",
            expected_schema=str(
                cfg.get(cfg, "workflow.output_contract.beta_schema")
            ),
            output_schema=output_schema,
            system_prompt=self._prompts.render(cfg, prompt_state, node_id),
            request=request,
            pit_upper_bound=public_input.window.target_start,
            public_input=request,
            evidence_table=(),
            pit_market_snapshot=self._no_market_snapshot(
                cfg, public_input.window.target_start
            ),
        )
        self._schemas.validate_instance(cfg, output_schema, invocation.payload)
        return (
            self._parse_beta_output(
                cfg,
                payload=invocation.payload,
                invocation=invocation,
                node_id=node_id,
                allowed_claim_ids=claims,
            ),
            invocation,
        )

    def _invoke_in_sandbox(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        window_id: str,
        stage: str,
        node_id: str,
        model_role: str,
        expected_schema: str,
        output_schema: Mapping[str, Any],
        system_prompt: str,
        request: Mapping[str, Any],
        pit_upper_bound: str,
        public_input: Mapping[str, Any],
        evidence_table: Sequence[Mapping[str, Any]],
        pit_market_snapshot: Mapping[str, Any],
    ) -> V3CodexInvocation:
        self.require_config(cfg)
        sandbox_run = (
            "fw-"
            + _hash_json(
                {
                    "run_identity": str(run_identity),
                    "window_id": str(window_id),
                    "stage": str(stage),
                }
            )[:20]
        )
        layout: V3SandboxLayout = self._sandbox.materialize(
            cfg,
            run_id=sandbox_run,
            node_id=node_id,
            pit_upper_bound=pit_upper_bound,
            public_input=public_input,
            evidence_table=evidence_table,
            pit_market_snapshot=pit_market_snapshot,
        )
        try:
            call_id = f"{window_id}.{stage}.{node_id}"
            return self._runtime.invoke(
                cfg,
                request,
                call_id=call_id,
                node_id=node_id,
                model_role=model_role,
                expected_schema=expected_schema,
                output_schema=output_schema,
                system_prompt=system_prompt,
                layout=layout,
                ledger_path=self._runtime.ledger_path(
                    cfg,
                    run_identity=run_identity,
                    window_id=window_id,
                    stage=stage,
                    node_id=node_id,
                ),
            )
        finally:
            self._sandbox.cleanup(cfg, layout)

    def _parse_workflow_output(
        self,
        cfg: V3ProjectConfig,
        *,
        payload: Mapping[str, Any],
        invocation: V3CodexInvocation,
        node_id: str,
        operator_id: str,
        allowed_document_hashes: Sequence[str],
    ) -> V3WorkflowOutput:
        self.require_config(cfg)
        allowed = set(map(str, allowed_document_hashes))
        kinds = (
            "evidence",
            "causal_chains",
            "conflicts",
            "counter_evidence",
            "uncertainties",
            "conclusions",
        )
        cards = {
            kind: tuple(dict(item) for item in payload[kind]) for kind in kinds
        }
        if not any(cards.values()):
            raise V3ForwardError(f"{node_id} 未输出任何研究语义卡")
        document_hashes: set[str] = set()
        for kind, rows in cards.items():
            local_ids = [str(item["local_id"]) for item in rows]
            if len(local_ids) != len(set(local_ids)):
                raise V3ForwardError(f"{node_id}/{kind} local_id 重复")
            for row in rows:
                refs = tuple(map(str, row["document_hashes"]))
                unknown = sorted(set(refs) - allowed)
                if unknown:
                    raise V3ForwardError(
                        f"{node_id}/{kind} 构造了未知文档引用: {unknown}"
                    )
                document_hashes.update(refs)
        blueprint = dict(payload["style_blueprint"])
        applicable = bool(blueprint["applicable"])
        style_operator = str(
            cfg.get(cfg, "workflow.workflow_layer.style_node_operator")
        )
        style_fields = tuple(key for key in blueprint if key != "applicable")
        if operator_id == style_operator:
            if not applicable or any(not str(blueprint[key]).strip() for key in style_fields):
                raise V3ForwardError(f"{node_id} 必须输出完整 style_blueprint")
        elif applicable or any(str(blueprint[key]) for key in style_fields):
            raise V3ForwardError(
                f"{node_id} 非文学节点的 style_blueprint 必须关闭并清空"
            )
        if invocation.response_hash != _hash_json(dict(payload)):
            raise V3ForwardError(f"{node_id} response_hash 不闭合")
        return V3WorkflowOutput(
            node_id=node_id,
            operator_id=operator_id,
            evidence=cards["evidence"],
            causal_chains=cards["causal_chains"],
            conflicts=cards["conflicts"],
            counter_evidence=cards["counter_evidence"],
            uncertainties=cards["uncertainties"],
            conclusions=cards["conclusions"],
            style_blueprint=blueprint,
            source_document_hashes=tuple(sorted(document_hashes)),
            tool_ledger=tuple(dict(item) for item in invocation.command_events),
            source_prompt_hash=invocation.system_prompt_hash,
            raw_payload=dict(payload),
            output_hash=invocation.response_hash,
        )

    def _parse_alpha_output(
        self,
        cfg: V3ProjectConfig,
        *,
        payload: Mapping[str, Any],
        invocation: V3CodexInvocation,
        node_id: str,
        claim_namespace: str,
        block_ids_by_kind: Mapping[str, Sequence[str]],
    ) -> V3AlphaOutput:
        self.require_config(cfg)
        report_text = str(payload["report_text"])
        self._reject_public_terms(
            cfg,
            report_text,
            cfg.get(cfg, "workflow.alpha_layer.public_forbidden_terms"),
            label=f"{node_id}.report_text",
        )
        private = dict(payload["private"])
        all_ids = {
            str(block_id)
            for values in block_ids_by_kind.values()
            for block_id in values
        }
        supplied = tuple(map(str, private["anonymous_block_refs"]))
        if (
            cfg.get(cfg, "workflow.alpha_layer.require_all_fused_blocks") is True
            and (set(supplied) != all_ids or len(supplied) != len(all_ids))
        ):
            missing = sorted(all_ids - set(supplied))
            extra = sorted(set(supplied) - all_ids)
            raise V3ForwardError(
                f"{node_id} 未完整遍历匿名融合块: missing={missing}, extra={extra}"
            )
        claims: list[V3ClaimAttribution] = []
        for row in private["claim_attribution"]:
            claim_id = str(row["claim_id"])
            if not claim_id.startswith(f"claim_{claim_namespace}_"):
                raise V3ForwardError(f"{node_id} claim namespace 漂移")
            evidence_refs = tuple(map(str, row["evidence_refs"]))
            causal_refs = tuple(map(str, row["causal_refs"]))
            conflict_refs = tuple(map(str, row["conflict_refs"]))
            if not {*evidence_refs, *causal_refs, *conflict_refs}:
                raise V3ForwardError(f"{node_id}/{claim_id} 没有任何证据责任引用")
            claims.append(
                V3ClaimAttribution(
                    claim_id=claim_id,
                    claim_text=str(row["claim_text"]),
                    evidence_refs=evidence_refs,
                    causal_refs=causal_refs,
                    conflict_refs=conflict_refs,
                )
            )
        if invocation.response_hash != _hash_json(dict(payload)):
            raise V3ForwardError(f"{node_id} response_hash 不闭合")
        return V3AlphaOutput(
            node_id=node_id,
            report_text=report_text,
            evidence_refs=tuple(map(str, private["evidence_refs"])),
            causal_refs=tuple(map(str, private["causal_refs"])),
            conflict_refs=tuple(map(str, private["conflict_refs"])),
            style_profile={
                str(key): str(value)
                for key, value in private["style_profile"].items()
            },
            anonymous_block_refs=supplied,
            claim_attribution=tuple(claims),
            invalidation_conditions=tuple(
                map(str, private["invalidation_conditions"])
            ),
            unresolved_questions=tuple(map(str, private["unresolved_questions"])),
            audit_metadata=dict(private["audit_metadata"]),
            raw_payload=dict(payload),
            output_hash=invocation.response_hash,
        )

    def _parse_beta_output(
        self,
        cfg: V3ProjectConfig,
        *,
        payload: Mapping[str, Any],
        invocation: V3CodexInvocation,
        node_id: str,
        allowed_claim_ids: Sequence[str],
    ) -> V3BetaOutput:
        self.require_config(cfg)
        allowed = set(map(str, allowed_claim_ids))
        conflicts: list[V3BetaConflict] = []
        for row in payload["conflicts"]:
            public_fields = {
                key: value
                for key, value in row.items()
                if key != "alpha_claim_refs"
            }
            self._reject_public_terms(
                cfg,
                public_fields,
                cfg.get(cfg, "workflow.beta_layer.public_forbidden_terms"),
                label=f"{node_id}.{row['conflict_id']}",
            )
            refs = tuple(map(str, row["alpha_claim_refs"]))
            unknown = sorted(set(refs) - allowed)
            if unknown:
                raise V3ForwardError(
                    f"{node_id}/{row['conflict_id']} 构造未知 claim: {unknown}"
                )
            conflicts.append(
                V3BetaConflict(
                    conflict_id=str(row["conflict_id"]),
                    conflict_text=str(row["conflict_text"]),
                    force_a=str(row["force_a"]),
                    force_b=str(row["force_b"]),
                    binding_constraint=str(row["binding_constraint"]),
                    transmission_path=str(row["transmission_path"]),
                    horizon=str(row["horizon"]),
                    invalidation_conditions=tuple(
                        map(str, row["invalidation_conditions"])
                    ),
                    uncertainty=str(row["uncertainty"]),
                    alpha_claim_refs=refs,
                )
            )
        expected = int(cfg.get(cfg, "workflow.beta_layer.conflict_count"))
        if len(conflicts) != expected:
            raise V3ForwardError(
                f"Beta 核心矛盾数漂移: {len(conflicts)} != {expected}"
            )
        if invocation.response_hash != _hash_json(dict(payload)):
            raise V3ForwardError(f"{node_id} response_hash 不闭合")
        return V3BetaOutput(
            node_id=node_id,
            conflicts=tuple(conflicts),
            audit_metadata=dict(payload["audit_metadata"]),
            raw_payload=dict(payload),
            output_hash=invocation.response_hash,
        )

    def _anonymous_alpha_packages(
        self,
        cfg: V3ProjectConfig,
        *,
        prompt_state: V3PromptState,
        alpha_outputs: Sequence[V3AlphaOutput],
        alpha_invocations: Sequence[V3CodexInvocation],
    ) -> tuple[tuple[dict[str, Any], ...], tuple[dict[str, Any], ...]]:
        self.require_config(cfg)
        if len(alpha_outputs) != len(alpha_invocations):
            raise V3ForwardError("Alpha 输出与 invocation 数量不一致")
        prompt_by_id = prompt_state.by_id()
        package_rows: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        seen_claims: set[str] = set()
        for output, invocation in zip(alpha_outputs, alpha_invocations, strict=True):
            if output.node_id != invocation.node_id:
                raise V3ForwardError("Alpha output/invocation node_id 错配")
            private = {
                "evidence_refs": list(output.evidence_refs),
                "causal_refs": list(output.causal_refs),
                "conflict_refs": list(output.conflict_refs),
                "style_profile": dict(output.style_profile),
                "anonymous_block_refs": list(output.anonymous_block_refs),
                "claim_attribution": [
                    item.to_dict() for item in output.claim_attribution
                ],
                "invalidation_conditions": list(output.invalidation_conditions),
                "unresolved_questions": list(output.unresolved_questions),
            }
            report_core = {
                "report_text": output.report_text,
                "private": private,
            }
            report_content_hash = _hash_json(report_core)
            report_id = f"rpt_{report_content_hash[:16]}"
            claim_ids = tuple(
                item.claim_id for item in output.claim_attribution
            )
            overlap = seen_claims.intersection(claim_ids)
            if overlap:
                raise V3ForwardError(
                    f"Alpha opaque claim 跨报告冲突: {sorted(overlap)}"
                )
            seen_claims.update(claim_ids)
            package = {
                "report_id": report_id,
                **report_core,
            }
            sidecar_core = {
                "schema_version": "alpha_identity_sidecar.v3",
                "report_id": report_id,
                "report_content_hash": report_content_hash,
                "opaque_claim_ids": list(claim_ids),
                "source_alpha_node_id": output.node_id,
                "source_prompt_hash": prompt_by_id[output.node_id].prompt_hash,
                "source_response_hash": output.output_hash,
            }
            sidecar = {**sidecar_core, "row_hash": _hash_json(sidecar_core)}
            package_rows.append((report_id, package, sidecar))
        report_ids = [item[0] for item in package_rows]
        if len(report_ids) != len(set(report_ids)):
            raise V3ForwardError("opaque report_id 内容哈希冲突")
        ordered = sorted(package_rows, key=lambda item: item[0])
        packages = tuple(item[1] for item in ordered)
        sidecar = tuple(item[2] for item in ordered)
        visible = _canonical_json(packages).lower()
        leaked = sorted(
            node_id
            for node_id in self._schemas.alpha_node_ids(cfg)
            if node_id.lower() in visible
        )
        if leaked or '"node_id"' in visible:
            raise V3ForwardError(
                f"Beta 可见报告包泄露 Alpha 身份: {leaked or ['node_id key']}"
            )
        return packages, sidecar

    def _attach_beta_attribution(
        self,
        cfg: V3ProjectConfig,
        *,
        alpha_sidecar: Sequence[Mapping[str, Any]],
        beta_output: V3BetaOutput,
    ) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        claim_to_conflicts: dict[str, set[str]] = {}
        for conflict in beta_output.conflicts:
            for claim_id in conflict.alpha_claim_refs:
                claim_to_conflicts.setdefault(claim_id, set()).add(
                    conflict.conflict_id
                )
        rows = []
        for raw in alpha_sidecar:
            core = {
                key: value for key, value in raw.items() if key != "row_hash"
            }
            core["beta_conflict_attribution"] = {
                claim_id: sorted(claim_to_conflicts.get(str(claim_id), ()))
                for claim_id in core["opaque_claim_ids"]
            }
            rows.append({**core, "row_hash": _hash_json(core)})
        return tuple(rows)

    def _validate_forward_inputs(
        self,
        cfg: V3ProjectConfig,
        *,
        public_input: V3PublicInputView,
        evidence_table: Sequence[Mapping[str, Any]],
        pit_market_snapshot: Mapping[str, Any],
    ) -> tuple[str, ...]:
        self.require_config(cfg)
        if public_input.schema_version != "public_input_view.v3":
            raise V3ForwardError("public input schema_version 漂移")
        target = _as_date(
            public_input.window.target_start,
            label="window.target_start",
        )
        if public_input.window.target_month != target.strftime("%Y-%m"):
            raise V3ForwardError("target_month 与 target_start 不一致")
        allowed: set[str] = set()
        for channel, records in public_input.channels.items():
            for index, record in enumerate(records):
                ann = _as_date(
                    record.ann_date,
                    label=f"channels.{channel}[{index}].ann_date",
                )
                if ann >= target:
                    raise V3ForwardError(
                        f"PIT 越界: {channel}/{record.document_id_hash} "
                        f"ann_date={record.ann_date} >= {target}"
                    )
                allowed.add(
                    _require_sha256(
                        record.document_id_hash,
                        label=f"channels.{channel}[{index}].document_id_hash",
                    )
                )
                _require_sha256(
                    record.content_hash,
                    label=f"channels.{channel}[{index}].content_hash",
                )
        for index, row in enumerate(evidence_table):
            if "ann_date" in row:
                ann = _as_date(
                    str(row["ann_date"]),
                    label=f"evidence_table[{index}].ann_date",
                )
                if ann >= target:
                    raise V3ForwardError(
                        f"evidence_table[{index}] PIT 越界: {ann} >= {target}"
                    )
            for key in ("document_id_hash", "document_hash"):
                if row.get(key):
                    allowed.add(
                        _require_sha256(
                            str(row[key]),
                            label=f"evidence_table[{index}].{key}",
                        )
                    )
            for raw_hash in row.get("document_hashes", ()):
                allowed.add(
                    _require_sha256(
                        str(raw_hash),
                        label=f"evidence_table[{index}].document_hashes",
                    )
                )
        if not allowed:
            raise V3ForwardError("Forward 没有任何允许引用的 PIT 文档")
        self._reject_hidden_teacher(cfg, public_input.to_dict(), "public_input")
        self._reject_hidden_teacher(cfg, evidence_table, "evidence_table")
        self._reject_hidden_teacher(cfg, pit_market_snapshot, "pit_market_snapshot")
        self._validate_recursive_pit_dates(
            cfg,
            pit_market_snapshot,
            target=target,
            label="pit_market_snapshot",
        )
        _require_sha256(public_input.dataset_hash, label="dataset_hash")
        _require_sha256(public_input.payload_hash, label="public_input.payload_hash")
        return tuple(sorted(allowed))

    def _validate_recursive_pit_dates(
        self,
        cfg: V3ProjectConfig,
        value: Any,
        *,
        target: date,
        label: str,
    ) -> None:
        self.require_config(cfg)
        date_keys = {
            "ann_date",
            "publish_date",
            "publish_time",
            "news_ts",
            "news_original_ts",
            "resolved_as_of",
            "as_of",
        }
        if isinstance(value, Mapping):
            for key, child in value.items():
                child_label = f"{label}.{key}"
                if str(key) in date_keys and isinstance(child, str) and child.strip():
                    observed = _as_date(child, label=child_label)
                    if observed >= target:
                        raise V3ForwardError(
                            f"{child_label} PIT 越界: {observed} >= {target}"
                        )
                self._validate_recursive_pit_dates(
                    cfg,
                    child,
                    target=target,
                    label=child_label,
                )
        elif isinstance(value, (list, tuple)):
            for index, child in enumerate(value):
                self._validate_recursive_pit_dates(
                    cfg,
                    child,
                    target=target,
                    label=f"{label}[{index}]",
                )

    def _reject_hidden_teacher(
        self,
        cfg: V3ProjectConfig,
        value: Any,
        label: str,
    ) -> None:
        self.require_config(cfg)
        forbidden_keys = {
            "teacher",
            "teacher_pack",
            "teacher_report",
            "teacher_atoms",
            "target_reports",
            "target_title",
            "target_body",
            "target_reference",
            "target_embedding",
            "target_feature_pack",
        }

        def visit(item: Any, path: str) -> None:
            if isinstance(item, Mapping):
                overlap = forbidden_keys.intersection(map(str, item))
                if overlap:
                    raise V3ForwardError(
                        f"Forward {path} 含 HiddenTeacher 键: {sorted(overlap)}"
                    )
                for key, child in item.items():
                    visit(child, f"{path}.{key}")
            elif isinstance(item, (list, tuple)):
                for index, child in enumerate(item):
                    visit(child, f"{path}[{index}]")

        visit(value, label)

    def _assert_beta_input_isolation(
        self,
        cfg: V3ProjectConfig,
        request: Mapping[str, Any],
    ) -> None:
        self.require_config(cfg)
        reports = request["anonymous_report_packages"]
        rendered = _canonical_json(reports).lower()
        forbidden = [
            *self._schemas.alpha_node_ids(cfg),
            "source_alpha_node_id",
            "source_prompt_hash",
            "source_response_hash",
            '"node_id"',
        ]
        leaked = sorted(term for term in forbidden if term.lower() in rendered)
        if leaked:
            raise V3ForwardError(f"Beta request 泄露下游来源身份: {leaked}")

    def _reject_public_terms(
        self,
        cfg: V3ProjectConfig,
        value: Any,
        terms: Sequence[str],
        *,
        label: str,
    ) -> None:
        self.require_config(cfg)
        rendered = _canonical_json(value).lower()
        leaked = sorted(
            str(term) for term in terms if str(term).lower() in rendered
        )
        if leaked:
            raise V3ForwardError(f"{label} 泄露内部训练术语: {leaked}")

    def _no_market_snapshot(
        self,
        cfg: V3ProjectConfig,
        pit_upper_bound: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "schema_version": "no_market_snapshot_for_no_shell_node.v3",
            "pit_upper_bound_exclusive": str(pit_upper_bound),
            "records": [],
        }

    def _invocation_summary(
        self,
        cfg: V3ProjectConfig,
        invocation: V3CodexInvocation,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "call_id": invocation.call_id,
            "node_id": invocation.node_id,
            "model_role": invocation.model_role,
            "model": invocation.model,
            "reasoning_effort": invocation.reasoning_effort,
            "cli_version": invocation.cli_version,
            "config_hash": invocation.config_hash,
            "request_hash": invocation.request_hash,
            "system_prompt_hash": invocation.system_prompt_hash,
            "output_schema_hash": invocation.output_schema_hash,
            "native_output_schema_hash": invocation.native_output_schema_hash,
            "response_hash": invocation.response_hash,
            "command_contract_hash": invocation.command_contract_hash,
            "sandbox_profile_contract_hash": (
                invocation.sandbox_profile_contract_hash
            ),
            "sandbox_input_manifest_hash": invocation.sandbox_input_manifest_hash,
            "event_ledger_hash": invocation.event_ledger_hash,
            "usage": dict(invocation.usage),
            "command_count": len(invocation.command_events),
            "mcp_events": [dict(item) for item in invocation.mcp_events],
            "sandbox_audit_hash": str(
                invocation.sandbox_audit.get("payload_hash") or ""
            ),
            "audit_artifact_hashes": dict(invocation.audit_artifact_hashes),
            "attempt_count": invocation.attempt_count,
            "wall_time_ms": invocation.wall_time_ms,
            "cache_hit": invocation.cache_hit,
            "executor": invocation.executor,
        }

    def _checkpoint_invocation_summary(
        self,
        cfg: V3ProjectConfig,
        invocation: V3CodexInvocation,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        summary = self._invocation_summary(cfg, invocation)
        summary.pop("cache_hit", None)
        summary.pop("wall_time_ms", None)
        return summary

"""8 Workflow → 4 Beta → 4 Alpha 的隔离双 Pass barrier。"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from typing import Any, TypeVar

from .bundles import V4BundleInitializer, bundle_map
from .config import V4ConfigBound, V4ProjectConfig
from .contracts import (
    V4AlphaReport,
    V4BetaView,
    V4Claim,
    V4ContractError,
    V4FeatureTensor,
    V4Invocation,
    V4NodeCoverage,
    V4PassResult,
    V4SkillBundle,
    V4TargetTensor,
    V4WorkflowView,
)
from .runtime import V4ModelRuntime
from .tensor import V4TensorTool


class V4ForwardError(V4ContractError):
    """Forward schema、可见性或 barrier 失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _as_tuple_strings(value: Any, *, label: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise V4ForwardError(f"{label} 必须为 list")
    return tuple(str(item) for item in value)


def _claims(value: Any, *, label: str) -> tuple[V4Claim, ...]:
    if not isinstance(value, list):
        raise V4ForwardError(f"{label}.claims 必须为 list")
    claims: list[V4Claim] = []
    for item in value:
        if not isinstance(item, Mapping):
            raise V4ForwardError(f"{label}.claims item 必须为 mapping")
        provenance = str(item.get("evidence_provenance") or "")
        if provenance not in {"MODEL_TOPIC", "UNKNOWN_AUX", "MIXED"}:
            raise V4ForwardError(f"{label} evidence_provenance 非法")
        confidence = float(item.get("confidence"))
        if not 0.0 <= confidence <= 1.0:
            raise V4ForwardError(f"{label} confidence 越界")
        claims.append(
            V4Claim(
                claim=str(item.get("claim") or "").strip(),
                evidence_hashes=_as_tuple_strings(
                    item.get("evidence_hashes"),
                    label=f"{label}.evidence_hashes",
                ),
                evidence_provenance=provenance,
                confidence=confidence,
            )
        )
    if any(not claim.claim for claim in claims):
        raise V4ForwardError(f"{label} claim 为空")
    return tuple(claims)


T = TypeVar("T")


class V4SkillBundleWorkflow(V4ConfigBound):
    """用同一窗口起点 Bundle 执行 Student 或 Target 16 个逻辑 session。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        runtime: V4ModelRuntime,
    ) -> None:
        super().__init__(cfg)
        self._runtime = runtime
        self._initializer = V4BundleInitializer(cfg)

    def run_student(
        self,
        cfg: V4ProjectConfig,
        tensor: V4FeatureTensor,
        bundles: Sequence[V4SkillBundle],
        *,
        tensor_tool: V4TensorTool,
    ) -> V4PassResult:
        self.require_config(cfg)
        if tensor.topic_axis != self._axis(cfg):
            raise V4ForwardError("Student Tensor Topic axis 漂移")
        self._runtime.register_tensor_tool(cfg, tensor_tool)
        catalog = tensor_tool.catalog(cfg)
        topic_inputs = [
            {
                "topic_code": topic_code,
                "report_count": sum(1 for cell in tensor.cells if cell.topic_code == topic_code),
                "evidence_hashes": list(self._feature_evidence(tensor, topic_code)),
            }
            for topic_code in tensor.topic_axis
        ]
        if any(
            key in _canonical_json(catalog).casefold() for key in ("target_tensor", "target_document", "target_mask")
        ):
            raise V4ForwardError("Student catalog 泄漏 target")
        return self._run_pass(
            cfg,
            bundles,
            pass_kind="student",
            window_id=tensor.window.window_id,
            topic_inputs=topic_inputs,
            tensor_catalog=catalog,
            target_payload_by_topic=None,
        )

    def run_target(
        self,
        cfg: V4ProjectConfig,
        tensor: V4TargetTensor,
        bundles: Sequence[V4SkillBundle],
    ) -> V4PassResult:
        self.require_config(cfg)
        if tensor.topic_axis != self._axis(cfg):
            raise V4ForwardError("Target Tensor Topic axis 漂移")
        by_topic = {cell.topic_code: cell for cell in tensor.cells}
        evaluated = tuple(
            topic_code
            for topic_code, visible in zip(
                tensor.topic_axis,
                tensor.mask,
                strict=True,
            )
            if visible
        )
        topic_inputs = [
            {
                "topic_code": topic_code,
                "report_count": 1,
                "evidence_hashes": [
                    by_topic[topic_code].body_hash,
                    by_topic[topic_code].summary_hash,
                ],
            }
            for topic_code in evaluated
        ]
        target_payload = {
            topic_code: {
                "document_id": by_topic[topic_code].document_id,
                "ann_date": by_topic[topic_code].ann_date,
                "body": by_topic[topic_code].body,
                "summary": by_topic[topic_code].summary,
                "body_hash": by_topic[topic_code].body_hash,
                "summary_hash": by_topic[topic_code].summary_hash,
            }
            for topic_code in evaluated
        }
        return self._run_pass(
            cfg,
            bundles,
            pass_kind="target",
            window_id=tensor.window.window_id,
            topic_inputs=topic_inputs,
            tensor_catalog=None,
            target_payload_by_topic=target_payload,
        )

    def _run_pass(
        self,
        cfg: V4ProjectConfig,
        bundles: Sequence[V4SkillBundle],
        *,
        pass_kind: str,
        window_id: str,
        topic_inputs: Sequence[dict[str, Any]],
        tensor_catalog: Mapping[str, Any] | None,
        target_payload_by_topic: Mapping[str, Mapping[str, Any]] | None,
    ) -> V4PassResult:
        self.require_config(cfg)
        self._initializer.validate(cfg, bundles)
        by_id = bundle_map(cfg, bundles)
        workflow_ids = tuple(map(str, cfg.get(cfg, "workflow.workflow_nodes")))
        beta_count = int(cfg.get(cfg, "workflow.topology.beta_heads"))
        alpha_count = int(cfg.get(cfg, "workflow.topology.alpha_heads"))
        beta_ids = tuple(f"beta_{index:02d}" for index in range(1, beta_count + 1))
        alpha_ids = tuple(f"alpha_{index:02d}" for index in range(1, alpha_count + 1))
        model_suffix = "target_pass" if pass_kind == "target" else None

        workflow_results = self._parallel_barrier(
            cfg,
            workflow_ids,
            lambda node_id: self._run_workflow_node(
                cfg,
                by_id[node_id],
                pass_kind=pass_kind,
                window_id=window_id,
                topic_inputs=topic_inputs,
                tensor_catalog=tensor_catalog,
                target_payload_by_topic=target_payload_by_topic,
                model_role=model_suffix or "workflow",
            ),
            workers=len(workflow_ids),
            label=f"{pass_kind}.workflow",
        )
        workflow = tuple(view for node_id in workflow_ids for view in workflow_results[node_id][0])
        workflow_invocations = tuple(workflow_results[node_id][1] for node_id in workflow_ids)
        workflow_barrier = _hash_json([invocation.response_hash for invocation in workflow_invocations])

        beta_results = self._parallel_barrier(
            cfg,
            beta_ids,
            lambda node_id: self._run_beta_node(
                cfg,
                by_id[node_id],
                pass_kind=pass_kind,
                window_id=window_id,
                topic_inputs=topic_inputs,
                workflow=workflow,
                model_role=model_suffix or "beta",
            ),
            workers=len(beta_ids),
            label=f"{pass_kind}.beta",
        )
        beta = tuple(view for node_id in beta_ids for view in beta_results[node_id][0])
        beta_invocations = tuple(beta_results[node_id][1] for node_id in beta_ids)
        beta_barrier = _hash_json([workflow_barrier, *[item.response_hash for item in beta_invocations]])

        alpha_results = self._parallel_barrier(
            cfg,
            alpha_ids,
            lambda node_id: self._run_alpha_session(
                cfg,
                by_id[node_id],
                pass_kind=pass_kind,
                window_id=window_id,
                topic_inputs=topic_inputs,
                workflow=workflow,
                beta=beta,
                model_role=model_suffix or "alpha",
            ),
            workers=len(alpha_ids),
            label=f"{pass_kind}.alpha",
        )
        alpha = tuple(view for node_id in alpha_ids for view in alpha_results[node_id][0])
        alpha_invocations = tuple(invocation for node_id in alpha_ids for invocation in alpha_results[node_id][1])
        alpha_barrier = _hash_json([beta_barrier, *[item.response_hash for item in alpha_invocations]])
        invocations = (*workflow_invocations, *beta_invocations, *alpha_invocations)
        result = V4PassResult(
            pass_kind=pass_kind,
            workflow=workflow,
            beta=beta,
            alpha=alpha,
            bundle_hashes=tuple((bundle.node_id, bundle.bundle_hash) for bundle in bundles),
            barrier_hashes=(
                ("workflow", workflow_barrier),
                ("beta", beta_barrier),
                ("alpha", alpha_barrier),
            ),
            logical_sessions=len(workflow_ids) + len(beta_ids) + len(alpha_ids),
            physical_turns=sum(item.physical_turns for item in invocations),
            tool_calls=sum(item.tool_calls for item in invocations),
            topic_shards=sum(item.topic_shards for item in invocations),
            retry_attempts=sum(item.retry_attempts for item in invocations),
            input_tokens=sum(item.input_tokens for item in invocations),
            output_tokens=sum(item.output_tokens for item in invocations),
            coverage_by_node=self._coverage_by_node(invocations),
        )
        self._validate_result(
            cfg,
            result,
            expected_topics=tuple(item["topic_code"] for item in topic_inputs),
        )
        return result

    def _run_workflow_node(
        self,
        cfg: V4ProjectConfig,
        bundle: V4SkillBundle,
        *,
        pass_kind: str,
        window_id: str,
        topic_inputs: Sequence[dict[str, Any]],
        tensor_catalog: Mapping[str, Any] | None,
        target_payload_by_topic: Mapping[str, Mapping[str, Any]] | None,
        model_role: str,
    ) -> tuple[tuple[V4WorkflowView, ...], V4Invocation]:
        self.require_config(cfg)
        request: dict[str, Any] = {
            "schema_version": "workflow_activation_request.v4",
            "pass_kind": pass_kind,
            "window_id": window_id,
            "node_id": bundle.node_id,
            "bundle_hash": bundle.bundle_hash,
            "method_block": bundle.method_block,
            "topic_inputs": list(topic_inputs),
        }
        if pass_kind == "student":
            request["feature_tensor_handle"] = dict(tensor_catalog or {})
        else:
            request["target_payload_by_topic"] = {
                key: dict(value) for key, value in (target_payload_by_topic or {}).items()
            }

        def _parse(invocation: V4Invocation) -> tuple[V4WorkflowView, ...]:
            items = invocation.payload.get("items")
            if not isinstance(items, list):
                raise V4ForwardError("Workflow output.items 必须为 list")
            views = tuple(
                V4WorkflowView(
                    node_id=bundle.node_id,
                    topic_code=str(item.get("topic_code") or ""),
                    analysis=str(item.get("analysis") or "").strip(),
                    claims=_claims(item.get("claims"), label=bundle.node_id),
                    response_hash=invocation.response_hash,
                )
                for item in items
                if isinstance(item, Mapping)
            )
            self._require_exact_topics(topic_inputs, views, label=bundle.node_id)
            return views

        return self._invoke_with_closure(
            cfg,
            request,
            call_id=f"{window_id}:{pass_kind}:workflow:{bundle.node_id}",
            node_id=bundle.node_id,
            model_role=model_role,
            bundle=bundle,
            validate=_parse,
        )

    def _run_beta_node(
        self,
        cfg: V4ProjectConfig,
        bundle: V4SkillBundle,
        *,
        pass_kind: str,
        window_id: str,
        topic_inputs: Sequence[dict[str, Any]],
        workflow: Sequence[V4WorkflowView],
        model_role: str,
    ) -> tuple[tuple[V4BetaView, ...], V4Invocation]:
        self.require_config(cfg)
        by_topic = self._workflow_by_topic(workflow)
        request = {
            "schema_version": "beta_activation_request.v4",
            "pass_kind": pass_kind,
            "window_id": window_id,
            "node_id": bundle.node_id,
            "bundle_hash": bundle.bundle_hash,
            "method_block": bundle.method_block,
            "topic_inputs": [
                {
                    "topic_code": item["topic_code"],
                    "workflow_views": [
                        {
                            "node_id": view.node_id,
                            "analysis": view.analysis,
                            "claims": [claim.claim for claim in view.claims],
                        }
                        for view in by_topic[item["topic_code"]]
                    ],
                    "workflow_response_hashes": [view.response_hash for view in by_topic[item["topic_code"]]],
                    "evidence_hashes": sorted(
                        {
                            evidence_hash
                            for view in by_topic[item["topic_code"]]
                            for claim in view.claims
                            for evidence_hash in claim.evidence_hashes
                        }
                    ),
                }
                for item in topic_inputs
            ],
        }

        def _parse(invocation: V4Invocation) -> tuple[V4BetaView, ...]:
            items = invocation.payload.get("items")
            if not isinstance(items, list):
                raise V4ForwardError("Beta output.items 必须为 list")
            views: list[V4BetaView] = []
            for item in items:
                if not isinstance(item, Mapping):
                    raise V4ForwardError("Beta item 必须为 mapping")
                conflict = str(item.get("conflict") or "").strip()
                if not conflict or len(conflict) > 200:
                    raise V4ForwardError(f"{bundle.node_id} conflict 长度非法")
                forces = _as_tuple_strings(
                    item.get("opposing_forces"),
                    label=f"{bundle.node_id}.opposing_forces",
                )
                if len(forces) != 2:
                    raise V4ForwardError("Beta opposing_forces 必须恰好两项")
                views.append(
                    V4BetaView(
                        node_id=bundle.node_id,
                        topic_code=str(item.get("topic_code") or ""),
                        conflict=conflict,
                        opposing_forces=(forces[0], forces[1]),
                        invalidation=str(item.get("invalidation") or "").strip(),
                        workflow_refs=_as_tuple_strings(
                            item.get("workflow_refs"),
                            label=f"{bundle.node_id}.workflow_refs",
                        ),
                        evidence_hashes=_as_tuple_strings(
                            item.get("evidence_hashes"),
                            label=f"{bundle.node_id}.evidence_hashes",
                        ),
                        response_hash=invocation.response_hash,
                    )
                )
            result = tuple(views)
            self._require_exact_topics(topic_inputs, result, label=bundle.node_id)
            return result

        return self._invoke_with_closure(
            cfg,
            request,
            call_id=f"{window_id}:{pass_kind}:beta:{bundle.node_id}",
            node_id=bundle.node_id,
            model_role=model_role,
            bundle=bundle,
            validate=_parse,
        )

    def _run_alpha_session(
        self,
        cfg: V4ProjectConfig,
        bundle: V4SkillBundle,
        *,
        pass_kind: str,
        window_id: str,
        topic_inputs: Sequence[dict[str, Any]],
        workflow: Sequence[V4WorkflowView],
        beta: Sequence[V4BetaView],
        model_role: str,
    ) -> tuple[tuple[V4AlphaReport, ...], tuple[V4Invocation, ...]]:
        self.require_config(cfg)
        if not bundle.beta_binding:
            raise V4ForwardError(f"Alpha 缺 Beta binding: {bundle.node_id}")
        workflow_by_topic = self._workflow_by_topic(workflow)
        beta_map = {(item.node_id, item.topic_code): item for item in beta}
        reports: list[V4AlphaReport] = []
        invocations: list[V4Invocation] = []
        for item in topic_inputs:
            topic_code = str(item["topic_code"])
            paired = beta_map.get((bundle.beta_binding, topic_code))
            if paired is None:
                raise V4ForwardError(f"Alpha 配对 Beta 缺失: {bundle.node_id}/{topic_code}")
            evidence_hashes = sorted(
                {
                    *paired.evidence_hashes,
                    *(
                        evidence_hash
                        for view in workflow_by_topic[topic_code]
                        for claim in view.claims
                        for evidence_hash in claim.evidence_hashes
                    ),
                }
            )
            request = {
                "schema_version": "alpha_activation_request.v4",
                "pass_kind": pass_kind,
                "window_id": window_id,
                "node_id": bundle.node_id,
                "bundle_hash": bundle.bundle_hash,
                "method_block": bundle.method_block,
                "topic_code": topic_code,
                "workflow_views": [
                    {
                        "node_id": view.node_id,
                        "analysis": view.analysis,
                        "claims": [claim.claim for claim in view.claims],
                    }
                    for view in workflow_by_topic[topic_code]
                ],
                "paired_beta": {
                    "node_id": paired.node_id,
                    "conflict": paired.conflict,
                    "opposing_forces": list(paired.opposing_forces),
                    "invalidation": paired.invalidation,
                    "response_hash": paired.response_hash,
                },
                "evidence_hashes": evidence_hashes,
            }

            def _parse(invocation: V4Invocation) -> V4AlphaReport:
                payload = invocation.payload
                if str(payload.get("topic_code") or "") != topic_code:
                    raise V4ForwardError("Alpha topic_code 漂移")
                report = str(payload.get("report") or "").strip()
                title = str(payload.get("title") or "").strip()
                if not title or not report:
                    raise V4ForwardError("Alpha 报告标题/正文为空")
                forbidden = ("prompt", "loss", "alpha", "beta", "节点", "训练内部")
                public_text = f"{title}\n{report}".casefold()
                if any(term in public_text for term in forbidden):
                    raise V4ForwardError("Alpha 公开报告泄漏内部术语")
                return V4AlphaReport(
                    node_id=bundle.node_id,
                    beta_node_id=bundle.beta_binding,
                    topic_code=topic_code,
                    title=title,
                    report=report,
                    claims=_claims(payload.get("claims"), label=bundle.node_id),
                    response_hash=invocation.response_hash,
                )

            report, invocation = self._invoke_with_closure(
                cfg,
                request,
                call_id=(f"{window_id}:{pass_kind}:alpha:{bundle.node_id}:{topic_code}"),
                node_id=bundle.node_id,
                model_role=model_role,
                bundle=bundle,
                validate=_parse,
            )
            reports.append(report)
            invocations.append(invocation)
        return tuple(reports), tuple(invocations)

    def _parallel_barrier(
        self,
        cfg: V4ProjectConfig,
        node_ids: Sequence[str],
        operation: Callable[[str], T],
        *,
        workers: int,
        label: str,
    ) -> dict[str, T]:
        self.require_config(cfg)
        if workers != len(node_ids):
            raise V4ForwardError(f"{label} 并发宽度必须等于节点数")
        completed: dict[str, T] = {}
        errors: list[str] = []
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix=label) as pool:
            futures: dict[Future[T], str] = {pool.submit(operation, node_id): node_id for node_id in node_ids}
            for future in as_completed(futures):
                node_id = futures[future]
                try:
                    completed[node_id] = future.result()
                except Exception as exc:  # noqa: BLE001 - barrier 汇总全部节点失败
                    errors.append(f"{node_id}: {type(exc).__name__}: {exc}")
        if errors or set(completed) != set(node_ids):
            raise V4ForwardError(f"{label} barrier 未闭合: " + "; ".join(sorted(errors)))
        return completed

    def _validate_result(
        self,
        cfg: V4ProjectConfig,
        result: V4PassResult,
        *,
        expected_topics: tuple[str, ...],
    ) -> None:
        self.require_config(cfg)
        workflow_count = int(cfg.get(cfg, "workflow.topology.workflow_nodes"))
        beta_count = int(cfg.get(cfg, "workflow.topology.beta_heads"))
        alpha_count = int(cfg.get(cfg, "workflow.topology.alpha_heads"))
        if len(result.workflow) != workflow_count * len(expected_topics):
            raise V4ForwardError("Workflow 输出 shape 漂移")
        if len(result.beta) != beta_count * len(expected_topics):
            raise V4ForwardError("Beta 输出 shape 漂移")
        if len(result.alpha) != alpha_count * len(expected_topics):
            raise V4ForwardError("Alpha 输出 shape 漂移")
        if result.logical_sessions != workflow_count + beta_count + alpha_count:
            raise V4ForwardError("logical session 计数漂移")
        expected_nodes = {
            *map(str, cfg.get(cfg, "workflow.workflow_nodes")),
            *(f"beta_{index:02d}" for index in range(1, beta_count + 1)),
            *(f"alpha_{index:02d}" for index in range(1, alpha_count + 1)),
        }
        if {item.node_id for item in result.coverage_by_node} != expected_nodes:
            raise V4ForwardError("逐节点 coverage 未闭合")

    def _coverage_by_node(
        self,
        invocations: Sequence[V4Invocation],
    ) -> tuple[V4NodeCoverage, ...]:
        grouped: dict[str, list[V4Invocation]] = {}
        for invocation in invocations:
            grouped.setdefault(invocation.node_id, []).append(invocation)
        output: list[V4NodeCoverage] = []
        for node_id, values in sorted(grouped.items()):
            tool_counts: Counter[str] = Counter()
            topic_codes: set[str] = set()
            returned_document_ids: set[str] = set()
            content_document_ids: set[str] = set()
            cell_keys: set[str] = set()
            for invocation in values:
                coverage = invocation.coverage
                tool_counts.update(dict(coverage.tool_counts))
                topic_codes.update(coverage.topic_codes)
                returned_document_ids.update(coverage.returned_document_ids)
                content_document_ids.update(coverage.content_document_ids)
                cell_keys.update(coverage.cell_keys)
            core = {
                "node_id": node_id,
                "activation_count": len(values),
                "event_count": sum(item.coverage.event_count for item in values),
                "tool_counts": [list(item) for item in sorted(tool_counts.items())],
                "topic_codes": sorted(topic_codes),
                "returned_document_ids": sorted(returned_document_ids),
                "content_document_ids": sorted(content_document_ids),
                "cell_keys": sorted(cell_keys),
            }
            output.append(
                V4NodeCoverage(
                    node_id=node_id,
                    activation_count=int(core["activation_count"]),
                    event_count=int(core["event_count"]),
                    tool_counts=tuple((str(key), int(value)) for key, value in core["tool_counts"]),
                    topic_codes=tuple(map(str, core["topic_codes"])),
                    returned_document_ids=tuple(map(str, core["returned_document_ids"])),
                    content_document_ids=tuple(map(str, core["content_document_ids"])),
                    cell_keys=tuple(map(str, core["cell_keys"])),
                    coverage_hash=_hash_json(core),
                )
            )
        return tuple(output)

    def _invoke_with_closure(
        self,
        cfg: V4ProjectConfig,
        request: Mapping[str, Any],
        *,
        call_id: str,
        node_id: str,
        model_role: str,
        bundle: V4SkillBundle,
        validate: Callable[[V4Invocation], T],
    ) -> tuple[T, V4Invocation]:
        """逐 Topic 闭合修复入口（SPEC v4.4.5 §0 决策 5⑧）。

        运行时具备 ``invoke_with_closure``（V4ClosureRuntime）时，闭合校验前移至
        成功 ledger 持久化之前，并按 ``models.node_runtime.max_attempts`` 轮次
        带 ``contract_repair`` 反馈修复；否则（确定性 fixture 等）单次调用即校验。
        """

        self.require_config(cfg)
        invoke_with_closure = getattr(self._runtime, "invoke_with_closure", None)
        if invoke_with_closure is None:
            invocation = self._runtime.invoke(
                cfg,
                request,
                call_id=call_id,
                node_id=node_id,
                model_role=model_role,
                bundle=bundle,
            )
            return validate(invocation), invocation
        max_rounds = int(cfg.get(cfg, "models.node_runtime.max_attempts"))
        return invoke_with_closure(
            cfg,
            request,
            call_id=call_id,
            node_id=node_id,
            model_role=model_role,
            bundle=bundle,
            validate=validate,
            contract_error=V4ForwardError,
            max_rounds=max_rounds,
        )

    def _require_exact_topics(
        self,
        topic_inputs: Sequence[dict[str, Any]],
        values: Sequence[Any],
        *,
        label: str,
    ) -> None:
        expected = tuple(str(item["topic_code"]) for item in topic_inputs)
        actual = tuple(value.topic_code for value in values)
        if actual != expected:
            raise V4ForwardError(f"{label} Topic 闭合失败: expected={expected}, actual={actual}")

    def _feature_evidence(
        self,
        tensor: V4FeatureTensor,
        topic_code: str,
    ) -> tuple[str, ...]:
        return tuple(
            evidence_hash
            for cell in tensor.cells
            if cell.topic_code == topic_code
            for evidence_hash in (cell.body_hash, cell.summary_hash)
        )

    def _workflow_by_topic(
        self,
        values: Sequence[V4WorkflowView],
    ) -> Mapping[str, tuple[V4WorkflowView, ...]]:
        topic_codes = tuple(dict.fromkeys(item.topic_code for item in values))
        return {
            topic_code: tuple(item for item in values if item.topic_code == topic_code) for topic_code in topic_codes
        }

    def _axis(self, cfg: V4ProjectConfig) -> tuple[str, ...]:
        self.require_config(cfg)
        return tuple(str(item["topic_code"]) for item in cfg.get(cfg, "data.topic_registry.axis"))


__all__ = ["V4ForwardError", "V4SkillBundleWorkflow"]

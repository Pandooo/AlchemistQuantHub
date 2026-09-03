"""六个冻结 Evaluator、UNKNOWN 防火墙与三项等权 Rich Loss。"""

from __future__ import annotations

import hashlib
import itertools
import json
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from typing import Any, TypeVar

from .config import V4ConfigBound, V4ProjectConfig
from .contracts import (
    V4AlphaLossPoint,
    V4AlphaReport,
    V4BetaOverlapPoint,
    V4BetaPairLossDetail,
    V4ContractError,
    V4HeadLossDetail,
    V4Invocation,
    V4LossResult,
    V4PassResult,
    V4ReactionLossPoint,
    V4RichLossAtom,
    V4TargetTensor,
    V4TopicLossDetail,
)
from .runtime import V4ModelRuntime

T = TypeVar("T")

EVALUATOR_REPAIR_INSTRUCTION = (
    "上一轮 evaluator 输出未通过输出合同。只修复合同，不改变评分立场与证据："
    "distance/overlap 必须是 [0,1] 数值；evidence_hashes 必须是授权集合的子集；"
    "gap/desired_delta 非空；gap/delta/preserve 文本不得逐字复制目标文档"
    " body/summary 原文（引用窗口内授权文档的 document_id/ann_date 作为定位锚点是允许的）。"
)


class V4LossError(V4ContractError):
    """Evaluator、mask、UNKNOWN 防火墙或数值聚合失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _score(value: Any, *, label: str) -> float:
    result = float(value)
    if not 0.0 <= result <= 1.0:
        raise V4LossError(f"{label} 必须位于 [0,1]")
    return result


def _checked_score(value: Any, *, label: str) -> float:
    try:
        return _score(value, label=label)
    except (TypeError, ValueError) as exc:
        raise V4LossError(f"{label} 非数值") from exc


def _strings(value: Any, *, label: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise V4LossError(f"{label} 必须为 list")
    return tuple(str(item) for item in value)


class V4LossEngine(V4ConfigBound):
    """LLM 只判断离散语义距离，runner 确定性完成平方、均值与求和。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        runtime: V4ModelRuntime,
    ) -> None:
        super().__init__(cfg)
        self._runtime = runtime

    def evaluate(
        self,
        cfg: V4ProjectConfig,
        student: V4PassResult,
        target: V4PassResult,
        target_tensor: V4TargetTensor,
        *,
        unknown_content_hashes: Sequence[str] = (),
    ) -> V4LossResult:
        self.require_config(cfg)
        if student.pass_kind != "student" or target.pass_kind != "target":
            raise V4LossError("Student/Target pass_kind 错位")
        if student.bundle_hashes != target.bundle_hashes:
            raise V4LossError("Target Pass 未使用 window-start 同一 Bundle")
        evaluated_topics = tuple(cell.topic_code for cell in target_tensor.cells)
        if not evaluated_topics:
            raise V4LossError("无目标窗口不得调用 loss")
        unknown_hashes = set(map(str, unknown_content_hashes))

        student_alpha = {(item.node_id, item.topic_code): item for item in student.alpha}
        target_alpha = {(item.node_id, item.topic_code): item for item in target.alpha}
        target_cells = {item.topic_code: item for item in target_tensor.cells}
        alpha_ids = tuple(sorted({item.node_id for item in student.alpha}))
        if len(alpha_ids) != int(cfg.get(cfg, "workflow.topology.alpha_heads")):
            raise V4LossError("Alpha head 数漂移")

        alpha_session_context = {
            "student_barrier_hashes": [list(item) for item in student.barrier_hashes],
            "target_barrier_hashes": [list(item) for item in target.barrier_hashes],
            "target_tensor_hash": target_tensor.tensor_hash,
        }
        alpha_results = self._alpha_barrier(
            cfg,
            alpha_ids=alpha_ids,
            evaluated_topics=evaluated_topics,
            student_alpha=student_alpha,
            target_alpha=target_alpha,
            target_cells=target_cells,
            unknown_hashes=unknown_hashes,
            alpha_session_context=alpha_session_context,
            window_id=target_tensor.window.window_id,
        )
        alpha_loss_points: list[V4AlphaLossPoint] = []
        atoms: list[V4RichLossAtom] = []
        evaluator_hashes: list[str] = []
        excluded_unknown = 0
        student_evidence_by_topic: dict[str, list[str]] = {topic_code: [] for topic_code in evaluated_topics}
        for head_id in alpha_ids:
            points, head_atoms, hashes, excluded, evidence_by_topic = alpha_results[head_id]
            alpha_loss_points.extend(points)
            atoms.extend(head_atoms)
            evaluator_hashes.extend(hashes)
            excluded_unknown += excluded
            for topic_code in evaluated_topics:
                student_evidence_by_topic[topic_code].extend(evidence_by_topic[topic_code])

        semantic_mse = sum(item.squared_distance for item in alpha_loss_points) / len(alpha_loss_points)
        reaction_result, correlation_result = self._terminal_evaluator_barrier(
            cfg,
            student=student,
            target=target,
            evaluated_topics=evaluated_topics,
            evidence_by_topic=student_evidence_by_topic,
            target_tensor=target_tensor,
        )
        reaction_points, reaction_atoms, reaction_hash = reaction_result
        beta_overlap_points, correlation_atoms, correlation_hash = correlation_result
        atoms.extend(reaction_atoms)
        atoms.extend(correlation_atoms)
        evaluator_hashes.extend((reaction_hash, correlation_hash))
        reaction_distance = sum(item.distance for item in reaction_points) / len(reaction_points)
        correlation = sum(item.overlap for item in beta_overlap_points) / len(beta_overlap_points)
        weights = cfg.get(cfg, "loss.weights")
        if {str(key): float(value) for key, value in weights.items()} != {
            "semantic_mse": 1.0,
            "reaction": 1.0,
            "beta_correlation": 1.0,
        }:
            raise V4LossError("三项 loss 权重必须严格等于 1")
        total = semantic_mse + reaction_distance + correlation
        (
            topic_losses,
            alpha_head_losses,
            beta_head_losses,
            beta_pair_losses,
        ) = self._diagnostics(
            cfg,
            evaluated_topics=evaluated_topics,
            alpha_points=tuple(alpha_loss_points),
            reaction_points=reaction_points,
            beta_points=beta_overlap_points,
        )
        self._validate_atoms(
            cfg,
            atoms,
            unknown_content_hashes=unknown_hashes,
        )
        return V4LossResult(
            semantic_mse=semantic_mse,
            reaction=reaction_distance,
            beta_correlation=correlation,
            total=total,
            atoms=tuple(atoms),
            evaluator_hashes=tuple(evaluator_hashes),
            evaluated_topics=evaluated_topics,
            excluded_unknown_claims=excluded_unknown,
            alpha_loss_points=tuple(alpha_loss_points),
            reaction_loss_points=reaction_points,
            beta_overlap_points=beta_overlap_points,
            topic_losses=topic_losses,
            alpha_head_losses=alpha_head_losses,
            beta_head_losses=beta_head_losses,
            beta_pair_losses=beta_pair_losses,
        )

    def _alpha_barrier(
        self,
        cfg: V4ProjectConfig,
        *,
        alpha_ids: tuple[str, ...],
        evaluated_topics: tuple[str, ...],
        student_alpha: Mapping[tuple[str, str], V4AlphaReport],
        target_alpha: Mapping[tuple[str, str], V4AlphaReport],
        target_cells: Mapping[str, Any],
        unknown_hashes: set[str],
        alpha_session_context: Mapping[str, Any],
        window_id: str,
    ) -> dict[
        str,
        tuple[
            tuple[V4AlphaLossPoint, ...],
            tuple[V4RichLossAtom, ...],
            tuple[str, ...],
            int,
            dict[str, tuple[str, ...]],
        ],
    ]:
        """四个 Alpha Judge 并行；每个 Judge 内按 Topic 顺序复用逻辑 session。"""

        self.require_config(cfg)
        futures: dict[Future[Any], str] = {}
        results: dict[str, Any] = {}
        errors: list[tuple[str, BaseException]] = []
        with ThreadPoolExecutor(
            max_workers=len(alpha_ids),
            thread_name_prefix="loss.alpha_judge",
        ) as pool:
            for head_index, head_id in enumerate(alpha_ids, start=1):
                future = pool.submit(
                    self._evaluate_alpha_head,
                    cfg,
                    evaluator_id=f"alpha_judge_{head_index:02d}",
                    head_id=head_id,
                    evaluated_topics=evaluated_topics,
                    student_alpha=student_alpha,
                    target_alpha=target_alpha,
                    target_cells=target_cells,
                    unknown_hashes=unknown_hashes,
                    alpha_session_context=alpha_session_context,
                    window_id=window_id,
                )
                futures[future] = head_id
            for future in as_completed(futures):
                head_id = futures[future]
                try:
                    results[head_id] = future.result()
                except BaseException as exc:  # barrier 必须汇总后 fail closed
                    errors.append((head_id, exc))
        if errors:
            head_id, exc = sorted(errors, key=lambda item: item[0])[0]
            raise V4LossError(f"Alpha evaluator barrier 失败: {head_id}: {exc}") from exc
        if set(results) != set(alpha_ids):
            raise V4LossError("Alpha evaluator barrier 未闭合")
        return {head_id: results[head_id] for head_id in alpha_ids}

    def _evaluate_alpha_head(
        self,
        cfg: V4ProjectConfig,
        *,
        evaluator_id: str,
        head_id: str,
        evaluated_topics: tuple[str, ...],
        student_alpha: Mapping[tuple[str, str], V4AlphaReport],
        target_alpha: Mapping[tuple[str, str], V4AlphaReport],
        target_cells: Mapping[str, Any],
        unknown_hashes: set[str],
        alpha_session_context: Mapping[str, Any],
        window_id: str,
    ) -> tuple[
        tuple[V4AlphaLossPoint, ...],
        tuple[V4RichLossAtom, ...],
        tuple[str, ...],
        int,
        dict[str, tuple[str, ...]],
    ]:
        self.require_config(cfg)
        points: list[V4AlphaLossPoint] = []
        atoms: list[V4RichLossAtom] = []
        response_hashes: list[str] = []
        excluded_unknown = 0
        evidence_by_topic: dict[str, tuple[str, ...]] = {}
        for topic_code in evaluated_topics:
            student_report = student_alpha.get((head_id, topic_code))
            target_report = target_alpha.get((head_id, topic_code))
            target_cell = target_cells[topic_code]
            if student_report is None or target_report is None:
                raise V4LossError(f"Alpha 对齐缺失: {head_id}/{topic_code}")
            evidence, excluded = self._model_evidence(
                student_report,
                forbidden_hashes=unknown_hashes,
            )
            excluded_unknown += excluded
            evidence_by_topic[topic_code] = evidence
            request = {
                "schema_version": "alpha_evaluator_request.v4",
                "window_id": window_id,
                "evaluator_id": evaluator_id,
                "head_node_id": head_id,
                "topic_code": topic_code,
                "logical_session_context": dict(alpha_session_context),
                "student_report": {
                    "title": student_report.title,
                    "report": student_report.report,
                    "claims": [claim.claim for claim in student_report.claims],
                },
                "target_document": {
                    "document_id": target_cell.document_id,
                    "ann_date": target_cell.ann_date,
                    "body": target_cell.body,
                    "summary": target_cell.summary,
                },
                "target_pass_report": {
                    "title": target_report.title,
                    "report": target_report.report,
                },
                "student_evidence_hashes": list(evidence),
            }
            def _validate(
                invocation: V4Invocation,
                *,
                _evidence: tuple[str, ...] = evidence,
                _topic_code: str = topic_code,
                _target_cell: Any = target_cell,
            ) -> tuple[float, V4RichLossAtom]:
                payload = invocation.payload
                distance = _checked_score(
                    payload.get("distance"), label="alpha distance"
                )
                evidence_hashes = _strings(
                    payload.get("evidence_hashes"),
                    label="alpha evaluator evidence_hashes",
                )
                if not set(evidence_hashes).issubset(set(_evidence)):
                    raise V4LossError("Alpha evaluator 引用了未授权 evidence hash")
                atom = self._atom(
                    cfg,
                    window_id=window_id,
                    topic_code=_topic_code,
                    source_loss="semantic_mse",
                    target_node_ids=(head_id,),
                    payload=payload,
                    evidence_hashes=evidence_hashes,
                    workflow_broadcast=True,
                )
                self._reject_target_copy(atom, _target_cell)
                return distance, atom

            (distance, atom), invocation = self._invoke_with_closure(
                cfg,
                request,
                call_id=f"{window_id}:loss:{evaluator_id}:{topic_code}",
                node_id=evaluator_id,
                validate=_validate,
            )
            points.append(
                V4AlphaLossPoint(
                    topic_code=topic_code,
                    node_id=head_id,
                    distance=distance,
                    squared_distance=distance * distance,
                )
            )
            atoms.append(atom)
            response_hashes.append(invocation.response_hash)
        return (
            tuple(points),
            tuple(atoms),
            tuple(response_hashes),
            excluded_unknown,
            evidence_by_topic,
        )

    def _terminal_evaluator_barrier(
        self,
        cfg: V4ProjectConfig,
        *,
        student: V4PassResult,
        target: V4PassResult,
        evaluated_topics: tuple[str, ...],
        evidence_by_topic: Mapping[str, Sequence[str]],
        target_tensor: V4TargetTensor,
    ) -> tuple[Any, Any]:
        """Alpha Judge barrier 后，并行执行 Reaction 与 Beta-Correlation。"""

        self.require_config(cfg)
        with ThreadPoolExecutor(
            max_workers=2,
            thread_name_prefix="loss.terminal_judge",
        ) as pool:
            futures: dict[str, Future[Any]] = {
                "reaction": pool.submit(
                    self._reaction,
                    cfg,
                    student,
                    target,
                    evaluated_topics=evaluated_topics,
                    evidence_by_topic=evidence_by_topic,
                    target_tensor=target_tensor,
                ),
                "correlation": pool.submit(
                    self._correlation,
                    cfg,
                    student,
                    evaluated_topics=evaluated_topics,
                    evidence_by_topic=evidence_by_topic,
                    target_tensor=target_tensor,
                ),
            }
            results: dict[str, Any] = {}
            errors: list[tuple[str, BaseException]] = []
            reverse = {future: name for name, future in futures.items()}
            for future in as_completed(reverse):
                name = reverse[future]
                try:
                    results[name] = future.result()
                except BaseException as exc:  # barrier 必须汇总后 fail closed
                    errors.append((name, exc))
        if errors:
            name, exc = sorted(errors, key=lambda item: item[0])[0]
            raise V4LossError(f"Terminal evaluator barrier 失败: {name}: {exc}") from exc
        if set(results) != {"reaction", "correlation"}:
            raise V4LossError("Terminal evaluator barrier 未闭合")
        return results["reaction"], results["correlation"]

    def _reaction(
        self,
        cfg: V4ProjectConfig,
        student: V4PassResult,
        target: V4PassResult,
        *,
        evaluated_topics: tuple[str, ...],
        evidence_by_topic: Mapping[str, Sequence[str]],
        target_tensor: V4TargetTensor,
    ) -> tuple[
        tuple[V4ReactionLossPoint, ...],
        tuple[V4RichLossAtom, ...],
        str,
    ]:
        self.require_config(cfg)
        request = {
            "schema_version": "reaction_evaluator_request.v4",
            "window_id": target_tensor.window.window_id,
            "evaluated_topics": list(evaluated_topics),
            "student": self._reaction_view(student, evaluated_topics),
            "target": self._reaction_view(target, evaluated_topics),
            "student_evidence_by_topic": {key: list(dict.fromkeys(value)) for key, value in evidence_by_topic.items()},
        }
        target_nodes = tuple(sorted({item.node_id for item in (*student.beta, *student.alpha)}))
        target_cells = {item.topic_code: item for item in target_tensor.cells}

        def _validate(
            invocation: V4Invocation,
        ) -> dict[str, tuple[float, V4RichLossAtom]]:
            items = invocation.payload.get("items")
            if not isinstance(items, list):
                raise V4LossError("Reaction evaluator items 非 list")
            by_topic = {
                str(item.get("topic_code")): item
                for item in items
                if isinstance(item, Mapping)
            }
            if set(by_topic) != set(evaluated_topics):
                raise V4LossError("Reaction evaluator Topic 未闭合")
            validated: dict[str, tuple[float, V4RichLossAtom]] = {}
            for topic_code in evaluated_topics:
                payload = by_topic[topic_code]
                distance = _checked_score(
                    payload.get("distance"),
                    label="reaction distance",
                )
                evidence = _strings(
                    payload.get("evidence_hashes"),
                    label="reaction evidence_hashes",
                )
                if not set(evidence).issubset(set(evidence_by_topic[topic_code])):
                    raise V4LossError("Reaction evaluator 引用了未授权 evidence hash")
                atom = self._atom(
                    cfg,
                    window_id=target_tensor.window.window_id,
                    topic_code=topic_code,
                    source_loss="reaction",
                    target_node_ids=target_nodes,
                    payload=payload,
                    evidence_hashes=evidence,
                    workflow_broadcast=True,
                )
                self._reject_target_copy(atom, target_cells[topic_code])
                validated[topic_code] = (distance, atom)
            return validated

        validated, invocation = self._invoke_with_closure(
            cfg,
            request,
            call_id=f"{target_tensor.window.window_id}:loss:reaction_judge",
            node_id="reaction_judge",
            validate=_validate,
        )
        points: list[V4ReactionLossPoint] = []
        atoms: list[V4RichLossAtom] = []
        for topic_code in evaluated_topics:
            distance, atom = validated[topic_code]
            points.append(
                V4ReactionLossPoint(topic_code=topic_code, distance=distance)
            )
            atoms.append(atom)
        return tuple(points), tuple(atoms), invocation.response_hash

    def _correlation(
        self,
        cfg: V4ProjectConfig,
        student: V4PassResult,
        *,
        evaluated_topics: tuple[str, ...],
        evidence_by_topic: Mapping[str, Sequence[str]],
        target_tensor: V4TargetTensor,
    ) -> tuple[
        tuple[V4BetaOverlapPoint, ...],
        tuple[V4RichLossAtom, ...],
        str,
    ]:
        self.require_config(cfg)
        beta_ids = tuple(sorted({item.node_id for item in student.beta}))
        pairs = tuple(itertools.combinations(beta_ids, 2))
        if len(pairs) != 6:
            raise V4LossError("四个 Beta 应形成 6 对")
        request = {
            "schema_version": "beta_correlation_evaluator_request.v4",
            "window_id": target_tensor.window.window_id,
            "evaluated_topics": list(evaluated_topics),
            "beta_pairs": [list(pair) for pair in pairs],
            "beta_views": [
                {
                    "node_id": item.node_id,
                    "topic_code": item.topic_code,
                    "conflict": item.conflict,
                    "invalidation": item.invalidation,
                }
                for item in student.beta
                if item.topic_code in evaluated_topics
            ],
            "evidence_by_topic": {key: list(dict.fromkeys(value)) for key, value in evidence_by_topic.items()},
        }
        expected_keys = {
            (topic_code, left, right)
            for topic_code in evaluated_topics
            for left, right in pairs
        }
        target_cells = {item.topic_code: item for item in target_tensor.cells}

        def _validate(
            invocation: V4Invocation,
        ) -> dict[tuple[str, str, str], tuple[float, V4RichLossAtom]]:
            items = invocation.payload.get("items")
            if not isinstance(items, list):
                raise V4LossError("Correlation evaluator items 非 list")
            by_key = {
                (
                    str(item.get("topic_code")),
                    str(item.get("left_node_id")),
                    str(item.get("right_node_id")),
                ): item
                for item in items
                if isinstance(item, Mapping)
            }
            if set(by_key) != expected_keys:
                raise V4LossError("Correlation evaluator pair/Topic 未闭合")
            validated: dict[tuple[str, str, str], tuple[float, V4RichLossAtom]] = {}
            for key in sorted(expected_keys):
                topic_code, left, right = key
                payload = by_key[key]
                overlap = _checked_score(
                    payload.get("overlap"),
                    label="beta overlap",
                )
                evidence = _strings(
                    payload.get("evidence_hashes"),
                    label="correlation evidence_hashes",
                )
                if not set(evidence).issubset(set(evidence_by_topic[topic_code])):
                    raise V4LossError("Correlation evaluator 引用了未授权 evidence hash")
                atom = self._atom(
                    cfg,
                    window_id=target_tensor.window.window_id,
                    topic_code=topic_code,
                    source_loss="beta_correlation",
                    target_node_ids=(left, right),
                    payload=payload,
                    evidence_hashes=evidence,
                    workflow_broadcast=True,
                )
                self._reject_target_copy(atom, target_cells[topic_code])
                validated[key] = (overlap, atom)
            return validated

        validated, invocation = self._invoke_with_closure(
            cfg,
            request,
            call_id=f"{target_tensor.window.window_id}:loss:beta_correlation_judge",
            node_id="beta_correlation_judge",
            validate=_validate,
        )
        points: list[V4BetaOverlapPoint] = []
        atoms: list[V4RichLossAtom] = []
        for key in sorted(expected_keys):
            topic_code, left, right = key
            overlap, atom = validated[key]
            points.append(
                V4BetaOverlapPoint(
                    topic_code=topic_code,
                    left_node_id=left,
                    right_node_id=right,
                    overlap=overlap,
                )
            )
            atoms.append(atom)
        return tuple(points), tuple(atoms), invocation.response_hash

    def _diagnostics(
        self,
        cfg: V4ProjectConfig,
        *,
        evaluated_topics: tuple[str, ...],
        alpha_points: tuple[V4AlphaLossPoint, ...],
        reaction_points: tuple[V4ReactionLossPoint, ...],
        beta_points: tuple[V4BetaOverlapPoint, ...],
    ) -> tuple[
        tuple[V4TopicLossDetail, ...],
        tuple[V4HeadLossDetail, ...],
        tuple[V4HeadLossDetail, ...],
        tuple[V4BetaPairLossDetail, ...],
    ]:
        """从原子 evaluator 分数生成逐 Topic/头/Pair 的确定性可观测量。"""

        self.require_config(cfg)

        def mean(values: Sequence[float], *, label: str) -> float:
            if not values:
                raise V4LossError(f"{label} 无可聚合分数")
            return sum(map(float, values)) / len(values)

        reaction_by_topic = {item.topic_code: item.distance for item in reaction_points}
        if set(reaction_by_topic) != set(evaluated_topics):
            raise V4LossError("Reaction diagnostics Topic 未闭合")
        topic_losses: list[V4TopicLossDetail] = []
        for topic_code in evaluated_topics:
            semantic = mean(
                [item.squared_distance for item in alpha_points if item.topic_code == topic_code],
                label=f"{topic_code}.semantic_mse",
            )
            correlation = mean(
                [item.overlap for item in beta_points if item.topic_code == topic_code],
                label=f"{topic_code}.beta_correlation",
            )
            reaction = reaction_by_topic[topic_code]
            topic_losses.append(
                V4TopicLossDetail(
                    topic_code=topic_code,
                    semantic_mse=semantic,
                    reaction=reaction,
                    beta_correlation=correlation,
                    total=semantic + reaction + correlation,
                )
            )

        alpha_ids = tuple(sorted({item.node_id for item in alpha_points}))
        alpha_head_losses = tuple(
            V4HeadLossDetail(
                node_id=node_id,
                loss_name="semantic_mse",
                value=mean(
                    [item.squared_distance for item in alpha_points if item.node_id == node_id],
                    label=f"{node_id}.semantic_mse",
                ),
            )
            for node_id in alpha_ids
        )
        beta_ids = tuple(
            sorted({node_id for item in beta_points for node_id in (item.left_node_id, item.right_node_id)})
        )
        beta_head_losses = tuple(
            V4HeadLossDetail(
                node_id=node_id,
                loss_name="beta_correlation_participation",
                value=mean(
                    [item.overlap for item in beta_points if node_id in (item.left_node_id, item.right_node_id)],
                    label=f"{node_id}.beta_correlation_participation",
                ),
            )
            for node_id in beta_ids
        )
        pairs = tuple(itertools.combinations(beta_ids, 2))
        beta_pair_losses = tuple(
            V4BetaPairLossDetail(
                left_node_id=left,
                right_node_id=right,
                overlap=mean(
                    [item.overlap for item in beta_points if (item.left_node_id, item.right_node_id) == (left, right)],
                    label=f"{left}/{right}.overlap",
                ),
            )
            for left, right in pairs
        )
        if len(alpha_head_losses) != 4 or len(beta_head_losses) != 4:
            raise V4LossError("逐头 diagnostics shape 漂移")
        if len(beta_pair_losses) != 6:
            raise V4LossError("Beta overlap matrix 必须有 6 个上三角元素")
        return (
            tuple(topic_losses),
            alpha_head_losses,
            beta_head_losses,
            beta_pair_losses,
        )

    def _model_evidence(
        self,
        report: V4AlphaReport,
        *,
        forbidden_hashes: set[str],
    ) -> tuple[tuple[str, ...], int]:
        evidence: list[str] = []
        excluded = 0
        for claim in report.claims:
            if claim.evidence_provenance != "MODEL_TOPIC":
                excluded += 1
                continue
            for value in claim.evidence_hashes:
                if value in forbidden_hashes:
                    raise V4LossError("UNKNOWN hash 进入 evaluator evidence")
                evidence.append(value)
        return tuple(dict.fromkeys(evidence)), excluded

    def _reaction_view(
        self,
        result: V4PassResult,
        topics: Sequence[str],
    ) -> dict[str, Any]:
        return {
            "beta": [
                {
                    "node_id": item.node_id,
                    "topic_code": item.topic_code,
                    "conflict": item.conflict,
                    "invalidation": item.invalidation,
                }
                for item in result.beta
                if item.topic_code in topics
            ],
            "alpha": [
                {
                    "node_id": item.node_id,
                    "topic_code": item.topic_code,
                    "title": item.title,
                    "report": item.report,
                }
                for item in result.alpha
                if item.topic_code in topics
            ],
        }

    def _atom(
        self,
        cfg: V4ProjectConfig,
        *,
        window_id: str,
        topic_code: str,
        source_loss: str,
        target_node_ids: tuple[str, ...],
        payload: Mapping[str, Any],
        evidence_hashes: tuple[str, ...],
        workflow_broadcast: bool,
    ) -> V4RichLossAtom:
        self.require_config(cfg)
        atom_payload = {
            "window_id": window_id,
            "topic_code": topic_code,
            "source_loss": source_loss,
            "target_node_ids": list(target_node_ids),
            "observed_gap": str(payload.get("gap") or "").strip(),
            "desired_delta": str(payload.get("desired_delta") or "").strip(),
            "preserve_requirement": str(payload.get("preserve_requirement") or "").strip(),
            "evidence_hashes": list(evidence_hashes),
        }
        if not atom_payload["observed_gap"] or not atom_payload["desired_delta"]:
            raise V4LossError("RichLossAtom 缺 gap/delta")
        return V4RichLossAtom(
            atom_id=_hash_json(atom_payload),
            window_id=window_id,
            topic_code=topic_code,
            source_loss=source_loss,
            target_node_ids=target_node_ids,
            observed_gap=str(atom_payload["observed_gap"]),
            desired_delta=str(atom_payload["desired_delta"]),
            preserve_requirement=str(atom_payload["preserve_requirement"]),
            evidence_hashes=evidence_hashes,
            severity=_score(
                payload.get("distance", payload.get("overlap", 0.5)),
                label="atom severity",
            ),
            confidence=1.0,
            suggested_slot="method_block",
            workflow_broadcast=workflow_broadcast,
        )

    def _invoke_with_closure(
        self,
        cfg: V4ProjectConfig,
        request: Mapping[str, Any],
        *,
        call_id: str,
        node_id: str,
        validate: Callable[[V4Invocation], T],
    ) -> tuple[T, V4Invocation]:
        """Evaluator 闭合修复入口（SPEC v4.4.6 §0 决策 5⑨b）。

        运行时具备 ``invoke_with_closure``（V4ClosureRuntime）时，payload 校验
        前移至成功 ledger 持久化之前，并按 ``models.node_runtime.max_attempts``
        轮次带 ``contract_repair`` 反馈修复；否则（确定性 fixture 等）单次调用
        即校验。
        """

        self.require_config(cfg)
        invoke_with_closure = getattr(self._runtime, "invoke_with_closure", None)
        if invoke_with_closure is None:
            invocation = self._runtime.invoke(
                cfg,
                request,
                call_id=call_id,
                node_id=node_id,
                model_role="evaluator",
                bundle=None,
            )
            return validate(invocation), invocation
        max_rounds = int(cfg.get(cfg, "models.node_runtime.max_attempts"))
        return invoke_with_closure(
            cfg,
            request,
            call_id=call_id,
            node_id=node_id,
            model_role="evaluator",
            bundle=None,
            validate=validate,
            contract_error=V4LossError,
            max_rounds=max_rounds,
            repair_instruction=EVALUATOR_REPAIR_INSTRUCTION,
        )

    def _reject_target_copy(self, atom: V4RichLossAtom, target_cell: Any) -> None:
        text = "\n".join(
            (
                atom.observed_gap,
                atom.desired_delta,
                atom.preserve_requirement,
            )
        )
        forbidden = (
            str(target_cell.body),
            str(target_cell.summary),
        )
        if any(value and value in text for value in forbidden):
            raise V4LossError("RichLossAtom 复制目标原文")

    def _validate_atoms(
        self,
        cfg: V4ProjectConfig,
        atoms: Sequence[V4RichLossAtom],
        *,
        unknown_content_hashes: set[str],
    ) -> None:
        self.require_config(cfg)
        if len({atom.atom_id for atom in atoms}) != len(atoms):
            raise V4LossError("RichLossAtom atom_id 重复")
        if any(atom.suggested_slot != "method_block" for atom in atoms):
            raise V4LossError("首基线 Atom 只能更新 method_block")
        if any(set(atom.evidence_hashes) & unknown_content_hashes for atom in atoms):
            raise V4LossError("UNKNOWN content hash 进入 RichLossAtom")


__all__ = ["V4LossEngine", "V4LossError"]

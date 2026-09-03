"""Prompt 语义梯度归因与自然月 GradientBuffer。"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

import numpy as np

from .config import ConfigBound, ProjectConfig
from .context_network import EmbeddingProvider, ForwardTrace
from .initializer import ATOM_TYPE_TO_OUTPUT_FIELD, ContextNetworkState
from .loss import ExplainableAtom, LossCard


class BackwardError(RuntimeError):
    """loss atom、节点归因或 GradientBuffer 合同失败。"""


@dataclass(frozen=True)
class GradientEvent:
    gradient_id: str
    node_id: str
    loss_type: str
    positive_examples: tuple[str, ...]
    negative_examples: tuple[str, ...]
    missing_patterns: tuple[str, ...]
    redundant_with_nodes: tuple[str, ...]
    desired_behavior_delta: str
    source_report_ids: tuple[str, ...]
    confidence: float


@dataclass(frozen=True)
class NodeGradientSummary:
    node_id: str
    loss_types: tuple[str, ...]
    positive_examples: tuple[str, ...]
    negative_examples: tuple[str, ...]
    missing_patterns: tuple[str, ...]
    redundant_with_nodes: tuple[str, ...]
    desired_behavior_deltas: tuple[str, ...]
    source_report_ids: tuple[str, ...]
    confidence: float
    gradient_ids: tuple[str, ...]
    event_count: int = 0
    actionable_event_count: int = 0
    positive_constraint_count: int = 0
    loss_type_counts: tuple[tuple[str, int], ...] = tuple()
    desired_behavior_delta_counts: tuple[tuple[str, int], ...] = tuple()


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _gradient_id(payload: Mapping[str, Any]) -> str:
    return "gradient:" + sha256(
        _canonical_json(payload).encode("utf-8")
    ).hexdigest()[:20]


class GradientBuffer(ConfigBound):
    """自然月开始 zero_grad，月内只累积结构化梯度事件。"""

    def __init__(self, cfg: ProjectConfig) -> None:
        super().__init__(cfg)
        self._events: list[GradientEvent] = []
        self._batch_id: str | None = None

    def zero_grad(self, cfg: ProjectConfig, *, batch_id: str) -> None:
        self.require_config(cfg)
        if not batch_id:
            raise BackwardError("batch_id 不得为空")
        self._events.clear()
        self._batch_id = batch_id

    def add(
        self,
        cfg: ProjectConfig,
        events: Sequence[GradientEvent],
    ) -> None:
        self.require_config(cfg)
        if self._batch_id is None:
            raise BackwardError("必须先 optimizer.zero_grad()")
        self._events.extend(events)

    def summaries(
        self,
        cfg: ProjectConfig,
    ) -> tuple[NodeGradientSummary, ...]:
        self.require_config(cfg)
        grouped: dict[str, list[GradientEvent]] = {}
        for event in self._events:
            grouped.setdefault(event.node_id, []).append(event)
        summaries: list[NodeGradientSummary] = []
        for node_id in sorted(grouped):
            events = grouped[node_id]
            loss_type_counts = _stable_counts(
                event.loss_type for event in events
            )
            desired_counts = _stable_counts(
                event.desired_behavior_delta for event in events
            )
            positive_count = sum(
                _is_positive_constraint(event.loss_type) for event in events
            )
            summaries.append(
                NodeGradientSummary(
                    node_id=node_id,
                    loss_types=tuple(sorted({event.loss_type for event in events})),
                    positive_examples=tuple(
                        sorted(
                            {
                                value
                                for event in events
                                for value in event.positive_examples
                            }
                        )
                    ),
                    negative_examples=tuple(
                        sorted(
                            {
                                value
                                for event in events
                                for value in event.negative_examples
                            }
                        )
                    ),
                    missing_patterns=tuple(
                        sorted(
                            {
                                value
                                for event in events
                                for value in event.missing_patterns
                            }
                        )
                    ),
                    redundant_with_nodes=tuple(
                        sorted(
                            {
                                value
                                for event in events
                                for value in event.redundant_with_nodes
                            }
                        )
                    ),
                    desired_behavior_deltas=tuple(
                        sorted(
                            {
                                event.desired_behavior_delta
                                for event in events
                            }
                        )
                    ),
                    source_report_ids=tuple(
                        sorted(
                            {
                                value
                                for event in events
                                for value in event.source_report_ids
                            }
                        )
                    ),
                    confidence=float(
                        sum(event.confidence for event in events) / len(events)
                    ),
                    gradient_ids=tuple(
                        sorted(event.gradient_id for event in events)
                    ),
                    event_count=len(events),
                    actionable_event_count=len(events) - positive_count,
                    positive_constraint_count=positive_count,
                    loss_type_counts=loss_type_counts,
                    desired_behavior_delta_counts=desired_counts,
                )
            )
        return tuple(summaries)


def _is_positive_constraint(loss_type: str) -> bool:
    return loss_type in {"positive_match", "propagated_positive_match"}


def _stable_counts(values: Iterable[str]) -> tuple[tuple[str, int], ...]:
    counts: dict[str, int] = {}
    for value in values:
        text = str(value)
        counts[text] = counts.get(text, 0) + 1
    return tuple(sorted(counts.items()))


class BackwardEngine(ConfigBound):
    """把 unmatched/duplicate atom 归因到 Layer2 并沿父边传播到 Layer1。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        embedder: EmbeddingProvider,
    ) -> None:
        super().__init__(cfg)
        self.embedder = embedder

    def backward(
        self,
        cfg: ProjectConfig,
        *,
        loss: LossCard,
        trace: ForwardTrace,
        state: ContextNetworkState,
        source_report_id: str,
    ) -> tuple[GradientEvent, ...]:
        self.require_config(cfg)
        if state.config_hash != cfg.config_hash:
            raise BackwardError("Context state config_hash 不一致")
        pred_by_id = {atom.atom_id: atom for atom in loss.predicted_atoms}
        target_by_id = {atom.atom_id: atom for atom in loss.target_atoms}
        layer_2_results = {result.node_id: result for result in trace.layer_2}
        events: list[GradientEvent] = []

        matched_by_pred = {
            match.predicted_atom_id: match.target_atom_id
            for match in loss.matches
        }
        for pred_id, target_id in matched_by_pred.items():
            atom = pred_by_id[pred_id]
            for node_id in atom.contributing_node_ids:
                events.append(
                    _event(
                        node_id=node_id,
                        loss_type="positive_match",
                        positive_examples=(target_id,),
                        source_report_id=source_report_id,
                        desired=(
                            f"保持已验证的 {atom.atom_type} 识别与引用行为。"
                        ),
                        confidence=1.0,
                    )
                )

        for pred_id in loss.unmatched_predicted_atom_ids:
            atom = pred_by_id[pred_id]
            for node_id in atom.contributing_node_ids:
                events.append(
                    _event(
                        node_id=node_id,
                        loss_type=f"unsupported_{atom.atom_type}",
                        negative_examples=(pred_id,),
                        source_report_id=source_report_id,
                        desired=(
                            f"减少无目标支持或证据不足的 {atom.atom_type} 输出，"
                            "先检查来源与边界。"
                        ),
                        confidence=1.0,
                    )
                )

        innovation = set(loss.innovation_residual_atom_ids)
        missing_ids = [
            atom_id
            for atom_id in loss.unmatched_target_atom_ids
            if atom_id not in innovation
        ]
        if missing_ids:
            missing_atoms = [target_by_id[atom_id] for atom_id in missing_ids]
            assignments = self._assign_missing(cfg, missing_atoms, state)
            for atom, node_id in zip(missing_atoms, assignments, strict=True):
                events.append(
                    _event(
                        node_id=node_id,
                        loss_type=f"missing_{atom.atom_type}",
                        missing_patterns=(atom.text,),
                        source_report_id=source_report_id,
                        desired=(
                            f"提高对 {atom.atom_type} 模式的召回，并保留证据、"
                            "条件与失效机制。"
                        ),
                        confidence=1.0,
                    )
                )

        for atom in loss.predicted_atoms:
            contributors = tuple(sorted(set(atom.contributing_node_ids)))
            if len(contributors) <= 1:
                continue
            for node_id in contributors:
                others = tuple(value for value in contributors if value != node_id)
                events.append(
                    _event(
                        node_id=node_id,
                        loss_type="duplicate_contribution",
                        redundant_with_nodes=others,
                        negative_examples=(atom.atom_id,),
                        source_report_id=source_report_id,
                        desired=(
                            "减少与其他算子的重复贡献，优先保留本算子的独立"
                            "结构贡献。"
                        ),
                        confidence=1.0,
                    )
                )

        propagated: list[GradientEvent] = []
        layer_2_context = {node.node_id: node for node in state.layer_2}
        layer_1_by_operator = {
            node.operator_id: node for node in state.layer_1
        }
        for event in events:
            if not event.node_id.startswith("layer2_"):
                continue
            result = layer_2_results.get(event.node_id)
            if result is None:
                raise BackwardError(f"缺 Layer2 trace: {event.node_id}")
            node = layer_2_context.get(event.node_id)
            if node is None:
                raise BackwardError(f"缺 Layer2 context: {event.node_id}")
            parent = layer_1_by_operator.get(node.operator_id)
            if parent is None or parent.node_id not in result.parent_node_ids:
                raise BackwardError(
                    f"Layer2 {event.node_id} 缺同构 Layer1 父节点"
                )
            propagated.append(
                _event(
                    node_id=parent.node_id,
                    loss_type=f"propagated_{event.loss_type}",
                    positive_examples=event.positive_examples,
                    negative_examples=event.negative_examples,
                    missing_patterns=event.missing_patterns,
                    redundant_with_nodes=event.redundant_with_nodes,
                    source_report_id=source_report_id,
                    desired=(
                        "改善向同一算子的二阶节点提供的一阶结构贡献："
                        + event.desired_behavior_delta
                    ),
                    confidence=event.confidence,
                )
            )
        return tuple(events + propagated)

    def _assign_missing(
        self,
        cfg: ProjectConfig,
        atoms: Sequence[ExplainableAtom],
        state: ContextNetworkState,
    ) -> list[str]:
        target_vectors = np.asarray(
            self.embedder.encode(cfg, [atom.text for atom in atoms]),
            dtype=np.float64,
        )
        beta = np.asarray(state.current_beta_vectors, dtype=np.float64)
        if target_vectors.ndim != 2 or beta.ndim != 2:
            raise BackwardError("missing/beta embedding 必须为二维")
        if target_vectors.shape[1] != beta.shape[1]:
            raise BackwardError("missing 与 beta embedding 维度不一致")
        if not np.isfinite(target_vectors).all() or not np.isfinite(beta).all():
            raise BackwardError("missing/beta embedding 含非有限值")
        target_norm = np.linalg.norm(target_vectors, axis=1, keepdims=True)
        beta_norm = np.linalg.norm(beta, axis=1, keepdims=True)
        if np.any(target_norm <= 0) or np.any(beta_norm <= 0):
            raise BackwardError("missing/beta embedding 含零向量")
        cosine = (target_vectors / target_norm) @ (beta / beta_norm).T
        indices = np.argmax(cosine, axis=1)
        head_items = tuple(state.head_membership.items())
        if len(head_items) != beta.shape[0]:
            raise BackwardError("beta centers 与 head map 数量不一致")
        coverage = (
            state.initialization_manifest.get("specialization_probe", {})
            .get("node_coverage", {})
        )
        by_node = {node.node_id: node for node in state.layer_2}
        assignments: list[str] = []
        for atom, index in zip(atoms, indices, strict=True):
            head_id, node_ids = head_items[int(index)]
            if tuple(node_ids) != tuple(by_node):
                raise BackwardError("每个 beta head 必须稠密连接全部 Layer2 节点")
            output_field = ATOM_TYPE_TO_OUTPUT_FIELD.get(atom.atom_type)
            if output_field is None:
                raise BackwardError(f"未知 missing atom type: {atom.atom_type}")
            candidates = [
                by_node[node_id]
                for node_id in node_ids
                if output_field in by_node[node_id].allowed_output_fields
            ]
            if not candidates:
                raise BackwardError(
                    f"没有通用算子允许输出 missing {atom.atom_type}"
                )
            assignments.append(
                min(
                    candidates,
                    key=lambda node: (
                        int(coverage.get(node.node_id, node.cluster_size)),
                        sha256(
                            f"{head_id}|{node.node_seed}|{atom.atom_id}".encode()
                        ).hexdigest(),
                    ),
                ).node_id
            )
        return assignments


def _event(
    *,
    node_id: str,
    loss_type: str,
    source_report_id: str,
    desired: str,
    positive_examples: Sequence[str] = (),
    negative_examples: Sequence[str] = (),
    missing_patterns: Sequence[str] = (),
    redundant_with_nodes: Sequence[str] = (),
    confidence: float,
) -> GradientEvent:
    payload = {
        "node_id": node_id,
        "loss_type": loss_type,
        "positive_examples": list(positive_examples),
        "negative_examples": list(negative_examples),
        "missing_patterns": list(missing_patterns),
        "redundant_with_nodes": list(redundant_with_nodes),
        "desired_behavior_delta": desired,
        "source_report_ids": [source_report_id],
        "confidence": confidence,
    }
    return GradientEvent(
        gradient_id=_gradient_id(payload),
        node_id=node_id,
        loss_type=loss_type,
        positive_examples=tuple(positive_examples),
        negative_examples=tuple(negative_examples),
        missing_patterns=tuple(missing_patterns),
        redundant_with_nodes=tuple(redundant_with_nodes),
        desired_behavior_delta=desired,
        source_report_ids=(source_report_id,),
        confidence=float(confidence),
    )

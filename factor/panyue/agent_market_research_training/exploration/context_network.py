"""v1.5 固定 2×8 通用算子网络与 4×8 稠密 β 投影 Readout。"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Protocol

import numpy as np
import pandas as pd

from .config import ConfigBound, ProjectConfig
from .context_bundle import ContextBundle
from .initializer import (
    OUTPUT_ARRAY_FIELDS,
    ContextNetworkState,
    NodeContext,
)
from .provider_circuit import ProviderCircuitOpenError
from .qoder_runtime import QoderInvocation, QoderJsonRuntime

NODE_OUTPUT_SCHEMA = "node_output.v1"
REPORT_PLAN_SCHEMA = "report_plan.v1"
_PROMPT_DIR = Path(__file__).with_name("prompts")
NODE_SYSTEM_PROMPT_PATH = _PROMPT_DIR / "node_execution.system.v1.txt"


class ContextNetworkError(RuntimeError):
    """节点、拓扑、引用、embedding 或 readout 合同失败。"""


class NodeRuntime(Protocol):
    def invoke(
        self,
        cfg: ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt: str,
        role: str = "workspace",
    ) -> QoderInvocation: ...


class EmbeddingProvider(Protocol):
    @property
    def model_id(self) -> str: ...

    def encode(
        self,
        cfg: ProjectConfig,
        texts: Sequence[str],
    ) -> np.ndarray: ...


@dataclass(frozen=True)
class NodeResult:
    node_id: str
    layer_id: int
    parent_node_ids: tuple[str, ...]
    payload: Mapping[str, Any]
    payload_hash: str
    invocation: QoderInvocation | SimpleNamespace


@dataclass(frozen=True)
class ReportPlan:
    schema_version: str
    config_hash: str
    checkpoint_context_hash: str
    bundle_hash: str
    target_asof: str
    primary_topic_code: str
    secondary_topic_code: str | None
    evidence: tuple[Mapping[str, Any], ...]
    conflicts: tuple[Mapping[str, Any], ...]
    causal_edges: tuple[Mapping[str, Any], ...]
    causal_chains: tuple[Mapping[str, Any], ...]
    conclusions: tuple[Mapping[str, Any], ...]
    unresolved_conflicts: tuple[str, ...]
    alpha_heads: tuple[Mapping[str, Any], ...]
    aggregate_embedding: tuple[float, ...]
    beta_head_node_ids: tuple[str, ...]
    plan_hash: str
    beta_head_ids: tuple[str, ...] = tuple()
    head_membership: tuple[tuple[str, tuple[str, ...]], ...] = tuple()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ForwardTrace:
    bundle_hash: str
    context_hash: str
    layer_1: tuple[NodeResult, ...]
    layer_2: tuple[NodeResult, ...]
    report_plan: ReportPlan


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _canonical_tool_query_contract(
    cfg: ProjectConfig,
    *,
    bundle: ContextBundle,
) -> dict[str, Any]:
    """冻结同一样本所有节点的可选检索输入，消除 activation 漂移。"""

    lookback_days = int(cfg.get("data.sample.context_days"))
    match_mode = str(cfg.get("data.market_tools.smartag_news.search.default_match_mode"))
    limit = int(cfg.get("data.market_tools.smartag_news.search.default_limit"))
    local_query = {
        "channel": [],
        "topic": [],
        "keyword": [],
        "match_mode": match_mode,
        "lookback_days": lookback_days,
        "document_id": [],
        "limit": limit,
        "bundle_hash": bundle.bundle_hash,
    }
    target_asof = pd.Timestamp(bundle.target_asof)
    news_as_of = (target_asof - pd.Timedelta(nanoseconds=1)).isoformat()
    return {
        "schema_version": "sample_tool_query_contract.v1",
        "local_data": {
            "argv": [
                "python3",
                "bin/query_local_data.py",
                "--lookback-days",
                str(lookback_days),
                "--match-mode",
                match_mode,
                "--limit",
                str(limit),
            ],
            "query_hash": _hash_json(local_query),
        },
        "market_news": {
            "arguments": {
                "as_of": news_as_of,
                "lookback_days": lookback_days,
                "keywords": [],
                "match_mode": match_mode,
                "limit": limit,
            }
        },
    }


def build_node_request(
    cfg: ProjectConfig,
    *,
    bundle: ContextBundle,
    state: ContextNetworkState,
    node: NodeContext,
    parent_results: Sequence[NodeResult],
    runtime_config_hash: str | None = None,
    attempt_ledger_path: str | Path | None = None,
) -> dict[str, Any]:
    """构建当前或迁移审计用的精确节点 request；不执行模型。"""

    parent_ids = tuple(result.node_id for result in parent_results)
    tool_query_contract = _canonical_tool_query_contract(cfg, bundle=bundle)
    workspace_snapshot = bundle.to_workspace_snapshot()
    workspace_snapshot["tool_query_contract"] = tool_query_contract
    request: dict[str, Any] = {
        "schema_version": NODE_OUTPUT_SCHEMA,
        "runtime": {
            "executor": "qodercli",
            "model": cfg.get("models.workspace.model"),
            "config_hash": runtime_config_hash or cfg.config_hash,
        },
        "layer_id": node.layer_id,
        "node_id": node.node_id,
        "parent_node_ids": list(parent_ids),
        "allowed_output_fields": list(node.allowed_output_fields),
        "output_item_limits": {
            field: limit for field, limit in node.output_item_limits
        },
        "tool_query_contract": tool_query_contract,
        "node_prompt": node.render_prompt(
            initializer_version=state.initializer_version
        ),
        "context_bundle": bundle.to_model_payload(include_records=False),
        "_workspace_snapshot": workspace_snapshot,
        "parent_outputs": [result.payload for result in parent_results],
    }
    if attempt_ledger_path is not None:
        request["_attempt_ledger_path"] = str(attempt_ledger_path)
    return request


def _normalize_atom_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


class ContextNetwork(ConfigBound):
    """Main Agent 之外的固定 16 节点执行图。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        runtime: NodeRuntime | None = None,
        embedder: EmbeddingProvider,
    ) -> None:
        super().__init__(cfg)
        self.runtime = runtime or QoderJsonRuntime(cfg)
        self.embedder = embedder
        self.system_prompt = NODE_SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")

    def forward(
        self,
        cfg: ProjectConfig,
        *,
        bundle: ContextBundle,
        state: ContextNetworkState,
    ) -> ForwardTrace:
        layer_1, layer_2 = self.run_nodes(
            cfg,
            bundle=bundle,
            state=state,
        )
        plan = self.readout(
            cfg,
            bundle=bundle,
            state=state,
            layer_2=layer_2,
        )
        return ForwardTrace(
            bundle_hash=bundle.bundle_hash,
            context_hash=state.context_hash,
            layer_1=layer_1,
            layer_2=layer_2,
            report_plan=plan,
        )

    def run_nodes(
        self,
        cfg: ProjectConfig,
        *,
        bundle: ContextBundle,
        state: ContextNetworkState,
        precomputed_layer_1: Sequence[NodeResult] = (),
        precomputed_layer_2: Sequence[NodeResult] = (),
        on_node_result: Callable[[NodeResult, str], None] | None = None,
        attempt_ledger_root: str | Path | None = None,
    ) -> tuple[tuple[NodeResult, ...], tuple[NodeResult, ...]]:
        """只执行 2×8 节点；允许正式 runner 在远端批量 embedding 前中继。"""

        self.require_config(cfg)
        _validate_state(cfg, state)
        if bundle.config_hash != cfg.config_hash:
            raise ContextNetworkError("ContextBundle config_hash 不一致")
        layer_1 = self._run_layer(
            cfg,
            bundle=bundle,
            state=state,
            nodes=state.layer_1,
            parent_results=tuple(),
            precomputed_results=precomputed_layer_1,
            on_node_result=on_node_result,
            attempt_ledger_root=attempt_ledger_root,
        )
        layer_2 = self._run_layer(
            cfg,
            bundle=bundle,
            state=state,
            nodes=state.layer_2,
            parent_results=layer_1,
            precomputed_results=precomputed_layer_2,
            on_node_result=on_node_result,
            attempt_ledger_root=attempt_ledger_root,
        )
        return layer_1, layer_2

    def readout(
        self,
        cfg: ProjectConfig,
        *,
        bundle: ContextBundle,
        state: ContextNetworkState,
        layer_2: Sequence[NodeResult],
    ) -> ReportPlan:
        """用已冻结 embedding provider 把八个 Layer2 输出线性汇聚为四头。"""

        self.require_config(cfg)
        _validate_state(cfg, state)
        return self._readout(
            cfg,
            bundle=bundle,
            state=state,
            layer_2=layer_2,
        )

    def behavior_texts(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        layer_1: Sequence[NodeResult],
        layer_2: Sequence[NodeResult],
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """返回固定 probe 使用的八个 Layer1 与八个 Layer2 行为文本。"""

        self.require_config(cfg)
        _validate_state(cfg, state)
        if tuple(result.node_id for result in layer_1) != tuple(node.node_id for node in state.layer_1):
            raise ContextNetworkError("Layer1 behavior trace 节点顺序漂移")
        layer_1_texts = tuple(_canonical_json(_semantic_behavior_payload(result.payload)) for result in layer_1)
        layer_2_texts = self.layer_2_node_behavior_texts(
            cfg,
            state=state,
            layer_2=layer_2,
        )
        return layer_1_texts, layer_2_texts

    def layer_2_node_behavior_texts(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        layer_2: Sequence[NodeResult],
    ) -> tuple[str, ...]:
        """返回 G0 删除消融使用的八个 Layer2 单节点纯语义文本。"""

        self.require_config(cfg)
        _validate_state(cfg, state)
        expected = tuple(node.node_id for node in state.layer_2)
        actual = tuple(result.node_id for result in layer_2)
        if actual != expected:
            raise ContextNetworkError("Layer2 behavior trace 节点顺序漂移")
        return tuple(
            _canonical_json(_semantic_behavior_payload(result.payload))
            for result in layer_2
        )

    def _run_layer(
        self,
        cfg: ProjectConfig,
        *,
        bundle: ContextBundle,
        state: ContextNetworkState,
        nodes: Sequence[NodeContext],
        parent_results: Sequence[NodeResult],
        precomputed_results: Sequence[NodeResult] = (),
        on_node_result: Callable[[NodeResult, str], None] | None = None,
        attempt_ledger_root: str | Path | None = None,
    ) -> tuple[NodeResult, ...]:
        parent_ids = tuple(result.node_id for result in parent_results)
        if not nodes:
            raise ContextNetworkError("并行层节点不得为空")
        layer_id = int(nodes[0].layer_id)
        expected_nodes = int(cfg.get("network.nodes_per_layer"))
        if layer_id == 1 and parent_results:
            raise ContextNetworkError("Layer1 不得接收父节点输出")
        if layer_id == 2 and len(parent_results) != expected_nodes:
            raise ContextNetworkError(
                "Layer2 必须在 Layer1 8/8 barrier 后接收完整父节点输出"
            )
        parent_payloads = [result.payload for result in parent_results]
        parent_payload_hash = _hash_json(parent_payloads)
        inherited_source_ids = {
            str(source_id)
            for result in parent_results
            for atom_type in (
                "evidence",
                "conflicts",
                "causal_edges",
                "causal_chains",
                "conclusions",
            )
            for atom in result.payload[atom_type]
            for source_id in atom["source_document_ids"]
        }
        workers = int(cfg.get("models.workspace.workers"))
        layer_workers = int(cfg.get("network.execution.layer_workers"))
        if str(cfg.get("network.execution.layer_mode")) != "barrier_parallel":
            raise ContextNetworkError("每层执行模式必须为 barrier_parallel")
        if not bool(cfg.get("network.execution.require_full_layer_before_next")):
            raise ContextNetworkError("禁止关闭逐层完整 barrier")
        if workers != layer_workers or layer_workers != len(nodes):
            raise ContextNetworkError(
                "每层必须由与节点数相等的 8 个 worker 同批并行"
            )
        futures: dict[Future[NodeResult], str] = {}
        expected_by_id = {node.node_id: node for node in nodes}
        results: dict[str, NodeResult] = {}
        for result in precomputed_results:
            expected = expected_by_id.get(result.node_id)
            if expected is None or result.node_id in results:
                raise ContextNetworkError("预计算节点不属于当前层或重复")
            results[result.node_id] = self._validate_precomputed_result(
                result,
                expected_node=expected,
                expected_parent_ids=parent_ids,
                allowed_source_ids=(set(bundle.allowed_source_document_ids) | inherited_source_ids),
            )
        with ThreadPoolExecutor(
            max_workers=workers,
            thread_name_prefix=f"aqh-layer{nodes[0].layer_id}",
        ) as executor:
            for node in nodes:
                if node.node_id in results:
                    continue
                ledger_path = (
                    Path(attempt_ledger_root)
                    / f"layer_{node.layer_id}"
                    / f"{node.node_id}.json"
                    if attempt_ledger_root is not None
                    else None
                )
                request = build_node_request(
                    cfg,
                    bundle=bundle,
                    state=state,
                    node=node,
                    parent_results=parent_results,
                    attempt_ledger_path=ledger_path,
                )
                future = executor.submit(
                    self._invoke_node,
                    cfg,
                    request,
                    allowed_source_ids=set(bundle.allowed_source_document_ids) | inherited_source_ids,
                    expected_node=node,
                    expected_parent_ids=parent_ids,
                )
                futures[future] = node.node_id
            failures: list[tuple[str, Exception]] = []
            for future in as_completed(futures):
                try:
                    result = future.result()
                except Exception as exc:
                    failures.append((futures[future], exc))
                    continue
                results[result.node_id] = result
                if on_node_result is not None:
                    on_node_result(result, parent_payload_hash)
            if failures:
                provider_failures = [
                    (node_id, exc)
                    for node_id, exc in failures
                    if isinstance(exc, ProviderCircuitOpenError)
                ]
                if provider_failures:
                    first = provider_failures[0][1]
                    detail = {
                        **dict(first.detail),
                        "layer_id": layer_id,
                        "provider_paused_node_ids": sorted(
                            node_id for node_id, _ in provider_failures
                        ),
                        "preserved_success_node_ids": sorted(results),
                    }
                    raise ProviderCircuitOpenError(
                        "并行层检测到供应商传输故障；同批成功节点已中继，run-wide circuit 已暂停",
                        detail=detail,
                    ) from first
                detail = " | ".join(f"{node_id}: {exc}" for node_id, exc in sorted(failures, key=lambda item: item[0]))
                raise ContextNetworkError("层节点失败（同批成功节点已中继）: " + detail) from failures[0][1]
        ordered = tuple(results[node.node_id] for node in nodes)
        if len(ordered) != int(cfg.get("network.nodes_per_layer")):
            raise ContextNetworkError("层输出数量不是 8")
        return ordered

    def _validate_precomputed_result(
        self,
        result: NodeResult,
        *,
        expected_node: NodeContext,
        expected_parent_ids: tuple[str, ...],
        allowed_source_ids: set[str],
    ) -> NodeResult:
        returned = set(
            map(
                str,
                getattr(
                    result.invocation,
                    "returned_source_document_ids",
                    tuple(),
                ),
            )
        )
        payload = validate_node_output(
            result.payload,
            expected_node_id=expected_node.node_id,
            expected_layer_id=expected_node.layer_id,
            expected_parent_ids=expected_parent_ids,
            allowed_source_ids=allowed_source_ids | returned,
            allowed_output_fields=expected_node.allowed_output_fields,
            output_item_limits=dict(expected_node.output_item_limits),
        )
        payload_hash = _hash_json(payload)
        if payload_hash != result.payload_hash:
            raise ContextNetworkError("预计算节点 payload_hash 漂移")
        expected_prompt_hash = sha256(self.system_prompt.encode("utf-8")).hexdigest()
        saved_prompt_hash = getattr(
            result.invocation,
            "system_prompt_hash",
            None,
        )
        if saved_prompt_hash is not None and saved_prompt_hash != expected_prompt_hash:
            raise ContextNetworkError("预计算节点 system_prompt_hash 漂移")
        return NodeResult(
            node_id=result.node_id,
            layer_id=result.layer_id,
            parent_node_ids=result.parent_node_ids,
            payload=payload,
            payload_hash=payload_hash,
            invocation=result.invocation,
        )

    def _invoke_node(
        self,
        cfg: ProjectConfig,
        request: Mapping[str, Any],
        *,
        allowed_source_ids: set[str],
        expected_node: NodeContext,
        expected_parent_ids: tuple[str, ...],
    ) -> NodeResult:
        if isinstance(self.runtime, QoderJsonRuntime):
            invocation = self.runtime.invoke(
                cfg,
                request,
                system_prompt=self.system_prompt,
                role="workspace",
                payload_validator=lambda payload, returned_ids: validate_node_output(
                    payload,
                    expected_node_id=expected_node.node_id,
                    expected_layer_id=expected_node.layer_id,
                    expected_parent_ids=expected_parent_ids,
                    allowed_source_ids=(allowed_source_ids | set(map(str, returned_ids))),
                    allowed_output_fields=(expected_node.allowed_output_fields),
                    output_item_limits=dict(expected_node.output_item_limits),
                ),
            )
        else:
            invocation = self.runtime.invoke(
                cfg,
                request,
                system_prompt=self.system_prompt,
                role="workspace",
            )
        actual_tool_source_ids = set(
            map(
                str,
                getattr(
                    invocation,
                    "returned_source_document_ids",
                    tuple(),
                ),
            )
        )
        payload = validate_node_output(
            invocation.payload,
            expected_node_id=expected_node.node_id,
            expected_layer_id=expected_node.layer_id,
            expected_parent_ids=expected_parent_ids,
            allowed_source_ids=allowed_source_ids | actual_tool_source_ids,
            allowed_output_fields=expected_node.allowed_output_fields,
            output_item_limits=dict(expected_node.output_item_limits),
        )
        return NodeResult(
            node_id=expected_node.node_id,
            layer_id=expected_node.layer_id,
            parent_node_ids=expected_parent_ids,
            payload=payload,
            payload_hash=_hash_json(payload),
            invocation=invocation,
        )

    def _readout(
        self,
        cfg: ProjectConfig,
        *,
        bundle: ContextBundle,
        state: ContextNetworkState,
        layer_2: Sequence[NodeResult],
    ) -> ReportPlan:
        atom_types = (
            "evidence",
            "conflicts",
            "causal_edges",
            "causal_chains",
            "conclusions",
        )
        merged: dict[str, dict[str, dict[str, Any]]] = {atom_type: {} for atom_type in atom_types}
        alpha_texts: list[str] = []
        alpha_heads: list[dict[str, Any]] = []
        for result in layer_2:
            for atom_type in atom_types:
                for atom in result.payload[atom_type]:
                    fingerprint = _atom_fingerprint(atom_type, atom)
                    existing = merged[atom_type].get(fingerprint)
                    if existing is None:
                        existing = {
                            **dict(atom),
                            "stable_atom_id": (f"{atom_type}:{fingerprint[:16]}"),
                            "contributing_node_ids": [result.node_id],
                            "parent_node_ids": list(result.parent_node_ids),
                        }
                        merged[atom_type][fingerprint] = existing
                    elif result.node_id not in existing["contributing_node_ids"]:
                        existing["contributing_node_ids"].append(result.node_id)
                        existing["parent_node_ids"] = sorted(
                            set(existing["parent_node_ids"]) | set(result.parent_node_ids)
                        )
        membership = state.head_membership
        expected_node_ids = tuple(node.node_id for node in state.layer_2)
        by_node = {result.node_id: result for result in layer_2}
        if tuple(by_node) != expected_node_ids:
            raise ContextNetworkError("Layer2 readout 节点身份或顺序漂移")
        if str(cfg.get("network.execution.head_mode")) != "dense_vectorized_parallel_batch":
            raise ContextNetworkError("alpha/beta head 必须使用单批向量化并行")
        parallel_heads = int(cfg.get("network.execution.head_parallel_count"))
        if parallel_heads != len(membership):
            raise ContextNetworkError(
                "alpha/beta head 并行数必须等于四个固定 head"
            )
        alpha_texts.extend(
            _canonical_json(_semantic_behavior_payload(by_node[node_id].payload))
            for node_id in expected_node_ids
        )

        node_vectors = np.asarray(
            self.embedder.encode(cfg, alpha_texts),
            dtype=np.float64,
        )
        if node_vectors.ndim != 2 or node_vectors.shape[0] != len(expected_node_ids):
            raise ContextNetworkError("embedding provider 返回错误 shape")
        if not np.isfinite(node_vectors).all():
            raise ContextNetworkError("alpha embedding 含非有限值")
        head_vectors, head_weights = dense_beta_project(
            cfg,
            state,
            node_vectors,
        )
        for head_index, (head_id, node_ids) in enumerate(membership.items()):
            member_results = [by_node[node_id] for node_id in node_ids]
            alpha_heads.append(
                {
                    "head_id": head_id,
                    "node_ids": list(node_ids),
                    "parent_node_ids": sorted(
                        {parent_id for result in member_results for parent_id in result.parent_node_ids}
                    ),
                    "node_output_hashes": {result.node_id: result.payload_hash for result in member_results},
                    "node_weights": {
                        node_id: float(weight)
                        for node_id, weight in zip(
                            expected_node_ids,
                            head_weights[head_index],
                            strict=True,
                        )
                    },
                    "alpha_embedding": [
                        float(value) for value in head_vectors[head_index]
                    ],
                }
            )
        aggregate = head_vectors.mean(axis=0)
        unresolved = sorted({value for result in layer_2 for value in result.payload["unresolved_conflicts"]})
        plan_payload = {
            "schema_version": REPORT_PLAN_SCHEMA,
            "config_hash": cfg.config_hash,
            "checkpoint_context_hash": state.context_hash,
            "bundle_hash": bundle.bundle_hash,
            "target_asof": bundle.target_asof,
            "primary_topic_code": bundle.primary_topic_code,
            "secondary_topic_code": bundle.secondary_topic_code,
            **{atom_type: list(merged[atom_type].values()) for atom_type in atom_types},
            "unresolved_conflicts": unresolved,
            "alpha_heads": alpha_heads,
            "aggregate_embedding": [float(value) for value in aggregate],
            "beta_head_node_ids": [node.node_id for node in state.layer_2],
            "beta_head_ids": list(membership),
            "head_membership": {head_id: list(node_ids) for head_id, node_ids in membership.items()},
        }
        plan_hash = _hash_json(plan_payload)
        return ReportPlan(
            schema_version=REPORT_PLAN_SCHEMA,
            config_hash=cfg.config_hash,
            checkpoint_context_hash=state.context_hash,
            bundle_hash=bundle.bundle_hash,
            target_asof=bundle.target_asof,
            primary_topic_code=bundle.primary_topic_code,
            secondary_topic_code=bundle.secondary_topic_code,
            evidence=tuple(plan_payload["evidence"]),
            conflicts=tuple(plan_payload["conflicts"]),
            causal_edges=tuple(plan_payload["causal_edges"]),
            causal_chains=tuple(plan_payload["causal_chains"]),
            conclusions=tuple(plan_payload["conclusions"]),
            unresolved_conflicts=tuple(unresolved),
            alpha_heads=tuple(alpha_heads),
            aggregate_embedding=tuple(float(value) for value in aggregate),
            beta_head_node_ids=tuple(plan_payload["beta_head_node_ids"]),
            plan_hash=plan_hash,
            beta_head_ids=tuple(plan_payload["beta_head_ids"]),
            head_membership=tuple((head_id, tuple(node_ids)) for head_id, node_ids in membership.items()),
        )


def dense_beta_project(
    cfg: ProjectConfig,
    state: ContextNetworkState,
    node_vectors: Sequence[Sequence[float]] | np.ndarray,
    *,
    active_node_indices: Sequence[int] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """以冻结 β 原型对八节点做相对亲和度与 β 残差稠密投影。

    返回 `(alpha_vectors[4,d], weights[4,8])`。消融时未激活节点的权重为零，
    其余节点重新执行中心化、标准化与归一化；因此每次消融仍保持四头同时读取
    所有剩余节点。任何 head 的相对亲和度尺度退化都 fail closed。
    """

    nodes = np.asarray(node_vectors, dtype=np.float64)
    expected_nodes = int(cfg.get("network.nodes_per_layer"))
    expected_heads = int(cfg.get("network.beta_head_count"))
    if (
        nodes.ndim != 2
        or nodes.shape[0] != expected_nodes
        or nodes.shape[1] == 0
        or not np.isfinite(nodes).all()
    ):
        raise ContextNetworkError("dense beta node vectors 必须是有限 8×d 矩阵")
    beta = np.asarray(state.beta_prototypes, dtype=np.float64)
    if beta.shape != (expected_heads, nodes.shape[1]) or not np.isfinite(beta).all():
        raise ContextNetworkError("dense beta prototypes 与节点向量维度不匹配")
    node_norms = np.linalg.norm(nodes, axis=1, keepdims=True)
    beta_norms = np.linalg.norm(beta, axis=1, keepdims=True)
    if np.any(node_norms <= 1e-12) or np.any(beta_norms <= 1e-12):
        raise ContextNetworkError("dense beta 投影输入含零向量")
    nodes = nodes / node_norms
    beta = beta / beta_norms
    active = (
        tuple(range(expected_nodes))
        if active_node_indices is None
        else tuple(int(index) for index in active_node_indices)
    )
    if (
        not active
        or len(set(active)) != len(active)
        or any(index < 0 or index >= expected_nodes for index in active)
    ):
        raise ContextNetworkError("dense beta active_node_indices 非法")
    temperature = float(cfg.get("network.beta_projection.temperature"))
    if not np.isfinite(temperature) or temperature <= 0:
        raise ContextNetworkError("dense beta temperature 必须为正有限数")
    active_nodes = nodes[list(active)]
    affinities = beta @ active_nodes.T
    relative_affinities = affinities - affinities.mean(axis=0, keepdims=True)
    row_means = relative_affinities.mean(axis=1, keepdims=True)
    row_scales = relative_affinities.std(axis=1, keepdims=True, ddof=0)
    numerical_floor = np.finfo(np.float64).eps * max(1, len(active))
    if (
        np.any(row_scales <= numerical_floor)
        or not np.isfinite(relative_affinities).all()
        or not np.isfinite(row_scales).all()
    ):
        raise ContextNetworkError("dense beta 相对亲和度标准化退化")
    logits = ((relative_affinities - row_means) / row_scales) / temperature
    logits = logits - logits.max(axis=1, keepdims=True)
    partial_weights = np.exp(logits)
    denominators = partial_weights.sum(axis=1, keepdims=True)
    if np.any(denominators <= 0) or not np.isfinite(partial_weights).all():
        raise ContextNetworkError("dense beta softmax 退化")
    partial_weights = partial_weights / denominators
    residual_scale = float(cfg.get("network.beta_projection.beta_residual_scale"))
    if not np.isfinite(residual_scale) or residual_scale != 1.0:
        raise ContextNetworkError("dense beta 残差系数必须固定为1")
    alpha = residual_scale * beta + partial_weights @ active_nodes
    alpha_norms = np.linalg.norm(alpha, axis=1, keepdims=True)
    if np.any(alpha_norms <= 1e-12) or not np.isfinite(alpha).all():
        raise ContextNetworkError("dense beta alpha 向量退化")
    alpha = alpha / alpha_norms
    weights = np.zeros((expected_heads, expected_nodes), dtype=np.float64)
    weights[:, list(active)] = partial_weights
    return alpha, weights


def _semantic_atom_payload(atom: Mapping[str, Any]) -> dict[str, Any]:
    """只保留任务语义；身份、引用和置信度由独立硬门审计。"""

    return {key: value for key, value in atom.items() if key not in {"atom_id", "confidence", "source_document_ids"}}


def _semantic_behavior_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    atom_types = (
        "evidence",
        "conflicts",
        "causal_edges",
        "causal_chains",
        "conclusions",
    )
    return {
        **{atom_type: [_semantic_atom_payload(atom) for atom in payload[atom_type]] for atom_type in atom_types},
        "unresolved_conflicts": list(payload["unresolved_conflicts"]),
    }


def _validate_state(cfg: ProjectConfig, state: ContextNetworkState) -> None:
    if state.config_hash != cfg.config_hash:
        raise ContextNetworkError("Context state config_hash 不一致")
    if len(state.layer_1) != 8 or len(state.layer_2) != 8:
        raise ContextNetworkError("Context state 必须固定 2×8")
    expected_l1 = [f"layer1_node{index:02d}" for index in range(1, 9)]
    expected_l2 = [f"layer2_node{index:02d}" for index in range(1, 9)]
    if [node.node_id for node in state.layer_1] != expected_l1:
        raise ContextNetworkError("Layer 1 node identity 漂移")
    if [node.node_id for node in state.layer_2] != expected_l2:
        raise ContextNetworkError("Layer 2 node identity 漂移")
    expected_operators = tuple(
        str(item["operator_id"])
        for item in cfg.get("initializer.universal_operator_basis.operators")
    )
    if (
        tuple(node.operator_id for node in state.layer_1) != expected_operators
        or tuple(node.operator_id for node in state.layer_2) != expected_operators
    ):
        raise ContextNetworkError("通用算子身份或顺序漂移")
    for left, right in zip(state.layer_1, state.layer_2, strict=True):
        if (
            left.operator_id != right.operator_id
            or left.prototype_context != right.prototype_context
            or left.allowed_output_fields != right.allowed_output_fields
        ):
            raise ContextNetworkError("Layer1/Layer2 对应算子核心必须逐字一致")
    expected_membership = {
        str(head_id): tuple(map(str, node_ids))
        for head_id, node_ids in cfg.get("network.layer_2_head_membership").items()
    }
    expected_dense_ids = tuple(expected_l2)
    if (
        state.head_membership != expected_membership
        or any(node_ids != expected_dense_ids for node_ids in expected_membership.values())
    ):
        raise ContextNetworkError("四个 beta head 必须稠密读取全部八个 Layer2 节点")


def _string(value: Any, field: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ContextNetworkError(f"{field} 必须是非空字符串")
    return value


def _string_list(
    value: Any,
    field: str,
    *,
    allow_empty: bool = True,
) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        item_types = sorted({type(item).__name__ for item in value}) if isinstance(value, list) else []
        raise ContextNetworkError(f"{field} 必须是字符串数组; actual={type(value).__name__}; item_types={item_types}")
    if not allow_empty and not value:
        raise ContextNetworkError(f"{field} 不得为空")
    return list(value)


def _confidence(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContextNetworkError(f"{field} 必须是数值")
    result = float(value)
    if not 0.0 <= result <= 1.0:
        raise ContextNetworkError(f"{field} 必须在 [0,1]")
    return result


def validate_node_output(
    value: Mapping[str, Any],
    *,
    expected_node_id: str,
    expected_layer_id: int,
    expected_parent_ids: Sequence[str],
    allowed_source_ids: set[str],
    allowed_output_fields: Sequence[str] | None = None,
    output_item_limits: Mapping[str, int] | None = None,
) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ContextNetworkError("node output 必须是对象")
    top_fields = {
        "schema_version",
        "node_id",
        "layer_id",
        "parent_node_ids",
        "evidence",
        "conflicts",
        "causal_edges",
        "causal_chains",
        "conclusions",
        "unresolved_conflicts",
    }
    if set(value) != top_fields:
        raise ContextNetworkError("node output 顶层字段不匹配")
    if value["schema_version"] != NODE_OUTPUT_SCHEMA:
        raise ContextNetworkError("node output schema_version 非法")
    if value["node_id"] != expected_node_id:
        raise ContextNetworkError("node output node_id 不匹配")
    if value["layer_id"] != expected_layer_id:
        raise ContextNetworkError("node output layer_id 不匹配")
    parents = _string_list(value["parent_node_ids"], "parent_node_ids")
    if parents != list(expected_parent_ids):
        raise ContextNetworkError("node output parent_node_ids 不匹配")
    allowed_arrays = set(OUTPUT_ARRAY_FIELDS) if allowed_output_fields is None else set(map(str, allowed_output_fields))
    if (
        not allowed_arrays
        or not allowed_arrays.issubset(OUTPUT_ARRAY_FIELDS)
        or len(allowed_arrays) != len(tuple(allowed_output_fields or OUTPUT_ARRAY_FIELDS))
    ):
        raise ContextNetworkError("allowed_output_fields 非法")
    limits = dict(output_item_limits or {})
    if not set(limits).issubset(allowed_arrays) or any(
        isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0 for limit in limits.values()
    ):
        raise ContextNetworkError("output_item_limits 非法")
    specs = {
        "evidence": {
            "atom_id",
            "claim",
            "source_document_ids",
            "confidence",
        },
        "conflicts": {
            "atom_id",
            "force_a",
            "force_b",
            "binding_constraint",
            "dominant_force",
            "transmission_path",
            "horizon",
            "reversal_signals",
            "source_document_ids",
            "confidence",
        },
        "causal_edges": {
            "atom_id",
            "source_node",
            "relation",
            "target_node",
            "conditions",
            "failure_conditions",
            "source_document_ids",
            "confidence",
        },
        "causal_chains": {
            "atom_id",
            "chain",
            "conditions",
            "failure_conditions",
            "source_document_ids",
            "confidence",
        },
        "conclusions": {
            "atom_id",
            "claim",
            "horizon",
            "source_document_ids",
            "confidence",
        },
    }
    seen_ids: set[str] = set()
    normalized: dict[str, Any] = {
        "schema_version": NODE_OUTPUT_SCHEMA,
        "node_id": expected_node_id,
        "layer_id": expected_layer_id,
        "parent_node_ids": parents,
    }
    for atom_type, fields in specs.items():
        items = value[atom_type]
        if not isinstance(items, list):
            raise ContextNetworkError(f"{atom_type} 必须是数组")
        if atom_type not in allowed_arrays and items:
            raise ContextNetworkError(f"{atom_type} 不在当前节点 allowed_output_fields，必须为空")
        if atom_type in limits and len(items) > limits[atom_type]:
            raise ContextNetworkError(
                f"{atom_type} 超过 output_item_limits: actual={len(items)}, limit={limits[atom_type]}"
            )
        checked: list[dict[str, Any]] = []
        for position, item in enumerate(items):
            if not isinstance(item, Mapping) or set(item) != fields:
                raise ContextNetworkError(f"{atom_type}[{position}] 字段不匹配")
            atom = dict(item)
            atom_id = _string(atom["atom_id"], f"{atom_type}.atom_id")
            if atom_id in seen_ids:
                raise ContextNetworkError(f"atom_id 重复: {atom_id}")
            seen_ids.add(atom_id)
            source_ids = _string_list(
                atom["source_document_ids"],
                f"{atom_type}.source_document_ids",
                allow_empty=False,
            )
            unknown = set(source_ids) - allowed_source_ids
            if unknown:
                raise ContextNetworkError(f"{atom_type} 引用了不可见 document_id: {sorted(unknown)}")
            atom["source_document_ids"] = source_ids
            atom["confidence"] = _confidence(
                atom["confidence"],
                f"{atom_type}.confidence",
            )
            for key in fields - {
                "atom_id",
                "source_document_ids",
                "confidence",
                "reversal_signals",
                "conditions",
                "failure_conditions",
            }:
                atom[key] = _string(atom[key], f"{atom_type}.{key}")
            for key in (
                "reversal_signals",
                "conditions",
                "failure_conditions",
            ):
                if key in atom:
                    atom[key] = _string_list(atom[key], f"{atom_type}.{key}")
            checked.append(atom)
        normalized[atom_type] = checked
    unresolved = _string_list(
        value["unresolved_conflicts"],
        "unresolved_conflicts",
    )
    if "unresolved_conflicts" not in allowed_arrays and unresolved:
        raise ContextNetworkError("unresolved_conflicts 不在当前节点 allowed_output_fields，必须为空")
    if "unresolved_conflicts" in limits and len(unresolved) > limits["unresolved_conflicts"]:
        raise ContextNetworkError(
            "unresolved_conflicts 超过 output_item_limits: "
            f"actual={len(unresolved)}, "
            f"limit={limits['unresolved_conflicts']}"
        )
    normalized["unresolved_conflicts"] = unresolved
    return normalized


def _atom_fingerprint(
    atom_type: str,
    atom: Mapping[str, Any],
) -> str:
    content = {key: value for key, value in atom.items() if key not in {"atom_id", "confidence"}}

    return _hash_json(
        {
            "type": atom_type,
            "content": _normalize_fingerprint_value(content),
        }
    )


def _semantic_atom_fingerprint(
    atom_type: str,
    atom: Mapping[str, Any],
) -> str:
    return _hash_json(
        {
            "type": atom_type,
            "content": _normalize_fingerprint_value(_semantic_atom_payload(atom)),
        }
    )


def _normalize_fingerprint_value(value: Any) -> Any:
    if isinstance(value, str):
        return _normalize_atom_text(value)
    if isinstance(value, list):
        return sorted(_normalize_fingerprint_value(item) for item in value)
    if isinstance(value, Mapping):
        return {key: _normalize_fingerprint_value(child) for key, child in sorted(value.items())}
    return value

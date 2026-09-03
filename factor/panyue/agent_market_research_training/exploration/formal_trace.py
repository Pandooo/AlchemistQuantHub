"""正式 Fold 的样本级 2×8 节点 Trace 与节点粒度中继。"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from quant_core.data.adapter.cache_writer import CacheWriter

from .config import ConfigBound, ProjectConfig
from .context_bundle import ContextBundle
from .context_network import ContextNetwork, NodeResult
from .formal_corpus import FormalCorpus, FormalSample
from .formal_specialization import (
    _bundle_from_payload,
    _bundle_payload,
    _hash_json,
    _load_node_resume,
    _node_from_payload,
    _node_payload,
    _save_node_resume,
)
from .initializer import ContextNetworkState

FORMAL_TRACE_SCHEMA = "formal_sample_node_trace.v1.5"
FORMAL_TRACE_CACHE_NAME = "market_research_training_v1_6_traces"


class FormalTraceError(RuntimeError):
    """样本 Trace 的身份、哈希、节点或 bundle 合同失败。"""


def _atomic_json(path: Path, value: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def _safe_component(value: str) -> str:
    result = "".join(
        character if character.isalnum() or character in {"-", "_", "="} else "_"
        for character in str(value)
    )
    if not result or result in {".", ".."}:
        raise FormalTraceError("Trace 路径身份不得为空")
    return result


def _bundle_content_hash(bundle: ContextBundle) -> str:
    """比较完整 canonical payload，忽略 JSON 往返的 tuple/list 表示差异。"""

    return _hash_json(_bundle_payload(bundle))


@dataclass(frozen=True)
class FormalNodeTrace:
    stage: str
    batch_id: str
    candidate_id: str
    repeat: int
    sample: FormalSample
    bundle: ContextBundle
    context_hash: str
    layer_1: tuple[NodeResult, ...]
    layer_2: tuple[NodeResult, ...]
    trace_hash: str


class FormalTraceRunner(ConfigBound):
    """同一身份重复调用只补跑缺失节点，不重放成功的外部调用。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        network: ContextNetwork,
        corpus: FormalCorpus,
        output_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.network = network
        self.corpus = corpus
        self.writer = CacheWriter(
            "panyue",
            "agent",
            FORMAL_TRACE_CACHE_NAME,
            root=output_root,
        )

    def run(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        sample: FormalSample,
        stage: str,
        batch_id: str,
        candidate_id: str = "current",
        repeat: int = 0,
        baseline_state: ContextNetworkState | None = None,
        baseline_trace: FormalNodeTrace | None = None,
    ) -> FormalNodeTrace:
        self.require_config(cfg)
        if sample.split not in {
            "train",
            "early_stop_validation",
            "historical_test",
            "sealed_validation",
        }:
            raise FormalTraceError("formal sample split 非法")
        if repeat < 0:
            raise FormalTraceError("repeat 不得为负")
        if state.dataset_hash != self.corpus.dataset_hash:
            raise FormalTraceError("state 与 formal corpus dataset_hash 不一致")
        bundle = self.corpus.build_bundle(cfg, sample=sample)
        changed_node_ids = self._changed_node_ids(
            state=state,
            baseline_state=baseline_state,
            baseline_trace=baseline_trace,
            sample=sample,
            bundle=bundle,
        )
        baseline_trace_hash = (
            baseline_trace.trace_hash if baseline_trace is not None else None
        )
        system_prompt_hash = sha256(
            self.network.system_prompt.encode("utf-8")
        ).hexdigest()
        root = self._trace_root(
            cfg,
            state=state,
            sample=sample,
            stage=stage,
            batch_id=batch_id,
            candidate_id=candidate_id,
            repeat=repeat,
        )
        trace_path = root / "trace.json"
        if trace_path.is_file():
            return self._load_trace(
                trace_path,
                cfg=cfg,
                state=state,
                sample=sample,
                stage=stage,
                batch_id=batch_id,
                candidate_id=candidate_id,
                repeat=repeat,
                bundle=bundle,
                system_prompt_hash=system_prompt_hash,
                baseline_trace_hash=baseline_trace_hash,
                changed_node_ids=changed_node_ids,
            )

        node_root = root / "node_resume"
        layer_1_resume = _load_node_resume(
            node_root,
            cfg=cfg,
            state=state,
            bundle=bundle,
            probe_id=sample.document_id,
            repeat=repeat,
            layer_id=1,
            node_ids=[node.node_id for node in state.layer_1],
            parent_payload_hash=_hash_json([]),
            system_prompt_hash=system_prompt_hash,
            node_prompt_hashes=state.prompt_hashes,
        )
        precomputed_layer_1 = list(layer_1_resume)
        precomputed_layer_2: list[NodeResult] = []
        changed_l1: set[str] = set()
        changed_l2: set[str] = set()
        if baseline_trace is not None:
            changed_l1 = {
                node_id for node_id in changed_node_ids if node_id.startswith("layer1_")
            }
            changed_l2 = {
                node_id for node_id in changed_node_ids if node_id.startswith("layer2_")
            }
            resumed_l1_ids = {result.node_id for result in precomputed_layer_1}
            precomputed_layer_1.extend(
                result
                for result in baseline_trace.layer_1
                if result.node_id not in changed_l1
                and result.node_id not in resumed_l1_ids
            )
        by_l1_id = {result.node_id: result for result in precomputed_layer_1}
        precomputed_layer_1 = [
            by_l1_id[node.node_id]
            for node in state.layer_1
            if node.node_id in by_l1_id
        ]
        if len(precomputed_layer_1) == len(state.layer_1):
            precomputed_layer_2.extend(
                _load_node_resume(
                    node_root,
                    cfg=cfg,
                    state=state,
                    bundle=bundle,
                    probe_id=sample.document_id,
                    repeat=repeat,
                    layer_id=2,
                    node_ids=[node.node_id for node in state.layer_2],
                    parent_payload_hash=_hash_json(
                        [result.payload for result in precomputed_layer_1]
                    ),
                    system_prompt_hash=system_prompt_hash,
                    node_prompt_hashes=state.prompt_hashes,
                )
            )
        if baseline_trace is not None:
            if not changed_l1:
                resumed_l2_ids = {result.node_id for result in precomputed_layer_2}
                precomputed_layer_2.extend(
                    result
                    for result in baseline_trace.layer_2
                    if result.node_id not in changed_l2
                    and result.node_id not in resumed_l2_ids
                )

        def save_node(result: NodeResult, parent_payload_hash: str) -> None:
            _save_node_resume(
                node_root,
                cfg=cfg,
                state=state,
                bundle=bundle,
                probe_id=sample.document_id,
                repeat=repeat,
                result=result,
                parent_payload_hash=parent_payload_hash,
                system_prompt_hash=system_prompt_hash,
                node_prompt_hashes=state.prompt_hashes,
            )

        layer_1, layer_2 = self.network.run_nodes(
            cfg,
            bundle=bundle,
            state=state,
            precomputed_layer_1=tuple(precomputed_layer_1),
            precomputed_layer_2=tuple(precomputed_layer_2),
            on_node_result=save_node,
            attempt_ledger_root=node_root / "attempt_ledger",
        )
        core = self._trace_core(
            cfg=cfg,
            state=state,
            sample=sample,
            stage=stage,
            batch_id=batch_id,
            candidate_id=candidate_id,
            repeat=repeat,
            bundle=bundle,
            system_prompt_hash=system_prompt_hash,
            node_prompt_hashes=state.prompt_hashes,
            layer_1=layer_1,
            layer_2=layer_2,
            baseline_trace_hash=baseline_trace_hash,
            changed_node_ids=changed_node_ids,
        )
        trace_hash = _hash_json(core)
        _atomic_json(trace_path, {**core, "trace_hash": trace_hash})
        return FormalNodeTrace(
            stage=stage,
            batch_id=batch_id,
            candidate_id=candidate_id,
            repeat=repeat,
            sample=sample,
            bundle=bundle,
            context_hash=state.context_hash,
            layer_1=layer_1,
            layer_2=layer_2,
            trace_hash=trace_hash,
        )

    def _trace_root(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        sample: FormalSample,
        stage: str,
        batch_id: str,
        candidate_id: str,
        repeat: int,
    ) -> Path:
        return (
            self.writer.root
            / cfg.config_hash
            / state.dataset_hash
            / _safe_component(stage)
            / _safe_component(batch_id)
            / state.context_hash
            / _safe_component(candidate_id)
            / _safe_component(sample.document_id)
            / f"repeat_{repeat:02d}"
        )

    @staticmethod
    def _trace_core(
        *,
        cfg: ProjectConfig,
        state: ContextNetworkState,
        sample: FormalSample,
        stage: str,
        batch_id: str,
        candidate_id: str,
        repeat: int,
        bundle: ContextBundle,
        system_prompt_hash: str,
        node_prompt_hashes: dict[str, str],
        layer_1: Sequence[NodeResult],
        layer_2: Sequence[NodeResult],
        baseline_trace_hash: str | None,
        changed_node_ids: Sequence[str],
    ) -> dict[str, object]:
        return {
            "schema_version": FORMAL_TRACE_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "context_hash": state.context_hash,
            "stage": stage,
            "batch_id": batch_id,
            "candidate_id": candidate_id,
            "repeat": repeat,
            "sample": {
                "document_id": sample.document_id,
                "publish_ts": sample.publish_ts,
                "primary_topic_code": sample.primary_topic_code,
                "secondary_topic_code": sample.secondary_topic_code,
                "split": sample.split,
            },
            "bundle": _bundle_payload(bundle),
            "bundle_hash": bundle.bundle_hash,
            "system_prompt_hash": system_prompt_hash,
            "node_prompt_hashes": dict(node_prompt_hashes),
            "baseline_trace_hash": baseline_trace_hash,
            "changed_node_ids": list(changed_node_ids),
            "layer_1": [_node_payload(result) for result in layer_1],
            "layer_2": [_node_payload(result) for result in layer_2],
        }

    def _load_trace(
        self,
        path: Path,
        *,
        cfg: ProjectConfig,
        state: ContextNetworkState,
        sample: FormalSample,
        stage: str,
        batch_id: str,
        candidate_id: str,
        repeat: int,
        bundle: ContextBundle,
        system_prompt_hash: str,
        baseline_trace_hash: str | None,
        changed_node_ids: Sequence[str],
    ) -> FormalNodeTrace:
        saved = json.loads(path.read_text(encoding="utf-8"))
        trace_hash = str(saved.pop("trace_hash", ""))
        if trace_hash != _hash_json(saved):
            raise FormalTraceError("formal sample trace_hash 不一致")
        expected = {
            "schema_version": FORMAL_TRACE_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "context_hash": state.context_hash,
            "stage": stage,
            "batch_id": batch_id,
            "candidate_id": candidate_id,
            "repeat": repeat,
            "bundle_hash": bundle.bundle_hash,
            "system_prompt_hash": system_prompt_hash,
            "node_prompt_hashes": state.prompt_hashes,
            "baseline_trace_hash": baseline_trace_hash,
            "changed_node_ids": list(changed_node_ids),
        }
        actual = {key: saved.get(key) for key in expected}
        if actual != expected:
            raise FormalTraceError("formal sample trace 身份漂移")
        sample_identity = saved.get("sample")
        if not isinstance(sample_identity, dict) or sample_identity != {
            "document_id": sample.document_id,
            "publish_ts": sample.publish_ts,
            "primary_topic_code": sample.primary_topic_code,
            "secondary_topic_code": sample.secondary_topic_code,
            "split": sample.split,
        }:
            raise FormalTraceError("formal sample trace 样本身份漂移")
        saved_bundle = _bundle_from_payload(saved["bundle"])
        if _bundle_content_hash(saved_bundle) != _bundle_content_hash(bundle):
            raise FormalTraceError("formal sample trace bundle 内容漂移")
        layer_1 = tuple(_node_from_payload(value) for value in saved["layer_1"])
        layer_2 = tuple(_node_from_payload(value) for value in saved["layer_2"])
        # 复用 ContextNetwork 自身的 schema/source/prompt 验证器；不信任缓存 JSON。
        validated_l1, validated_l2 = self.network.run_nodes(
            cfg,
            bundle=bundle,
            state=state,
            precomputed_layer_1=layer_1,
            precomputed_layer_2=layer_2,
        )
        return FormalNodeTrace(
            stage=stage,
            batch_id=batch_id,
            candidate_id=candidate_id,
            repeat=repeat,
            sample=sample,
            bundle=bundle,
            context_hash=state.context_hash,
            layer_1=validated_l1,
            layer_2=validated_l2,
            trace_hash=trace_hash,
        )

    @staticmethod
    def _changed_node_ids(
        *,
        state: ContextNetworkState,
        baseline_state: ContextNetworkState | None,
        baseline_trace: FormalNodeTrace | None,
        sample: FormalSample,
        bundle: ContextBundle,
    ) -> tuple[str, ...]:
        if (baseline_state is None) != (baseline_trace is None):
            raise FormalTraceError("baseline_state/trace 必须同时提供")
        if baseline_state is None or baseline_trace is None:
            return tuple()
        if baseline_state.dataset_hash != state.dataset_hash:
            raise FormalTraceError("baseline/candidate dataset_hash 不一致")
        if baseline_trace.context_hash != baseline_state.context_hash:
            raise FormalTraceError("baseline trace/state context_hash 不一致")
        if baseline_trace.sample.document_id != sample.document_id:
            raise FormalTraceError("baseline trace 指向其他样本")
        if _bundle_content_hash(
            baseline_trace.bundle
        ) != _bundle_content_hash(bundle):
            raise FormalTraceError("baseline/candidate ContextBundle 不一致")
        baseline_nodes = {node.node_id: node for node in baseline_state.nodes}
        candidate_nodes = {node.node_id: node for node in state.nodes}
        if set(baseline_nodes) != set(candidate_nodes):
            raise FormalTraceError("baseline/candidate 节点拓扑不一致")
        changed = tuple(
            sorted(
                node_id
                for node_id in candidate_nodes
                if candidate_nodes[node_id].trainable_context
                != baseline_nodes[node_id].trainable_context
            )
        )
        if not changed:
            raise FormalTraceError("candidate 与 baseline Prompt 完全相同")
        return changed

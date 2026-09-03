"""v4 模型 activation 协议与可复现 deterministic fixture runtime。"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from quant_core.runtime import resolve_cache_dir

from .config import V4ConfigBound, V4ProjectConfig
from .contracts import V4Invocation, V4InvocationCoverage, V4SkillBundle

if TYPE_CHECKING:
    from .tensor import V4TensorTool


class V4RuntimeError(RuntimeError):
    """模型调用或响应协议失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def v4_ledger_protocol_hash() -> str:
    """成功 activation ledger wrapper 的代码协议身份。"""

    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def invocation_logical_session_id(
    request: Mapping[str, Any],
    *,
    call_id: str,
    node_id: str,
    model_role: str,
) -> str:
    """把按 Topic 拆开的物理 activation 还原成 SPEC 定义的逻辑 session。"""

    schema = str(request.get("schema_version") or "")
    window_id = str(request.get("window_id") or "")
    if schema == "alpha_activation_request.v4":
        identity = {
            "schema_version": schema,
            "window_id": window_id,
            "pass_kind": str(request.get("pass_kind") or ""),
            "node_id": node_id,
            "bundle_hash": str(request.get("bundle_hash") or ""),
        }
        return _hash_json(identity)
    if schema == "alpha_evaluator_request.v4":
        evaluator_id = str(request.get("evaluator_id") or node_id)
        context = request.get("logical_session_context")
        if not isinstance(context, Mapping):
            raise V4RuntimeError("Alpha evaluator 缺 logical_session_context")
        identity = {
            "schema_version": schema,
            "window_id": window_id,
            "evaluator_id": evaluator_id,
            "head_node_id": str(request.get("head_node_id") or ""),
            "context": dict(context),
        }
        return _hash_json(identity)
    return _hash_json(
        {
            "call_id": call_id,
            "node_id": node_id,
            "model_role": model_role,
            "request": dict(request),
        }
    )


def invocation_topic_shards(request: Mapping[str, Any]) -> int:
    """计算一次 activation 实际处理的 Topic shard 数，不把重试重复计数。"""

    topic_inputs = request.get("topic_inputs")
    if isinstance(topic_inputs, list):
        return len(topic_inputs)
    evaluated_topics = request.get("evaluated_topics")
    if isinstance(evaluated_topics, list):
        return len(evaluated_topics)
    if str(request.get("topic_code") or "").strip():
        return 1
    atoms = request.get("atoms")
    if isinstance(atoms, list):
        return len(
            {
                str(item.get("topic_code") or "").strip()
                for item in atoms
                if isinstance(item, Mapping) and str(item.get("topic_code") or "").strip()
            }
        )
    return 0


def invocation_coverage_from_events(
    events: Sequence[Mapping[str, Any]],
) -> V4InvocationCoverage:
    """把 TensorTool 的逐次访问事件压成可写入节点 ledger 的 coverage。"""

    tool_counts: Counter[str] = Counter()
    topic_codes: set[str] = set()
    returned_document_ids: set[str] = set()
    content_document_ids: set[str] = set()
    cell_keys: set[str] = set()
    for event in events:
        tool = str(event.get("tool") or "").strip()
        if tool:
            tool_counts[tool] += 1
        topic_codes.update(str(value) for value in event.get("topic_codes", ()) if str(value).strip())
        returned_document_ids.update(
            str(value) for value in event.get("returned_document_ids", ()) if str(value).strip()
        )
        content_document_ids.update(str(value) for value in event.get("content_document_ids", ()) if str(value).strip())
        cell_keys.update(str(value) for value in event.get("cell_keys", ()) if str(value).strip())
    core = {
        "event_count": len(events),
        "tool_counts": [list(item) for item in sorted(tool_counts.items())],
        "topic_codes": sorted(topic_codes),
        "returned_document_ids": sorted(returned_document_ids),
        "content_document_ids": sorted(content_document_ids),
        "cell_keys": sorted(cell_keys),
    }
    return V4InvocationCoverage(
        event_count=int(core["event_count"]),
        tool_counts=tuple((str(key), int(value)) for key, value in core["tool_counts"]),
        topic_codes=tuple(map(str, core["topic_codes"])),
        returned_document_ids=tuple(map(str, core["returned_document_ids"])),
        content_document_ids=tuple(map(str, core["content_document_ids"])),
        cell_keys=tuple(map(str, core["cell_keys"])),
        coverage_hash=_hash_json(core),
    )


def invocation_coverage_from_payload(value: Mapping[str, Any]) -> V4InvocationCoverage:
    coverage = V4InvocationCoverage(
        event_count=int(value.get("event_count", 0)),
        tool_counts=tuple((str(item[0]), int(item[1])) for item in value.get("tool_counts", ())),
        topic_codes=tuple(map(str, value.get("topic_codes", ()))),
        returned_document_ids=tuple(map(str, value.get("returned_document_ids", ()))),
        content_document_ids=tuple(map(str, value.get("content_document_ids", ()))),
        cell_keys=tuple(map(str, value.get("cell_keys", ()))),
        coverage_hash=str(value.get("coverage_hash") or ""),
    )
    expected = invocation_coverage_from_events(
        tuple(
            {
                "tool": tool,
            }
            for tool, count in coverage.tool_counts
            for _ in range(count)
        )
    )
    core = {
        "event_count": coverage.event_count,
        "tool_counts": [list(item) for item in coverage.tool_counts],
        "topic_codes": list(coverage.topic_codes),
        "returned_document_ids": list(coverage.returned_document_ids),
        "content_document_ids": list(coverage.content_document_ids),
        "cell_keys": list(coverage.cell_keys),
    }
    if coverage.coverage_hash != _hash_json(core):
        raise V4RuntimeError("activation coverage hash 漂移")
    if expected.event_count != coverage.event_count:
        raise V4RuntimeError("activation coverage event/tool count 不一致")
    return coverage


class V4ModelRuntime(Protocol):
    def protocol_hash(self, cfg: V4ProjectConfig) -> str: ...

    def register_tensor_tool(
        self,
        cfg: V4ProjectConfig,
        tensor_tool: V4TensorTool,
    ) -> str: ...

    def invoke(
        self,
        cfg: V4ProjectConfig,
        request: Mapping[str, Any],
        *,
        call_id: str,
        node_id: str,
        model_role: str,
        bundle: V4SkillBundle | None,
    ) -> V4Invocation: ...


class V4DeterministicFixtureRuntime:
    """不冒充真实语义能力，只验证全链 shape、隔离、resume 与原子门。"""

    def __init__(self, cfg: V4ProjectConfig) -> None:
        self._config_hash = cfg.config_hash
        self._cache: dict[str, V4Invocation] = {}
        self._lock = threading.Lock()
        self.physical_calls = 0
        self.requests: list[dict[str, Any]] = []

    def protocol_hash(self, cfg: V4ProjectConfig) -> str:
        cfg.require_same(cfg)
        if cfg.config_hash != self._config_hash:
            raise V4RuntimeError("fixture runtime config identity 漂移")
        return _hash_json(
            {
                "schema_version": "v4_deterministic_fixture_runtime.v1",
                "config_hash": cfg.config_hash,
                "runtime_source_hash": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            }
        )

    def register_tensor_tool(
        self,
        cfg: V4ProjectConfig,
        tensor_tool: V4TensorTool,
    ) -> str:
        cfg.require_same(cfg)
        snapshot = tensor_tool.workspace_snapshot(cfg)
        return str(snapshot["snapshot_hash"])

    def invoke(
        self,
        cfg: V4ProjectConfig,
        request: Mapping[str, Any],
        *,
        call_id: str,
        node_id: str,
        model_role: str,
        bundle: V4SkillBundle | None,
    ) -> V4Invocation:
        cfg.require_same(cfg)
        if cfg.config_hash != self._config_hash:
            raise V4RuntimeError("fixture runtime config identity 漂移")
        request_payload = dict(request)
        identity = _hash_json(
            {
                "config_hash": cfg.config_hash,
                "call_id": call_id,
                "node_id": node_id,
                "model_role": model_role,
                "bundle_hash": bundle.bundle_hash if bundle else None,
                "request": request_payload,
            }
        )
        with self._lock:
            self.requests.append(request_payload)
            cached = self._cache.get(identity)
            if cached is not None:
                return replace(
                    cached,
                    cache_hit=True,
                    physical_turns=0,
                    tool_calls=0,
                    topic_shards=0,
                    retry_attempts=0,
                    input_tokens=0,
                    output_tokens=0,
                )
            self.physical_calls += 1
        payload = self._payload(
            cfg,
            request_payload,
            node_id=node_id,
            model_role=model_role,
            bundle=bundle,
        )
        invocation = V4Invocation(
            call_id=call_id,
            node_id=node_id,
            model_role=model_role,
            payload=payload,
            request_hash=_hash_json(request_payload),
            response_hash=_hash_json(payload),
            cache_hit=False,
            physical_turns=1,
            tool_calls=1 if model_role == "workflow" else 0,
            logical_session_id=invocation_logical_session_id(
                request_payload,
                call_id=call_id,
                node_id=node_id,
                model_role=model_role,
            ),
            topic_shards=invocation_topic_shards(request_payload),
            coverage=invocation_coverage_from_events(()),
        )
        with self._lock:
            self._cache[identity] = invocation
        return invocation

    def _payload(
        self,
        cfg: V4ProjectConfig,
        request: dict[str, Any],
        *,
        node_id: str,
        model_role: str,
        bundle: V4SkillBundle | None,
    ) -> dict[str, Any]:
        cfg.require_same(cfg)
        schema = str(request.get("schema_version") or "")
        if schema == "workflow_activation_request.v4":
            return self._workflow_payload(request, node_id=node_id)
        if schema == "beta_activation_request.v4":
            return self._beta_payload(request, node_id=node_id)
        if schema == "alpha_activation_request.v4":
            return self._alpha_payload(request, node_id=node_id)
        if schema == "alpha_evaluator_request.v4":
            return self._alpha_evaluator_payload(request, node_id=node_id)
        if schema == "reaction_evaluator_request.v4":
            return self._reaction_evaluator_payload(request)
        if schema == "beta_correlation_evaluator_request.v4":
            return self._correlation_evaluator_payload(request)
        if schema == "bundle_optimizer_request.v4":
            if bundle is None:
                raise V4RuntimeError("optimizer 缺 base bundle")
            return self._optimizer_payload(request, bundle=bundle)
        raise V4RuntimeError(f"fixture runtime 不支持 schema={schema!r}, role={model_role!r}")

    def _workflow_payload(
        self,
        request: dict[str, Any],
        *,
        node_id: str,
    ) -> dict[str, Any]:
        items = []
        for item in request["topic_inputs"]:
            hashes = tuple(map(str, item.get("evidence_hashes") or ()))
            evidence_hash = hashes[0] if hashes else "0" * 64
            items.append(
                {
                    "topic_code": item["topic_code"],
                    "analysis": f"{node_id} 对 {item['topic_code']} 的 fixture 视角。",
                    "claims": [
                        {
                            "claim": f"{item['topic_code']} 存在可验证的研究线索。",
                            "evidence_hashes": [evidence_hash],
                            "evidence_provenance": "MODEL_TOPIC",
                            "confidence": 0.75,
                        }
                    ],
                }
            )
        return {"schema_version": "workflow_activation_output.v4", "items": items}

    def _beta_payload(
        self,
        request: dict[str, Any],
        *,
        node_id: str,
    ) -> dict[str, Any]:
        items = []
        for item in request["topic_inputs"]:
            refs = tuple(map(str, item["workflow_response_hashes"]))
            evidence = tuple(map(str, item["evidence_hashes"]))
            items.append(
                {
                    "topic_code": item["topic_code"],
                    "conflict": "增长动能与约束条件之间的主导权仍在变化。",
                    "opposing_forces": ["增长动能", "约束条件"],
                    "invalidation": "若约束持续放松且数据同步改善，则当前矛盾失效。",
                    "workflow_refs": list(refs),
                    "evidence_hashes": list(evidence[:4]),
                }
            )
        return {"schema_version": "beta_activation_output.v4", "items": items}

    def _alpha_payload(
        self,
        request: dict[str, Any],
        *,
        node_id: str,
    ) -> dict[str, Any]:
        topic_code = str(request["topic_code"])
        evidence = tuple(map(str, request["evidence_hashes"]))
        evidence_hash = evidence[0] if evidence else "0" * 64
        return {
            "schema_version": "alpha_activation_output.v4",
            "topic_code": topic_code,
            "title": f"{topic_code} 市场研究",
            "report": (
                "研究问题与证据显示市场驱动和约束并存。因果链仍需结合后续数据验证，"
                "当前结论强调条件性与失效边界，并保留对相反证据的跟踪。"
            ),
            "claims": [
                {
                    "claim": "当前判断取决于驱动与约束的相对变化。",
                    "evidence_hashes": [evidence_hash],
                    "evidence_provenance": "MODEL_TOPIC",
                    "confidence": 0.7,
                }
            ],
            "node_id": node_id,
        }

    def _alpha_evaluator_payload(
        self,
        request: dict[str, Any],
        *,
        node_id: str,
    ) -> dict[str, Any]:
        return {
            "schema_version": "alpha_evaluator_output.v4",
            "head_node_id": request["head_node_id"],
            "topic_code": request["topic_code"],
            "distance": 0.25,
            "gap": "证据到结论的条件说明仍可更完整。",
            "desired_delta": "增加可泛化的条件与失效检查步骤。",
            "preserve_requirement": "保留证据哈希和克制表述。",
            "evidence_hashes": list(request["student_evidence_hashes"][:2]),
            "evaluator_id": node_id,
        }

    def _reaction_evaluator_payload(
        self,
        request: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "schema_version": "reaction_evaluator_output.v4",
            "items": [
                {
                    "topic_code": topic_code,
                    "distance": 0.2,
                    "gap": "核心矛盾到研究结论的传导仍可收紧。",
                    "desired_delta": "明确矛盾、因果链与结论之间的逐步映射。",
                    "preserve_requirement": "保留反转条件。",
                    "evidence_hashes": list(request["student_evidence_by_topic"].get(topic_code, ())[:2]),
                }
                for topic_code in request["evaluated_topics"]
            ],
        }

    def _correlation_evaluator_payload(
        self,
        request: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "schema_version": "beta_correlation_evaluator_output.v4",
            "items": [
                {
                    "topic_code": topic_code,
                    "left_node_id": left,
                    "right_node_id": right,
                    "overlap": 0.1,
                    "gap": "两个解释仍有少量共同表述。",
                    "desired_delta": "强化各自方法锚的独立观察路径。",
                    "preserve_requirement": "不强迫事实结论互相否定。",
                    "evidence_hashes": list(request["evidence_by_topic"].get(topic_code, ())[:2]),
                }
                for topic_code in request["evaluated_topics"]
                for left, right in request["beta_pairs"]
            ],
        }

    def _optimizer_payload(
        self,
        request: dict[str, Any],
        *,
        bundle: V4SkillBundle,
    ) -> dict[str, Any]:
        atom_sources = sorted({str(atom["source_loss"]) for atom in request.get("atoms", ())})
        lesson = "、".join(atom_sources) if atom_sources else "无新增梯度"
        return {
            "schema_version": "bundle_optimizer_output.v4",
            "node_id": bundle.node_id,
            "base_bundle_hash": bundle.bundle_hash,
            "method_block": (
                bundle.method_block.rstrip() + f"\n训练增量：针对 {lesson}，在每次输出前执行证据—条件—失效闭环检查。"
            ),
            "references": [list(item) for item in bundle.references],
            "scripts": [list(item) for item in bundle.scripts],
            "templates": [list(item) for item in bundle.templates],
            "consumed_atom_ids": [str(atom["atom_id"]) for atom in request.get("atoms", ())],
        }


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(
                dict(value),
                handle,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


class V4LedgeredRuntime(V4ConfigBound):
    """用完整 activation identity 持久化成功响应，跨进程不重复计费。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        delegate: V4ModelRuntime,
        *,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self._delegate = delegate
        if root is None:
            namespace = str(cfg.get(cfg, "project.cache_namespace"))
            base = resolve_cache_dir("panyue", "agent", namespace)
            self._root = base / "runs" / cfg.config_hash / "training" / "calls"
        else:
            self._root = Path(root).expanduser().resolve()
        self._lock = threading.Lock()

    @property
    def root(self) -> Path:
        return self._root

    def protocol_hash(self, cfg: V4ProjectConfig) -> str:
        self.require_config(cfg)
        return self._delegate.protocol_hash(cfg)

    def register_tensor_tool(
        self,
        cfg: V4ProjectConfig,
        tensor_tool: V4TensorTool,
    ) -> str:
        self.require_config(cfg)
        return self._delegate.register_tensor_tool(cfg, tensor_tool)

    def telemetry(self, cfg: V4ProjectConfig) -> dict[str, int]:
        """汇总成功 activation ledger；缓存回放不重复增加物理调用。"""

        self.require_config(cfg)
        ledger_count = 0
        superseded_ledger_count = 0
        logical_session_ids: set[str] = set()
        physical_turns = 0
        tool_calls = 0
        topic_shards = 0
        retry_attempts = 0
        input_tokens = 0
        output_tokens = 0
        returned_document_ids: set[str] = set()
        content_document_ids: set[str] = set()
        current_ledger_protocol_hash = v4_ledger_protocol_hash()
        current_runtime_protocol_hash = self._delegate.protocol_hash(cfg)
        for path in sorted(self._root.glob("*/*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            ledger_hash = str(record.pop("ledger_hash", ""))
            if ledger_hash != _hash_json(record):
                raise V4RuntimeError(f"activation ledger hash 漂移: {path}")
            identity = record.get("identity")
            invocation = record.get("invocation")
            if not isinstance(identity, Mapping) or not isinstance(invocation, Mapping):
                raise V4RuntimeError(f"activation ledger 结构非法: {path}")
            if identity.get("config_hash") != cfg.config_hash:
                raise V4RuntimeError(f"activation ledger config 漂移: {path}")
            if (
                identity.get("ledger_protocol_hash") != current_ledger_protocol_hash
                or identity.get("runtime_protocol_hash") != current_runtime_protocol_hash
            ):
                superseded_ledger_count += 1
                continue
            ledger_count += 1
            logical_session_id = str(invocation.get("logical_session_id") or "")
            if logical_session_id:
                logical_session_ids.add(logical_session_id)
            physical_turns += int(invocation.get("physical_turns", 0))
            tool_calls += int(invocation.get("tool_calls", 0))
            topic_shards += int(invocation.get("topic_shards", 0))
            retry_attempts += int(invocation.get("retry_attempts", 0))
            input_tokens += int(invocation.get("input_tokens", 0))
            output_tokens += int(invocation.get("output_tokens", 0))
            coverage_value = invocation.get("coverage")
            if isinstance(coverage_value, Mapping):
                coverage = invocation_coverage_from_payload(coverage_value)
                returned_document_ids.update(coverage.returned_document_ids)
                content_document_ids.update(coverage.content_document_ids)
        return {
            "ledger_count": ledger_count,
            "superseded_ledger_count": superseded_ledger_count,
            "logical_agent_sessions": len(logical_session_ids),
            "physical_model_turns": physical_turns,
            "physical_turns": physical_turns,
            "tool_calls": tool_calls,
            "topic_shards": topic_shards,
            "retry_attempts": retry_attempts,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "returned_document_count": len(returned_document_ids),
            "content_document_count": len(content_document_ids),
        }

    def invoke(
        self,
        cfg: V4ProjectConfig,
        request: Mapping[str, Any],
        *,
        call_id: str,
        node_id: str,
        model_role: str,
        bundle: V4SkillBundle | None,
    ) -> V4Invocation:
        self.require_config(cfg)
        request_payload = dict(request)
        identity = {
            "schema_version": "v4_activation_identity.v1",
            "config_hash": cfg.config_hash,
            "ledger_protocol_hash": v4_ledger_protocol_hash(),
            "call_id": call_id,
            "node_id": node_id,
            "model_role": model_role,
            "bundle_hash": bundle.bundle_hash if bundle else None,
            "request_hash": _hash_json(request_payload),
            "runtime_protocol_hash": self._delegate.protocol_hash(cfg),
        }
        identity_hash = _hash_json(identity)
        path = self._root / identity_hash[:2] / f"{identity_hash}.json"
        with self._lock:
            if path.exists():
                return self._load(cfg, path, identity, identity_hash)
        invocation = self._delegate.invoke(
            cfg,
            request_payload,
            call_id=call_id,
            node_id=node_id,
            model_role=model_role,
            bundle=bundle,
        )
        if invocation.request_hash != identity["request_hash"]:
            raise V4RuntimeError("delegate request_hash 与 ledger identity 不一致")
        if invocation.response_hash != _hash_json(invocation.payload):
            raise V4RuntimeError("delegate response_hash 漂移")
        record = {
            "schema_version": "v4_successful_activation_ledger.v2",
            "identity": identity,
            "identity_hash": identity_hash,
            "invocation": {
                "call_id": invocation.call_id,
                "node_id": invocation.node_id,
                "model_role": invocation.model_role,
                "payload": invocation.payload,
                "request_hash": invocation.request_hash,
                "response_hash": invocation.response_hash,
                "physical_turns": invocation.physical_turns,
                "tool_calls": invocation.tool_calls,
                "logical_session_id": invocation.logical_session_id,
                "topic_shards": invocation.topic_shards,
                "retry_attempts": invocation.retry_attempts,
                "input_tokens": invocation.input_tokens,
                "output_tokens": invocation.output_tokens,
                "coverage": asdict(invocation.coverage),
            },
        }
        record["ledger_hash"] = _hash_json(record)
        with self._lock:
            if path.exists():
                return self._load(cfg, path, identity, identity_hash)
            _atomic_json(path, record)
        return invocation

    def _load(
        self,
        cfg: V4ProjectConfig,
        path: Path,
        identity: Mapping[str, Any],
        identity_hash: str,
    ) -> V4Invocation:
        self.require_config(cfg)
        record = json.loads(path.read_text(encoding="utf-8"))
        ledger_hash = str(record.pop("ledger_hash", ""))
        if ledger_hash != _hash_json(record):
            raise V4RuntimeError(f"activation ledger hash 漂移: {path}")
        if record.get("identity_hash") != identity_hash:
            raise V4RuntimeError("activation ledger 文件名身份漂移")
        if record.get("identity") != dict(identity):
            raise V4RuntimeError("activation ledger identity 漂移")
        value = record.get("invocation")
        if not isinstance(value, Mapping):
            raise V4RuntimeError("activation ledger invocation 缺失")
        payload = value.get("payload")
        if not isinstance(payload, dict):
            raise V4RuntimeError("activation ledger payload 非 object")
        response_hash = str(value.get("response_hash") or "")
        if response_hash != _hash_json(payload):
            raise V4RuntimeError("activation ledger response_hash 漂移")
        raw_coverage = value.get("coverage")
        coverage = (
            invocation_coverage_from_payload(raw_coverage)
            if isinstance(raw_coverage, Mapping)
            else invocation_coverage_from_events(())
        )
        return V4Invocation(
            call_id=str(value["call_id"]),
            node_id=str(value["node_id"]),
            model_role=str(value["model_role"]),
            payload=payload,
            request_hash=str(value["request_hash"]),
            response_hash=response_hash,
            cache_hit=True,
            physical_turns=0,
            tool_calls=0,
            logical_session_id=str(value.get("logical_session_id") or ""),
            topic_shards=0,
            retry_attempts=0,
            input_tokens=0,
            output_tokens=0,
            coverage=coverage,
        )


__all__ = [
    "V4DeterministicFixtureRuntime",
    "V4LedgeredRuntime",
    "V4ModelRuntime",
    "V4RuntimeError",
    "invocation_logical_session_id",
    "invocation_coverage_from_events",
    "invocation_coverage_from_payload",
    "invocation_topic_shards",
    "v4_ledger_protocol_hash",
]

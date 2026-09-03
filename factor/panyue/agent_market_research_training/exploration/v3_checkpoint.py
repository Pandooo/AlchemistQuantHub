"""SPEC v3.1 run identity、barrier resume 与年度 Prompt checkpoint。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from quant_core.data.adapter.cache_writer import CacheWriter

from .v3_config import (
    V3ConfigBound,
    V3ProjectConfig,
    canonical_v3_config_json,
)
from .v3_prompt import V3PromptCompiler
from .v3_schema import V3NativeSchemaCompiler
from .v3_types import (
    V3MethodRule,
    V3NodePromptState,
    V3PromptState,
)


class V3CheckpointError(RuntimeError):
    """v3 identity、自哈希、resume 或 Prompt checkpoint 不闭合。"""


def _jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    return value


def _canonical_json(value: Any) -> str:
    return json.dumps(
        _jsonable(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _hash_json(value: Any) -> str:
    return _hash_bytes(_canonical_json(value).encode("utf-8"))


def _require_sha256(value: str, *, label: str) -> str:
    rendered = str(value)
    if re.fullmatch(r"[0-9a-f]{64}", rendered) is None:
        raise V3CheckpointError(f"{label} 必须为小写 SHA256")
    return rendered


def _safe_component(value: str, *, label: str) -> str:
    rendered = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value)).strip("-.")
    if not rendered:
        raise V3CheckpointError(f"{label} 无法生成安全路径分量")
    return rendered[:120]


def _atomic_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        with temporary.open("wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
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
    _atomic_bytes(path, content)


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V3CheckpointError(f"JSON 不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise V3CheckpointError(f"JSON 非法: {path}") from exc
    if not isinstance(value, dict):
        raise V3CheckpointError(f"JSON 顶层必须为 object: {path}")
    return value


def _file_sha256(path: Path) -> str:
    if not path.is_file():
        raise V3CheckpointError(f"合同文件不存在: {path}")
    return _hash_bytes(path.read_bytes())


def prompt_state_from_dict(
    cfg: V3ProjectConfig,
    value: Mapping[str, Any],
    *,
    compiler: V3PromptCompiler,
) -> V3PromptState:
    """从 checkpoint 恢复 Prompt 权重，并重新执行完整 compiler 校验。"""

    cfg.require_hash(cfg.config_hash)
    try:
        nodes = []
        for raw_node in value["nodes"]:
            rules = []
            for raw_rule in raw_node["learned_rules"]:
                rule = V3MethodRule(
                    information_structure=str(raw_rule["information_structure"]),
                    operation=str(raw_rule["operation"]),
                    evidence_inference_boundary=str(
                        raw_rule["evidence_inference_boundary"]
                    ),
                    invalidation=str(raw_rule["invalidation"]),
                    rule_hash=str(raw_rule["rule_hash"]),
                )
                if raw_rule.get("rendered", rule.rendered) != rule.rendered:
                    raise V3CheckpointError("learned rule rendered 漂移")
                rules.append(rule)
            nodes.append(
                V3NodePromptState(
                    node_id=str(raw_node["node_id"]),
                    node_kind=str(raw_node["node_kind"]),
                    operator_id=(
                        None
                        if raw_node.get("operator_id") is None
                        else str(raw_node["operator_id"])
                    ),
                    learned_rules=tuple(rules),
                    rendered_prompt=str(raw_node["rendered_prompt"]),
                    prompt_hash=str(raw_node["prompt_hash"]),
                )
            )
        state = V3PromptState(
            schema_version=str(value["schema_version"]),
            nodes=tuple(nodes),
            agents_profile_hash=str(value["agents_profile_hash"]),
            template_hash=str(value["template_hash"]),
            context_hash=str(value["context_hash"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise V3CheckpointError("Prompt state 结构非法") from exc
    compiler.validate_state(cfg, state)
    return state


class V3CheckpointManager(V3ConfigBound):
    """以 config+数据+teacher+embedding 身份建立独立 v3 运行根。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        dataset_hash: str,
        teacher_hash: str,
        embedding_manifest_hash: str,
        rule_migration_manifest_hash: str | None = None,
        prompt_compiler: V3PromptCompiler | None = None,
        schema_compiler: V3NativeSchemaCompiler | None = None,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self._prompts = prompt_compiler or V3PromptCompiler(cfg)
        self._schemas = schema_compiler or V3NativeSchemaCompiler(cfg)
        initial = self._prompts.initialize(cfg)
        external_hashes = {
            "dataset_hash": _require_sha256(dataset_hash, label="dataset_hash"),
            "teacher_hash": _require_sha256(teacher_hash, label="teacher_hash"),
            "embedding_manifest_hash": _require_sha256(
                embedding_manifest_hash,
                label="embedding_manifest_hash",
            ),
            "rule_migration_manifest_hash": (
                _hash_json(
                    {
                        "protocol": "v3_no_rule_migration_manifest_supplied",
                        "accepted_rule_count": 0,
                    }
                )
                if rule_migration_manifest_hash is None
                else _require_sha256(
                    rule_migration_manifest_hash,
                    label="rule_migration_manifest_hash",
                )
            ),
        }
        contracts = self._contracts(cfg, initial)
        identity_core = {
            "schema_version": "agent_prompt_network_run_identity.v3",
            "spec_version": str(cfg.get(cfg, "project.spec_version")),
            "config_hash": cfg.config_hash,
            **external_hashes,
            "agents_profile_hash": initial.agents_profile_hash,
            "prompt_template_hash": initial.template_hash,
            "workflow_model": str(cfg.get(cfg, "models.workflow.model")),
            "alpha_model": str(cfg.get(cfg, "models.alpha.model")),
            "beta_model": str(cfg.get(cfg, "models.beta.model")),
            "backward_model": str(cfg.get(cfg, "models.backward.model")),
            "rule_fusion_model": str(
                cfg.get(cfg, "models.rule_fusion.model")
            ),
            "reasoning_efforts": {
                role: str(cfg.get(cfg, f"models.{role}.reasoning_effort"))
                for role in (
                    "workflow",
                    "alpha",
                    "beta",
                    "backward",
                    "rule_fusion",
                )
            },
            "output_contract_hash": contracts["output_contract_hash"],
            "sandbox_contract_hash": contracts["sandbox_contract_hash"],
            "tool_contract_hash": contracts["tool_contract_hash"],
            "embedding_model_revision": str(
                cfg.get(cfg, "models.embedding.revision")
            ),
            "representation_hash": contracts["representation_hash"],
            "loss_hash": contracts["loss_hash"],
            "prompt_gate_hash": contracts["prompt_gate_hash"],
            "rule_fusion_hash": contracts["rule_fusion_hash"],
            "topology_hash": contracts["topology_hash"],
            "implementation_contract_hash": contracts[
                "implementation_contract_hash"
            ],
            "serving_year": int(cfg.get(cfg, "checkpoint.serving_year")),
        }
        self.identity = {
            **identity_core,
            "identity_hash": _hash_json(identity_core),
        }
        artifact = cfg.get(cfg, "runtime.artifacts")
        writer = CacheWriter(
            str(artifact["user"]),
            str(artifact["module"]),
            str(artifact["name"]),
            root=root,
        )
        self.root = writer.root / self.identity["identity_hash"]
        self.root.mkdir(parents=True, exist_ok=True)
        self._contracts_value = contracts
        self._initialize_manifest(cfg, initial)

    @property
    def identity_hash(self) -> str:
        return str(self.identity["identity_hash"])

    def training_resume_path(self, cfg: V3ProjectConfig) -> Path:
        self.require_config(cfg)
        return self.root / str(
            cfg.get(cfg, "checkpoint.training_resume_filename")
        )

    def inference_resume_path(self, cfg: V3ProjectConfig) -> Path:
        self.require_config(cfg)
        return self.root / str(
            cfg.get(cfg, "checkpoint.inference_resume_filename")
        )

    def annual_checkpoint_path(self, cfg: V3ProjectConfig) -> Path:
        self.require_config(cfg)
        return self.root / str(
            cfg.get(cfg, "checkpoint.annual_checkpoint_filename")
        )

    def prompt_state(
        self,
        cfg: V3ProjectConfig,
        value: Mapping[str, Any],
    ) -> V3PromptState:
        self.require_config(cfg)
        return prompt_state_from_dict(cfg, value, compiler=self._prompts)

    def save_training_resume(
        self,
        cfg: V3ProjectConfig,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        return self._save_state(
            cfg,
            self.training_resume_path(cfg),
            schema="agent_prompt_network_training_resume.v3",
            state=state,
        )

    def load_training_resume(
        self,
        cfg: V3ProjectConfig,
    ) -> dict[str, Any] | None:
        self.require_config(cfg)
        path = self.training_resume_path(cfg)
        if not path.is_file():
            return None
        return self._load_state(
            cfg,
            path,
            schema="agent_prompt_network_training_resume.v3",
        )

    def save_stage_snapshot(
        self,
        cfg: V3ProjectConfig,
        *,
        epoch: int,
        phase: str,
        window_id: str,
        stage: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        """保存不可变 barrier artifact；同逻辑位置只允许逐字等价回放。"""

        self.require_config(cfg)
        if epoch < 1:
            raise V3CheckpointError("epoch 必须为正整数")
        allowed = set(map(str, cfg.get(cfg, "checkpoint.resume_granularity")))
        if stage not in allowed or stage in {"epoch", "phase", "window"}:
            raise V3CheckpointError(f"非法 resume stage: {stage}")
        safe_phase = _safe_component(phase, label="phase")
        safe_window = _safe_component(window_id, label="window_id")
        safe_stage = _safe_component(stage, label="stage")
        path = (
            self.root
            / "epochs"
            / f"epoch_{epoch:03d}"
            / safe_phase
            / safe_window
            / "stages"
            / f"{safe_stage}.json"
        )
        core = {
            "schema_version": "agent_prompt_network_stage_snapshot.v3",
            "identity_hash": self.identity_hash,
            "epoch": int(epoch),
            "phase": str(phase),
            "window_id": str(window_id),
            "stage": str(stage),
            "payload": dict(payload),
        }
        value = {**core, "artifact_hash": _hash_json(core)}
        if path.is_file():
            existing = _read_json(path)
            if existing != value:
                raise V3CheckpointError(
                    f"同一 stage snapshot 内容漂移: {path}"
                )
        else:
            _atomic_json(path, value)
        return {
            "path": str(path.relative_to(self.root)),
            "artifact_hash": value["artifact_hash"],
            "stage": str(stage),
        }

    def load_stage_snapshot(
        self,
        cfg: V3ProjectConfig,
        reference: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        path = (self.root / str(reference["path"])).resolve()
        try:
            path.relative_to(self.root.resolve())
        except ValueError as exc:
            raise V3CheckpointError("stage reference 越出 run root") from exc
        value = _read_json(path)
        artifact_hash = str(value.get("artifact_hash") or "")
        unsigned = dict(value)
        unsigned.pop("artifact_hash", None)
        if artifact_hash != _hash_json(unsigned):
            raise V3CheckpointError(f"stage artifact_hash 失败: {path}")
        if (
            value.get("identity_hash") != self.identity_hash
            or artifact_hash != reference.get("artifact_hash")
            or value.get("stage") != reference.get("stage")
        ):
            raise V3CheckpointError(f"stage reference identity 漂移: {path}")
        payload = value.get("payload")
        if not isinstance(payload, dict):
            raise V3CheckpointError("stage payload 必须为 object")
        return payload

    def save_window_trace(
        self,
        cfg: V3ProjectConfig,
        *,
        epoch: int,
        phase: str,
        window_id: str,
        trace: Mapping[str, Any],
    ) -> dict[str, Any]:
        """在完整 window 提交后保存不可变 trace，禁止部分 barrier 冒充完成。"""

        self.require_config(cfg)
        if epoch < 1:
            raise V3CheckpointError("epoch 必须为正整数")
        trace_hash = str(trace.get("trace_hash") or "")
        _require_sha256(trace_hash, label="trace_hash")
        if str(trace.get("window", {}).get("window_id") or "") != str(
            window_id
        ):
            raise V3CheckpointError("window trace/window_id 漂移")
        path = (
            self.root
            / "epochs"
            / f"epoch_{epoch:03d}"
            / _safe_component(phase, label="phase")
            / _safe_component(window_id, label="window_id")
            / "trace.json"
        )
        core = {
            "schema_version": "agent_prompt_network_window_trace.v3",
            "identity_hash": self.identity_hash,
            "epoch": int(epoch),
            "phase": str(phase),
            "window_id": str(window_id),
            "trace": dict(trace),
        }
        value = {**core, "artifact_hash": _hash_json(core)}
        if path.is_file():
            if _read_json(path) != value:
                raise V3CheckpointError(f"window trace 内容漂移: {path}")
        else:
            _atomic_json(path, value)
        return {
            "path": str(path.relative_to(self.root)),
            "artifact_hash": value["artifact_hash"],
            "trace_hash": trace_hash,
            "window_id": str(window_id),
        }

    def save_epoch_candidate(
        self,
        cfg: V3ProjectConfig,
        *,
        epoch: int,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        if epoch < 1:
            raise V3CheckpointError("epoch 必须为正整数")
        return self._save_state(
            cfg,
            self.root / "checkpoints/candidates" / f"epoch_{epoch:03d}.json",
            schema="agent_prompt_network_epoch_candidate.v3",
            state=state,
        )

    def save_best_checkpoint(
        self,
        cfg: V3ProjectConfig,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        return self._save_state(
            cfg,
            self.root / "checkpoints/best.v3.json",
            schema="agent_prompt_network_best_checkpoint.v3",
            state=state,
        )

    def load_best_checkpoint(
        self,
        cfg: V3ProjectConfig,
    ) -> dict[str, Any] | None:
        self.require_config(cfg)
        path = self.root / "checkpoints/best.v3.json"
        if not path.is_file():
            return None
        return self._load_state(
            cfg,
            path,
            schema="agent_prompt_network_best_checkpoint.v3",
        )

    def finalize_annual_checkpoint(
        self,
        cfg: V3ProjectConfig,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        prompt = self.prompt_state(cfg, state["prompt_state"])
        resume_audit = None
        resume_path = self.training_resume_path(cfg)
        if resume_path.is_file():
            payload = resume_path.read_bytes()
            resume_audit = {
                "path": str(resume_path.relative_to(self.root)),
                "sha256": _hash_bytes(payload),
                "bytes": len(payload),
            }
        serving = dict(cfg.get(cfg, "checkpoint.serving_contract"))
        annual_state = {
            **dict(state),
            "status": "V3_ANNUAL_CHECKPOINT_ACCEPTED",
            "annual_role": str(cfg.get(cfg, "checkpoint.annual_role")),
            "serving_year": int(cfg.get(cfg, "checkpoint.serving_year")),
            "serving_contract": serving,
            "prompt_state": prompt.to_dict(),
            "rendered_system_prompts": {
                node.node_id: self._prompts.render(
                    cfg,
                    prompt,
                    node.node_id,
                )
                for node in prompt.nodes
            },
            "contracts": dict(self._contracts_value),
            "run_manifest_hash": self._manifest_hash(cfg),
            "active_resume_audit": resume_audit,
        }
        path = self._save_state(
            cfg,
            self.annual_checkpoint_path(cfg),
            schema=str(cfg.get(cfg, "checkpoint.schema_version")),
            state=annual_state,
        )
        if bool(
            cfg.get(
                cfg,
                "checkpoint.delete_training_resume_after_annual_checkpoint",
            )
        ):
            resume_path.unlink(missing_ok=True)
        return path

    def load_annual_checkpoint(
        self,
        cfg: V3ProjectConfig,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return self._load_state(
            cfg,
            self.annual_checkpoint_path(cfg),
            schema=str(cfg.get(cfg, "checkpoint.schema_version")),
        )

    def save_inference_resume(
        self,
        cfg: V3ProjectConfig,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        return self._save_state(
            cfg,
            self.inference_resume_path(cfg),
            schema="agent_prompt_network_inference_resume.v3",
            state=state,
        )

    def load_inference_resume(
        self,
        cfg: V3ProjectConfig,
    ) -> dict[str, Any] | None:
        self.require_config(cfg)
        path = self.inference_resume_path(cfg)
        if not path.is_file():
            return None
        return self._load_state(
            cfg,
            path,
            schema="agent_prompt_network_inference_resume.v3",
        )

    def save_inference_stage_snapshot(
        self,
        cfg: V3ProjectConfig,
        *,
        window_id: str,
        stage: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        """保存 2022 frozen inference 的不可变 Forward/loss barrier。"""

        self.require_config(cfg)
        allowed = {
            "workflow_barrier",
            "anonymous_fusion",
            "alpha_barrier",
            "beta_forward",
            "embedding_and_loss",
        }
        if stage not in allowed:
            raise V3CheckpointError(f"inference 禁止保存 stage: {stage}")
        path = (
            self.root
            / "inference_2022"
            / _safe_component(window_id, label="window_id")
            / "stages"
            / f"{_safe_component(stage, label='stage')}.json"
        )
        core = {
            "schema_version": "agent_prompt_network_inference_stage.v3",
            "identity_hash": self.identity_hash,
            "window_id": str(window_id),
            "stage": str(stage),
            "payload": dict(payload),
        }
        value = {**core, "artifact_hash": _hash_json(core)}
        if path.is_file():
            if _read_json(path) != value:
                raise V3CheckpointError(
                    f"同一 inference stage 内容漂移: {path}"
                )
        else:
            _atomic_json(path, value)
        return {
            "path": str(path.relative_to(self.root)),
            "artifact_hash": value["artifact_hash"],
            "stage": str(stage),
        }

    def save_inference_window_trace(
        self,
        cfg: V3ProjectConfig,
        *,
        window_id: str,
        trace: Mapping[str, Any],
    ) -> dict[str, Any]:
        """完整 13-call inference window 提交后保存不可变 trace。"""

        self.require_config(cfg)
        trace_hash = _require_sha256(
            str(trace.get("trace_hash") or ""),
            label="trace_hash",
        )
        window = trace.get("window")
        if not isinstance(window, Mapping) or str(
            window.get("window_id") or ""
        ) != str(window_id):
            raise V3CheckpointError("inference trace/window_id 漂移")
        path = (
            self.root
            / "inference_2022"
            / _safe_component(window_id, label="window_id")
            / "trace.json"
        )
        core = {
            "schema_version": "agent_prompt_network_inference_trace.v3",
            "identity_hash": self.identity_hash,
            "window_id": str(window_id),
            "trace": dict(trace),
        }
        value = {**core, "artifact_hash": _hash_json(core)}
        if path.is_file():
            if _read_json(path) != value:
                raise V3CheckpointError(f"inference trace 内容漂移: {path}")
        else:
            _atomic_json(path, value)
        return {
            "path": str(path.relative_to(self.root)),
            "artifact_hash": value["artifact_hash"],
            "trace_hash": trace_hash,
            "window_id": str(window_id),
        }

    def load_inference_window_trace(
        self,
        cfg: V3ProjectConfig,
        reference: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        path = (self.root / str(reference["path"])).resolve()
        try:
            path.relative_to(self.root.resolve())
        except ValueError as exc:
            raise V3CheckpointError("inference trace reference 越出 run root") from exc
        value = _read_json(path)
        artifact_hash = str(value.get("artifact_hash") or "")
        unsigned = dict(value)
        unsigned.pop("artifact_hash", None)
        if artifact_hash != _hash_json(unsigned):
            raise V3CheckpointError("inference trace artifact_hash 失败")
        if (
            value.get("identity_hash") != self.identity_hash
            or artifact_hash != reference.get("artifact_hash")
            or value.get("window_id") != reference.get("window_id")
        ):
            raise V3CheckpointError("inference trace reference identity 漂移")
        trace = value.get("trace")
        if not isinstance(trace, dict) or trace.get("trace_hash") != reference.get(
            "trace_hash"
        ):
            raise V3CheckpointError("inference trace payload/hash 漂移")
        return trace

    def save_inference_evaluation_artifact(
        self,
        cfg: V3ProjectConfig,
        *,
        window_id: str,
        artifact_name: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        """保存 teacher 解封后的业务分或 atom catalog 等不可变评估产物。"""

        self.require_config(cfg)
        allowed = {"business_score", "teacher_atom_catalog"}
        if artifact_name not in allowed:
            raise V3CheckpointError(
                f"未知 inference evaluation artifact: {artifact_name}"
            )
        path = (
            self.root
            / "inference_2022"
            / _safe_component(window_id, label="window_id")
            / f"{_safe_component(artifact_name, label='artifact_name')}.json"
        )
        core = {
            "schema_version": "agent_prompt_network_inference_evaluation.v3",
            "identity_hash": self.identity_hash,
            "window_id": str(window_id),
            "artifact_name": str(artifact_name),
            "payload": dict(payload),
        }
        value = {**core, "artifact_hash": _hash_json(core)}
        if path.is_file():
            if _read_json(path) != value:
                raise V3CheckpointError(
                    f"inference evaluation artifact 内容漂移: {path}"
                )
        else:
            _atomic_json(path, value)
        return {
            "path": str(path.relative_to(self.root)),
            "artifact_hash": value["artifact_hash"],
            "artifact_name": str(artifact_name),
        }

    def load_inference_evaluation_artifact(
        self,
        cfg: V3ProjectConfig,
        reference: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        path = (self.root / str(reference["path"])).resolve()
        try:
            path.relative_to(self.root.resolve())
        except ValueError as exc:
            raise V3CheckpointError(
                "inference evaluation reference 越出 run root"
            ) from exc
        value = _read_json(path)
        artifact_hash = str(value.get("artifact_hash") or "")
        unsigned = dict(value)
        unsigned.pop("artifact_hash", None)
        if artifact_hash != _hash_json(unsigned):
            raise V3CheckpointError("inference evaluation artifact_hash 失败")
        if (
            value.get("identity_hash") != self.identity_hash
            or artifact_hash != reference.get("artifact_hash")
            or value.get("artifact_name") != reference.get("artifact_name")
        ):
            raise V3CheckpointError(
                "inference evaluation reference identity 漂移"
            )
        payload = value.get("payload")
        if not isinstance(payload, dict):
            raise V3CheckpointError("inference evaluation payload 必须为 object")
        return payload

    def annual_checkpoint_file_hash(self, cfg: V3ProjectConfig) -> str:
        self.require_config(cfg)
        return _file_sha256(self.annual_checkpoint_path(cfg))

    def _contracts(
        self,
        cfg: V3ProjectConfig,
        initial: V3PromptState,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        project = cfg.project_root
        files = {
            name: project / path
            for name, path in {
                "spec": "factor/panyue/agent_market_research_training/SPEC.md",
                "fusion": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_fusion.py"
                ),
                "loss": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_loss.py"
                ),
                "prompt_gate": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_prompt_gate.py"
                ),
                "rule_fusion": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_rule_fusion.py"
                ),
                "compact_profile": str(
                    cfg.get(cfg, "harness.agent_profile.template_path")
                ),
                "sandbox": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_sandbox.py"
                ),
                "sandbox_profile": str(
                    cfg.get(cfg, "harness.sandbox.profile_template")
                ),
                "tool_source": str(cfg.get(cfg, "harness.tools.tool_source")),
                "schema_compiler": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_schema.py"
                ),
                "prompt_compiler": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_prompt.py"
                ),
                "forward": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_workflow.py"
                ),
                "backward": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_backward.py"
                ),
                "approval": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_approval.py"
                ),
                "business": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_business.py"
                ),
                "checkpoint": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_checkpoint.py"
                ),
                "data": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_data.py"
                ),
                "inference": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_inference.py"
                ),
                "runtime": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_runtime.py"
                ),
                "stage_runner": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/run_v3.py"
                ),
                "statistics": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_statistics.py"
                ),
                "training": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_training.py"
                ),
                "types": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_types.py"
                ),
                "windows": (
                    "factor/panyue/agent_market_research_training/"
                    "exploration/v3_windows.py"
                ),
            }.items()
        }
        source_hashes = {
            name: _file_sha256(path) for name, path in sorted(files.items())
        }
        alpha_hashes = [
            node.prompt_hash
            for node in initial.nodes
            if node.node_kind == "alpha"
        ]
        if len(alpha_hashes) != 4 or len(set(alpha_hashes)) != 1:
            raise V3CheckpointError("四个 Alpha 初始 Prompt 非字节级同构")
        return {
            "spec_hash": source_hashes["spec"],
            "output_contract_hash": self._schemas.output_contract_hash(cfg),
            "sandbox_contract_hash": _hash_json(
                {
                    "config": cfg.get(cfg, "harness.sandbox"),
                    "source_hash": source_hashes["sandbox"],
                    "profile_hash": source_hashes["sandbox_profile"],
                }
            ),
            "tool_contract_hash": _hash_json(
                {
                    "config": cfg.get(cfg, "harness.tools"),
                    "source_hash": source_hashes["tool_source"],
                }
            ),
            "fusion_contract_hash": _hash_json(
                {
                    "config": cfg.get(cfg, "workflow.fusion"),
                    "source_hash": source_hashes["fusion"],
                }
            ),
            "representation_hash": cfg.scoped_hash(cfg, ("representations",)),
            "loss_hash": cfg.scoped_hash(cfg, ("loss",)),
            "prompt_gate_hash": cfg.scoped_hash(cfg, ("prompt_gate",)),
            "rule_fusion_hash": _hash_json(
                {
                    "config": cfg.get(cfg, "workflow.rule_fusion"),
                    "source_hash": source_hashes["rule_fusion"],
                    "compact_profile_hash": source_hashes["compact_profile"],
                }
            ),
            "topology_hash": cfg.scoped_hash(
                cfg,
                (
                    "workflow.architecture_version",
                    "workflow.workflow_layer",
                    "workflow.alpha_layer",
                    "workflow.beta_layer",
                    "workflow.backward",
                    "workflow.rule_fusion",
                ),
            ),
            "implementation_source_hashes": source_hashes,
            "implementation_contract_hash": _hash_json(source_hashes),
            "alpha_initial_byte_identity": {
                "node_count": len(alpha_hashes),
                "common_prompt_hash": alpha_hashes[0],
                "byte_identical": True,
            },
        }

    def _initialize_manifest(
        self,
        cfg: V3ProjectConfig,
        initial: V3PromptState,
    ) -> None:
        self.require_config(cfg)
        path = self.root / "run_manifest.json"
        v2_identity = str(
            cfg.get(cfg, "migration.v2_candidate_rules.expected_source_identity")
        )
        v3_0_identity = str(
            cfg.get(cfg, "migration.v3_0_read_only.expected_identity")
        )
        if self.identity_hash in {v2_identity, v3_0_identity}:
            raise V3CheckpointError("v3.1 run identity 与 v2/v3.0 identity 冲突")
        core = {
            "schema_version": "agent_prompt_network_run_manifest.v3",
            "identity": dict(self.identity),
            "contracts": dict(self._contracts_value),
            "checkpoint_filenames": {
                "training_resume": str(
                    cfg.get(cfg, "checkpoint.training_resume_filename")
                ),
                "inference_resume": str(
                    cfg.get(cfg, "checkpoint.inference_resume_filename")
                ),
                "annual_checkpoint": str(
                    cfg.get(cfg, "checkpoint.annual_checkpoint_filename")
                ),
            },
            "initial_prompt_state": initial.to_dict(),
            "v2_incompatibility_proof": {
                "v2_identity": v2_identity,
                "v3_identity": self.identity_hash,
                "identities_equal": False,
                "v2_prompt_or_resume_loaded": False,
                "v2_call_cache_loaded": False,
            },
            "v3_0_incompatibility_proof": {
                "v3_0_identity": v3_0_identity,
                "v3_1_identity": self.identity_hash,
                "identities_equal": False,
                "v3_0_training_cursor_loaded": False,
                "v3_0_prompt_state_loaded": False,
                "v3_0_call_cache_loaded": False,
            },
            "prior_run_incompatibility_proof": {
                "prior_identities": [v2_identity, v3_0_identity],
                "v3_1_identity": self.identity_hash,
                "distinct_from_all_prior": True,
            },
            "resolved_config": json.loads(canonical_v3_config_json(cfg)),
        }
        value = {**core, "manifest_hash": _hash_json(core)}
        if path.is_file():
            if _read_json(path) != value:
                raise V3CheckpointError("同 v3 run identity manifest 漂移")
        else:
            _atomic_json(path, value)

    def _manifest_hash(self, cfg: V3ProjectConfig) -> str:
        self.require_config(cfg)
        value = _read_json(self.root / "run_manifest.json")
        manifest_hash = str(value.get("manifest_hash") or "")
        unsigned = dict(value)
        unsigned.pop("manifest_hash", None)
        if manifest_hash != _hash_json(unsigned):
            raise V3CheckpointError("run manifest 自哈希失败")
        return manifest_hash

    def _save_state(
        self,
        cfg: V3ProjectConfig,
        path: Path,
        *,
        schema: str,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        core = {
            "schema_version": str(schema),
            "identity_hash": self.identity_hash,
            "identity": dict(self.identity),
            "manifest_hash": self._manifest_hash(cfg),
            "state": dict(state),
            "saved_at": datetime.now(UTC).isoformat(),
        }
        value = {**core, "checkpoint_hash": _hash_json(core)}
        _atomic_json(path, value)
        return path

    def _load_state(
        self,
        cfg: V3ProjectConfig,
        path: Path,
        *,
        schema: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        value = _read_json(path)
        checkpoint_hash = str(value.get("checkpoint_hash") or "")
        unsigned = dict(value)
        unsigned.pop("checkpoint_hash", None)
        if checkpoint_hash != _hash_json(unsigned):
            raise V3CheckpointError(f"checkpoint 自哈希失败: {path}")
        if (
            value.get("schema_version") != schema
            or value.get("identity_hash") != self.identity_hash
            or value.get("identity") != self.identity
            or value.get("manifest_hash") != self._manifest_hash(cfg)
        ):
            raise V3CheckpointError(f"checkpoint identity 漂移: {path}")
        state = value.get("state")
        if not isinstance(state, dict):
            raise V3CheckpointError("checkpoint state 必须为 object")
        return state

"""v2 Prompt-workflow checkpoint、窗口级 resume 与年度封版。"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from quant_core.data.adapter.cache_writer import CacheWriter

from .v2_config import V2ConfigBound, V2ProjectConfig, canonical_config_json
from .v2_prompt import V2PromptCompiler
from .v2_types import V2NodePromptState, V2PromptState


class V2CheckpointError(RuntimeError):
    """run identity、resume、Prompt state 或 checkpoint hash 不闭合。"""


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


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V2CheckpointError(f"JSON 不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise V2CheckpointError(f"JSON 非法: {path}") from exc
    if not isinstance(value, dict):
        raise V2CheckpointError(f"JSON 顶层必须为对象: {path}")
    return value


def prompt_state_from_dict(value: Mapping[str, Any]) -> V2PromptState:
    try:
        nodes = tuple(
            V2NodePromptState(
                node_id=str(item["node_id"]),
                node_kind=str(item["node_kind"]),
                operator_id=(None if item.get("operator_id") is None else str(item["operator_id"])),
                learned_rules=tuple(map(str, item["learned_rules"])),
                prompt_hash=str(item["prompt_hash"]),
            )
            for item in value["nodes"]
        )
        return V2PromptState(
            schema_version=str(value["schema_version"]),
            nodes=nodes,
            agents_profile_hash=str(value["agents_profile_hash"]),
            template_hash=str(value["template_hash"]),
            context_hash=str(value["context_hash"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise V2CheckpointError("Prompt state 结构非法") from exc


@dataclass(frozen=True)
class V2RunIdentity:
    schema_version: str
    spec_version: str
    config_hash: str
    dataset_hash: str
    teacher_migration_manifest_hash: str
    agents_profile_hash: str
    prompt_template_hash: str
    forward_model: str
    forward_reasoning_effort: str
    backward_model: str
    backward_reasoning_effort: str
    output_contract_hash: str
    tool_contract_hash: str
    embedding_model_revision: str
    embedding_capacity_report_hash: str
    embedding_result_hash: str
    topology_hash: str
    serving_year: int
    identity_hash: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class V2CheckpointManager(V2ConfigBound):
    """所有 v2 运行产物的单一 CacheWriter 根与原子状态边界。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        dataset_hash: str,
        teacher_migration_manifest_hash: str,
        embedding_capacity_report_hash: str,
        embedding_result_hash: str,
        prompt_compiler: V2PromptCompiler,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        initial = prompt_compiler.initialize(cfg)
        identity_core = {
            "schema_version": "agent_workflow_run_identity.v2.1",
            "spec_version": str(cfg.get("project.spec_version")),
            "config_hash": cfg.config_hash,
            "dataset_hash": str(dataset_hash),
            "teacher_migration_manifest_hash": str(teacher_migration_manifest_hash),
            "agents_profile_hash": initial.agents_profile_hash,
            "prompt_template_hash": initial.template_hash,
            "forward_model": str(cfg.get("models.workspace.model")),
            "forward_reasoning_effort": str(
                cfg.get("models.workspace.reasoning_effort")
            ),
            "backward_model": str(cfg.get("models.backward.model")),
            "backward_reasoning_effort": str(
                cfg.get("models.backward.reasoning_effort")
            ),
            "output_contract_hash": cfg.scoped_hash(
                ("workflow.output_contract",)
            ),
            "tool_contract_hash": cfg.scoped_hash(("harness.tools",)),
            "embedding_model_revision": str(cfg.get("models.embedding.revision")),
            "embedding_capacity_report_hash": str(embedding_capacity_report_hash),
            "embedding_result_hash": str(embedding_result_hash),
            "topology_hash": cfg.scoped_hash(("workflow",)),
            "serving_year": int(cfg.get("checkpoint.serving_year")),
        }
        for key in (
            "dataset_hash",
            "teacher_migration_manifest_hash",
            "agents_profile_hash",
            "prompt_template_hash",
            "output_contract_hash",
            "tool_contract_hash",
            "embedding_capacity_report_hash",
            "embedding_result_hash",
            "topology_hash",
        ):
            if len(str(identity_core[key])) != 64:
                raise V2CheckpointError(f"run identity {key} 必须为 SHA256")
        identity_hash = _hash_json(identity_core)
        self.identity = V2RunIdentity(
            **identity_core,
            identity_hash=identity_hash,
        )
        cache = cfg.get("runtime.artifacts")
        self.writer = CacheWriter(
            str(cache["user"]),
            str(cache["module"]),
            str(cache["name"]),
            root=root,
        )
        self.root = self.writer.root / identity_hash
        self.root.mkdir(parents=True, exist_ok=True)
        self._prompt_compiler = prompt_compiler
        self._initialize_manifest(cfg, initial)

    def active_resume_path(self, cfg: V2ProjectConfig) -> Path:
        self.require_config(cfg)
        return self.root / self._filename(cfg, "active_resume_filename")

    def annual_checkpoint_path(self, cfg: V2ProjectConfig) -> Path:
        self.require_config(cfg)
        return self.root / self._filename(cfg, "annual_checkpoint_filename")

    def inference_resume_path(self, cfg: V2ProjectConfig) -> Path:
        self.require_config(cfg)
        return self.root / self._filename(cfg, "inference_resume_filename")

    def _filename(self, cfg: V2ProjectConfig, key: str) -> str:
        self.require_config(cfg)
        manifest = _read_json(self.root / "run_manifest.json")
        return str(manifest["checkpoint_filenames"][key])

    def save_training_resume(
        self,
        cfg: V2ProjectConfig,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        return self._save_state(
            cfg,
            self.active_resume_path(cfg),
            schema="agent_workflow_training_resume.v2.1",
            state=state,
        )

    def load_training_resume(
        self,
        cfg: V2ProjectConfig,
    ) -> dict[str, Any] | None:
        self.require_config(cfg)
        path = self.active_resume_path(cfg)
        if not path.is_file():
            return None
        return self._load_state(
            cfg,
            path,
            schema="agent_workflow_training_resume.v2.1",
        )

    def save_epoch_candidate(
        self,
        cfg: V2ProjectConfig,
        epoch: int,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        if epoch <= 0:
            raise V2CheckpointError("epoch 必须为正整数")
        return self._save_state(
            cfg,
            self.root / "checkpoints/candidates" / f"epoch_{epoch:03d}.json",
            schema="agent_workflow_epoch_candidate.v2.1",
            state=state,
        )

    def save_best_checkpoint(
        self,
        cfg: V2ProjectConfig,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        return self._save_state(
            cfg,
            self.root / "checkpoints/best.json",
            schema="agent_workflow_best_checkpoint.v2.1",
            state=state,
        )

    def load_best_checkpoint(
        self,
        cfg: V2ProjectConfig,
    ) -> dict[str, Any] | None:
        self.require_config(cfg)
        path = self.root / "checkpoints/best.json"
        if not path.is_file():
            return None
        return self._load_state(
            cfg,
            path,
            schema="agent_workflow_best_checkpoint.v2.1",
        )

    def finalize_annual_checkpoint(
        self,
        cfg: V2ProjectConfig,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        resume_audit: dict[str, Any] | None = None
        resume_path = self.active_resume_path(cfg)
        if resume_path.is_file():
            payload = resume_path.read_bytes()
            resume_audit = {
                "path": str(resume_path.relative_to(self.root)),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "bytes": len(payload),
            }
        annual_state = {**dict(state), "active_resume_audit": resume_audit}
        path = self._save_state(
            cfg,
            self.annual_checkpoint_path(cfg),
            schema=str(cfg.get("checkpoint.schema_version")),
            state=annual_state,
        )
        if bool(cfg.get("checkpoint.delete_active_resume_after_annual_checkpoint")):
            resume_path.unlink(missing_ok=True)
        return path

    def load_annual_checkpoint(
        self,
        cfg: V2ProjectConfig,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return self._load_state(
            cfg,
            self.annual_checkpoint_path(cfg),
            schema=str(cfg.get("checkpoint.schema_version")),
        )

    def save_inference_resume(
        self,
        cfg: V2ProjectConfig,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        return self._save_state(
            cfg,
            self.inference_resume_path(cfg),
            schema="agent_workflow_inference_resume.v2.1",
            state=state,
        )

    def load_inference_resume(
        self,
        cfg: V2ProjectConfig,
    ) -> dict[str, Any] | None:
        self.require_config(cfg)
        path = self.inference_resume_path(cfg)
        if not path.is_file():
            return None
        return self._load_state(
            cfg,
            path,
            schema="agent_workflow_inference_resume.v2.1",
        )

    def prompt_state(
        self,
        cfg: V2ProjectConfig,
        value: Mapping[str, Any],
    ) -> V2PromptState:
        self.require_config(cfg)
        state = prompt_state_from_dict(value)
        self._prompt_compiler.validate_state(cfg, state)
        return state

    def _initialize_manifest(
        self,
        cfg: V2ProjectConfig,
        initial: V2PromptState,
    ) -> None:
        self.require_config(cfg)
        path = self.root / "run_manifest.json"
        core = {
            "schema_version": "agent_workflow_run_manifest.v2.1",
            "identity": self.identity.to_dict(),
            "checkpoint_filenames": {
                key: str(cfg.get(f"checkpoint.{key}"))
                for key in (
                    "active_resume_filename",
                    "annual_checkpoint_filename",
                    "inference_resume_filename",
                )
            },
            "initial_prompt_state": initial.to_dict(),
            "resolved_config": json.loads(canonical_config_json(cfg)),
        }
        core["manifest_hash"] = _hash_json(core)
        if path.is_file():
            existing = _read_json(path)
            if existing != core:
                raise V2CheckpointError("同 run identity manifest 漂移")
        else:
            _atomic_json(path, core)

    def _save_state(
        self,
        cfg: V2ProjectConfig,
        path: Path,
        *,
        schema: str,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        core = {
            "schema_version": schema,
            "identity_hash": self.identity.identity_hash,
            "identity": self.identity.to_dict(),
            "state": dict(state),
            "saved_at": datetime.now(UTC).isoformat(),
        }
        core["checkpoint_hash"] = _hash_json(core)
        _atomic_json(path, core)
        return path

    def _load_state(
        self,
        cfg: V2ProjectConfig,
        path: Path,
        *,
        schema: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        value = _read_json(path)
        checkpoint_hash = value.get("checkpoint_hash")
        unsigned = dict(value)
        unsigned.pop("checkpoint_hash", None)
        if checkpoint_hash != _hash_json(unsigned):
            raise V2CheckpointError(f"checkpoint hash 失败: {path}")
        if (
            value.get("schema_version") != schema
            or value.get("identity_hash") != self.identity.identity_hash
            or value.get("identity") != self.identity.to_dict()
        ):
            raise V2CheckpointError(f"checkpoint identity 漂移: {path}")
        state = value.get("state")
        if not isinstance(state, dict):
            raise V2CheckpointError("checkpoint state 必须为对象")
        return state

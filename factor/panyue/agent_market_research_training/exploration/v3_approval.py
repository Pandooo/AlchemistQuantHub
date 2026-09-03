"""SPEC v3.1 正式训练的人审批准凭证与运行实现绑定。"""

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

from .v3_config import V3ConfigBound, V3ProjectConfig


class V3ApprovalError(RuntimeError):
    """批准缺失、身份漂移、自哈希失败或重复写入。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _hash_file(path: Path) -> str:
    if not path.is_file():
        raise V3ApprovalError(f"正式运行合同文件不存在: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _require_sha256(value: Any, *, label: str) -> str:
    rendered = str(value)
    if re.fullmatch(r"[0-9a-f]{64}", rendered) is None:
        raise V3ApprovalError(f"{label} 必须为小写 SHA256")
    return rendered


def _atomic_json_create(path: Path, value: Mapping[str, Any]) -> None:
    """只允许首次创建；批准凭证一旦存在就不能被覆盖。"""

    path.parent.mkdir(parents=True, exist_ok=True)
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
    temporary = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        with temporary.open("xb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError as exc:
            raise V3ApprovalError(f"批准凭证已存在，禁止覆盖: {path}") from exc
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


class V3ApprovalManager(V3ConfigBound):
    """把明确的人审动作绑定到 preformal 证据和当前正式运行代码。"""

    SCHEMA_VERSION = "formal_training_approval.v3_1"
    APPROVED_STATUS = "APPROVED_FOR_V3_FORMAL_TRAINING"

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        artifact = cfg.get(cfg, "runtime.artifacts")
        self._writer = CacheWriter(
            str(artifact["user"]),
            str(artifact["module"]),
            str(artifact["name"]),
            root=root,
        )

    def path(self, cfg: V3ProjectConfig) -> Path:
        self.require_config(cfg)
        filename = str(cfg.get(cfg, "runtime.formal_training_approval.filename"))
        if Path(filename).name != filename:
            raise V3ApprovalError("formal training approval filename 非安全文件名")
        return self._writer.root / "approval" / cfg.config_hash / filename

    def runtime_contract(self, cfg: V3ProjectConfig) -> dict[str, Any]:
        """冻结批准后真正会执行的 orchestration 源码身份。"""

        self.require_config(cfg)
        base = (
            cfg.project_root
            / "factor/panyue/agent_market_research_training/exploration"
        )
        files = {
            name: base / filename
            for name, filename in {
                "approval": "v3_approval.py",
                "checkpoint": "v3_checkpoint.py",
                "data": "v3_data.py",
                "inference": "v3_inference.py",
                "statistics": "v3_statistics.py",
                "training": "v3_training.py",
                "window_executor": "v3_training.py",
                "windows": "v3_windows.py",
                "runtime": "v3_runtime.py",
                "sandbox": "v3_sandbox.py",
                "schema": "v3_schema.py",
                "prompt": "v3_prompt.py",
                "prompt_gate": "v3_prompt_gate.py",
                "forward": "v3_workflow.py",
                "backward": "v3_backward.py",
                "rule_fusion": "v3_rule_fusion.py",
                "stage_runner": "run_v3.py",
            }.items()
        }
        hashes = {
            name: _hash_file(path) for name, path in sorted(files.items())
        }
        core = {
            "schema_version": "v3_formal_runtime_contract.v1",
            "config_hash": cfg.config_hash,
            "source_hashes": hashes,
        }
        return {**core, "contract_hash": _hash_json(core)}

    def create(
        self,
        cfg: V3ProjectConfig,
        *,
        bindings: Mapping[str, str],
        approved_by: str,
        approval_statement: str,
        alignment_manifest_hash: str,
    ) -> dict[str, Any]:
        """写入一次性凭证；调用方必须先获得用户明确的 checkpoint 批准。"""

        self.require_config(cfg)
        if not bool(cfg.get(cfg, "runtime.formal_training_approval.required")):
            raise V3ApprovalError("v3 正式训练不得关闭人审批准")
        actor = str(approved_by).strip()
        statement = str(approval_statement).strip()
        if not actor or not statement:
            raise V3ApprovalError("批准人和批准原文均不得为空")
        normalized = self._validate_bindings(cfg, bindings)
        runtime_contract = self.runtime_contract(cfg)
        core = {
            "schema_version": self.SCHEMA_VERSION,
            "status": self.APPROVED_STATUS,
            "config_hash": cfg.config_hash,
            "bind_fields": list(self._bind_fields(cfg)),
            "bindings": normalized,
            "alignment_manifest_hash": _require_sha256(
                alignment_manifest_hash,
                label="alignment_manifest_hash",
            ),
            "formal_runtime_contract": runtime_contract,
            "approval_scope": "first_fold_through_2022_post_alignment",
            "approved_by": actor,
            "approval_statement": statement,
            "approved_at": datetime.now(UTC).isoformat(),
        }
        artifact = {**core, "artifact_hash": _hash_json(core)}
        _atomic_json_create(self.path(cfg), artifact)
        return artifact

    def load_and_validate(
        self,
        cfg: V3ProjectConfig,
        *,
        expected_bindings: Mapping[str, str],
        expected_alignment_manifest_hash: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        path = self.path(cfg)
        if not path.is_file():
            raise V3ApprovalError(
                str(cfg.get(cfg, "runtime.formal_training_approval.missing_action"))
            )
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise V3ApprovalError(f"批准凭证 JSON 非法: {path}") from exc
        if not isinstance(value, dict):
            raise V3ApprovalError("批准凭证顶层必须为 object")
        artifact_hash = _require_sha256(
            value.get("artifact_hash"),
            label="approval artifact_hash",
        )
        unsigned = dict(value)
        unsigned.pop("artifact_hash", None)
        if artifact_hash != _hash_json(unsigned):
            raise V3ApprovalError("批准凭证自哈希失败")
        if (
            value.get("schema_version") != self.SCHEMA_VERSION
            or value.get("status") != self.APPROVED_STATUS
            or value.get("config_hash") != cfg.config_hash
        ):
            raise V3ApprovalError("批准凭证 schema/status/config 身份漂移")
        if tuple(map(str, value.get("bind_fields") or ())) != self._bind_fields(cfg):
            raise V3ApprovalError("批准凭证 bind_fields 顺序或内容漂移")
        observed_bindings = value.get("bindings")
        if not isinstance(observed_bindings, Mapping):
            raise V3ApprovalError("批准凭证 bindings 必须为 object")
        expected = self._validate_bindings(cfg, expected_bindings)
        observed = self._validate_bindings(cfg, observed_bindings)
        if observed != expected:
            raise V3ApprovalError("批准凭证与当前 preformal 证据不一致")
        expected_alignment = _require_sha256(
            expected_alignment_manifest_hash,
            label="expected_alignment_manifest_hash",
        )
        if value.get("alignment_manifest_hash") != expected_alignment:
            raise V3ApprovalError("批准凭证 alignment manifest 身份漂移")
        runtime_contract = value.get("formal_runtime_contract")
        if not isinstance(runtime_contract, Mapping):
            raise V3ApprovalError("批准凭证缺 formal runtime contract")
        if dict(runtime_contract) != self.runtime_contract(cfg):
            raise V3ApprovalError("批准后正式运行源码已变化，必须重新人审")
        if not str(value.get("approved_by") or "").strip() or not str(
            value.get("approval_statement") or ""
        ).strip():
            raise V3ApprovalError("批准凭证缺批准人或批准原文")
        return value

    def _bind_fields(self, cfg: V3ProjectConfig) -> tuple[str, ...]:
        self.require_config(cfg)
        fields = tuple(
            map(str, cfg.get(cfg, "runtime.formal_training_approval.bind_fields"))
        )
        if not fields or len(fields) != len(set(fields)):
            raise V3ApprovalError("formal approval bind_fields 非法")
        return fields

    def _validate_bindings(
        self,
        cfg: V3ProjectConfig,
        bindings: Mapping[str, Any],
    ) -> dict[str, str]:
        self.require_config(cfg)
        fields = self._bind_fields(cfg)
        if set(map(str, bindings)) != set(fields):
            raise V3ApprovalError("批准 bindings 必须精确覆盖 config bind_fields")
        normalized = {
            field: _require_sha256(bindings[field], label=field)
            for field in fields
        }
        if normalized.get("config_hash") != cfg.config_hash:
            raise V3ApprovalError("批准 bindings/config_hash 漂移")
        return normalized

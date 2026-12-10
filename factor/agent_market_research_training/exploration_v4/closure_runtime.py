"""逐 Topic 覆盖闭合的合同修复运行时（SPEC v4.4.5 §0 决策 5⑧ / §9.1）。

``runtime.py``（成功 activation ledger）与 ``node_runtime.py`` 的源码身份已冻结进
activation identity：改动其中任何一个，既有 ledger 回放时全部 fail closed。因此
「闭合校验前移至成功持久化之前」落在本编排层：

- 只有先通过调用方 closure 校验的响应才持久化为成功 activation；
- 不合规响应不进入成功 ledger，按轮写入 quarantine 修复日志；
- 修复轮请求追加 ``contract_repair`` 反馈（新 request identity），轮次上限
  ``models.node_runtime.max_attempts``（含首轮），耗尽 fail closed；
- 历史误持久化的不合规 ledger 在回放命中时被检出并移入 quarantine 隔离区。

identity / 成功 ledger record 的构造公式复制自 ``runtime.py``（该文件源码即协议，
不可改）；fixture stage 的回放零物理调用门是本公式逐字节兼容的确定性探针。
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, TypeVar

from .config import V4ConfigBound, V4ProjectConfig
from .contracts import V4Invocation, V4SkillBundle
from .runtime import (
    V4LedgeredRuntime,
    V4ModelRuntime,
    V4RuntimeError,
    _atomic_json,
    _hash_json,
    v4_ledger_protocol_hash,
)

T = TypeVar("T")

REPAIR_INSTRUCTION = (
    "上一轮输出未通过逐 Topic 覆盖闭合合同。只修复合同，不改变分析立场与证据："
    "输出必须恰好覆盖 topic_inputs 列出的每个 topic_code 各一项"
    "（零证据 Topic 也必须输出一项并说明无证据），不得输出 topic_inputs 之外的 Topic。"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class V4ClosureRuntime(V4ConfigBound):
    """在通用成功 ledger 之外落实「闭合合规才可持久化」的编排层运行时。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        ledgered: V4LedgeredRuntime,
        delegate: V4ModelRuntime,
        quarantine_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self._ledgered = ledgered
        self._delegate = delegate
        if quarantine_root is None:
            quarantine_root = ledgered.root.parent / "quarantine"
        self._quarantine_root = Path(quarantine_root).expanduser().resolve()
        self._lock = threading.Lock()

    @property
    def root(self) -> Path:
        return self._ledgered.root

    @property
    def quarantine_root(self) -> Path:
        return self._quarantine_root

    def protocol_hash(self, cfg: V4ProjectConfig) -> str:
        self.require_config(cfg)
        return self._ledgered.protocol_hash(cfg)

    def register_tensor_tool(self, cfg: V4ProjectConfig, tensor_tool: Any) -> str:
        self.require_config(cfg)
        return self._ledgered.register_tensor_tool(cfg, tensor_tool)

    def telemetry(self, cfg: V4ProjectConfig) -> dict[str, int]:
        self.require_config(cfg)
        return self._ledgered.telemetry(cfg)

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
        """无闭合语义的普通 activation（loss/backward/evaluator 等）原样透传。"""

        self.require_config(cfg)
        return self._ledgered.invoke(
            cfg,
            request,
            call_id=call_id,
            node_id=node_id,
            model_role=model_role,
            bundle=bundle,
        )

    def invoke_with_closure(
        self,
        cfg: V4ProjectConfig,
        request: Mapping[str, Any],
        *,
        call_id: str,
        node_id: str,
        model_role: str,
        bundle: V4SkillBundle | None,
        validate: Callable[[V4Invocation], T],
        contract_error: type[Exception],
        max_rounds: int,
        repair_instruction: str | None = None,
    ) -> tuple[T, V4Invocation]:
        """闭合修复循环：只有 validate 通过的响应才持久化为成功 activation。"""

        self.require_config(cfg)
        if max_rounds < 1:
            raise contract_error(f"{call_id} 闭合修复轮次上限非法: {max_rounds}")
        instruction = REPAIR_INSTRUCTION if repair_instruction is None else repair_instruction
        errors: list[str] = []
        for round_index in range(1, max_rounds + 1):
            round_request = dict(request)
            if errors:
                round_request["contract_repair"] = {
                    "schema_version": "v4_contract_repair.v1",
                    "round": round_index,
                    "instruction": instruction,
                    "previous_errors": list(errors),
                }
            identity, identity_hash, path = self._identity(
                cfg,
                round_request,
                call_id=call_id,
                node_id=node_id,
                model_role=model_role,
                bundle=bundle,
            )
            replayed = False
            with self._lock:
                if path.exists():
                    replayed = True
            if replayed:
                invocation = self._ledgered.invoke(
                    cfg,
                    round_request,
                    call_id=call_id,
                    node_id=node_id,
                    model_role=model_role,
                    bundle=bundle,
                )
                try:
                    parsed = validate(invocation)
                except contract_error as exc:
                    errors.append(f"round {round_index}: {exc}")
                    self._quarantine(
                        path,
                        entry={
                            "event": "noncompliant_ledger_quarantined",
                            "call_id": call_id,
                            "node_id": node_id,
                            "model_role": model_role,
                            "round": round_index,
                            "error": str(exc),
                            "identity_hash": identity_hash,
                            "request_hash": str(identity["request_hash"]),
                            "response_hash": invocation.response_hash,
                        },
                    )
                    continue
                return parsed, invocation
            invocation = self._delegate.invoke(
                cfg,
                round_request,
                call_id=call_id,
                node_id=node_id,
                model_role=model_role,
                bundle=bundle,
            )
            try:
                parsed = validate(invocation)
            except contract_error as exc:
                errors.append(f"round {round_index}: {exc}")
                self._log(
                    {
                        "event": "repair_round_rejected",
                        "call_id": call_id,
                        "node_id": node_id,
                        "model_role": model_role,
                        "round": round_index,
                        "error": str(exc),
                        "request_hash": str(identity["request_hash"]),
                        "response_hash": invocation.response_hash,
                        "physical_turns": invocation.physical_turns,
                        "tool_calls": invocation.tool_calls,
                        "retry_attempts": invocation.retry_attempts,
                        "input_tokens": invocation.input_tokens,
                        "output_tokens": invocation.output_tokens,
                    }
                )
                continue
            self._persist_success(
                cfg,
                invocation,
                identity=identity,
                identity_hash=identity_hash,
                path=path,
            )
            return parsed, invocation
        raise contract_error(
            f"{call_id} Topic 闭合修复 {max_rounds} 轮耗尽: " + "；".join(errors)
        )

    def _identity(
        self,
        cfg: V4ProjectConfig,
        request: Mapping[str, Any],
        *,
        call_id: str,
        node_id: str,
        model_role: str,
        bundle: V4SkillBundle | None,
    ) -> tuple[dict[str, Any], str, Path]:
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
        path = self._ledgered.root / identity_hash[:2] / f"{identity_hash}.json"
        return identity, identity_hash, path

    def _persist_success(
        self,
        cfg: V4ProjectConfig,
        invocation: V4Invocation,
        *,
        identity: Mapping[str, Any],
        identity_hash: str,
        path: Path,
    ) -> None:
        if invocation.request_hash != identity["request_hash"]:
            raise V4RuntimeError("delegate request_hash 与 ledger identity 不一致")
        if invocation.response_hash != _hash_json(invocation.payload):
            raise V4RuntimeError("delegate response_hash 漂移")
        record = {
            "schema_version": "v4_successful_activation_ledger.v2",
            "identity": dict(identity),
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
                raise V4RuntimeError(f"成功 ledger 竞态重复写入: {path}")
            _atomic_json(path, record)

    def _quarantine(self, path: Path, *, entry: Mapping[str, Any]) -> None:
        with self._lock:
            if not path.exists():
                return
            target_dir = self._quarantine_root / path.parent.name
            target_dir.mkdir(parents=True, exist_ok=True)
            target = target_dir / path.name
            path.replace(target)
            self._log_locked({**dict(entry), "from": str(path), "to": str(target)})

    def _log(self, entry: Mapping[str, Any]) -> None:
        with self._lock:
            self._log_locked(entry)

    def _log_locked(self, entry: Mapping[str, Any]) -> None:
        self._quarantine_root.mkdir(parents=True, exist_ok=True)
        record = {"recorded_at": _utc_now(), **dict(entry)}
        with (self._quarantine_root / "closure_log.jsonl").open(
            "a", encoding="utf-8"
        ) as handle:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


__all__ = ["REPAIR_INSTRUCTION", "V4ClosureRuntime"]

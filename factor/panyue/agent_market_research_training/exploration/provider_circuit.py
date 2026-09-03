"""Qoder 供应商传输故障的 run-wide circuit 与新鲜 canary 恢复门。"""

from __future__ import annotations

import fcntl
import json
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any

from quant_core.data.adapter.cache_writer import CacheWriter

from .config import ConfigBound, ProjectConfig

PROVIDER_CIRCUIT_SCHEMA = "provider_transport_circuit_state.v1"
PROVIDER_CIRCUIT_EVENT_SCHEMA = "provider_transport_circuit_event.v1"
PROVIDER_CIRCUIT_CACHE_NAME = (
    "market_research_training_v1_6_provider_circuit"
)


class ProviderCircuitError(RuntimeError):
    """Circuit 状态、触发证据或恢复 canary 违反冻结合同。"""


class ProviderCircuitOpenError(ProviderCircuitError):
    """供应商 circuit 仍为 OPEN，正式运行必须暂停。"""

    def __init__(self, message: str, *, detail: Mapping[str, Any]) -> None:
        super().__init__(message)
        self.detail = dict(detail)


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_bytes(value: bytes) -> str:
    return sha256(value).hexdigest()


def _hash_json(value: Any) -> str:
    return _hash_bytes(_canonical_json(value).encode("utf-8"))


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes((_canonical_json(value) + "\n").encode("utf-8"))
    tmp.replace(path)


def _utc_text(timestamp_ns: int) -> str:
    return datetime.fromtimestamp(
        timestamp_ns / 1_000_000_000,
        tz=timezone.utc,
    ).isoformat()


def _state_core(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        str(key): item
        for key, item in value.items()
        if key != "state_hash"
    }


class ProviderCircuitBreaker(ConfigBound):
    """只阻断严格供应商传输故障；不吸收模型或质量合同错误。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.writer = CacheWriter(
            "panyue",
            "agent",
            PROVIDER_CIRCUIT_CACHE_NAME,
            root=root,
        )
        self.root = self.writer.root / cfg.config_hash
        self.state_path = self.root / "state.json"
        self.lock_path = self.root / ".state.lock"

    def load(self, cfg: ProjectConfig) -> Mapping[str, Any] | None:
        self.require_config(cfg)
        if not self.state_path.is_file():
            return None
        try:
            value = json.loads(self.state_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ProviderCircuitError("provider circuit state 不是合法 JSON") from exc
        if not isinstance(value, Mapping):
            raise ProviderCircuitError("provider circuit state 顶层必须是对象")
        expected = {
            "schema_version": PROVIDER_CIRCUIT_SCHEMA,
            "config_hash": cfg.config_hash,
            "protocol_version": cfg.get(
                "runtime.provider_circuit_breaker.protocol_version"
            ),
        }
        if {key: value.get(key) for key in expected} != expected:
            raise ProviderCircuitError("provider circuit state 身份漂移")
        if value.get("state_hash") != _hash_json(_state_core(value)):
            raise ProviderCircuitError("provider circuit state hash 不一致")
        if value.get("status") not in {"OPEN", "CLOSED"}:
            raise ProviderCircuitError("provider circuit status 非法")
        return dict(value)

    def require_closed(
        self,
        cfg: ProjectConfig,
        *,
        recovery_canary: bool = False,
    ) -> None:
        self.require_config(cfg)
        state = self.load(cfg)
        if state is None or state.get("status") == "CLOSED":
            return
        if recovery_canary:
            return
        raise ProviderCircuitOpenError(
            "供应商 circuit 为 OPEN；必须先运行打开时点后的同身份 canary 5/5",
            detail=self.outcome_detail(cfg, state=state),
        )

    def open(
        self,
        cfg: ProjectConfig,
        *,
        trigger: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        self.require_config(cfg)
        self.root.mkdir(parents=True, exist_ok=True)
        opened_at_ns = time.time_ns()
        event_core = {
            "schema_version": PROVIDER_CIRCUIT_EVENT_SCHEMA,
            "config_hash": cfg.config_hash,
            "protocol_version": cfg.get(
                "runtime.provider_circuit_breaker.protocol_version"
            ),
            "observed_at_ns": opened_at_ns,
            "observed_at_utc": _utc_text(opened_at_ns),
            "trigger": dict(trigger),
        }
        event_id = _hash_json(event_core)
        event = {**event_core, "event_id": event_id}
        event["event_hash"] = _hash_json(event)
        _atomic_json(self.root / "events" / f"{event_id}.json", event)

        with self.lock_path.open("a+b") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            current = self.load(cfg)
            if current is not None and current.get("status") == "OPEN":
                event_ids = list(map(str, current.get("event_ids") or []))
                if event_id not in event_ids:
                    event_ids.append(event_id)
                state = {
                    **_state_core(current),
                    "event_ids": event_ids,
                    "last_event_id": event_id,
                }
            else:
                generation = (
                    int(current.get("generation", 0)) + 1
                    if current is not None
                    else 1
                )
                state = {
                    "schema_version": PROVIDER_CIRCUIT_SCHEMA,
                    "config_hash": cfg.config_hash,
                    "protocol_version": cfg.get(
                        "runtime.provider_circuit_breaker.protocol_version"
                    ),
                    "status": "OPEN",
                    "generation": generation,
                    "opened_at_ns": opened_at_ns,
                    "opened_at_utc": _utc_text(opened_at_ns),
                    "first_event_id": event_id,
                    "last_event_id": event_id,
                    "event_ids": [event_id],
                    "recovery": None,
                }
            state["state_hash"] = _hash_json(state)
            _atomic_json(self.state_path, state)
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        return state

    def recover_with_canary(
        self,
        cfg: ProjectConfig,
        *,
        manifest: Mapping[str, Any],
        manifest_path: str | Path,
    ) -> Mapping[str, Any] | None:
        self.require_config(cfg)
        if not self.state_path.is_file():
            return None
        path = Path(manifest_path)
        if not path.is_file():
            raise ProviderCircuitError("恢复 canary manifest 不存在")
        required = int(
            cfg.get(
                "runtime.provider_circuit_breaker.recovery.required_canary_passes"
            )
        )
        results = manifest.get("results")
        if (
            manifest.get("config_hash") != cfg.config_hash
            or manifest.get("model") != cfg.get("models.workspace.model")
            or manifest.get("qodercli_version")
            != cfg.get("models.workspace.expected_cli_version")
            or manifest.get("passed") is not True
            or not isinstance(results, list)
            or len(results) != required
            or any(
                not isinstance(item, Mapping) or item.get("passed") is not True
                for item in results
            )
        ):
            raise ProviderCircuitError("恢复 canary 未满足同身份 5/5 合同")

        with self.lock_path.open("a+b") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            current = self.load(cfg)
            if current is None or current.get("status") == "CLOSED":
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
                return current
            manifest_mtime_ns = path.stat().st_mtime_ns
            if (
                cfg.get(
                    "runtime.provider_circuit_breaker.recovery."
                    "require_manifest_newer_than_open"
                )
                is True
                and manifest_mtime_ns <= int(current["opened_at_ns"])
            ):
                raise ProviderCircuitError(
                    "恢复 canary manifest 不晚于 circuit 打开时点"
                )
            recovered_at_ns = time.time_ns()
            recovery = {
                "required_passes": required,
                "observed_passes": len(results),
                "manifest_file_sha256": _hash_bytes(path.read_bytes()),
                "manifest_mtime_ns": manifest_mtime_ns,
                "model_vintage_hash": str(
                    manifest.get("model_vintage_hash") or ""
                ),
                "recovered_at_ns": recovered_at_ns,
                "recovered_at_utc": _utc_text(recovered_at_ns),
            }
            state = {
                **_state_core(current),
                "status": "CLOSED",
                "recovery": recovery,
            }
            state["state_hash"] = _hash_json(state)
            _atomic_json(self.state_path, state)
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        return state

    def outcome_detail(
        self,
        cfg: ProjectConfig,
        *,
        state: Mapping[str, Any] | None = None,
    ) -> Mapping[str, Any]:
        self.require_config(cfg)
        current = dict(state or self.load(cfg) or {})
        return {
            "status": cfg.get(
                "runtime.provider_circuit_breaker.paused_status"
            ),
            "circuit_status": current.get("status", "CLOSED"),
            "circuit_generation": current.get("generation", 0),
            "opened_at_ns": current.get("opened_at_ns"),
            "opened_at_utc": current.get("opened_at_utc"),
            "first_event_id": current.get("first_event_id"),
            "event_count": len(current.get("event_ids") or []),
            "state_hash": current.get("state_hash"),
            "required_recovery": "fresh_same_identity_canary_5_of_5_after_open",
            "preserve_completed_results": True,
        }

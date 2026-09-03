"""v4 scoped config lineage：让不影响某一 scope 的 config 变更不作废该 scope 产物。"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from quant_core.runtime import resolve_cache_dir

from .config import V4ConfigBound, V4ProjectConfig

LINEAGE_SCHEMA = "v4_config_lineage.v1"
LINEAGE_FILE = "config_lineage.json"
TOPIC_SCOPE = "topic"

# 决定 Topic Registry / embedding 审计 / held-out 分类结果的 config 子集。
# 只要这些路径逐字不变，其余 config 变更（窗口、训练策略、节点模型、投影口径）
# 都不改变已冻结的 Topic 结果，因此可以按 scope 继承而不是重跑。
SCOPE_PATHS: Mapping[str, tuple[str, ...]] = {
    TOPIC_SCOPE: (
        "schema_version",
        "approvals",
        "safety",
        "project.cache_namespace",
        "data.source_matrices",
        "data.topic_registry",
        "data.annual_aggregation",
        "data.windows.unseen_end_exclusive",
        "harness.tools.hard_call_limit",
        "models.topic_aggregation",
        "models.embedding",
    ),
}

# scope 被认定为"已完成"所必须齐备的产物；缺一件即视为该 run 不可继承。
SCOPE_REQUIRED_ARTIFACTS: Mapping[str, tuple[str, ...]] = {
    TOPIC_SCOPE: (
        "topic_registry_manifest.json",
        "topic_registry_freeze_manifest.json",
        "topic_registry.json",
        "topic_registry.parquet",
        "document_topic_map.parquet",
        "annual_clusters.parquet",
        "unknown_catalog.parquet",
        "drop_noise.parquet",
    ),
}

# 除 required 之外一并记录指纹的可选产物（held-out 目录随 fit_cutoff/unseen 变化）。
SCOPE_OPTIONAL_GLOBS: Mapping[str, tuple[str, ...]] = {
    TOPIC_SCOPE: (
        "topic_drift_audit.json",
        "embedding_audit/*.json",
        "heldout/*/heldout_classification_manifest.json",
        "heldout/*/heldout_document_map.parquet",
        "heldout/*/heldout_unknown_catalog.parquet",
        "heldout/*/heldout_drop_noise_catalog.parquet",
        "heldout/*/heldout_resume.json",
    ),
}


class V4LineageError(RuntimeError):
    """scope 指纹漂移、产物缺失或血缘链不闭合。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> Path:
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
    return path


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class V4ScopeBinding:
    """某个 scope 在当前 config 下实际生效的产物来源。"""

    scope: str
    scope_hash: str
    source_config_hash: str
    run_root: Path
    inherited: bool

    def accepts(self, config_hash: str) -> bool:
        return str(config_hash) == self.source_config_hash


class V4ConfigLineage(V4ConfigBound):
    """按 scope 冻结 config 指纹，并在 config 演进后解析可继承的产物来源。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        cache_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        if cache_root is None:
            namespace = str(cfg.get(cfg, "project.cache_namespace"))
            self._cache_root = resolve_cache_dir("panyue", "agent", namespace)
        else:
            self._cache_root = Path(cache_root).expanduser().resolve()
        self._runs_root = self._cache_root / "runs"

    @property
    def cache_root(self) -> Path:
        return self._cache_root

    @property
    def lineage_path(self) -> Path:
        return self._cache_root / LINEAGE_FILE

    def run_root(self, config_hash: str) -> Path:
        return self._runs_root / str(config_hash)

    def scope_hash(self, cfg: V4ProjectConfig, scope: str) -> str:
        self.require_config(cfg)
        paths = SCOPE_PATHS.get(scope)
        if paths is None:
            raise V4LineageError(f"未知 lineage scope: {scope!r}")
        return cfg.scoped_hash(cfg, paths)

    def scope_hashes(self, cfg: V4ProjectConfig) -> dict[str, str]:
        self.require_config(cfg)
        return {scope: self.scope_hash(cfg, scope) for scope in sorted(SCOPE_PATHS)}

    def artifact_hashes(
        self,
        cfg: V4ProjectConfig,
        scope: str,
        *,
        config_hash: str | None = None,
    ) -> dict[str, str]:
        """收集该 scope 在指定 run 下的产物指纹；required 缺失即报错。"""

        self.require_config(cfg)
        root = self.run_root(config_hash or cfg.config_hash)
        required = SCOPE_REQUIRED_ARTIFACTS.get(scope, ())
        missing = [name for name in required if not (root / name).is_file()]
        if missing:
            raise V4LineageError(f"scope={scope} 产物缺失: {missing}")
        hashes = {name: _hash_file(root / name) for name in required}
        for pattern in SCOPE_OPTIONAL_GLOBS.get(scope, ()):
            for path in sorted(root.glob(pattern)):
                if path.is_file():
                    hashes[str(path.relative_to(root))] = _hash_file(path)
        return hashes

    def is_complete(
        self,
        cfg: V4ProjectConfig,
        scope: str,
        *,
        config_hash: str | None = None,
    ) -> bool:
        self.require_config(cfg)
        root = self.run_root(config_hash or cfg.config_hash)
        return all((root / name).is_file() for name in SCOPE_REQUIRED_ARTIFACTS.get(scope, ()))

    def entries(self, cfg: V4ProjectConfig) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        path = self.lineage_path
        if not path.is_file():
            return ()
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise V4LineageError(f"lineage 顶层必须为 object: {path}")
        if payload.get("schema_version") != LINEAGE_SCHEMA:
            raise V4LineageError(f"lineage schema 漂移: {payload.get('schema_version')!r}")
        records = payload.get("entries")
        if not isinstance(records, list):
            raise V4LineageError("lineage entries 非法")
        for record in records:
            if not isinstance(record, dict):
                raise V4LineageError("lineage entry 非 object")
            expected = str(record.pop("entry_hash", ""))
            if expected != _hash_json(record):
                raise V4LineageError(f"lineage entry hash 漂移: {record.get('config_hash')}")
            record["entry_hash"] = expected
        return tuple(records)

    def freeze(
        self,
        cfg: V4ProjectConfig,
        *,
        scopes: Sequence[str] = (TOPIC_SCOPE,),
    ) -> dict[str, Any]:
        """在当前 config 下冻结 scope 指纹与产物清单，供未来 config 继承。"""

        self.require_config(cfg)
        frozen: dict[str, Any] = {}
        for scope in scopes:
            frozen[scope] = {
                "scope_hash": self.scope_hash(cfg, scope),
                "scope_paths": list(SCOPE_PATHS[scope]),
                "artifact_hashes": self.artifact_hashes(cfg, scope),
            }
        record = {
            "config_hash": cfg.config_hash,
            "config_source_path": str(cfg.source_path),
            "frozen_at": _utc_now(),
            "scopes": frozen,
            "inherits_from": {},
        }
        self._upsert(cfg, record)
        return {
            "schema_version": LINEAGE_SCHEMA,
            "status": "V4_CONFIG_LINEAGE_FROZEN",
            "config_hash": cfg.config_hash,
            "lineage_path": str(self.lineage_path),
            "scopes": {scope: value["scope_hash"] for scope, value in frozen.items()},
            "artifact_counts": {scope: len(value["artifact_hashes"]) for scope, value in frozen.items()},
        }

    def resolve(self, cfg: V4ProjectConfig, scope: str) -> V4ScopeBinding:
        """返回当前 config 下该 scope 实际生效的产物来源（自身或同指纹祖先）。"""

        self.require_config(cfg)
        scope_hash = self.scope_hash(cfg, scope)
        if self.is_complete(cfg, scope):
            return V4ScopeBinding(
                scope=scope,
                scope_hash=scope_hash,
                source_config_hash=cfg.config_hash,
                run_root=self.run_root(cfg.config_hash),
                inherited=False,
            )
        candidates = [
            record
            for record in self.entries(cfg)
            if str(record.get("config_hash")) != cfg.config_hash
            and str((record.get("scopes") or {}).get(scope, {}).get("scope_hash") or "") == scope_hash
        ]
        candidates.sort(key=lambda record: str(record.get("frozen_at") or ""), reverse=True)
        for record in candidates:
            source = str(record["config_hash"])
            if not self.is_complete(cfg, scope, config_hash=source):
                continue
            expected = dict(record["scopes"][scope]["artifact_hashes"])
            actual = self.artifact_hashes(cfg, scope, config_hash=source)
            drift = sorted(name for name, value in expected.items() if actual.get(name) != value)
            if drift:
                raise V4LineageError(f"祖先 run {source[:12]} 的 scope={scope} 产物已漂移: {drift[:8]}")
            return V4ScopeBinding(
                scope=scope,
                scope_hash=scope_hash,
                source_config_hash=source,
                run_root=self.run_root(source),
                inherited=True,
            )
        raise V4LineageError(
            f"scope={scope} 既无本 config 产物，也无同指纹祖先可继承；"
            f"scope_hash={scope_hash[:12]}，请先在产出该 scope 的 config 下执行 lineage-freeze"
        )

    def accepted_config_hashes(
        self,
        cfg: V4ProjectConfig,
        scope: str,
    ) -> tuple[str, ...]:
        """该 scope 产物允许携带的 config_hash 集合（自身 + 继承来源）。"""

        self.require_config(cfg)
        try:
            binding = self.resolve(cfg, scope)
        except V4LineageError:
            return (cfg.config_hash,)
        if binding.inherited:
            return (binding.source_config_hash, cfg.config_hash)
        return (cfg.config_hash,)

    def scope_root(
        self,
        cfg: V4ProjectConfig,
        scope: str,
    ) -> Path:
        """该 scope 的读写根：已完成时指向产出它的 run，否则指向当前 run。"""

        self.require_config(cfg)
        try:
            return self.resolve(cfg, scope).run_root
        except V4LineageError:
            return self.run_root(cfg.config_hash)

    def require_accepted(
        self,
        cfg: V4ProjectConfig,
        scope: str,
        config_hash: Any,
        *,
        label: str,
    ) -> None:
        self.require_config(cfg)
        accepted = self.accepted_config_hashes(cfg, scope)
        if str(config_hash) not in accepted:
            raise V4LineageError(f"{label} config_hash 漂移且不在 scope={scope} 血缘内: {config_hash}")

    def rebind(
        self,
        cfg: V4ProjectConfig,
        *,
        scopes: Sequence[str] = (TOPIC_SCOPE,),
    ) -> dict[str, Any]:
        """把当前 config 绑定到同指纹祖先产物，并落可审计的 rebind 记录。"""

        self.require_config(cfg)
        bindings: dict[str, Any] = {}
        inherits: dict[str, str] = {}
        scope_records: dict[str, Any] = {}
        for scope in scopes:
            binding = self.resolve(cfg, scope)
            bindings[scope] = {
                "scope_hash": binding.scope_hash,
                "source_config_hash": binding.source_config_hash,
                "run_root": str(binding.run_root),
                "inherited": binding.inherited,
            }
            if binding.inherited:
                inherits[scope] = binding.source_config_hash
            scope_records[scope] = {
                "scope_hash": binding.scope_hash,
                "scope_paths": list(SCOPE_PATHS[scope]),
                "artifact_hashes": self.artifact_hashes(
                    cfg,
                    scope,
                    config_hash=binding.source_config_hash,
                ),
            }
        record = {
            "config_hash": cfg.config_hash,
            "config_source_path": str(cfg.source_path),
            "frozen_at": _utc_now(),
            "scopes": scope_records,
            "inherits_from": inherits,
        }
        self._upsert(cfg, record)
        core = {
            "schema_version": "v4_config_lineage_rebind.v1",
            "config_hash": cfg.config_hash,
            "bindings": bindings,
        }
        payload = {**core, "rebind_hash": _hash_json(core)}
        path = _atomic_json(
            self.run_root(cfg.config_hash) / "lineage" / "rebind.json",
            payload,
        )
        return {
            **payload,
            "status": "V4_CONFIG_LINEAGE_REBOUND",
            "rebind_path": str(path),
            "lineage_path": str(self.lineage_path),
        }

    def _upsert(self, cfg: V4ProjectConfig, record: Mapping[str, Any]) -> None:
        self.require_config(cfg)
        existing = [item for item in self.entries(cfg) if str(item.get("config_hash")) != str(record["config_hash"])]
        core = {key: value for key, value in record.items() if key != "entry_hash"}
        entry = {**core, "entry_hash": _hash_json(core)}
        payload = {
            "schema_version": LINEAGE_SCHEMA,
            "entries": sorted(
                [*existing, entry],
                key=lambda item: (str(item.get("frozen_at") or ""), str(item.get("config_hash"))),
            ),
        }
        _atomic_json(self.lineage_path, payload)


def resolve_topic_root(
    cfg: V4ProjectConfig,
    *,
    cache_root: str | Path | None = None,
) -> Path:
    """Topic scope 产物的统一根目录入口（继承优先，未产出时回落当前 run）。"""

    return V4ConfigLineage(cfg, cache_root=cache_root).scope_root(cfg, TOPIC_SCOPE)


def accepted_topic_config_hashes(cfg: V4ProjectConfig) -> tuple[str, ...]:
    return V4ConfigLineage(cfg).accepted_config_hashes(cfg, TOPIC_SCOPE)


def require_topic_config_hash(
    cfg: V4ProjectConfig,
    config_hash: Any,
    *,
    label: str,
) -> None:
    accepted = accepted_topic_config_hashes(cfg)
    if str(config_hash) not in accepted:
        raise V4LineageError(f"{label} config_hash 漂移且不在 topic 血缘内: {config_hash}")


__all__ = [
    "SCOPE_PATHS",
    "SCOPE_REQUIRED_ARTIFACTS",
    "TOPIC_SCOPE",
    "V4ConfigLineage",
    "V4LineageError",
    "V4ScopeBinding",
    "accepted_topic_config_hashes",
    "require_topic_config_hash",
    "resolve_topic_root",
]

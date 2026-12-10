"""16 Bundle 原子 checkpoint、barrier resume 与年度热启动身份。"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from quant_core.runtime import resolve_cache_dir

from .bundles import V4BundleError, V4BundleInitializer
from .config import V4ConfigBound, V4ProjectConfig
from .contracts import V4SkillBundle


class V4CheckpointError(RuntimeError):
    """Checkpoint 不完整、身份漂移或原子写入失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _atomic_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    _atomic_bytes(
        path,
        json.dumps(
            dict(value),
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        ).encode("utf-8"),
    )


def _bundle_dict(bundle: V4SkillBundle) -> dict[str, Any]:
    return {
        "node_id": bundle.node_id,
        "layer": bundle.layer,
        "node_seed": bundle.node_seed,
        "role_contract": bundle.role_contract,
        "method_block": bundle.method_block,
        "operator_prototype": bundle.operator_prototype,
        "beta_binding": bundle.beta_binding,
        "references": [list(item) for item in bundle.references],
        "scripts": [list(item) for item in bundle.scripts],
        "templates": [list(item) for item in bundle.templates],
        "bundle_hash": bundle.bundle_hash,
    }


def _bundle_from_dict(value: Mapping[str, Any]) -> V4SkillBundle:
    return V4SkillBundle(
        node_id=str(value["node_id"]),
        layer=str(value["layer"]),
        node_seed=str(value["node_seed"]),
        role_contract=str(value["role_contract"]),
        method_block=str(value["method_block"]),
        operator_prototype=str(value["operator_prototype"]),
        beta_binding=(
            str(value["beta_binding"])
            if value.get("beta_binding") is not None
            else None
        ),
        references=tuple((str(item[0]), str(item[1])) for item in value["references"]),
        scripts=tuple((str(item[0]), str(item[1])) for item in value["scripts"]),
        templates=tuple((str(item[0]), str(item[1])) for item in value["templates"]),
        bundle_hash=str(value["bundle_hash"]),
    )


class V4CheckpointManager(V4ConfigBound):
    """Checkpoint 是完整 16 Bundle 目录；不存在部分节点提交。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        if root is None:
            namespace = str(cfg.get(cfg, "project.cache_namespace"))
            base = resolve_cache_dir("panyue", "agent", namespace)
            self._root = base / "runs" / cfg.config_hash / "training"
        else:
            self._root = Path(root).expanduser().resolve()
        self._initializer = V4BundleInitializer(cfg)

    @property
    def root(self) -> Path:
        return self._root

    def commit(
        self,
        cfg: V4ProjectConfig,
        bundles: Sequence[V4SkillBundle],
        *,
        checkpoint_kind: str,
        window_id: str,
        parent_checkpoint_hash: str | None,
        identity: Mapping[str, Any],
        optimizer_state: Mapping[str, Any],
    ) -> tuple[Path, str]:
        self.require_config(cfg)
        self._initializer.validate(cfg, bundles)
        identity_payload = dict(identity)
        if identity_payload.get("config_hash") != cfg.config_hash:
            raise V4CheckpointError("checkpoint identity 缺失/漂移 config_hash")
        manifest_core = {
            "schema_version": str(cfg.get(cfg, "checkpoint.schema_version")),
            "checkpoint_kind": checkpoint_kind,
            "config_hash": cfg.config_hash,
            "window_id": window_id,
            "parent_checkpoint_hash": parent_checkpoint_hash,
            "identity": identity_payload,
            "bundle_count": len(bundles),
            "bundle_hashes": {
                bundle.node_id: bundle.bundle_hash for bundle in bundles
            },
            "optimizer_state": dict(optimizer_state),
            "initializer_generator_hash": self._initializer.generator_hash,
        }
        checkpoint_hash = _hash_json(manifest_core)
        manifest = {**manifest_core, "checkpoint_hash": checkpoint_hash}
        final = self._root / "checkpoints" / checkpoint_hash
        if final.exists():
            self._verify_directory(cfg, final, checkpoint_hash)
            self._write_latest(cfg, checkpoint_hash, checkpoint_kind, window_id)
            return final, checkpoint_hash

        final.parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(
            tempfile.mkdtemp(
                prefix=f".{checkpoint_hash}.",
                suffix=".tmp",
                dir=final.parent,
            )
        )
        try:
            bundle_root = temporary / "bundles"
            for bundle in bundles:
                self._write_bundle(bundle_root / bundle.node_id, bundle)
            _atomic_json(temporary / "manifest.json", manifest)
            self._fsync_tree(temporary)
            os.replace(temporary, final)
            self._fsync_directory(final.parent)
        except Exception:
            if temporary.exists():
                shutil.rmtree(temporary)
            raise
        self._verify_directory(cfg, final, checkpoint_hash)
        self._write_latest(cfg, checkpoint_hash, checkpoint_kind, window_id)
        return final, checkpoint_hash

    def load(
        self,
        cfg: V4ProjectConfig,
        checkpoint_hash: str,
    ) -> tuple[tuple[V4SkillBundle, ...], dict[str, Any]]:
        self.require_config(cfg)
        path = self._root / "checkpoints" / str(checkpoint_hash)
        manifest = self._verify_directory(cfg, path, str(checkpoint_hash))
        bundles = tuple(
            _bundle_from_dict(
                json.loads(
                    (path / "bundles" / node_id / "bundle.json").read_text(
                        encoding="utf-8"
                    )
                )
            )
            for node_id in sorted(manifest["bundle_hashes"])
        )
        try:
            self._initializer.validate(cfg, bundles)
        except V4BundleError as exc:
            raise V4CheckpointError(
                f"checkpoint Bundle 内容校验失败: {exc}"
            ) from exc
        return bundles, manifest

    def latest(
        self,
        cfg: V4ProjectConfig,
    ) -> tuple[tuple[V4SkillBundle, ...], dict[str, Any]] | None:
        self.require_config(cfg)
        path = self._root / "latest.json"
        if not path.exists():
            return None
        latest = json.loads(path.read_text(encoding="utf-8"))
        if latest.get("config_hash") != cfg.config_hash:
            raise V4CheckpointError("latest checkpoint config 漂移")
        return self.load(cfg, str(latest["checkpoint_hash"]))

    def write_resume(
        self,
        cfg: V4ProjectConfig,
        window_id: str,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        payload = {
            "schema_version": "skill_bundle_window_resume.v4",
            "config_hash": cfg.config_hash,
            "window_id": window_id,
            "state": dict(state),
        }
        payload["resume_hash"] = _hash_json(payload)
        path = self._root / "resume" / f"{window_id}.resume.json"
        _atomic_json(path, payload)
        return path

    def load_resume(
        self,
        cfg: V4ProjectConfig,
        window_id: str,
    ) -> dict[str, Any] | None:
        self.require_config(cfg)
        path = self._root / "resume" / f"{window_id}.resume.json"
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        expected = str(payload.pop("resume_hash", ""))
        if payload.get("config_hash") != cfg.config_hash:
            raise V4CheckpointError("resume config 漂移")
        if payload.get("window_id") != window_id:
            raise V4CheckpointError("resume window_id 漂移")
        if expected != _hash_json(payload):
            raise V4CheckpointError("resume hash 漂移")
        return {**payload, "resume_hash": expected}

    def clear_resume(
        self,
        cfg: V4ProjectConfig,
        window_id: str,
    ) -> None:
        self.require_config(cfg)
        (self._root / "resume" / f"{window_id}.resume.json").unlink(
            missing_ok=True
        )

    def resolve_start(
        self,
        cfg: V4ProjectConfig,
        *,
        window_id: str,
        previous_accepted_checkpoint_hash: str | None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        resume = self.load_resume(cfg, window_id)
        if resume is not None:
            return {"source": "active_resume", "resume": resume}
        if previous_accepted_checkpoint_hash:
            bundles, manifest = self.load(cfg, previous_accepted_checkpoint_hash)
            del bundles
            return {"source": "previous_accepted_checkpoint", "manifest": manifest}
        return {"source": "v4_initialization"}

    def mark_accepted(
        self,
        cfg: V4ProjectConfig,
        model_year: int,
        checkpoint_hash: str,
        *,
        historical_test_loss: float,
        previous_best_loss: float | None,
    ) -> Path:
        self.require_config(cfg)
        current = self.accepted(cfg, model_year)
        path = self._root / "accepted" / f"{int(model_year)}.json"
        if (
            current is not None
            and str(current["checkpoint_hash"]) == str(checkpoint_hash)
            and float(current["historical_test_loss"])
            == float(historical_test_loss)
        ):
            return path
        effective_previous = previous_best_loss
        if current is not None:
            current_loss = float(current["historical_test_loss"])
            if effective_previous is None:
                effective_previous = current_loss
            if abs(float(effective_previous) - current_loss) > 1e-15:
                raise V4CheckpointError(
                    "previous_best_loss 与现有 accepted pointer 不一致"
                )
        if effective_previous is not None and not (
            historical_test_loss < effective_previous
        ):
            raise V4CheckpointError(
                "accepted checkpoint 要求 historical-test loss 严格改善"
            )
        self._verify_directory(
            cfg,
            self._root / "checkpoints" / checkpoint_hash,
            checkpoint_hash,
        )
        payload = {
            "schema_version": "skill_bundle_accepted_checkpoint.v4",
            "config_hash": cfg.config_hash,
            "model_year": int(model_year),
            "checkpoint_hash": checkpoint_hash,
            "historical_test_loss": float(historical_test_loss),
            "previous_best_loss": (
                float(effective_previous)
                if effective_previous is not None
                else None
            ),
        }
        payload["acceptance_hash"] = _hash_json(payload)
        _atomic_json(path, payload)
        return path

    def write_epoch_resume(
        self,
        cfg: V4ProjectConfig,
        epoch_id: str,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        payload = {
            "schema_version": "skill_bundle_epoch_resume.v4",
            "config_hash": cfg.config_hash,
            "epoch_id": str(epoch_id),
            "state": dict(state),
        }
        payload["resume_hash"] = _hash_json(payload)
        path = self._root / "epochs" / f"{epoch_id}.resume.json"
        _atomic_json(path, payload)
        return path

    def load_epoch_resume(
        self,
        cfg: V4ProjectConfig,
        epoch_id: str,
    ) -> dict[str, Any] | None:
        self.require_config(cfg)
        path = self._root / "epochs" / f"{epoch_id}.resume.json"
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        expected = str(payload.pop("resume_hash", ""))
        if payload.get("config_hash") != cfg.config_hash:
            raise V4CheckpointError("epoch resume config 漂移")
        if payload.get("epoch_id") != str(epoch_id):
            raise V4CheckpointError("epoch resume id 漂移")
        if expected != _hash_json(payload):
            raise V4CheckpointError("epoch resume hash 漂移")
        return {**payload, "resume_hash": expected}

    def complete_epoch(
        self,
        cfg: V4ProjectConfig,
        epoch_id: str,
        result: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        payload = {
            "schema_version": "skill_bundle_epoch_result.v4",
            "config_hash": cfg.config_hash,
            "epoch_id": str(epoch_id),
            "result": dict(result),
        }
        payload["result_hash"] = _hash_json(payload)
        path = self._root / "epochs" / f"{epoch_id}.result.json"
        if path.exists():
            current = json.loads(path.read_text(encoding="utf-8"))
            if current != payload:
                raise V4CheckpointError("已完成 epoch result 内容漂移")
        else:
            _atomic_json(path, payload)
        (self._root / "epochs" / f"{epoch_id}.resume.json").unlink(
            missing_ok=True
        )
        return path

    def accepted(
        self,
        cfg: V4ProjectConfig,
        model_year: int,
    ) -> dict[str, Any] | None:
        self.require_config(cfg)
        path = self._root / "accepted" / f"{int(model_year)}.json"
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        expected = str(payload.pop("acceptance_hash", ""))
        if payload.get("config_hash") != cfg.config_hash:
            raise V4CheckpointError("accepted pointer config 漂移")
        if int(payload.get("model_year")) != int(model_year):
            raise V4CheckpointError("accepted pointer model_year 漂移")
        if expected != _hash_json(payload):
            raise V4CheckpointError("accepted pointer hash 漂移")
        return {**payload, "acceptance_hash": expected}

    def _write_bundle(self, path: Path, bundle: V4SkillBundle) -> None:
        path.mkdir(parents=True, exist_ok=False)
        skill = (
            "# Skill Bundle\n\n"
            "<!-- FROZEN_ROLE_CONTRACT_START -->\n"
            + bundle.role_contract.rstrip()
            + "\n<!-- FROZEN_ROLE_CONTRACT_END -->\n\n"
            "<!-- TRAINABLE_METHOD_BLOCK_START -->\n"
            + bundle.method_block.rstrip()
            + "\n<!-- TRAINABLE_METHOD_BLOCK_END -->\n"
        )
        _atomic_bytes(path / "SKILL.md", skill.encode("utf-8"))
        for directory, values in (
            ("references", bundle.references),
            ("scripts", bundle.scripts),
            ("templates", bundle.templates),
        ):
            target = path / directory
            target.mkdir(parents=True, exist_ok=True)
            for name, content in values:
                relative = Path(name)
                if relative.is_absolute() or ".." in relative.parts:
                    raise V4CheckpointError(f"Bundle 资产路径非法: {name}")
                _atomic_bytes(target / relative, content.encode("utf-8"))
        _atomic_json(path / "bundle.json", _bundle_dict(bundle))

    def _verify_directory(
        self,
        cfg: V4ProjectConfig,
        path: Path,
        checkpoint_hash: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        manifest_path = path / "manifest.json"
        if not manifest_path.is_file():
            raise V4CheckpointError(f"checkpoint manifest 缺失: {path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("checkpoint_hash") != checkpoint_hash:
            raise V4CheckpointError("checkpoint 路径与 manifest hash 不一致")
        core = dict(manifest)
        core.pop("checkpoint_hash", None)
        if _hash_json(core) != checkpoint_hash:
            raise V4CheckpointError("checkpoint manifest 内容 hash 漂移")
        if manifest.get("config_hash") != cfg.config_hash:
            raise V4CheckpointError("checkpoint config 漂移")
        hashes = manifest.get("bundle_hashes")
        if not isinstance(hashes, Mapping):
            raise V4CheckpointError("checkpoint bundle_hashes 非 mapping")
        expected_count = int(cfg.get(cfg, "checkpoint.bundle_count"))
        if len(hashes) != expected_count:
            raise V4CheckpointError("checkpoint 不是完整 16 Bundle")
        for node_id, expected_hash in hashes.items():
            bundle_path = path / "bundles" / str(node_id) / "bundle.json"
            if not bundle_path.is_file():
                raise V4CheckpointError(f"checkpoint Bundle 缺失: {node_id}")
            bundle = _bundle_from_dict(
                json.loads(bundle_path.read_text(encoding="utf-8"))
            )
            if bundle.bundle_hash != expected_hash:
                raise V4CheckpointError(f"checkpoint Bundle hash 漂移: {node_id}")
        return manifest

    def _write_latest(
        self,
        cfg: V4ProjectConfig,
        checkpoint_hash: str,
        checkpoint_kind: str,
        window_id: str,
    ) -> None:
        self.require_config(cfg)
        _atomic_json(
            self._root / "latest.json",
            {
                "schema_version": "skill_bundle_latest_pointer.v4",
                "config_hash": cfg.config_hash,
                "checkpoint_hash": checkpoint_hash,
                "checkpoint_kind": checkpoint_kind,
                "window_id": window_id,
            },
        )

    def _fsync_tree(self, path: Path) -> None:
        for file_path in sorted(item for item in path.rglob("*") if item.is_file()):
            with file_path.open("rb") as handle:
                os.fsync(handle.fileno())
        for directory in sorted(
            (item for item in path.rglob("*") if item.is_dir()),
            key=lambda item: len(item.parts),
            reverse=True,
        ):
            self._fsync_directory(directory)
        self._fsync_directory(path)

    def _fsync_directory(self, path: Path) -> None:
        descriptor = os.open(path, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


__all__ = ["V4CheckpointError", "V4CheckpointManager"]

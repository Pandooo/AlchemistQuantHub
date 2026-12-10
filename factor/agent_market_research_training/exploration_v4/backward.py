"""RichLossAtom 路由、16 个 Bundle Optimizer 与 16/16 原子 step。"""

from __future__ import annotations

import ast
import hashlib
import json
from collections.abc import Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from .bundles import V4BundleError, V4BundleInitializer, bundle_map
from .checkpoint import V4CheckpointManager
from .config import V4ConfigBound, V4ProjectConfig
from .contracts import (
    V4ContractError,
    V4LossResult,
    V4RichLossAtom,
    V4SkillBundle,
    V4SkillBundlePatch,
    V4StepResult,
)
from .runtime import V4ModelRuntime


class V4BackwardError(V4ContractError):
    """Atom 路由、Patch 或原子 Bundle Gate 失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _asset_pairs(value: Any, *, label: str) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, list):
        raise V4BackwardError(f"{label} 必须为 list")
    result: list[tuple[str, str]] = []
    for item in value:
        if not isinstance(item, list) or len(item) != 2:
            raise V4BackwardError(f"{label} item 必须为 [name, content]")
        name, content = str(item[0]), str(item[1])
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise V4BackwardError(f"{label} 路径非法: {name}")
        result.append((name, content))
    if len({name for name, _ in result}) != len(result):
        raise V4BackwardError(f"{label} 文件名重复")
    return tuple(result)


class V4AtomRouter(V4ConfigBound):
    """确定性把完整 Atom 集编译为 16 个无 top-k 梯度视图。"""

    def route(
        self,
        cfg: V4ProjectConfig,
        bundles: Sequence[V4SkillBundle],
        atoms: Sequence[V4RichLossAtom],
        *,
        unknown_content_hashes: Sequence[str] = (),
    ) -> Mapping[str, tuple[V4RichLossAtom, ...]]:
        self.require_config(cfg)
        unknown = set(map(str, unknown_content_hashes))
        if any(set(atom.evidence_hashes) & unknown for atom in atoms):
            raise V4BackwardError("UNKNOWN content hash 进入 AtomRouter")
        result: dict[str, tuple[V4RichLossAtom, ...]] = {}
        for bundle in bundles:
            if bundle.layer == "workflow":
                selected = tuple(atom for atom in atoms if atom.workflow_broadcast)
            else:
                selected = tuple(
                    atom for atom in atoms if bundle.node_id in atom.target_node_ids
                )
            result[bundle.node_id] = selected
        if set(result) != {bundle.node_id for bundle in bundles}:
            raise V4BackwardError("AtomRouter 节点未闭合")
        return result


class V4BundleOptimizer(V4ConfigBound):
    """实现 zero_grad → backward → step 的非权重语义优化。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        runtime: V4ModelRuntime,
        checkpoint: V4CheckpointManager,
    ) -> None:
        super().__init__(cfg)
        self._runtime = runtime
        self._checkpoint = checkpoint
        self._initializer = V4BundleInitializer(cfg)
        self._router = V4AtomRouter(cfg)

    def zero_grad(
        self,
        cfg: V4ProjectConfig,
        window_id: str,
        bundles: Sequence[V4SkillBundle],
        *,
        window_identity: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        self._initializer.validate(cfg, bundles)
        identity = dict(window_identity)
        if identity.get("config_hash") != cfg.config_hash:
            raise V4BackwardError("zero_grad window identity 缺 config_hash")
        return self._checkpoint.write_resume(
            cfg,
            window_id,
            {
                "stage": "zero_grad",
                "window_identity": identity,
                "bundle_hashes": {
                    bundle.node_id: bundle.bundle_hash for bundle in bundles
                },
                "atoms": [],
                "patches": [],
                "scratch_state": {},
            },
        )

    def backward(
        self,
        cfg: V4ProjectConfig,
        window_id: str,
        bundles: Sequence[V4SkillBundle],
        loss: V4LossResult,
        *,
        unknown_content_hashes: Sequence[str] = (),
        window_identity: Mapping[str, Any],
    ) -> tuple[V4SkillBundlePatch, ...]:
        self.require_config(cfg)
        self._initializer.validate(cfg, bundles)
        routed = self._router.route(
            cfg,
            bundles,
            loss.atoms,
            unknown_content_hashes=unknown_content_hashes,
        )
        bundle_by_id = bundle_map(cfg, bundles)
        patches: dict[str, V4SkillBundlePatch] = {}
        errors: list[str] = []
        with ThreadPoolExecutor(
            max_workers=len(bundles),
            thread_name_prefix="v4-bundle-optimizer",
        ) as pool:
            futures: dict[Future[V4SkillBundlePatch], str] = {
                pool.submit(
                    self._optimize_node,
                    cfg,
                    window_id,
                    bundle,
                    routed[bundle.node_id],
                ): bundle.node_id
                for bundle in bundles
            }
            for future in as_completed(futures):
                node_id = futures[future]
                try:
                    patches[node_id] = future.result()
                except Exception as exc:  # noqa: BLE001 - 汇总 16 optimizer
                    errors.append(f"{node_id}: {type(exc).__name__}: {exc}")
        if errors or set(patches) != set(bundle_by_id):
            self._checkpoint.write_resume(
                cfg,
                window_id,
                {
                    "stage": "backward_failed",
                    "window_identity": dict(window_identity),
                    "successful_patch_nodes": sorted(patches),
                    "errors": sorted(errors),
                },
            )
            raise V4BackwardError(
                "16 optimizer barrier 未闭合: " + "; ".join(sorted(errors))
            )
        ordered = tuple(patches[bundle.node_id] for bundle in bundles)
        self._checkpoint.write_resume(
            cfg,
            window_id,
            {
                "stage": "backward_complete",
                "window_identity": dict(window_identity),
                "bundle_hashes": {
                    bundle.node_id: bundle.bundle_hash for bundle in bundles
                },
                "patches": [self._patch_payload(patch) for patch in ordered],
                "loss": {
                    "semantic_mse": loss.semantic_mse,
                    "reaction": loss.reaction,
                    "beta_correlation": loss.beta_correlation,
                    "total": loss.total,
                },
            },
        )
        return ordered

    def step(
        self,
        cfg: V4ProjectConfig,
        window_id: str,
        bundles: Sequence[V4SkillBundle],
        patches: Sequence[V4SkillBundlePatch],
        *,
        checkpoint_identity: Mapping[str, Any],
        parent_checkpoint_hash: str | None,
        forbidden_memory_terms: Sequence[str] = (),
    ) -> V4StepResult:
        self.require_config(cfg)
        previous = tuple(
            (bundle.node_id, bundle.bundle_hash) for bundle in bundles
        )
        rejected = self._validate_patch_set(
            cfg,
            bundles,
            patches,
            forbidden_memory_terms=forbidden_memory_terms,
        )
        if rejected:
            self._checkpoint.write_resume(
                cfg,
                window_id,
                {
                    "stage": "step_rejected",
                    "rejected_nodes": [list(item) for item in rejected],
                    "patches": [self._patch_payload(patch) for patch in patches],
                },
            )
            return V4StepResult(
                committed=False,
                previous_bundle_hashes=previous,
                next_bundle_hashes=previous,
                patch_hashes=tuple(
                    (patch.node_id, _hash_json(self._patch_payload(patch)))
                    for patch in patches
                ),
                rejected_nodes=rejected,
                checkpoint_path=None,
                checkpoint_hash=None,
            )
        try:
            next_bundles = self._initializer.apply_patches(cfg, bundles, patches)
        except V4BundleError as exc:
            rejected = (("__collective__", str(exc)),)
            self._checkpoint.write_resume(
                cfg,
                window_id,
                {
                    "stage": "step_rejected_collective",
                    "rejected_nodes": [list(item) for item in rejected],
                    "patches": [self._patch_payload(patch) for patch in patches],
                },
            )
            return V4StepResult(
                committed=False,
                previous_bundle_hashes=previous,
                next_bundle_hashes=previous,
                patch_hashes=tuple(
                    (patch.node_id, _hash_json(self._patch_payload(patch)))
                    for patch in patches
                ),
                rejected_nodes=rejected,
                checkpoint_path=None,
                checkpoint_hash=None,
            )
        path, checkpoint_hash = self._checkpoint.commit(
            cfg,
            next_bundles,
            checkpoint_kind="window_step",
            window_id=window_id,
            parent_checkpoint_hash=parent_checkpoint_hash,
            identity=checkpoint_identity,
            optimizer_state={
                "zero_grad": True,
                "backward": True,
                "step": True,
                "patch_hashes": {
                    patch.node_id: _hash_json(self._patch_payload(patch))
                    for patch in patches
                },
            },
        )
        self._checkpoint.clear_resume(cfg, window_id)
        return V4StepResult(
            committed=True,
            previous_bundle_hashes=previous,
            next_bundle_hashes=tuple(
                (bundle.node_id, bundle.bundle_hash) for bundle in next_bundles
            ),
            patch_hashes=tuple(
                (patch.node_id, _hash_json(self._patch_payload(patch)))
                for patch in patches
            ),
            rejected_nodes=(),
            checkpoint_path=str(path),
            checkpoint_hash=checkpoint_hash,
        )

    def _optimize_node(
        self,
        cfg: V4ProjectConfig,
        window_id: str,
        bundle: V4SkillBundle,
        atoms: Sequence[V4RichLossAtom],
    ) -> V4SkillBundlePatch:
        self.require_config(cfg)
        request = {
            "schema_version": "bundle_optimizer_request.v4",
            "window_id": window_id,
            "node_id": bundle.node_id,
            "layer": bundle.layer,
            "base_bundle_hash": bundle.bundle_hash,
            "role_contract_hash": hashlib.sha256(
                bundle.role_contract.encode("utf-8")
            ).hexdigest(),
            "operator_prototype": bundle.operator_prototype,
            "method_block": bundle.method_block,
            "references": [list(item) for item in bundle.references],
            "scripts": [list(item) for item in bundle.scripts],
            "templates": [list(item) for item in bundle.templates],
            "atoms": [self._atom_payload(atom) for atom in atoms],
            "allowed_mutation": [
                "method_block",
                "references",
                "scripts",
                "templates",
            ],
        }
        invocation = self._runtime.invoke(
            cfg,
            request,
            call_id=f"{window_id}:optimizer:{bundle.node_id}",
            node_id=f"optimizer:{bundle.node_id}",
            model_role="optimizer",
            bundle=bundle,
        )
        payload = invocation.payload
        if str(payload.get("node_id") or "") != bundle.node_id:
            raise V4BackwardError("Optimizer node_id 漂移")
        if str(payload.get("base_bundle_hash") or "") != bundle.bundle_hash:
            raise V4BackwardError("Optimizer base_bundle_hash 漂移")
        consumed = tuple(map(str, payload.get("consumed_atom_ids") or ()))
        expected_atoms = tuple(atom.atom_id for atom in atoms)
        if consumed != expected_atoms:
            raise V4BackwardError(
                f"Optimizer Atom coverage 未闭合: {bundle.node_id}"
            )
        method_block = str(payload.get("method_block") or "").strip()
        if not method_block:
            raise V4BackwardError("Optimizer method_block 为空")
        return V4SkillBundlePatch(
            node_id=bundle.node_id,
            base_bundle_hash=bundle.bundle_hash,
            method_block=method_block,
            references=_asset_pairs(payload.get("references"), label="references"),
            scripts=_asset_pairs(payload.get("scripts"), label="scripts"),
            templates=_asset_pairs(payload.get("templates"), label="templates"),
            consumed_atom_ids=consumed,
            optimizer_response_hash=invocation.response_hash,
        )

    def _validate_patch_set(
        self,
        cfg: V4ProjectConfig,
        bundles: Sequence[V4SkillBundle],
        patches: Sequence[V4SkillBundlePatch],
        *,
        forbidden_memory_terms: Sequence[str],
    ) -> tuple[tuple[str, str], ...]:
        self.require_config(cfg)
        current = {bundle.node_id: bundle for bundle in bundles}
        patch_map = {patch.node_id: patch for patch in patches}
        rejected: list[tuple[str, str]] = []
        if len(patch_map) != len(patches):
            rejected.append(("__set__", "Patch node_id 重复"))
        if set(current) != set(patch_map):
            rejected.append(("__set__", "Patch 必须 16/16 闭合"))
        normalized_forbidden = tuple(
            value.casefold().strip()
            for value in map(str, forbidden_memory_terms)
            if value.strip()
        )
        for node_id, patch in patch_map.items():
            bundle = current.get(node_id)
            if bundle is None:
                continue
            if patch.base_bundle_hash != bundle.bundle_hash:
                rejected.append((node_id, "base_bundle_hash 漂移"))
            text = "\n".join(
                [
                    patch.method_block,
                    *(content for _, content in patch.references),
                    *(content for _, content in patch.scripts),
                    *(content for _, content in patch.templates),
                ]
            ).casefold()
            matched = next(
                (value for value in normalized_forbidden if value in text),
                None,
            )
            if matched:
                rejected.append((node_id, f"命中禁止记忆项: {matched[:80]}"))
            for name, content in patch.scripts:
                if name.endswith(".py"):
                    try:
                        ast.parse(content, filename=name)
                    except SyntaxError as exc:
                        rejected.append((node_id, f"script 语法错误: {exc}"))
        return tuple(sorted(set(rejected)))

    def _atom_payload(self, atom: V4RichLossAtom) -> dict[str, Any]:
        return {
            "atom_id": atom.atom_id,
            "window_id": atom.window_id,
            "topic_code": atom.topic_code,
            "source_loss": atom.source_loss,
            "target_node_ids": list(atom.target_node_ids),
            "observed_gap": atom.observed_gap,
            "desired_delta": atom.desired_delta,
            "preserve_requirement": atom.preserve_requirement,
            "evidence_hashes": list(atom.evidence_hashes),
            "severity": atom.severity,
            "confidence": atom.confidence,
            "suggested_slot": atom.suggested_slot,
            "workflow_broadcast": atom.workflow_broadcast,
        }

    def _patch_payload(self, patch: V4SkillBundlePatch) -> dict[str, Any]:
        return {
            "node_id": patch.node_id,
            "base_bundle_hash": patch.base_bundle_hash,
            "method_block": patch.method_block,
            "references": [list(item) for item in patch.references],
            "scripts": [list(item) for item in patch.scripts],
            "templates": [list(item) for item in patch.templates],
            "consumed_atom_ids": list(patch.consumed_atom_ids),
            "optimizer_response_hash": patch.optimizer_response_hash,
        }


__all__ = ["V4AtomRouter", "V4BackwardError", "V4BundleOptimizer"]

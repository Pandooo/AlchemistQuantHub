"""16 个可训练 Skill Bundle 的确定性初始化与语义独立门。"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from .config import V4ConfigBound, V4ProjectConfig
from .contracts import V4ContractError, V4SkillBundle, V4SkillBundlePatch


class V4BundleError(V4ContractError):
    """Bundle 初始化、低相关或补丁合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _bundle_payload(bundle: V4SkillBundle) -> dict[str, Any]:
    return {
        "node_id": bundle.node_id,
        "layer": bundle.layer,
        "node_seed": bundle.node_seed,
        "role_contract": bundle.role_contract,
        "method_block": bundle.method_block,
        "operator_prototype": bundle.operator_prototype,
        "beta_binding": bundle.beta_binding,
        "references": list(bundle.references),
        "scripts": list(bundle.scripts),
        "templates": list(bundle.templates),
    }


def _with_hash(bundle: V4SkillBundle) -> V4SkillBundle:
    return replace(bundle, bundle_hash=_hash_text(_canonical_json(_bundle_payload(bundle))))


def _ngrams(value: str, size: int = 2) -> Counter[str]:
    compact = "".join(value.casefold().split())
    if not compact:
        return Counter()
    if len(compact) < size:
        return Counter({compact: 1})
    return Counter(compact[index : index + size] for index in range(len(compact) - size + 1))


def _cosine(left: Counter[str], right: Counter[str]) -> float:
    if not left or not right:
        return 0.0
    dot = sum(value * right.get(key, 0) for key, value in left.items())
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    return dot / (left_norm * right_norm) if left_norm and right_norm else 0.0


def _blueprint_path() -> Path:
    return Path(__file__).resolve().parent / "prompts" / "bundle_blueprints.v1.json"


def _load_blueprints() -> dict[str, Any]:
    path = _blueprint_path()
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "skill_bundle_blueprints.v1":
        raise V4BundleError("Bundle blueprint schema 漂移")
    return payload


def _node_seed(global_seed: str, node_id: str, schema_version: str) -> str:
    return _hash_text(f"{global_seed}\x1f{node_id}\x1f{schema_version}")


def _seeded_method(seed: str, core: str) -> str:
    clauses = [
        "先确认 PIT 边界、研究对象和证据可见性。",
        "执行本节点的唯一职责，不替代其他视角。",
        "最后记录反证、未知项、证据哈希与置信度。",
    ]
    random.Random(int(seed[:16], 16)).shuffle(clauses)
    return "\n".join([*clauses, core.strip()]).strip()


class V4BundleInitializer(V4ConfigBound):
    """由单一 config、冻结蓝图和 seed 重建 8+4+4 Bundle。"""

    def __init__(self, cfg: V4ProjectConfig) -> None:
        super().__init__(cfg)
        self._blueprints = _load_blueprints()
        self._blueprint_hash = _hash_text(_canonical_json(self._blueprints))

    @property
    def generator_hash(self) -> str:
        return self._blueprint_hash

    def initialize(self, cfg: V4ProjectConfig) -> tuple[V4SkillBundle, ...]:
        self.require_config(cfg)
        global_seed = cfg.config_hash
        schema_version = str(cfg.get(cfg, "checkpoint.schema_version"))
        role_base = str(self._blueprints["role_contract"])
        reference = str(self._blueprints["reference"])
        report_template = str(self._blueprints["report_template"])
        bundles: list[V4SkillBundle] = []

        workflow_ids = tuple(map(str, cfg.get(cfg, "workflow.workflow_nodes")))
        workflow_blueprints = self._blueprints["workflow"]
        if set(workflow_ids) != set(workflow_blueprints):
            raise V4BundleError("config Workflow 节点与初始化蓝图不一致")
        for node_id in workflow_ids:
            seed = _node_seed(global_seed, node_id, schema_version)
            blueprint = workflow_blueprints[node_id]
            bundles.append(
                _with_hash(
                    V4SkillBundle(
                        node_id=node_id,
                        layer="workflow",
                        node_seed=seed,
                        role_contract=(
                            f"{role_base}\n节点：{node_id}；层：workflow；"
                            "必须逐 Topic 输出，允许 PIT 安全 UNKNOWN 辅助检索。"
                        ),
                        method_block=_seeded_method(seed, str(blueprint["method"])),
                        operator_prototype=str(blueprint["prototype"]),
                        beta_binding=None,
                        references=(("methodology.md", reference),),
                        scripts=(),
                        templates=(),
                        bundle_hash="",
                    )
                )
            )

        beta_anchors = tuple(map(str, cfg.get(cfg, "workflow.beta_method_anchors")))
        beta_blueprints = self._blueprints["beta"]
        if set(beta_anchors) != set(beta_blueprints):
            raise V4BundleError("config Beta 锚与初始化蓝图不一致")
        for index, anchor in enumerate(beta_anchors, start=1):
            node_id = f"beta_{index:02d}"
            seed = _node_seed(global_seed, node_id, schema_version)
            blueprint = beta_blueprints[anchor]
            bundles.append(
                _with_hash(
                    V4SkillBundle(
                        node_id=node_id,
                        layer="beta",
                        node_seed=seed,
                        role_contract=(
                            f"{role_base}\n节点：{node_id}；层：beta；"
                            "读取全部 Workflow 输出，每个 Topic 只提炼一个核心矛盾。"
                        ),
                        method_block=_seeded_method(seed, str(blueprint["method"])),
                        operator_prototype=str(blueprint["prototype"]),
                        beta_binding=None,
                        references=(("methodology.md", reference),),
                        scripts=(),
                        templates=(),
                        bundle_hash="",
                    )
                )
            )

        alpha_count = int(cfg.get(cfg, "workflow.topology.alpha_heads"))
        alpha_blueprint = self._blueprints["alpha"]
        alpha_method = str(alpha_blueprint["method"]).strip()
        for index in range(1, alpha_count + 1):
            node_id = f"alpha_{index:02d}"
            beta_binding = f"beta_{index:02d}"
            seed = _node_seed(global_seed, node_id, schema_version)
            bundles.append(
                _with_hash(
                    V4SkillBundle(
                        node_id=node_id,
                        layer="alpha",
                        node_seed=seed,
                        role_contract=(
                            f"{role_base}\n节点：{node_id}；层：alpha；"
                            f"固定绑定：{beta_binding}；不得替换命题。"
                        ),
                        method_block=alpha_method,
                        operator_prototype=str(alpha_blueprint["prototype"]),
                        beta_binding=beta_binding,
                        references=(("methodology.md", reference),),
                        scripts=(),
                        templates=(("report.md", report_template),),
                        bundle_hash="",
                    )
                )
            )
        result = tuple(bundles)
        self.validate(cfg, result, require_alpha_symmetry=True)
        return result

    def validate(
        self,
        cfg: V4ProjectConfig,
        bundles: Sequence[V4SkillBundle],
        *,
        require_alpha_symmetry: bool = False,
    ) -> None:
        self.require_config(cfg)
        expected_count = int(cfg.get(cfg, "checkpoint.bundle_count"))
        if len(bundles) != expected_count:
            raise V4BundleError(
                f"Bundle 数必须为 {expected_count}，实际 {len(bundles)}"
            )
        by_id = {bundle.node_id: bundle for bundle in bundles}
        if len(by_id) != len(bundles):
            raise V4BundleError("Bundle node_id 重复")
        for bundle in bundles:
            if not bundle.method_block.strip() or not bundle.role_contract.strip():
                raise V4BundleError(f"Bundle 内容为空: {bundle.node_id}")
            if bundle.bundle_hash != _with_hash(replace(bundle, bundle_hash="")).bundle_hash:
                raise V4BundleError(f"Bundle hash 漂移: {bundle.node_id}")

        self._validate_alpha_bindings(cfg, bundles)
        if require_alpha_symmetry:
            self._validate_alpha_symmetry(cfg, bundles)
        self._validate_semantic_independence(cfg, bundles, layer="workflow")
        self._validate_semantic_independence(cfg, bundles, layer="beta")

    def apply_patches(
        self,
        cfg: V4ProjectConfig,
        bundles: Sequence[V4SkillBundle],
        patches: Sequence[V4SkillBundlePatch],
    ) -> tuple[V4SkillBundle, ...]:
        self.require_config(cfg)
        current = {bundle.node_id: bundle for bundle in bundles}
        patch_map = {patch.node_id: patch for patch in patches}
        if set(current) != set(patch_map):
            missing = sorted(set(current) - set(patch_map))
            extra = sorted(set(patch_map) - set(current))
            raise V4BundleError(f"Patch 必须 16/16 闭合: missing={missing}, extra={extra}")
        updated: list[V4SkillBundle] = []
        for bundle in bundles:
            patch = patch_map[bundle.node_id]
            if patch.base_bundle_hash != bundle.bundle_hash:
                raise V4BundleError(f"Patch base hash 漂移: {bundle.node_id}")
            candidate = replace(
                bundle,
                method_block=patch.method_block.strip(),
                references=tuple(patch.references),
                scripts=tuple(patch.scripts),
                templates=tuple(patch.templates),
                bundle_hash="",
            )
            updated.append(_with_hash(candidate))
        result = tuple(updated)
        self.validate(cfg, result)
        return result

    def _validate_alpha_symmetry(
        self,
        cfg: V4ProjectConfig,
        bundles: Sequence[V4SkillBundle],
    ) -> None:
        self.require_config(cfg)
        alpha = [bundle for bundle in bundles if bundle.layer == "alpha"]
        expected = int(cfg.get(cfg, "workflow.topology.alpha_heads"))
        if len(alpha) != expected:
            raise V4BundleError(f"Alpha Bundle 必须为 {expected}")
        signatures = {
            _hash_text(
                _canonical_json(
                    {
                        "method_block": bundle.method_block,
                        "operator_prototype": bundle.operator_prototype,
                        "references": list(bundle.references),
                        "scripts": list(bundle.scripts),
                        "templates": list(bundle.templates),
                    }
                )
            )
            for bundle in alpha
        }
        if len(signatures) != 1:
            raise V4BundleError("Alpha 初始/候选 Bundle 除 id/binding 外必须同构")

    def _validate_alpha_bindings(
        self,
        cfg: V4ProjectConfig,
        bundles: Sequence[V4SkillBundle],
    ) -> None:
        self.require_config(cfg)
        alpha = [bundle for bundle in bundles if bundle.layer == "alpha"]
        expected = int(cfg.get(cfg, "workflow.topology.alpha_heads"))
        if len(alpha) != expected:
            raise V4BundleError(f"Alpha Bundle 必须为 {expected}")
        expected_bindings = {
            f"beta_{index:02d}" for index in range(1, expected + 1)
        }
        if {bundle.beta_binding for bundle in alpha} != expected_bindings:
            raise V4BundleError("Alpha→Beta 配对不闭合")

    def _validate_semantic_independence(
        self,
        cfg: V4ProjectConfig,
        bundles: Sequence[V4SkillBundle],
        *,
        layer: str,
    ) -> None:
        self.require_config(cfg)
        selected = [bundle for bundle in bundles if bundle.layer == layer]
        method_hashes = [_hash_text(bundle.method_block) for bundle in selected]
        if len(set(method_hashes)) != len(method_hashes):
            raise V4BundleError(f"{layer} Method Core 出现相同 semantic-core hash")
        prototypes = {
            bundle.node_id: _ngrams(bundle.operator_prototype) for bundle in selected
        }
        for bundle in selected:
            method = _ngrams(bundle.method_block)
            scores = {
                node_id: _cosine(method, prototype)
                for node_id, prototype in prototypes.items()
            }
            own = scores[bundle.node_id]
            others = [score for node_id, score in scores.items() if node_id != bundle.node_id]
            if others and own <= max(others):
                raise V4BundleError(
                    f"{bundle.node_id} 未通过自原型门: own={own:.6f}, max_other={max(others):.6f}"
                )


def bundle_map(
    cfg: V4ProjectConfig,
    bundles: Sequence[V4SkillBundle],
) -> Mapping[str, V4SkillBundle]:
    """按 node_id 建只读视图，并检查 config 定义的 16 节点闭合。"""

    initializer = V4BundleInitializer(cfg)
    initializer.validate(cfg, bundles)
    return {bundle.node_id: bundle for bundle in bundles}


__all__ = [
    "V4BundleError",
    "V4BundleInitializer",
    "bundle_map",
]

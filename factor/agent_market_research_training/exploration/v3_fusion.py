"""确定性匿名语义融合器：模型不可见来源，sidecar 保留完整信用血缘。"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_types import (
    V3AlphaOutput,
    V3FusionBundle,
    V3PrivateBlockAudit,
    V3VisibleBlock,
    V3WorkflowOutput,
)


class V3FusionError(RuntimeError):
    """匿名融合输入、去重、身份隔离或 sidecar 闭合失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _normalized_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value)).strip()


@dataclass
class _SourceAggregate:
    block_kind: str
    text: str
    content_hash: str
    source_node_ids: set[str]
    source_prompt_hashes: set[str]
    source_document_hashes: set[str]
    tool_ledger_hashes: set[str]


class AnonymousSemanticFusionCompiler(V3ConfigBound):
    """将 8 个 Workflow 输出编译为匿名 payload 与私有血缘 sidecar。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        super().__init__(cfg)

    def compile(
        self,
        cfg: V3ProjectConfig,
        outputs: Sequence[V3WorkflowOutput],
    ) -> V3FusionBundle:
        self.require_config(cfg)
        expected = int(cfg.get(cfg, "workflow.workflow_layer.nodes_per_layer"))
        rows = tuple(outputs)
        if len(rows) != expected:
            raise V3FusionError(
                f"Workflow barrier 应为 {expected}/{expected}，实际 {len(rows)}"
            )
        node_ids = [item.node_id for item in rows]
        if len(set(node_ids)) != expected:
            raise V3FusionError("Workflow node_id 重复")
        operators = set(
            map(str, cfg.get(cfg, "workflow.workflow_layer.operator_basis"))
        )
        if {item.operator_id for item in rows} != operators:
            raise V3FusionError("Workflow operator 集合与 config 不一致")

        configured_kinds = tuple(
            map(str, cfg.get(cfg, "workflow.fusion.visible_block_kinds"))
        )
        source_terms = tuple(
            map(str, cfg.get(cfg, "workflow.fusion.forbidden_visible_terms"))
        )
        aggregates: dict[tuple[str, str], _SourceAggregate] = {}
        source_block_count = 0
        for output in rows:
            for kind, card in self._iter_cards(cfg, output, configured_kinds):
                source_block_count += 1
                text = self._card_text(cfg, card)
                text = self._remove_source_identity(cfg, text, source_terms)
                if not text:
                    raise V3FusionError(
                        f"匿名化后语义块为空: {output.node_id}/{kind}"
                    )
                content_hash = _hash_text(
                    _canonical_json({"block_kind": kind, "text": text})
                )
                key = (kind, content_hash)
                document_hashes = self._document_hashes(cfg, card)
                tool_hashes = {
                    _hash_text(_canonical_json(item))
                    for item in output.tool_ledger
                }
                aggregate = aggregates.get(key)
                if aggregate is None:
                    aggregate = _SourceAggregate(
                        block_kind=kind,
                        text=text,
                        content_hash=content_hash,
                        source_node_ids=set(),
                        source_prompt_hashes=set(),
                        source_document_hashes=set(),
                        tool_ledger_hashes=set(),
                    )
                    aggregates[key] = aggregate
                aggregate.source_node_ids.add(output.node_id)
                aggregate.source_prompt_hashes.add(output.source_prompt_hash)
                aggregate.source_document_hashes.update(document_hashes)
                aggregate.tool_ledger_hashes.update(tool_hashes)

        if not aggregates:
            raise V3FusionError("Workflow 输出没有可融合语义块")
        retained_keys = self._select_visible_blocks(cfg, aggregates)
        dropped_hashes = tuple(
            sorted(
                aggregate.content_hash
                for key, aggregate in aggregates.items()
                if key not in retained_keys
            )
        )
        retained = {
            key: value for key, value in aggregates.items() if key in retained_keys
        }
        block_ids = self._collision_safe_block_ids(
            cfg,
            [item.content_hash for item in retained.values()],
        )
        visible_by_kind: dict[str, list[V3VisibleBlock]] = defaultdict(list)
        sidecar: list[V3PrivateBlockAudit] = []
        for key in sorted(retained):
            aggregate = retained[key]
            block_id = block_ids[aggregate.content_hash]
            visible_by_kind[aggregate.block_kind].append(
                V3VisibleBlock(
                    anonymous_block_id=block_id,
                    block_kind=aggregate.block_kind,
                    text=aggregate.text,
                    content_hash=aggregate.content_hash,
                )
            )
            sidecar.append(
                V3PrivateBlockAudit(
                    anonymous_block_id=block_id,
                    source_node_ids=tuple(sorted(aggregate.source_node_ids)),
                    source_prompt_hashes=tuple(
                        sorted(aggregate.source_prompt_hashes)
                    ),
                    source_document_hashes=tuple(
                        sorted(aggregate.source_document_hashes)
                    ),
                    tool_ledger_hashes=tuple(
                        sorted(aggregate.tool_ledger_hashes)
                    ),
                    content_hash=aggregate.content_hash,
                )
            )
        visible_blocks = {
            kind: tuple(visible_by_kind.get(kind, ()))
            for kind in configured_kinds
        }
        visible_core = {
            "schema_version": str(cfg.get(cfg, "workflow.fusion.version")),
            **{
                kind: [
                    {
                        "anonymous_block_id": block.anonymous_block_id,
                        "text": block.text,
                    }
                    for block in blocks
                ]
                for kind, blocks in visible_blocks.items()
            },
        }
        visible_hash = _hash_text(_canonical_json(visible_core))
        sidecar_rows = [item.to_dict() for item in sidecar]
        sidecar_hash = _hash_text(_canonical_json(sidecar_rows))
        bundle_hash = self._bundle_hash(
            cfg,
            visible_payload_hash=visible_hash,
            sidecar_hash=sidecar_hash,
            duplicate_count=source_block_count - len(aggregates),
            retained_count=len(retained),
            truncated_count=len(aggregates) - len(retained),
            dropped_content_hashes=dropped_hashes,
        )
        bundle = V3FusionBundle(
            schema_version=str(cfg.get(cfg, "workflow.fusion.version")),
            visible_blocks=visible_blocks,
            private_sidecar=tuple(sidecar),
            source_block_count=source_block_count,
            duplicate_count=source_block_count - len(aggregates),
            retained_count=len(retained),
            truncated_count=len(aggregates) - len(retained),
            dropped_content_hashes=dropped_hashes,
            visible_payload_hash=visible_hash,
            sidecar_hash=sidecar_hash,
            bundle_hash=bundle_hash,
        )
        self._validate_isolation(cfg, bundle, node_ids, source_terms)
        return bundle

    def attach_downstream_attribution(
        self,
        cfg: V3ProjectConfig,
        bundle: V3FusionBundle,
        alpha_outputs: Sequence[V3AlphaOutput],
    ) -> V3FusionBundle:
        """在隐藏 sidecar 上挂载 opaque claim 责任，不改变模型可见 payload。"""

        self.require_config(cfg)
        known = {
            row.anonymous_block_id for row in bundle.private_sidecar
        }
        by_block: dict[str, set[str]] = {block_id: set() for block_id in known}
        seen_claims: set[str] = set()
        for output in alpha_outputs:
            for claim in output.claim_attribution:
                if claim.claim_id in seen_claims:
                    raise V3FusionError(
                        f"Alpha opaque claim_id 跨报告重复: {claim.claim_id}"
                    )
                seen_claims.add(claim.claim_id)
                refs = {
                    *claim.evidence_refs,
                    *claim.causal_refs,
                    *claim.conflict_refs,
                }
                unknown = sorted(refs - known)
                if unknown:
                    raise V3FusionError(
                        f"Alpha claim 引用了未知匿名块: {unknown}"
                    )
                for block_id in refs:
                    by_block[block_id].add(claim.claim_id)
        sidecar = tuple(
            replace(
                row,
                downstream_attribution=tuple(
                    sorted(by_block[row.anonymous_block_id])
                ),
            )
            for row in bundle.private_sidecar
        )
        sidecar_hash = _hash_text(
            _canonical_json([row.to_dict() for row in sidecar])
        )
        updated = replace(
            bundle,
            private_sidecar=sidecar,
            sidecar_hash=sidecar_hash,
            bundle_hash=self._bundle_hash(
                cfg,
                visible_payload_hash=bundle.visible_payload_hash,
                sidecar_hash=sidecar_hash,
                duplicate_count=bundle.duplicate_count,
                retained_count=bundle.retained_count,
                truncated_count=bundle.truncated_count,
                dropped_content_hashes=bundle.dropped_content_hashes,
            ),
        )
        if updated.model_visible_payload() != bundle.model_visible_payload():
            raise V3FusionError("挂载下游责任时模型可见融合 payload 发生漂移")
        return updated

    def reconstruct_credit_sources(
        self,
        cfg: V3ProjectConfig,
        bundle: V3FusionBundle,
        anonymous_block_ids: Sequence[str],
    ) -> dict[str, tuple[str, ...]]:
        self.require_config(cfg)
        sidecar = {
            row.anonymous_block_id: row for row in bundle.private_sidecar
        }
        requested = tuple(map(str, anonymous_block_ids))
        unknown = sorted(set(requested) - set(sidecar))
        if unknown:
            raise V3FusionError(f"匿名块无法还原: {unknown}")
        return {
            block_id: sidecar[block_id].source_node_ids
            for block_id in requested
        }

    def _iter_cards(
        self,
        cfg: V3ProjectConfig,
        output: V3WorkflowOutput,
        kinds: Sequence[str],
    ) -> tuple[tuple[str, Mapping[str, Any]], ...]:
        self.require_config(cfg)
        mapping: dict[str, Sequence[Mapping[str, Any]]] = {
            "evidence": output.evidence,
            "causal_chains": output.causal_chains,
            "conflicts": output.conflicts,
            "counter_evidence": output.counter_evidence,
            "uncertainties": output.uncertainties,
            "conclusions": output.conclusions,
        }
        rows: list[tuple[str, Mapping[str, Any]]] = []
        for kind in kinds:
            if kind == "style_blueprint":
                blueprint = output.style_blueprint
                if blueprint.get("applicable") is True:
                    rows.append((kind, blueprint))
                continue
            if kind not in mapping:
                raise V3FusionError(f"未知 visible block kind: {kind}")
            rows.extend((kind, item) for item in mapping[kind])
        return tuple(rows)

    def _card_text(
        self,
        cfg: V3ProjectConfig,
        card: Mapping[str, Any],
    ) -> str:
        self.require_config(cfg)
        excluded = {"local_id", "document_hashes", "confidence", "applicable"}
        visible = {
            str(key): value
            for key, value in card.items()
            if key not in excluded and value not in (None, "", [], {})
        }
        rendered = _normalized_text(_canonical_json(visible))
        limit = int(cfg.get(cfg, "workflow.fusion.max_block_chars"))
        if len(rendered) > limit:
            rendered = rendered[: limit - 1].rstrip() + "…"
        return rendered

    def _select_visible_blocks(
        self,
        cfg: V3ProjectConfig,
        aggregates: Mapping[tuple[str, str], _SourceAggregate],
    ) -> set[tuple[str, str]]:
        self.require_config(cfg)
        quotas = {
            str(key): int(value)
            for key, value in cfg.get(
                cfg,
                "workflow.fusion.visible_block_quotas",
            ).items()
        }
        configured_kinds = tuple(
            map(str, cfg.get(cfg, "workflow.fusion.visible_block_kinds"))
        )
        if set(quotas) != set(configured_kinds):
            raise V3FusionError("visible block quotas 与 kinds 不闭合")
        max_visible = int(cfg.get(cfg, "workflow.fusion.max_visible_blocks"))
        if sum(quotas.values()) != max_visible:
            raise V3FusionError("visible block quotas 之和必须等于 max_visible_blocks")
        selected: set[tuple[str, str]] = set()
        for kind in configured_kinds:
            candidates = [
                (key, aggregate)
                for key, aggregate in aggregates.items()
                if aggregate.block_kind == kind
            ]
            covered_nodes: set[str] = set()
            for _ in range(min(quotas[kind], len(candidates))):
                ranked = sorted(
                    (
                        (
                            -len(aggregate.source_node_ids - covered_nodes),
                            -len(aggregate.source_node_ids),
                            -len(aggregate.source_document_hashes),
                            -len(aggregate.text),
                            aggregate.content_hash,
                            key,
                            aggregate,
                        )
                        for key, aggregate in candidates
                        if key not in selected
                    ),
                    key=lambda item: item[:5],
                )
                if not ranked:
                    break
                _, _, _, _, _, key, aggregate = ranked[0]
                selected.add(key)
                covered_nodes.update(aggregate.source_node_ids)
        if len(selected) > max_visible:
            raise V3FusionError("visible block selection 超过冻结上限")
        return selected

    def _remove_source_identity(
        self,
        cfg: V3ProjectConfig,
        text: str,
        forbidden_terms: Sequence[str],
    ) -> str:
        self.require_config(cfg)
        cleaned = text
        for term in forbidden_terms:
            if not term:
                continue
            cleaned = re.sub(re.escape(term), "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"(?:来自|依据|根据)[^，。；]{0,24}(?:节点|智能体)", "", cleaned)
        return _normalized_text(cleaned)

    def _document_hashes(
        self,
        cfg: V3ProjectConfig,
        card: Mapping[str, Any],
    ) -> set[str]:
        self.require_config(cfg)
        raw = card.get("document_hashes")
        if raw is None:
            return set()
        if not isinstance(raw, (list, tuple)):
            raise V3FusionError("document_hashes 必须为数组")
        values = set(map(str, raw))
        if any(re.fullmatch(r"[0-9a-f]{64}", item) is None for item in values):
            raise V3FusionError("document_hashes 含非小写 SHA256")
        return values

    def _collision_safe_block_ids(
        self,
        cfg: V3ProjectConfig,
        hashes: Sequence[str],
    ) -> dict[str, str]:
        self.require_config(cfg)
        unique = sorted(set(map(str, hashes)))
        result: dict[str, str] = {}
        prefix_length = 16
        while True:
            prefixes = [value[:prefix_length] for value in unique]
            if len(prefixes) == len(set(prefixes)):
                break
            prefix_length += 4
            if prefix_length > 64:
                raise V3FusionError("content hash collision 无法消解")
        for value in unique:
            result[value] = f"blk_{value[:prefix_length]}"
        return result

    def _validate_isolation(
        self,
        cfg: V3ProjectConfig,
        bundle: V3FusionBundle,
        source_node_ids: Sequence[str],
        forbidden_terms: Sequence[str],
    ) -> None:
        self.require_config(cfg)
        visible = _canonical_json(bundle.model_visible_payload())
        forbidden = set(map(str, source_node_ids)) | set(map(str, forbidden_terms))
        leaked = sorted(
            term for term in forbidden if term and term.lower() in visible.lower()
        )
        if leaked:
            raise V3FusionError(f"模型可见融合结果泄露来源身份: {leaked}")
        sidecar_ids = [item.anonymous_block_id for item in bundle.private_sidecar]
        visible_ids = [
            block.anonymous_block_id
            for blocks in bundle.visible_blocks.values()
            for block in blocks
        ]
        if sorted(sidecar_ids) != sorted(visible_ids):
            raise V3FusionError("visible blocks 与 private sidecar 非一一闭合")
        if len(sidecar_ids) != len(set(sidecar_ids)):
            raise V3FusionError("anonymous_block_id 冲突")

    def _bundle_hash(
        self,
        cfg: V3ProjectConfig,
        *,
        visible_payload_hash: str,
        sidecar_hash: str,
        duplicate_count: int,
        retained_count: int,
        truncated_count: int,
        dropped_content_hashes: Sequence[str],
    ) -> str:
        self.require_config(cfg)
        return _hash_text(
            _canonical_json(
                {
                    "visible_payload_hash": visible_payload_hash,
                    "sidecar_hash": sidecar_hash,
                    "duplicate_count": int(duplicate_count),
                    "retained_count": int(retained_count),
                    "truncated_count": int(truncated_count),
                    "dropped_content_hashes": list(dropped_content_hashes),
                }
            )
        )

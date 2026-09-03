"""SPEC v3 原生 JSON Schema 动态收紧、校验与审计落盘。"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .v3_config import V3ConfigBound, V3ProjectConfig


class V3SchemaError(ValueError):
    """基础 Schema、动态引用集合或实例不满足 v3 合同。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _sorted_unique(values: Sequence[str], *, label: str) -> tuple[str, ...]:
    rows = tuple(sorted(set(map(str, values))))
    if len(rows) != len(tuple(values)):
        raise V3SchemaError(f"{label} 含重复值")
    if any(not item for item in rows):
        raise V3SchemaError(f"{label} 含空值")
    return rows


def _item_contract(values: Sequence[str]) -> dict[str, Any]:
    rows = tuple(values)
    if not rows:
        # Structured Outputs 不接受通用 JSON Schema 的 boolean schema。
        # 空引用域由父数组 maxItems=0 关闭；sentinel 永远不会进入合法实例。
        return {
            "type": "string",
            "enum": ["__v3_empty_reference_domain__"],
        }
    return {"type": "string", "enum": list(rows)}


def _ref_array(values: Sequence[str], *, max_items: int = 48) -> dict[str, Any]:
    rows = tuple(values)
    return {
        "type": "array",
        "uniqueItems": True,
        "maxItems": min(max_items, len(rows)),
        "items": _item_contract(rows),
    }


class V3NativeSchemaCompiler(V3ConfigBound):
    """为每次模型调用生成与输入引用域一一绑定的 Schema。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        super().__init__(cfg)

    def base_schema(
        self,
        cfg: V3ProjectConfig,
        schema_name: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        paths = cfg.get(cfg, "workflow.output_contract.schema_paths")
        if schema_name not in paths:
            raise V3SchemaError(f"未知 v3 Schema: {schema_name!r}")
        path = cfg.project_root / str(paths[schema_name])
        if not path.is_file():
            raise V3SchemaError(f"Schema 文件不存在: {path}")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise V3SchemaError(f"Schema 无法读取: {path}: {exc}") from exc
        if not isinstance(value, dict):
            raise V3SchemaError(f"Schema 顶层必须为 object: {path}")
        if value.get("additionalProperties") is not False:
            raise V3SchemaError(f"Schema 顶层必须 strict: {path}")
        return value

    def output_contract_hash(self, cfg: V3ProjectConfig) -> str:
        self.require_config(cfg)
        paths = cfg.get(cfg, "workflow.output_contract.schema_paths")
        payload = {
            str(name): self.base_schema(cfg, str(name))
            for name in sorted(paths)
        }
        return _hash_json(
            {
                "contract": cfg.get(
                    cfg, "workflow.output_contract.contract_version"
                ),
                "native_schema_profile": cfg.get(
                    cfg, "workflow.output_contract.native_schema_profile"
                ),
                "schemas": payload,
            }
        )

    def native_schema(
        self,
        cfg: V3ProjectConfig,
        full_schema: Mapping[str, Any],
    ) -> dict[str, Any]:
        """编译 OpenAI Structured Outputs 支持子集，完整约束留给本地复核。"""

        self.require_config(cfg)
        if cfg.get(
            cfg,
            "workflow.output_contract.deterministic_full_schema_validation",
        ) is not True:
            raise V3SchemaError("完整 Schema 本地二次验证不得关闭")
        removed = tuple(
            map(
                str,
                cfg.get(
                    cfg,
                    "workflow.output_contract.native_schema_removed_keywords",
                ),
            )
        )
        if removed != ("uniqueItems", "minLength", "maxLength"):
            raise V3SchemaError(f"原生 Schema 删除关键字合同漂移: {removed}")

        def visit(value: Any) -> Any:
            if isinstance(value, Mapping):
                return {
                    str(key): visit(item)
                    for key, item in value.items()
                    if str(key) not in removed
                }
            if isinstance(value, list):
                return [visit(item) for item in value]
            return copy.deepcopy(value)

        native = visit(full_schema)
        if not isinstance(native, dict):
            raise V3SchemaError("原生 Schema 顶层必须为 object")
        self._validate_native_subset(cfg, native)
        return native

    def native_schema_hash(
        self,
        cfg: V3ProjectConfig,
        full_schema: Mapping[str, Any],
    ) -> str:
        self.require_config(cfg)
        return _hash_json(self.native_schema(cfg, full_schema))

    def specialize_workflow(
        self,
        cfg: V3ProjectConfig,
        *,
        node_id: str,
        operator_id: str,
        allowed_document_hashes: Sequence[str],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        expected_nodes = self.workflow_node_ids(cfg)
        operators = tuple(
            map(str, cfg.get(cfg, "workflow.workflow_layer.operator_basis"))
        )
        if node_id not in expected_nodes:
            raise V3SchemaError(f"Workflow node_id 非法: {node_id}")
        if operator_id not in operators:
            raise V3SchemaError(f"Workflow operator_id 非法: {operator_id}")
        expected_operator = operators[expected_nodes.index(node_id)]
        if operator_id != expected_operator:
            raise V3SchemaError(
                f"Workflow node/operator 错配: {node_id}/{operator_id}"
            )
        hashes = _sorted_unique(
            tuple(allowed_document_hashes),
            label="allowed_document_hashes",
        )
        if not hashes or any(re.fullmatch(r"[0-9a-f]{64}", item) is None for item in hashes):
            raise V3SchemaError("Workflow 文档引用必须为非空小写 SHA256 集合")
        schema = copy.deepcopy(
            self.base_schema(cfg, "workflow_node_output.v3")
        )
        schema["properties"]["node_id"] = {"type": "string", "const": node_id}
        schema["properties"]["operator_id"] = {
            "type": "string",
            "const": operator_id,
        }
        schema["$defs"]["document_hashes"]["items"] = {
            "type": "string",
            "enum": list(hashes),
        }
        return self._finalize(cfg, schema, "workflow")

    def specialize_alpha(
        self,
        cfg: V3ProjectConfig,
        *,
        node_id: str,
        claim_namespace: str,
        block_ids_by_kind: Mapping[str, Sequence[str]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if node_id not in self.alpha_node_ids(cfg):
            raise V3SchemaError(f"Alpha node_id 非法: {node_id}")
        namespace = str(claim_namespace)
        if re.fullmatch(r"rpt_[0-9a-f]{16}", namespace) is None:
            raise V3SchemaError(f"Alpha opaque claim namespace 非法: {namespace}")
        required_kinds = tuple(
            map(str, cfg.get(cfg, "workflow.fusion.visible_block_kinds"))
        )
        missing = sorted(set(required_kinds) - set(block_ids_by_kind))
        extra = sorted(set(block_ids_by_kind) - set(required_kinds))
        if missing or extra:
            raise V3SchemaError(
                f"Alpha block kind 漂移: missing={missing}, extra={extra}"
            )
        by_kind = {
            kind: _sorted_unique(
                tuple(block_ids_by_kind[kind]),
                label=f"block_ids_by_kind.{kind}",
            )
            for kind in required_kinds
        }
        all_ids = tuple(sorted({item for rows in by_kind.values() for item in rows}))
        if not all_ids:
            raise V3SchemaError("Alpha 匿名融合块集合为空")
        evidence_ids = by_kind.get("evidence", ())
        causal_ids = by_kind.get("causal_chains", ())
        conflict_ids = by_kind.get("conflicts", ())
        schema = copy.deepcopy(self.base_schema(cfg, "alpha_report_output.v3"))
        schema["properties"]["node_id"] = {"type": "string", "const": node_id}
        private = schema["properties"]["private"]["properties"]
        private["evidence_refs"] = _ref_array(evidence_ids)
        private["causal_refs"] = _ref_array(causal_ids)
        private["conflict_refs"] = _ref_array(conflict_ids)
        private["anonymous_block_refs"] = _ref_array(all_ids)
        claim = schema["$defs"]["claim"]["properties"]
        claim["claim_id"] = {
            "type": "string",
            "pattern": rf"^claim_{re.escape(namespace)}_[a-z0-9_]{{1,24}}$",
        }
        claim["evidence_refs"] = _ref_array(evidence_ids)
        claim["causal_refs"] = _ref_array(causal_ids)
        claim["conflict_refs"] = _ref_array(conflict_ids)
        schema["$defs"]["block_refs"]["items"] = _item_contract(all_ids)
        return self._finalize(cfg, schema, "alpha")

    def specialize_beta(
        self,
        cfg: V3ProjectConfig,
        *,
        node_id: str,
        allowed_alpha_claim_ids: Sequence[str],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if node_id not in self.beta_node_ids(cfg):
            raise V3SchemaError(f"Beta node_id 非法: {node_id}")
        claims = _sorted_unique(
            tuple(allowed_alpha_claim_ids),
            label="allowed_alpha_claim_ids",
        )
        if not claims:
            raise V3SchemaError("Beta 可引用 Alpha claim 集合为空")
        schema = copy.deepcopy(self.base_schema(cfg, "beta_conflicts_output.v3"))
        schema["properties"]["node_id"] = {"type": "string", "const": node_id}
        schema["$defs"]["claim_refs"]["items"] = {
            "type": "string",
            "enum": list(claims),
        }
        count = int(cfg.get(cfg, "workflow.beta_layer.conflict_count"))
        schema["properties"]["conflicts"]["minItems"] = count
        schema["properties"]["conflicts"]["maxItems"] = count
        schema["$defs"]["conflict"]["properties"]["conflict_id"] = {
            "type": "string",
            "enum": [f"conflict_{index}" for index in range(1, count + 1)],
        }
        return self._finalize(cfg, schema, "beta")

    def specialize_backward(
        self,
        cfg: V3ProjectConfig,
        *,
        node_kind: str,
        node_id: str,
        allowed_teacher_atom_ids: Sequence[str],
        gradient_target_ids: Sequence[str],
        existing_rule_hashes: Sequence[str],
        diagnostic_only: bool,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        kind = str(node_kind)
        expected_nodes = {
            "beta": self.beta_node_ids(cfg),
            "alpha": self.alpha_node_ids(cfg),
            "workflow": self.workflow_node_ids(cfg),
        }.get(kind)
        if expected_nodes is None or node_id not in expected_nodes:
            raise V3SchemaError(f"Backward node 非法: {kind}/{node_id}")
        schema_name = {
            "beta": "beta_backward_output.v3",
            "alpha": "alpha_backward_output.v3",
            "workflow": "workflow_backward_output.v3",
        }[kind]
        atoms = _sorted_unique(
            tuple(allowed_teacher_atom_ids),
            label="allowed_teacher_atom_ids",
        )
        targets = _sorted_unique(
            tuple(gradient_target_ids),
            label="gradient_target_ids",
        )
        rules = _sorted_unique(
            tuple(existing_rule_hashes),
            label="existing_rule_hashes",
        )
        expected_targets = {
            "beta": self.alpha_node_ids(cfg),
            "alpha": self.workflow_node_ids(cfg),
            "workflow": (),
        }[kind]
        if targets != tuple(sorted(expected_targets)):
            raise V3SchemaError(
                f"{kind} Backward 梯度目标不闭合: expected={expected_targets}, actual={targets}"
            )
        schema = copy.deepcopy(self.base_schema(cfg, schema_name))
        schema["properties"]["node_id"] = {"type": "string", "const": node_id}
        schema["properties"]["diagnostic_only"] = {
            "type": "boolean",
            "const": bool(diagnostic_only),
        }
        schema["$defs"]["atom_ids"]["items"] = _item_contract(atoms)
        schema["$defs"]["atom_ids"]["maxItems"] = min(48, len(atoms))
        patch = schema["$defs"]["prompt_patch"]
        patch["properties"]["node_id"] = {"type": "string", "const": node_id}
        patch["properties"]["support_atom_ids"] = {
            "$ref": "#/$defs/atom_ids"
        }
        allowed_operations = ["add", "preserve_only"]
        if rules:
            allowed_operations.append("replace")
        patch["properties"]["operation"]["enum"] = allowed_operations
        patch["properties"]["replace_rule_hash"] = {
            "type": "string",
            "enum": ["", *rules],
        }
        if kind != "workflow":
            packet_name = (
                "alpha_gradient_packets"
                if kind == "beta"
                else "workflow_gradient_packets"
            )
            packet = schema["$defs"]["gradient_packet"]["properties"]
            packet["source_node_id"] = {
                "type": "string",
                "const": node_id,
            }
            packet["target_node_id"] = {
                "type": "string",
                "enum": list(targets),
            }
            min_items = len(targets) if kind == "beta" else 1
            schema["properties"][packet_name]["minItems"] = min_items
            schema["properties"][packet_name]["maxItems"] = len(targets)
        return self._finalize(cfg, schema, f"{kind}_backward")

    def specialize_rule_fusion(
        self,
        cfg: V3ProjectConfig,
        *,
        node_id: str,
        allowed_source_rule_hashes: Sequence[str],
    ) -> dict[str, Any]:
        """为一个 Luna semantic optimizer 绑定完整来源守恒域。"""

        self.require_config(cfg)
        expected_nodes = (
            *self.workflow_node_ids(cfg),
            *self.alpha_node_ids(cfg),
            *self.beta_node_ids(cfg),
        )
        if node_id not in expected_nodes:
            raise V3SchemaError(f"RuleFusion node_id 非法: {node_id}")
        sources = _sorted_unique(
            tuple(allowed_source_rule_hashes),
            label="allowed_source_rule_hashes",
        )
        if any(re.fullmatch(r"[0-9a-f]{64}", item) is None for item in sources):
            raise V3SchemaError("RuleFusion source hash 必须是小写 SHA256")
        schema = copy.deepcopy(self.base_schema(cfg, "rule_fusion_output.v3"))
        schema["properties"]["node_id"] = {
            "type": "string",
            "const": node_id,
        }
        maximum = int(cfg.get(cfg, "workflow.rule_fusion.max_rules_per_node"))
        schema["properties"]["fused_rules"]["maxItems"] = (
            maximum if sources else 0
        )
        absorption = schema["properties"]["source_absorption"]
        absorption["minItems"] = len(sources)
        absorption["maxItems"] = len(sources)
        absorption["items"] = {"$ref": "#/$defs/source_absorption"}
        schema["$defs"]["source_absorption"]["properties"][
            "source_rule_hash"
        ] = _item_contract(sources)
        schema["$defs"]["source_absorption"]["properties"][
            "fused_rule_index"
        ]["maximum"] = maximum - 1
        if not sources:
            # 空来源节点没有待压缩的方法：来源保真与规则间低相关均按空集真值
            # 处理，同时必须断言没有凭空创造方法。把该语义编译进原生 Schema，
            # 避免模型把“没有可审计对象”误报为自审失败并无意义重试。
            audit_properties = schema["$defs"]["audit_summary"]["properties"]
            audit_properties["all_source_semantics_preserved"] = {
                "type": "boolean",
                "const": True,
            }
            audit_properties["semantic_core_distinct"] = {
                "type": "boolean",
                "const": True,
            }
            audit_properties["introduced_unseen_method"] = {
                "type": "boolean",
                "const": False,
            }
        return self._finalize(cfg, schema, "rule_fusion")

    def validate_instance(
        self,
        cfg: V3ProjectConfig,
        schema: Mapping[str, Any],
        payload: Mapping[str, Any],
    ) -> None:
        self.require_config(cfg)
        try:
            from jsonschema import Draft202012Validator
        except ImportError as exc:  # pragma: no cover - readiness 捕获
            raise V3SchemaError("缺少 jsonschema，无法执行原生 Schema 复核") from exc
        validator = Draft202012Validator(dict(schema))
        errors = sorted(validator.iter_errors(dict(payload)), key=lambda item: list(item.path))
        if errors:
            compact = "; ".join(
                f"{'/'.join(map(str, error.path)) or '<root>'}: {error.message}"
                for error in errors[:8]
            )
            raise V3SchemaError(f"模型输出违反动态 Schema: {compact}")
        self._validate_cross_field(cfg, schema, payload)

    def persist_schema(
        self,
        cfg: V3ProjectConfig,
        schema: Mapping[str, Any],
        target_path: str | Path,
    ) -> str:
        """原子落盘本次调用的专用 Schema，并返回内容 hash。"""

        self.require_config(cfg)
        path = Path(target_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        content = (
            json.dumps(schema, ensure_ascii=False, sort_keys=True, indent=2)
            + "\n"
        ).encode("utf-8")
        temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        try:
            with temp.open("wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
        finally:
            if temp.exists():
                temp.unlink()
        return hashlib.sha256(content).hexdigest()

    def schema_hash(
        self,
        cfg: V3ProjectConfig,
        schema: Mapping[str, Any],
    ) -> str:
        self.require_config(cfg)
        return _hash_json(schema)

    def workflow_node_ids(self, cfg: V3ProjectConfig) -> tuple[str, ...]:
        self.require_config(cfg)
        count = int(cfg.get(cfg, "workflow.workflow_layer.nodes_per_layer"))
        return tuple(f"workflow_node{index:02d}" for index in range(1, count + 1))

    def alpha_node_ids(self, cfg: V3ProjectConfig) -> tuple[str, ...]:
        self.require_config(cfg)
        count = int(cfg.get(cfg, "workflow.alpha_layer.nodes_per_layer"))
        return tuple(f"alpha_node{index:02d}" for index in range(1, count + 1))

    def beta_node_ids(self, cfg: V3ProjectConfig) -> tuple[str, ...]:
        self.require_config(cfg)
        count = int(cfg.get(cfg, "workflow.beta_layer.nodes_per_layer"))
        return tuple(f"beta_node{index:02d}" for index in range(1, count + 1))

    def _finalize(
        self,
        cfg: V3ProjectConfig,
        schema: dict[str, Any],
        call_kind: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        _ = call_kind
        return schema

    def _validate_cross_field(
        self,
        cfg: V3ProjectConfig,
        schema: Mapping[str, Any],
        payload: Mapping[str, Any],
    ) -> None:
        self.require_config(cfg)
        title = str(schema.get("title") or "")
        if title == "beta_conflicts_output.v3":
            ids = [str(item["conflict_id"]) for item in payload["conflicts"]]
            expected = [
                f"conflict_{index}"
                for index in range(
                    1,
                    int(cfg.get(cfg, "workflow.beta_layer.conflict_count")) + 1,
                )
            ]
            if sorted(ids) != expected:
                raise V3SchemaError("Beta conflict_id 必须一至四各出现一次")
        if title == "alpha_report_output.v3":
            claims = payload["private"]["claim_attribution"]
            ids = [str(item["claim_id"]) for item in claims]
            if len(ids) != len(set(ids)):
                raise V3SchemaError("Alpha claim_id 重复")
        if title.endswith("_backward_output.v3"):
            patch = payload["prompt_patch"]
            operation = str(patch["operation"])
            replacement = str(patch["replace_rule_hash"])
            if operation in {"replace", "delete"} and not replacement:
                raise V3SchemaError("replace/delete 必须指定现有 rule hash")
            if operation in {"add", "preserve_only"} and replacement:
                raise V3SchemaError("add/preserve_only 的 replace_rule_hash 必须为空")
        if title == "rule_fusion_output.v3":
            rules = payload["fused_rules"]
            absorption = payload["source_absorption"]
            source_hashes = [
                str(item["source_rule_hash"]) for item in absorption
            ]
            source_contract = schema["$defs"]["source_absorption"][
                "properties"
            ]["source_rule_hash"]
            expected_sources = set(map(str, source_contract.get("enum") or ()))
            if expected_sources == {"__v3_empty_reference_domain__"}:
                expected_sources = set()
            if len(source_hashes) != len(set(source_hashes)):
                raise V3SchemaError("RuleFusion source_rule_hash 重复")
            if set(source_hashes) != expected_sources:
                raise V3SchemaError("RuleFusion 来源 hash 未恰好覆盖动态全集")
            if any(
                int(item["fused_rule_index"]) >= len(rules)
                for item in absorption
            ):
                raise V3SchemaError("RuleFusion absorption 指向不存在的 fused rule")
            audit = payload["audit_summary"]
            if (
                audit["all_source_semantics_preserved"] is not True
                or audit["semantic_core_distinct"] is not True
                or audit["introduced_unseen_method"] is not False
            ):
                raise V3SchemaError("RuleFusion 自审未满足来源保真/低相关/不新增方法")
        packet_key = {
            "beta_backward_output.v3": "alpha_gradient_packets",
            "alpha_backward_output.v3": "workflow_gradient_packets",
        }.get(title)
        if packet_key:
            packets = payload[packet_key]
            targets = [str(item["target_node_id"]) for item in packets]
            if len(targets) != len(set(targets)):
                raise V3SchemaError(f"{packet_key} target_node_id 重复")
            if title == "beta_backward_output.v3":
                expected = set(self.alpha_node_ids(cfg))
                if set(targets) != expected:
                    raise V3SchemaError("Beta Backward 必须覆盖全部四个 Alpha")

    def _validate_native_subset(
        self,
        cfg: V3ProjectConfig,
        schema: Mapping[str, Any],
    ) -> None:
        self.require_config(cfg)
        forbidden = {
            "uniqueItems",
            "minLength",
            "maxLength",
            "allOf",
            "not",
            "dependentRequired",
            "dependentSchemas",
            "if",
            "then",
            "else",
        }

        def visit(value: Any, path: str) -> None:
            if isinstance(value, Mapping):
                overlap = forbidden.intersection(map(str, value))
                if overlap:
                    raise V3SchemaError(
                        f"原生 Schema {path} 含服务端不支持关键字: {sorted(overlap)}"
                    )
                if value.get("type") == "object" and isinstance(
                    value.get("properties"), Mapping
                ):
                    properties = set(map(str, value["properties"]))
                    required = set(map(str, value.get("required", ())))
                    if properties != required:
                        raise V3SchemaError(
                            f"原生 Schema {path} object properties/required 不相等"
                        )
                    if value.get("additionalProperties") is not False:
                        raise V3SchemaError(
                            f"原生 Schema {path} object 未关闭 additionalProperties"
                        )
                for key, child in value.items():
                    visit(child, f"{path}/{key}")
            elif isinstance(value, list):
                for index, child in enumerate(value):
                    visit(child, f"{path}/{index}")

        visit(schema, "<root>")

"""v4 Codex activation 的原生 JSON Schema 编译器。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

import jsonschema

from .config import V4ConfigBound, V4ProjectConfig


class V4CodexSchemaError(ValueError):
    """Activation request 未映射到冻结 schema，或响应未通过校验。"""


def _hash_json(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _strict_object(
    properties: Mapping[str, Any],
    *,
    required: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": dict(properties),
        "required": list(required or tuple(properties)),
        "additionalProperties": False,
    }


def _string_array() -> dict[str, Any]:
    return {"type": "array", "items": {"type": "string"}}


def _asset_array() -> dict[str, Any]:
    return {
        "type": "array",
        "items": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 2,
            "maxItems": 2,
        },
    }


def _claim_schema() -> dict[str, Any]:
    return _strict_object(
        {
            "claim": {"type": "string", "minLength": 1},
            "evidence_hashes": _string_array(),
            "evidence_provenance": {
                "type": "string",
                "enum": ["MODEL_TOPIC", "UNKNOWN_AUX", "MIXED"],
            },
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        }
    )


def _loss_item_schema(*, correlation: bool = False) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "topic_code": {"type": "string", "minLength": 1},
        "gap": {"type": "string", "minLength": 1},
        "desired_delta": {"type": "string", "minLength": 1},
        "preserve_requirement": {"type": "string"},
        "evidence_hashes": _string_array(),
    }
    if correlation:
        properties.update(
            {
                "left_node_id": {"type": "string", "minLength": 1},
                "right_node_id": {"type": "string", "minLength": 1},
                "overlap": {"type": "number", "minimum": 0, "maximum": 1},
            }
        )
    else:
        properties["distance"] = {
            "type": "number",
            "minimum": 0,
            "maximum": 1,
        }
    return _strict_object(properties)


class V4NativeSchemaCompiler(V4ConfigBound):
    """按 request schema 选择唯一输出合同，并做本地确定性复核。"""

    def compile(
        self,
        cfg: V4ProjectConfig,
        request_schema: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        builders = {
            "workflow_activation_request.v4": self._workflow,
            "beta_activation_request.v4": self._beta,
            "alpha_activation_request.v4": self._alpha,
            "alpha_evaluator_request.v4": self._alpha_evaluator,
            "reaction_evaluator_request.v4": self._reaction_evaluator,
            "beta_correlation_evaluator_request.v4": self._correlation_evaluator,
            "bundle_optimizer_request.v4": self._optimizer,
        }
        builder = builders.get(str(request_schema))
        if builder is None:
            raise V4CodexSchemaError(
                f"没有冻结的 Codex 输出 schema: {request_schema!r}"
            )
        schema = builder(cfg)
        jsonschema.Draft202012Validator.check_schema(schema)
        return schema

    def validate(
        self,
        cfg: V4ProjectConfig,
        request_schema: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        schema = self.compile(cfg, request_schema)
        try:
            jsonschema.Draft202012Validator(schema).validate(dict(payload))
        except jsonschema.ValidationError as exc:
            raise V4CodexSchemaError(
                f"Codex 响应未通过 {request_schema}: {exc.message}"
            ) from exc
        return dict(payload)

    def schema_hash(
        self,
        cfg: V4ProjectConfig,
        request_schema: str,
    ) -> str:
        self.require_config(cfg)
        return _hash_json(self.compile(cfg, request_schema))

    def protocol_hash(self, cfg: V4ProjectConfig) -> str:
        self.require_config(cfg)
        names = (
            "workflow_activation_request.v4",
            "beta_activation_request.v4",
            "alpha_activation_request.v4",
            "alpha_evaluator_request.v4",
            "reaction_evaluator_request.v4",
            "beta_correlation_evaluator_request.v4",
            "bundle_optimizer_request.v4",
        )
        return _hash_json({name: self.compile(cfg, name) for name in names})

    def _workflow(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        item = _strict_object(
            {
                "topic_code": {"type": "string", "minLength": 1},
                "analysis": {"type": "string", "minLength": 1},
                "claims": {"type": "array", "items": _claim_schema()},
            }
        )
        return _strict_object(
            {
                "schema_version": {
                    "type": "string",
                    "const": "workflow_activation_output.v4",
                },
                "items": {"type": "array", "items": item},
            }
        )

    def _beta(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        item = _strict_object(
            {
                "topic_code": {"type": "string", "minLength": 1},
                "conflict": {"type": "string", "minLength": 1, "maxLength": 200},
                "opposing_forces": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1},
                    "minItems": 2,
                    "maxItems": 2,
                },
                "invalidation": {"type": "string", "minLength": 1},
                "workflow_refs": _string_array(),
                "evidence_hashes": _string_array(),
            }
        )
        return _strict_object(
            {
                "schema_version": {
                    "type": "string",
                    "const": "beta_activation_output.v4",
                },
                "items": {"type": "array", "items": item},
            }
        )

    def _alpha(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        return _strict_object(
            {
                "schema_version": {
                    "type": "string",
                    "const": "alpha_activation_output.v4",
                },
                "topic_code": {"type": "string", "minLength": 1},
                "title": {"type": "string", "minLength": 1},
                "report": {"type": "string", "minLength": 1},
                "claims": {"type": "array", "items": _claim_schema()},
                "node_id": {"type": "string", "minLength": 1},
            }
        )

    def _alpha_evaluator(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        return _strict_object(
            {
                "schema_version": {
                    "type": "string",
                    "const": "alpha_evaluator_output.v4",
                },
                "head_node_id": {"type": "string", "minLength": 1},
                "topic_code": {"type": "string", "minLength": 1},
                "distance": {"type": "number", "minimum": 0, "maximum": 1},
                "gap": {"type": "string", "minLength": 1},
                "desired_delta": {"type": "string", "minLength": 1},
                "preserve_requirement": {"type": "string"},
                "evidence_hashes": _string_array(),
                "evaluator_id": {"type": "string", "minLength": 1},
            }
        )

    def _reaction_evaluator(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        return _strict_object(
            {
                "schema_version": {
                    "type": "string",
                    "const": "reaction_evaluator_output.v4",
                },
                "items": {
                    "type": "array",
                    "items": _loss_item_schema(correlation=False),
                },
            }
        )

    def _correlation_evaluator(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        return _strict_object(
            {
                "schema_version": {
                    "type": "string",
                    "const": "beta_correlation_evaluator_output.v4",
                },
                "items": {
                    "type": "array",
                    "items": _loss_item_schema(correlation=True),
                },
            }
        )

    def _optimizer(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        return _strict_object(
            {
                "schema_version": {
                    "type": "string",
                    "const": "bundle_optimizer_output.v4",
                },
                "node_id": {"type": "string", "minLength": 1},
                "base_bundle_hash": {"type": "string", "minLength": 1},
                "method_block": {"type": "string", "minLength": 1},
                "references": _asset_array(),
                "scripts": _asset_array(),
                "templates": _asset_array(),
                "consumed_atom_ids": _string_array(),
            }
        )


__all__ = [
    "V4CodexSchemaError",
    "V4NativeSchemaCompiler",
]

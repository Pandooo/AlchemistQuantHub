"""实体类型注册表 — 读取 config/entity_types.yaml, 提供模板实例化."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_ENTITY_TYPES_PATH = _PROJECT_ROOT / "config" / "entity_types.yaml"


@dataclass(frozen=True)
class EntityTypeDef:
    name: str
    display: str
    code_source: str | None
    artifacts: dict[str, str]
    dependencies: list[str]
    lifecycle: list[str]
    scanner: str


@lru_cache(maxsize=1)
def _load_raw() -> dict[str, Any]:
    with _ENTITY_TYPES_PATH.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_type(type_name: str) -> EntityTypeDef:
    raw = _load_raw()["entity_types"][type_name]
    return EntityTypeDef(
        name=type_name,
        display=raw["display"],
        code_source=raw.get("code_source"),
        artifacts=raw.get("artifacts", {}),
        dependencies=raw.get("dependencies", []),
        lifecycle=raw.get("lifecycle", []),
        scanner=raw.get("scanner", ""),
    )


def list_types() -> list[str]:
    return list(_load_raw()["entity_types"].keys())


def instantiate_path(template: str, **params: str) -> str:
    """将路径模板中的 {key} 替换为具体值."""
    result = template
    for key, value in params.items():
        result = result.replace(f"{{{key}}}", value)
    return result


def instantiate_artifacts(type_name: str, **params: str) -> dict[str, str]:
    """将 artifacts 模板参数化为具体路径."""
    typedef = get_type(type_name)
    return {
        art_type: instantiate_path(art_template, **params)
        for art_type, art_template in typedef.artifacts.items()
    }


def extract_params_from_path(template: str, actual_path: str) -> dict[str, str] | None:
    """从实际路径中按模板提取参数. 失败返回 None."""
    regex = re.escape(template)
    regex = re.sub(r"\\{(\w+)\\}", r"(?P<\1>[^/]+)", regex)
    m = re.match(regex, actual_path)
    if m:
        return m.groupdict()
    return None

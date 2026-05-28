"""Factor standard skill dependency-graph helpers.

This script bridges FactorClassRegistry / factor.py / historical SPEC metadata into
the generic quant_core.factor.dependency_graph primitives.  The bridge stays in
the skill layer because it encodes standardization and audit workflow policy.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

import yaml

from quant_core.factor.dependency_graph import (
    CacheRef,
    FactorDAGError,
    FactorDependencyGraph,
)


def parse_factor_spec_data_env(spec_md_path: str | Path) -> dict[str, Any]:
    """Parse the first yaml fence in a historical factor SPEC.md."""

    text = Path(spec_md_path).read_text(encoding="utf-8")
    in_yaml = False
    buf: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not in_yaml:
            if stripped.startswith("```yaml"):
                in_yaml = True
            continue
        if stripped.startswith("```"):
            break
        buf.append(line)
    if not buf:
        return {}
    try:
        return yaml.safe_load("\n".join(buf)) or {}
    except yaml.YAMLError:
        return {}


def assert_factor_no_self_loop(
    *,
    user: str,
    factor_name: str,
    cache_inputs: Iterable[tuple | CacheRef] | None = None,
    cache_outputs: Iterable[tuple | CacheRef] | None = None,
) -> None:
    """Lightweight cache self-loop check for standardization preflight."""

    in_refs = {CacheRef.from_tuple(t).to_path() for t in (cache_inputs or [])}
    out_refs = {CacheRef.from_tuple(t).to_path() for t in (cache_outputs or [])}
    overlap = in_refs & out_refs
    if overlap:
        raise FactorDAGError(
            f"factor {user}/{factor_name} 自环: cache_inputs ∩ cache_outputs = {overlap}"
        )


def build_graph_from_registry(registry) -> FactorDependencyGraph:
    """Build a full standard-factor dependency graph from FactorClassRegistry."""

    from quant_core.factor.standard_register import (
        normalize_standard_dependency_spec,
        parse_cache_inputs,
    )

    graph = FactorDependencyGraph()
    latest_by_code: dict[str, object] = {}
    for entry in registry:
        if entry.source != "standard":
            continue
        current = latest_by_code.get(entry.factor_code)
        if current is None or _version_tuple(entry.version) > _version_tuple(current.version):
            latest_by_code[entry.factor_code] = entry

    known_factor_codes = set(latest_by_code.keys())
    for entry in latest_by_code.values():
        factor_py = Path(entry.path)
        package_dir = factor_py.parent
        spec_path = package_dir / "SPEC.md"

        data_env: dict[str, Any] = {}
        try:
            dep_spec = normalize_standard_dependency_spec(
                factor_py,
                factor_code=entry.factor_code,
                known_factor_codes=known_factor_codes,
            )
            data_env["matrix_inputs"] = dep_spec["matrix_inputs"]
            data_env["factor_inputs"] = dep_spec["upstream_factor_codes"]
        except Exception:
            pass

        try:
            cache_input_dicts = parse_cache_inputs(factor_py)
            if cache_input_dicts:
                data_env["cache_inputs"] = cache_input_dicts
        except Exception:
            pass

        if spec_path.exists():
            spec_env = parse_factor_spec_data_env(spec_path)
            for key in ("matrix_inputs", "cache_inputs", "cache_outputs", "origin"):
                if not data_env.get(key) and spec_env.get(key):
                    data_env[key] = spec_env[key]

        matrix_inputs = _normalize_matrix_inputs(list(data_env.get("matrix_inputs") or []))
        factor_inputs = _normalize_factor_inputs(list(data_env.get("factor_inputs") or []))
        cache_inputs = _cache_refs_from_any(data_env.get("cache_inputs") or [])
        cache_outputs = _cache_refs_from_any(data_env.get("cache_outputs") or [])
        if not cache_outputs:
            style = entry.category
            path_parts = factor_py.parts
            try:
                std_idx = path_parts.index("standard")
                if std_idx + 1 < len(path_parts):
                    style = path_parts[std_idx + 1]
            except ValueError:
                pass
            cache_outputs = [CacheRef(style, entry.factor_code.lower(), "score")]
        try:
            node = graph.add_factor(
                entry.factor_code,
                cache_inputs=cache_inputs,
                cache_outputs=cache_outputs,
                matrix_inputs=matrix_inputs,
                origin=data_env.get("origin", "matrix_derived"),
            )
            node.factor_inputs = factor_inputs
        except FactorDAGError:
            continue
    return graph


def _normalize_matrix_inputs(items: list[Any]) -> list[str]:
    fields: list[str] = []
    for item in items or []:
        field = None
        if isinstance(item, str):
            field = item
        elif isinstance(item, dict):
            field = item.get("field")
            if field is None and item:
                field = next(iter(item.keys()))
        if field:
            fields.append(str(field))
    return list(dict.fromkeys(fields))


def _normalize_factor_inputs(items: list[Any]) -> list[str]:
    codes: list[str] = []
    for item in items or []:
        if isinstance(item, str):
            code = item
        elif isinstance(item, dict):
            code = item.get("factor_code") or item.get("code") or item.get("name")
        else:
            code = None
        if code:
            codes.append(str(code).upper())
    return list(dict.fromkeys(codes))


def _cache_refs_from_any(items: list[Any], default_user: str = "system") -> list[CacheRef]:
    refs = _cache_paths_to_refs(
        [x for x in (items or []) if not isinstance(x, dict)],
        default_user=default_user,
    )
    refs.extend(
        _cache_dicts_to_refs(
            [x for x in (items or []) if isinstance(x, dict)],
            default_user=default_user,
        )
    )
    return refs


def _cache_paths_to_refs(paths: list[Any], default_user: str = "lty") -> list[CacheRef]:
    refs: list[CacheRef] = []
    for raw in paths or []:
        path = str(raw).strip().removesuffix(".parquet")
        if "/" not in path:
            continue
        head, indicator = path.rsplit("/", 1)
        marker = "_factor_"
        if marker not in head:
            continue
        user_part, name_part = head.split(marker, 1)
        refs.append(CacheRef(user=user_part or default_user, factor_name=name_part, indicator=indicator))
    return refs


def _cache_dicts_to_refs(items: list[Any], default_user: str = "system") -> list[CacheRef]:
    refs: list[CacheRef] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        factor_name = item.get("factor_name") or item.get("name")
        indicator = item.get("indicator") or "score"
        if not factor_name:
            continue
        refs.append(
            CacheRef(
                user=str(item.get("user") or default_user),
                factor_name=str(factor_name),
                indicator=str(indicator),
            )
        )
    return refs


def _version_tuple(version: str) -> tuple[int, ...]:
    raw = str(version or "").removeprefix("v")
    parts: list[int] = []
    for piece in raw.replace("-", ".").split("."):
        if piece.isdigit():
            parts.append(int(piece))
        else:
            break
    return tuple(parts or [0])

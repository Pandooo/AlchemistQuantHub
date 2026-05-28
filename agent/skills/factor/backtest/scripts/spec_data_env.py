"""SPEC.md data_env helpers for the factor backtest skill.

quant_core.factor.dependency_graph only owns the generic DAG primitives.  SPEC
parsing and cache self-loop preflight are skill-boundary concerns.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

import yaml

from quant_core.factor.dependency_graph import CacheRef, FactorDAGError


def parse_factor_spec_data_env(spec_md_path: str | Path) -> dict[str, Any]:
    """Parse the first yaml fence in a factor SPEC.md as data_env."""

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


def cache_refs_from_spec_items(items: list[Any], *, default_user: str) -> list[CacheRef]:
    """Convert SPEC cache_inputs/cache_outputs items to CacheRef objects."""

    refs: list[CacheRef] = []
    for item in items or []:
        if isinstance(item, dict):
            factor_name = item.get("factor_name") or item.get("name")
            indicator = item.get("indicator") or "score"
            if factor_name:
                refs.append(
                    CacheRef(
                        user=str(item.get("user") or default_user),
                        factor_name=str(factor_name),
                        indicator=str(indicator),
                    )
                )
            continue
        path = str(item).strip().removesuffix(".parquet")
        if "/" not in path:
            continue
        head, indicator = path.rsplit("/", 1)
        marker = "_factor_"
        if marker not in head:
            continue
        user_part, factor_part = head.split(marker, 1)
        refs.append(
            CacheRef(
                user=user_part or default_user,
                factor_name=factor_part,
                indicator=indicator,
            )
        )
    return refs


def assert_factor_no_self_loop(
    *,
    user: str,
    factor_name: str,
    cache_inputs: Iterable[tuple | CacheRef] | None = None,
    cache_outputs: Iterable[tuple | CacheRef] | None = None,
) -> None:
    """Lightweight cache self-loop preflight for a single factor SPEC."""

    in_refs = {CacheRef.from_tuple(t).to_path() for t in (cache_inputs or [])}
    out_refs = {CacheRef.from_tuple(t).to_path() for t in (cache_outputs or [])}
    overlap = in_refs & out_refs
    if overlap:
        raise FactorDAGError(
            f"factor {user}/{factor_name} 自环: cache_inputs ∩ cache_outputs = {overlap}"
        )

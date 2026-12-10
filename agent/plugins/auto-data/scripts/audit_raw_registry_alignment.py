#!/usr/bin/env python3
"""Audit .data/raw README matrix_schema coverage against raw-to-matrix registry."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml


VALID_FORMS = {"OV", "OTV", "OOTV", "OTTV", "OTIV", "INDEX", "PENDING"}
ROLE_LEGACY_KEYS = {
    "ann_date": "ann_date_col",
    "biz_date": "biz_date_col",
    "symbol": "symbol_col",
    "object1": "object1_col",
    "object2": "object2_col",
    "indicator": "indicator_col",
    "value": "value_col",
    "start_date": "start_date_col",
    "end_date": "end_date_col",
    "snapshot_date": "snapshot_date_col",
}


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _frontmatter(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}
    try:
        end = text.index("---", 3)
    except ValueError:
        return {}
    header = yaml.safe_load(text[3:end])
    return header if isinstance(header, dict) else {}


def _schema(path: Path) -> dict[str, Any]:
    header = _frontmatter(path)
    schema = header.get("matrix_schema")
    return schema if isinstance(schema, dict) else {}


def _raw_path(project_root: Path, readme_path: Path) -> str:
    return readme_path.parent.resolve().relative_to(project_root).as_posix()


def _matches_any(patterns: list[str] | None, value: str) -> bool:
    if not patterns:
        return False
    return any(re.search(pattern, value) for pattern in patterns)


def _role_present(schema: dict[str, Any], role: str) -> bool:
    roles = schema.get("field_roles") if isinstance(schema.get("field_roles"), dict) else {}
    value = roles.get(role) if isinstance(roles, dict) else None
    if value:
        return True
    legacy_key = ROLE_LEGACY_KEYS.get(role)
    return bool(legacy_key and schema.get(legacy_key))


def _schema_value(schema: dict[str, Any], key: str) -> Any:
    value: Any = schema
    for part in key.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _matching_time_policies(
    raw_alignment: dict[str, Any],
    *,
    raw_path: str,
    form: str,
) -> list[dict[str, Any]]:
    time_semantics = raw_alignment.get("time_semantics")
    if not isinstance(time_semantics, dict):
        return []
    policies: list[dict[str, Any]] = []
    for policy in time_semantics.get("dataset_policies") or []:
        if not _matches_any(policy.get("raw_path_regex"), raw_path):
            continue
        applies_to_forms = policy.get("applies_to_forms") or []
        if applies_to_forms and form not in {str(item) for item in applies_to_forms}:
            continue
        policies.append(policy)
    return policies


def _data_file_suffixes(registry: dict[str, Any]) -> set[str]:
    raw_alignment = registry.get("raw_alignment") or {}
    suffixes = raw_alignment.get("data_file_suffixes") or [".parquet"]
    return {str(suffix).lower() for suffix in suffixes}


def _direct_data_files(path: Path, suffixes: set[str]) -> list[Path]:
    return sorted(
        child
        for child in path.iterdir()
        if child.is_file() and child.suffix.lower() in suffixes
    )


def _has_descendant_data(path: Path, suffixes: set[str]) -> bool:
    for child in path.rglob("*"):
        if child.is_file() and child.suffix.lower() in suffixes:
            return True
    return False


def _generic_contracts_by_form(registry: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    by_form: dict[str, list[dict[str, Any]]] = defaultdict(list)
    raw_alignment = registry.get("raw_alignment") or {}
    for contract in raw_alignment.get("generic_raw_contracts") or []:
        for form in contract.get("applies_to_forms") or []:
            by_form[str(form)].append(contract)
    return dict(by_form)


def _matching_override(raw_alignment: dict[str, Any], raw_path: str) -> dict[str, Any] | None:
    for override in raw_alignment.get("raw_dataset_overrides") or []:
        if _matches_any(override.get("raw_path_regex"), raw_path):
            return override
    return None


def _matching_matrix_contracts(registry: dict[str, Any], raw_path: str) -> list[str]:
    matches: list[str] = []
    for contract in registry.get("contracts") or []:
        if _matches_any(contract.get("raw_path_regex"), raw_path):
            matches.append(str(contract.get("id") or "unknown"))
    return matches


def audit_registry_alignment(
    project_root: Path,
    *,
    registry_path: Path | None = None,
) -> dict[str, Any]:
    project_root = project_root.resolve()
    if registry_path is None:
        from quant_core.data.matrix.executor import MatrixBuildRegistry
        registry = MatrixBuildRegistry.load(None)  # 统一状态库读取
    elif Path(registry_path).is_dir():
        from quant_core.data.matrix.executor import MatrixBuildRegistry
        registry = MatrixBuildRegistry.load(Path(registry_path))
    else:
        registry = _load_yaml(registry_path)
    raw_alignment = registry.get("raw_alignment") or {}
    raw_root = project_root / ".data" / "raw"
    readmes = sorted(raw_root.rglob("README.md"))
    suffixes = _data_file_suffixes(registry)
    generic_by_form = _generic_contracts_by_form(registry)
    convertible_forms = set(raw_alignment.get("convertible_forms") or [])
    excluded_forms = set(raw_alignment.get("excluded_forms") or [])
    blocked_required = [
        str(field) for field in raw_alignment.get("blocked_form_required_fields") or []
    ]

    issues: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    form_counts: Counter[str] = Counter()
    coverage_counts: Counter[str] = Counter()
    direct_data_counts: Counter[str] = Counter()
    explicit_contract_counts: Counter[str] = Counter()
    time_policy_counts: Counter[str] = Counter()

    for readme in readmes:
        raw_path = _raw_path(project_root, readme)
        schema = _schema(readme)
        form = str(schema.get("form") or "")
        form_counts[form or "MISSING"] += 1

        dataset_dir = readme.parent
        direct_files = _direct_data_files(dataset_dir, suffixes)
        has_direct_data = bool(direct_files)
        has_descendant_data = has_direct_data or _has_descendant_data(dataset_dir, suffixes)
        direct_data_counts["has_data" if has_descendant_data else "no_data"] += 1

        row_issues: list[str] = []
        row_warnings: list[str] = []
        if not schema:
            row_issues.append("matrix_schema_missing")
        if form and form not in VALID_FORMS:
            row_issues.append(f"invalid_form:{form}")

        override = _matching_override(raw_alignment, raw_path)
        matrix_contracts = _matching_matrix_contracts(registry, raw_path)
        for contract_id in matrix_contracts:
            explicit_contract_counts[contract_id] += 1

        if override:
            coverage_status = str(override.get("status") or "override")
        elif form in excluded_forms:
            coverage_status = "excluded_index" if form == "INDEX" else "excluded_pending"
        elif matrix_contracts:
            coverage_status = "explicit_matrix_contract"
        elif form in convertible_forms:
            coverage_status = "generic_form_contract"
        else:
            coverage_status = "uncovered"
        coverage_counts[coverage_status] += 1

        excluded_by_policy = coverage_status.startswith("excluded_")

        if form in excluded_forms:
            missing_blocked_fields = [
                field for field in blocked_required if not schema.get(field)
            ]
            if missing_blocked_fields:
                row_issues.append(
                    "blocked_form_metadata_missing:"
                    + ",".join(missing_blocked_fields)
                )
        elif form in convertible_forms:
            generic_contracts = generic_by_form.get(form, [])
            if not generic_contracts:
                row_issues.append(f"generic_contract_missing:{form}")
            for contract in generic_contracts:
                missing_roles = [
                    role
                    for role in contract.get("required_field_roles") or []
                    if not _role_present(schema, str(role))
                ]
                if missing_roles:
                    row_issues.append(
                        f"required_roles_missing:{contract.get('id')}:{','.join(missing_roles)}"
                    )
            if not has_descendant_data and not excluded_by_policy:
                row_warnings.append(
                    "convertible_readme_without_data:schema_only_or_not_landed"
                )
        elif not override:
            row_issues.append("raw_alignment_coverage_missing")

        if (
            not matrix_contracts
            and form in convertible_forms
            and coverage_status != "generic_form_contract"
            and not excluded_by_policy
        ):
            row_warnings.append("convertible_raw_covered_by_override_not_contract")

        for policy in _matching_time_policies(
            raw_alignment,
            raw_path=raw_path,
            form=form,
        ):
            policy_id = str(policy.get("id") or "unknown")
            time_policy_counts[policy_id] += 1
            required_schema = policy.get("required_schema")
            if not isinstance(required_schema, dict):
                row_issues.append(f"time_policy_required_schema_missing:{policy_id}")
                continue
            for key, expected in required_schema.items():
                actual = _schema_value(schema, str(key))
                if isinstance(expected, list):
                    matched = actual in expected
                else:
                    matched = actual == expected
                if not matched:
                    row_issues.append(
                        "time_semantics_mismatch:"
                        f"{policy_id}:{key}:{actual!r}!={expected!r}"
                    )

        row = {
            "raw_path": raw_path,
            "form": form or None,
            "coverage_status": coverage_status,
            "has_direct_data": has_direct_data,
            "has_descendant_data": has_descendant_data,
            "matrix_contracts": matrix_contracts,
            "issues": row_issues,
            "warnings": row_warnings,
        }
        rows.append(row)
        for issue in row_issues:
            issues.append({"raw_path": raw_path, "issue": issue})
        for warning in row_warnings:
            warnings.append({"raw_path": raw_path, "warning": warning})

    contract_raw_path_misses: list[dict[str, Any]] = []
    raw_paths = [row["raw_path"] for row in rows]
    for contract in registry.get("contracts") or []:
        patterns = contract.get("raw_path_regex") or []
        if patterns and not any(_matches_any(patterns, raw_path) for raw_path in raw_paths):
            contract_raw_path_misses.append(
                {
                    "contract_id": contract.get("id"),
                    "raw_path_regex": patterns,
                }
            )

    if contract_raw_path_misses:
        for miss in contract_raw_path_misses:
            issues.append(
                {
                    "raw_path": None,
                    "issue": f"contract_raw_path_unmatched:{miss['contract_id']}",
                }
            )

    return {
        "registry_path": str(registry_path),
        "raw_root": str(raw_root),
        "raw_readme_total": len(readmes),
        "form_counts": dict(sorted(form_counts.items())),
        "coverage_counts": dict(sorted(coverage_counts.items())),
        "direct_data_counts": dict(sorted(direct_data_counts.items())),
        "explicit_contract_counts": dict(
            sorted(explicit_contract_counts.items(), key=lambda item: (-item[1], item[0]))
        ),
        "time_policy_counts": dict(sorted(time_policy_counts.items())),
        "contract_raw_path_misses": contract_raw_path_misses,
        "issues": issues,
        "warnings": warnings,
        "rows": rows,
    }


def _print_text(result: dict[str, Any], *, top: int) -> None:
    print(
        "raw_readmes=%s issues=%s warnings=%s"
        % (
            result["raw_readme_total"],
            len(result["issues"]),
            len(result["warnings"]),
        )
    )
    print("forms=" + json.dumps(result["form_counts"], ensure_ascii=False, sort_keys=True))
    print(
        "coverage="
        + json.dumps(result["coverage_counts"], ensure_ascii=False, sort_keys=True)
    )
    print(
        "direct_data="
        + json.dumps(result["direct_data_counts"], ensure_ascii=False, sort_keys=True)
    )
    if result.get("time_policy_counts"):
        print(
            "time_policies="
            + json.dumps(result["time_policy_counts"], ensure_ascii=False, sort_keys=True)
        )
    if result["contract_raw_path_misses"]:
        print()
        print("contract raw_path misses:")
        for row in result["contract_raw_path_misses"][:top]:
            print(f"- {row['contract_id']}: {row['raw_path_regex']}")
    if result["issues"]:
        print()
        print("issues:")
        for row in result["issues"][:top]:
            print(f"- {row['raw_path'] or '<registry>'}: {row['issue']}")
        if len(result["issues"]) > top:
            print(f"- ... {len(result['issues']) - top} more")
    if result["warnings"]:
        print()
        print("warnings:")
        for row in result["warnings"][:top]:
            print(f"- {row['raw_path']}: {row['warning']}")
        if len(result["warnings"]) > top:
            print(f"- ... {len(result['warnings']) - top} more")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit raw README matrix_schema alignment against raw-to-matrix registry."
    )
    parser.add_argument("--root", default=".", help="AQH project root")
    parser.add_argument("--registry", default=None, help="registry YAML path")
    parser.add_argument("--json", action="store_true", help="emit full JSON")
    parser.add_argument("--top", type=int, default=30)
    args = parser.parse_args()

    result = audit_registry_alignment(
        Path(args.root),
        registry_path=Path(args.registry).resolve() if args.registry else None,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    else:
        _print_text(result, top=args.top)
    return 1 if result["issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Build a read-only matrix update plan from lineage scan + build registry."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lineage_scan


def _load_registry(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


_EXACT_PLACEHOLDER_RE = re.compile(r"^\{([A-Za-z_][A-Za-z0-9_]*)\}$")
_PLANNED_CONTRACT_STATUSES = {"auto_ready", "derived_auto_ready"}
_RICEQUANT_UNIVERSE_RE = re.compile(
    r"^ricequant_cn_eq_stock_universe_1d_index_[0-9]{6}_[a-z0-9]+_member$"
)


def _match_any(patterns: list[str] | None, value: str) -> tuple[bool, dict[str, Any]]:
    if not patterns:
        return True, {}
    for pattern in patterns:
        match = re.search(pattern, value)
        if match:
            return True, dict(match.groupdict())
    return False, {}


def _matches_any(patterns: list[str] | None, value: str) -> bool:
    return _match_any(patterns, value)[0]


def _render_value(value: Any, context: dict[str, Any]) -> Any:
    if isinstance(value, str):
        exact = _EXACT_PLACEHOLDER_RE.match(value)
        if exact:
            key = exact.group(1)
            return context.get(key, value)
        try:
            return value.format(**context)
        except (IndexError, KeyError):
            return value
    if isinstance(value, list):
        return [_render_value(item, context) for item in value]
    if isinstance(value, dict):
        return {key: _render_value(item, context) for key, item in value.items()}
    return value


def _render_build_spec(
    build: dict[str, Any] | None,
    *,
    matrix_name: str,
    context: dict[str, Any],
) -> dict[str, Any] | None:
    if not build:
        return None
    matrix_context = build.get("matrix_context") or {}
    specific_context = matrix_context.get(matrix_name, {})
    merged_context = {**context, **specific_context}
    base = {key: value for key, value in build.items() if key != "matrix_context"}
    merged = {**base, **specific_context}
    rendered = _render_value(merged, merged_context)
    if isinstance(rendered, dict):
        rendered["matrix_name"] = matrix_name
    return rendered


def _classify(row: dict[str, Any], registry: dict[str, Any]) -> dict[str, Any]:
    raw_paths = [str(raw.get("path", "")) for raw in row.get("raws", [])]
    for contract in registry.get("contracts", []) or []:
        matrix_matched, match_context = _match_any(contract.get("matrix_regex"), row["name"])
        if not matrix_matched:
            continue
        raw_patterns = contract.get("raw_path_regex")
        if raw_patterns and raw_paths and not any(_matches_any(raw_patterns, raw_path) for raw_path in raw_paths):
            continue
        return {
            "contract_id": contract.get("id"),
            "status": contract.get("status"),
            "action": contract.get("action"),
            "runner": contract.get("runner"),
            "notes": contract.get("notes", ""),
            "required_registry_fields": contract.get("required_registry_fields", []),
            "required_transform": contract.get("required_transform", []),
            "build_spec": _render_build_spec(
                contract.get("build"),
                matrix_name=row["name"],
                context=match_context,
            ),
        }
    default = registry.get("default", {})
    return {
        "contract_id": "default",
        "status": default.get("status", "blocked_contract_missing"),
        "action": default.get("action", "blocked_ask_user"),
        "runner": "",
        "notes": default.get("notes", ""),
        "required_registry_fields": [],
        "required_transform": [],
        "build_spec": None,
    }


def _calendar_anchor_for_node(node: dict[str, Any]) -> str | None:
    build_spec = node.get("build_spec") or {}
    fields_spec = build_spec.get("fields_spec") or {}
    anchor = fields_spec.get("calendar_dates_from_matrix")
    if anchor:
        return str(anchor)
    if (
        node.get("contract_id") == "builtin_universe_membership"
        and _RICEQUANT_UNIVERSE_RE.fullmatch(str(node.get("code") or ""))
    ):
        return "ricequant_cn_eq_stock_quote_1d_close"
    return None


def _apply_calendar_anchor_guard(node: dict[str, Any], project_root: Path) -> None:
    if node.get("contract_status") not in _PLANNED_CONTRACT_STATUSES:
        return
    anchor = _calendar_anchor_for_node(node)
    target = node.get("target_watermark")
    if not anchor or not target:
        return
    anchor_path = project_root / ".data" / "matrix" / f"{anchor}.parquet"
    if not anchor_path.exists():
        return
    anchor_watermark = lineage_scan._cached_matrix_watermark(str(anchor_path))
    if anchor_watermark and str(target) > str(anchor_watermark):
        node["status"] = "blocked"
        node["action"] = "wait_for_calendar_anchor"
        node["contract_status"] = "blocked_calendar_anchor"
        node["blockers"] = list(node.get("blockers") or []) + [
            f"calendar_anchor:{anchor}:{anchor_watermark}<{target}"
        ]
        node["notes"] = (
            str(node.get("notes") or "")
            + f" 日历锚 {anchor} 仅到 {anchor_watermark}，raw 水位 {target}，需等待锚点 raw/matrix 更新。"
        ).strip()


def build_plan(project_root: Path, *, include_watermark: bool = True) -> dict[str, Any]:
    skill_dir = Path(__file__).resolve().parents[1]
    registry_path = skill_dir / "references" / "raw-to-matrix-build-registry.yaml"
    registry = _load_registry(registry_path)
    scan = lineage_scan.scan(project_root, include_watermark=include_watermark)

    matrix_nodes: list[dict[str, Any]] = []
    for row in scan["stale"]:
        contract = _classify(row, registry)
        target_watermarks = sorted(
            {
                raw.get("watermark")
                for raw in row.get("raws", [])
                if raw.get("watermark")
            }
        )
        node = {
            "id": f"matrix:{row['name']}",
            "type": "matrix",
            "code": row["name"],
            "status": "planned" if contract["status"] in _PLANNED_CONTRACT_STATUSES else "blocked",
            "action": contract["action"],
            "contract_status": contract["status"],
            "contract_id": contract["contract_id"],
            "runner": contract["runner"],
            "previous_watermark": row.get("matrix_watermark"),
            "target_watermark": target_watermarks[-1] if target_watermarks else None,
            "raws": row.get("raws", []),
            "issues": row.get("issues", []),
            "blockers": contract["required_registry_fields"] + contract["required_transform"],
            "build_spec": contract["build_spec"],
            "notes": contract["notes"],
        }
        _apply_calendar_anchor_guard(node, project_root)
        matrix_nodes.append(node)

    counts = Counter(node["contract_status"] for node in matrix_nodes)
    by_contract: dict[str, list[str]] = defaultdict(list)
    for node in matrix_nodes:
        by_contract[node["contract_id"]].append(node["code"])

    return {
        "scan_summary": {
            "matrix_total": scan["total_matrix_names"],
            "ok": scan["category_counts"].get("ok", 0),
            "stale": scan["category_counts"].get("stale", 0),
            "metadata": scan["category_counts"].get("metadata", 0),
            "watermark_checked": scan["watermark_checked"],
            "top_stale_raw": [
                {"raw_path": raw_path, "matrix_count": len(names)}
                for raw_path, names in list(scan["stale_by_raw"].items())[:20]
            ],
        },
        "contract_counts": dict(counts),
        "by_contract": {
            contract_id: names
            for contract_id, names in sorted(by_contract.items(), key=lambda item: (-len(item[1]), item[0]))
        },
        "matrix_nodes": matrix_nodes,
        "metadata_issues": scan["metadata_issues"],
    }


def _print_text(plan: dict[str, Any], *, top: int) -> None:
    summary = plan["scan_summary"]
    print(
        "matrix_total=%s ok=%s stale=%s metadata=%s watermark_checked=%s"
        % (
            summary["matrix_total"],
            summary["ok"],
            summary["stale"],
            summary["metadata"],
            summary["watermark_checked"],
        )
    )
    print("contract_counts=" + json.dumps(plan["contract_counts"], ensure_ascii=False, sort_keys=True))
    print()
    print("top contracts:")
    for contract_id, names in list(plan["by_contract"].items())[:top]:
        print(f"- {contract_id}: {len(names)}")
        for name in names[: min(8, len(names))]:
            print(f"  - {name}")
        if len(names) > 8:
            print(f"  - ... {len(names) - 8} more")
    if plan["metadata_issues"]:
        print()
        print("metadata issues:")
        for row in plan["metadata_issues"]:
            print(f"- {row['name']}: {', '.join(row['issues'])}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Plan matrix update eligibility without writing data.")
    parser.add_argument("--root", default=".", help="AQH project root")
    parser.add_argument("--json", action="store_true", help="emit full JSON plan")
    parser.add_argument("--top", type=int, default=20)
    parser.add_argument("--mtime-only", action="store_true", help="skip watermark scans")
    args = parser.parse_args()

    plan = build_plan(Path(args.root).resolve(), include_watermark=not args.mtime_only)
    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=2, default=str))
    else:
        _print_text(plan, top=args.top)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

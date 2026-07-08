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

from quant_core.data.adapter.matrix_governance import parse_temp_matrix_metadata
from quant_core.matrix import store


def _load_registry(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


_EXACT_PLACEHOLDER_RE = re.compile(r"^\{([A-Za-z_][A-Za-z0-9_]*)\}$")
_PLANNED_CONTRACT_STATUSES = {"auto_ready", "derived_auto_ready"}
_SKIP_WARN_STATUSES = {"blocked_temp_migration_required"}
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
        build_spec = _render_build_spec(
            contract.get("build"),
            matrix_name=row["name"],
            context=match_context,
        )
        matrix_class = contract.get("matrix_class")
        if build_spec and isinstance(build_spec.get("md_meta"), dict):
            build_spec["md_meta"].setdefault("matrix_class", matrix_class or "raw_direct")
            if matrix_class == "source_normalized":
                build_spec["md_meta"].setdefault("derivation", contract.get("derivation", ""))
        return {
            "contract_id": contract.get("id"),
            "status": contract.get("status"),
            "action": contract.get("action"),
            "runner": contract.get("runner"),
            "notes": contract.get("notes", ""),
            "required_registry_fields": contract.get("required_registry_fields", []),
            "required_transform": contract.get("required_transform", []),
            "build_spec": build_spec,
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
    # universe membership 日历锚定按 code 名模式判断 (不依赖 contract_id —
    # 2026-07-02 起该系 matrix 已 class 化, 契约 id 为 class__ 投影)
    if _RICEQUANT_UNIVERSE_RE.fullmatch(str(node.get("code") or "")) or str(
        node.get("code") or ""
    ) == "ricequant_cn_eq_stock_universe_1d_all_market_member":
        return "ricequant_cn_eq_stock_quote_1d_close"
    return None


def _apply_calendar_anchor_guard(node: dict[str, Any], project_root: Path) -> None:
    if node.get("contract_status") not in _PLANNED_CONTRACT_STATUSES:
        return
    anchor = _calendar_anchor_for_node(node)
    target = node.get("target_watermark")
    if not anchor or not target:
        return
    # 目录式优先 + 迁移窗口旧单文件双读
    anchor_path = lineage_scan._matrix_storage_path(project_root / ".data" / "matrix", anchor)
    if anchor_path is None:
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


def _scan_temp_matrix_nodes(
    project_root: Path,
    *,
    changed_matrix_codes: set[str],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Create temp-matrix owner-pipeline nodes affected by base matrix updates."""

    temp_root = project_root / ".data" / "temp_matrix"
    if not temp_root.exists() or not changed_matrix_codes:
        return [], []

    temp_storages = {
        name: store.matrix_dir(temp_root, name)
        for name in store.list_matrices(temp_root)
        if name.startswith("temp_")
    }
    for parquet in temp_root.glob("temp_*.parquet"):  # 迁移窗口 legacy (目录式优先)
        temp_storages.setdefault(parquet.stem, parquet)

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []
    for stem, storage in sorted(temp_storages.items()):
        meta = parse_temp_matrix_metadata(stem, temp_root / f"{stem}.md")
        upstream_hits = sorted(set(meta.upstream_matrices).intersection(changed_matrix_codes))
        if not upstream_hits:
            continue
        watermark = None
        try:
            watermark = lineage_scan._cached_matrix_watermark(str(storage))
        except Exception:  # noqa: BLE001
            watermark = None
        status = "blocked" if meta.stale else "planned"
        blockers = ["temp_matrix_marked_stale"] if meta.stale else []
        node = {
            "id": f"temp_matrix:{stem}",
            "type": "temp_matrix",
            "code": stem,
            "status": status,
            "action": "temp_matrix_update",
            "contract_status": "owner_pipeline",
            "contract_id": f"temp_owner:{meta.owner_code}",
            "runner": meta.rebuild_hint,
            "previous_watermark": watermark,
            "target_watermark": None,
            "upstream_matrices": upstream_hits,
            "issues": [],
            "blockers": blockers,
            "build_spec": None,
            "notes": (
                "temp matrix 由 owner 管线维护, 不走 raw→matrix data pipeline; "
                f"owner={meta.owner_code}"
            ),
        }
        nodes.append(node)
        for upstream in upstream_hits:
            edges.append(
                {
                    "from": f"matrix:{upstream}",
                    "to": node["id"],
                    "dep_type": "matrix_to_temp_matrix",
                }
            )
    return nodes, edges


def _find_standard_consumers(project_root: Path, matrix_code: str) -> list[dict[str, str]]:
    consumers: list[dict[str, str]] = []
    roots = [
        ("factor_standard", project_root / ".data" / "factor" / "code"),
        ("strategy_standard", project_root / ".data" / "strategy" / "code"),
    ]
    for entity_type, root in roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix not in {".py", ".md", ".yaml", ".yml", ".json"}:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if matrix_code not in text:
                continue
            consumers.append(
                {
                    "entity_type": entity_type,
                    "path": str(path.relative_to(project_root)),
                }
            )
    return consumers


def _owner_pipeline_nodes(project_root: Path, scan: dict[str, Any]) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for row in scan.get("owner_pipeline", []) or []:
        code = row["name"]
        consumers = _find_standard_consumers(project_root, code)
        has_standard_consumer = bool(consumers)
        nodes.append(
            {
                "id": f"owner_pipeline_matrix:{code}",
                "type": "owner_pipeline_matrix",
                "code": code,
                "status": "planned" if has_standard_consumer else "skipped_no_standard_consumer",
                "action": "owner_pipeline_update" if has_standard_consumer else "no_daily_maintenance",
                "contract_status": row.get("maintenance_scope"),
                "contract_id": f"owner_pipeline:{row.get('owner_code') or 'consumer'}",
                "runner": row.get("rebuild_hint") or "",
                "previous_watermark": row.get("matrix_watermark"),
                "target_watermark": None,
                "standard_consumers": consumers,
                "issues": row.get("issues", []),
                "blockers": [] if has_standard_consumer else ["standard_consumer_missing"],
                "build_spec": None,
                "notes": (
                    "由 standard factor/strategy 消费侧维护; 不进入 raw→matrix L1。"
                    if has_standard_consumer
                    else "未发现 standard factor/strategy 消费者; research 派生产物不做每日维护。"
                ),
            }
        )
    return nodes


def build_plan(project_root: Path, *, include_watermark: bool = True) -> dict[str, Any]:
    scan = lineage_scan.scan(project_root, include_watermark=include_watermark)

    from quant_core.data.matrix.executor import BUILTIN_CUSTOM_CONTRACTS, MatrixBuildError, MatrixBuildRegistry

    # ★ 血缘发现前先刷新 class 投影契约 (幂等): 新落地的 matrix/ 类即刻具备
    #   matrix_regex × raw_path_regex, 无需人工跑 registry-export 即可被本 plan 纳入。
    try:
        from quant_core.state_index.registry_sync import project_class_contracts

        projection = project_class_contracts()
        print(f"[plan] class 投影刷新: {projection}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 — 投影失败不阻塞 plan (退化为已入库契约)
        print(f"[plan] class 投影跳过: {exc}", file=sys.stderr)

    try:
        registry = MatrixBuildRegistry.load(None)  # 统一状态库读取
    except MatrixBuildError as exc:
        registry = {
            "contracts": BUILTIN_CUSTOM_CONTRACTS,
            "default": {
                "status": "blocked_registry_unavailable",
                "action": "blocked_registry_refresh",
                "notes": f"统一状态库不可达, plan 仅保留内置 custom contract: {exc}",
            },
        }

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
            "status": (
                "planned" if contract["status"] in _PLANNED_CONTRACT_STATUSES
                else "skipped_warn" if contract["status"] in _SKIP_WARN_STATUSES
                else "blocked"
            ),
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

    changed_matrix_codes = {node["code"] for node in matrix_nodes}
    temp_nodes, temp_edges = _scan_temp_matrix_nodes(
        project_root,
        changed_matrix_codes=changed_matrix_codes,
    )
    owner_nodes = _owner_pipeline_nodes(project_root, scan)

    counts = Counter(node["contract_status"] for node in matrix_nodes)
    by_contract: dict[str, list[str]] = defaultdict(list)
    for node in matrix_nodes:
        by_contract[node["contract_id"]].append(node["code"])

    return {
        "scan_summary": {
            "matrix_total": scan["total_matrix_names"],
            "ok": scan["category_counts"].get("ok", 0),
            "stale": scan["category_counts"].get("stale", 0),
            "owner_pipeline": scan["category_counts"].get("owner_pipeline", 0),
            "metadata": scan["category_counts"].get("metadata", 0),
            "deprecated": scan.get("deprecated_count", 0),
            "latest_market_watermark": scan.get("latest_market_watermark"),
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
        "owner_pipeline_nodes": owner_nodes,
        "temp_matrix_nodes": temp_nodes,
        "edges": temp_edges,
        "layers": [
            {"id": "L0", "name": "metadata_refresh", "node_types": ["raw"]},
            {"id": "L1", "name": "matrix_build_or_update", "node_types": ["matrix"]},
            {"id": "L2", "name": "owner_pipeline_matrix_update", "node_types": ["owner_pipeline_matrix", "temp_matrix"]},
            {"id": "L3", "name": "factor_cache_update", "node_types": ["factor"]},
            {"id": "L4", "name": "strategy_cache_update", "node_types": ["strategy"]},
            {"id": "L5", "name": "align_dq_stateindex", "node_types": ["align", "dq", "state_index"]},
        ],
        "metadata_issues": scan["metadata_issues"],
    }


def _print_text(plan: dict[str, Any], *, top: int) -> None:
    summary = plan["scan_summary"]
    print(
        "matrix_total=%s ok=%s stale=%s owner_pipeline=%s metadata=%s deprecated=%s latest_market=%s watermark_checked=%s"
        % (
            summary["matrix_total"],
            summary["ok"],
            summary["stale"],
            summary.get("owner_pipeline", 0),
            summary["metadata"],
            summary.get("deprecated", 0),
            summary.get("latest_market_watermark"),
            summary["watermark_checked"],
        )
    )
    print("contract_counts=" + json.dumps(plan["contract_counts"], ensure_ascii=False, sort_keys=True))
    print(f"owner_pipeline_nodes={len(plan.get('owner_pipeline_nodes') or [])}")
    print(f"temp_matrix_nodes={len(plan.get('temp_matrix_nodes') or [])}")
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

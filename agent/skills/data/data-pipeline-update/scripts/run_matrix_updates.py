#!/usr/bin/env python3
"""Execute auto-ready matrix update nodes from the data-pipeline-update plan.

The script is intentionally narrow:
- read plan/build_spec from plan_matrix_updates.py
- execute only auto_ready / derived_auto_ready nodes
- delegate matrix execution to quant_core.data.matrix.MatrixBuildExecutor
- leave contract_candidate / blocked_custom_builder untouched
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plan_matrix_updates

from quant_core.data.matrix.executor import MatrixBuildExecutor


PLANNED_STATUSES = {"auto_ready", "derived_auto_ready"}
MULTI_OUTPUT_EXTERNAL_CONTRACTS = {
    "gild_fund_portfolio_quarterly",
    "gild_holding_stat_qfii",
    "gogoal_industry_analyst_monthly",
    "gogoal_industry_analyst_monthly_ma7",
    "wind_fund_stock_portfolio_team",
    "wind_stock_valinfo_direct",
}


def _matrix_root(project_root: Path) -> Path:
    return project_root / ".data" / "matrix"


def _priority(node: dict[str, Any]) -> tuple[int, str]:
    cid = node.get("contract_id")
    code = node["code"]
    if cid == "ricequant_quote_1d_direct_fields":
        return (10, code)
    if cid in {
        "ricequant_valuation_1d_direct_fields",
        "ricequant_turnover_1d_direct_fields",
        "ricequant_profitability_1d_direct_fields",
        "ricequant_vwap_1d_direct",
        "ricequant_index_quote_1d_close_direct",
    }:
        return (20, code)
    if cid == "ricequant_adj_factor_event_pit":
        return (25, code)
    if cid == "ricequant_quote_1d_daily_adj_factor":
        return (30, code)
    if cid in {"ricequant_sparse_status_flags", "ricequant_basicinfo_listed_date_snapshot"}:
        return (35, code)
    if node.get("contract_status") == "derived_auto_ready":
        return (40, code)
    if cid in {"builtin_universe_membership", "gild_industry_matrix"}:
        return (50, code)
    if cid == "wind_stock_valinfo_direct":
        return (55, code)
    if cid == "wind_fund_stock_portfolio_team":
        return (60, code)
    return (100, code)


def _node_changed_since(node: dict[str, Any], since: pd.Timestamp | None) -> bool:
    if since is None:
        return True
    dates: list[pd.Timestamp] = []
    for key in ("target_watermark", "previous_watermark"):
        value = node.get(key)
        if value:
            parsed = pd.Timestamp(value)
            if not pd.isna(parsed):
                dates.append(parsed.normalize())
    for raw in node.get("raws") or []:
        watermark = raw.get("watermark")
        if watermark:
            parsed = pd.Timestamp(watermark)
            if not pd.isna(parsed):
                dates.append(parsed.normalize())
        mtime = raw.get("mtime")
        if mtime:
            parsed = pd.Timestamp(datetime.fromtimestamp(float(mtime), tz=UTC))
            if not pd.isna(parsed):
                dates.append(parsed.tz_convert(None).normalize())
    return bool(dates and max(dates) >= since.normalize())


def run(
    project_root: Path,
    *,
    execute: bool,
    only: set[str] | None = None,
    since: pd.Timestamp | None = None,
) -> dict[str, Any]:
    plan = plan_matrix_updates.build_plan(project_root, include_watermark=True)
    nodes = [
        node for node in plan["matrix_nodes"]
        if node.get("contract_status") in PLANNED_STATUSES
    ]
    if only:
        nodes = [node for node in nodes if node["code"] in only]
    nodes = [node for node in nodes if _node_changed_since(node, since)]
    nodes = sorted(nodes, key=_priority)
    results: list[dict[str, Any]] = []
    external_results_by_contract: dict[str, dict[str, Any]] = {}
    executor = MatrixBuildExecutor(
        matrix_root=_matrix_root(project_root),
        temp_matrix_root=project_root / ".data" / "temp_matrix",
        project_root=project_root,
    )
    for node in nodes:
        try:
            contract_id = str(node.get("contract_id") or "")
            if execute and contract_id in external_results_by_contract:
                detail = {
                    "status": "done_reused_external",
                    "original": external_results_by_contract[contract_id],
                }
            else:
                detail = executor.run_plan_node(node, execute=execute)
                if execute and contract_id in MULTI_OUTPUT_EXTERNAL_CONTRACTS:
                    external_results_by_contract[contract_id] = detail.copy()
            status = detail.pop("status", "done")
        except Exception as exc:  # noqa: BLE001
            status = "failed"
            detail = {"error": f"{type(exc).__name__}: {exc}"}
        results.append(
            {
                "code": node["code"],
                "contract_id": node.get("contract_id"),
                "action": node.get("action"),
                "status": status,
                **detail,
            }
        )
        if status == "failed":
            break
    counts: dict[str, int] = {}
    for row in results:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    skipped_temp = [
        n for n in plan["matrix_nodes"]
        if n.get("status") == "skipped_warn"
    ]
    warnings: list[dict[str, str]] = []
    for n in skipped_temp:
        warnings.append({
            "code": n["code"],
            "contract_status": n.get("contract_status", ""),
            "message": f"temp_matrix '{n['code']}' 由消费侧维护，不随 raw 更新自动刷新。",
        })
    return {"execute": execute, "counts": counts, "results": results, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute planned auto-ready matrix updates.")
    parser.add_argument("--root", default=".", help="AQH project root")
    parser.add_argument("--execute", action="store_true", help="write matrix outputs")
    parser.add_argument("--matrix", action="append", default=[], help="limit to matrix name; repeatable")
    parser.add_argument("--since", help="only execute nodes whose raw watermark or mtime is on/after YYYY-MM-DD")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args()

    since = pd.Timestamp(args.since) if args.since else None
    payload = run(
        Path(args.root).resolve(),
        execute=args.execute,
        only=set(args.matrix) or None,
        since=since,
    )
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        print("execute=%s counts=%s" % (payload["execute"], json.dumps(payload["counts"], ensure_ascii=False)))
        for row in payload["results"]:
            print(f"- {row['status']}: {row['code']} ({row['contract_id']})")
            if row.get("time_range"):
                print(f"  time_range={row['time_range']}")
            if row.get("error"):
                print(f"  error={row['error']}")
    for w in payload.get("warnings", []):
        print(f"- WARN: {w['message']}")
    return 0 if not any(row["status"] == "failed" for row in payload["results"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())

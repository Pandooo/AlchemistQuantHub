#!/usr/bin/env python3
"""Stage full matrix governance classification into .data/matrix_new.

The script does not copy parquet files and does not mutate .data/matrix.  It
creates audit artifacts in .data/matrix_new so the staged governance result can
be reviewed before any destructive replacement.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

PIPELINE_SCRIPTS_DIR = (
    Path(__file__).resolve().parents[1]
    / "agent"
    / "skills"
    / "data"
    / "data-pipeline-update"
    / "scripts"
)
REGISTRY_PATH = (
    Path(__file__).resolve().parents[1]
    / "agent"
    / "skills"
    / "data"
    / "data-pipeline-update"
    / "references"
    / "raw-to-matrix-build-registry.yaml"
)

sys.path.insert(0, str(PIPELINE_SCRIPTS_DIR))
import lineage_scan

BASE_CLASSES = {"raw_direct", "raw_state", "source_normalized"}
SOURCE_NORMALIZED_NAMES = {
    "ricequant_cn_eq_stock_dividend_y_sum": "source-local annual dividend aggregation; derivation metadata required",
    "wind_cn_eq_stock_fininfo_is_ttm_net_profit": "source-local TTM latest-4-quarter aggregation; derivation metadata required",
    "gild_cn_eq_stock_fininfo_derived_pit_npdeductnonrecurringpl": "vendor/source derived PIT field; derivation metadata required",
    "gild_cn_eq_stock_fininfo_derived_ttm_netprofitcut": "vendor/source derived TTM field; derivation metadata required",
}
SOURCE_NORMALIZED_PATTERNS = (
    re.compile(r"^ricequant_cn_eq_stock_quote_1d_(open|high|low|close)_adj$"),
)
RAW_STATE_HINT_RE = re.compile(
    r"raw[- ]state|event_state|event raw-state|interval_state|PIT event|成分|持仓|区间|membership",
    re.I,
)
SOURCE_NORMALIZED_HINT_RE = re.compile(
    r"source_normalized|派生公式|derived_from_parent|复权价",
    re.I,
)
TEMP_OWNER_BY_CONTRACT = {
    "gild_fund_portfolio_quarterly": "research_team_fund_flow",
    "gild_fund_herding": "research_team_herding",
    "gogoal_industry_analyst_monthly": "research_team_industry_analyst",
    "gogoal_industry_analyst_monthly_ma7": "research_team_industry_analyst",
    "internal_ms_matrix": "research_ms",
    "ricequant_industry_financial_monthly_team": "research_team_industry_financial",
    "wind_fund_stock_portfolio_team_derived": "research_team_fund_flow",
}


@dataclass(frozen=True)
class ContractMatch:
    contract_id: str
    status: str
    action: str
    matrix_class: str | None
    notes: str
    derivation: str


def _load_registry(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _match_any(patterns: list[str] | None, value: str) -> bool:
    if not patterns:
        return True
    return any(re.search(pattern, value) for pattern in patterns)


def _parse_line(text: str, label: str) -> str:
    prefix = f"- {label}:"
    for line in text.splitlines():
        if line.strip().startswith(prefix):
            return line.split(":", 1)[1].strip()
    return ""


def _read_md(md_path: Path | None) -> str:
    if md_path is None or not md_path.exists():
        return ""
    try:
        return md_path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _raw_paths_from_md(md_path: Path | None, project_root: Path) -> list[str]:
    if md_path is None or not md_path.exists():
        return []
    paths, _errors = lineage_scan._parse_raw_paths(md_path, project_root)
    return [lineage_scan._rel(path, project_root) for path in paths]


def _contract_for(
    registry: dict[str, Any],
    *,
    matrix_name: str,
    raw_paths: list[str],
) -> ContractMatch | None:
    for contract in registry.get("contracts") or []:
        if not _match_any(contract.get("matrix_regex"), matrix_name):
            continue
        raw_patterns = contract.get("raw_path_regex")
        if raw_patterns and raw_paths and not any(
            _match_any(raw_patterns, raw_path) for raw_path in raw_paths
        ):
            continue
        build = contract.get("build") if isinstance(contract.get("build"), dict) else {}
        md_meta = build.get("md_meta") if isinstance(build.get("md_meta"), dict) else {}
        derivation = str(
            contract.get("derivation")
            or build.get("derivation")
            or md_meta.get("derivation")
            or ""
        )
        return ContractMatch(
            contract_id=str(contract.get("id") or ""),
            status=str(contract.get("status") or ""),
            action=str(contract.get("action") or ""),
            matrix_class=contract.get("matrix_class") or md_meta.get("matrix_class"),
            notes=str(contract.get("notes") or ""),
            derivation=derivation,
        )
    return None


def _source_normalized_reason(name: str, text: str, contract: ContractMatch | None) -> str:
    if name in SOURCE_NORMALIZED_NAMES:
        return SOURCE_NORMALIZED_NAMES[name]
    if any(pattern.search(name) for pattern in SOURCE_NORMALIZED_PATTERNS):
        return "adjusted price side output; derivation metadata required"
    if contract and contract.status == "derived_auto_ready":
        return contract.derivation or "derived_auto_ready contract"
    if "matrix 类型: source_normalized" in text:
        return "metadata declares source_normalized"
    return ""


def _slug_token(value: str) -> str:
    token = re.sub(r"[^A-Za-z0-9]+", "_", value.lower()).strip("_")
    token = re.sub(r"_+", "_", token)
    return token or "unknown"


def _freq_token(name: str, frequency: str) -> str:
    haystack = f"{name} {frequency}".lower()
    if "30min" in haystack:
        return "30min"
    if "monthly" in haystack or "month" in haystack:
        return "1m"
    if "quarter" in haystack or "季" in haystack:
        return "1q"
    if "year" in haystack or "年度" in haystack or "1y" in haystack:
        return "1y"
    if "1d" in haystack or "daily" in haystack or "日" in haystack:
        return "1d"
    if "event" in haystack:
        return "event"
    return _slug_token(frequency or "unknown")


def _temp_target_name(name: str, frequency: str, contract: ContractMatch | None) -> str:
    contract_id = contract.contract_id if contract else ""
    owner = TEMP_OWNER_BY_CONTRACT.get(contract_id, "research_matrix_governance")
    indicator = _slug_token(name)
    freq = _freq_token(name, frequency)
    return f"temp_{owner}_{indicator}_{freq}"


def _classify_matrix(
    *,
    name: str,
    has_parquet: bool,
    has_md: bool,
    text: str,
    raw_paths: list[str],
    contract: ContractMatch | None,
) -> dict[str, Any]:
    issues: list[str] = []
    if not has_parquet:
        issues.append("parquet_missing")
    if not has_md:
        issues.append("md_missing")
    if not raw_paths and has_md:
        issues.append("raw_line_missing_or_unparsed")

    md_matrix_class = _parse_line(text, "matrix 类型")
    transform_desc = _parse_line(text, "数据变形描述")
    derivation_line = _parse_line(text, "派生公式")
    frequency = _parse_line(text, "频率")

    if name.startswith("temp_"):
        issues.append("temp_name_in_base_matrix")
        return {
            "name": name,
            "matrix_class": "temp_matrix",
            "target_layer": "temp_matrix",
            "target_action": "move_to_temp_matrix_root",
            "target_name": name,
            "contract_id": contract.contract_id if contract else "",
            "contract_status": contract.status if contract else "",
            "classification_reason": "temp_ prefix is not admitted in base matrix",
            "raw_paths": raw_paths,
            "frequency": frequency,
            "issues": issues,
        }

    if contract and (contract.status == "blocked_temp_migration_required" or contract.matrix_class == "temp_matrix"):
        target_name = _temp_target_name(name, frequency, contract)
        return {
            "name": name,
            "matrix_class": "temp_matrix",
            "target_layer": "temp_matrix",
            "target_action": "migrate_to_owner_temp_or_cache",
            "target_name": target_name,
            "contract_id": contract.contract_id,
            "contract_status": contract.status,
            "classification_reason": contract.notes,
            "raw_paths": raw_paths,
            "frequency": frequency,
            "issues": issues,
        }

    sn_reason = _source_normalized_reason(name, text, contract)
    if sn_reason:
        if not derivation_line and not (contract and contract.derivation):
            issues.append("source_normalized_derivation_missing")
        return {
            "name": name,
            "matrix_class": "source_normalized",
            "target_layer": "matrix_new",
            "target_action": "keep_with_derivation_metadata",
            "target_name": name,
            "contract_id": contract.contract_id if contract else "",
            "contract_status": contract.status if contract else "",
            "classification_reason": sn_reason,
            "raw_paths": raw_paths,
            "frequency": frequency,
            "issues": issues,
        }

    if contract and contract.matrix_class in BASE_CLASSES:
        matrix_class = contract.matrix_class
        reason = f"contract declares {contract.matrix_class}"
        if matrix_class == "source_normalized" and not derivation_line and not contract.derivation:
            issues.append("source_normalized_derivation_missing")
    elif md_matrix_class in BASE_CLASSES:
        matrix_class = md_matrix_class
        reason = f"metadata declares {md_matrix_class}"
    elif RAW_STATE_HINT_RE.search("\n".join([name, transform_desc, text])):
        matrix_class = "raw_state"
        reason = "raw-state/event/interval hint in metadata"
    elif SOURCE_NORMALIZED_HINT_RE.search("\n".join([name, transform_desc])):
        matrix_class = "source_normalized"
        reason = "source-normalized hint in transform metadata"
        if not derivation_line and not (contract and contract.derivation):
            issues.append("source_normalized_derivation_missing")
    else:
        matrix_class = "raw_direct"
        reason = "default raw_direct after no temp/source-normalized/raw-state rule matched"

    if contract and contract.status in {"blocked_contract_missing", "blocked_custom_builder"}:
        issues.append(f"contract_status:{contract.status}")

    return {
        "name": name,
        "matrix_class": matrix_class,
        "target_layer": "matrix_new",
        "target_action": "keep_base_matrix_candidate",
        "target_name": name,
        "contract_id": contract.contract_id if contract else "",
        "contract_status": contract.status if contract else "",
        "classification_reason": reason,
        "raw_paths": raw_paths,
        "frequency": frequency,
        "issues": issues,
    }


def build_classification(
    project_root: Path,
    *,
    registry_path: Path | None = None,
) -> dict[str, Any]:
    project_root = project_root.resolve()
    matrix_root = project_root / ".data" / "matrix"
    if registry_path is None:
        registry_path = REGISTRY_PATH
    registry = _load_registry(registry_path)

    parquets = {path.stem: path for path in matrix_root.glob("*.parquet")}
    mds = {
        path.stem: path
        for path in matrix_root.glob("*.md")
        if path.stem.lower() not in {"catalog", "catalogue", "index"}
    }
    names = sorted(set(parquets) | set(mds))
    rows: list[dict[str, Any]] = []
    for name in names:
        md_path = mds.get(name)
        text = _read_md(md_path)
        raw_paths = _raw_paths_from_md(md_path, project_root)
        contract = _contract_for(registry, matrix_name=name, raw_paths=raw_paths)
        rows.append(
            _classify_matrix(
                name=name,
                has_parquet=name in parquets,
                has_md=name in mds,
                text=text,
                raw_paths=raw_paths,
                contract=contract,
            )
        )

    class_counts = Counter(row["matrix_class"] for row in rows)
    layer_counts = Counter(row["target_layer"] for row in rows)
    action_counts = Counter(row["target_action"] for row in rows)
    issue_counts: Counter[str] = Counter()
    for row in rows:
        for issue in row["issues"]:
            issue_counts[issue.split(":", 1)[0]] += 1

    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "matrix_root": ".data/matrix",
        "staging_root": ".data/matrix_new",
        "temp_matrix_root": ".data/temp_matrix",
        "total": len(rows),
        "parquet_count": len(parquets),
        "md_count": len(mds),
        "class_counts": dict(sorted(class_counts.items())),
        "layer_counts": dict(sorted(layer_counts.items())),
        "action_counts": dict(sorted(action_counts.items())),
        "issue_counts": dict(sorted(issue_counts.items())),
        "rows": rows,
    }


def _wiki_matrix(name: str) -> str:
    return f"[[matrix/{name}|{name}]]"


def _render_readme(result: dict[str, Any]) -> str:
    return f"""# matrix_new staging

> 导航: [[MOC|← 数据总览]] · [[matrix/CATALOG|现有 Matrix]] · [[temp_matrix/README|Temp Matrix]] · [[matrix_new/CLASSIFICATION|分类报告]] · [[matrix_new/ACCESS_AUDIT|审计报告]]

`matrix_new` 是基础 matrix 治理 staging 区。它不作为消费入口, 不被 `MatrixAdapter` 默认读取, 不参与每日 raw→matrix update。

## 本轮规则

- `.data/matrix/` 暂不替换、不删除。
- base matrix 治理结果先写入 `.data/matrix_new/` 的审计文档和 manifest。
- `temp_matrix` 按正常方式构建到 `.data/temp_matrix/`, 不放在 `matrix_new`。
- 只有 `matrix_new` 审计通过、消费者依赖迁移完成、替换计划被确认后, 才能执行 `.data/matrix` 替换。

## 当前 staging 摘要

- 生成时间: `{result['generated_at']}`
- 当前 matrix 总数: {result['total']}
- class_counts: `{json.dumps(result['class_counts'], ensure_ascii=False, sort_keys=True)}`
- layer_counts: `{json.dumps(result['layer_counts'], ensure_ascii=False, sort_keys=True)}`
- issue_counts: `{json.dumps(result['issue_counts'], ensure_ascii=False, sort_keys=True)}`

## 替换前硬门槛

1. `CLASSIFICATION.md` 中 P0 temp 候选全部有 owner、目标 temp/cache、消费者迁移计划。
2. `source_normalized` 全部补齐 derivation 元数据。
3. `matrix_new` 中 base 候选不包含 `temp_matrix` 命名或研究/策略特征。
4. `plan_matrix_updates.py` 对新 base 集合 dry-run 无新增 metadata issue。
5. 用户确认替换窗口后, 才能执行备份与目录替换。
"""


def _render_classification(result: dict[str, Any]) -> str:
    by_class: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in result["rows"]:
        by_class[row["matrix_class"]].append(row)

    lines = [
        "# matrix_new CLASSIFICATION",
        "",
        "> 导航: [[matrix_new/README|matrix_new]] · [[matrix/CATALOG|现有 Matrix]] · [[temp_matrix/README|Temp Matrix]]",
        "",
        "## Summary",
        "",
        f"- generated_at: `{result['generated_at']}`",
        f"- total: {result['total']}",
        f"- parquet_count: {result['parquet_count']}",
        f"- md_count: {result['md_count']}",
        f"- class_counts: `{json.dumps(result['class_counts'], ensure_ascii=False, sort_keys=True)}`",
        f"- layer_counts: `{json.dumps(result['layer_counts'], ensure_ascii=False, sort_keys=True)}`",
        f"- issue_counts: `{json.dumps(result['issue_counts'], ensure_ascii=False, sort_keys=True)}`",
        "",
    ]

    for matrix_class in ["temp_matrix", "source_normalized", "raw_state", "raw_direct"]:
        rows = by_class.get(matrix_class, [])
        lines.extend([f"## {matrix_class}", ""])
        if not rows:
            lines.extend(["- (none)", ""])
            continue
        lines.append("| matrix | target | contract | issues | reason |")
        lines.append("|---|---|---|---|---|")
        for row in rows:
            issue_text = ", ".join(row["issues"]) if row["issues"] else ""
            reason = str(row["classification_reason"]).replace("|", "\\|")
            target = f"{row['target_layer']}:{row['target_name']}"
            contract = row["contract_id"] or row["contract_status"] or ""
            lines.append(
                f"| {_wiki_matrix(row['name'])} | `{target}` | `{contract}` | `{issue_text}` | {reason} |"
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def write_staging(result: dict[str, Any], project_root: Path) -> None:
    root = project_root / ".data" / "matrix_new"
    root.mkdir(parents=True, exist_ok=True)
    (root / "README.md").write_text(_render_readme(result), encoding="utf-8")
    (root / "CLASSIFICATION.md").write_text(_render_classification(result), encoding="utf-8")
    csv_path = root / "classification.csv"
    fieldnames = [
        "name",
        "matrix_class",
        "target_layer",
        "target_action",
        "target_name",
        "contract_id",
        "contract_status",
        "frequency",
        "raw_paths",
        "issues",
        "classification_reason",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in result["rows"]:
            writer.writerow(
                {
                    key: (
                        ";".join(row[key])
                        if key in {"raw_paths", "issues"}
                        else row.get(key, "")
                    )
                    for key in fieldnames
                }
            )


def _print_text(result: dict[str, Any]) -> None:
    print(
        "matrix_total=%s parquet=%s md=%s"
        % (result["total"], result["parquet_count"], result["md_count"])
    )
    print("class_counts=" + json.dumps(result["class_counts"], ensure_ascii=False, sort_keys=True))
    print("layer_counts=" + json.dumps(result["layer_counts"], ensure_ascii=False, sort_keys=True))
    print("issue_counts=" + json.dumps(result["issue_counts"], ensure_ascii=False, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage matrix governance classification into .data/matrix_new.")
    parser.add_argument("--root", default=".", help="AQH project root")
    parser.add_argument("--registry", default=None, help="registry YAML path")
    parser.add_argument("--write", action="store_true", help="write .data/matrix_new staging docs")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args()

    project_root = Path(args.root).resolve()
    result = build_classification(
        project_root,
        registry_path=Path(args.registry).resolve() if args.registry else None,
    )
    if args.write:
        write_staging(result, project_root)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    else:
        _print_text(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

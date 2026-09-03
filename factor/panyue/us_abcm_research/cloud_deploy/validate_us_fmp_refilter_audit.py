"""US ABCM 正式训练前的 FMP 普通股重筛审计硬门。

只读已提交的 refilter audit manifest 与原始归档，不读写 raw parquet，
不修改 matrix。ECS 数据 gate 与 GPU 正式 launcher 都必须调用本门。
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class RefilterContract:
    operation_id: str = "us_acs_refilter_20260714T020338Z"
    plan_sha256: str = "8f22737acacf2c27c314a53835897dd7022d825183aef5b7e434a7ad11ec5300"
    archive_sha256: str = "25c830140e6d904878937d10b5a3cc11a0d81d733d4773340a96b2b4fea1da92"
    allowed_symbols_sha256: str = "91b61cdb4fb22c2371443d17e4d820e054c7f2452b58d27a39f15755e8570660"
    filter_version: str = "2026-07-14.v2"
    before_symbols: int = 7897
    after_symbols: int = 7681
    excluded_symbols: int = 216
    published_files: int = 45


DEFAULT_CONTRACT = RefilterContract()
DEFAULT_MANIFEST = Path(
    ".data/raw/fmp/_audit/us_acs_common_filter/"
    "us_acs_refilter_20260714T020338Z/manifest.json"
)
DEFAULT_ARCHIVE = Path(
    "/lakebase/data/raw/fmp/_archive/us_abcm_fmp_raw_2005_2026.tar.gz"
)
KNOWN_EXCLUDED = frozenset(
    {"ADNWW", "AIMAW", "AMNA", "BCM", "CBX", "COW", "GIGGW", "ZXZZT"}
)
EXPECTED_REASON_COUNTS = {
    "exchange_test_security": 2,
    "fmp_etf_list": 119,
    "name_debt": 19,
    "name_fund_brand": 2,
    "nasdaq_fifth_letter_warrant": 74,
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _finding(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {"severity": "error", "code": code, "message": message, "details": details}


def validate_refilter_audit(
    *,
    manifest_path: str | Path,
    archive_path: str | Path,
    contract: RefilterContract = DEFAULT_CONTRACT,
) -> dict[str, Any]:
    """核验重筛事务、精确宇宙口径与不可变原始归档。"""
    manifest_path = Path(manifest_path)
    archive_path = Path(archive_path)
    findings: list[dict[str, Any]] = []

    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - 损坏/缺失的审计文件必须 fail-closed
        payload = {}
        findings.append(
            _finding(
                "manifest_read_error",
                "无法读取 refilter audit manifest",
                path=str(manifest_path),
                exception=f"{type(exc).__name__}: {exc}",
            )
        )

    plan = payload.get("plan") if isinstance(payload, dict) else None
    result = payload.get("result") if isinstance(payload, dict) else None
    if not isinstance(plan, dict) or not isinstance(result, dict):
        findings.append(
            _finding(
                "manifest_contract",
                "refilter audit manifest 必须同时包含 plan/result 对象",
            )
        )
        plan = {}
        result = {}

    universe = plan.get("universe") if isinstance(plan.get("universe"), dict) else {}
    filter_audit = (
        universe.get("filter_audit")
        if isinstance(universe.get("filter_audit"), dict)
        else {}
    )
    checks = (
        (plan.get("operation_id") == contract.operation_id, "operation_id", "plan operation_id 不一致"),
        (result.get("operation_id") == contract.operation_id, "result_operation_id", "result operation_id 不一致"),
        (plan.get("plan_sha256") == contract.plan_sha256, "plan_sha256", "plan SHA-256 不一致"),
        (result.get("plan_sha256") == contract.plan_sha256, "result_plan_sha256", "result plan SHA-256 不一致"),
        (plan.get("status") == "planned", "plan_status", "plan 状态必须为 planned"),
        (result.get("status") == "committed", "result_status", "result 状态必须为 committed"),
        (plan.get("blockers") == [], "plan_blockers", "plan blockers 必须为空"),
        (plan.get("filter_contract_version") == contract.filter_version, "filter_version", "过滤契约版本不一致"),
        (universe.get("before_symbols") == contract.before_symbols, "before_symbols", "重筛前 symbol 数不一致"),
        (universe.get("after_symbols") == contract.after_symbols, "after_symbols", "重筛后 symbol 数不一致"),
        (universe.get("removed_symbols") == contract.excluded_symbols, "removed_symbols", "移除 symbol 数不一致"),
        (universe.get("allowed_symbols_sha256") == contract.allowed_symbols_sha256, "allowed_symbols_sha256", "allowed symbol 集 SHA-256 不一致"),
        (filter_audit.get("filter_version") == contract.filter_version, "audit_filter_version", "filter audit 版本不一致"),
        (filter_audit.get("excluded_rows") == contract.excluded_symbols, "excluded_rows", "filter audit 排除行数不一致"),
        (filter_audit.get("kept_rows") == contract.after_symbols, "kept_rows", "filter audit 保留行数不一致"),
        (filter_audit.get("exclude_reasons") == EXPECTED_REASON_COUNTS, "exclude_reasons", "排除原因计数不一致"),
        (result.get("archive_sha256") == contract.archive_sha256, "result_archive_sha256", "result 归档 SHA-256 不一致"),
    )
    for passed, code, message in checks:
        if not passed:
            findings.append(_finding(code, message))

    backup_archive = plan.get("backup_archive")
    if not isinstance(backup_archive, dict) or backup_archive.get("sha256") != contract.archive_sha256:
        findings.append(_finding("plan_archive_sha256", "plan 中的原始归档 SHA-256 不一致"))
    elif backup_archive.get("name") != archive_path.name:
        findings.append(
            _finding(
                "archive_name",
                "plan 中的原始归档名与实际路径不一致",
                expected=backup_archive.get("name"),
                actual=archive_path.name,
            )
        )

    plan_files = plan.get("files") if isinstance(plan.get("files"), list) else []
    result_files = result.get("files") if isinstance(result.get("files"), dict) else {}
    plan_paths = {item.get("path") for item in plan_files if isinstance(item, dict)}
    if len(plan_files) != contract.published_files or len(plan_paths) != contract.published_files:
        findings.append(
            _finding(
                "plan_file_count",
                "plan 文件清单数量/唯一性不一致",
                rows=len(plan_files),
                unique_paths=len(plan_paths),
                expected=contract.published_files,
            )
        )
    if set(result_files) != plan_paths:
        findings.append(_finding("result_file_set", "result 发布文件集与 plan 不一致"))
    unpublished = sorted(
        path
        for path, item in result_files.items()
        if not isinstance(item, dict) or item.get("published") is not True
    )
    if unpublished:
        findings.append(
            _finding("unpublished_files", "refilter 存在未提交文件", paths=unpublished)
        )

    excluded_records = filter_audit.get("excluded_records")
    excluded_records = excluded_records if isinstance(excluded_records, list) else []
    excluded = {
        item.get("symbol")
        for item in excluded_records
        if isinstance(item, dict) and isinstance(item.get("symbol"), str)
    }
    if len(excluded_records) != contract.excluded_symbols or len(excluded) != contract.excluded_symbols:
        findings.append(
            _finding(
                "excluded_record_set",
                "逐标的排除审计数量/唯一性不一致",
                rows=len(excluded_records),
                unique_symbols=len(excluded),
                expected=contract.excluded_symbols,
            )
        )
    missing_known = sorted(KNOWN_EXCLUDED.difference(excluded))
    if missing_known:
        findings.append(
            _finding(
                "known_excluded_missing",
                "已知 ETF/ETN/warrant/test 证券未出现在排除审计中",
                symbols=missing_known,
            )
        )

    archive_actual_sha256 = None
    if not archive_path.is_file():
        findings.append(
            _finding("archive_missing", "原始 FMP 归档不存在", path=str(archive_path))
        )
    else:
        archive_actual_sha256 = _sha256(archive_path)
        if archive_actual_sha256 != contract.archive_sha256:
            findings.append(
                _finding(
                    "archive_hash_mismatch",
                    "原始 FMP 归档 SHA-256 漂移",
                    expected=contract.archive_sha256,
                    actual=archive_actual_sha256,
                )
            )

    return {
        "schema_version": 1,
        "check": "us_abcm_fmp_refilter_audit",
        "passed": not findings,
        "manifest": str(manifest_path.resolve()),
        "archive": str(archive_path.resolve()),
        "archive_sha256": archive_actual_sha256,
        "contract": asdict(contract),
        "summary": {
            "errors": len(findings),
            "published_files": len(result_files),
            "excluded_symbols": len(excluded),
        },
        "findings": findings,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="US ABCM FMP 普通股重筛审计硬门")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = validate_refilter_audit(manifest_path=args.manifest, archive_path=args.archive)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

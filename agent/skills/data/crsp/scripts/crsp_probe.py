#!/usr/bin/env python3
"""CRSP/WRDS 连接与 CIZ schema 探测。

只读取 PostgreSQL 元数据；不下载 CRSP 业务数据，不写 .data/raw。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

from data.pipeline.clients.wrds_client import (  # noqa: E402
    WrdsAccessError,
    WrdsConfigError,
    canonical_schema_fingerprint,
    connect_read_only,
    describe_table,
    list_tables,
    load_wrds_settings,
    probe_connection,
    validate_identifier,
)

CIZ_CONTRACTS: dict[str, dict[str, Any]] = {
    "security_info": {
        "candidates": ["stksecurityinfohist", "stocknames_v2"],
        "required_columns": ["permno"],
        "desired_columns": [
            "secinfostartdt",
            "secinfoenddt",
            "securitytype",
            "securitysubtype",
            "sharetype",
            "usincflg",
            "primaryexch",
            "tradingstatusflg",
            "securitynm",
            "issuernm",
            "ticker",
            "cusip",
        ],
    },
    "issuer_info": {
        "candidates": ["stkissuerinfohist"],
        "required_columns": ["permco"],
        "desired_columns": ["issuerinfostartdt", "issuerinfoenddt", "issuertype", "issuernm"],
    },
    "daily_security": {
        "candidates": ["stkdlysecuritydata", "dsf_v2"],
        "required_columns": ["permno", "dlycaldt"],
        "desired_columns": [
            "dlyret",
            "dlyretx",
            "dlyprc",
            "dlyprcflg",
            "dlyvol",
            "dlyclose",
            "dlycap",
            "dlyshrout",
            "dlyfloatshrqty",
            "dlydelflg",
        ],
    },
    "daily_primary": {
        "candidates": ["stkdlysecurityprimarydata"],
        "required_columns": ["permno", "dlycaldt"],
        "desired_columns": ["dlyopen", "dlyhigh", "dlylow", "dlyclose", "dlybid", "dlyask"],
    },
    "daily_adjustment": {
        "candidates": ["stkdlycumulativeadjfactor"],
        "required_columns": ["permno", "dlycaldt", "dlycumfacpr", "dlycumfacshr"],
        "desired_columns": [],
    },
    "distributions": {
        "candidates": ["stkdistributions"],
        "required_columns": ["permno", "disexdt", "disseqnbr"],
        "desired_columns": [
            "disordinaryflg",
            "distype",
            "disfreqtype",
            "dispaymenttype",
            "disdetailtype",
            "distaxtype",
            "disorigcurtype",
            "disdivamt",
            "disfacpr",
            "disfacshr",
            "disdeclaredt",
            "disrecorddt",
            "dispaydt",
            "dispermno",
            "dispermco",
        ],
    },
    "delists": {
        "candidates": ["stkdelists"],
        "required_columns": ["permno", "delistingdt", "delret"],
        "desired_columns": [
            "delretmisstype",
            "delactiontype",
            "delstatustype",
            "delreasontype",
            "delpaymenttype",
            "delpermno",
            "delpermco",
            "delnextdt",
            "delnextprc",
            "delamtdt",
            "deldivamt",
        ],
    },
}


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path = path.expanduser().resolve()
    data_root = (PROJECT_ROOT / ".data").resolve()
    if path == data_root or data_root in path.parents:
        raise ValueError("schema probe 不能写 .data；正式 raw 必须由 CRSP source pipeline 发布")
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _resolve_contracts(
    table_rows: list[dict[str, str]],
    columns_by_table: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    available = {row["table_name"].lower(): row["table_name"] for row in table_rows}
    result: dict[str, Any] = {}
    for dataset, contract in CIZ_CONTRACTS.items():
        matched = next(
            (available[name.lower()] for name in contract["candidates"] if name.lower() in available),
            None,
        )
        if matched is None:
            result[dataset] = {
                "status": "MISSING_TABLE",
                "candidates": contract["candidates"],
            }
            continue
        present = {
            item["column_name"].lower()
            for item in columns_by_table.get(matched, [])
        }
        required = [name.lower() for name in contract["required_columns"]]
        desired = [name.lower() for name in contract["desired_columns"]]
        missing_required = [name for name in required if name not in present]
        missing_desired = [name for name in desired if name not in present]
        result[dataset] = {
            "status": "PASS" if not missing_required else "MISSING_REQUIRED_COLUMNS",
            "table": matched,
            "required_columns": required,
            "missing_required_columns": missing_required,
            "desired_columns": desired,
            "missing_desired_columns": missing_desired,
        }
    return result


def _candidate_table_names() -> set[str]:
    return {
        name.lower()
        for contract in CIZ_CONTRACTS.values()
        for name in contract["candidates"]
    }


def command_probe(args: argparse.Namespace) -> int:
    settings = load_wrds_settings()
    with connect_read_only(settings) as conn:
        probe = probe_connection(conn, schema=args.schema)
        tables = list_tables(conn, schema=args.schema)
    payload = {
        "status": "PASS" if probe["has_schema_usage"] else "NO_SCHEMA_ACCESS",
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "connection": settings.public_dict(),
        "server": probe,
        "schema_table_count": len(tables),
        "ciz_candidate_tables": sorted(
            row["table_name"]
            for row in tables
            if row["table_name"].lower() in _candidate_table_names()
        ),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["status"] == "PASS" else 2


def command_schema(args: argparse.Namespace) -> int:
    schema = validate_identifier(args.schema, label="schema")
    settings = load_wrds_settings()
    with connect_read_only(settings) as conn:
        probe = probe_connection(conn, schema=schema)
        tables = list_tables(conn, schema=schema)
        available = {row["table_name"].lower(): row["table_name"] for row in tables}
        selected = sorted(
            {
                available[name]
                for name in _candidate_table_names()
                if name in available
            }
        )
        columns_by_table = {
            table: describe_table(conn, schema=schema, table=table)
            for table in selected
        }

    payload: dict[str, Any] = {
        "status": "PASS" if probe["has_schema_usage"] else "NO_SCHEMA_ACCESS",
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "schema": schema,
        "server": probe,
        "table_count": len(tables),
        "tables": tables,
        "candidate_columns": columns_by_table,
    }
    payload["contracts"] = _resolve_contracts(tables, columns_by_table)
    payload["schema_fingerprint_sha256"] = canonical_schema_fingerprint(
        {
            "schema": schema,
            "tables": tables,
            "candidate_columns": columns_by_table,
            "contracts": payload["contracts"],
        }
    )
    if args.output:
        _atomic_write_json(Path(args.output), payload)
        print(f"schema snapshot: {Path(args.output).expanduser().resolve()}")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    hard_failures = [
        name
        for name, item in payload["contracts"].items()
        if item["status"] != "PASS"
    ]
    return 3 if hard_failures else 0


def command_table(args: argparse.Namespace) -> int:
    schema = validate_identifier(args.schema, label="schema")
    table = validate_identifier(args.table, label="table")
    settings = load_wrds_settings()
    with connect_read_only(settings) as conn:
        columns = describe_table(conn, schema=schema, table=table)
    payload = {
        "schema": schema,
        "table": table,
        "column_count": len(columns),
        "columns": columns,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if columns else 4


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="CRSP/WRDS MFA-safe只读连接与CIZ schema探测"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    probe = subparsers.add_parser("probe", help="验证登录、CRSP schema权限和CIZ候选表")
    probe.add_argument("--schema", default="crsp")
    probe.set_defaults(func=command_probe)

    schema = subparsers.add_parser("schema", help="冻结CRSP CIZ候选表字段与schema指纹")
    schema.add_argument("--schema", default="crsp")
    schema.add_argument("--output", help="JSON输出；建议放 /tmp，禁止写 .data")
    schema.set_defaults(func=command_schema)

    table = subparsers.add_parser("table", help="查看一张表的真实字段")
    table.add_argument("table")
    table.add_argument("--schema", default="crsp")
    table.set_defaults(func=command_table)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return int(args.func(args))
    except (WrdsConfigError, WrdsAccessError, ValueError) as exc:
        print(f"CRSP/WRDS probe失败: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

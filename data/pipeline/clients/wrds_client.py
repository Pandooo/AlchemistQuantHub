"""WRDS PostgreSQL 只读客户端。

CRSP/WRDS 数据访问的统一底层入口。负责凭证加载、连接参数、只读会话、
安全元数据发现和输出脱敏；正式 raw 导出由 data/pipeline/sources/crsp 使用本客户端。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from data.pipeline.base.config import get_config

DEFAULT_HOST = "wrds-pgdata.wharton.upenn.edu"
DEFAULT_PORT = 9737
DEFAULT_DBNAME = "wrds"
DEFAULT_SSLMODE = "require"
DEFAULT_CONNECT_TIMEOUT_SECONDS = 30
DEFAULT_STATEMENT_TIMEOUT_MS = 300_000
DEFAULT_APPLICATION_NAME = "aqh-crsp"

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")
_SECRET_PATTERNS = (
    re.compile(r"(?i)(password\s*=\s*)[^\s]+"),
    re.compile(r"(?i)(postgres(?:ql)?://[^:/\s]+:)[^@\s]+"),
)


class WrdsConfigError(RuntimeError):
    """WRDS 连接配置不完整。"""


class WrdsAccessError(RuntimeError):
    """WRDS 连接或只读访问失败。"""


@dataclass(frozen=True)
class WrdsSettings:
    host: str
    port: int
    dbname: str
    username: str
    password: str | None = field(default=None, repr=False)
    sslmode: str = DEFAULT_SSLMODE
    connect_timeout_seconds: int = DEFAULT_CONNECT_TIMEOUT_SECONDS
    statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS
    application_name: str = DEFAULT_APPLICATION_NAME

    def public_dict(self) -> dict[str, Any]:
        return {
            "host": self.host,
            "port": self.port,
            "dbname": self.dbname,
            "username_configured": bool(self.username),
            "password_source_configured": bool(self.password),
            "sslmode": self.sslmode,
            "connect_timeout_seconds": self.connect_timeout_seconds,
            "statement_timeout_ms": self.statement_timeout_ms,
            "application_name": self.application_name,
        }


def redact_secrets(text: str) -> str:
    masked = str(text)
    for pattern in _SECRET_PATTERNS:
        masked = pattern.sub(r"\1***", masked)
    return masked


def validate_identifier(value: str, *, label: str = "identifier") -> str:
    value = str(value).strip()
    if not _IDENTIFIER_RE.fullmatch(value):
        raise ValueError(f"非法 {label}: {value!r}")
    return value


def _mapping_get(mapping: Mapping[str, Any], path: tuple[str, ...], default: Any) -> Any:
    current: Any = mapping
    for key in path:
        if not isinstance(current, Mapping) or key not in current:
            return default
        current = current[key]
    return current


def _config_get(config: Any, path: tuple[str, ...], default: Any) -> Any:
    if isinstance(config, Mapping):
        return _mapping_get(config, path, default)
    return config.get(*path, default=default)


def load_wrds_settings(
    *,
    config: Any | None = None,
    environ: Mapping[str, str] | None = None,
) -> WrdsSettings:
    cfg = get_config() if config is None else config
    env = os.environ if environ is None else environ
    prefix = ("data_sources", "wrds")

    username_env = str(_config_get(cfg, prefix + ("username_env",), "WRDS_USERNAME"))
    password_env = str(_config_get(cfg, prefix + ("password_env",), "WRDS_PASSWORD"))
    username = str(_config_get(cfg, prefix + ("username",), "") or env.get(username_env, "")).strip()
    password = env.get(password_env) or None
    if not username:
        raise WrdsConfigError(
            f"WRDS 用户名未配置：设置环境变量 {username_env}，"
            "或在本地 ignored settings.yaml 配置 data_sources.wrds.username"
        )

    return WrdsSettings(
        host=str(_config_get(cfg, prefix + ("host",), DEFAULT_HOST)).strip(),
        port=int(_config_get(cfg, prefix + ("port",), DEFAULT_PORT)),
        dbname=str(_config_get(cfg, prefix + ("dbname",), DEFAULT_DBNAME)).strip(),
        username=username,
        password=password,
        sslmode=str(_config_get(cfg, prefix + ("sslmode",), DEFAULT_SSLMODE)).strip(),
        connect_timeout_seconds=int(
            _config_get(
                cfg,
                prefix + ("connect_timeout_seconds",),
                DEFAULT_CONNECT_TIMEOUT_SECONDS,
            )
        ),
        statement_timeout_ms=int(
            _config_get(
                cfg,
                prefix + ("statement_timeout_ms",),
                DEFAULT_STATEMENT_TIMEOUT_MS,
            )
        ),
        application_name=str(
            _config_get(cfg, prefix + ("application_name",), DEFAULT_APPLICATION_NAME)
        ).strip(),
    )


def _connect_kwargs(settings: WrdsSettings) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "host": settings.host,
        "port": settings.port,
        "dbname": settings.dbname,
        "user": settings.username,
        "sslmode": settings.sslmode,
        "connect_timeout": settings.connect_timeout_seconds,
        "application_name": settings.application_name,
        "keepalives": 1,
        "keepalives_idle": 30,
        "keepalives_interval": 10,
        "keepalives_count": 3,
    }
    if settings.password:
        kwargs["password"] = settings.password
    return kwargs


def connect_read_only(settings: WrdsSettings | None = None):
    """建立只读 WRDS 会话。

    不在这里自动重试：一次失败可能对应一次 Duo MFA push，调用层必须让用户
    明确重试，避免超时循环导致账号锁定。
    """

    try:
        import psycopg
    except ImportError as exc:
        raise WrdsConfigError("缺少 psycopg；请先运行 uv sync") from exc

    resolved = settings or load_wrds_settings()
    try:
        conn = psycopg.connect(**_connect_kwargs(resolved))
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(
                "select set_config('statement_timeout', %s, false)",
                (str(resolved.statement_timeout_ms),),
            )
            cur.execute(
                "select set_config('default_transaction_read_only', 'on', false)"
            )
        return conn
    except Exception as exc:
        raise WrdsAccessError(redact_secrets(str(exc))) from None


def probe_connection(conn, *, schema: str = "crsp") -> dict[str, Any]:
    schema = validate_identifier(schema, label="schema")
    with conn.cursor() as cur:
        cur.execute(
            """
            select
                current_database(),
                current_user,
                current_setting('server_version'),
                current_setting('TimeZone'),
                has_schema_privilege(current_user, %s, 'USAGE')
            """,
            (schema,),
        )
        database, username, server_version, timezone, has_schema_usage = cur.fetchone()
    return {
        "database": database,
        "username": username,
        "server_version": server_version,
        "timezone": timezone,
        "schema": schema,
        "has_schema_usage": bool(has_schema_usage),
    }


def list_tables(
    conn,
    *,
    schema: str = "crsp",
    name_like: str | None = None,
) -> list[dict[str, str]]:
    schema = validate_identifier(schema, label="schema")
    params: list[Any] = [schema]
    predicate = ""
    if name_like:
        predicate = " and table_name ilike %s"
        params.append(name_like)
    query = (
        "select table_name, table_type "
        "from information_schema.tables "
        "where table_schema = %s"
        f"{predicate} "
        "order by table_name"
    )
    with conn.cursor() as cur:
        cur.execute(query, params)
        return [
            {"table_name": row[0], "table_type": row[1]}
            for row in cur.fetchall()
        ]


def describe_table(
    conn,
    *,
    schema: str,
    table: str,
) -> list[dict[str, Any]]:
    schema = validate_identifier(schema, label="schema")
    table = validate_identifier(table, label="table")
    with conn.cursor() as cur:
        cur.execute(
            """
            select
                ordinal_position,
                column_name,
                data_type,
                udt_name,
                is_nullable
            from information_schema.columns
            where table_schema = %s and table_name = %s
            order by ordinal_position
            """,
            (schema, table),
        )
        return [
            {
                "ordinal_position": row[0],
                "column_name": row[1],
                "data_type": row[2],
                "udt_name": row[3],
                "is_nullable": row[4],
            }
            for row in cur.fetchall()
        ]


def canonical_schema_fingerprint(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
